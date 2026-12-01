"""国内备用线路（cloud_relay.py，2026-11-19）。
不联网：云开发的匿名登录和云函数由假的 _post 冒充，绝不连真正的云端。

- 请求里只有要哪个文件（还有 cloud_sync.call 本来就带的版本号、时区），不带战绩、截图、电脑信息；不用绑定微信
- 云端回的 gz（gzip + base64）解开就是原来的文件；at、now 算出旧了多久；格式不对、云端出错都当作"备用线路也不行"
- 先连 evotracker.cn：连得上就不走备用线路；连不上（Unreachable）才走，并记住 30 分钟（存在设置里，托盘、窗口都看得到）
- 记住了：先走备用线路，不再先等 evotracker.cn；备用线路不行时再连 evotracker.cn，连上了就不再记着（换了网络）
- 两边都不行：写明两边各自的原因；服务器回的 4xx、格式不对这些不是"连不上"，不走备用线路

运行：python tests/test_cloud_relay.py
"""

import base64
import gzip
import time

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import app_settings
import cloud_relay
import cloud_sync
import net_route


class FakeCloud:
    """冒充云开发的 HTTP API：匿名登录给令牌，云函数 evo_pc 的 public 给 files 里的文件。"""

    def __init__(self):
        self.files, self.calls, self.down = {}, [], None

    def post(self, path, body, headers=None):
        if self.down:
            raise cloud_sync.CloudError(self.down)
        if path.endswith("/signin/anonymously"):
            return {"token_type": "Bearer", "access_token": "t", "expires_in": 7200}
        self.calls.append(body)
        name = body.get("name")
        if name not in self.files:
            return {"ok": False, "error": "unavailable", "message": "暂时取不到"}
        gz, at, now = self.files[name]
        return {"ok": True, "name": name, "gz": gz, "at": at, "now": now}


def packed(text):
    return base64.b64encode(gzip.compress(text.encode("utf-8"))).decode("ascii")


def unreachable(text):
    def primary():
        raise net_route.Unreachable(text)
    return primary


def checks():
    out = {}
    cloud = FakeCloud()
    real_post = cloud_sync._post
    cloud_sync._post = cloud.post
    cloud_sync._token["value"] = None
    app_settings.set_value(cloud_relay.PREFER_KEY, None)
    try:
        # ---- 直接取 ----
        cloud.files["notice"] = (packed('{"notices": []}'), 1_000_000, 1_000_000 + 90_000)
        body, age = cloud_relay.fetch("notice")
        sent = cloud.calls[-1]
        out["请求里只有要哪个文件（和版本号、时区），不带战绩；不用绑定"] = (
            set(sent) == {"action", "name", "app_version", "tz"} and sent["action"] == "public"
            and sent["name"] == "notice" and not cloud_sync.bound())
        out["云端给的 gz 解开就是原来的文件；按云端的 at、now 算出旧了多久"] = body == b'{"notices": []}' and age == 90
        try:
            cloud_relay.fetch("../secret")
            unknown = False
        except ValueError:
            unknown = True
        out["只取四个认识的名字"] = unknown
        cloud.files["maps"] = ("这不是 base64！", 1, 1)
        errors = []
        for name in ("maps", "summary"):  # 格式不对、云端说取不到
            try:
                cloud_relay.fetch(name)
            except net_route.Unreachable as e:
                errors.append(str(e))
        out["格式不对、云端取不到：都算备用线路不行，写明原因"] = errors == ["备用线路：回答的格式不对", "备用线路：暂时取不到"]

        # ---- 先连 evotracker.cn ----
        cloud.calls.clear()
        got = cloud_relay.get("notice", lambda: b"direct")
        out["evotracker.cn 连得上：不走备用线路，也不记"] = (
            got == (b"direct", net_route.DIRECT, 0) and not cloud.calls and not cloud_relay.prefer())
        got = cloud_relay.get("notice", unreachable("dl.evotracker.cn：连接被重置"))
        until = app_settings.get(cloud_relay.PREFER_KEY)
        out["连不上：走备用线路，记住 30 分钟（存在设置里）"] = (
            got[0] == b'{"notices": []}' and got[1] == net_route.RELAY and cloud_relay.prefer()
            and abs(until - time.time() - cloud_relay.PREFER_SECONDS) < 5)
        tried = []
        cloud_relay.get("notice", lambda: tried.append(1) or b"direct")
        out["记住了：先走备用线路，不再先等 evotracker.cn"] = not tried and len(cloud.calls) == 2

        cloud.down = "连不上云端（超时）"
        got = cloud_relay.get("notice", lambda: b"direct")
        out["记住了但备用线路不行：再连 evotracker.cn；连上了就不再记着（换了网络）"] = (
            got == (b"direct", net_route.DIRECT, 0) and not cloud_relay.prefer())
        try:
            cloud_relay.get("notice", unreachable("dl.evotracker.cn：连接被重置"))
            both = ""
        except net_route.Unreachable as e:
            both = str(e)
        out["两边都不行：写明两边各自的原因"] = both == "dl.evotracker.cn：连接被重置；备用线路：连不上云端（超时）"
        cloud.down = None

        app_settings.set_value(cloud_relay.PREFER_KEY, None)
        cloud.calls.clear()

        class NotFound(Exception):
            pass

        def missing():
            raise NotFound("服务器回了 HTTP 404")
        try:
            cloud_relay.get("notice", missing)
            passed = False
        except NotFound:
            passed = True
        out["服务器回的 4xx、格式不对：照原样抛出，不走备用线路"] = passed and not cloud.calls and not cloud_relay.prefer()
        app_settings.set_value(cloud_relay.PREFER_KEY, time.time() + 10 * cloud_relay.PREFER_SECONDS)
        out["设置里记的时间远得不像话（电脑改过时间）：不当真"] = not cloud_relay.prefer()
    finally:
        cloud_sync._post = real_post
        cloud_sync._token["value"] = None
        for key in (cloud_relay.PREFER_KEY, cloud_sync.DEVICE_KEY):
            app_settings.set_value(key, None)
    return out


def main():
    print("国内备用线路（经派圈助手的云环境取公开文件）")
    return report(checks())


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
