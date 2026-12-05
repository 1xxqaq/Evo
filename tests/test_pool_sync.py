"""素材池的同步脚本（tools/pool_sync.py，给训练识别的人批量下载）。不联网：后台的三个下载接口由本机的小服务器冒充
（照 server/team/poolkeys.js 回答，一页只列 2 份好测翻页），绝不连真正的 team.evotracker.cn。不用截图。

- 钥匙：环境变量、文件（记事本存的带 BOM 也行）、格式不对、找不到都说清楚
- 第一次同步：默认只下截图，同一个文件只存一份，labels.jsonl 每行一份（带 file），录像片段只记详情
- 再同步一次：什么都不重下
- 服务器上没有了的（玩家注销、删了、藏了）：记录和文件都删；几份一样的文件删掉一份，文件还留着
- 下载的内容对不上 SHA-256：这次跳过、不留半截文件，下次好了再下；列完以后才删的（404）：记录删掉
- --kind all 下录像片段，换回 image 又删掉；--screen 这类筛选只留对得上的；--limit 只下几份、下次接着下
- 钥匙不对（401）停下；服务器忙（429）等一会儿重试；连不上说清楚；中途停了下好的都记着
- 命令行：成功回 0 打印总结，钥匙不对回 1

运行：python tests/test_pool_sync.py
"""

import hashlib
import http.server
import io
import json
import os
import sys
import tempfile
import threading
import urllib.parse
from contextlib import redirect_stdout
from pathlib import Path

from fake_game import report  # 统一的 ✅ / ❌ 输出（也把输出改成 UTF-8）

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import pool_sync  # noqa: E402

os.environ["no_proxy"] = "127.0.0.1,localhost"
KEY = "k" * 32


class FakeTeam:
    """后台的下载接口：items 是 {编号: {"kind", "content_type", "data", 其余详情}}，服务器按编号从小到大列。"""

    def __init__(self):
        self.items = {}
        self.key = KEY
        self.requests = []
        self.corrupt = set()  # 这些编号下载时给错的内容
        self.vanish = set()   # 这些编号列得出来，下载时 404（列完以后才被删）
        self.busy = 0         # 接下来几个请求回 429
        self.kill_file = None  # 下载这个编号时回 401（中途钥匙被撤销）

    def add(self, item_id, data, kind="image", content_type="image/jpeg", **extra):
        self.items[item_id] = {"kind": kind, "content_type": content_type, "data": data, **extra}

    def row(self, item_id):
        it = self.items[item_id]
        return {"id": item_id, "kind": it["kind"], "content_type": it["content_type"], "bytes": len(it["data"]),
                "sha256": hashlib.sha256(it["data"]).hexdigest(), "screen": it.get("screen", "summary"), "lang": "zh-CN",
                "match_key": it.get("match_key", "0123456789abcdef"), "meta": it.get("meta", {"answers": {"place": 3}})}

    def handle(self, h):
        url = urllib.parse.urlsplit(h.path)
        q = urllib.parse.parse_qs(url.query)
        self.requests.append(url.path)

        def send(status, body, ctype="application/json", headers=None):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            h.send_response(status)
            h.send_header("Content-Type", ctype)
            h.send_header("Content-Length", str(len(data)))
            for k, v in (headers or {}).items():
                h.send_header(k, v)
            h.end_headers()
            h.wfile.write(data)

        if h.headers.get("Authorization") != f"Bearer {self.key}":
            return send(401, {"ok": False, "error": "bad_key"})
        if self.busy:
            self.busy -= 1
            return send(429, {"ok": False}, headers={"Retry-After": "7"})
        if url.path == "/api/pool/ids":
            after = q.get("after", [""])[0]
            rest = sorted(i for i in self.items if i > after)
            page = rest[:2]
            return send(200, {"ok": True, "items": [[i, self.row(i)["sha256"]] for i in page], "next": page[-1] if len(rest) > 2 else None})
        if url.path == "/api/pool/rows":
            ids = [i for i in q.get("ids", [""])[0].split(",") if i in self.items]
            return send(200, {"ok": True, "items": [self.row(i) for i in ids]})
        if url.path.startswith("/api/pool/file/"):
            item_id = url.path.rsplit("/", 1)[1]
            if item_id == self.kill_file:
                return send(401, {"ok": False, "error": "bad_key"})
            if item_id not in self.items or item_id in self.vanish:
                return send(404, {"ok": False, "error": "not_found"})
            data = self.items[item_id]["data"]
            return send(200, b"X" + data[1:] if item_id in self.corrupt else data, self.items[item_id]["content_type"])
        return send(404, {"ok": False})


def start(team):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            team.handle(self)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def labels(dest):
    path = Path(dest) / "labels.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def files(dest):
    root = Path(dest) / "files"
    return sorted(p.relative_to(dest).as_posix() for p in root.rglob("*") if p.is_file()) if root.exists() else []


def count(dest, where="1"):
    db = pool_sync.open_index(Path(dest))
    try:
        return db.execute(f"SELECT COUNT(*) FROM items WHERE {where}").fetchone()[0]
    finally:
        db.close()


def quiet_sync(dest, client, **kw):
    lines = []
    return pool_sync.sync(dest, client, log=lines.append, **kw), lines


def check_key(tmp):
    out = {}
    old = os.environ.pop("EVO_POOL_KEY", None)
    try:
        f = Path(tmp) / "key.txt"
        f.write_text("﻿" + KEY + "\r\n", encoding="utf-8")
        out["钥匙文件：记事本存的（开头带 BOM、结尾换行）也认"] = pool_sync.read_key(f) == KEY
        os.environ["EVO_POOL_KEY"] = "e" * 32
        out["环境变量优先"] = pool_sync.read_key(f) == "e" * 32
        del os.environ["EVO_POOL_KEY"]
        msgs = []
        for path, text in ((Path(tmp) / "没有.txt", None), (f, "abc")):
            if text is not None:
                path.write_text(text, encoding="utf-8")
            try:
                pool_sync.read_key(path)
                msgs.append("")
            except pool_sync.SyncError as e:
                msgs.append(str(e))
        out["找不到钥匙文件：说放在哪"] = "找不到下载钥匙" in msgs[0] and "EVO_POOL_KEY" in msgs[0]
        out["钥匙格式不对：说清楚"] = "格式不对" in msgs[1]
    finally:
        if old is not None:
            os.environ["EVO_POOL_KEY"] = old
    return out


def check_sync(tmp):
    out = {}
    team = FakeTeam()
    server, base = start(team)
    sleeps = []
    client = pool_sync.Client(base, KEY, sleep=sleeps.append)
    dest = Path(tmp) / "pool"
    try:
        team.add("00000000000000001", b"jpeg-one", screen="summary")
        team.add("00000000000000002", b"png-two", content_type="image/png", screen="xp")
        team.add("00000000000000003", b"jpeg-one")  # 别人传了同一张图
        team.add("00000000000000004", b"mp4-clip", kind="clip", content_type="video/mp4")
        team.add("00000000000000005", b"webp-five", content_type="image/webp")

        # ---------- 第一次 ----------
        stats, _ = quiet_sync(dest, client)
        lab = labels(dest)
        sha1 = hashlib.sha256(b"jpeg-one").hexdigest()
        out["第一次：服务器上 5 份（翻了 3 页），截图 4 份记进 labels.jsonl"] = (
            stats["server"] == 5 and team.requests.count("/api/pool/ids") == 3 and len(lab) == 4 and stats["kept"] == 4)
        out["一样的文件只下一次、只存一份"] = (stats["downloaded"] == 3 and len(files(dest)) == 3
                                    and lab[0]["file"] == lab[2]["file"] == f"files/{sha1[:2]}/{sha1}.jpg")
        out["文件内容对，扩展名按类型"] = ((dest / lab[1]["file"]).read_bytes() == b"png-two" and lab[1]["file"].endswith(".png")
                                 and lab[3]["file"].endswith(".webp"))
        out["labels.jsonl 带着详情和答案，没有账户"] = (lab[0]["screen"] == "summary" and lab[0]["meta"]["answers"]["place"] == 3
                                         and lab[1]["screen"] == "xp" and "account_id" not in json.dumps(lab))
        out["默认不下录像片段，只记详情"] = (not any(f.endswith(".mp4") for f in files(dest))
                                  and count(dest) == 5)

        # ---------- 再同步一次 ----------
        team.requests.clear()
        stats, _ = quiet_sync(dest, client)
        out["再同步一次：不要详情、不重下"] = (stats["downloaded"] == 0 and stats["removed"] == 0
                                    and not any(p.startswith("/api/pool/file/") or p == "/api/pool/rows" for p in team.requests))

        # ---------- 服务器上改了详情（补了答案）：--refresh ----------
        team.items["00000000000000005"].update(match_key="fedcba9876543210",
                                               meta={"answers": {"place": 7}, "backfill": {"from": "00000000000000001"}})
        quiet_sync(dest, client)
        stale = next(x for x in labels(dest) if x["id"] == "00000000000000005")["meta"]
        team.requests.clear()
        before = files(dest)
        stats, _ = quiet_sync(dest, client, refresh=True)
        fresh = next(x for x in labels(dest) if x["id"] == "00000000000000005")
        out["服务器上改了详情：平常同步拿不到，--refresh 重新要一遍拿到了"] = (
            stale == {"answers": {"place": 3}} and fresh["meta"]["answers"]["place"] == 7
            and fresh["match_key"] == "fedcba9876543210" and "/api/pool/rows" in team.requests)
        out["--refresh：下载过的文件照旧记着、不重下"] = (
            stats["downloaded"] == 0 and files(dest) == before and len(labels(dest)) == 4
            and not any(p.startswith("/api/pool/file/") for p in team.requests))

        # ---------- 服务器上没有了的、新来的 ----------
        del team.items["00000000000000002"]  # 玩家注销
        del team.items["00000000000000001"]  # 一样的两份删了一份
        team.add("00000000000000006", b"jpeg-six")
        stats, _ = quiet_sync(dest, client)
        lab = labels(dest)
        out["服务器上没有了的：记录、文件都删，新来的下下来"] = (
            stats["removed"] == 2 and stats["downloaded"] == 1 and [x["id"] for x in lab] == ["00000000000000003", "00000000000000005", "00000000000000006"]
            and not any(f.endswith(".png") for f in files(dest)))
        out["一样的两份删了一份：文件还在（另一份用着）"] = (dest / lab[0]["file"]).read_bytes() == b"jpeg-one"

        # ---------- 内容对不上、下载时已经没了 ----------
        team.add("00000000000000007", b"jpeg-seven")
        team.add("00000000000000008", b"jpeg-eight")
        team.corrupt.add("00000000000000007")
        team.vanish.add("00000000000000008")
        stats, _ = quiet_sync(dest, client)
        out["内容对不上：这次跳过，不记、不留半截文件"] = (
            stats["failed"] == 1 and "00000000000000007" not in [x["id"] for x in labels(dest)]
            and not any(f.endswith(".part") for f in files(dest)) and len(files(dest)) == 3)
        out["下载时 404（列完以后才删的）：记录删掉"] = count(dest, "id = '00000000000000008'") == 0
        team.corrupt.clear()
        team.vanish.clear()
        del team.items["00000000000000008"]
        stats, _ = quiet_sync(dest, client)
        out["好了以后下次同步补上"] = stats["downloaded"] == 1 and stats["failed"] == 0 and len(labels(dest)) == 4

        # ---------- --kind ----------
        stats, _ = quiet_sync(dest, client, kind="all")
        out["--kind all：录像片段也下"] = stats["downloaded"] == 1 and any(f.endswith(".mp4") for f in files(dest)) and len(labels(dest)) == 5
        stats, _ = quiet_sync(dest, client, kind="image")
        out["换回 image：录像片段删掉"] = not any(f.endswith(".mp4") for f in files(dest)) and len(labels(dest)) == 4

        # ---------- 筛选、--limit ----------
        team.add("00000000000000011", b"jpeg-lobby", screen="lobby")
        stats, _ = quiet_sync(dest, client, only={"screen": {"lobby"}})
        out["--screen lobby：只留大厅那份，别的文件删掉"] = ([x["id"] for x in labels(dest)] == ["00000000000000011"]
                                                and stats["downloaded"] == 1 and len(files(dest)) == 1)
        team.requests.clear()
        stats, _ = quiet_sync(dest, client, limit=2)
        out["--limit 2：这次只下 2 份，说还剩几份；换条件不重新要详情"] = (
            stats["downloaded"] == 2 and stats["left"] == 2 and len(labels(dest)) == 3 and "/api/pool/rows" not in team.requests)
        stats, _ = quiet_sync(dest, client)
        out["再跑一次把剩下的下完"] = stats["downloaded"] == 2 and stats["left"] == 0 and len(labels(dest)) == 5
        del team.items["00000000000000011"]
        quiet_sync(dest, client)

        # ---------- 忙、钥匙不对、中途停了 ----------
        team.busy = 1
        quiet_sync(dest, client)
        out["服务器忙（429）：照 Retry-After 等一会儿再试"] = sleeps == [7]
        team.add("00000000000000009", b"jpeg-nine")
        team.add("00000000000000010", b"jpeg-ten")
        team.kill_file = "00000000000000010"
        try:
            quiet_sync(dest, pool_sync.Client(base, KEY, sleep=sleeps.append), jobs=1)
            stopped = ""
        except pool_sync.SyncError as e:
            stopped = str(e)
        out["中途钥匙被撤销：停下、说清楚，下好的记着"] = ("钥匙不对" in stopped and "00000000000000009" in [x["id"] for x in labels(dest)]
                                          and "00000000000000010" not in [x["id"] for x in labels(dest)])
        team.kill_file = None
        stats, _ = quiet_sync(dest, client)
        out["再跑一次接着下"] = stats["downloaded"] == 1 and len(labels(dest)) == 6
        try:
            quiet_sync(dest, pool_sync.Client(base, "w" * 32, sleep=sleeps.append))
            msg = ""
        except pool_sync.SyncError as e:
            msg = str(e)
        out["钥匙不对：说找管理员要新的"] = "钥匙不对" in msg and "管理员" in msg
        try:
            quiet_sync(Path(tmp) / "other", pool_sync.Client("http://127.0.0.1:1", KEY, sleep=lambda s: None))
            msg = ""
        except pool_sync.SyncError as e:
            msg = str(e)
        out["连不上：说网络好了再跑"] = "连不上" in msg

        # ---------- 命令行 ----------
        old = {k: os.environ.get(k) for k in ("EVO_POOL_KEY", "EVO_POOL_SYNC_URL")}
        os.environ["EVO_POOL_KEY"] = KEY
        os.environ["EVO_POOL_SYNC_URL"] = base
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pool_sync.main(["--dest", str(Path(tmp) / "cli")])
            out["命令行：成功回 0，打印同步了几份"] = code == 0 and "同步好了" in buf.getvalue() and "本机现在 6 份" in buf.getvalue()
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pool_sync.main(["--dest", str(Path(tmp) / "cli2"), "--screen", "summary,xp", "--limit", "1"])
            out["命令行：--screen 逗号隔开、--limit，说还剩几份"] = (code == 0 and "本机现在 1 份" in buf.getvalue()
                                                   and "还有 5 份没下" in buf.getvalue())
            os.environ["EVO_POOL_KEY"] = "z" * 32
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pool_sync.main(["--dest", str(Path(tmp) / "cli")])
            out["命令行：钥匙不对回 1，说为什么"] = code == 1 and "没同步完" in buf.getvalue()
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    finally:
        server.shutdown()
    return out


def main():
    with tempfile.TemporaryDirectory() as tmp:
        checks = {}
        checks.update(check_key(tmp))
        checks.update(check_sync(tmp))
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
