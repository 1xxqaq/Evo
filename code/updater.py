"""一键更新：在 Evo 里下载新版本、安装、自动重新打开（2026-10-19 用户决定）。

和 update_check.py 一起是 Evo 仅有的联网代码（原则 2）：用户点了"立即更新"才下载安装包，下载完显示
"安装并重新启动"，再点一次才安装。从不在用户不知道时下载或安装。只有打包好的 Evo.exe 能用；用源码运行时只能去官网下载。

流程：
1. 下载（托盘程序里的后台线程，面板每半秒问一次进度）：点了"立即更新"先重新查一次最新版本（不再用上次查到的、可能已经过时的
   版本信息），查到的比点的那个新就改下新的；正在下旧版本时又点了"立即更新"，会停掉旧的、改下新的。
   地址来自 latest.json（只接受 dl.evotracker.cn，见 update_check.safe_download），边下边写进程序文件夹里的 _update/，
   边算 SHA-256，和 latest.json 写的对不上就删掉、报错。
   补丁包（0.4.0 起，2026-10-24 用户决定，见 update_patch.py）：latest.json 里有从现在这个版本升上来的补丁包，就先下它
   （只有变了的文件，一般十几 MB）；补丁包用不了（本机的文件对不上、服务器上没有）才改下完整的安装包。
   国内线路（0.4.0 起，2026-10-24 用户决定）：latest.json 里还写着腾讯云 COS（上海）上同一个文件的地址（mirrors）。
   0.4.3 起（2026-10-28 用户决定：国内玩家多）先从 COS 下，再是 dl.evotracker.cn（0.4.2 及以前反过来）；
   断了、出错，或者每 15 秒算一次速度、低于 300 KB/s（100 MB 要 6 分钟以上），就换下一条线路，
   从已经下到的地方接着下（HTTP Range；那边不支持就从头下）。每条线路最多用两次：别的都不行时还会回来接着下；
   都用完了才算失败。SHA-256 只认 latest.json 里的，所以不管从哪条线路下，文件被换掉都会被发现
   国内渠道（Mirror酱，2026-11-04 用户决定）：玩家在设置页选了国内渠道、填了 Mirror酱 CDK 时，不用上面这些线路，
   而是带上 CDK 问 Mirror酱 要下载地址（mirrorchyan.py），下它给的增量包或完整包，按它给的 SHA-256 核对；
   增量包照包里的文件清单拼出新版本（update_patch.compose，每个文件都核对）。只走玩家选的渠道，出错就写明原因停下，
   不自动换到国际渠道（用户决定：让玩家自己选）；面板上有"这次改用国际渠道下载"（start_download 的 channel）
2. 解压到 _update/<版本号>/Evo/（用补丁包时：照补丁包里的清单，用补丁包里的文件和现在的程序文件拼出来，每个都核对），
   确认里面有 Evo.exe 和 _internal，最后写 ready.json（"已下载好"，Evo 重新打开后也认得；没有 ready.json 的不算数）。
   直接解压到这个文件夹，不先解压到 <版本号>.tmp 再改名（2026-12-02 反馈版 #76：刚解压出来的文件常被杀毒软件开着检查，
   这时 Windows 不让给整个文件夹改名，报"[WinError 5] 拒绝访问"，有的电脑上一次都过不去）。
   解压时写不进文件（被占着、空间不够……）：下载好、核对过的包留在 _update/kept-<版本号>-<SHA-256 前 16 位>.zip，
   玩家点"重试"时核对一遍直接用，不再重新下载（那位玩家点了 22 次，每次重下 154 MB）
3. 点"安装并重新启动"（Apex 开着时不能点，免得丢掉正在记录的那一局）：打开新版本自己的 Evo.exe --apply-update，
   等它写出 _update/started（说明它真的跑起来了，没被杀毒软件拦住），旧的 Evo 才退出
4. 新版本（在 _update 里运行，apply_update）等旧的 Evo 完全退出，把程序文件夹里要换的东西挪进 _old_version/，
   再把新的复制过去；任何一步出错就把旧的挪回来。然后打开程序文件夹里的 Evo.exe，结果写进 _update/result.json
5. 新打开的 Evo（after_start）读结果，在窗口顶部说"已更新到 x.y.z"或"没装上，已恢复原来的版本"；
   1 分钟后删掉 _update/ 里装过的版本和 _old_version/

要换的东西：新版本压缩包里 Evo 文件夹下的每一项（Evo.exe、_internal、许可证、使用说明），加上 Evo.exe 和 _internal。
不动：data_location.txt（找数据用）、_update、_old_version，和程序文件夹里别的不认识的文件。
为什么放在程序文件夹里而不是数据文件夹：不在 AppData 里运行下载的程序（杀毒软件对这个很敏感），也不占系统盘；
而且下载前已经确认程序文件夹能写入（装在 C:\\Program Files 这类地方的不能一键更新，要去官网下载）。
"""

import ctypes
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from ctypes import wintypes
from datetime import datetime
from pathlib import Path, PurePosixPath

import app_settings
import mirrorchyan
import update_check
import update_patch
from paths import EXE_DIR, FROZEN
from storage import APP_VERSION

UPDATE_DIR = EXE_DIR / "_update"  # 下载、解压、安装记录都在这里
OLD_DIR = "_old_version"  # 安装时旧文件先挪到这里，装好后删掉；出错就挪回去
CHUNK = 256 * 1024
READ_TIMEOUT = 20  # 秒：下载时这么久收不到数据就算这条线路断了（有别的线路时换过去）
SPEED_WINDOW = 15  # 秒：每隔这么久算一次这段时间的平均速度
MIN_SPEED = 300 * 1024  # 字节/秒：比这慢、而且还有别的线路可以试，就换线路
MAX_TURNS = 2  # 每条线路最多用几次
RETRY_PAUSE = 2  # 秒：只剩同一条线路可以再试时，先等一下
STARTED_WAIT = 20  # 秒：新版本的 Evo.exe 这么久还没说"已经开始"，就当作没能启动（多半被杀毒软件拦住了）
QUIT_DELAY = 1.0  # 秒：确认新版本跑起来后，旧的 Evo 等一下再退出，让页面先显示"正在安装"
OLD_EXIT_WAIT = 120  # 秒：新版本最多等旧的 Evo 退出这么久
UNLOCK_WAIT = 30  # 秒：旧的 Evo 刚退出时文件可能还被占着几秒，挪不动就重试
FULL_SIZE_GUESS = 120 * 2**20  # 字节：Mirror酱 的增量包不知道完整的有多大，查硬盘空间时按这么大的完整安装包算
CLEANUP_DELAY = 60  # 秒：Evo 启动后等这么久再删装过的版本（安装程序要先退出）
RESULT_KEY = "update_result"  # app_settings：上次一键更新的结果，窗口顶部显示一次
KEPT_PREFIX = "kept-"  # _update 里留着的、核对过的安装包（解压没成时留下，见开头第 2 步）
# 解压时文件被占着（PermissionError）给玩家看的原因（2026-12-02 反馈版 #76：以前只说"写入文件失败（拒绝访问。）"，看不出原因）
LOCKED_TEXT = ("新版本下载好了，但解压出来的文件被别的程序占着（多半是杀毒软件在检查新文件）。等一会儿再点重试，"
               "不用重新下载；还不行就把 Evo 所在的文件夹加进杀毒软件的信任，或者去官网下载")


class UpdateError(Exception):
    """一键更新没法继续，str(e) 是给用户看的原因。"""


class RestoreError(UpdateError):
    """没装上，而且没能恢复原来的版本（只能去官网重新下载）。"""


class _Cancelled(Exception):
    pass


class _LineFailed(UpdateError):
    """这条线路这次不行了（中途断了、文件大小不对……），换下一条；没有可换的了，str(e) 给用户看。"""


class _TooSlow(Exception):
    """这条线路太慢，换一条（只在还有别的线路可以试时）。"""

    def __init__(self, speed):
        super().__init__(speed)
        self.speed = speed  # 字节/秒


_lock = threading.Lock()
_job = {}  # 正在进行的下载 / 安装：{"phase", "version", "done", "total", "mirror", "channel", "checking", "error"}；空 = 没有
_task = None  # 现在这个任务（_Task）：每个任务有自己的取消开关；旧的下载线程收尾时不是这个任务，就不能改 _job
_task_number = 0
_hooks = None  # 托盘程序接上（connect）：{"game_running", "quit", "log"}；单独运行面板时没有，不能安装


class _Task:
    """一次下载（或安装）：自己的取消开关和编号。新旧两个下载线程各用各的，不会互相取消、改状态。"""

    def __init__(self, number):
        self.number = number
        self.cancel = threading.Event()


def _next_task():
    """开一个新任务（调用前要拿着 _lock）。"""
    global _task_number
    _task_number += 1
    return _Task(_task_number)


def connect(game_running, quit_app, log=None):
    """托盘程序（evo_app.py）启动时接上：怎么知道 Apex 在不在运行、怎么让托盘程序退出、下载的经过写进哪个日志。"""
    global _hooks
    _hooks = {"game_running": game_running, "quit": quit_app, "log": log}


def _log(message):
    if _hooks is not None and _hooks.get("log"):
        _hooks["log"](f"一键更新：{message}")


def version_tuple(text):
    return update_check.version_tuple(text)


# ---------- 面板显示什么 ----------

def supported(latest):
    """这个新版本能不能在 Evo 里更新：打包好的 Evo、托盘程序接上了，而且玩家选的渠道下得到——
    国际渠道要 latest.json 里有安装包信息；国内渠道（Mirror酱）点了"立即更新"再问下载地址，这里不用。"""
    if not (FROZEN and _hooks is not None and latest):
        return False
    return mirrorchyan.channel() == "cn" or global_ok(latest)


def global_ok(latest):
    """这个版本能不能从国际渠道（dl.evotracker.cn）一键更新：latest.json 里有安装包信息。"""
    return bool(latest and update_check.safe_download(latest.get("download")))


def staged(version):
    """这个版本已经下载、解压好了吗（_update/<版本号>/ready.json）。"""
    folder = UPDATE_DIR / str(version)
    info = _read_json(folder / "ready.json")
    return bool(info and info.get("version") == version and (folder / "Evo" / "Evo.exe").is_file())


def install_blocker():
    """现在不能安装的原因（显示在按钮旁边）；可以安装返回 None。"""
    if _hooks is not None and _hooks["game_running"]():
        return "Apex 正在运行：关掉游戏后再安装，免得丢掉正在记录的这一局"
    return None


def state(latest):
    """面板显示什么。latest 是 update_check.known_newer() 的结果，没有新版本时返回 None。返回字典，phase 是：
    manual（只能去官网下载）/ need_cdk（选了国内渠道、还没填 CDK）/ available（可以点"立即更新"）/
    downloading（checking：正在重新查最新版本；asking：正在问 Mirror酱 要下载地址）/ extracting / failed /
    ready（下载好了，blocked 是现在不能安装的原因）/ installing。channel 是这次用的渠道（"cn" / "global"），
    global_ok 是能不能改用国际渠道一键更新。"""
    with _lock:
        job = dict(_job)
    # 正在重新查最新版本：check() 可能已经写入了比 _job 新的版本，这一瞬间也照样返回这个任务，
    # 免得面板闪一下"立即更新"、进度条没了（后台线程查完马上会把 _job 的版本改过来）
    if job.get("checking") and job.get("phase") == "downloading":
        return _shown_job(job)
    if not latest:
        return None
    version = latest["version"]
    if job.get("version") == version and job.get("phase"):
        return _shown_job(job)
    if not supported(latest):
        return {"phase": "manual", "version": version}
    if staged(version):
        return {"phase": "ready", "version": version, "blocked": install_blocker()}
    if mirrorchyan.channel() == "cn":
        phase = "available" if mirrorchyan.cdk() else "need_cdk"
        return {"phase": phase, "version": version, "size_mb": None, "channel": "cn", "global_ok": global_ok(latest)}
    info = update_check.safe_download(latest["download"])
    return {"phase": "available", "version": version, "size_mb": max(1, round((_patch_for(info) or info)["size"] / 2**20)),
            "channel": "global", "global_ok": True}


def _shown_job(job):
    """下载进度要显示的字段（百分比、MB、asking）。"""
    if job["phase"] == "downloading":
        done, total = job.get("done", 0), job.get("total", 0)
        job["percent"] = min(100, int(done * 100 / total)) if total else 0
        job["done_mb"], job["total_mb"] = round(done / 2**20), round(total / 2**20)
        job["asking"] = job.get("channel") == "cn" and not total and not job.get("checking")  # 国内渠道还在问 Mirror酱 要地址
    return job


def _patch_for(info):
    """从现在这个版本升上来的补丁包（latest.json 的 download.patches 里）；没有返回 None。"""
    return info.get("patches", {}).get(APP_VERSION)


def take_result():
    """上次一键更新的结果（窗口顶部显示一次就不再显示）：{"ok", "version", "from" 或 "error"}；没有返回 None。"""
    result = app_settings.get(RESULT_KEY)
    if result is not None:
        app_settings.set_value(RESULT_KEY, None)
    return result


# ---------- 下载 ----------

def start_download(latest, channel=None):
    """点了"立即更新"：在后台开始下载（已经在下载、已经下载好了就什么也不做）。不能下载时抛出 UpdateError。
    channel：这次用哪个渠道，默认是玩家在设置页选的；国内渠道没下成、玩家点了"这次改用国际渠道下载"时是 "global"。
    后台线程第一步先重新查一次最新版本（update_check.check）：查到更新的就改下新的。正在下旧版本时点这里，
    会停掉旧的、改下新的。"""
    global _task
    if not (FROZEN and _hooks is not None and latest):
        raise UpdateError("这个版本不能在 Evo 里更新，请去官网下载")
    channel = channel if channel in ("cn", "global") else mirrorchyan.channel()
    version = latest["version"]
    if version_tuple(version) <= version_tuple(APP_VERSION):
        raise UpdateError(f"已经是 {APP_VERSION}，不用更新")
    if channel == "cn":
        key = mirrorchyan.cdk()
        if not key:
            raise UpdateError("国内渠道要先在设置页填 Mirror酱 CDK")
    else:
        key = None
        if update_check.safe_download(latest.get("download")) is None:
            raise UpdateError("这个版本不能从国际渠道一键更新，请去官网下载")
    switched_from = None
    with _lock:
        phase, current = _job.get("phase"), _job.get("version")
        if phase == "installing":
            return
        # 正在下 / 解压的是一个比这次点的旧的版本：停掉旧的、改下新的；一样或更新就什么也不做
        older = bool(phase in ("downloading", "extracting") and current
                     and version_tuple(version) > version_tuple(current))
        if phase in ("downloading", "extracting") and not older:
            return
        if staged(version):
            if older:  # 新版本早就下载好了：旧的不用再下
                if _task is not None:
                    _task.cancel.set()
                _task = None
                _job.clear()
            return
        if older:
            switched_from = current
            if _task is not None:
                _task.cancel.set()  # 旧线程下一块数据到了就停；它收尾时不会动下面的新任务
        task = _next_task()
        _task = task
        _job.clear()
        # total 先写 0：后台线程还要先查一次最新版本，查完才知道下哪个、多大（checking=True 时页面显示"正在查最新版本…"）
        _job.update(phase="downloading", version=version, done=0, total=0, mirror=False, channel=channel,
                    global_ok=global_ok(latest), checking=True)
    if switched_from:
        _log(f"正在下 {switched_from}，改成下 {version}")
    threading.Thread(target=_run, args=(task, version, latest, channel, key),
                     name=f"update-download-{version}-{task.number}", daemon=True).start()


def _run(task, version, latest, channel, key):
    """下载的后台线程：先重新查一次最新版本，再按渠道下载。"""
    try:
        picked = _recheck(version)
        with _lock:
            stale = _task is not task or task.cancel.is_set()
        if stale:  # 查的时候点了取消，或者已经被更新的版本顶掉
            raise _Cancelled
        if picked is None:  # 最新版本不比现在装的新（比如新版被撤回了）：不下载
            _end_job(task)
            return
        new_version, fresh = picked["version"], picked["latest"] or latest
        _set_job(task, version=new_version, checking=False, global_ok=global_ok(fresh))
        if channel == "cn":
            _mirror_download(new_version, key, task)
            return
        info = update_check.safe_download(fresh.get("download"))
        if info is None:  # 比如 latest.json 读不到、只拿到了 Mirror酱 的版本号
            raise UpdateError("这个版本不能从国际渠道一键更新，请去官网下载")
        _set_job(task, done=0, total=(_patch_for(info) or info)["size"], mirror=False)
        _download(new_version, info, task)
    except _Cancelled:
        _log("下载取消了")
        _end_job(task)
    except UpdateError as e:
        _log(f"没下载好：{e}")
        _end_job(task, str(e))
    except (OSError, http.client.HTTPException, zipfile.BadZipFile) as e:
        _log(f"没下载好：{_short(e)}")
        _end_job(task, _describe(e))
    except Exception as e:  # noqa: BLE001 下载线程不能带着"正在下载"的状态死掉，面板会一直转圈
        _log(f"没下载好：{_short(e)}")
        _end_job(task, f"下载出错了（{_short(e)}），请重试")


def _recheck(version):
    """重新查一次最新版本。返回 {"version": 要下的版本, "latest": 刚查到的版本信息（没查到时 None）}；
    查到的最新版本不比现在装的新（比如新版被撤回了）返回 None。没查到（网络不通等）就按玩家点的那个版本下。"""
    result = update_check.check(attempts=1)
    if not result["ok"]:
        _log(f"没查到最新版本（{result['error']}），按上次查到的 {version} 下载")
        return {"version": version, "latest": None}
    latest = result["latest"]
    newest = latest["version"]
    if version_tuple(newest) <= version_tuple(APP_VERSION):
        _log(f"重新查了一下，最新版本是 {newest}，不比现在装的 {APP_VERSION} 新，不下载了")
        return None
    if newest != version:
        _log(f"先查了一下，最新版本是 {newest}（上次查到的是 {version}），改下 {newest}")
    return {"version": newest, "latest": latest}


def cancel_download():
    """下载中点了"取消"：取消现在这个任务，下一块数据到了就停下，删掉没下完的文件。"""
    with _lock:
        task = _task
    if task is not None:
        task.cancel.set()


def _set_job(task, **fields):
    """更新这个任务的进度。只有 _job 还是这个任务的时候才改：旧版本的下载线程收尾时不能动新任务的。"""
    with _lock:
        if _task is task and _job:
            _job.update(fields)


def _end_job(task, error=None):
    """下载结束：成功或取消就清掉（面板看 ready.json 显示"已下载好"），失败就留着原因。
    不是现在这个任务了（已经被新版本顶掉）就什么也不做。"""
    global _task
    with _lock:
        if _task is not task:
            return
        _task = None
        if error:
            _job.update(phase="failed", error=error)
        else:
            _job.clear()


def _clear_parts():
    """下载开始前删掉以前留下的 .part（玩家下载途中退出 Evo 时，daemon 线程的 finally 不会执行）。
    删不掉的跳过：Windows 上别的下载线程还开着的文件删不掉，那个线程收尾时自己会删。"""
    if not UPDATE_DIR.is_dir():
        return
    for path in UPDATE_DIR.glob("*.part"):
        try:
            path.unlink()
        except OSError:
            pass


def _download(version, info, task):
    # 文件名带上任务编号：同一个进程里编号不会重复，旧线程收尾时不会删到新任务的 .part
    _clear_parts()
    part = UPDATE_DIR / f"Evo-{version}-{task.number}.zip.part"
    patch_part = UPDATE_DIR / f"Evo-{version}-{task.number}-patch.zip.part"
    try:
        check_folder(info["size"])
        UPDATE_DIR.mkdir(exist_ok=True)
        patch = _patch_for(info)
        if patch:
            try:
                _patch_update(version, patch, patch_part, info["size"], task)
                _end_job(task)
                return
            except update_patch.Unusable as e:
                _log(f"补丁包用不了（{e}），改下完整的安装包")
                _set_job(task, phase="downloading", done=0, total=info["size"], mirror=False)
        _get(info, part, f"{version} 的安装包", task, version)
        _set_job(task, phase="extracting")
        _unpack(lambda: extract(part, UPDATE_DIR / version, version), part, info, version)
        _end_job(task)
    except _Cancelled:
        _log("下载取消了")
        _end_job(task)
    except UpdateError as e:
        _log(f"没下载好：{e}")
        _end_job(task, str(e))
    except (OSError, http.client.HTTPException, zipfile.BadZipFile) as e:
        _log(f"没下载好：{_short(e)}")
        _end_job(task, _describe(e))
    finally:
        part.unlink(missing_ok=True)
        patch_part.unlink(missing_ok=True)


def _get(info, path, what, task, version):
    """用各条线路（info 的 mirrors 和 url）把这个文件下载到 path，核对大小和 SHA-256。
    上次下载好了、只是没解压成（_update 里有留着的那份）：核对一遍直接拿来用，不再下载。"""
    if _reuse_kept(info, path, version):
        _set_job(task, done=info["size"])
        _log(f"{what}上次已经下载好了（只是没解压成），这次直接用，不再重新下载")
        return
    started = time.monotonic()
    urls = [*info.get("mirrors", []), info["url"]]  # 先国内线路（COS），再 dl.evotracker.cn
    _log(f"开始下载 {what}（{_size_text(info['size'])}），线路：{'、'.join(map(_host, urls))}")
    with open(path, "wb") as f:
        progress = _Part(f, info["size"], task)
        _fetch(urls, progress)
    if progress.done != info["size"] or progress.digest.hexdigest() != info["sha256"]:
        raise UpdateError("下载的文件不完整或被改动过（SHA-256 对不上），请重试")
    seconds = max(time.monotonic() - started, 0.001)
    _log(f"{what}下载好了，用时 {seconds:.0f} 秒（平均 {_speed_text(info['size'] / seconds)}）")


def _kept_path(info, version):
    """解压没成时留着的那份安装包放在哪：按版本号和 SHA-256 起名，不会拿错。"""
    return UPDATE_DIR / f"{KEPT_PREFIX}{version}-{info['sha256'][:16]}.zip"


def _reuse_kept(info, path, version):
    """有留着的那份、大小和 SHA-256 都对：挪成 path（这次的下载文件）返回 True。对不上就删掉；挪不动就照常下载。"""
    kept = _kept_path(info, version)
    if not kept.is_file():
        return False
    try:
        if kept.stat().st_size == info["size"] and _sha256(kept) == info["sha256"]:
            os.replace(kept, path)
            return True
        kept.unlink()
        _log(f"留着的 {kept.name} 对不上，删掉、重新下载")
    except OSError as e:
        _log(f"留着的 {kept.name} 用不了（{_short(e)}），重新下载")
    return False


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK * 4), b""):
            digest.update(block)
    return digest.hexdigest()


def _unpack(build, part, info, version):
    """解压 / 拼出新版本（build()）。写文件时出错：留着下载好、核对过的包（part），玩家点"重试"只重新解压；
    被占着（多半是杀毒软件在检查刚解压的文件）时给玩家看的原因写清楚（LOCKED_TEXT）。"""
    try:
        return build()
    except OSError as e:
        _log(f"解压没成：{_short(e)}")
        kept = _kept_path(info, version)
        try:
            os.replace(part, kept)
            _log(f"下载好的包留着（{kept.name}），重试时不用重新下载")
        except OSError as keep_error:
            _log(f"下载好的包没能留下（{_short(keep_error)}），重试时要重新下载")
        if isinstance(e, PermissionError):
            raise UpdateError(LOCKED_TEXT) from e
        raise


def _patch_update(version, patch, path, full_size, task):
    """用补丁包更新：下载、核对，照补丁包里的清单拼出完整的新版本（_update/<版本号>/Evo/），写 ready.json。
    补丁包用不了（服务器上没有、本机的文件对不上……）时抛出 update_patch.Unusable，什么也不留。"""
    _log(f"有从 {APP_VERSION} 升上来的补丁包，只下载变了的文件（完整的安装包是 {_size_text(full_size)}）")
    try:
        _get(patch, path, f"{version} 的补丁包", task, version)
    except urllib.error.HTTPError as e:
        if 400 <= e.code < 500:
            raise update_patch.Unusable(f"服务器上没有（HTTP {e.code}）") from e
        raise
    _set_job(task, phase="extracting")
    took, copied = _unpack(lambda: _stage(version, lambda folder: update_patch.apply(path, EXE_DIR, folder, APP_VERSION,
                                                                                     version)), path, patch, version)
    _log(f"用补丁包拼好了 {version}：补丁包里的 {took} 个文件，加上现在的程序里没变的 {copied} 个，都核对过")


def _stage(version, build):
    """拼出新版本：build(folder) 把它直接写进 _update/<版本号>/Evo/，确认有 Evo.exe 和 _internal，最后写 ready.json
    （不先写进 .tmp 再改名，见开头第 2 步）。出错删掉拼了一半的。返回 build 的结果。"""
    target = UPDATE_DIR / version
    _clear_staging(target)
    try:
        result = build(target)
        if not (target / "Evo" / "Evo.exe").is_file() or not (target / "Evo" / "_internal").is_dir():
            raise update_patch.Unusable("拼出来的新版本里没有 Evo.exe 或 _internal")
        _write_json(target / "ready.json", {"version": version})
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return result


def _clear_staging(target):
    """解压 / 拼新版本之前：删掉上次没弄完的（0.8.0 及以前还会留下 <版本号>.tmp）。
    先删 ready.json：删不掉就停下（不然没解压完的也会被当成"已下载好"），别的删不掉的（被占着）留着，解压时盖掉。"""
    (target / "ready.json").unlink(missing_ok=True)
    for folder in (target.with_name(target.name + ".tmp"), target):
        shutil.rmtree(folder, ignore_errors=True)


# ---------- 国内渠道（Mirror酱） ----------

def _mirror_download(version, key, task):
    """国内渠道：带上 CDK 问 Mirror酱 要下载地址，下载、按它给的 SHA-256 核对；增量包照包里的文件清单拼出新版本
    （update_patch.compose），完整包照常解压。出错写明原因停下，不自动改用国际渠道（用户决定：让玩家自己选）。
    CDK 和下载地址都不写进日志。"""
    _clear_parts()
    part = UPDATE_DIR / f"Evo-{version}-{task.number}-mirrorchyan.zip.part"
    try:
        UPDATE_DIR.mkdir(exist_ok=True)
        package = _mirror_package(version, key)
        check_folder(max(package["size"], FULL_SIZE_GUESS))
        try:
            _mirror_get(package, part, version, task)
        except urllib.error.HTTPError as e:  # 下载地址有时效：过期了再问一次，从头下
            if not 400 <= e.code < 500:
                raise
            _log(f"Mirror酱 的下载地址用不了（HTTP {e.code}，可能过期了），重新要一次")
            package = _mirror_package(version, key)
            _mirror_get(package, part, version, task)
        _set_job(task, phase="extracting")
        if package["update_type"] == "incremental":
            took, copied = _unpack(lambda: _stage(version, lambda folder: update_patch.compose(part, EXE_DIR, folder,
                                                                                              version)),
                                   part, package, version)
            _log(f"用 Mirror酱 的增量包拼好了 {version}：增量包里的 {took} 个文件，加上现在的程序里没变的 {copied} 个，"
                 "都照文件清单核对过")
        else:
            _unpack(lambda: extract(part, UPDATE_DIR / version, version), part, package, version)
        _end_job(task)
    except _Cancelled:
        _log("下载取消了")
        _end_job(task)
    except update_patch.Unusable as e:
        _log(f"Mirror酱 的增量包用不了：{e}")
        _end_job(task, f"Mirror酱 的增量包和现在装着的 Evo 对不上（{e}），没有安装。可以重试，或者这次改用国际渠道下载")
    except UpdateError as e:
        _log(f"没下载好：{e}")
        _end_job(task, str(e))
    except (OSError, http.client.HTTPException, zipfile.BadZipFile) as e:
        _log(f"没下载好：{_short(e)}")
        _end_job(task, _describe(e))
    finally:
        part.unlink(missing_ok=True)


def _mirror_package(version, key):
    """问 Mirror酱 要 version 的下载信息 {"url", "sha256", "size", "update_type"}；问不到抛出 UpdateError（原因给玩家看）。"""
    _log("国内渠道：向 Mirror酱 要下载地址")
    try:
        answer = mirrorchyan.latest(key, timeout=update_check.TIMEOUT)
    except mirrorchyan.MirrorError as e:
        raise UpdateError(str(e)) from None
    if answer["version"] != version:
        raise UpdateError(f"Mirror酱 上暂时还没有 {version}（那边现在是 {answer['version']}），过一会儿再试")
    if answer["download"] is None:
        raise UpdateError("Mirror酱 没有给下载地址，请稍后再试")
    package = answer["download"]
    kind = "增量包" if package["update_type"] == "incremental" else "完整安装包"
    _log(f"Mirror酱 给的是{kind}（{_size_text(package['size'])}）")
    return package


def _mirror_get(package, part, version, task):
    _set_job(task, done=0, total=package["size"])
    kind = "增量包" if package["update_type"] == "incremental" else "安装包"
    _get({**package, "mirrors": []}, part, f"{version} 的{kind}（Mirror酱）", task, version)


class _Part:
    """正在下载的文件：下到哪里了，边写边算 SHA-256。"""

    def __init__(self, f, size, task):
        self.f, self.size, self.task = f, size, task
        self.cancel = task.cancel
        self.restart()

    def restart(self):
        """从头下（那条线路不支持接着下）。"""
        self.f.seek(0)
        self.f.truncate()
        self.digest, self.done = hashlib.sha256(), 0
        _set_job(self.task, done=0)

    def write(self, block):
        if self.done + len(block) > self.size:
            raise UpdateError("下载的文件比应有的大，已经停下。请稍后再试，或者去官网下载")
        self.f.write(block)
        self.digest.update(block)
        self.done += len(block)
        _set_job(self.task, done=self.done)


def _fetch(urls, part):
    """用各条线路（按顺序：国内线路 COS，最后是 dl.evotracker.cn）下载到下完，换线路时接着下。
    每条线路最多用 MAX_TURNS 次；都用完了还没下完，抛出最后一次的错误。"""
    lines = [{"url": u, "host": _host(u), "main": i == 0, "turns": 0, "speed": None} for i, u in enumerate(urls)]
    line, error = None, None
    while part.done < part.size:
        following = _next_line(lines, line)
        if following is None:
            raise error
        if line is not None:
            why = f"太慢（{_speed_text(error.speed)}）" if isinstance(error, _TooSlow) else f"出错（{_short(error)}）"
            where = "等一下再试，接着下" if following is line else f"换到 {following['host']} 接着下"
            _log(f"{line['host']} {why}，已下 {part.done / 2**20:.0f} / {part.size / 2**20:.0f} MB，{where}")
            if following is line and part.cancel.wait(RETRY_PAUSE):
                raise _Cancelled
        line = following
        line["turns"] += 1
        _set_job(part.task, mirror=not line["main"])
        try:
            _pull(line, part, lambda: any(other is not line and other["turns"] < MAX_TURNS for other in lines))
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500:
                line["turns"] = MAX_TURNS  # 这条线路上没有这个文件：不用再试它
            error = e
        except (OSError, http.client.HTTPException, _LineFailed, _TooSlow) as e:
            error = e


def _next_line(lines, current):
    """下一次用哪条线路：还没用过的按顺序来；都用过了，挑还能再用的里面上次最快的；没有别的了，才再用这一条。"""
    left = [line for line in lines if line["turns"] < MAX_TURNS]
    others = [line for line in left if line is not current]
    fresh = [line for line in others if line["turns"] == 0]
    if fresh:
        return fresh[0]
    if others:
        return max(others, key=lambda line: line["speed"] or 0)
    return current if any(line is current for line in left) else None


def _pull(line, part, can_switch):
    """用这条线路从 part.done 接着下到下完。每 SPEED_WINDOW 秒算一次速度，太慢、而且 can_switch() 时抛出 _TooSlow。"""
    headers = {"User-Agent": f"Evo/{APP_VERSION}"}
    if part.done:
        headers["Range"] = f"bytes={part.done}-"
    request = urllib.request.Request(line["url"], headers=headers)
    with urllib.request.urlopen(request, timeout=READ_TIMEOUT) as response:
        _check_response(line, response, part)
        window, got = time.monotonic(), 0
        while block := response.read(CHUNK):
            if part.cancel.is_set():
                raise _Cancelled
            part.write(block)
            got += len(block)
            elapsed = time.monotonic() - window
            if elapsed >= SPEED_WINDOW:
                line["speed"] = got / elapsed
                if line["speed"] < MIN_SPEED and part.done < part.size and can_switch():
                    raise _TooSlow(line["speed"])
                window, got = time.monotonic(), 0
    if part.done < part.size:
        raise _LineFailed("下载中途断了，请重试")


def _check_response(line, response, part):
    """服务器回的是不是要的那一段：接着下时应该是 206、从 part.done 开始；回 200 就是整个文件（从头下）。
    文件的总大小要和 latest.json 写的一样。"""
    wrong_size = "下载服务器上的安装包大小不对，请稍后再试，或者去官网下载"
    if response.status == 206:
        m = re.fullmatch(r"bytes (\d+)-\d+/(\d+)", response.headers.get("Content-Range", "").strip())
        if not m or int(m.group(1)) != part.done or int(m.group(2)) != part.size:
            raise _LineFailed(wrong_size)
    elif response.status == 200:
        length = response.headers.get("Content-Length", "")
        if length.isdigit() and int(length) != part.size:
            raise _LineFailed(wrong_size)
        if part.done:
            _log(f"{line['host']} 不支持接着下，从头下")
            part.restart()
    else:
        raise _LineFailed(f"下载服务器的回应不对（HTTP {response.status}），请稍后再试，或者去官网下载")


def _host(url):
    return urllib.parse.urlparse(url).hostname or url


def _size_text(size):
    return f"{size / 2**20:.0f} MB" if size >= 10 * 2**20 else f"{size / 2**20:.1f} MB"


def _speed_text(per_second):
    return f"{per_second / 2**20:.1f} MB/s" if per_second >= 2**20 else f"{per_second / 1024:.0f} KB/s"


def _short(e):
    """写进日志的出错原因（不给用户看）。"""
    return (str(e) or type(e).__name__)[:150]


def _describe(e):
    """下载、解压出错时给用户看的原因。"""
    if isinstance(e, urllib.error.HTTPError):
        return f"服务器上没有找到安装包（HTTP {e.code}），请稍后再试，或者去官网下载"
    if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
        return "网络太慢或断了（超时），请重试"
    if isinstance(e, urllib.error.URLError):
        return "连不上下载服务器（网络不通，或者服务器暂时不可用），请稍后再试"
    if isinstance(e, (ConnectionError, http.client.HTTPException)):
        return "下载中途断了（网络不稳），请重试"
    if isinstance(e, zipfile.BadZipFile):
        return "安装包打不开（文件坏了），请重试"
    return f"写入文件失败（{e.strerror or e}），请重试"


def check_folder(size, folder=None):
    """下载前确认程序文件夹能写入、硬盘空间够。不够时抛出 UpdateError。
    空间按压缩包的 5 倍算：压缩包 + 解压出来约 2.2 倍 + 换的时候再复制一份进程序文件夹。"""
    folder = folder or EXE_DIR
    # 带上线程编号：正在下旧版本的线程和改下新版本的线程可能同时来检查，不能用同一个探测文件
    probe = folder / f".evo-write-test-{os.getpid()}-{threading.get_ident()}"
    try:
        probe.write_bytes(b"")
        probe.unlink()
    except OSError:
        raise UpdateError(f"Evo 所在的文件夹（{folder}）不能写入，没法在 Evo 里更新。请去官网下载新版本") from None
    need, free = size * 5, shutil.disk_usage(folder).free
    if free < need:
        raise UpdateError(f"硬盘空间不够：更新要约 {need / 2**20:.0f} MB，{folder.anchor} 只剩 {free / 2**20:.0f} MB")


def extract(zip_path, target, version):
    """解压到 target（里面是 Evo/ 文件夹），确认有 Evo.exe 和 _internal，最后写 ready.json。
    直接解压到 target（不先解压到 target.tmp 再改名，见开头第 2 步）：Evo 只认有 ready.json 的（staged），
    所以 target 要么完整、要么不算数；出错就删掉解压了一半的。"""
    _clear_staging(target)
    try:
        with zipfile.ZipFile(zip_path) as z:
            for name in z.namelist():
                parts = PurePosixPath(name).parts
                if not parts or parts[0] != "Evo" or ".." in parts or "\\" in name or ":" in name:
                    raise UpdateError("安装包里的文件位置不对，已经停下")
            z.extractall(target)
        if not (target / "Evo" / "Evo.exe").is_file() or not (target / "Evo" / "_internal").is_dir():
            raise UpdateError("安装包里没有 Evo.exe，已经停下")
        _write_json(target / "ready.json", {"version": version})
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


# ---------- 安装（旧的 Evo 里） ----------

def start_install(version):
    """点了"安装并重新启动"：打开新版本的 Evo.exe 帮忙安装，确认它跑起来了，1 秒后让托盘程序退出。
    出问题抛出 UpdateError（旧的 Evo 照常运行）。"""
    global _task
    if not FROZEN or _hooks is None:
        raise UpdateError("只有打包好的 Evo 能在 Evo 里更新")
    reason = install_blocker()
    if reason:
        raise UpdateError(reason)
    if not staged(version):
        raise UpdateError("新版本还没下载好")
    with _lock:
        if _job.get("phase") in ("downloading", "extracting", "installing"):
            raise UpdateError("正在下载或安装，请稍等")
        task = _next_task()
        _task = task
        _job.clear()
        _job.update(phase="installing", version=version)
    try:
        check_folder(0)
        _launch_installer(version)
    except BaseException:
        _end_job(task)  # 只清掉这次安装的；别的线程要是已经开了新任务，不动它
        raise
    threading.Timer(QUIT_DELAY, _hooks["quit"]).start()


def _launch_installer(version):
    exe = UPDATE_DIR / version / "Evo" / "Evo.exe"
    started, pending = UPDATE_DIR / "started", UPDATE_DIR / "pending.json"
    for name in ("started", "result.json", "install.log"):
        (UPDATE_DIR / name).unlink(missing_ok=True)
    # 安装程序万一半路被杀掉、没写结果，下次打开 Evo 时靠这个知道"上次更新没有完成"
    _write_json(pending, {"from": APP_VERSION, "to": version, "time": f"{datetime.now():%Y-%m-%d %H:%M:%S}"})
    blocked = ("安装程序没能启动，可能被杀毒软件拦住了。可以把 Evo 所在的文件夹加入杀毒软件的信任后重试，"
               "或者去官网下载新版本")
    try:
        proc = spawn([str(exe), "--apply-update", str(EXE_DIR), "--wait-pid", str(os.getpid()),
                      "--from-version", APP_VERSION], exe.parent)
    except OSError:
        pending.unlink(missing_ok=True)
        raise UpdateError(blocked) from None
    deadline = time.monotonic() + STARTED_WAIT
    while not started.exists():
        if proc.poll() is not None or time.monotonic() > deadline:
            if proc.poll() is None:
                proc.kill()
            pending.unlink(missing_ok=True)
            raise UpdateError(blocked)
        time.sleep(0.1)


def spawn(args, cwd):
    """另开一个独立的进程：打开它的 Evo 退出后，它照样运行。
    去掉 PyInstaller 留在环境变量里的东西（PYINSTALLER_RESET_ENVIRONMENT）：新开的是另一个 Evo.exe，不是自己的子进程。"""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    kwargs = {"cwd": str(cwd), "env": env, "close_fds": True, "stdin": subprocess.DEVNULL,
              "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    try:
        return subprocess.Popen(args, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kwargs)
    except OSError:  # 所在的"作业"不允许脱离（比如从某些终端里打开的 Evo）：不脱离也能用
        return subprocess.Popen(args, creationflags=flags, **kwargs)


# ---------- 安装（新版本的 Evo.exe --apply-update 里） ----------

def apply_update(target, wait_pid, from_version):
    """新版本的 Evo.exe 带 --apply-update 运行时做的事（它在 _update/<版本号>/Evo 里运行，EXE_DIR 是那里）：
    等旧的 Evo 退出，换掉程序文件，打开换好的 Evo。结果写进程序文件夹的 _update/result.json，过程写进 install.log。"""
    target = Path(target).resolve()
    work = target / "_update"
    log = _file_log(work / "install.log")
    log(f"开始安装 {APP_VERSION}（原来是 {from_version}）：{EXE_DIR} → {target}")
    (work / "started").write_text("", encoding="utf-8")  # 告诉旧的 Evo：已经跑起来了，可以退出了
    result = {"from": from_version, "to": APP_VERSION, "ok": False}
    try:
        if not wait_exit(wait_pid, OLD_EXIT_WAIT):
            raise _OldStillRunning("原来的 Evo 2 分钟内没有退出，没有安装")
        replace_files(target, EXE_DIR, log)
        result["ok"] = True
        log("安装完成")
    except _OldStillRunning as e:  # 旧的还开着：什么也没动，也不能再开一个
        result["error"] = str(e)
        log(str(e))
        _finish(work, result)
        _message_box(f"Evo 更新没有完成：{e}。请右键托盘图标退出 Evo，再重新打开。")
        return
    except RestoreError as e:  # 程序文件夹可能缺东西，打不开了
        result["error"] = str(e)
        log(f"没装上，也没能恢复：\n{traceback.format_exc()}")
        _finish(work, result)
        _message_box(f"{e}\n\n请去官网 evotracker.cn 重新下载 Evo。你的战绩数据不受影响。")
        return
    except Exception as e:  # noqa: BLE001 不管什么错都要写结果、把 Evo 重新打开（已经恢复成原来的版本）
        result["error"] = str(e) or type(e).__name__
        log(f"没装上：\n{traceback.format_exc()}")
    _finish(work, result)
    log("重新打开 Evo")  # 先写：新打开的 Evo 会读完、删掉这份记录，打开以后再写就可能留下一个删不掉的新文件
    try:
        spawn([str(target / "Evo.exe")], target)
    except OSError as e:
        log(f"重新打开 Evo 失败：{e}")
        _message_box(f"Evo {'已更新到 ' + APP_VERSION if result['ok'] else '更新没装上'}，但没能自动打开。请双击 {target / 'Evo.exe'} 打开。")


class _OldStillRunning(Exception):
    pass


def _finish(work, result):
    """结果写进 result.json（新打开的 Evo 读），去掉"正在安装"的标记。"""
    _write_json(work / "result.json", result)
    (work / "pending.json").unlink(missing_ok=True)


def wait_exit(pid, timeout):
    """等这个进程退出，最多 timeout 秒。退出了（或者本来就没有）返回 True。"""
    if not pid:
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE：只能等它退出，别的什么也做不了
    if not handle:
        return True  # 已经退出了
    try:
        return k32.WaitForSingleObject(handle, int(timeout * 1000)) == 0  # WAIT_OBJECT_0
    finally:
        k32.CloseHandle(handle)


def kept(name):
    """程序文件夹里安装时不动的东西。"""
    return name in ("_update", "data_location.txt") or name.startswith(OLD_DIR)


def replace_files(target, new, log=print):
    """把 new（新版本的 Evo 文件夹）里的东西换进 target（程序文件夹）。旧的先挪进 target/_old_version，
    全部复制好才算装上；中途出错就删掉复制了一半的新文件、把旧的挪回来，抛出 UpdateError。
    连恢复都失败时抛出 RestoreError。"""
    names = sorted(p.name for p in new.iterdir() if not kept(p.name))
    replace = sorted({*names, "Evo.exe", "_internal"})
    old = target / OLD_DIR
    if old.exists():  # 上次留下的，还没删掉
        shutil.rmtree(old, ignore_errors=True)
        if old.exists():
            old = target / f"{OLD_DIR}-{time.strftime('%Y%m%d-%H%M%S')}"
    old.mkdir()
    moved, copied = [], []
    try:
        for name in replace:
            if (target / name).exists():
                _retry(os.replace, target / name, old / name)  # 旧的 Evo 刚退出时，文件可能还被占着几秒
                moved.append(name)
        log(f"旧文件已挪进 {old.name}：{'、'.join(moved)}")
        for name in names:
            copied.append(name)
            src, dst = new / name, target / name
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
        log(f"新文件已复制：{'、'.join(names)}")
    except Exception as e:
        log(f"出错了，恢复原来的版本：{e!r}")
        try:
            for name in copied:
                _remove(target / name)
            for name in moved:
                os.replace(old / name, target / name)
        except OSError as restore_error:
            raise RestoreError(f"更新没装上，也没能恢复原来的版本（{restore_error}）") from e
        reason = e.strerror if isinstance(e, OSError) and e.strerror else e
        raise UpdateError(f"更新没装上，已恢复原来的版本（{reason}）") from e


def _retry(func, *args):
    deadline = time.monotonic() + UNLOCK_WAIT
    while True:
        try:
            return func(*args)
        except PermissionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


def _remove(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def _message_box(text):
    """安装程序没有窗口，出了大问题只能弹个框告诉用户。"""
    try:
        ctypes.windll.user32.MessageBoxW(None, text, "Evo 更新", 0x30)  # 黄色感叹号
    except (AttributeError, OSError):
        print(text)


def _file_log(path):
    path.parent.mkdir(parents=True, exist_ok=True)

    def log(msg):
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")

    return log


# ---------- 装好以后（新打开的 Evo 里） ----------

def after_start(log):
    """打包好的 Evo 启动时调用：上次一键更新的结果写进日志、交给面板显示一次；1 分钟后清理装过的版本。
    返回这次是不是刚一键更新好（压缩包版这时原地变成安装版，见 installed.py）。"""
    result, pending = _read_json(UPDATE_DIR / "result.json"), _read_json(UPDATE_DIR / "pending.json")
    info = result or pending
    updated = False
    if info:
        details = _read_text(UPDATE_DIR / "install.log")
        if info.get("to") == APP_VERSION:  # 现在运行的就是要装的版本：装上了
            message = {"ok": True, "version": APP_VERSION, "from": info.get("from")}
            updated = True
            log(f"一键更新：已从 {info.get('from')} 更新到 {APP_VERSION}")
        else:
            error = (result or {}).get("error") or "安装程序没有做完，可能被杀毒软件拦住了"
            message = {"ok": False, "version": info.get("to"), "error": error}
            log(f"一键更新：{info.get('to')} 没装上（{error}）")
        if details:
            log("安装记录：\n" + details.rstrip())
        app_settings.set_value(RESULT_KEY, message)
    for name in ("result.json", "pending.json", "install.log", "started"):
        (UPDATE_DIR / name).unlink(missing_ok=True)
    timer = threading.Timer(CLEANUP_DELAY, cleanup)
    timer.daemon = True  # 1 分钟内退出 Evo 就不等它了，下次启动再删
    timer.start()
    return updated


def cleanup():
    """删掉 _update 里装过的（不比现在新的）版本、给它们留着的安装包（kept-<版本号>-….zip）、0.8.0 及以前留下的
    <版本号>.tmp，和换下来的旧版本。删不掉的（还被占用）下次启动再删。"""
    current = version_tuple(APP_VERSION)
    if UPDATE_DIR.is_dir():
        for p in UPDATE_DIR.iterdir():
            name = p.name.removesuffix(".tmp") if p.is_dir() else p.name.removeprefix(KEPT_PREFIX).split("-")[0]
            v = version_tuple(name)
            if v is None or v > current:
                continue
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.name.startswith(KEPT_PREFIX) and p.suffix == ".zip":
                p.unlink(missing_ok=True)
        try:
            UPDATE_DIR.rmdir()  # 空了就删掉
        except OSError:
            pass
    for p in EXE_DIR.glob(f"{OLD_DIR}*"):
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)


def _read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _read_text(path):
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
