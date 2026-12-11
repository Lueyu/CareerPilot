// src/adapters/index.ts
var ADAPTER_SELECTORS = {
  linkedin: [
    { selector: "section.artdeco-card, .experience-item, .pvs-list__outer-container, .pv-profile-section", kind: "experience" },
    { selector: ".jobs-description__content, .jobs-box__html-content, .show-more-less-html__markup", kind: "jd" },
    { selector: "main", kind: "summary" }
  ],
  zhipin: [
    { selector: ".job-detail-section, .job-sec-text, .detail-content", kind: "jd" },
    { selector: ".resume-item, .work-exp-box, .history-item, .project-exp-box", kind: "experience" },
    { selector: ".resume-detail, main", kind: "summary" }
  ],
  liepin: [
    { selector: ".job-intro-container, .job-detail-company, .paragraph-box", kind: "jd" },
    { selector: ".resume-section, .work-experience, .project-experience", kind: "experience" },
    { selector: "main", kind: "summary" }
  ],
  maimai: [
    { selector: ".work-exp, .profile-section, .resume-card, .contact-card", kind: "experience" },
    { selector: ".feed-card, .job-detail, main", kind: "summary" }
  ],
  generic: [
    { selector: "article, main, section", kind: "summary" }
  ]
};
function hostMatches(host, suffix) {
  return host === suffix || host.endsWith(`.${suffix}`);
}
function detectProviderHint(url) {
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.toLowerCase();
    if (hostMatches(host, "linkedin.com") || hostMatches(host, "lnkd.in")) return "linkedin";
    if (hostMatches(host, "zhipin.com")) return "zhipin";
    if (hostMatches(host, "liepin.com")) return "liepin";
    if (hostMatches(host, "maimai.cn")) return "maimai";
  } catch {
  }
  return "generic";
}
function extractPageInPageContext(targetUrl, selectorMap) {
  const d = globalThis.document;
  const host = (() => {
    try {
      return new URL(targetUrl).hostname.toLowerCase();
    } catch {
      return "";
    }
  })();
  let provider = "generic";
  if (host === "linkedin.com" || host.endsWith(".linkedin.com") || host === "lnkd.in") provider = "linkedin";
  else if (host === "zhipin.com" || host.endsWith(".zhipin.com")) provider = "zhipin";
  else if (host === "liepin.com" || host.endsWith(".liepin.com")) provider = "liepin";
  else if (host === "maimai.cn" || host.endsWith(".maimai.cn")) provider = "maimai";
  const rules = selectorMap[provider] || selectorMap.generic || [];
  const title = String(d?.title || "").trim().slice(0, 500);
  const bodyEl = d?.body || d?.documentElement;
  const bodyRaw = typeof bodyEl?.innerText === "string" ? bodyEl.innerText : String(bodyEl?.textContent || "");
  const text = bodyRaw.replace(/\r\n/g, "\n").trim().slice(0, 18e4);
  const sections = [];
  const seen = /* @__PURE__ */ new Set();
  if (typeof d?.querySelectorAll === "function") {
    for (const rule of rules) {
      let list = [];
      try {
        list = d.querySelectorAll(rule.selector);
      } catch {
        list = [];
      }
      for (const el of list) {
        const raw = typeof el.innerText === "string" ? el.innerText : String(el.textContent || "");
        const content = raw.replace(/\r\n/g, "\n").trim();
        if (!content || content.length < 12) continue;
        const key = content.slice(0, 200).replace(/\s+/g, " ").toLowerCase();
        if (seen.has(key)) continue;
        seen.add(key);
        const hNode = typeof el.querySelector === "function" ? el.querySelector("h1, h2, h3, h4, .title") : null;
        const hText = hNode ? String(hNode.innerText || hNode.textContent || "").trim() : "";
        const firstLine = content.split("\n")[0]?.trim() || "";
        sections.push({
          heading: (hText || rule.headingHint || firstLine).slice(0, 120),
          content: content.slice(0, 12e3),
          kind: rule.kind
        });
        if (sections.length >= 40) break;
      }
      if (sections.length >= 40) break;
    }
  }
  return {
    url: targetUrl,
    title,
    text,
    sections,
    provider_hint: provider
  };
}

// src/pairing.ts
var STORAGE_KEYS = {
  captureToken: "ib_capture_token",
  apiOrigin: "ib_api_origin",
  deviceId: "ib_device_id",
  workspaceId: "ib_workspace_id",
  deviceName: "ib_device_name",
  scopes: "ib_scopes",
  pairedAt: "ib_paired_at"
};
function resolveStorage(storage) {
  if (storage) return storage;
  const g = globalThis;
  if (g.chrome?.storage?.local) return g.chrome.storage.local;
  throw new Error("chrome.storage.local is unavailable");
}
function normalizeApiOrigin(raw) {
  const trimmed = String(raw || "").trim();
  if (!trimmed) {
    throw new Error("API origin is required");
  }
  const parsed = new URL(trimmed);
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("API origin must use http:// or https://");
  }
  return parsed.origin;
}
async function loadPairingState(storage) {
  const area = resolveStorage(storage);
  const raw = await area.get(Object.values(STORAGE_KEYS));
  const rawToken = raw[STORAGE_KEYS.captureToken];
  const rawOrigin = raw[STORAGE_KEYS.apiOrigin];
  const rawScopes = raw[STORAGE_KEYS.scopes];
  const rawDeviceId = raw[STORAGE_KEYS.deviceId];
  const rawWorkspaceId = raw[STORAGE_KEYS.workspaceId];
  const rawDeviceName = raw[STORAGE_KEYS.deviceName];
  const rawPairedAt = raw[STORAGE_KEYS.pairedAt];
  const captureToken = typeof rawToken === "string" ? rawToken.trim() : "";
  const apiOrigin = typeof rawOrigin === "string" ? rawOrigin.trim() : "";
  const scopes = Array.isArray(rawScopes) ? rawScopes.map((s) => String(s)) : [];
  const paired = Boolean(captureToken.startsWith("ib_dev_") && apiOrigin);
  return {
    paired,
    captureToken,
    apiOrigin,
    deviceId: typeof rawDeviceId === "number" ? rawDeviceId : null,
    workspaceId: typeof rawWorkspaceId === "number" ? rawWorkspaceId : null,
    deviceName: typeof rawDeviceName === "string" ? rawDeviceName : "InterviewBuddy Capture",
    scopes,
    pairedAt: typeof rawPairedAt === "string" ? rawPairedAt : ""
  };
}
async function clearPairingState(storage) {
  const area = resolveStorage(storage);
  await area.remove(Object.values(STORAGE_KEYS));
}
async function completeExtensionPairing(params) {
  const cleanCode = String(params.code || "").replace(/\D/g, "");
  if (cleanCode.length !== 6) {
    throw new Error("\u8BF7\u8F93\u5165\u5B8C\u6574\u7684 6 \u4F4D\u8BBE\u5907\u914D\u5BF9\u7801");
  }
  const apiOrigin = normalizeApiOrigin(params.apiOrigin);
  const deviceName = String(params.deviceName || "InterviewBuddy Browser Extension").trim().slice(0, 120) || "InterviewBuddy Browser Extension";
  const fetcher = params.fetchFn || globalThis.fetch;
  if (typeof fetcher !== "function") {
    throw new Error("fetch is unavailable");
  }
  const res = await fetcher(`${apiOrigin}/api/v1/devices/pair/complete`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      code: cleanCode,
      device_name: deviceName,
      client_type: "extension",
      capabilities: ["browser_extension"],
      repos: []
    })
  });
  if (!res.ok) {
    let message = `\u914D\u5BF9\u5931\u8D25 (HTTP ${res.status})`;
    try {
      const errBody = await res.json();
      const nestedErr = errBody?.error && typeof errBody.error === "object" ? errBody.error : null;
      const nestedDetail = errBody?.detail && typeof errBody.detail === "object" ? errBody.detail : null;
      message = String(
        nestedErr?.message || nestedDetail?.message || (typeof errBody?.detail === "string" ? errBody.detail : "") || (typeof errBody?.message === "string" ? errBody.message : "") || message
      );
    } catch {
    }
    throw new Error(String(message));
  }
  const data = await res.json();
  const token = typeof data?.device_token === "string" ? data.device_token.trim() : "";
  const scopes = Array.isArray(data?.scopes) ? data.scopes.map((s) => String(s)) : [];
  if (!token.startsWith("ib_dev_") || !scopes.includes("capture:write")) {
    throw new Error("\u670D\u52A1\u7AEF\u672A\u8FD4\u56DE\u6709\u6548\u7684 capture:write \u6269\u5C55\u4EE4\u724C");
  }
  const state = {
    paired: true,
    captureToken: token,
    apiOrigin,
    deviceId: typeof data?.device_id === "number" ? data.device_id : null,
    workspaceId: typeof data?.workspace_id === "number" ? data.workspace_id : null,
    deviceName: typeof data?.name === "string" ? data.name : deviceName,
    scopes,
    pairedAt: (/* @__PURE__ */ new Date()).toISOString()
  };
  const area = resolveStorage(params.storage);
  await area.set({
    [STORAGE_KEYS.captureToken]: state.captureToken,
    [STORAGE_KEYS.apiOrigin]: state.apiOrigin,
    [STORAGE_KEYS.deviceId]: state.deviceId,
    [STORAGE_KEYS.workspaceId]: state.workspaceId,
    [STORAGE_KEYS.deviceName]: state.deviceName,
    [STORAGE_KEYS.scopes]: state.scopes,
    [STORAGE_KEYS.pairedAt]: state.pairedAt
  });
  return state;
}

// src/capture.ts
function getChromeApi(explicit) {
  if (explicit) return explicit;
  const g = globalThis;
  if (!g.chrome) {
    throw new Error("chrome extension APIs are unavailable");
  }
  return g.chrome;
}
function validateTargetCaptureUrl(rawUrl) {
  if (typeof rawUrl !== "string") {
    throw new Error("URL must be a string");
  }
  const trimmed = rawUrl.trim();
  if (!trimmed || trimmed.length > 2048 || /[\x00-\x1f\x7f]/.test(trimmed)) {
    throw new Error("Invalid URL");
  }
  const parsed = new URL(trimmed);
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    throw new Error(`Unsupported URL scheme: ${parsed.protocol}`);
  }
  if (parsed.username || parsed.password) {
    throw new Error("Embedded URL credentials are not allowed");
  }
  return parsed;
}
async function extractTabPayload(chromeApi, tabId, targetUrl) {
  if (!chromeApi.scripting?.executeScript) {
    throw new Error("chrome.scripting.executeScript is unavailable");
  }
  const injected = await chromeApi.scripting.executeScript({
    target: { tabId },
    func: extractPageInPageContext,
    args: [targetUrl, ADAPTER_SELECTORS]
  });
  const payload = injected?.[0]?.result;
  if (!payload || typeof payload.text !== "string") {
    throw new Error("\u672A\u80FD\u4ECE\u76EE\u6807\u9875\u9762\u8BFB\u53D6\u6B63\u6587\u5185\u5BB9");
  }
  return {
    url: payload.url || targetUrl,
    title: String(payload.title || ""),
    text: payload.text,
    sections: Array.isArray(payload.sections) ? payload.sections : [],
    provider_hint: payload.provider_hint || detectProviderHint(targetUrl)
  };
}
async function uploadCapturedPayload(params) {
  const fetcher = params.fetchFn || globalThis.fetch;
  if (typeof fetcher !== "function") {
    return { ok: false, error_code: "FETCH_UNAVAILABLE", error: "fetch is unavailable" };
  }
  const res = await fetcher(`${params.apiOrigin}/api/v1/captures`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${params.captureToken}`
    },
    body: JSON.stringify({
      capture_id: params.captureId,
      url: params.payload.url,
      title: params.payload.title,
      text: params.payload.text,
      sections: params.payload.sections,
      provider_hint: params.payload.provider_hint,
      ...params.targetKind && params.targetKind !== "auto" ? { target_kind: params.targetKind } : {}
    })
  });
  let body = {};
  try {
    body = await res.json();
  } catch {
    body = {};
  }
  if (!res.ok) {
    const errMsg = typeof body?.error?.message === "string" && String(body.error.message) || typeof body?.detail === "string" && body.detail || `\u4E0A\u4F20\u6293\u53D6\u5185\u5BB9\u5931\u8D25 (HTTP ${res.status})`;
    return {
      ok: false,
      capture_id: params.captureId,
      error_code: res.status === 401 || res.status === 403 ? "AUTH_REJECTED" : "UPLOAD_FAILED",
      error: errMsg
    };
  }
  return {
    ok: true,
    capture_id: String(body.capture_id || params.captureId),
    preview: body.preview,
    result: body
  };
}
async function captureActiveTab(deps = {}) {
  const chromeApi = getChromeApi(deps.chromeApi);
  const pairing = await loadPairingState(chromeApi.storage?.local);
  if (!pairing.paired) {
    return { ok: false, error_code: "NOT_PAIRED", error: "\u8BF7\u5148\u914D\u5BF9\u6269\u5C55\u540E\u518D\u6293\u53D6\u3002" };
  }
  const activeTabs = await chromeApi.tabs?.query({ active: true, currentWindow: true }) || [];
  const activeTab = activeTabs[0];
  if (!activeTab || typeof activeTab.id !== "number") {
    return { ok: false, error_code: "NO_ACTIVE_TAB", error: "\u672A\u627E\u5230\u5F53\u524D\u6D3B\u52A8\u6807\u7B7E\u9875\u3002" };
  }
  let parsedUrl;
  try {
    parsedUrl = validateTargetCaptureUrl(activeTab.url);
  } catch (err) {
    return {
      ok: false,
      error_code: "UNSAFE_URL",
      error: err instanceof Error ? err.message : "\u5F53\u524D\u9875\u9762\u4E0D\u652F\u6301\u6293\u53D6"
    };
  }
  if (chromeApi.permissions?.request) {
    const granted = await chromeApi.permissions.request({ origins: [`${parsedUrl.origin}/*`] });
    if (!granted) {
      return { ok: false, error_code: "HOST_PERMISSION_DENIED", error: "\u672A\u6388\u4E88\u5F53\u524D\u7AD9\u70B9\u6293\u53D6\u6743\u9650\u3002" };
    }
  }
  const captureId = (deps.captureId || "").trim() || `popup_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  try {
    const extracted = await extractTabPayload(chromeApi, activeTab.id, parsedUrl.toString());
    return await uploadCapturedPayload({
      apiOrigin: pairing.apiOrigin,
      captureToken: pairing.captureToken,
      captureId,
      payload: extracted,
      fetchFn: deps.fetchFn
    });
  } catch (err) {
    return {
      ok: false,
      capture_id: captureId,
      error_code: "CAPTURE_FAILED",
      error: err instanceof Error ? err.message : "\u9875\u9762\u6293\u53D6\u5931\u8D25"
    };
  }
}

// src/popup.ts
function byId(id) {
  if (typeof document === "undefined") return null;
  return document.getElementById(id);
}
function showMessage(statusText, errorText) {
  const statusEl = byId("msg-status");
  const errorEl = byId("msg-error");
  if (statusEl) {
    statusEl.textContent = statusText || "";
    statusEl.hidden = !statusText;
  }
  if (errorEl) {
    errorEl.textContent = errorText || "";
    errorEl.hidden = !errorText;
  }
}
async function refreshPopupUi() {
  const badge = byId("status-badge");
  const pairSec = byId("pair-section");
  const capSec = byId("capture-section");
  const originInput = byId("api-origin");
  try {
    const state = await loadPairingState();
    if (originInput && state.apiOrigin) {
      originInput.value = state.apiOrigin;
    }
    if (badge) {
      badge.textContent = state.paired ? `\u5DF2\u914D\u5BF9\uFF08${state.apiOrigin} \xB7 capture:write\uFF09` : "\u672A\u914D\u5BF9\uFF1A\u4EC5\u6388\u6743\u540E\u6293\u53D6\u5F53\u524D\u9875\uFF0C\u7EDD\u4E0D\u540E\u53F0\u9759\u9ED8\u91C7\u96C6";
    }
    if (pairSec) pairSec.hidden = state.paired;
    if (capSec) capSec.hidden = !state.paired;
  } catch (err) {
    showMessage(null, err instanceof Error ? err.message : "\u65E0\u6CD5\u8BFB\u53D6\u63D2\u4EF6\u5B58\u50A8\u72B6\u6001");
  }
}
function initPopupDom() {
  if (typeof document === "undefined") return;
  const pairBtn = byId("pair-btn");
  const captureBtn = byId("capture-btn");
  const unpairBtn = byId("unpair-btn");
  const originInput = byId("api-origin");
  const codeInput = byId("pair-code");
  pairBtn?.addEventListener("click", async () => {
    showMessage("\u6B63\u5728\u914D\u5BF9\u2026", null);
    try {
      await completeExtensionPairing({
        code: codeInput?.value || "",
        apiOrigin: originInput?.value || "http://localhost:8000"
      });
      if (codeInput) codeInput.value = "";
      showMessage("\u914D\u5BF9\u6210\u529F\uFF0C\u5DF2\u83B7\u5F97\u53D7\u9650 capture:write \u6743\u9650\u3002", null);
      await refreshPopupUi();
    } catch (err) {
      showMessage(null, err instanceof Error ? err.message : "\u914D\u5BF9\u5931\u8D25");
    }
  });
  captureBtn?.addEventListener("click", async () => {
    showMessage("\u6B63\u5728\u6293\u53D6\u5F53\u524D\u9875\u9762\u2026", null);
    const res = await captureActiveTab();
    if (res.ok) {
      showMessage(`\u6293\u53D6\u6210\u529F\uFF08${res.capture_id}\uFF09\uFF0C\u8BF7\u56DE\u5230 InterviewBuddy \u67E5\u770B\u53EF\u7F16\u8F91\u9884\u89C8\u3002`, null);
    } else {
      showMessage(null, res.error || "\u6293\u53D6\u5931\u8D25");
    }
  });
  unpairBtn?.addEventListener("click", async () => {
    await clearPairingState();
    showMessage("\u5DF2\u6E05\u9664\u672C\u5730\u914D\u5BF9\u4EE4\u724C\u3002", null);
    await refreshPopupUi();
  });
  void refreshPopupUi();
}
if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", initPopupDom);
}
export {
  initPopupDom,
  refreshPopupUi
};
