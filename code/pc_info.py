"""匿名统计里的电脑配置（2026-11-30 用户决定，用来找赞助商合作）：显卡型号、CPU 型号、内存档位、主显示器的刷新率、
是笔记本还是台式。只读 Windows 自带的接口（DXGI 列显卡、注册表里的 CPU 名字、内存大小、显示设置、电源状态），
不碰游戏进程，不加依赖。托盘进程第一次用到时读一次，之后一直用这一份（profile）。

只用标准库：托盘进程（telemetry.py）导入它，不能带上识别引擎、dxcam。
用法：python code/pc_info.py   → 打印读到的配置
"""

import ctypes
import re
import winreg
from ctypes import wintypes

RAM_STEPS = (4, 8, 12, 16, 24, 32, 48, 64, 96, 128)  # 内存档位（GB）：只发落在哪一档（取不超过它的最大一档）
CPU_KEY = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
DXGI_ADAPTER_FLAG_SOFTWARE = 2  # 软件模拟的显卡（微软基本呈现驱动）
DXGI_ERROR_NOT_FOUND = -2005270526  # 0x887A0002：显卡列完了
NO_BATTERY, UNKNOWN_BATTERY = 128, 255  # GetSystemPowerStatus 的 BatteryFlag
_cache = {}


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _ADAPTER_DESC1(ctypes.Structure):  # DXGI_ADAPTER_DESC1
    _fields_ = [("Description", ctypes.c_wchar * 128), ("VendorId", ctypes.c_uint), ("DeviceId", ctypes.c_uint),
                ("SubSysId", ctypes.c_uint), ("Revision", ctypes.c_uint), ("DedicatedVideoMemory", ctypes.c_size_t),
                ("DedicatedSystemMemory", ctypes.c_size_t), ("SharedSystemMemory", ctypes.c_size_t),
                ("AdapterLuid", _LUID), ("Flags", ctypes.c_uint)]


class _POWER_STATUS(ctypes.Structure):  # SYSTEM_POWER_STATUS
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", wintypes.DWORD),
                ("BatteryFullLifeTime", wintypes.DWORD)]


class _DEVMODEW(ctypes.Structure):  # DEVMODEW（显示器那一版的字段）：只用 dmDisplayFrequency
    _fields_ = [("dmDeviceName", ctypes.c_wchar * 32), ("dmSpecVersion", wintypes.WORD),
                ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD),
                ("dmFields", wintypes.DWORD), ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG),
                ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
                ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", ctypes.c_wchar * 32),
                ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD),
                ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                ("dmDisplayFrequency", wintypes.DWORD), ("dmICMMethod", wintypes.DWORD),
                ("dmICMIntent", wintypes.DWORD), ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD),
                ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
                ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD)]


def clean_name(text, limit=80):
    """型号名字整理成一样的写法，统计时同一型号算在一起：去掉 (R)、(TM)，CPU 名字后面的频率、"8-Core Processor"
    这类，多余的空格。空的返回 None。"""
    text = re.sub(r"\((R|TM|tm|C)\)|®|™", "", str(text or ""))
    text = re.sub(r"\s+@\s*[\d.]+\s*[GM]Hz.*$", "", text)  # Intel 老型号："... CPU @ 3.60GHz"
    text = re.sub(r"\s+\d+-Core Processor\s*$", "", text, flags=re.I)  # AMD："... 5800X 8-Core Processor"
    text = re.sub(r"\s+(CPU|Processor)\s*$", "", text, flags=re.I)
    text = " ".join(text.split())
    return text[:limit] or None


def _com_call(obj, index, restype, *argtypes):
    """调 COM 对象虚函数表里第 index 个函数（不用 comtypes）。"""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtable[index])


def gpus():
    """DXGI 看到的显卡（包括双显卡笔记本上没接显示器的那块，不含软件模拟的）：[(名字, 专用显存字节数)]。"""
    dxgi = ctypes.WinDLL("dxgi")
    iid = _GUID(0x770AAE78, 0xF26F, 0x4DBA, (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))
    factory = ctypes.c_void_p()
    if dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory)) != 0 or not factory:
        return []
    found = []
    try:
        enum = _com_call(factory, 12, ctypes.c_long, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))  # EnumAdapters1
        for index in range(16):
            adapter = ctypes.c_void_p()
            if enum(factory, index, ctypes.byref(adapter)) != 0 or not adapter:  # DXGI_ERROR_NOT_FOUND：列完了
                break
            try:
                desc = _ADAPTER_DESC1()
                if _com_call(adapter, 10, ctypes.c_long, ctypes.POINTER(_ADAPTER_DESC1))(adapter, ctypes.byref(desc)) == 0:
                    if not desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE:
                        found.append((desc.Description, int(desc.DedicatedVideoMemory)))
            finally:
                _com_call(adapter, 2, ctypes.c_ulong)(adapter)  # Release
    finally:
        _com_call(factory, 2, ctypes.c_ulong)(factory)
    return found


def main_gpu(found=None):
    """打游戏用的那块显卡：专用显存最多的（独立显卡比核显多得多）。没有返回 None。"""
    found = gpus() if found is None else found
    names = [(memory, clean_name(name)) for name, memory in found if clean_name(name)]
    return max(names, key=lambda item: item[0])[1] if names else None


def cpu():
    """CPU 型号（注册表里 Windows 记的名字，整理过）。"""
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CPU_KEY) as key:
        return clean_name(winreg.QueryValueEx(key, "ProcessorNameString")[0])


def ram_step(gb):
    """内存大小 → 档位：不超过它的最大一档（20 GB 算 16 档）；比最小一档还小也算最小一档。"""
    return max([step for step in RAM_STEPS if step <= gb + 0.5] or [RAM_STEPS[0]])


def ram_gb():
    """内存档位（GB）：按装了多少内存算（比 Windows 能用的多一点，16 GB 就是 16）；读不到时按能用的算。"""
    kernel32 = ctypes.WinDLL("kernel32")
    kb = ctypes.c_ulonglong()
    if kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb)) and kb.value:
        return ram_step(kb.value / 1024 ** 2)

    class _MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = _MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return ram_step(status.ullTotalPhys / 1024 ** 3)


def refresh_rate():
    """主显示器现在的刷新率（Hz，整数）。0、1 是"硬件默认"，当作读不到。"""
    mode = _DEVMODEW()
    mode.dmSize = ctypes.sizeof(mode)
    if not ctypes.WinDLL("user32").EnumDisplaySettingsW(None, -1, ctypes.byref(mode)):  # -1：ENUM_CURRENT_SETTINGS
        return None
    return int(mode.dmDisplayFrequency) if mode.dmDisplayFrequency > 1 else None


def is_laptop():
    """有电池 = 笔记本（台式机接了 UPS 的少数会算成笔记本）；读不到返回 None。"""
    status = _POWER_STATUS()
    if not ctypes.WinDLL("kernel32").GetSystemPowerStatus(ctypes.byref(status)):
        return None
    if status.BatteryFlag == UNKNOWN_BATTERY:
        return None
    return status.BatteryFlag != NO_BATTERY


def _safe(func):
    try:
        return func()
    except Exception:  # noqa: BLE001  读不到哪一项就空着，不影响别的
        return None


def profile():
    """电脑配置：{"gpu", "cpu", "ram_gb", "refresh", "laptop"}，读不到的项是 None。第一次读完存着（进程里只读一次）。"""
    if not _cache:
        _cache.update(gpu=_safe(main_gpu), cpu=_safe(cpu), ram_gb=_safe(ram_gb), refresh=_safe(refresh_rate),
                      laptop=_safe(is_laptop))
    return dict(_cache)


if __name__ == "__main__":
    print("全部显卡：", _safe(gpus))
    for key, value in profile().items():
        print(f"{key}: {value}")
