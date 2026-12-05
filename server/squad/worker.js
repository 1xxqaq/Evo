// 组队大厅 evo-squad 的外壳：网址请求交给 squad.js 的 handle，定时任务（每分钟）交给 tick；
// 另外开一个只能经 service binding 调的入口（不开公开的网址）：
// - AccountHooks：Evo 账户服务器注销账户时调 deleteAccount(账户编号)，这个人的车、申请、评分、鸽子都删掉（能重复调）。
//   账户服务器 wrangler.toml 里这样绑：[[services]] binding = "SQUAD", service = "evo-squad", entrypoint = "AccountHooks"
// 逻辑和接口说明都在 squad.js；测试 node server/squad/test.mjs 直接测 squad.js（这个文件 import 了 Cloudflare 才有的模块）。

import { WorkerEntrypoint } from "cloudflare:workers";
import * as squad from "./squad.js";

export default {
  fetch: (request, env) => squad.handle(request, env),
  scheduled: (event, env, ctx) => ctx.waitUntil(squad.tick(env)),
};

export class AccountHooks extends WorkerEntrypoint {
  async deleteAccount(accountId) {
    return squad.deleteAccount(this.env, accountId);
  }
}
