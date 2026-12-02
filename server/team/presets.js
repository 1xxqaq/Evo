// 后台「方案」页的数据（2026-12-02 用户定的）：玩家在 Evo 工具页「启动项」里分享的方案（抄作业），存在方案分享服务器的数据库
// evo-community 里（表见 server/community/schema.sql，玩家分享、投票在 server/community/community.js）。
// 这里用后台绑的 COMMUNITY（同一个 D1）直接调 community.js 的后台函数：审方案名（先审后发：通过了才公开玩家写的名字）、
// 藏起来 / 放出来、踩太多自动藏的放出来、删、拉黑作者（他分享的都不显示、不能再分享）、藏作者的昵称（署名的也显示成匿名）。
// 谁能做什么同「反馈」页：登录了都能看；管理员和编辑能改。改了以后玩家最慢 CACHE_SECONDS 秒看到（方案服务器的列表有缓存）。

import * as community from "../community/community.js";
import { Refuse } from "./store.js";

export const CACHE_SECONDS = community.CACHE_SECONDS;
export const HIDE_MARGIN = community.HIDE_MARGIN;
export const VIEWS = { pending: "名字待审", buried: "踩太多藏的", hidden: "藏起来的", banned: "拉黑的人分享的", all: "全部" };
const ACCOUNT = /^[0-9a-f]{32}$/;

function db(env) {
  if (!env.COMMUNITY) throw new Refuse("后台没有连上方案分享的数据库（wrangler.toml 的 COMMUNITY）");
  return { DB: env.COMMUNITY };
}

export const presetCounts = (env) => community.adminCounts(db(env));
export const presetList = (env, view) => community.adminList(db(env), Object.hasOwn(VIEWS, view) ? view : "pending");

// 一份方案：approve / reject 审名字，hide / unhide 藏、放，show / unshow 踩太多也照样显示 / 恢复自动藏，delete 删
export async function presetAction(env, id, action) {
  const d = db(env);
  const done = {
    approve: () => community.setNameState(d, id, "approved"),
    reject: () => community.setNameState(d, id, "rejected"),
    hide: () => community.setHidden(d, id, true),
    unhide: () => community.setHidden(d, id, false),
    show: () => community.setShown(d, id, true),
    unshow: () => community.setShown(d, id, false),
    delete: () => community.deletePreset(d, id),
  }[action];
  if (!done) throw new Refuse("没有这个操作");
  if (!(await done())) throw new Refuse(action === "approve" || action === "reject" ? "这份方案没有名字，或者已经没有了" : "这份方案已经没有了");
}

// 一个作者：ban / unban 拉黑、取消；hidename / showname 藏昵称、取消
export async function authorAction(env, accountId, action) {
  if (!ACCOUNT.test(accountId)) throw new Refuse("账户编号不对");
  const d = db(env);
  const done = {
    ban: () => community.setBanned(d, accountId, true),
    unban: () => community.setBanned(d, accountId, false),
    hidename: () => community.setNameHidden(d, accountId, true),
    showname: () => community.setNameHidden(d, accountId, false),
  }[action];
  if (!done) throw new Refuse("没有这个操作");
  if (!(await done())) throw new Refuse("没有这个作者（可能已经注销了）");
}
