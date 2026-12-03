// 后台「方案」页的测试（2026-12-02）。由 test.mjs 运行。
// 用 Node 自带的 SQLite 当方案分享的数据库（建表用 server/community/schema.sql）：
// 只读的能看、不能改；编辑能审名字（通过 / 不通过）、藏起来 / 放出来、踩太多的放出来、删、拉黑作者、藏昵称；
// 分页和数；玩家写的字原样显示（不当成网页代码）；改完回到原来的分页；别的网站提交的不收；没绑数据库时说清楚。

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
let now = Date.UTC(2026, 11, 2, 12, 0);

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

// 造几份：1 署名、名字待审；2 匿名、没写名字、踩太多；3 名字里有网页代码；作者 a、b
const A = "a".repeat(32), B = "b".repeat(32);
community.run("INSERT INTO authors (account_id, nickname, name_block, first_at, last_at) VALUES (?, '爱丽丝', '', 1, 1), (?, '12345678', 'email_prefix', 1, 1)", A, B);
const add = (id, account, signed, name, state, up, down, command) => community.run(
  "INSERT INTO presets (id, account_id, signed, name, name_state, items, command, up, down, evo_version, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '0.8.2', ?, ?)",
  id, account, signed, name, state, JSON.stringify([{ id: "novid", values: {}, args: command }]), command, up, down, now - DAY, now - DAY);
add(1, A, 1, "低配省帧", "pending", 3, 0, "-novid");
add(2, B, 0, "", "none", 0, 12, "+cl_showfps 1");
add(3, A, 0, "<script>alert(1)</script>", "pending", 0, 0, "+fps_max 144");

// ---------- 只读 ----------
const viewer = await join("看看", "viewer");
let page = await viewer.get("/presets");
check("只读的能打开方案页，导航里有「方案」", page.status === 200 && page.text.includes("<h1>方案</h1>")
  && page.text.includes('href="/presets" aria-current="page"'));
check("默认是名字待审：两份（1、3），写着玩家写的名字和大家看到的名字", page.text.includes("低配省帧") && page.text.includes("爱丽丝 的方案")
  && page.text.includes("#3") && !page.text.includes("+cl_showfps 1"));
check("分页上写着几份：名字待审 2、踩太多藏的 1", page.text.includes("名字待审 2") && page.text.includes("踩太多藏的 1"));
check("玩家写的网页代码原样显示，不会运行", !page.text.includes("<script>alert") && page.text.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
check("只读的没有改的按钮", !page.text.includes("名字通过") && !page.text.includes("确定删除"));
page = await viewer.post("/presets/1/approve", { back: "pending" });
check("只读的改不了", page.status === 403 && community.rows("SELECT name_state FROM presets WHERE id = 1")[0].name_state === "pending");

// ---------- 编辑 ----------
const editor = await join("小王", "editor");
page = await editor.get("/presets?view=buried");
check("踩太多藏的：有第 2 份，写着匿名、昵称不能公开的原因", page.text.includes("+cl_showfps 1") && page.text.includes("匿名")
  && page.text.includes("email_prefix") && page.text.includes("踩多也显示"));
page = await editor.post("/presets/1/approve", { back: "pending" });
check("名字通过：回到原来的分页", community.rows("SELECT name_state FROM presets WHERE id = 1")[0].name_state === "approved"
  && page.status === 303 && page.location === "/presets?view=pending&ok=approve#p1");
await editor.post("/presets/3/reject", { back: "pending" });
check("名字不通过", community.rows("SELECT name_state FROM presets WHERE id = 3")[0].name_state === "rejected");
page = await editor.get("/presets");
check("都审完了：名字待审 0", page.text.includes("名字待审 0") && page.text.includes("没有等审核的方案名"));
page = await editor.post("/presets/2/approve", {});
check("没写名字的不能通过：说清楚", page.status === 400 && page.text.includes("没有名字"));
await editor.post("/presets/2/show", { back: "buried" });
check("踩多也显示", community.rows("SELECT shown FROM presets WHERE id = 2")[0].shown === 1);
page = await editor.get("/presets?view=buried");
check("放出来以后不在\"踩太多藏的\"里", !page.text.includes("+cl_showfps 1"));
await editor.post("/presets/2/unshow", {});
await editor.post("/presets/1/hide", { back: "all" });
check("藏起来", community.rows("SELECT hidden FROM presets WHERE id = 1")[0].hidden === 1);
page = await editor.get("/presets?view=hidden");
check("藏起来的分页里有它，按钮是放出来", page.text.includes("低配省帧") && page.text.includes("放出来"));
await editor.post("/presets/1/unhide", {});
check("放出来", community.rows("SELECT hidden FROM presets WHERE id = 1")[0].hidden === 0);
await editor.post(`/presets/author/${A}/ban`, { back: "all" });
check("拉黑作者", community.rows("SELECT banned FROM authors WHERE account_id = ?", A)[0].banned === 1);
page = await editor.get("/presets?view=banned");
check("拉黑的人分享的：两份，写着作者被拉黑", page.text.includes("拉黑的人分享的 2") && page.text.includes("作者被拉黑") && page.text.includes("取消拉黑作者"));
await editor.post(`/presets/author/${A}/unban`, {});
await editor.post(`/presets/author/${A}/hidename`, {});
check("藏作者的昵称", community.rows("SELECT name_hidden FROM authors WHERE account_id = ?", A)[0].name_hidden === 1);
page = await editor.post(`/presets/author/${"c".repeat(32)}/ban`, {});
check("没有这个作者：说清楚", page.status === 400 && page.text.includes("没有这个作者"));
page = await editor.post("/presets/3/delete", { back: "all" });
check("删掉", page.location === "/presets?view=all&ok=delete" && !community.rows("SELECT id FROM presets WHERE id = 3").length);
page = await editor.post("/presets/3/delete", {});
check("删已经没有的：说清楚", page.status === 400 && page.text.includes("已经没有了"));
page = await editor.post("/presets/1/hide", {}, { origin: "https://evil.example" });
check("别的网站提交的不收", page.status === 403);
page = await editor.post("/presets/1/explode", {});
check("没有的操作：404", page.status === 404);
page = await editor.get("/presets/1/approve");
check("用 GET 改：404", page.status === 404);

// 没绑数据库（本机 wrangler dev 时可能）：说清楚，不崩
const bare = makeBrowser({ ...env, COMMUNITY: undefined }, () => now);
bare.jar.cookie = editor.jar.cookie;
page = await bare.get("/presets");
check("没绑方案的数据库：说清楚", page.status === 400 && page.text.includes("没有连上方案分享的数据库"));
