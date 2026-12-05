"""组队大厅：托盘里查动静、提醒（2026-12-05 用户定的，规则见 docs/组队大厅.md「通知」「底座」）。

- **只在玩家在车上、或者有申请在等时**，每 30 秒问一次服务器（squad.me(since=…)，顺便让服务器知道"车主的 Evo 还开着"）；
  不在车上不联网。玩家在页面上建车、上车、申请以后（squad.wake）马上开始问；上次问的时候已经不在车上了就停
- 新消息：都记进消息中心（messages.py）；**Apex 开着**只响一声（sounds.play_squad，有人申请、开打前 15 分钟、发车 / 申请通过才响），
  游戏画面上不盖任何东西；**没开**用 Windows 系统通知。Evo 关着时来的消息（超过 10 分钟的）只记进消息中心，不再弹
- 发车了、能评分：记进 squad_rate.json（总览页挂一张评分卡片，不联网）
- 登录 / 退出 Evo 账户换了身份：从头取消息（不补以前的）
日志只在出错的原因变了的时候写，免得每 30 秒一行。
"""

import threading
import time

import messages
import sounds
import squad

EVERY = 30  # 秒：在车上时多久问一次
IDLE_CHECK = 5  # 秒：不在车上时多久看一眼"玩家是不是刚在页面上建了车"（只看本机文件的修改时间，不联网）
FIRST_DELAY = 10
STALE_SECONDS = 10 * 60  # 比这更早的消息只记进消息中心，不弹通知、不响
RATE_MS = 3 * 24 * 3600 * 1000


def handle(events, notify, game_running, now=None, who="d"):
    """处理一批新消息：记进消息中心、提醒。返回 [(标题, 正文, 怎么提醒的)]（测试用）。"""
    now = time.time() if now is None else now
    out = []
    playing = None
    for e in events:
        said = squad.event_text(e, now)
        if said is None:
            continue
        title, body = said
        at = (e.get("at") or now * 1000) / 1000
        messages.add("squad", title, body, link="/squad", key=f"squad:{who}:{e.get('id')}", at=at)
        if e.get("kind") == "departed" and e.get("rate") and isinstance(e.get("car"), dict):
            squad.add_rating(e["car"], (e.get("at") or now * 1000) + RATE_MS)
        how = "message"
        if now - at <= STALE_SECONDS:
            if playing is None:
                playing = bool(game_running())
            if playing:
                sound = squad.SOUNDS.get(e.get("kind"))
                if sound and sounds.play_squad(sound):
                    how = "sound"
            else:
                notify(body, "Evo 组队：" + title)
                how = "notify"
        out.append((title, body, how))
    return out


def poll_once(notify, game_running, log=print, now=None):
    """问一次（should_poll 为真时调）。返回出错的原因（给日志用），没出错返回 None。"""
    who = squad.identity()
    state = squad.poll_state()
    since = state["last_event"] if state["who"] == who else None
    try:
        reply = squad.me(since=since)
    except squad.SquadError as e:
        squad.save_poll_state(checked=time.time())  # 连不上：下次照样问（active 不变）
        return f"组队：没问到新消息（{e}）"
    events = reply.get("events") or []
    if since is not None and events:
        handle(events, notify, game_running, now=now, who=who)
        last = max(e.get("id") or 0 for e in events)
    else:
        last = reply.get("last_event") or 0
    squad.save_poll_state(last_event=last, active=bool(reply.get("active")), checked=time.time(), who=who)
    return None


def start(log, notify, stop, game_running):
    """托盘程序调（evo_app.setup）。notify(正文, 标题) 是托盘通知；game_running() 是 Apex 开着没有。"""

    def loop():
        if stop.wait(FIRST_DELAY):
            return
        said, last = None, 0.0
        while not stop.is_set():
            wait = IDLE_CHECK
            if squad.should_poll() and time.monotonic() - last >= EVERY - IDLE_CHECK / 2:
                last = time.monotonic()
                try:
                    problem = poll_once(notify, game_running, log)
                except Exception as e:  # noqa: BLE001  这次没问成：只记一笔，下次再问
                    problem = f"组队：出错了（{type(e).__name__}: {e}）"
                if problem != said:
                    if problem:
                        log(problem)
                    said = problem
            if stop.wait(wait):
                return

    threading.Thread(target=loop, name="squad-watch", daemon=True).start()
