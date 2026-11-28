"""看 Cloudflare D1 每天读写了多少行、哪几句读写得最多（看用量、排查突然变多）：问 Cloudflare 的统计接口
（GraphQL Analytics API），不查数据库本身，一行都不读。只在开发电脑上用，要 wrangler（已经 wrangler login）。

2026-11-28 起是 Workers 付费版：整个账号每月含读 250 亿行、写 5000 万行，计费周期从每月 28 号算起，超了按量收钱
（那以前是免费版，一天读 500 万行、写 10 万行，超了停到 UTC 0 点；见 docs/底座.md"汇总怎么算、读多少行"）。
统计有几分钟延迟：刚跑完的查询要过一会儿才算进去。按查询分的数字是抽样估的（只跑过一两次的会多算），每天的总数是准的。

用法：python tools/d1_usage.py                         最近 14 天每天读写多少（UTC 日期）
      python tools/d1_usage.py --days 30
      python tools/d1_usage.py --hours 2026-11-28       那一天每小时
      python tools/d1_usage.py --queries 2026-11-28     那一天哪几句写得最多（--by reads 按读的行数排）
"""

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

READ_INCLUDED, WRITE_INCLUDED = 25_000_000_000, 50_000_000  # 付费版每月含的量（2026-11-28 起）
PERIOD_DAY = 28  # 计费周期从每月几号开始（11-28 开通的付费版）
API = "https://api.cloudflare.com/client/v4/graphql"
CONFIG = os.path.join(os.environ.get("APPDATA", ""), "xdg.config", ".wrangler", "config", "default.toml")


def login():
    """先跑一次 wrangler whoami：登录过期时它会续上，顺便从输出里拿账号编号（只取 32 位编号，不留邮箱）。"""
    wrangler = shutil.which("wrangler")
    if not wrangler:
        sys.exit("找不到 wrangler：先 npm install -g wrangler，再 wrangler login")
    out = subprocess.run([wrangler, "whoami"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID") or next(iter(re.findall(r"\b[0-9a-f]{32}\b", out)), None)
    if not account:
        sys.exit("wrangler whoami 里没有账号编号：先 wrangler login")
    try:
        token = re.search(r'oauth_token\s*=\s*"([^"]+)"', open(CONFIG, encoding="utf-8").read()).group(1)
    except (OSError, AttributeError):
        sys.exit(f"读不到 wrangler 的登录（{CONFIG}）：先 wrangler login")
    return account, token


def ask(token, query, variables):
    request = urllib.request.Request(API, data=json.dumps({"query": query, "variables": variables}).encode(),
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = json.load(response)
    if body.get("errors"):
        sys.exit("统计接口报错：" + json.dumps(body["errors"], ensure_ascii=False))
    return body["data"]["viewer"]["accounts"][0]


def daily(account, token, start, end):
    return ask(token, """query($a:String!,$f:Date!,$t:Date!){viewer{accounts(filter:{accountTag:$a}){
      d1AnalyticsAdaptiveGroups(limit:1000,filter:{date_geq:$f,date_leq:$t},orderBy:[date_ASC]){
        sum{readQueries writeQueries rowsRead rowsWritten} dimensions{date}}}}}""",
               {"a": account, "f": start.isoformat(), "t": end.isoformat()})["d1AnalyticsAdaptiveGroups"]


def by_day(account, token, days):
    today = dt.datetime.now(dt.timezone.utc).date()
    print(f"{'日期(UTC)':<11}{'读的行数':>12}{'写的行数':>10}{'读查询':>8}{'写查询':>8}")
    for r in daily(account, token, today - dt.timedelta(days=days - 1), today):
        s = r["sum"]
        print(f"{r['dimensions']['date']:<12}{s['rowsRead']:>12,}{s['rowsWritten']:>11,}"
              f"{s['readQueries']:>9}{s['writeQueries']:>9}")
    # 这个计费周期到现在（按 UTC 日期算，和 Cloudflare 账单可能差几个小时）
    start = today.replace(day=PERIOD_DAY) if today.day >= PERIOD_DAY else \
        (today.replace(day=1) - dt.timedelta(days=1)).replace(day=PERIOD_DAY)
    period = daily(account, token, start, today)
    read = sum(r["sum"]["rowsRead"] for r in period)
    written = sum(r["sum"]["rowsWritten"] for r in period)
    now = dt.datetime.now(dt.timezone.utc)
    print(f"\n现在 UTC {now:%H:%M}（今天那一行还在涨）。这个计费周期（{start} 起）：读 {read:,} 行"
          f"（含量的 {read / READ_INCLUDED:.2%}），写 {written:,} 行（含量的 {written / WRITE_INCLUDED:.1%}）")


def by_hour(account, token, day):
    start = dt.date.fromisoformat(day)
    rows = ask(token, """query($a:String!,$f:Time!,$t:Time!){viewer{accounts(filter:{accountTag:$a}){
      d1AnalyticsAdaptiveGroups(limit:1000,filter:{datetimeHour_geq:$f,datetimeHour_lt:$t},orderBy:[datetimeHour_ASC]){
        sum{rowsRead rowsWritten writeQueries} dimensions{datetimeHour}}}}}""",
               {"a": account, "f": f"{start}T00:00:00Z", "t": f"{start + dt.timedelta(days=1)}T00:00:00Z"})
    print(f"{'UTC 小时':<10}{'读的行数':>12}{'写的行数':>10}{'写查询':>8}")
    for r in rows["d1AnalyticsAdaptiveGroups"]:
        s = r["sum"]
        print(f"{r['dimensions']['datetimeHour'][11:16]:<12}{s['rowsRead']:>12,}{s['rowsWritten']:>11,}{s['writeQueries']:>9}")


def by_query(account, token, day, key):
    start = dt.date.fromisoformat(day)
    rows = ask(token, """query($a:String!,$f:Time!,$t:Time!){viewer{accounts(filter:{accountTag:$a}){
      d1QueriesAdaptiveGroups(limit:1000,filter:{datetime_geq:$f,datetime_lt:$t}){
        count sum{rowsRead rowsWritten} dimensions{query}}}}}""",
               {"a": account, "f": f"{start}T00:00:00Z", "t": f"{start + dt.timedelta(days=1)}T00:00:00Z"})
    rows = sorted(rows["d1QueriesAdaptiveGroups"], key=lambda r: -r["sum"][key])
    total_r = sum(r["sum"]["rowsRead"] for r in rows)
    total_w = sum(r["sum"]["rowsWritten"] for r in rows)
    print(f"{day}（UTC）：{len(rows)} 种查询，读 {total_r:,} 行，写 {total_w:,} 行。"
          "不在 server/stats/worker.js、server/team/statsroll.js 里的，多半是用户的 Grok 机器人")
    print("这里的次数和行数是 Cloudflare 抽样估的：常跑的几句准，只跑过一两次的会多算好几倍（2026-11-28 跑一次的查询显示 12 次）；"
          "每天的总数以不带参数时那张表为准\n")
    for r in rows[:15]:
        s = r["sum"]
        text = re.sub(r"\s+", " ", r["dimensions"]["query"])
        print(f"{r['count']:>6} 次  读 {s['rowsRead']:>10,}  写 {s['rowsWritten']:>8,}  {text[:150]}")


def main():
    parser = argparse.ArgumentParser(description="看 Cloudflare D1 每天读写了多少行（不占 D1 的额度）")
    parser.add_argument("--days", type=int, default=14, help="最近几天（默认 14）")
    parser.add_argument("--hours", metavar="日期", help="看这一天（UTC）每小时")
    parser.add_argument("--queries", metavar="日期", help="看这一天（UTC）哪几句读写得最多")
    parser.add_argument("--by", choices=["writes", "reads"], default="writes", help="--queries 按什么排（默认写）")
    args = parser.parse_args()
    account, token = login()
    if args.hours:
        by_hour(account, token, args.hours)
    elif args.queries:
        by_query(account, token, args.queries, "rowsWritten" if args.by == "writes" else "rowsRead")
    else:
        by_day(account, token, args.days)


if __name__ == "__main__":
    main()
