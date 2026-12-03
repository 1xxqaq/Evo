// 测 client_ip.js（香港备用线路：Worker 什么时候认香港转过来的玩家 IP）。运行：node server/relay/test.mjs
import { clientIp, viaRelay } from "./client_ip.js";

let passed = 0;
let failed = 0;
function check(name, got, want) {
  if (got === want) { passed += 1; return; }
  failed += 1;
  console.log(`✗ ${name}：得到 ${JSON.stringify(got)}，应该是 ${JSON.stringify(want)}`);
}

const SECRET = "a".repeat(64);
const env = { RELAY_SECRET: SECRET };
const req = (headers) => new Request("https://account.evotracker.cn/v1/code", { headers });
const HK = "47.242.57.106";

// 直连：只看 CF-Connecting-IP
check("直连", clientIp(req({ "CF-Connecting-IP": "1.2.3.4" }), env), "1.2.3.4");
check("直连、自己带了玩家 IP 但没口令", clientIp(req({ "CF-Connecting-IP": "1.2.3.4", "X-Evo-Client-IP": "9.9.9.9" }), env), "1.2.3.4");
check("口令不对", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "9.9.9.9", "X-Evo-Relay": "b".repeat(64) }), env), HK);
check("口令短一截", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "9.9.9.9", "X-Evo-Relay": SECRET.slice(1) }), env), HK);
check("口令是空的", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "9.9.9.9", "X-Evo-Relay": "" }), env), HK);

// 经香港：口令对上才认
check("经香港 IPv4", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "36.112.3.4", "X-Evo-Relay": SECRET }), env), "36.112.3.4");
check("经香港 IPv6", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "240e:3a1:4c2::1", "X-Evo-Relay": SECRET }), env), "240e:3a1:4c2::1");
check("经香港、IP 前后有空格", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": " 36.112.3.4 ", "X-Evo-Relay": SECRET }), env), "36.112.3.4");
check("经香港、IP 格式不对就用香港的", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "1.2.3.4, 5.6.7.8", "X-Evo-Relay": SECRET }), env), HK);
check("经香港、没带 IP", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Relay": SECRET }), env), HK);
check("经香港、IP 是一串字母", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "unknown", "X-Evo-Relay": SECRET }), env), HK);

// 没设口令（测试、本机运行）：和以前一样
check("没设口令", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "9.9.9.9", "X-Evo-Relay": SECRET }), {}), HK);
check("口令设成空字符串", clientIp(req({ "CF-Connecting-IP": HK, "X-Evo-Client-IP": "9.9.9.9", "X-Evo-Relay": "" }), { RELAY_SECRET: "" }), HK);
check("env 是 undefined", clientIp(req({ "CF-Connecting-IP": "1.2.3.4" }), undefined), "1.2.3.4");

// 没有 CF-Connecting-IP 时的默认值
check("默认 unknown", clientIp(req({}), env), "unknown");
check("自己给默认值", clientIp(req({}), env, ""), "");

check("viaRelay 对", viaRelay(req({ "X-Evo-Relay": SECRET }), env), true);
check("viaRelay 不对", viaRelay(req({ "X-Evo-Relay": "x" }), env), false);
check("viaRelay 没口令", viaRelay(req({ "X-Evo-Relay": SECRET }), {}), false);

console.log(`client_ip：${passed} 项通过，${failed} 项没过`);
if (failed) process.exit(1);
