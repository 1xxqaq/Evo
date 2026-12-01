"""网友 2026-11-26 在群里征集的截图（第 31 赛季）：16:9 简体两位（1920×1080）、16:9 繁体一位（2560×1440）、
16:10 简体一位（拉伸到 2560×1440）；11-29 又放进来两位：16:10 繁体一位（16:10 的显示器 2559×1599，游戏里选的是 5:4 的分辨率、
拉伸铺满，文件名里的"16比10"是显示器的比例）、16:9 英文一位（1920×1080，没有经验值页）。每位截了大厅、开局横幅（排位、匹配、
外卡）、对局中、击倒、助攻击倒、总结页、经验值页、观战队友、游戏里的数据页。
11-30 晚上又放进来：21:9 带鱼屏一位（3439×1439，简体、繁体、英文各一套）和另一位（3440×1440，文件名写着"英文…_2"，
其实游戏是简体）、4:3 带黑边一位（1920×1440 英文：4:3 的分辨率、没加去黑边的启动项，Apex 自己在上下各加 120 像素黑边，
中间是 1920×1200 的 16:10 画面）、4:3 繁体一位（4:3 拉伸到 16:9 的显示器：大厅、数据页 2560×1440，其他 1920×1080），
还有 16:10 简体、16:9 英文各一位的新样本（"_2"）。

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
11-30 那几位：
- 21:9：以前横竖各自拉伸，一张都认不出（玩家日志里 3440×1440、2560×1080 都"什么都不记"）。量出来游戏按高度缩放界面：
  菜单（大厅中间、总结页、经验值页、数据页）摆在中间一块 16:9 里，对局中左下角、右上角、右下角和开局横幅贴着左右边。
  layout.py 的 anchor 加了横着贴哪边（["bottom", "left"] 这样写，只写一个值时横着居中），config 里贴边的区域都写上了
- 4:3 带黑边：game_aspect.find_bars 看上下是不是纯黑（规则在 config/aspect.json），记录程序连着两次看到就只认黑边里面那一块
  （layout.set_bars）；游戏的比例照旧是视频设置里的 4:3，黑边里面按 4:3 × 1440/1200 = 16:10 摆
- 21:9 简体大厅的段位那一行"白金Ⅱ"引擎把握只有 0.849（门槛 0.85）：段位名开头的那一行单独用 0.8（config/lobby.json 的
  tier_min_score；段以徽章为准）
- 英文第 31 赛季的经验值页第一次见到：段内进度挪到进度条左下（"285 RP"），和繁体一样按下一段位那一行分新旧界面
- 21:9 简体那位的"击倒""助攻击倒"两张传反了（看过截图）；英文二号那批游戏是简体
- 21:9 英文总结页两名队友的击杀 / 助攻 / 击倒读得对，但把握 0.82–0.89（卡片后面的皮肤挡着），不到 0.9 就留空，不比这一栏；
  4:3 带黑边那张击倒时自己倒地了，右上角"13 SQUADS LEFT"读成"13:"，留空，不比
12-01 反馈版 #7（英文，数据页一项都录不了）、#34（4:3、5:4 读不出来）：两位都是 2560×1600 的 16:10 笔记本屏幕，游戏选 4:3
（2560×1920、2048×1536）、没加去黑边的启动项，显卡再把带黑边的画面拉伸铺满屏幕。以前只在截图本身比 16:10 窄时才找黑边，
拉伸过的截图（2560×1600）一个都不找，只认得出总结页（#7 一整段什么都没认出，#34 大厅一次没读）。改成按游戏的比例算黑边
该有多高（game_aspect.find_bars），把 4:3 带黑边这位的截图拉伸成 2560×1600、1920×1080 来测
另外每一张都按文件名对一遍认出的画面，简体 16:9、16:10 的击倒、助攻击倒也在里面（新分辨率的位置照旧对）。
不写网友的名字：只比段位、数字。

运行：python tests/test_adapt_1126.py
"""

from fake_game import SHOTS, load, report  # 要在项目代码之前导入

import cv2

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
WIDE = "21比9"  # 21:9 带鱼屏：截图就是游戏画面的大小（3439×1439、3440×1440）
WIDE_SIMPLIFIED = "_2"  # 21:9 二号那批（文件名写着"英文…_2"）其实游戏是简体
LETTERBOX = "4比3有黑边"  # 1920×1440，上下各 120 像素黑边，中间 16:10
STRETCHED = "4比3繁中"  # 4:3 拉伸到 16:9 的显示器
SWAPPED_KNOCKS = {"21比9简中排位击倒.png", "21比9简中排位助攻击倒.png"}  # 这两张传反了：名字叫"击倒"的是助攻击倒
BARS = (0.0, 120 / 1440, 0.0, 120 / 1440)


def lang_of(name):
    if "繁中" in name:
        return "zh-TW"
    if "英文" in name and not (name.startswith(WIDE) and WIDE_SIMPLIFIED in name):
        return "en"
    return "zh-CN"


def aspect_of(name):
    """按文件名定游戏画面比例（视频设置里的分辨率，含黑边）；None = 和截图一样。"""
    if name.startswith(FIVE_FOUR):
        return 5 / 4
    if name.startswith("16比10"):
        return 16 / 10
    if name.startswith(STRETCHED):
        return 4 / 3
    if name.startswith(WIDE) or name.startswith(LETTERBOX):
        return None
    return 16 / 9


def prepare(name, stretch=None):
    """读一张截图，按文件名设好游戏画面比例，像记录程序一样看有没有黑边。返回 (截图, 游戏语言)。
    stretch：(宽, 高)，先把截图拉伸成这么大（显卡把游戏画面拉伸铺满屏幕，12-01 反馈版 #7、#34），游戏的比例照旧是原来的"""
    frame = load(FOLDER / name)
    aspect = aspect_of(name)
    if stretch:
        h, w = frame.shape[:2]
        aspect = aspect or w / h
        frame = cv2.resize(frame, stretch, interpolation=cv2.INTER_LINEAR)
    layout.set_game_aspect(aspect)
    bars = game_aspect.find_bars(frame)
    layout.set_bars(bars if isinstance(bars, tuple) else None)
    return frame, lang_of(name)


def reset():
    layout.set_game_aspect(None)
    layout.set_bars(None)


def screen_checks(engine):
    detector = GameScreens(engine)
    wrong = []
    files = sorted(p for p in FOLDER.iterdir() if p.suffix.lower() in (".png", ".jpg"))
    for path in files:
        frame, lang = prepare(path.name)
        detector.use_choice(lang)
        want = NOT_AS_NAMED.get(path.name, next((screen for key, screen in KINDS if key in path.name), None))
        got = detector.detect(frame)
        if got != want:
            wrong.append(f"{path.name} 认成 {got}（应该是 {want}）")
    reset()
    wide = sum(1 for p in files if p.name.startswith(WIDE))
    boxed = sum(1 for p in files if p.name.startswith(LETTERBOX))
    return {f"{len(files)} 张截图（21:9 {wide} 张、4:3 带黑边 {boxed} 张）都认成文件名说的画面"
            f"（{'；'.join(wrong) or '全对'}）": not wrong and len(files) >= 172 and wide >= 50 and boxed >= 12}


def bars_checks():
    """黑边：4:3 带黑边那 12 张找到上下各 120 像素，别的截图（16:9、16:10、5:4、4:3 拉伸、21:9）都没有。
    不知道游戏的比例（按截图的）、知道（视频设置里的，记录程序平时这样：5:4、4:3 拉伸的也看上下）两种都比。"""
    out = {}
    for label, aspect in (("不知道游戏的比例", lambda name: None), ("按视频设置里的比例", aspect_of)):
        wrong = []
        for path in sorted(p for p in FOLDER.iterdir() if p.suffix.lower() in (".png", ".jpg")):
            found = game_aspect.find_bars(load(path), aspect=aspect(path.name))
            want = BARS if path.name.startswith(LETTERBOX) else None
            if (found is None) != (want is None) or (want and any(abs(a - b) > 1e-6 for a, b in zip(found, want))):
                wrong.append(f"{path.name} {found}")
        out[f"找黑边（{label}）：4:3 带黑边的上下各 120 像素，别的截图都没有（{'；'.join(wrong) or '全对'}）"] = not wrong
    return out


def stretched_checks(engine):
    """4:3 带黑边、再被显卡拉伸铺满 16:10（2560×1600，笔记本）/ 16:9（1920×1080）的屏幕（12-01 反馈版 #7、#34，见本文件开头）：
    按游戏的比例 4:3 找得到黑边，画面都认得出（以前只认得出总结页），2560×1600 上大厅、经验值页、总结页、数据页读得对。"""
    out = {}
    detector = GameScreens(engine)
    detector.use_choice("en")
    page = SeasonPage(engine, lang="en")
    for size in ((2560, 1600), (1920, 1080)):
        wrong = []
        for path in sorted(FOLDER.glob(f"{LETTERBOX}*")):
            frame, _ = prepare(path.name, size)
            bars = layout.bars()
            if "历史战绩" in path.name:
                want, got = "数据页", "数据页" if page.on_page(frame) else None
            else:
                want, got = next((screen for key, screen in KINDS if key in path.name), None), detector.detect(frame)
            if got != want or bars is None or any(abs(a - b) > 1e-6 for a, b in zip(bars, BARS)):
                wrong.append(f"{path.name} 认成 {got}（应该是 {want}），黑边 {bars}")
        old = None
        if size == (2560, 1600):  # 以前（拉伸过的截图上不找黑边）：只认得出总结页
            old = []
            for n in ("大厅界面展示排位.png", "排位经验值页.png", "进入游戏界面排位.png", "排位总结页.png"):
                frame, _ = prepare(f"{LETTERBOX}1920x1440英文{n}", size)
                layout.set_bars(None)
                old.append(detector.detect(frame))
        out[f"拉伸成 {size[0]}×{size[1]}：12 张都找到上下黑边、认成该认的画面（{'；'.join(wrong) or '全对'}）"
            + (f"；不去黑边时大厅、经验值页、开局横幅认不出（{old}）" if old else "")] = (
            not wrong and (old is None or old == [None, None, None, "summary"]))

    big = (2560, 1600)
    frame, _ = prepare(f"{LETTERBOX}1920x1440英文大厅界面展示排位.png", big)
    r = LobbyReader(engine, load_config("lobby.json", "en")).read(frame)
    lobby = (r["tier"], r["division"], r["progress"])
    frame, _ = prepare(f"{LETTERBOX}1920x1440英文排位经验值页.png", big)
    r, _ = read_xp(engine, frame, load_config("xp.json", "en"))
    xp = tuple(r[k] for k in ("rp_delta", "placement", "rank_tier", "rank_division", "rank_progress"))
    frame, _ = prepare(f"{LETTERBOX}1920x1440英文排位总结页.png", big)
    own, _ = read_summary(engine, frame, load_config(SUMMARY, "en"))
    summary = tuple(own[k]["value"] for k in ("placement", "squad_kills", "kda", "damage", "survival_time"))
    seasons = season_pages(engine, "en", (f"{LETTERBOX}1920x1440英文历史战绩界面总.png",
                                          f"{LETTERBOX}1920x1440英文历史战绩界面仅排位.png"), big)
    out[f"拉伸成 2560×1600 读数和原图一样：大厅 {lobby}、经验值页 {xp}、总结页 {summary}、数据页 {seasons}"] = (
        lobby == ("白金", "III", 491) and xp == (-48, 19, "白金", "III", 443)
        and summary == (19, 0, (0, 0, 0), 140, "1:31")
        and seasons == [(31, KIND_ALL, 417, 721, 417), (31, KIND_RANKED, 304, 340, 417)])
    reset()
    return out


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


def wide_checks(engine):
    """21:9 和 4:3 带黑边：以前的换算认不出；看游戏画面认比例投得对；21:9 的几种分辨率都叫 21:9。"""
    detector = GameScreens(engine)
    pages = ("排位总结页.png", "排位经验值页.png", "进入游戏界面排位.png", "大厅界面展示排位.png")
    detector.use_choice("zh-CN")
    layout.set_game_aspect(16 / 9)  # 21:9 的截图按 16:9 换算 = 以前的横竖各自拉伸
    stretched = [detector.detect(load(FOLDER / f"{WIDE}简中{n}")) for n in pages]
    layout.set_game_aspect(None)
    detector.use_choice("en")
    unboxed = [detector.detect(load(FOLDER / f"{LETTERBOX}1920x1440英文{n}")) for n in pages]  # 不去黑边
    out = {
        f"21:9 按以前的换算（横竖各自拉伸）：总结页、经验值页、开局横幅、大厅一个都认不出（{stretched}）":
            not set(stretched) & {"summary", "xp", "match_start", "lobby"},
        f"4:3 带黑边不去黑边：经验值页、开局横幅、大厅认不出（{unboxed}；总结页的卡片居中，按 4:3 居中和黑边里按 16:10 "
        f"居中位置一样，认得出）": not set(unboxed[1:]) & {"xp", "match_start", "lobby"},
        f"3440×1440、3439×1439、2560×1080、3840×1600 都叫 21:9（{[game_aspect.name(w / h) for w, h in ((3440, 1440), (3439, 1439), (2560, 1080), (3840, 1600))]}）":
            all(game_aspect.name(w / h) == "21:9" for w, h in ((3440, 1440), (3439, 1439), (2560, 1080), (3840, 1600))),
    }
    for label, prefix, lang, want in (("21:9 简体", f"{WIDE}简中", "zh-CN", "21:9"), ("21:9 繁体", f"{WIDE}繁中", "zh-TW", "21:9"),
                                      ("21:9 英文和二号", f"{WIDE}英文", "en", "21:9"),
                                      ("4:3 带黑边", LETTERBOX, "en", "4:3"), ("4:3 拉伸繁体", STRETCHED, "zh-TW", "4:3")):
        guess = game_aspect.AspectGuess(LegendDetector(), lambda lang=lang: [*GameScreens(None).detectors.values(),
                                                                             SeasonPage(None, lang=lang).detector])
        votes = {}
        for path in sorted(FOLDER.glob(f"{prefix}*")):
            frame, _ = prepare(path.name)
            layout.set_game_aspect(None)  # 只留黑边：比例看游戏画面认
            found, _ = guess.vote(frame)
            if found is not None:
                votes[game_aspect.name(found)] = votes.get(game_aspect.name(found), 0) + 1
        out[f"看游戏画面认比例：{label}投出的都是 {want}（{votes}），够定下来"] = (
            set(votes) == {want} and votes[want] >= game_aspect.GUESS_VOTES)
    reset()
    return out


def wildcard_checks(engine):
    got = {}
    for name in ("16比9简中进入游戏界面外卡.png", "16比9简中进入游戏界面外卡_2.png", "16比10简中进入游戏界面外卡.jpg",
                 "16比9繁中进入游戏界面外卡.png", f"{FIVE_FOUR}进入游戏界面外卡.png", "16比9英文进入游戏界面外卡.png",
                 f"{WIDE}简中进入游戏界面外卡.png", f"{WIDE}繁中进入游戏界面外卡.png", f"{WIDE}英文进入游戏界面外卡.png",
                 f"{LETTERBOX}1920x1440英文进入游戏界面外卡.png"):
        frame, lang = prepare(name)
        r = read_match_start(engine, frame, load_config("match_start.json", lang))
        got[name] = (r["mode"], r["map"])
    reset()
    return {f"外卡开局横幅读到独立模式和风暴点（简体、繁体、5:4 繁体、英文 'WILDCARD'、21:9 三种语言、4:3 带黑边："
            f"{list(got.values())}）": all(v == ("wildcard", "风暴点") for v in got.values())}


def match_start_checks(engine):
    want = {f"{FIVE_FOUR}进入游戏界面排位.png": ("ranked", "风暴点"), f"{FIVE_FOUR}进入游戏界面匹配.png": ("pubs", "残月"),
            "16比9英文进入游戏界面排位.png": ("ranked", "风暴点"), "16比9英文进入游戏界面匹配.png": ("pubs", "电力区域"),
            f"{WIDE}简中进入游戏界面排位.png": ("ranked", "风暴点"), f"{WIDE}简中进入游戏界面匹配.png": ("pubs", "电力区域"),
            f"{WIDE}繁中进入游戏界面排位.png": ("ranked", "风暴点"), f"{WIDE}繁中进入游戏界面匹配.png": ("pubs", "残月"),
            f"{WIDE}英文进入游戏界面排位.png": ("ranked", "风暴点"), f"{WIDE}英文进入游戏界面匹配.png": ("pubs", "残月"),
            f"{WIDE}英文进入游戏界面排位_2.png": ("ranked", "风暴点"),
            f"{LETTERBOX}1920x1440英文进入游戏界面排位.png": ("ranked", "电力区域"),
            f"{LETTERBOX}1920x1440英文进入游戏界面匹配.png": ("pubs", "电力区域"),
            f"{STRETCHED}进入游戏界面排位.png": ("ranked", "电力区域")}
    got = {}
    for name in want:
        frame, lang = prepare(name)
        r = read_match_start(engine, frame, load_config("match_start.json", lang))
        got[name] = (r["mode"], r["map"])
    reset()
    bad = [f"{n} {got[n]}" for n in want if got[n] != want[n]]
    return {f"开局横幅（贴左边）：5:4 繁体、英文、21:9 三种语言和二号、4:3 带黑边、4:3 拉伸繁体的排位、匹配和地图"
            f"（{'；'.join(bad) or '全对'}）": not bad}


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
    for prefix in (f"{WIDE}简中", f"{WIDE}繁中", f"{WIDE}英文", f"{STRETCHED}"):
        for name, value in (("排位击倒.png", (True, False)), ("排位助攻击倒.png", (True, True)), ("排位游戏中界面.png", (False, False))):
            swapped = prefix + name in SWAPPED_KNOCKS
            want[prefix + name] = (value[0], not value[1]) if swapped and value[0] else value
    want.update({f"{WIDE}英文排位击倒_2.jpg": (True, False), f"{WIDE}英文排位助攻击倒_2.jpg": (True, True),
                 f"{WIDE}英文排位游戏中界面_2.png": (False, False),
                 f"{LETTERBOX}1920x1440英文排位击倒.png": (True, False), f"{LETTERBOX}1920x1440英文排位游戏中界面.png": (False, False)})
    got = {}
    for name in want:
        frame, lang = prepare(name)
        hud = huds[lang]
        x = hud.knock(frame)
        got[name] = (x is not None, x is not None and hud.knock_assist(frame, x))
    reset()
    bad = [f"{n} {got[n]}" for n in want if got[n] != want[n]]
    return {f"中间那一行'击倒 / 擊倒 / KNOCKED DOWN'：16:9 简体两位、16:10 简体、16:9 繁体、5:4 繁体、英文、21:9 三种语言和二号、"
            f"4:3 带黑边、4:3 拉伸繁体都找得到，助攻击倒分得出，没有击倒的不认（{len(want)} 张：{'；'.join(bad) or '全对'}）": not bad}


def squads_checks(engine):
    hud = Hud(engine, lang="zh-TW")
    want = {"16比9繁中排位游戏中界面.png": 16, "16比9繁中排位击倒.png": 16, "16比9繁中排位助攻击倒.png": 14}
    got = {}
    for name in want:
        frame, _ = prepare(name)
        values, _, _ = hud.read_top(hud.top_snip(frame))
        got[name] = values["squads_left"]
    reset()
    return {f"繁体右上角的剩余小队数读全两位（{list(got.values())}；以前读成 1、没读出、1）": got == want}


def hud_checks(engine):
    """对局中：认出自己的传奇（返回传奇的编号），右上角每一项（剩余小队、击杀、助攻、老板分、伤害、RP；None = 这一项没显示 /
    没比）。5:4 那张游戏中界面的老板分"2"没读出来（图标找到了，引擎没读出数，留空不算错），不比。21:9、4:3 的读数和截图
    一张张对过：倒地变红、观战时右上角那一行有的没读出来（留空），不比；21:9 繁体助攻击倒那张右上角被 NVIDIA 的浮窗挡住，不比。"""
    huds = {lang: Hud(engine, lang=lang) for lang in ("zh-CN", "zh-TW", "en")}
    want = {f"{FIVE_FOUR}排位游戏中界面.png": (None, (3, 3, 0, None, 1456, 99)),
            f"{FIVE_FOUR}排位击倒.png": (None, (3, 4, 1, 2, 2048, 135)),
            f"{FIVE_FOUR}排位助攻击倒.png": (None, (11, 2, 0, 2, 745, -13)),
            "16比9英文排位击倒.png": (None, (5, 1, 2, 0, 667, 65)),
            "16比9英文排位助攻击倒.png": (None, (18, None, None, None, 176, -38)),
            f"{WIDE}简中排位击倒.png": ("bangalore", (12, 3, 0, 1, 457, -8)),
            f"{WIDE}简中排位游戏中界面.png": ("bangalore", (19, None, None, None, None, -48)),
            f"{WIDE}繁中排位击倒.png": ("bangalore", (19, None, None, None, 146, -48)),
            f"{WIDE}英文排位击倒.png": ("bangalore", (5, 0, 2, 2, 339, 45)),
            f"{WIDE}英文排位击倒_2.jpg": ("pathfinder", (11, None, None, None, 384, -33)),
            f"{WIDE}英文排位助攻击倒_2.jpg": ("pathfinder", (6, 2, 0, 0, 724, 30)),
            f"{LETTERBOX}1920x1440英文排位游戏中界面.png": ("bangalore", (None, None, None, None, None, -48)),
            f"{STRETCHED}排位击倒.png": ("mad_maggie", (6, 1, 1, 5, 692, 55))}
    bad = []
    for name, (legend, numbers) in want.items():
        frame, lang = prepare(name)
        hud = huds[lang]
        values, _, _ = hud.read_top(hud.top_snip(frame))
        got = tuple(None if w is None else values[k] for k, w in zip(TOP_FIELDS, numbers))
        own = hud.own_legend(frame)
        if own is None or (legend is not None and own != legend) or got != numbers:
            bad.append(f"{name} {own} {got}")
    reset()
    return {f"对局中（左下角、右上角贴边）：5:4 繁体、英文、21:9 三种语言和二号、4:3 带黑边、4:3 拉伸繁体认出自己的传奇，"
            f"右上角各项都对（{'；'.join(bad) or '全对'}）": not bad}


def page_checks(engine):
    """5:4 繁体、英文的大厅、总结页、经验值页、数据页读数。"""
    out = {}
    lobby = {}
    for name in (f"{FIVE_FOUR}大厅界面展示排位.png", "16比9英文大厅界面展示排位.png"):
        frame, lang = prepare(name)
        r = LobbyReader(engine, load_config("lobby.json", lang)).read(frame)
        lobby[name] = (r["tier"], r["division"], r["progress"])
    out[f"大厅段位和分数（5:4 繁体 钻石 IV 384，英文 黄金 I 229：{list(lobby.values())}）"] = list(lobby.values()) == [
        ("钻石", "IV", 384), ("黄金", "I", 229)]

    frame, lang = prepare(f"{FIVE_FOUR}排位经验值页.png")
    r, _ = read_xp(engine, frame, load_config("xp.json", lang))
    got = tuple(r[k] for k in ("rp_delta", "placement", "kills", "assists", "rank_tier", "rank_division", "rank_progress"))
    out[f"5:4 繁体经验值页：+278、第 1 名、计分 6 杀 2 助攻、白金 I 983（{got}）"] = got == (278, 1, 6, 2, "白金", "I", 983)

    frame, lang = prepare(f"{FIVE_FOUR}排位总结页.png")
    cfg = load_config(SUMMARY, lang)
    own, _ = read_summary(engine, frame, cfg)
    mates = read_teammates(engine, frame, cfg)
    got = (is_champion(engine, frame, cfg), own["damage"]["value"], own["survival_time"]["value"],
           [(m["damage"], m["respawns"], m["name"] is not None, m["player_id"] is not None) for m in mates])
    out[f"5:4 繁体冠军的总结页：顶部'冠軍'，伤害、生存时间，两名队友的伤害、重生、名字和 ID（{got}）"] = got == (
        True, 2345, "16:47", [(1301, 0, True, True), (1396, 1, True, True)])

    frame, lang = prepare("16比9英文排位总结页.png")
    cfg = load_config(SUMMARY, lang)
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
        got = season_pages(engine, lang, files)
        out[f"数据页（{'5:4 繁体' if lang == 'zh-TW' else '英文'}）：认得出，赛季、全部 / 排位、局数、击杀、生涯局数"
            f"（{got}）"] = got == want
    reset()
    return out


def season_pages(engine, lang, files, stretch=None):
    """几张数据页：[(赛季, 全部 / 排位, 局数, 击杀, 生涯局数)]，不是数据页的写"不是数据页"。stretch 见 prepare。"""
    page, got = SeasonPage(engine, lang=lang), []
    for name in files:
        frame, _ = prepare(name, stretch)
        if not page.on_page(frame):
            got.append("不是数据页")
            continue
        season, kind, _, _ = page.label(frame)
        mine = page.read(frame, "season")["values"]
        career = page.read(frame, "career")
        career, _, _ = check(career["values"], career["approx"])  # "9.92k" 局：用伤害 ÷ 平均伤害算出准确的
        got.append((season, kind, mine.get("games"), mine.get("kills"), career.get("games")))
    return got


def wide_page_checks(engine):
    """21:9（中间一块 16:9）、4:3 带黑边、4:3 拉伸繁体的大厅、总结页、经验值页、数据页读数（都和截图对过）。"""
    out = {}
    want = {f"{WIDE}简中大厅界面展示排位.png": ("白金", "II", 30), f"{WIDE}繁中大厅界面展示排位.png": ("白金", "II", 281),
            f"{WIDE}英文大厅界面展示排位.png": ("白金", "II", 238), f"{WIDE}英文大厅界面展示排位_2.png": ("黄金", "III", 102),
            f"{LETTERBOX}1920x1440英文大厅界面展示排位.png": ("白金", "III", 491),
            f"{STRETCHED}大厅界面展示排位.jpg": ("白金", "III", 219)}
    got = {}
    for name in want:
        frame, lang = prepare(name)
        r = LobbyReader(engine, load_config("lobby.json", lang)).read(frame)
        got[name] = (r["tier"], r["division"], r["progress"])
    bad = [f"{n} {got[n]}" for n in want if got[n] != want[n]]
    out[f"大厅段位和分数：21:9 三种语言和二号、4:3 带黑边、4:3 拉伸繁体（{'；'.join(bad) or '全对'}）"] = not bad

    keys = ("rp_delta", "placement", "kills", "assists", "rank_tier", "rank_division", "rank_progress")
    want = {f"{WIDE}简中排位经验值页.png": (314, 1, 8, 4, "白金", "II", 281),
            f"{WIDE}繁中排位经验值页.png": (-43, 11, 0, 0, "白金", "II", 238),
            f"{WIDE}英文排位经验值页.png": (95, 4, 2, 2, "白金", "II", 285),
            f"{WIDE}英文排位经验值页_2.png": (79, 5, 2, 2, "黄金", "III", 178),
            f"{LETTERBOX}1920x1440英文排位经验值页.png": (-48, 19, 0, 0, "白金", "III", 443),
            f"{STRETCHED}排位经验值页.png": (141, None, None, None, "白金", "III", 84)}
    got = {}
    for name, numbers in want.items():
        frame, lang = prepare(name)
        r, _ = read_xp(engine, frame, load_config("xp.json", lang))
        got[name] = tuple(None if w is None else r[k] for k, w in zip(keys, numbers))
    bad = [f"{n} {got[n]}" for n in want if got[n] != want[n]]
    out[f"经验值页（本局 RP、名次、击杀、助攻、段位和段内进度；英文第 31 赛季的新界面）：21:9 三种语言和二号、4:3 带黑边、"
        f"4:3 拉伸繁体（{'；'.join(bad) or '全对'}）"] = not bad

    def mates_of(mates):
        return [(m["kills"], m["assists"], m["knockdowns"], m["damage"], m["name"] is not None, m["player_id"] is not None)
                for m in mates]

    want = {f"{WIDE}简中排位总结页.png": (True, (1, 16, (8, 5, 10), 2324, "18:16"),
                                       [(4, 6, 4, 1191, True, True), (4, 4, 5, 1416, True, True)]),
            f"{WIDE}繁中排位总结页.png": (False, (11, 1, (0, 0, 1), 194, "2:08"),
                                       [(0, 0, 0, 60, True, True), (1, 0, 2, 313, True, True)]),
            f"{WIDE}英文排位总结页.png": (False, (4, 8, (2, 3, 2), 902, "17:17"),
                                       [(None, None, None, 1166, True, True), (None, None, None, 1619, True, True)]),
            f"{WIDE}英文排位总结页_2.png": (False, (5, 8, (2, 2, 2), 1150, "13:36"),
                                         [(None, None, None, 1578, True, True), (3, 2, 3, 979, True, True)]),
            f"{LETTERBOX}1920x1440英文排位总结页.png": (False, (19, 0, (0, 0, 0), 140, "1:31"),
                                                     [(0, 0, 0, 0, True, True), (0, 0, 0, 87, True, True)])}
    got = {}
    for name, (_, _, mates) in want.items():
        frame, lang = prepare(name)
        cfg = load_config(SUMMARY, lang)
        own, _ = read_summary(engine, frame, cfg)
        got_mates = mates_of(read_teammates(engine, frame, cfg))
        # 卡片后面的皮肤挡着、把握不到 0.9 的击杀 / 助攻 / 击倒留空（见本文件开头），这几格不比
        got_mates = [m if w[0] is not None else (None, None, None, *m[3:]) for m, w in zip(got_mates, mates)]
        got[name] = (is_champion(engine, frame, cfg), tuple(own[k]["value"] for k in
                                                           ("placement", "squad_kills", "kda", "damage", "survival_time")),
                     got_mates)
    bad = [f"{n} {got[n]}" for n in want if got[n] != want[n]]
    out[f"总结页（冠军横幅、名次、小队总击杀、自己的数据、两名队友）：21:9 三种语言和二号、4:3 带黑边"
        f"（{'；'.join(bad) or '全对'}）"] = not bad

    for label, lang, files, want in (
            ("21:9 简体", "zh-CN", (f"{WIDE}简中历史战绩界面总.png", f"{WIDE}简中历史战绩界面仅排位.png"),
             [(31, KIND_ALL, 70, 121, 11437), (31, KIND_RANKED, 69, 115, 11437)]),
            ("4:3 带黑边英文", "en", (f"{LETTERBOX}1920x1440英文历史战绩界面总.png", f"{LETTERBOX}1920x1440英文历史战绩界面仅排位.png"),
             [(31, KIND_ALL, 417, 721, 417), (31, KIND_RANKED, 304, 340, 417)])):
        got = season_pages(engine, lang, files)
        out[f"数据页（{label}）：认得出，赛季、全部 / 排位、局数、击杀、生涯局数（{got}）"] = got == want
    reset()
    return out


def main():
    print("网友 11-26 征集的截图（第 31 赛季：16:9 简体两位、16:9 繁体、16:10 简体；11-29：5:4 繁体、16:9 英文；"
          "11-30：21:9 两位、4:3 带黑边、4:3 拉伸繁体）")
    if not FOLDER.is_dir():
        print(f"  ⏭ 跳过：找不到 {FOLDER}（截图不在仓库里）")
        return None
    engine = create_engine(SMALL_CROP_PARAMS)
    checks = screen_checks(engine)
    checks.update(bars_checks())
    checks.update(stretched_checks(engine))
    checks.update(five_four_checks(engine))
    checks.update(wide_checks(engine))
    checks.update(wildcard_checks(engine))
    checks.update(match_start_checks(engine))
    checks.update(knock_checks(engine))
    checks.update(squads_checks(engine))
    checks.update(hud_checks(engine))
    checks.update(page_checks(engine))
    checks.update(wide_page_checks(engine))
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
