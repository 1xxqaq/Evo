"""手动录制开关（2026-12-04）：在录像页顶部和托盘右键菜单里随时开始 / 停止录制，不受对局状态限制（大厅、靶场、桌面都能录）。

不注册全局键盘钩子（遵循项目原则 1）。
- 跨进程状态文件（DATA_DIR / recording_active.json）：记录子进程（match_recording）自动录制与主进程手动录制互斥，
  防止同时抢占内置 OBS 或玩家自己的 OBS；写文件时记录进程号，若对应进程已退出自动视为过期清理
- ManualRecorder：后台线程启停录制、定期 poll 检查 OBS 状态、录完转成 MP4 存进录像文件夹（标记 match.manual=True），
  并触发 on_change 刷新托盘菜单；Evo 退出时 shutdown() 负责把还在录的那段收尾保存
- 不加载识别用的库（cv2 / RapidOCR），面板与托盘进程都可直接导入。
"""

import atexit
import json
import logging
import os
import threading
import time
from pathlib import Path

import app_settings
import game_detect
import obs_control
import obs_engine
import process_info
import recorder
from paths import DATA_DIR

log = logging.getLogger("evo")
ACTIVE_FILE = "recording_active.json"
DEFAULT_LIMIT_GB = 30
POLL_SECONDS = 2.0


def _active_path(data_dir=DATA_DIR):
    return Path(data_dir) / ACTIVE_FILE


def active_session(data_dir=DATA_DIR, alive_pids=None):
    """当前正在进行的录像会话 {"kind": "manual" | "auto", "pid": int, "started": float}，没有或进程已退返回 None。"""
    path = _active_path(data_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        kind = data.get("kind")
        pid = int(data.get("pid") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if kind not in ("manual", "auto") or pid <= 0:
        return None
    alive = pid in alive_pids if alive_pids is not None else process_info.alive(pid)
    if not alive:
        path.unlink(missing_ok=True)
        return None
    return {"kind": kind, "pid": pid, "started": float(data.get("started") or 0.0)}


def busy_by(kind, data_dir=DATA_DIR, alive_pids=None):
    """是否正被另一路录制（kind = "manual" 或 "auto"）占用。"""
    cur = active_session(data_dir, alive_pids=alive_pids)
    return cur is not None and cur["kind"] == kind


def claim(kind, data_dir=DATA_DIR, pid=None):
    """开录前占位：没被另一路录制占用时登记上、返回 True，已占用返回 False。

    检查"有没有另一路在录"和登记自己是两步，两边同时开录时可能都检查通过、一起开两路 OBS。
    用 .claim 文件做跨进程锁把这两步圈起来；锁里写着 pid，上一个进程崩了留下的锁按 pid 清掉。
    """
    path = _active_path(data_dir)
    lock = path.with_suffix(".claim")
    owner = pid if pid is not None else os.getpid()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    for attempt in (0, 1):  # 第二次：清掉崩掉的进程留下的锁以后重抢
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                stale = int(json.loads(lock.read_text(encoding="utf-8")).get("pid") or 0)
            except (OSError, ValueError, TypeError, AttributeError):
                stale = 0
            if attempt or not stale or process_info.alive(stale):
                return False  # 别人正占着
            lock.unlink(missing_ok=True)
            continue
        except OSError:
            log.warning("手动/自动录制的互斥登记写不进数据文件夹，这次不拦（照旧能录）")
            return True
        try:
            os.write(fd, json.dumps({"pid": owner}).encode())
        finally:
            os.close(fd)
        break
    else:
        return False
    try:
        cur = active_session(data_dir)
        if cur is not None and cur["kind"] != kind:
            return False
        mark_active(kind, data_dir, pid=owner)
        return True
    finally:
        lock.unlink(missing_ok=True)


def mark_active(kind, data_dir=DATA_DIR, pid=None):
    """登记当前进程正在录制（原子写入）。"""
    path = _active_path(data_dir)
    payload = {"kind": kind, "pid": pid if pid is not None else os.getpid(), "started": time.time()}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def clear_active(kind, data_dir=DATA_DIR, pid=None):
    """结束录制时清掉登记文件（只清属于自己这一路的）。"""
    path = _active_path(data_dir)
    if not path.is_file():
        return
    owner = pid if pid is not None else os.getpid()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("kind") == kind and int(data.get("pid") or 0) == owner:
            path.unlink(missing_ok=True)
    except (OSError, ValueError, TypeError):
        pass


def _apex_pid():
    for pid, name in game_detect.processes():
        if name in game_detect.GAME_PROCESSES:
            return pid
    return None


class ManualRecorder:
    """手动录制控制器：状态机 idle → starting → recording → stopping → idle，线程安全。"""

    def __init__(self, settings=app_settings.load, data_dir=DATA_DIR, factory=obs_engine.EmbeddedRecording,
                 obs_factory=obs_control.ObsRecording, obs=obs_control, find_pid=_apex_pid,
                 find_ffmpeg=recorder.find_ffmpeg, find_obs_dir=obs_engine.find_dir,
                 logger=None, clock=time.monotonic):
        self._settings = settings
        self.data_dir = Path(data_dir)
        self._factory = factory
        self._obs_factory = obs_factory
        self._obs = obs
        self._find_pid = find_pid
        self._find_ffmpeg = find_ffmpeg
        self._find_obs_dir = find_obs_dir
        self._log = logger or (lambda msg: log.info("%s", msg))
        self._clock = clock
        self._lock = threading.Lock()
        self._ready_key = None  # status() 按录制策略缓存"能不能录"的结果：设置变了才重探
        self._ready = (False, "")
        self._state = "idle"
        self._rec = None
        self._started = None
        self._limit = DEFAULT_LIMIT_GB * 2 ** 30
        self._error = None
        self._last_saved = None
        self._stop_watch = threading.Event()
        self._on_change = None
        self._worker = None

    def set_on_change(self, callback):
        self._on_change = callback

    def _notify(self):
        cb = self._on_change
        if cb:
            try:
                cb()
            except Exception:  # noqa: BLE001 回调异常不影响录像状态
                pass

    def can_record(self, settings=None):
        """当前环境是否具备手动录制条件，返回 (ok, 不可用原因)。不要求开启「录下每一局」。"""
        settings = self._settings() if settings is None else settings
        if not self._find_ffmpeg(settings.get("recording_ffmpeg"), self.data_dir):
            return False, "找不到录像要用的组件（ffmpeg，安装包里自带）：这可能是安装包不完整，请重新安装 Evo"
        if obs_control.strategy(settings) == "obs":
            return True, ""
        if self._find_obs_dir() is None:
            return False, "找不到内置的 OBS（Evo 文件夹里的 obs）"
        return True, ""

    def refresh_ready(self, force=False):
        """主动探测一次能不能录，之后只在录制策略 / ffmpeg 路径变了时重探；点开始失败时 force=True 再探。"""
        settings = self._settings()
        key = (obs_control.strategy(settings), settings.get("recording_ffmpeg"))
        if force or key != self._ready_key:
            self._ready = self.can_record(settings)
            self._ready_key = key
        return self._ready

    def status(self):
        with self._lock:
            state = self._state
            elapsed = max(0, int(self._clock() - self._started)) if state == "recording" and self._started is not None else 0
            error = self._error
            last_saved = self._last_saved
        ready = self.refresh_ready()
        ok, reason = ready
        auto = busy_by("auto", self.data_dir)
        return {
            "state": state,
            "elapsed": elapsed,
            "auto_recording": auto,
            "available": ok,
            "reason": reason,
            "error": error,
            "last_saved": last_saved,
        }

    def start(self):
        """异步启动手动录制。立即可启动返回 (True, None)，不能启动返回 (False, 原因)。"""
        with self._lock:
            if self._state in ("starting", "recording"):
                return False, "正在手动录制中"
            if self._state == "stopping":
                return False, "上一段手动录像正在保存，稍等一下"
            if busy_by("auto", self.data_dir):
                return False, "正在自动录制当前对局，结束后再手动录制"
            settings = self._settings()
            ok, reason = self.refresh_ready()
            if not ok:
                ok, reason = self.refresh_ready(force=True)
            if not ok:
                return False, reason
            self._state = "starting"
            self._error = None
            self._last_saved = None
            self._stop_watch.clear()
        self._notify()
        worker = threading.Thread(target=self._run_start, args=(settings,), name="手动录制启动", daemon=True)
        self._worker = worker
        worker.start()
        return True, None

    def _run_start(self, settings):
        if not claim("manual", self.data_dir):  # 自动录制抢先开了（两边同时点）：别开第二路
            with self._lock:
                self._state = "idle"
                self._error = "正在自动录制当前对局，结束后再手动录制"
            self._log("手动录像：自动录制刚开始，这一局手动不录了")
            self._notify()
            return
        try:
            rules = recorder.load_rules()
            ffmpeg = self._find_ffmpeg(settings.get("recording_ffmpeg"), self.data_dir)
            out_dir = Path(settings.get("recording_dir") or self.data_dir / "recordings")
            opts = recorder.options_from(settings, rules)
            if obs_control.strategy(settings) == "obs":
                if not self._obs.running():
                    exe = self._obs.find_exe(settings)
                    if exe is None:
                        raise recorder.RecordingUnavailable("录制策略选的是 OBS，但这台电脑上没找到 OBS")
                    if not self._obs.launch(exe):
                        raise recorder.RecordingUnavailable(f"打不开 OBS（{exe}）")
                    raise recorder.RecordingUnavailable("已帮你打开 OBS，等它启动好再点一次开始录制")
                rec = self._obs_factory(ffmpeg, opts, out_dir, log=self._log, rules=rules, settings=settings)
            else:
                rec = self._factory(ffmpeg, opts, out_dir, log=self._log, rules=rules)
            rec.start(self._find_pid())
        except Exception as e:  # noqa: BLE001
            clear_active("manual", self.data_dir)  # 占位已经登记了：没开成要放开
            msg = str(e) or "启动手动录制失败"
            self._log(f"手动录像：启动失败（{msg}）")
            with self._lock:
                self._state = "idle"
                self._error = msg
            self._notify()
            return
        with self._lock:
            self._rec = rec
            self._started = self._clock()
            self._limit = float(settings.get("recording_limit_gb", DEFAULT_LIMIT_GB)) * 2 ** 30
            self._state = "recording"
        self._log("手动录像：开始录制")
        self._notify()
        threading.Thread(target=self._watch, args=(rec,), name="手动录制监控", daemon=True).start()

    def _watch(self, rec):
        while not self._stop_watch.wait(POLL_SECONDS):
            with self._lock:
                if self._state != "recording" or self._rec is not rec:
                    return
            try:
                rec.poll()
            except Exception:  # noqa: BLE001
                pass
            if getattr(rec, "lost", False):
                self._log("手动录像：检测到录制提前停止，正在保存已录片段")
                self.stop()
                return

    def stop(self, wait=False):
        """停止手动录制并在后台保存 MP4。wait=True 时等待保存完（退出 Evo 时用）。"""
        with self._lock:
            if self._state != "recording" or self._rec is None:
                return False, "当前没有在手动录制"
            rec = self._rec
            limit = self._limit
            self._rec = None
            self._started = None
            self._state = "stopping"
            self._stop_watch.set()
        self._notify()
        worker = threading.Thread(target=self._run_stop, args=(rec, limit), name="手动录制收尾", daemon=True)
        self._worker = worker
        worker.start()
        if wait:
            worker.join(60)
        return True, None

    def _run_stop(self, rec, limit):
        saved_id, err = None, None
        try:
            path = rec.finish({"manual": True})
            if path is not None:
                saved_id = f"{path.parent.name}/{path.stem}"
                recorder.enforce_limit(rec.out_dir, limit, log=self._log)
                self._log(f"手动录像：已保存 {path.name}")
            else:
                err = "没保存成手动录像（没有录到有效画面）"
                self._log(f"手动录像：{err}")
        except Exception as e:  # noqa: BLE001
            err = f"保存手动录像失败：{e}"
            self._log(f"手动录像：{err}")
        finally:
            clear_active("manual", self.data_dir)
            with self._lock:
                self._state = "idle"
                self._last_saved = saved_id
                self._error = err
            self._notify()

    def shutdown(self):
        """Evo 退出前：若正在手动录制，同步停下并保存；正在启动/收尾时等一下。"""
        with self._lock:
            state = self._state
            worker = self._worker
        if state == "recording":
            self.stop(wait=True)
        elif state in ("starting", "stopping") and worker is not None:
            worker.join(15)
            with self._lock:
                still = self._state == "recording"
            if still:
                self.stop(wait=True)
        clear_active("manual", self.data_dir)


controller = ManualRecorder()
atexit.register(lambda: clear_active("manual"))
