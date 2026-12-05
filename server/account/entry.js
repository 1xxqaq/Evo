// 账户服务器 evo-account 的外壳（2026-12-05 加的，wrangler.toml 的 main）：网址请求、定时任务照旧交给 worker.js；
// 另外开一个只能经 service binding 调的入口（不开公开的网址）：
// - SquadHooks：组队服务器（server/squad）发组队邮件时调 mail(账户编号, 种类, 内容)，这里查出邮箱、用固定的几句话发（worker.js 的 squadMail）。
//   组队服务器 wrangler.toml 里这样绑：[[services]] binding = "MAIL", service = "evo-account", entrypoint = "SquadHooks"
// 测试 node server/account/test.mjs 直接测 worker.js（这个文件 import 了 Cloudflare 才有的模块）。

import { WorkerEntrypoint } from "cloudflare:workers";
import worker, { squadMail } from "./worker.js";

export default worker;

export class SquadHooks extends WorkerEntrypoint {
  async mail(accountId, kind, info) {
    return squadMail(this.env, accountId, kind, info);
  }
}
