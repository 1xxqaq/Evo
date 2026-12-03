// 玩家的 IP（香港备用线路第 2 步，2026-12-04；为什么见 docs/底座.md「香港备用线路」，转发那边见 server/relay/Caddyfile）。
//
// 直连时就是 Cloudflare 给的 CF-Connecting-IP。经香港的服务器（*.cnevo.cn）转过来时，CF-Connecting-IP 是香港那台服务器的
// （所有走香港的玩家都一样，按它限速会互相挡住），玩家的 IP 在 X-Evo-Client-IP 里。只有 X-Evo-Relay 和口令对上才认它：
// 口令是 Worker 的 secret RELAY_SECRET，和香港服务器 /etc/caddy/relay.env 里的 EVO_RELAY_SECRET 一样（香港那边会换掉玩家自己带的
// 这两个头）。没设口令（测试、本机运行）时只认 CF-Connecting-IP，和以前一样。
//
// 用它的：账户服务器（发验证码、登录、其余接口按 IP 限速）、素材池和方案分享（转给账户服务器时带上玩家的 IP，素材池的人机验证）、
// 统计服务器的反馈版和发送日志（按 IP 限速）。IP 只用来限速，不存。测试：node server/relay/test.mjs

const IPV4 = /^(?:\d{1,3}\.){3}\d{1,3}$/;
const IPV6 = /^[0-9a-fA-F:.]{2,45}$/;  // 只看字符（含 :: 和最后一段写成 IPv4 的），不细查

// 比口令：哪一位不一样花的时间都一样，猜不出前几位对没对
function sameText(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length === 0 || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

// 这个请求是不是经香港备用线路来的（口令对得上）
export function viaRelay(request, env) {
  const secret = env && env.RELAY_SECRET;
  return typeof secret === "string" && secret !== "" && sameText(request.headers.get("X-Evo-Relay") || "", secret);
}

// 玩家的 IP；连 CF-Connecting-IP 都没有（测试）时回 fallback
export function clientIp(request, env, fallback = "unknown") {
  const direct = request.headers.get("CF-Connecting-IP") || fallback;
  if (!viaRelay(request, env)) return direct;
  const ip = (request.headers.get("X-Evo-Client-IP") || "").trim();
  return IPV4.test(ip) || (ip.includes(":") && IPV6.test(ip)) ? ip : direct;
}
