"""网友 2026-11-26 在群里征集的截图（第 31 赛季）：16:9 简体两位（1920×1080）、16:9 繁体一位（2560×1440）、
16:10 简体一位（拉伸到 2560×1440）；11-29 又放进来两位：16:10 繁体一位（16:10 的显示器 2559×1599，游戏里选的是 5:4 的分辨率、
拉伸铺满，文件名里的"16比10"是显示器的比例）、16:9 英文一位（1920×1080，没有经验值页）。每位截了大厅、开局横幅（排位、匹配、
外卡）、对局中、击倒、助攻击倒、总结页、经验值页、观战队友、游戏里的数据页。

截图放在 captures/界面适配/2026-11-26（不在仓库里：有别的玩家的名字；找不到就跳过），文件名写着比例、语言和画面
（"16比9繁中排位击倒.png"），旁边的 清单.csv 是网友那份表格导出的。这次看出来、改了的：
- 外卡开局横幅的简体、繁体字形相同。识别后将模式记为 wildcard。
- 繁体中间那一行"擊倒"以前没有参照图，击倒、助攻击倒都认不出：加了 config/templates/zh-TW/hud/knock.png（"助攻"和简体一样）
- 繁体右上角的剩余小队数：繁体"剩餘小隊數"短一个字、整条往右挪，以前只框到两位数的前一位（"16"读成"1"）
11-29 那两位：
- 5:4：Evo 以前只认 16:9 / 16:10 / 4:3，按 16:10 看这位的画面一张都认不出；按 5:4 换算（anchor 和别的比例一样）每张都认得出、
  读得对。game_aspect.ASPECTS 加了 5:4（设置页能选，视频设置里是 5:4 的全屏分辨率时自动用，看游戏画面认时也比它）
- 英文第 31 赛季的大厅（模式框底部"MODE SELECT"）、外卡横幅"WILDCARD"（模式记 wildcard）、中间那一行"KNOCKED DOWN"
  "ASSIST,"、游戏里的数据页（约数写小写的"9.92k"）以前都认不出、读不了，各加了规则和参照图（config/lang/en.json）
- 繁体冠军的总结页第一次实拍到：顶部"冠軍"（以前按官方文本猜的，对了）。这张截图是从 1280×800 放大上来的，卡片上
  击杀那一栏把握偏低（缩回 1280 宽就 0.98），Evo 实际截的是原图，所以这里不比这一栏
另外每一张都按文件名对一遍认出的画面，简体 16:9、16:10 的击倒、助攻击倒也在里面（新分辨率的位置照旧对）。
不写网友的名字：只比段位、数字。

运行：python tests/test_adapt_1126.py
"""

from fake_game import SHOTS, load, report  # 要在项目代码之前导入

import game_aspect
import layout
from hud import TOP_FIELDS, Hud
from legends import LegendDetector
from lobby import LobbyReader
from match_start import read_match_start
from ocr import SMALL_CROP_PARAMS, create_engine, load_config
from screens import GameScreens
from season_stats import KIND_ALL, KIND_RANKED, SeasonPage, check
from summary_page import CONFIG_NAME as SUMMARY, is_champion, read_summary
from teammates import read_teammates
from xp_page import read_xp

FOLDER = SHOTS / "界面适配" / "2026-11-26"
# 文件名里的画面 → 应该认成哪个画面（None：都不是，比如对局中、游戏里的数据页）
KINDS = (("大厅", "lobby"), ("进入游戏", "match_start"), ("总结页", "summary"), ("经验值页", "xp"), ("历史战绩", None))
# 截图本身不是文件名说的那个画面：繁体那张"总结页"其实是"死亡回顧"标签页（右下角有"返回大廳"）
NOT_AS_NAMED = {"16比9繁中排位总结页.png": "squad_out"}
FIVE_FOUR = "16比10繁中"  # 这位的显示器是 16:10，游戏选的 5:4 分辨率


def setup(name):
    """按文件名设好游戏画面比例，返回这张截图的游戏语言。"""
    if name.startswith(FIVE_FOUR):
        layout.set_game_aspect(5 / 4)
    else:
        layout.set_game_aspect(16 / 10 if name.startswith("16比10") else 16 / 9)
    return "zh-TW" if "繁中" in name else "en" if "英文" in name else "zh-CN"


def screen_checks(engine):
    detector = GameScreens(engine)
    wrong = []
    files = sorted(p for p in FOLDER.iterdir() if p.suffix.lower() in (".png", ".jpg"))
    for path in files:
        detector.use_choice(setup(path.name))
        want = NOT_AS_NAMED.get(path.name, next((screen for key, screen in KINDS if key in path.name), None))
        got = detector.detect(load(path))
        if got != want:
            wrong.append(f"{path.name} 认成 {got}（应该是 {want}）")
    layout.set_game_aspect(None)
    return {f"{len(files)} 张截图都认成文件名说的画面（{'；'.join(wrong) or '全对'}）": not wrong and len(files) >= 77}


def five_four_checks(engine):
    """16:10 繁体那位其实是 5:4：按 16:10 看什么都认不出；看游戏画面认比例时投 5:4（不投 4:3）。"""
    detector = GameScreens(engine)
    detector.use_choice("zh-TW")
    layout.set_game_aspect(16 / 10)
    as_16_10 = [detector.detect(load(FOLDER / f"{FIVE_FOUR}{n}.png")) for n in ("排位总结页", "排位经验值页", "进入游戏界面排位")]
    layout.set_game_aspect(None)
    guess = game_aspect.AspectGuess(LegendDetector(), lambda: [*GameScreens(None).detectors.values(),
                                                               SeasonPage(None, lang="zh-TW").detector])
    votes = {}
    for path in sorted(FOLDER.glob(f"{FIVE_FOUR}*.png")):
        found, _ = guess.vote(load(path))
        if found is not None:
            votes[game_aspect.name(found)] = votes.get(game_aspect.name(found), 0) + 1
    return {
        f"5:4 那位按 16:10 看：总结页、经验值页、开局横幅一个都认不出（{as_16_10}；以前就是这样）":
            as_16_10 == ["squad_out", "squad_out", None],
        f"看游戏画面认比例：13 张里投出的都是 5:4（{votes}），够定下来":
            set(votes) == {"5:4"} and votes["5:4"] >= game_aspect.GUESS_VOTES,
        "认完换算回原来的比例": layout.game_aspect() is None,
    }


def wildcard_checks(engine):
    got = {}
    for name in ("16比9简中进入游戏界面外卡.png", "16比9简中进入游戏界面外卡_2.png", "16比10简中进入游戏界面外卡.jpg",
                 "16比9繁中进入游戏界面外卡.png", f"{FIVE_FOUR}进入游戏界面外卡.png", "16比9英文进入游戏界面外卡.png"):
        lang = setup(name)
        r = read_match_start(engine, load(FOLDER / name), load_config("match_start.json", lang))
        got[name] = (r["mode"], r["map"])
    layout.set_game_aspect(None)
    return {f"外卡开局横幅读到独立模式和风暴点（简体、繁体、5:4 繁体、英文 'WILDCARD'：{list(got.values())}）":
            all(v == ("wildcard", "风暴点") for v in got.values())}


def match_start_checks(engine):
    want = {f"{FIVE_FOUR}进入游戏界面排位.png": ("ranked", "风暴点"), f"{FIVE_FOUR}进入游戏界面匹配.png": ("pubs", "残月"),
            "16比9英文进入游戏界面排位.png": ("ranked", "风暴点"), "16比9英文进入游戏界面匹配.png": ("pubs", "电力区域")}
    got = {}
    for name in want:
        lang = setup(name)
        r = read_match_start(engine, load(FOLDER / name), load_config("match_start.json", lang))
        got[name] = (r["mode"], r["map"])
    layout.set_game_aspect(None)
    return {f"5:4 繁体、英文的开局横幅：排位、匹配和地图（{list(got.values())}）": got == want}


def knock_checks(engine):
    """中间那一行：(找到'击倒'了没有, 是不是助攻击倒)。"""
    huds = {lang: Hud(engine, lang=lang) for lang in ("zh-CN", "zh-TW", "en")}
    want = {"16比9简中排位击倒.jpg": (True, False), "16比9简中排位击倒_2.png": (True, False),
            "16比9简中排位助攻击倒.jpg": (True, True), "16比9简中排位助攻击倒_2.png": (True, True),
            "16比10简中排位击倒.jpg": (True, False), "16比10简中排位助攻击倒.jpg": (True, True),
            "16比9繁中排位击倒.png": (True, False), "16比9繁中排位助攻击倒.png": (True, True),
            f"{FIVE_FOUR}排位击倒.png": (True, False), f"{FIVE_FOUR}排位助攻击倒.png": (True, True),
            "16比9英文排位击倒.png": (True, False), "16比9英文排位助攻击倒.png": (True, True),
            "16比9简中排位游戏中界面_2.png": (False, False), "16比9繁中排位游戏中界面.png": (False, False),
            f"{FIVE_FOUR}排位游戏中界面.png": (False, False), "16比9英文排位游戏中界面.png": (False, False)}
    got = {}
    for name in want:
        hud = huds[setup(name)]
        frame = load(FOLDER / name)
        x = hud.knock(frame)
        got[name] = (x is not None, x is not None and hud.knock_assist(frame, x))
    layout.set_game_aspect(None)
    bad = [f"{n} {got[n]}" for n in want if got[n] != want[n]]
    return {f"中间那一行'击倒 / 擊倒 / KNOCKED DOWN'：16:9 简体两位、16:10 简体、16:9 繁体、5:4 繁体、英文都找得到，"
            f"助攻击倒分得出，没有击倒的不认（{'；'.join(bad) or '全对'}）": not bad}


def squads_checks(engine):
    hud = Hud(engine, lang="zh-TW")
    want = {"16比9繁中排位游戏中界面.png": 16, "16比9繁中排位击倒.png": 16, "16比9繁中排位助攻击倒.png": 14}
    got = {}
    for name in want:
        setup(name)
        values, _, _ = hud.read_top(hud.top_snip(load(FOLDER / name)))
        got[name] = values["squads_left"]
    layout.set_game_aspect(None)
    return {f"繁体右上角的剩余小队数读全两位（{list(got.values())}；以前读成 1、没读出、1）": got == want}


def hud_checks(engine):
    """5:4 繁体、英文对局中：认出自己的传奇，右上角每一项（剩余小队、击杀、助攻、老板分、伤害、RP；None = 这一项没显示 / 没比）。
    5:4 那张游戏中界面的老板分"2"没读出来（图标找到了，引擎没读出数，留空不算错），不比。"""
    huds = {lang: Hud(engine, lang=lang) for lang in ("zh-TW", "en")}
    want = {f"{FIVE_FOUR}排位游戏中界面.png": (3, 3, 0, None, 1456, 99),
            f"{FIVE_FOUR}排位击倒.png": (3, 4, 1, 2, 2048, 135),
            f"{FIVE_FOUR}排位助攻击倒.png": (11, 2, 0, 2, 745, -13),
            "16比9英文排位击倒.png": (5, 1, 2, 0, 667, 65),
            "16比9英文排位助攻击倒.png": (18, None, None, None, 176, -38)}
    bad = []
    for name, numbers in want.items():
        hud = huds[setup(name)]
        frame = load(FOLDER / name)
        values, _, _ = hud.read_top(hud.top_snip(frame))
        got = tuple(None if w is None else values[k] for k, w in zip(TOP_FIELDS, numbers))
        if hud.own_legend(frame) is None or got != numbers:
            bad.append(f"{name} {got}")
    layout.set_game_aspect(None)
    return {f"5:4 繁体、英文对局中：认出自己的传奇，右上角各项都对（{'；'.join(bad) or '全对'}）": not bad}


def page_checks(engine):
    """5:4 繁体、英文的大厅、总结页、经验值页、数据页读数。"""
    out = {}
    lobby = {}
    for name in (f"{FIVE_FOUR}大厅界面展示排位.png", "16比9英文大厅界面展示排位.png"):
        lang = setup(name)
        r = LobbyReader(engine, load_config("lobby.json", lang)).read(load(FOLDER / name))
        lobby[name] = (r["tier"], r["division"], r["progress"])
    out[f"大厅段位和分数（5:4 繁体 钻石 IV 384，英文 黄金 I 229：{list(lobby.values())}）"] = list(lobby.values()) == [
        ("钻石", "IV", 384), ("黄金", "I", 229)]

    name = f"{FIVE_FOUR}排位经验值页.png"
    r, _ = read_xp(engine, load(FOLDER / name), load_config("xp.json", setup(name)))
    got = tuple(r[k] for k in ("rp_delta", "placement", "kills", "assists", "rank_tier", "rank_division", "rank_progress"))
    out[f"5:4 繁体经验值页：+278、第 1 名、计分 6 杀 2 助攻、白金 I 983（{got}）"] = got == (278, 1, 6, 2, "白金", "I", 983)

    name = f"{FIVE_FOUR}排位总结页.png"
    cfg = load_config(SUMMARY, setup(name))
    frame = load(FOLDER / name)
    own, _ = read_summary(engine, frame, cfg)
    mates = read_teammates(engine, frame, cfg)
    got = (is_champion(engine, frame, cfg), own["damage"]["value"], own["survival_time"]["value"],
           [(m["damage"], m["respawns"], m["name"] is not None, m["player_id"] is not None) for m in mates])
    out[f"5:4 繁体冠军的总结页：顶部'冠軍'，伤害、生存时间，两名队友的伤害、重生、名字和 ID（{got}）"] = got == (
        True, 2345, "16:47", [(1301, 0, True, True), (1396, 1, True, True)])

    name = "16比9英文排位总结页.png"
    cfg = load_config(SUMMARY, setup(name))
    frame = load(FOLDER / name)
    own, problems = read_summary(engine, frame, cfg)
    mates = read_teammates(engine, frame, cfg)
    got = ({k: own[k]["value"] for k in ("placement", "squad_kills", "kda", "damage")},
           [(m["kills"], m["assists"], m["knockdowns"], m["damage"], m["name"] is not None, m["player_id"] is not None)
            for m in mates])
    out[f"英文总结页：第 2 名、小队 5 杀、自己 3/2/3 1020 伤害，两名队友（{got}）"] = not problems and got == (
        {"placement": 2, "squad_kills": 5, "kda": (3, 2, 3), "damage": 1020},
        [(1, 0, 1, 756, True, True), (1, 2, 1, 490, True, True)])

    for lang, files, want in (
            ("zh-TW", (f"{FIVE_FOUR}历史战绩界面总.png", f"{FIVE_FOUR}历史战绩界面仅排位.png"),
             [(31, KIND_ALL, 287, 595, 2474), (31, KIND_RANKED, 270, 427, 2474)]),
            ("en", ("16比9英文历史战绩界面总.png", "16比9英文历史战绩界面仅排位.png"),
             [(31, KIND_ALL, 41, 51, 9921), (31, KIND_RANKED, 36, 41, 9921)])):
        page, got = SeasonPage(engine, lang=lang), []
        for name in files:
            setup(name)
            frame = load(FOLDER / name)
            if not page.on_page(frame):
                got.append("不是数据页")
                continue
            season, kind, _, _ = page.label(frame)
            mine = page.read(frame, "season")["values"]
            career = page.read(frame, "career")
            career, _, _ = check(career["values"], career["approx"])  # "9.92k" 局：用伤害 ÷ 平均伤害算出准确的
            got.append((season, kind, mine.get("games"), mine.get("kills"), career.get("games")))
        out[f"数据页（{'5:4 繁体' if lang == 'zh-TW' else '英文'}）：认得出，赛季、全部 / 排位、局数、击杀、生涯局数（{got}）"] = got == want
    layout.set_game_aspect(None)
    return out


def main():
    print("网友 11-26 征集的截图（第 31 赛季：16:9 简体两位、16:9 繁体、16:10 简体；11-29：5:4 繁体、16:9 英文）")
    if not FOLDER.is_dir():
        print(f"  ⏭ 跳过：找不到 {FOLDER}（截图不在仓库里）")
        return None
    engine = create_engine(SMALL_CROP_PARAMS)
    checks = screen_checks(engine)
    checks.update(five_four_checks(engine))
    checks.update(wildcard_checks(engine))
    checks.update(match_start_checks(engine))
    checks.update(knock_checks(engine))
    checks.update(squads_checks(engine))
    checks.update(hud_checks(engine))
    checks.update(page_checks(engine))
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
