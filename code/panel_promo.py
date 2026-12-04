"""赞助位的面板接口：读清单、关掉一条、发图片（promo_data.py 管读和挑，这里只管页面）。
2026-12-03 用户定的两个位置：侧边栏「Evo 占用」下面一张小卡（_promo.html 的 side_promo，常驻、不能关）、
总览页右列「六维图」上面一张卡片（card_promo，能关 7 天）。

- 模板里用 promo_pick("side" / "card") 取这一次显示哪一条（没有就不画，也不占位置：清单空着时玩家看不出这里埋了位置）
- 页面打开以后脚本 POST /promo/refresh（带口令；开关关着时 promo_data.refresh 不联网），读到的新内容下次打开页面才显示
- POST /promo/close：玩家点了总览页卡片的 ×，这一条在总览页 7 天里不再显示
- GET /promo/image/<文件名>：只发存在数据文件夹 promo/ 里、核对过 SHA-256 的图片
"""

from flask import Blueprint, abort, jsonify, request, send_file, url_for

import promo_data

bp = Blueprint("promo", __name__)


def view(slot):
    """模板要的这一次显示的那一条；没有返回 None。"""
    item = promo_data.pick(slot)
    if item is None:
        return None
    return {"id": item["id"], "slot": slot, "image": url_for("promo.image", name=item["file"]), "sponsor": item["sponsor"],
            "title": item["title"], "text": item["text"], "link": item["link"], "domain": item["domain"], "tag": item["tag"]}


@bp.app_context_processor
def promo_globals():
    return {"promo_pick": view, "promo_auto": promo_data.enabled}


@bp.post("/promo/refresh")
def refresh():
    result = promo_data.refresh()
    return jsonify({k: result[k] for k in ("ok", "off", "missing", "items")})


@bp.post("/promo/close")
def close():
    if not promo_data.close(request.form.get("id")):
        abort(400)
    return "", 204


@bp.get("/promo/image/<name>")
def image(name):
    path = promo_data.image_path(name)
    if path is None:
        abort(404)
    response = send_file(path, max_age=7 * 86400)  # 文件名就是内容的 SHA-256，换了图就是另一个文件
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
