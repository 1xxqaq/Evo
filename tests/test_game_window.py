"""Apex 的窗口开在哪块显示器上（game_window.py）：Evo 只截主显示器，游戏开在副屏时记不到，总览页醒目地提示、日志里写清楚
（2026-11-29 一位玩家打了排位没记录、没提示音，日志里分不清是不是开在了副屏）。

- 真的问 Windows：显示设置的结构 220 字节、主显示器读得到分辨率；开一个测试窗口，按进程号找到它，它在主显示器上；
  游戏没开时返回空
- 提示条上那句"游戏在哪块屏幕上"：两块一样大、读不到时不写；读出错当作没事（不提示）
- 日志（ScreenWatch）：只在变了的时候写（有几块显示器时第一次看到窗口、挪到副屏、挪回来），一块显示器时不写；游戏关了从头算
- 窗口模式（在主显示器上、游戏画面没铺满，Apex 视频设置里也不是全屏 / 无边框窗口）：连续 3 次才写日志（刚启动时窗口
  大小还在变），最小化了不算，铺满了再写一行；视频设置里是全屏、无边框窗口时不算（全屏切出去的那一下）
- 托盘程序：游戏开着才看，出了没想到的错只写一次、这次游戏开着时不再看，关了游戏重新看
- 总览页：开在副屏上、开成窗口模式时最上面有提示条（没有对局时也有），没事时藏着；GET /game/screen 给页面问

运行：python tests/test_game_window.py
"""

import ctypes
import logging
import subprocess
import sys
import time

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import evo_app  # noqa: E402
import game_window  # noqa: E402
import panel_app  # noqa: E402
import storage  # noqa: E402
from recorder import find_window  # noqa: E402

WINDOW_CHILD = r"""
import tkinter as tk
root = tk.Tk()
root.title("Evo 显示器测试窗口")
root.geometry("400x300+40+40")
root.after(8000, root.destroy)
print("ready", flush=True)
root.mainloop()
"""

OFF = {"primary": False, "size": (1920, 1080), "primary_size": (2560, 1440), "monitors": 2, "fills": True,
       "game_size": (1920, 1080)}
ON = {"primary": True, "size": (2560, 1440), "primary_size": (2560, 1440), "monitors": 2, "fills": True,
      "game_size": (2560, 1440)}
ALONE = {"primary": True, "size": (1920, 1080), "primary_size": (1920, 1080), "monitors": 1, "fills": True,
         "game_size": (1920, 1080)}
WIN = {"primary": True, "size": (2560, 1440), "primary_size": (2560, 1440), "monitors": 1, "fills": False,
       "game_size": (1600, 900)}  # 窗口模式：在主显示器上，游戏画面没铺满
ICON = {**WIN, "fills": None, "game_size": None}  # 最小化了（切出去）
QUIET = {"off_primary": False, "hint": "", "windowed": False, "windowed_hint": ""}


def windows_checks(out):
    primary = game_window.primary_monitor()
    out[f"显示设置的结构 220 字节（{ctypes.sizeof(game_window.DEVMODEW)}），主显示器读得到分辨率（{primary}）"] = (
        ctypes.sizeof(game_window.DEVMODEW) == 220 and primary["primary"] and primary["size"][0] > 0)
    base = getattr(sys, "_base_executable", sys.executable)  # 虚拟环境的 python.exe 会再开一个真正的 Python：窗口在那个进程里
    child = subprocess.Popen([base, "-c", WINDOW_CHILD], stdout=subprocess.PIPE, text=True)
    pid = game_window.game_pid
    try:
        child.stdout.readline()
        time.sleep(0.5)
        hwnd = find_window(child.pid)
        game_window.game_pid = lambda names=None: child.pid  # 把测试窗口当成游戏
        found = game_window.game_screen()
    finally:
        game_window.game_pid = pid
        child.kill()
    out[f"测试窗口（{hwnd}）在主显示器上：{found}"] = (
        bool(hwnd) and found is not None and found["primary"] and found["size"] == primary["size"]
        and found["primary_size"] == primary["size"] and found["monitors"] == game_window.monitor_count() >= 1)
    out["测试窗口（400×300）没铺满主显示器，读得出它里面多大"] = (
        found is not None and found["fills"] is False and 0 < found["game_size"][0] < primary["size"][0])
    out["游戏没开：返回空，提示条不显示，也不知道 Apex 在不在前台"] = (
        game_window.game_screen({"no-such-game.exe"}) is None and game_window.panel_view(lambda: None) == QUIET
        and game_window.game_in_front({"no-such-game.exe"}) is None)


def hint_checks(out):
    off = game_window.panel_view(lambda: OFF)
    out[f"开在副屏上：提示，写上两块屏幕的分辨率（{off}）"] = (
        off["off_primary"] and off["hint"] == "游戏现在在 1920×1080 的那块屏幕上，主显示器是 2560×1440。")
    same = game_window.panel_view(lambda: {**OFF, "size": (2560, 1440)})
    unknown = game_window.panel_view(lambda: {**OFF, "size": None})
    out["两块一样大、分辨率读不到：照样提示，只是不写是哪块"] = (
        same == {**QUIET, "off_primary": True} and unknown == {**QUIET, "off_primary": True})

    def broken():
        raise OSError("读不到")

    out["在主显示器上、读出错：不提示"] = (game_window.panel_view(lambda: ON)["off_primary"] is False
                                  and game_window.panel_view(broken)["off_primary"] is False)


def windowed_checks(out):
    out["铺没铺满：每条边差 2 像素以内算铺满"] = (
        game_window.covers((0, 0, 2560, 1440), (0, 0, 2560, 1440))
        and game_window.covers((1, 0, 2560, 1442), (0, 0, 2560, 1440))
        and not game_window.covers((0, 31, 2560, 1471), (0, 0, 2560, 1440))
        and not game_window.covers((0, 0, 1600, 900), (0, 0, 2560, 1440)))
    modes = [game_window.video_mode(cfg) for cfg in (
        {"setting.fullscreen": "1", "setting.nowindowborder": "1"}, {"setting.fullscreen": "0", "setting.nowindowborder": "1"},
        {"setting.fullscreen": "0", "setting.nowindowborder": "0"}, {"setting.defaultres": "2560"})]
    read = game_window.game_aspect.read_video_config

    def corrupt(path=None):
        raise UnicodeDecodeError("utf-16", b"\xff", 0, 1, "测试：文件坏了")

    try:
        game_window.game_aspect.read_video_config = corrupt
        broken = game_window.video_mode()
    finally:
        game_window.game_aspect.read_video_config = read
    out[f"Apex 视频设置里的显示模式：全屏、无边框窗口、窗口，没有这一项、文件坏了算读不到（{modes}）"] = (
        modes == ["全屏", "无边框窗口", "窗口", None] and broken is None)

    def mode(value):
        return lambda: value

    out["没铺满、视频设置里是窗口模式（或读不到）：算窗口模式"] = (
        game_window.windowed_mode(WIN, mode("窗口")) == "窗口" and game_window.windowed_mode(WIN, mode(None)) == "读不到")
    out["视频设置里是全屏、无边框窗口：不算（全屏切出去、窗口还没缩小的那一下）"] = (
        game_window.windowed_mode(WIN, mode("全屏")) is None and game_window.windowed_mode(WIN, mode("无边框窗口")) is None)

    def never():
        raise AssertionError("铺满了、在副屏上、最小化了时不该读视频设置")

    out["铺满了、在副屏上（另有提示）、最小化了、游戏没开：不算，也不读视频设置"] = all(
        game_window.windowed_mode(s, never) is None for s in (ON, {**OFF, "fills": False}, ICON, None))
    view = game_window.panel_view(lambda: WIN, mode("窗口"))
    out[f"提示条：窗口模式时提示，写上游戏画面多大（{view}）"] = view == {
        **QUIET, "windowed": True, "windowed_hint": "游戏画面现在是 1600×900，主显示器是 2560×1440。"}
    out["提示条：视频设置里是全屏时不提示"] = game_window.panel_view(lambda: WIN, mode("全屏")) == QUIET

    logs, reads = [], []

    def counted():
        reads.append(1)
        return "窗口"

    seen = iter([WIN, WIN, ON, WIN, WIN, WIN, WIN, ICON, WIN, ON, ON])
    watch = game_window.ScreenWatch(logs.append, look=lambda names: next(seen), read_mode=counted)
    for _ in range(11):
        watch.check()
    out[f"日志：刚启动时没铺满一两次不写；连续 3 次才写一行，最小化了不算，铺满了再写一行（{logs}）"] = (
        len(logs) == 2 and logs[0] == "⚠ Apex 的游戏画面没铺满主显示器（Apex 视频设置里是窗口模式；游戏画面 1600×900，"
        "主显示器 2560×1440）：Evo 按整个屏幕找游戏界面，这时认不出画面、记不到战绩。总览页上有提示"
        and logs[1] == "Apex 的游戏画面铺满了主显示器" and len(reads) == 7)
    unknown = []
    watch = game_window.ScreenWatch(unknown.append, look=lambda names: WIN, read_mode=mode(None))
    for _ in range(3):
        watch.check()
    out["视频设置读不到：照样写，说明是\"多半是窗口模式\""] = (
        len(unknown) == 1 and "多半是窗口模式，Apex 的视频设置没读到" in unknown[0])
    fine = []
    watch = game_window.ScreenWatch(fine.append, look=lambda names: WIN, read_mode=mode("全屏"))
    for _ in range(5):
        watch.check()
    out["视频设置里是全屏：一直没铺满也不写"] = fine == []


def watch_checks(out):
    logs, seen = [], iter([None, ON, ON, OFF, OFF, ON, OFF])
    watch = game_window.ScreenWatch(logs.append, look=lambda names: next(seen))
    for _ in range(7):
        watch.check()
    out[f"日志只在变了时写：第一次看到窗口、挪到副屏、挪回来（{logs}）"] = (
        len(logs) == 4 and "一共 2 块显示器" in logs[0] and logs[1].startswith("⚠ Apex 的窗口在副屏上（1920×1080，主显示器 2560×1440）")
        and logs[2] == "Apex 的窗口回到了主显示器上" and "副屏" in logs[3])
    watch.reset()
    watch.look = lambda names: OFF
    watch.check()
    out["游戏关了从头算：下次开在副屏上再写一次"] = len(logs) == 5 and "副屏" in logs[4]
    alone = []
    single = game_window.ScreenWatch(alone.append, look=lambda names: ALONE)
    single.check()
    out["只有一块显示器：不写"] = alone == []


def tray_checks(out):
    calls, logs = [], []

    class Watch:
        def __init__(self):
            self.fail = False

        def reset(self):
            calls.append("reset")

        def check(self, names):
            calls.append("check")
            if self.fail:
                raise RuntimeError("没想到的错")

    class Catch(logging.Handler):
        def emit(self, record):
            logs.append(record.getMessage())

    handler = Catch()
    logging.getLogger("evo").addHandler(handler)
    try:
        rec = evo_app.Recorder(log=lambda text: None)
        rec.screen = Watch()
        rec._watch_screen(False)
        rec._watch_screen(True)
        rec.screen.fail = True
        rec._watch_screen(True)
        rec._watch_screen(True)  # 出过错：这次游戏开着时不再看
        rec._watch_screen(False)
        rec.screen.fail = False
        rec._watch_screen(True)
    finally:
        logging.getLogger("evo").removeHandler(handler)
    out[f"托盘程序：游戏开着才看，出错只写一次、这次不再看，关了游戏重新看（{calls}，{logs}）"] = (
        calls == ["reset", "check", "check", "reset", "check"] and len(logs) == 1 and "这次游戏开着时不再看" in logs[0])


def panel_checks(out):
    client = panel_app.app.test_client()
    look, read = game_window.game_screen, game_window.video_mode
    try:
        game_window.video_mode = lambda cfg=None: "窗口"
        game_window.game_screen = lambda names=None: OFF
        page = client.get("/").get_data(as_text=True)
        bar = page[page.find("data-game-screen"):page.find("</div>", page.find("data-game-screen"))]
        api = client.get("/game/screen").get_json()
        game_window.game_screen = lambda names=None: None
        hidden = client.get("/").get_data(as_text=True)
        api_off = client.get("/game/screen").get_json()
        game_window.game_screen = lambda names=None: WIN
        small = client.get("/").get_data(as_text=True)
        small_bar = small[small.find("data-game-windowed"):small.find("</div>", small.find("data-game-windowed"))]
        api_small = client.get("/game/screen").get_json()
    finally:
        game_window.game_screen, game_window.video_mode = look, read
    out["总览页：开在副屏上时最上面有提示条（没有对局时也有），写着怎么办和是哪块屏幕"] = (
        'role="alert" data-game-screen>' in page and "Apex 开在了副屏上，Evo 现在记不到战绩" in bar
        and "设为主显示器" in bar and "1920×1080" in bar and page.find("data-game-screen") < page.find("还没有任何对局"))
    out["在主显示器上、游戏没开：提示条藏着（页面每 10 秒问 /game/screen，挪过去就出现）"] = (
        "data-game-screen hidden>" in hidden and "data-game-windowed hidden>" in hidden and "/game/screen" in hidden)
    out["窗口模式：最上面有另一条提示条，写着怎么改和游戏画面多大；副屏那条藏着"] = (
        'role="alert" data-game-windowed>' in small and "Apex 开在了窗口模式，Evo 现在记不到战绩" in small_bar
        and "全屏或无边框窗口" in small_bar and "1600×900" in small_bar and "data-game-screen hidden>" in small
        and "data-game-windowed hidden>" in page)
    out[f"GET /game/screen 给页面问（{api}、{api_off}、{api_small}）"] = (
        api == {**QUIET, "off_primary": True, "hint": "游戏现在在 1920×1080 的那块屏幕上，主显示器是 2560×1440。"}
        and api_off == QUIET and api_small["windowed"] is True and "1600×900" in api_small["windowed_hint"])


def main():
    print("Apex 的窗口开在哪块显示器上、有没有铺满（真的问 Windows、提示条那句话、窗口模式、日志、托盘程序、总览页）")
    db = panel_app.app.config["DB"]
    path = storage.DB_PATH.parent / "game-window-test.db"
    path.unlink(missing_ok=True)
    storage.connect(path).close()
    panel_app.app.config.update(DB=path, TESTING=True)
    out = {}
    try:
        windows_checks(out)
        hint_checks(out)
        windowed_checks(out)
        watch_checks(out)
        tray_checks(out)
        panel_checks(out)
    finally:
        panel_app.app.config["DB"] = db
    return report(out)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
