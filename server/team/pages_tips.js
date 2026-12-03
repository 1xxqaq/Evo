// 后台「网友启动项」页（2026-12-04）：Evo 工具页「启动项」的「非官方」栏里网友投稿的启动项。数据和谁能做什么见 tips.js。外框、颜色在 pages.js。
// 一条一行：编号、审到哪了、启动项、效果说明、赞踩、投稿的人（只写账户编号的前 8 位；开发者放的写"开发者放的"）。
// 能改的人每条多几个按钮：通过 / 不通过、转正 / 取消转正、藏起来 / 放出来、踩太多也显示 / 恢复自动藏、拉黑投稿的人、删除。
// 玩家写的字（启动项、效果说明）一律转义后显示。

import { can } from "./auth.js";
import { CACHE_SECONDS, HIDE_MARGIN, VIEWS } from "./tips.js";
import { ago, escape, layout } from "./pages.js";

const OK = {
  approve: "通过了：公开到非官方栏，大家能投票", reject: "没通过：不公开", promote: "转正了：非官方栏里收起来、不再投票（记得把它加进 Evo 的正式清单）",
  unpromote: "取消转正了：回到非官方栏，能投票", hide: "藏起来了：玩家看不到了", unhide: "放出来了",
  show: "放出来了：踩再多也照样显示", unshow: "恢复了：踩比赞多 " + HIDE_MARGIN + " 个就自动藏", delete: "删掉了",
  ban: "拉黑了：他投的启动项、分享的方案都不显示，也不能再投、再分享", unban: "取消拉黑了",
};
const REVIEW = { pending: ["待审", "fb-warn"], approved: ["公开", "fb-done"], rejected: ["没通过", "fb-quiet"], promoted: ["转正了", "badge-admin"] };
const ACCOUNT = /^[0-9a-f]{32}$/;

function badge(text, cls = "") {
  return `<span class="badge${cls ? ` ${cls}` : ""}">${escape(text)}</span>`;
}

function button(action, text, back, cls = "btn-quiet") {
  return `<form method="post" action="${action}">${back}<button class="btn ${cls}" type="submit">${escape(text)}</button></form>`;
}

function item(row, me, now, view) {
  const editor = can(me, "edit");
  const back = `<input type="hidden" name="back" value="${escape(view)}">`;
  const buried = row.review === "approved" && !row.shown && row.down - row.up >= HIDE_MARGIN;
  const flags = [
    REVIEW[row.review] ? badge(...REVIEW[row.review]) : "",
    row.hidden ? badge("藏起来了", "fb-warn") : "",
    buried && !row.hidden ? badge("踩太多，自动藏了", "fb-warn") : "",
    row.shown ? badge("踩多也显示", "fb-quiet") : "",
    row.banned ? badge("投稿的人被拉黑", "badge-admin") : "",
  ].join("");
  const real = ACCOUNT.test(row.account_id);
  const who = real ? `账户 <span class="mono">${escape(row.account_id.slice(0, 8))}</span>${row.nickname ? `（昵称 ${escape(row.nickname)}，不公开）` : ""}`
    : "开发者放的";
  const t = `/tips/${row.id}`;
  const actions = editor ? `<div class="fb-actions">
      ${row.review === "pending" || row.review === "rejected" ? button(`${t}/approve`, "通过", back, "btn-primary") : ""}
      ${row.review === "pending" || row.review === "approved" ? button(`${t}/reject`, "不通过", back) : ""}
      ${row.review === "approved" ? button(`${t}/promote`, "转正", back) : ""}
      ${row.review === "promoted" ? button(`${t}/unpromote`, "取消转正", back) : ""}
      ${button(`${t}/${row.hidden ? "unhide" : "hide"}`, row.hidden ? "放出来" : "藏起来", back)}
      ${buried || row.shown ? button(`${t}/${row.shown ? "unshow" : "show"}`, row.shown ? "恢复自动藏" : "踩多也显示", back) : ""}
      ${real ? button(`/tips/author/${row.account_id}/${row.banned ? "unban" : "ban"}`, row.banned ? "取消拉黑投稿的人" : "拉黑投稿的人", back,
        row.banned ? "btn-quiet" : "btn-danger") : ""}
      <details class="act"><summary class="btn btn-danger">删除</summary>
        <div class="panel"><p class="small">删掉第 ${row.id} 条？删了找不回来，赞和踩也一起删。</p>
          <form method="post" action="${t}/delete">${back}<button class="btn btn-danger btn-wide" type="submit">确定删除</button></form></div></details>
    </div>` : "";
  return `<li class="row fb-item" id="t${row.id}"><div class="row-main">
      <div class="row-name"><span class="mono muted">#${row.id}</span>${flags}</div>
      <p class="fb-title mono">${escape(row.args)}</p>
      <p class="fb-text">${escape(row.effect)}</p>
      <p class="small muted">赞 ${row.up} · 踩 ${row.down} · ${escape(row.evo_version ? `Evo ${row.evo_version} · ` : "")}${escape(ago(row.created, now))} · ${who}</p>
      ${actions}
    </div></li>`;
}

export function tipsPage(me, { rows, counts, view, now, ok = "", error = "" }) {
  const tab = (key) => `<a href="/tips?view=${key}"${key === view ? ' aria-current="page"' : ""}>${VIEWS[key]} ${counts[key] ?? ""}</a>`;
  const empty = { pending: "没有等审核的投稿。", approved: "没有公开的。", buried: `没有踩太多自动藏的（踩比赞多 ${HIDE_MARGIN} 个会到这里）。`,
    hidden: "没有藏起来的。", promoted: "还没有转正的。", rejected: "没有没通过的。", all: "还没有人投稿。" }[view];
  return layout({ title: "网友启动项", me, current: "tips", body: `
<section class="card stack">
  <div class="title-row"><h1>网友启动项</h1></div>
  <p class="muted small">Evo 工具页「启动项」的「非官方」栏：网友投稿的、没核实过的启动项，大家点赞点踩。先审后发：通过了才公开；
    踩比赞多 ${HIDE_MARGIN} 个自动藏。"转正"：核实过、加进 Evo 的正式清单（<span class="mono">code/launch_options.py</span>）以后点，非官方栏里收起来、不再投票。
    "公开的"按赞 − 踩排，赞多的可以拿去核实。
    ${can(me, "edit") ? `改了以后玩家最慢约 ${CACHE_SECONDS} 秒看到。` : "只读的身份只能看。"}</p>
  ${error ? `<div class="note note-error" role="alert">${escape(error)}</div>` : ""}${ok && OK[ok] ? `<p class="note note-ok" role="status">${OK[ok]}</p>` : ""}
  <nav class="tabs" aria-label="分页">${Object.keys(VIEWS).map(tab).join("")}</nav>
  ${rows.length ? `<ul class="list">${rows.map((r) => item(r, me, now, view)).join("")}</ul>` : `<p class="muted">${escape(empty)}</p>`}
</section>` });
}
