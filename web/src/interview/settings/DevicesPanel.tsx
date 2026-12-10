import { useCallback, useEffect, useState } from "react";
import { normalizeError } from "../../api/client";
import {
  devicesApi,
  notifyDevicesChanged,
  type DeviceTaskItem,
  type PairedDeviceItem,
  type StartPairingResponse,
} from "../../api/devices";
import { useLocale } from "../../i18n";
import { ErrorNotice, type ErrorLike } from "../kit/ErrorNotice";
import { Icon } from "../kit/Icon";
import { HardwareToggle, TactileButton } from "../kit/TactileControls";

export function DevicesPanel() {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);

  const [devices, setDevices] = useState<PairedDeviceItem[]>([]);
  const [tasks, setTasks] = useState<DeviceTaskItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [byokConsent, setByokConsent] = useState(true);
  const [pairing, setPairing] = useState<StartPairingResponse | null>(null);
  const [copied, setCopied] = useState(false);
  const [pendingRevokeId, setPendingRevokeId] = useState<number | null>(null);
  const [error, setError] = useState<ErrorLike>(null);

  const loadAll = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [devRes, taskRes] = await Promise.all([
        devicesApi.list(signal),
        devicesApi.listTasks(signal),
      ]);
      if (signal?.aborted) return;
      setDevices(devRes.items ?? []);
      setTasks(taskRes.items ?? []);
    } catch (err) {
      if (!signal?.aborted) {
        setError(normalizeError(err));
      }
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const ac = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    void loadAll(ac?.signal);
    return () => ac?.abort();
  }, [loadAll]);

  async function handleStartPairing() {
    setBusy(true);
    setError(null);
    setCopied(false);
    try {
      const res = await devicesApi.startPairing(byokConsent);
      setPairing(res);
    } catch (err) {
      setError(normalizeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleCopyCli() {
    if (!pairing) return;
    const cmd = `pip install interviewbuddy-cli && ${pairing.cli_command}`;
    try {
      await navigator.clipboard.writeText(cmd);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  async function handleRevoke(deviceId: number) {
    setBusy(true);
    setError(null);
    try {
      await devicesApi.revoke(deviceId);
      setPendingRevokeId(null);
      await loadAll();
      notifyDevicesChanged();
    } catch (err) {
      setError(normalizeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleByok(device: PairedDeviceItem, nextVal: boolean) {
    setBusy(true);
    setError(null);
    try {
      await devicesApi.setByokConsent(device.id, nextVal);
      await loadAll();
      notifyDevicesChanged();
    } catch (err) {
      setError(normalizeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelTask(taskId: string) {
    setBusy(true);
    setError(null);
    try {
      await devicesApi.cancelTask(taskId);
      await loadAll();
      notifyDevicesChanged();
    } catch (err) {
      setError(normalizeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ia-settings-panel-stack cp-device-panel" data-testid="devices-panel">
      <section className="ia-settings-card" data-section="devices">
        <header className="ia-settings-card-head">
          <span className="ia-settings-icon" aria-hidden="true">
            <Icon name="terminal" size={18} />
          </span>
          <div className="ia-settings-card-title">
            <div className="ia-settings-card-title-row">
              <h2>{label("连接本地 CLI 设备", "Pair Local CLI Device")}</h2>
            </div>
            <p>
              {label(
                "代码只在本机 CLI 与隔离沙箱运行，源码与私钥不离开设备；云端通过 9 类设备任务信箱下发分析与验证。",
                "Code and sandboxes run strictly on your local CLI machine; the cloud dispatches typed DeviceTasks via outbound long-poll.",
              )}
            </p>
          </div>
          <div className="ia-settings-card-actions">
            <TactileButton
              variant="primary"
              data-testid="devices-generate-pair-btn"
              disabled={busy}
              onClick={() => void handleStartPairing()}
            >
              {label("生成 6 位配对码", "Generate 6-digit code")}
            </TactileButton>
          </div>
        </header>

        <ErrorNotice error={error} />

        <div className="cp-tactile-pref-row">
          <div className="cp-tactile-pref-copy">
            <label htmlFor="cp-device-byok-toggle">
              {label("配对时同步我的云端 BYOK 模型密钥（方案 C）", "Sync workspace BYOK keys to device keychain (Plan C)")}
            </label>
            <p>
              {label(
                "开启后设备获得 byok:read 权限并直连模型厂商，分析源码不经云端中转；吊销设备后立即失效。",
                "Grants byok:read scope so your device calls model providers directly without routing code through the cloud; cleared on revoke.",
              )}
            </p>
          </div>
          <HardwareToggle
            id="cp-device-byok-toggle"
            checked={byokConsent}
            onChange={setByokConsent}
            tactile={false}
            label={label("同步云端 BYOK 密钥", "Sync workspace BYOK keys")}
          />
        </div>

        {pairing && (
          <div className="cp-device-code-box" data-testid="devices-pairing-box">
            <div className="cp-device-code-header">
              <span className="cp-device-code-label">
                {label("6 位配对码（10 分钟内有效）", "6-digit pairing code (valid 10m)")}
              </span>
              <strong className="cp-device-code-value cp-tabular" data-testid="devices-pairing-code">
                {pairing.pairing_code}
              </strong>
            </div>
            <pre className="cp-device-cli-cmd">
              <code>{`pip install interviewbuddy-cli && ${pairing.cli_command}`}</code>
            </pre>
            <div className="ia-settings-actions">
              <TactileButton variant="secondary" onClick={() => void handleCopyCli()}>
                {copied ? label("已复制 CLI 命令", "Copied command") : label("复制 CLI 命令", "Copy CLI command")}
              </TactileButton>
            </div>
          </div>
        )}
      </section>

      <section className="ia-settings-card" data-section="paired-devices-list">
        <header className="ia-settings-card-head">
          <span className="ia-settings-icon" aria-hidden="true">
            <Icon name="layers" size={18} />
          </span>
          <div className="ia-settings-card-title">
            <div className="ia-settings-card-title-row">
              <h2>{label("已配对设备", "Paired Devices")}</h2>
            </div>
            <p>
              {label(
                "在线状态以最近 60 秒心跳为准；吊销后设备令牌与 BYOK 同步权限立即失效。",
                "Online status reflects heartbeats within 60s; revoking immediately invalidates tokens and BYOK sync.",
              )}
            </p>
          </div>
          <div className="ia-settings-card-actions">
            <TactileButton variant="secondary" disabled={loading || busy} onClick={() => void loadAll()}>
              {label("刷新列表", "Refresh")}
            </TactileButton>
          </div>
        </header>

        {loading && devices.length === 0 ? (
          <p role="status" className="ia-diag-muted">
            {label("正在加载设备列表…", "Loading devices…")}
          </p>
        ) : devices.length === 0 ? (
          <p className="ia-diag-muted">
            {label("暂未配对本地设备。纯云端练习与手机刷题不受影响。", "No paired devices yet. Cloud practice works without a CLI device.")}
          </p>
        ) : (
          <ul className="cp-device-list">
            {devices.map((dev) => {
              const revoked = Boolean(dev.revoked_at);
              return (
                <li
                  key={dev.id}
                  className={`cp-device-item${revoked ? " is-revoked" : ""}`}
                  data-testid={`device-item-${dev.id}`}
                >
                  <div className="cp-device-item-main">
                    <div className="cp-device-item-title">
                      <strong>{dev.name}</strong>
                      <span
                        className={`cp-device-badge ${revoked ? "is-revoked" : dev.online ? "is-online" : "is-offline"}`}
                      >
                        {revoked
                          ? label("已吊销", "Revoked")
                          : dev.online
                            ? label("在线", "Online")
                            : label("离线", "Offline")}
                      </span>
                      {dev.queued_tasks_count > 0 && !revoked && (
                        <span className="cp-device-queued cp-tabular">
                          {label(`${dev.queued_tasks_count} 个排队任务`, `${dev.queued_tasks_count} queued`)}
                        </span>
                      )}
                    </div>
                    <div className="cp-device-caps">
                      {(dev.capabilities ?? []).map((cap) => (
                        <span key={cap} className="cp-device-cap-pill">
                          {cap}
                        </span>
                      ))}
                      {dev.repos?.length > 0 && (
                        <span className="cp-device-cap-pill">
                          {label(`${dev.repos.length} 个仓库`, `${dev.repos.length} repos`)}
                        </span>
                      )}
                    </div>
                  </div>
                  {!revoked && (
                    <div className="cp-device-item-actions">
                      <HardwareToggle
                        id={`cp-dev-byok-${dev.id}`}
                        checked={dev.byok_sync_consented}
                        onChange={(next) => void handleToggleByok(dev, next)}
                        tactile={false}
                        label={label("BYOK 同步", "BYOK sync")}
                      />
                      {pendingRevokeId === dev.id ? (
                        <div className="cp-device-confirm-row">
                          <TactileButton
                            variant="danger"
                            data-testid={`device-revoke-confirm-${dev.id}`}
                            disabled={busy}
                            onClick={() => void handleRevoke(dev.id)}
                          >
                            {label("确认吊销", "Confirm revoke")}
                          </TactileButton>
                          <TactileButton
                            variant="ghost"
                            disabled={busy}
                            onClick={() => setPendingRevokeId(null)}
                          >
                            {label("取消", "Cancel")}
                          </TactileButton>
                        </div>
                      ) : (
                        <TactileButton
                          variant="ghost"
                          data-testid={`device-revoke-btn-${dev.id}`}
                          disabled={busy}
                          onClick={() => setPendingRevokeId(dev.id)}
                        >
                          {label("吊销", "Revoke")}
                        </TactileButton>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {tasks.length > 0 && (
        <section className="ia-settings-card" data-section="device-tasks-list">
          <header className="ia-settings-card-head">
            <span className="ia-settings-icon" aria-hidden="true">
              <Icon name="clock" size={18} />
            </span>
            <div className="ia-settings-card-title">
              <div className="ia-settings-card-title-row">
                <h2>{label("最近设备任务", "Recent Device Tasks")}</h2>
              </div>
              <p>{label("支持 24 小时 TTL 与离线排队，设备上线后自动续跑。", "Queued with 24h TTL and automatic execution on reconnect.")}</p>
            </div>
          </header>
          <ul className="cp-device-task-list">
            {tasks.slice(0, 15).map((task) => {
              const active = ["queued", "leased", "awaiting_local_approval", "awaiting_user_auth"].includes(task.status);
              return (
                <li key={task.id} className="cp-device-task-row">
                  <div className="cp-device-task-meta">
                    <span className="cp-device-task-kind cp-tabular">{task.kind}</span>
                    <span className="cp-device-task-status">{task.status}</span>
                  </div>
                  {active && (
                    <TactileButton
                      variant="ghost"
                      disabled={busy}
                      onClick={() => void handleCancelTask(task.id)}
                    >
                      {label("取消", "Cancel")}
                    </TactileButton>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
