// 收玩家发来的日志（2026-11-29 用户决定）：Evo 设置页「关于 Evo」→「发送日志」，玩家点了、确认了才发（code/send_logs.py）。
// POST /v1/logs：请求体是压缩包本身（Content-Type: application/zip，最多 5 MB），X-Evo-Version 头写 Evo 版本号（可以没有）。
// 收下以后存进不公开的 R2 存储桶 evo-logs（wrangler.toml 绑定成 LOGS），文件名是一个 6 位短码，如 K7Q2F9.zip；
// 回 {"ok": true, "code": "K7Q2F9"}，玩家把短码发到 QQ 群，开发者用 python tools/fetch_logs.py K7Q2F9 下载。
// 存储桶设了 30 天自动删除（生命周期规则，部署时设，见 docs/底座.md"发送日志"）。
//
// 只查格式（大小、是不是压缩包），不解压、不看内容。不存 IP 地址；同一个 IP 一分钟最多发 3 次（Cloudflare 的限速绑定
// LOG_LIMITER，按 IP 数次数，只在 Cloudflare 那边短时间计数，不存下来），挡住有人一直乱发。
// 测试：node server/stats/test_logs.mjs

import { rateKey } from "../relay/client_ip.js";

export const LOGS_PATH = "/v1/logs";
export const MAX_LOG_BYTES = 5 * 1024 * 1024;
// 短码用的字母和数字：去掉容易看错的 I、L、O、0、1（玩家可能是照着屏幕手打的）
export const CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
export const CODE_LENGTH = 6;
export const CODE = new RegExp(`^[${CODE_CHARS}]{${CODE_LENGTH}}$`);
const VERSION = /^[0-9A-Za-z.\-]{1,20}$/;
const ZIP_MAGIC = [0x50, 0x4b, 0x03, 0x04];  // "PK\3\4"：压缩包的开头

function answer(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

export function newCode() {
  // 31 个字符里随机挑：取随机字节时丢掉 248 及以上的（248 = 31 × 8），每个字符的机会一样大
  let code = "";
  while (code.length < CODE_LENGTH) {
    for (const byte of crypto.getRandomValues(new Uint8Array(CODE_LENGTH * 2))) {
      if (byte < 248 && code.length < CODE_LENGTH) code += CODE_CHARS[byte % CODE_CHARS.length];
    }
  }
  return code;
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

export async function receiveLogs(request, env) {
  if (request.method !== "POST") return answer({ ok: false, error: "method not allowed" }, 405);
  if (!(request.headers.get("Content-Type") || "").startsWith("application/zip")) {
    return answer({ ok: false, error: "bad request" }, 400);
  }
  if (Number(request.headers.get("Content-Length") || 0) > MAX_LOG_BYTES) {
    return answer({ ok: false, error: "too large" }, 413);
  }
  if (env.LOG_LIMITER) {
    const { success } = await env.LOG_LIMITER.limit({ key: rateKey(request, env) });  // 经香港备用线路来的认真实 IP；IPv6 按 /64 算
    if (!success) return answer({ ok: false, error: "too many" }, 429);
  }
  const body = await readCapped(request, MAX_LOG_BYTES);
  if (body === null) return answer({ ok: false, error: "too large" }, 413);
  if (body.length < 22 || ZIP_MAGIC.some((b, i) => body[i] !== b)) return answer({ ok: false, error: "bad request" }, 400);
  const raw = request.headers.get("X-Evo-Version") || "";
  const version = VERSION.test(raw) ? raw : "";
  for (let attempt = 0; attempt < 5; attempt += 1) {
    const code = newCode();
    const key = `${code}.zip`;
    if (await env.LOGS.head(key)) continue;  // 撞上了以前的短码（几亿分之一），换一个
    await env.LOGS.put(key, body, {
      httpMetadata: { contentType: "application/zip" },
      customMetadata: { version, received: new Date().toISOString() },
    });
    return answer({ ok: true, code });
  }
  return answer({ ok: false, error: "server error" }, 500);
}
