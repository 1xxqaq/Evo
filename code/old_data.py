"""找以前的战绩：新的 Evo 用的是一个还没有战绩的数据文件夹时，去找这台电脑上以前的战绩，窗口顶部问一次要不要接着用
（2026-12-02 用户定的，反馈版 #63"每次更新都要手动选战绩文件夹"）。

为什么会这样：Evo 找数据先看程序旁边、再看 C 盘的指路文件（paths.resolve_data_dir）。0.7.6 及以前只有搬过家才写指路文件，
没搬过的老玩家把新版本解压到别的文件夹（Windows 自带的解压缩会解到 Evo-x.y.z-win64 这种带版本号的新文件夹）、
或者用安装程序装到别处（默认 C 盘的 AppData），新的 Evo 两样都找不到，就在新程序旁边建了一个空的。

- 什么时候找（scan）：托盘程序启动时，在写 C 盘指路文件之前（写了就看不到原来记的了）；打包好的 Evo、
  数据文件夹不是环境变量指定的、里面一局都没有才找
- 去哪找：开机自启里记的那个 Evo.exe 会用的数据（照 paths.resolve_data_dir 的找法，只看不建）、C 盘指路文件原来记的、
  "应用和功能"里安装版登记的数据文件夹（EvoDataDir）和程序文件夹会用的数据，加上上次找到、还没回答的那份
  （没打开窗口就关了 Evo 时，下次打开指路文件已经改了）。要有至少一局、文件夹叫 Evo Tracker Data
  （设置页"改用那份数据"只认这个名字）、不是现在这份、玩家没说过"不用"；找到几份时选最近一局最晚的
- 找到的记进 settings.json（OFFER_KEY），窗口顶部问（offer，比别的提问都先问：改用以后 Evo 重新打开，
  读的是那份数据里的设置，别的提问多半早就答过了）
- "接着用以前的战绩"（use）：和设置页"改用那份数据"一样（data_move.start(use_existing=True)：只改指路文件、重新打开，
  现在这份空的留着不删）；"不用了"（decline）：这一份以后不再问
- 现在这份有了战绩（已经记了一局）就不再问：两份不合并（数据可信优先）
用源码运行、测试时（环境变量指定了数据文件夹）不找。测试 tests/test_old_data.py。
"""

import os
import winreg
from pathlib import Path

import app_settings
import autostart
import data_move
import installed
import paths

OFFER_KEY = "old_data_offer"  # settings.json：找到的以前的战绩 {"path", "games", "last", "how"}；没有 / 问过了是 None
DECLINED_KEY = "old_data_declined"  # settings.json：玩家说过"不用"的那几份（文件夹路径）


def _key(path):
    try:
        return os.path.normcase(str(Path(path).resolve()))
    except OSError:
        return os.path.normcase(str(path))


def _games(folder):
    """这个数据文件夹里有几局；没有数据库、读不出来是 0。"""
    info = data_move.describe_data(folder)
    return (info or {}).get("games") or 0


def _registered_data_dir(key_path):
    """"应用和功能"里安装版登记的数据文件夹（EvoDataDir，installed.sync_registry 写的）；没有返回 None。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value = winreg.QueryValueEx(key, "EvoDataDir")[0]
    except OSError:
        return None
    return Path(value) if value else None


def candidates(exe=None, local_dir=None, run_key=None, uninstall_key=None):
    """可能是以前的战绩的文件夹：[(文件夹, 怎么找到的)]，可能有重复、可能没有数据（scan 再筛）。
    exe：现在这个 Evo.exe；其余参数是测试时替换用的（注册表位置、C 盘指路文件所在的文件夹）。"""
    exe = Path(exe or autostart.EXE or paths.EXE_DIR / "Evo.exe")
    local_dir = Path(local_dir or paths.LOCAL_DIR)
    run_key = run_key or autostart.RUN_KEY
    uninstall_key = uninstall_key or installed.UNINSTALL_KEY
    found = []

    def data_of(exe_dir, how):
        if exe_dir is None or _key(exe_dir) == _key(exe.parent):
            return
        folder = paths.resolve_data_dir(environ={}, frozen=True, exe_dir=Path(exe_dir), local_dir=local_dir,
                                        create=False)[0]
        if folder is not None:
            found.append((folder, how))

    other = autostart.target(autostart._read(run_key))
    if other is not None:
        data_of(other.parent, "开机自启的 Evo")
    pointer = paths.read_pointer(local_dir / paths.POINTER_NAME)
    if pointer is not None:
        found.append((pointer, "C 盘的指路文件"))
    registered = installed.registered(uninstall_key)
    if registered and registered["location"]:
        data_of(registered["location"], "安装版")
    data_dir = _registered_data_dir(uninstall_key)
    if data_dir is not None:
        found.append((data_dir, "安装版登记的数据文件夹"))
    return found


def scan(log, data_dir=None, source=None, frozen=None, **where):
    """托盘程序启动时（写 C 盘指路文件之前）：现在的数据文件夹一局都没有，就找以前的战绩，找到的记进 settings.json。
    返回找到的 {"path", "games", "last", "how"}，没找到 / 不用找返回 None。where 是 candidates 的参数（测试用）。"""
    data_dir = Path(data_dir or paths.DATA_DIR)
    source = source or paths.DATA_SOURCE
    frozen = paths.FROZEN if frozen is None else frozen
    if not frozen or source in ("env", "project"):
        return None
    if _games(data_dir) > 0:
        if app_settings.get(OFFER_KEY):
            app_settings.set_value(OFFER_KEY, None)
        return None
    declined = {_key(p) for p in app_settings.get(DECLINED_KEY) or []}
    best, seen = None, {_key(data_dir)}
    # 上次找到、还没回答的也算上：第一次打开以后 C 盘指路文件已经改成指向现在这份，单靠它就找不回来了
    previous = app_settings.get(OFFER_KEY)
    earlier = [(Path(previous["path"]), previous.get("how") or "上次找到的")] if previous else []
    for folder, how in earlier + candidates(**where):
        k = _key(folder)
        if k in seen or k in declined or Path(folder).name.lower() != paths.DATA_NAME.lower():
            continue
        seen.add(k)
        info = data_move.describe_data(folder)
        if not info or not info.get("games"):
            continue
        offer = {"path": str(folder), "games": info["games"], "last": info["last"], "how": how}
        if best is None or (offer["last"] or "") > (best["last"] or ""):
            best = offer
    if app_settings.get(OFFER_KEY) != best:
        app_settings.set_value(OFFER_KEY, best)
    if best:
        log(f"找以前的战绩：现在的数据文件夹里还没有战绩，在 {best['path']} 找到了 {best['games']} 局"
            f"（{best['how']}），窗口顶部问要不要接着用")
    return best


def offer():
    """窗口顶部要不要问：返回找到的 {"path", "games", "last", "how", "blocked"}（blocked：现在不能改的原因，
    比如 Apex 开着），不用问返回 None。现在这份已经有了战绩就不再问。"""
    found = app_settings.get(OFFER_KEY)
    if not found or not data_move.supported():
        return None
    if _games(paths.DATA_DIR) > 0:
        app_settings.set_value(OFFER_KEY, None)
        return None
    return {**found, "blocked": data_move.blocker()}


def use(log):
    """点了"接着用以前的战绩"：和设置页"改用那份数据"一样，只改指路文件、重新打开 Evo。不能改时抛出 data_move.MoveError。"""
    found = app_settings.get(OFFER_KEY)
    if not found:
        raise data_move.MoveError("没有找到以前的战绩")
    data_move.start(found["path"], use_existing=True)
    app_settings.set_value(OFFER_KEY, None)
    log(f"找以前的战绩：玩家选了接着用 {found['path']}（{found['games']} 局）")


def decline(log):
    """点了"不用了"：这一份以后不再问。"""
    found = app_settings.get(OFFER_KEY)
    app_settings.set_value(OFFER_KEY, None)
    if found:
        declined = list(app_settings.get(DECLINED_KEY) or [])
        if found["path"] not in declined:
            declined.append(found["path"])
        app_settings.set_value(DECLINED_KEY, declined)
        log(f"找以前的战绩：玩家不用 {found['path']}，以后不再问这一份")
