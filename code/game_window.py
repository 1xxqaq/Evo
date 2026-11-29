"""Apex 的窗口开在哪块显示器上。Evo 只截主显示器（capture.py），游戏开在副屏时什么画面都认不出、记不到战绩，
日志里也看不出原因（2026-11-29 一位玩家打了一局排位没记录、没提示音，查日志时分不清）。所以：
- 总览页顶部醒目地提示（panel_app 的 GET /game/screen，页面看得见时每 10 秒问一次；2026-11-29 用户定的）
- 托盘程序在游戏开着时跟着查进程（每 5 秒）看一眼，挪到副屏、挪回主显示器时写进日志（ScreenWatch）

只问 Windows"这个窗口归哪个进程、在哪块显示器上"（EnumWindows、GetWindowThreadProcessId、MonitorFromWindow），
显示器的分辨率问显示设置（EnumDisplaySettings），不打开游戏进程、不读写它（原则 1）。进程号从进程列表里找（game_detect）。

用法：python code/game_window.py   → 打印 Apex 现在开在哪块显示器上
"""

import ctypes
from ctypes import wintypes

import game_detect
from recorder import find_window

MONITOR_DEFAULTTOPRIMARY = 1
MONITOR_DEFAULTTONEAREST = 2
MONITORINFOF_PRIMARY = 1
ENUM_CURRENT_SETTINGS = -1
SM_CMONITORS = 80


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]


class DEVMODEW(ctypes.Structure):
    """显示设置（只用到分辨率）。中间打印机 / 显示器共用的那一段用不到，按 16 个字节占位；整个结构 220 字节。"""
    _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
                ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD),
                ("dmFields", wintypes.DWORD), ("_position", ctypes.c_byte * 16), ("dmColor", ctypes.c_short),
                ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short),
                ("dmCollate", ctypes.c_short), ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD),
                ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD),
                ("dmDisplayFlags", wintypes.DWORD), ("dmDisplayFrequency", wintypes.DWORD),
                ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD), ("dmMediaType", wintypes.DWORD),
                ("dmDitherType", wintypes.DWORD), ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
                ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD)]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.MonitorFromWindow.restype = wintypes.HMONITOR
_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.MonitorFromPoint.restype = wintypes.HMONITOR
_user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
_user32.GetMonitorInfoW.restype = wintypes.BOOL
_user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
_user32.EnumDisplaySettingsW.restype = wintypes.BOOL
_user32.EnumDisplaySettingsW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(DEVMODEW)]
_user32.GetSystemMetrics.argtypes = [ctypes.c_int]


def monitor_info(hmonitor):
    """一块显示器：{"primary": 是不是主显示器, "size": (宽, 高) 实际像素（不受缩放影响），读不到为 None}；读不到返回 None。"""
    if not hmonitor:
        return None
    info = MONITORINFOEXW()
    info.cbSize = ctypes.sizeof(MONITORINFOEXW)
    if not _user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
        return None
    mode = DEVMODEW()
    mode.dmSize = ctypes.sizeof(DEVMODEW)
    size = None
    if _user32.EnumDisplaySettingsW(info.szDevice, ENUM_CURRENT_SETTINGS, ctypes.byref(mode)):
        size = (mode.dmPelsWidth, mode.dmPelsHeight)
    return {"primary": bool(info.dwFlags & MONITORINFOF_PRIMARY), "size": size}


def window_monitor(hwnd):
    """这个窗口在哪块显示器上（跨两块时算占得多的那块；最小化了算还原以后的位置），见 monitor_info。"""
    return monitor_info(_user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST))


def primary_monitor():
    return monitor_info(_user32.MonitorFromPoint(wintypes.POINT(0, 0), MONITOR_DEFAULTTOPRIMARY))


def monitor_count():
    return _user32.GetSystemMetrics(SM_CMONITORS)


def game_pid(names=game_detect.GAME_PROCESSES):
    wanted = {n.lower() for n in names}
    return next((pid for pid, name in game_detect.processes() if name in wanted), None)


def game_screen(names=game_detect.GAME_PROCESSES):
    """Apex 的窗口在哪块显示器上：{"primary": 在不在主显示器上, "size": 那块的分辨率, "primary_size": 主显示器的,
    "monitors": 一共几块}。游戏没开、窗口还没出来返回 None。"""
    hwnd = find_window(game_pid(names))
    mon = window_monitor(hwnd) if hwnd else None
    if mon is None:
        return None
    primary = mon if mon["primary"] else (primary_monitor() or {"size": None})
    return {"primary": mon["primary"], "size": mon["size"], "primary_size": primary["size"], "monitors": monitor_count()}


def size_text(size):
    return f"{size[0]}×{size[1]}" if size else "分辨率没读到"


def sizes_hint(screen):
    """总览页提示条上帮玩家认出是哪块屏幕的一句话；两块一样大（认不出来）或读不到时为空。"""
    if not screen["size"] or not screen["primary_size"] or screen["size"] == screen["primary_size"]:
        return ""
    return f"游戏现在在 {size_text(screen['size'])} 的那块屏幕上，主显示器是 {size_text(screen['primary_size'])}。"


def panel_view(look=None):
    """总览页的提示条用：{"off_primary": 游戏开着、窗口不在主显示器上, "hint": sizes_hint}。读不到当作没事（不提示）。
    look：默认 game_screen（运行时再取，测试可以换掉模块里的 game_screen）。"""
    try:
        screen = (look or game_screen)()
    except OSError:
        screen = None
    off = screen is not None and not screen["primary"]
    return {"off_primary": off, "hint": sizes_hint(screen) if off else ""}


class ScreenWatch:
    """托盘程序在游戏开着时每次查进程调用一次 check()（约 5 秒），游戏关了调用 reset()。只在变了的时候写日志：
    第一次看到窗口（有几块显示器时才写）、挪到副屏、挪回主显示器。look：game_screen（测试换成假的）。"""

    def __init__(self, log, look=game_screen):
        self.log, self.look = log, look
        self.last = None  # 上次看到的：None 还没看到窗口 / True 在主显示器上 / False 在副屏上

    def reset(self):
        self.last = None

    def check(self, names=game_detect.GAME_PROCESSES):
        try:
            screen = self.look(names)
        except OSError:
            return
        if screen is None or screen["primary"] == self.last:
            return
        if not screen["primary"]:
            self.log(f"⚠ Apex 的窗口在副屏上（{size_text(screen['size'])}，主显示器 {size_text(screen['primary_size'])}）："
                     "Evo 只截主显示器，这时认不出画面、记不到战绩。总览页上有提示")
        elif self.last is False:
            self.log("Apex 的窗口回到了主显示器上")
        elif screen["monitors"] > 1:
            self.log(f"Apex 的窗口在主显示器上（一共 {screen['monitors']} 块显示器，Evo 只截主显示器）")
        self.last = screen["primary"]


if __name__ == "__main__":
    found = game_screen()
    if found is None:
        print(f"没找到 Apex 的窗口（游戏没开，或者窗口还没出来）。一共 {monitor_count()} 块显示器。")
    else:
        where = "主显示器" if found["primary"] else "副屏"
        print(f"Apex 的窗口在{where}上（{size_text(found['size'])}），主显示器 {size_text(found['primary_size'])}，"
              f"一共 {found['monitors']} 块显示器")
