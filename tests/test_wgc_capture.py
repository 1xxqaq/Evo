"""只抓 Apex 的窗口（wgc_capture.py，2026-11-30）：什么时候只抓窗口、什么时候退回截整个屏幕，日志里写清楚。

- 能不能只抓窗口：Windows 10（版本号 20348 以前）关不掉黄框，不用；太旧的 Windows 抓不了窗口
- 窗口模式时只要画游戏的那一块（去掉标题栏、边框），全屏、无边框窗口时是整张
- GameCamera：找到窗口就只抓窗口（截整个屏幕的那个关掉）；没找到先截整个屏幕，过几秒再找，窗口出来了换过去；
  窗口没了、出错了退回截整个屏幕（出错 3 次不再用）；Apex 一直在前台却 20 秒没有像样的画面（独占全屏？）不再用，
  切出去、最小化时不算；"本次记录"一行写用了哪几种
- 记录程序很久没看到游戏（NoGameWatch）：对局中 3 分钟没认出自己的界面和任何画面、Apex 在前台 → 写一行、重建截屏对象；
  这中间 dxcam 访问丢失过 → 要求新开记录程序；切出去、不在对局中时不管，每段只做一次
- dxcam 自己恢复截屏的说明也写进日志，访问丢失单独数
- 真的抓一个小窗口：尺寸是窗口里面的大小（不含标题栏），颜色对（Windows 10 上跳过）

运行：python tests/test_wgc_capture.py
"""

import ctypes
import logging
import subprocess
import sys
import time
from datetime import datetime
from unittest import mock

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import numpy as np  # noqa: E402
import cv2  # noqa: E402

import capture  # noqa: E402
import live_collect  # noqa: E402
import wgc_capture  # noqa: E402

GOOD = np.full((90, 160, 3), 120, np.uint8)
DARK = np.zeros((90, 160, 3), np.uint8)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeWindowCamera:
    """假的只抓窗口：按 frames 依次给（"error" = 出错，"gone" = 窗口没了），给完了一直给最后一张。"""

    opened = []

    def __init__(self, hwnd, frames=None):
        self.hwnd, self.frames = hwnd, list(frames if frames is not None else [GOOD])
        self.width, self.height, self.notes, self.released = 160, 90, [], False
        FakeWindowCamera.opened.append(self)

    def grab(self, new_frame_only=True):
        item = self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]
        if isinstance(item, str) and item == "error":
            raise OSError("测试：显卡重置")
        if isinstance(item, str) and item == "gone":
            raise wgc_capture.WindowGone("测试：窗口没了")
        return item

    def release(self):
        self.released = True


class FakeScreen:
    def __init__(self, method="dxcam"):
        self.method, self.width, self.height, self.released = method, 2560, 1440, False

    def grab(self, new_frame_only=True):
        return DARK

    def release(self):
        self.released = True


def make(window, build=26200, frames=None, front=lambda: True, screen_error=None):
    """建一个用假东西的 GameCamera。window：list，window[0] 是现在 Apex 的窗口句柄（None = 没有）。"""
    logs, clock, screens = [], Clock(), []

    def open_screen(log, restart):
        if screen_error is not None:
            raise screen_error
        screens.append((FakeScreen(), restart))
        return screens[-1][0], {"截法": "dxcam"}

    cam = wgc_capture.GameCamera(logs.append, find_window=lambda: window[0], in_front=front, clock=clock, build=build,
                                 open_window=lambda hwnd: FakeWindowCamera(hwnd, frames), open_screen=open_screen)
    return cam, logs, clock, screens


def tick(cam, clock, seconds=0.3, times=1):
    frame = None
    for _ in range(times):
        clock.now += seconds
        frame = cam.grab()
    return frame


def rules_checks():
    out = {}
    out["Windows 11（版本号 22631、26200）：能只抓窗口"] = (wgc_capture.supported(22631) == (True, None)
                                                  and wgc_capture.supported(26200)[0])
    ok, why = wgc_capture.supported(19045)
    out[f"Windows 10（19045）：不用，原因是黄框关不掉（{why}）"] = not ok and "黄框" in why
    ok, why = wgc_capture.supported(17763)
    out[f"太旧的 Windows（17763）：抓不了窗口（{why}）"] = not ok and "1903" in why
    # 窗口模式：外框 (100, 100)–(1702, 1032)，客户区 (101, 131)–(1701, 1031)（标题栏 31、边框 1）
    out["窗口模式：去掉标题栏和边框"] = wgc_capture.client_box((100, 100, 1702, 1032), (101, 131, 1701, 1031),
                                                     (1602, 932)) == (1, 31, 1600, 900)
    out["全屏、无边框窗口：整张"] = wgc_capture.client_box((0, 0, 2560, 1440), (0, 0, 2560, 1440),
                                                (2560, 1440)) == (0, 0, 2560, 1440)
    out["读不到客户区（最小化等）：整张"] = wgc_capture.client_box((0, 0, 800, 600), None, (800, 600)) == (0, 0, 800, 600)
    out["客户区比抓到的画面还大（窗口正在变大小）：不越界"] = wgc_capture.client_box(
        (0, 0, 1000, 700), (0, 30, 1280, 750), (1000, 700)) == (0, 30, 1000, 670)
    return out


def camera_checks():
    out = {}
    window = [111]
    cam, logs, clock, screens = make(window)
    frame = tick(cam, clock)
    out[f"找到了 Apex 的窗口：只抓窗口，不建截整个屏幕的（{logs}）"] = (
        cam.method == "wgc" and cam.label == "只抓 Apex 的窗口" and frame is GOOD and screens == []
        and "截屏：只抓 Apex 的窗口（Windows Graphics Capture，游戏画面 160×90）" in logs[0])

    cam, logs, clock, screens = make([111], build=19045)
    out[f"Windows 10：截整个屏幕，日志写着黄框关不掉；第一次建的时候可以要求新开记录程序（{logs}）"] = (
        cam.method == "dxcam" and cam.label == "dxcam" and screens[0][1] is True and len(logs) == 1
        and "没有只抓 Apex 的窗口（Windows 10 上只抓窗口时屏幕上会有一圈黄框" in logs[0] and tick(cam, clock) is DARK)

    try:
        make([None], screen_error=capture.NeedRestart("测试：刚设成节能"))
        restarted = False
    except capture.NeedRestart:
        restarted = True
    out["没找到窗口、dxcam 要新开记录程序（刚设成「节能」）：照旧抛出 NeedRestart"] = restarted

    window = [None]
    cam, logs, clock, screens = make(window)
    first = tick(cam, clock)
    window[0] = 222
    tick(cam, clock, times=10)  # 3 秒：还没到再找的时候
    still = cam.method
    tick(cam, clock, times=10)
    out[f"刚启动没找到窗口：先截整个屏幕，过 5 秒再找，窗口出来了换成只抓窗口、截整个屏幕的关掉（{logs}）"] = (
        first is DARK and "还没找到 Apex 的窗口，过几秒再找" in logs[0] and still == "dxcam" and cam.method == "wgc"
        and cam.hwnd == 222 and screens[0][0].released)

    window[0] = 333
    tick(cam, clock, seconds=6)
    out["Apex 换了窗口：跟着换"] = cam.method == "wgc" and cam.hwnd == 333 and FakeWindowCamera.opened[-2].released
    window[0] = None
    tick(cam, clock, seconds=6)
    out[f"窗口没了：截整个屏幕，日志写着（{logs[-1]}）"] = (
        cam.method == "dxcam" and "Apex 的窗口没了，先截整个主显示器（dxcam），过几秒再找" in logs[-1])
    out[f"\"本次记录\"写用了哪几种（{cam.summary()}）"] = cam.summary() == "截屏用了 只抓 Apex 的窗口、dxcam"

    cam, logs, clock, screens = make([111], frames=[GOOD, "gone", GOOD])
    tick(cam, clock)
    got = tick(cam, clock)
    out[f"抓的时候发现窗口没了（找窗口还是旧的，又建一次）：这张不给（{logs}）"] = got is None and cam.method == "wgc"

    window = [111]
    cam, logs, clock, screens = make(window, frames=["error"])
    got = tick(cam, clock)
    out[f"只抓窗口出错：这张就从截整个屏幕拿，日志写着出错和\"过几秒再试\"（{logs[-1]}）"] = (
        got is DARK and cam.method == "dxcam" and "只抓 Apex 的窗口出错（OSError: 测试：显卡重置），改成截整个主显示器（dxcam），过几秒再试"
        in logs[-1] and screens[0][1] is False)
    tick(cam, clock, seconds=6)
    tick(cam, clock, seconds=6)
    out[f"出错 3 次：这次记录不再用只抓窗口（{logs[-1]}）"] = (
        cam.blocked is not None and "这次记录不再用只抓窗口" in logs[-1] and cam.fallbacks == 3)
    opened = len(FakeWindowCamera.opened)
    tick(cam, clock, seconds=6)
    out["不再用以后不再去建"] = len(FakeWindowCamera.opened) == opened and cam.method == "dxcam"

    front = [False]
    cam, logs, clock, screens = make([111], frames=[GOOD] + [None] * 400, front=lambda: front[0])
    tick(cam, clock, times=200)  # 60 秒没有新画面，Apex 不在前台（切出去、最小化）
    away = cam.method
    front[0] = True
    tick(cam, clock, times=50)  # 回到前台 15 秒
    back = cam.method
    tick(cam, clock, times=50)
    out[f"切出去时没有新画面不算；回到前台 20 秒还是没有：退回截整个屏幕、不再用（{logs[-1]}）"] = (
        away == "wgc" and back == "wgc" and cam.method == "dxcam" and cam.blocked
        and "已经 20 秒没截到画面（Apex 一直在前台，可能是独占全屏），改成截整个主显示器（dxcam），这次记录不再用只抓窗口" in logs[-1])

    cam, logs, clock, screens = make([111], frames=[GOOD] + [DARK] * 100 + [GOOD] * 5)
    tick(cam, clock, times=110)
    out["全黑一会儿（30 秒以内，比如加载）又有画面：照旧只抓窗口"] = cam.method == "wgc"

    cam, logs, clock, screens = make([111])
    cam.reset("对局中很久没看到游戏")
    out[f"重建：重新找窗口、重新只抓（{logs[-2:]}）"] = (
        cam.method == "wgc" and FakeWindowCamera.opened[-2].released
        and "对局中很久没看到游戏，重新找 Apex 的窗口、重新开始只抓窗口" in logs[-2])
    cam.release()
    out["用完：都关掉"] = FakeWindowCamera.opened[-1].released and cam.wgc is None
    return out


def no_game_checks():
    out = {}
    t0 = datetime(2026, 11, 30, 14, 28, 23)
    logs, asked = [], []

    def front():
        asked.append(1)
        return True

    watch = live_collect.NoGameWatch(logs.append, in_front=front)
    got = [watch.update(True, True, 0, t0)]
    got += [watch.update(False, True, s, t0, label="只抓 Apex 的窗口") for s in range(1, 179)]
    early = [g for g in got if g]
    got = [watch.update(False, True, s, t0, label="只抓 Apex 的窗口") for s in range(181, 400)]
    out[f"对局中 3 分钟没看到游戏、Apex 在前台：写一行、重建截屏对象，这一段只做一次（{logs}）"] = (
        early == [] and got.count("reset") == 1 and len(logs) == 1 and "对局中已经 3 分钟没看到游戏" in logs[0]
        and "截屏：只抓 Apex 的窗口" in logs[0] and len(asked) == 1)
    watch.update(True, True, 400, t0)
    again = [watch.update(False, True, s, t0) for s in range(401, 600)]
    out["又看到游戏以后从头算"] = again.count("reset") == 1

    logs = []
    watch = live_collect.NoGameWatch(logs.append, in_front=lambda: True)
    watch.update(True, True, 0, t0, losses=1)
    got = [watch.update(False, True, s, t0, losses=3, label="dxcam") for s in range(1, 200)]
    out[f"这中间 dxcam 访问丢失过：要求新开记录程序（{logs}）"] = (
        got.count("restart") == 1 and "这中间截屏访问丢失过" in logs[0])

    asked = []
    watch = live_collect.NoGameWatch(logs.append, in_front=lambda: asked.append(1) or False)
    watch.update(True, True, 0, t0)
    got = [watch.update(False, True, s / 10, t0) for s in range(10, 3000)]  # 每 0.1 秒一张，到 300 秒
    out[f"切出去了（不在前台）：不管，最多每 30 秒问一次（问了 {len(asked)} 次）"] = not any(got) and len(asked) == 4

    watch = live_collect.NoGameWatch(logs.append, in_front=lambda: True)
    watch.update(True, False, 0, t0)
    got = [watch.update(False, False, s, t0) for s in range(1, 400)]
    out["不在对局中（大厅里逛商店等）：不管"] = not any(got)
    return out


def dxcam_log_checks():
    logs, clock = [], [100.0]
    handler = capture.DxcamWarnings.attach(logs.append, clock=lambda: clock[0])
    try:
        logging.getLogger("dxcam.core.dxgi_duplicator").warning(
            "Desktop duplication access loss/system transition detected (HRESULT=0x%08X). "
            "Triggering output-change recovery.", 0x887A0026)
        logging.getLogger("dxcam.dxcam").warning("Output change/access loss detected (backend=%s, output=%dx%d).",
                                                 "dxgi", 2560, 1440)
        logging.getLogger("dxcam.dxcam").info("Output recovery: %dx%d@%d -> %dx%d@%d, region=%s.",
                                              2560, 1440, 0, 2560, 1440, 0, (0, 0, 2560, 1440))
        logging.getLogger("dxcam.dxcam").info("Dropping released DXCamera instance for device=%s.", 0)
    finally:
        handler.detach()
    return {f"dxcam 恢复截屏的说明也写进日志，别的普通信息不写；访问丢失单独数（{logs}）": (
        len(logs) == 3 and logs[2].endswith("dxcam 恢复：Output recovery: 2560x1440@0 -> 2560x1440@0, region=(0, 0, 2560, 1440).")
        and handler.count == 2 and handler.losses == 2)}


WINDOW = """
import tkinter as tk
root = tk.Tk()
root.title("Evo WGC test")
root.geometry("400x300+120+120")
root.configure(bg="#3366cc")
root.mainloop()
"""


def real_checks():
    ok, why = wgc_capture.supported()
    if not ok:
        print(f"（跳过真的抓窗口：{why}）")
        return {}
    user32 = ctypes.windll.user32
    proc = subprocess.Popen([sys.executable, "-I", "-c", WINDOW])
    try:
        hwnd = 0
        for _ in range(100):
            hwnd = user32.FindWindowW(None, "Evo WGC test")
            if hwnd:
                break
            time.sleep(0.1)
        time.sleep(0.8)
        cam = wgc_capture.WgcWindowCamera(hwnd)
        frame = None
        for _ in range(40):
            frame = cam.grab()
            if frame is not None:
                break
            time.sleep(0.05)
        size = cam._client_size()
        cam.release()
    finally:
        proc.kill()
        proc.wait(timeout=10)
    shape = None if frame is None else frame.shape
    color = None if frame is None else frame[shape[0] // 2, shape[1] // 2].tolist()
    return {f"真的抓一个小窗口：大小是窗口里面的（{shape}，客户区 {size}），颜色对（{color}，应为 [204, 102, 51]）": (
        frame is not None and size is not None and shape[:2] == (size[1], size[0])
        and all(abs(a - b) <= 2 for a, b in zip(color, [204, 102, 51])))}


def collect_threads_checks():
    """从真正的采集入口启动：截屏对象建立前就限制线程，重开记录也生效。"""
    checks = {}
    previous = cv2.getNumThreads()

    class StopBeforeCapture(Exception):
        pass

    def open_camera(log):
        checks[f"从 {start_threads} 个线程启动记录，建截屏对象前 OpenCV 已限制为单线程"] = cv2.getNumThreads() == 1
        raise StopBeforeCapture

    try:
        for start_threads in (4, 2):
            cv2.setNumThreads(start_threads)
            with mock.patch.object(wgc_capture, "GameCamera", side_effect=open_camera):
                try:
                    live_collect.collect(log=lambda text: None)
                except StopBeforeCapture:
                    pass
        # 和玩家同尺寸的帧：线程数变化不能改变交给识别的像素。
        bgra = np.random.default_rng(67).integers(0, 256, (1600, 2560, 4), dtype=np.uint8)
        cv2.setNumThreads(4)
        parallel = cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)
        cv2.setNumThreads(1)
        serial = cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)
        checks["2560×1600 的截图转色，单线程和多线程逐像素一致"] = np.array_equal(parallel, serial)
    finally:
        cv2.setNumThreads(previous)
    return checks


def main():
    print("只抓 Apex 的窗口（wgc_capture.py）：什么时候只抓窗口、什么时候退回截整个屏幕；很久没看到游戏时重建截屏对象")
    checks = {**rules_checks(), **camera_checks(), **no_game_checks(), **dxcam_log_checks(),
              **collect_threads_checks(), **real_checks()}
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
