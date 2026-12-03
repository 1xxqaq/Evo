"""设置页鸣谢卡片的"贡献者"名单（2026-12-03 用户要的：GitHub 上合并 PR 最多的前五名，tools/contributors.py 数、
panel_app.load_contributors 读）。不联网：GitHub 上的 PR 用假的代替。页面上怎么显示在 test_follow.py 里查。

- 排名：按合并的 PR 数，一样多时先合并的在前，只取前五；机器人账号、开发者自己、已注销的账号（作者是空的）不算
- 开发者自己（contributors.SKIP）和 panel_app.DEVELOPERS 里的 GitHub 用户名对得上
- 更新：名单变了才改文件，没变不动；只看（check_only）不改；一个都没数到时报错、不把名单清空；没装 gh 时报错
- 面板读文件：主页地址自己拼；不像 GitHub 用户名的跳过；没有文件、读不懂时是空的（不显示这一栏）
- 仓库里的名单（panel/static/contributors.json）读得出来，最多五个，没有开发者自己

运行：python tests/test_contributors.py
"""

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

from fake_game import ROOT, report  # 要在项目代码之前导入（设置临时数据文件夹）

sys.path.insert(0, str(ROOT / "tools"))
import contributors  # noqa: E402  tools/contributors.py
import panel_app  # noqa: E402

TEMP = Path(tempfile.mkdtemp(prefix="evo-contributors-"))


def pr(login, merged_at, bot=False):
    return {"number": 1, "author": {"login": login, "is_bot": bot}, "mergedAt": merged_at}


PRS = [  # 和 GitHub 上 2026-12-03 的差不多，再加几种不算的
    pr("KellyCaesar", "2026-11-28T16:29:13Z"), pr("KellyCaesar", "2026-11-25T20:07:44Z"), pr("KellyCaesar", "2026-11-15T10:00:00Z"),
    pr("CuteLittleSky", "2026-11-05T12:00:00Z"), pr("CuteLittleSky", "2026-11-06T12:00:00Z"),
    pr("EvilScho1ar", "2026-11-25T20:09:58Z"), pr("EvilScho1ar", "2026-11-03T08:00:00Z"),  # 和 CuteLittleSky 一样多，但先合并
    pr("MirrorChyanDesu", "2026-11-04T09:00:00Z"), pr("wzxlll33", "2026-11-18T09:00:00Z"),
    pr("Late", "2026-12-01T09:00:00Z"),  # 第六名：挤不进前五
    pr("dependabot", "2026-11-01T00:00:00Z", bot=True), pr("dependabot", "2026-11-02T00:00:00Z", bot=True),
    pr("AugustHuangMX", "2026-11-01T00:00:00Z"), pr("augusthuangmx", "2026-11-02T00:00:00Z"),  # 开发者自己（大小写不同也算）
    {"number": 2, "author": None, "mergedAt": "2026-11-01T00:00:00Z"},  # 账号注销了
]
EXPECTED = [{"login": "KellyCaesar", "merged": 3}, {"login": "EvilScho1ar", "merged": 2}, {"login": "CuteLittleSky", "merged": 2},
            {"login": "MirrorChyanDesu", "merged": 1}, {"login": "wzxlll33", "merged": 1}]


def rank_checks():
    return {
        "排名：按合并的 PR 数，一样多时先合并的在前，只取前五": contributors.rank(PRS) == EXPECTED,
        "机器人账号、开发者自己、已注销的账号不算": not {"dependabot", "AugustHuangMX", "augusthuangmx"}
            & {r["login"] for r in contributors.rank(PRS, top=99)},
        "Mirror酱 的账号照样算（用户说不用专门去掉）": "MirrorChyanDesu" in {r["login"] for r in contributors.rank(PRS)},
        "一个都没有时是空的": contributors.rank([]) == [],
        "开发者自己（SKIP）和 panel_app.DEVELOPERS 里的 GitHub 用户名对得上":
            {d["url"].rstrip("/").rsplit("/", 1)[-1] for d in panel_app.DEVELOPERS} == contributors.SKIP,
    }


def update_checks():
    path = TEMP / "contributors.json"
    out = {}
    with mock.patch.object(contributors, "fetch", return_value=PRS):
        rows, changed = contributors.update(path)
        saved = json.loads(path.read_text(encoding="utf-8"))
        out["第一次：名单变了，写进文件（带一句不要手改）"] = (changed and rows == EXPECTED and saved["contributors"] == EXPECTED
                                               and "不要手改" in saved["_说明"])
        before = path.stat().st_mtime_ns
        _, changed = contributors.update(path)
        out["再数一遍：没变，不动文件"] = not changed and path.stat().st_mtime_ns == before
    more = PRS + [pr("Late", "2026-12-02T09:00:00Z"), pr("Late", "2026-12-03T09:00:00Z")]
    with mock.patch.object(contributors, "fetch", return_value=more):
        rows, changed = contributors.update(path, check_only=True)
        out["只看（--check）：说变了，但不改文件"] = (changed and rows[1] == {"login": "Late", "merged": 3}
                                         and contributors.read(path) == EXPECTED)
    with mock.patch.object(contributors, "fetch", return_value=[pr("dependabot", "2026-11-01T00:00:00Z", bot=True)]):
        try:
            contributors.update(path)
            out["一个都没数到：报错、不清空名单"] = False
        except contributors.CountError:
            out["一个都没数到：报错、不清空名单"] = contributors.read(path) == EXPECTED
    with mock.patch.object(contributors.shutil, "which", return_value=None), \
            mock.patch.object(contributors, "GH_PATHS", [TEMP / "没有这个" / "gh.exe"]):
        try:
            contributors.fetch()
            out["没装 gh：报错（发版时只提醒，用现在的名单）"] = False
        except contributors.CountError as e:
            out["没装 gh：报错（发版时只提醒，用现在的名单）"] = "gh" in str(e)
    return out


def panel_checks():
    good = TEMP / "panel_good.json"
    good.write_text(json.dumps({"contributors": [
        {"login": "KellyCaesar", "merged": 3},
        {"login": "<script>", "merged": 9}, {"login": "a/../b", "merged": 9}, {"login": "x" * 40, "merged": 9},  # 不像 GitHub 用户名
        {"login": "wzxlll33", "merged": "1", "url": "https://example.com/"},  # 文件里的地址不用
    ]}), encoding="utf-8")
    bad = TEMP / "panel_bad.json"
    bad.write_text("{不是 JSON", encoding="utf-8")
    shipped = panel_app.load_contributors()
    return {
        "面板读名单：主页地址自己拼，不像 GitHub 用户名的跳过": panel_app.load_contributors(good) == (
            {"login": "KellyCaesar", "merged": 3, "url": "https://github.com/KellyCaesar"},
            {"login": "wzxlll33", "merged": 1, "url": "https://github.com/wzxlll33"}),
        "没有文件、读不懂时是空的（不显示这一栏）": panel_app.load_contributors(TEMP / "没有.json") == ()
            and panel_app.load_contributors(bad) == (),
        "仓库里的名单读得出来，最多五个，没有开发者自己": 0 < len(shipped) <= contributors.TOP
            and not contributors.SKIP & {c["login"] for c in shipped} and panel_app.CONTRIBUTORS == shipped,
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    checks = {}
    checks.update(rank_checks())
    checks.update(update_checks())
    checks.update(panel_checks())
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
