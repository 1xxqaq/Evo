"""素材池的同步脚本（给训练识别的人批量下载素材）：python tools/pool_sync.py --dest D:\\evo-pool [--kind image|clip|all]

2026-12-04 用户定的：协作者把素材池（玩家贡献的截图、录像片段）批量下载到自己电脑上训练识别。钥匙由管理员在后台
team.evotracker.cn 的「素材」页生成（server/team/poolkeys.js），存成 ~/.evo_pool_key（Windows 上是
%USERPROFILE%\\.evo_pool_key，只放钥匙这一行），或者设环境变量 EVO_POOL_KEY。不收命令行上的钥匙（会留在命令历史里）。
只用 Python 自带的库，不用装别的包，单独拷这一个文件也能跑（Python 3.9 以上）。

每次同步，目标文件夹都变成和服务器上一样（只算 --kind 选的那种，默认只要截图；还可以按 --screen、--event、--lang、--aspect
筛，逗号隔开几种。12-04 线上已经有 8 万多张截图、40 多 GB，一天几十 GB 地涨，按训练要的那部分筛，别全下）：
1. 列服务器上全部没藏的素材（编号和 SHA-256，一页 5000 份）
2. 服务器上没有了的（玩家注销、开发者删了、藏了、拉黑）：本机的记录和文件都删掉。玩家注销时"贡献的素材一起删"
   靠这一步，所以每次训练前先同步一次
3. 本机没有记录的：要详情（一次 100 份），记进 index.sqlite（不带账户编号、昵称）。服务器上改过详情时（比如
   tools/pool_backfill.py 给对局中的图补了答案）加 --refresh：本机有记录的也重新要一遍，下载过的文件不重下
4. 要的、还没下载的：几份一起下（--jobs，默认 4），大小和 SHA-256 都对上才放进 files/；对不上的这次跳过，下次再试。
   --limit N：这次最多下 N 份（试一下用），剩下的下次接着下
5. 删掉没有记录用到的文件（包括换了条件以后不再要的），重写 labels.jsonl
中途断了、按了 Ctrl+C：下好的都记着，下次接着下。

目标文件夹里：
- labels.jsonl：每行一份下载了的素材：详情（画面、比例、语言、事件、截图时刻、属于哪一局、meta 里这一局的答案……）
  加 file（文件的相对路径），给训练程序读
- files/<SHA-256 前两位>/<SHA-256>.<扩展名>：同一个文件只存一份（几个人传了同一张图时）
- index.sqlite：服务器上全部素材的详情（条件外的也记着，只是不下载；换条件不用重新要详情）

测试：python tests/test_pool_sync.py（本机的假服务器，不连真的后台）
"""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://team.evotracker.cn"
KEY_FILE = Path.home() / ".evo_pool_key"
KEY = re.compile(r"[A-Za-z0-9_-]{32}")
ITEM_ID = re.compile(r"[0-9a-z]{17}")
SHA256 = re.compile(r"[0-9a-f]{64}")
ROWS_MAX = 100  # 同 server/team/poolkeys.js 的 ROWS_MAX
KINDS = {"image": ("image",), "clip": ("clip",), "all": ("image", "clip")}
EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "video/mp4": ".mp4"}
TIMEOUT = 60
TRIES = 4
USER_AGENT = "evo-pool-sync/1"


class SyncError(Exception):
    """要停下来、告诉用户为什么的错误（钥匙不对、一直连不上……）。"""


def read_key(key_file=KEY_FILE):
    key = os.environ.get("EVO_POOL_KEY", "").strip()
    if not key:
        try:
            key = Path(key_file).read_text(encoding="utf-8-sig").strip()  # utf-8-sig：记事本存的文件开头可能多一个 BOM
        except OSError:
            raise SyncError(f"找不到下载钥匙：把管理员发的钥匙存成 {key_file}（只放钥匙这一行），或者设环境变量 EVO_POOL_KEY") from None
    if not KEY.fullmatch(key):
        raise SyncError("下载钥匙的格式不对：应该是 32 个字母、数字、- 或 _。复制的时候是不是多带了别的字、或者少了几个？")
    return key


class Client:
    """调后台的三个下载接口（server/team/poolkeys.js）。网络出错、服务器忙时等一会儿重试。"""

    def __init__(self, base, key, sleep=time.sleep):
        self.base = base.rstrip("/")
        self.key = key
        self.sleep = sleep

    def _open(self, path):
        """打开一个地址；404 回 None。钥匙不对、重试几次还不行抛 SyncError。"""
        request = urllib.request.Request(self.base + path, headers={"Authorization": f"Bearer {self.key}", "User-Agent": USER_AGENT})
        for attempt in range(TRIES):
            last = attempt == TRIES - 1
            try:
                return urllib.request.urlopen(request, timeout=TIMEOUT)
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    raise SyncError("钥匙不对，或者已经被撤销了：找管理员要一把新的") from None
                if e.code == 404:
                    return None
                if e.code in (429, 500, 502, 503, 504) and not last:
                    wait = e.headers.get("Retry-After", "")
                    self.sleep(int(wait) if wait.isdigit() else 5 * 2 ** attempt)
                    continue
                detail = e.read(300).decode("utf-8", "replace")
                raise SyncError(f"服务器回了 {e.code}：{detail}") from None
            except OSError as e:  # 连不上、超时（URLError 也是 OSError）
                if last:
                    raise SyncError(f"连不上 {self.base}（{e}）：网络好了再跑一次，已经下好的不会重下") from None
                self.sleep(5 * 2 ** attempt)
        raise AssertionError("unreachable")

    def get_json(self, path):
        response = self._open(path)
        if response is None:
            raise SyncError(f"服务器上没有 {path}：后台是不是还没部署素材下载？")
        with response:
            return json.loads(response.read())

    def download(self, item_id, target, sha256, size):
        """下载一份到 target：大小和 SHA-256 都对上才放进去 → "ok"；服务器上已经没有了 → "gone"；几次都对不上 → "bad"。"""
        part = target.with_name(target.name + ".part")
        target.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(TRIES):
            last = attempt == TRIES - 1
            response = self._open(f"/api/pool/file/{item_id}")
            if response is None:
                return "gone"
            digest = hashlib.sha256()
            got = 0
            try:
                with response, open(part, "wb") as out:
                    while chunk := response.read(1 << 20):
                        out.write(chunk)
                        digest.update(chunk)
                        got += len(chunk)
            except OSError as e:  # 下到一半断了
                part.unlink(missing_ok=True)
                if last:
                    raise SyncError(f"下载 {item_id} 时断了好几次（{e}）：网络好了再跑一次") from None
                self.sleep(5 * 2 ** attempt)
                continue
            if got == size and digest.hexdigest() == sha256:
                os.replace(part, target)
                return "ok"
            part.unlink(missing_ok=True)
        return "bad"


def open_index(dest):
    db = sqlite3.connect(dest / "index.sqlite")
    db.execute(
        "CREATE TABLE IF NOT EXISTS items (id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, kind TEXT NOT NULL, "
        "content_type TEXT NOT NULL, bytes INTEGER NOT NULL, row TEXT NOT NULL, file TEXT)"  # row：服务器给的详情（JSON）
    )
    return db


def file_path(sha256, content_type):
    """files/ 下面的相对路径（用 / 分隔，labels.jsonl 里写的就是它）。"""
    return f"files/{sha256[:2]}/{sha256}{EXT.get(content_type, '.bin')}"


def list_server(client):
    """服务器上全部没藏的素材 → {编号: SHA-256}"""
    found = {}
    after = ""
    while True:
        page = client.get_json("/api/pool/ids?" + urllib.parse.urlencode({"after": after}))
        for item_id, sha256 in page["items"]:
            if ITEM_ID.fullmatch(item_id) and SHA256.fullmatch(sha256):
                found[item_id] = sha256
        if not page.get("next"):
            return found
        after = page["next"]


def megabytes(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


FILTERS = ("screen", "event", "lang", "aspect")  # 能按哪几项筛（详情里的字段，值见 server/pool/pool.js）


def wanted(row, kinds, only):
    """这一份要不要放在本机：种类对、每个筛选条件都对上（没给的条件不管）。"""
    if row.get("kind") not in kinds:
        return False
    return all(not values or str(row.get(field) or "") in values for field, values in (only or {}).items())


def sync(dest, client, kind="image", jobs=4, log=print, only=None, limit=None, refresh=False):
    """同步一次（见文件开头），返回 {"server", "removed", "downloaded", "downloaded_bytes", "failed", "left", "kept"}。
    only：{"screen": {...}, "event": {...}, ...} 只要这些（没给的不筛）；limit：这次最多下载几份（剩下的下次接着下）。
    refresh：本机有记录的也重新要一遍详情（服务器上改过详情时用，比如 tools/pool_backfill.py 补了答案；下载过的文件不重下）。"""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    kinds = KINDS[kind]
    db = open_index(dest)
    stats = {"removed": 0, "downloaded": 0, "downloaded_bytes": 0, "failed": 0, "left": 0}
    try:
        log(f"问服务器有哪些素材（{client.base}）……")
        server = list_server(client)
        stats["server"] = len(server)

        # 服务器上没有了的：记录删掉（文件在最后一步删）
        local = dict(db.execute("SELECT id, sha256 FROM items"))
        gone = [i for i, sha in local.items() if server.get(i) != sha]
        db.executemany("DELETE FROM items WHERE id = ?", [(i,) for i in gone])
        stats["removed"] = len(gone)
        db.commit()

        # 本机没有记录的：要详情（筛选在本机做，所以全部的详情都记着，换了条件不用重新要）。--refresh：全部重新要
        new = list(server) if refresh else [i for i in server if i not in local or i in gone]
        if new:
            log(f"服务器上有 {len(server)} 份，" + ("全部重新要详情（--refresh）……" if refresh
                                                 else f"本机还没有记录的 {len(new)} 份：要详情……"))
        for n, start in enumerate(range(0, len(new), ROWS_MAX), 1):
            batch = new[start:start + ROWS_MAX]
            rows = client.get_json("/api/pool/rows?" + urllib.parse.urlencode({"ids": ",".join(batch)}))["items"]
            db.executemany(  # 已经有记录的（--refresh）只换详情，下载过的文件照旧记着
                "INSERT INTO items (id, sha256, kind, content_type, bytes, row, file) VALUES (?, ?, ?, ?, ?, ?, NULL) "
                "ON CONFLICT (id) DO UPDATE SET sha256 = excluded.sha256, kind = excluded.kind, "
                "content_type = excluded.content_type, bytes = excluded.bytes, row = excluded.row, "
                "file = CASE WHEN items.sha256 = excluded.sha256 THEN items.file END",
                [(r["id"], r["sha256"], r["kind"], r["content_type"], int(r["bytes"]), json.dumps(r, ensure_ascii=False))
                 for r in rows if server.get(r["id"]) == r["sha256"]],
            )
            db.commit()
            if n % 100 == 0:
                log(f"  详情 {min(start + ROWS_MAX, len(new))} / {len(new)}")

        # 按 --kind 和筛选条件分：已经下载了、但不再要的 → 不算下载了（文件在最后一步删）；要的、还没下载的 → 排上
        drop, todo = [], []
        for item_id, sha256, content_type, size, row, rel in db.execute(
                "SELECT id, sha256, content_type, bytes, row, file FROM items ORDER BY id").fetchall():
            keep = wanted(json.loads(row), kinds, only)
            if rel and not keep:
                drop.append((item_id,))
            elif not rel and keep:
                todo.append((item_id, sha256, content_type, size))
        db.executemany("UPDATE items SET file = NULL WHERE id = ?", drop)
        db.commit()

        # 下载：同一个文件（SHA-256 一样）只下一次。硬盘上已经有的（别的编号以前下过）直接用；这次排上的几份一样的，
        # 下好以后一起记上（下载失败就都不记，免得记录指向不存在的文件）
        on_disk = dict(db.execute("SELECT sha256, file FROM items WHERE file IS NOT NULL"))
        fetch, queued = [], {}
        for item_id, sha256, content_type, size in todo:
            if sha256 in on_disk:
                db.execute("UPDATE items SET file = ? WHERE id = ?", (on_disk[sha256], item_id))
            elif sha256 in queued:
                queued[sha256].append(item_id)
            else:
                queued[sha256] = [item_id]
                fetch.append((item_id, sha256, size, file_path(sha256, content_type)))
        db.commit()
        if fetch:
            log(f"要下载 {len(fetch)} 份（{megabytes(sum(item[2] for item in fetch))}）……")
        if limit is not None and len(fetch) > limit:
            stats["left"] = len(fetch) - limit
            fetch = fetch[:limit]
            log(f"这次只下前 {limit} 份（--limit），剩下 {stats['left']} 份下次接着下")
        logged_at = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=max(1, jobs))
        try:
            futures = [(item, pool.submit(client.download, item[0], dest / item[3], item[1], item[2])) for item in fetch]
            for n, ((item_id, sha256, size, rel), future) in enumerate(futures, 1):
                result = future.result()
                if result == "ok":
                    stats["downloaded"] += 1
                    stats["downloaded_bytes"] += size
                    db.executemany("UPDATE items SET file = ? WHERE id = ?", [(rel, i) for i in queued[sha256]])
                elif result == "gone":  # 列完以后才被删、藏的
                    db.execute("DELETE FROM items WHERE id = ?", (item_id,))
                else:
                    stats["failed"] += 1
                if n % 50 == 0 or n == len(futures) or time.monotonic() - logged_at > 10:
                    db.commit()
                    logged_at = time.monotonic()
                    log(f"  {n} / {len(futures)}（下好 {stats['downloaded']} 份，{megabytes(stats['downloaded_bytes'])}）")
        finally:
            pool.shutdown(wait=True, cancel_futures=True)  # 出错、Ctrl+C：排着的不再下，正在下的那几份下完
        db.commit()
    finally:
        db.commit()
        cleanup(dest, db)
        stats["kept"] = write_labels(dest, db)
        db.close()
    return stats


def cleanup(dest, db):
    """删掉没有记录用到的文件（服务器上没有了的、--kind 不要的、下到一半的 .part）和空文件夹。"""
    used = {rel for (rel,) in db.execute("SELECT file FROM items WHERE file IS NOT NULL")}
    files = dest / "files"
    if not files.is_dir():
        return
    for path in files.rglob("*"):
        if path.is_file() and path.relative_to(dest).as_posix() not in used:
            path.unlink()
    for folder in sorted((p for p in files.rglob("*") if p.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()


def write_labels(dest, db):
    """重写 labels.jsonl（先写临时文件再换掉，训练程序不会读到写了一半的），返回写了几份。"""
    tmp = dest / "labels.jsonl.tmp"
    n = 0
    with open(tmp, "w", encoding="utf-8", newline="\n") as out:
        for row, rel in db.execute("SELECT row, file FROM items WHERE file IS NOT NULL ORDER BY id"):
            item = json.loads(row)
            item["file"] = rel
            out.write(json.dumps(item, ensure_ascii=False) + "\n")
            n += 1
    os.replace(tmp, dest / "labels.jsonl")
    return n


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="把素材池的素材同步到本机（给训练识别用）。钥匙放在 ~/.evo_pool_key 或环境变量 EVO_POOL_KEY")
    parser.add_argument("--dest", required=True, help="放素材的文件夹，比如 D:\\evo-pool")
    parser.add_argument("--kind", choices=sorted(KINDS), default="image", help="下载哪种：image 截图（默认）、clip 录像片段、all 都要")
    parser.add_argument("--screen", default="", help="只要这几种画面，逗号隔开（summary 总结页、xp 经验值页、lobby 大厅、in_match 对局中……）")
    parser.add_argument("--event", default="", help="只要这几种事件，逗号隔开（summary、knock、kill、in_match……，见 server/pool/pool.js 的 EVENTS）")
    parser.add_argument("--lang", default="", help="只要这几种游戏语言，逗号隔开（zh-CN、zh-TW、en）")
    parser.add_argument("--aspect", default="", help="只要这几种画面比例，逗号隔开（16:9、16:10、4:3-stretch 拉伸、4:3-bars 带黑边、5:4、21:9……）")
    parser.add_argument("--limit", type=int, default=None, help="这次最多下载几份（试一下用；剩下的下次接着下）")
    parser.add_argument("--jobs", type=int, default=4, help="几份一起下（默认 4）")
    parser.add_argument("--refresh", action="store_true",
                        help="本机有记录的也重新要一遍详情（服务器上补过答案以后跑一次；下载过的文件不重下）")
    parser.add_argument("--key-file", default=str(KEY_FILE), help=f"钥匙文件（默认 {KEY_FILE}）")
    parser.add_argument("--base", default=os.environ.get("EVO_POOL_SYNC_URL", BASE), help=f"后台的地址（默认 {BASE}）")
    args = parser.parse_args(argv)
    try:
        client = Client(args.base, read_key(args.key_file))
        began = time.monotonic()
        only = {f: {v.strip() for v in getattr(args, f).split(",") if v.strip()} for f in FILTERS}
        stats = sync(args.dest, client, kind=args.kind, jobs=args.jobs, only=only, limit=args.limit, refresh=args.refresh)
    except SyncError as e:
        print(f"没同步完：{e}")
        return 1
    except KeyboardInterrupt:
        print("停了：下好的都记着，下次接着下")
        return 1
    print(f"同步好了（{time.monotonic() - began:.0f} 秒）：服务器上 {stats['server']} 份，这次新下载 {stats['downloaded']} 份"
          f"（{megabytes(stats['downloaded_bytes'])}），删掉服务器上已经没有的 {stats['removed']} 份，本机现在 {stats['kept']} 份"
          f"（{Path(args.dest) / 'labels.jsonl'}）")
    if stats["left"]:
        print(f"还有 {stats['left']} 份没下（--limit），再跑一次接着下")
    if stats["failed"]:
        print(f"有 {stats['failed']} 份下载了几次都对不上（大小或 SHA-256），这次跳过了，下次同步再试")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
