import { localConfig } from "./tools_apex_config.js";

const steam = document.getElementById("apex-steam-options");
const read = document.getElementById("apex-steam-read");
const permission = document.getElementById("apex-steam-dialog");
const controls = document.getElementById("apex-steam-controls");
const account = document.getElementById("apex-steam-account");
const load = document.getElementById("apex-steam-load");
const apply = document.getElementById("apex-steam-apply");
const status = document.getElementById("apex-steam-status");
const launch = window.EvoLaunch;
let busy = false;

function tell(message, error = false) {
  status.textContent = message;
  status.dataset.error = error;
}

const config = localConfig(steam, "steam", tell);

function updateButtons() {
  read.disabled = busy;
  account.disabled = busy;
  load.disabled = apply.disabled = busy || !account.value;
}

async function run(work) {
  busy = true;
  updateButtons();
  try { await work(); }
  catch (error) { tell(error.message, true); }
  finally {
    busy = false;
    updateButtons();
  }
}

read.addEventListener("click", () => {
  permission.returnValue = "";
  permission.showModal();
});
permission.addEventListener("close", () => {
  if (permission.returnValue !== "allow") return;
  void run(async () => {
    tell("正在读取 Steam 账号…");
    const result = await config.request("read");
    account.replaceChildren(new Option("选择 Steam 账号", ""));
    for (const entry of result.accounts) account.add(new Option(entry.name, entry.key));
    controls.hidden = !result.accounts.length;
    tell(result.accounts.length ? "" : "没找到本机 Steam 账号");
    if (result.accounts.length) account.focus();
  });
});

account.addEventListener("change", () => {
  tell("");
  updateButtons();
});
load.addEventListener("click", () => void run(async () => {
  const before = JSON.stringify(launch.state());
  const result = await config.request("read", { account: account.value });
  if (JSON.stringify(launch.state()) !== before) throw new Error("当前选择刚被修改，请重新读取");
  const imported = launch.import(result.launch);
  tell(result.launch ? imported : "该账号的启动项为空，已清空当前选择。");
}));
apply.addEventListener("click", () => void run(async () => {
  if (!launch.valid()) throw new Error("请先修正启动项中的数字");
  await config.preview({ launch: launch.state().command }, () => "Apex 启动项", account.value);
}));

const file = document.getElementById("lo-import-file");
const input = document.getElementById("lo-import");
const importStatus = document.getElementById("lo-import-status");
document.getElementById("lo-import-json").addEventListener("click", () => file.click());
file.addEventListener("change", async () => {
  const selected = file.files[0];
  file.value = "";
  if (!selected) return;
  try {
    if (selected.size > 32 * 1024) throw new Error("方案文件不能超过 32 KB");
    const plan = JSON.parse((await selected.text()).replace(/^\uFEFF/, ""));
    const line = plan?.format === "evo-apex-settings" && plan.version === 1 ? plan.launch
      : plan?.kind === "apex-config-snapshot" && [1, 2].includes(plan.version) ? plan.launchOptions?.raw : undefined;
    if (typeof line !== "string" || !line.trim()) throw new Error("这份方案没有可导入的启动项");
    if (line.length > 2000 || /[\r\n]/.test(line)) throw new Error("启动项须为一行文字，最多 2000 字符");
    input.value = line;
    importStatus.textContent = "已读取启动项，确认后可导入当前选择。";
    importStatus.dataset.error = "false";
  } catch (error) {
    importStatus.textContent = error instanceof SyntaxError ? "无法解析 JSON 方案文件" : error.message;
    importStatus.dataset.error = "true";
  }
});
