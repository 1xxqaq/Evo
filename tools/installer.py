"""做 exe 安装程序（Inno Setup 7，脚本 tools/evo.iss；2026-11-30 用户定的做法，见 docs/底座.md「安装程序」）。

release.py 会调用这两步，一般不用单独运行：
1. register_stub()：打包以后、压缩以前，编"只登记"的小安装程序，放进 dist/Evo/_internal/setup/Evo-register.exe，
   跟着压缩包、补丁包走（压缩包版一键更新以后用它原地变成安装版，code/installed.py）
2. build_setup(压缩包)：用压缩包里的文件（和压缩包一模一样，包括使用说明和 evo_files.json 清单）做
   dist/Evo-<版本号>-setup.exe 和同名的 .sha256

单独试：python tools/installer.py（用 dist 里当前版本的压缩包；没有就先 python tools/release.py --allow-dirty）

要先装 Inno Setup 7（只在开发电脑上，不进 Evo）：winget install JRSoftware.InnoSetup.7 --scope user
找 ISCC.exe 的顺序：环境变量 EVO_ISCC → %LOCALAPPDATA%\\Programs\\Inno Setup 7 → Program Files 里的 Inno Setup 7 → PATH
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import code_path  # noqa: F401  先把 code/ 加进搜索路径，下面才能 import 程序代码（见 code_path.py）
from storage import APP_VERSION

ROOT = Path(__file__).resolve().parent.parent  # 项目文件夹（本文件在 tools/ 里）
DIST = ROOT / "dist"
APP = DIST / "Evo"
ISS = ROOT / "tools" / "evo.iss"
ICON = ROOT / "build" / "icon" / "evo.ico"  # build.py 生成的
SMALL_IMAGE = ROOT / "build" / "icon" / "setup-small.png"  # 安装向导右上角的小图标，这里用 Evo 的图标生成
STUB_REL = Path("_internal") / "setup" / "Evo-register.exe"  # 和 code/installed.py 的 REGISTER_EXE 对应


class InstallerError(Exception):
    """做安装程序出了问题。"""


def find_iscc():
    """Inno Setup 7 的命令行编译器 ISCC.exe；没装返回 None。"""
    env = os.environ
    candidates = [env.get("EVO_ISCC"),
                  env.get("LOCALAPPDATA") and Path(env["LOCALAPPDATA"]) / "Programs" / "Inno Setup 7" / "ISCC.exe",
                  env.get("ProgramFiles") and Path(env["ProgramFiles"]) / "Inno Setup 7" / "ISCC.exe",
                  env.get("ProgramFiles(x86)") and Path(env["ProgramFiles(x86)"]) / "Inno Setup 7" / "ISCC.exe",
                  shutil.which("ISCC")]
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c)
    return None


def num_version(version):
    """exe 文件属性里的版本号只能是数字：0.7.7 → 0.7.7.0，0.7.0b2 → 0.7.0.0。"""
    nums = [int(n) for n in re.findall(r"\d+", version.split("b")[0])][:3]
    return ".".join(str(n) for n in nums + [0] * (4 - len(nums)))


def small_image():
    """安装向导右上角的小图标（110 像素的 PNG，Inno 按缩放比例缩）。"""
    if not SMALL_IMAGE.is_file():
        from icons import base_icon  # 和托盘、exe 图标同一个来源

        img, _ = base_icon(110)
        SMALL_IMAGE.parent.mkdir(parents=True, exist_ok=True)
        img.save(SMALL_IMAGE)
    return SMALL_IMAGE


def compile_iss(defines, out_dir, out_name, iscc=None):
    """运行 ISCC 编 tools/evo.iss，返回编出来的 exe。defines 是 {名字: 值}（值是 None 表示只定义这个名字）。"""
    iscc = iscc or find_iscc()
    if iscc is None:
        raise InstallerError("没找到 Inno Setup 7 的 ISCC.exe：先 winget install JRSoftware.InnoSetup.7 --scope user")
    args = [str(iscc), "/Q"]
    all_defines = {"OutputDir": str(out_dir), "OutputName": out_name, **defines}
    if ICON.is_file():
        all_defines["IconFile"] = str(ICON)
    all_defines["SmallImage"] = str(small_image())
    for name, value in all_defines.items():
        args.append(f"/D{name}" if value is None else f"/D{name}={value}")
    args.append(str(ISS))
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    exe = Path(out_dir) / f"{out_name}.exe"
    if result.returncode != 0 or not exe.is_file():
        raise InstallerError(f"ISCC 出错（返回码 {result.returncode}）：\n{(result.stdout + result.stderr).strip()}")
    return exe


def register_stub(version=APP_VERSION, app=APP):
    """编"只登记"的小安装程序，放进打包好的 Evo 文件夹（压缩包里带上）。返回它的路径。"""
    target = Path(app) / STUB_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="evo-iss-") as tmp:
        exe = compile_iss({"AppVersion": version, "NumVersion": num_version(version), "REGISTER_ONLY": None},
                          tmp, "Evo-register")
        shutil.copy2(exe, target)
    return target


def build_setup(zip_path, version=APP_VERSION, out_dir=DIST):
    """用压缩包里的文件做安装程序 Evo-<版本号>-setup.exe，写同名的 .sha256。返回 (安装程序, SHA-256)。"""
    name = f"Evo-{version}-setup"
    with tempfile.TemporaryDirectory(prefix="evo-setup-") as tmp:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp)  # 自己刚打的压缩包
        source = Path(tmp) / "Evo"
        if not (source / "Evo.exe").is_file():
            raise InstallerError(f"{zip_path} 里没有 Evo/Evo.exe")
        exe = compile_iss({"AppVersion": version, "NumVersion": num_version(version), "SourceDir": str(source)},
                          out_dir, name)
    digest = sha256(exe)
    (Path(out_dir) / f"{exe.name}.sha256").write_text(f"{digest}  {exe.name}\n", encoding="utf-8")
    return exe, digest


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="用 dist 里的压缩包做 exe 安装程序（Inno Setup 7）")
    parser.add_argument("zip", nargs="?", type=Path, default=DIST / f"Evo-{APP_VERSION}-win64.zip",
                        help="压缩包（默认 dist 里当前版本的）")
    args = parser.parse_args()
    if not args.zip.is_file():
        print(f"没有 {args.zip}：先 python tools/release.py（只是试就加 --allow-dirty）")
        return 1
    m = re.fullmatch(r"Evo-(.+?)(?:-dirty)?-win64\.zip", args.zip.name)
    version = m.group(1) if m else APP_VERSION
    try:
        exe, digest = build_setup(args.zip, version)
    except InstallerError as e:
        print(f"❌ {e}")
        return 1
    print(f"{exe}（{exe.stat().st_size / 2**20:.1f} MB）")
    print(f"SHA-256：{digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
