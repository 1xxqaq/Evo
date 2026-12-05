"""消息中心（2026-12-05 用户定的，组队大厅二期）：messages.py 的记录、「消息」页（panel_messages.py、messages.html）、侧边栏的铃铛。
不联网、不用截图（Flask 自带的测试客户端）。

- 记录：记、同一件事只记一次、没读几条（还没有文件时不建）、标成读过、按种类筛、30 天以前的不要、清空、认不得的种类不记
- 铃铛：每一页的侧边栏都有（展开时在上面、收起时在下面各一个），没读的条数写在上面（读屏念"消息，N 条没读"），没有时不显示数，
  超过 99 写 99+；在消息页时是选中的
- 消息页：新的在前、种类和条数的标签、没读的标"新"、打开就算读过（按种类看时只算看到的那几条）；Evo 里的地址在窗口里打开，
  网址在浏览器里打开（target=_blank、noopener），别的地址不给链接；没有消息时说清楚以后会有什么
- 清空要口令，先弹确认；/messages/unread 回没读的条数
- 托盘里记的：新版本、开发者公告、关注的主播开播都记一条（evo_app.py），组队的在 tests/test_squad.py
- 匿名统计认得这一页

运行：python tests/test_messages.py
"""

import re
import time
from datetime import datetime
from pathlib import Path

from fake_game import report  # 要在项目代码之前导入（设置临时数据文件夹）

import messages
import panel_app
import panel_messages
import storage
import telemetry

ROOT = Path(__file__).resolve().parent.parent


def check_store(folder):
    out = {}
    path = folder / "messages-test.db"
    out["还没有消息文件：没读的 0 条，也不建文件"] = messages.unread(path) == 0 and not path.exists()
    messages.add("notice", "公告", "服务器维护", link="https://example.com", key="notice:1", path=path)
    out["同一件事（key 一样）只记一次"] = not messages.add("notice", "公告", "又一次", key="notice:1", path=path)
    messages.add("live", "开播了", "某某开播了", link="/esports", path=path)
    messages.add("update", "新版本", "Evo 1.2.3", key="update:1.2.3", path=path, at=time.time() - 31 * 86400)
    rows = messages.recent(path=path)
    out["30 天以前的不要；新的在前；带种类的中文名"] = (
        [r["kind"] for r in rows] == ["live", "notice"] and rows[0]["kind_label"] == "开播" and messages.unread(path) == 2)
    out["按种类筛"] = [r["title"] for r in messages.recent(kind="notice", path=path)] == ["公告"]
    messages.mark_read([rows[0]["id"]], path=path)
    out["标一条读过"] = messages.unread(path) == 1 and messages.recent(path=path)[0]["read"]
    messages.mark_read(path=path)
    out["全部标成读过"] = messages.unread(path) == 0
    try:
        messages.add("bogus", "x", path=path)
        out["认不得的种类：不记"] = False
    except ValueError:
        out["认不得的种类：不记"] = True
    messages.clear(path=path)
    out["清空"] = messages.recent(path=path) == []
    return out


def bells(html):
    return re.findall(r'<a class="side-btn side-bell[^"]*"[^>]*>.*?</a>', html, re.S)


def badge(bell):
    m = re.search(r'<span class="side-badge num" data-bell-n aria-hidden="true"( hidden)?>([^<]*)</span>', bell)
    return None if m is None or m.group(1) else m.group(2)


def check_page():
    out = {}
    client = panel_app.app.test_client()
    token = panel_app.app.config["TOKEN"]
    messages.clear()

    home = client.get("/").get_data(as_text=True)
    found = bells(home)
    out["每一页的侧边栏都有铃铛（展开时在上面、收起时在下面），去消息页"] = (
        len(found) == 2 and all('href="/messages"' in b for b in found) and "side-bell-top" in found[0] and "side-bell-bottom" in found[1])
    out["没有没读的：铃铛上不显示数，读屏只念'消息'"] = all(badge(b) is None and 'aria-label="消息"' in b for b in found)
    empty = client.get("/messages").get_data(as_text=True)
    out["没有消息：只写'还没有消息'（不再解释），没有清空按钮"] = (
        "还没有消息" in empty and "组队页" not in empty and "保留" not in empty and 'id="msg-clear-open"' not in empty)

    now = time.time()
    messages.add("squad", "有人申请上车", "现在就打的排位车（港服）有人申请上车", link="/squad", key="squad:d:1", at=now - 60)
    messages.add("notice", "重要公告", "周六维护", link="https://evotracker.cn/notice", key="notice:9", at=now - 120)
    messages.add("live", "开播了", "某某开播了", link="javascript:alert(1)", at=now - 180)
    messages.add("update", "Evo 新版本 9.9.9", "打开 Evo 查看更新内容", link="/settings", key="update:9.9.9", at=now - 240)
    found = bells(client.get("/stats").get_data(as_text=True))
    out["有 4 条没读：铃铛上写 4，读屏念'消息，4 条没读'"] = all(badge(b) == "4" and 'aria-label="消息，4 条没读"' in b for b in found)
    out["/messages/unread 回没读的条数（铃铛每 30 秒问一次）"] = client.get("/messages/unread").get_json() == {"unread": 4}

    squad_only = client.get("/messages?kind=squad").get_data(as_text=True)
    items = re.findall(r'<li class="card msg-item[^"]*">.*?</li>', squad_only, re.S)
    out["按种类看：只列组队的，标签上写着每种几条，这一种是选中的"] = (
        len(items) == 1 and "有人申请上车" in items[0] and 'class="on" aria-current="page">组队 <span class="num msg-tab-n">1</span>' in squad_only
        and '>全部 <span class="num msg-tab-n">4</span>' in squad_only)
    out["没读的标'新'；打开就算读过（只算看到的这一条）"] = 'is-new' in items[0] and '<span class="msg-new">新</span>' in items[0] and messages.unread() == 3
    found = bells(squad_only)
    out["打开以后铃铛上的数跟着少（3），在消息页时铃铛是选中的"] = all(badge(b) == "3" and 'aria-current="page"' in b for b in found)

    page = client.get("/messages").get_data(as_text=True)
    items = re.findall(r'<li class="card msg-item[^"]*">.*?</li>', page, re.S)
    titles = [re.search(r'<h2 class="msg-title">([^<]*)</h2>', i).group(1) for i in items]
    out["全部：新的在前"] = titles == ["有人申请上车", "重要公告", "开播了", "Evo 新版本 9.9.9"]
    out["刚才看过的那条不再标'新'，别的标着"] = "is-new" not in items[0] and all("is-new" in i for i in items[1:])
    out["Evo 里的地址在窗口里打开（去组队页、去更新）"] = (
        'href="/squad">去组队页</a>' in items[0] and 'target=' not in items[0] and 'href="/settings">去更新</a>' in items[3])
    out["公告的网址在浏览器里打开（target=_blank、noopener）"] = (
        'href="https://evotracker.cn/notice" target="_blank" rel="noopener noreferrer">详情 ↗</a>' in items[1])
    out["别的地址（javascript: 之类）不给链接"] = "javascript:" not in page and "msg-go" not in items[2]
    out["打开全部以后都算读过"] = messages.unread() == 0
    out["时间写今天 / 昨天 / 几月几日"] = (
        panel_messages.when_text(datetime(2026, 12, 5, 21, 3).timestamp(), datetime(2026, 12, 5, 23).timestamp()) == "今天 21:03"
        and panel_messages.when_text(datetime(2026, 12, 4, 9, 0).timestamp(), datetime(2026, 12, 5, 1).timestamp()) == "昨天 09:00"
        and panel_messages.when_text(datetime(2026, 11, 30, 9, 0).timestamp(), datetime(2026, 12, 5, 1).timestamp()) == "11月30日 09:00")

    for i in range(120):
        messages.add("squad", "x", "y", key=f"many:{i}")
    out["超过 99 条没读：写 99+"] = all(badge(b) == "99+" for b in bells(client.get("/").get_data(as_text=True)))
    page = client.get("/messages").get_data(as_text=True)
    out["清空：先弹确认框（不能恢复），要口令"] = (
        'id="msg-clear-open"' in page and '<dialog class="dialog" id="msg-clear"' in page and "条消息都会删掉，不能恢复</p>" in page
        and client.post("/messages/clear").status_code == 403 and len(messages.recent()) > 0)
    res = client.post("/messages/clear", data={"token": token})
    out["带口令清空：全删，回到消息页"] = res.status_code == 302 and res.headers["Location"].endswith("/messages") and messages.recent() == []
    return out


def check_hooks():
    out = {}
    app_code = (ROOT / "code" / "evo_app.py").read_text(encoding="utf-8")
    out["托盘里：新版本、开发者公告、关注的主播开播都记一条（同一个版本、同一条公告只记一次）"] = (
        'messages.add("update"' in app_code and 'key=f"update:{version}"' in app_code
        and 'messages.add("notice"' in app_code and "key=f\"notice:{n['id']}\"" in app_code and 'messages.add("live"' in app_code)
    out["匿名统计认得消息页"] = telemetry.PAGES.get("messages.page") == "messages"
    return out


def main():
    print("消息中心：记录、侧边栏的铃铛、消息页、清空、托盘里记的")
    db = storage.DB_PATH.parent / "messages-page-test.db"
    storage.connect(db).close()
    panel_app.app.config["DB"] = str(db)
    out = {}
    for part in (lambda: check_store(storage.DB_PATH.parent), check_page, check_hooks):
        out.update(part())
    return report(out)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
