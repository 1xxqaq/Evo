"""Evo 窗口的「工具」页面（2026-12-02 用户定的：一个长期的百宝箱；侧边栏在"电竞"下面）：一页卡片，点一张进那个工具。

- /tools（tools.html）：卡片墙，每个工具一张（图标、名字、一句话），清单是下面的 TOOLS。以后加工具就往里加一张
- /tools/launch-options（tools_launch.html）：Apex 启动项，像买菜一样点想要的，下面的框里拼好一整行、一键复制
  （清单在 launch_options.py；只生成文字，不替玩家改 Steam / EA App，也不读游戏的任何文件）。
  上面两栏「自己配」「抄作业」：抄作业是玩家分享的方案（2026-12-02 用户定的，联网在 community.py），页面上的脚本问下面几个接口：
  - GET  /tools/launch-options/presets?sort=hot|new&force=1：{ok, presets, me}（me：登录了才有，我分享的、我投过的、昵称能不能公开）
  - POST /tools/launch-options/presets（name、signed、items 是 JSON）：分享现在选的
  - POST /tools/launch-options/presets/编号/vote（value 1 / -1 / 0）、/tools/launch-options/presets/编号/delete
  都回 JSON，没成功 {ok: false, error: 给玩家看的话, offline}
子页上侧边栏的"工具"照样是选中的（_side.html）。规则见 docs/面板.md"工具页"。
"""

import json

from flask import Blueprint, jsonify, render_template, request, url_for

import account
import community
import launch_options
import steam_nicknames

bp = Blueprint("tools", __name__)
# 工具页的卡片：(页面, 名字, 一句话, 图标)。图标是 24×24 的线条画（和侧边栏一样 stroke 2），写在 tools.html 的 tool_icons 里
TOOLS = (
    ("tools.launch", "启动项", "点选想要的 Apex 启动项，拼成一行，一键复制到 Steam 或 EA App；也能抄别的玩家分享的方案", "launch"),
    ("tools.apex_settings", "游戏设置方案", "预览准星和激光颜色，整理画面、操控和音频设置，保存或导入方案", "settings"),
    ("tools.apex_help", "语音包与启动排查", "在 Steam 或 EA App 下载配音，排查游戏打不开、闪退和设置没生效", "help"),
)


@bp.route("/tools")
def page():
    return render_template("tools.html", tools=TOOLS)


@bp.route("/tools/apex-settings")
def apex_settings():
    return render_template("tools_apex_settings.html")


@bp.post("/tools/apex-settings/steam-nicknames")
def steam_names():
    try:
        names = steam_nicknames.read()
    except (OSError, ValueError):
        result = {"error": "暂时无法读取本机 Steam 昵称"}
    else:
        result = {"error": "没找到本机 Steam 的登录列表"} if names is None else {"names": names}
    response = jsonify(result)
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/tools/apex-help")
def apex_help():
    return render_template("tools_apex_help.html", where=launch_options.WHERE)


@bp.route("/tools/launch-options")
def launch():
    me = account.state()
    return render_template("tools_launch.html", groups=launch_options.GROUPS, where=launch_options.WHERE,
                           credit=launch_options.CREDIT, signed_in=me is not None,
                           nickname=me["nickname"] if me else "", name_max=community.NAME_MAX,
                           per_account=community.PER_ACCOUNT, labels=_labels(), name_blocked=community.NAME_BLOCKED)


def _labels():
    """页面上的脚本把方案里的项写成名字用：{id: {"label", "args", "keys"（要填的数字按页面上的顺序，如分辨率先宽后高）}}。"""
    return {item["id"]: {"label": item["label"], "args": item["args"], "keys": [f["key"] for f in item.get("fields", ())]}
            for _, _, item in launch_options.entries()}


def _fail(e):
    return jsonify({"ok": False, "error": str(e), "code": e.code, "offline": e.offline})


@bp.route("/tools/launch-options/presets")
def presets():
    try:
        items = community.presets(request.args.get("sort", "hot"), force=request.args.get("force") == "1")
    except community.CommunityError as e:
        return _fail(e)
    me, me_error = None, ""
    if account.state() is not None:
        try:
            me = community.mine()
        except community.CommunityError as e:
            me_error = str(e)
    return jsonify({"ok": True, "presets": items, "me": me, "me_error": me_error, "signed_in": account.state() is not None,
                    "account_page": url_for("account.page")})


def _items(text):
    """页面传来的方案：只留清单里的项，数字转成整数（服务器还会再按白名单查一遍）。不对返回 None。"""
    try:
        raw = json.loads(text or "[]")
    except ValueError:
        return None
    known = {item["id"]: item for _, _, item in launch_options.entries()}
    out = []
    for one in raw if isinstance(raw, list) else []:
        item = known.get(one.get("id")) if isinstance(one, dict) else None
        if item is None:
            return None
        values = {}
        for f in item.get("fields", ()):
            try:
                values[f["key"]] = int(str((one.get("values") or {}).get(f["key"])).strip())
            except ValueError:
                return None
        out.append({"id": item["id"], "values": values})
    return out or None


@bp.route("/tools/launch-options/presets", methods=["POST"])
def share():
    items = _items(request.form.get("items"))
    if items is None:
        return jsonify({"ok": False, "error": "先在「自己配」里选好启动项（数字要填对）再分享"})
    try:
        preset = community.share(request.form.get("name", "").strip(), request.form.get("signed") == "1", items)
    except community.CommunityError as e:
        return _fail(e)
    return jsonify({"ok": True, "preset": preset})


@bp.route("/tools/launch-options/presets/<int:preset_id>/<action>", methods=["POST"])
def act(preset_id, action):
    try:
        if action == "vote":
            value = request.form.get("value", "")
            if value not in ("1", "-1", "0"):
                return jsonify({"ok": False, "error": "格式不对"}), 400
            return jsonify({"ok": True, **community.vote(preset_id, int(value))})
        if action == "delete":
            community.delete(preset_id)
            return jsonify({"ok": True})
    except community.CommunityError as e:
        return _fail(e)
    return jsonify({"ok": False, "error": "格式不对"}), 400
