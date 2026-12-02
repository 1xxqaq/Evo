// 素材池网站的脚本（server/pool/web，2026-12-02）：读征集清单、贡献榜、我的；邮箱验证码登录（服务器替你登录 Evo 账户，浏览器只拿到
// 素材池自己的 Cookie）；上传（先在浏览器里算 SHA-256、问传过没有，再带进度条传）；我的贡献（看、删）；榜上显示昵称还是匿名。
// 只用浏览器自带的功能，不加载任何外部脚本。接口见 pool.js 开头；用 Cookie 时会改东西的请求要带 X-Pool: 1。
"use strict";

const TYPES = {
  "image/jpeg": { kind: "image", max: 20 * 1024 * 1024 },
  "image/png": { kind: "image", max: 20 * 1024 * 1024 },
  "image/webp": { kind: "image", max: 20 * 1024 * 1024 },
  "video/mp4": { kind: "clip", max: 95 * 1024 * 1024 },
};
const SCREENS = { summary: "总结页", xp: "经验值页", lobby: "大厅", in_match: "对局中", match_start: "开局画面", eliminated: "淘汰画面",
  champion: "冠军横幅", squad_out: "返回大厅", hud_top: "右上角", other: "别的", unknown: "认不出的画面" };
const LANGS = { "zh-CN": "简体中文", "zh-TW": "繁體中文", en: "English", ja: "日本語", ko: "한국어", ru: "Русский" };
const ASPECTS = [["16:9", 16 / 9], ["16:10", 16 / 10], ["4:3", 4 / 3], ["5:4", 5 / 4], ["21:9", 21 / 9], ["32:9", 32 / 9]];
const ERRORS = {
  bad_email: "邮箱格式不对", too_often: "太频繁了，过一会儿再试", send_failed: "验证码没发出去，过一会儿再试",
  busy: "今天发的验证码太多了，晚点再试", no_code: "先点\"发验证码\"", expired: "验证码过期了，重新发一个", bad_code: "验证码不对",
  too_many_tries: "输错太多次，这个验证码作废了，重新发一个", turnstile: "人机验证没过，刷新页面再试", account_unavailable: "账户服务器暂时连不上，过一会儿再试",
  signed_out: "登录已失效，请重新登录", banned: "这个账户不能再上传", too_many: "传得太快了，歇一分钟再传", bad_type: "这种文件不收",
  too_large: "文件太大", bad_file: "文件内容和格式对不上", bad_sha256: "文件传的时候坏了，再传一次", bad_meta: "说明写得太长了",
  name_not_allowed: "这个昵称不能显示在榜上（像邮箱、QQ 号，或者有不合适的词），先在 Evo 账户页改个昵称", not_found: "已经没有了",
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const state = { me: null, before: null };

function errorText(reply, status) {
  const code = reply && reply.error;
  if (code === "too_often" && reply.wait) return `太频繁了，${Math.ceil(reply.wait)} 秒后再试`;
  if (code === "bad_code" && reply.left != null) return `验证码不对，还能再试 ${reply.left} 次`;
  return ERRORS[code] || (status ? `服务器出错了（${status}），过一会儿再试` : "连不上服务器，检查一下网络");
}

async function api(path, { method = "GET", body, headers = {} } = {}) {
  const init = { method, credentials: "same-origin", headers: { Accept: "application/json", ...headers } };
  if (method !== "GET") init.headers["X-Pool"] = "1";
  if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers["Content-Type"] = "application/json";
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    return { ok: false, status: 0, data: null, text: errorText(null, 0) };
  }
  const data = await res.json().catch(() => null);
  return { ok: res.ok && data && data.ok, status: res.status, data, text: res.ok ? "" : errorText(data, res.status) };
}

const fmt = (n) => (typeof n === "number" ? n.toLocaleString("zh-CN") : "—");
function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null) node.append(kid);
  return node;
}
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "ico");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}
function when(ts) {
  const d = new Date(ts);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// ---------- 总数、征集清单、贡献榜 ----------

function renderTotals(totals) {
  if (!totals) return;
  $$("[data-total]").forEach((n) => { n.textContent = fmt(totals[n.dataset.total]); });
}

function renderNeeds(data) {
  const list = $("#needs-list");
  list.removeAttribute("aria-busy");
  list.replaceChildren();
  const campaigns = (data && data.campaigns) || [];
  if (!campaigns.length) {
    list.append(el("li", { class: "need-empty", text: "暂时没有特别要征集的。任何 Apex 的画面都欢迎：没见过的分辨率、语言、界面最有用。" }));
  }
  for (const c of campaigns) {
    const tags = [c.kind === "clip" ? "录像片段" : c.kind === "image" ? "截图" : "", c.aspect, LANGS[c.lang] || c.lang, SCREENS[c.screen] || c.screen]
      .filter(Boolean).map((t) => el("span", { class: "tag", text: t }));
    list.append(el("li", { class: "need" },
      el("h3", { class: "need-title", text: c.title }),
      c.note ? el("p", { class: "need-note", text: c.note }) : null,
      tags.length ? el("div", { class: "need-tags" }, tags) : null,
      el("p", { class: "need-have" }, "已有累计", el("span", { class: "num", text: fmt(c.have) }), "份")));
  }
  const body = $("#coverage tbody");
  body.replaceChildren();
  const rows = (data && data.coverage) || [];
  if (!rows.length) body.append(el("tr", {}, el("td", { colspan: "3", class: "muted", text: "还没有收到。第一份就等你了。" })));
  for (const r of rows) {
    body.append(el("tr", {},
      el("td", { class: "latin", text: r.aspect || "不知道" }),
      el("td", { text: LANGS[r.lang] || r.lang || "不知道" }),
      el("td", { class: "num", text: fmt(r.n) })));
  }
}

function renderBoard(data) {
  const list = $("#board-list");
  list.removeAttribute("aria-busy");
  list.replaceChildren();
  const rows = (data && data.board) || [];
  if (!rows.length) {
    list.replaceWith(Object.assign(el("p", { class: "board-empty", id: "board-list", text: "还没有人上榜。在下面传第一份，你就是第 1 名。" })));
    return;
  }
  for (const r of rows) {
    list.append(el("li", { class: `row${r.rank <= 3 ? " top3" : ""}${r.rank === 1 ? " top1" : ""}` },
      el("span", { class: "rank", text: String(r.rank).padStart(2, "0") }),
      el("span", { class: `player${r.name ? "" : " anon"}`, text: r.name || "匿名玩家" }),
      el("span", { class: "count" }, el("span", { class: "num", text: fmt(r.items) }), "份")));
  }
}

function renderMeRank() {
  const box = $("#me-rank");
  const me = state.me;
  if (!me) { box.hidden = true; return; }
  box.replaceChildren();
  if (me.rank) {
    box.append("你现在是", el("strong", { text: `第 ${me.rank} 名` }), `网站上传 ${fmt(me.web_items)} 份`,
      el("span", { class: "muted", text: me.account.show_name ? "榜上显示你的昵称" : "榜上显示成匿名" }));
  } else {
    box.append(el("span", { text: "你还没在网站上传过，传一份就能上榜。" }),
      me.items ? el("span", { class: "muted", text: `Evo 自动传的 ${fmt(me.items)} 份不算进榜。` }) : null);
  }
  box.hidden = false;
}

// ---------- 登录 ----------

function renderAccount() {
  const box = $("#account");
  box.replaceChildren();
  const me = state.me;
  $$("[data-when]").forEach((n) => { n.hidden = (n.dataset.when === "in") !== !!me; });
  if (!me) {
    box.append(el("button", { type: "button", class: "btn btn-primary btn-sm", "data-login": true, text: "登录", onclick: openLogin }));
    return;
  }
  box.append(el("span", { class: "who" }, icon("user"), el("span", { class: "who-name", text: me.account.nickname || "玩家" })),
    el("button", { type: "button", class: "btn btn-ghost btn-sm", text: "退出", onclick: logout }));
  $$("[data-show]").forEach((b) => b.setAttribute("aria-checked", String((b.dataset.show === "1") === !!me.account.show_name)));
  $("#mine-count").replaceChildren("一共", el("span", { class: "num", text: ` ${fmt(me.items)} ` }), "份",
    me.web_items ? `（网站上传 ${fmt(me.web_items)} 份）` : "");
}

function openLogin() {
  const dialog = $("#login");
  $("#login-msg").textContent = "";
  dialog.showModal();
  $("#l-email").focus();
}

async function sendCode() {
  const email = $("#l-email").value.trim();
  const msg = $("#login-msg");
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    msg.className = "form-msg bad";
    msg.textContent = "邮箱格式不对";
    return;
  }
  const btn = $("#l-send");
  btn.disabled = true;
  msg.className = "form-msg";
  msg.textContent = "正在发…";
  const r = await api("/v1/web/code", { method: "POST", body: { email } });
  if (!r.ok) {
    btn.disabled = false;
    msg.className = "form-msg bad";
    msg.textContent = r.text;
    return;
  }
  msg.textContent = `验证码发到了 ${email}，收不到看看垃圾邮件。`;
  $("#code-row").hidden = false;
  $("#l-go").hidden = false;
  $("#l-code").focus();
  let wait = Math.ceil((r.data && r.data.wait) || 60);
  const tick = setInterval(() => {
    wait -= 1;
    btn.textContent = wait > 0 ? `重新发（${wait}）` : "重新发";
    if (wait <= 0) { clearInterval(tick); btn.disabled = false; }
  }, 1000);
}

async function login(e) {
  e.preventDefault();
  const email = $("#l-email").value.trim();
  const code = $("#l-code").value.trim();
  const msg = $("#login-msg");
  if ($("#code-row").hidden) { sendCode(); return; }
  if (!/^\d{6}$/.test(code)) {
    msg.className = "form-msg bad";
    msg.textContent = "验证码是 6 位数字";
    return;
  }
  const btn = $("#l-go");
  btn.disabled = true;
  msg.className = "form-msg";
  msg.textContent = "正在登录…";
  const r = await api("/v1/web/login", { method: "POST", body: { email, code } });
  btn.disabled = false;
  if (!r.ok) {
    msg.className = "form-msg bad";
    msg.textContent = r.text;
    return;
  }
  state.me = r.data;
  $("#login").close();
  $("#l-code").value = "";
  renderAccount();
  renderMeRank();
  loadMine(true);
}

async function logout() {
  await api("/v1/web/logout", { method: "POST" });
  state.me = null;
  renderAccount();
  renderMeRank();
  $("#mine-grid").replaceChildren();
}

// ---------- 上传 ----------

async function sha256(buffer) {
  const hash = await crypto.subtle.digest("SHA-256", buffer);
  return [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function aspectOf(w, h) {
  if (!w || !h) return "";
  const r = w / h;
  const hit = ASPECTS.find(([, v]) => Math.abs(v - r) < 0.02);
  return hit ? hit[0] : "";
}

async function imageSize(file) {
  try {
    const bmp = await createImageBitmap(file);
    const size = [bmp.width, bmp.height];
    bmp.close();
    return size;
  } catch {
    return [null, null];
  }
}

function send(file, sha, meta, onProgress) {
  return new Promise((resolve) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/v1/items");
    xhr.withCredentials = true;
    xhr.setRequestHeader("Content-Type", file.type);
    xhr.setRequestHeader("X-Content-SHA256", sha);
    xhr.setRequestHeader("X-Pool-Meta", encodeURIComponent(JSON.stringify(meta)));
    xhr.setRequestHeader("X-Pool", "1");
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch { /* 不是 JSON */ }
      resolve({ ok: xhr.status === 200 && data && data.ok, data, text: errorText(data, xhr.status), status: xhr.status });
    };
    xhr.onerror = () => resolve({ ok: false, text: errorText(null, 0) });
    xhr.send(file);
  });
}

const jobs = [];
let running = false;

function addFiles(files) {
  if (!state.me) { openLogin(); return; }
  for (const file of files) {
    const spec = TYPES[file.type];
    const thumb = spec && spec.kind === "image" ? el("img", { class: "job-thumb", alt: "", src: URL.createObjectURL(file) }) : el("span", { class: "job-thumb" }, icon("video"));
    const stateEl = el("span", { class: "job-state", text: "等着传" });
    const bar = el("span");
    const row = el("li", { class: "job" }, thumb, el("span", { class: "job-name", text: file.name }), stateEl, el("div", { class: "job-bar" }, bar));
    $("#queue").prepend(row);
    if (!spec) { stateEl.textContent = "这种文件不收"; stateEl.classList.add("bad"); continue; }
    if (file.size > spec.max) { stateEl.textContent = `太大了（最大 ${spec.max / 1024 / 1024} MB）`; stateEl.classList.add("bad"); continue; }
    jobs.push({ file, spec, stateEl, bar, screen: $("#f-screen").value, lang: $("#f-lang").value, note: $("#f-note").value.trim() });
  }
  run();
}

async function run() {
  if (running) return;
  running = true;
  while (jobs.length) {
    const job = jobs.shift();
    const { file, stateEl, bar } = job;
    stateEl.textContent = "准备中…";
    const buffer = await file.arrayBuffer();
    const sha = await sha256(buffer);
    const check = await api(`/v1/items/check?sha256=${sha}`);
    if (check.ok && check.data.exists) {
      bar.style.width = "100%";
      stateEl.textContent = "传过了";
      stateEl.classList.add("ok");
      continue;
    }
    const [width, height] = job.spec.kind === "image" ? await imageSize(file) : [null, null];
    const meta = { reason: "web" };
    if (job.screen) meta.screen = job.screen;
    if (job.lang) meta.lang = job.lang;
    if (job.note) meta.note = job.note;
    if (width) Object.assign(meta, { width, height, aspect: aspectOf(width, height) });
    stateEl.textContent = "正在传 0%";
    const r = await send(file, sha, meta, (p) => { bar.style.width = `${Math.round(p * 100)}%`; stateEl.textContent = `正在传 ${Math.round(p * 100)}%`; });
    if (r.ok) {
      bar.style.width = "100%";
      stateEl.textContent = r.data.duplicate ? "传过了" : "传好了";
      stateEl.classList.add("ok");
      if (!r.data.duplicate) refreshAfterUpload();
    } else {
      stateEl.textContent = r.text;
      stateEl.classList.add("bad");
      if (r.status === 401) { state.me = null; renderAccount(); openLogin(); jobs.length = 0; }
      if (r.status === 429) { jobs.unshift(job); stateEl.textContent = "传得太快了，一分钟后接着传"; await new Promise((ok) => setTimeout(ok, 60000)); }
    }
  }
  running = false;
}

let refreshTimer = null;
function refreshAfterUpload() {  // 传完一批再刷新一次数字和"我的贡献"，不每传一张都刷
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(async () => {
    const me = await api("/v1/me");
    if (me.ok) { state.me = me.data; renderAccount(); renderMeRank(); }
    loadMine(true);
  }, 1500);
}

// ---------- 我的贡献 ----------

async function loadMine(reset) {
  if (!state.me) return;
  if (reset) state.before = null;
  const grid = $("#mine-grid");
  const q = state.before ? `?before=${state.before}` : "";
  const r = await api(`/v1/my/items${q}`);
  if (!r.ok) return;
  if (reset) grid.replaceChildren();
  for (const item of r.data.items) grid.append(tile(item));
  state.before = r.data.items.length ? r.data.items[r.data.items.length - 1].id : state.before;
  $("#mine-more").hidden = !r.data.more;
  $("#mine-empty").hidden = grid.children.length > 0;
}

function describe(item) {
  return [SCREENS[item.screen], item.aspect, LANGS[item.lang], item.width ? `${item.width}×${item.height}` : ""].filter(Boolean).join(" · ") || "没写是什么画面";
}

function tile(item) {
  const file = `/v1/my/items/${item.id}/file`;
  const media = item.kind === "image"
    ? el("img", { src: file, alt: describe(item), loading: "lazy", decoding: "async" })
    : el("span", { class: "tile-video" }, icon("video"));
  const node = el("li", { class: "tile" },
    el("button", { type: "button", class: "tile-open", "aria-label": `查看：${describe(item)}`, onclick: () => view(item) }, media,
      el("span", { class: "tile-src", text: item.source === "web" ? "网站上传" : "Evo 自动" })),
    el("div", { class: "tile-info" }, el("span", { text: `${describe(item)} · ${when(item.captured_at || item.created_at)}` }),
      el("button", { type: "button", class: "icon-btn", "aria-label": "删掉这一份", title: "删掉", onclick: () => remove(item, node) }, icon("trash"))));
  return node;
}

function view(item) {
  const file = `/v1/my/items/${item.id}/file`;
  const box = $("#viewer-media");
  box.replaceChildren(item.kind === "image" ? el("img", { src: file, alt: describe(item) }) : el("video", { src: file, controls: true, autoplay: true }));
  $("#viewer-meta").textContent = `${describe(item)} · ${item.source === "web" ? "网站上传" : "Evo 自动传的"} · 传上来：${when(item.created_at)}`;
  $("#viewer").showModal();
}

async function remove(item, node) {
  if (!confirm("删掉这一份？服务器上也会删掉，不能恢复。")) return;
  node.classList.add("gone");
  const r = await api(`/v1/my/items/${item.id}`, { method: "DELETE" });
  if (!r.ok && r.status !== 404) { node.classList.remove("gone"); alert(r.text); return; }
  node.remove();
  state.me.items = Math.max(0, (state.me.items || 1) - 1);
  if (item.source === "web") state.me.web_items = Math.max(0, (state.me.web_items || 1) - 1);
  renderAccount();
  $("#mine-empty").hidden = $("#mine-grid").children.length > 0;
}

async function setShowName(show) {
  const note = $("#show-note");
  const r = await api("/v1/me", { method: "POST", body: { show_name: show } });
  if (!r.ok) { note.textContent = r.text; note.hidden = false; return; }
  note.hidden = true;
  state.me = r.data;
  renderAccount();
  renderMeRank();
}

// ---------- 开始 ----------

function wire() {
  $$("[data-login]").forEach((b) => b.addEventListener("click", openLogin));
  $$("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
  $("#viewer").addEventListener("close", () => $("#viewer-media").replaceChildren());
  $("#viewer").addEventListener("click", (e) => { if (e.target.id === "viewer") e.target.close(); });
  $("#l-send").addEventListener("click", sendCode);
  $("#login-form").addEventListener("submit", login);
  const input = $("#files"), drop = $("#drop");
  input.addEventListener("change", () => { addFiles([...input.files]); input.value = ""; });
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("over")));
  drop.addEventListener("drop", (e) => { e.preventDefault(); addFiles([...e.dataTransfer.files]); });
  $$("[data-show]").forEach((b) => b.addEventListener("click", () => { if (b.getAttribute("aria-checked") !== "true") setShowName(b.dataset.show === "1"); }));
  $("#mine-more").addEventListener("click", () => loadMine(false));
  $("#uploader").addEventListener("submit", (e) => e.preventDefault());  // 说明框里按回车不整页提交
}

async function start() {
  wire();
  const [needs, board, me] = await Promise.all([api("/v1/needs"), api("/v1/board"), api("/v1/me")]);
  renderTotals((needs.data && needs.data.totals) || (board.data && board.data.totals));
  renderNeeds(needs.ok ? needs.data : null);
  renderBoard(board.ok ? board.data : null);
  state.me = me.ok ? me.data : null;
  renderAccount();
  renderMeRank();
  loadMine(true);
}

start();
