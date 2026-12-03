"""香港备用线路的公共入口（net_route.urlopen，2026-12-04）。不联网：本机起几个假服务器冒充"直连"和"香港"，
把 net_route.HK_HOSTS 换成本机的地址。

- 正式地址怎么换成香港的：只换 HK_HOSTS 里的；dl 上只换公告、检查更新、赛程、收支公示、队徽，安装包不换
- 直连被重置、5xx、回答乱了 → 同一个请求（方法、请求体、自己加的头）换成香港的再发，Host 是香港的；记 30 分钟
- 记着的时候先走香港、不碰直连；香港不通再直连，直连通了就不再记
- 4xx 不换线路（直连的、香港的都照原样抛）；两边都不通抛 Unreachable，写明两边的原因，不记
- 不在 HK_HOSTS 里的地址（测试、预览）：只连那个地址，和以前一样
- 远程开关（公告文件里的 hk_first）：开着一直先走香港；公告读到时跟着开关；测试地址不碰它
- 第一次直连"连上 + 握手"最多等 CONNECT_TIMEOUT 秒，连上以后照原来的 timeout
- 走香港时电竞页的队徽地址也换成香港的

运行：python tests/test_hk_route.py
"""

import json
import os
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import app_settings
import esports_data
import net_route
import notice_check

os.environ["no_proxy"] = "127.0.0.1,localhost"  # 电脑上设了代理时，本机的地址也直接连
DEAD = "127.0.0.1:9"  # 没有服务器的端口：连上去马上被拒绝


class Echo(BaseHTTPRequestHandler):
    """正常的服务器：回 {方法, 路径, Host, 请求体多长, X-Test 头}；/404 回 404，/503 回 503。"""

    def _answer(self):
        self.server.hits += 1
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        if self.path.startswith("/404") or self.path.startswith("/503"):
            code = int(self.path[1:4])
            data = json.dumps({"ok": False, "error": f"e{code}"}).encode()
        else:
            code = 200
            data = json.dumps({"method": self.command, "path": self.path, "host": self.headers.get("Host"),
                               "len": len(body), "x": self.headers.get("X-Test"),
                               "notices": [], **self.server.extra}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = _answer

    def log_message(self, *args):
        pass


def echo_server(extra=None):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Echo)
    server.hits, server.extra = 0, extra or {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"127.0.0.1:{server.server_address[1]}"


class Raw:
    """只收连接的服务器：mode 是 "reset"（马上重置）、"garbage"（回一行乱码就关）、"hang"（一直不说话）。"""

    def __init__(self, mode):
        self.mode, self.hits, self.held = mode, 0, []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.addr = f"127.0.0.1:{self.sock.getsockname()[1]}"
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.hits += 1
            if self.mode == "hang":
                self.held.append(conn)
                continue
            if self.mode == "garbage":
                try:
                    conn.recv(4096)
                    conn.sendall(b"HELLO\r\n\r\n")
                except OSError:
                    pass
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # 关的时候发重置
            conn.close()


def reset_state():
    app_settings.set_value(net_route.HK_PREFER_KEY, None)
    app_settings.set_value(net_route.HK_REMOTE_KEY, None)


def call(url, data=None, method=None, headers=None, timeout=10):
    """经 net_route.urlopen 发一个请求，回 (状态码, 回答的 JSON)；出错回 (异常, None)。"""
    request = urllib.request.Request(url, data=data, method=method, headers={"X-Test": "evo", **(headers or {})})
    try:
        with net_route.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read())
    except (OSError, ValueError) as e:
        return e, None


def mapping_checks(out):
    h = net_route.hk_url
    out["正式地址换成香港的：四个服务器整个换，查询参数照留"] = (
        h("https://account.evotracker.cn/v1/me") == "https://account.cnevo.cn/v1/me"
        and h("https://pool.evotracker.cn/v1/needs") == "https://pool.cnevo.cn/v1/needs"
        and h("https://community.evotracker.cn/v1/presets?sort=hot") == "https://community.cnevo.cn/v1/presets?sort=hot"
        and h("https://stats.evotracker.cn/v1/maps") == "https://stats.cnevo.cn/v1/maps")
    out["dl 上只换公告、检查更新、赛程、收支公示、队徽、赞助位（2026-12-03）；安装包、补丁包、首页不换"] = (
        all(h(f"https://dl.evotracker.cn/{p}") == f"https://dl.cnevo.cn/{p}"
            for p in ("notice.json", "latest.json", "esports.json", "esports_test.json", "finance.json",
                      "esports/logos/9048f587102c7593.webp", "promo/promo.json", "promo/acc_2612.webp"))
        and h("https://dl.evotracker.cn/Evo-0.8.1-win64.zip") is None
        and h("https://dl.evotracker.cn/Evo-0.8.1-patch-from-0.8.0.zip") is None
        and h("https://dl.evotracker.cn/") is None and h("https://dl.evotracker.cn/esports/other.json") is None)
    out["别的地址（官网、COS、本机的测试地址、写错的）不换"] = (
        h("https://evotracker.cn/") is None and h("https://evo-dl-1.cos.ap-shanghai.myqcloud.com/notice.json") is None
        and h("http://127.0.0.1:8787/v1/me") is None and h("https://account.evotracker.cn.evil.com/v1/me") is None
        and h("not a url") is None)


def route_checks(out):
    ok, ok_addr = echo_server()
    reset, garbage = Raw("reset"), Raw("garbage")
    real = dict(net_route.HK_HOSTS)
    try:
        net_route.HK_HOSTS.clear()
        net_route.HK_HOSTS.update({reset.addr: ok_addr, garbage.addr: ok_addr, ok_addr: DEAD,
                                   DEAD: ok_addr})
        reset_state()

        status, got = call(f"http://{reset.addr}/v1/backup?day=1", data=b"x" * 1000, method="PUT",
                           headers={"Content-Length": "1000"})
        until = app_settings.get(net_route.HK_PREFER_KEY)
        out["直连被重置 → 同一个请求换成香港的（方法、请求体、自己加的头照搬，Host 是香港的）"] = (
            status == 200 and got["method"] == "PUT" and got["path"] == "/v1/backup?day=1" and got["len"] == 1000
            and got["x"] == "evo" and got["host"] == ok_addr and reset.hits == 1)
        out["换过一次就记 30 分钟"] = (
            isinstance(until, float) and 29 * 60 < until - time.time() <= 30 * 60 and net_route.prefer_hk())

        hits = reset.hits
        status, got = call(f"http://{reset.addr}/v1/me")
        out["记着的时候先走香港，不再去碰直连"] = status == 200 and reset.hits == hits

        # 记着的时候香港不通：ok_addr 当"直连"，它的"香港"是 DEAD
        status, got = call(f"http://{ok_addr}/v1/me")
        out["记着的时候香港不通 → 直连，直连通了就不再记（多半换了网络）"] = (
            status == 200 and got["host"] == ok_addr and app_settings.get(net_route.HK_PREFER_KEY) is None
            and not net_route.prefer_hk())

        before = ok.hits
        err, _ = call(f"http://{ok_addr}/404")
        out["直连回 4xx：照原样抛，不换线路、不记"] = (
            isinstance(err, urllib.error.HTTPError) and err.code == 404 and ok.hits == before + 1
            and app_settings.get(net_route.HK_PREFER_KEY) is None)

        # 直连 5xx：ok_addr 回 503 → 换成 DEAD（香港）也不通 → 两边的原因
        err, _ = call(f"http://{ok_addr}/503")
        out["直连 5xx、香港也不通：抛 Unreachable，写明两边的原因，不记"] = (
            isinstance(err, net_route.Unreachable) and str(err).startswith("127.0.0.1：服务器回了 HTTP 503；")
            and "连接被拒绝" in str(err) and isinstance(err, urllib.error.URLError)
            and app_settings.get(net_route.HK_PREFER_KEY) is None)

        # DEAD 当直连、ok 当香港：被拒绝 → 香港的 503 不算回答（也是连不上）
        err, _ = call(f"http://{DEAD}/503")
        out["直连被拒绝、香港回 5xx：也算两边都不通"] = isinstance(err, net_route.Unreachable) and "HTTP 503" in str(err)

        status, got = call(f"http://{garbage.addr}/v1/maps")
        out["直连回答乱了（不是 HTTP）也当连不上 → 换香港"] = status == 200 and got["host"] == ok_addr
        reset_state()

        err, _ = call(f"http://{reset.addr}/404")
        out["直连不通、香港回 4xx（比如邮箱写错）：照原样抛，也记下先走香港（香港连上了服务器）"] = (
            isinstance(err, urllib.error.HTTPError) and err.code == 404 and net_route.prefer_hk())
        reset_state()

        status, got = call(f"http://{DEAD}/v1/me")
        out["直连被拒绝 → 换香港"] = status == 200 and net_route.prefer_hk()
        err, _ = call(f"http://{DEAD}/404")
        out["记着的时候香港回 4xx：照原样抛（是服务器的回答），不再去试直连"] = (
            isinstance(err, urllib.error.HTTPError) and err.code == 404)
        reset_state()

        app_settings.set_value(net_route.HK_PREFER_KEY, time.time() - 1)
        stale = net_route.prefer_hk()
        app_settings.set_value(net_route.HK_PREFER_KEY, time.time() + 10 * 3600)
        far = net_route.prefer_hk()
        app_settings.set_value(net_route.HK_PREFER_KEY, "乱写的")
        junk = net_route.prefer_hk()
        out["记的时间过了、比 30 分钟还远（改了电脑时间）、乱写的：都不算"] = not stale and not far and not junk
        reset_state()

        net_route.HK_HOSTS.clear()
        before = ok.hits
        err, _ = call(f"http://{reset.addr}/v1/me")
        out["不在 HK_HOSTS 里的地址（测试、预览）：只连那个地址，错误照原样"] = (
            isinstance(err, OSError) and not isinstance(err, net_route.Unreachable) and ok.hits == before)
    finally:
        net_route.HK_HOSTS.clear()
        net_route.HK_HOSTS.update(real)
        ok.shutdown()
        reset_state()


def paths_checks(out):
    ok, ok_addr = echo_server()
    reset = Raw("reset")
    real_hosts, real_paths = dict(net_route.HK_HOSTS), dict(net_route.HK_PATHS)
    try:
        net_route.HK_HOSTS.clear()
        net_route.HK_HOSTS[reset.addr] = ok_addr
        net_route.HK_PATHS.clear()
        net_route.HK_PATHS[reset.addr] = ("/notice.json", "/esports/logos/")
        reset_state()
        err, _ = call(f"http://{reset.addr}/Evo-0.8.1-win64.zip")
        status, _ = call(f"http://{reset.addr}/esports/logos/a.webp")
        out["只换 HK_PATHS 里的：安装包连不上就是连不上，队徽换了香港"] = (
            isinstance(err, OSError) and not isinstance(err, net_route.Unreachable) and status == 200)
    finally:
        net_route.HK_HOSTS.clear()
        net_route.HK_HOSTS.update(real_hosts)
        net_route.HK_PATHS.clear()
        net_route.HK_PATHS.update(real_paths)
        ok.shutdown()
        reset_state()


def remote_checks(out):
    reset_state()
    net_route.set_remote(True)
    on = net_route.prefer_hk() and net_route.remote_on() and app_settings.get(net_route.HK_PREFER_KEY) is None
    net_route.set_remote("true")  # 不是 True 就是关
    off = not net_route.prefer_hk()
    out["远程开关：打开就一直先走香港（不用先直连失败）；不是 true 就关"] = on and off
    h = notice_check.hk_first
    out["公告文件里的 hk_first：true 才算开；没有、false、字符串、文件坏了都算关"] = (
        h(b'{"notices": [], "hk_first": true}') and not h(b'{"notices": []}') and not h(b'{"hk_first": false}')
        and not h(b'{"hk_first": "true"}') and not h(b"<html>") and not h(b"[1]"))

    server, addr = echo_server({"hk_first": True})
    urls, default = notice_check.URLS, notice_check.DEFAULT_URL
    try:
        app_settings.set_value("update_auto", True)
        notice_check.URLS = [f"http://{addr}/notice.json"]
        notice_check.DEFAULT_URL = notice_check.URLS[-1]  # 当它是正式地址
        notice_check.check()
        turned_on = net_route.remote_on()
        server.extra = {}
        app_settings.set_value(notice_check.STATE_KEY, None)
        notice_check.check()
        turned_off = not net_route.remote_on()
        out["读到公告时跟着开关：有 hk_first 就开，下次没有了就关"] = turned_on and turned_off
        notice_check.DEFAULT_URL = "https://dl.evotracker.cn/notice.json"  # 现在读的是测试地址
        server.extra = {"hk_first": True}
        app_settings.set_value(notice_check.STATE_KEY, None)
        notice_check.check()
        out["测试换了公告地址时不碰远程开关"] = not net_route.remote_on()
    finally:
        notice_check.URLS, notice_check.DEFAULT_URL = urls, default
        server.shutdown()
        for key in ("update_auto", notice_check.STATE_KEY):
            app_settings.set_value(key, None)
        reset_state()


def quick_checks(out):
    hang = Raw("hang")
    real = net_route.CONNECT_TIMEOUT
    try:
        net_route.CONNECT_TIMEOUT = 0.5
        start = time.time()
        try:
            net_route._open(urllib.request.Request(f"https://{hang.addr}/"), timeout=10, quick=True)
            failed = False
        except OSError as e:
            failed = net_route.describe(e) == "超时"
        spent = time.time() - start
        out["第一次直连：握手不回话，等 CONNECT_TIMEOUT 就算超时（不等满 timeout）"] = failed and spent < 3
        start = time.time()
        try:
            net_route._open(urllib.request.Request(f"https://{hang.addr}/"), timeout=1.5)
        except OSError:
            pass
        out["不是第一次直连（走香港、记着时）照原来的 timeout"] = time.time() - start >= 1.4
    finally:
        net_route.CONNECT_TIMEOUT = real
    server, addr = echo_server()
    try:
        response = net_route._open(urllib.request.Request(f"http://{addr}/x"), timeout=7, quick=True)
        kept = response.fp.raw._sock.gettimeout()
        response.close()
        out["连上以后收发照原来的 timeout"] = kept == 7
    finally:
        server.shutdown()


def logo_checks(out):
    data = {"teams": {"示例战队": {"logo": "9048f587102c7593.webp"}}}
    reset_state()
    normal = esports_data.logo_url(data, "示例战队")
    net_route.set_remote(True)
    via_hk = esports_data.logo_url(data, "示例战队")
    reset_state()
    out["队徽地址：平常是 dl.evotracker.cn，走香港时换成 dl.cnevo.cn"] = (
        normal == "https://dl.evotracker.cn/esports/logos/9048f587102c7593.webp"
        and via_hk == "https://dl.cnevo.cn/esports/logos/9048f587102c7593.webp"
        and esports_data.logo_url(data, "没有的队") is None)


def main():
    print("香港备用线路的公共入口（net_route.urlopen）")
    out = {}
    mapping_checks(out)
    route_checks(out)
    paths_checks(out)
    remote_checks(out)
    quick_checks(out)
    logo_checks(out)
    return report(out)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
