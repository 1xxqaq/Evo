// 后台「反馈」页的数据（2026-11-30 用户决定）：玩家在 Evo 反馈版发的反馈，存在统计服务器的数据库 evo-stats 里
// （表见 server/stats/feedback.sql，玩家发帖、顶、举报在 server/stats/feedback.js）。这里用后台已有的绑定 STATS 直接读写那三张表：
// 回复、改状态（待处理 / 处理中 / 已解决 / 不做了 / 重复）、藏起来 / 放出来、看被举报的、删帖、下载附带的日志。
// 谁能做什么（用户 11-30 定的）：登录了都能看；管理员和编辑能回复、改状态、藏、删，也能看到日志短码、下载日志；只读的只能看。
// 回复在 Evo 里写回复人的名字（后台里的名字，用户定的）。
// 改了以后玩家最慢 CACHE_SECONDS 秒看到（统计服务器的列表有缓存，这边清不掉那边的）。
// 日志在不公开的 R2 存储桶 evo-logs（绑定 LOGS，和统计服务器收日志的是同一个），30 天自动删除。

import { CACHE_SECONDS, KINDS, OPEN_STATUSES, REPLY_MAX, STATUSES, cleanText } from "../stats/feedback.js";
import { Refuse } from "./store.js";

export { CACHE_SECONDS, KINDS, REPLY_MAX, STATUSES };
export const KIND_NAMES = { bug: "问题", idea: "想要的功能", other: "其他" };
export const STATUS_NAMES = { open: "待处理", doing: "处理中", done: "已解决", wontfix: "不做了", duplicate: "重复" };
// 被举报的（2026-12-04）：玩家举报不再自动藏（反馈编号是 Evo 自己随机生成的，一个人换几个编号就能藏掉别人的帖子），
// 有人举报、还没藏、后台还没点"没问题"的都在这里等人看：该藏就藏，没问题就点"没问题"（以后再有人举报也不再进来）
export const VIEWS = { open: "没解决的", reported: "被举报的", closed: "解决了的", hidden: "藏起来的", all: "全部" };
export const LOG_DAYS = 30;
const PAGE = 200;
const LOG_CODE = /^[A-Z2-9]{6}$/;

function db(env) {
  if (!env.STATS) throw new Refuse("后台没有连上统计服务器的数据库（wrangler.toml 的 STATS）");
  return env.STATS;
}

// 各分页有几条（标签上的数）
export async function feedbackCounts(env) {
  const { results } = await db(env).prepare(
    "SELECT hidden, status, (reports > 0 AND kept = 0) AS flagged, COUNT(*) AS n FROM feedback GROUP BY hidden, status, flagged",
  ).all();
  const counts = { open: 0, reported: 0, closed: 0, hidden: 0, all: 0 };
  for (const r of results) {
    counts.all += r.n;
    if (r.hidden) counts.hidden += r.n;
    else if (OPEN_STATUSES.includes(r.status)) counts.open += r.n;
    else counts.closed += r.n;
    if (!r.hidden && r.flagged) counts.reported += r.n;
  }
  return counts;
}

// 一个分页的反馈：没解决的按顶的人数排（多的在前），别的按最后改的时间（新的在前）。kind、q（标题、内容里找）可以筛
export async function feedbackList(env, { view = "open", kind = "", q = "" } = {}) {
  const where = [];
  const args = [];
  if (view === "open") where.push(`hidden = 0 AND status IN (${OPEN_STATUSES.map(() => "?").join(", ")})`), args.push(...OPEN_STATUSES);
  else if (view === "closed") where.push(`hidden = 0 AND status NOT IN (${OPEN_STATUSES.map(() => "?").join(", ")})`), args.push(...OPEN_STATUSES);
  else if (view === "hidden") where.push("hidden = 1");
  else if (view === "reported") where.push("hidden = 0 AND kept = 0 AND reports > 0");
  if (KINDS.includes(kind)) where.push("kind = ?"), args.push(kind);
  const words = String(q ?? "").trim().slice(0, 40);
  if (words) {
    where.push("(instr(title, ?) > 0 OR instr(body, ?) > 0 OR CAST(id AS TEXT) = ?)");
    args.push(words, words, words.replace(/^#/, ""));
  }
  const order = view === "open" ? "votes DESC, id DESC" : view === "reported" ? "reports DESC, id DESC"
    : "coalesce(updated_at, created_at) DESC, id DESC";
  const { results } = await db(env).prepare(
    `SELECT * FROM feedback ${where.length ? `WHERE ${where.join(" AND ")}` : ""} ORDER BY ${order} LIMIT ${PAGE}`,
  ).bind(...args).all();
  return results;
}

export async function feedbackPost(env, n) {
  return db(env).prepare("SELECT * FROM feedback WHERE id = ?").bind(n).first();
}

async function mustExist(env, n) {
  const row = await feedbackPost(env, n);
  if (!row) throw new Refuse(`没有第 ${n} 条（可能刚被删了）`);
  return row;
}

// 保存回复和状态。回复空着 = 去掉回复；回复改了才换回复人和时间。状态是"重复"时要写和第几条重复（要真有那一条、不能是自己）
export async function saveFeedback(env, me, n, form, now = Date.now()) {
  const row = await mustExist(env, n);
  const status = form.status ?? row.status;
  if (!STATUSES.includes(status)) throw new Refuse("状态不认识");
  let dup = null;
  if (status === "duplicate") {
    dup = Number.parseInt(String(form.dup_of ?? "").replace(/^#/, ""), 10);
    if (!Number.isInteger(dup) || dup < 1) throw new Refuse("状态选了\"重复\"：在\"和第几条重复\"里填编号");
    if (dup === n) throw new Refuse("不能和自己重复");
    if (!(await feedbackPost(env, dup))) throw new Refuse(`没有第 ${dup} 条，填的编号不对`);
  }
  const reply = cleanText(form.reply ?? "", REPLY_MAX, true);
  if (reply === null) throw new Refuse(`回复最多 ${REPLY_MAX} 个字`);
  const at = new Date(now).toISOString();
  const replyChanged = (reply || null) !== (row.reply || null);
  if (status === row.status && dup === row.dup_of && !replyChanged) return false;
  await db(env).prepare(
    `UPDATE feedback SET status = ?, dup_of = ?, reply = ?, reply_by = ?, replied_at = ?, updated_at = ? WHERE id = ?`,
  ).bind(status, dup, reply || null, reply ? (replyChanged ? me.name : row.reply_by) : null,
         reply ? (replyChanged ? at : row.replied_at) : null, at, n).run();
  return true;
}

// 藏起来（玩家看不到）/ 放出来、没问题（同时记下"看过了，没问题"：不再进「被举报的」）
export async function hideFeedback(env, n, hide, now = Date.now()) {
  await mustExist(env, n);
  await db(env).prepare(`UPDATE feedback SET hidden = ?, ${hide ? "" : "kept = 1, "}updated_at = ? WHERE id = ?`)
    .bind(hide ? 1 : 0, new Date(now).toISOString(), n).run();
}

export async function deleteFeedback(env, n) {
  await mustExist(env, n);
  await db(env).batch([
    db(env).prepare("DELETE FROM feedback_votes WHERE post = ?").bind(n),
    db(env).prepare("DELETE FROM feedback_reports WHERE post = ?").bind(n),
    db(env).prepare("DELETE FROM feedback WHERE id = ?").bind(n),
  ]);
}

// 日志过没过期（存储桶 30 天自动删，按发帖时间算）
export function logExpired(row, now = Date.now()) {
  return now - Date.parse(row.created_at) > LOG_DAYS * 24 * 3600 * 1000;
}

// 附带的日志：{code, object}；没附、过期了、存储桶里没有了返回 null
export async function logFile(env, n) {
  const row = await feedbackPost(env, n);
  if (!row?.log_code || !LOG_CODE.test(row.log_code) || !env.LOGS) return null;
  const object = await env.LOGS.get(`${row.log_code}.zip`);
  return object ? { code: row.log_code, object } : null;
}
