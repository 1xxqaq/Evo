"""国内备用线路（2026-11-19 用户决定）：有的国内网络按域名拦了 evotracker.cn（见 docs/底座.md"有的国内网络连不上
evotracker.cn"），公告、赛程、地图轮换、全体玩家都取不到。这时经派圈助手的云环境取同一个文件：云函数 evo_pc 的 public
（派圈助手仓库）在腾讯云上替 Evo 去 evotracker.cn 取、存一份，取不到时给上次存的（这时内容会旧一些，返回的 age 说旧了多久）。

入口是 net_route.get()（打包时去掉了这个文件，就只连 evotracker.cn）。用云同步的匿名登录（同一个设备编号，不用绑定微信），请求里只说要哪个文件，不带战绩、截图、
电脑信息；云端只认 notice / esports / maps / summary / predator 五个名字（predator 猎杀线是 2026-12-01 加的：
派圈要先部署认这个名字的 evo_pc，没部署时云端回"不认识的文件"，Evo 卡片上写连不上）。

- get(name, primary)：先 primary()（连 evotracker.cn），连不上（net_route.Unreachable）再走这里。连不上过一次就记在设置
  relay_prefer_until 里（托盘、窗口两个进程都看得到）：PREFER_SECONDS 以内直接先走这里，不用每次先等 evotracker.cn
  超时；这里不行时再连一次 evotracker.cn（可能换了网络）
- 两边都不行抛 net_route.Unreachable，说的是两边各自的原因
- 省调用次数（派圈助手的云环境每月有调用上限，用户 2026-11-19 定的）：走这里时公告 3 小时才查一次、赛程 15 分钟才重下一次，
  分别在 notice_check.py、esports_data.py 里

测试：tests/test_cloud_relay.py。
用法：python code/cloud_relay.py notice   → 经备用线路取一次，打印内容的开头
"""

import base64
import gzip
import sys
import time

import app_settings
import cloud_sync
import net_route

NAMES = ("notice", "esports", "maps", "summary", "predator")
PREFER_KEY = "relay_prefer_until"
PREFER_SECONDS = 30 * 60


def prefer():
    """最近连不上过 evotracker.cn：先走备用线路。"""
    until = app_settings.get(PREFER_KEY)
    return isinstance(until, (int, float)) and time.time() < until <= time.time() + PREFER_SECONDS


def _mark_blocked():
    try:
        app_settings.set_value(PREFER_KEY, time.time() + PREFER_SECONDS)
    except OSError:
        pass


def _clear_blocked():
    try:
        app_settings.set_value(PREFER_KEY, None)
    except OSError:
        pass


def fetch(name):
    """经备用线路取一个文件，返回 (内容 bytes, 旧了多少秒)。取不到抛 net_route.Unreachable。"""
    if name not in NAMES:
        raise ValueError(f"备用线路没有这个文件：{name}")
    try:
        reply = cloud_sync.call("public", name=name)
    except cloud_sync.CloudError as e:
        raise net_route.Unreachable(f"备用线路：{e}") from e
    try:
        body = gzip.decompress(base64.b64decode(reply["gz"], validate=True))
    except (KeyError, TypeError, ValueError, OSError, EOFError) as e:
        raise net_route.Unreachable("备用线路：回答的格式不对") from e
    at, now = reply.get("at"), reply.get("now")
    numbers = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (at, now))
    age = max(0.0, (now - at) / 1000) if numbers else 0.0
    return body, age


def get(name, primary):
    """见文件开头。返回 (内容, net_route.DIRECT / RELAY, 旧了多少秒)。"""
    if prefer():
        try:
            body, age = fetch(name)
            return body, net_route.RELAY, age
        except net_route.Unreachable as relay_error:
            try:
                body = primary()
            except net_route.Unreachable as e:
                raise net_route.Unreachable(f"{e}；{relay_error}") from e
            _clear_blocked()  # 又连得上了（多半换了网络）：下次照常先连 evotracker.cn
            return body, net_route.DIRECT, 0
    try:
        return primary(), net_route.DIRECT, 0
    except net_route.Unreachable as e:
        direct_error = e
    _mark_blocked()
    try:
        body, age = fetch(name)
    except net_route.Unreachable as relay_error:
        raise net_route.Unreachable(f"{direct_error}；{relay_error}") from direct_error
    return body, net_route.RELAY, age


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "notice"
    content, old = fetch(which)
    print(f"{which}：{len(content)} 字节，旧了 {old:.0f} 秒")
    print(content[:300].decode("utf-8", "ignore"))  # 截断处切开的半个中文字丢掉（控制台是 GBK，打印不了替换符号）
