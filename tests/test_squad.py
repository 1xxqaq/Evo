"""组队大厅（2026-12-05 用户定的，docs/组队大厅.md）：Evo 这一边（squad.py、squad_card.py、panel_squad.py、squad_watch.py、messages.py）。
不联网：组队服务器由本机的小服务器冒充（服务器那边的测试是 node server/squad/test.mjs）。

- 两边的选项对得上：模式、服务器、段位、身份、评分颜色（server/squad/squad.js）、传奇编号（server/squad/legends.js 和
  config/legends.json）、账户服务器发组队邮件认的模式和服务器名（server/account/worker.js）、段位名和 config/ranks.json
- 联网：没登录带组队钥匙（43 位，存进设置、下次还是这把）、不带登录钥匙；登录了带 Bearer 登录钥匙、不带组队钥匙；带 Evo 版本
- 等人的车 10 秒内不重下，force 重下；建车、上车以后列表作废、叫醒托盘
- 服务器挡回来的说成给玩家看的话；登录过期时去账户服务器核对一次；连不上说连不上哪个地址；回答格式不对
- 本机记的：上次填的（只收合格的 Oopz ID、号位）、托盘取到第几条消息、要不要问（在车上 / 刚在页面上建车）、等我评分的车
- 消息的说法（每种消息、还差几个人、几个申请在等、哪天几点的什么车）
- 卡片数据：只算本赛季排位、算进场次的局；KD = 击杀 ÷（局数 − 冠军局数），"计分次数"的局不算击杀；常用传奇按次数取 3 个；段位以最近读到的为准
- 页面的接口：联网、回个人数据的 GET 要口令；POST 要口令；交给服务器的 seat（匿名不带卡片、不能勾邮件；登录了、选了展示才带卡片）；
  记住上次填的；"不评了"把总览页的卡片拿掉；服务器挡回来的原样说
- 总览页"给队友评分"的卡片（三期）：读本机记的（不联网）、截止早的在前、写哪辆车和哪天以前能评、过期的不要、没登录不挂；
  "去评分"到组队页的评分区
- 托盘：新消息都记进消息中心（同一条只记一次）；Apex 开着只响一声、不弹通知；没开弹 Windows 通知；10 分钟以前的只记不弹；
  发车了能评分的记下来；换了身份从头取（不补以前的）
消息中心本身（messages.py、消息页、铃铛）在 tests/test_messages.py。

运行：python tests/test_squad.py
"""

import http.server
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import account
import messages
import panel_app
import panel_messages
import panel_squad
import post_match
import ranks
import sounds
import squad
import squad_card
import squad_watch
import storage
import telemetry

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "T" * 43
NOW_MS = 1_765_000_000_000
CAR = {"id": 5, "mode": "ranked", "servers": ["hk"], "size": 3, "start": None, "count": 1, "state": "open",
       "members": [{"slot": 1, "name": "黄指导", "owner": True}]}
ME = {"ok": True, "now": NOW_MS, "me": {"player": "a:x", "nickname": "黄指导"}, "cars": [CAR], "departed": [],
      "rate": [], "applications": [], "active": True, "events": [], "last_event": 7}


class Handler(http.server.BaseHTTPRequestHandler):
    requests = []  # (方法, 路径, 头, JSON)
    replies = {}   # (方法, 路径) → (状态码, 回答)

    def _reply(self, status, body):
        data = (body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8"))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _handle(self, method):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else None
        self.requests.append((method, self.path, dict(self.headers), body))
        path = self.path.split("?")[0]
        default = {"ok": True}
        if method == "GET" and path == "/v1/cars":
            default = {"ok": True, "now": NOW_MS, "cars": [CAR]}
        elif method == "GET" and path == "/v1/me":
            default = dict(ME)
        elif method == "POST" and path == "/v1/cars":
            default = {"ok": True, "car": {**CAR, "id": 9}}
        elif method == "POST" and path.endswith("/join"):
            default = {"ok": True, "applied": True, "application": {"id": 3}}
        elif method == "POST" and path.endswith("/leave"):
            default = {"ok": True, "pigeon": True, "dissolved": True}
        self._reply(*self.replies.get((method, self.path), (200, default)))

    def do_GET(self):  # noqa: N802
        self._handle("GET")

    def do_POST(self):  # noqa: N802
        self._handle("POST")

    def log_message(self, *_args):
        pass


def signed_in(on):
    account.state = (lambda: {"id": "a" * 32, "email": "me@example.com", "nickname": "黄指导"}) if on else (lambda: None)
    account.token = (lambda: TOKEN) if on else (lambda: None)


def _js_object(text, name):
    """server/*.js 里 `export const NAME = { a: "x", b: "y" };` → {"a": "x", ...}（只认一行写完的）。"""
    m = re.search(rf"const {name} = \{{(.*?)\}};", text, re.S)
    return dict(re.findall(r'(\w+): "([^"]*)"', m.group(1))) if m else None


def _js_list(text, name):
    m = re.search(rf"const {name} = \[(.*?)\];", text, re.S)
    return re.findall(r'"([^"]*)"', m.group(1)) if m else None


def check_options():
    out = {}
    server = (ROOT / "server" / "squad" / "squad.js").read_text(encoding="utf-8")
    modes = re.findall(r'(\w+): \{ label: "([^"]+)", size: (\d) \}', server)
    out["模式和人数和服务器一样（server/squad/squad.js 的 MODES）"] = (
        {k: (label, int(size)) for k, label, size in modes} == squad.MODES and [k for k, _, _ in modes] == list(squad.MODES))
    out["服务器（港服、日服……）和服务器一样"] = _js_object(server, "SERVERS") == squad.SERVERS
    out["段位和服务器一样，顺序也和 config/ranks.json 一样（卡片上的段位是编号）"] = (
        _js_list(server, "TIERS") == squad.TIERS and len(ranks.TIERS) == len(squad.TIERS)
        and all(a.endswith(b) for a, b in zip(ranks.TIERS, squad.TIERS)))  # ranks 里叫"Apex 猎杀者"
    out["身份和服务器一样"] = _js_object(server, "IDENTITIES") == squad.IDENTITIES
    out["评分颜色（没来、白蓝紫金红）和服务器一样"] = _js_list(server, "COLORS") == squad.COLORS
    days = re.search(r"export const RATE_MS = (\d+) \* DAY;", server)
    out["发车后几天内能评分和服务器一样（总览页的卡片写截止时间）"] = days is not None and int(days.group(1)) * 86400 * 1000 == squad.RATE_MS
    legends = _js_list((ROOT / "server" / "squad" / "legends.js").read_text(encoding="utf-8"), "LEGENDS")
    out["服务器认的传奇编号和 config/legends.json 一样（加了新传奇两边都要加）"] = sorted(legends or []) == sorted(squad_card.LEGEND_IDS.values())
    worker = (ROOT / "server" / "account" / "worker.js").read_text(encoding="utf-8")
    out["账户服务器发组队邮件认的模式名、服务器名和这边一样"] = (
        _js_list(worker, "SQUAD_MODES") == [v[0] for v in squad.MODES.values()]
        and _js_list(worker, "SQUAD_SERVERS") == list(squad.SERVERS.values()))
    out["要响的几声都登记过，Evo 默认音效包里有这几个文件"] = all(
        name in sounds.SQUAD_SOUNDS and sounds.path(name, sounds.SQUAD_FALLBACK).is_file() for name in squad.SOUNDS.values())
    out["组队页在侧边栏里，匿名统计认得它"] = ("squad.page", "组队") in panel_app.NAV and telemetry.PAGES.get("squad.page") == "squad"
    return out


def check_network(base):
    out = {}
    signed_in(False)
    Handler.requests.clear()
    squad._list_cache.clear()
    listed = squad.cars("ranked", now=1000)
    head = Handler.requests[0][2]
    key = head.get("X-Evo-Squad-Key") or ""
    out["没登录：带 43 位组队钥匙、不带登录钥匙，问 /v1/cars?kind=ranked"] = (
        len(key) == 43 and "Authorization" not in head and Handler.requests[0][1] == "/v1/cars?kind=ranked"
        and listed["cars"][0]["id"] == 5 and listed["now"] == NOW_MS)
    out["带上 Evo 的版本号"] = head.get("User-Agent") == f"Evo/{storage.APP_VERSION}" and head.get("X-Evo-Version") == storage.APP_VERSION
    squad.cars("ranked", now=1005)
    out["10 秒内再问：不重下"] = len(Handler.requests) == 1
    squad.cars("ranked", force=True, now=1006)
    squad.cars("ranked", now=1020)
    squad.cars("bogus", now=1020)
    out["force 重下；过了 10 秒重下；认不得的种类问全部"] = [p for _, p, _, _ in Handler.requests][1:] == [
        "/v1/cars?kind=ranked", "/v1/cars?kind=ranked", "/v1/cars?kind=all"]
    squad.cars("all", start=1000, end=2000, now=1020)
    out["日历：带上开始、结束（毫秒）"] = Handler.requests[-1][1] == "/v1/cars?kind=all&from=1000000&to=2000000"
    squad.me()
    out["下次还是同一把组队钥匙（存在设置里）"] = Handler.requests[-1][2].get("X-Evo-Squad-Key") == key == squad.squad_key()

    signed_in(True)
    Handler.requests.clear()
    squad.me(since=4)
    head = Handler.requests[0][2]
    out["登录了：带 Bearer 登录钥匙、不带组队钥匙；托盘带 since"] = (
        head.get("Authorization") == f"Bearer {TOKEN}" and "X-Evo-Squad-Key" not in head and Handler.requests[0][1] == "/v1/me?since=4")
    out["身份：登录了是账户、没登录是这台电脑"] = squad.identity() == "a:" + "a" * 32

    squad.cars("ranked", now=time.time())
    before = squad.woken_at()
    time.sleep(0.02)
    Handler.requests.clear()
    car = squad.create("ranked", ["hk"], "apply", None, squad.seat([1], ["lead"], "123456"), rank=[3, 5], need=[2])
    sent = Handler.requests[0][3]
    out["建车：发对的内容（排位带段位范围、缺的号位），回服务器给的车"] = (
        Handler.requests[0][:2] == ("POST", "/v1/cars") and car["id"] == 9
        and sent == {"mode": "ranked", "servers": ["hk"], "join": "apply", "start": None, "rank": [3, 5], "need": [2],
                     "seat": {"oopz": "123456", "positions": [1], "identities": ["lead"], "mail": False}})
    out["建车以后：列表作废、叫醒托盘"] = not squad._list_cache and squad.woken_at() > before
    squad.create("pubs", ["jp", "hk"], "open", 1_765_000_800, squad.seat(oopz="12345"))
    sent = Handler.requests[-1][3]
    out["匹配车不带段位、号位；预约的时间换成毫秒；服务器可以多选（原样发）"] = (
        "rank" not in sent and "need" not in sent and sent["start"] == 1_765_000_800_000 and sent["servers"] == ["jp", "hk"])
    reply = squad.join(5, squad.seat(oopz="12345"))
    out["上车 / 申请：回服务器说的（申请了）"] = reply["applied"] and Handler.requests[-1][1] == "/v1/cars/5/join"
    squad.leave(5)
    squad.kick(5, 2)
    squad.decide(5, 3, True)
    squad.withdraw(3)
    squad.rate(5, 2, 4)
    squad.skip_rate(5)
    out["下车、踢人、同意申请、撤回、评分、不评了：发对的请求"] = [(p, b) for _, p, _, b in Handler.requests[-6:]] == [
        ("/v1/cars/5/leave", {}), ("/v1/cars/5/kick", {"slot": 2}), ("/v1/cars/5/applications/3", {"accept": True}),
        ("/v1/applications/3/withdraw", {}), ("/v1/cars/5/rate", {"slot": 2, "value": 4}), ("/v1/cars/5/rate/skip", {})]

    Handler.replies[("POST", "/v1/cars/6/join")] = (409, {"ok": False, "error": "full"})
    try:
        squad.join(6, squad.seat(oopz="12345"))
        err = None
    except squad.SquadError as e:
        err = e
    out["服务器挡回来（车满了）：说成给玩家看的话、带上代号"] = err is not None and str(err) == squad.ERRORS["full"] and err.code == "full" and not err.offline
    Handler.replies[("POST", "/v1/cars/7/join")] = (400, {"ok": False, "error": "something_new"})
    try:
        squad.join(7, {})
    except squad.SquadError as e:
        err = e
    out["认不得的代号：照原样说出来"] = "something_new" in str(err)
    refreshed = []
    old_refresh = account.refresh
    account.refresh = lambda: refreshed.append(1)
    Handler.replies[("GET", "/v1/me")] = (401, {"ok": False, "error": "signed_out"})
    try:
        squad.me()
    except squad.SquadError as e:
        err = e
    account.refresh = old_refresh
    out["登录过期：说重新登录，并去账户服务器核对一次"] = err.code == "signed_out" and "重新登录" in str(err) and refreshed == [1]
    Handler.replies[("GET", "/v1/me")] = (200, b"not json")
    try:
        squad.me()
    except squad.SquadError as e:
        err = e
    out["回答不是 JSON：说格式不对"] = "格式不对" in str(err)
    Handler.replies[("GET", "/v1/me")] = (200, {"ok": False})
    try:
        squad.me()
    except squad.SquadError as e:
        err = e
    out["回答没说 ok：说格式不对"] = "格式不对" in str(err)
    Handler.replies.clear()
    squad.URL, squad.HOST = "http://127.0.0.1:9", "127.0.0.1:9"
    try:
        squad.me()
    except squad.SquadError as e:
        err = e
    squad.URL, squad.HOST = base, base
    out["连不上：说连不上哪个地址（offline）"] = err.offline and "连不上 127.0.0.1:9" in str(err)
    return out


def check_local():
    out = {}
    out["第一次：上次填的是空的（展示数据默认开、邮件默认不勾）"] = squad.prefs() == squad.DEFAULT_PREFS
    saved = squad.save_prefs(oopz="12ab", positions=[1, 5, 3], identities=["gun", "boss"], account=2, mail=True, bogus=1)
    out["上次填的：不合格的 Oopz ID、号位、身份不记"] = saved == {
        "oopz": "", "positions": [1, 3], "identities": ["gun"], "account": 2, "show": True, "mail": True}
    out["合格的 Oopz ID 记下"] = squad.save_prefs(oopz="98765")["oopz"] == "98765"

    squad.WAKE_FILE.unlink(missing_ok=True)
    squad.save_poll_state(last_event=None, active=False, checked=time.time(), who=None)
    out["不在车上、没在页面上建车：托盘不问"] = not squad.should_poll()
    time.sleep(0.02)
    squad.wake()
    out["在页面上建了车（wake）：托盘马上问"] = squad.should_poll()
    squad.save_poll_state(checked=time.time() + 1)
    out["问过一次、已经不在车上：停"] = not squad.should_poll()
    squad.save_poll_state(active=True)
    out["还在车上：接着问"] = squad.should_poll()
    squad.POLL_FILE.write_text("坏了", encoding="utf-8")
    out["记录文件坏了：当成没问过"] = squad.poll_state() == {"last_event": None, "active": False, "checked": 0, "who": None}

    now = NOW_MS / 1000
    squad.sync_ratings([
        {"id": 1, "mode": "ranked", "until": NOW_MS + 1000, "ratings": [{"slot": 2}], "rated_all": True},
        {"id": 2, "mode": "ranked", "until": NOW_MS + 1000, "ratings": [{"slot": 2}], "skipped": True},
        {"id": 3, "mode": "pubs", "servers": ["jp"], "size": 3, "start": None, "until": NOW_MS + 5000, "ratings": [{"slot": 1}], "x": 1},
        {"id": 4, "mode": "ranked", "until": NOW_MS + 2000, "ratings": [{"slot": 3}]},
        {"id": 6, "mode": "ranked", "until": NOW_MS + 2000, "ratings": []},
        "坏的",
    ], now=now)
    pending = squad.pending_ratings(now=now)
    out["等我评分的车：评完的、不评了的、没人可评的不记，截止早的在前，只记车的摘要"] = (
        [p["id"] for p in pending] == [4, 3] and pending[1]["car"] == {"id": 3, "mode": "pubs", "servers": ["jp"], "size": 3, "start": None})
    out["过了截止时间的不算"] = [p["id"] for p in squad.pending_ratings(now=now + 3)] == [3]
    squad.add_rating({"id": 8, "mode": "duos"}, NOW_MS + 9000)
    squad.forget_rating(4)
    out["托盘收到发车记一辆、点了不评了拿掉一辆"] = [p["id"] for p in squad.pending_ratings(now=now)] == [3, 8]
    squad.sync_ratings([], now=now)
    out["服务器说没有能评的了：都拿掉"] = squad.pending_ratings(now=now) == []
    return out


def check_texts():
    out = {}
    now = datetime(2026, 12, 5, 20, 0).timestamp()
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m).timestamp() * 1000  # noqa: E731
    out["开打时间：现在就打 / 今天 / 明天 / 后天 / 几月几日"] = (
        squad.when_text(None) == "现在就打" and squad.when_text(at(5, 21), now) == "今天 21:00"
        and squad.when_text(at(6, 9, 15), now) == "明天 09:15" and squad.when_text(at(7, 21), now) == "后天 21:00"
        and squad.when_text(at(9, 21), now) == "12月9日 21:00")
    ranked = {"mode": "ranked", "servers": ["hk"], "start": at(5, 21)}
    out["哪辆车：今天 21:00 的排位车（港服）/ 现在就打的双人赛车（日服）/ 选了几个服务器的写在一起"] = (
        squad.car_text(ranked, now) == "今天 21:00 的排位车（港服）"
        and squad.car_text({"mode": "pubs", "servers": ["hk", "sg", "mars"], "start": None}, now) == "现在就打的匹配车（港服、新加坡服）"
        and squad.car_text({"mode": "pubs", "servers": "hk", "start": None}, now) == "现在就打的匹配车"
        and squad.car_text({"mode": "duos", "servers": ["jp"], "start": None}, now) == "现在就打的双人赛车（日服）"
        and squad.car_text(None) == "你的车")
    kinds = ["applied", "joined", "left", "kicked", "accepted", "rejected", "expired", "app_closed", "soon", "departed", "cancelled", "pigeon"]
    said = {k: squad.event_text({"kind": k, "car": ranked}, now) for k in kinds}
    out["每种消息都有标题和正文"] = all(s and s[0] and s[1] for s in said.values())
    out["认不得的消息：不说"] = squad.event_text({"kind": "new_thing"}, now) is None
    out["有人申请：几个在等、多久作废"] = (
        "（3 个在等）" in squad.event_text({"kind": "applied", "pending": 3, "car": ranked}, now)[1]
        and "在等" not in said["applied"][1] and "30 分钟" in said["applied"][1])
    out["开打前 15 分钟：还差几个人 / 人齐了"] = (
        "还差 1 个人" in squad.event_text({"kind": "soon", "missing": 1, "car": ranked}, now)[1] and "人齐了" in said["soon"][1])
    out["车取消了、鸽子：说清原因"] = (
        squad.CANCEL_REASONS["owner_offline"] in squad.event_text({"kind": "cancelled", "reason": "owner_offline"}, now)[1]
        and squad.PIGEON_REASONS["left_late"] in squad.event_text({"kind": "pigeon", "why": "left_late"}, now)[1])
    out["申请结束：发车了 / 取消了"] = (
        "已经发车了" in squad.event_text({"kind": "app_closed", "why": "departed"}, now)[1]
        and "取消了" in squad.event_text({"kind": "app_closed", "why": "cancelled"}, now)[1])
    out["昵称不能公开：说原因、显示成 Evo 玩家"] = "Evo 玩家" in squad.name_blocked_text("email_prefix") and "QQ" in squad.name_blocked_text("email_prefix")
    return out


def _row(**kw):
    base = {"mode": "ranked", "review_note": None, "placement": 5, "kills": 0, "damage": None, "legend": None,
            "rank_tier": None, "rank_division": None, "rank_progress": None, "ended_at": "2026-12-05 19:00:00"}
    base.update(kw)
    return base


def check_card():
    out = {}
    zh = {v: k for k, v in squad_card.LEGEND_IDS.items()}
    rows = [
        _row(placement=1, kills=3, damage=1000, legend=zh["wraith"]),
        _row(kills=5, damage=1500, legend=zh["octane"]),
        _row(kills=2, damage=500, legend=zh["wraith"], rank_tier="钻石", rank_division="II", rank_progress=350,
             ended_at="2026-12-05 19:30:00"),
        _row(kills=4, damage=None, legend=zh["bloodhound"], review_note=post_match.XP_ONLY_NOTE),
        _row(mode="pubs", placement=1, kills=20, damage=4000, legend=zh["lifeline"]),
        _row(kills=0, damage=0, legend=zh["lifeline"], review_note=post_match.QUIT_EARLY_NOTE),
    ]
    card = squad_card.card_from(rows, [])
    out["卡片：只算排位、算进场次的局（匹配、开局就退出的不算）"] = card["games"] == 4
    out["KD = 击杀 ÷（局数 − 冠军局数），'计分次数'的局不算击杀：10 ÷ 3"] = card["kd"] == 3.33
    out["场伤：有伤害的局平均"] = card["dmg"] == 1000
    out["常用传奇：按次数取 3 个，一样多按编号"] = card["legends"] == ["wraith", "bloodhound", "octane"]
    out["段位：最近读到的（钻石 II = 编号 5）"] = card["rank"] == {"tier": 5, "division": "II"}
    newer = [{"rank_tier": "大师", "rank_division": None, "read_at": "2026-12-05 20:00:00"}]
    older = [{"rank_tier": "白金", "rank_division": "I", "read_at": "2026-12-05 18:00:00"}]
    out["段位：大厅读到的更新时以大厅为准（大师不分段）"] = squad_card.card_from(rows, newer)["rank"] == {"tier": 6, "division": None}
    out["段位：大厅读到的更旧时以对局为准"] = squad_card.card_from(rows, older)["rank"] == {"tier": 5, "division": "II"}
    empty = squad_card.card_from([], [])
    out["没打过排位：都空着（不是 0）"] = empty == {"rank": None, "kd": None, "dmg": None, "legends": [], "games": 0}
    out["只赢不死：KD 不除以 0"] = squad_card.card_from([_row(placement=1, kills=6)], [])["kd"] == 6
    out["段位的说法：钻石 II / 大师"] = (
        squad_card.tier_text({"tier": 5, "division": "II"}) == "钻石 II" and squad_card.tier_text({"tier": 6, "division": None}) == "大师"
        and squad_card.tier_text(None) is None)
    return out


def check_panel():
    out = {}
    client = panel_app.app.test_client()
    token = panel_app.app.config["TOKEN"]
    signed_in(False)
    Handler.requests.clear()
    squad._list_cache.clear()
    page = client.get("/squad")
    html = page.get_data(as_text=True)
    out["组队页打开不联网，有建车按钮、选项、各个弹窗"] = (
        page.status_code == 200 and not Handler.requests and 'id="sq-new"' in html and 'id="sq-create"' in html
        and 'id="sq-join"' in html and 'id="sq-confirm"' in html and "港服" in html and "匿名玩家" in html)
    out["组队页叫'捍卫者酒馆'（2026-12-05 用户起的名字；侧边栏照旧写'组队'）"] = (
        "<title>捍卫者酒馆 · Evo</title>" in html and "<h1>捍卫者酒馆</h1>" in html)
    script = (ROOT / "panel" / "static" / "squad.js").read_text(encoding="utf-8")
    out["建车框的服务器可以多选（2026-12-05）：勾选框、默认勾港服；一个都不勾不让建；筛哪个服务器都看得到选了它的车"] = (
        '<input type="checkbox" name="server" value="hk" checked>' in html and 'type="radio" name="server"' not in html
        and 'formError(createForm, "选一个服务器")' in script and "onServer(car, filters.server)" in script
        and "onServer(c, filters.server)" in script)
    config = json.loads(re.search(r'<script type="application/json" id="sq-config">(.*?)</script>', html, re.S).group(1))
    out["页面拿到口令、选项、每个游戏账号的卡片（没认出过玩家名时当成一个账号）"] = (
        config["token"] == token and config["modes"]["duos"] == {"label": "双人赛", "size": 2} and len(config["accounts"]) == 1
        and config["accounts"][0]["card"]["games"] == 0 and config["urls"]["decide"].endswith("/0/0"))
    out["联网、回 Oopz ID 的接口要口令（别的网页不能读）"] = (
        client.get("/squad/data").status_code == 403 and client.get("/squad/calendar?from=1&to=2").status_code == 403
        and not Handler.requests)
    res = client.get(f"/squad/data?kind=ranked&t={token}").get_json()
    paths = [p for _, p, _, _ in Handler.requests]
    out["带口令：问我的车和列表，回给页面"] = (
        res["ok"] and paths == ["/v1/me", "/v1/cars?kind=ranked"] and res["mine"]["cars"][0]["id"] == 5
        and res["cars"][0]["id"] == 5 and res["mine"]["departed"] == [] and not res["signed_in"])
    cal = client.get(f"/squad/calendar?from=1000&to=2000&t={token}").get_json()
    out["日历：问这段时间的预约车"] = cal["ok"] and Handler.requests[-1][1] == "/v1/cars?kind=all&from=1000000&to=2000000"
    out["日历：时间不对回 400"] = client.get(f"/squad/calendar?from=x&to=2&t={token}").status_code == 400

    def post(url, data=None, with_token=True, **form):
        if data is not None:
            form["data"] = json.dumps(data)
        if with_token:
            form["token"] = token
        return client.post(url, data=form)

    out["改东西要口令"] = post("/squad/leave/5", with_token=False).status_code == 403 and post("/squad/skip/5", with_token=False).status_code == 403
    seat = {"oopz": "123456", "positions": [2, 9], "identities": ["gun"], "show": True, "account": 0, "mail": True}
    Handler.requests.clear()
    res = post("/squad/create", {"mode": "ranked", "servers": ["hk"], "join": "open", "start": None, "rank": [0, 7], "need": [], "seat": seat}).get_json()
    sent = Handler.requests[0][3]
    out["匿名建车：不带卡片、不能勾邮件，号位只收认得的"] = (
        res["ok"] and res["car"]["id"] == 9 and sent["seat"] == {"oopz": "123456", "positions": [2], "identities": ["gun"], "mail": False})
    out["记住上次填的（下次自动填好）"] = squad.prefs()["oopz"] == "123456" and squad.prefs()["positions"] == [2]
    out["没选模式：不发请求"] = not post("/squad/create", {"mode": "x"}).get_json()["ok"] and len(Handler.requests) == 1
    out["一个服务器都没选、认不得的服务器：不发请求，说'选一个服务器'"] = all(
        post("/squad/create", {"mode": "pubs", "servers": s, "join": "open", "start": None, "seat": seat}).get_json()
        == {"ok": False, "error": "选一个服务器"} for s in ([], ["mars"], "hk", None)) and len(Handler.requests) == 1
    out["格式不对：回 400"] = client.post("/squad/create", data={"data": "x", "token": token}).status_code == 400

    signed_in(True)
    post("/squad/join/5", {"mode": "pubs", "seat": seat})
    sent = Handler.requests[-1][3]["seat"]
    out["登录了、选了展示：带上算好的卡片；能勾邮件；匹配车不记号位"] = (
        set(sent.get("card", {})) == {"rank", "kd", "dmg", "legends", "games"} and sent["mail"] is True and squad.prefs()["mail"] is True)
    post("/squad/join/5", {"mode": "ranked", "seat": {**seat, "show": False}})
    out["选了不展示：不带卡片"] = "card" not in Handler.requests[-1][3]["seat"] and squad.prefs()["show"] is False
    res = post("/squad/leave/5").get_json()
    out["下车：回得没得鸽子"] = res == {"ok": True, "pigeon": True, "dissolved": True}
    out["踢人、评分：号位、分数不对回 400"] = (
        post("/squad/kick/5", slot="4").status_code == 400 and post("/squad/rate/5", slot="2", value="6").status_code == 400
        and post("/squad/decide/5/3", accept="2").status_code == 400)
    Handler.requests.clear()
    post("/squad/kick/5", slot="2")
    post("/squad/decide/5/3", accept="0")
    post("/squad/withdraw/3")
    post("/squad/rate/5", slot="3", value="0")
    out["踢人、拒绝、撤回、评「没来」：发对的请求"] = [(p, b) for _, p, _, b in Handler.requests] == [
        ("/v1/cars/5/kick", {"slot": 2}), ("/v1/cars/5/applications/3", {"accept": False}),
        ("/v1/applications/3/withdraw", {}), ("/v1/cars/5/rate", {"slot": 3, "value": 0})]
    squad.add_rating({"id": 5}, time.time() * 1000 + 60000)
    post("/squad/skip/5")
    out["不评了：总览页的评分卡片跟着拿掉"] = all(p["id"] != 5 for p in squad.pending_ratings())

    now = time.time()
    squad.add_rating({"id": 21, "mode": "ranked", "servers": ["hk"], "size": 3, "start": None}, (now - 3600) * 1000 + squad.RATE_MS)
    squad.add_rating({"id": 22, "mode": "duos", "servers": ["jp"], "size": 2, "start": None}, (now - 26 * 3600) * 1000 + squad.RATE_MS)
    squad.add_rating({"id": 23, "mode": "pubs", "servers": ["hk"], "size": 3, "start": None}, (now - 10) * 1000)
    cards = panel_squad.rate_cards(now)
    out["总览页的评分卡片：截止早的在前；写哪天几点发车的什么车、哪天以前能评；过了 3 天的不要"] = (
        [c["id"] for c in cards] == [22, 21]
        and cards[1]["text"] == f"{panel_messages.when_text(now - 3600, now)} 发车的排位车（港服）"
        and cards[0]["text"].endswith("发车的双人赛车（日服）")
        and cards[1]["until"] == squad.when_text((now - 3600) * 1000 + squad.RATE_MS, now))
    Handler.requests.clear()
    home = client.get("/").get_data(as_text=True)
    card = re.search(r'<section class="card sq-rate-card".*?</section>', home, re.S)
    card = card.group(0) if card else ""
    out["总览页挂'给队友评分'的卡片（不联网，没有对局也挂）：一辆车一行，'不评了'和'去评分'（到组队页的评分区）"] = (
        not Handler.requests and card.count("data-sq-rate-row") == 2 and 'aria-labelledby="h-sq-rate-card"' in card
        and 'data-sq-skip="22"' in card and 'href="/squad#sq-rate">去评分</a>' in card and "以前能评" in card)
    script = (ROOT / "panel" / "static" / "squad.js").read_text(encoding="utf-8")
    out["从卡片点'去评分'：组队页读到数据以后滚到评分区"] = (
        'location.hash === "#sq-rate"' in script and 'id="h-sq-rate" tabindex="-1"' in client.get("/squad").get_data(as_text=True))
    signed_in(False)
    out["没登录（退出了）：不挂评分卡片（只有登录的人能评）"] = (
        panel_squad.rate_cards(now) == [] and "sq-rate-card" not in client.get("/").get_data(as_text=True))
    signed_in(True)
    for i in (21, 22, 23):
        squad.forget_rating(i)
    Handler.replies[("POST", "/v1/cars/6/join")] = (409, {"ok": False, "error": "conflict"})
    res = post("/squad/join/6", {"mode": "ranked", "seat": seat}).get_json()
    Handler.replies.clear()
    out["服务器挡回来：原样说给玩家"] = res == {"ok": False, "error": squad.ERRORS["conflict"], "code": "conflict", "offline": False}
    signed_in(False)
    return out


def check_watch():
    out = {}
    played, shown = [], []
    sounds._output = played.append
    notify = lambda body, title: shown.append((title, body))  # noqa: E731
    now = time.time()
    car = {"id": 11, "mode": "ranked", "servers": ["hk"], "start": None}
    events = [
        {"id": 1, "kind": "applied", "car": car, "at": now * 1000},
        {"id": 2, "kind": "joined", "car": car, "at": now * 1000},
        {"id": 3, "kind": "new_thing", "at": now * 1000},
    ]
    got = squad_watch.handle(events, notify, lambda: True, now=now, who="d")
    out["打游戏时：有人申请只响一声（不弹通知），有人上车不响"] = (
        [g[2] for g in got] == ["sound", "message"] and played == ["squad_apply"] and shown == [])
    rows = messages.recent(kind="squad")
    out["新消息都记进消息中心（认不得的不记），点了去组队页"] = (
        [r["title"] for r in rows] == ["有人上车了", "有人申请上车"] and all(r["link"] == "/squad" for r in rows) and messages.unread() == 2)
    squad_watch.handle(events, notify, lambda: True, now=now, who="d")
    out["同一条消息只记一次"] = len(messages.recent(kind="squad")) == 2
    played.clear()
    got = squad_watch.handle([{"id": 4, "kind": "soon", "car": car, "missing": 1, "at": now * 1000}], notify, lambda: False, now=now, who="d")
    out["没打游戏：弹 Windows 通知（标题带'Evo 组队'），不响"] = (
        got[0][2] == "notify" and shown and shown[0][0] == "Evo 组队：15 分钟后开打" and "还差 1 个人" in shown[0][1] and not played)
    shown.clear()
    got = squad_watch.handle([{"id": 5, "kind": "accepted", "car": car, "at": (now - 3600) * 1000}], notify, lambda: False, now=now, who="d")
    out["Evo 关着时来的（1 小时前的）：只记进消息中心，不弹"] = got[0][2] == "message" and not shown and len(messages.recent(kind="squad")) == 4
    squad_watch.handle([{"id": 6, "kind": "departed", "rate": True, "car": car, "at": now * 1000}], notify, lambda: True, now=now, who="d")
    rating = [p for p in squad.pending_ratings(now=now) if p["id"] == 11]
    out["发车了能评分：记下来（总览页挂卡片，3 天内）、响发车那一声"] = (
        rating and abs(rating[0]["until"] - (now * 1000 + 3 * 86400 * 1000)) < 1000 and played == ["squad_go"])
    sounds._output = None

    asked = []
    reply = {"ok": True, "events": [], "last_event": 40, "active": True}
    old_me = squad.me
    squad.me = lambda since=None: (asked.append(since), reply)[1]
    signed_in(False)
    squad.save_poll_state(last_event=None, active=False, checked=0, who=None)
    squad_watch.poll_once(notify, lambda: False)
    state = squad.poll_state()
    out["第一次问：不补以前的消息，从最新的一条开始记"] = asked == [None] and state["last_event"] == 40 and state["active"] and state["who"] == "d"
    reply = {"ok": True, "events": [{"id": 41, "kind": "rejected", "car": car, "at": time.time() * 1000}], "active": False}
    squad_watch.poll_once(notify, lambda: False)
    state = squad.poll_state()
    out["之后带上取到哪了；新消息弹通知；不在车上了记下来（下次不问）"] = (
        asked[-1] == 40 and state["last_event"] == 41 and not state["active"] and shown[-1][0] == "Evo 组队：申请没通过")
    signed_in(True)
    squad_watch.poll_once(notify, lambda: False)
    out["登录了换了身份：从头取（不带 since）"] = asked[-1] is None and squad.poll_state()["who"] == "a:" + "a" * 32
    squad.me = lambda since=None: (_ for _ in ()).throw(squad.SquadError("连不上", offline=True))
    problem = squad_watch.poll_once(notify, lambda: False)
    out["连不上：说一句（写日志用），下次照样问"] = "连不上" in (problem or "") and squad.poll_state()["who"] == "a:" + "a" * 32
    squad.me = old_me
    signed_in(False)
    return out


def main():
    print("组队大厅：两边的选项、联网、本机记的、消息的说法、卡片数据、页面的接口、托盘提醒")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    old = (squad.URL, squad.HOST, account.state, account.token)
    squad.URL, squad.HOST = base, base
    db = storage.DB_PATH.parent / "squad-test.db"
    storage.connect(db).close()
    panel_app.app.config["DB"] = str(db)
    out = {}
    try:
        for part in (check_options, lambda: check_network(base), check_local, check_texts, check_card, check_panel, check_watch):
            out.update(part())
        return report(out)
    finally:
        squad.URL, squad.HOST, account.state, account.token = old
        sounds._output = None
        server.shutdown()


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
