// 猎杀线（GET /v1/predator，2026-12-01 用户决定，反馈版 #49）：PC 排位第 750 名的分数（成为猎杀者的门槛），
// 和最近每天的变化。Evo 总览页的"猎杀线"卡片用（code/predator_line.py）。
//
// - 数据来自 Apex Legends Status 的 /predator（和地图轮换同一个 API Key，Worker 的机密变量 ALS_API_KEY）。
//   上游的回答：{RP: {PC: {val: 第 750 名的分数, foundRank: 750（大师和猎杀者不到 750 人时是 -1，val 就是大师的起点 16000）,
//   totalMastersAndPreds: 大师和猎杀者一共多少人, updateTimestamp: 上游更新这份数据的时间（秒）, uid}, PS4, X1, SWITCH}}
//   （派圈助手 2026-09 实测的格式；早期是顶层直接 {PC: …}，两种都认）。Evo 只给 PC 玩家用，只存 PC 那一份
// - 上游没有历史（派圈试过 /predator/history，回的就是现在的值），每天变了多少要自己存：定时任务每 RECHECK 秒取一次，
//   值变了、或者没变但离上一个点超过 POINT_GAP，就记一个点 [时间, 分数]。最近 KEEP_ALL 秒的点都留着（算"比昨天"），
//   更早的每天只留最后一个（"一天"从北京时间早上 5 点算起，和 Evo"今日从早上 5 点算起"对上），留 KEEP_DAYS 天
// - 存在 summary 表 name = predator_v1 那一行（不用加表）：body = {v: 1, pc: {val, found, masters, updated}, points}，
//   made_at = 最后一次取到的时间。和地图轮换一样只有定时任务去上游，GET 只读存着的；取不到时留着上一次的
// - 额度：上游免费 Key 所有接口加起来每秒 5 次；地图轮换每小时约 4–6 次，这里每 30 分钟 1 次

export const PREDATOR_PATH = "/v1/predator";
const UPSTREAM = "https://api.apexlegendsstatus.com/predator";
const NAME = "predator_v1";
export const RECHECK = 30 * 60;  // 秒：存着的超过这么久才重新取
export const POINT_GAP = 60 * 60;  // 秒：分数没变时，至少隔这么久才再记一个点
export const KEEP_ALL = 3 * 86400;  // 秒：这么久以内的点都留着
export const KEEP_DAYS = 120;  // 更早的每天留一个点，留这么多天（一个赛季约 14 周）
const DAY_SHIFT = 3 * 3600;  // 北京时间早上 5 点 = UTC 21:00：加 3 小时再取 UTC 日期，就是"从北京时间早上 5 点算起"的那一天

// "从北京时间早上 5 点算起"的日期，如 "2026-12-01"（t 是秒）
export function dayKey(t) {
  return new Date((t + DAY_SHIFT) * 1000).toISOString().slice(0, 10);
}

function num(v) {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v))) return Number(v);
  return null;
}

// 上游的时间 → 秒（上游换过单位：比 1e12 大的当作毫秒）；不像样返回 null
function seconds(v) {
  const n = num(v);
  if (n === null || n <= 0) return null;
  if (n > 1e12) return Math.floor(n / 1000);
  return n > 1e9 ? Math.floor(n) : null;
}

// 上游的回答 → PC 那一份 {val, found, masters, updated}；没有、不像样返回 null
export function normalize(raw) {
  if (!raw || typeof raw !== "object") return null;
  const e = raw.RP?.PC ?? raw.PC;
  if (!e || typeof e !== "object") return null;
  const val = num(e.val ?? e.RP ?? e.rp);
  if (val === null || val < 1000 || val > 1000000) return null;  // 分数线不会比这还低或还高
  const found = num(e.foundRank);
  const masters = num(e.totalMastersAndPreds);
  return {
    val: Math.round(val),
    found: found === null ? null : Math.round(found),  // 750；-1 = 大师和猎杀者不到 750 人
    masters: masters !== null && masters >= 0 ? Math.round(masters) : null,
    updated: seconds(e.updateTimestamp),
  };
}

// 去上游取一次，返回 PC 那一份；取不到、格式不对返回 null
async function fetchPredator(env) {
  const upstream = await fetch(`${UPSTREAM}?auth=${encodeURIComponent(env.ALS_API_KEY)}`);
  if (!upstream.ok) return null;
  try {
    return normalize(JSON.parse(await upstream.text()));  // Key 不对时上游回 200 + 一句纯文字，不是 JSON
  } catch (e) {
    return null;
  }
}

// 记一个点：时间不比最后一个点新（上游还没更新）不记；分数没变、离上一个点还不到 POINT_GAP 不记
export function addPoint(points, t, val) {
  const last = points[points.length - 1];
  if (last && (t <= last[0] || (last[1] === val && t - last[0] < POINT_GAP))) return points;
  return [...points, [t, val]];
}

// 留哪些点：最近 KEEP_ALL 秒的都留；更早的每天只留最后一个；KEEP_DAYS 天以前的不留
export function thin(points, now) {
  const oldest = dayKey(now - KEEP_DAYS * 86400);
  const recent = points.filter((p) => p[0] >= now - KEEP_ALL);
  const lastOfDay = new Map();
  for (const p of points) {
    if (p[0] < now - KEEP_ALL && dayKey(p[0]) > oldest) lastOfDay.set(dayKey(p[0]), p);
  }
  return [...lastOfDay.values(), ...recent].sort((a, b) => a[0] - b[0]);
}

function storedPoints(body) {
  try {
    const old = JSON.parse(body);
    if (Array.isArray(old?.points)) {
      return old.points.filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]));
    }
  } catch (e) {
    // 存着的坏了：从头记
  }
  return [];
}

// 定时任务每分钟一次（和地图轮换同一个 "* * * * *"）：没存过、或者存着的超过 RECHECK 才去上游取。返回取到没有
export async function refreshPredator(env, now = Math.floor(Date.now() / 1000)) {
  if (!env.ALS_API_KEY) return false;
  const row = await env.DB.prepare("SELECT body, made_at FROM summary WHERE name = ?").bind(NAME).first();
  if (row && now - Math.floor(Date.parse(row.made_at) / 1000) < RECHECK) return false;
  const pc = await fetchPredator(env);
  if (!pc) return false;
  // 点的时间用上游更新这份数据的时间（看得出上游有没有更新）；没有、或者离谱（比现在晚、一周以前）时用取到的时间
  const t = pc.updated !== null && pc.updated <= now + 300 && pc.updated > now - 7 * 86400 ? pc.updated : now;
  const points = thin(addPoint(row ? storedPoints(row.body) : [], t, pc.val), now);
  await env.DB.prepare(
    `INSERT INTO summary (name, body, made_at, data_at) VALUES (?, ?, ?, ?)
     ON CONFLICT (name) DO UPDATE SET body = excluded.body, made_at = excluded.made_at, data_at = excluded.data_at`,
  ).bind(NAME, JSON.stringify({ v: 1, pc, points }), new Date(now * 1000).toISOString(), String(t)).run();
  return true;
}

// 回给 Evo 的：{v: 1, pc: {val, found, masters, updated}, points: [[时间, 分数], …]（从旧到新）,
// fetched: 服务器最后一次取到的时间, now: 服务器现在的时间}（时间都是秒）。只读存着的；还没存过回 503
export async function predator(env) {
  const row = await env.DB.prepare("SELECT body, made_at FROM summary WHERE name = ?").bind(NAME).first();
  const headers = { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" };
  if (!row) return new Response(JSON.stringify({ ok: false, error: "not ready" }), { status: 503, headers });
  const body = { ...JSON.parse(row.body), fetched: Math.floor(Date.parse(row.made_at) / 1000), now: Math.floor(Date.now() / 1000) };
  return new Response(JSON.stringify(body), { headers });
}
