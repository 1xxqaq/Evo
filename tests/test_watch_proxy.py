"""直播独立代理与按平台分流（watch_proxy.py、twitch_chat.py、panel_esports.py、设置页、看直播页；Issue #17）：不联网。

- 默认关闭，保持既有行为，不改环境变量或系统代理
- 地址校验、规范化、密码脱敏（mask）、拒绝 SOCKS 并给出明确说明
- 按 config/watch.json 的 proxy 标记分流：Twitch 走代理，斗鱼/B站/抖音/虎牙显式直连（绕过代理和环境变量代理）
- 用本机真实的 HTTP 代理与上游服务器验证：开播状态、播放地址、视频流均严格遵守分流规则
- HTTP CONNECT 隧道（200、407 认证、Basic 认证、502 失败、端口拒绝）与 Twitch IRC 弹幕转发（SSE）
- 代理不可用（未填地址、端口未监听）时在查开播、取地址、测试代理及看直播页给出明确提示
- 设置页与接口：口令保护、保存/校验、立即清除 Twitch 冷却、不泄露密码

运行：python tests/test_watch_proxy.py
"""

import base64
import hashlib
import http.server
import json
import os
import re
import select
import socket
import socketserver
import struct
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import app_settings
import bili_login
import douyu_login
import esports_data
import live_status
import panel_app
import panel_esports
import storage
import twitch_chat
import watch_bilibili
import watch_douyu
import watch_proxy
import watch_twitch


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ws_server_frame(text):
    payload = text.encode("utf-8")
    size = len(payload)
    if size < 126:
        head = bytes([0x81, size])
    else:
        head = bytes([0x81, 126]) + struct.pack(">H", size)
    return head + payload


def _read_ws_client_frame(conn):
    head = b""
    while len(head) < 2:
        chunk = conn.recv(2 - len(head))
        if not chunk:
            return None
        head += chunk
    size = head[1] & 0x7F
    if size == 126:
        size = struct.unpack(">H", conn.recv(2))[0]
    masked = bool(head[1] & 0x80)
    mask = conn.recv(4) if masked else b""
    data = b""
    while len(data) < size:
        chunk = conn.recv(size - len(data))
        if not chunk:
            break
        data += chunk
    if masked:
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    return head[0] & 0x0F, data


class _ThreadedTCP(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

    @property
    def server_port(self):
        return self.server_address[1]


def _start_http_pair():
    """启动一台本机上游服务器 + 一台本机 HTTP 正向代理（记录所有经过代理的请求路径）。"""
    upstream_hits = []
    proxy_hits = []

    class Upstream(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def _reply(self, body, content_type="application/json"):
            raw = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            upstream_hits.append(("GET", self.path))
            if self.path.startswith("/twitch/seg"):
                self._reply(b"TS-PROXY-DATA", "video/mp2t")
            elif self.path.startswith("/douyu/info"):
                self._reply(json.dumps({"data": {"room_id": 101, "show_status": 1, "nickname": "直连斗鱼", "room_name": "测试"}}))
            elif self.path.startswith("/douyu/stream"):
                self._reply(b"FLV-DIRECT", "video/x-flv")
            elif self.path.startswith("/bili/batch"):
                self._reply(json.dumps({"code": 0, "data": {"by_room_ids": {"6": {"live_status": 1, "uname": "直连B站", "title": "测试"}}}}))
            elif self.path.startswith("/bili/nav"):
                self._reply(json.dumps({"code": 0, "data": {"isLogin": True, "uname": "B站测试"}}))
            elif self.path.startswith("/bili/stream"):
                self._reply(b"BILI-DIRECT", "video/x-flv")
            elif self.path.startswith("/douyu/renew"):
                self.send_response(200)
                self.send_header("Set-Cookie", "acf_auth=newtok; Path=/")
                self.end_headers()
                self.wfile.write(b"ok")
            else:
                self._reply(json.dumps({"ok": True}))

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            upstream_hits.append(("POST", self.path))
            if self.path.startswith("/twitch/gql"):
                self._reply(json.dumps({"data": {"users": [{
                    "login": "imperialhal__", "displayName": "ImperialHal",
                    "profileImageURL": "https://static-cdn.jtvnw.net/hal.png",
                    "stream": {"createdAt": "2026-12-01T10:00:00Z", "title": "ALGS", "type": "live"},
                }]}}))
            else:
                self._reply(json.dumps({"ok": True}))

    class Proxy(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def _forward(self):
            proxy_hits.append((self.command, self.path))
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            req = urllib.request.Request(self.path, data=body, method=self.command,
                                         headers={"User-Agent": self.headers.get("User-Agent", "test")})
            direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with direct.open(req, timeout=5) as resp:
                data = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/octet-stream"))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        do_GET = _forward
        do_POST = _forward

    up = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    px = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    threading.Thread(target=px.serve_forever, daemon=True).start()
    return up, px, upstream_hits, proxy_hits


def _start_connect_proxy(require_auth=None, fail_code=None):
    """启动一台支持 HTTP CONNECT 的本机隧道代理（可要求 Basic 认证或返回错误状态码）。"""
    seen = []

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            head = b""
            while b"\r\n\r\n" not in head and len(head) < 16384:
                chunk = self.connection.recv(4096)
                if not chunk:
                    return
                head += chunk
            lines = head.decode("latin-1", "replace").split("\r\n")
            first = lines[0].split()
            if len(first) < 2 or first[0].upper() != "CONNECT":
                self.connection.sendall(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
                return
            target = first[1]
            headers = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            seen.append((target, headers.get("proxy-authorization", "")))
            if fail_code is not None:
                self.connection.sendall(f"HTTP/1.1 {fail_code} Error\r\n\r\n".encode("ascii"))
                return
            if require_auth is not None:
                expected = "Basic " + base64.b64encode(require_auth.encode("utf-8")).decode("ascii")
                if headers.get("proxy-authorization") != expected:
                    self.connection.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\n\r\n")
                    return
            host, port_s = target.rsplit(":", 1)
            upstream = socket.create_connection((host, int(port_s)), timeout=5)
            self.connection.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            try:
                sockets = [self.connection, upstream]
                while True:
                    readable, _, _ = select.select(sockets, [], [], 5.0)
                    if not readable:
                        break
                    for src in readable:
                        data = src.recv(4096)
                        if not data:
                            return
                        dst = upstream if src is self.connection else self.connection
                        dst.sendall(data)
            except OSError:
                pass
            finally:
                upstream.close()

    server = _ThreadedTCP(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen


def _start_fake_twitch_irc():
    """启动一台本机假 Twitch IRC WebSocket 服务器：校验握手、收 NICK/JOIN、发 PING 与两条弹幕。"""
    received = []

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            conn = self.request
            conn.settimeout(5)
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                head += chunk
            key = ""
            for line in head.decode("latin-1", "replace").split("\r\n"):
                if line.lower().startswith("sec-websocket-key:"):
                    key = line.split(":", 1)[1].strip()
            accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            conn.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())
            for _ in range(4):
                got = _read_ws_client_frame(conn)
                if got:
                    received.append(got[1].decode("utf-8", "replace"))
            conn.sendall(_ws_server_frame("PING :tmi.twitch.tv\r\n"))
            conn.sendall(_ws_server_frame(
                "@color=#FF4655;display-name=Fan :fan!fan@fan.tmi.twitch.tv PRIVMSG #imperialhal__ :  Nice   shot! \r\n"
                "@color=bad :a!a@a.tmi.twitch.tv PRIVMSG #imperialhal__ :\x01ACTION cheers\x01\r\n"
            ))
            pong = _read_ws_client_frame(conn)
            if pong:
                received.append(pong[1].decode("utf-8", "replace"))
            time.sleep(0.2)

    server = _ThreadedTCP(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, received


def config_checks(out):
    app_settings.set_value(watch_proxy.ENABLED_KEY, None)
    app_settings.set_value(watch_proxy.URL_KEY, None)
    out["默认关闭，所有平台走默认网络；config/watch.json 里只有 Twitch 标了 proxy"] = (
        watch_proxy.enabled() is False
        and watch_proxy.route("twitch") == ("default", None)
        and watch_proxy.route("bilibili") == ("default", None)
        and watch_proxy.is_proxied_platform("twitch") is True
        and all(not watch_proxy.is_proxied_platform(p) for p in ("douyu", "bilibili", "douyin", "huya")))

    u1, e1 = watch_proxy.normalize("http://127.0.0.1:7890")
    u2, e2 = watch_proxy.normalize("127.0.0.1:7890")
    u3, e3 = watch_proxy.normalize("http://alice:s3cr3t@127.0.0.1:7890/")
    u4, e4 = watch_proxy.normalize("socks5://127.0.0.1:7891")
    u5, e5 = watch_proxy.normalize("http://127.0.0.1")
    u6, e6 = watch_proxy.normalize("http://127.0.0.1:99999")
    u7, e7 = watch_proxy.normalize("http://127.0.0.1:7890/path")
    out["代理地址校验、自动补 http://、隐藏密码、拒绝 SOCKS 与非法格式"] = (
        u1 == "http://127.0.0.1:7890" and e1 is None
        and u2 == "http://127.0.0.1:7890" and e2 is None
        and u3 == "http://alice:s3cr3t@127.0.0.1:7890" and e3 is None
        and watch_proxy.mask(u3) == "http://***@127.0.0.1:7890" and "s3cr3t" not in watch_proxy.mask(u3)
        and u4 is None and "SOCKS" in e4
        and u5 is None and "端口" in e5
        and u6 is None and "端口" in e6
        and u7 is None and "路径" in e7)

    # 密码打码回显与保留逻辑
    watch_proxy.save(enabled_flag=False, address="http://u:s3cr3t@127.0.0.1:7890")
    masked_view = watch_proxy.view()["url"]
    watch_proxy.save(address=masked_view)
    kept_same = watch_proxy.raw_url()
    watch_proxy.save(address="http://u:********@127.0.0.1:7891")
    kept_host_change = watch_proxy.raw_url()
    restored_for_test = watch_proxy._restore_password("http://u:********@127.0.0.1:7891")
    watch_proxy.save(address="http://127.0.0.1:7890")
    watch_proxy.save(address="http://u:newpwd@127.0.0.1:7890")
    updated_pwd = watch_proxy.raw_url()
    watch_proxy.save(enabled_flag=False, address="")
    out["密码打码回显：设置页不回显密码、原样或改主机保存保留原密码、原来无密码可新设密码"] = (
        "s3cr3t" not in masked_view and "********" in masked_view
        and kept_same == "http://u:s3cr3t@127.0.0.1:7890"
        and kept_host_change == "http://u:s3cr3t@127.0.0.1:7891"
        and restored_for_test == "http://u:s3cr3t@127.0.0.1:7891"
        and updated_pwd == "http://u:newpwd@127.0.0.1:7890")


def routing_checks(out):
    up, px, up_hits, px_hits = _start_http_pair()
    env_before = {k: os.environ.get(k) for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}
    try:
        up_base = f"http://127.0.0.1:{up.server_port}"
        px_url = f"http://127.0.0.1:{px.server_port}"
        watch_proxy.save(enabled_flag=True, address=px_url)
        live_status.retry_twitch()

        # 1. Twitch 查开播 + 取视频段：必须走代理
        with mock.patch.dict(live_status.PLATFORMS["twitch"], {"gql_url": f"{up_base}/twitch/gql"}):
            st = live_status.check_twitch(["imperialhal__"])
        seg = watch_twitch.fetch(f"{up_base}/twitch/seg")
        twitch_proxied = (
            st["imperialhal__"]["state"] == live_status.LIVE
            and seg == b"TS-PROXY-DATA"
            and any("/twitch/gql" in path for _, path in px_hits)
            and any("/twitch/seg" in path for _, path in px_hits))

        # 2. 国内平台（斗鱼/B站：查开播、取地址、视频流、登录接口）：即使环境里设了别的代理，也必须显式直连、绝不走代理
        px_hits.clear()
        with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "http_proxy": "http://127.0.0.1:1"}):
            with mock.patch.dict(live_status.PLATFORMS["douyu"], {"info_url": f"{up_base}/douyu/info/{{room}}"}):
                dy_st = live_status.check_douyu(["101"], live_status.fetch)
            with mock.patch.dict(live_status.PLATFORMS["bilibili"], {"batch_url": f"{up_base}/bili/batch?x=1"}):
                bi_st = live_status.check_bilibili(["6"], live_status.fetch)
            dy_json = watch_douyu.fetch_json(f"{up_base}/douyu/info")
            dy_stream = watch_douyu.open_stream(f"{up_base}/douyu/stream", "101").read()
            bi_body, _ = bili_login.request(f"{up_base}/bili/nav")
            bi_stream = watch_bilibili.open_stream(f"{up_base}/bili/stream").read()
            dy_cookies = douyu_login.request(f"{up_base}/douyu/renew", "dy_did=1")
        domestic_direct = (
            dy_st["101"]["state"] == live_status.LIVE and bi_st["6"]["state"] == live_status.LIVE
            and dy_json["data"]["room_id"] == 101 and dy_stream == b"FLV-DIRECT"
            and bi_body["data"]["isLogin"] is True and bi_stream == b"BILI-DIRECT"
            and any("acf_auth=newtok" in c for c in dy_cookies)
            and px_hits == [])

        # 3. 关闭独立代理后：Twitch 不再走独立代理
        watch_proxy.save(enabled_flag=False)
        px_hits.clear()
        with mock.patch.dict(live_status.PLATFORMS["twitch"], {"gql_url": f"{up_base}/twitch/gql"}):
            st_off = live_status.check_twitch(["imperialhal__"])
        off_direct = st_off["imperialhal__"]["state"] == live_status.LIVE and px_hits == []

        out["按平台分流（真实本机代理）：Twitch 状态和视频走代理，斗鱼/B站全链路直连；关闭后不再走代理"] = (
            twitch_proxied and domestic_direct and off_direct)

        env_after = {k: os.environ.get(k) for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}
        out["只影响 Evo 直播请求，不修改进程环境变量或系统代理"] = env_before == env_after
    finally:
        up.shutdown()
        px.shutdown()
        watch_proxy.save(enabled_flag=False, address="")


def tunnel_and_chat_checks(out):
    irc, received = _start_fake_twitch_irc()
    px_ok, seen_ok = _start_connect_proxy()
    px_auth, seen_auth = _start_connect_proxy(require_auth="u:p")
    px_502, _ = _start_connect_proxy(fail_code=502)
    try:
        # 1. CONNECT 隧道：200 正常、407 缺认证报错、带 Basic 认证成功、502 明确报错
        sock = watch_proxy.connect_tunnel("127.0.0.1", irc.server_port, proxy_url=f"http://127.0.0.1:{px_ok.server_port}", timeout=5)
        sock.close()
        err_407 = ""
        try:
            watch_proxy.connect_tunnel("127.0.0.1", irc.server_port, proxy_url=f"http://127.0.0.1:{px_auth.server_port}", timeout=5)
        except watch_proxy.ProxyError as e:
            err_407 = str(e)
        sock_auth = watch_proxy.connect_tunnel("127.0.0.1", irc.server_port, proxy_url=f"http://u:p@127.0.0.1:{px_auth.server_port}", timeout=5)
        sock_auth.close()
        err_502 = ""
        try:
            watch_proxy.connect_tunnel("127.0.0.1", irc.server_port, proxy_url=f"http://127.0.0.1:{px_502.server_port}", timeout=5)
        except watch_proxy.ProxyError as e:
            err_502 = str(e)
        out["HTTP CONNECT 隧道：200 打通、407 报需要认证、Basic 认证通过、502 明确报错"] = (
            len(seen_ok) == 1 and "407" in err_407 and "502" in err_502
            and any(auth.startswith("Basic ") for _, auth in seen_auth))

        # 2. Twitch IRC 弹幕转发经由 CONNECT 隧道：收 PRIVMSG（含颜色和 ACTION）、回 PONG
        received.clear()
        def connect_plain(host, port):
            return watch_proxy.connect_tunnel("127.0.0.1", irc.server_port,
                                              proxy_url=f"http://127.0.0.1:{px_ok.server_port}", timeout=5)

        feed = twitch_chat.Feed(
            "ImperialHal__",
            open_socket=lambda url, headers: twitch_chat.Socket(url, headers, connect=connect_plain),
        )
        got = []
        for batch in feed.texts(wait=0.2):
            got.extend(batch)
            if len(got) >= 2:
                feed.close()
                break
        time.sleep(0.1)
        out["Twitch 代理弹幕：经 CONNECT 隧道发 JOIN、回 PONG、解析颜色和 ACTION 弹幕"] = (
            got == [{"text": "Nice shot!", "color": "#FF4655"}, {"text": "cheers"}]
            and "JOIN #imperialhal__" in received
            and "PONG :tmi.twitch.tv" in received)
    finally:
        irc.shutdown()
        px_ok.shutdown()
        px_auth.shutdown()
        px_502.shutdown()


def unavailable_and_panel_checks(out):
    dead_port = _free_port()
    dead_url = f"http://user:secretpwd@127.0.0.1:{dead_port}"
    watch_proxy.save(enabled_flag=True, address="")
    live_status.retry_twitch()
    empty_st = live_status.check_twitch(["hal"])["hal"]
    empty_play = ""
    try:
        watch_twitch.resolve("hal")
    except watch_twitch.TwitchPlayError as e:
        empty_play = str(e)

    watch_proxy.save(enabled_flag=True, address=dead_url)
    live_status.retry_twitch()
    dead_st = live_status.check_twitch(["hal"])["hal"]
    dead_play = ""
    try:
        watch_twitch.resolve("hal")
    except watch_twitch.TwitchPlayError as e:
        dead_play = str(e)
    test_res = watch_proxy.test_proxy(dead_url, timeout=2)
    out["代理不可用（未填地址 / 端口未监听）：查开播、取地址、测试代理都给明确提示且不泄露密码"] = (
        empty_st["unreachable"] is True and "代理地址" in empty_st["error"] and "代理地址" in empty_play
        and dead_st["unreachable"] is True and "代理" in dead_st["error"] and "secretpwd" not in dead_st["error"]
        and "代理" in dead_play and "secretpwd" not in dead_play
        and test_res["ok"] is False and "代理" in test_res["error"] and "secretpwd" not in test_res["error"])

    # 面板接口、设置页与看直播页集成
    watch_proxy.save(enabled_flag=False, address="")
    client = panel_app.app.test_client()
    token = panel_app.app.config["TOKEN"]

    settings_off = client.get("/settings").get_data(as_text=True)
    no_tok_save = client.post("/esports/proxy", data={"on": "1", "url": "http://127.0.0.1:7890"}).status_code
    no_tok_test = client.post("/esports/proxy/test", data={"url": "http://127.0.0.1:7890"}).status_code
    bad_save = client.post("/esports/proxy", data={"token": token, "url": "socks5://127.0.0.1:7891"},
                           headers={"X-Evo-Fetch": "1"})
    off_save = client.post("/esports/proxy", data={"token": token, "url": "http://127.0.0.1:7890"},
                           headers={"X-Evo-Fetch": "1"}).get_json()
    watch_proxy.save(enabled_flag=True, address="")
    settings_missing = client.get("/settings").get_data(as_text=True)
    # 2026-11-28 改了就存（没有看得见的"保存"按钮）、2026-12-05 文字说明越少越好：代理地址按回车 / 粘贴 / 点别处就存，
    # 结果 {ok, text} 写在那一行下面；名字下面不写说明，只在开着却没填地址时写一句
    block = settings_off.split('id="esports-proxy-name"')[1].split("</section>")[0]
    shown = re.sub(r"<noscript>.*?</noscript>", "", block, flags=re.S)
    out["设置页改了就存：代理地址没有看得见的'保存'按钮、不写说明，存的结果写在那一行下面，开着没填地址时提醒"] = (
        re.search(r'id="esports-proxy-form"[^>]*data-autosave', block) is not None
        and "data-autosave-status" in block and ">保存</button>" not in shown and "<noscript>" in block
        and "setting-desc\">" not in shown.split("</label>")[0] and "还没填代理地址" not in settings_off
        and bad_save.status_code == 400 and bad_save.get_json()["ok"] is False
        and bad_save.get_json()["text"].startswith("没保存：") and "SOCKS" in bad_save.get_json()["text"]
        and off_save["ok"] is True and off_save["text"] == "已保存，打开上面的开关才生效"
        and "还没填代理地址，Twitch 连不上" in settings_missing)
    live_status._twitch_down[0] = time.time() + 120
    good_save = client.post("/esports/proxy", data={"token": token, "on": "1", "url": dead_url},
                            headers={"X-Evo-Fetch": "1"}).get_json()
    settings_with_pwd = client.get("/settings").get_data(as_text=True)
    cleared_cooldown = live_status._twitch_down[0] == 0.0
    test_api = client.post("/esports/proxy/test", data={"token": token, "url": "socks5://127.0.0.1:1080"}).get_json()
    out["设置页与代理接口：默认关闭、校验口令、拒绝非法地址、设置页不回显密码、保存后立即清 Twitch 冷却、测试接口返回明确原因"] = (
        "直播独立代理" in settings_off and 'id="esports-proxy-url"' in settings_off and 'id="esports-proxy-test"' in settings_off
        and no_tok_save == 403 and no_tok_test == 403
        and good_save["ok"] is True and good_save["text"] == "已开启直播独立代理" and good_save["proxy"]["enabled"] is True
        and good_save["proxy"]["display"] == f"http://***@127.0.0.1:{dead_port}"
        and "secretpwd" not in json.dumps(good_save)
        and "secretpwd" not in settings_with_pwd
        and f"http://user:********@127.0.0.1:{dead_port}" in settings_with_pwd
        and cleared_cooldown
        and test_api["ok"] is False and "SOCKS" in test_api["error"])

    # 看直播页与 Twitch 弹幕分流：代理开启时改走后端 SSE，代理关闭时恢复浏览器直连 WebSocket
    folder = Path(tempfile.mkdtemp(prefix="evo-proxy-watch-", dir=storage.DB_PATH.parent.parent))
    feed_file = folder / "esports.json"
    now = datetime.now().astimezone()
    sample = {
        "version": 1,
        "updated": now.isoformat(),
        "platforms": {"twitch": True, "douyu": True, "bilibili": True, "douyin": True, "huya": True},
        "players": [{"id": "twitch-hal", "name": "ImperialHal", "team": "Falcons", "platform": "twitch", "room": "imperialhal__"}],
        "streamers": [],
        "events": [{"id": "live", "name": "ALGS", "type": "联赛", "stage": "决赛",
                    "start": (now - timedelta(hours=1)).isoformat(), "end": (now + timedelta(hours=3)).isoformat(),
                    "teams": ["Falcons"]}],
    }
    feed_file.write_text(json.dumps(sample), encoding="utf-8")

    class FakeTwitchFeed:
        def __init__(self, room):
            self.room = room
            self.closed = False

        def texts(self):
            yield [{"text": "代理弹幕 OK", "color": "#00FFAA"}]

        def close(self):
            self.closed = True

    real_url, real_feed = esports_data.URL, twitch_chat.Feed
    esports_data.URL = str(feed_file)
    esports_data.CACHE_PATH.unlink(missing_ok=True)
    panel_esports._status.update(at=0.0, found={})
    twitch_chat.Feed = FakeTwitchFeed
    try:
        watch_page_on = client.get("/esports/live/watch").get_data(as_text=True)
        watch_data_on = json.loads(watch_page_on.split('id="watch-data">')[1].split("</script>")[0])
        dm_on = client.get("/esports/danmaku/twitch-hal").get_json()
        sse = client.get(f"/esports/danmaku-feed/twitch-hal?t={token}")
        watch_proxy.save(enabled_flag=False, address="")
        dm_off = client.get("/esports/danmaku/twitch-hal").get_json()
        sse_off = client.get(f"/esports/danmaku-feed/twitch-hal?t={token}").status_code
        out["看直播页与弹幕：开代理时传脱敏代理状态并走后端 SSE 转发 Twitch 弹幕，关代理时恢复直连且转发接口 404"] = (
            watch_data_on["proxy"]["enabled"] is True
            and watch_data_on["proxy"]["display"] == f"http://***@127.0.0.1:{dead_port}"
            and "secretpwd" not in watch_page_on
            and "直播代理不可用，连不上 Twitch" in watch_page_on
            and dm_on["ok"] is True and dm_on["feed"] == f"/esports/danmaku-feed/twitch-hal?s=0&t={token}"
            and sse.status_code == 200 and '"代理弹幕 OK"' in sse.get_data(as_text=True) and '"#00FFAA"' in sse.get_data(as_text=True)
            and dm_off["ok"] is True and "feed" not in dm_off and dm_off["url"].startswith("wss://")
            and sse_off == 404)
    finally:
        esports_data.URL, twitch_chat.Feed = real_url, real_feed
        esports_data.CACHE_PATH.unlink(missing_ok=True)
        watch_proxy.save(enabled_flag=False, address="")
        live_status.retry_twitch()


def main():
    print("直播独立代理与按平台分流（配置、分流、CONNECT 隧道、Twitch 弹幕转发、不可用提示、面板）")
    db = storage.DB_PATH.parent / "watch-proxy-test.db"
    storage.connect(db).close()
    panel_app.app.config["DB"] = str(db)
    out = {}
    config_checks(out)
    routing_checks(out)
    tunnel_and_chat_checks(out)
    unavailable_and_panel_checks(out)
    return report(out)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
