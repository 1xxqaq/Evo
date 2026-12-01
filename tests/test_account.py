"""Evo 账户（account.py）和云备份（cloud_backup.py）。不联网：账户服务器由本机的小服务器冒充
（和 server/account/worker.js 一样回答），绝不连真正的 account.evotracker.cn。

- 没登录：一个请求都不发；备份什么都不做
- 登录：发验证码、输错时说还能试几次、对了存登录钥匙（用 Windows 加密，文件里看不到钥匙）、带上设备编号和电脑名字、建议的昵称
- 登录钥匙失效（服务器回 401）：本机退出登录
- 改昵称（本机先挡掉空的、太长的）、换邮箱、在别处改了昵称打开账户页时跟着变、退出、注销
- 云备份：压缩包里是数据库和展示名；没变就不传；离上次不到 3 小时、Apex 开着都不传；带上设备编号、局数、表结构版本
- 恢复：恢复前另存这台电脑的数据库、恢复后对局和展示名都回来；坏的备份不动这台电脑的数据库；Apex 开着不能恢复
- 账户页：没登录是填邮箱登录；登录（建议的昵称）、换头像（传奇头像 + 颜色、自己的图片）、"打开 Evo 时先看"、立即备份、改昵称、退出；
  侧边栏的账户块跟着变；设置页不再有"账号"一栏

运行：python tests/test_account.py
"""

import gzip
import http.server
import io
import json
import os
import re
import tarfile
import threading
import urllib.parse
from unittest import mock

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import account
import app_settings
import cloud_backup
import game_detect
import storage

os.environ["no_proxy"] = "127.0.0.1,localhost"


class Server:
    """冒充的账户服务器（照 server/account/worker.js 的接口）。"""

    @classmethod
    def reset(cls):
        cls.calls = []          # (方法, 路径)
        cls.codes = {}          # 邮箱 → 验证码
        cls.tries = {}
        cls.accounts = {}       # 账户编号 → {id, email, nickname}
        cls.tokens = {}         # 钥匙 → 账户编号
        cls.backups = {}        # (账户, 电脑, 日期) → (字节, 头)
        cls.logins = []         # 登录请求的内容


Server.reset()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, body, raw=None):
        data = raw if raw is not None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/gzip" if raw is not None else "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _me(self):
        auth = self.headers.get("Authorization", "")
        return Server.accounts.get(Server.tokens.get(auth.removeprefix("Bearer ")))

    def _body(self):
        size = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(size) if size else b""

    def _handle(self, method):
        url = urllib.parse.urlparse(self.path)
        Server.calls.append((method, url.path))
        raw = self._body()
        body = json.loads(raw) if raw and self.headers.get("Content-Type") == "application/json" else {}
        if method == "POST" and url.path == "/v1/code":
            if "@" not in body.get("email", ""):
                return self._send(400, {"ok": False, "error": "bad_email"})
            Server.codes[body["email"].lower()] = "123456"
            return self._send(200, {"ok": True, "wait": 60})
        if method == "POST" and url.path == "/v1/login":
            Server.logins.append(body)
            email = body["email"].lower()
            if Server.codes.get(email) != body.get("code"):
                Server.tries[email] = Server.tries.get(email, 0) + 1
                return self._send(400, {"ok": False, "error": "bad_code", "left": 5 - Server.tries[email]})
            del Server.codes[email]
            found = next((a for a in Server.accounts.values() if a["email"] == email), None)
            if found is None:
                found = {"id": f"{len(Server.accounts) + 1:032x}", "email": email, "nickname": body.get("nickname") or "玩家"}
                Server.accounts[found["id"]] = found
            token = f"t{len(Server.tokens):042d}"
            Server.tokens[token] = found["id"]
            return self._send(200, {"ok": True, "token": token, "account": found})
        me = self._me()
        if me is None:
            return self._send(401, {"ok": False, "error": "signed_out"})
        if url.path == "/v1/me":
            if method == "POST":
                me["nickname"] = body["nickname"]
            return self._send(200, {"ok": True, "account": me})
        if url.path == "/v1/email/code":
            Server.codes["change:" + body["email"]] = "654321"
            return self._send(200, {"ok": True, "wait": 60})
        if url.path == "/v1/email":
            if Server.codes.get("change:" + body["email"]) != body.get("code"):
                return self._send(400, {"ok": False, "error": "bad_code", "left": 4})
            me["email"] = body["email"]
            return self._send(200, {"ok": True, "account": me})
        if url.path == "/v1/logout":
            Server.tokens = {k: v for k, v in Server.tokens.items() if v != me["id"] or k != self.headers["Authorization"][7:]}
            return self._send(200, {"ok": True})
        if url.path == "/v1/delete":
            n = sum(1 for k in Server.backups if k[0] == me["id"])
            Server.backups = {k: v for k, v in Server.backups.items() if k[0] != me["id"]}
            Server.accounts.pop(me["id"])
            Server.tokens = {k: v for k, v in Server.tokens.items() if v != me["id"]}
            return self._send(200, {"ok": True, "backups": n})
        if method == "PUT" and url.path == "/v1/backup":
            head = {k: self.headers.get(k) for k in ("X-Evo-Device", "X-Evo-Label", "X-Evo-Matches", "X-Evo-Last",
                                                    "X-Evo-Version", "X-Evo-Schema", "Content-Type")}
            Server.backups[(me["id"], head["X-Evo-Device"], "2026-12-01")] = (raw, head)
            return self._send(200, {"ok": True, "day": "2026-12-01", "size": len(raw)})
        if url.path == "/v1/backups":
            items = [{"device": d, "day": day, "label": urllib.parse.unquote(h["X-Evo-Label"]),
                      "matches": int(h["X-Evo-Matches"]), "size": len(b), "at": 1, "last": h["X-Evo-Last"],
                      "version": h["X-Evo-Version"], "schema": int(h["X-Evo-Schema"]), "mine": d == account.device_id()}
                     for (a, d, day), (b, h) in Server.backups.items() if a == me["id"]]
            return self._send(200, {"ok": True, "backups": items})
        if url.path == "/v1/backup":
            q = urllib.parse.parse_qs(url.query)
            found = Server.backups.get((me["id"], q["device"][0], q["day"][0]))
            if found is None:
                return self._send(404, {"ok": False, "error": "not_found"})
            return self._send(200, None, raw=found[0])
        return self._send(404, {"ok": False, "error": "not_found"})

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")


def add_match(conn, ended_at, name="测试玩家甲"):
    return storage.insert_match(conn, {"ended_at": ended_at, "player_name": name, "mode": "ranked", "map": "世界边缘",
                                       "legend": "恶灵", "placement": 3, "kills": 4, "damage": 1234, "rp_delta": 56,
                                       "needs_review": 0})


def count(db):
    conn = storage.connect(db)
    try:
        return conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    finally:
        conn.close()


def account_checks():
    out = {}
    out["没登录：state() 是 None，不联网"] = account.state() is None and not Server.calls
    out["没登录：备份什么都不做"] = cloud_backup.backup_now() is None and cloud_backup.due() is False and not Server.calls
    out["邮箱打码"] = account.mask("12345678@qq.com") == "1***@qq.com" and account.mask("a@b.com") == "a@b.com"

    wait = account.send_code(" Me@QQ.com ")
    out["发验证码：回再过几秒能重发"] = wait == 60 and Server.codes.get("me@qq.com") == "123456"
    try:
        account.send_code("不对")
        out["邮箱格式不对：报错"] = False
    except account.AccountError as e:
        out["邮箱格式不对：报错"] = str(e) == "邮箱格式不对" and e.code == "bad_email"
    try:
        account.login("me@qq.com", "000000", nickname="EvoPlayer")
        out["验证码不对：说还能试几次"] = False
    except account.AccountError as e:
        out["验证码不对：说还能试几次"] = str(e) == "验证码不对，还能再试 4 次" and account.state() is None

    me = account.login("me@qq.com", "123456", nickname="EvoPlayer")
    sent = Server.logins[-1]
    out["登录：带上设备编号、电脑名字、建议的昵称"] = (len(sent["device"]) == 32 and sent["device"] == account.device_id()
                                             and sent["label"] == account.device_label() and sent["nickname"] == "EvoPlayer")
    out["登录：记下账户"] = me == {"id": "1".rjust(32, "0"), "email": "me@qq.com", "nickname": "EvoPlayer"} and account.state() == me
    stored = account.STORE.read_bytes()
    out["登录钥匙用 Windows 加密存着（文件里看不到钥匙和邮箱）"] = (account.STORE.exists() and b"me@qq.com" not in stored
                                                     and account.token().encode() not in stored)

    out["改昵称：空的本机就挡掉"] = _raises(lambda: account.set_nickname("  "), "昵称不能是空的")
    out["改昵称：太长本机就挡掉"] = _raises(lambda: account.set_nickname("一" * 17), "昵称最多 16 个字")
    out["改昵称"] = account.set_nickname(" 黄指导 ")["nickname"] == "黄指导" and Server.accounts[me["id"]]["nickname"] == "黄指导"

    Server.accounts[me["id"]]["nickname"] = "在别的电脑上改的"
    out["打开账户页时向服务器核对：昵称跟着变"] = account.refresh()["nickname"] == "在别的电脑上改的"

    account.email_code("new@163.com")
    out["换邮箱：验证码不对报错"] = _raises(lambda: account.change_email("new@163.com", "000000"), "验证码不对，还能再试 4 次")
    out["换邮箱"] = account.change_email("new@163.com", "654321")["email"] == "new@163.com"

    Server.tokens.clear()  # 钥匙在别处作废了
    out["钥匙失效：refresh 返回 None、本机退出登录"] = account.refresh() is None and account.state() is None and not account.STORE.exists()

    Server.codes["new@163.com"] = "123456"
    account.login("new@163.com", "123456")
    calls = len(Server.calls)
    account.logout()
    out["退出：告诉服务器、本机删掉钥匙"] = Server.calls[calls:] == [("POST", "/v1/logout")] and account.state() is None
    return out


def _raises(action, text):
    try:
        action()
    except account.AccountError as e:
        return str(e) == text
    return False


def backup_checks():
    out = {}
    db = storage.DB_PATH
    conn = storage.connect(db)
    for i in range(3):
        add_match(conn, f"2026-11-30 2{i}:00:00")
    add_match(conn, "2026-11-30 23:30:00", name="小号的名字")
    conn.close()
    app_settings.set_value(cloud_backup.DISPLAY_NAMES_KEY, {db.name: {"2": "小号"}})
    app_settings.set_value(cloud_backup.DEFAULT_VIEW_KEY, {db.name: "recent"})

    data, info = cloud_backup.make_archive(db)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        names = sorted(tar.getnames())
        extras = json.loads(tar.extractfile("extras.json").read())
    out["压缩包：gzip，里面是 evo.db 和 extras.json"] = data[:2] == b"\x1f\x8b" and names == ["evo.db", "extras.json"]
    out["extras 里有展示名和\"打开 Evo 时先看\""] = extras == {"display_names": {"2": "小号"}, "default_view": "recent"}
    out["信息：局数、最后一局、表结构版本"] = (info["matches"] == 4 and info["last"] == "2026-11-30 23:30:00"
                                       and info["schema"] == storage.SCHEMA_VERSION)
    again, info2 = cloud_backup.make_archive(db)
    out["同一个数据库：指纹一样"] = info2["hash"] == info["hash"]

    Server.codes["me@qq.com"] = "123456"
    me = account.login("me@qq.com", "123456")
    with mock.patch.object(game_detect, "game_running", return_value=False):
        out["登录了、没传过：该传了"] = cloud_backup.due() is True
        result = cloud_backup.backup_now()
    key = (me["id"], account.device_id(), "2026-12-01")
    sent, head = Server.backups.get(key, (b"", {}))
    out["传了一份：带上设备编号、局数、表结构版本、电脑名字"] = (result == {"ok": True, "matches": 4, "size": len(data)}
                                                 and head["X-Evo-Matches"] == "4" and head["Content-Type"] == "application/gzip"
                                                 and head["X-Evo-Schema"] == str(storage.SCHEMA_VERSION)
                                                 and urllib.parse.unquote(head["X-Evo-Label"]) == account.device_label())
    out["传上去的和本机打的包一样"] = sent == data
    last = cloud_backup.last()
    out["记下上次传的"] = last["hash"] == info["hash"] and last["matches"] == 4 and last["day"] == "2026-12-01"
    calls = len(Server.calls)
    with mock.patch.object(game_detect, "game_running", return_value=False):
        out["刚传过：不到 3 小时不该传"] = cloud_backup.due() is False
        out["没变：不传"] = cloud_backup.backup_now()["skipped"] is True and len(Server.calls) == calls
    with mock.patch.object(game_detect, "game_running", return_value=True):
        app_settings.set_value(cloud_backup.LAST_KEY, {**last, "at": "2026-11-01T00:00:00"})
        out["Apex 开着：不该传"] = cloud_backup.due() is False
    with mock.patch.object(game_detect, "game_running", return_value=False):
        out["离上次超过 3 小时：该传了"] = cloud_backup.due() is True

    # 换了电脑：数据库只有 1 局，展示名没有 → 恢复
    listed = cloud_backup.list_backups()
    out["列出云端的备份"] = len(listed) == 1 and listed[0]["matches"] == 4 and listed[0]["mine"] is True
    conn = storage.connect(db)
    conn.execute("DELETE FROM matches")
    conn.commit()
    add_match(conn, "2026-12-01 10:00:00")
    conn.close()
    app_settings.set_value(cloud_backup.DISPLAY_NAMES_KEY, {})
    with mock.patch.object(game_detect, "game_running", return_value=True):
        out["Apex 开着：不能恢复"] = _raises(lambda: cloud_backup.restore(listed[0]["device"], "2026-12-01"),
                                       "Apex 开着的时候不能恢复，关掉游戏再试") and count(db) == 1
    with mock.patch.object(game_detect, "game_running", return_value=False):
        done = cloud_backup.restore(listed[0]["device"], "2026-12-01")
    out["恢复：对局回来了"] = done["matches"] == 4 and count(db) == 4
    out["恢复前另存了这台电脑的数据库（里面是原来那 1 局）"] = done["saved"].exists() and count(done["saved"]) == 1
    out["恢复：展示名、\"打开 Evo 时先看\"也回来了"] = (app_settings.get(cloud_backup.DISPLAY_NAMES_KEY) == {db.name: {"2": "小号"}}
                                            and app_settings.get(cloud_backup.DEFAULT_VIEW_KEY) == {db.name: "recent"})

    # 坏的备份：不动这台电脑的数据库
    Server.backups[(me["id"], "f" * 32, "2026-11-30")] = (gzip.compress(b"not a tar"), head)
    with mock.patch.object(game_detect, "game_running", return_value=False):
        out["坏的备份：报错，这台电脑的数据库不动"] = (_raises(lambda: cloud_backup.restore("f" * 32, "2026-11-30"),
                                                       "下载的备份打不开（坏了）") and count(db) == 4)
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            junk = b"this is not sqlite" * 100
            info = tarfile.TarInfo("evo.db")
            info.size = len(junk)
            tar.addfile(info, io.BytesIO(junk))
        Server.backups[(me["id"], "e" * 32, "2026-11-30")] = (buffer.getvalue(), head)
        out["里面不是数据库：报错，不动"] = (_raises(lambda: cloud_backup.restore("e" * 32, "2026-11-30"),
                                                "下载的备份不是 Evo 的数据库") and count(db) == 4)
        out["云端没有这份：报错"] = _raises(lambda: cloud_backup.restore("d" * 32, "2026-11-30"), "云端没有这份备份")

    deleted = account.delete_account()
    out["注销：服务器删了备份，本机退出登录"] = deleted == 3 and account.state() is None and not Server.backups
    return out


def panel_checks():
    """账户页（panel_account.py、account.html）和侧边栏的账户块。"""
    import cv2
    import numpy as np

    import panel_account
    import panel_app

    out = {}
    panel_app.app.config.update(DB=storage.DB_PATH, TESTING=True)
    token = panel_app.app.config["TOKEN"]
    client = panel_app.app.test_client()
    fetch = {"X-Evo-Fetch": "1"}

    page = client.get("/account").get_data(as_text=True)
    out["没登录：账户页是填邮箱登录，没有云备份，游戏账号照样能管"] = (
        'id="login-email"' in page and 'id="h-backup"' not in page and 'id="h-games"' in page and "还没登录" in page)
    out["没带口令不能提交"] = client.post("/account/code", data={"email": "me@qq.com"}).status_code == 403
    sent = client.post("/account/code", data={"token": token, "email": "me@qq.com"}, headers=fetch).get_json()
    out["账户页发验证码"] = sent["ok"] and sent["wait"] == 60
    wrong = client.post("/account/login", data={"token": token, "email": "me@qq.com", "code": "000000"}, headers=fetch)
    out["验证码不对：回 400 和原因"] = wrong.status_code == 400 and wrong.get_json()["text"].startswith("验证码不对")
    Server.codes["me@qq.com"] = "123456"
    done = client.post("/account/login", data={"token": token, "email": "me@qq.com", "code": "123456"}, headers=fetch)
    out["登录：建议的昵称是打得最多的游戏账号"] = done.get_json()["ok"] and Server.logins[-1]["nickname"] == "测试玩家甲"
    page = client.get("/account").get_data(as_text=True)
    out["登录了：头像、昵称、打码的邮箱、云备份、退出、注销；页面顶部说已登录"] = (
        "已登录：" in page and 'id="h-backup"' in page and 'id="av-open"' in page and "m***@qq.com" in page
        and 'id="logout-form"' in page and 'id="delete-open"' in page and 'value="测试玩家甲"' in page)
    home = client.get("/").get_data(as_text=True)
    out["侧边栏账户块：头像（昵称第一个字）和昵称"] = (
        re.search(r'class="avatar" data-avcolor="red" aria-hidden="true">测</span>', home) is not None
        and 'class="acct-chip-name">测试玩家甲<' in home)

    bad = client.post("/account/avatar", data={"token": token, "kind": "legend", "value": "nobody"}, headers=fetch)
    legend = panel_account.LEGENDS[0][0]
    client.post("/account/avatar", data={"token": token, "kind": "legend", "value": legend}, headers=fetch)
    client.post("/account/avatar", data={"token": token, "color": "blue"}, headers=fetch)
    home = client.get("/").get_data(as_text=True)
    out["换头像：传奇头像 + 蓝色，侧边栏跟着变；不认识的不收"] = (
        bad.status_code == 400 and app_settings.get(panel_account.AVATAR_KEY) == {"kind": "legend", "value": legend, "color": "blue"}
        and f'legends/{legend}.svg' in home and 'class="avatar is-legend" data-avcolor="blue"' in home)
    image = np.zeros((300, 500, 3), np.uint8)
    image[:, :] = (40, 90, 200)
    png = cv2.imencode(".png", image)[1].tobytes()
    up = client.post("/account/avatar/photo", data={"token": token, "photo": (io.BytesIO(png), "me.png")},
                     headers=fetch, content_type="multipart/form-data")
    saved = cv2.imread(str(panel_account.PHOTO_PATH))
    junk = client.post("/account/avatar/photo", data={"token": token, "photo": (io.BytesIO(b"not an image"), "x.png")},
                       headers=fetch, content_type="multipart/form-data")
    home = client.get("/").get_data(as_text=True)
    out["自己的图片：裁成 256×256 存在本机，侧边栏用它；不是图片不收"] = (
        up.get_json()["ok"] and saved is not None and saved.shape == (256, 256, 3)
        and "/account/avatar.png?v=" in home and junk.status_code == 400
        and client.get("/account/avatar.png").status_code == 200)

    conn = storage.connect()
    ids = {a["name"]: a["id"] for a in storage.accounts(conn)}
    storage.answer_name(conn, "小号的名字")
    conn.close()
    other = ids["测试玩家甲"]
    saved_view = client.post("/account/default-view", data={"token": token, "view": str(other)}, headers=fetch)
    nobody = client.post("/account/default-view", data={"token": token, "view": "999"}, headers=fetch)
    fresh = panel_app.app.test_client().get("/").get_data(as_text=True)
    out["打开 Evo 时先看：存了，新开的窗口看的就是它；不存在的游戏账号不收"] = (
        saved_view.get_json()["ok"] and nobody.status_code == 400
        and re.search(r'class="acct-chip-sub num">测试玩家甲<', fresh) is not None)
    client.post("/account/default-view", data={"token": token, "view": "recent"}, headers=fetch)

    with mock.patch.object(game_detect, "game_running", return_value=False):
        backed = client.post("/account/backup", data={"token": token}, headers=fetch).get_json()
    listed = client.get("/account/backups", headers=fetch).get_json()
    out["立即备份、列出云端的备份"] = backed["ok"] and listed["ok"] and len(listed["backups"]) >= 1
    page = client.get("/account").get_data(as_text=True)
    out["备份完：页面顶部说已备份，\"上次备份\"写着时间"] = "已备份到云端" in page and "今天 " in page

    nick = client.post("/account/nickname", data={"token": token, "nickname": "黄指导"}, headers=fetch).get_json()
    out["改昵称：改了就存（页面重新打开）"] = nick == {"ok": True, "text": "已保存：黄指导", "reload": True}

    client.post("/account/logout", data={"token": token}, headers=fetch)
    home = client.get("/").get_data(as_text=True)
    out["退出：侧边栏回到\"未登录\""] = account.state() is None and "未登录" in home and "用邮箱登录" in home
    settings = client.get("/settings").get_data(as_text=True)
    out["设置页不再有\"账号\"一栏（挪到账户页了）"] = 'id="h-accounts"' not in settings and 'class="account-block"' not in settings
    panel_account.PHOTO_PATH.unlink(missing_ok=True)
    app_settings.set_value(panel_account.AVATAR_KEY, None)
    return out


def main():
    print("Evo 账户和云备份（登录、钥匙失效、改昵称、换邮箱、退出、注销、备份、没变不传、恢复、坏的备份、账户页、侧边栏的账户块）")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = account.ACCOUNT_URL
    account.ACCOUNT_URL = f"http://127.0.0.1:{server.server_address[1]}"  # 绝不连到真正的账户服务器
    try:
        checks = {**account_checks(), **backup_checks(), **panel_checks()}
    finally:
        account.ACCOUNT_URL = url
        server.shutdown()
        account.forget()
        for key in (account.DEVICE_KEY, cloud_backup.LAST_KEY, cloud_backup.DISPLAY_NAMES_KEY, cloud_backup.DEFAULT_VIEW_KEY):
            app_settings.set_value(key, None)
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
