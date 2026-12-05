"""素材池补答案（tools/pool_backfill.py）。不联网：wrangler 换成假的；写出来的 SQL 在本机用 server/pool/schema.sql 建的库里跑。

- 配对：这一局最后一张之后、下一局开始之前最早的那份带答案的；隔太久的不补；下一局之后的归下一局；别的账户的不用；
  编号格式不对的不用
- 检验：生存时间、击倒张数两项的数
- SQL：补上局编号、答案（照抄那一份）、补的信息；已经有答案的不动；别的账户、别的局不动；那一份藏了、没了就不补；
  再跑一次什么都不改
- 命令行：不加 --apply 只读、不写；加了先记书签、再写、最后数一遍

运行：python tests/test_pool_backfill.py
"""

import json
import sqlite3
import sys
from pathlib import Path

from fake_game import report  # 统一的 ✅ / ❌ 输出（也把输出改成 UTF-8）

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import pool_backfill  # noqa: E402

A1, A2 = "a" * 32, "b" * 32
T = 1796300000000  # 毫秒


def group(account, key, t0, last, n=10, kn=0, lang="zh-CN"):
    return {"a": account, "k": key, "n": n, "t0": t0, "last": last, "kn": kn, "lang": lang}


def answer(item_id, account, key, c, surv=600, knocks=0):
    return {"id": item_id, "a": account, "k": key, "c": c, "surv": surv, "knocks": knocks}


def pair_checks():
    out = {}
    g1 = group(A1, "1" * 16, T, T + 600_000)
    g2 = group(A1, "2" * 16, T + 900_000, T + 1_500_000)
    g3 = group(A1, "3" * 16, T + 2_000_000, T + 2_600_000)
    g4 = group(A2, "4" * 16, T, T + 600_000)
    answers = [
        answer("0000000000000s1aa", A1, "c" * 16, T + 600_000 + 40_000),  # g1 之后 40 秒
        answer("0000000000000s1bb", A1, "d" * 16, T + 600_000 + 60_000),  # g1 之后又一份：要最早的
        answer("0000000000000s2aa", A1, "e" * 16, T + 1_500_000 + 200_000),  # g2 之后 200 秒：太久
        answer("0000000000000s3aa", A1, "f" * 16, T + 2_000_000 + 10_000),  # g3 开始以后：不归 g2，g3 还没打完也不归 g3
        answer("0000000000000s4aa", A2, "9" * 16, T + 600_000 + 5_000),  # 别的账户的：只给 g4
        answer("BAD-ID", A1, "8" * 16, T + 600_000 + 1_000),  # 编号格式不对
    ]
    pairs, missed = pool_backfill.pair([g3, g1, g2, g4], answers)
    got = {p["group"]["k"]: (p["answer"]["id"], p["gap"]) for p in pairs}
    out[f"最后一张之后最早的那份；别的账户的不用；格式不对的不用（{got}）"] = got == {
        "1" * 16: ("0000000000000s1aa", 40.0), "4" * 16: ("0000000000000s4aa", 5.0)}
    out[f"隔太久的不补、下一局开始以后的不归上一局（没配上 {missed}）"] = missed == {"none": 1, "late": 1}
    pairs, missed = pool_backfill.pair([g2], answers, max_gap=300)
    out["--max-gap 放宽了就补上"] = [p["answer"]["id"] for p in pairs] == ["0000000000000s2aa"]

    # 检验
    ok = group(A1, "1" * 16, T, T + 600_000, kn=2)
    bad = group(A1, "2" * 16, T, T + 100_000, kn=1)
    en = group(A1, "3" * 16, T, T + 600_000, kn=0, lang="en")
    c = pool_backfill.checks([{"group": ok, "answer": answer("x", A1, "c" * 16, 0, surv=650, knocks=2)},
                              {"group": bad, "answer": answer("y", A1, "c" * 16, 0, surv=900, knocks=3)},
                              {"group": en, "answer": answer("z", A1, "c" * 16, 0, surv=100, knocks=4)}])
    out[f"检验：生存时间（时长 + 150 秒以内）、击倒张数（只算简体、有击倒的）（{c}）"] = c == {"survival": (2, 3), "knocks": (1, 2)}
    return out


def make_db():
    db = sqlite3.connect(":memory:")
    db.executescript((ROOT / "server" / "pool" / "schema.sql").read_text(encoding="utf-8"))
    n = [0]

    def add(account, screen, key, meta, hidden=0, source="evo"):
        n[0] += 1
        item_id = f"{n[0]:017d}"
        db.execute("INSERT INTO items (id, account_id, kind, source, content_type, bytes, sha256, r2_key, screen, meta, hidden, "
                   "created_at, captured_at, match_key) VALUES (?, ?, 'image', ?, 'image/jpeg', 1, ?, 'k', ?, ?, ?, 0, 0, ?)",
                   (item_id, account, source, f"{n[0]:064x}", screen, json.dumps(meta, ensure_ascii=False), hidden, key))
        return item_id

    return db, add


def rows(db, key=None):
    sql = "SELECT id, account_id, match_key, meta FROM items" + (" WHERE match_key = ?" if key else "") + " ORDER BY id"
    return [(i, a, k, json.loads(m)) for i, a, k, m in db.execute(sql, (key,) if key else ())]


def sql_checks():
    out = {}
    db, add = make_db()
    answers = {"kills": 3, "damage": 812, "edited": ["kills"], "teammates": [{"name": "队友"}]}
    summary = add(A1, "summary", "c" * 16, {"screen": "summary", "match": "c" * 16, "answers": answers})
    frames = [add(A1, "in_match", "1" * 16, {"screen": "in_match", "match": "1" * 16, "at": i, "reason": "random"}) for i in range(3)]
    has = add(A1, "in_match", "1" * 16, {"screen": "in_match", "match": "1" * 16, "answers": {"kills": 9}})  # 已经有答案的
    other_acc = add(A2, "in_match", "1" * 16, {"screen": "in_match", "match": "1" * 16})  # 别的账户同一个编号（不会真有，防万一）
    other_key = add(A1, "in_match", "2" * 16, {"screen": "in_match", "match": "2" * 16})
    hidden_sum = add(A1, "summary", "d" * 16, {"answers": {"kills": 1}}, hidden=1)
    lost = add(A1, "in_match", "3" * 16, {"screen": "in_match", "match": "3" * 16})
    pairs = [{"group": group(A1, "1" * 16, T, T), "answer": answer(summary, A1, "c" * 16, T), "gap": 41.5},
             {"group": group(A1, "3" * 16, T, T), "answer": answer(hidden_sum, A1, "d" * 16, T), "gap": 3},  # 那一份藏了
             {"group": group(A1, "5" * 16, T, T), "answer": answer("00000000000000999", A1, "e" * 16, T), "gap": 3}]  # 那一份没了
    sql = pool_backfill.sql_for(pairs, now_ms=T + 1)
    db.executescript(sql)
    got = {i: (a, k, m) for i, a, k, m in rows(db)}
    filled = [got[i] for i in frames]
    out["补上：局编号换成总结页的、答案照抄（中文、队友、改过的项都在）"] = all(
        k == "c" * 16 and m["match"] == "c" * 16 and m["answers"] == answers for _, k, m in filled)
    out["补上：记下从哪一份、隔了几秒、原来的编号、什么时候补的；原来的信息还在"] = all(
        m["backfill"] == {"from": summary, "gap": 41.5, "match_was": "1" * 16, "at": T + 1} and m["reason"] == "random"
        for _, _, m in filled) and [m["at"] for _, _, m in filled] == [0, 1, 2]
    out["已经有答案的不动"] = got[has][1] == "1" * 16 and got[has][2] == {"screen": "in_match", "match": "1" * 16,
                                                                     "answers": {"kills": 9}}
    out["别的账户、别的局不动"] = got[other_acc][1] == "1" * 16 and "answers" not in got[other_acc][2] \
        and got[other_key][1] == "2" * 16 and "answers" not in got[other_key][2]
    out["答案那一份藏了、没了：不补"] = got[lost][1] == "3" * 16 and "answers" not in got[lost][2]
    before = rows(db)
    db.executescript(pool_backfill.sql_for(pairs, now_ms=T + 99))
    out["再跑一次：什么都不改"] = rows(db) == before
    try:
        pool_backfill.sql_for([{"group": group(A1, "1' OR 1=1 --", T, T), "answer": answer(summary, A1, "c" * 16, T),
                                "gap": 1}], now_ms=T)
        out["编号格式不对：不写 SQL"] = False
    except ValueError:
        out["编号格式不对：不写 SQL"] = True
    return out


class FakeWrangler:
    def __init__(self, groups, answers):
        self.groups, self.answers, self.calls = groups, answers, []

    def query(self, sql):
        self.calls.append(("query", sql))
        if sql == pool_backfill.GROUPS_SQL:
            return self.groups
        if sql == pool_backfill.ANSWERS_SQL:
            return self.answers
        return [{"filled": 3, "without": 7}]

    def bookmark(self):
        self.calls.append(("bookmark",))
        return "0000-mark"

    def execute_file(self, path):
        self.calls.append(("file", Path(path).read_text(encoding="utf-8")))


def cli_checks():
    out = {}
    groups = [group(A1, "1" * 16, T, T + 600_000, n=3)]
    answers = [answer("0000000000000s1aa", A1, "c" * 16, T + 630_000)]
    w, log = FakeWrangler(groups, answers), []
    pool_backfill.main([], wrangler=w, log=log.append)
    out["试跑：只读，不记书签、不写"] = [c[0] for c in w.calls] == ["query", "query"] and any("能补 1 局、3 张" in x for x in log)
    w, log = FakeWrangler(groups, answers), []
    pool_backfill.main(["--apply"], wrangler=w, log=log.append)
    kinds = [c[0] for c in w.calls]
    out["--apply：先记书签（打印退回的命令）、再写、最后数一遍"] = (
        kinds == ["query", "query", "bookmark", "file", "query"] and "UPDATE items" in w.calls[3][1]
        and any("time-travel restore evo-pool --bookmark=0000-mark" in x for x in log)
        and any("补过答案的 3 张" in x for x in log))
    return out


def main():
    print("素材池补答案（配对、检验、写出来的 SQL、命令行）")
    return report({**pair_checks(), **sql_checks(), **cli_checks()})


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
