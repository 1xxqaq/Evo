// 后台「网友启动项」页的数据（2026-12-04 用户定的）：Evo 工具页「启动项」的「非官方」栏，网友投稿的、没核实过的启动项，
// 存在方案分享服务器的数据库 evo-community 的 tips 表里（表见 server/community/schema.sql，投稿、投票在 server/community/community.js）。
// 用户定的：先审后发（通过了才公开）、开发者手动转正（核实过、加进 Evo 的正式清单 code/launch_options.py 以后，在这里点"转正"，
// 非官方栏里收起来、不再投票）、踩比赞多 HIDE_MARGIN 个自动藏。这里用后台绑的 COMMUNITY（同一个 D1）直接调 community.js 的后台函数。
// 谁能做什么同「方案」页：登录了都能看；管理员和编辑能改。改了以后玩家最慢 CACHE_SECONDS 秒看到（列表有缓存）。
// 拉黑投稿的人用「方案」页那条路（/presets/author/…，authors 是同一张表，拉黑了方案和网友启动项都不显示）。

import * as community from "../community/community.js";
import { Refuse } from "./store.js";

export const CACHE_SECONDS = community.CACHE_SECONDS;
export const HIDE_MARGIN = community.HIDE_MARGIN;
export const VIEWS = { pending: "待审", approved: "公开的", buried: "踩太多藏的", hidden: "藏起来的", promoted: "转正了的",
  rejected: "没通过的", all: "全部" };

function db(env) {
  if (!env.COMMUNITY) throw new Refuse("后台没有连上方案分享的数据库（wrangler.toml 的 COMMUNITY）");
  return { DB: env.COMMUNITY };
}

export const tipCounts = (env) => community.adminTipCounts(db(env));
export const tipList = (env, view) => community.adminTipList(db(env), Object.hasOwn(VIEWS, view) ? view : "pending");

// 一条：approve 通过（公开）、reject 不通过、promote 转正、unpromote 取消转正（回到公开、能投票）、
// hide / unhide 藏、放，show / unshow 踩太多也照样显示 / 恢复自动藏，delete 删
export async function tipAction(env, id, action) {
  const d = db(env);
  const done = {
    approve: () => community.setTipReview(d, id, "approved"),
    reject: () => community.setTipReview(d, id, "rejected"),
    promote: () => community.setTipReview(d, id, "promoted"),
    unpromote: () => community.setTipReview(d, id, "approved"),
    hide: () => community.setTipHidden(d, id, true),
    unhide: () => community.setTipHidden(d, id, false),
    show: () => community.setTipShown(d, id, true),
    unshow: () => community.setTipShown(d, id, false),
    delete: () => community.deleteTip(d, id),
  }[action];
  if (!done) throw new Refuse("没有这个操作");
  if (!(await done())) throw new Refuse("这条启动项已经没有了");
}
