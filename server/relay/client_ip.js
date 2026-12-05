// 玩家的 IP（香港备用线路第 2 步，2026-12-04；为什么见 docs/底座.md「香港备用线路」，转发那边见 server/relay/Caddyfile）。
//
// 直连时就是 Cloudflare 给的 CF-Connecting-IP。经香港的服务器（*.cnevo.cn）转过来时，CF-Connecting-IP 是香港那台服务器的
// （所有走香港的玩家都一样，按它限速会互相挡住），玩家的 IP 在 X-Evo-Client-IP 里。只有 X-Evo-Relay 和口令对上才认它：
// 口令是 Worker 的 secret RELAY_SECRET，和香港服务器 /etc/caddy/relay.env 里的 EVO_RELAY_SECRET 一样（香港那边会换掉玩家自己带的
// 这两个头）。没设口令（测试、本机运行）时只认 CF-Connecting-IP，和以前一样。
//
// 用它的：账户服务器（发验证码、登录、其余接口按 IP 限速）、素材池和方案分享（转给账户服务器时带上玩家的 IP，素材池的人机验证）、
// 统计服务器的反馈版和发送日志（按 IP 限速）、组队大厅（建车按 IP 限速，转给账户服务器时带上玩家的 IP）。IP 只用来限速，不存。限速的键用下面的 rateKey（IPv6 按 /64 算）。
// 测试：node server/relay/test.mjs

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

// ---------- 限速用的键（2026-12-04 安全修复）----------
// 按 IP 限速时不直接用 IP：IPv4 用整个地址；IPv6 只取前 64 位（/64），写成 "2408:8207:1:2::/64"。
// 运营商一般给一户人家一整段 /64，段里的地址随便换，按整个 IPv6 地址限速等于没限。
// IPv4 映射的 IPv6（::ffff:1.2.3.4）当 IPv4。认不出的原样用（照样能限速，只是不归并）。键只给 Cloudflare 的限速绑定用，不存

// IPv6 → 8 段数字；格式不对回 null（含 :: 缩写、最后两段写成 IPv4 的写法）
function ipv6Groups(text) {
  let s = text;
  const v4 = /(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(s);
  if (v4) {
    const b = v4.slice(1).map(Number);
    if (b.some((n) => n > 255)) return null;
    s = `${s.slice(0, v4.index)}${((b[0] << 8) | b[1]).toString(16)}:${((b[2] << 8) | b[3]).toString(16)}`;
  }
  const halves = s.split("::");
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(":") : [];
  const tail = halves.length === 2 && halves[1] ? halves[1].split(":") : [];
  const missing = 8 - head.length - tail.length;
  if (halves.length === 2 ? missing < 1 : missing !== 0) return null;
  const groups = [...head, ...Array(halves.length === 2 ? missing : 0).fill("0"), ...tail];
  if (!groups.every((g) => /^[0-9a-f]{1,4}$/.test(g))) return null;
  return groups.map((g) => parseInt(g, 16));
}

export function ipKey(ip) {
  const s = String(ip ?? "").trim().toLowerCase().split("%")[0];  // %eth0 这种网卡后缀去掉
  if (!s) return "unknown";
  if (IPV4.test(s) || !s.includes(":")) return s;
  const g = ipv6Groups(s);
  if (!g) return s;
  if (g.slice(0, 5).every((n) => n === 0) && g[5] === 0xffff) {
    return `${g[6] >> 8}.${g[6] & 255}.${g[7] >> 8}.${g[7] & 255}`;
  }
  return `${g.slice(0, 4).map((n) => n.toString(16)).join(":")}::/64`;
}

// 这个请求按 IP 限速时用的键（经香港备用线路来的按玩家的真实 IP 算）
export function rateKey(request, env) {
  return ipKey(clientIp(request, env));
}
