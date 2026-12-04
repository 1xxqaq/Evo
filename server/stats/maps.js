// 地图轮换（GET /v1/maps，Evo 总览页，2026-10-28 用户决定）：匹配、排位、轮换模式现在 / 下一张是什么图、什么时候换；
// 匹配、排位还有往后 48 小时的时间表（2026-12-04 用户决定，反馈版 #41）。Evo 那边见 code/map_rotation.py。
//
// - 数据来自 Apex Legends Status 的 /maprotation?version=2（用户自己申请的 API Key，Worker 的机密变量 ALS_API_KEY：
//   wrangler secret put ALS_API_KEY，不进 git、不进 Evo；Key 要在对方网站上验证过 Discord 才能用，没验证时回 429）。
//   上游只给每个模式的"现在"和"下一张"（文档里没有更多）
// - 只有定时任务去取（每分钟看一眼，到了换图的时间、或者存着的超过 RECHECK 才取，见 refreshMaps），整理成自己的格式
//   存进 summary 表（name = maps_v1）；GET 只读出来，再多人打开也不会去上游（2026-10-28：原来每个 Cloudflare 机房
//   各取各的，换图那一刻一起去取，撞上对方每秒 5 次的限额）。取不到时照旧给上一次存的
// - 48 小时时间表：上游没有，要自己推。匹配、排位的换图是固定的一圈（2026-12 第 31 赛季：匹配三张图每张 90 分钟，
//   排位同样三张每张 4.5 小时；Apex Legends Status 网页上往后几个小时的表也完全照这个规律）。每次取到的"现在""下一张"
//   都记下来（summary 表 name = maps_history_v1，留 KEEP_HISTORY），在最后一段首尾相接的记录里找最短的一圈
//   （findCycle：最后 CONFIRM 张都和一圈之前的那张地图、时长一样才算，所以看到完整的一圈再多 CONFIRM 张才有），
//   照着往后排到 SCHEDULE_AHEAD（projectSchedule）。赛季更新、活动换了图，最新的对不上时就不给，攒够了自动重新有。
//   轮换模式（混合模式）15 分钟一换、组合很多，不排
// - 回给 Evo 的：{v: 1, now: 服务器现在的时间（秒，Evo 用来校正电脑时钟）, modes: {pubs | ranked | mixtape: {current, next}},
//   schedule: {pubs | ranked: [{map, start, end}, …]}}（schedule 2026-12-04 加的，老的 Evo 不认、不影响；
//   摸不清规律的模式没有这一项）。还没存过（刚部署、定时任务还没跑）回 503
// - 额度：上游免费 Key 所有接口加起来每秒 5 次；这里每小时约 4–6 次

export const MAPS_PATH = "/v1/maps";
const UPSTREAM = "https://api.apexlegendsstatus.com/maprotation?version=2";  // version=2 才有排位和轮换模式
const MAP_MODES = { pubs: "battle_royale", ranked: "ranked", mixtape: "ltm" };  // 我们的名字 → 上游的名字
const NAME = "maps_v1";  // 存在 summary 表的哪一行（body = {v, modes, schedule}，made_at = 取的时间，data_at = 最早换图的时间（秒））
const HISTORY_NAME = "maps_history_v1";  // 换图记录：body = {pubs | ranked: [[start, end, 地图], …]}（按开始时间排）
export const RECHECK = 15 * 60;  // 秒：存着的超过这么久，没到换图的时间也重新取一次
export const SCHEDULE_MODES = ["pubs", "ranked"];  // 排时间表的模式
export const SCHEDULE_AHEAD = 50 * 3600;  // 秒：时间表从现在这张排到这么久以后（Evo 显示 48 小时，两次取之间最多隔 RECHECK）
export const KEEP_HISTORY = 7 * 86400;  // 秒：换图记录留这么久
export const MAX_PERIOD = 12;  // 一圈最多这么多张
export const CONFIRM = 2;  // 最后这么多张都和一圈之前的对上，才算摸清了规律
const MAX_SLOTS = 200;  // 一个模式的时间表最多这么多张（防止时长很短的怪数据排出一大串）

// 上游的一场 → {map: 英文名, code, event: 轮换模式的玩法（如 "TDM"，别的模式是 null）, start, end}（时间是秒）；不像样返回 null
export function rotationSlot(o) {
  if (!o || typeof o !== "object") return null;
  const map = typeof o.map === "string" ? o.map.trim().slice(0, 60) : "";
  const end = Number(o.end);
  if (!map || !Number.isFinite(end) || end <= 0) return null;
  const start = Number(o.start);
  return {
    map,
    code: typeof o.code === "string" ? o.code.slice(0, 60) : null,
    event: typeof o.eventName === "string" && o.eventName.trim() ? o.eventName.trim().slice(0, 60) : null,
    start: Number.isFinite(start) && start > 0 ? start : null,
    end,
  };
}

// 上游的回答 → {pubs | ranked | mixtape: {current, next}}；格式不对返回 null
export function normalize(raw) {
  const modes = {};
  for (const [name, field] of Object.entries(MAP_MODES)) {
    const current = rotationSlot(raw?.[field]?.current);
    if (current) modes[name] = { current, next: rotationSlot(raw[field].next) };
  }
  return Object.keys(modes).length ? modes : null;
}

// 去上游取一次；取不到、格式不对返回 null
async function fetchRotation(env) {
  const upstream = await fetch(`${UPSTREAM}&auth=${encodeURIComponent(env.ALS_API_KEY)}`);
  if (!upstream.ok) return null;
  try {
    return normalize(JSON.parse(await upstream.text()));  // Key 不对时上游回 200 + 一句纯文字，不是 JSON
  } catch (e) {
    return null;
  }
}

// ---------- 换图记录和时间表 ----------

// 把这次取到的"现在""下一张"记进换图记录（history 是 {模式: [[start, end, 地图], …]}，返回新的，不改原来的）。
// 和新记下的这张时间有重叠的旧记录去掉（上游改了时间、改了下一张时以新的为准）；KEEP_HISTORY 以前结束的去掉
export function addSlots(history, modes, now) {
  const out = {};
  for (const mode of SCHEDULE_MODES) {
    let list = Array.isArray(history?.[mode]) ? history[mode].filter(
      (s) => Array.isArray(s) && s.length === 3 && Number.isFinite(s[0]) && Number.isFinite(s[1]) && s[1] > s[0]
        && typeof s[2] === "string") : [];
    for (const slot of [modes?.[mode]?.current, modes?.[mode]?.next]) {
      if (!slot || !slot.start || !(slot.end > slot.start)) continue;
      list = list.filter((s) => s[1] <= slot.start || s[0] >= slot.end);
      list.push([slot.start, slot.end, slot.map]);
    }
    list = list.filter((s) => s[1] > now - KEEP_HISTORY).sort((a, b) => a[0] - b[0]);
    if (list.length) out[mode] = list;
  }
  return out;
}

// 最后一段首尾相接的记录（这一张的开始 = 上一张的结束）里找规律：最短的一圈 p 张，最后 CONFIRM 张都和 p 张之前的那张
// 地图一样、时长一样。返回最后那一圈（p 张，按时间排），摸不清返回 null
export function findCycle(slots) {
  if (!Array.isArray(slots) || !slots.length) return null;
  let first = slots.length - 1;
  while (first > 0 && slots[first - 1][1] === slots[first][0]) first -= 1;
  const chain = slots.slice(first);
  const same = (a, b) => a[2] === b[2] && a[1] - a[0] === b[1] - b[0];
  for (let p = 1; p <= MAX_PERIOD && p + CONFIRM <= chain.length; p += 1) {
    let ok = true;
    for (let i = chain.length - CONFIRM; i < chain.length; i += 1) {
      if (!same(chain[i], chain[i - p])) {
        ok = false;
        break;
      }
    }
    if (ok) return chain.slice(chain.length - p);
  }
  return null;
}

// 时间表：从 now 那一张起（记录里有的照记录，后面的照 findCycle 的一圈接着排），排到 now + SCHEDULE_AHEAD。
// 返回 [{map, start, end}, …]；摸不清规律、记录里没有正在打的那一张返回 null
export function projectSchedule(slots, now) {
  const cycle = findCycle(slots);
  if (!cycle) return null;
  const known = slots.filter((s) => s[1] > now);
  if (!known.length || known[0][0] > now) return null;  // 正在打的那一张不在记录里（记录断了）
  const out = known.map((s) => ({ map: s[2], start: s[0], end: s[1] }));
  const until = now + SCHEDULE_AHEAD;
  let i = 0;
  while (out[out.length - 1].end < until && out.length < MAX_SLOTS) {
    const c = cycle[i % cycle.length];
    const start = out[out.length - 1].end;
    out.push({ map: c[2], start, end: start + (c[1] - c[0]) });
    i += 1;
  }
  return out;
}

// ---------- 定时任务和 GET ----------

async function readBody(env, name) {
  const row = await env.DB.prepare("SELECT body FROM summary WHERE name = ?").bind(name).first();
  if (!row) return null;
  try {
    return JSON.parse(row.body);
  } catch (e) {
    return null;
  }
}

async function save(env, name, body, now, dataAt) {
  await env.DB.prepare(
    `INSERT INTO summary (name, body, made_at, data_at) VALUES (?, ?, ?, ?)
     ON CONFLICT (name) DO UPDATE SET body = excluded.body, made_at = excluded.made_at, data_at = excluded.data_at`,
  ).bind(name, JSON.stringify(body), new Date(now * 1000).toISOString(), dataAt).run();
}

// 定时任务每分钟一次：还没存过、到了换图的时间（上游晚几秒才换的话，下一分钟再取）、或者存着的超过 RECHECK，
// 才去上游取；取到了记进换图记录、排好时间表，一起存起来；取不到就留着上一次的
export async function refreshMaps(env, now = Math.floor(Date.now() / 1000)) {
  if (!env.ALS_API_KEY) return false;
  const row = await env.DB.prepare("SELECT made_at, data_at FROM summary WHERE name = ?").bind(NAME).first();
  if (row && now < Number(row.data_at) && now - Math.floor(Date.parse(row.made_at) / 1000) < RECHECK) return false;
  const modes = await fetchRotation(env);
  if (!modes) return false;
  const history = addSlots(await readBody(env, HISTORY_NAME), modes, now);
  const schedule = {};
  for (const mode of SCHEDULE_MODES) {
    const list = history[mode] ? projectSchedule(history[mode], now) : null;
    if (list) schedule[mode] = list;
  }
  const soonest = Math.min(...Object.values(modes).map((m) => m.current.end));
  await save(env, HISTORY_NAME, history, now, null);
  await save(env, NAME, { v: 1, modes, schedule }, now, String(soonest));
  return true;
}

// GET /v1/maps：只读存着的（不去上游）；还没存过（刚部署、定时任务还没跑）回 503
export async function maps(env) {
  const headers = { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" };
  const body = await readBody(env, NAME);
  if (!body) return new Response(JSON.stringify({ ok: false, error: "not ready" }), { status: 503, headers });
  return new Response(JSON.stringify({ ...body, now: Math.floor(Date.now() / 1000) }), { headers });
}
