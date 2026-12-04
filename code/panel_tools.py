"""Evo 窗口的「工具」页面（2026-12-02 用户定的：一个长期的百宝箱；侧边栏在"电竞"下面）：一页卡片，点一张进那个工具。

- /tools（tools.html）：卡片墙，每个工具一张（图标、名字、一句话），清单是下面的 TOOLS。以后加工具就往里加一张
- /tools/launch-options（tools_launch.html）：Apex 启动项，像买菜一样点想要的，下面的框里拼好一整行、一键复制
  （清单在 launch_options.py；Steam 启动项在此页单独读取和确认应用，EA App 仍可复制）。
  上面两栏「自己配」「抄作业」：抄作业是玩家分享的方案（2026-12-02 用户定的，联网在 community.py），页面上的脚本问下面几个接口：
  - GET  /tools/launch-options/presets?sort=hot|new&force=1：{ok, presets, me}（me：登录了才有，我分享的、我投过的、昵称能不能公开）
  - POST /tools/launch-options/presets（name、signed、items 是 JSON）：分享现在选的
  - POST /tools/launch-options/presets/编号/vote（value 1 / -1 / 0）、/tools/launch-options/presets/编号/delete
  「自己配」最下面的「非官方」：网友启动项（2026-12-04 用户定的，先审后发、赞踩、开发者手动转正），打开页面时读一次：
  - GET  /tools/launch-options/tips?force=1：{ok, tips, me}（me：登录了才有，我投稿的、给哪几条投过）
  - POST /tools/launch-options/tips（args、effect）：投稿一条
  - POST /tools/launch-options/tips/编号/vote（value 1 / -1 / 0）、/tools/launch-options/tips/编号/delete
  都回 JSON，没成功 {ok: false, error: 给玩家看的话, offline}
子页上侧边栏的"工具"照样是选中的（_side.html）。规则见 docs/面板.md"工具页"。
"""

import json
import secrets
import threading

from flask import Blueprint, abort, current_app, jsonify, render_template, request, url_for
from itsdangerous import BadData, URLSafeTimedSerializer

import account
import apex_config_edit
import community
import launch_options
import steam_nicknames
import steam_apex_options
from apex_config_files import ConfigError, revision, write_changes
from paths import LOCAL_DIR

bp = Blueprint("tools", __name__)
_config_lock = threading.Lock()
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
    return render_template("tools_apex_settings.html", applied_fields=apex_config_edit.SUPPORTED)


@bp.post("/tools/apex-settings/local/<scope>/<action>")
def local_config(scope, action):
    if scope not in ("game", "steam") or action not in ("read", "preview", "apply"):
        return _private_json({"error": "未知操作"}, 404)
    secret = current_app.config["TOKEN"]
    signer = URLSafeTimedSerializer(secret, salt="apex-local-settings-v1")
    steam = scope == "steam"
    try:
        with _config_lock:
            selected = request.form.get("account", "") if steam else ""
            if action == "apply":
                grant = signer.loads(request.form.get("preview", ""), max_age=300)
                if grant["scope"] != scope:
                    raise ConfigError("请重新预览改动")
                selected = grant["account"]
            if steam and action == "read" and not selected:
                _, accounts = steam_apex_options.accounts(secret)
                return _private_json({"accounts": [{"key": key, "name": info[1]} for key, info in accounts.items()]})
            config = steam_apex_options.LaunchOptions(selected, secret) if steam else apex_config_edit.GameConfig()
            current = {"launch": config.current} if steam else config.current()
            rev = revision([config.file] if steam else config.files.values())
            if action == "read":
                return _private_json(current)
            if action == "preview":
                payload = request.form.get("changes", "")
                if len(payload) > 12000:
                    raise ConfigError("要应用的内容过长")
                requested = json.loads(payload)
            else:
                if grant["revision"] != rev:
                    raise ConfigError("原配置已改变，请重新预览")
                requested = grant["requested"]
            if not isinstance(requested, dict):
                raise ConfigError("要应用的设置格式有误")
            preview, changes = config.prepare(requested.get("launch")) if steam else config.prepare(requested)
            if action == "preview":
                return _private_json({"changes": preview, "accountName": config.name if steam else "", "preview": signer.dumps({
                    "scope": scope, "account": selected, "requested": requested, "revision": rev}) if changes else ""})
            if not changes:
                raise ConfigError("没有需要应用的改动")
            backup = write_changes(changes, LOCAL_DIR / "apex-config-backups" / scope,
                                   lambda: apex_config_edit.require_closed(steam=steam))
            return _private_json({"backup": backup})
    except BadData:
        return _private_json({"error": "预览已过期，请重新预览"}, 400)
    except ConfigError as error:
        return _private_json({"error": str(error)}, 400)
    except (OSError, ValueError):
        return _private_json({"error": "无法读取配置，请检查文件是否可访问"}, 400)


def _private_json(value, status=200):
    response = jsonify(value)
    response.headers["Cache-Control"] = "no-store"
    return response, status


@bp.post("/tools/apex-settings/steam-nicknames")
def steam_names():
    try:
        names = steam_nicknames.read()
    except (OSError, ValueError):
        result = {"error": "暂时无法读取本机 Steam 昵称"}
    else:
        result = {"error": "没找到本机 Steam 的登录列表"} if names is None else {"names": names}
    return _private_json(result)


@bp.route("/tools/apex-help")
def apex_help():
    return render_template("tools_apex_help.html", where=launch_options.WHERE)


@bp.route("/tools/launch-options")
def launch():
    me = account.state()
    return render_template("tools_launch.html", groups=launch_options.GROUPS, where=launch_options.WHERE,
                           credit=launch_options.CREDIT, signed_in=me is not None,
                           nickname=me["nickname"] if me else "", name_max=community.NAME_MAX,
                           per_account=community.PER_ACCOUNT, labels=_labels(), name_blocked=community.NAME_BLOCKED,
                           tips_per_account=community.TIPS_PER_ACCOUNT, args_max=community.ARGS_MAX,
                           effect_max=community.EFFECT_MAX, effect_min=community.EFFECT_MIN)


def _labels():
    """页面上的脚本把方案里的项写成名字用：{id: {"label", "args", "keys"（要填的数字按页面上的顺序，如分辨率先宽后高）}}。"""
    return {item["id"]: {"label": item["label"], "args": item["args"], "keys": [f["key"] for f in item.get("fields", ())]}
            for _, _, item in launch_options.entries()}


def _fail(e):
    return jsonify({"ok": False, "error": str(e), "code": e.code, "offline": e.offline})


def _force():
    """force=1（重下、不用缓存）要带页面的口令：别的网页不能让 Evo 反复联网。"""
    force = request.args.get("force") == "1"
    if force and not secrets.compare_digest(str(request.args.get("t") or "").encode(), current_app.config["TOKEN"].encode()):
        abort(403)
    return force


def _mine():
    """登录了：(我的, "")；没登录：(None, "")；读不到：(None, 原因)。"""
    if account.state() is None:
        return None, ""
    try:
        return community.mine(), ""
    except community.CommunityError as e:
        return None, str(e)


@bp.route("/tools/launch-options/presets")
def presets():
    force = _force()
    try:
        items = community.presets(request.args.get("sort", "hot"), force=force)
    except community.CommunityError as e:
        return _fail(e)
    me, me_error = _mine()
    return jsonify({"ok": True, "presets": items, "me": me, "me_error": me_error, "signed_in": account.state() is not None,
                    "account_page": url_for("account.page")})


@bp.route("/tools/launch-options/tips")
def tips():
    force = _force()
    try:
        items = community.tips(force=force)
    except community.CommunityError as e:
        return _fail(e)
    me, me_error = _mine()
    return jsonify({"ok": True, "tips": items, "me": me, "me_error": me_error, "signed_in": account.state() is not None})


@bp.route("/tools/launch-options/tips", methods=["POST"])
def submit_tip():
    args = " ".join(request.form.get("args", "").split())
    effect = " ".join(request.form.get("effect", "").split())
    if not args or not effect:
        return jsonify({"ok": False, "error": "启动项和效果说明都要写"})
    try:
        tip = community.submit_tip(args, effect)
    except community.CommunityError as e:
        return _fail(e)
    return jsonify({"ok": True, "tip": tip})


@bp.route("/tools/launch-options/tips/<int:tip_id>/<action>", methods=["POST"])
def tip_act(tip_id, action):
    try:
        if action == "vote":
            value = request.form.get("value", "")
            if value not in ("1", "-1", "0"):
                return jsonify({"ok": False, "error": "格式不对"}), 400
            return jsonify({"ok": True, **community.vote_tip(tip_id, int(value))})
        if action == "delete":
            community.delete_tip(tip_id)
            return jsonify({"ok": True})
    except community.CommunityError as e:
        return _fail(e)
    return jsonify({"ok": False, "error": "格式不对"}), 400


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
