// 问 panel_tools.local_config（本机配置）的接口。owner 上有 data-config-url（结尾的 action 换成 read / preview / apply）和 data-token
export function configRequest(owner) {
  return async function request(action, data = {}) {
    const url = owner.dataset.configUrl.replace(/action$/, action);
    const response = await fetch(url, {
      method: "POST", body: new URLSearchParams({ token: owner.dataset.token, ...data }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok || result.error) throw new Error(result.error || "操作失败，请重试");
    return result;
  };
}

// 游戏设置：预览改动（_apex_config_dialog.html 的弹窗），玩家点"确认应用"才写。Steam 启动项只读，不用这个
export function localConfig(owner, notify) {
  const dialog = document.getElementById("apex-config-dialog");
  const diff = document.getElementById("apex-config-diff");
  const request = configRequest(owner);
  let pending;
  let writing = false;

  async function preview(changes, labelFor) {
    if (writing) throw new Error("正在应用，请稍等");
    const result = await request("preview", { changes: JSON.stringify(changes) });
    if (!result.changes.length) return notify("配置已一致，没有需要应用的改动");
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
