import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { normalizeError } from "../../api/client";
import {
  buildVerifiedPairingCommands,
  DEVICES_CHANGED_EVENT,
  devicesApi,
  EDGE_PAIRING_DRAWER_OPEN_EVENT,
  notifyDevicesChanged,
  type AskApprovalDecision,
  type DevicesListResponse,
  type PairedDeviceItem,
  type PendingAskApprovalItem,
  type StartPairingResponse,
} from "../../api/devices";
import { useLocale } from "../../i18n";
import { OsCommandTerminal } from "../../public/PublicChrome";
import { resolveServerOrigin } from "../../public/editorialTheme";
import "../../public/public.css";
import { humanizeInternalEnum } from "../kit/EditorialProvenance";
import { ErrorNotice, type ErrorLike } from "../kit/ErrorNotice";
import { Icon } from "../kit/Icon";
import { HardwareToggle, TactileButton } from "../kit/TactileControls";

function formatPolicyShort(mode: string | null | undefined, english: boolean): string {
  const norm = (mode || "workspace").trim().toLowerCase();
  if (norm === "ask") return "Ask";
  if (norm === "global") return "Global";
  return english ? "Workspace" : "Workspace";
}

export function EdgePairingDrawer({
  open,
  onClose,
  isDemo = false,
  devices = [],
  onRefreshDevices,
}: {
  open: boolean;
  onClose: () => void;
  isDemo?: boolean;
  devices?: PairedDeviceItem[];
  onRefreshDevices?: () => void;
}) {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);
  const [byokConsent, setByokConsent] = useState(true);
  const [pairing, setPairing] = useState<StartPairingResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorLike>(null);

  useEffect(() => {
    if (!open || typeof window === "undefined" || typeof window.addEventListener !== "function") {
      return;
    }
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  async function handleGeneratePairingCode() {
    if (isDemo || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await devicesApi.startPairing(byokConsent);
      setPairing(res);
    } catch (err) {
      setError(normalizeError(err));
    } finally {
      setBusy(false);
    }
  }

  const origin = resolveServerOrigin();
  const cmdPair = pairing
    ? buildVerifiedPairingCommands(pairing, origin)
    : {
        powershell: `irm ${origin}/install.ps1 | iex; if ($?) { interviewbuddy pair <6位配对码> --server ${origin}; if ($LASTEXITCODE -eq 0) { interviewbuddy daemon start } }`,
        posix: `curl -fsSL ${origin}/install.sh | sh && interviewbuddy pair <6-digit-code> --server ${origin} && interviewbuddy daemon start`,
      };

  const activeDevices = devices.filter((d) => !d.revoked_at);

  return (
    <div
      className="ib-v5-drawer-backdrop"
      data-testid="edge-pairing-drawer-backdrop"
      onClick={(ev) => {
        if (ev.target === ev.currentTarget) onClose();
      }}
    >
      <aside
        className="ib-v5-edge-drawer ib-v5-opaque-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={label("常驻台式机边缘配对与隧道状态", "Desktop Edge Pairing & WSS Tunnel")}
        data-testid="edge-pairing-drawer"
        onClick={(ev) => ev.stopPropagation()}
      >
        <header className="ib-v5-edge-drawer-head">
          <div>
            <h2>{label("配对常驻台式机 · 出站 WebSocket 隧道", "Pair Desktop Edge · Outbound WSS")}</h2>
            <p>
              {label(
                "免 Docker · 源码与 .env 私钥 0 字节上云 · 离线自动无缝回退厚证据包。",
                "Zero Docker · 0 bytes source/secrets uploaded · Seamless thick evidence fallback offline.",
              )}
            </p>
          </div>
          <button
            type="button"
            className="ia-drawer-close"
            data-testid="edge-pairing-drawer-close"
            aria-label={label("关闭边缘配对抽屉", "Close edge pairing drawer")}
            onClick={onClose}
          >
            <Icon name="close" size={17} />
          </button>
        </header>

        <div className="ib-v5-edge-drawer-body">
          <ErrorNotice error={error} />

          <section className="ib-v5-card is-sand">
            <div className="ib-v5-plugin-top">
              <span className="ib-v5-kicker">STEP 01 · 10-MINUTE PAIRING CODE</span>
              <span className="ib-v5-prov-badge is-code">
                {label("源码 0 字节上云", "0 Bytes Code Uploaded")}
              </span>
            </div>

            <div className="cp-tactile-pref-row">
              <div className="cp-tactile-pref-copy">
                <label htmlFor="ib-edge-drawer-byok">
                  {label("同步工作区 BYOK 模型网关凭据至本机", "Sync workspace BYOK gateway credentials")}
                </label>
                <p>
                  {label(
                    "开启后本机 DeepResearch 直连模型网关，吊销设备立即失效。",
                    "Allows local DeepResearch to call your BYOK gateway directly.",
                  )}
                </p>
              </div>
              <HardwareToggle
                id="ib-edge-drawer-byok"
                checked={byokConsent}
                onChange={setByokConsent}
                tactile={false}
                disabled={isDemo}
                label={label("同步 BYOK 凭据", "Sync BYOK")}
              />
            </div>

            <div className="ib-v5-plugin-top">
              <TactileButton
                variant="primary"
                data-testid="edge-drawer-generate-code-btn"
                disabled={busy || isDemo}
                onClick={() => void handleGeneratePairingCode()}
              >
                {pairing
                  ? label(`重新生成配对码 (当前 ${pairing.pairing_code})`, `Regenerate (${pairing.pairing_code})`)
                  : label("生成 6 位配对码并填入命令", "Generate 6-digit pairing code")}
              </TactileButton>
              {pairing ? (
                <strong className="cp-tabular" data-testid="edge-drawer-pairing-code">
                  {pairing.pairing_code}
                </strong>
              ) : null}
            </div>

            <OsCommandTerminal
              testIdPrefix="edge-drawer-os-cmd"
              powershell={cmdPair.powershell}
              posix={cmdPair.posix}
            />
          </section>

          <section className="ib-v5-card">
            <div className="ib-v5-plugin-top">
              <span className="ib-v5-kicker">
                {label(`已连接边缘设备 (${activeDevices.length})`, `Paired Edge Devices (${activeDevices.length})`)}
              </span>
              {onRefreshDevices ? (
                <TactileButton
                  variant="ghost"
                  size="sm"
                  data-testid="edge-drawer-refresh-btn"
                  onClick={onRefreshDevices}
                >
                  {label("刷新心跳", "Refresh")}
                </TactileButton>
              ) : null}
            </div>

            {activeDevices.length === 0 ? (
              <p className="ia-diag-muted">
                {label(
                  "当前尚未配对台式机，系统处于『项目厚证据包离线降级态』，随时可在上方复制命令一键连通。",
                  "No desktop paired yet. Running in thick-evidence-pack mode until paired.",
                )}
              </p>
            ) : (
              <ul className="ib-v5-plugin-list">
                {activeDevices.map((dev) => (
                  <li key={dev.id} className="ib-v5-plugin-row" data-testid={`edge-drawer-device-${dev.id}`}>
                    <div className="ib-v5-plugin-top">
                      <strong>{dev.name}</strong>
                      <span className={`ib-v5-prov-badge ${dev.online ? "is-llm" : "is-oral"}`}>
                        {dev.online
                          ? label(
                              `● 在线 · ${dev.rtt_ms ?? 18}ms · ${formatPolicyShort(dev.policy_mode, english)} 档`,
                              `● Online · ${dev.rtt_ms ?? 18}ms · ${formatPolicyShort(dev.policy_mode, english)}`,
                            )
                          : label("○ 离线 · 厚证据包模式", "○ Offline · Thick Card Fallback")}
                      </span>
                    </div>
                    <div className="ib-v5-pill-strip">
                      <span className="ib-v5-prov-badge is-rubric">
                        {humanizeInternalEnum(dev.policy_mode || "workspace", english)}
                      </span>
                      <span className="ib-v5-prov-badge is-oral">
                        {label(
                          `本地插件 ${dev.plugins_count ?? 0} 个`,
                          `${dev.plugins_count ?? 0} local plugins`,
                        )}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            <div className="ib-v5-plugin-top">
              <Link
                to="/plugins"
                className="ib-v5-degraded-link"
                data-testid="edge-drawer-open-plugins-link"
                onClick={onClose}
              >
                {label("打开三层插件与 Tier-C 本地管控台 →", "Open 3-Tier Plugins & Tier-C Console →")}
              </Link>
            </div>
          </section>
        </div>
      </aside>
    </div>
  );
}

export function CrossDeviceAskCard({
  isDemo = false,
  enabled = true,
  initialApprovals,
}: {
  isDemo?: boolean;
  enabled?: boolean;
  initialApprovals?: PendingAskApprovalItem[];
}) {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);
  const [approvals, setApprovals] = useState<PendingAskApprovalItem[]>(initialApprovals ?? []);
  const [decidingId, setDecidingId] = useState<string | null>(null);

  const pollPending = useCallback(async (signal?: AbortSignal) => {
    if (isDemo || !enabled) return;
    try {
      const res = await devicesApi.listPendingApprovals(signal);
      if (signal?.aborted) return;
      const pendingOnly = (res?.items ?? []).filter((it) => !it.status || it.status === "pending");
      setApprovals(pendingOnly);
    } catch {
      /* fail silently when offline or unauthenticated */
    }
  }, [enabled, isDemo]);

  useEffect(() => {
    if (initialApprovals !== undefined) {
      setApprovals(initialApprovals);
    }
  }, [initialApprovals]);

  useEffect(() => {
    if (isDemo || !enabled || initialApprovals !== undefined) return;
    const ac = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    void pollPending(ac?.signal);

    const onDevicesChanged = () => {
      void pollPending();
    };
    const timer =
      typeof window !== "undefined" && typeof window.setInterval === "function"
        ? window.setInterval(() => {
            void pollPending();
          }, 5000)
        : null;
    (timer as unknown as { unref?: () => void } | null)?.unref?.();
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener(DEVICES_CHANGED_EVENT, onDevicesChanged);
    }
    return () => {
      ac?.abort();
      if (timer !== null && typeof window !== "undefined") window.clearInterval(timer);
      if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
        window.removeEventListener(DEVICES_CHANGED_EVENT, onDevicesChanged);
      }
    };
  }, [enabled, initialApprovals, isDemo, pollPending]);

  async function handleDecision(approvalId: string, decision: AskApprovalDecision) {
    if (decidingId) return;
    setDecidingId(approvalId);
    try {
      await devicesApi.decideApproval(approvalId, decision);
      setApprovals((prev) => prev.filter((item) => item.approval_id !== approvalId));
      notifyDevicesChanged();
    } catch {
      /* retain card so user can retry */
    } finally {
      setDecidingId(null);
    }
  }

  if (isDemo || approvals.length === 0) return null;

  return (
    <div className="ib-v5-ask-stack" role="region" aria-label={label("跨端 Ask 权限确认", "Cross-Device Ask Approvals")}>
      {approvals.slice(0, 2).map((req) => {
        const actionLabel = humanizeInternalEnum(req.action_kind, english);
        const isBusy = decidingId === req.approval_id;
        return (
          <section
            key={req.approval_id}
            className="ib-v5-ask-card ib-v5-opaque-modal"
            role="alertdialog"
            aria-label={label("跨端边缘读取审批请求", "Cross-device edge read approval request")}
            data-testid="cross-device-ask-card"
            data-approval-id={req.approval_id}
          >
            <div className="ib-v5-ask-head">
              <span className="ib-v5-ask-kicker">
                {label("ASK 跨端权限确认", "ASK PERMISSION")}
              </span>
              <span className="ib-v5-ask-device">{req.device_name}</span>
            </div>
            <h3 className="ib-v5-ask-title">
              {label(
                `请求${actionLabel}（本机已自动剥离敏感凭据）`,
                `Requesting ${actionLabel} (local secrets scrubbed)`,
              )}
            </h3>
            <div className="ib-v5-ask-target">{req.target_summary || req.scope_key}</div>
            <div className="ib-v5-ask-actions">
              <TactileButton
                variant="primary"
                data-testid={`ask-approve-btn-${req.approval_id}`}
                disabled={isBusy}
                onClick={() => void handleDecision(req.approval_id, "allow_once")}
              >
                {label("允许本次读取", "Allow Once")}
              </TactileButton>
              <TactileButton
                variant="danger"
                data-testid={`ask-deny-btn-${req.approval_id}`}
                disabled={isBusy}
                onClick={() => void handleDecision(req.approval_id, "deny")}
              >
                {label("拒绝", "Deny")}
              </TactileButton>
            </div>
          </section>
        );
      })}
    </div>
  );
}

export function EdgeStatusCapsule({
  isDemo = false,
  initialDevicesState,
  initialApprovals,
}: {
  isDemo?: boolean;
  initialDevicesState?: DevicesListResponse | null;
  initialApprovals?: PendingAskApprovalItem[];
}) {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);
  const [state, setState] = useState<DevicesListResponse | null>(initialDevicesState ?? null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    if (isDemo) return;
    try {
      const res = await devicesApi.list(signal);
      if (!signal?.aborted && res && Array.isArray(res.items)) {
        setState(res);
      }
    } catch {
      /* offline fallback capsule remains visible */
    }
  }, [isDemo]);

  useEffect(() => {
    if (initialDevicesState !== undefined) {
      setState(initialDevicesState);
    }
  }, [initialDevicesState]);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.addEventListener !== "function") return;
    const onOpenDrawer = () => {
      if (!isDemo) setDrawerOpen(true);
    };
    window.addEventListener(EDGE_PAIRING_DRAWER_OPEN_EVENT, onOpenDrawer);
    return () => window.removeEventListener(EDGE_PAIRING_DRAWER_OPEN_EVENT, onOpenDrawer);
  }, [isDemo]);

  useEffect(() => {
    if (isDemo || initialDevicesState !== undefined) return;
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
  }, [initialDevicesState, isDemo, refresh]);

  if (isDemo) {
    return (
      <span
        className="ib-v5-edge-capsule is-demo"
        data-testid="edge-status-capsule"
        data-status="demo"
        title={label("只读 Demo 沙盒（零后台写请求与轮询）", "Read-only Demo sandbox (zero mutating calls)")}
      >
        <span className="ib-v5-edge-dot" aria-hidden="true" />
        <span>{label("只读 Demo · 零写请求", "Read-Only Demo")}</span>
      </span>
    );
  }

  const activeDevices = (state?.items ?? []).filter((d) => !d.revoked_at);
  const onlineDevice = activeDevices.find((d) => d.online);
  const isOnline = Boolean(onlineDevice);
  const rtt = onlineDevice?.rtt_ms ?? 18;
  const policyText = formatPolicyShort(onlineDevice?.policy_mode, english);

  return (
    <>
      <button
        type="button"
        className={`ib-v5-edge-capsule ${isOnline ? "is-online" : "is-offline"}`}
        data-testid="edge-status-capsule"
        data-status={isOnline ? "online" : "offline"}
        onClick={() => setDrawerOpen(true)}
        title={
          isOnline
            ? label(
                `${onlineDevice?.name || "台式机"} 出站 WSS 隧道在线 · 点击管理配对与本地插件`,
                `${onlineDevice?.name || "Desktop"} WSS online · Click to manage pairing & plugins`,
              )
            : label(
                "台式机当前离线（已自动无缝降级项目厚证据包模式）· 点击一键配对",
                "Desktop offline (thick evidence pack active) · Click to pair",
              )
        }
      >
        <span className="ib-v5-edge-dot" aria-hidden="true" />
        <span>
          {isOnline
            ? label(
                `台式机在线 · ${rtt}ms · ${policyText} 档`,
                `Edge Online · ${rtt}ms · ${policyText}`,
              )
            : label("台式机离线 · 厚证据包模式", "Edge Offline · Thick Card")}
        </span>
      </button>

      <EdgePairingDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        isDemo={isDemo}
        devices={state?.items ?? []}
        onRefreshDevices={() => void refresh()}
      />

      <CrossDeviceAskCard
        isDemo={isDemo}
        enabled={activeDevices.length > 0 || initialApprovals !== undefined}
        initialApprovals={initialApprovals}
      />
    </>
  );
}
