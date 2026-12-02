"""Apex 的窗口开在哪块显示器上、有没有铺满；设置页"截屏方式"存在哪、怎么读。截整个主显示器时（capture.py；默认就是，
设置页可以改成只抓 Apex 的窗口，见 wgc_capture.py，那时副屏、窗口模式都认得出），按整个屏幕找游戏界面：游戏开在副屏、
开成窗口模式（没铺满主显示器）时什么画面都认不出、记不到战绩，日志里也看不出原因（2026-11-29 一位玩家打了一局排位
没记录、没提示音，查日志时分不清）。所以：
- 总览页顶部醒目地提示（panel_app 的 GET /game/screen，页面看得见时每 10 秒问一次；2026-11-29 用户定的）
- 托盘程序在游戏开着时跟着查进程（每 5 秒）看一眼，挪到副屏、挪回主显示器、没铺满、铺满了时写进日志（ScreenWatch）
- 记录程序很久截不到新画面时问一句 Apex 在不在前台（game_in_front，写进日志）

只问 Windows"这个窗口归哪个进程、在哪块显示器上、里面多大、哪个窗口在前台"（EnumWindows、GetWindowThreadProcessId、
MonitorFromWindow、GetClientRect、GetForegroundWindow），显示器的分辨率问显示设置（EnumDisplaySettings），
不打开游戏进程、不读写它（原则 1）。进程号从进程列表里找（game_detect）。没铺满时再看一眼 Apex 的视频设置里是不是
窗口模式（原则 1 的例外，只读，见 game_aspect.py）。

用法：python code/game_window.py   → 打印 Apex 现在开在哪块显示器上、有没有铺满
"""

import ctypes
from contextlib import contextmanager
from ctypes import wintypes

import game_aspect
import game_detect
from recorder import find_window

MONITOR_DEFAULTTOPRIMARY = 1
MONITOR_DEFAULTTONEAREST = 2
MONITORINFOF_PRIMARY = 1
ENUM_CURRENT_SETTINGS = -1
SM_CMONITORS = 80
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
FILL_SLACK = 2  # 游戏画面和主显示器每条边差几个像素以内都算铺满
WINDOWED_CHECKS = 3  # 连续这么多次（托盘程序每 5 秒一次，约 15 秒）都没铺满才写日志：游戏刚启动时窗口大小可能还在变
# 设置页"截屏方式"（2026-12-02 用户定的，记录程序怎么用见 wgc_capture.GameCamera）。放在这里而不是 wgc_capture.py：
# 设置页（面板进程）要读写它，wgc_capture 一 import 就带上 OpenCV、dxcam，面板用不着
CAPTURE_KEY = "capture_method"
CAPTURE_SCREEN, CAPTURE_WINDOW = "screen", "window"  # 截整个屏幕（默认，dxcam，再不行 mss）、只抓 Apex 的窗口
CAPTURE_CHOICES = (CAPTURE_SCREEN, CAPTURE_WINDOW)


def capture_choice():
    """设置页选的截屏方式：CAPTURE_SCREEN（默认）或 CAPTURE_WINDOW；没选过、读不到、不认识的都当截整个屏幕。"""
    import app_settings  # 用到才 import（它要数据文件夹的位置）

    value = app_settings.get(CAPTURE_KEY, CAPTURE_SCREEN)
    return value if value in CAPTURE_CHOICES else CAPTURE_SCREEN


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
_user32.GetClientRect.restype = wintypes.BOOL
_user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.ClientToScreen.restype = wintypes.BOOL
_user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
_user32.IsIconic.restype = wintypes.BOOL
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_set_dpi_context = getattr(_user32, "SetThreadDpiAwarenessContext", None)  # Windows 10 1607 起才有
if _set_dpi_context is not None:
    _set_dpi_context.restype = ctypes.c_void_p
    _set_dpi_context.argtypes = [ctypes.c_void_p]


@contextmanager
def physical_pixels():
    """这一段里问到的窗口、显示器位置都按实际像素算（不受 Windows 显示缩放影响），出来以后还原。
    托盘程序有时认得清缩放、有时不认（匿名统计会把它设成认得清），游戏窗口和显示器的大小要在同一种算法下比。"""
    old = _set_dpi_context(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2) if _set_dpi_context is not None else None
    try:
        yield
    finally:
        if old:
            _set_dpi_context(old)


def monitor_info(hmonitor):
    """一块显示器：{"primary": 是不是主显示器, "size": (宽, 高) 实际像素（不受缩放影响），读不到为 None,
    "rect": (左, 上, 右, 下) 在屏幕上的位置}；读不到返回 None。"""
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
    r = info.rcMonitor
    return {"primary": bool(info.dwFlags & MONITORINFOF_PRIMARY), "size": size, "rect": (r.left, r.top, r.right, r.bottom)}


def client_rect(hwnd):
    """窗口里面画游戏的那一块（不算标题栏和边框）在屏幕上的位置 (左, 上, 右, 下)；最小化了、读不到返回 None。"""
    if _user32.IsIconic(hwnd):
        return None
    rect, corner = wintypes.RECT(), wintypes.POINT(0, 0)
    if not _user32.GetClientRect(hwnd, ctypes.byref(rect)) or not _user32.ClientToScreen(hwnd, ctypes.byref(corner)):
        return None
    if rect.right <= 0 or rect.bottom <= 0:
        return None
    return (corner.x, corner.y, corner.x + rect.right, corner.y + rect.bottom)


def covers(inner, outer, slack=FILL_SLACK):
    """inner 是不是和 outer 一样大、一样位置（每条边差 slack 像素以内）。"""
    return all(abs(a - b) <= slack for a, b in zip(inner, outer))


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
    "monitors": 一共几块, "fills": 游戏画面铺没铺满那块显示器（最小化了、读不到为 None）, "game_size": 游戏画面多大}。
    游戏没开、窗口还没出来返回 None。"""
    with physical_pixels():
        hwnd = find_window(game_pid(names))
        mon = window_monitor(hwnd) if hwnd else None
        if mon is None:
            return None
        primary = mon if mon["primary"] else (primary_monitor() or {"size": None})
        inner = client_rect(hwnd)
    return {"primary": mon["primary"], "size": mon["size"], "primary_size": primary["size"], "monitors": monitor_count(),
            "fills": None if inner is None else covers(inner, mon["rect"]),
            "game_size": None if inner is None else (inner[2] - inner[0], inner[3] - inner[1])}


def video_mode(cfg=None):
    """Apex 视频设置里的显示模式："全屏" / "无边框窗口" / "窗口"，读不到为 None（原则 1 的例外，只读，见 game_aspect.py）。
    DX12 全屏时 fullscreen、nowindowborder 都是 1；无边框窗口只有 nowindowborder 是 1（同 telemetry.ping_payload）。"""
    try:
        cfg = game_aspect.read_video_config() if cfg is None else cfg
    except ValueError:  # 文件坏了（UTF-16 解不开）：当作读不到，不能让总览页打不开
        return None
    if not cfg or "setting.fullscreen" not in cfg:
        return None
    if cfg["setting.fullscreen"] == "1":
        return "全屏"
    return "无边框窗口" if cfg.get("setting.nowindowborder") == "1" else "窗口"


def windowed_mode(screen, read_mode=None):
    """游戏开在主显示器上、没最小化，游戏画面却没铺满主显示器（多半是窗口模式，Evo 认不出画面）：返回 Apex 视频设置里的
    显示模式（"窗口"，读不到为 "读不到"）；没这回事返回 None。视频设置里写的是全屏、无边框窗口时也返回 None：
    全屏切出去、窗口还没缩小的那一下（拉伸分辨率时）也可能没铺满，不能当成窗口模式。
    视频设置只在没铺满时才读（平时不读文件）。read_mode：默认 video_mode（测试换成假的）。"""
    if not screen or not screen["primary"] or screen.get("fills") is not False:
        return None
    mode = (read_mode or video_mode)()
    if mode in ("全屏", "无边框窗口"):
        return None
    return mode or "读不到"


def size_text(size):
    return f"{size[0]}×{size[1]}" if size else "分辨率没读到"


def sizes_hint(screen):
    """总览页提示条上帮玩家认出是哪块屏幕的一句话；两块一样大（认不出来）或读不到时为空。"""
    if not screen["size"] or not screen["primary_size"] or screen["size"] == screen["primary_size"]:
        return ""
    return f"游戏现在在 {size_text(screen['size'])} 的那块屏幕上，主显示器是 {size_text(screen['primary_size'])}。"


def windowed_hint(screen):
    """窗口模式的提示条上写游戏画面多大的一句话；读不到时为空。"""
    if not screen.get("game_size") or not screen["primary_size"]:
        return ""
    return f"游戏画面现在是 {size_text(screen['game_size'])}，主显示器是 {size_text(screen['primary_size'])}。"


def panel_view(look=None, read_mode=None):
    """总览页的提示条用：{"off_primary": 游戏开着、窗口不在主显示器上, "hint": sizes_hint,
    "windowed": 在主显示器上但没铺满（windowed_mode）, "windowed_hint": windowed_hint}。读不到当作没事（不提示）。
    look：默认 game_screen（运行时再取，测试可以换掉模块里的 game_screen）；read_mode：见 windowed_mode。"""
    try:
        screen = (look or game_screen)()
        small = windowed_mode(screen, read_mode) is not None
    except OSError:
        screen, small = None, False
    off = screen is not None and not screen["primary"]
    return {"off_primary": off, "hint": sizes_hint(screen) if off else "",
            "windowed": small, "windowed_hint": windowed_hint(screen) if small else ""}


def game_in_front(names=game_detect.GAME_PROCESSES):
    """Apex 在不在前台（前台窗口归不归 Apex 的进程）：True / False；游戏没开返回 None。只问 Windows，不打开游戏进程。"""
    pid = game_pid(names)
    if not pid:
        return None
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return False
    owner = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    return owner.value == pid


class ScreenWatch:
    """托盘程序在游戏开着时每次查进程调用一次 check()（约 5 秒），游戏关了调用 reset()。只在变了的时候写日志：
    第一次看到窗口（有几块显示器时才写）、挪到副屏、挪回主显示器；在主显示器上没铺满（连续 WINDOWED_CHECKS 次才写）、
    又铺满了。最小化了（切出去）不算。look：game_screen，read_mode：见 windowed_mode（测试换成假的）。"""

    def __init__(self, log, look=game_screen, read_mode=None):
        self.log, self.look, self.read_mode = log, look, read_mode
        self.last = None  # 上次看到的：None 还没看到窗口 / True 在主显示器上 / False 在副屏上
        self.small = 0  # 连续几次在主显示器上没铺满
        self.small_logged = False  # 写过"没铺满"、还没写"铺满了"

    def reset(self):
        self.last, self.small, self.small_logged = None, 0, False

    def check(self, names=game_detect.GAME_PROCESSES):
        try:
            screen = self.look(names)
            mode = windowed_mode(screen, self.read_mode)
        except OSError:
            return
        if screen is None:
            return
        if screen["primary"] != self.last:
            if not screen["primary"]:
                self.log(f"⚠ Apex 的窗口在副屏上（{size_text(screen['size'])}，主显示器 {size_text(screen['primary_size'])}）："
                         "Evo 只截主显示器，这时认不出画面、记不到战绩。总览页上有提示")
            elif self.last is False:
                self.log("Apex 的窗口回到了主显示器上")
            elif screen["monitors"] > 1:
                self.log(f"Apex 的窗口在主显示器上（一共 {screen['monitors']} 块显示器，Evo 只截主显示器）")
            self.last = screen["primary"]
        self._check_fill(screen, mode)

    def _check_fill(self, screen, mode):
        if mode is not None:
            self.small += 1
            if self.small == WINDOWED_CHECKS:
                why = "Apex 视频设置里是窗口模式" if mode == "窗口" else "多半是窗口模式，Apex 的视频设置没读到"
                self.log(f"⚠ Apex 的游戏画面没铺满主显示器（{why}；游戏画面 {size_text(screen['game_size'])}，"
                         f"主显示器 {size_text(screen['primary_size'])}）：Evo 按整个屏幕找游戏界面，这时认不出画面、"
                         "记不到战绩。总览页上有提示")
                self.small_logged = True
            return
        self.small = 0
        if self.small_logged and screen["primary"] and screen.get("fills"):
            self.log("Apex 的游戏画面铺满了主显示器")
            self.small_logged = False


if __name__ == "__main__":
    found = game_screen()
    if found is None:
        print(f"没找到 Apex 的窗口（游戏没开，或者窗口还没出来）。一共 {monitor_count()} 块显示器。")
    else:
        where = "主显示器" if found["primary"] else "副屏"
        fill = {True: "铺满了", False: "没铺满", None: "看不出（最小化了？）"}[found["fills"]]
        print(f"Apex 的窗口在{where}上（{size_text(found['size'])}），主显示器 {size_text(found['primary_size'])}，"
              f"一共 {found['monitors']} 块显示器")
        print(f"游戏画面 {size_text(found['game_size'])}，{fill}那块显示器；Apex 视频设置：{video_mode() or '读不到'}；"
              f"现在{'在' if game_in_front() else '不在'}前台")
