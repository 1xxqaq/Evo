// 后台「方案」页（2026-12-02）：玩家在 Evo 工具页「启动项」里分享的方案（抄作业）。数据和谁能做什么见 presets.js。外框、颜色在 pages.js。
// 一份一行：编号、大家看到的名字、玩家写的名字（等审核 / 通过 / 没通过）、作者（昵称、署名还是匿名）、赞踩、选了哪些启动项、整行命令。
// 能改的人每份多几个按钮：名字通过 / 不通过、藏起来 / 放出来、踩太多也显示 / 恢复自动藏、删除；作者那里拉黑 / 取消、藏昵称 / 取消。
// 玩家写的字（方案名、昵称）一律转义后显示。

import { can } from "./auth.js";
import { CACHE_SECONDS, HIDE_MARGIN, VIEWS } from "./presets.js";
import { ago, escape, layout } from "./pages.js";

const OK = {
  approve: "通过了：玩家写的名字公开了", reject: "没通过：照样显示自动起的名字", hide: "藏起来了：玩家看不到了", unhide: "放出来了",
  show: "放出来了：踩再多也照样显示", unshow: "恢复了：踩比赞多 " + HIDE_MARGIN + " 个就自动藏", delete: "删掉了",
  ban: "拉黑了：他分享的都不显示，也不能再分享", unban: "取消拉黑了", hidename: "藏了昵称：署名的也显示成匿名", showname: "昵称放出来了",
};
const NAME_STATE = { pending: ["名字待审", "fb-warn"], approved: ["名字通过", "fb-done"], rejected: ["名字没通过", "fb-quiet"] };

function badge(text, cls = "") {
  return `<span class="badge${cls ? ` ${cls}` : ""}">${escape(text)}</span>`;
}

function button(action, text, back, cls = "btn-quiet") {
  return `<form method="post" action="${action}">${back}<button class="btn ${cls}" type="submit">${escape(text)}</button></form>`;
}

function item(row, me, now, view) {
  const editor = can(me, "edit");
  const back = `<input type="hidden" name="back" value="${escape(view)}">`;
  const buried = !row.shown && row.down - row.up >= HIDE_MARGIN;
  const flags = [
    row.name && NAME_STATE[row.name_state] ? badge(...NAME_STATE[row.name_state]) : "",
    row.hidden ? badge("藏起来了", "fb-warn") : "",
    buried && !row.hidden ? badge("踩太多，自动藏了", "fb-warn") : "",
    row.shown ? badge("踩多也显示", "fb-quiet") : "",
    row.banned ? badge("作者被拉黑", "badge-admin") : "",
  ].join("");
  const who = row.signed ? `署名 · ${escape(row.nickname || "（没有昵称）")}` : `匿名（昵称 ${escape(row.nickname || "无")}）`;
  const nameNote = row.name_block ? `<span class="muted">（昵称不能公开：${escape(row.name_block)}）</span>` : "";
  const items = (row.items || []).map((it) => `<span class="badge fb-quiet mono">${escape(it.args)}</span>`).join(" ");
  const p = `/presets/${row.id}`;
  const a = `/presets/author/${row.account_id}`;
  const actions = editor ? `<div class="fb-actions">
      ${row.name && row.name_state !== "approved" ? button(`${p}/approve`, "名字通过", back, "btn-primary") : ""}
      ${row.name && row.name_state !== "rejected" ? button(`${p}/reject`, "名字不通过", back) : ""}
      ${button(`${p}/${row.hidden ? "unhide" : "hide"}`, row.hidden ? "放出来" : "藏起来", back)}
      ${buried || row.shown ? button(`${p}/${row.shown ? "unshow" : "show"}`, row.shown ? "恢复自动藏" : "踩多也显示", back) : ""}
      ${button(`${a}/${row.banned ? "unban" : "ban"}`, row.banned ? "取消拉黑作者" : "拉黑作者", back, row.banned ? "btn-quiet" : "btn-danger")}
      ${button(`${a}/${row.name_hidden ? "showname" : "hidename"}`, row.name_hidden ? "放出作者昵称" : "藏作者昵称", back)}
      <details class="act"><summary class="btn btn-danger">删除</summary>
        <div class="panel"><p class="small">删掉第 ${row.id} 份？删了找不回来，赞和踩也一起删。</p>
          <form method="post" action="${p}/delete">${back}<button class="btn btn-danger btn-wide" type="submit">确定删除</button></form></div></details>
    </div>` : "";
  return `<li class="row fb-item" id="p${row.id}"><div class="row-main">
      <div class="row-name"><span class="mono muted">#${row.id}</span>${flags}</div>
      <p class="fb-title">${escape(row.title)}</p>
      ${row.name ? `<p class="small">玩家写的名字：<b>${escape(row.name)}</b></p>` : `<p class="small muted">没写名字</p>`}
      <p class="small muted">${who}${nameNote} · 赞 ${row.up} · 踩 ${row.down} · ${escape(row.evo_version ? `Evo ${row.evo_version} · ` : "")}${escape(ago(row.created, now))}
        · 账户 <span class="mono">${escape(row.account_id.slice(0, 8))}</span></p>
      <p>${items}</p>
      <p class="fb-text mono small">${escape(row.command)}</p>
      ${actions}
    </div></li>`;
}

export function presetsPage(me, { rows, counts, view, now, ok = "", error = "" }) {
  const tab = (key) => `<a href="/presets?view=${key}"${key === view ? ' aria-current="page"' : ""}>${VIEWS[key]} ${counts[key === "banned" ? "banned_presets" : key] ?? ""}</a>`;
  const empty = { pending: "没有等审核的方案名。", buried: `没有踩太多自动藏的（踩比赞多 ${HIDE_MARGIN} 个会到这里）。`, hidden: "没有藏起来的方案。",
    banned: "没有被拉黑的作者分享的方案。", all: "还没有人分享过方案。" }[view];
  return layout({ title: "方案", me, current: "presets", body: `
<section class="card stack">
  <div class="title-row"><h1>方案</h1></div>
  <p class="muted small">玩家在 Evo 工具页「启动项」里分享的方案（抄作业）。玩家写的方案名先审后发：通过以前大家看到的是自动起的名字（"昵称 的方案"或"方案 #编号"）。
    ${can(me, "edit") ? `改了以后玩家最慢约 ${CACHE_SECONDS} 秒看到。` : "只读的身份只能看。"}</p>
  ${error ? `<div class="note note-error" role="alert">${escape(error)}</div>` : ""}${ok && OK[ok] ? `<p class="note note-ok" role="status">${OK[ok]}</p>` : ""}
  <nav class="tabs" aria-label="分页">${Object.keys(VIEWS).map(tab).join("")}</nav>
  ${rows.length ? `<ul class="list">${rows.map((r) => item(r, me, now, view)).join("")}</ul>` : `<p class="muted">${escape(empty)}</p>`}
</section>` });
}
