// 组队大厅的本机测试服务器：node server/squad/dev.mjs → http://127.0.0.1:8787（跑真的 squad.js，数据在内存里，关了就没了）。
// 不用 wrangler、不联网、不碰线上的数据库。Evo 用它：先设环境变量 EVO_SQUAD_URL=http://127.0.0.1:8787 再用源码运行面板（见 README.md）。
//
// - 一开始放几辆假车（排位 / 匹配 / 双人赛 / 娱乐，现在就打和预约的，有的满了），车上是假玩家（有的展示了数据、有评分和鸽子率）
// - 假的账户服务器：任何登录钥匙都当成登录了（昵称"测试玩家"），方便看登录以后的样子；没带钥匙的是匿名玩家
// - 定时任务每 15 秒跑一次（线上是每分钟）
// - 机器人（加 --quiet 关掉）：你建的车，过 20 秒有一个假玩家来申请（申请制）或者上车（自由加入），好看提醒、发车
//
// 参数：--port 8787  --quiet

import { createServer } from "node:http";
import { FakeD1, FakeLimiter, FakeMail, newKey } from "./fakes.mjs";

const args = process.argv.slice(2);
const PORT = Number(args[args.indexOf("--port") + 1]) || 8787;
const BOTS = !args.includes("--quiet");
const TICK_MS = 15 * 1000;
const BOT_DELAY_MS = 20 * 1000;
const CACHE_MS = 10 * 1000;

// 会过期的缓存（同线上的 CACHE_SECONDS）
class DevCache {
  constructor() { this.store = new Map(); }
  async match(req) {
    const hit = this.store.get(req.url);
    if (!hit || Date.now() - hit.at > CACHE_MS) return undefined;
    return new Response(hit.body, { headers: hit.headers });
  }
  async put(req, res) { this.store.set(req.url, { at: Date.now(), body: await res.text(), headers: Object.fromEntries(res.headers) }); }
}
globalThis.caches = { default: new DevCache() };
const s = await import("./squad.js");

async function sha256Hex(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// 假的账户服务器：钥匙 → 账户（认得的用起好的昵称，别的都是"测试玩家"）
class DevAccount {
  constructor() { this.names = new Map(); }
  async fetch(request) {
    const auth = /^Bearer (\S+)$/.exec(request.headers.get("Authorization") || "");
    if (!auth) return new Response(JSON.stringify({ ok: false, error: "signed_out" }), { status: 401 });
    const id = (await sha256Hex(auth[1])).slice(0, 32);
    const nickname = this.names.get(auth[1]) || "测试玩家";
    return new Response(JSON.stringify({ ok: true, account: { id, email: "test@example.com", nickname } }));
  }
}

const DB = new FakeD1();
const ACCOUNT = new DevAccount();
const MAIL = new FakeMail();
const env = { DB, ACCOUNT, MAIL, WRITE_LIMITER: new FakeLimiter(1e9), CREATE_LIMITER: new FakeLimiter(1e9) };

async function call(path, who, { method = "GET", body } = {}) {
  const auth = who ? (who.token ? { Authorization: `Bearer ${who.token}` } : { "X-Evo-Squad-Key": who.key }) : {};
  const res = await s.handle(new Request("http://127.0.0.1" + path, {
    method, body: body === undefined ? undefined : JSON.stringify(body), headers: { ...auth, "CF-Connecting-IP": "127.0.0.1" },
  }), env, Date.now());
  return res.json();
}

// ---------- 假玩家 ----------
const bots = [];
async function bot(nickname, extra = {}) {
  const who = nickname ? { token: "bot-" + newKey(), nickname } : { key: newKey() };
  if (nickname) ACCOUNT.names.set(who.token, nickname);
  who.id = nickname ? `a:${(await sha256Hex(who.token)).slice(0, 32)}` : null;
  Object.assign(who, extra);
  bots.push(who);
  return who;
}
const card = (tier, division, kd, dmg, legends, games) => ({ rank: { tier, division }, kd, dmg, legends, games });
const oopz = () => String(100000000 + Math.floor(Math.random() * 899999999));
const seat = (who, extra = {}) => ({ oopz: oopz(), card: who.card, ...extra });
const slot = (ms) => Math.ceil((Date.now() + ms) / (15 * 60 * 1000)) * 15 * 60 * 1000;
const HOUR = 3600 * 1000;

async function seed() {
  const ace = await bot("夜行者", { card: card(5, "II", 1.86, 1240, ["wraith", "octane", "pathfinder"], 64) });
  const bee = await bot("小蜜蜂", { card: card(4, "I", 1.12, 820, ["lifeline", "bangalore"], 38) });
  const cat = await bot("猫猫头", { card: card(3, "III", 0.74, 560, ["gibraltar", "caustic", "wattson"], 21) });
  const dog = await bot("大师兄", { card: card(6, null, 2.41, 1680, ["horizon", "valkyrie", "bloodhound"], 120) });
  const eel = await bot(null);  // 匿名
  const fox = await bot("88888888");  // 昵称不能公开（像 QQ 号）
  const gnu = await bot("老六", { card: card(2, "IV", 0.55, 410, ["mirage"], 9) });
  for (let i = 0; i < 6; i++) await bot(`路人${i + 1}`, { card: card(i % 6, ["IV", "III", "II", "I"][i % 4], 0.8 + i * 0.2, 500 + i * 120, ["ash", "seer", "crypto"].slice(0, 1 + (i % 3)), 10 + i * 5) });
  for (let i = 0; i < 3; i++) await bot(null);

  // 评分、鸽子：直接改汇总（线上是队友评出来、结算出来的）
  const sum = (who, n, avg, cars, pigeons) => DB.run(
    "INSERT INTO players (player, nickname, seen_at, cars_n, pigeons, rating_sum, rating_n, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
    + "ON CONFLICT(player) DO UPDATE SET cars_n = excluded.cars_n, pigeons = excluded.pigeons, rating_sum = excluded.rating_sum, rating_n = excluded.rating_n",
    who.id, who.nickname, Date.now(), cars, pigeons, Math.round(avg * n), n, Date.now());
  sum(ace, 12, 4.4, 15, 0);
  sum(bee, 6, 3.2, 8, 1);
  sum(cat, 4, 2.1, 9, 3);
  sum(dog, 30, 4.9, 33, 0);
  sum(gnu, 2, 3, 2, 0);

  const make = async (owner, body) => {
    const r = await call("/v1/cars", owner, { method: "POST", body: { ...body, seat: seat(owner, body.seat || {}) } });
    if (!r.ok) console.log("建车没成功", r.error);
    return r.car;
  };
  const join = (who, car, extra = {}) => call(`/v1/cars/${car.id}/join`, who, { method: "POST", body: { seat: seat(who, extra) } });

  const r1 = await make(ace, { mode: "ranked", servers: ["hk"], join: "open", start: null, rank: [4, 6], need: [3], seat: { positions: [1, 2], identities: ["lead", "gun"] } });
  await join(bee, r1, { positions: [2], identities: ["gun"] });
  await make(dog, { mode: "ranked", servers: ["hk"], join: "apply", start: slot(3 * HOUR), rank: [5, 7], need: [2, 3], seat: { positions: [1], identities: ["lead"] } });
  const r3 = await make(cat, { mode: "ranked", servers: ["hk", "sg"], join: "open", start: slot(26 * HOUR), rank: [2, 4], need: [], seat: { positions: [3], identities: ["rookie"] } });
  await join(gnu, r3, { positions: [2], identities: ["fun"] });
  await make(fox, { mode: "ranked", servers: ["jp"], join: "open", start: null, rank: [0, 7], need: [1, 2] });
  const p1 = await make(eel, { mode: "pubs", servers: ["hk"], join: "open", start: null });
  await join(bots[8], p1);
  await make(bots[7], { mode: "duos", servers: ["hk"], join: "apply", start: slot(5 * HOUR) });
  await make(bots[9], { mode: "fun", servers: ["eu", "use", "usw"], join: "open", start: slot(50 * HOUR) });
  await make(bots[10], { mode: "wildcard", servers: ["use"], join: "open", start: slot(4 * 24 * HOUR) });
}

// ---------- 机器人：你建的车，过一会儿有人来 ----------
const handled = new Set();
async function botTurn() {
  const { results: cars } = await DB.prepare("SELECT * FROM cars WHERE state = 'open'").all();
  const botIds = new Set(bots.map((b) => b.id).filter(Boolean));
  for (const car of cars) {
    if (handled.has(car.id) || Date.now() - car.created_at < BOT_DELAY_MS) continue;
    if (botIds.has(car.owner) || bots.some((b) => !b.id && car.owner === `d:${b.hash}`)) continue;
    handled.add(car.id);
    for (const who of bots) {
      if (!who.id) continue;
      const r = await call(`/v1/cars/${car.id}/join`, who, { method: "POST", body: { seat: seat(who, car.mode === "ranked" ? { positions: [2], identities: ["gun"] } : {}) } });
      if (r.ok) { console.log(`机器人 ${who.nickname} ${r.applied ? "申请了" : "上了"} #${car.id}`); break; }
    }
  }
}

await seed();
for (const b of bots) if (!b.id) b.hash = (await sha256Hex("evo-squad:" + b.key)).slice(0, 32);
// 假玩家一直"在线"（不然现在就打的车车主 5 分钟没联系就取消了）
setInterval(() => DB.run("UPDATE players SET seen_at = ?", Date.now()), 60 * 1000);
setInterval(async () => {
  try {
    const out = await s.tick(env, Date.now());
    if (Object.values(out).some(Boolean)) console.log("定时任务", JSON.stringify(out));
    if (BOTS) await botTurn();
  } catch (e) { console.error(e); }
}, TICK_MS);

createServer(async (req, res) => {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const headers = new Headers();
  for (const [k, v] of Object.entries(req.headers)) if (typeof v === "string") headers.set(k, v);
  headers.set("CF-Connecting-IP", "127.0.0.1");
  const request = new Request(`http://127.0.0.1:${PORT}${req.url}`, {
    method: req.method, headers, body: ["GET", "HEAD"].includes(req.method) ? undefined : Buffer.concat(chunks),
  });
  try {
    const out = await s.handle(request, env, Date.now());
    res.writeHead(out.status, Object.fromEntries(out.headers));
    res.end(Buffer.from(await out.arrayBuffer()));
    if (req.method === "POST") console.log(req.method, req.url, out.status);
  } catch (e) {
    console.error(e);
    res.writeHead(500);
    res.end("{}");
  }
}).listen(PORT, "127.0.0.1", () => {
  console.log(`组队大厅本机测试服务器：http://127.0.0.1:${PORT}（Ctrl+C 停）${BOTS ? "，机器人开着" : ""}`);
  if (MAIL) console.log("邮件不真的发，发了什么会打印在这里");
});
MAIL.mail = async (accountId, kind, info) => { console.log("（假装发邮件）", kind, JSON.stringify(info)); return true; };
