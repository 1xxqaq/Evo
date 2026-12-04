"""玩家画像（2026-11-30 用户要的，做给赞助商的材料用）：从匿名统计数据库 evo-stats 的 daily 表（每个编号每天一行，
Evo 跟日活一起发来的电脑、设置和使用情况，见 code/telemetry.py、server/stats/worker.js）读各项分布，打印在终端。
只有开了匿名统计的玩家的数据；只在开发电脑上用，要 wrangler（已经 wrangler login）。

- 使用情况：Evo 窗口里各页面在前台的时长占比和打开次数、看直播各平台的时长、跳到浏览器去各平台的次数
- 功能开关：录像开着的比例、录制策略、绑定派圈助手、开机自启
- 电脑：显卡、CPU 排行，内存档位、刷新率，笔记本占比
- 习惯：开局的时段（按小时），游戏语言、时区
- 来源："你是从哪儿知道 Evo 的"各选项的占比
- 赞助位（2026-12-03）：每一条的展示、点击、点击率、关掉（两个位置分开）
每一项写上样本人数（有这一项数据的编号数）。电脑、设置、来源每个编号只算一次（这段时间里最近的那天）；
时长、次数是这段时间里所有人加起来的。

读多少行：每段 SQL 只读日期范围里的 daily 行（有 day 的索引），30 天约 3500 × 30 行，一次运行几十万行，付费版不用在意。

用法：python tools/audience_report.py              最近 30 天
      python tools/audience_report.py --days 7
      python tools/audience_report.py --local      读 wrangler dev 用的本机数据库（测试 worker.js 时用）
"""

import argparse
import sys
from datetime import date, timedelta

from stats_report import pct, query, table  # 和看匿名统计的脚本共用：跑 SQL、打表

PAGES = {"overview": "总览", "matches": "战绩", "recordings": "录像", "recording_play": "录像播放", "stats": "数据（我的）",
         "stats_all": "数据（全体玩家）", "seasons": "赛季", "esports": "电竞", "esports_watch": "电竞·看比赛直播",
         "streamers": "电竞·看主播", "feedback": "反馈", "settings": "设置"}
PLATFORMS = {"douyu": "斗鱼", "huya": "虎牙", "bilibili": "B站", "douyin": "抖音", "twitch": "Twitch"}
SOURCES = {"bilibili": "B站", "douyin": "抖音", "xiaoheihe": "小黑盒", "qq": "QQ群", "friend": "朋友", "other": "其他"}
LANGS = {"zh-CN": "简体中文", "zh-TW": "繁體中文", "en": "English", "auto": "还没认出来"}
STRATEGIES = {"evo": "Evo（内置）", "obs": "玩家自己的 OBS"}
TOP = 25  # 显卡、CPU 只列前这么多


def hours_text(seconds):
    return f"{seconds / 3600:,.1f}"


def counted(rows, key, labels=None, top=None):
    """[(值, 人数, 占比)]：rows 是每个编号一行，key 这一项为空的不算进样本。"""
    values = {}
    for r in rows:
        if r.get(key) is not None:
            values[r[key]] = values.get(r[key], 0) + 1
    total = sum(values.values())
    ordered = sorted(values.items(), key=lambda kv: (-kv[1], str(kv[0])))
    shown = ordered[:top] if top else ordered
    out = [((labels or {}).get(v, v), n, pct(n, total)) for v, n in shown]
    if top and len(ordered) > top:
        rest = sum(n for _, n in ordered[top:])
        out.append((f"其他 {len(ordered) - top} 种", rest, pct(rest, total)))
    return out, total


def yes_share(rows, key):
    """(开着的人数, 样本人数)"""
    known = [r[key] for r in rows if r.get(key) is not None]
    return sum(1 for v in known if v), len(known)


def tz_label(minutes):
    sign = "+" if minutes >= 0 else "-"
    h, m = divmod(abs(minutes), 60)
    return f"UTC{sign}{h}" + (f":{m:02d}" if m else "")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="玩家画像（匿名统计的 daily 表）")
    parser.add_argument("--days", type=int, default=30, help="看最近几天（默认 30）")
    parser.add_argument("--local", action="store_true", help="读本机的测试数据库（wrangler dev）")
    args = parser.parse_args()
    since = (date.today() - timedelta(days=args.days - 1)).isoformat()  # 日期是自己算的，可以直接写进 SQL

    def each(column, alias):  # daily 每一行 JSON 里的每一项
        return f"FROM daily AS d, json_each(d.{column}) AS {alias} WHERE d.day >= '{since}'"

    # 每个编号这段时间里最近一次的电脑和设置（SQLite：和 MAX() 一起查的列取那一行的值）；不查编号本身
    latest = ("SELECT MAX(day) AS day, gpu, cpu, ram_gb, refresh, laptop, lang, tz, recording, rec_strategy, paiquan, "
              f"autostart FROM daily WHERE day >= '{since}' AND profile_at IS NOT NULL GROUP BY id")
    source = (f"SELECT MAX(day) AS day, source FROM daily WHERE day >= '{since}' AND source IS NOT NULL GROUP BY id")

    (people, pages, live, jump, hours, profiles, sources) = query([
        f"SELECT COUNT(DISTINCT id) AS n, COUNT(DISTINCT CASE WHEN pages IS NOT NULL OR live IS NOT NULL THEN id END) AS active, "
        f"COUNT(DISTINCT CASE WHEN hours IS NOT NULL THEN id END) AS played FROM daily WHERE day >= '{since}'",
        "SELECT p.key AS name, SUM(json_extract(p.value, '$[0]')) AS s, SUM(json_extract(p.value, '$[1]')) AS opens, "
        f"COUNT(DISTINCT d.id) AS people {each('pages', 'p')} "
        "GROUP BY p.key ORDER BY s DESC",
        f"SELECT l.key AS name, SUM(l.value) AS s, COUNT(DISTINCT d.id) AS people "
        f"{each('live', 'l')} GROUP BY l.key ORDER BY s DESC",
        f"SELECT j.key AS name, SUM(j.value) AS n, COUNT(DISTINCT d.id) AS people "
        f"{each('jump', 'j')} GROUP BY j.key ORDER BY n DESC",
        f"SELECT CAST(h.key AS INTEGER) AS hour, SUM(h.value) AS n, COUNT(DISTINCT d.id) AS people "
        f"{each('hours', 'h')} GROUP BY hour ORDER BY hour",
        latest,
        source,
    ], args.local)

    p = people[0] if people else {}
    print(f"Evo 玩家画像（{'本机测试数据库' if args.local else 'Cloudflare D1'}，{since} 起 {args.days} 天，日期是玩家电脑上的；"
          f"只有开了匿名统计的玩家）")
    print(f"  发来过电脑和使用情况的：{p.get('n') or 0} 人；其中用过 Evo 窗口或看直播的 {p.get('active') or 0} 人，"
          f"打过对局的 {p.get('played') or 0} 人")

    # ---------- 使用情况 ----------
    total = sum(r["s"] or 0 for r in pages)
    table(f"Evo 窗口各页面的停留时长（窗口在前台才算；一共 {hours_text(total)} 小时）",
          ("页面", "小时", "占比", "打开次数", "人数"),
          [(PAGES.get(r["name"], r["name"]), hours_text(r["s"] or 0), pct(r["s"] or 0, total), r["opens"], r["people"])
           for r in pages])
    total = sum(r["s"] or 0 for r in live)
    table(f"在 Evo 里看直播：各平台播放时长（一共 {hours_text(total)} 小时；同一平台几格一起放只算一份）",
          ("平台", "小时", "占比", "人数", "人均分钟"),
          [(PLATFORMS.get(r["name"], r["name"]), hours_text(r["s"]), pct(r["s"], total), r["people"],
            f"{r['s'] / 60 / r['people']:.0f}" if r["people"] else "-") for r in live])
    table("从 Evo 跳到浏览器看直播（去 X 看、发弹幕、送礼物、打开直播间）", ("平台", "次数", "人数"),
          [(PLATFORMS.get(r["name"], r["name"]), r["n"], r["people"]) for r in jump])

    # ---------- 功能开关（每人最近一天）----------
    rows = profiles
    print(f"\n== 功能开关（每人算这段时间里最近的那天，{len(rows)} 人）")
    for key, label in (("recording", "录像开着"), ("paiquan", "绑定了派圈助手"), ("autostart", "开机自启")):
        on, known = yes_share(rows, key)
        print(f"  {label}：{on} / {known} 人（{pct(on, known)}）")
    strategy, n = counted([r for r in rows if r.get("recording")], "rec_strategy", STRATEGIES)
    table(f"录制策略（录像开着的 {n} 人）", ("策略", "人数", "占比"), strategy)

    # ---------- 电脑 ----------
    for key, title, labels, top in (("gpu", "显卡", None, TOP), ("cpu", "CPU", None, TOP)):
        out, n = counted(rows, key, labels, top)
        table(f"{title}（{n} 人）", (title, "人数", "占比"), out)
    out, n = counted(rows, "ram_gb")
    table(f"内存（{n} 人；按档位，如 16 = 16 GB 到不满 24 GB）", ("内存", "人数", "占比"),
          sorted(((f"{v} GB", c, s) for v, c, s in out), key=lambda x: int(x[0].split()[0])))
    out, n = counted(rows, "refresh")
    table(f"主显示器刷新率（{n} 人）", ("刷新率", "人数", "占比"), [(f"{v} Hz", c, s) for v, c, s in out])
    on, known = yes_share(rows, "laptop")
    print(f"\n== 笔记本还是台式（{known} 人；有电池算笔记本）")
    print(f"  笔记本 {on} 人（{pct(on, known)}），台式 {known - on} 人（{pct(known - on, known)}）")

    # ---------- 习惯 ----------
    games = sum(r["n"] for r in hours)
    by_hour = {r["hour"]: r for r in hours}
    peak = max((r["n"] for r in hours), default=0)
    table(f"开局的时段（玩家电脑上的时间；{games} 局，{p.get('played') or 0} 人）", ("时段", "局数", "占比", "人数", ""),
          [(f"{h:02d}:00–{h:02d}:59", by_hour.get(h, {}).get("n", 0), pct(by_hour.get(h, {}).get("n", 0), games),
            by_hour.get(h, {}).get("people", 0), "█" * round(20 * by_hour.get(h, {}).get("n", 0) / peak) if peak else "")
           for h in range(24)])
    out, n = counted(rows, "lang", LANGS)
    table(f"游戏语言（{n} 人；设置页选的，自动识别时是 Evo 认出来的）", ("语言", "人数", "占比"), out)
    out, n = counted(rows, "tz")
    table(f"时区（{n} 人）", ("时区", "人数", "占比"), [(tz_label(v), c, s) for v, c, s in out])

    # ---------- 来源 ----------
    out, n = counted(sources, "source", SOURCES)
    table(f"从哪儿知道 Evo 的（{n} 人答了；跳过的不算）", ("来源", "人数", "占比"), out)

    # ---------- 赞助位（2026-12-03，code/promo_data.py）：每一条的展示、点击、关掉，给赞助商看的数 ----------
    try:  # promo 列 2026-12-03 才加（本机 wrangler dev 的老数据库可能还没有），单独查、查不到不影响上面的
        (promos,) = query([
            "SELECT a.key AS name, " + ", ".join(f"SUM(json_extract(a.value, '$[{i}]')) AS c{i}" for i in range(5))
            + f", COUNT(DISTINCT d.id) AS people {each('promo', 'a')} GROUP BY a.key ORDER BY a.key"], args.local)
    except SystemExit:
        print("\n== 赞助位\n  读不到（这个数据库的 daily 表没有 promo 这一列：ALTER TABLE daily ADD COLUMN promo TEXT）")
    else:
        table("赞助位：每一条的展示和点击（只算开了匿名统计的玩家；展示 = 打开页面时看得见，侧边栏收起时不算）",
              ("编号", "侧边栏展示", "点击", "点击率", "总览页展示", "点击", "点击率", "关掉", "人数"),
              [(r["name"], r["c0"], r["c1"], pct(r["c1"], r["c0"]), r["c2"], r["c3"], pct(r["c3"], r["c2"]), r["c4"], r["people"])
               for r in promos])


if __name__ == "__main__":
    main()
