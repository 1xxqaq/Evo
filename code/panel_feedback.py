"""Evo 窗口的「反馈」页面（反馈版，2026-11-30 用户决定；侧边栏最下面"设置"的正上方）：玩家发反馈、顶、举报，所有 Evo 玩家都看得到。

页面 /feedback（feedback.html）
- 页面先画出来（不联网），再由脚本问 GET /feedback/list 拿列表（feedback.view：这时才联网，CACHE_SECONDS 秒内不重下；
  ?force=1 重下）。连不上时写清楚，给"再试一次"和 QQ 群
- 列表在页面里排：最热（没解决的在前，按顶的人数）/ 最新，按类型筛、按字搜；排法、筛选写进网址（?sort=new&kind=bug&q=…）
- 发反馈：弹窗里选类型、写标题和内容，可以留 QQ 号（选填、不公开）；选"问题"时可以勾"附上日志"：先走设置页「发送日志」那条路（/settings/send-logs）
  拿到短码，再 POST /feedback/post 带着短码发。日志没发出去时可以不带日志先发
- POST /feedback/vote（顶 / 取消）、/feedback/report（举报）、/feedback/delete（删自己发的）。都要带面板的口令，回 JSON
联网和本机记的东西见 feedback.py。规则见 docs/面板.md"反馈页"。
"""

import secrets

from flask import Blueprint, abort, current_app, jsonify, render_template, request

import feedback

bp = Blueprint("feedback", __name__)


def _post_number():
    try:
        n = int(request.form.get("post", ""))
    except ValueError:
        return None
    return n if n > 0 else None


@bp.route("/feedback")
def page():
    return render_template("feedback.html", kinds=feedback.KINDS, statuses=feedback.STATUSES,
                           title_min=feedback.TITLE_MIN, title_max=feedback.TITLE_MAX, body_max=feedback.BODY_MAX)


@bp.route("/feedback/list")
def posts():
    force = request.args.get("force") == "1"
    if force and not secrets.compare_digest(str(request.args.get("t") or "").encode(), current_app.config["TOKEN"].encode()):
        abort(403)
    return jsonify(feedback.view(force=force))


@bp.route("/feedback/post", methods=["POST"])
def create():
    form = request.form
    return jsonify(feedback.create(form.get("kind", ""), form.get("title", ""), form.get("body", ""), form.get("log") or None,
                                   form.get("contact", "")))


@bp.route("/feedback/<action>", methods=["POST"])
def act(action):
    n = _post_number()
    if n is None or action not in ("vote", "report", "delete"):
        return jsonify({"ok": False, "error": "格式不对"}), 400
    if action == "vote":
        return jsonify(feedback.vote(n, request.form.get("on") != "0"))
    return jsonify(feedback.report(n) if action == "report" else feedback.delete(n))
