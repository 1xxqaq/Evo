"""设置页的「收支公示」（2026-12-02 用户决定，学开源项目公开账目）：Evo 一共收了多少钱、花了多少钱，每一笔是什么。

- 数据：开发者在本机维护一张表（finance/收支.csv），用 tools/finance.py 转成 finance.json 上传到 R2，
  公开地址 https://dl.evotracker.cn/finance.json（和公告、赛程放在一起）。随时改、不用发版
- 什么时候联网：只有面板进程、只在打开设置页时读（页面先出来，脚本再取 /settings/finance），FRESH 秒内不重读。
  和"自动检查新版本"共用开关（2026-12-02 定的，和公告一样不另外问）：开着时自动读；关着时不联网，
  卡片上点"读取"才读这一次（点了就是同意）。请求里只带"Evo/<版本号>"，不发送任何战绩、截图或电脑信息
- 存在数据文件夹的 finance.json（读到的原样 + 读的时间），这次连不上时显示它；线上没有这个文件（404，
  开发者撤下了）时删掉存着的，卡片也不显示
- 国内备用线路没有这个文件（派圈助手的云函数没加），连不上 evotracker.cn 时就是没读到（有存着的显示存着的）

finance.json 的格式（tools/finance.py 生成）：
    {"v": 1, "updated": "2026-12-02", "items": [{"kind": "in" | "out", "name": "Mirror酱 分成", "amount": 12.5, "note": "……"}]}
- kind：in 收入 / out 支出；amount：人民币元，不小于 0，最多两位小数；name 最多 NAME_MAX 个字；note 可以没有，最多 NOTE_MAX 个字
- 合计在这里算（不信文件里写的合计）；格式不对的那一行去掉，不影响别的；全部只当纯文字显示

测试时用环境变量 EVO_FINANCE_URL 换成本机的测试地址。规则见 docs/面板.md"收支公示"、docs/底座.md"收支公示"。
用法：python code/finance_data.py   → 读一次并打印结果
"""

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation

import app_settings
import net_route
import storage
from paths import DB_PATH

URL = os.environ.get("EVO_FINANCE_URL", "https://dl.evotracker.cn/finance.json")
CACHE_PATH = DB_PATH.parent / "finance.json"  # {"fetched": 读的时间（秒）, "data": 读到的原样}
TIMEOUT = 10
MAX_SIZE = 256 * 1024
FORMAT = 1
FRESH = 10 * 60  # 秒：这么久以内读过就不重读
MAX_ITEMS = 500
NAME_MAX, NOTE_MAX = 40, 120
AMOUNT_MAX = Decimal("100000000")  # 一笔最多一亿元：再大就是填错了
KINDS = {"in": "收入", "out": "支出"}
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_lock = threading.Lock()


def enabled():
    """和"自动检查新版本"共用开关：开着时打开设置页自动读。"""
    return app_settings.get("update_auto") is True


# ---------- 检查格式、算合计 ----------

def _text(value, limit):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def cents(value):
    """金额（元，数字）→ 分（整数）；不像样（不是数字、负数、超过两位小数、太大）返回 None。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount < 0 or amount > AMOUNT_MAX or amount != amount.quantize(Decimal("0.01")):
        return None
    return int(amount * 100)


def clean(data):
    """finance.json → {"updated": 日期文字或 None, "items": [{kind, name, cents, note}], "income": 分, "expense": 分}；
    整个不像样返回 None。格式不对的行去掉。"""
    if not isinstance(data, dict) or data.get("v") != FORMAT or not isinstance(data.get("items"), list):
        return None
    items = []
    for raw in data["items"][:MAX_ITEMS]:
        if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
            continue
        name, amount = _text(raw.get("name"), NAME_MAX), cents(raw.get("amount"))
        if not name or amount is None:
            continue
        items.append({"kind": raw["kind"], "name": name, "cents": amount, "note": _text(raw.get("note"), NOTE_MAX)})
    updated = data.get("updated")
    return {"updated": updated if isinstance(updated, str) and DATE_RE.fullmatch(updated) else None, "items": items,
            "income": sum(i["cents"] for i in items if i["kind"] == "in"),
            "expense": sum(i["cents"] for i in items if i["kind"] == "out")}


def money(amount_cents):
    """分 → "¥1,234.50"。"""
    return f"¥{amount_cents // 100:,}.{amount_cents % 100:02d}"


def level(data):
    """卡片里"水池"的水位（2026-12-02 用户选的：水位表示结余）：结余占收入的比例，0–1，保留 4 位小数。
    没有收入、支出比收入多：0（池子是空的）。"""
    income, balance = data["income"], data["income"] - data["expense"]
    return round(balance / income, 4) if income > 0 and balance > 0 else 0


# ---------- 下载和存放 ----------

def cached():
    """存着的 {"fetched", "data"}（data 是 clean() 过的）；没有、坏了返回 None。"""
    try:
        saved = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        fetched = float(saved["fetched"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    data = clean(saved.get("data"))
    return {"fetched": fetched, "data": data} if data else None


def forget():
    try:
        CACHE_PATH.unlink()
    except OSError:
        pass


class Missing(Exception):
    """线上没有 finance.json（404）：开发者还没公示，或者撤下了。"""


def _download():
    request = urllib.request.Request(URL, headers={"User-Agent": f"Evo/{storage.APP_VERSION}",
                                                   "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_SIZE + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise Missing() from e
        raise
    if len(raw) > MAX_SIZE:
        raise ValueError("太大")
    return json.loads(raw.decode("utf-8"))


def get(allowed=True, force=False, now=None):
    """打开设置页时调用。allowed：这次能不能联网（开着自动检查，或者玩家点了"读取"）；force：不管 FRESH，重新读。
    返回 {"data": clean() 的（没有是 None）, "fetched": data 是什么时候读的（秒）, "ok": 是不是这次读到的,
    "error": 没读到的原因, "missing": 线上没有这个文件, "off": 开关关着、这次没联网}。"""
    now = time.time() if now is None else now
    result = {"data": None, "fetched": None, "ok": False, "error": None, "missing": False, "off": False}
    with _lock:
        saved = cached()
        if saved:
            result.update(data=saved["data"], fetched=saved["fetched"])
        if not allowed:
            return {**result, "off": True}
        if saved and not force and 0 <= now - saved["fetched"] < FRESH:
            return {**result, "ok": True}
        try:
            raw = _download()
            data = clean(raw)
            if data is None:
                raise ValueError("格式不对")
        except Missing:
            forget()
            return {**result, "data": None, "fetched": None, "missing": True}
        except urllib.error.HTTPError as e:
            return {**result, "error": f"服务器回了 HTTP {e.code}"}
        except (ValueError, UnicodeDecodeError):
            return {**result, "error": "文件的格式不对"}
        except OSError as e:
            return {**result, "error": f"连不上（{net_route.describe(e)}）"}
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp = CACHE_PATH.with_name(CACHE_PATH.name + ".tmp")
        temp.write_text(json.dumps({"fetched": now, "data": raw}, ensure_ascii=False, separators=(",", ":")),
                        encoding="utf-8")
        os.replace(temp, CACHE_PATH)
        return {**result, "data": data, "fetched": now, "ok": True}


def view(result):
    """get() 的结果 → 页面要的（_finance.html）。"""
    data = result["data"]
    out = {"state": "missing" if result["missing"] else "ready" if data else "off" if result["off"] else "error",
           "off": result["off"], "error": result["error"], "ok": result["ok"]}
    if data:
        income, balance = data["income"], data["income"] - data["expense"]
        out.update(level=level(data), deficit=balance < 0,  # 亏了：卡片底部一条红色的波浪线（12-02 用户要的）
                   balance=("" if balance >= 0 else "−") + money(abs(balance)),
                   share=round(balance * 100 / income) if income > 0 and balance >= 0 else None)
        out.update(income=money(data["income"]), expense=money(data["expense"]), updated=data["updated"],
                   fetched=time.strftime("%m-%d %H:%M", time.localtime(result["fetched"])),
                   items=[{**i, "kind_text": KINDS[i["kind"]], "amount": money(i["cents"])} for i in data["items"]])
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    got = get(force=True)
    if got["data"]:
        shown = view(got)
        print(f"收入 {shown['income']}，支出 {shown['expense']}，{len(shown['items'])} 笔，更新于 {shown['updated']}")
    print({k: v for k, v in got.items() if k != "data"})
