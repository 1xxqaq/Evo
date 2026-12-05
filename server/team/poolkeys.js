// 素材下载钥匙和下载接口（2026-12-04 用户定的：给协作者批量下载素材池的素材去训练识别）。页面在 pages_pool.js。
//
// 钥匙存在 R2 里的 pool_keys.json（和成员分开，tools/team.py 不碰它）：
//   {"version": 1, "keys": [{"id", "name", "h", "created", "createdBy", "used"}]}
// 只有管理员在「素材」页生成、撤销。钥匙原文只在生成的那一次显示，存的是它的 SHA-256（h），文件被人看到也拿不到能用的钥匙；
// 管理员把钥匙发给对方，对方用同步脚本 tools/pool_sync.py 下载。拿着钥匙只能用下面三个接口，进不了后台的页面。
// used：最后一次用的时刻，一天（北京时间）最多记一次，不是每个请求都写。
//
// 接口（只能 GET，请求头 Authorization: Bearer <钥匙>；不认 Cookie，所以不用防跨站伪造）：
//   GET /api/pool/ids?after=编号     → {ok, items: [[编号, SHA-256], ...], next}：没藏的素材，一页最多 5000 份，next 是 null 时列完了
//   GET /api/pool/rows?ids=a,b,c     → {ok, items: [详情]}：一次最多 100 份；详情没有账户编号、昵称（见 server/pool/pool.js「导出」）
//   GET /api/pool/file/编号          → 文件本身（X-Content-SHA256 是它的 SHA-256）；藏了、删了的回 404
// 钥匙不对 401 {error: "bad_key"}；素材池没接上（本机 wrangler dev 没绑 POOL）503 {error: "no_pool"}。
// 素材都经 service binding 问素材池（wrangler.toml 的 POOL → evo-pool 的 Admin），这里不存素材。

import { Refuse, randomHex, readDoc, updateDoc } from "./store.js";
import { cleanName, hash, newToken, validId, validToken } from "./auth.js";

export const KEYS_FILE = "pool_keys.json";
export const ROWS_MAX = 100;  // 同 server/pool/pool.js 的 EXPORT_ROWS_MAX
const MAX_KEYS = 20;
const BEIJING = 8 * 3600 * 1000;
const ITEM_ID = /^[0-9a-z]{17}$/;  // 素材池的编号（server/pool/pool.js 的 ID）

function empty() {
  return { version: 1, keys: [] };
}

export async function poolKeys(bucket) {
  return (await readDoc(bucket, KEYS_FILE, empty)).data.keys;
}

// 管理员生成一把：返回钥匙原文（只在这一次出现）和记录
export async function createPoolKey(bucket, by, name, now) {
  const clean = cleanName(name);
  const token = newToken();
  const h = await hash(token);
  const key = await updateDoc(bucket, KEYS_FILE, empty, (data) => {
    if (data.keys.length >= MAX_KEYS) throw new Refuse(`下载钥匙最多 ${MAX_KEYS} 把：先撤销几把不用的`);
    const record = { id: randomHex(4), name: clean, h, created: now, createdBy: by.name, used: null };
    data.keys.push(record);
    return record;
  });
  return { token, key };
}

export async function revokePoolKey(bucket, id) {
  if (!validId(id)) throw new Refuse("没有这把钥匙（可能刚被别人撤销了）");
  await updateDoc(bucket, KEYS_FILE, empty, (data) => {
    data.keys = data.keys.filter((k) => k.id !== id);
  });
}

function beijingDay(ms) {
  return new Date(ms + BEIJING).toISOString().slice(0, 10);
}

// 请求头里的钥匙 → 这把钥匙的记录；没带、不对、撤销了都是 null。今天第一次用时记下 used
export async function keyFromRequest(bucket, request, now) {
  const m = /^Bearer (\S+)$/.exec(request.headers.get("Authorization") ?? "");
  if (!m || !validToken(m[1])) return null;
  const h = await hash(m[1]);
  const key = (await poolKeys(bucket)).find((k) => k.h === h);
  if (!key) return null;
  if (!key.used || beijingDay(key.used) !== beijingDay(now)) {
    try {
      await updateDoc(bucket, KEYS_FILE, empty, (data) => {
        const k = data.keys.find((x) => x.h === h);
        if (k) k.used = now;
      });
    } catch {
      // 没记上不要紧，下次再记
    }
  }
  return key;
}

const HEADERS = {
  "Cache-Control": "no-store",
  "X-Content-Type-Options": "nosniff",
  "X-Robots-Tag": "noindex, nofollow",
};

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { ...HEADERS, "Content-Type": "application/json; charset=utf-8" } });
}

export async function poolApi(request, env, url, now) {
  if (request.method !== "GET") return json({ ok: false, error: "method" }, 405);
  const key = await keyFromRequest(env.DATA, request, now);
  if (!key) return json({ ok: false, error: "bad_key" }, 401);
  if (!env.POOL) return json({ ok: false, error: "no_pool" }, 503);
  const path = url.pathname;
  if (path === "/api/pool/ids") {
    const after = url.searchParams.get("after") ?? "";
    return json({ ok: true, ...(await env.POOL.exportIds({ after: ITEM_ID.test(after) ? after : "" })) });
  }
  if (path === "/api/pool/rows") {
    const ids = (url.searchParams.get("ids") ?? "").split(",").filter((id) => ITEM_ID.test(id));
    if (ids.length > ROWS_MAX) return json({ ok: false, error: "too_many" }, 400);
    return json({ ok: true, items: ids.length ? await env.POOL.exportRows(ids) : [] });
  }
  const file = path.match(/^\/api\/pool\/file\/([^/]+)$/);
  if (file && ITEM_ID.test(file[1])) {
    const found = await env.POOL.exportFile(file[1]);
    if (!found) return json({ ok: false, error: "not_found" }, 404);
    return new Response(found.body, { headers: { ...HEADERS, "Content-Type": found.contentType, "X-Content-SHA256": found.sha256 } });
  }
  return json({ ok: false, error: "not_found" }, 404);
}
