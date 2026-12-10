import { captureActiveTab } from "./capture";
import { clearPairingState, completeExtensionPairing, loadPairingState } from "./pairing";

function byId<T extends HTMLElement>(id: string): T | null {
  if (typeof document === "undefined") return null;
  return document.getElementById(id) as T | null;
}

function showMessage(statusText: string | null, errorText: string | null): void {
  const statusEl = byId<HTMLElement>("msg-status");
  const errorEl = byId<HTMLElement>("msg-error");
  if (statusEl) {
    statusEl.textContent = statusText || "";
    statusEl.hidden = !statusText;
  }
  if (errorEl) {
    errorEl.textContent = errorText || "";
    errorEl.hidden = !errorText;
  }
}

export async function refreshPopupUi(): Promise<void> {
  const badge = byId<HTMLElement>("status-badge");
  const pairSec = byId<HTMLElement>("pair-section");
  const capSec = byId<HTMLElement>("capture-section");
  const originInput = byId<HTMLInputElement>("api-origin");

  try {
    const state = await loadPairingState();
    if (originInput && state.apiOrigin) {
      originInput.value = state.apiOrigin;
    }
    if (badge) {
      badge.textContent = state.paired
        ? `已配对（${state.apiOrigin} · capture:write）`
        : "未配对：仅授权后抓取当前页，绝不后台静默采集";
    }
    if (pairSec) pairSec.hidden = state.paired;
    if (capSec) capSec.hidden = !state.paired;
  } catch (err) {
    showMessage(null, err instanceof Error ? err.message : "无法读取插件存储状态");
  }
}

export function initPopupDom(): void {
  if (typeof document === "undefined") return;
  const pairBtn = byId<HTMLButtonElement>("pair-btn");
  const captureBtn = byId<HTMLButtonElement>("capture-btn");
  const unpairBtn = byId<HTMLButtonElement>("unpair-btn");
  const originInput = byId<HTMLInputElement>("api-origin");
  const codeInput = byId<HTMLInputElement>("pair-code");

  pairBtn?.addEventListener("click", async () => {
    showMessage("正在配对…", null);
    try {
      await completeExtensionPairing({
        code: codeInput?.value || "",
        apiOrigin: originInput?.value || "http://localhost:8000",
      });
      if (codeInput) codeInput.value = "";
      showMessage("配对成功，已获得受限 capture:write 权限。", null);
      await refreshPopupUi();
    } catch (err) {
      showMessage(null, err instanceof Error ? err.message : "配对失败");
    }
  });

  captureBtn?.addEventListener("click", async () => {
    showMessage("正在抓取当前页面…", null);
    const res = await captureActiveTab();
    if (res.ok) {
      showMessage(`抓取成功（${res.capture_id}），请回到 InterviewBuddy 查看可编辑预览。`, null);
    } else {
      showMessage(null, res.error || "抓取失败");
    }
  });

  unpairBtn?.addEventListener("click", async () => {
    await clearPairingState();
    showMessage("已清除本地配对令牌。", null);
    await refreshPopupUi();
  });

  void refreshPopupUi();
}

if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", initPopupDom);
}
