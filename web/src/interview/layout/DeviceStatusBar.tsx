import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  DEVICES_CHANGED_EVENT,
  devicesApi,
  type DevicesListResponse,
} from "../../api/devices";
import { useLocale } from "../../i18n";
import { Icon } from "../kit/Icon";

function formatOfflineTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

export function DeviceStatusBar() {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);
  const [state, setState] = useState<DevicesListResponse | null>(null);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await devicesApi.list(signal);
      if (signal?.aborted) return;
      if (data && typeof data.total_count === "number") {
        setState(data);
      } else {
        setState(null);
      }
    } catch {
      if (!signal?.aborted) {
        setState(null);
      }
    }
  }, []);

  useEffect(() => {
    const ac = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    void refresh(ac?.signal);

    const onChanged = () => {
      void refresh();
    };
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener(DEVICES_CHANGED_EVENT, onChanged);
    }
    return () => {
      ac?.abort();
      if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
        window.removeEventListener(DEVICES_CHANGED_EVENT, onChanged);
      }
    };
  }, [refresh]);

  if (!state || state.total_count <= 0) {
    return null;
  }

  const activeDevices = (state.items ?? []).filter((d) => !d.revoked_at);
  if (activeDevices.length === 0) {
    return null;
  }

  const onlineDevices = activeDevices.filter((d) => d.online);
  const isOnline = onlineDevices.length > 0;
  const primaryDevice = onlineDevices[0] ?? activeDevices[0];
  const queued = Math.max(0, Number(state.queued_tasks_count) || 0);
  const offlineSince = formatOfflineTime(primaryDevice?.last_seen_at);

  const summaryText = isOnline
    ? label(
        `${onlineDevices.length} 台设备在线（${onlineDevices.map((d) => d.name).join("、")}）${queued > 0 ? ` · ${queued} 个任务处理中` : ""}`,
        `${onlineDevices.length} device online (${onlineDevices.map((d) => d.name).join(", ")})${queued > 0 ? ` · ${queued} task(s) queued` : ""}`,
      )
    : label(
        `${primaryDevice?.name || "本地设备"} 离线${offlineSince ? `（${offlineSince} 起）` : ""} · 本地功能受限${queued > 0 ? ` · ${queued} 个任务排队中` : ""}`,
        `${primaryDevice?.name || "Device"} offline${offlineSince ? ` (since ${offlineSince})` : ""} · Local features limited${queued > 0 ? ` · ${queued} task(s) queued` : ""}`,
      );

  return (
    <aside
      className={`cp-device-bar ${isOnline ? "is-online" : "is-offline"}`}
      data-testid="device-status-bar"
      data-status={isOnline ? "online" : "offline"}
      role="status"
      aria-live="polite"
    >
      <div className="cp-device-bar-copy">
        <span className="cp-device-bar-dot" aria-hidden="true" />
        <Icon name="terminal" size={14} className="cp-device-bar-icon" />
        <span className="cp-device-bar-text">{summaryText}</span>
      </div>
      <div className="cp-device-bar-actions">
        <Link
          to="/settings?tab=devices"
          className="cp-device-bar-link"
          data-testid="device-status-settings-link"
        >
          {label("设备管理", "Manage devices")}
        </Link>
        <button
          type="button"
          className="cp-device-bar-refresh"
          data-testid="device-status-refresh-btn"
          onClick={() => void refresh()}
          aria-label={label("刷新设备状态", "Refresh device status")}
          title={label("刷新设备状态", "Refresh device status")}
        >
          {label("刷新", "Refresh")}
        </button>
      </div>
    </aside>
  );
}
