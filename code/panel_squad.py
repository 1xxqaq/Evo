"""Evo 窗口的「组队」页面（组队大厅，2026-12-05 用户定的；规则见 docs/组队大厅.md，联网在 squad.py）。

页面先画出来（不联网：选项、上次填的、每个游戏账号的卡片数据），列表、我的车由页面上的脚本问下面几个接口再画；页面开着时每 15 秒刷新一次。
会联网、回个人数据（同车人的 Oopz ID）的 GET 都要带面板的口令（网址里的 t=，见 docs/面板.md「面板的安全规矩」）。
- GET  /squad/data?kind=ranked|other&t=：{ok, now, me, mine（我的车、刚发车的车、能评分的车、我的申请）, cars（等人的车）}
- GET  /squad/calendar?from=秒&to=秒&t=：日历用，这段时间里的预约车（排位和其他都有）
- POST /squad/create（data：JSON {mode, server, join, start（秒或 null）, rank, need, seat}）：建车
- POST /squad/join/车（data：JSON {seat}）：上车 / 申请
- POST /squad/leave/车、/squad/kick/车（slot）、/squad/decide/车/申请（accept 1 / 0）、/squad/withdraw/申请
- POST /squad/rate/车（slot、value 0–5）、/squad/skip/车（"不评了"，总览页的评分卡片也用）
总览页"给队友评分"的卡片（三期）：rate_cards() 读本机的 squad_rate.json，不联网。
都回 JSON，没成功 {ok: false, error: 给玩家看的话, code, offline}。

seat 里页面只交 {oopz, positions, identities, show, account, mail}：卡片数据（squad_card）在这里按选的游戏账号算，登录了、选了展示才带上；
mail 只有登录的能勾。交上去的同时记进 squad.prefs（下次自动填好）。
"""

import json
import secrets
import time

from flask import Blueprint, abort, current_app, jsonify, render_template, request, url_for

import account
import panel_messages
import squad
import squad_card
from paths import PANEL_DIR

bp = Blueprint("squad", __name__)

game_accounts = None  # panel_app 设：所有游戏账号（display_accounts，带 display_name、raw）
db = None  # panel_app 设：这次请求的数据库连接


def _legends():
    """传奇编号 → {"name": 中文名, "icon": static 里的图标（没有就 None）}。"""
    out = {}
    folder = PANEL_DIR / "static" / "legends"
    for zh, key in squad_card.LEGEND_IDS.items():
        out[key] = {"name": zh, "icon": f"legends/{key}.svg" if (folder / f"{key}.svg").is_file() else None}
    return out


LEGENDS = _legends()
RANK_FILES = ("rookie", "bronze", "silver", "gold", "platinum", "diamond", "master", "predator")  # 同 panel_app.TIER_BADGE


def _rank_icons():
    """段位编号（0 菜鸟 … 7 猎杀者）→ static 里的段位图标（没有的是 None，页面上只写字）。"""
    folder = PANEL_DIR / "static" / "ranks"
    return [f"ranks/{name}.webp" if (folder / f"{name}.webp").is_file() else None for name in RANK_FILES]


RANK_ICONS = _rank_icons()


def _accounts():
    """所有游戏账号；还没认出过玩家名（没有账号）时当成一个"全部对局"的账号（raw=None：不按名字筛）。"""
    try:
        found = list(game_accounts()) if game_accounts else []
    except Exception:  # noqa: BLE001  读数据库出错时卡片照样能建（不展示数据）
        return []
    return found or [{"id": 0, "name": "全部对局", "display_name": "全部对局", "raw": None}]


def _cards():
    """每个游戏账号的卡片数据（页面上预览、交上去用）：[{"id", "name", "card"}]。"""
    out = []
    conn = db() if db else None
    if conn is None:
        return out
    for a in _accounts():
        out.append({"id": a["id"], "name": a.get("display_name") or a["name"], "card": squad_card.build(conn, a["raw"])})
    return out


def _check_token(value):
    if not secrets.compare_digest(str(value or "").encode(), current_app.config["TOKEN"].encode()):
        abort(403)


def _fail(e):
    return jsonify({"ok": False, "error": str(e), "code": e.code, "offline": e.offline})


@bp.route("/squad")
def page():
    me = account.state()
    prefs = squad.prefs()
    accounts = _cards()
    if prefs["account"] not in {a["id"] for a in accounts}:
        prefs["account"] = accounts[0]["id"] if accounts else None
    return render_template(
        "squad.html",
        signed_in=me is not None, nickname=me["nickname"] if me else "",
        prefs=prefs, accounts=accounts, legends=LEGENDS,
        rank_icons=[url_for("static", filename=f) if f else None for f in RANK_ICONS],
        modes={k: {"label": v[0], "size": v[1]} for k, v in squad.MODES.items()},
        servers=squad.SERVERS, tiers=squad.TIERS,
        positions=squad.POSITIONS, identities=squad.IDENTITIES, colors=squad.COLORS,
        name_blocked=squad.NAME_BLOCKED, cancel_reasons=squad.CANCEL_REASONS, pigeon_reasons=squad.PIGEON_REASONS,
        oopz_link=squad.OOPZ_LINK, apply_minutes=squad.APPLY_MINUTES, max_days=squad.MAX_AHEAD_DAYS,
        slot_minutes=squad.SLOT_MINUTES, show_min=squad.SHOW_MIN,
    )


def rate_cards(now=None):
    """总览页"给队友评分"的卡片（2026-12-05 用户定的，组队大厅三期：不弹窗，发车以后总览页挂一张卡片，评完、点"不评了"或 3 天后消失）。
    读本机的 squad_rate.json（squad.pending_ratings，不联网），截止早的在前：
    [{"id", "text": "今天 21:03 发车的排位车（港服）", "until": "后天 21:03"}]"""
    if not account.token():
        return []  # 只有登录的人能评分（退出登录以后这些车评不了）
    now = time.time() if now is None else now
    out = []
    for item in squad.pending_ratings(now):
        car = item["car"] or {}
        mode = squad.MODES.get(car.get("mode"), ("组队", 3))[0]
        server = squad.servers_text(car)
        left = panel_messages.when_text((item["until"] - squad.RATE_MS) / 1000, now)  # 发车的时刻（截止往前 3 天）
        out.append({"id": item["id"], "text": f"{left} 发车的{mode}车" + (f"（{server}）" if server else ""),
                    "until": squad.when_text(item["until"], now)})
    return out


@bp.route("/squad/data")
def data():
    _check_token(request.args.get("t"))
    kind = request.args.get("kind")
    try:
        mine = squad.me()
        listed = squad.cars(kind, force=request.args.get("force") == "1")
    except squad.SquadError as e:
        return _fail(e)
    if mine.get("active"):
        squad.wake()  # 在车上 / 有申请在等：托盘马上开始每 30 秒问一次（关了页面也有提醒）
    squad.sync_ratings(mine.get("rate") or [], now=mine.get("now"))  # 总览页的评分卡片跟着变（评完、不评了的拿掉）
    return jsonify({"ok": True, "now": mine.get("now"), "me": mine.get("me"),
                    "mine": {"cars": mine.get("cars") or [], "departed": mine.get("departed") or [], "rate": mine.get("rate") or [],
                             "applications": mine.get("applications") or []},
                    "cars": listed["cars"], "signed_in": account.state() is not None})


@bp.route("/squad/calendar")
def calendar():
    _check_token(request.args.get("t"))
    try:
        start = float(request.args.get("from"))
        end = float(request.args.get("to"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "格式不对"}), 400
    try:
        listed = squad.cars("all", start=start, end=end)
    except squad.SquadError as e:
        return _fail(e)
    return jsonify({"ok": True, "now": listed["now"], "cars": listed["cars"]})


def _body():
    try:
        body = json.loads(request.form.get("data") or "{}")
    except ValueError:
        body = None
    if not isinstance(body, dict):
        abort(400)
    return body


def _seat(raw, mode):
    """页面交的 seat → 交给服务器的（按选的游戏账号算卡片），顺便记进 prefs。"""
    raw = raw if isinstance(raw, dict) else {}
    signed = account.state() is not None
    oopz = str(raw.get("oopz") or "").strip()
    positions = [p for p in squad.POSITIONS if p in (raw.get("positions") or [])]
    identities = [i for i in squad.IDENTITIES if i in (raw.get("identities") or [])]
    show = bool(raw.get("show"))
    mail = bool(raw.get("mail")) and signed
    chosen = raw.get("account")
    card = None
    if signed and show:
        found = next((a for a in _accounts() if a["id"] == chosen), None)
        if found is not None and db:
            card = squad_card.build(db(), found["raw"])
    changes = {"show": show, "mail": mail if signed else squad.prefs()["mail"]}
    if oopz.isdigit() and 5 <= len(oopz) <= 12:
        changes["oopz"] = oopz
    if isinstance(chosen, int):
        changes["account"] = chosen
    if mode == "ranked":
        changes.update(positions=positions, identities=identities)
    squad.save_prefs(**changes)
    return squad.seat(positions=positions, identities=identities, oopz=oopz, card=card, mail=mail)


@bp.route("/squad/create", methods=["POST"])
def create():
    body = _body()
    mode = body.get("mode")
    if mode not in squad.MODES:
        return jsonify({"ok": False, "error": "选一个模式"})
    start = body.get("start")
    if start is not None and not isinstance(start, (int, float)):
        return jsonify({"ok": False, "error": "开打时间不对"})
    servers = body.get("servers")
    if not isinstance(servers, list) or not servers or not all(s in squad.SERVERS for s in servers):
        return jsonify({"ok": False, "error": "选一个服务器"})
    try:
        car = squad.create(mode, servers, body.get("join"), start, _seat(body.get("seat"), mode),
                           rank=body.get("rank"), need=body.get("need"))
    except squad.SquadError as e:
        return _fail(e)
    return jsonify({"ok": True, "car": car})


@bp.route("/squad/join/<int:car_id>", methods=["POST"])
def join(car_id):
    body = _body()
    try:
        reply = squad.join(car_id, _seat(body.get("seat"), body.get("mode")))
    except squad.SquadError as e:
        return _fail(e)
    return jsonify({"ok": True, "applied": bool(reply.get("applied")), "departed": bool(reply.get("departed"))})


@bp.route("/squad/leave/<int:car_id>", methods=["POST"])
def leave(car_id):
    try:
        reply = squad.leave(car_id)
    except squad.SquadError as e:
        return _fail(e)
    return jsonify({"ok": True, "pigeon": bool(reply.get("pigeon")), "dissolved": bool(reply.get("dissolved"))})


def _int_field(name, low, high):
    try:
        value = int(request.form.get(name))
    except (TypeError, ValueError):
        abort(400)
    if not low <= value <= high:
        abort(400)
    return value


@bp.route("/squad/kick/<int:car_id>", methods=["POST"])
def kick(car_id):
    slot = _int_field("slot", 1, 3)
    try:
        squad.kick(car_id, slot)
    except squad.SquadError as e:
        return _fail(e)
    return jsonify({"ok": True})


@bp.route("/squad/decide/<int:car_id>/<int:application_id>", methods=["POST"])
def decide(car_id, application_id):
    accept = _int_field("accept", 0, 1)
    try:
        squad.decide(car_id, application_id, accept == 1)
    except squad.SquadError as e:
        return _fail(e)
    return jsonify({"ok": True})


@bp.route("/squad/withdraw/<int:application_id>", methods=["POST"])
def withdraw(application_id):
    try:
        squad.withdraw(application_id)
    except squad.SquadError as e:
        return _fail(e)
    return jsonify({"ok": True})


@bp.route("/squad/rate/<int:car_id>", methods=["POST"])
def rate(car_id):
    slot = _int_field("slot", 1, 3)
    value = _int_field("value", 0, 5)
    try:
        squad.rate(car_id, slot, value)
    except squad.SquadError as e:
        return _fail(e)
    return jsonify({"ok": True})


@bp.route("/squad/skip/<int:car_id>", methods=["POST"])
def skip(car_id):
    try:
        squad.skip_rate(car_id)
    except squad.SquadError as e:
        return _fail(e)
    squad.forget_rating(car_id)
    return jsonify({"ok": True})
