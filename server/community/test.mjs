// 启动项方案分享（community.js）的测试：node server/community/test.mjs（不用 wrangler、不联网）。
// 用 Node 自带的 SQLite 当 D1（建表用 schema.sql）、假的限速、假的 Cloudflare 缓存、假的账户服务器：
// 认人、白名单（认不得的项、选一个的组、数字范围、自己加的不收）、方案名（长度、词表、先审后发）、署名（昵称不能公开时不让署名、后台藏昵称）、
// 每人最多几份、重复、列表（最热 / 最新、缓存）、赞踩（一人一票、改、取消、不能投自己的、踩多了自动藏、后台放出来）、
// 删自己的、拉黑、注销时全删（能重复调、别人的票数跟着改）、后台的分页和数。

import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

class FakeCache {
  constructor() { this.store = new Map(); }
  async match(req) { const r = this.store.get(req.url); return r ? new Response(r.body, { headers: r.headers }) : undefined; }
  async put(req, res) { this.store.set(req.url, { body: await res.text(), headers: Object.fromEntries(res.headers) }); }
  clear() { this.store.clear(); }
}
const cache = new FakeCache();
globalThis.caches = { default: cache };

const c = await import("./community.js");
const { OPTIONS } = await import("./options.js");

class FakeD1 {
  constructor() {
    this.db = new DatabaseSync(":memory:");
    this.db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf-8"));
  }
  prepare(sql) {
    const d1 = this;
    const make = (args) => ({
      bind: (...more) => make(more),
      exec() {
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
  one(sql, ...args) { return this.db.prepare(sql).get(...args); }
  run(sql, ...args) { this.db.prepare(sql).run(...args); }
}

class FakeLimiter {
  constructor(limit) { this.limit_ = limit; this.counts = new Map(); }
  async limit({ key }) {
    const n = (this.counts.get(key) ?? 0) + 1;
    this.counts.set(key, n);
    return { success: n <= this.limit_ };
  }
}

const hex = (n) => [...crypto.getRandomValues(new Uint8Array(n))].map((b) => b.toString(16).padStart(2, "0")).join("");

// 假的账户服务器：钥匙 → 账户；记下收到的 IP
class FakeAccount {
  constructor() { this.tokens = new Map(); this.accounts = new Map(); this.ips = []; this.down = false; }
  add(email, nickname) {
    const id = hex(16);
    this.accounts.set(email, { id, email, nickname });
    const token = hex(20);
    this.tokens.set(token, email);
    return { id, token };
  }
  async fetch(request) {
    this.ips.push(request.headers.get("CF-Connecting-IP"));
    if (this.down) return new Response("{}", { status: 502 });
    const auth = /^Bearer (\S+)$/.exec(request.headers.get("Authorization") || "");
    const email = auth && this.tokens.get(auth[1]);
    return email ? new Response(JSON.stringify({ ok: true, account: this.accounts.get(email) }))
      : new Response(JSON.stringify({ ok: false, error: "signed_out" }), { status: 401 });
  }
}

let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "✓" : "✗"} ${what}`);
  if (!ok) failed += 1;
}

const DB = new FakeD1();
const ACCOUNT = new FakeAccount();
const env = { DB, ACCOUNT, WRITE_LIMITER: new FakeLimiter(1000) };

async function call(path, { method = "GET", token, body, headers = {}, environment = env } = {}) {
  const res = await c.handle(new Request("https://community.test" + path, {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), "CF-Connecting-IP": "203.0.113.9", "X-Evo-Version": "0.8.2", ...headers },
  }), environment);
  return { status: res.status, json: await res.json(), headers: res.headers };
}
const share = (token, body) => call("/v1/presets", { method: "POST", token, body });
const voteOn = (token, id, value) => call(`/v1/presets/${id}/vote`, { method: "POST", token, body: { value } });
const list = async (sort = "hot") => { cache.clear(); return (await call(`/v1/presets?sort=${sort}`)).json.presets; };

const alice = ACCOUNT.add("alice@example.com", "爱丽丝");
const bob = ACCOUNT.add("12345678@qq.com", "12345678");   // 昵称就是 QQ 号：不能署名
const carol = ACCOUNT.add("carol@example.com", "卡萝");

// ---------- 认人 ----------
check((await call("/v1/my")).status === 401, "没带钥匙：401");
check((await call("/v1/my", { token: "notarealtokenatall" })).status === 401, "钥匙不对：401");
const my0 = await call("/v1/my", { token: alice.token });
check(my0.status === 200 && my0.json.account.nickname === "爱丽丝" && my0.json.presets.length === 0
  && my0.json.limits.per_account === c.MAX_PER_ACCOUNT && my0.json.limits.name_max === c.NAME_MAX, "钥匙对：看得到我的（还没分享过）");
check(ACCOUNT.ips.at(-1) === "203.0.113.9", "问账户服务器时带上了玩家的 IP");
check(!JSON.stringify(DB.db.prepare("SELECT * FROM authors").all()).includes("example.com"), "不存邮箱");
ACCOUNT.down = true;
check((await call("/v1/my", { token: alice.token })).status === 503, "账户服务器出错：503（不当作没登录）");
ACCOUNT.down = false;
check((await call("/v1/nothing")).status === 404, "没有的路径：404");

// ---------- 白名单 ----------
const fps = (n) => ({ id: "fps_cap", values: { fps: n } });
check(c.parseItems([fps(144), { id: "novid" }])?.map((i) => i.args).join(" ") === "+fps_max 144 -novid", "整理：填好数字的参数");
check(c.parseItems([{ id: "novid" }, fps(144)])?.[0].id === "fps_cap", "整理：按页面上的顺序排");
check(c.parseItems([{ id: "evil", values: {} }]) === null, "认不得的项：不收");
check(c.parseItems([{ id: "novid" }, { id: "novid" }]) === null, "同一项两次：不收");
check(c.parseItems([fps(144), { id: "fps_uncap" }]) === null, "\"选一个\"的组选了两个：不收");
check(c.parseItems([fps(29)]) === null && c.parseItems([fps(1001)]) === null && c.parseItems([fps(144.5)]) === null
  && c.parseItems([fps("144")]) === null, "数字超出范围、不是整数：不收");
check(c.parseItems([{ id: "fps_cap" }]) === null && c.parseItems([{ id: "novid", values: { x: 1 } }]) === null, "少给、多给数字：不收");
check(c.parseItems([]) === null && c.parseItems("novid") === null, "空的、格式不对：不收");
check(OPTIONS.length >= 10 && OPTIONS.every((o) => o.id && o.args), "清单（options.js）读得到");

const bad = await share(alice.token, { name: "", signed: false, items: [{ id: "novid" }, { id: "custom", args: "+exec ad.cfg" }] });
check(bad.status === 400 && bad.json.error === "bad_items", "带了清单外的参数（比如自己加的）：整份不收");

// ---------- 分享 ----------
const s1 = await share(alice.token, { name: "低配笔记本省帧", signed: true, items: [fps(144), { id: "novid" }, { id: "fullscreen" }] });
check(s1.status === 200 && s1.json.preset.command === "+fps_max 144 -fullscreen -novid", "分享一份：服务器自己拼命令（按页面顺序）");
const p1 = s1.json.preset;
check(p1.name === "低配笔记本省帧" && p1.name_state === "pending" && p1.title === "爱丽丝 的方案" && p1.author === "爱丽丝",
  "方案名先审后发：先显示\"昵称 的方案\"");
check(DB.one("SELECT evo_version FROM presets WHERE id = ?", p1.id).evo_version === "0.8.2", "记下 Evo 版本");
check((await share(alice.token, { name: "1234567890123", signed: false, items: [{ id: "novid" }] })).json.error === "name_long",
  `方案名超过 ${c.NAME_MAX} 个字：不收`);
const dirty = await share(alice.token, { name: "加群 12345678", signed: false, items: [{ id: "novid" }] });
check(dirty.status === 422 && dirty.json.error === "blocked" && dirty.json.reason === "contact", "方案名过不了词表：422，说原因");
const sb = await share(bob.token, { name: "", signed: true, items: [{ id: "novid" }] });
check(sb.status === 422 && sb.json.error === "name_not_allowed" && sb.json.reason === "email_prefix", "昵称是 QQ 号：不让署名");
const s2 = await share(bob.token, { name: "", signed: false, items: [{ id: "novid" }, { id: "voice_zh" }] });
const p2 = s2.json.preset;
check(s2.status === 200 && p2.title === `方案 #${p2.id}` && p2.author === null && p2.name_state === "none", "匿名、没写名字：\"方案 #编号\"");
check((await share(bob.token, { name: "", signed: false, items: [{ id: "voice_zh" }, { id: "novid" }] })).json.error === "duplicate",
  "和自己分享过的一样：不收");
for (const n of [100, 120, 165, 200]) await share(carol.token, { name: "", signed: false, items: [fps(n)] });
const five = await share(carol.token, { name: "", signed: false, items: [fps(240)] });
const six = await share(carol.token, { name: "", signed: false, items: [fps(300)] });
check(five.status === 200 && six.status === 409 && six.json.error === "too_many" && six.json.max === c.MAX_PER_ACCOUNT,
  `每人最多 ${c.MAX_PER_ACCOUNT} 份`);
check((await share(null, { name: "", signed: false, items: [{ id: "novid" }] })).status === 401, "没登录不能分享");
const tight = { ...env, WRITE_LIMITER: new FakeLimiter(0) };
check((await call("/v1/presets", { method: "POST", token: alice.token, body: { name: "", items: [{ id: "forcenovsync" }] },
  environment: tight })).status !== 200, "限速（或认不得的项）：不收");
check((await call("/v1/presets", { method: "POST", token: alice.token, body: { name: "", items: [{ id: "showfps" }] },
  environment: tight })).json.error === "too_fast", "一分钟里太多次：429 too_fast");

// ---------- 列表 ----------
let all = await list();
check(all.length === 7 && all.every((p) => p.command && Array.isArray(p.items) && "up" in p && "down" in p), "列表：公开的方案都在");
check(!JSON.stringify(all).includes("低配笔记本省帧"), "列表：没审过的名字不出现");
check(!JSON.stringify(all).includes(alice.id) && !JSON.stringify(all).includes("account"), "列表：没有账户编号");
const first = await call("/v1/presets?sort=new");
check(first.headers.get("Cache-Control") === `public, max-age=${c.CACHE_SECONDS}`, `列表缓存 ${c.CACHE_SECONDS} 秒`);
await share(alice.token, { name: "", signed: false, items: [{ id: "showpos" }] });
check((await call("/v1/presets?sort=new")).json.presets.length === 7, "缓存期间同一个网址回原来的");
all = await list("new");
check(all.length === 8 && all[0].command === "+cl_showpos 1", "最新：新的在前");

// ---------- 赞踩 ----------
const v1 = await voteOn(bob.token, p1.id, 1);
check(v1.status === 200 && v1.json.up === 1 && v1.json.down === 0 && v1.json.value === 1, "赞：人数 +1");
check((await voteOn(bob.token, p1.id, 1)).json.up === 1, "再赞一次：还是 1（一人一票）");
const v2 = await voteOn(bob.token, p1.id, -1);
check(v2.json.up === 0 && v2.json.down === 1, "改成踩：赞 −1、踩 +1");
const v3 = await voteOn(bob.token, p1.id, 0);
check(v3.json.up === 0 && v3.json.down === 0, "取消：都回到 0");
check((await voteOn(alice.token, p1.id, 1)).json.error === "own", "不能投自己的");
check((await voteOn(bob.token, 99999, 1)).status === 404, "没有的方案：404");
check((await voteOn(bob.token, p1.id, 2)).json.error === "bad_request", "只能是 1、-1、0");
check((await voteOn(null, p1.id, 1)).status === 401, "没登录不能投");
await voteOn(bob.token, p1.id, 1);
await voteOn(carol.token, p1.id, 1);
const hot = await list("hot");
check(hot[0].id === p1.id && hot[0].up === 2, "最热：赞多的在前");
const mine = (await call("/v1/my", { token: bob.token })).json;
check(mine.votes[p1.id] === 1 && mine.presets.length === 1, "我的：记着我投过什么、我分享的");

// 踩多了自动藏起来
const voters = Array.from({ length: c.HIDE_MARGIN }, (_, i) => ACCOUNT.add(`v${i}@example.com`, `路人${i}`));
for (const v of voters.slice(0, c.HIDE_MARGIN - 1)) await voteOn(v.token, p2.id, -1);
check((await list()).some((p) => p.id === p2.id), `踩比赞多 ${c.HIDE_MARGIN - 1} 个：还在列表里`);
await voteOn(voters.at(-1).token, p2.id, -1);
check(!(await list()).some((p) => p.id === p2.id), `踩比赞多 ${c.HIDE_MARGIN} 个：自动藏起来`);
const bobMine = (await call("/v1/my", { token: bob.token })).json.presets[0];
check(bobMine.id === p2.id && bobMine.state === "buried", "作者自己还看得到，写着踩太多藏起来了");
check((await voteOn(carol.token, p2.id, 1)).status === 200, "藏起来的还能投（列表有缓存，别人手上可能还有）");
check((await c.adminCounts(env)).buried === 0, "赞了一个：差 9 个，又不算藏了");
await voteOn(carol.token, p2.id, -1);
check((await c.adminCounts(env)).buried === 1, "后台：自动藏的有 1 份");
await c.setShown(env, p2.id, true);
check((await list()).some((p) => p.id === p2.id) && (await c.adminCounts(env)).buried === 0, "后台放出来：踩多也不藏了");

// ---------- 后台 ----------
const counts = await c.adminCounts(env);
check(counts.pending === 1 && counts.all === 8, "后台：等审核的名字 1 份、全部 8 份");
const pending = await c.adminList(env, "pending");
check(pending.length === 1 && pending[0].name === "低配笔记本省帧" && pending[0].account_id === alice.id && pending[0].nickname === "爱丽丝",
  "后台：等审核的列出名字、是谁");
await c.setNameState(env, p1.id, "approved");
check((await list()).find((p) => p.id === p1.id)?.title === "低配笔记本省帧", "审核通过：显示玩家写的名字");
await c.setNameState(env, p1.id, "rejected");
check((await list()).find((p) => p.id === p1.id)?.title === "爱丽丝 的方案", "没通过：照样显示自动起的名字");
check(!(await c.setNameState(env, p2.id, "approved")), "没写名字的不能\"通过\"");
await c.setNameHidden(env, alice.id, true);
const hiddenName = (await list()).find((p) => p.id === p1.id);
check(hiddenName.author === null && hiddenName.title === `方案 #${p1.id}`, "后台藏昵称：署名的也显示成匿名");
await c.setNameHidden(env, alice.id, false);
await c.setHidden(env, p1.id, true);
check(!(await list()).some((p) => p.id === p1.id) && (await voteOn(bob.token, p1.id, 1)).status === 404, "后台藏起来：列表里没有、不能投");
check((await call("/v1/my", { token: alice.token })).json.presets.find((p) => p.id === p1.id).state === "hidden", "作者看得到被藏了");
await c.setHidden(env, p1.id, false);
await c.setBanned(env, carol.id, true);
check(!(await list()).some((p) => p.command === "+fps_max 100"), "拉黑：他分享的都不显示");
check((await share(carol.token, { name: "", items: [{ id: "showfps" }] })).json.error !== undefined, "拉黑：不能再分享");
check((await c.adminList(env, "banned")).length === 5, "后台：拉黑的人分享的那几份列得出来");
await c.setBanned(env, carol.id, false);

// ---------- 删 ----------
const sb2 = await share(bob.token, { name: "", signed: false, items: [{ id: "showfps" }] });
check((await call(`/v1/presets/${sb2.json.preset.id}`, { method: "DELETE", token: alice.token })).json.error === "not_yours", "不能删别人的");
const del = await call(`/v1/presets/${sb2.json.preset.id}`, { method: "DELETE", token: bob.token });
check(del.status === 200 && !DB.one("SELECT id FROM presets WHERE id = ?", sb2.json.preset.id), "删自己的");
check((await call(`/v1/presets/${sb2.json.preset.id}`, { method: "DELETE", token: bob.token })).status === 404, "删过了再删：404");

// ---------- 注销 ----------
await voteOn(bob.token, p1.id, 1);
const before = DB.one("SELECT up FROM presets WHERE id = ?", p1.id).up;
const gone = await c.deleteAccount(env, bob.id);
check(gone.ok && gone.presets === 1 && !DB.one("SELECT id FROM presets WHERE account_id = ?", bob.id)
  && !DB.one("SELECT 1 AS x FROM votes WHERE account_id = ?", bob.id) && !DB.one("SELECT 1 AS x FROM authors WHERE account_id = ?", bob.id),
  "注销：他分享的、投的、作者那一行都删了");
check(DB.one("SELECT up FROM presets WHERE id = ?", p1.id).up === before - 1, "注销：他投过的那几份重新数了");
check(!DB.one("SELECT 1 AS x FROM votes WHERE preset_id = ?", p2.id), "注销：别人给他那几份的赞踩也删了");
const again = await c.deleteAccount(env, bob.id);
check(again.ok && again.presets === 0, "注销能重复调，一份都没有也算成功");
let threw = false;
try { await c.deleteAccount(env, "not-an-id"); } catch { threw = true; }
check(threw, "编号不对：抛异常（账户服务器那边整个注销回错）");

console.log(failed ? `\n${failed} 项没通过` : "\n全部通过");
process.exit(failed ? 1 : 0);
