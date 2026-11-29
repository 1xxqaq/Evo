"""Apex 的窗口开在哪块显示器上（game_window.py）：Evo 只截主显示器，游戏开在副屏时记不到，总览页醒目地提示、日志里写清楚
（2026-11-29 一位玩家打了排位没记录、没提示音，日志里分不清是不是开在了副屏）。

- 真的问 Windows：显示设置的结构 220 字节、主显示器读得到分辨率；开一个测试窗口，按进程号找到它，它在主显示器上；
  游戏没开时返回空
- 提示条上那句"游戏在哪块屏幕上"：两块一样大、读不到时不写；读出错当作没事（不提示）
- 日志（ScreenWatch）：只在变了的时候写（有几块显示器时第一次看到窗口、挪到副屏、挪回来），一块显示器时不写；游戏关了从头算
- 托盘程序：游戏开着才看，出了没想到的错只写一次、这次游戏开着时不再看，关了游戏重新看
- 总览页：开在副屏上时最上面有提示条（没有对局时也有），在主显示器上时藏着；GET /game/screen 给页面问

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

OFF = {"primary": False, "size": (1920, 1080), "primary_size": (2560, 1440), "monitors": 2}
ON = {"primary": True, "size": (2560, 1440), "primary_size": (2560, 1440), "monitors": 2}
ALONE = {"primary": True, "size": (1920, 1080), "primary_size": (1920, 1080), "monitors": 1}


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
    out["游戏没开：返回空，提示条不显示"] = (game_window.game_screen({"no-such-game.exe"}) is None
                                   and game_window.panel_view(lambda: None) == {"off_primary": False, "hint": ""})


def hint_checks(out):
    off = game_window.panel_view(lambda: OFF)
    out[f"开在副屏上：提示，写上两块屏幕的分辨率（{off}）"] = (
        off["off_primary"] and off["hint"] == "游戏现在在 1920×1080 的那块屏幕上，主显示器是 2560×1440。")
    same = game_window.panel_view(lambda: {**OFF, "size": (2560, 1440)})
    unknown = game_window.panel_view(lambda: {**OFF, "size": None})
    out["两块一样大、分辨率读不到：照样提示，只是不写是哪块"] = (
        same == {"off_primary": True, "hint": ""} and unknown == {"off_primary": True, "hint": ""})

    def broken():
        raise OSError("读不到")

    out["在主显示器上、读出错：不提示"] = (game_window.panel_view(lambda: ON)["off_primary"] is False
                                  and game_window.panel_view(broken)["off_primary"] is False)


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
    look = game_window.game_screen
    try:
        game_window.game_screen = lambda names=None: OFF
        page = client.get("/").get_data(as_text=True)
        bar = page[page.find("data-game-screen"):page.find("</div>", page.find("data-game-screen"))]
        api = client.get("/game/screen").get_json()
        game_window.game_screen = lambda names=None: None
        hidden = client.get("/").get_data(as_text=True)
        api_off = client.get("/game/screen").get_json()
    finally:
        game_window.game_screen = look
    out["总览页：开在副屏上时最上面有提示条（没有对局时也有），写着怎么办和是哪块屏幕"] = (
        'role="alert" data-game-screen>' in page and "Apex 开在了副屏上，Evo 现在记不到战绩" in bar
        and "设为主显示器" in bar and "1920×1080" in bar and page.find("data-game-screen") < page.find("还没有任何对局"))
    out["在主显示器上、游戏没开：提示条藏着（页面每 10 秒问 /game/screen，挪过去就出现）"] = (
        "data-game-screen hidden>" in hidden and "/game/screen" in hidden)
    out[f"GET /game/screen 给页面问（{api}、{api_off}）"] = (
        api == {"off_primary": True, "hint": "游戏现在在 1920×1080 的那块屏幕上，主显示器是 2560×1440。"}
        and api_off == {"off_primary": False, "hint": ""})


def main():
    print("Apex 的窗口开在哪块显示器上（真的问 Windows、提示条那句话、日志、托盘程序、总览页）")
    db = panel_app.app.config["DB"]
    path = storage.DB_PATH.parent / "game-window-test.db"
    path.unlink(missing_ok=True)
    storage.connect(path).close()
    panel_app.app.config.update(DB=path, TESTING=True)
    out = {}
    try:
        windows_checks(out)
        hint_checks(out)
        watch_checks(out)
        tray_checks(out)
        panel_checks(out)
    finally:
        panel_app.app.config["DB"] = db
    return report(out)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
