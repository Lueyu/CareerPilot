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
function isAllowedExternalOrigin(senderOrigin, extraAllowedOrigins = []) {
  if (typeof senderOrigin !== "string" || !senderOrigin.trim()) return false;
  let parsed;
  try {
    parsed = new URL(senderOrigin.trim());
  } catch {
    return false;
  }
  const host = parsed.hostname.toLowerCase();
  if (parsed.protocol === "http:" && (host === "localhost" || host === "127.0.0.1")) {
    return true;
  }
  if (parsed.protocol === "https:" && (host === "interview-buddy.com" || host.endsWith(".interview-buddy.com") || host === "careerpilot.icu" || host.endsWith(".careerpilot.icu"))) {
    return true;
  }
  for (const extra of extraAllowedOrigins) {
    try {
      const extraUrl = new URL(extra);
      if (extraUrl.origin === parsed.origin && (extraUrl.protocol === "https:" || host === "localhost" || host === "127.0.0.1")) {
        return true;
      }
    } catch {
    }
  }
  return false;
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
async function waitForTabComplete(chromeApi, tabId, initialStatus) {
  if (initialStatus === "complete" || !chromeApi.tabs?.get) return;
  const deadline = Date.now() + 2e4;
  while (Date.now() < deadline) {
    const info = await chromeApi.tabs.get(tabId);
    if (info?.status === "complete") return;
    await new Promise((r) => setTimeout(r, 150));
  }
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
async function handleExternalMessage(rawMessage, sender, deps = {}) {
  const chromeApi = getChromeApi(deps.chromeApi);
  const pairing = await loadPairingState(chromeApi.storage?.local);
  const senderOrigin = sender?.origin || (sender?.url ? new URL(sender.url).origin : "");
  const extraOrigins = pairing.apiOrigin ? [pairing.apiOrigin] : [];
  if (!isAllowedExternalOrigin(senderOrigin, extraOrigins)) {
    return { ok: false, error_code: "ORIGIN_NOT_ALLOWED", error: "Untrusted caller origin rejected" };
  }
  const msg = rawMessage && typeof rawMessage === "object" ? rawMessage : {};
  if (msg.type !== "IB_CAPTURE_URL") {
    return { ok: false, error_code: "UNKNOWN_MESSAGE_TYPE", error: "Unsupported message type" };
  }
  const captureId = typeof msg.capture_id === "string" ? msg.capture_id.trim() : "";
  if (!captureId || captureId.length > 128) {
    return { ok: false, error_code: "MISSING_CAPTURE_ID", error: "capture_id is required for extension capture" };
  }
  let parsedUrl;
  try {
    parsedUrl = validateTargetCaptureUrl(msg.url);
  } catch (err) {
    return {
      ok: false,
      capture_id: captureId,
      error_code: "UNSAFE_URL",
      error: err instanceof Error ? err.message : "Invalid target URL"
    };
  }
  if (!pairing.paired) {
    return {
      ok: false,
      capture_id: captureId,
      error_code: "NOT_PAIRED",
      error: "\u8BF7\u5148\u5728\u6D4F\u89C8\u5668\u63D2\u4EF6\u5F39\u7A97\u4E2D\u8F93\u5165 6 \u4F4D\u914D\u5BF9\u7801\u5B8C\u6210\u7ED1\u5B9A\u3002"
    };
  }
  if (chromeApi.permissions?.request) {
    const granted = await chromeApi.permissions.request({ origins: [`${parsedUrl.origin}/*`] });
    if (!granted) {
      return {
        ok: false,
        capture_id: captureId,
        error_code: "HOST_PERMISSION_DENIED",
        error: "\u672A\u6388\u4E88\u8BE5\u7AD9\u70B9\u4E00\u6B21\u6027\u8BFB\u53D6\u6743\u9650\u3002"
      };
    }
  }
  if (!chromeApi.tabs?.create) {
    return { ok: false, capture_id: captureId, error_code: "TABS_UNAVAILABLE", error: "tabs API unavailable" };
  }
  let tempTabId;
  try {
    const tab = await chromeApi.tabs.create({ url: parsedUrl.toString(), active: false });
    tempTabId = tab.id;
    if (typeof tempTabId !== "number") {
      throw new Error("Failed to open temporary capture tab");
    }
    await waitForTabComplete(chromeApi, tempTabId, tab.status);
    const extracted = await extractTabPayload(chromeApi, tempTabId, parsedUrl.toString());
    return await uploadCapturedPayload({
      apiOrigin: pairing.apiOrigin,
      captureToken: pairing.captureToken,
      captureId,
      targetKind: msg.target_kind,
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
  } finally {
    if (typeof tempTabId === "number" && chromeApi.tabs?.remove) {
      try {
        await chromeApi.tabs.remove(tempTabId);
      } catch {
      }
    }
  }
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

// src/background.ts
function registerExtensionListeners(explicitChrome, fetchFn) {
  const chromeApi = explicitChrome || globalThis.chrome;
  if (!chromeApi?.runtime) {
    throw new Error("chrome.runtime is unavailable");
  }
  const onExternal = (message, sender, sendResponse) => {
    void handleExternalMessage(message, sender, { chromeApi, fetchFn }).then((res) => sendResponse(res)).catch(
      (err) => sendResponse({
        ok: false,
        error_code: "UNEXPECTED_ERROR",
        error: err instanceof Error ? err.message : "Extension error"
      })
    );
    return true;
  };
  const onInternal = (rawMessage, sender, sendResponse) => {
    if (chromeApi.runtime?.id && sender?.id && sender.id !== chromeApi.runtime.id) {
      sendResponse({ ok: false, error_code: "ORIGIN_NOT_ALLOWED", error: "Invalid internal sender" });
      return false;
    }
    const msg = rawMessage && typeof rawMessage === "object" ? rawMessage : {};
    const run = async () => {
      if (msg.type === "IB_POPUP_STATUS") {
        const state = await loadPairingState(chromeApi.storage?.local);
        return {
          ok: true,
          paired: state.paired,
          apiOrigin: state.apiOrigin,
          deviceName: state.deviceName,
          scopes: state.scopes,
          pairedAt: state.pairedAt
        };
      }
      if (msg.type === "IB_POPUP_PAIR") {
        const state = await completeExtensionPairing({
          code: msg.code || "",
          apiOrigin: msg.apiOrigin || "",
          deviceName: msg.deviceName,
          storage: chromeApi.storage?.local,
          fetchFn
        });
        return {
          ok: true,
          paired: state.paired,
          apiOrigin: state.apiOrigin,
          deviceName: state.deviceName,
          scopes: state.scopes
        };
      }
      if (msg.type === "IB_POPUP_UNPAIR") {
        await clearPairingState(chromeApi.storage?.local);
        return { ok: true, paired: false };
      }
      if (msg.type === "IB_POPUP_CAPTURE_ACTIVE") {
        return await captureActiveTab({ chromeApi, fetchFn });
      }
      return { ok: false, error_code: "UNKNOWN_MESSAGE_TYPE", error: "Unsupported popup action" };
    };
    void run().then((res) => sendResponse(res)).catch(
      (err) => sendResponse({
        ok: false,
        error_code: "POPUP_ACTION_FAILED",
        error: err instanceof Error ? err.message : "\u64CD\u4F5C\u5931\u8D25"
      })
    );
    return true;
  };
  chromeApi.runtime.onMessageExternal?.addListener(onExternal);
  chromeApi.runtime.onMessage?.addListener(onInternal);
  return { onExternal, onInternal };
}
if (typeof globalThis.chrome?.runtime?.onMessageExternal?.addListener === "function") {
  registerExtensionListeners();
}
export {
  registerExtensionListeners
};
