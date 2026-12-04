// 统计服务器地图轮换（GET /v1/maps，maps.js）的测试：node server/stats/test_maps.mjs（不用 wrangler、不联网）。
// 用 Node 自带的 SQLite 当 D1（建表用 schema.sql），假的上游按"现在"给匹配、排位、混合模式的现在 / 下一张：
// 上游格式整理；换图记录（重叠的以新的为准、太旧的去掉、没有开始时间的不记）；找规律（要看到一圈再多 CONFIRM 张、
// 时长也要对上、换了规律要重新攒）；时间表（从正在打的那张起、照规律排满 SCHEDULE_AHEAD）；
// 假装跑 20 小时的定时任务：匹配 4.5 小时后、排位 13.5 小时后有时间表，排出来的和真的轮换一张不差；
// 中途改了轮换（赛季更新）时马上不给、攒够了又有；GET 回 503 / 带 now；没 Key 不取；上游出错留着上一次的。

import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import worker from "./worker.js";
import {
  CONFIRM, KEEP_HISTORY, RECHECK, SCHEDULE_AHEAD, addSlots, findCycle, normalize, projectSchedule, refreshMaps,
} from "./maps.js";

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
}

let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "✓" : "✗"} ${what}`);
  if (!ok) failed += 1;
}

// ---------- 假的轮换：一圈 [地图, 分钟] 从 epoch 起不停地转 ----------
const T0 = Date.parse("2026-12-04T00:00:00Z") / 1000;
const PUBS = [["Broken Moon", 90], ["Storm Point", 90], ["E-District", 90]];
const RANKED = [["E-District", 270], ["Broken Moon", 270], ["Storm Point", 270]];
const MIX = [["Fragment", 15], ["Barometer", 15], ["Skulltown", 15], ["Thunderdome", 15]];
// 每个模式一串规律 [{from, cycle, epoch}]：from 那一刻起按这一条转（赛季更新时从某次换图起换成新的一条）
let rules = { pubs: [{ from: 0, cycle: PUBS, epoch: T0 - 3600 }], ranked: [{ from: 0, cycle: RANKED, epoch: T0 - 2 * 3600 }],
              mixtape: [{ from: 0, cycle: MIX, epoch: T0 }] };

// 一条规律下 t 那一刻在打的那张：{map, start, end}
function slotIn(rule, t) {
  const total = rule.cycle.reduce((sum, c) => sum + c[1] * 60, 0);
  let start = rule.epoch + Math.floor((t - rule.epoch) / total) * total;
  let i = 0;
  while (start + rule.cycle[i][1] * 60 <= t) {
    start += rule.cycle[i][1] * 60;
    i = (i + 1) % rule.cycle.length;
  }
  return { map: rule.cycle[i][0], start, end: start + rule.cycle[i][1] * 60 };
}
// 真的轮换：t 那一刻在打的那张（照 t 时生效的那条规律）
const truthAt = (mode, t) => slotIn(rules[mode].filter((r) => r.from <= t).at(-1), t);
const upstreamSlot = (s, event = null) => ({ map: s.map, code: s.map.toLowerCase().replace(/ /g, "_"), start: s.start, end: s.end,
                                              ...(event ? { eventName: event } : {}) });
function upstreamAt(t) {
  const pair = (mode, events = [null, null]) => {
    const current = truthAt(mode, t);
    return { current: upstreamSlot(current, events[0]), next: upstreamSlot(truthAt(mode, current.end), events[1]) };
  };
  return { battle_royale: pair("pubs"), ranked: pair("ranked"), ltm: pair("mixtape", ["TDM", "Control"]) };
}

// 假的上游：按 simNow 回答；calls 记下去过几次
let simNow = T0;
let broken = null;  // {status, body} 时上游这样回
let calls = 0;
globalThis.fetch = async () => {
  calls += 1;
  if (broken) return new Response(broken.body, { status: broken.status });
  return new Response(JSON.stringify(upstreamAt(simNow)), { status: 200 });
};

// ---------- 上游格式 ----------
const modes0 = normalize(upstreamAt(T0));
check(modes0?.pubs?.current?.map === "Broken Moon" && modes0.pubs.next?.map === "Storm Point",
      "上游的 battle_royale → 匹配的现在 / 下一张");
check(modes0?.ranked?.current?.map === "E-District" && modes0.mixtape?.current?.event === "TDM",
      "ranked → 排位；ltm → 混合模式，带玩法");
check(normalize("Invalid API key") === null && normalize({ battle_royale: { current: { map: "" } } }) === null,
      "纯文字、地图名是空的：当作取不到");

// ---------- 换图记录 ----------
const s = (start, min, map) => [start, start + min * 60, map];
let h = addSlots({}, { pubs: { current: { map: "A", start: T0, end: T0 + 5400 }, next: { map: "B", start: T0 + 5400, end: T0 + 10800 } } }, T0);
check(JSON.stringify(h.pubs) === JSON.stringify([s(T0, 90, "A"), s(T0 + 5400, 90, "B")]) && !h.ranked,
      "记下现在和下一张（没给的模式不记）");
h = addSlots(h, { pubs: { current: { map: "A", start: T0, end: T0 + 5400 }, next: { map: "C", start: T0 + 5400, end: T0 + 9000 } } }, T0 + 60);
check(JSON.stringify(h.pubs) === JSON.stringify([s(T0, 90, "A"), s(T0 + 5400, 60, "C")]),
      "上游改了下一张（时间重叠）：以新的为准，旧的去掉，不重复记");
h = addSlots(h, { pubs: { current: { map: "X", start: null, end: T0 + 99999 }, next: null } }, T0 + 120);
check(h.pubs.length === 2, "没有开始时间的那张不记");
h = addSlots({ pubs: [s(T0 - KEEP_HISTORY - 7200, 90, "OLD"), ["坏的"], s(T0, 90, "A")] }, {}, T0);
check(JSON.stringify(h.pubs) === JSON.stringify([s(T0, 90, "A")]), `结束超过 ${KEEP_HISTORY / 86400} 天的、格式不对的去掉`);

// ---------- 找规律 ----------
const chain = (list, start = T0) => {  // [[地图, 分钟], …] → 首尾相接的记录
  let t = start;
  return list.map(([map, min]) => {
    const one = s(t, min, map);
    t += min * 60;
    return one;
  });
};
const A = ["A", 90], B = ["B", 90], C = ["C", 90];
check(findCycle(chain([A, B, C, A])) === null, `一圈再多 1 张还不算（要多 ${CONFIRM} 张）`);
check(JSON.stringify(findCycle(chain([A, B, C, A, B]))?.map((x) => x[2])) === JSON.stringify(["C", "A", "B"]),
      "看到 A B C A B：一圈是 3 张，返回最后一圈 C A B");
check(findCycle(chain([A, B, C, A, ["B", 60]])) === null, "地图对上了、时长不一样：不算");
check(findCycle(chain([["A", 60], ["B", 90], ["C", 120], ["A", 60], ["B", 90], ["C", 120]]))?.length === 3,
      "一圈里时长各不一样（以前的赛季 60 / 90 / 120 分钟）也认");
check(findCycle(chain([A, B, C, A, B, C, ["D", 90], A])) === null, "最新的对不上（赛季更新换了图）：不给");
check(findCycle(chain([A, B, C, A, B, ["D", 90], ["E", 90], ["D", 90], ["E", 90]]))?.map((x) => x[2]).join() === "D,E",
      "换了规律以后攒够了：照新的（D E 两张一圈）");
check(findCycle([...chain([A, B, C, A]), ...chain([B], T0 + 99999)]) === null,
      "记录断了（中间缺几张）：只看最后首尾相接的那一段");

// ---------- 时间表 ----------
const hist = chain([A, B, C, A, B]);  // 最后一张 B 是"下一张"，"现在"是倒数第二张 A
const now = hist[3][0] + 600;
const plan = projectSchedule(hist, now);
check(plan?.[0]?.map === "A" && plan[0].start === hist[3][0] && plan[1].map === "B",
      "时间表从正在打的那张起，先是记录里的现在、下一张");
check(plan?.slice(2, 6).map((x) => x.map).join() === "C,A,B,C", "后面照一圈接着排");
check(plan && plan[plan.length - 1].end >= now + SCHEDULE_AHEAD && plan[plan.length - 2].end < now + SCHEDULE_AHEAD,
      `排到 ${SCHEDULE_AHEAD / 3600} 小时以后为止`);
check(plan && plan.every((x, i) => i === 0 || x.start === plan[i - 1].end), "一张接一张，没有空档");
check(projectSchedule(hist, hist[4][1] + 60) === null, "记录里没有正在打的那张（定时任务停了很久）：不给");
check(projectSchedule(chain([A, B, C]), T0 + 60) === null, "摸不清规律：不给");

// ---------- 假装跑 20 小时的定时任务 ----------
const env = { DB: new FakeD1(), ALS_API_KEY: "test-key" };
const get = async () => {
  const r = await worker.fetch(new Request("https://stats.evotracker.cn/v1/maps"), env, {});
  return { status: r.status, body: await r.json() };
};
check((await get()).status === 503, "还没取过：回 503");
check(await refreshMaps({ DB: env.DB }, T0) === false && calls === 0, "没设 Key：不去上游");

// 排出来的时间表和真的轮换比：每一张的地图和起止时间都一样
function matchesTruth(list, mode) {
  return list.every((x) => {
    const truth = truthAt(mode, x.start);
    return truth.map === x.map && truth.start === x.start && truth.end === x.end;
  });
}
let pubsAt = null;
let rankedAt = null;
let pubsRight = true;
let rankedRight = true;
for (simNow = T0; simNow <= T0 + 20 * 3600; simNow += 60) {
  await refreshMaps(env, simNow);  // 定时任务每分钟一次（worker.scheduled 用的是钟表时间，这里按模拟的时间直接调）
  const body = JSON.parse((await env.DB.prepare("SELECT body FROM summary WHERE name = 'maps_v1'").first()).body);
  if (body.schedule.pubs) {
    pubsAt ??= simNow;
    pubsRight &&= matchesTruth(body.schedule.pubs, "pubs");
  }
  if (body.schedule.ranked) {
    rankedAt ??= simNow;
    rankedRight &&= matchesTruth(body.schedule.ranked, "ranked");
  }
}
const hours = (t) => (t === null ? "没有" : `${((t - T0) / 3600).toFixed(1)} 小时`);
check(pubsAt !== null && pubsAt - T0 <= 4.5 * 3600 + 120, `匹配：开始记以后约 4.5 小时有时间表（${hours(pubsAt)}）`);
check(rankedAt !== null && rankedAt - T0 <= 13.5 * 3600 + 120, `排位：约 13.5 小时有时间表（${hours(rankedAt)}）`);
check(pubsRight && rankedRight, "每一分钟存着的时间表都和真的轮换一张不差（地图、起止时间）");
check(calls < 20 * 3600 / RECHECK + 20 * 60 / 15 + 40, `上游没有被叫得太多（20 小时 ${calls} 次）`);

const reply = await get();
check(reply.status === 200 && Math.abs(reply.body.now - Date.now() / 1000) < 5, "GET：200，带服务器现在的时间");
check(reply.body.v === 1 && reply.body.modes?.pubs?.current && reply.body.modes?.mixtape?.current?.event,
      "GET：现在 / 下一张的格式和以前一样（老的 Evo 照样读）");
check(reply.body.schedule?.pubs?.length > 30 && reply.body.schedule?.ranked?.length >= 11 && !reply.body.schedule.mixtape,
      `GET：匹配 ${reply.body.schedule?.pubs?.length} 张、排位 ${reply.body.schedule?.ranked?.length} 张；混合模式不排`);
check(JSON.stringify(reply.body).length < 8000, `回答不大（${JSON.stringify(reply.body).length} 字节）`);

// ---------- 中途改了轮换（赛季更新） ----------
const changeAt = truthAt("pubs", simNow).end + 5400;  // 再下一次换图起，匹配改成新的两张图、每张 60 分钟
const NEW = [["Olympus", 60], ["Kings Canyon", 60]];
rules.pubs.push({ from: changeAt, cycle: NEW, epoch: changeAt });
let goneAt = null;
let backAt = null;
let wrongShown = false;
for (; simNow <= changeAt + 6 * 3600; simNow += 60) {
  await refreshMaps(env, simNow);
  const body = JSON.parse((await env.DB.prepare("SELECT body FROM summary WHERE name = 'maps_v1'").first()).body);
  if (!body.schedule.pubs && goneAt === null) goneAt = simNow;
  if (body.schedule.pubs && goneAt !== null && backAt === null) backAt = simNow;
  // 上游露出新图之前，照旧规律往后排、越过 changeAt 的那些本来就会错（Evo 在 Split、赛季更新的时刻截断、写"可能变"）：
  // 那之前只比 changeAt 以前的；露出来以后一张都不能错
  const shown = body.schedule.pubs?.filter((x) => goneAt !== null || x.end <= changeAt) ?? [];
  if (!matchesTruth(shown, "pubs")) wrongShown = true;
}
check(goneAt !== null && goneAt <= changeAt, "上游给的下一张对不上规律了（换图之前就看得到）：匹配的时间表马上不给");
check(backAt !== null && backAt - changeAt <= 3 * 3600, `新规律攒够了又有（换了以后 ${hours(backAt === null ? null : backAt - changeAt + T0)}）`);
check(!wrongShown, "改轮换之前排的、改动以前的那些都对；上游露出新图以后存着的一张都不错");
check(JSON.parse((await env.DB.prepare("SELECT body FROM summary WHERE name = 'maps_v1'").first()).body).schedule.ranked,
      "排位没变：时间表照旧");

// ---------- 上游出错 ----------
const before = (await env.DB.prepare("SELECT body FROM summary WHERE name = 'maps_v1'").first()).body;
broken = { status: 429, body: "Rate limited" };
await refreshMaps(env, simNow + RECHECK + 60);
broken = { status: 200, body: "Invalid API key" };
await refreshMaps(env, simNow + 2 * RECHECK + 120);
broken = null;
check((await env.DB.prepare("SELECT body FROM summary WHERE name = 'maps_v1'").first()).body === before,
      "上游回 429、纯文字：留着上一次的");

console.log(failed ? `\n${failed} 项没通过` : "\n全部通过");
process.exit(failed ? 1 : 0);
