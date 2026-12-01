// 统计服务器猎杀线（GET /v1/predator，predator.js）的测试：node server/stats/test_predator.mjs（不用 wrangler、不联网）。
// 用 Node 自带的 SQLite 当 D1（建表用 schema.sql），假的上游：没 Key 不取；第一次取到存起来；30 分钟内不再取；
// 上游没更新不记新点、分数变了记新点；上游回 429、纯文字、怪格式时留着上一次的；还没存过回 503；
// 每分钟的定时任务同时看地图轮换和猎杀线（一个出错不耽误另一个）；留哪些点（最近 3 天都留，更早的每天一个，按北京时间早上 5 点分天）。

import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import worker from "./worker.js";
import { KEEP_ALL, KEEP_DAYS, POINT_GAP, RECHECK, addPoint, dayKey, normalize, refreshPredator, thin } from "./predator.js";

const schema = readFileSync(new URL("./schema.sql", import.meta.url), "utf-8");

class FakeD1 {
  constructor() {
    this.db = new DatabaseSync(":memory:");
    this.db.exec(schema);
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
  async batch(list) {  // 整点第 7 分钟的汇总要用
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
}

let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "✓" : "✗"} ${what}`);
  if (!ok) failed += 1;
}

// 假的上游：按网址回答；calls 记下去过哪些地址（不带 Key）
let upstream = { status: 200, body: "" };
let mapsReply = { status: 200, body: "{}" };
const calls = [];
globalThis.fetch = async (url) => {
  const where = String(url).split("?")[0];
  calls.push(where);
  const r = where.endsWith("/predator") ? upstream : mapsReply;
  if (r.throws) throw new Error("连不上");
  return new Response(r.body, { status: r.status });
};
const answer = (pc, extra = {}) => JSON.stringify({ RP: { PC: pc, PS4: { foundRank: 750, val: 18007 } }, ...extra });

const env = { DB: new FakeD1(), ALS_API_KEY: "test-key" };
const T0 = Date.parse("2026-12-01T10:00:00Z") / 1000;
const get = async () => {
  const r = await worker.fetch(new Request("https://stats.evotracker.cn/v1/predator"), env, {});
  return { status: r.status, body: await r.json(), cache: r.headers.get("Cache-Control") };
};

// ---------- 格式 ----------
const sample = { foundRank: 750, val: 20661, uid: "1008819110967", updateTimestamp: 1790589929, totalMastersAndPreds: 3564 };
check(JSON.stringify(normalize({ RP: { PC: sample } })) === JSON.stringify({ val: 20661, found: 750, masters: 3564, updated: 1790589929 }),
      "派圈实测的格式 {RP: {PC: …}} 读得出 PC 的分数、名次、人数、更新时间");
check(normalize({ PC: sample })?.val === 20661, "早期的格式（顶层直接 {PC: …}）也认");
check(normalize({ RP: { PC: { ...sample, updateTimestamp: 1790589929123 } } })?.updated === 1790589929, "更新时间是毫秒时换成秒");
check(normalize({ RP: { PC: { ...sample, val: "20661" } } })?.val === 20661, "分数是字符串时也认");
check(normalize({ RP: { PC: { foundRank: -1, val: 16000, totalMastersAndPreds: 113 } } })?.found === -1,
      "大师和猎杀者不到 750 人（foundRank -1）照实记下");
check(normalize({ RP: { PS4: sample } }) === null, "没有 PC 那一份：不像样");
check(normalize({ RP: { PC: { ...sample, val: 0 } } }) === null, "分数是 0：不像样");
check(normalize("Error: API key doesn't exist !") === null && normalize(null) === null, "不是对象：不像样");

// ---------- 取和存 ----------
check((await get()).status === 503, "还没存过：GET 回 503");
check(await refreshPredator({ DB: env.DB }, T0) === false && calls.length === 0, "没设 Key：不去上游");

upstream = { status: 200, body: answer({ ...sample, updateTimestamp: T0 - 120 }) };
check(await refreshPredator(env, T0) === true && calls.length === 1, "第一次：去上游取，存起来");
let got = await get();
check(got.status === 200 && got.cache === "no-store", "GET 回 200、不缓存");
check(got.body.v === 1 && got.body.pc.val === 20661 && got.body.pc.masters === 3564 && got.body.pc.found === 750,
      "回答里有 PC 的分数、人数、名次");
check(JSON.stringify(got.body.points) === JSON.stringify([[T0 - 120, 20661]]), "第一个点的时间是上游更新的时间");
check(got.body.fetched === T0 && Number.isInteger(got.body.now), "回答里有最后一次取到的时间和服务器现在的时间");
check(!("PS4" in got.body) && !JSON.stringify(got.body).includes("1008819110967"), "只存 PC 的几个数，不存别的平台、玩家编号");

check(await refreshPredator(env, T0 + RECHECK - 60) === false && calls.length === 1, "30 分钟内：不去上游");
check(await refreshPredator(env, T0 + RECHECK) === true && calls.length === 2, "到了 30 分钟：再取一次");
check((await get()).body.points.length === 1, "上游还没更新（更新时间没变）：不记新点");

upstream = { status: 200, body: answer({ ...sample, val: 20690, updateTimestamp: T0 + RECHECK * 2 - 60 }) };
await refreshPredator(env, T0 + RECHECK * 2);
got = await get();
check(got.body.points.length === 2 && got.body.points[1][1] === 20690 && got.body.pc.val === 20690, "分数变了：记新点");

upstream = { status: 200, body: answer({ ...sample, val: 20690, updateTimestamp: T0 + RECHECK * 3 - 60 }) };
await refreshPredator(env, T0 + RECHECK * 3);
check((await get()).body.points.length === 2, "分数没变、离上个点不到 1 小时：不记");
upstream = { status: 200, body: answer({ ...sample, val: 20690, updateTimestamp: T0 + RECHECK * 4 - 60 }) };
await refreshPredator(env, T0 + RECHECK * 4);
check((await get()).body.points.length === 3, "分数没变、离上个点满 1 小时：记一个（趋势图上不断）");

upstream = { status: 200, body: answer({ ...sample, val: 20700, updateTimestamp: T0 - 30 * 86400 }) };
await refreshPredator(env, T0 + RECHECK * 5);
got = await get();
check(got.body.points.at(-1)[0] === T0 + RECHECK * 5 && got.body.points.at(-1)[1] === 20700, "上游的更新时间离谱（一个月前）：点的时间用取到的时间");

const before = JSON.stringify((await get()).body.points);
for (const [what, reply] of [["429", { status: 429, body: "slow down" }], ["纯文字", { status: 200, body: "Error: API key doesn't exist !" }],
                              ["没有 PC", { status: 200, body: JSON.stringify({ RP: {} }) }], ["连不上", { throws: true }]]) {
  upstream = reply;
  const n = calls.length;
  let ok;
  try {
    ok = await refreshPredator(env, T0 + RECHECK * 10);
  } catch (e) {
    ok = "抛出了";  // 定时任务里没关系（下一分钟再试），这里只看存着的还在
  }
  check(calls.length === n + 1 && ok !== true && JSON.stringify((await get()).body.points) === before, `上游${what}：留着上一次的`);
}

// ---------- 定时任务 ----------
calls.length = 0;
upstream = { status: 200, body: answer({ ...sample, updateTimestamp: Math.floor(Date.now() / 1000) }) };
mapsReply = { status: 500, body: "" };  // 地图轮换出错：不耽误猎杀线
const env2 = { DB: new FakeD1(), ALS_API_KEY: "test-key" };
const waits = [];
await worker.scheduled({ cron: "* * * * *" }, env2, { waitUntil: (p) => waits.push(p) });
await Promise.all(waits);
check(calls.some((u) => u.endsWith("/predator")) && calls.some((u) => u.endsWith("/maprotation")), "每分钟的定时任务：地图轮换、猎杀线都看");
const r2 = await worker.fetch(new Request("https://stats.evotracker.cn/v1/predator"), env2, {});
check(r2.status === 200, "地图轮换出错时猎杀线照样存下");
calls.length = 0;
await worker.scheduled({ cron: "7 * * * *" }, env2, { waitUntil: (p) => waits.push(p) });
await Promise.all(waits);
check(!calls.some((u) => u.endsWith("/predator")), "整点第 7 分钟（汇总）的定时任务不取猎杀线");
const post = await worker.fetch(new Request("https://stats.evotracker.cn/v1/predator", { method: "POST" }), env2, {});
check(post.status === 404, "POST 不认");

// ---------- 留哪些点 ----------
check(dayKey(Date.parse("2026-11-30T20:59:59Z") / 1000) === "2026-11-30" && dayKey(Date.parse("2026-11-30T21:00:00Z") / 1000) === "2026-12-01",
      "一天从北京时间早上 5 点（UTC 21:00）算起");
let pts = [];
const start = T0 - 200 * 86400;
for (let t = start; t <= T0; t += 3600) pts = addPoint(pts, t, 16000 + Math.floor((t - start) / 600));  // 每小时一个点，一直在涨
check(pts.length === 200 * 24 + 1, "一直在涨：每小时都记");
const kept = thin(pts, T0);
const recent = kept.filter((p) => p[0] >= T0 - KEEP_ALL);
const older = kept.filter((p) => p[0] < T0 - KEEP_ALL);
check(recent.length === 3 * 24 + 1, "最近 3 天的点都留着");
check(new Set(older.map((p) => dayKey(p[0]))).size === older.length, "更早的每天只留一个");
check(older.every((p) => dayKey(p[0] + 3600) !== dayKey(p[0]) || p[0] + 3600 >= T0 - KEEP_ALL), "留的是那天最后一个（北京时间早上 5 点前那一个）");
check(older.length <= KEEP_DAYS && older.length >= KEEP_DAYS - 4, `留大约 ${KEEP_DAYS} 天`);
check(JSON.stringify(thin(kept, T0)) === JSON.stringify(kept), "再整理一遍不变");
check(addPoint([[100, 5]], 100 + POINT_GAP - 1, 5).length === 1 && addPoint([[100, 5]], 50, 6).length === 1, "时间更早、没变又太近的点不记");

console.log(failed ? `\n${failed} 项没过` : "\n全部通过");
process.exit(failed ? 1 : 0);
