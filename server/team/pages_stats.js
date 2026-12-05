// 后台「数据」页（2026-11-19 用户要的：日活趋势、对局趋势的一个中心；有后台权限的人都能看）。
// 数是 statsroll.js 每 3 小时从匿名统计的数据库增量算好存下的，这一页不读数据库。
// 图在服务器上画成 SVG（网页只许运行本站的脚本，不引外面的图表库）；电脑、手机各画一张（字不会被缩得太小），CSS 按屏幕宽度挑一张。
// 悬停看每一天的数（/app.js 的 data-tip）；每张图下面有"看数字"的表。颜色是 dataviz 的参考色板（深浅色各一套，验过色盲区分度）。
// 口径：只算开了匿名统计的玩家（默认不开）；日期是玩家电脑上的日期；对局结束 1 小时以后才传上来，今天的数不全。
// 11-20 加了段位识别（排位局里读到段位的比例，按天、按版本）和段位分布（照抄统计服务器汇总里的那份，不跟着范围变）。
// 11-30 加了"玩家画像"（匿名统计新加的电脑配置、页面时长、看直播、开局时段、来源问卷，见 audienceCards）。

import { ago, escape, layout } from "./pages.js";
import { isoDay, series, usageByVersion } from "./statsroll.js";

const HOUR = 3600 * 1000;
const DAY = 24 * HOUR;
export const RANGES = { 30: "近 30 天", 90: "近 90 天", all: "全部" };

const fmt = (n) => (n === null || n === undefined || Number.isNaN(n) ? "—" : Math.round(n).toLocaleString("en-US"));
const pctText = (n) => (n === null || n === undefined || Number.isNaN(n) ? "—" : `${n.toFixed(1)}%`);
const short = (day) => day.slice(5);  // 11-18

// 刻度取整：0、一半、最大（最大取 1、2、2.5、5 乘 10 的几次方）
function niceMax(max) {
  if (!(max > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(max));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= max) return m * p;
  return 10 * p;
}

// 一张图（两种尺寸各画一张）。kind：line（几条线）或 stack（叠起来的柱子）。
// lines / stacks：[{name, cls: "s1" | "s2" | "s3", values: [每天的数或 null]}]；days：日期；today：今天（画成虚线、浅色：还没算完）
function chartSvg({ kind, items, days, today, unit = "", w, h, labels }) {
  const m = { l: 44, r: 10, t: 10, b: 24 };
  const pw = w - m.l - m.r;
  const ph = h - m.t - m.b;
  const n = days.length;
  const totals = kind === "stack" ? days.map((_, i) => items.reduce((s, it) => s + (it.values[i] ?? 0), 0)) : [];
  const max = niceMax(Math.max(0, ...(kind === "stack" ? totals : items.flatMap((it) => it.values.filter((v) => v !== null)))));
  const y = (v) => m.t + ph - (v / max) * ph;
  const band = pw / n;
  const x = (i) => (kind === "stack" ? m.l + band * i + band / 2 : m.l + (n > 1 ? (pw * i) / (n - 1) : pw / 2));
  const tick = (v) => `${fmt(v)}${unit}`;
  const grid = [0, max / 2, max].map((v) => `<line class="grid" x1="${m.l}" x2="${w - m.r}" y1="${y(v)}" y2="${y(v)}"/>
    <text class="axis" x="${m.l - 6}" y="${y(v) + 4}" text-anchor="end">${tick(v)}</text>`).join("");
  const every = Math.max(1, Math.ceil(n / labels));
  const xLabels = days.map((d, i) => (i % every === 0 || i === n - 1) && !(i !== n - 1 && n - 1 - i < every / 2)
    ? `<text class="axis" x="${x(i)}" y="${h - 6}" text-anchor="${i === 0 ? "start" : i === n - 1 ? "end" : "middle"}">${short(d)}</text>` : "").join("");
  let marks = "";
  if (kind === "line") {
    for (const it of items) {
      // 断开没有数据的日子；今天那一段画成虚线（还没算完）
      let path = "";
      let dashed = "";
      it.values.forEach((v, i) => {
        if (v === null) return;
        const prev = i > 0 ? it.values[i - 1] : null;
        const point = `${x(i).toFixed(1)},${y(v).toFixed(1)}`;
        if (days[i] === today && prev !== null) dashed = `M${x(i - 1).toFixed(1)},${y(prev).toFixed(1)}L${point}`;
        else path += prev === null || i === 0 ? `M${point}` : `L${point}`;
      });
      marks += `<path class="line ${it.cls}" d="${path}"/>${dashed ? `<path class="line ${it.cls} partial" d="${dashed}"/>` : ""}`;
    }
  } else {
    const bw = Math.max(1, band - 2);  // 柱子之间 2px 的空
    days.forEach((d, i) => {
      let base = 0;
      for (const it of items) {
        const v = it.values[i] ?? 0;
        if (v <= 0) continue;
        const top = y(base + v);
        const height = y(base) - top - (base > 0 ? 1 : 0);  // 叠起来的段之间留一点空
        if (height > 0) marks += `<rect class="bar ${it.cls}${d === today ? " partial" : ""}" x="${(x(i) - bw / 2).toFixed(1)}" y="${top.toFixed(1)}" width="${bw.toFixed(1)}" height="${height.toFixed(1)}"/>`;
        base += v;
      }
    });
  }
  // 悬停：每一天一整列（比线、柱子大得多，好对准）
  const hit = days.map((d, i) => {
    const lines = items.map((it) => `${it.name} ${it.values[i] === null ? "没有数据" : tick(it.values[i])}`);
    const tip = `${d}${d === today ? "（今天，还没算完）" : ""}\n${lines.join("\n")}${kind === "stack" ? `\n合计 ${tick(totals[i])}` : ""}`;
    const left = kind === "stack" ? m.l + band * i : i === 0 ? m.l : (x(i - 1) + x(i)) / 2;
    const right = kind === "stack" ? m.l + band * (i + 1) : i === n - 1 ? w - m.r : (x(i) + x(i + 1)) / 2;
    return `<rect class="hit" x="${left.toFixed(1)}" y="${m.t}" width="${Math.max(1, right - left).toFixed(1)}" height="${ph}" data-tip="${escape(tip)}"/>`;
  }).join("");
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="${escape(items.map((it) => it.name).join("、"))}的走势">${grid}${marks}${xLabels}${hit}</svg>`;
}

function chartCard({ title, note = "", kind, items, days, today, unit = "", extra = "" }) {
  const legend = items.length > 1 ? `<ul class="legend">${items.map((it) => `<li><span class="swatch ${it.cls}"></span>${escape(it.name)}</li>`).join("")}</ul>` : "";
  const rows = days.map((d, i) => `<tr><td>${d}${d === today ? "（今天）" : ""}</td>${items.map((it) => `<td>${it.values[i] === null ? "—" : `${fmt(it.values[i])}${unit}`}</td>`).join("")}</tr>`).reverse().join("");
  return `<section class="card stack viz">
    <div class="title-row"><h2>${escape(title)}</h2>${legend}</div>
    ${note ? `<p class="small muted">${note}</p>` : ""}
    <div class="chart-wide">${chartSvg({ kind, items, days, today, unit, w: 720, h: 240, labels: 7 })}</div>
    <div class="chart-narrow">${chartSvg({ kind, items, days, today, unit, w: 360, h: 220, labels: 3 })}</div>
    ${extra}
    <details class="rest"><summary>看数字</summary><div class="table-wrap"><table class="nums"><thead><tr><th>日期</th>${items.map((it) => `<th>${escape(it.name)}</th>`).join("")}</tr></thead>
      <tbody>${rows}</tbody></table></div></details>
  </section>`;
}

function tile(name, value, note) {
  return `<div class="tile"><div class="tile-head">${escape(name)}</div><p class="hero">${value}</p><p>${note}</p></div>`;
}

// 版本号比大小（0.6.10 > 0.6.9）
function versionKey(v) {
  return String(v).split(/[.\-b]/).map((x) => Number.parseInt(x, 10) || 0);
}
function byVersionDesc(a, b) {
  const x = versionKey(a);
  const y = versionKey(b);
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (y[i] ?? 0) - (x[i] ?? 0);
  return 0;
}

// ---------- 段位（2026-11-20 用户要的：段位分布、段位识别成功率）----------
// 从高到低（同 server/stats/worker.js 的 TIER_ORDER 倒过来）；页面上猎杀者写短一点
const TIERS = ["Apex 猎杀者", "大师", "钻石", "白金", "黄金", "白银", "青铜", "菜鸟"];
const TIER_RANGES = [["season", "本赛季"], ["7d", "近 7 天"], ["all", "全部"]];
export const MIN_VERSION_GAMES = 10;  // 段位识别按版本的表：排位局少于这么多的版本并成一行

// 段位分布：统计服务器每天算一次的那份（statsroll.js 抄过来的），不跟着上面的范围变
function tierCard(tiers) {
  if (!tiers?.ranges?.season) return "";
  const { ranges } = tiers;
  const names = [...TIERS, ...new Set(Object.values(ranges).flatMap((r) => Object.keys(r.counts ?? {})).filter((t) => !TIERS.includes(t)))];
  const season = ranges.season;
  const max = Math.max(1, ...names.map((t) => season.counts[t] ?? 0));
  // 比例：不到 1% 的写一位小数（1 个人不写成 0%）
  const share = (r, t) => {
    if (!r?.players) return "—";
    const p = ((r.counts[t] ?? 0) / r.players) * 100;
    return `${p > 0 && p < 1 ? p.toFixed(1) : p.toFixed(0)}%`;
  };
  const since = tiers.seasonFrom ? `（${escape(tiers.seasonFrom.slice(5))} 起）` : "";
  return `<section class="card stack"><h2>段位分布</h2>
    <p class="small muted">${tiers.season ? `第 ${escape(tiers.season)} 赛季` : "本赛季"}${since}打过排位的 ${fmt(season.players)} 人，每人算最近一局排位的段位，和 Evo 数据页"全体玩家"里的一样。
      统计服务器每天算一次（这一份是 ${escape(tiers.madeAt ? tiers.madeAt.slice(0, 10) : "?")} 算的），不跟着上面选的范围变。</p>
    <ul class="hbars">${names.map((t) => `<li><span class="hb-name">${escape(t.replace("Apex ", ""))}</span>
      <span class="hb-track">${season.counts[t] ? `<span class="hb-bar s1" style="width:${((season.counts[t] / max) * 100).toFixed(1)}%"></span>` : ""}</span>
      <span class="hb-val">${fmt(season.counts[t] ?? 0)} 人 · ${share(season, t)}</span></li>`).join("")}</ul>
    <details class="rest"><summary>看数字（本赛季、近 7 天、全部）</summary><div class="table-wrap"><table class="nums">
      <thead><tr><th>段位</th>${TIER_RANGES.map(([, name]) => `<th>${name}</th>`).join("")}</tr></thead>
      <tbody>${names.map((t) => `<tr><td>${escape(t)}</td>${TIER_RANGES.map(([key]) => `<td>${ranges[key] ? `${fmt(ranges[key].counts[t] ?? 0)}（${share(ranges[key], t)}）` : "—"}</td>`).join("")}</tr>`).join("")}
        <tr class="sum"><td>合计</td>${TIER_RANGES.map(([key]) => `<td>${ranges[key] ? `${fmt(ranges[key].players)} 人` : "—"}</td>`).join("")}</tr></tbody></table></div></details>
  </section>`;
}

// ---------- 玩家画像（2026-11-30 用户要的：匿名统计加的电脑配置、使用情况、来源问卷也在这里看）----------
// 使用情况（页面、看直播、开局时段）是所选范围里加起来的；电脑和设置每人只算一次，取最近一个有数的整天（同"在用的版本"）。
// 数是 statsroll.js 的 pc、use（统计服务器的 daily 表），0.7.6 之后的 Evo 才发
const PAGE_NAMES = { overview: "总览", matches: "战绩", recordings: "录像", recording_play: "录像播放", stats: "数据", stats_all: "全体玩家",
                     seasons: "赛季", esports: "电竞", esports_watch: "看比赛直播", streamers: "看主播", esports_scrims: "训练赛积分",
                     tools: "工具", launch_options: "启动项", squad: "组队", messages: "消息", feedback: "反馈", settings: "设置" };
const PLATFORM_NAMES = { douyu: "斗鱼", huya: "虎牙", bilibili: "B站", douyin: "抖音", twitch: "Twitch" };
const SOURCE_NAMES = { bilibili: "B站", douyin: "抖音", xiaoheihe: "小黑盒", qq: "QQ群", friend: "朋友", other: "其他" };
const LANG_NAMES = { "zh-CN": "简体中文", "zh-TW": "繁體中文", en: "English", auto: "还没认出" };
const STRATEGY_NAMES = { evo: "Evo 内置", obs: "自己的 OBS" };
const MODELS_SHOWN = 10;  // 显卡、CPU 表里先列几种，其余的在"看全部"里

const hoursText = (seconds) => `${(seconds / 3600).toLocaleString("en-US", { maximumFractionDigits: seconds < 36000 ? 1 : 0 })} 小时`;
const share = (part, whole) => (whole ? `${((part / whole) * 100).toFixed(part / whole < 0.01 && part ? 1 : 0)}%` : "—");
const tzName = (m) => `UTC${m >= 0 ? "+" : "-"}${Math.floor(Math.abs(m) / 60)}${Math.abs(m) % 60 ? `:${String(Math.abs(m) % 60).padStart(2, "0")}` : ""}`;

// 横条：[[名字, 数, 右边写的字]]，按数从大到小（keep：照给的先后）
function bars(items, { keep = false } = {}) {
  const list = keep ? items : [...items].sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...list.map((x) => x[1]));
  return `<ul class="hbars">${list.map(([name, v, text]) => `<li><span class="hb-name">${escape(name)}</span>
    <span class="hb-track">${v > 0 ? `<span class="hb-bar s1" style="width:${((v / max) * 100).toFixed(1)}%"></span>` : ""}</span>
    <span class="hb-val">${text}</span></li>`).join("")}</ul>`;
}

// {键: 人数} → 横条（名字查 names；人数少的并成"其他"：top 种以外的、和 statsroll 已经并好的 OTHER）
function countBars(counts, names = {}, { top = 8, label = (k) => names[k] ?? k, keep = false } = {}) {
  const total = Object.values(counts).reduce((s, n) => s + n, 0);
  const list = Object.entries(counts).filter(([k]) => k !== "").sort((a, b) => b[1] - a[1]);
  const shown = keep ? list : list.slice(0, top);
  const rest = (counts[""] ?? 0) + (keep ? 0 : list.slice(top).reduce((s, [, n]) => s + n, 0));
  const items = shown.map(([k, n]) => [label(k), n, `${fmt(n)} 人 · ${share(n, total)}`]);
  if (rest) items.push(["其他", rest, `${fmt(rest)} 人 · ${share(rest, total)}`]);
  return bars(items, { keep: true });
}

// 显卡、CPU：名字长，用表格
function modelTable(title, counts) {
  const total = Object.values(counts).reduce((s, n) => s + n, 0);
  const list = Object.entries(counts).filter(([k]) => k !== "").sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  const row = ([k, n]) => `<tr><td>${escape(k)}</td><td>${fmt(n)}</td><td>${share(n, total)}</td></tr>`;
  const other = counts[""] ? `<tr><td>其他</td><td>${fmt(counts[""])}</td><td>${share(counts[""], total)}</td></tr>` : "";
  const head = `<thead><tr><th>${title}</th><th>人数</th><th>占比</th></tr></thead>`;
  const more = list.length > MODELS_SHOWN ? `<details class="rest"><summary>看全部 ${list.length} 种</summary><div class="table-wrap"><table class="nums">${head}
    <tbody>${list.map(row).join("")}${other}</tbody></table></div></details>` : "";
  return `<div class="table-wrap"><table class="nums">${head}<tbody>${list.slice(0, MODELS_SHOWN).map(row).join("")}
    ${list.length <= MODELS_SHOWN ? other : ""}</tbody></table></div>${more}`;
}

const yesText = ([yes, known]) => (known ? `${share(yes, known)}（${fmt(yes)} / ${fmt(known)} 人）` : "—");

// 一张能展开的卡片：收起时标题、一句话（sub）、前 3 行的小横条（preview，读屏跳过：展开后的 body 里都有）；点一下展开整张
function peekCard({ title, sub = "", preview = "", body }) {
  return `<details class="card peek"><summary><h2>${escape(title)}</h2>${sub ? `<span class="peek-sub">${sub}</span>` : ""}
    ${preview ? `<span class="peek-preview" aria-hidden="true">${preview}</span>` : ""}</summary>
    <div class="peek-body">${body}</div></details>`;
}

// 小横条（全是 span：summary 里只能放这种）：[[名字, 数, 右边的字]]，只取前 3 行，按给的先后
function previewBars(items) {
  const top = items.slice(0, 3);
  const max = Math.max(...top.map((x) => x[1]), 0) || 1;
  return top.map(([name, v, text]) => `<span class="peek-row"><span class="hb-name">${escape(name)}</span>
    <span class="hb-track">${v > 0 ? `<span class="hb-bar s1" style="width:${((v / max) * 100).toFixed(1)}%"></span>` : ""}</span>
    <span class="hb-val">${text}</span></span>`).join("");
}

// 名字长的（显卡）：只写名字和右边的字，名字太长就截断
function previewText(items) {
  return items.slice(0, 3).map(([name, text]) => `<span class="peek-row text"><span class="hb-name">${escape(name)}</span>
    <span class="hb-val">${text}</span></span>`).join("");
}

// {键: 人数} → [[名字, 人数, "N 人 · X%"]]，人数多的在前（不含并好的"其他"）
function countItems(counts, label) {
  const total = Object.values(counts ?? {}).reduce((s, n) => s + n, 0);
  return Object.entries(counts ?? {}).filter(([k]) => k !== "").sort((a, b) => b[1] - a[1])
    .map(([k, n]) => [label(k), n, `${fmt(n)} 人 · ${share(n, total)}`]);
}

function audienceCards(doc, rows, range, yesterday) {
  const used = rows.filter((r) => !r.missing && r.use?.n);
  const latest = Object.keys(doc.days).filter((d) => d <= yesterday && doc.days[d]?.pc?.n).sort().pop()
    ?? Object.keys(doc.days).filter((d) => doc.days[d]?.pc?.n).sort().pop();
  const pc = latest ? doc.days[latest].pc : null;
  if (!used.length && !pc) {
    return `<section class="card stack"><h2>玩家画像</h2><p class="small muted">电脑配置、各页面用了多久、看直播的平台、开局时段、从哪儿知道 Evo：
      0.7.6 之后的 Evo 才发，统计服务器部署、玩家更新以后这里才有数。</p></section>`;
  }
  const rangeName = escape(RANGES[range] ?? "");
  const head = `<div class="stack"><h2>玩家画像</h2><p class="small muted">匿名统计 0.7.6 之后加的几项，点一张卡片展开看全部。各页面、看直播、开局时段是${rangeName}加起来的；
    电脑配置、功能开关、语言、时区、来源每人只算一次，是 ${latest ? escape(latest) : "—"}（最近一个有数的整天）发来的。只有人数，看不到任何一个人的。</p></div>`;
  const cards = [];
  if (used.length) {
    const pages = {};
    const live = {};
    const jump = {};
    const hours = Array(24).fill(0);
    let people = 0;
    for (const r of used) {
      people += r.use.n;
      for (const [k, [s, opens]] of Object.entries(r.use.pages ?? {})) {
        const o = (pages[k] ??= [0, 0]);
        o[0] += s;
        o[1] += opens;
      }
      for (const [field, target] of [["live", live], ["jump", jump]]) {
        for (const [k, [v, n]] of Object.entries(r.use[field] ?? {})) {
          const o = (target[k] ??= [0, 0]);
          o[0] += v;
          o[1] += n;
        }
      }
      (r.use.hours ?? []).forEach((n, h) => { hours[h] += n; });
    }
    // 横条右边只写短的（手机上放得下），别的数在"看数字"的表里
    const numbers = (cols, list) => `<details class="rest"><summary>看数字</summary><div class="table-wrap"><table class="nums">
      <thead><tr>${cols.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${list.map((cells) => `<tr>${cells.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>`;
    const pageList = Object.entries(pages).sort((a, b) => b[1][0] - a[1][0]);
    const pageTotal = pageList.reduce((s, [, [v]]) => s + v, 0);
    const pageItems = pageList.map(([k, [s]]) => [PAGE_NAMES[k] ?? k, s, `${hoursText(s)} · ${share(s, pageTotal)}`]);
    cards.push(peekCard({ title: "Evo 窗口里的各页面", sub: `一共 ${hoursText(pageTotal)}，平均每人每天 ${fmt(pageTotal / 60 / people)} 分钟`,
      preview: previewBars(pageItems),
      body: `<p class="small muted">Evo 窗口在最前面时停在各页面的时间（最小化、在后面不算），${fmt(people)} 人次。打开次数：从别的页面换过来才算一次。</p>
        ${bars(pageItems, { keep: true })}
        ${numbers(["页面", "小时", "占比", "打开次数"], pageList.map(([k, [s, opens]]) => [escape(PAGE_NAMES[k] ?? k), hoursText(s), share(s, pageTotal), fmt(opens)]))}` }));
    const liveList = Object.entries(live).sort((a, b) => b[1][0] - a[1][0]);
    const liveTotal = liveList.reduce((s, [, [v]]) => s + v, 0);
    const liveItems = liveList.map(([k, [s]]) => [PLATFORM_NAMES[k] ?? k, s, `${hoursText(s)} · ${share(s, liveTotal)}`]);
    const jumps = Object.entries(jump).sort((a, b) => b[1][0] - a[1][0]);
    cards.push(peekCard({ title: "看直播", sub: liveTotal ? `在 Evo 里一共看了 ${hoursText(liveTotal)}` : "还没有人在 Evo 里看过直播",
      preview: previewBars(liveItems),
      body: `<p class="small muted">在 Evo 里看直播，各平台播了多久（同一个平台几格一起放只算一份；不记看的是谁）。</p>
        ${liveTotal ? bars(liveItems, { keep: true }) + numbers(["平台", "小时", "占比", "人次", "人均分钟"], liveList.map(([k, [s, n]]) => [escape(PLATFORM_NAMES[k] ?? k),
          hoursText(s), share(s, liveTotal), fmt(n), fmt(s / 60 / n)])) : ""}
        ${jumps.length ? `<h3>跳到浏览器去看</h3><p class="small muted">点了"去 X 看""发弹幕""送礼物""打开直播间"的次数（虎牙只能这样看）。</p>
          ${bars(jumps.map(([k, [n, p]]) => [PLATFORM_NAMES[k] ?? k, n, `${fmt(n)} 次 · ${fmt(p)} 人次`]), { keep: true })}` : ""}` }));
    const games = hours.reduce((s, n) => s + n, 0);
    const hourItems = hours.map((n, h) => [`${String(h).padStart(2, "0")} 点`, n, `${fmt(n)} 局 · ${share(n, games)}`]);
    cards.push(peekCard({ title: "开局时段", sub: `一共 ${fmt(games)} 局，最多的几个小时：`,
      preview: previewBars([...hourItems].sort((a, b) => b[1] - a[1])),
      body: `<p class="small muted">各小时开了几局（玩家电脑上的时间；开局时间 = 结束时间减去存活时间）。</p>${bars(hourItems, { keep: true })}` }));
  }
  if (pc) {
    const gpuTotal = Object.values(pc.gpu ?? {}).reduce((s, n) => s + n, 0);
    const gpus = Object.entries(pc.gpu ?? {}).filter(([k]) => k !== "").sort((a, b) => b[1] - a[1]);
    const ramTop = countItems(pc.ram, (k) => `${k} GB`)[0];
    cards.push(peekCard({ title: "电脑配置",
      sub: `笔记本 ${pc.laptop?.[1] ? share(pc.laptop[0], pc.laptop[1]) : "—"}${ramTop ? ` · 内存最多的是 ${ramTop[0]}` : ""} · 显卡前三：`,
      preview: previewText(gpus.map(([k, n]) => [k, `${fmt(n)} 人 · ${share(n, gpuTotal)}`])),
      body: `<p class="small muted">${escape(latest)} 发来电脑配置的 ${fmt(pc.n)} 人。显卡是专用显存最多的那块（双显卡笔记本算独显）；内存按档位（16 是 16 GB 到不满 24 GB）。
          笔记本（有电池）：${yesText(pc.laptop)}。</p>
        ${modelTable("显卡", pc.gpu)}${modelTable("CPU", pc.cpu)}
        <h3>内存</h3>${countBars(pc.ram, {}, { keep: true, label: (k) => `${k} GB` })}
        <h3>主显示器刷新率</h3>${countBars(pc.refresh, {}, { label: (k) => `${k} Hz` })}` }));
    // 开关的小横条按比例画（满格 = 100%），不按三项里最大的那个
    const flagRows = [["录像开着", pc.recording], ["派圈助手", pc.paiquan], ["开机自启", pc.autostart]]
      .map(([name, [yes, known] = [0, 0]]) => `<span class="peek-row"><span class="hb-name">${name}</span>
        <span class="hb-track">${known && yes ? `<span class="hb-bar s1" style="width:${((yes / known) * 100).toFixed(1)}%"></span>` : ""}</span>
        <span class="hb-val">${known ? share(yes, known) : "—"}</span></span>`).join("");
    cards.push(peekCard({ title: "功能开关、语言和时区", sub: `${escape(latest)} 发来的 ${fmt(pc.n)} 人`, preview: flagRows,
      body: `<ul class="small">
          <li>录像开着：${yesText(pc.recording)}</li>
          <li>绑定了派圈助手：${yesText(pc.paiquan)}</li>
          <li>开机自启：${yesText(pc.autostart)}</li></ul>
        ${Object.keys(pc.strategy ?? {}).length ? `<h3>录制策略（录像开着的人）</h3>${countBars(pc.strategy, STRATEGY_NAMES)}` : ""}
        <h3>游戏语言</h3>${countBars(pc.lang, LANG_NAMES)}
        <h3>时区</h3>${countBars(pc.tz, {}, { top: 6, label: (k) => tzName(Number(k)) })}` }));
    const answered = Object.values(pc.source ?? {}).reduce((s, n) => s + n, 0);
    cards.push(peekCard({ title: "从哪儿知道 Evo 的", sub: answered ? `${escape(latest)} 开着 Evo 的人里答过的 ${fmt(answered)} 人` : "还没有人答",
      preview: previewBars(countItems(pc.source, (k) => SOURCE_NAMES[k] ?? k)),
      body: `<p class="small muted">总览页顶部问一次（只问开了匿名统计的人，可以跳过）。${escape(latest)} 开着 Evo 的人里答过的 ${fmt(answered)} 人。</p>
        ${answered ? countBars(pc.source, SOURCE_NAMES, { top: 6 }) : ""}` }));
  }
  return `${head}<div class="peek-grid">${cards.join("")}</div>`;
}

// 段位识别按版本：所选范围里每个版本的排位局、读到段位的局。局数少的版本并成"其他"
function tierReadTable(rows) {
  const by = {};
  for (const r of rows) {
    for (const [v, [n, ok]] of Object.entries(r.tierRead ?? {})) {
      const o = (by[v] ??= [0, 0]);
      o[0] += n;
      o[1] += ok;
    }
  }
  const list = Object.entries(by).sort((a, b) => byVersionDesc(a[0], b[0]));
  if (!list.length) return "";
  const shown = list.filter(([, [n]]) => n >= MIN_VERSION_GAMES);
  const small = list.filter(([, [n]]) => n < MIN_VERSION_GAMES);
  const sum = (items) => items.reduce((s, [, [n, ok]]) => [s[0] + n, s[1] + ok], [0, 0]);
  const line = (name, [n, ok], cls = "") => `<tr${cls}><td>${name}</td><td>${fmt(n)}</td><td>${fmt(ok)}</td><td>${pctText((ok / n) * 100)}</td></tr>`;
  return `<div class="table-wrap"><table class="nums"><thead><tr><th>版本</th><th>排位局</th><th>读到段位</th><th>比例</th></tr></thead>
    <tbody>${shown.map(([v, x]) => line(escape(v), x)).join("")}
      ${small.length ? line(`其他 ${small.length} 个`, sum(small)) : ""}
      ${line("合计", sum(list), ' class="sum"')}</tbody></table></div>`;
}

export function statsPage(me, { doc, range, now, banner = "" }) {
  const today = isoDay(now + 8 * HOUR);  // 北京时间的今天（玩家大多在国内）
  const yesterday = isoDay(now + 8 * HOUR - DAY);
  const first = doc.first;
  if (!first || !Object.keys(doc.days).length) {
    return layout({ title: "数据", me, current: "stats", banner, body: `
<div class="stack"><h1>数据</h1><p class="muted">Evo 的使用数据：日活、对局、版本、识别情况、段位、Evo 的占用、玩家画像。</p></div>
<p class="note note-info">还没算过：定时任务每 3 分钟看一次，第一次要从最早的一天补算，过十几分钟再来看。</p>` });
  }
  const span = range === "all" ? null : Number(range);
  const from = span ? isoDay(Date.parse(`${today}T00:00:00Z`) - (span - 1) * DAY) : first;
  const rows = series(doc, from < first ? first : from, today);
  const days = rows.map((r) => r.day);
  const val = (key) => rows.map((r) => (r.missing ? null : r[key] ?? 0));
  const ratio = (part) => rows.map((r) => (r.missing || !r.games ? null : (r[part] / r.games) * 100));
  const day = (d) => doc.days[d];
  const week = Array.from({ length: 7 }, (_, i) => isoDay(Date.parse(`${yesterday}T00:00:00Z`) - i * DAY)).map(day).filter(Boolean);
  const avg = week.length ? week.reduce((s, x) => s + x.dau, 0) / week.length : null;
  const total = Object.values(doc.days).reduce((s, x) => s + (x.fresh ?? 0), 0);
  const y = day(yesterday);
  const before = day(isoDay(Date.parse(`${yesterday}T00:00:00Z`) - DAY));
  const change = y && before?.dau ? `比前一天 ${y.dau >= before.dau ? "+" : ""}${(((y.dau - before.dau) / before.dau) * 100).toFixed(0)}%` : "";
  const tiles = `<section class="tiles kpis" aria-label="几个数">
    ${tile("昨天日活", fmt(y?.dau), `${short(yesterday)}${change ? ` · ${change}` : ""}`)}
    ${tile("近 7 天平均日活", fmt(avg), `${week.length} 天的平均`)}
    ${tile("昨天的对局", fmt(y?.games), `${fmt(y?.players)} 人打了`)}
    ${tile("开过匿名统计的玩家", fmt(total), `从 ${first} 起，第一次出现就算一个`)}</section>`;
  // 版本：最近一个整天（昨天；昨天没数就往前找）
  const latest = [yesterday, ...Object.keys(doc.days).sort().reverse()].find((d) => d <= yesterday && day(d)?.dau);
  const vers = latest ? Object.entries(day(latest).versions).sort((a, b) => byVersionDesc(a[0], b[0])) : [];
  const vmax = Math.max(1, ...vers.map(([, c]) => c));
  const vsum = vers.reduce((s, [, c]) => s + c, 0);
  const versionCard = vers.length ? `<section class="card stack"><h2>在用的版本</h2>
    <p class="small muted">${latest}（最近一个整天）开着 Evo 的人，各用哪个版本。</p>
    <ul class="hbars">${vers.map(([v, c]) => `<li><span class="hb-name">${escape(v)}</span>
      <span class="hb-track"><span class="hb-bar s1" style="width:${((c / vmax) * 100).toFixed(1)}%"></span></span>
      <span class="hb-val">${fmt(c)} 人 · ${((c / vsum) * 100).toFixed(0)}%</span></li>`).join("")}</ul></section>` : "";
  const usage = Object.entries(usageByVersion(rows.filter((r) => !r.missing))).sort((a, b) => byVersionDesc(a[0], b[0]));
  const usageCard = usage.length ? `<section class="card stack"><h2>Evo 自己的占用</h2>
    <p class="small muted">对局中 Evo 平均占一个 CPU 核的多少、内存（${escape(RANGES[range] ?? "")}，0.5.9 起的 Evo 才发）。目标：识别时内存不超过 300 MB。</p>
    <div class="table-wrap"><table class="nums"><thead><tr><th>版本</th><th>局数</th><th>平均 CPU（一个核）</th><th>平均内存</th><th>最高内存</th></tr></thead>
    <tbody>${usage.map(([v, u]) => `<tr><td>${escape(v)}</td><td>${fmt(u.n)}</td><td>${pctText(u.cpu / u.n)}</td><td>${fmt(u.mem / u.n)} MB</td>
      <td>${fmt(u.peak)} MB</td></tr>`).join("")}</tbody></table></div></section>` : "";
  const tabs = `<nav class="tabs" aria-label="看多长时间">${Object.entries(RANGES).map(([k, v]) => `<a href="/stats${k === "30" ? "" : `?range=${k}`}"${String(range) === k ? ' aria-current="page"' : ""}>${v}</a>`).join("")}</nav>`;
  return layout({ title: "数据", me, current: "stats", banner, body: `
<div class="stack"><h1>数据</h1>
  <p class="muted">Evo 的使用数据，只算<b>开了匿名统计的玩家</b>（默认不开，所以比真实的玩家少）。日期是玩家电脑上的日期；对局结束 1 小时以后才传上来，最右边的今天还没算完（虚线、浅色）。
    这些数是 ${escape(ago(doc.computedAt, now))}算的，每 3 小时算一次。只有汇总的数，看不到任何一个人的数据。</p></div>
${tiles}
${tabs}
${chartCard({ title: "日活", note: "每天开着 Evo 的人，和其中打了对局的人", kind: "line", days, today,
  items: [{ name: "开着 Evo", cls: "s1", values: val("dau") }, { name: "打了对局", cls: "s2", values: val("players") }] })}
${chartCard({ title: "新玩家", note: "这一天第一次出现的人（第一次开匿名统计，或者重装以后换了匿名编号）", kind: "stack", days, today,
  items: [{ name: "新玩家", cls: "s1", values: val("fresh") }] })}
${chartCard({ title: "每天的对局", note: "排位、匹配叠起来；认不出模式的算其他", kind: "stack", days, today,
  items: [{ name: "排位", cls: "s1", values: val("ranked") }, { name: "匹配", cls: "s2", values: val("pubs") },
          { name: "其他", cls: "s3", values: rows.map((r) => (r.missing ? null : Math.max(0, (r.games ?? 0) - (r.ranked ?? 0) - (r.pubs ?? 0)))) }] })}
${chartCard({ title: "识别情况", note: "每天的对局里标了待确认的、玩家在战绩页改过的占多少（越低说明 Evo 读得越准）", kind: "line", days, today, unit: "%",
  items: [{ name: "待确认", cls: "s1", values: ratio("review") }, { name: "玩家改过", cls: "s2", values: ratio("edited") }] })}
${chartCard({ title: "段位识别", note: `每天的排位局里读到了段位（大段）的占多少。下面的表按记这一局的 Evo 版本分开，是所选范围里的合计（不到 ${MIN_VERSION_GAMES} 局的版本并成"其他"）`, kind: "line", days, today, unit: "%",
  items: [{ name: "读到段位", cls: "s1", values: rows.map((r) => {
    if (r.missing || !r.tierRead) return null;
    const [n, ok] = Object.values(r.tierRead).reduce((s, [a, b]) => [s[0] + a, s[1] + b], [0, 0]);
    return n ? (ok / n) * 100 : null;
  }) }],
  extra: tierReadTable(rows.filter((r) => !r.missing)) })}
${tierCard(doc.tiers)}
${versionCard}
${usageCard}
${audienceCards(doc, rows, range, yesterday)}` });
}
