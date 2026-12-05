"""组队大厅（2026-12-05 用户定的，规则见 docs/组队大厅.md）：联网、本机记的东西、消息的说法。

- 服务器：https://squad.evotracker.cn（server/squad，接口、限制见那里的 squad.js）。走香港备用线路（net_route）
- 认人：登录了 Evo 账户就带账户的登录钥匙（account.token()）；没登录带组队钥匙（第一次用时随机生成，存在 settings.json 的
  squad_key；服务器只存它的 SHA-256）。登录 / 退出登录会换一个身份（页面上提示先下车）
- 本机记的（settings.json 的 squad_prefs）：上次填的 Oopz ID、号位、身份、展示哪个游戏账号、展示不展示数据、勾没勾"也发到我的邮箱"
  （第一次默认不勾），下次建车、上车时自动填好
- 什么时候联网：打开组队页时（面板进程，panel_squad.py；页面开着时每 15 秒刷新一次）；托盘里只有在车上、或者有申请在等时
  每 30 秒问一次新消息（squad_watch.py）。玩家在页面上建车、上车、申请以后（wake）托盘马上开始问
- 托盘记的（数据文件夹的 data/squad_poll.json）：取到第几条消息了（last_event）、上次问的时候还在不在车上（active）

自己试：python code/squad.py → 打印线上等人的车（EVO_SQUAD_URL 可以换成本机的测试服务器）
"""

import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import account
import app_settings
import net_route
import storage
from paths import DB_DIR

URL = os.environ.get("EVO_SQUAD_URL", "https://squad.evotracker.cn").rstrip("/")
HOST = urllib.parse.urlparse(URL).netloc or URL
TIMEOUT = 15
MAX_REPLY = 2 * 1024 * 1024
KEY_SETTING = "squad_key"
PREFS_SETTING = "squad_prefs"
POLL_FILE = DB_DIR / "squad_poll.json"
RATE_FILE = DB_DIR / "squad_rate.json"  # 等我评分的车（总览页的卡片看这个，不联网）
WAKE_FILE = DB_DIR / "squad_wake"
LIST_CACHE_SECONDS = 10
OOPZ_LINK = "https://oopz.cn/i/iBXsvV"  # Evo 的 Oopz 频道（和总览页"关注我"的一样）

# 和服务器一样的选项（server/squad/squad.js 的 MODES、SERVERS、TIERS、IDENTITIES、COLORS；tests/test_squad.py 查两边对不对得上）
MODES = {"ranked": ("排位", 3), "pubs": ("匹配", 3), "duos": ("双人赛", 2), "wildcard": ("外卡", 3), "fun": ("娱乐", 3)}
SERVERS = {"hk": "港服", "sg": "新加坡服", "jp": "日服", "eu": "欧服", "use": "美东服", "usw": "美西服"}
TIERS = ["菜鸟", "青铜", "白银", "黄金", "白金", "钻石", "大师", "猎杀者"]
POSITIONS = {1: "一号位", 2: "二号位", 3: "三号位"}
IDENTITIES = {"lead": "指挥", "gun": "枪男", "rookie": "新手", "fun": "娱乐"}
COLORS = ["没来", "白", "蓝", "紫", "金", "红"]
SLOT_MINUTES = 15
RATE_MS = 3 * 24 * 3600 * 1000  # 发车后 3 天内能评分（和 server/squad/squad.js 的 RATE_MS 一样）
MAX_AHEAD_DAYS = 7
APPLY_MINUTES = 30
SHOW_MIN = 3

ERRORS = {
    "bad_request": "服务器没看懂（Evo 可能太旧了，更新一下再试）",
    "no_identity": "服务器没看懂（Evo 可能太旧了，更新一下再试）",
    "bad_oopz": "Oopz ID 只能是 5–12 位数字",
    "bad_card": "卡片上的数据格式不对（Evo 可能太旧了，更新一下再试）",
    "bad_time": "开打时间要是 15 分钟整",
    "too_soon": "开打时间要在现在以后",
    "too_far": f"最多只能约 {MAX_AHEAD_DAYS} 天以内的车",
    "conflict": "和你在的另一辆车时间撞了（两辆车开打时间要相差 1 小时以上）",
    "too_many": "最多同时在 5 辆车上",
    "too_many_owned": "自己建的车最多 3 辆，先取消一辆",
    "too_many_pending": "最多同时申请 5 辆车，先撤回一个",
    "banned": "你暂时不能使用组队大厅",
    "too_fast": "点得太快了，过一分钟再试",
    "not_found": "这辆车已经没有了",
    "closed": "这辆车已经发车或取消了",
    "already_in": "你已经在这辆车上了",
    "already_applied": "已经申请过了，等车主处理",
    "blocked_car": "你不能再上这辆车了（被拒绝过、申请作废过或被请下过车）",
    "full": "车已经满了",
    "not_in": "你不在这辆车上",
    "not_owner": "只有车主能这样做",
    "bad_target": "找不到这个人",
    "not_pending": "这个申请已经处理过了",
    "applicant_busy": "对方现在在别的车上（时间撞了），同意不了",
    "need_login": "登录 Evo 账户以后才能评分",
    "rate_closed": "评分已经截止了（发车后 3 天内能评）",
    "signed_out": "登录过期了，重新登录 Evo 账户再试",
    "account_unavailable": "账户服务器暂时连不上，过一会儿再试",
    "server_error": "组队服务器出错了，过一会儿再试",
    "method_not_allowed": "服务器没看懂（Evo 可能太旧了，更新一下再试）",
}
NAME_BLOCKED = {  # 昵称不能公开的理由（同启动项分享）
    "email_prefix": "你的昵称和邮箱 @ 前面那段一样（QQ 邮箱就是 QQ 号），不能公开",
    "empty": "你还没有昵称",
    "words": "你的昵称里有不允许公开的词",
    "link": "你的昵称里有网址",
    "contact": "你的昵称像联系方式（很长的一串数字）",
}
CANCEL_REASONS = {
    "dissolved": "车主解散了这辆车",
    "owner_cancel": "车主取消了这辆车",
    "not_full": "到点人没凑齐，自动取消了",
    "owner_offline": "车主的 Evo 关了，自动取消了",
    "expired": "挂了 1 小时没凑齐，自动取消了",
    "account_deleted": "车主注销了账户，车取消了",
}
PIGEON_REASONS = {
    "dissolved": "车上有人时解散了车（离开打不到 2 小时）",
    "left_late": "开打前 15 分钟以内下了车",
    "no_show": "队友都说你没来",
}
SOUNDS = {"applied": "squad_apply", "soon": "squad_soon", "departed": "squad_go", "accepted": "squad_go"}  # 打游戏时播哪一声

_list_cache = {}


class SquadError(Exception):
    """没成功（说的是给玩家看的原因）。offline：连不上服务器；code：服务器回的代号。"""

    def __init__(self, text, code=None, offline=False, extra=None):
        super().__init__(text)
        self.code = code
        self.offline = offline
        self.extra = extra or {}


# ---------- 本机记的 ----------

def squad_key():
    """匿名玩家的组队钥匙（43 位）：没有就生成一把存进 settings.json。"""
    key = app_settings.get(KEY_SETTING)
    if isinstance(key, str) and len(key) == 43:
        return key
    key = secrets.token_urlsafe(32)
    app_settings.set_value(KEY_SETTING, key)
    return key


DEFAULT_PREFS = {"oopz": "", "positions": [], "identities": [], "account": None, "show": True, "mail": False}


def prefs():
    """上次填的：{oopz, positions, identities, account（展示哪个游戏账号的编号）, show（展示数据）, mail（也发到邮箱）}。"""
    saved = app_settings.get(PREFS_SETTING)
    saved = saved if isinstance(saved, dict) else {}
    out = dict(DEFAULT_PREFS)
    if isinstance(saved.get("oopz"), str) and saved["oopz"].isdigit() and 5 <= len(saved["oopz"]) <= 12:
        out["oopz"] = saved["oopz"]
    out["positions"] = [p for p in POSITIONS if p in (saved.get("positions") or [])]
    out["identities"] = [i for i in IDENTITIES if i in (saved.get("identities") or [])]
    if isinstance(saved.get("account"), int):
        out["account"] = saved["account"]
    for key in ("show", "mail"):
        if isinstance(saved.get(key), bool):
            out[key] = saved[key]
    return out


def save_prefs(**changes):
    now = prefs()
    now.update({k: v for k, v in changes.items() if k in DEFAULT_PREFS})
    app_settings.set_value(PREFS_SETTING, now)
    return prefs()


def _read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def poll_state():
    """托盘记的：{"last_event": 取到第几条消息（还没取过是 None）, "active": 上次问的时候还在不在车上, "checked": 什么时候问的}。"""
    data = _read_json(POLL_FILE)
    last = data.get("last_event")
    return {"last_event": last if isinstance(last, int) else None, "active": bool(data.get("active")),
            "checked": data.get("checked") if isinstance(data.get("checked"), (int, float)) else 0,
            "who": data.get("who") if isinstance(data.get("who"), str) else None}


def save_poll_state(**changes):
    data = poll_state()
    data.update(changes)
    _write_json(POLL_FILE, data)


def wake():
    """玩家在页面上建了车、上了车、申请了（面板调）：叫托盘马上开始每 30 秒问一次。"""
    try:
        WAKE_FILE.parent.mkdir(parents=True, exist_ok=True)
        WAKE_FILE.write_text(str(time.time()), encoding="utf-8")
    except OSError:
        pass


def woken_at():
    try:
        return WAKE_FILE.stat().st_mtime
    except OSError:
        return 0


def should_poll():
    """托盘要不要问：上次问的时候还在车上 / 有申请在等，或者之后玩家在页面上又建车、上车、申请了。"""
    state = poll_state()
    return state["active"] or woken_at() > state["checked"]


def pending_ratings(now=None):
    """等我评分的车（总览页的卡片用，不联网）：[{"id", "car": 车的摘要, "until": 截止（毫秒）}]，截止早的在前。"""
    now_ms = (time.time() if now is None else now) * 1000
    cars = _read_json(RATE_FILE).get("cars")
    cars = cars if isinstance(cars, dict) else {}
    out = []
    for key, item in cars.items():
        if isinstance(item, dict) and isinstance(item.get("until"), (int, float)) and item["until"] > now_ms and key.isdigit():
            out.append({"id": int(key), "car": item.get("car") if isinstance(item.get("car"), dict) else None, "until": item["until"]})
    return sorted(out, key=lambda x: x["until"])


def _save_ratings(cars):
    _write_json(RATE_FILE, {"cars": cars})


def add_rating(car, until):
    """发车了、能评分（托盘收到 departed 消息时）：记下来，总览页挂一张卡片。"""
    if not isinstance(car, dict) or not isinstance(car.get("id"), int):
        return
    cars = _read_json(RATE_FILE).get("cars")
    cars = cars if isinstance(cars, dict) else {}
    cars[str(car["id"])] = {"car": car, "until": until}
    _save_ratings(cars)


def forget_rating(car_id):
    cars = _read_json(RATE_FILE).get("cars")
    cars = cars if isinstance(cars, dict) else {}
    if cars.pop(str(int(car_id)), None) is not None:
        _save_ratings(cars)


def sync_ratings(rate_list, now=None):
    """组队页读到的"能评分的车"（服务器说的为准）：没评完、没点"不评了"的记下，评完的、不评的、过期的拿掉。"""
    keep = {}
    for c in rate_list:
        if not isinstance(c, dict) or not isinstance(c.get("id"), int):
            continue
        if c.get("skipped") or c.get("rated_all") or not c.get("ratings"):
            continue
        summary = {k: c.get(k) for k in ("id", "mode", "servers", "size", "start")}
        keep[str(c["id"])] = {"car": summary, "until": c.get("until")}
    if keep != (_read_json(RATE_FILE).get("cars") or {}):
        _save_ratings(keep)


def identity():
    """现在用哪个身份：登录了是 "a"（账户），没登录是 "d"（这台电脑的组队钥匙）。换了身份，托盘从头取消息。"""
    return "a:" + (account.state() or {}).get("id", "") if account.token() else "d"


# ---------- 联网 ----------

def _explain(reply, status):
    code = reply.get("error")
    return ERRORS.get(code) or f"服务器拒绝了（{code or status}）", code


def _call(method, path, body=None):
    head = {"Accept": "application/json", "User-Agent": f"Evo/{storage.APP_VERSION}", "X-Evo-Version": storage.APP_VERSION}
    key = account.token()
    if key:
        head["Authorization"] = f"Bearer {key}"
    else:
        head["X-Evo-Squad-Key"] = squad_key()
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        head["Content-Type"] = "application/json"
    request = urllib.request.Request(URL + path, data=data, method=method, headers=head)
    try:
        with net_route.urlopen(request, timeout=TIMEOUT) as response:
            reply = json.loads(response.read(MAX_REPLY).decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            reply = json.loads(e.read(MAX_REPLY).decode("utf-8"))
        except (OSError, ValueError):
            reply = {}
        reply = reply if isinstance(reply, dict) else {}
        text, code = _explain(reply, e.code)
        if code == "signed_out":
            account.refresh()  # 账户服务器说钥匙不对：再直接问一次账户服务器，真的失效了本机退出登录（account.call 里删）
        raise SquadError(text, code=code, extra=reply) from e
    except OSError as e:
        raise SquadError(f"连不上 {HOST}（{net_route.describe(e)}）", offline=True) from e
    except ValueError as e:
        raise SquadError("服务器的回答格式不对") from e
    if not isinstance(reply, dict) or not reply.get("ok"):
        raise SquadError("服务器的回答格式不对")
    return reply


def cars(kind="all", start=None, end=None, force=False, now=None):
    """等人的车（公开的列表，没有 Oopz ID）。kind：ranked / other / all；start、end（秒）只要这段时间里的预约车（日历用）。
    LIST_CACHE_SECONDS 秒内不重下。返回 {"now": 服务器的时间（毫秒）, "cars": [...]}。"""
    kind = kind if kind in ("ranked", "other") else "all"
    query = {"kind": kind}
    if start is not None:
        query["from"] = int(start * 1000)
    if end is not None:
        query["to"] = int(end * 1000)
    path = "/v1/cars?" + urllib.parse.urlencode(query)
    now = time.time() if now is None else now
    hit = _list_cache.get(path)
    if hit and not force and now - hit[0] < LIST_CACHE_SECONDS:
        return hit[1]
    reply = _call("GET", path)
    out = {"now": reply.get("now"), "cars": reply.get("cars") if isinstance(reply.get("cars"), list) else []}
    _list_cache[path] = (now, out)
    return out


def me(since=None):
    """我的车、能评分的车、我的申请；since（消息编号）以后的新消息。页面不带 since（消息留给托盘取）。"""
    return _call("GET", "/v1/me" + (f"?since={int(since)}" if since is not None else ""))


def _changed():
    _list_cache.clear()
    wake()


def create(mode, servers, join, start, seat, rank=None, need=None):
    """建一辆车。servers：选的服务器（可以多选，至少一个）；start：开打时间（秒，15 分钟整），None 是现在就打。返回服务器回的车。"""
    body = {"mode": mode, "servers": list(servers), "join": join, "start": None if start is None else int(start * 1000), "seat": seat}
    if mode == "ranked":
        body["rank"] = list(rank) if rank else [0, len(TIERS) - 1]
        body["need"] = list(need or [])
    reply = _call("POST", "/v1/cars", body)
    _changed()
    return reply.get("car")


def join(car_id, seat):
    """上车（自由加入）或申请（申请制）：{"applied", "slot", "departed", "application"}。"""
    reply = _call("POST", f"/v1/cars/{int(car_id)}/join", {"seat": seat})
    _changed()
    return reply


def leave(car_id):
    """下车（车主下车 = 解散）：{"pigeon": 得没得鸽子, "dissolved"}。"""
    reply = _call("POST", f"/v1/cars/{int(car_id)}/leave", {})
    _changed()
    return reply


def kick(car_id, slot):
    _call("POST", f"/v1/cars/{int(car_id)}/kick", {"slot": int(slot)})
    _changed()


def decide(car_id, application_id, accept):
    reply = _call("POST", f"/v1/cars/{int(car_id)}/applications/{int(application_id)}", {"accept": bool(accept)})
    _changed()
    return reply


def withdraw(application_id):
    _call("POST", f"/v1/applications/{int(application_id)}/withdraw", {})
    _changed()


def rate(car_id, slot, value):
    """给队友评分：value 1 白 … 5 红，0 没来。"""
    _call("POST", f"/v1/cars/{int(car_id)}/rate", {"slot": int(slot), "value": int(value)})


def skip_rate(car_id):
    _call("POST", f"/v1/cars/{int(car_id)}/rate/skip", {})


def seat(positions=None, identities=None, oopz=None, card=None, mail=False):
    """上车 / 建车时交的那一份。card：squad_card.build 算好的（登录了、选了展示才有）。"""
    out = {"oopz": str(oopz or "").strip(), "positions": list(positions or []), "identities": list(identities or []),
           "mail": bool(mail)}
    if card is not None:
        out["card"] = card
    return out


# ---------- 说法 ----------

def when_text(start_ms, now=None):
    """开打时间的说法：现在就打 / 今天 21:00 / 明天 21:00 / 12月8日 21:00（电脑上的时间）。"""
    if start_ms is None:
        return "现在就打"
    when = datetime.fromtimestamp(start_ms / 1000)
    today = datetime.fromtimestamp(now if now is not None else time.time()).date()
    days = (when.date() - today).days
    day = {0: "今天", 1: "明天", 2: "后天"}.get(days, f"{when.month}月{when.day}日")
    return f"{day} {when:%H:%M}"


def servers_text(car):
    """车选的服务器（可以多选，2026-12-05）："港服、新加坡服"；认不得的不写，一个都没有回空字符串。"""
    keys = car.get("servers") if isinstance(car, dict) else None
    keys = keys if isinstance(keys, list) else []
    return "、".join(SERVERS[k] for k in keys if k in SERVERS)


def car_text(car, now=None):
    """消息里说哪辆车："今天 21:00 的排位车（港服）" / "现在就打的匹配车（港服、新加坡服）"。"""
    if not isinstance(car, dict):
        return "你的车"
    mode = MODES.get(car.get("mode"), ("组队", 3))[0]
    server = servers_text(car)
    start = car.get("start")
    when = when_text(start, now) + " 的" if start is not None else "现在就打的"
    return f"{when}{mode}车" + (f"（{server}）" if server else "")


def event_text(event, now=None):
    """服务器给的一条消息 → (标题, 正文)。认不得的种类返回 None。"""
    kind = event.get("kind")
    car = car_text(event.get("car"), now)
    if kind == "applied":
        n = event.get("pending") or 1
        return "有人申请上车", f"{car}有人申请上车" + (f"（{n} 个在等）" if n > 1 else "") + f"。打开 Evo 的组队页处理，{APPLY_MINUTES} 分钟没处理会作废"
    if kind == "joined":
        return "有人上车了", f"{car}来了一位新队友"
    if kind == "left":
        return "有人下车了", f"{car}有人下车了"
    if kind == "kicked":
        return "你被请下车了", f"车主把你请下了{car}"
    if kind == "accepted":
        return "申请通过了", f"车主同意了你的申请，你上了{car}。去组队页看队友的 Oopz ID"
    if kind == "rejected":
        return "申请没通过", f"{car}的车主没有同意你的申请"
    if kind == "expired":
        return "申请作废了", f"{car}的车主 {APPLY_MINUTES} 分钟没处理，申请作废了"
    if kind == "app_closed":
        return "申请结束了", f"{car}" + ("已经发车了" if event.get("why") == "departed" else "取消了") + "，你的申请结束了"
    if kind == "soon":
        missing = event.get("missing") or 0
        return "15 分钟后开打", f"{car}15 分钟后开打" + (f"，还差 {missing} 个人，人不齐到点会自动取消" if missing else "，人齐了")
    if kind == "departed":
        return "发车了！", f"{car}人齐了，去 Oopz 找队友（组队页有大家的 Oopz ID）"
    if kind == "cancelled":
        return "车取消了", f"{car}：{CANCEL_REASONS.get(event.get('reason'), '车取消了')}"
    if kind == "pigeon":
        return "你得了一只鸽子", f"{car}：{PIGEON_REASONS.get(event.get('why'), '爽约了')}"
    return None


def name_blocked_text(reason):
    return NAME_BLOCKED.get(reason, "你的昵称不能公开") + "，组队大厅里显示成\"Evo 玩家\"。去账户页改个昵称"


if __name__ == "__main__":
    data = cars(force=True)
    for c in data["cars"]:
        names = "、".join(m.get("name") or ("匿名玩家" if m.get("anon") else "Evo 玩家") for m in c.get("members", []))
        print(f"#{c['id']} {car_text(c)} {c.get('count')}/{c.get('size')} {names}")
    if not data["cars"]:
        print("现在没有等人的车")
