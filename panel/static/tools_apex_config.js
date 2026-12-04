export function localConfig(owner, scope, notify) {
  const dialog = document.getElementById("apex-config-dialog");
  const diff = document.getElementById("apex-config-diff");
  const isSteam = scope === "steam";
  let pending;
  let writing = false;

  async function request(action, data = {}) {
    const url = owner.dataset.configUrl.replace(/action$/, action);
    const response = await fetch(url, {
      method: "POST", body: new URLSearchParams({ token: owner.dataset.token, ...data }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok || result.error) throw new Error(result.error || "操作失败，请重试");
    return result;
  }

  async function preview(changes, labelFor, account = "") {
    if (writing) throw new Error("正在应用，请稍等");
    const result = await request("preview", { changes: JSON.stringify(changes), account });
    if (!result.changes.length) return notify("配置已一致，没有需要应用的改动");
    document.getElementById("apex-config-dialog-title").textContent = isSteam
      ? `应用到 Steam 账号「${result.accountName}」` : "应用到 Apex 游戏设置";
    document.getElementById("apex-config-dialog-desc").textContent = isSteam
      ? "请先退出 Steam 和 Apex。Evo 会先备份原配置，再应用以下改动。"
      : "请先退出 Apex。Evo 会先备份原配置，再应用以下改动。";
    diff.replaceChildren();
    for (const change of result.changes) {
      const item = document.createElement("li");
      const before = change.before === "" ? "空" : change.before ?? "未设置";
      item.textContent = `${labelFor(change.key)}：${before} → ${change.after === "" ? "空" : change.after}`;
      diff.append(item);
    }
    pending = result.preview;
    dialog.returnValue = "";
    dialog.showModal();
  }

  dialog.addEventListener("close", async () => {
    const token = pending;
    pending = undefined;
    if (dialog.returnValue !== "allow" || !token) return;
    writing = true;
    try {
      const result = await request("apply", { preview: token });
      notify(`已应用。原文件备份在 ${result.backup}`);
    } catch (error) { notify(error.message, true); }
    finally { writing = false; }
  });

  return { request, preview };
}
