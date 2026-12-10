import {
  ADAPTER_SELECTORS,
  detectProviderHint,
  extractPageInPageContext,
  type PageExtractionPayload,
} from "./adapters/index";
import { loadPairingState, type StorageAreaLike } from "./pairing";

export interface ChromeTabLike {
  id?: number;
  url?: string;
  title?: string;
  active?: boolean;
  status?: string;
}

export interface ChromeMessageSenderLike {
  id?: string;
  origin?: string;
  url?: string;
}

export interface ChromeApiLike {
  runtime?: {
    id?: string;
    lastError?: { message?: string } | null;
    onMessageExternal?: {
      addListener: (
        fn: (
          message: unknown,
          sender: ChromeMessageSenderLike,
          sendResponse: (response: unknown) => void,
        ) => boolean | void,
      ) => void;
    };
    onMessage?: {
      addListener: (
        fn: (
          message: unknown,
          sender: ChromeMessageSenderLike,
          sendResponse: (response: unknown) => void,
        ) => boolean | void,
      ) => void;
    };
  };
  storage?: { local: StorageAreaLike };
  permissions?: {
    request: (permissions: { origins: string[] }) => Promise<boolean>;
  };
  tabs?: {
    create: (createProperties: { url: string; active: boolean }) => Promise<ChromeTabLike>;
    get: (tabId: number) => Promise<ChromeTabLike>;
    remove: (tabId: number) => Promise<void>;
    query: (queryInfo: { active: boolean; currentWindow?: boolean }) => Promise<ChromeTabLike[]>;
  };
  scripting?: {
    executeScript: (injection: {
      target: { tabId: number };
      func: (...args: any[]) => PageExtractionPayload;
      args?: unknown[];
    }) => Promise<Array<{ result?: PageExtractionPayload }>>;
  };
}

export interface CaptureResult {
  ok: boolean;
  capture_id?: string;
  preview?: unknown;
  result?: unknown;
  error_code?: string;
  error?: string;
}

export interface ExternalCaptureMessage {
  type?: string;
  url?: string;
  capture_id?: string;
  target_kind?: "auto" | "profile_experience" | "jd";
}

function getChromeApi(explicit?: ChromeApiLike): ChromeApiLike {
  if (explicit) return explicit;
  const g = globalThis as { chrome?: ChromeApiLike };
  if (!g.chrome) {
    throw new Error("chrome extension APIs are unavailable");
  }
  return g.chrome;
}

export function isAllowedExternalOrigin(
  senderOrigin: string | undefined,
  extraAllowedOrigins: string[] = [],
): boolean {
  if (typeof senderOrigin !== "string" || !senderOrigin.trim()) return false;
  let parsed: URL;
  try {
    parsed = new URL(senderOrigin.trim());
  } catch {
    return false;
  }
  const host = parsed.hostname.toLowerCase();
  if (parsed.protocol === "http:" && (host === "localhost" || host === "127.0.0.1")) {
    return true;
  }
  if (
    parsed.protocol === "https:" &&
    (host === "interview-buddy.com" ||
      host.endsWith(".interview-buddy.com") ||
      host === "careerpilot.icu" ||
      host.endsWith(".careerpilot.icu"))
  ) {
    return true;
  }
  for (const extra of extraAllowedOrigins) {
    try {
      const extraUrl = new URL(extra);
      if (extraUrl.origin === parsed.origin && (extraUrl.protocol === "https:" || host === "localhost" || host === "127.0.0.1")) {
        return true;
      }
    } catch {
      /* ignore invalid extra origin */
    }
  }
  return false;
}

export function validateTargetCaptureUrl(rawUrl: unknown): URL {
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

async function waitForTabComplete(chromeApi: ChromeApiLike, tabId: number, initialStatus?: string): Promise<void> {
  if (initialStatus === "complete" || !chromeApi.tabs?.get) return;
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline) {
    const info = await chromeApi.tabs.get(tabId);
    if (info?.status === "complete") return;
    await new Promise((r) => setTimeout(r, 150));
  }
}

async function extractTabPayload(
  chromeApi: ChromeApiLike,
  tabId: number,
  targetUrl: string,
): Promise<PageExtractionPayload> {
  if (!chromeApi.scripting?.executeScript) {
    throw new Error("chrome.scripting.executeScript is unavailable");
  }
  const injected = await chromeApi.scripting.executeScript({
    target: { tabId },
    func: extractPageInPageContext,
    args: [targetUrl, ADAPTER_SELECTORS],
  });
  const payload = injected?.[0]?.result;
  if (!payload || typeof payload.text !== "string") {
    throw new Error("未能从目标页面读取正文内容");
  }
  return {
    url: payload.url || targetUrl,
    title: String(payload.title || ""),
    text: payload.text,
    sections: Array.isArray(payload.sections) ? payload.sections : [],
    provider_hint: payload.provider_hint || detectProviderHint(targetUrl),
  };
}

async function uploadCapturedPayload(params: {
  apiOrigin: string;
  captureToken: string;
  captureId: string;
  targetKind?: string;
  payload: PageExtractionPayload;
  fetchFn?: typeof fetch;
}): Promise<CaptureResult> {
  const fetcher = params.fetchFn || globalThis.fetch;
  if (typeof fetcher !== "function") {
    return { ok: false, error_code: "FETCH_UNAVAILABLE", error: "fetch is unavailable" };
  }
  const res = await fetcher(`${params.apiOrigin}/api/v1/captures`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${params.captureToken}`,
    },
    body: JSON.stringify({
      capture_id: params.captureId,
      url: params.payload.url,
      title: params.payload.title,
      text: params.payload.text,
      sections: params.payload.sections,
      provider_hint: params.payload.provider_hint,
      ...(params.targetKind && params.targetKind !== "auto" ? { target_kind: params.targetKind } : {}),
    }),
  });
  let body: Record<string, unknown> = {};
  try {
    body = (await res.json()) as Record<string, unknown>;
  } catch {
    body = {};
  }
  if (!res.ok) {
    const errMsg =
      (typeof (body?.error as Record<string, unknown> | undefined)?.message === "string" &&
        String((body.error as Record<string, unknown>).message)) ||
      (typeof body?.detail === "string" && body.detail) ||
      `上传抓取内容失败 (HTTP ${res.status})`;
    return {
      ok: false,
      capture_id: params.captureId,
      error_code: res.status === 401 || res.status === 403 ? "AUTH_REJECTED" : "UPLOAD_FAILED",
      error: errMsg,
    };
  }
  return {
    ok: true,
    capture_id: String(body.capture_id || params.captureId),
    preview: body.preview,
    result: body,
  };
}

export async function handleExternalMessage(
  rawMessage: unknown,
  sender: ChromeMessageSenderLike,
  deps: { chromeApi?: ChromeApiLike; fetchFn?: typeof fetch } = {},
): Promise<CaptureResult> {
  const chromeApi = getChromeApi(deps.chromeApi);
  const pairing = await loadPairingState(chromeApi.storage?.local);
  const senderOrigin = sender?.origin || (sender?.url ? new URL(sender.url).origin : "");
  const extraOrigins = pairing.apiOrigin ? [pairing.apiOrigin] : [];

  if (!isAllowedExternalOrigin(senderOrigin, extraOrigins)) {
    return { ok: false, error_code: "ORIGIN_NOT_ALLOWED", error: "Untrusted caller origin rejected" };
  }

  const msg = (rawMessage && typeof rawMessage === "object" ? rawMessage : {}) as ExternalCaptureMessage;
  if (msg.type !== "IB_CAPTURE_URL") {
    return { ok: false, error_code: "UNKNOWN_MESSAGE_TYPE", error: "Unsupported message type" };
  }

  const captureId = typeof msg.capture_id === "string" ? msg.capture_id.trim() : "";
  if (!captureId || captureId.length > 128) {
    return { ok: false, error_code: "MISSING_CAPTURE_ID", error: "capture_id is required for extension capture" };
  }

  let parsedUrl: URL;
  try {
    parsedUrl = validateTargetCaptureUrl(msg.url);
  } catch (err) {
    return {
      ok: false,
      capture_id: captureId,
      error_code: "UNSAFE_URL",
      error: err instanceof Error ? err.message : "Invalid target URL",
    };
  }

  if (!pairing.paired) {
    return {
      ok: false,
      capture_id: captureId,
      error_code: "NOT_PAIRED",
      error: "请先在浏览器插件弹窗中输入 6 位配对码完成绑定。",
    };
  }

  if (chromeApi.permissions?.request) {
    const granted = await chromeApi.permissions.request({ origins: [`${parsedUrl.origin}/*`] });
    if (!granted) {
      return {
        ok: false,
        capture_id: captureId,
        error_code: "HOST_PERMISSION_DENIED",
        error: "未授予该站点一次性读取权限。",
      };
    }
  }

  if (!chromeApi.tabs?.create) {
    return { ok: false, capture_id: captureId, error_code: "TABS_UNAVAILABLE", error: "tabs API unavailable" };
  }

  let tempTabId: number | undefined;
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
      fetchFn: deps.fetchFn,
    });
  } catch (err) {
    return {
      ok: false,
      capture_id: captureId,
      error_code: "CAPTURE_FAILED",
      error: err instanceof Error ? err.message : "页面抓取失败",
    };
  } finally {
    if (typeof tempTabId === "number" && chromeApi.tabs?.remove) {
      try {
        await chromeApi.tabs.remove(tempTabId);
      } catch {
        /* ignore close failure if user closed manually */
      }
    }
  }
}

export async function captureActiveTab(
  deps: { chromeApi?: ChromeApiLike; fetchFn?: typeof fetch; captureId?: string } = {},
): Promise<CaptureResult> {
  const chromeApi = getChromeApi(deps.chromeApi);
  const pairing = await loadPairingState(chromeApi.storage?.local);
  if (!pairing.paired) {
    return { ok: false, error_code: "NOT_PAIRED", error: "请先配对扩展后再抓取。" };
  }
  const activeTabs = (await chromeApi.tabs?.query({ active: true, currentWindow: true })) || [];
  const activeTab = activeTabs[0];
  if (!activeTab || typeof activeTab.id !== "number") {
    return { ok: false, error_code: "NO_ACTIVE_TAB", error: "未找到当前活动标签页。" };
  }

  let parsedUrl: URL;
  try {
    parsedUrl = validateTargetCaptureUrl(activeTab.url);
  } catch (err) {
    return {
      ok: false,
      error_code: "UNSAFE_URL",
      error: err instanceof Error ? err.message : "当前页面不支持抓取",
    };
  }

  if (chromeApi.permissions?.request) {
    const granted = await chromeApi.permissions.request({ origins: [`${parsedUrl.origin}/*`] });
    if (!granted) {
      return { ok: false, error_code: "HOST_PERMISSION_DENIED", error: "未授予当前站点抓取权限。" };
    }
  }

  const captureId =
    (deps.captureId || "").trim() || `popup_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  try {
    const extracted = await extractTabPayload(chromeApi, activeTab.id, parsedUrl.toString());
    return await uploadCapturedPayload({
      apiOrigin: pairing.apiOrigin,
      captureToken: pairing.captureToken,
      captureId,
      payload: extracted,
      fetchFn: deps.fetchFn,
    });
  } catch (err) {
    return {
      ok: false,
      capture_id: captureId,
      error_code: "CAPTURE_FAILED",
      error: err instanceof Error ? err.message : "页面抓取失败",
    };
  }
}
