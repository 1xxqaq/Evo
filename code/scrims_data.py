"""电竞页「训练赛积分」子页的数据（2026-12-01 用户决定，和 B站数据区博主薄荷佬的 APEX DATA TOOLBOX 合作）：
Eternal 职业训练赛每一局结算后的积分。

- 从统计服务器下载：GET {telemetry.STATS_URL}/v1/scrims（server/stats/scrims.js：服务器每 3 分钟去他网站问一次、转存一份，
  Evo 不直接连他的网站）。请求里只带 Evo 的版本号，不带任何编号和战绩
- 只在打开这一页时下载（面板进程），FRESH 秒内不重下；存在数据文件夹的 scrims.json，这次连不上时先用它，
  但超过 MAX_AGE 的不用（合作结束以后不该一直留着他的数据）
- 服务器回 off（合作暂停、终止、他要求下线）：删掉存着的，页面上不再显示
- 国内备用线路没有这个文件（派圈助手的云函数没加），连不上 evotracker.cn 时就是没读到
- 他文件里的时间是 UTC 的 ISO 文字，这里换成秒；只留认识的几项（服务器整理过一遍，这里再查一遍类型）

测试时把 telemetry.STATS_URL 换成本机的测试地址（或者设环境变量 EVO_STATS_URL）。规则见 docs/面板.md"训练赛积分"。
"""

import gzip
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

import net_route
import storage
import telemetry
from paths import DB_PATH

CACHE_PATH = DB_PATH.parent / "scrims.json"  # {"fetched": 下载的时间（秒）, "answer": 服务器的回答}
TIMEOUT = 10
MAX_SIZE = 4 * 1024 * 1024  # 现在约 60 KB
FORMAT = 1  # 服务器回答的格式版本
FRESH = 60  # 秒：这么久以内下载过就不重下
MAX_AGE = 7 * 86400  # 秒：连不上时，存着的最多用这么旧的
_lock = threading.Lock()


def _seconds(text):
    """"2026-11-30T16:42:44+00:00" → 秒；不像样返回 None。"""
    if not isinstance(text, str):
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo else None


def _text(value, limit=120):
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else None


def _whole(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _team(raw, keys):
    if not isinstance(raw, dict) or not _text(raw.get("team_name")):
        return None
    return {"id": _text(raw.get("team_id"), 40), "name": _text(raw.get("team_name"), 80), **{k: _whole(raw.get(k)) for k in keys}}


def clean(feed):
    """服务器回答里的 feed → {"generated": 他生成文件的时间（秒）, "events": [赛事]}（赛事按最后一局的时间从新到旧）；
    不像样返回 None。赛事：{"id", "name", "last": 最后一局开始的时间（秒）, "games_count",
    "standings": [{"id", "name", "rank", "total_points", "total_kills", "games"}],
    "games": [{"number", "start", "map", "results": [{"id", "name", "placement", "points", "kills"}]}]（按第几局排）}。"""
    if not isinstance(feed, dict) or not isinstance(feed.get("events"), list):
        return None
    events = []
    for raw in feed["events"]:
        if not isinstance(raw, dict) or not _text(raw.get("event_id")) or not _text(raw.get("event_name")):
            continue
        standings = [t for t in (_team(s, ("rank", "total_points", "total_kills", "games")) for s in raw.get("standings") or [])
                     if t and t["rank"] is not None]
        games = []
        for g in raw.get("games") or []:
            if not isinstance(g, dict) or _whole(g.get("game_number")) is None:
                continue
            results = [t for t in (_team(r, ("placement", "points", "kills")) for r in g.get("results") or [])
                       if t and t["placement"] is not None]
            games.append({"number": g["game_number"], "start": _seconds(g.get("started_at_utc")),
                          "map": _text(g.get("map"), 40), "results": results})
        if not standings:
            continue
        games.sort(key=lambda g: g["number"])
        last = _seconds(raw.get("last_game_started_at_utc")) or max((g["start"] or 0 for g in games), default=0) or None
        events.append({"id": _text(raw["event_id"], 80), "name": _text(raw["event_name"]), "last": last,
                       "games_count": _whole(raw.get("game_count")) or len(games),
                       "standings": sorted(standings, key=lambda t: t["rank"]), "games": games})
    if not events:
        return None
    events.sort(key=lambda e: e["last"] or 0, reverse=True)
    return {"generated": _seconds(feed.get("generated_at_utc")), "events": events}


def _read(answer):
    """服务器的回答 → {"off": True} / {"feed", "ok_at", "lag": 服务器多久没从他那里问成功了（秒）}；不像样返回 None。"""
    if not isinstance(answer, dict) or answer.get("v") != FORMAT:
        return None
    if answer.get("off") is True:
        return {"off": True}
    feed = clean(answer.get("feed"))
    if not feed:
        return None
    ok_at, now = answer.get("ok_at"), answer.get("now")
    lag = now - ok_at if isinstance(ok_at, (int, float)) and isinstance(now, (int, float)) else None
    return {"off": False, "feed": feed, "lag": lag}


def cached(now=None):
    """存着的 {"fetched", "answer"}；没有、坏了、超过 MAX_AGE 返回 None。"""
    now = time.time() if now is None else now
    try:
        saved = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        fetched = float(saved["fetched"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not -300 <= now - fetched <= MAX_AGE or not _read(saved.get("answer")):
        return None
    return {"fetched": fetched, "answer": saved["answer"]}


def forget():
    try:
        CACHE_PATH.unlink()
    except OSError:
        pass


def _download():
    url = f"{telemetry.STATS_URL}/v1/scrims"
    request = urllib.request.Request(url, headers={"User-Agent": f"Evo/{storage.APP_VERSION}", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_SIZE + 1)
            gzipped = response.headers.get("Content-Encoding") == "gzip"
    except urllib.error.HTTPError as e:
        if e.code == 503:  # 服务器开着、还没从他那里取到过（刚部署）：照原样抛，get() 写"服务器还没有训练赛积分"
            raise
        problem = net_route.unreachable(url, e)
        if problem is None:  # 服务器回了 4xx
            raise
        raise problem from e
    except OSError as e:
        raise net_route.unreachable(url, e) from e
    if len(raw) > MAX_SIZE:
        raise ValueError("太大")
    return json.loads((gzip.decompress(raw) if gzipped else raw).decode("utf-8"))


def get(force=False, now=None):
    """打开训练赛积分页时调用。返回 {"off": 服务器说不展示了, "feed": clean() 的（没有是 None）, "ok": 是不是这次下载的,
    "error": 没下载到的原因, "fetched": feed 是什么时候下载的（秒）, "lag": 服务器多久没从他那里问成功了（秒，不知道是 None）}。"""
    now = time.time() if now is None else now
    with _lock:
        saved = cached(now)
        if saved and not force and 0 <= now - saved["fetched"] < FRESH:
            return {**_read(saved["answer"]), "ok": True, "error": None, "fetched": saved["fetched"]}
        try:
            answer = _download()
            got = _read(answer)
            if got is None:
                raise ValueError("格式不对")
        except urllib.error.HTTPError as e:
            error = "服务器还没有训练赛积分" if e.code == 503 else f"服务器暂时取不到（{e.code}）"
        except (ValueError, EOFError, gzip.BadGzipFile):
            error = "服务器的回答格式不对"
        except OSError as e:
            error = f"连不上服务器（{net_route.describe(e)}）"
        else:
            if got["off"]:
                forget()
                return {"off": True, "feed": None, "ok": True, "error": None, "fetched": now, "lag": None}
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            temp = CACHE_PATH.with_name(CACHE_PATH.name + ".tmp")
            temp.write_text(json.dumps({"fetched": now, "answer": answer}, ensure_ascii=False, separators=(",", ":")),
                            encoding="utf-8")
            os.replace(temp, CACHE_PATH)
            return {**got, "ok": True, "error": None, "fetched": now}
        if saved:
            return {**_read(saved["answer"]), "ok": False, "error": error, "fetched": saved["fetched"]}
        return {"off": False, "feed": None, "ok": False, "error": error, "fetched": None, "lag": None}
