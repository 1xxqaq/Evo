"""数 GitHub 上合并进 Evo 的 PR，前五名写进 panel/static/contributors.json，设置页鸣谢卡片的"贡献者"读这个文件。

    python tools/contributors.py           重新数一遍，名单变了就改文件（要装好 gh，而且 gh auth login 过）
    python tools/contributors.py --check   只数、不改文件；名单变了退出码是 1

规则（2026-12-03 用户定的）："开发者"只留用户自己；"贡献者"按合并了多少个 PR 排前五，提了没合并、被关掉的不算；
Mirror酱 的账号不专门去掉。一样多时先合并的排前面。合进哪个分支都算（main、beta）。
不算的：开发者自己（SKIP，开发者那一栏已经有了），GitHub 的机器人账号（比如 dependabot，账号类型就是机器人）。

什么时候更新：每次发版时 release.py 第 1 步自动跑一次，名单变了就停下，提交了才往下打包。所以安装包里的名单是发版那天的，
玩家那边不联网（鸣谢卡片不联网是 2026-11-07 用户定的）。数不了（没装 gh、没联网）只提醒一句，照样用现在的名单。
文件里只放 GitHub 用户名和合并了几个 PR，主页地址由面板拼（panel_app.load_contributors）。
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # 项目文件夹（本文件在 tools/ 里）
FILE = ROOT / "panel" / "static" / "contributors.json"
REPO = "Evo-Apex/Evo"
TOP = 5
SKIP = {"AugustHuangMX"}  # 开发者（panel_app.DEVELOPERS 里的 GitHub 用户名），不重复列进贡献者；tests/test_contributors.py 查两边对得上
GH_PATHS = [Path(r"C:\Program Files\GitHub CLI\gh.exe")]  # 刚装好、终端还没重开时 PATH 里还没有它（同 publish.py）
NOTE = "tools/contributors.py 生成的，不要手改：发版时 release.py 自动重新数一遍"


class CountError(Exception):
    """没数成（没装 gh、没登录、没联网、一个都没数到）：不改名单。"""


def rank(prs, top=TOP, skip=SKIP):
    """prs：gh pr list --json author,mergedAt 的结果。按合并的 PR 数排，一样多时先合并的在前，返回前 top 个
    [{"login": 用户名, "merged": 合并了几个}]。作者是机器人、开发者自己、账号已注销（author 是空的）的不算。"""
    skip = {name.lower() for name in skip}
    people = {}
    for pr in prs:
        author = pr.get("author") or {}
        login = author.get("login")
        if not login or author.get("is_bot") or login.lower() in skip:
            continue
        person = people.setdefault(login, {"login": login, "merged": 0, "first": pr["mergedAt"]})
        person["merged"] += 1
        person["first"] = min(person["first"], pr["mergedAt"])  # 时间是 2026-11-28T16:29:13Z 这样的，按字符串比就是按时间比
    ordered = sorted(people.values(), key=lambda p: (-p["merged"], p["first"]))
    return [{"login": p["login"], "merged": p["merged"]} for p in ordered[:top]]


def fetch():
    """用 gh 读 GitHub 上所有合并了的 PR。"""
    exe = shutil.which("gh") or next((str(p) for p in GH_PATHS if p.is_file()), None)
    if not exe:
        raise CountError("找不到 gh（GitHub 的命令行工具）")
    try:
        out = subprocess.run([exe, "pr", "list", "--repo", REPO, "--state", "merged", "--limit", "1000",
                              "--json", "number,author,mergedAt"],
                             capture_output=True, text=True, encoding="utf-8", check=True, timeout=60).stdout
        return json.loads(out)
    except subprocess.CalledProcessError as e:
        raise CountError(f"gh 出错：{(e.stderr or '').strip() or e}") from None
    except (subprocess.TimeoutExpired, OSError, ValueError) as e:
        raise CountError(f"没读到 GitHub 上的 PR：{e}") from None


def read(path=None):
    """现在文件里的名单（path 默认是 FILE）；没有文件、读不懂时是空的。"""
    try:
        return json.loads((path or FILE).read_text(encoding="utf-8"))["contributors"]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def write(rows, path=None):
    text = json.dumps({"_说明": NOTE, "contributors": rows}, ensure_ascii=False, indent=2) + "\n"
    (path or FILE).write_text(text, encoding="utf-8", newline="\n")


def update(path=None, check_only=False):
    """重新数一遍（path 默认是 FILE）。返回 (新名单, 变没变)；变了而且不是 check_only 就改文件。"""
    rows = rank(fetch())
    if not rows:  # 至少有几个合并了的 PR，一个都没数到说明是哪里出错了，别把名单清空
        raise CountError("GitHub 上一个合并了的 PR 都没数到")
    changed = rows != read(path)
    if changed and not check_only:
        write(rows, path)
    return rows, changed


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="数 GitHub 上合并进 Evo 的 PR，更新设置页的贡献者名单")
    parser.add_argument("--check", action="store_true", help="只数、不改文件；名单变了退出码是 1")
    args = parser.parse_args()
    try:
        rows, changed = update(check_only=args.check)
    except CountError as e:
        print(f"没数成：{e}")
        return 2
    for n, row in enumerate(rows, 1):
        print(f"  {n}. {row['login']}：合并了 {row['merged']} 个 PR")
    if not changed:
        print("名单没变")
    elif args.check:
        print(f"名单变了（没改文件）：运行 python tools/contributors.py 更新 {FILE.relative_to(ROOT).as_posix()}")
    else:
        print(f"名单变了，已经改好 {FILE.relative_to(ROOT).as_posix()}，记得提交")
    return 1 if changed and args.check else 0


if __name__ == "__main__":
    sys.exit(main())
