"""做内置录像用的精简版 OBS：python tools/obs_lite.py [--src OBS 的文件夹] → dist/obs/（2026-11-30 用户定的）。

Evo 的"Evo"录制策略改用一份内置的 OBS 录（obs_engine.py）：站在 OBS 的肩膀上，显卡编码、抓窗口、录声音的兼容性
都是 OBS 的。玩家不用另外装 OBS，也看不到它（隐藏启动，见 obs_engine）。只在开发电脑上用。
1. 从装好的 OBS（默认：这台电脑上找到的那一份，obs_control.find_exe；Steam 版、安装版都行）复制一份，
   去掉录像用不到的：内置浏览器（361 MB，录游戏用不到）、调试文件（.pdb）、采集卡、VLC、VST、脚本、WebRTC、
   NVIDIA 特效滤镜、图片和文字源、摄像头（DROP_PLUGINS）。2026-11-30 实测：549 MB → 101 MB，压缩以后 40 MB。
   还去掉"游戏采集"（注入游戏）专用的文件（DROP_HOOK，2026-12-01 用户定的，R-01 审核）：win-capture 里的 graphics-hook、
   inject-helper、get-graphics-offsets、Vulkan 层的清单。Evo 只用窗口采集、显示器采集（原则 1），从文件上保证内置 OBS
   不可能注入游戏，也不会往玩家电脑的 C:\\ProgramData\\obs-studio-hook 放钩子文件；做完自检没有这些文件（HOOK_PATTERNS）
2. OBS 33 的 obs.dll 写死了一份核心插件名单，名单上的插件文件少一个就整批都不加载（tools/obs_stub.c 里写了原委）：
   去掉的插件换成空壳（obs_stub.c 用 MSYS2 的 gcc 编，9.7 KB），OBS 找得到、初始化失败、跳过。
   OBS 自带的控制接口 obs-websocket 也不要（它监听所有网卡，Windows 会弹防火墙窗口），那个位置放 Evo 自己的小插件
   （tools/obs_evo_control.c：本机命名管道，开始、停止、问状态），obs_engine 用它控制 OBS
3. 自检：obs.dll 里那份名单上的每个插件都有文件；录像要的插件（KEEP）都是真的；OBS 换了版本名单变了就停下
4. 放 portable_mode.txt（便携模式：设置存在 OBS 自己的文件夹里，不碰玩家自己装的 OBS）、disable_updater（不自己更新）、
   BUILD.txt（OBS 的版本、源码地址、去掉了哪些、空壳的源码在哪：OBS 是 GPL-2.0 或更新版本，要让拿到程序的人拿得到源码）、
   evo_sources.json（两个小插件的源码和本脚本的 SHA-256：build.py 打包时对一下，改了源码忘了重做就停下，见 stale）
发版不用每次跑这个脚本（2026-11-30 用户定的）：build.py 停下时才跑。换 OBS 的版本是单独的决定，先问用户
（Steam 版 OBS 会自己更新，每版重做可能悄悄换成没测过的 OBS，玩家一键更新还要多下约 40 MB）。
build.py 打包时把 dist/obs 复制进 Evo\\obs（obs_engine.find_dir 找得到它；源码运行时直接用 dist/obs）。
"""

import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import code_path  # noqa: F401  （之后才能 import 程序代码）
import obs_control

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "obs"  # dist/ 不进 git
WORK = ROOT / "build" / "obs"  # 编好的空壳放这里
MSYS2 = Path(os.environ.get("MSYS2_ROOT", r"E:\msys64"))
STUB_SOURCE = Path(__file__).with_name("obs_stub.c")
CONTROL_SOURCE = Path(__file__).with_name("obs_evo_control.c")
CONTROL_SLOT = "obs-websocket"  # Evo 的控制插件放在 OBS 自带的控制接口原来的位置（名单上的核心插件，OBS 一定加载）
FINGERPRINT_NAME = "evo_sources.json"  # 做精简版时这几个文件的 SHA-256（放在 dist/obs 里，build.py 打包时对）
FINGERPRINT_FILES = [STUB_SOURCE, CONTROL_SOURCE, Path(__file__)]

# 录像用不到的插件：换成空壳（名单上的）或者直接不要（不在名单上的）
DROP_PLUGINS = {"obs-browser", "aja", "aja-output-ui", "decklink", "decklink-captions", "decklink-output-ui",
                "vlc-video", "obs-vst", "frontend-tools", "obs-webrtc", "nv-filters", "image-source", "obs-text",
                "text-freetype2", "win-dshow", "coreaudio-encoder", CONTROL_SLOT}
# 录像要的插件：抓窗口和屏幕、录声音、编码（N 卡、A 卡和 MP4 混流在 obs-ffmpeg 里、Intel、x264 是启动时先用的占位）、
# 输出、控制接口；obs-transitions、obs-filters、rtmp-services 是 OBS 自己启动要的
KEEP = ["win-capture", "win-wasapi", "obs-ffmpeg", "obs-nvenc", "obs-qsv11", "obs-x264", "obs-outputs",
        "obs-transitions", "obs-filters", "rtmp-services"]
DROP_DATA = {"obs-scripting"}
DROP_BIN = {"lua51.dll", "obs-scripting.dll", "datachannel.dll"}  # 脚本、WebRTC 用的
DROP_TOP = {"scripts"}  # Steam 版自己的安装脚本
# "游戏采集"（往游戏里注入钩子）专用的文件，在 core/win-capture/data 里（2026-12-01 用户定的，R-01 审核：反作弊管的是
# 游戏进程，风险本来就低；删掉是为了从文件上保证内置 OBS 不注入游戏、不往 C:\ProgramData\obs-studio-hook 放钩子文件）。
# win-capture.dll 照样加载：窗口采集、显示器采集不用它们；游戏采集只是用不了（Evo 从来不建）。compatibility.json 留着
# （窗口采集也读它，是哪些游戏抓不到的提示）
DROP_HOOK = {"graphics-hook32.dll", "graphics-hook64.dll", "inject-helper32.exe", "inject-helper64.exe",
             "get-graphics-offsets32.exe", "get-graphics-offsets64.exe", "obs-vulkan32.json", "obs-vulkan64.json"}
HOOK_PATTERNS = ("graphics-hook*", "inject-helper*", "get-graphics-offsets*", "obs-vulkan*")  # 做完以后 dist/obs 里不能有


def source_dir(given):
    if given:
        return Path(given)
    exe = obs_control.find_exe()
    if exe is None:
        raise SystemExit("没找到装好的 OBS：用 --src 指定 OBS 的文件夹（里面有 bin\\64bit\\obs64.exe）")
    return Path(exe).resolve().parents[2]


def file_version(path):
    """exe / dll 的文件版本（"33.0.1.0"），读不出返回 None。"""
    ver = ctypes.windll.version
    size = ver.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    buf = ctypes.create_string_buffer(size)
    if not ver.GetFileVersionInfoW(str(path), 0, size, buf):
        return None
    ptr, length = ctypes.c_void_p(), ctypes.c_uint()
    if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
        return None
    ms, ls = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint32))[2:4]
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def core_modules(obs_dll):
    """obs.dll 里写死的核心插件名单（一串挨着的插件名，里面有 win-capture）。"""
    data = Path(obs_dll).read_bytes()
    for m in re.finditer(rb"(?:[a-z0-9\-]{3,25}\x00+){8,}", data):
        names = [x.decode() for x in m.group(0).split(b"\x00") if x]
        if "win-capture" in names and "obs-ffmpeg" in names:
            return [n for n in names if "-" in n or n in {"aja", "decklink"} or n in DROP_PLUGINS | set(KEEP)]
    raise SystemExit("obs.dll 里找不到核心插件名单：OBS 改了写法，要重新看 obs_stub.c 的办法还行不行")


def build_dll(source):
    """用 MSYS2 的 gcc 把 tools/ 里的 C 源码编成 DLL（build/obs/<名字>.dll），源码没变就不重编。"""
    WORK.mkdir(parents=True, exist_ok=True)
    dll = WORK / f"{source.stem}.dll"
    if dll.exists() and dll.stat().st_mtime >= source.stat().st_mtime:
        return dll
    gcc = MSYS2 / "ucrt64" / "bin" / "gcc.exe"
    if not gcc.exists():
        raise SystemExit(f"找不到 MSYS2 的 gcc（{gcc}）：先装 MSYS2 和 mingw-w64-ucrt-x86_64-gcc（见 tools/build_ffmpeg.py）")
    env = {**os.environ, "PATH": f"{gcc.parent};{os.environ.get('PATH', '')}"}
    subprocess.run([str(gcc), "-shared", "-O2", "-s", "-static", "-Wall", "-o", str(dll), str(source)], check=True, env=env)
    return dll


def fingerprint(files=None):
    """{文件名: SHA-256}：两个小插件的源码和本脚本（files 只给测试换）。"""
    return {Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in (files or FINGERPRINT_FILES)}


def stale(obs_dir, files=None):
    """dist/obs 是不是要重做：返回原因（"没有记源码的指纹"、"改过了：obs_evo_control.c"），不用重做返回 None。
    build.py 打包时调用：改了小插件的源码（或本脚本）却忘了重做，发出去的还是旧插件。"""
    try:
        saved = json.loads((Path(obs_dir) / FINGERPRINT_NAME).read_text(encoding="utf-8")).get("files")
    except (OSError, ValueError, AttributeError):
        return "没有记源码的指纹（旧的精简版）"
    now = fingerprint(files)
    changed = sorted(name for name in now if not isinstance(saved, dict) or saved.get(name) != now[name])
    return f"改过了：{'、'.join(changed)}" if changed else None


def folder_size(path):
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())


def make(src, out=OUT):
    src, out = Path(src), Path(out)
    exe = src / "bin" / "64bit" / "obs64.exe"
    if not exe.is_file():
        raise SystemExit(f"{src} 里没有 bin\\64bit\\obs64.exe")
    if not (src / "core").is_dir():
        raise SystemExit(f"{src} 里没有 core 文件夹：这个脚本按 OBS 32 起的文件夹结构写的（插件在 core\\<名字>\\）")
    names = core_modules(src / "bin" / "64bit" / "obs.dll")

    def ignore(folder, entries):
        folder = Path(folder)
        drop = {e for e in entries if e.endswith(".pdb")}
        if folder == src:
            drop |= DROP_TOP & set(entries)
        elif folder == src / "core":
            drop |= DROP_PLUGINS & set(entries)
        elif folder == src / "data":
            drop |= DROP_DATA & set(entries)
        elif folder == src / "bin" / "64bit":
            drop |= {e for e in entries if e in DROP_BIN or e.lower().startswith(("obspython", "_obspython"))}
        elif folder == src / "core" / "win-capture" / "data":
            drop |= DROP_HOOK & set(entries)
        return drop

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out, ignore=ignore)
    stub, control = build_dll(STUB_SOURCE), build_dll(CONTROL_SOURCE)
    stubbed = sorted(DROP_PLUGINS & set(names) - {CONTROL_SLOT})
    for name in stubbed:
        (out / "core" / name).mkdir(parents=True, exist_ok=True)
        shutil.copy2(stub, out / "core" / name / f"{name}.dll")
    (out / "core" / CONTROL_SLOT).mkdir(parents=True, exist_ok=True)
    shutil.copy2(control, out / "core" / CONTROL_SLOT / f"{CONTROL_SLOT}.dll")
    (out / "portable_mode.txt").write_text("", encoding="utf-8")
    (out / FINGERPRINT_NAME).write_text(json.dumps({"made": date.today().isoformat(), "files": fingerprint()},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "disable_updater").write_text("", encoding="utf-8")

    missing = [n for n in names if not (out / "core" / n / f"{n}.dll").is_file()]
    if missing:
        raise SystemExit(f"核心插件名单上的这些没有文件，OBS 会一个插件都不加载：{missing}（OBS 换了版本？把它们加进 DROP_PLUGINS 或 KEEP）")
    fake = [n for n in KEEP if (out / "core" / n / f"{n}.dll").stat().st_size == stub.stat().st_size]
    absent = [n for n in KEEP if not (out / "core" / n / f"{n}.dll").is_file()]
    if fake or absent:
        raise SystemExit(f"录像要的插件不对：没有 {absent}，是空壳 {fake}")
    hooks = sorted(str(p.relative_to(out)) for pattern in HOOK_PATTERNS for p in out.rglob(pattern))
    if hooks:
        raise SystemExit(f"精简版里还有游戏采集（注入游戏）用的文件：{hooks}（OBS 换了版本、挪了位置？加进 DROP_HOOK）")
    unknown = sorted(set(names) - DROP_PLUGINS - set(KEEP))
    version = file_version(exe) or "?"
    (out / "BUILD.txt").write_text(f"""Evo 内置录像用的精简版 OBS Studio（tools/obs_lite.py 在 {date.today()} 做的）

OBS Studio {version}，从这台电脑上装好的那一份复制：{src}
OBS Studio 是 GPL-2.0 或更新版本（许可证全文在 data/obs-studio/license/gplv2.txt），
源码：https://github.com/obsproject/obs-studio （这个版本的标签：{'.'.join(version.split('.')[:3])}）

改动（只删文件、不改 OBS 的程序）：
- 去掉了调试文件（.pdb）、内置浏览器（Chromium）、脚本（Lua / Python）、Steam 的安装脚本
- 去掉了"游戏采集"（往游戏里注入钩子）专用的文件：core/win-capture/data 里的
  {', '.join(sorted(DROP_HOOK))}
  （Evo 只用窗口采集和显示器采集，不注入游戏；也不会往 C:\\ProgramData\\obs-studio-hook 放钩子文件）
- 这些插件换成了空壳（core/<名字>/<名字>.dll，源码 tools/obs_stub.c，Evo 仓库 https://github.com/Evo-Apex/Evo）：
  {', '.join(stubbed)}
- 控制接口 obs-websocket 换成了 Evo 的控制插件（core/{CONTROL_SLOT}/{CONTROL_SLOT}.dll，源码 tools/obs_evo_control.c）：
  只开一条本机命名管道（不监听网络），Evo 用它开始、停止录像
- 加了 portable_mode.txt（设置存在这个文件夹里）、disable_updater（不自己更新）

核心插件名单（obs.dll）：{', '.join(names)}
名单上既不在 DROP_PLUGINS 也不在 KEEP 的（原样留着）：{', '.join(unknown) or '没有'}
""", encoding="utf-8")
    return out, version, stubbed, unknown


def main():
    parser = argparse.ArgumentParser(description="做内置录像用的精简版 OBS（dist/obs）")
    parser.add_argument("--src", help="装好的 OBS 的文件夹（里面有 bin\\64bit\\obs64.exe），默认用这台电脑上找到的")
    parser.add_argument("--out", default=str(OUT), help="放到哪（默认 dist/obs）")
    args = parser.parse_args()
    src = source_dir(args.src)
    out, version, stubbed, unknown = make(src, args.out)
    print(f"OBS {version}：{src}")
    print(f"  完整 {folder_size(src) / 2**20:.0f} MB → 精简 {folder_size(out) / 2**20:.0f} MB（{out}）")
    print(f"  换成空壳的 {len(stubbed)} 个插件：{', '.join(stubbed)}")
    if unknown:
        print(f"  名单上新出现的插件（原样留着，看看要不要换成空壳）：{', '.join(unknown)}")


if __name__ == "__main__":
    sys.exit(main())
