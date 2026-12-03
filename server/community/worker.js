// 启动项方案分享 evo-community 的外壳：网址请求交给 community.js 的 handle；另外开一个只能经 service binding 调的入口（不开公开的网址）：
// - AccountHooks：Evo 账户服务器注销账户时调 deleteAccount(账户编号)，这个人分享的方案、投的赞踩全删掉（能重复调，一份都没有也算成功）。
//   账户服务器 wrangler.toml 里这样绑：[[services]] binding = "COMMUNITY", service = "evo-community", entrypoint = "AccountHooks"，
//   调用：await env.COMMUNITY.deleteAccount(accountId)（失败会抛异常，账户服务器那边就整个注销回错，玩家可以重试）
// 后台（server/team）不经这里：它直接绑 D1 evo-community，import community.js 里的后台函数。
// 逻辑和接口说明都在 community.js；测试 node server/community/test.mjs 直接测 community.js（这个文件 import 了 Cloudflare 才有的模块）。

import { WorkerEntrypoint } from "cloudflare:workers";
import * as community from "./community.js";

export default {
  fetch: (request, env) => community.handle(request, env),
};

export class AccountHooks extends WorkerEntrypoint {
  async deleteAccount(accountId) {
    return community.deleteAccount(this.env, accountId);
  }
}
