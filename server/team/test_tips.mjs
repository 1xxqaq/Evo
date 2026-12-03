// 后台「网友启动项」页的测试（2026-12-04）。由 test.mjs 运行。
// 用 Node 自带的 SQLite 当方案分享的数据库（建表用 server/community/schema.sql）：
// 只读的能看、不能改；编辑能通过 / 不通过、转正 / 取消转正、藏 / 放、踩太多的放出来、拉黑投稿的人、删；
// 分页和数；玩家写的字原样显示（不当成网页代码）；开发者放的那几条不显示拉黑；改完回到原来的分页；别的网站提交的不收；没绑数据库时说清楚。

import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { hash, newToken, update } from "./auth.js";
import { DAY, FakeBucket, check, makeBrowser } from "./testkit.mjs";

class FakeD1 {
  constructor() {
    this.db = new DatabaseSync(":memory:");
    this.db.exec(readFileSync(new URL("../community/schema.sql", import.meta.url), "utf-8"));
  }
  prepare(sql) {
    const db = this.db;
    const make = (args) => ({
      bind: (...more) => make(more),
      exec() {
        const stmt = db.prepare(sql);
        if (/^\s*(INSERT|UPDATE|DELETE)/i.test(sql)) {
          const r = stmt.run(...args);
          return { results: [], meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid) } };
        }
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

const community = new FakeD1();
const env = { DATA: new FakeBucket(), PUBLIC: new FakeBucket(), COMMUNITY: community };
let now = Date.UTC(2026, 11, 4, 12, 0);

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

// 造几条：1 开发者放的、公开；2 待审，效果说明里有网页代码；3 公开、踩太多；投稿的人 A
const A = "a".repeat(32);
community.run("INSERT INTO authors (account_id, nickname, name_block, first_at, last_at) VALUES (?, '爱丽丝', '', 1, 1)", A);
const add = (id, account, args, effect, review, up, down) => community.run(
  "INSERT INTO tips (id, account_id, args, effect, review, up, down, evo_version, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, '0.8.2', ?, ?)",
  id, account, args, effect, review, up, down, now - DAY, now - DAY);
add(1, "evo", "-threads 12", "多线程优化", "approved", 5, 1);
add(2, A, "-preload", "<script>alert(1)</script>", "pending", 0, 0);
add(3, A, "-maxthreads 6", "防止 CPU 满载卡屏", "approved", 0, 12);

// ---------- 只读 ----------
const viewer = await join("看看", "viewer");
let page = await viewer.get("/tips");
check("只读的能打开网友启动项页，导航里有「网友启动项」", page.status === 200 && page.text.includes("<h1>网友启动项</h1>")
  && page.text.includes('href="/tips" aria-current="page"'));
check("默认是待审：第 2 条", page.text.includes("-preload") && !page.text.includes("-threads 12"));
check("分页上写着几条：待审 1、公开的 2、踩太多藏的 1", page.text.includes("待审 1") && page.text.includes("公开的 2") && page.text.includes("踩太多藏的 1"));
check("玩家写的网页代码原样显示，不会运行", !page.text.includes("<script>alert") && page.text.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
check("只读的没有改的按钮", !page.text.includes(">通过<") && !page.text.includes("确定删除"));
page = await viewer.post("/tips/2/approve", { back: "pending" });
check("只读的改不了", page.status === 403 && community.rows("SELECT review FROM tips WHERE id = 2")[0].review === "pending");

// ---------- 编辑 ----------
const editor = await join("小王", "editor");
page = await editor.get("/tips?view=approved");
check("公开的：按赞 − 踩排，开发者放的写着\"开发者放的\"、没有拉黑按钮", page.text.indexOf("-threads 12") < page.text.indexOf("-maxthreads 6")
  && page.text.includes("开发者放的") && (page.text.match(/拉黑投稿的人/g) || []).length === 1);
page = await editor.post("/tips/2/approve", { back: "pending" });
check("通过：回到原来的分页", community.rows("SELECT review FROM tips WHERE id = 2")[0].review === "approved"
  && page.status === 303 && page.location === "/tips?view=pending&ok=approve#t2");
await editor.post("/tips/2/reject", {});
check("不通过", community.rows("SELECT review FROM tips WHERE id = 2")[0].review === "rejected");
page = await editor.get("/tips?view=rejected");
check("没通过的分页里有它，能再通过", page.text.includes("-preload") && page.text.includes(">通过<"));
await editor.post("/tips/1/promote", { back: "approved" });
check("转正", community.rows("SELECT review FROM tips WHERE id = 1")[0].review === "promoted");
page = await editor.get("/tips?view=promoted");
check("转正了的分页里有它，按钮是取消转正", page.text.includes("-threads 12") && page.text.includes("取消转正"));
await editor.post("/tips/1/unpromote", {});
check("取消转正：回到公开", community.rows("SELECT review FROM tips WHERE id = 1")[0].review === "approved");
page = await editor.get("/tips?view=buried");
check("踩太多藏的：第 3 条，能\"踩多也显示\"", page.text.includes("-maxthreads 6") && page.text.includes("踩多也显示"));
await editor.post("/tips/3/show", { back: "buried" });
check("踩多也显示", community.rows("SELECT shown FROM tips WHERE id = 3")[0].shown === 1);
await editor.post("/tips/3/unshow", {});
await editor.post("/tips/3/hide", { back: "all" });
check("藏起来", community.rows("SELECT hidden FROM tips WHERE id = 3")[0].hidden === 1);
await editor.post("/tips/3/unhide", {});
page = await editor.post(`/tips/author/${A}/ban`, { back: "all" });
check("拉黑投稿的人：回到网友启动项页", community.rows("SELECT banned FROM authors WHERE account_id = ?", A)[0].banned === 1
  && page.location === "/tips?view=all&ok=ban");
page = await editor.get("/tips?view=all");
check("写着投稿的人被拉黑", page.text.includes("投稿的人被拉黑") && page.text.includes("取消拉黑投稿的人"));
await editor.post(`/tips/author/${A}/unban`, {});
page = await editor.post("/tips/3/delete", { back: "all" });
check("删掉", page.location === "/tips?view=all&ok=delete" && !community.rows("SELECT id FROM tips WHERE id = 3").length);
page = await editor.post("/tips/3/delete", {});
check("删已经没有的：说清楚", page.status === 400 && page.text.includes("已经没有了"));
page = await editor.post("/tips/1/hide", {}, { origin: "https://evil.example" });
check("别的网站提交的不收", page.status === 403);
page = await editor.post("/tips/1/explode", {});
check("没有的操作：404", page.status === 404);
page = await editor.get("/tips/1/approve");
check("用 GET 改：404", page.status === 404);

const bare = makeBrowser({ ...env, COMMUNITY: undefined }, () => now);
bare.jar.cookie = editor.jar.cookie;
page = await bare.get("/tips");
check("没绑方案的数据库：说清楚", page.status === 400 && page.text.includes("没有连上方案分享的数据库"));
