// 后台「反馈」页的测试（2026-11-30）。由 test.mjs 运行。
// 用 Node 自带的 SQLite 当统计服务器的数据库（建表用 server/stats/feedback.sql），日志用假的存储桶：
// 只读的能看、不能改、看不到日志短码和玩家留的 QQ 号；编辑能回复（写着他的名字）、改状态、标重复（编号要对）、藏起来 / 放出来、删、下载日志；
// 分页和数、筛选、搜索；玩家写的字原样显示（不当成网页代码）；改完回到原来的分页。

import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { hash, newToken, update } from "./auth.js";
import { DAY, FakeBucket, check, makeBrowser } from "./testkit.mjs";

class FakeD1 {
  constructor() {
    this.db = new DatabaseSync(":memory:");
    this.db.exec(readFileSync(new URL("../stats/feedback.sql", import.meta.url), "utf-8"));
  }
  prepare(sql) {
    const db = this.db;
    const make = (args) => ({
      bind: (...more) => make(more),
      exec() {
        const stmt = db.prepare(sql);
        if (/^\s*(INSERT|UPDATE|DELETE)/i.test(sql)) return { results: [], meta: { changes: Number(stmt.run(...args).changes) } };
        return { results: stmt.all(...args).map((r) => ({ ...r })), meta: {} };
      },
      async all() { return this.exec(); },
      async run() { return this.exec(); },
      async first() { return this.exec().results[0] ?? null; },
    });
    return make([]);
  }
  async batch(list) { return list.map((s) => s.exec()); }
  rows(sql, ...args) { return this.db.prepare(sql).all(...args).map((r) => ({ ...r })); }
  run(sql, ...args) { this.db.prepare(sql).run(...args); }
}

const stats = new FakeD1();
const logs = new FakeBucket();
await logs.put("K7Q2F9.zip", new Uint8Array([0x50, 0x4b, 0x03, 0x04, 1, 2, 3]));
const env = { DATA: new FakeBucket(), PUBLIC: new FakeBucket(), STATS: stats, LOGS: logs };
let now = Date.UTC(2026, 10, 30, 12, 0);
const iso = (ms) => new Date(ms).toISOString();

async function join(name, role) {
  const token = newToken();
  const h = await hash(token);
  await update(env.DATA, (data) => {
    data.invites.push({ id: Math.random().toString(16).slice(2, 10).padEnd(8, "0"), h, name, role, publish: role === "admin", created: now,
                        createdBy: "命令行", expires: now + 7 * DAY });
  });
  const b = makeBrowser(env, () => now);
  await b.post(`/join/${token}`);
  return b;
}

// 造几条：1 问题（附日志、顶得多）、2 想要的功能、3 已解决、4 藏起来了（举报 3）、5 标题里有网页代码、6 附的日志过期了
const add = (id, kind, title, extra = {}) => {
  const row = { id, kind, title, body: "", version: "0.7.6", author: "x", created_at: iso(now - DAY), status: "open", votes: 1,
                reports: 0, hidden: 0, log_code: null, ...extra };
  stats.run(`INSERT INTO feedback (id, kind, title, body, version, author, created_at, status, votes, reports, hidden, log_code)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`, ...["id", "kind", "title", "body", "version", "author", "created_at", "status",
    "votes", "reports", "hidden", "log_code"].map((k) => row[k]));
  if (extra.contact) stats.run("UPDATE feedback SET contact = ? WHERE id = ?", extra.contact, id);
};
add(1, "bug", "录像没有声音", { body: "打完一局\n录像是哑的", votes: 9, log_code: "K7Q2F9", contact: "987654321" });
add(2, "idea", "想要导出战绩到表格", { votes: 4 });
add(3, "bug", "设置页打不开", { status: "done" });
add(4, "other", "被举报的帖子", { hidden: 1, reports: 3 });
add(5, "idea", "<script>alert(1)</script>标题", { body: "<img src=x onerror=alert(1)>" });
add(6, "bug", "日志过期的", { log_code: "ABCDEF", created_at: iso(now - 40 * DAY) });
add(7, "idea", "有人举报还没看的", { reports: 5 });  // 2026-12-04 起举报不自动藏，等后台看
stats.run("INSERT INTO feedback_votes (post, voter, created_at) VALUES (1, 'v1', ?), (1, 'v2', ?)", iso(now), iso(now));

// ---------- 只读 ----------
const viewer = await join("看看", "viewer");
let page = await viewer.get("/feedback");
check("只读的能打开反馈页", page.status === 200 && page.text.includes("<h1>反馈</h1>"));
check("导航里有「反馈」", page.text.includes('href="/feedback" aria-current="page"'));
check("默认是没解决的，按顶的人数排", page.text.indexOf("录像没有声音") < page.text.indexOf("想要导出战绩到表格")
  && !page.text.includes("设置页打不开") && !page.text.includes("被举报的帖子"));
check("分页上写着几条：没解决的 5、被举报的 1、解决了的 1、藏起来的 1", page.text.includes("没解决的 5") && page.text.includes("被举报的 1")
  && page.text.includes("解决了的 1") && page.text.includes("藏起来的 1"));
check("只读的看不到短码，只写附了日志", !page.text.includes("K7Q2F9") && page.text.includes("附了日志（管理员和编辑能看）"));
check("只读的看不到 QQ 号，只写留了 QQ 号", !page.text.includes("987654321") && page.text.includes("留了 QQ 号（管理员和编辑能看）"));
check("只读的没有改的按钮", !page.text.includes("回复 / 改状态") && !page.text.includes("确定删除"));
check("玩家写的网页代码原样显示，不会运行", !page.text.includes("<script>alert") && page.text.includes("&lt;script&gt;alert(1)&lt;/script&gt;")
  && !page.text.includes("<img src=x"));
page = await viewer.post("/feedback/1/save", { status: "done", reply: "好了" });
check("只读的改不了", page.status === 403 && stats.rows("SELECT status FROM feedback WHERE id = 1")[0].status === "open");
page = await viewer.get("/feedback/1/log");
check("只读的下载不了日志", page.status === 403);

// ---------- 编辑 ----------
const editor = await join("小王", "editor");
page = await editor.get("/feedback");
check("编辑看得到短码和下载链接", page.text.includes("K7Q2F9") && page.text.includes('href="/feedback/1/log"'));
check("编辑看得到玩家留的 QQ 号", page.text.includes('QQ：<span class="mono">987654321</span>'));
check("过期的日志写已经删掉了，没有下载链接", page.text.includes("已经过了 30 天") && !page.text.includes('href="/feedback/6/log"'));
page = await editor.get("/feedback/1/log");
check("下载日志：压缩包", page.status === 200 && page.headers.get("Content-Type") === "application/zip"
  && page.headers.get("Content-Disposition").includes("feedback1_K7Q2F9.zip"));
page = await editor.get("/feedback/2/log");
check("没附日志的：404", page.status === 404);

now += 3600 * 1000;
page = await editor.post("/feedback/1/save", { status: "doing", dup_of: "", reply: "  在查了，\r\n下一版修  ", back: "view=open&kind=bug" });
let row = stats.rows("SELECT * FROM feedback WHERE id = 1")[0];
check("回复、改成处理中", row.status === "doing" && row.reply === "在查了，\n下一版修" && row.reply_by === "小王" && row.replied_at === iso(now));
check("改完回到原来的分页和筛选", page.status === 303 && page.location === "/feedback?view=open&kind=bug&ok=saved#f1");
now += 3600 * 1000;
await editor.post("/feedback/1/save", { status: "done", reply: "在查了，\n下一版修" });
row = stats.rows("SELECT * FROM feedback WHERE id = 1")[0];
check("只改状态、回复没变：回复人和时间不变", row.status === "done" && row.reply_by === "小王" && row.replied_at === iso(now - 3600 * 1000)
  && row.updated_at === iso(now));
page = await editor.post("/feedback/1/save", { status: "done", reply: "在查了，\n下一版修" });
check("什么都没改：没有改动", page.location.includes("ok=nochange"));
await editor.post("/feedback/1/save", { status: "done", reply: "" });
row = stats.rows("SELECT * FROM feedback WHERE id = 1")[0];
check("回复清空：去掉回复", row.reply === null && row.reply_by === null);

page = await editor.post("/feedback/2/save", { status: "duplicate", dup_of: "" });
check("标重复没写编号：说清楚", page.status === 400 && page.text.includes("和第几条重复"));
page = await editor.post("/feedback/2/save", { status: "duplicate", dup_of: "2" });
check("和自己重复：不行", page.status === 400 && page.text.includes("不能和自己重复"));
page = await editor.post("/feedback/2/save", { status: "duplicate", dup_of: "99" });
check("编号不存在：不行", page.status === 400 && page.text.includes("没有第 99 条"));
await editor.post("/feedback/2/save", { status: "duplicate", dup_of: "#1" });
row = stats.rows("SELECT * FROM feedback WHERE id = 2")[0];
check("标成和 #1 重复", row.status === "duplicate" && row.dup_of === 1);
page = await editor.get("/feedback?view=closed");
check("解决了的分页里有它，写着重复 #1", page.text.includes("重复 #1") && page.text.includes("想要导出战绩到表格"));
page = await editor.post("/feedback/2/save", { status: "maybe" });
check("状态不认识：不行", page.status === 400);
page = await editor.post("/feedback/3/save", { reply: "字".repeat(1001) });
check("回复太长：不行", page.status === 400 && page.text.includes("最多 1000 个字"));

page = await editor.post("/feedback/4/show", { back: "view=hidden" });
row = stats.rows("SELECT * FROM feedback WHERE id = 4")[0];
check("放出来：不藏了，记下看过没问题", row.hidden === 0 && row.kept === 1 && page.location.startsWith("/feedback?view=hidden&ok=shown"));
await editor.post("/feedback/5/hide", {});
check("藏起来", stats.rows("SELECT hidden FROM feedback WHERE id = 5")[0].hidden === 1);

page = await editor.get("/feedback?view=reported");
check("被举报的：只有有人举报、没藏、没点过没问题的（放出来过的 #4 不在）", page.text.includes("有人举报还没看的")
  && !page.text.includes("被举报的帖子") && !page.text.includes("录像没有声音") && page.text.includes('action="/feedback/7/show"'));
check("被举报的那条有\"没问题\"和\"藏起来\"两个按钮", page.text.includes(">没问题</button>") && page.text.includes('action="/feedback/7/hide"'));
page = await editor.post("/feedback/7/show", { back: "view=reported" });
row = stats.rows("SELECT * FROM feedback WHERE id = 7")[0];
check("点没问题：照样公开，记下看过，不再在被举报的里", row.hidden === 0 && row.kept === 1
  && page.location.startsWith("/feedback?view=reported&ok=shown"));
page = await editor.get("/feedback?view=reported");
check("被举报的空了：说一句举报不会自动藏", page.text.includes("被举报的 0") && page.text.includes("没有要看的举报"));

page = await editor.get("/feedback?view=all&q=导出");
check("搜索标题里的字", page.text.includes("想要导出战绩到表格") && !page.text.includes("录像没有声音"));
page = await editor.get("/feedback?view=all&q=%233");
check("按编号找（#3）", page.text.includes("设置页打不开") && !page.text.includes("录像没有声音"));
page = await editor.get("/feedback?view=all&kind=bug");
check("按类型筛", page.text.includes("录像没有声音") && !page.text.includes("想要导出战绩到表格"));

page = await editor.post("/feedback/1/delete", { back: "view=all" });
check("删掉：连同票", page.location === "/feedback?view=all&ok=deleted" && !stats.rows("SELECT id FROM feedback WHERE id = 1").length
  && !stats.rows("SELECT * FROM feedback_votes WHERE post = 1").length);
page = await editor.post("/feedback/1/delete", {});
check("删已经没有的：说清楚", page.status === 400 && page.text.includes("没有第 1 条"));
page = await editor.post("/feedback/2/save", { status: "open" }, { origin: "https://evil.example" });
check("别的网站提交的不收", page.status === 403);
page = await editor.get("/feedback/abc/save");
check("地址不对：404", page.status === 404);

// 没绑数据库（本机 wrangler dev 时可能）：说清楚，不崩
const bare = makeBrowser({ ...env, STATS: undefined }, () => now);
bare.jar.cookie = editor.jar.cookie;
page = await bare.get("/feedback");
check("没绑统计数据库：说清楚", page.status === 400 && page.text.includes("没有连上统计服务器的数据库"));
