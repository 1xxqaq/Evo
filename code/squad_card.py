"""组队大厅的卡片数据（docs/组队大厅.md「卡片上展示什么」）：登录了、选了展示数据的玩家上车 / 建车时，Evo 从本机战绩算好交给服务器。

都是**本赛季排位**里 Evo 记下的局（开局就退出的不算，post_match.in_stats），只算玩家选的那个游戏账号：
- 段位：这个账号本赛季最近一次读到的段位（经验值页和大厅读数里更新的那个，同总览页的段位卡片）
- KD：击杀 ÷（局数 − 冠军局数）。游戏里数据页按阵亡次数算（被复活再死算两次），会略有出入，页面上写"Evo 记录的 N 局"
- 场伤：场均伤害
- 常用传奇：用得最多的 3 个（config/legends.json 的编号，服务器只认这些编号）
格式和服务器的 cleanCard 一样：{"rank": {"tier": 0–7, "division": "IV".."I" 或 None} 或 None, "kd", "dmg", "legends", "games"}。

用法：python code/squad_card.py → 打印每个游戏账号的卡片（只读数据库）
"""

import json

import modes
import ranks
import seasons
import storage
from paths import CONFIG_DIR
from post_match import COUNTED_KILLS_NOTES, in_stats

MAX_LEGENDS = 3


def _legend_ids():
    """传奇中文名 → 编号（config/legends.json）。"""
    try:
        legends = json.loads((CONFIG_DIR / "legends.json").read_text(encoding="utf-8"))["legends"]
    except (OSError, ValueError, KeyError):
        return {}
    return {info["zh"]: key for key, info in legends.items() if info.get("zh")}


LEGEND_IDS = _legend_ids()


def _rank(rows, lobby):
    """最近一次读到的段位 → {"tier": 编号, "division"}（同 panel_app.latest_rank：时间一样时以大厅为准）。"""
    row = next((r for r in reversed(rows) if ranks.score(r["rank_tier"], r["rank_division"], r["rank_progress"]) is not None), None)
    last = next((r for r in reversed(lobby) if r["rank_tier"] in ranks.TIERS), None)
    if last is not None and (row is None or (last["read_at"] or "") >= (row["ended_at"] or "")):
        tier, division = last["rank_tier"], last["rank_division"]
    elif row is not None:
        tier, division = row["rank_tier"], row["rank_division"]
    else:
        return None
    if tier not in ranks.TIERS:
        return None
    if not ranks.has_divisions(tier):
        return {"tier": ranks.TIERS.index(tier), "division": None}
    if division not in ranks.DIVISIONS:
        return None
    return {"tier": ranks.TIERS.index(tier), "division": division}


def card_from(rows, lobby):
    """一个账号本赛季的局、大厅读数 → 卡片。rows 里只留排位、in_stats 的局。"""
    games = [r for r in rows if modes.group(r["mode"]) == modes.RANKED and in_stats(r)]
    wins = sum(1 for r in games if r["placement"] == 1)
    kills = [r["kills"] for r in games if r["kills"] is not None
             and not any(n in (r["review_note"] or "") for n in COUNTED_KILLS_NOTES)]
    damages = [r["damage"] for r in games if r["damage"] is not None]
    kd = None
    if kills:
        deaths = max(1, len(games) - wins)
        kd = round(min(99, sum(kills) / deaths), 2)
    counts = {}
    for r in games:
        key = LEGEND_IDS.get(r["legend"])
        if key:
            counts[key] = counts.get(key, 0) + 1
    legends = [k for k, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_LEGENDS]]
    return {
        "rank": _rank(rows, lobby),
        "kd": kd,
        "dmg": min(9999, round(sum(damages) / len(damages))) if damages else None,
        "legends": legends,
        "games": min(99999, len(games)),
    }


def build(conn, names, now=None):
    """names：游戏账号用过的所有写法（storage.accounts 的 raw）。本赛季没配置时没有数据（games 0）。"""
    number = seasons.current(now)
    rows = seasons.pick(storage.all_matches(conn, names), number)
    lobby = seasons.pick(storage.lobby_readings(conn, names), number, key="read_at")
    return card_from(rows, lobby)


def tier_text(rank):
    """卡片上的段位 → "钻石 II" / "大师"（显示用）。"""
    if not rank:
        return None
    tier = ranks.TIERS[rank["tier"]] if 0 <= rank["tier"] < len(ranks.TIERS) else None
    if tier is None:
        return None
    return ranks.rank_name(tier, rank.get("division"))


if __name__ == "__main__":
    conn = storage.connect()
    for a in storage.accounts(conn):
        print(a["name"], build(conn, a["raw"]))
