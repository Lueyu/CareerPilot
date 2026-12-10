export interface StorageAreaLike {
  get: (keys?: string | string[] | null) => Promise<Record<string, unknown>>;
  set: (items: Record<string, unknown>) => Promise<void>;
  remove: (keys: string | string[]) => Promise<void>;
}

export interface PairingState {
  paired: boolean;
  captureToken: string;
  apiOrigin: string;
  deviceId: number | null;
  workspaceId: number | null;
  deviceName: string;
  scopes: string[];
  pairedAt: string;
}

export interface CompletePairingParams {
  code: string;
  apiOrigin: string;
  deviceName?: string;
  storage?: StorageAreaLike;
  fetchFn?: typeof fetch;
}

export const STORAGE_KEYS = {
  captureToken: "ib_capture_token",
  apiOrigin: "ib_api_origin",
  deviceId: "ib_device_id",
  workspaceId: "ib_workspace_id",
  deviceName: "ib_device_name",
  scopes: "ib_scopes",
  pairedAt: "ib_paired_at",
} as const;

function resolveStorage(storage?: StorageAreaLike): StorageAreaLike {
  if (storage) return storage;
  const g = globalThis as { chrome?: { storage?: { local?: StorageAreaLike } } };
  if (g.chrome?.storage?.local) return g.chrome.storage.local;
  throw new Error("chrome.storage.local is unavailable");
}

export function normalizeApiOrigin(raw: string): string {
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

export async function loadPairingState(storage?: StorageAreaLike): Promise<PairingState> {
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
    pairedAt: typeof rawPairedAt === "string" ? rawPairedAt : "",
  };
}

export async function clearPairingState(storage?: StorageAreaLike): Promise<void> {
  const area = resolveStorage(storage);
  await area.remove(Object.values(STORAGE_KEYS));
}

export async function completeExtensionPairing(params: CompletePairingParams): Promise<PairingState> {
  const cleanCode = String(params.code || "").replace(/\D/g, "");
  if (cleanCode.length !== 6) {
    throw new Error("请输入完整的 6 位设备配对码");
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
      repos: [],
    }),
  });

  if (!res.ok) {
    let message = `配对失败 (HTTP ${res.status})`;
    try {
      const errBody = (await res.json()) as Record<string, unknown>;
      const nestedErr =
        errBody?.error && typeof errBody.error === "object" ? (errBody.error as Record<string, unknown>) : null;
      const nestedDetail =
        errBody?.detail && typeof errBody.detail === "object" ? (errBody.detail as Record<string, unknown>) : null;
      message = String(
        nestedErr?.message ||
          nestedDetail?.message ||
          (typeof errBody?.detail === "string" ? errBody.detail : "") ||
          (typeof errBody?.message === "string" ? errBody.message : "") ||
          message,
      );
    } catch {
      /* keep HTTP message */
    }
    throw new Error(String(message));
  }

  const data = (await res.json()) as Record<string, unknown>;
  const token = typeof data?.device_token === "string" ? data.device_token.trim() : "";
  const scopes = Array.isArray(data?.scopes) ? data.scopes.map((s: unknown) => String(s)) : [];
  if (!token.startsWith("ib_dev_") || !scopes.includes("capture:write")) {
    throw new Error("服务端未返回有效的 capture:write 扩展令牌");
  }

  const state: PairingState = {
    paired: true,
    captureToken: token,
    apiOrigin,
    deviceId: typeof data?.device_id === "number" ? data.device_id : null,
    workspaceId: typeof data?.workspace_id === "number" ? data.workspace_id : null,
    deviceName: typeof data?.name === "string" ? data.name : deviceName,
    scopes,
    pairedAt: new Date().toISOString(),
  };

  const area = resolveStorage(params.storage);
  await area.set({
    [STORAGE_KEYS.captureToken]: state.captureToken,
    [STORAGE_KEYS.apiOrigin]: state.apiOrigin,
    [STORAGE_KEYS.deviceId]: state.deviceId,
    [STORAGE_KEYS.workspaceId]: state.workspaceId,
    [STORAGE_KEYS.deviceName]: state.deviceName,
    [STORAGE_KEYS.scopes]: state.scopes,
    [STORAGE_KEYS.pairedAt]: state.pairedAt,
  });
  return state;
}
