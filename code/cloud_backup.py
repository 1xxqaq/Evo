"""云备份（2026-12-01，账户系统第一版，见 claude/todo.md"账户系统（Evo 账户）"）：登录了 Evo 账户（account.py），
就把整个数据库压缩以后传到账户服务器（server/account/worker.js），换电脑、重装以后能拿回来。没登录一个请求都不发。

- 第一版是"整个数据库备份、换电脑时恢复"（用户点头的计划）。两台电脑同时在打、互相合并战绩以后再做
- 什么时候传：托盘程序启动 2 分钟（开机自启 5 分钟）后看一次，之后每 30 分钟看一次；登录了、Apex 没开着、
  离上次传超过 EVERY_HOURS 小时、数据库又变了才传。账户页点"立即备份"时马上传。一次一般几百 KB
- 传什么：一个 tar.gz，里面是 evo.db（SQLite 自己的备份功能复制的，正在写也不会复制到写了一半的）和 extras.json
  （存在 settings.json、不在数据库里的：游戏账号的展示名、"打开 Evo 时先看"），恢复时一起放回。不传截图、录像、日志、设置
- 有没有变：记下上次传的那份的 SHA-256（settings.json 的 backup_last），一样就不传
- 服务器上每台电脑每天留一份、只留最近 7 份；按设备编号分开（account.device_id），恢复时选哪台电脑的
- 恢复（账户页"从云端恢复…"）：下载 → 解开 → 核对（SQLite 打得开、完整性检查通过、有对局表）→ 先把这台电脑现在的数据库
  另存一份（evo.db.bak-restore-时间）→ 用 SQLite 的备份功能把下载的那份整个写进现在的数据库（不换文件，托盘和窗口开着的连接照样能用）
  → 放回展示名。Apex 开着时不能恢复（记录程序可能正在写）

用法：python code/cloud_backup.py   → 打印这时候备份会传什么（不联网）
"""

import gzip
import hashlib
import io
import json
import sqlite3
import tarfile
import tempfile
import threading
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

import account
import app_settings
import game_detect
import storage
from account import AccountError
from paths import DB_PATH

LAST_KEY = "backup_last"                         # {"hash", "at", "matches", "size", "day"}
DISPLAY_NAMES_KEY = "account_display_names"      # 同 panel_app.ACCOUNT_DISPLAY_NAMES_KEY：{数据库文件名: {账号编号: 展示名}}
DEFAULT_VIEW_KEY = "account_default_view"        # "打开 Evo 时先看"：{数据库文件名: "recent" | "all" | 账号编号}
FIRST_DELAY, FIRST_DELAY_BACKGROUND = 120, 300
CHECK_EVERY = 30 * 60
EVERY_HOURS = 3
MAX_ARCHIVE = 50 * 1024 * 1024                   # 同服务器的 MAX_BACKUP
UPLOAD_TIMEOUT = 120


def _extras(db_path):
    names = app_settings.get(DISPLAY_NAMES_KEY, {})
    view = app_settings.get(DEFAULT_VIEW_KEY, {})
    return {"display_names": (names.get(db_path.name) if isinstance(names, dict) else None) or {},
            "default_view": (view.get(db_path.name) if isinstance(view, dict) else None)}


def make_archive(db_path=DB_PATH):
    """把数据库复制一份、打成 tar.gz。返回 (压缩包的字节, 信息 {"hash", "matches", "last", "schema"})。"""
    with tempfile.TemporaryDirectory(prefix="evo-backup-") as folder:
        copy = Path(folder) / "evo.db"
        source = sqlite3.connect(db_path)
        try:
            storage.backup_db(source, copy)
        finally:
            source.close()
        check = sqlite3.connect(copy)
        try:
            matches, last = check.execute("SELECT COUNT(*), MAX(COALESCE(ended_at, started_at)) FROM matches").fetchone()
            schema = check.execute("PRAGMA user_version").fetchone()[0]
        finally:
            check.close()
        raw = copy.read_bytes()
    extras = json.dumps(_extras(db_path), ensure_ascii=False, sort_keys=True).encode("utf-8")
    digest = hashlib.sha256(raw + b"\0" + extras).hexdigest()
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", compresslevel=6, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            for name, data in (("evo.db", raw), ("extras.json", extras)):
                info = tarfile.TarInfo(name)
                info.size, info.mtime = len(data), 0
                tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue(), {"hash": digest, "matches": matches or 0, "last": last or "", "schema": schema}


def last():
    """上次传的那份：{"hash", "at", "matches", "size", "day"}；没传过是 None。"""
    value = app_settings.get(LAST_KEY)
    return value if isinstance(value, dict) else None


def backup_now(force=False, db_path=DB_PATH):
    """传一份备份。没登录返回 None；数据库和上次传的一样（force=False 时）返回 {"ok": True, "skipped": True}；
    传了返回 {"ok": True, "matches", "size"}。出错抛 AccountError。"""
    if account.state() is None:
        return None
    data, info = make_archive(db_path)
    before = last()
    if not force and before and before.get("hash") == info["hash"]:
        return {"ok": True, "skipped": True, "matches": info["matches"], "size": len(data)}
    if len(data) > MAX_ARCHIVE:
        raise AccountError(account.ERRORS["too_big"], code="too_big")
    reply = account.call("PUT", "/v1/backup", data=data, timeout=UPLOAD_TIMEOUT, headers={
        "Content-Type": "application/gzip", "X-Evo-Device": account.device_id(),
        "X-Evo-Label": urllib.parse.quote(account.device_label()), "X-Evo-Matches": str(info["matches"]),
        "X-Evo-Last": str(info["last"])[:32], "X-Evo-Version": storage.APP_VERSION, "X-Evo-Schema": str(info["schema"])})
    app_settings.set_value(LAST_KEY, {"hash": info["hash"], "at": datetime.now().isoformat(timespec="seconds"),
                                      "matches": info["matches"], "size": len(data), "day": reply.get("day")})
    return {"ok": True, "matches": info["matches"], "size": len(data)}


def due(now=None):
    """托盘该不该传了：登录了、Apex 没开着、离上次传超过 EVERY_HOURS 小时（没传过就该传）。"""
    if account.state() is None or game_detect.game_running():
        return False
    before = last()
    if not before or not before.get("at"):
        return True
    try:
        then = datetime.fromisoformat(before["at"]).timestamp()
    except (TypeError, ValueError):
        return True
    return (now or time.time()) - then >= EVERY_HOURS * 3600


def start(log, stop, background=False):
    """托盘程序里定时备份。没登录时什么都不做；传了、没传上写进日志（同样的错误只写一次）。"""

    def loop():
        if stop.wait(FIRST_DELAY_BACKGROUND if background else FIRST_DELAY):
            return
        last_error = None
        while True:
            try:
                result = backup_now() if due() else None
                if result and not result.get("skipped"):
                    log(f"云备份：传了一份（{result['matches']} 局，{result['size'] // 1024} KB）")
                last_error = None
            except Exception as e:  # noqa: BLE001  后台线程：出错写进日志，下次照样试
                if str(e) != last_error:
                    log(f"云备份：没传上（{e}），下次再试")
                last_error = str(e)
            if stop.wait(CHECK_EVERY):
                return

    threading.Thread(target=loop, name="cloud-backup", daemon=True).start()


# ---------- 恢复 ----------

def list_backups():
    """云端这个账户所有电脑的备份，新的在前：[{device, label, day, at, size, matches, last, version, schema, mine}]。"""
    return account.call("GET", "/v1/backups")["backups"]


def _unpack(data, folder):
    """解开下载的 tar.gz：只认 evo.db 和 extras.json 两个普通文件。返回 (数据库文件, extras 字典)。"""
    db_file, extras = None, {}
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile() or member.name not in ("evo.db", "extras.json") or member.size > 4 * MAX_ARCHIVE:
                    continue
                content = tar.extractfile(member).read()
                if member.name == "evo.db":
                    db_file = Path(folder) / "evo.db"
                    db_file.write_bytes(content)
                else:
                    try:
                        extras = json.loads(content.decode("utf-8"))
                    except ValueError:
                        extras = {}
    except (tarfile.TarError, OSError, EOFError) as e:
        raise AccountError("下载的备份打不开（坏了）") from e
    if db_file is None:
        raise AccountError("下载的备份里没有数据库")
    return db_file, extras if isinstance(extras, dict) else {}


def _check(db_file):
    """核对下载的数据库：打得开、完整性检查通过、有对局表。返回几局。"""
    try:
        conn = sqlite3.connect(db_file)
        try:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise AccountError("下载的备份不完整（数据库检查没通过）")
            return conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.DatabaseError as e:
        raise AccountError("下载的备份不是 Evo 的数据库") from e


def _put_extras(extras, db_path):
    names = extras.get("display_names")
    if isinstance(names, dict):
        everything = app_settings.get(DISPLAY_NAMES_KEY, {})
        everything = dict(everything) if isinstance(everything, dict) else {}
        everything[db_path.name] = {str(k): str(v) for k, v in names.items() if isinstance(v, str)}
        app_settings.set_value(DISPLAY_NAMES_KEY, everything)
    view = extras.get("default_view")
    if isinstance(view, (str, int)) or view is None:
        everything = app_settings.get(DEFAULT_VIEW_KEY, {})
        everything = dict(everything) if isinstance(everything, dict) else {}
        if view is None:
            everything.pop(db_path.name, None)
        else:
            everything[db_path.name] = view
        app_settings.set_value(DEFAULT_VIEW_KEY, everything)


def restore(device, day, db_path=DB_PATH):
    """把云端的一份备份恢复到这台电脑：先另存这台电脑现在的数据库，再整个换成那一份。
    返回 {"matches": 恢复了几局, "saved": 原来的数据库另存到哪}。出错抛 AccountError（这台电脑的数据库不动）。"""
    if game_detect.game_running():
        raise AccountError("Apex 开着的时候不能恢复，关掉游戏再试")
    data = account.call("GET", "/v1/backup?" + urllib.parse.urlencode({"device": device, "day": day}),
                        raw=True, timeout=UPLOAD_TIMEOUT)
    with tempfile.TemporaryDirectory(prefix="evo-restore-") as folder:
        db_file, extras = _unpack(data, folder)
        matches = _check(db_file)
        saved = db_path.with_name(f"{db_path.name}.bak-restore-{datetime.now():%Y%m%d-%H%M%S}")
        live = sqlite3.connect(db_path, timeout=15)
        try:
            storage.backup_db(live, saved)
            source = sqlite3.connect(db_file)
            try:
                source.backup(live)
            finally:
                source.close()
        finally:
            live.close()
    storage.connect(db_path).close()  # 备份是老版本 Evo 做的：按 MIGRATIONS 升级到现在的表结构
    _put_extras(extras, db_path)
    app_settings.set_value(LAST_KEY, None)  # 下次照常传一份这台电脑的
    return {"matches": matches, "saved": saved}


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    archive, about = make_archive()
    print(f"登录了：{'是' if account.state() else '没有'}；压缩包 {len(archive) // 1024} KB，{about['matches']} 局，"
          f"表结构版本 {about['schema']}，最后一局 {about['last']}")
    print(f"上次传的：{last()}")
