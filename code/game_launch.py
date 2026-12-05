"""首页一键启动游戏：被动识别本机已安装的 Apex Legends（Steam / EA App）与常见国内加速器，支持延迟联动启动。

严格遵循项目原则 1（只看不动）：
- 只读 Windows 注册表卸载项 / Steam 库清单与进程名列表（game_detect.processes），不读游戏内存、不改游戏文件、不模拟键鼠点击
- 第三方加速器无公开命令行自动开启加速，这里只安全拉起客户端进程；一键启动时若加速器未运行，先打开加速器并按延迟（默认 5 秒）自动启动游戏，也提供「只开加速器」与「直接启动游戏」
- 只允许启动白名单 URI（steam://rungameid/1172470）或校验通过的本机绝对路径 .exe 文件
- 注册表扫描结果短时缓存（60 秒，手动点「重新识别」或传 refresh=True 时立刻刷新），保持总览页打开流畅。
"""

import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

try:
    import winreg
except ImportError:  # 非 Windows 兜底
    winreg = None

import app_settings
import game_detect
import obs_control

SETTING_KEY = "quick_launch"
STEAM_APP_ID = "1172470"
STEAM_URI = f"steam://rungameid/{STEAM_APP_ID}"
GAME_EXES = ("r5apex_dx12.exe", "r5apex.exe")
NAME_MAX = 20  # 自定义程序的名字最多几个字（2026-12-05 维护者要的：自选路径、自己取名）
DELAY_RANGE = (0, 30)
DEFAULT_DELAY = 5
CACHE_SECONDS = 60.0
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

# 常见 Apex 国内加速器目录：id、展示名、常见可执行文件名（小写）、注册表 DisplayName 关键字（小写）
ACCELERATORS = (
    {"id": "uu", "name": "网易 UU 加速器", "exes": ("uu.exe", "uu_launcher.exe"),
     "keywords": ("uu加速器", "netease uu", "uu booster", "网易uu")},
    {"id": "leigod", "name": "雷神加速器", "exes": ("leigod.exe", "leigodacc.exe", "leigod_launcher.exe"),
     "keywords": ("雷神加速器", "leigod")},
    {"id": "xunyou", "name": "迅游加速器", "exes": ("xunyou.exe", "xunyou_launcher.exe"),
     "keywords": ("迅游加速器", "xunyou")},
    {"id": "qiyou", "name": "奇游加速器", "exes": ("qiyou.exe", "qiyou_launcher.exe", "qiyouesports.exe"),
     "keywords": ("奇游", "qiyou")},
    {"id": "heybox", "name": "小黑盒加速器", "exes": ("heyboxacc.exe", "heybox_acc.exe"),
     "keywords": ("小黑盒加速器", "heyboxacc")},
    {"id": "biubiu", "name": "biubiu 加速器", "exes": ("biubiu.exe", "biubiuacc.exe"),
     "keywords": ("biubiu",)},
    {"id": "ak", "name": "AK 加速器", "exes": ("ak.exe", "akacc.exe", "akbooster.exe"),
     "keywords": ("ak加速器", "akbooster")},
    {"id": "bohe", "name": "薄荷加速器", "exes": ("bohe.exe", "boheacc.exe"),
     "keywords": ("薄荷加速器", "boheacc")},  # 不用 "bohe"：会撞上 Bohemia Interactive（Arma、DayZ）
    {"id": "baomiao", "name": "暴喵加速器", "exes": ("baomiao.exe", "baomiaobooster.exe"),
     "keywords": ("暴喵加速器", "baomiao")},
    {"id": "guguai", "name": "古怪加速器", "exes": ("guguai.exe", "guguaiacc.exe"),
     "keywords": ("古怪加速器", "guguai")},
    {"id": "tencent", "name": "腾讯网游加速器", "exes": ("qmacc.exe", "tgp_acc.exe"),
     "keywords": ("腾讯网游加速器",)},
    {"id": "golink", "name": "GoLink 加速器", "exes": ("golink.exe",),
     "keywords": ("golink",)},
)

_UNINSTALL_ROOTS = (
    (getattr(winreg, "HKEY_LOCAL_MACHINE", None), r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    (getattr(winreg, "HKEY_LOCAL_MACHINE", None), r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    (getattr(winreg, "HKEY_CURRENT_USER", None), r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
)

_cache_lock = threading.Lock()
_scan_cache = {"at": 0.0, "games": None, "accelerators": None}

# 测试钩子：可替换实际扫描或拉起函数，避免测试触碰真实注册表/启动真实程序
SCAN_OVERRIDE = None
LAUNCH_OVERRIDE = None


def _reg_value(root, subkey, name):
    if winreg is None or root is None:
        return None
    try:
        with winreg.OpenKey(root, subkey) as key:
            val, _ = winreg.QueryValueEx(key, name)
            return str(val) if val is not None else None
    except OSError:
        return None


def _clean_icon_exe(raw):
    """注册表 DisplayIcon 常带引号和 ',0' 图标序号，提取其中的 .exe 路径。"""
    if not raw:
        return None
    text = str(raw).strip()
    if text.startswith('"') and '"' in text[1:]:
        text = text[1:text.index('"', 1)]
    else:
        text = text.split(",")[0].strip()
    if text.lower().endswith(".exe") and Path(text).is_file():
        return str(Path(text))
    return None


def _iter_uninstall():
    """遍历 Windows 卸载项，返回 [{"name", "icon", "location"}]。"""
    if winreg is None:
        return []
    items = []
    for root, sub in _UNINSTALL_ROOTS:
        if root is None:
            continue
        try:
            with winreg.OpenKey(root, sub) as parent:
                count = winreg.QueryInfoKey(parent)[0]
                for i in range(count):
                    try:
                        child = winreg.EnumKey(parent, i)
                        with winreg.OpenKey(parent, child) as key:
                            def q(k):
                                try:
                                    v, _ = winreg.QueryValueEx(key, k)
                                    return str(v) if v is not None else ""
                                except OSError:
                                    return ""
                            name = q("DisplayName").strip()
                            if name:
                                items.append({"name": name, "icon": q("DisplayIcon"), "location": q("InstallLocation")})
                    except OSError:
                        continue
        except OSError:
            continue
    return items


def _steam_libraries(steam_root):
    """从 Steam 的 libraryfolders.vdf 读出所有游戏库文件夹。"""
    roots = [Path(steam_root)]
    vdf = Path(steam_root) / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        try:
            text = vdf.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                p = Path(m.group(1).replace("\\\\", "\\"))
                if p not in roots:
                    roots.append(p)
        except OSError:
            pass
    return roots


def _scan_games(uninstall=None):
    """扫描本机已安装的 Apex Legends（Steam / EA App）。返回 [{"id", "name", "target", "kind", "path"}]。"""
    found = []
    # 1. Steam 版 Apex
    steam_dir = (_reg_value(getattr(winreg, "HKEY_CURRENT_USER", None), r"Software\Valve\Steam", "SteamPath")
                 or _reg_value(getattr(winreg, "HKEY_LOCAL_MACHINE", None), r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")
                 or _reg_value(getattr(winreg, "HKEY_LOCAL_MACHINE", None), r"SOFTWARE\Valve\Steam", "InstallPath"))
    if steam_dir and Path(steam_dir).is_dir():
        for lib in _steam_libraries(steam_dir):
            manifest = lib / "steamapps" / f"appmanifest_{STEAM_APP_ID}.acf"
            game_dir = lib / "steamapps" / "common" / "Apex Legends"
            if manifest.is_file() or (game_dir / "r5apex_dx12.exe").is_file() or (game_dir / "r5apex.exe").is_file():
                found.append({"id": "steam", "name": "Apex Legends（Steam）", "kind": "uri",
                              "target": STEAM_URI, "path": str(game_dir if game_dir.is_dir() else lib)})
                break
    # 2. EA App 版 Apex（排除 Steam 库目录里的那份，Steam 的卸载项 DisplayName 也是 "Apex Legends"）
    steam_dirs = {os.path.normcase(str(Path(g["path"]).resolve())) for g in found if g["id"] == "steam"}

    def _is_steam_path(path_str):
        norm = os.path.normcase(str(Path(path_str).resolve()))
        return "steamapps" in norm or any(norm == d or norm.startswith(d + os.sep) for d in steam_dirs)

    ea_dir = (_reg_value(getattr(winreg, "HKEY_LOCAL_MACHINE", None), r"SOFTWARE\Respawn\Apex", "Install Dir")
              or _reg_value(getattr(winreg, "HKEY_LOCAL_MACHINE", None), r"SOFTWARE\WOW6432Node\Respawn\Apex", "Install Dir"))
    ea_exe = None
    if ea_dir and not _is_steam_path(ea_dir):
        base = Path(ea_dir)
        for cand in GAME_EXES:
            if (base / cand).is_file():
                ea_exe = str(base / cand)
                break
    if not ea_exe and uninstall:
        for item in uninstall:
            low = item["name"].lower()
            if "apex legends" in low and "steam" not in low:
                exe = _clean_icon_exe(item["icon"])
                if exe and Path(exe).name.lower() not in GAME_EXES:  # 图标可能是安装 / 卸载程序：只认游戏本体
                    exe = None
                if not exe and item["location"]:
                    for cand in GAME_EXES:
                        p = Path(item["location"]) / cand
                        if p.is_file():
                            exe = str(p)
                            break
                if exe and not _is_steam_path(exe):
                    ea_exe = exe
                    break
    if ea_exe:
        found.append({"id": "ea", "name": "Apex Legends（EA App）", "kind": "exe",
                      "target": ea_exe, "path": ea_exe})
    return found


def _find_acc_exe(entry, item):
    """加速器的程序：只认清单里写着的程序名（entry["exes"]），找不到返回 None（玩家可以在"配置"里自己选路径）。
    不能退回注册表 DisplayIcon 指的随便哪个 .exe：那常常是卸载程序（uninst.exe），一键启动会把卸载程序打开
    （2026-12-05 审 PR #51 时用假的注册表条目复现过）。"""
    exe = _clean_icon_exe(item.get("icon"))
    if exe and Path(exe).name.lower() in entry["exes"]:
        return exe
    loc = item.get("location")
    if loc and Path(loc).is_dir():
        root = Path(loc)
        for name in entry["exes"]:
            direct = root / name
            if direct.is_file():
                return str(direct)
            for sub in root.glob(f"*/{name}"):
                if sub.is_file():
                    return str(sub)
    return None


def _scan_accelerators(uninstall=None):
    """扫描注册表里安装的常见加速器。返回 [{"id", "name", "exes", "path"}]。"""
    uninstall = _iter_uninstall() if uninstall is None else uninstall
    found, seen = [], set()
    for item in uninstall:
        low = item["name"].lower()
        for entry in ACCELERATORS:
            if entry["id"] in seen:
                continue
            if any(kw in low for kw in entry["keywords"]):
                exe = _find_acc_exe(entry, item)
                if exe:
                    seen.add(entry["id"])
                    found.append({"id": entry["id"], "name": entry["name"], "exes": list(entry["exes"]), "path": exe})
                    break
    return found


def _cached_scan(refresh=False):
    if SCAN_OVERRIDE is not None:
        return SCAN_OVERRIDE()
    now = time.monotonic()
    with _cache_lock:
        if not refresh and _scan_cache["games"] is not None and now - _scan_cache["at"] < CACHE_SECONDS:
            return list(_scan_cache["games"]), list(_scan_cache["accelerators"])
    uninstall = _iter_uninstall()
    games = _scan_games(uninstall)
    accs = _scan_accelerators(uninstall)
    with _cache_lock:
        _scan_cache.update({"at": time.monotonic(), "games": games, "accelerators": accs})
    return list(games), list(accs)


def valid_exe(raw):
    """校验用户手动填写的 .exe 路径：必须是带盘符的绝对路径、以 .exe 结尾且文件存在。返回规范路径或 None。"""
    if not isinstance(raw, str):
        return None
    text = raw.strip().strip('"')
    if not text or not text.lower().endswith(".exe"):
        return None
    p = Path(text)
    if not p.is_absolute() or not p.drive or not p.is_file():
        return None
    return str(p)


def saved_config(settings=None):
    """读用户保存的一键启动配置并做安全归一。"""
    raw = (app_settings.load() if settings is None else settings).get(SETTING_KEY)
    raw = raw if isinstance(raw, dict) else {}
    lo, hi = DELAY_RANGE
    delay = raw.get("delay", DEFAULT_DELAY)
    if isinstance(delay, bool) or not isinstance(delay, int) or not lo <= delay <= hi:
        delay = DEFAULT_DELAY
    return {
        "game": str(raw.get("game") or ""),
        "game_path": str(raw.get("game_path") or "").strip(),
        "game_name": clean_name(raw.get("game_name")) or "",
        "accelerator": str(raw.get("accelerator") or ""),
        "accelerator_path": str(raw.get("accelerator_path") or "").strip(),
        "accelerator_name": clean_name(raw.get("accelerator_name")) or "",
        "delay": delay,
    }


def short_name(name):
    """首页一键启动那一条里显示的加速器简称：去掉末尾的"加速器"（前面有⚡图标），"网易 UU 加速器"→"网易 UU"。"""
    return name[:-3].strip() if name.endswith("加速器") and name[:-3].strip() else name


def clean_name(raw):
    """玩家给自定义程序取的名字：去掉首尾空白和控制字符，最多 NAME_MAX 个字；没填、不是字符串返回 None。"""
    if not isinstance(raw, str):
        return None
    text = "".join(ch for ch in raw if ch.isprintable()).strip()
    return text[:NAME_MAX] or None


def _running_acc_paths(procs, known_ids):
    """补全正在运行但注册表卸载项里没扫到的常见加速器（只对匹配的加速器进程查路径，不碰游戏进程）。"""
    extra = []
    by_exe = {exe: entry for entry in ACCELERATORS for exe in entry["exes"]}
    seen = set(known_ids)
    for pid, name in procs:
        entry = by_exe.get(name)
        if not entry or entry["id"] in seen:
            continue
        path = obs_control._exe_path(pid)
        if path and path.is_file():
            seen.add(entry["id"])
            extra.append({"id": entry["id"], "name": entry["name"], "exes": list(entry["exes"]), "path": str(path)})
    return extra


def view(settings=None, refresh=False, processes=None):
    """首页「一键启动」卡片要渲染和接口返回的完整视图。"""
    cfg = saved_config(settings)
    procs = game_detect.processes() if processes is None else list(processes)
    running_names = {name for _, name in procs}
    games, accs = _cached_scan(refresh=refresh)
    # 补充正在运行但卸载项里没扫到的加速器
    if SCAN_OVERRIDE is None:
        accs = accs + _running_acc_paths(procs, {a["id"] for a in accs})

    game_running = bool(running_names & game_detect.GAME_PROCESSES)
    games_out = [dict(g) for g in games]
    if cfg["game_path"] and valid_exe(cfg["game_path"]):
        games_out.append({"id": "custom", "name": cfg["game_name"] or f"自定义（{Path(cfg['game_path']).name}）",
                          "kind": "exe", "target": valid_exe(cfg["game_path"]), "path": valid_exe(cfg["game_path"])})

    accs_out = []
    for a in accs:
        exes = set(a.get("exes") or ()) | {Path(a["path"]).name.lower()}
        accs_out.append({**a, "short": short_name(a["name"]), "running": bool(running_names & exes)})
    if cfg["accelerator_path"] and valid_exe(cfg["accelerator_path"]):
        cpath = valid_exe(cfg["accelerator_path"])
        accs_out.append({"id": "custom", "name": cfg["accelerator_name"] or f"自定义（{Path(cpath).stem}）",
                         "short": cfg["accelerator_name"] or Path(cpath).stem,
                         "exes": [Path(cpath).name.lower()], "path": cpath,
                         "running": Path(cpath).name.lower() in running_names})

    # 选中当前要用的游戏和加速器（没设过时默认挑第一个识别到的；优先挑正在运行的加速器）
    selected_game = next((g for g in games_out if g["id"] == cfg["game"]), None) or (games_out[0] if games_out else None)
    if cfg["accelerator"] == "none":
        selected_acc = None
    else:
        selected_acc = next((a for a in accs_out if a["id"] == cfg["accelerator"]), None)
        if selected_acc is None and not cfg["accelerator"] and accs_out:
            selected_acc = next((a for a in accs_out if a["running"]), accs_out[0])

    return {
        "games": games_out,
        "accelerators": accs_out,
        "selected_game": selected_game,
        "selected_acc": selected_acc,
        "game_running": game_running,
        "acc_running": bool(selected_acc and selected_acc["running"]),
        "config": {
            "game": cfg["game"] or (selected_game["id"] if selected_game else ""),
            "game_path": cfg["game_path"],
            "game_name": cfg["game_name"],
            "accelerator": cfg["accelerator"] if cfg["accelerator"] == "none" else (
                selected_acc["id"] if selected_acc else ""),
            "accelerator_path": cfg["accelerator_path"],
            "accelerator_name": cfg["accelerator_name"],
            "delay": cfg["delay"],
        },
        "delay_range": DELAY_RANGE,
        "name_max": NAME_MAX,
    }


def _open_target(kind, target):
    """安全拉起白名单 URI 或本机 .exe。"""
    if LAUNCH_OVERRIDE is not None:
        return LAUNCH_OVERRIDE(kind, target)
    if kind == "uri":
        if target != STEAM_URI:
            raise ValueError("不支持的启动地址")
        os.startfile(target)
        return
    exe = valid_exe(target)
    if not exe:
        raise FileNotFoundError(f"找不到程序：{target}")
    p = Path(exe)
    subprocess.Popen([str(p)], cwd=str(p.parent),
                     creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run(action, settings=None, processes=None, timer_factory=threading.Timer):
    """执行启动动作：action ∈ ('both', 'accelerator', 'game')。返回 (ok, dict)。"""
    if action not in ("both", "accelerator", "game"):
        return False, {"ok": False, "error": "不认识的启动操作"}
    state = view(settings=settings, processes=processes)
    game = state["selected_game"]
    acc = state["selected_acc"]
    delay = state["config"]["delay"]

    if action == "accelerator":
        if not acc:
            return False, {"ok": False, "error": "还没识别到加速器，请点「配置」手动选择加速器程序"}
        if acc["running"]:
            return True, {"ok": True, "text": f"{acc['name']} 已经在运行中", "delayed": 0}
        try:
            _open_target("exe", acc["path"])
        except OSError as e:
            return False, {"ok": False, "error": f"打不开 {acc['name']}（{e.strerror or e}）"}
        return True, {"ok": True, "text": f"已打开 {acc['name']}", "delayed": 0}

    if action == "game":
        if state["game_running"]:
            return True, {"ok": True, "text": "Apex Legends 已经在运行中", "delayed": 0}
        if not game:
            return False, {"ok": False, "error": "还没识别到 Apex Legends，请点「配置」手动选择游戏程序"}
        try:
            _open_target(game["kind"], game["target"])
        except (OSError, ValueError) as e:
            return False, {"ok": False, "error": f"启动游戏失败（{e}）"}
        return True, {"ok": True, "text": f"正在启动 {game['name']}", "delayed": 0}

    # action == "both"：一键启动（加速器未运行时先开加速器，等 delay 秒再启动游戏；已运行时直接开游戏）
    if state["game_running"]:
        return True, {"ok": True, "text": "Apex Legends 已经在运行中", "delayed": 0}
    if not game:
        return False, {"ok": False, "error": "还没识别到 Apex Legends，请点「配置」手动选择游戏程序"}
    if not acc:
        try:
            _open_target(game["kind"], game["target"])
        except (OSError, ValueError) as e:
            return False, {"ok": False, "error": f"启动游戏失败（{e}）"}
        return True, {"ok": True, "text": f"未配置加速器，正在直接启动 {game['name']}", "delayed": 0}
    if acc["running"]:
        try:
            _open_target(game["kind"], game["target"])
        except (OSError, ValueError) as e:
            return False, {"ok": False, "error": f"启动游戏失败（{e}）"}
        return True, {"ok": True, "text": f"{acc['name']} 已在运行，正在启动 {game['name']}", "delayed": 0}

    try:
        _open_target("exe", acc["path"])
    except OSError as e:
        return False, {"ok": False, "error": f"打不开 {acc['name']}（{e.strerror or e}）"}
    if delay > 0:
        def _later():
            if not game_detect.game_running():
                try:
                    _open_target(game["kind"], game["target"])
                except (OSError, ValueError) as e:
                    # 已经回了"X 秒后自动启动"：定时器里失败只能记日志（玩家随时看得到 logs\evo.log）
                    logging.getLogger("evo").warning("一键启动：延迟启动 %s 失败（%s）", game["name"], e)
        t = timer_factory(delay, _later)
        t.daemon = True
        t.start()
        return True, {"ok": True, "text": f"已打开 {acc['name']}，{delay} 秒后自动启动 {game['name']}", "delayed": delay}
    try:
        _open_target(game["kind"], game["target"])
    except (OSError, ValueError) as e:
        return False, {"ok": False, "error": f"已打开 {acc['name']}，但启动游戏失败（{e}）"}
    return True, {"ok": True, "text": f"已打开 {acc['name']} 并启动 {game['name']}", "delayed": 0}
