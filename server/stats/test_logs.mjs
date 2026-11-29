// 统计服务器收日志（POST /v1/logs，logs.js）的测试：node server/stats/test_logs.mjs（不用 wrangler、不联网）。
// 用假的 R2 存储桶和假的限速绑定：收下压缩包、回短码、存的内容一字不差；不是压缩包、太大、类型不对、GET、限速都不收；
// 短码撞上已有的会换一个；版本号格式不对时不存。

import worker from "./worker.js";
import { CODE, CODE_CHARS, CODE_LENGTH, MAX_LOG_BYTES, newCode } from "./logs.js";

class FakeR2 {
  constructor() { this.objects = new Map(); this.heads = 0; }
  async head(key) { this.heads += 1; return this.objects.has(key) ? { key } : null; }
  async put(key, body, options) { this.objects.set(key, { body: new Uint8Array(body), options }); return { key }; }
}

class FakeLimiter {
  constructor(limit) { this.limit_ = limit; this.counts = new Map(); }
  async limit({ key }) {
    const n = (this.counts.get(key) ?? 0) + 1;
    this.counts.set(key, n);
    return { success: n <= this.limit_ };
  }
}

let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "✓" : "✗"} ${what}`);
  if (!ok) failed += 1;
}

function zipBytes(size = 300) {
  const out = new Uint8Array(size);
  out.set([0x50, 0x4b, 0x03, 0x04]);
  for (let i = 4; i < size; i += 1) out[i] = (i * 7) % 256;
  return out;
}

async function post(env, body, headers = {}) {
  const res = await worker.fetch(new Request("https://stats.test/v1/logs", {
    method: "POST", body, duplex: "half",  // duplex：Node 里请求体是流时要写
    headers: { "Content-Type": "application/zip", "X-Evo-Version": "0.7.6", ...headers },
  }), env, {});
  return [res.status, JSON.parse(await res.text())];
}

const env = { LOGS: new FakeR2(), LOG_LIMITER: new FakeLimiter(3) };
const ip = (n) => ({ "CF-Connecting-IP": `203.0.113.${n}` });

// ---------- 收下 ----------
const body = zipBytes(4000);
const [status, reply] = await post(env, body, ip(1));
check(status === 200 && reply.ok === true && CODE.test(reply.code), `收下了，回短码 ${reply.code}`);
const saved = env.LOGS.objects.get(`${reply.code}.zip`);
check(saved && saved.body.length === body.length && saved.body.every((b, i) => b === body[i]), "存的内容和发的一字不差");
check(saved?.options.customMetadata.version === "0.7.6" && saved.options.httpMetadata.contentType === "application/zip",
      "记下了版本号和类型");
check(!JSON.stringify(saved?.options).includes("203.0.113"), "没有存 IP 地址");

// ---------- 不收 ----------
const [s1] = await post(env, new TextEncoder().encode("hello, this is not a zip file at all"), ip(2));
check(s1 === 400, "不是压缩包：400");
const [s2] = await post(env, zipBytes(10), ip(2));
check(s2 === 400, "太短（比空压缩包还短）：400");
const [s3] = await post(env, body, { ...ip(3), "Content-Type": "application/json" });
check(s3 === 400, "类型不是 application/zip：400");
const [s4] = await post(env, zipBytes(MAX_LOG_BYTES + 1), ip(4));
check(s4 === 413, "超过 5 MB：413");
// 没写 Content-Length（一段一段发的）也要挡住：读到超过就停
const stream = new ReadableStream({
  start(controller) {
    for (let i = 0; i < 6; i += 1) controller.enqueue(zipBytes(1024 * 1024));
    controller.close();
  },
});
const [s5] = await post(env, stream, { ...ip(5) });
check(s5 === 413, "一段一段发、加起来超过 5 MB：413");
const get = await worker.fetch(new Request("https://stats.test/v1/logs"), env, {});
check(get.status === 405, "GET：405");
check(env.LOGS.objects.size === 1, "上面这些都没存");

// ---------- 限速：同一个 IP 一分钟第 4 次不收，别的 IP 照收 ----------
const limited = { LOGS: new FakeR2(), LOG_LIMITER: new FakeLimiter(3) };
const results = [];
for (let i = 0; i < 4; i += 1) results.push((await post(limited, zipBytes(), ip(9)))[0]);
check(results.join(",") === "200,200,200,429", `同一个 IP 连发 4 次：${results.join(",")}`);
check((await post(limited, zipBytes(), ip(10)))[0] === 200, "别的 IP 照收");

// ---------- 短码 ----------
const codes = new Set(Array.from({ length: 2000 }, () => newCode()));
check([...codes].every((c) => CODE.test(c) && c.length === CODE_LENGTH), "短码都是 6 位、只用规定的字符");
check(codes.size > 1990, `2000 个短码几乎不重复（${codes.size} 个不同的）`);
check(![..."ILO01"].some((ch) => CODE_CHARS.includes(ch)), "没有容易看错的 I、L、O、0、1");
const counts = new Map();
for (let i = 0; i < 20000; i += 1) for (const ch of newCode()) counts.set(ch, (counts.get(ch) ?? 0) + 1);
const expected = (20000 * CODE_LENGTH) / CODE_CHARS.length;
check([...counts.values()].every((n) => Math.abs(n - expected) < expected * 0.1), "每个字符出现的机会差不多");

// 撞上已有的短码：换一个
const taken = new FakeR2();
const realRandom = crypto.getRandomValues.bind(crypto);
let calls = 0;
crypto.getRandomValues = (arr) => {
  calls += 1;
  if (calls <= 2) return arr.fill(0);  // 前两次都是 AAAAAA
  return realRandom(arr);
};
const [, first] = await post({ LOGS: taken }, zipBytes());
const [, second] = await post({ LOGS: taken }, zipBytes());
crypto.getRandomValues = realRandom;
check(first.code === "AAAAAA" && second.code !== "AAAAAA" && taken.objects.size === 2, `撞上已有的短码换了一个（${second.code}）`);

// 版本号格式不对：不存
const odd = new FakeR2();
await post({ LOGS: odd }, zipBytes(), { "X-Evo-Version": "<script>" });
check([...odd.objects.values()][0].options.customMetadata.version === "", "版本号格式不对时不存");

// 没有限速绑定（本机 wrangler dev）也能收
check((await post({ LOGS: new FakeR2() }, zipBytes()))[0] === 200, "没有限速绑定时照收");

console.log(failed ? `\n${failed} 项不通过` : "\n全部通过");
process.exit(failed ? 1 : 0);
