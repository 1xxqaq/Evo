// 反馈版（feedback.js）的测试：node server/stats/test_feedback.mjs（不用 wrangler、不联网）。
// 用 Node 自带的 SQLite 当 D1（建表用 feedback.sql）、假的 R2 存储桶、假的限速绑定、假的 Cloudflare 缓存，经 worker.js 走一遍：
// 发帖（整理文字、长度、敏感词 / 网址 / 联系方式、重复点、一台电脑一天几条、同一个 IP 一分钟几次、附日志）、列表（公开哪些项、
// 缓存和清缓存、没解决的和解决了的各取多少）、顶和取消、举报（只记下来、不自动藏，2026-12-04 改的；顶和举报按 IP 限速，
// IPv6 按 /64 算）、删自己的、格式不对的请求。

import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

// ---------- 假的 Cloudflare：缓存、D1、R2、限速 ----------

class FakeCache {
  constructor() { this.store = new Map(); this.hits = 0; }
  async match(req) {
    const r = this.store.get(req.url);
    if (r) this.hits += 1;
    return r ? new Response(r) : undefined;
  }
  async put(req, res) { this.store.set(req.url, await res.text()); }
  async delete(req) { return this.store.delete(req.url); }
}
const cache = new FakeCache();
globalThis.caches = { default: cache };

const worker = (await import("./worker.js")).default;
const fb = await import("./feedback.js");

class FakeD1 {
  constructor() {
    this.db = new DatabaseSync(":memory:");
    this.db.exec(readFileSync(new URL("./feedback.sql", import.meta.url), "utf-8"));
    this.queries = 0;
  }
  prepare(sql) {
    const d1 = this;
    const make = (args) => ({
      bind: (...more) => make(more),
      exec() {
        d1.queries += 1;
        const stmt = d1.db.prepare(sql);
        if (/^\s*(INSERT|UPDATE|DELETE)/i.test(sql) && !/RETURNING/i.test(sql)) {
          const r = stmt.run(...args);
          return { results: [], meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid) } };
        }
        return { results: stmt.all(...args).map((row) => ({ ...row })), meta: {} };
      },
      async all() { return this.exec(); },
      async run() { return this.exec(); },
      async first() { return this.exec().results[0] ?? null; },
    });
    return make([]);
  }
  async batch(list) {
    this.db.exec("BEGIN");
    try {
      const out = list.map((s) => s.exec());
      this.db.exec("COMMIT");
      return out;
    } catch (e) {
      this.db.exec("ROLLBACK");
      throw e;
    }
  }
  rows(sql, ...args) { return this.db.prepare(sql).all(...args).map((r) => ({ ...r })); }
  run(sql, ...args) { this.db.prepare(sql).run(...args); }
}

class FakeR2 {
  constructor(keys = []) { this.keys = new Set(keys); }
  async head(key) { return this.keys.has(key) ? { key } : null; }
}

class FakeLimiter {
  constructor(limit) { this.limit_ = limit; this.counts = new Map(); }
  async limit({ key }) {
    const n = (this.counts.get(key) ?? 0) + 1;
    this.counts.set(key, n);
    return { success: n <= this.limit_ };
  }
  reset() { this.counts.clear(); }
}

let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "✓" : "✗"} ${what}`);
  if (!ok) failed += 1;
}

const db = new FakeD1();
const postLimiter = new FakeLimiter(2);
const voteLimiter = new FakeLimiter(30);
const env = { DB: db, LOGS: new FakeR2(["K7Q2F9.zip"]), FEEDBACK_POST_LIMITER: postLimiter, FEEDBACK_VOTE_LIMITER: voteLimiter };
const dev = (n) => n.toString(16).padStart(32, "a");  // 第 n 台电脑的反馈编号
let ipN = 0;
const nextIp = () => `203.0.113.${(ipN += 1) % 250}`;

async function call(path, body, { ip = nextIp(), method = "POST", type = "application/json" } = {}) {
  const res = await worker.fetch(new Request(`https://stats.test${path}`, {
    method, headers: { "Content-Type": type, "CF-Connecting-IP": ip }, body: method === "POST" ? JSON.stringify(body) : undefined,
  }), env, {});
  return [res.status, JSON.parse(await res.text())];
}
const post = (body, opts) => call("/v1/feedback", { id: dev(1), kind: "bug", version: "0.7.6", ...body }, opts);
const list = async () => (await call("/v1/feedback", null, { method: "GET" }))[1].posts;

// ---------- 发帖 ----------
let [status, reply] = await post({ title: "  录像  没有声音 ", body: "打完一局\r\n\r\n\r\n\r\n录像是哑的​‮  " });
check(status === 200 && reply.ok && reply.post === 1 && reply.log === false, "发了一条，编号 1");
let row = db.rows("SELECT * FROM feedback WHERE id = 1")[0];
check(row.title === "录像 没有声音" && row.body === "打完一局\n\n录像是哑的", "标题去掉多余空格；内容换行统一、连着的空行只留一行、看不见的字符去掉");
check(row.votes === 1 && db.rows("SELECT * FROM feedback_votes").length === 1, "发帖人自己算一票");
check(row.author !== dev(1) && /^[0-9a-f]{64}$/.test(row.author), "存的是反馈编号的 SHA-256，不是编号本身");
check(!JSON.stringify(db.rows("SELECT * FROM feedback")).includes("203.0.113"), "没有存 IP 地址");
check(row.version === "0.7.6" && row.status === "open", "记了版本号，状态是待处理");

let posts = await list();
check(posts.length === 1 && posts[0].n === 1 && posts[0].title === "录像 没有声音" && posts[0].votes === 1, "列表里有它");
check(!("author" in posts[0]) && !("log_code" in posts[0]) && !("reports" in posts[0]) && !JSON.stringify(posts).includes(row.author),
      "列表里没有发帖人、日志短码、举报数");

// 长度、类型
[status, reply] = await post({ title: "卡顿" });
check(status === 400 && reply.error === "title_short", "标题少于 4 个字：title_short");
[status, reply] = await post({ title: "字".repeat(41) });
check(status === 400 && reply.error === "title_long", "标题超过 40 个字：title_long");
[status, reply] = await post({ title: "字".repeat(40), body: "字".repeat(1001) });
check(status === 400 && reply.error === "body_long", "内容超过 1000 个字：body_long");
[status, reply] = await post({ title: "😀".repeat(40) });
check(status === 200, "表情符号按一个字算（40 个能发）");
[status] = await post({ title: "随便写写看看", kind: "spam" });
check(status === 400, "类型不认识：400");
[status] = await post({ title: "随便写写看看", id: "not-an-id" });
check(status === 400, "反馈编号格式不对：400");

// 敏感词、网址、联系方式
const blockedCases = [
  ["傻 * 逼开发者", "words"], ["ｆｕｃｋ this bug", "words"], ["加我 www.example.com 领皮肤", "link"], ["去 https://x.top 看", "link"],
  ["有问题加 QQ群：12345678", "contact"], ["我的电话 1381234 5678", "contact"], ["联系 13812345678", "contact"],
];
for (const [text, reason] of blockedCases) {
  [status, reply] = await post({ title: "这条不能发啊", body: text });
  check(status === 422 && reply.error === "blocked" && reply.reason === reason, `挡住"${text}"：${reason}`);
}
const okCases = ["官网 evotracker.cn 上写的", "分辨率 1920x1080，CPU 是 Intel 12400F", "看了 github.com 上的源码", "版本 0.7.6 伤害 3200",
                 "手机上的小程序看不到", "你妈妈都不用这么卡吧"];
check(okCases.every((t) => fb.blocked(t) === null) === false, "（自检）上面那几句里有一句会被挡");
check(okCases.slice(0, 5).every((t) => fb.blocked(t) === null), "正常的话不挡：自己的网站、分辨率、型号、版本号、手机");
check(fb.blocked("你妈妈都不用这么卡吧") === "words", "（记下：带\"你妈\"的一律挡，宁可错挡）");

// 同一个标题点了两次
const before = db.rows("SELECT COUNT(*) AS n FROM feedback")[0].n;
[status, reply] = await post({ title: "录像 没有声音" });
check(status === 200 && reply.ok && reply.post === 1 && reply.again === true, "同一台电脑一天内发一样的标题：回原来那条");
check(db.rows("SELECT COUNT(*) AS n FROM feedback")[0].n === before, "没有多一条");

// 一台电脑一天最多 5 条（前面已经发了 2 条）
for (let i = 3; i <= 5; i += 1) {
  [status, reply] = await post({ title: `第 ${i} 条反馈` });
  check(status === 200 && reply.ok, `第 ${i} 条能发`);
}
[status, reply] = await post({ title: "第 6 条反馈" });
check(status === 429 && reply.error === "daily", "第 6 条：daily");
[status, reply] = await post({ id: dev(2), title: "别的电脑照样能发" });
check(status === 200 && reply.ok, "别的电脑照样能发");

// 同一个 IP 一分钟最多 2 次
postLimiter.reset();
const ip = "198.51.100.9";
await post({ id: dev(3), title: "同一个 IP 一" }, { ip });
await post({ id: dev(4), title: "同一个 IP 二" }, { ip });
[status, reply] = await post({ id: dev(5), title: "同一个 IP 三" }, { ip });
check(status === 429 && reply.error === "too_many", "同一个 IP 一分钟第 3 次：too_many");

// 附日志
[status, reply] = await post({ id: dev(6), title: "附了日志的反馈", log: "K7Q2F9" });
const withLog = reply.post;
check(status === 200 && reply.log === true && db.rows("SELECT log_code FROM feedback WHERE id = ?", withLog)[0].log_code === "K7Q2F9",
      "附了日志：存下短码");
[status, reply] = await post({ id: dev(6), title: "短码不存在的反馈", log: "ABCDEF" });
check(status === 200 && reply.log === false && db.rows("SELECT log_code FROM feedback WHERE id = ?", reply.post)[0].log_code === null,
      "短码在存储桶里没有：照发，不带短码");
[status] = await post({ id: dev(6), title: "短码格式不对的", log: "k7q2f9!" });
check(status === 400, "短码格式不对：400");
check(!JSON.stringify(await list()).includes("K7Q2F9"), "列表里没有短码");
// 选填的 QQ 号（2026-11-30 用户要的）：存下，不公开；格式不对不收
[status, reply] = await post({ id: dev(8), title: "留了 QQ 的反馈", contact: " 123456789 " });
const withQQ = reply.post;
check(status === 200 && db.rows("SELECT contact FROM feedback WHERE id = ?", withQQ)[0].contact === "123456789", "留了 QQ 号：去掉空格存下");
check(!JSON.stringify(await list()).includes("123456789"), "列表里没有 QQ 号");
[status, reply] = await post({ id: dev(8), title: "QQ 号以 0 开头的", contact: "0123456" });
check(status === 400 && reply.error === "contact_bad", "QQ 号以 0 开头：contact_bad");
[status, reply] = await post({ id: dev(8), title: "QQ 号写了字的", contact: "qq123456" });
check(status === 400 && reply.error === "contact_bad", "QQ 号里有字母：contact_bad");
[status, reply] = await post({ id: dev(8), title: "QQ 号太长的", contact: "1234567890123" });
check(status === 400 && reply.error === "contact_bad", "QQ 号超过 12 位：contact_bad");
[status, reply] = await post({ id: dev(8), title: "QQ 号空着的", contact: "" });
check(status === 200 && db.rows("SELECT contact FROM feedback WHERE id = ?", reply.post)[0].contact === null, "QQ 号空着：不存");
[status, reply] = await post({ id: dev(7), title: "版本号乱写的", version: "<script>" });
check(status === 200 && db.rows("SELECT version FROM feedback WHERE id = ?", reply.post)[0].version === null, "版本号格式不对：不存");

// ---------- 缓存 ----------
const q0 = db.queries;
const hits0 = cache.hits;
await list();
await list();
check(db.queries === q0 + 2 && cache.hits === hits0 + 1, "第二次打开列表走缓存，不查数据库");

// ---------- 顶 ----------
const vote = (who, n, on, opts) => call("/v1/feedback/vote", { id: dev(who), post: n, ...(on === undefined ? {} : { on }) }, opts);
[status, reply] = await vote(2, 1);
check(status === 200 && reply.votes === 2 && reply.on === true, "别的电脑顶：2 票");
check((await list()).find((p) => p.n === 1).votes === 2, "顶了以后清掉缓存，列表马上是 2 票");
[, reply] = await vote(2, 1, true);
check(reply.votes === 2, "同一台电脑再顶：还是 2 票");
[, reply] = await vote(2, 1, false);
check(reply.votes === 1 && reply.on === false, "取消：1 票");
[, reply] = await vote(2, 1, false);
check(reply.votes === 1, "再取消：还是 1 票");
[status, reply] = await vote(2, 999);
check(status === 404 && reply.error === "gone", "没有这一条：gone");
check(db.rows("SELECT COUNT(*) AS n FROM feedback_votes WHERE post = 999")[0].n === 0, "没有留下空的票");
[status] = await vote(2, 1, "yes");
check(status === 400, "on 不是 true / false：400");

// ---------- 举报 ----------
const rep = (who, n) => call("/v1/feedback/report", { id: dev(who), post: n });
await rep(10, 2);
await rep(10, 2);
await rep(11, 2);
check(db.rows("SELECT reports, hidden FROM feedback WHERE id = 2")[0].reports === 2, "同一台电脑举报两次算一次");
check((await list()).some((p) => p.n === 2), "2 个人举报：还在");
await rep(12, 2);
check(db.rows("SELECT hidden, reports FROM feedback WHERE id = 2")[0].hidden === 0 && (await list()).some((p) => p.n === 2),
      "3 个人举报：不自动藏（2026-12-04 改的），还在列表里");
for (let who = 100; who < 150; who += 1) await rep(who, 2);  // 一个人编 50 个反馈编号举报
check(db.rows("SELECT hidden, reports FROM feedback WHERE id = 2")[0].hidden === 0 && db.rows("SELECT reports FROM feedback WHERE id = 2")[0].reports === 53,
      "换 50 个编号举报：照样不藏，举报数照记（后台「被举报的」里等人看）");
db.run("UPDATE feedback SET hidden = 1 WHERE id = 2");  // 后台藏起来了
cache.store.clear();  // 后台改的不清这边的缓存，这里直接清掉
check(!(await list()).some((p) => p.n === 2), "后台藏起来的不在列表里");
[status] = await vote(13, 2);
check(status === 404, "藏起来的不能顶");
db.run("UPDATE feedback SET kept = 1 WHERE id = 3");
for (const who of [20, 21, 22, 23]) await rep(who, 3);
check(db.rows("SELECT hidden, reports FROM feedback WHERE id = 3")[0].hidden === 0, "后台点过\"没问题\"的：4 个人举报也不藏");
voteLimiter.reset();
const v6 = [];  // 顶和举报按 IP 限速：同一段 IPv6（/64）里换地址也算同一个 IP
for (let i = 1; i <= 31; i += 1) v6.push((await call("/v1/feedback/report", { id: dev(300 + i), post: 3 }, { ip: `2408:8207:1:2::${i.toString(16)}` }))[0]);
check(v6.slice(0, 30).every((s) => s === 200) && v6[30] === 429, "同一段 IPv6 换着地址举报：第 31 次 429");
check((await call("/v1/feedback/report", { id: dev(400), post: 3 }, { ip: "2408:8207:1:3::1" }))[0] === 200, "另一段 /64：不受影响");
voteLimiter.reset();
[status, reply] = await rep(10, 999);
check(status === 404 && reply.error === "gone", "举报不存在的：gone");

// ---------- 删自己的 ----------
const del = (who, n) => call("/v1/feedback/delete", { id: dev(who), post: n });
[status, reply] = await del(2, 1);
check(status === 403 && reply.error === "not_yours", "删别人的：not_yours");
await vote(30, 1);
[status, reply] = await del(1, 1);
check(status === 200 && reply.ok && !db.rows("SELECT id FROM feedback WHERE id = 1").length, "删自己的：删掉了");
check(!db.rows("SELECT * FROM feedback_votes WHERE post = 1").length, "它的票也删掉了");
check(!(await list()).some((p) => p.n === 1), "列表里马上没有了");
[status, reply] = await del(1, 1);
check(status === 200 && reply.ok, "再删一次：已经没有了，照样回 ok");

// ---------- 没解决的、解决了的 ----------
db.run("UPDATE feedback SET status = 'done', reply = '0.7.7 修好了', reply_by = '黄指导', replied_at = '2026-11-30T12:00:00Z' WHERE id = 3");
db.run("UPDATE feedback SET status = 'duplicate', dup_of = 3 WHERE id = 4");
cache.store.clear();  // 后台改的不清这边的缓存（最慢 CACHE_SECONDS 秒后看到），这里直接清掉
posts = await list();
const done = posts.find((p) => p.n === 3);
const dup = posts.find((p) => p.n === 4);
check(done.status === "done" && done.reply === "0.7.7 修好了" && done.reply_by === "黄指导", "已解决的带着回复和回复人");
check(dup.status === "duplicate" && dup.dup === 3, "重复的写着和第几条重复");
check(posts.every((p, i) => i === 0 || posts[i - 1].n > p.n), "从新到旧");
const stamp = "2026-11-01T00:00:00Z";
for (let i = 0; i < fb.MAX_OPEN + 5; i += 1) {
  db.run("INSERT INTO feedback (kind, title, author, created_at) VALUES ('idea', ?, 'x', ?)", `想要的功能 ${i}`, stamp);
}
for (let i = 0; i < fb.MAX_CLOSED + 5; i += 1) {
  db.run("INSERT INTO feedback (kind, title, author, created_at, status) VALUES ('idea', ?, 'x', ?, 'done')", `做好了 ${i}`, stamp);
}
await call("/v1/feedback/vote", { id: dev(40), post: 3 });  // 清一下缓存
posts = await list();
check(posts.filter((p) => ["open", "doing"].includes(p.status)).length === fb.MAX_OPEN, `没解决的最多 ${fb.MAX_OPEN} 条`);
check(posts.filter((p) => !["open", "doing"].includes(p.status)).length === fb.MAX_CLOSED, `解决了的只要最近 ${fb.MAX_CLOSED} 条`);

// ---------- 格式不对的请求 ----------
[status] = await call("/v1/feedback/vote", null, { method: "GET" });
check(status === 405, "GET 顶的地址：405");
[status] = await call("/v1/feedback/nothing", {});
check(status === 404, "不认识的地址：404");
[status] = await call("/v1/feedback", { id: dev(1) }, { type: "text/plain" });
check(status === 400, "不是 JSON：400");
const res = await worker.fetch(new Request("https://stats.test/v1/feedback", {
  method: "POST", headers: { "Content-Type": "application/json" }, body: "{not json",
}), env, {});
check(res.status === 400, "JSON 写坏了：400");

// 一天所有人加起来最多 300 条
db.run("DELETE FROM feedback");
for (let i = 0; i < fb.DAILY_TOTAL; i += 1) {
  db.run("INSERT INTO feedback (kind, title, author, created_at) VALUES ('idea', ?, ?, ?)", `刷屏 ${i}`, `a${i}`, new Date().toISOString());
}
postLimiter.reset();
[status, reply] = await post({ id: dev(50), title: "今天第 301 条" });
check(status === 429 && reply.error === "busy", "一天第 301 条：busy");

console.log(failed ? `\n${failed} 项没通过` : "\n全部通过");
process.exit(failed ? 1 : 0);
