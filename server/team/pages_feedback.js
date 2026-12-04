// 后台「反馈」页（2026-11-30）：玩家在 Evo 反馈版发的反馈。数据和谁能做什么见 feedback.js。外框、颜色在 pages.js。
// 一条一行：编号、类型、状态、顶的人数、举报数、标题、内容、回复；能改的人每条多一个"回复 / 改状态"（展开一个表单）、
// "藏起来 / 放出来"（有人举报、还没看过的多一个"没问题"）、"删除"，附了日志的写短码和"下载日志"，留了 QQ 号的写 QQ 号（这两样只读的看不到）。

import { can } from "./auth.js";
import { CACHE_SECONDS, KIND_NAMES, LOG_DAYS, REPLY_MAX, STATUS_NAMES, VIEWS, logExpired } from "./feedback.js";
import { ago, escape, layout } from "./pages.js";

const OK = { saved: "保存好了", nochange: "没有改动", hidden: "藏起来了：玩家看不到了",
             shown: "标成没问题了：玩家看得到，以后再有人举报也不再进「被举报的」", deleted: "删掉了" };

function badge(text, cls = "") {
  return `<span class="badge${cls ? ` ${cls}` : ""}">${escape(text)}</span>`;
}

function statusBadge(row) {
  const cls = { open: "", doing: "badge-editor", done: "fb-done", wontfix: "fb-quiet", duplicate: "fb-quiet" }[row.status] ?? "";
  const text = row.status === "duplicate" && row.dup_of ? `重复 #${row.dup_of}` : STATUS_NAMES[row.status] ?? row.status;
  return badge(text, cls);
}

function back(view, kind, q) {
  return `<input type="hidden" name="back" value="${escape(new URLSearchParams({ view, ...(kind ? { kind } : {}), ...(q ? { q } : {}) }).toString())}">`;
}

function editForm(row, hidden) {
  const options = Object.entries(STATUS_NAMES)
    .map(([key, name]) => `<option value="${key}"${key === row.status ? " selected" : ""}>${name}</option>`).join("");
  return `<details class="act"><summary class="btn">回复 / 改状态</summary>
    <div class="panel panel-wide"><form method="post" action="/feedback/${row.id}/save" class="stack">${hidden}
      <div class="fb-two">
        <label class="field">状态<select class="input" name="status">${options}</select></label>
        <label class="field">和第几条重复<input class="input" name="dup_of" inputmode="numeric" value="${row.dup_of ?? ""}" placeholder="如 12">
          <span class="help">状态选"重复"时填</span></label>
      </div>
      <label class="field">回复<textarea class="input" name="reply" maxlength="${REPLY_MAX}" placeholder="玩家在 Evo 里看得到，写着你的名字；空着就是不回复">${escape(row.reply ?? "")}</textarea></label>
      <button class="btn btn-primary" type="submit">保存</button>
    </form></div></details>`;
}

function item(row, me, now, view, kind, q) {
  const editor = can(me, "edit");
  const hidden = back(view, kind, q);
  const at = Date.parse(row.created_at);
  const flags = [
    badge(KIND_NAMES[row.kind] ?? row.kind, row.kind === "bug" ? "badge-admin" : ""),
    statusBadge(row),
    `<span class="fb-votes" title="顶的人数">▲ ${row.votes}</span>`,
    row.reports ? badge(`举报 ${row.reports}`, "fb-warn") : "",
    row.hidden ? badge("藏起来了", "fb-warn") : "",
    row.kept ? badge("看过，没问题", "fb-quiet") : "",
  ].join("");
  let log = "";
  if (row.log_code) {
    if (!editor) log = `<p class="small muted">附了日志（管理员和编辑能看）</p>`;
    else if (logExpired(row, now)) log = `<p class="small muted">附了日志 <span class="mono">${escape(row.log_code)}</span>：已经过了 ${LOG_DAYS} 天，存储桶里删掉了</p>`;
    else {
      log = `<p class="small">附了日志 <span class="mono">${escape(row.log_code)}</span> · <a href="/feedback/${row.id}/log">下载日志</a>
        <span class="muted">（${LOG_DAYS} 天后自动删除；在电脑上也可以 python tools/fetch_logs.py ${escape(row.log_code)}）</span></p>`;
    }
  }
  // 玩家选填的 QQ 号（11-30 用户要的）：和日志一样，管理员和编辑才看得到
  if (row.contact) {
    log += editor ? `<p class="small">QQ：<span class="mono">${escape(row.contact)}</span> <span class="muted">（玩家留的，要问细节时加他；只有管理员和编辑看得到）</span></p>`
      : `<p class="small muted">留了 QQ 号（管理员和编辑能看）</p>`;
  }
  const reply = row.reply ?`<div class="fb-reply"><p class="small"><b>${escape(row.reply_by ?? "")}</b> 回复 · ${escape(ago(Date.parse(row.replied_at), now))}</p>
      <p class="fb-text">${escape(row.reply)}</p></div>` : "";
  const actions = editor ? `<div class="fb-actions">${editForm(row, hidden)}
      ${!row.hidden && row.reports && !row.kept ? `<form method="post" action="/feedback/${row.id}/show">${hidden}<button class="btn btn-quiet" type="submit">没问题</button></form>` : ""}
      <form method="post" action="/feedback/${row.id}/${row.hidden ? "show" : "hide"}">${hidden}<button class="btn btn-quiet" type="submit">${row.hidden ? "没问题，放出来" : "藏起来"}</button></form>
      <details class="act"><summary class="btn btn-danger">删除</summary>
        <div class="panel"><p class="small">删掉第 ${row.id} 条？删了找不回来，顶的票、举报也一起删。</p>
          <form method="post" action="/feedback/${row.id}/delete">${hidden}<button class="btn btn-danger btn-wide" type="submit">确定删除</button></form></div></details>
    </div>` : "";
  return `<li class="row fb-item" id="f${row.id}"><div class="row-main">
      <div class="row-name"><span class="mono muted">#${row.id}</span>${flags}</div>
      <p class="fb-title">${escape(row.title)}</p>
      <p class="small muted">${escape(row.version ? `Evo ${row.version} · ` : "")}${escape(ago(at, now))}${row.updated_at ? ` · ${escape(ago(Date.parse(row.updated_at), now))}改过` : ""}</p>
      ${row.body ? `<p class="fb-text">${escape(row.body)}</p>` : ""}
      ${log}${reply}${actions}
    </div></li>`;
}

export function feedbackPage(me, { rows, counts, view, kind, q, now, ok = "", error = "" }) {
  const tab = (key) => {
    const params = new URLSearchParams({ view: key, ...(kind ? { kind } : {}), ...(q ? { q } : {}) });
    return `<a href="/feedback?${params}"${key === view ? ' aria-current="page"' : ""}>${VIEWS[key]}${key === "all" ? "" : ` ${counts[key]}`}</a>`;
  };
  const kinds = [["", "全部类型"], ...Object.entries(KIND_NAMES)]
    .map(([key, name]) => `<option value="${key}"${key === kind ? " selected" : ""}>${name}</option>`).join("");
  const empty = q || kind ? "没有找到。换个词，或者看看别的分页。" : { open: "没有没解决的反馈。", closed: "还没有解决了的反馈。",
    reported: "没有要看的举报（玩家举报不会自动藏，都先到这里；点过\"没问题\"的不再进来）。",
    hidden: "没有藏起来的反馈。", all: "还没有人发过反馈。" }[view];
  return layout({ title: "反馈", me, current: "feedback", body: `
<section class="card stack">
  <div class="title-row"><h1>反馈</h1></div>
  <p class="muted small">玩家在 Evo「反馈」页发的，所有玩家都看得到。${can(me, "edit") ? `回复、改状态以后，玩家最慢约 ${Math.round(CACHE_SECONDS / 60)} 分钟看到。` : "只读的身份只能看。"}</p>
  ${error ? `<div class="note note-error" role="alert">${escape(error)}</div>` : ""}${ok && OK[ok] ? `<p class="note note-ok" role="status">${OK[ok]}</p>` : ""}
  <nav class="tabs" aria-label="分页">${Object.keys(VIEWS).map(tab).join("")}</nav>
  <form method="get" action="/feedback" class="search-row">
    <input type="hidden" name="view" value="${escape(view)}">
    <select class="input fb-kind" name="kind" aria-label="类型">${kinds}</select>
    <input class="input" type="search" name="q" value="${escape(q)}" placeholder="标题、内容里的字，或者编号" aria-label="搜索">
    <button class="btn" type="submit">找</button>
  </form>
  ${rows.length ? `<ul class="list">${rows.map((r) => item(r, me, now, view, kind, q)).join("")}</ul>` : `<p class="muted">${escape(empty)}</p>`}
</section>` });
}
