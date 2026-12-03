// 检查腾讯云邮件推送配好了没有（第二条发信通道，见 worker.js"腾讯云邮件推送"）：用户在自己的 PowerShell 里跑，密钥不经过别人。
//   $env:TENCENT_SECRET_ID = "AKID…"; $env:TENCENT_SECRET_KEY = "…"
//   node server/account/tencent_check.mjs                  只读：发信域名验证了没有、发件地址、模板审核到哪了（顺便证明签名对）
//   node server/account/tencent_check.mjs --send 邮箱地址   再用模板真发一封验证码信（验证码是随便生成的），看进没进收件箱
// 地域、发件地址、模板编号从 wrangler.toml 的 [vars] 读，和线上一样；还没填进去时，可以先用 --template 编号、--region 地域 试
// （列表全是 0 个、真发回"请检查Region参数"：东西建在另一个地域，12-03 用户第一次试就是这样）。
// 只调腾讯云的接口，不碰 Cloudflare、不碰账户数据库。

import { readFileSync } from "node:fs";
import { newCode, tencentCall, tencentReady, tencentSend } from "./worker.js";

const toml = readFileSync(new URL("./wrangler.toml", import.meta.url), "utf-8");
const tomlVar = (name) => (new RegExp(`^${name}\\s*=\\s*"([^"]*)"`, "m").exec(toml) || [])[1] || "";
const arg = (name) => { const at = process.argv.indexOf(name); return at > 0 ? process.argv[at + 1] || "" : null; };
const env = {
  TENCENT_SECRET_ID: process.env.TENCENT_SECRET_ID || "",
  TENCENT_SECRET_KEY: process.env.TENCENT_SECRET_KEY || "",
  TENCENT_SES_REGION: arg("--region") ?? tomlVar("TENCENT_SES_REGION"),  // 腾讯云邮件推送分广州（ap-guangzhou）、香港（ap-hongkong）
  TENCENT_SES_FROM: tomlVar("TENCENT_SES_FROM"),
  TENCENT_SES_TEMPLATE: arg("--template") ?? tomlVar("TENCENT_SES_TEMPLATE"),
};

if (!env.TENCENT_SECRET_ID || !env.TENCENT_SECRET_KEY) {
  console.log("先在这个 PowerShell 窗口里设好密钥：$env:TENCENT_SECRET_ID = \"…\"; $env:TENCENT_SECRET_KEY = \"…\"");
  process.exit(1);
}
console.log(`地域 ${env.TENCENT_SES_REGION}，发件地址 ${env.TENCENT_SES_FROM}，`
  + `模板编号 ${env.TENCENT_SES_TEMPLATE}（${arg("--template") === null ? "wrangler.toml" : "--template"}）\n`);

async function show(title, action, body, print) {
  try {
    print(await (typeof action === "function" ? action() : tencentCall(env, action, body)));
  } catch (e) {
    console.log(`${title}：出错 ${e.code}：${e.message}`);
    if (e.code === "AuthFailure.SignatureFailure") console.log("  签名不对：密钥复制错了，或 worker.js 的 tc3Sign 有问题");
    if (String(e.code).startsWith("UnauthorizedOperation")) console.log("  这个子账号没有邮件推送的权限：给它加 QcloudSESFullAccess 或只读权限");
  }
}

await show("发信域名", "ListEmailIdentities", {}, (r) => {
  const list = r.EmailIdentities || [];
  console.log(`发信域名（${list.length} 个）：`);
  for (const d of list) {
    console.log(`  ${d.IdentityName}  能发信：${d.SendingEnabled ? "是" : "否（DNS 记录还没验证通过）"}  信誉等级 ${d.CurrentReputationLevel}  每天额度 ${d.DailyQuota}`);
  }
});
await show("发件地址", "ListEmailAddress", {}, (r) => {
  const list = r.EmailSenders || [];
  console.log(`发件地址（${list.length} 个）：${list.map((s) => s.EmailAddress + (s.EmailSenderName ? `（${s.EmailSenderName}）` : "")).join("、") || "还没建"}`);
});
await show("模板", "ListEmailTemplates", { Limit: 50, Offset: 0 }, (r) => {
  const states = { 0: "审核通过", 1: "审核中", 2: "没通过" };
  const list = r.TemplatesMetadata || [];
  console.log(`模板（${list.length} 个）：`);
  for (const t of list) {
    const mine = String(t.TemplateID) === env.TENCENT_SES_TEMPLATE ? "  ← 现在用的就是这个" : "";
    console.log(`  编号 ${t.TemplateID}  ${t.TemplateName}  ${states[t.TemplateStatus] ?? `状态 ${t.TemplateStatus}`}${t.ReviewReason ? `（${t.ReviewReason}）` : ""}${mine}`);
  }
});

const to = arg("--send");
if (to !== null) {
  if (!tencentReady(env)) {
    console.log("\n还不能真发：模板编号还是 0（加上 --template 编号，或填进 wrangler.toml 的 TENCENT_SES_TEMPLATE）");
    process.exit(1);
  }
  const code = newCode();
  await show("\n真发一封", () => tencentSend(env, to, code, "login"), null, (r) => console.log(`\n发出去了（MessageId ${r.MessageId}），验证码 ${code}。去 ${to} 看看进的是收件箱还是垃圾箱`));
}
