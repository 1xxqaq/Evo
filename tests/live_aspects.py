"""captures/live/ 里每个截图文件夹用的游戏画面比例：读这些截图的测试（test_teammates.py、test_aspect_check.py）按它设给 layout。

- 2026-11-30 起记录程序在每个截图文件夹里记下用的比例（screenshots.ASPECT_RECORD，就是 aspect.json；中途换过的每次一条，
  还有黑边）：按它，每张截图用拍下那一刻的
- 以前的文件夹没有这个文件：按下面 OLD 这张表（开发者 evo.log 里每次记录"游戏画面比例"那一行写的；11-11 晚上几次是看游戏
  画面认出的，写认出来的）。表里没有的当作 16:9：10-16、10-17 那几次还没有比例的设置，11-11 晚上有两次认出的是 16:9
  （11-29 以前只有 4 个文件夹在表里，11-30 那局 16:10 没加进来，test_teammates 按 16:9 读，队友的名字、ID 全没读到）
- test_aspect_check.py 每个文件夹都看游戏画面认一遍，和这里的对得上才算过：以后新录的不是 16:9 也不会被悄悄当成 16:9

要在 fake_game 之后 import（它先设好临时数据文件夹）。
"""

import json
import re
from datetime import datetime, timedelta

import layout
from fake_game import SHOTS
from screenshots import ASPECT_RECORD

LIVE = SHOTS / "live"
FOLDER_NAME = re.compile(r"\d{8}_\d{6}")
SHOT_TIME = re.compile(r"(?:^|_)(\d{6})(?=[_.])")  # 截图文件名里的时刻：01_205920.png、lobby_204650_enter.png
OLD = {
    "20261111_225234": 4 / 3,  # 11-11 用户 4:3 拉伸打的那局（整局在 test_aspect.py 里按 4:3 重放）
    "20261111_232423": 4 / 3,
    "20261119_214509": 16 / 10, "20261119_215943": 16 / 10,  # 11-19 以后用户都是 16:10 拉伸（视频设置全屏 2560×1600）
    "20261120_201524": 16 / 10, "20261120_234417": 16 / 10,
    "20261121_001307": 16 / 10, "20261121_003238": 16 / 10,
    "20261129_204118": 16 / 10, "20261129_204938": 16 / 10,  # 11-29 晚上 8 局
    "20261130_204632": 16 / 10,  # 11-30 第一次只抓 Apex 窗口实测的那局（编号 214）
    "20261130_235011": 16 / 10,  # 11-30 夜里一局（编号 215），还没有 aspect.json
}


def folders():
    """captures/live/ 里每次记录的文件夹（按时间）。"""
    return sorted(p for p in LIVE.iterdir() if p.is_dir() and FOLDER_NAME.fullmatch(p.name)) if LIVE.is_dir() else []


def run_folder(path):
    """截图属于哪次记录（以前平铺在文件夹里，现在在它的 summary/、lobby/……里）。"""
    for folder in (path.parent, path.parent.parent):
        if FOLDER_NAME.fullmatch(folder.name):
            return folder
    return None


def changes(folder):
    """记录程序记下的比例：[(时刻, 宽高比或 None, 黑边或 None, 日志那一行), ...]；没有这个文件返回 None。"""
    try:
        data = json.loads((folder / ASPECT_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return [(datetime.strptime(c["at"], "%Y-%m-%d %H:%M:%S"), c["aspect"], c.get("bars"), c.get("log", ""))
            for c in data.get("changes", [])]


def shot_time(path, folder):
    """截图拍下的时刻（文件名里只有时分秒：比开始记录的时刻早就是过了半夜）；看不出来返回 None。"""
    found = SHOT_TIME.search(path.name)
    if not found:
        return None
    start = datetime.strptime(folder.name, "%Y%m%d_%H%M%S")
    when = datetime.combine(start.date(), datetime.strptime(found[1], "%H%M%S").time())
    return when + timedelta(days=1) if when < start - timedelta(minutes=1) else when


def aspect_of(path):
    """这张截图该按哪种比例读：(宽高比或 None（= 和截图一样）, 黑边或 None, 从哪来的)。"""
    folder = run_folder(path)
    if folder is None:
        return None, None, "不在 captures/live/ 的文件夹里，按截图的比例"
    recorded = changes(folder)
    if recorded:
        when = shot_time(path, folder)
        pick = recorded[0]
        for change in recorded:
            if when is not None and change[0] <= when:
                pick = change
        return pick[1], pick[2], f"记下的（{ASPECT_RECORD}）"
    if folder.name in OLD:
        return OLD[folder.name], None, "live_aspects.OLD"
    return None, None, "没记下、不在 OLD 里：按截图的比例"


def use(path):
    """读这张截图之前：按它该用的比例和黑边设给 layout。返回 aspect_of 的结果。"""
    found = aspect_of(path)
    layout.set_game_aspect(found[0])
    layout.set_bars(found[1])
    return found


def done():
    """读完：换算回"和截图一样"、没有黑边。"""
    layout.set_game_aspect(None)
    layout.set_bars(None)
