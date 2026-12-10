import { api } from "./client";

export interface PairedDeviceRepo {
  alias: string;
  repo_url?: string;
  commit_sha?: string;
}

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
  cli_command: string;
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

export function notifyDevicesChanged(): void {
  if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new Event(DEVICES_CHANGED_EVENT));
  }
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
