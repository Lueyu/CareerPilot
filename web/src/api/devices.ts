import { api } from "./client";

export interface PairedDeviceRepo {
  alias: string;
  repo_url?: string;
  commit_sha?: string;
}

export type EdgePolicyMode = "ask" | "workspace" | "global" | string;
export type EdgeTransportKind = "wss" | "offline" | string;

export interface PairedDeviceItem {
  id: number;
  workspace_id?: number;
  account_id?: number | null;
  name: string;
  token_prefix?: string;
  scopes: string[];
  capabilities: string[];
  repos: PairedDeviceRepo[];
  byok_sync_consented: boolean;
  online: boolean;
  transport?: EdgeTransportKind;
  rtt_ms?: number | null;
  policy_mode?: EdgePolicyMode | null;
  authorized_roots?: string[];
  plugins_count?: number;
  last_seen_at: string | null;
  revoked_at: string | null;
  created_at?: string | null;
  queued_tasks_count: number;
}

export interface DevicesListResponse {
  items: PairedDeviceItem[];
  total_count: number;
  online_count: number;
  queued_tasks_count: number;
}

export interface StartPairingResponse {
  pairing_code: string;
  expires_at?: string;
  expires_in_seconds: number;
  byok_sync_consented: boolean;
  scopes?: string[];
  server_url?: string;
  cli_command: string;
  cli_command_powershell?: string;
  cli_command_posix?: string;
}

export type AskApprovalDecision = "allow_once" | "deny";

export interface PendingAskApprovalItem {
  approval_id: string;
  workspace_id?: number;
  device_id: number;
  device_name: string;
  action_kind: string;
  target_summary: string;
  scope_key?: string;
  request_id?: string;
  status: "pending" | "approved" | "denied" | "expired" | string;
  decision?: AskApprovalDecision | null;
  created_at?: string;
  expires_at?: string;
}

export interface PendingApprovalsListResponse {
  items: PendingAskApprovalItem[];
  total_count: number;
}

export interface DecideApprovalResponse {
  ok: boolean;
  approval_id: string;
  status: "approved" | "denied" | string;
  decision: AskApprovalDecision;
  device_id?: number;
}

export interface TierCLocalPluginToolSchema {
  name: string;
  description?: string;
  input_schema?: Record<string, unknown>;
}

export type PluginApprovalTier = "workspace" | "ask";

export interface TierCLocalPluginItem {
  plugin_id: string;
  name: string;
  version?: string;
  description?: string;
  local_enabled?: boolean;
  cloud_enabled?: boolean;
  enabled: boolean;
  workspace_scope: string;
  approval_tier: PluginApprovalTier;
  tools: TierCLocalPluginToolSchema[];
}

export interface DevicePluginsListResponse {
  device_id: number;
  online: boolean;
  total_count: number;
  items: TierCLocalPluginItem[];
}

export interface UpdatePluginPolicyPatch {
  enabled?: boolean;
  workspace_scope?: string;
  approval_tier?: PluginApprovalTier;
}

export type EdgeRpcMethod =
  | "fast_search"
  | "read_symbol_slice"
  | "git_forensics"
  | "deep_research"
  | "call_local_plugin"
  | string;

export interface EdgeRpcResponse<T = Record<string, unknown>> {
  ok: boolean;
  status: "ok" | "error" | string;
  device_id?: number;
  transport?: string;
  request_id?: string;
  elapsed_ms?: number;
  rtt_ms?: number | null;
  result?: T;
  error_code?: string;
  fallback_mode?: string;
  message?: string;
}

export type DeviceTaskStatus =
  | "queued"
  | "leased"
  | "awaiting_local_approval"
  | "awaiting_user_auth"
  | "done"
  | "failed"
  | "rejected"
  | "expired";

export interface DeviceTaskItem {
  id: string;
  workspace_id?: number;
  device_id?: number | null;
  kind: string;
  params: Record<string, unknown>;
  status: DeviceTaskStatus;
  attempt?: number;
  fencing_token?: number;
  progress?: Record<string, unknown> | null;
  result?: Record<string, unknown> | null;
  error_message?: string | null;
  created_at?: string | null;
  expires_at?: string | null;
}

export interface DeviceTasksListResponse {
  items: DeviceTaskItem[];
}

export const DEVICES_CHANGED_EVENT = "interview-devices-changed";
export const EDGE_PAIRING_DRAWER_OPEN_EVENT = "interview-edge-pairing-open";

export function notifyDevicesChanged(): void {
  if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new Event(DEVICES_CHANGED_EVENT));
  }
}

export function openEdgePairingDrawer(): void {
  if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new Event(EDGE_PAIRING_DRAWER_OPEN_EVENT));
  }
}

export function buildVerifiedPairingCommands(
  pairing: StartPairingResponse,
  fallbackOrigin = "https://interview-buddy.com",
): { powershell: string; posix: string } {
  const origin = (pairing.server_url || fallbackOrigin).replace(/\/+$/, "");
  const code = pairing.pairing_code;
  const ps =
    pairing.cli_command_powershell ||
    `irm ${origin}/install.ps1 | iex; if ($?) { interviewbuddy pair ${code} --server ${origin}; if ($LASTEXITCODE -eq 0) { interviewbuddy daemon start } }`;
  const posix =
    pairing.cli_command_posix ||
    `curl -fsSL ${origin}/install.sh | sh && interviewbuddy pair ${code} --server ${origin} && interviewbuddy daemon start`;
  return { powershell: ps, posix };
}

export const devicesApi = {
  list: (signal?: AbortSignal) => api.get<DevicesListResponse>("/devices", signal),
  startPairing: (byokSyncConsented: boolean) =>
    api.post<StartPairingResponse>("/devices/pair/start", {
      byok_sync_consented: byokSyncConsented,
    }),
  revoke: (deviceId: number) => api.post<PairedDeviceItem>(`/devices/${deviceId}/revoke`),
  setByokConsent: (deviceId: number, consented: boolean) =>
    api.patch<PairedDeviceItem>(`/devices/${deviceId}/byok-consent`, { consented }),
  listPendingApprovals: (signal?: AbortSignal) =>
    api.get<PendingApprovalsListResponse>("/devices/approvals/pending", signal),
  decideApproval: (approvalId: string, decision: AskApprovalDecision) =>
    api.post<DecideApprovalResponse>(
      `/devices/approvals/${encodeURIComponent(approvalId)}/decide`,
      { decision },
    ),
  listPlugins: (deviceId: number, signal?: AbortSignal) =>
    api.get<DevicePluginsListResponse>(`/devices/${deviceId}/plugins`, signal),
  updatePluginPolicy: (
    deviceId: number,
    pluginId: string,
    patch: UpdatePluginPolicyPatch,
  ) =>
    api.patch<TierCLocalPluginItem>(
      `/devices/${deviceId}/plugins/${encodeURIComponent(pluginId)}`,
      patch,
    ),
  callRpc: <T = Record<string, unknown>>(
    method: EdgeRpcMethod,
    params: Record<string, unknown>,
    deviceId?: number | null,
    timeoutMs?: number | null,
  ) =>
    api.post<EdgeRpcResponse<T>>("/devices/rpc", {
      method,
      params,
      device_id: deviceId ?? null,
      timeout_ms: timeoutMs ?? null,
    }),
  listTasks: (signal?: AbortSignal) => api.get<DeviceTasksListResponse>("/devices/tasks", signal),
  createTask: (kind: string, params: Record<string, unknown>, deviceId?: number) =>
    api.post<DeviceTaskItem>("/devices/tasks", {
      kind,
      params,
      ...(deviceId != null ? { device_id: deviceId } : {}),
    }),
  cancelTask: (taskId: string) =>
    api.post<DeviceTaskItem>(`/devices/tasks/${encodeURIComponent(taskId)}/cancel`),
};
