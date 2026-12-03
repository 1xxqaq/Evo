"""工具页「启动项」的玩家方案（抄作业，2026-12-02 用户定的）：联网部分。

- 服务器：https://community.evotracker.cn（server/community，格式、限制见那里的 community.js）。开发者在后台
  team.evotracker.cn 的「方案」页审方案名、藏、删、拉黑
- 看和抄不用登录；分享、赞、踩要登录 Evo 账户（带 account.token() 的钥匙，服务器问账户服务器认人）
- 方案只由清单里的启动项组成（launch_options），「自己加」的不传；方案名先审后发（审过才公开，之前显示自动起的名字）
- 什么时候联网：只在玩家打开启动项页的「抄作业」、在那里点了分享 / 赞 / 踩 / 删的时候（面板进程，panel_tools.py）。
  托盘、记录程序不联网。**不走国内备用线路**（同反馈版）
- 公开的列表在内存里存 CACHE_SECONDS 秒（反复切换不重下）；分享、删以后马上作废
- 「非官方」：网友启动项（2026-12-04 用户定的）：正式清单里没有、没核实过的启动项，网友投稿（启动项 + 效果说明），先审后发，
  大家点赞点踩，踩多了自动藏，开发者在后台手动转正。看不用登录，投稿、赞踩要登录；不署名。
  打开启动项页时读一次列表（tips），之后同上缓存

自己试：python code/community.py → 打印线上最热的方案和网友启动项（EVO_COMMUNITY_URL 可以换成本机的测试服务器）
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import account
import net_route
import storage

URL = os.environ.get("EVO_COMMUNITY_URL", "https://community.evotracker.cn").rstrip("/")
HOST = urllib.parse.urlparse(URL).netloc or URL
TIMEOUT = 15  # 秒：国内有的网络到 Cloudflare 绕得远
CACHE_SECONDS = 30
MAX_REPLY = 2 * 1024 * 1024
NAME_MAX = 12        # 同服务器（community.js 的 NAME_MAX、MAX_PER_ACCOUNT）
PER_ACCOUNT = 5
TIPS_PER_ACCOUNT = 20  # 网友启动项：同服务器的 TIPS_PER_ACCOUNT（用户 12-04 定的）、ARGS_MAX、EFFECT_MAX、EFFECT_MIN
ARGS_MAX = 60
EFFECT_MAX = 40
EFFECT_MIN = 2
SORTS = ("hot", "new")
TIP_ERRORS = {  # 网友启动项那几个接口：和方案不一样的说法
    "args_bad": "启动项只能有英文字母、数字和 + - _ . =，要以 + 或 - 开头",
    "args_long": f"启动项最多 {ARGS_MAX} 个字",
    "effect_short": f"写一句效果说明（至少 {EFFECT_MIN} 个字）",
    "effect_long": f"效果说明最多 {EFFECT_MAX} 个字",
    "official": "这一项正式清单里已经有了，在上面点选就行",
    "duplicate": "已经有人投过这一条了",
    "too_many": f"每人最多投稿 {TIPS_PER_ACCOUNT} 条，先删掉一条旧的",
    "banned": "你暂时不能投稿",
    "own": "不能给自己投的启动项投票",
    "promoted": "这一条已经转正了，不用再投票",
    "not_found": "这一条已经没有了（可能刚被删了或藏起来了）",
    "not_yours": "只能删自己投的",
}
TIP_BLOCKED = {
    "words": "里面有不允许的词，改一改再投",
    "link": "不能带网址",
    "contact": "不要写 QQ 号、手机号这类联系方式，很长的一串数字也会被当成联系方式",
}
ERRORS = {
    "bad_items": "方案里有服务器不认识的启动项（Evo 可能太旧了，更新一下再试）",
    "name_long": f"方案名最多 {NAME_MAX} 个字",
    "too_many": f"每人最多分享 {PER_ACCOUNT} 份，先删掉一份旧的",
    "duplicate": "这份和你分享过的一样",
    "banned": "你暂时不能分享方案",
    "too_fast": "点得太快了，过一分钟再试",
    "own": "不能给自己的方案投票",
    "not_found": "这份方案已经没有了（可能刚被删了或藏起来了）",
    "not_yours": "只能删自己分享的",
    "signed_out": "登录过期了，重新登录 Evo 账户再试",
    "account_unavailable": "账户服务器暂时连不上，过一会儿再试",
    "bad_request": "服务器没看懂（Evo 可能太旧了，更新一下再试）",
}
BLOCKED = {  # 方案名过不了词表（同反馈版的理由）
    "words": "方案名里有不允许的词，改一改再分享",
    "link": "方案名里不能带网址",
    "contact": "方案名里不要写 QQ 号、手机号这类联系方式，很长的一串数字也会被当成联系方式",
}
NAME_BLOCKED = {  # 昵称不能公开（不能署名）的理由
    "email_prefix": "你的昵称和邮箱 @ 前面那段一样（QQ 邮箱就是 QQ 号），不能公开",
    "empty": "你还没有昵称",
    "words": "你的昵称里有不允许公开的词",
    "link": "你的昵称里有网址",
    "contact": "你的昵称像联系方式（很长的一串数字）",
}
_cache = {}  # sort → (时间, 列表)


class CommunityError(Exception):
    """没成功（说的是给玩家看的原因）。offline：连不上服务器；code：服务器回的代号。"""

    def __init__(self, text, code=None, offline=False):
        super().__init__(text)
        self.code = code
        self.offline = offline


def name_blocked_text(reason):
    return NAME_BLOCKED.get(reason, "你的昵称不能公开") + "：去账户页改个昵称，或者选匿名"


def _explain(reply, status, tip=False):
    code = reply.get("error")
    if code == "blocked":
        if tip:
            return TIP_BLOCKED.get(reply.get("reason"), "里面有不允许的内容"), code
        return BLOCKED.get(reply.get("reason"), "方案名里有不允许的内容"), code
    if code == "name_not_allowed":
        return name_blocked_text(reply.get("reason")), code
    if tip and code == "too_many":  # 上限以服务器回的为准（服务器改了上限，老版本 Evo 也说对）
        return f"每人最多投稿 {reply.get('max') or TIPS_PER_ACCOUNT} 条，先删掉一条旧的", code
    return (tip and TIP_ERRORS.get(code)) or ERRORS.get(code) or f"服务器拒绝了（{code or status}）", code


def _call(method, path, body=None, signed=False, tip=False):
    """发一个请求，返回服务器回的 JSON；没成功抛 CommunityError。signed：带上 Evo 账户的登录钥匙；tip：网友启动项的接口（出错的说法不同）。"""
    head = {"Accept": "application/json", "User-Agent": f"Evo/{storage.APP_VERSION}", "X-Evo-Version": storage.APP_VERSION}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        head["Content-Type"] = "application/json"
    if signed:
        key = account.token()
        if key is None:
            raise CommunityError("登录 Evo 账户以后才能" + ("投稿、点赞、点踩" if tip else "分享、点赞、点踩"), code="signed_out")
        head["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(URL + path, data=data, method=method, headers=head)
    try:
        with net_route.urlopen(request, timeout=TIMEOUT) as response:
            reply = json.loads(response.read(MAX_REPLY).decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            reply = json.loads(e.read(MAX_REPLY).decode("utf-8"))
        except (OSError, ValueError):
            reply = {}
        text, code = _explain(reply if isinstance(reply, dict) else {}, e.code, tip)
        raise CommunityError(text, code=code) from e
    except OSError as e:
        raise CommunityError(f"连不上 {HOST}（{net_route.describe(e)}）", offline=True) from e
    except ValueError as e:
        raise CommunityError("服务器的回答格式不对") from e
    if not isinstance(reply, dict) or not reply.get("ok"):
        raise CommunityError("服务器的回答格式不对")
    return reply


def presets(sort="hot", force=False, now=None):
    """公开的方案（最热 / 最新）。CACHE_SECONDS 秒内不重下（force=True 重下）。"""
    sort = sort if sort in SORTS else "hot"
    now = time.time() if now is None else now
    hit = _cache.get(sort)
    if hit and not force and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    items = _call("GET", f"/v1/presets?sort={sort}").get("presets")
    items = items if isinstance(items, list) else []
    _cache[sort] = (now, items)
    return items


def mine():
    """我分享的、我投过的、我的昵称能不能公开，我投稿的网友启动项、给哪几条投过：
    {"account", "presets", "votes", "tips", "tip_votes", "limits"}。要登录。"""
    reply = _call("GET", "/v1/my", signed=True)
    return {k: reply.get(k) for k in ("account", "presets", "votes", "tips", "tip_votes", "limits")}


def share(name, signed, items):
    """分享一份。items：[{"id", "values"}]（只放清单里的项）。返回服务器回的方案。"""
    reply = _call("POST", "/v1/presets", {"name": name, "signed": bool(signed), "items": items}, signed=True)
    _cache.clear()
    return reply.get("preset")


def delete(preset_id):
    _call("DELETE", f"/v1/presets/{int(preset_id)}", signed=True)
    _cache.clear()


def vote(preset_id, value):
    """赞 1、踩 -1、取消 0。返回 {"up", "down", "value"}。"""
    reply = _call("POST", f"/v1/presets/{int(preset_id)}/vote", {"value": int(value)}, signed=True)
    return {k: reply.get(k) for k in ("up", "down", "value")}


# ---------- 非官方：网友启动项 ----------

def tips(force=False, now=None):
    """公开的网友启动项（通过的、转正的）：[{"id", "args", "effect", "up", "down", "created", "review"}]。CACHE_SECONDS 秒内不重下。"""
    now = time.time() if now is None else now
    hit = _cache.get("tips")
    if hit and not force and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    items = _call("GET", "/v1/tips", tip=True).get("tips")
    items = items if isinstance(items, list) else []
    _cache["tips"] = (now, items)
    return items


def submit_tip(args, effect):
    """投稿一条（先审后发）。返回服务器回的那一条（review 是 pending）。"""
    reply = _call("POST", "/v1/tips", {"args": args, "effect": effect}, signed=True, tip=True)
    _cache.pop("tips", None)
    return reply.get("tip")


def delete_tip(tip_id):
    _call("DELETE", f"/v1/tips/{int(tip_id)}", signed=True, tip=True)
    _cache.pop("tips", None)


def vote_tip(tip_id, value):
    """赞 1、踩 -1、取消 0。返回 {"up", "down", "value"}。"""
    reply = _call("POST", f"/v1/tips/{int(tip_id)}/vote", {"value": int(value)}, signed=True, tip=True)
    return {k: reply.get(k) for k in ("up", "down", "value")}


if __name__ == "__main__":
    for p in presets():
        print(f"#{p.get('id')} {p.get('title')}  赞 {p.get('up')} 踩 {p.get('down')}  {p.get('command')}")
    print("网友启动项：")
    for t in tips():
        print(f"#{t.get('id')} {t.get('args')}  {t.get('effect')}  赞 {t.get('up')} 踩 {t.get('down')}  {t.get('review')}")
