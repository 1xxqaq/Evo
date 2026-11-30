"""安装版（exe 安装程序，tools/evo.iss；2026-11-30 用户定的）：认得自己是不是安装版、压缩包版一键更新以后原地变成安装版、
改"应用和功能"里的版本号。

- 是不是安装版：程序文件夹里有 Inno Setup 的卸载程序（unins000.exe 和它的记录 unins000.dat）
- 原地变成安装版（after_update，用户定的：位置不动、不顺便搬家）：压缩包版一键更新好、第一次打开新版本时，运行压缩包里带的
  "只登记"小安装程序 `_internal/setup/Evo-register.exe`（tools/evo.iss 加 REGISTER_ONLY 编出来的，不装任何文件，
  只加开始菜单快捷方式、"应用和功能"里的登记和卸载程序），装到现在的程序文件夹。数据、开机自启都不动。
  桌面快捷方式先问一次玩家（用户定的；窗口顶部，DESKTOP_ASK_KEY），要了再跑一次小安装程序加上（卸载时一起删）。
  一台电脑上已经有一份别的安装版（还在）、在临时文件夹里、磁盘根目录、程序文件夹写不进去：不变，照旧当压缩包版用
- "应用和功能"里的登记（sync_registry）：一键更新只换文件，Inno 登记的版本号还是装的时候那个，Evo 打开时改成现在的；
  顺便记下数据文件夹（EvoDataDir），卸载程序问"要不要同时删除战绩数据"时用
用源码运行时都不做。测试 tests/test_installed.py（假的卸载程序和注册表位置，不碰真的）。
"""

import os
import subprocess
import tempfile
import winreg
from pathlib import Path

import app_settings
import paths
from storage import APP_VERSION

APP_ID = "864667DF-EE54-46F2-8CA2-F68A64044F8F"  # 和 tools/evo.iss 的 AppId 一样，改了就认不出以前装的
UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{{{APP_ID}}}_is1"  # 不要管理员：装在 HKCU
REGISTER_EXE = paths.APP_DIR / "setup" / "Evo-register.exe"  # 只登记的小安装程序（release.py 放进压缩包）
DESKTOP_TASK = "desktopicon"  # tools/evo.iss 里桌面快捷方式那一项的名字
DESKTOP_ASK_KEY = "desktop_shortcut_ask"  # settings.json：刚变成安装版，窗口顶部问一次要不要桌面快捷方式
REGISTER_TIMEOUT = 120  # 秒
REGISTER_LOG = "setup-register.log"  # 小安装程序自己的记录，放在数据文件夹的 logs 里


def is_installed(exe_dir=None):
    """这个程序文件夹是不是安装版：有 Inno 的卸载程序和它的记录。"""
    folder = Path(exe_dir or paths.EXE_DIR)
    return any(exe.with_suffix(".dat").is_file() for exe in folder.glob("unins???.exe"))


def registered(key_path=None):
    """注册表里登记的安装版：{"location": 程序文件夹, "version": 版本号}；没有返回 None。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path or UNINSTALL_KEY) as key:
            location = winreg.QueryValueEx(key, "InstallLocation")[0]
            try:
                version = winreg.QueryValueEx(key, "DisplayVersion")[0]
            except OSError:
                version = None
    except OSError:
        return None
    return {"location": Path(location.rstrip("\\/")) if location else None, "version": version}


def _same(a, b):
    try:
        return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))
    except OSError:
        return os.path.normcase(str(a)) == os.path.normcase(str(b))


def sync_registry(log, exe_dir=None, key_path=None, version=APP_VERSION, data_dir=None):
    """安装版每次打开时改"应用和功能"的登记：版本号改成现在的（一键更新只换文件，登记的还是装的时候那个），
    数据文件夹记在 EvoDataDir（卸载程序问"要不要同时删除战绩数据"时用，tools/evo.iss）。改了版本号返回 True。"""
    exe_dir = Path(exe_dir or paths.EXE_DIR)
    if not is_installed(exe_dir):
        return False
    info = registered(key_path)
    if not info or not info["location"] or not _same(info["location"], exe_dir):
        return False
    data_dir = str(data_dir or paths.DATA_DIR)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path or UNINSTALL_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
            try:
                known = winreg.QueryValueEx(key, "EvoDataDir")[0]
            except OSError:
                known = None
            if known != data_dir:
                winreg.SetValueEx(key, "EvoDataDir", 0, winreg.REG_SZ, data_dir)
            if info["version"] == version:
                return False
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, version)
    except OSError as e:
        log(f"安装版：没能改\"应用和功能\"里的登记（{e}）")
        return False
    log(f"安装版：\"应用和功能\"里的版本号从 {info['version']} 改成了 {version}")
    return True


def cannot_register(exe_dir=None, frozen=None, stub=None, key_path=None):
    """不能原地变成安装版的原因；能变返回 None。"""
    exe_dir = Path(exe_dir or paths.EXE_DIR)
    frozen = paths.FROZEN if frozen is None else frozen
    if not frozen:
        return "用源码运行"
    if is_installed(exe_dir):
        return "已经是安装版"
    if not Path(stub or REGISTER_EXE).is_file():
        return "这个版本没带登记用的小安装程序"
    if exe_dir.parent == exe_dir or paths._in_temp(exe_dir):
        return "程序在临时文件夹里或磁盘根目录"
    other = registered(key_path)
    if other and other["location"] and not _same(other["location"], exe_dir) and (other["location"] / "Evo.exe").is_file():
        return f"这台电脑上已经有一份安装版（{other['location']}）"
    try:
        with tempfile.TemporaryFile(dir=exe_dir):
            pass
    except OSError:
        return "程序文件夹写不进去"
    return None


def register(log, desktop=False, exe_dir=None, stub=None, log_dir=None):
    """运行只登记的小安装程序，把 exe_dir 登记成安装版（desktop：顺便加桌面快捷方式）。成了返回 True。"""
    exe_dir = Path(exe_dir or paths.EXE_DIR)
    args = [str(stub or REGISTER_EXE), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", f"/DIR={exe_dir}"]
    if desktop:
        args.append(f"/MERGETASKS={DESKTOP_TASK}")
    log_dir = Path(log_dir or paths.LOG_DIR)
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        args.append(f"/LOG={log_dir / REGISTER_LOG}")
    except OSError:
        pass
    try:
        code = subprocess.run(args, timeout=REGISTER_TIMEOUT, creationflags=subprocess.CREATE_NO_WINDOW).returncode
    except (OSError, subprocess.TimeoutExpired) as e:  # 被杀毒软件拦住、卡住
        log(f"安装版：登记用的小安装程序没跑成（{e!r}），照旧当压缩包版用")
        return False
    if code != 0 or not is_installed(exe_dir):
        log(f"安装版：登记用的小安装程序没做完（返回码 {code}），照旧当压缩包版用；记录在 logs\\{REGISTER_LOG}")
        return False
    return True


def after_update(log, exe_dir=None, **kw):
    """压缩包版一键更新好、第一次打开新版本时：原地变成安装版（不加桌面快捷方式，窗口顶部先问一次）。"""
    why = cannot_register(exe_dir, **{k: v for k, v in kw.items() if k in ("frozen", "stub", "key_path")})
    if why:
        if why not in ("已经是安装版", "用源码运行"):
            log(f"安装版：没有原地变成安装版（{why}）")
        return False
    if not register(log, exe_dir=exe_dir, **{k: v for k, v in kw.items() if k in ("stub", "log_dir")}):
        return False
    app_settings.set_value(DESKTOP_ASK_KEY, True)
    log(f"安装版：已原地变成安装版（{Path(exe_dir or paths.EXE_DIR)}）：开始菜单、\"应用和功能\"里有 Evo 了；"
        "桌面快捷方式在窗口顶部问一次")
    return True


def ask_desktop():
    """窗口顶部要不要问"要不要桌面快捷方式"。"""
    return bool(app_settings.get(DESKTOP_ASK_KEY)) and is_installed()


def answer_desktop(log, yes):
    """玩家回答了：要就再跑一次小安装程序加上桌面快捷方式。成了（或者不要）返回 True。"""
    app_settings.set_value(DESKTOP_ASK_KEY, False)
    if not yes:
        log("安装版：玩家不要桌面快捷方式")
        return True
    if not REGISTER_EXE.is_file():
        return False
    ok = register(log, desktop=True)
    if ok:
        log("安装版：加上了桌面快捷方式")
    return ok
