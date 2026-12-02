// Evo 账户服务器（2026-12-01 用户决定做账户系统，见 docs/底座.md"Evo 账户和云备份"）：Cloudflare Worker，
// 地址 https://account.evotracker.cn。和统计服务器（server/stats）分开放：账户认得出是谁，匿名统计不能和它对上。
//
// 登录只用邮箱验证码（不用密码，第一次登录就是注册；12-01 用户定的，不做 Steam）。登录以后 Evo 拿到一把登录钥匙
// （43 个字母数字），之后每个请求带 Authorization: Bearer <钥匙>。服务器只存钥匙的 SHA-256：数据库被人看到也拿不到能登录的东西。
// 账户、登录钥匙、验证码存在 D1 数据库 evo-account（表见 schema.sql）；云备份存在不公开的 R2 存储桶 evo-sync。
//
// 接口（都回 JSON；出错回 {ok: false, error: 代号}，Evo 换成给玩家看的话，见 code/account.py 的 ERRORS）：
// - POST /v1/code {email}：给这个邮箱发 6 位验证码（CODE_MINUTES 分钟有效）。同一个邮箱 1 分钟 1 次、1 小时 SENDS_PER_HOUR 次，
//   同一个 IP 1 分钟 5 次（CODE_LIMITER）。回 {ok, wait: 再过几秒能重新发}
// - POST /v1/login {email, code, device, label, nickname?}：核对验证码，对了回 {ok, token, account}；邮箱还没有账户就新建一个
//   （nickname 是 Evo 建议的昵称：最常打的游戏账号的名字；没有就用邮箱 @ 前面那段）。一个验证码输错 MAX_TRIES 次就作废
// - GET  /v1/me：{ok, account: {id, email, nickname, created}}
// - POST /v1/me {nickname}：改昵称（1–16 个字；现在只有自己看得到，不审核）
// - POST /v1/email/code {email}：换邮箱第一步，给新邮箱发验证码；POST /v1/email {email, code}：核对以后换成新邮箱
// - POST /v1/logout：这把钥匙作废（这台电脑退出登录；云端的备份还在）
// - POST /v1/delete：注销：删掉账户、所有登录钥匙、所有云备份，和素材池里这个账户贡献的素材（先删素材池，见 deleteAccount）。
//   回 {ok, backups: 删了几份备份, contributions: 素材池删了几份}；素材池没删掉回 503 pool_failed，账户原样不动
// - PUT  /v1/backup：上传一份数据库备份（请求体是 gzip 压缩的 SQLite 数据库，最多 MAX_BACKUP）。头里写 X-Evo-Device（这台电脑的编号）、
//   X-Evo-Label（电脑的名字）、X-Evo-Matches（几局）、X-Evo-Last（最后一局结束的时间）、X-Evo-Version、X-Evo-Schema（表结构版本）。
//   每台电脑每天（UTC）一份，同一天再传就盖掉；每台电脑只留最近 KEEP_DAYS 份（上传了一份坏的，还能退回前几天的）
// - GET  /v1/backups：这个账户所有电脑的备份，新的在前 {ok, backups: [{device, label, day, at, size, matches, last, version, schema}]}
// - GET  /v1/backup?device=…&day=…：下载一份备份（原样的 gzip）
// 不存 IP 地址、不写日志、不放 Cookie；不回 CORS 头（网页里的脚本没法调）。
// 定时任务（每天一次）：删掉一天以前的发信记录和过期的验证码。
//
// 部署见 wrangler.toml 开头；测试：node server/account/test.mjs（不用 wrangler、不联网）

export const CODE_MINUTES = 10;
export const MAX_TRIES = 5;
export const RESEND_SECONDS = 60;
export const SENDS_PER_HOUR = 5;
export const KEEP_DAYS = 7;
export const MAX_BACKUP = 50 * 1024 * 1024;
export const MAX_SESSIONS = 20;      // 一个账户最多同时在几台电脑上登录，多了挤掉最久没用的
export const NICK_MAX = 16;
export const SENDER = { email: "noreply@evotracker.cn", name: "Evo" };
const MAX_JSON = 4096;
const TOUCH_MS = 12 * 3600 * 1000;   // 登录钥匙最多 12 小时记一次"最后用过"（每个请求都写太浪费）
const DAY_MS = 24 * 3600 * 1000;

// 邮箱只收常见的字符（@ 前面：字母、数字、. _ % + -；后面：几段字母数字连字符，最后一段是字母或 xn-- 开头的中文域名）。
// 2026-12-02 改严的：发出去退信的多了，Cloudflare 的发信信誉变差（2% 以上算有风险），每天的发信额度涨得慢
const EMAIL = /^[a-z0-9._%+-]{1,64}@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:[a-z]{2,}|xn--[a-z0-9-]+)$/;
// 常用邮箱：后缀和它们差一个字（多一个、少一个、错一个，或相邻两个颠倒）的当作写错了，不发信。
// 上线第一天 13 封退信里至少 5 封是这样：qq.cpm、qq.coom、qq.cim、icoud.com，还有带引号的 qq.com'（上面的字符那条拦）
const COMMON_DOMAINS = new Set([
  "qq.com", "foxmail.com", "163.com", "126.com", "yeah.net", "139.com", "189.cn", "sina.com", "sina.cn", "sohu.com",
  "aliyun.com", "gmail.com", "outlook.com", "hotmail.com", "live.com", "icloud.com", "yahoo.com",
]);
const REAL_DOMAINS = new Set(["mail.com", "email.com", "ymail.com"]);  // 和上面差一个字、但确实是别家的邮箱
const DEVICE = /^[0-9a-f]{32}$/;
const ACCOUNT = /^[0-9a-f]{32}$/;
const TOKEN = /^[A-Za-z0-9_-]{43}$/;
const CODE = /^\d{6}$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const VERSION = /^[0-9A-Za-z.\-]{1,20}$/;
const CONTROL = new RegExp("[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]", "g");

function reply(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}
const fail = (error, status = 400, extra = {}) => reply({ ok: false, error, ...extra }, status);

export async function sha256(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function randomHex(bytes) {
  return [...crypto.getRandomValues(new Uint8Array(bytes))].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// 登录钥匙：32 个随机字节，写成 43 个字母数字（base64url）
export function newToken() {
  const raw = crypto.getRandomValues(new Uint8Array(32));
  return btoa(String.fromCharCode(...raw)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

// 6 位验证码：随机字节里丢掉 4000000000 及以上的（每个数的机会一样大）
export function newCode() {
  for (;;) {
    const n = crypto.getRandomValues(new Uint32Array(1))[0];
    if (n < 4000000000) return String(n % 1000000).padStart(6, "0");
  }
}

// 两个字符串是不是只差一个字：多一个、少一个、错一个，或相邻两个颠倒（一样的不算）
export function oneEditApart(a, b) {
  if (a === b || Math.abs(a.length - b.length) > 1) return false;
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i += 1;
  if (a.length > b.length) return a.slice(i + 1) === b.slice(i);
  if (a.length < b.length) return a.slice(i) === b.slice(i + 1);
  return a.slice(i + 1) === b.slice(i + 1)
    || (a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2));
}

// 发验证码、登录、换邮箱都用这个（四处一样严，发出去的验证码登录时一定对得上）。不收的回 bad_email（0.8.0 显示"邮箱格式不对"）
export function cleanEmail(value) {
  if (typeof value !== "string") return null;
  const email = value.trim().toLowerCase();
  if (email.length > 254 || !EMAIL.test(email)) return null;
  const [local, domain] = email.split("@");
  if (local.startsWith(".") || local.endsWith(".") || local.includes("..")) return null;
  if (!COMMON_DOMAINS.has(domain) && !REAL_DOMAINS.has(domain)
      && [...COMMON_DOMAINS].some((common) => oneEditApart(domain, common))) return null;
  return email;
}

// 昵称、电脑的名字：连续的空白（含换行）合成一个空格，再去掉控制字符和看不见的字符；太长截掉（按字算，不按字节）
export function cleanText(value, max) {
  if (typeof value !== "string") return "";
  const text = value.replace(/\s+/g, " ").replace(CONTROL, "").trim();
  return [...text].slice(0, max).join("");
}

const codeHash = (email, purpose, code) => sha256(`${email}|${purpose}|${code}`);
const ipOf = (request) => request.headers.get("CF-Connecting-IP") || "unknown";

async function limited(limiter, request) {
  if (!limiter) return false;  // 测试、本机运行时没有限速绑定
  const { success } = await limiter.limit({ key: ipOf(request) });
  return !success;
}

async function readJson(request) {
  const raw = await request.text();
  if (raw.length > MAX_JSON) return null;
  try {
    const body = JSON.parse(raw);
    return body && typeof body === "object" && !Array.isArray(body) ? body : null;
  } catch {
    return null;
  }
}

// 一边读一边数，超过 max 就停（不先把整个请求读进内存）；超了返回 null
async function readCapped(request, max) {
  if (!request.body) return new Uint8Array(0);
  const reader = request.body.getReader();
  const parts = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > max) {
      await reader.cancel();
      return null;
    }
    parts.push(value);
  }
  const out = new Uint8Array(size);
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.byteLength;
  }
  return out;
}

function accountView(row) {
  return { id: row.id, email: row.email, nickname: row.nickname, created: row.created_at };
}

// ---------- 验证码 ----------

// 邮件里的口号"APEX 爱好家"（12-01 用户要的，和官网的一样；蓝色用官网的 --blue）
export const SLOGAN = "APEX 爱好家";

function mailBody(code, purpose) {
  const what = purpose === "change" ? "换绑邮箱" : "登录";
  const who = what === "登录" ? "登录 Evo" : "给 Evo 账户换邮箱";
  const text = `Evo · ${SLOGAN}\n\n你的 Evo ${what}验证码是 ${code}，${CODE_MINUTES} 分钟内有效。\n\n`
    + `如果不是你本人在${who}，不用理会这封邮件。\n\n— Evo · ${SLOGAN}（evotracker.cn）`;
  const html = `<div style="font-family:'Microsoft YaHei',sans-serif;font-size:15px;line-height:1.7;color:#17191E">`
    + `<p style="margin:0 0 20px;font-size:18px;font-weight:700;letter-spacing:2px">EVO`
    + `<span style="margin-left:10px;color:#0F47C4;letter-spacing:1px">${SLOGAN}</span></p>`
    + `<p>你的 Evo ${what}验证码是</p>`
    + `<p style="font-size:30px;font-weight:700;letter-spacing:8px;margin:8px 0 16px">${code}</p>`
    + `<p>${CODE_MINUTES} 分钟内有效。如果不是你本人在${who}，不用理会这封邮件。</p>`
    + `<p style="color:#5F6670;font-size:13px">— Evo · ${SLOGAN}（evotracker.cn）</p></div>`;
  return { subject: `Evo ${what}验证码：${code}`, text, html };
}

// 发一个验证码：先查限速，再发信，发出去了才存验证码（发信失败的也记一次发信记录，算进 1 小时的次数）
async function sendCode(env, request, email, purpose, accountId = null) {
  if (await limited(env.CODE_LIMITER, request)) return fail("too_often", 429, { wait: RESEND_SECONDS });
  const now = Date.now();
  const last = await env.DB.prepare("SELECT sent_at FROM codes WHERE email = ? AND purpose = ?").bind(email, purpose).first();
  if (last && now - last.sent_at < RESEND_SECONDS * 1000) {
    return fail("too_often", 429, { wait: Math.ceil((RESEND_SECONDS * 1000 - (now - last.sent_at)) / 1000) });
  }
  const sends = await env.DB.prepare("SELECT COUNT(*) AS n, MIN(at) AS first FROM code_sends WHERE email = ? AND at > ?")
    .bind(email, now - 3600 * 1000).first();
  if (sends && sends.n >= SENDS_PER_HOUR) {
    return fail("too_often", 429, { wait: Math.ceil((sends.first + 3600 * 1000 - now) / 1000) });
  }
  await env.DB.prepare("INSERT INTO code_sends (email, at) VALUES (?, ?)").bind(email, now).run();
  const code = newCode();
  if (!env.EMAIL) return fail("send_failed", 503);
  try {
    await env.EMAIL.send({ to: email, from: SENDER, ...mailBody(code, purpose) });
  } catch (e) {
    const busy = e && (e.code === "E_RATE_LIMIT_EXCEEDED" || e.code === "E_DAILY_LIMIT_EXCEEDED");
    return fail(busy ? "busy" : "send_failed", 503);
  }
  await env.DB.prepare(
    "INSERT INTO codes (email, purpose, h, account_id, expires_at, tries, sent_at) VALUES (?, ?, ?, ?, ?, 0, ?) "
    + "ON CONFLICT (email, purpose) DO UPDATE SET h = excluded.h, account_id = excluded.account_id, "
    + "expires_at = excluded.expires_at, tries = 0, sent_at = excluded.sent_at",
  ).bind(email, purpose, await codeHash(email, purpose, code), accountId, now + CODE_MINUTES * 60 * 1000, now).run();
  return reply({ ok: true, wait: RESEND_SECONDS });
}

// 核对验证码：对了删掉（只能用一次），回 null；不对回出错的回答（输错 MAX_TRIES 次作废）
async function checkCode(env, email, purpose, code, accountId = null) {
  const row = await env.DB.prepare("SELECT * FROM codes WHERE email = ? AND purpose = ?").bind(email, purpose).first();
  if (!row || (purpose === "change" && row.account_id !== accountId)) return fail("no_code");
  if (row.expires_at < Date.now()) {
    await env.DB.prepare("DELETE FROM codes WHERE email = ? AND purpose = ?").bind(email, purpose).run();
    return fail("expired");
  }
  if (!CODE.test(code) || (await codeHash(email, purpose, code)) !== row.h) {
    if (row.tries + 1 >= MAX_TRIES) {
      await env.DB.prepare("DELETE FROM codes WHERE email = ? AND purpose = ?").bind(email, purpose).run();
      return fail("too_many_tries");
    }
    await env.DB.prepare("UPDATE codes SET tries = tries + 1 WHERE email = ? AND purpose = ?").bind(email, purpose).run();
    return fail("bad_code", 400, { left: MAX_TRIES - row.tries - 1 });
  }
  await env.DB.prepare("DELETE FROM codes WHERE email = ? AND purpose = ?").bind(email, purpose).run();
  return null;
}

// ---------- 登录 ----------

async function login(env, request) {
  if (await limited(env.LOGIN_LIMITER, request)) return fail("too_often", 429, { wait: 60 });
  const body = await readJson(request);
  const email = cleanEmail(body?.email);
  if (!email) return fail("bad_email");
  const device = typeof body.device === "string" && DEVICE.test(body.device) ? body.device : null;
  if (!device) return fail("bad_request");
  const wrong = await checkCode(env, email, "login", typeof body.code === "string" ? body.code.trim() : "");
  if (wrong) return wrong;
  const now = Date.now();
  let account = await env.DB.prepare("SELECT * FROM accounts WHERE email = ?").bind(email).first();
  if (!account) {
    const nickname = cleanText(body.nickname, NICK_MAX) || cleanText(email.split("@")[0], NICK_MAX) || "玩家";
    account = { id: randomHex(16), email, nickname, created_at: now, seen_at: now };
    await env.DB.prepare("INSERT INTO accounts (id, email, nickname, created_at, seen_at) VALUES (?, ?, ?, ?, ?)")
      .bind(account.id, email, nickname, now, now).run();
  }
  const token = newToken();
  const label = cleanText(body.label, 40) || "电脑";
  await env.DB.batch([
    env.DB.prepare("INSERT INTO sessions (h, account_id, device, label, created_at, seen_at) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(await sha256(token), account.id, device, label, now, now),
    // 同一台电脑以前登录过的钥匙作废（重新登录就换一把新的）
    env.DB.prepare("DELETE FROM sessions WHERE account_id = ? AND device = ? AND created_at < ?").bind(account.id, device, now),
    env.DB.prepare(`DELETE FROM sessions WHERE account_id = ? AND h NOT IN (SELECT h FROM sessions WHERE account_id = ?
      ORDER BY seen_at DESC LIMIT ${MAX_SESSIONS})`).bind(account.id, account.id),
    env.DB.prepare("UPDATE accounts SET seen_at = ? WHERE id = ?").bind(now, account.id),
  ]);
  return reply({ ok: true, token, account: accountView(account) });
}

// 请求里的登录钥匙 → {account, session}；没带、不对、作废了都是 null
async function signedIn(env, request) {
  const match = /^Bearer (\S+)$/.exec(request.headers.get("Authorization") || "");
  if (!match || !TOKEN.test(match[1])) return null;
  const h = await sha256(match[1]);
  const row = await env.DB.prepare(
    "SELECT s.h, s.device, s.label, s.seen_at AS s_seen, a.* FROM sessions s JOIN accounts a ON a.id = s.account_id WHERE s.h = ?",
  ).bind(h).first();
  if (!row) return null;
  const now = Date.now();
  if (now - row.s_seen > TOUCH_MS) {
    await env.DB.batch([
      env.DB.prepare("UPDATE sessions SET seen_at = ? WHERE h = ?").bind(now, h),
      env.DB.prepare("UPDATE accounts SET seen_at = ? WHERE id = ?").bind(now, row.id),
    ]);
  }
  return { account: row, session: { h, device: row.device, label: row.label } };
}

// ---------- 云备份 ----------

const backupPrefix = (accountId, device) => `b/${accountId}/${device ? device + "/" : ""}`;

async function listAll(bucket, prefix) {
  const out = [];
  let cursor;
  do {
    const page = await bucket.list({ prefix, cursor, include: ["customMetadata"] });
    out.push(...page.objects);
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);
  return out;
}

// 电脑的名字可能有中文：Evo 用百分号编码放进头里（头里只能是英文字符），这里解开；格式不对当作没写
function decodeHeader(value) {
  try {
    return value ? decodeURIComponent(value) : "";
  } catch {
    return "";
  }
}

function headerInt(request, name, [low, high]) {
  const value = Number(request.headers.get(name));
  return Number.isInteger(value) && value >= low && value <= high ? value : null;
}

async function putBackup(env, request, me) {
  const device = request.headers.get("X-Evo-Device") || "";
  if (!DEVICE.test(device)) return fail("bad_request");
  const body = await readCapped(request, MAX_BACKUP);
  if (body === null) return fail("too_big", 413);
  if (body.length < 18 || body[0] !== 0x1f || body[1] !== 0x8b) return fail("bad_request");  // 不是 gzip
  const version = request.headers.get("X-Evo-Version") || "";
  const meta = {
    label: cleanText(decodeHeader(request.headers.get("X-Evo-Label")), 40) || me.session.label,
    matches: String(headerInt(request, "X-Evo-Matches", [0, 10000000]) ?? ""),
    last: cleanText(request.headers.get("X-Evo-Last") || "", 32),
    version: VERSION.test(version) ? version : "",
    schema: String(headerInt(request, "X-Evo-Schema", [0, 999]) ?? ""),
    at: String(Date.now()),
  };
  const day = new Date().toISOString().slice(0, 10);
  const prefix = backupPrefix(me.account.id, device);
  await env.SYNC.put(prefix + day + ".gz", body, { httpMetadata: { contentType: "application/gzip" }, customMetadata: meta });
  const old = (await listAll(env.SYNC, prefix)).map((o) => o.key).sort().reverse().slice(KEEP_DAYS);
  if (old.length) await env.SYNC.delete(old);
  return reply({ ok: true, day, at: Number(meta.at), size: body.length });
}

async function listBackups(env, me) {
  const objects = await listAll(env.SYNC, backupPrefix(me.account.id));
  const backups = [];
  for (const o of objects) {
    const m = /^b\/[0-9a-f]{32}\/([0-9a-f]{32})\/(\d{4}-\d{2}-\d{2})\.gz$/.exec(o.key);
    if (!m) continue;
    const c = o.customMetadata || {};
    backups.push({
      device: m[1], day: m[2], size: o.size, at: Number(c.at) || null, label: c.label || "",
      matches: c.matches === "" || c.matches == null ? null : Number(c.matches), last: c.last || "",
      version: c.version || "", schema: c.schema === "" || c.schema == null ? null : Number(c.schema),
      mine: m[1] === me.session.device,
    });
  }
  backups.sort((a, b) => (b.at || 0) - (a.at || 0));
  return reply({ ok: true, backups });
}

async function getBackup(env, url, me) {
  const device = url.searchParams.get("device") || "";
  const day = url.searchParams.get("day") || "";
  if (!DEVICE.test(device) || !DAY.test(day)) return fail("bad_request");
  const object = await env.SYNC.get(backupPrefix(me.account.id, device) + day + ".gz");
  if (!object) return fail("not_found", 404);
  return new Response(object.body, {
    headers: { "Content-Type": "application/gzip", "Cache-Control": "no-store", "Content-Length": String(object.size) },
  });
}

// ---------- 账户 ----------

async function changeNickname(env, request, me) {
  const body = await readJson(request);
  const nickname = cleanText(body?.nickname, NICK_MAX + 1);
  if (!nickname) return fail("bad_nickname");
  if ([...nickname].length > NICK_MAX) return fail("nickname_too_long");
  await env.DB.prepare("UPDATE accounts SET nickname = ? WHERE id = ?").bind(nickname, me.account.id).run();
  return reply({ ok: true, account: accountView({ ...me.account, nickname }) });
}

async function emailCode(env, request, me) {
  const body = await readJson(request);
  const email = cleanEmail(body?.email);
  if (!email) return fail("bad_email");
  if (email === me.account.email) return fail("same_email");
  const taken = await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(email).first();
  if (taken) return fail("email_taken");
  return sendCode(env, request, email, "change", me.account.id);
}

async function changeEmail(env, request, me) {
  const body = await readJson(request);
  const email = cleanEmail(body?.email);
  if (!email) return fail("bad_email");
  const wrong = await checkCode(env, email, "change", typeof body.code === "string" ? body.code.trim() : "", me.account.id);
  if (wrong) return wrong;
  const taken = await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(email).first();
  if (taken) return fail("email_taken");
  await env.DB.prepare("UPDATE accounts SET email = ? WHERE id = ?").bind(email, me.account.id).run();
  return reply({ ok: true, account: accountView({ ...me.account, email }) });
}

async function deleteAccount(env, me) {
  // 素材池（server/pool，2026-12-02 用户定的：注销时贡献的素材一起删）经 service binding 调它的 AccountHooks.deleteAccount。
  // 先删那边：删不掉就整个注销回错、账户原样不动，玩家重试（那边能重复调），不会出现账户没了、素材还在。
  // 没有 POOL 绑定（测试、本机运行）就跳过；线上 wrangler.toml 里绑着
  let contributions = 0;
  if (env.POOL) {
    try {
      contributions = Number((await env.POOL.deleteAccount(me.account.id))?.deleted) || 0;
    } catch {
      return fail("pool_failed", 503);
    }
  }
  const keys = (await listAll(env.SYNC, backupPrefix(me.account.id))).map((o) => o.key);
  for (let i = 0; i < keys.length; i += 1000) await env.SYNC.delete(keys.slice(i, i + 1000));
  await env.DB.batch([
    env.DB.prepare("DELETE FROM sessions WHERE account_id = ?").bind(me.account.id),
    env.DB.prepare("DELETE FROM codes WHERE email = ? OR account_id = ?").bind(me.account.email, me.account.id),
    env.DB.prepare("DELETE FROM accounts WHERE id = ?").bind(me.account.id),
  ]);
  return reply({ ok: true, backups: keys.length, contributions });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const { pathname } = url;
    const method = request.method;
    if (method === "GET" && pathname === "/") {
      return new Response("Evo account server\n", { headers: { "Content-Type": "text/plain; charset=utf-8" } });
    }
    if (method === "POST" && pathname === "/v1/code") {
      const body = await readJson(request);
      const email = cleanEmail(body?.email);
      if (!email) return fail("bad_email");
      return sendCode(env, request, email, "login");
    }
    if (method === "POST" && pathname === "/v1/login") return login(env, request);

    // 下面的都要登录
    const routes = {
      "GET /v1/me": (me) => reply({ ok: true, account: accountView(me.account) }),
      "POST /v1/me": (me) => changeNickname(env, request, me),
      "POST /v1/email/code": (me) => emailCode(env, request, me),
      "POST /v1/email": (me) => changeEmail(env, request, me),
      "POST /v1/logout": async (me) => {
        await env.DB.prepare("DELETE FROM sessions WHERE h = ?").bind(me.session.h).run();
        return reply({ ok: true });
      },
      "POST /v1/delete": (me) => deleteAccount(env, me),
      "PUT /v1/backup": (me) => putBackup(env, request, me),
      "GET /v1/backups": (me) => listBackups(env, me),
      "GET /v1/backup": (me) => getBackup(env, url, me),
    };
    const route = routes[`${method} ${pathname}`];
    if (!route) return fail("not_found", 404);
    if (await limited(env.API_LIMITER, request)) return fail("too_often", 429, { wait: 60 });
    const me = await signedIn(env, request);
    if (!me) return fail("signed_out", 401);
    return route(me);
  },

  async scheduled(event, env) {
    const now = Date.now();
    await env.DB.batch([
      env.DB.prepare("DELETE FROM code_sends WHERE at < ?").bind(now - DAY_MS),
      env.DB.prepare("DELETE FROM codes WHERE expires_at < ?").bind(now),
    ]);
  },
};
