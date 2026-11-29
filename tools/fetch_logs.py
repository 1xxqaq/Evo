"""下载玩家在 Evo 设置页「发送日志」发来的日志（开发工具；玩家把 6 位短码发到 QQ 群，见 code/send_logs.py）。

用法：python tools/fetch_logs.py K7Q2F9              下载并解压到 bugs_test/日志_K7Q2F9/，打印问题描述、电脑信息、每个日志的时间范围
      python tools/fetch_logs.py K7Q2F9 --out 文件夹  解压到别处
      python tools/fetch_logs.py K7Q2F9 --local      从 wrangler dev 的本机存储桶取（测试 server/stats 时用）

要 wrangler（已经 wrangler login）：存储桶 evo-logs 不公开，只有开发者的 Cloudflare 账号取得到。短码大小写都行。
存储桶 30 天自动删除，过期了取不到。日志里有玩家和队友的游戏名：bugs_test/ 不进 git。
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATS_DIR = ROOT / "server" / "stats"
BUCKET = "evo-logs"
CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # 同 server/stats/logs.js
CODE = re.compile(f"^[{CODE_CHARS}]{{6}}$")
STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")


def normalize(code):
    """玩家发来的短码 → 大写、去掉空格和横线；格式不对返回 None。"""
    code = re.sub(r"[\s\-]", "", code or "").upper()
    return code if CODE.match(code) else None


def download(code, dest, local=False):
    """用 wrangler 把 evo-logs/短码.zip 下载到 dest；没有这个短码（或过期了）返回 False。"""
    exe = shutil.which("wrangler")
    if not exe:
        sys.exit("找不到 wrangler：先装 Node.js 和 Wrangler（npm install -g wrangler），再运行 wrangler login")
    result = subprocess.run([exe, "r2", "object", "get", f"{BUCKET}/{code}.zip", "--file", str(dest),
                             "--local" if local else "--remote"],
                            cwd=STATS_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0 or not Path(dest).is_file() or Path(dest).stat().st_size == 0:
        print((result.stdout + result.stderr).strip()[-800:])
        return False
    return True


def time_range(path):
    """日志里第一行和最后一行带时间的那一行的时间：(开始, 结束)；没有返回 (None, None)。"""
    first = last = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = STAMP.match(line)
            if m:
                first = first or m.group(1)
                last = m.group(1)
    return first, last


def report(folder):
    """打印解压出来的东西：问题描述、info.txt、每个日志的时间范围。"""
    folder = Path(folder)
    note = folder / "feedback.txt"
    print("\n[问题描述]")
    print("  " + (note.read_text(encoding="utf-8-sig").strip().replace("\n", "\n  ") if note.is_file() else "（没写）"))
    info = folder / "info.txt"
    if info.is_file():
        print("\n" + info.read_text(encoding="utf-8-sig").rstrip())
    logs = sorted((folder / "evo_logs").glob("evo.log*"),
                  key=lambda p: -int(p.suffix[1:]) if p.suffix[1:].isdigit() else 0)
    print("\n[日志]（从旧到新）")
    for path in logs:
        start, end = time_range(path)
        print(f"  {path.name}：{start or '-'} 到 {end or '-'}（{path.stat().st_size // 1024} KB）")
    if not logs:
        print("  （没有日志文件）")


def main():
    parser = argparse.ArgumentParser(description="下载玩家「发送日志」发来的日志")
    parser.add_argument("code", help="玩家发来的 6 位短码")
    parser.add_argument("--out", help="解压到哪个文件夹（默认 bugs_test/日志_短码）")
    parser.add_argument("--local", action="store_true", help="从 wrangler dev 的本机存储桶取（测试用）")
    args = parser.parse_args()
    code = normalize(args.code)
    if code is None:
        sys.exit(f"短码格式不对：{args.code}（应该是 6 位，只有大写字母和 2–9 的数字，没有 I、L、O、0、1）")
    out = Path(args.out) if args.out else ROOT / "bugs_test" / f"日志_{code}"
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / f"{code}.zip"
        print(f"下载 {BUCKET}/{code}.zip（{'本机' if args.local else 'Cloudflare'}）…")
        if not download(code, zip_path, args.local):
            sys.exit(f"取不到 {code}：短码不对，或者已经过了 30 天被删掉了")
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(zip_path, out / f"{code}.zip")
        with zipfile.ZipFile(zip_path) as zf:
            for item in zf.infolist():  # 只解压认识的几种文件，名字里不许有 ..（压缩包是网上来的）
                name = item.filename
                if ".." in Path(name).parts or Path(name).is_absolute() or not re.fullmatch(
                        r"(evo_logs/evo\.log(\.\d+)?|info\.json|info\.txt|feedback\.txt)", name):
                    print(f"  跳过不认识的文件：{name}")
                    continue
                zf.extract(item, out)
    print(f"解压到 {out}")
    report(out)


if __name__ == "__main__":
    main()
