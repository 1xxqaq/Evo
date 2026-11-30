// 后台「数据」页的测试（2026-11-19）。由 test.mjs 运行。
// 用 Node 自带的 SQLite 当 D1（建表用统计服务器的 server/stats/schema.sql），走一遍：第一次从最早的一天补算、
// 每天的数和直接查的一样、新玩家只算第一次出现、电脑时钟错了的老日子不算、离上次不到 3 小时什么都不查、
// 之后只算最近几天 + 又收到对局的日子（重发的旧局）、没绑数据库时不出错；页面（权限、几个数、图、表、范围、没算过）、首页、改名。

import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { hash, newToken, update } from "./auth.js";
import { DAILY, EVERY, VERSION, rollup } from "./statsroll.js";
import { FakeBucket, check, makeBrowser } from "./testkit.mjs";

const HOUR = 3600 * 1000;
const DAY = 24 * HOUR;

// D1 的样子：prepare().bind().all() / first()、batch()。queries 记下每一句按哪一天查的（看是不是只查了该查的日子）
class FakeD1 {
  constructor() {
    this.db = new DatabaseSync(":memory:");
    this.db.exec(readFileSync(new URL("../stats/schema.sql", import.meta.url), "utf-8"));
    this.queries = [];
  }
  prepare(sql) {
    const d1 = this;
    const make = (args) => ({
      bind: (...more) => make(more),
      async all() {
        d1.queries.push({ sql, args });
        return { results: d1.db.prepare(sql).all(...args).map((r) => ({ ...r })) };
      },
      async first() { return (await this.all()).results[0] ?? null; },
    });
    return make([]);
  }
  async batch(statements) { return Promise.all(statements.map((s) => s.all())); }
  run(sql, ...args) { this.db.prepare(sql).run(...args); }
  days() { return this.queries.filter((q) => /SELECT version, COUNT\(\*\) AS n FROM pings WHERE day = \?1/.test(q.sql)).map((q) => q.args[0]); }
}

const stats = new FakeD1();
const env = { DATA: new FakeBucket(), PUBLIC: new FakeBucket(), STATS: stats };
let now = Date.UTC(2026, 10, 19, 4, 0);  // 北京时间 11-19 12:00
const browser = () => makeBrowser(env, () => now);
const doc = () => env.DATA.json(DAILY, '{"days":{}}');

// ---------- 造数据：10-25 起每天几个人开着 Evo、打几局 ----------
const iso = (ms) => new Date(ms).toISOString();
const dayOf = (ms) => iso(ms).slice(0, 10);
const start = Date.UTC(2026, 9, 25);
let k = 0;
for (let t = start; t <= now; t += DAY) {
  const day = dayOf(t);
  const n = 3 + Math.floor((t - start) / DAY / 5);  // 人慢慢变多
  for (let i = 0; i < n; i++) {
    const id = `id${i}`;
    stats.run("INSERT INTO pings (id, day, version, received_at) VALUES (?, ?, ?, ?)", id, day, i % 2 ? "0.6.1" : "0.6.0", iso(t + HOUR));
    if (day >= "2026-11-15") {  // 匿名统计 11-30 加的电脑和使用情况（daily 表）：使用情况第二天才到
      stats.run(`INSERT INTO daily (id, day, version, gpu, cpu, ram_gb, refresh, laptop, lang, tz, recording, rec_strategy, paiquan, autostart,
        source, pages, live, jump, hours, profile_at, activity_at) VALUES (?, ?, '0.7.7', ?, 'AMD Ryzen 7 7800X3D', ?, 165, ?, 'zh-CN', 480, ?, ?,
        NULL, 1, ?, ?, '{"douyu":90}', ?, '{"21":1,"23":2}', ?, ?)`,
      id, day, i % 3 ? "AMD Radeon RX 7800 XT" : "NVIDIA GeForce RTX 4060", i % 2 ? 16 : 32, i === 1 ? 1 : 0, i % 2 ? 0 : 1, i === 0 ? "obs" : "evo",
      { 0: "bilibili", 2: "douyin" }[i] ?? null, '{"overview":[60,1],"esports_watch":[120,1]}', i === 0 ? '{"huya":1}' : null,
      iso(t + HOUR), day < "2026-11-19" ? iso(t + DAY) : null);
    }
    if (i % 2 === 0) {
      for (let g = 0; g < 2; g++) {
        // 排位局：0 号的读到了段位，其余的没读到（段位识别 = 1 ÷ 排位局）；4 号用老版本记的
        stats.run(`INSERT INTO matches (id, k, day, version, mode, review, edited, tier, received_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
          id, `k${++k}`, day, i === 4 ? "0.5.2" : "0.6.0", g ? "ranked" : "pubs", g, i === 0 && g === 0 ? "kills" : null,
          g && i === 0 ? "黄金" : null, iso(t + 2 * HOUR));
        stats.run("INSERT INTO usage (id, k, day, version, minutes, cpu_core, memory, memory_peak, received_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
          id, `u${k}`, day, "0.6.0", 20, 15, 200, 280, iso(t + 2 * HOUR));
      }
    }
  }
}
stats.run("INSERT INTO pings (id, day, version, received_at) VALUES ('wrongclock', '1999-01-01', '0.6.0', ?)", iso(now));  // 电脑时钟错了
// 统计服务器的汇总（只用得到 tiers、season、season_from）
const summaryTiers = { all: { players: 9, counts: { 黄金: 5, 钻石: 3, "Apex 猎杀者": 1 } }, "7d": { players: 4, counts: { 黄金: 4 } },
                       season: { players: 8, counts: { 黄金: 5, 钻石: 2, "Apex 猎杀者": 1 } } };
stats.run("INSERT INTO summary (name, body, made_at) VALUES ('v1', ?, '2026-11-19T07:08:00.000Z')",
  JSON.stringify({ v: 1, season: 31, season_from: "2026-11-04", slices: { "all.ranked.all": { players: 9, legends: [] } }, tiers: summaryTiers }));

// ---------- 没绑数据库 ----------
check("没绑统计数据库 → 什么都不做", await rollup({ DATA: new FakeBucket() }, now) === "no-db");

// ---------- 第一次：从最早的一天补算 ----------
let r = await rollup(env, now);
check("第一次：补算 10 天 + 最近 3 天，电脑时钟错了的 1999 年不算", r === "13 天" && doc().first === "2026-10-20" && doc().backfill === "2026-10-30");
check("段位分布抄统计服务器汇总里的那份（只取 tiers，不把整份汇总存下来）", JSON.stringify(doc().tiers) === JSON.stringify(
  { madeAt: "2026-11-19T07:08:00.000Z", season: 31, seasonFrom: "2026-11-04", ranges: summaryTiers }) && !JSON.stringify(doc()).includes("slices"));
check("汇总只取那几项（json_extract 在数据库那边取）", stats.queries.some((q) => /json_extract\(body, '\$\.tiers'\)/.test(q.sql))
  && !stats.queries.some((q) => /SELECT[^]*\bbody\b[^]*FROM summary/.test(q.sql) && !/json_extract/.test(q.sql)));
let guard = 0;
while (doc().backfill && guard++ < 10) await rollup(env, now);  // 补算没完：每次定时任务都接着补，不等 3 小时
const d = doc();
check("补完了：从最早一天到今天每天都有", d.backfill === null && d.days["2026-10-25"] && d.days["2026-11-18"] && d.days["2026-11-19"]
  && Object.keys(d.days).length >= 26);
const direct = (sql, day) => stats.db.prepare(sql).get(day);
const nov10 = d.days["2026-11-10"];
check("一天的数和直接查的一样（日活、对局、人数、排位、匹配、待确认、改过）",
  nov10.dau === direct("SELECT COUNT(*) AS n FROM pings WHERE day = ?", "2026-11-10").n
  && nov10.games === direct("SELECT COUNT(*) AS n FROM matches WHERE day = ?", "2026-11-10").n
  && nov10.players === direct("SELECT COUNT(DISTINCT id) AS n FROM matches WHERE day = ?", "2026-11-10").n
  && nov10.ranked === nov10.games / 2 && nov10.pubs === nov10.games / 2 && nov10.review === nov10.games / 2 && nov10.edited === 1);
check("版本、占用按版本分开", nov10.versions["0.6.0"] + nov10.versions["0.6.1"] === nov10.dau && nov10.usage["0.6.0"].n === nov10.games
  && nov10.usage["0.6.0"].cpu === 15 * nov10.games && nov10.usage["0.6.0"].peak === 280);
const tierDirect = (version) => [direct(`SELECT COUNT(*) AS n FROM matches WHERE day = ? AND mode = 'ranked' AND version = '${version}'`, "2026-11-10").n,
  direct(`SELECT COUNT(*) AS n FROM matches WHERE day = ? AND mode = 'ranked' AND tier IS NOT NULL AND version = '${version}'`, "2026-11-10").n];
check("段位识别：每个版本的排位局、读到段位的局，和直接查的一样", JSON.stringify(nov10.tierRead["0.6.0"]) === JSON.stringify(tierDirect("0.6.0"))
  && JSON.stringify(nov10.tierRead["0.5.2"]) === JSON.stringify(tierDirect("0.5.2")) && nov10.tierRead["0.6.0"][1] === 1
  && nov10.tierRead["0.5.2"][1] === 0 && !("0.6.1" in nov10.tierRead));
const freshTotal = Object.values(d.days).reduce((s, x) => s + x.fresh, 0);
check("新玩家：每个人只在第一次出现那天算一次", d.days["2026-10-25"].fresh === 3 && d.days["2026-10-26"].fresh === 0
  && freshTotal === direct("SELECT COUNT(DISTINCT id) AS n FROM pings WHERE day >= ?", "2026-10-20").n);
check("只存汇总的数，不存任何一个匿名编号", !JSON.stringify(d).includes("id0") && !JSON.stringify(d).includes("wrongclock"));
// 匿名统计 11-30 加的：电脑和设置（pc）、使用情况（use），每天从 daily 表那一天的行加起来，只存人数
const nov17 = d.days["2026-11-17"];
const people17 = direct("SELECT COUNT(*) AS n FROM daily WHERE day = ?", "2026-11-17").n;
check("电脑和设置：那天发来的人数、显卡和内存各多少人、笔记本 [是, 有这一项的]", nov17.pc.n === people17
  && nov17.pc.gpu["NVIDIA GeForce RTX 4060"] + nov17.pc.gpu["AMD Radeon RX 7800 XT"] === people17 && nov17.pc.ram["32"] === Math.ceil(people17 / 2)
  && JSON.stringify(nov17.pc.laptop) === `[1,${people17}]` && nov17.pc.paiquan[1] === 0 && nov17.pc.autostart[0] === people17);
check("录制策略只算录像开着的人；来源只算答了的", nov17.pc.strategy.obs === 1 && nov17.pc.strategy.evo === Math.ceil(people17 / 2) - 1
  && nov17.pc.source.bilibili === 1 && nov17.pc.source.douyin === 1 && Object.keys(nov17.pc.source).length === 2);
check("使用情况：页面 [秒数, 打开次数, 人数]、看直播 [秒数, 人数]、跳到浏览器、各小时的局数", nov17.use.n === people17
  && JSON.stringify(nov17.use.pages.overview) === JSON.stringify([60 * people17, people17, people17]) && nov17.use.live.douyu[0] === 90 * people17
  && JSON.stringify(nov17.use.jump.huya) === "[1,1]" && nov17.use.hours[21] === people17 && nov17.use.hours[23] === 2 * people17
  && nov17.use.hours.length === 24);
check("今天的使用情况还没到：use 是 0 人；daily 表以前的日子 pc 也是 0 人", d.days["2026-11-19"].use.n === 0 && d.days["2026-11-19"].pc.n > 0
  && d.days["2026-11-10"].pc.n === 0);
check("显卡、CPU 每天只存前 30 种，其余并成一项", (await import("./statsroll.js")).computeProfile(
  Array.from({ length: 40 }, (_, i) => ({ gpu: `卡${i}`, cpu: "同一种" }))).gpu[""] === 10);

// ---------- 之后：不到 3 小时不查；之后只算最近 3 天，又收到对局的旧日子每个 UTC 日子补一次 ----------
stats.queries = [];
now += HOUR;
check("离上次不到 3 小时 → 什么都不查", await rollup(env, now) === "wait" && stats.queries.length === 0);
now += EVERY;
stats.run(`INSERT INTO matches (id, k, day, version, mode, review, received_at) VALUES ('id0', 'resent', '2026-10-30', '0.6.1', 'ranked', 0, ?)`, iso(now));
const before = d.days["2026-10-30"].games;
r = await rollup(env, now);
let asked = [...new Set(stats.days())].sort();
check("之后只算最近 3 天；重发了旧局的那一天先记下来（今天 UTC 已经补过一次了）", r === "3 天"
  && JSON.stringify(asked) === JSON.stringify(["2026-11-18", "2026-11-19", "2026-11-20"]) && JSON.stringify(doc().pending) === '["2026-10-30"]'
  && doc().days["2026-10-30"].games === before);
check("找重发的局用收到时间的索引（INDEXED BY：不写时 SQLite 会扫整张表）",
  stats.queries.some((q) => /INDEXED BY matches_received WHERE received_at > \?1/.test(q.sql)));
const plan = stats.db.prepare(`EXPLAIN QUERY PLAN SELECT DISTINCT day FROM matches INDEXED BY matches_received WHERE received_at > ?`).all("x")
  .map((x) => x.detail).join(" ");
check("（查询计划里用的是收到时间的索引）", plan.includes("matches_received"));
stats.queries = [];
now = Date.UTC(2026, 10, 20, 1, 0);  // UTC 的第二天
r = await rollup(env, now);
asked = [...new Set(stats.days())].sort();
check("UTC 换了一天：补算记下的旧日子，重发的旧局算进去了", r === "4 天"
  && JSON.stringify(asked) === JSON.stringify(["2026-10-30", "2026-11-19", "2026-11-20", "2026-11-21"])
  && doc().days["2026-10-30"].games === before + 1 && doc().pending.length === 0 && doc().pendingDay === "2026-11-20");
stats.queries = [];
now += EVERY;
r = await rollup(env, now);
check("同一个 UTC 日子里再算：只有最近 3 天", r === "3 天" && [...new Set(stats.days())].length === 3);

// 晚到的使用情况（玩家隔几天才开 Evo）：用收到时间的索引找到那一天，记进 pending，下一个 UTC 日子补算
stats.run(`UPDATE daily SET pages = '{"settings":[30,1]}', activity_at = ? WHERE id = 'id0' AND day = '2026-11-16'`, iso(now));
now += EVERY;
r = await rollup(env, now);
check("晚到的使用情况：那一天记进 pending（用 daily_activity 索引找）", JSON.stringify(doc().pending) === '["2026-11-16"]'
  && stats.queries.some((q) => /INDEXED BY daily_activity WHERE activity_at > \?1/.test(q.sql)) && !doc().days["2026-11-16"].use.pages.settings);
{
  const x = doc();
  x.pendingDay = "";  // 当作 UTC 换了一天（不真的往后挪时间：下面页面的检查按 11-20 写的）
  await env.DATA.put(DAILY, JSON.stringify(x));
}
await rollup(env, now, { force: true });
check("下一个 UTC 日子补算：晚到的算进去了", doc().days["2026-11-16"].use.pages.settings?.[0] === 30 && !doc().pending.length);
{
  const noDaily = new FakeD1();
  noDaily.db.exec("DROP TABLE daily");
  noDaily.run("INSERT INTO pings (id, day, version, received_at) VALUES ('a', '2026-11-20', '0.7.6', ?)", iso(now));
  const env2 = { DATA: new FakeBucket(), STATS: noDaily };
  r = await rollup(env2, now);
  const x = env2.DATA.json(DAILY, '{"days":{}}').days["2026-11-20"];
  check("统计服务器还没建 daily 表：照常算别的，pc、use 是 null", typeof r === "string" && x?.dau === 1 && x.pc === null && x.use === null);
}

// ---------- 算法改了（VERSION 变了）：从最早的一天重新补算，补完以前原来的数照样在 ----------
{
  const old = doc();
  old.version = 1;
  for (const x of Object.values(old.days)) delete x.tierRead;
  await env.DATA.put(DAILY, JSON.stringify(old));
}
now += HOUR;  // 离上次不到 3 小时也照样算
r = await rollup(env, now);
check("版本不对 → 不等 3 小时，从最早的一天补算；还没补到的日子原来的数还在", r === "13 天" && doc().version === VERSION
  && doc().backfill === "2026-10-30" && doc().days["2026-10-20"].tierRead && !doc().days["2026-11-10"].tierRead && doc().days["2026-11-10"].dau > 0);
guard = 0;
while (doc().backfill && guard++ < 10) await rollup(env, now);
check("补完了：每天都有段位识别的数", Object.values(doc().days).every((x) => x.tierRead));

// ---------- 页面 ----------
async function join(name, role) {
  const token = newToken();
  const h = await hash(token);
  await update(env.DATA, (data) => {
    data.invites.push({ id: Math.random().toString(16).slice(2, 10).padEnd(8, "0"), h, name, role, publish: role === "admin", created: now,
                        createdBy: "命令行", expires: now + 7 * DAY });
  });
  const b = browser();
  await b.post(`/join/${token}`);
  return b;
}
const viewer = await join("看看", "viewer");
let page = await viewer.get("/stats");
check("只读的也能看数据（有后台权限的都能看）", page.status === 200 && page.text.includes("<h1>数据</h1>"));
check("几个数：昨天日活、近 7 天平均、昨天的对局、开过匿名统计的玩家", page.text.includes("昨天日活") && page.text.includes("近 7 天平均日活")
  && page.text.includes("昨天的对局") && page.text.includes(`>${freshTotal}</p>`));
check("几张图（电脑、手机各一张）、悬停的数、看数字的表", (page.text.match(/<svg class="chart"/g) ?? []).length === 10
  && page.text.includes('data-tip="2026-11-20（今天，还没算完）') && page.text.includes("<table class=\"nums\">") && page.text.includes("看数字"));
check("写着口径：只算开了匿名统计的玩家、今天还没算完", page.text.includes("开了匿名统计的玩家") && page.text.includes("今天还没算完"));
check("在用的版本、Evo 自己的占用", page.text.includes("在用的版本") && page.text.includes("0.6.1") && page.text.includes("Evo 自己的占用")
  && page.text.includes("15.0%"));
check("页面上没有任何一个匿名编号", !page.text.includes("id0") && !page.text.includes("wrongclock"));
const tierPart = page.text.split("<h2>段位识别</h2>")[1]?.split("</section>")[0] ?? "";
check("段位识别：按天的线、按版本的表（局数少的版本并成一行、合计）", tierPart.includes('data-tip="2026-11-19')
  && tierPart.includes("读到段位") && /<td>0\.5\.2<\/td><td>16<\/td><td>0<\/td><td>0\.0%<\/td>/.test(tierPart)
  && tierPart.includes("<td>其他 1 个</td>") && tierPart.includes("不到 10 局的版本并成") && tierPart.includes("<td>合计</td>"));
const distPart = page.text.split("<h2>段位分布</h2>")[1]?.split("</section>")[0] ?? "";
check("段位分布：本赛季、从高到低、八个段位都列、人数和比例；近 7 天、全部在看数字里", distPart.includes("第 31 赛季（11-04 起）打过排位的 8 人")
  && distPart.indexOf(">猎杀者<") < distPart.indexOf(">钻石<") && distPart.indexOf(">钻石<") < distPart.indexOf(">菜鸟<")
  && distPart.includes("5 人 · 63%") && distPart.includes("0 人 · 0%") && distPart.includes("<td>4（100%）</td>") && distPart.includes("<td>9 人</td>"));
// 玩家画像（11-30）：使用情况是所选范围加起来的，电脑和设置取最近一个有数的整天（北京时间的昨天 11-19）
// 每张卡片是 <details class="card peek">：取这张卡片标题后面到下一张卡片之前
const part = (h2) => page.text.split(`<h2>${h2}</h2>`)[1]?.split('<details class="card peek">')[0] ?? "";
const usedDays = Object.entries(doc().days).filter(([day, x]) => day >= "2026-10-22" && x.use?.n);
const overviewHours = usedDays.reduce((s, [, x]) => s + (x.use.pages.overview?.[0] ?? 0), 0) / 3600;
const pc19 = doc().days["2026-11-19"].pc;
check("玩家画像：写着口径（范围加起来的、每人算一次的是哪天）", page.text.includes("<h2>玩家画像</h2>") && page.text.includes("是 2026-11-19（最近一个有数的整天）"));
const grid = page.text.split('<div class="peek-grid">')[1] ?? "";
check("玩家画像两列卡片（11-30 用户要的）：6 张能展开的卡片，默认都收着；收起时有前 3 行的小横条（读屏跳过），展开后是全部",
  (grid.match(/<details class="card peek">/g) ?? []).length === 6 && !grid.includes('class="card peek" open')
  && (grid.match(/<span class="peek-preview" aria-hidden="true">/g) ?? []).length === 6
  && (part("Evo 窗口里的各页面").split('<div class="peek-body">')[0].match(/class="peek-row"/g) ?? []).length === 3
  && part("Evo 窗口里的各页面").includes('<div class="peek-body">') && part("电脑配置").includes('class="peek-row text"'));
check("各页面：总览、看比赛直播，小时、占比、打开次数", part("Evo 窗口里的各页面").includes(">总览<") && part("Evo 窗口里的各页面").includes(">看比赛直播<")
  && part("Evo 窗口里的各页面").includes(`${overviewHours.toLocaleString("en-US", { maximumFractionDigits: 1 })} 小时`) && part("Evo 窗口里的各页面").includes("<th>打开次数</th>"));
check("看直播：斗鱼的时长，跳到浏览器的虎牙", part("看直播").includes(">斗鱼<") && part("看直播").includes("跳到浏览器去看") && part("看直播").includes(">虎牙<"));
const hoursBody = part("开局时段").split('<div class="peek-body">')[1] ?? "";
check("开局时段：展开后 24 个小时都列、照钟点排；收起时先看局数最多的", (hoursBody.match(/<li>/g) ?? []).length === 24
  && hoursBody.indexOf(">00 点<") < hoursBody.indexOf(">21 点<")
  && part("开局时段").split('<div class="peek-body">')[0].indexOf(">23 点<") < part("开局时段").split('<div class="peek-body">')[0].indexOf(">21 点<"));
check("电脑配置：显卡、CPU 的表，内存档位，刷新率，笔记本比例", part("电脑配置").includes("<td>NVIDIA GeForce RTX 4060</td>")
  && part("电脑配置").includes("<td>AMD Ryzen 7 7800X3D</td>") && part("电脑配置").includes(">32 GB<") && part("电脑配置").includes(">165 Hz<")
  && part("电脑配置").includes(`笔记本（有电池）：`) && part("电脑配置").includes(`/ ${pc19.n} 人`));
check("功能开关、语言和时区：录像、派圈助手（没有这一项的不算）、开机自启、录制策略、简体中文、UTC+8",
  part("功能开关、语言和时区").includes("录像开着：") && part("功能开关、语言和时区").includes("绑定了派圈助手：—")
  && part("功能开关、语言和时区").includes("开机自启：100%") && part("功能开关、语言和时区").includes(">自己的 OBS<")
  && part("功能开关、语言和时区").includes(">简体中文<") && part("功能开关、语言和时区").includes(">UTC+8<"));
check("来源：只算答了的，名字是 B站、抖音", part("从哪儿知道 Evo 的").includes(">B站<") && part("从哪儿知道 Evo 的").includes(">抖音<")
  && part("从哪儿知道 Evo 的").includes("答过的 2 人"));
{
  const saved = env.DATA.objects.get(DAILY).body;
  await env.DATA.put(DAILY, JSON.stringify({ ...doc(), days: Object.fromEntries(Object.entries(doc().days).map(([k, x]) => [k, { ...x, pc: null, use: null }])) }));
  const p = await viewer.get("/stats");
  await env.DATA.put(DAILY, saved);
  check("还没有这些数据（统计服务器没部署、玩家没更新）：玩家画像只写一句说明", p.text.includes("<h2>玩家画像</h2>")
    && p.text.includes("0.7.6 之后的 Evo 才发") && !p.text.includes("<h2>电脑配置</h2>"));
}
check("默认近 30 天", page.text.includes('href="/stats" aria-current="page">近 30 天') && !page.text.includes('data-tip="2026-10-20'));
page = await viewer.get("/stats?range=all");
check("全部：从最早一天起", page.text.includes('aria-current="page">全部') && page.text.includes('data-tip="2026-10-20'));
page = await viewer.get("/stats?range=abc");
check("范围写错了 → 近 30 天", page.status === 200 && page.text.includes('href="/stats" aria-current="page">近 30 天'));
page = await viewer.get("/");
check("首页：数据那一格写着昨天日活；导航里有数据；网站叫 Evo 后台", page.text.includes(`昨天日活 ${doc().days["2026-11-19"].dau}`)
  && page.text.includes('href="/stats"') && page.text.includes("· Evo 后台</title>") && page.text.includes("<span>后台</span>"));
const empty = { DATA: new FakeBucket(), PUBLIC: new FakeBucket() };
await empty.DATA.put("members.json", env.DATA.objects.get("members.json").body);
page = await makeBrowser(empty, () => now).go("GET", "/stats");
check("没登录 → 登录页（写着 Evo 后台）", page.status === 401 && page.text.includes("<h1>Evo 后台</h1>"));
