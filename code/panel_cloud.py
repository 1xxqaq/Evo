"""账户页"微信小程序"一块（云同步见 cloud_sync.py，方案见 docs/小程序.md）：绑定、绑定前的局要不要传、立即同步、解绑。

页面：panel/templates/_cloud.html（account.html 左栏最下面 include；2026-12-01 以前在设置页"常规"下面）。绑定对话框用脚本：点"绑定微信"→ POST /cloud/bind 拿二维码 →
每 2 秒 POST /cloud/check 问绑定好了没有 → 绑好后问绑定前记录的局要不要也传（POST /cloud/old）。
"立即同步""解绑"是普通表单，提交后回到账户页的这一块。看演示数据时不能绑定（免得把演示数据传上去）。
绑定码 5 分钟内重新打开对话框时用回同一个（_bind_code）：云端每给一个码就从码池领走一张小程序码，领空了玩家
拿到的是 Evo 自己画的二维码，用微信的扫一扫扫它会打开官网的网址（2026-12-01 反馈版 #32：以前那里是 404）。
"""

import time
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Blueprint, current_app, flash, jsonify, redirect, request, url_for

import cloud_sync
import storage

bp = Blueprint("cloud", __name__)
MINI_NAME = "派圈助手"  # 小程序在微信里的名字（账户页的说明里写），改名时一起改。2026-10-27 起是合作者的小程序（之前是我们自己的 EVO Tracker）
REUSE_LEFT = 60  # 上一个绑定码还剩这么多秒以上，重新打开对话框时就用回它（剩得太少来不及扫码、点"绑定"）
_last_bind = {"got": None, "until": 0.0}  # 上一次要到的绑定码（cloud_sync.start_bind 的结果）和它过期的时间；本进程里记着


def _db_path():
    return Path(current_app.config["DB"])


def _is_demo():
    return _db_path().name != storage.DB_PATH.name


def _when(text):
    """"2026-10-24 21:03" → 今天 21:03 / 昨天 21:03 / 10-24 21:03（同战绩页）。"""
    try:
        dt = datetime.strptime(text, "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return text or "—"
    if dt.date() == date.today():
        return f"今天 {dt:%H:%M}"
    if dt.date() == date.today() - timedelta(days=1):
        return f"昨天 {dt:%H:%M}"
    return f"{dt:%m-%d %H:%M}"


def view():
    """账户页这一块要显示的。"""
    s = cloud_sync.status(_db_path())
    last, last_text = s["last"], None
    if last:
        if last.get("ok"):
            parts = [f"{last['matches']} 局" if last.get("matches") else None,
                     f"{last['lobby']} 次大厅读数" if last.get("lobby") else None]
            got = "、".join(p for p in parts if p)
            last_text = f"上次同步：{_when(last.get('at'))}" + (f"，传了 {got}" if got else "，没有新的数据")
        else:
            last_text = f"上次同步：{_when(last.get('at'))}，没传上（{last.get('error')}），会自动再试"
    return {**s, "bound_text": _when(s["bound_at"]), "last_text": last_text,
            "last_failed": bool(last) and not last.get("ok"), "demo": _is_demo(), "mini_name": MINI_NAME}


@bp.app_context_processor
def cloud_globals():
    return {"cloud_view": view}


def _wants_json():
    return request.headers.get("X-Evo-Fetch") == "1"


def _back():
    return redirect(url_for("account.page") + "#cloud")


def _bind_code():
    """要绑定码：上一个还没过期（剩 REUSE_LEFT 秒以上）就用回它，expires_in 是还剩几秒；不然向云端要一个新的。
    玩家关掉对话框再打开、点了好几次"绑定微信"时，不再每次都从码池领走一张小程序码。"""
    left = int(_last_bind["until"] - time.time())
    if _last_bind["got"] is not None and left > REUSE_LEFT:
        return {**_last_bind["got"], "expires_in": left}
    got = cloud_sync.start_bind()
    _last_bind.update(got=got, until=time.time() + got["expires_in"])
    return got


@bp.post("/cloud/bind")
def bind():
    """要一个绑定码，回小程序码（image，PNG 的 base64）或者 Evo 自己画的二维码（svg），见 cloud_sync.start_bind。
    5 分钟内再要，回同一个（_bind_code）。"""
    if _is_demo():
        return jsonify(ok=False, error="现在看的是演示数据，不能绑定")
    try:
        got = _bind_code()
    except cloud_sync.CloudError as e:
        return jsonify(ok=False, error=str(e))
    return jsonify(ok=True, image=got["image"], svg=got["svg"], code=got["code"], expires_in=got["expires_in"])


@bp.post("/cloud/check")
def check():
    """绑定好了没有（对话框每 2 秒问一次）。"""
    try:
        got = cloud_sync.check_bind(_db_path())
    except cloud_sync.CloudError as e:
        return jsonify(ok=False, error=str(e))
    if got["bound"]:
        _last_bind.update(got=None, until=0.0)  # 用过了：解绑以后再绑定要一个新的
    if got["bound"] and not got.get("old_count"):
        cloud_sync.sync_in_background(_db_path())  # 绑定前没有要问的：马上传一次
    return jsonify(ok=True, **got)


@bp.post("/cloud/refresh")
def refresh():
    """打开账户页时在后台问一次还绑没绑定：在手机上解绑了，这一块要马上改过来。"""
    return jsonify(ok=True, bound=cloud_sync.refresh())


@bp.post("/cloud/old")
def old():
    """绑定前记录的局要不要也传。回答了就马上在后台传一次。"""
    upload = request.form.get("upload") == "1"
    cloud_sync.choose_old(upload)
    cloud_sync.sync_in_background(_db_path())
    if _wants_json():
        return jsonify(ok=True)
    flash("好的，之前记录的对局也会传上去，稍等一会儿就能在手机上看到。" if upload
          else "好的，只传绑定以后的对局。", "ok")
    return _back()


@bp.post("/cloud/sync")
def sync_now():
    if cloud_sync.bound():
        cloud_sync.sync_in_background(_db_path())
        flash("正在同步，稍等一会儿刷新这一页就能看到结果。", "ok")
    return _back()


@bp.post("/cloud/unbind")
def unbind():
    try:
        cloud_sync.unbind()
    except cloud_sync.CloudError as e:
        flash(f"没解绑成功：{e}。也可以在手机上的小程序里解绑。", "error")
        return _back()
    flash("已解绑，并删掉了这台电脑传到云端的数据。", "ok")
    return _back()
