import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError, downloadWorkspaceExport, type SettingsOverview } from "../api/client";
import { useAppState } from "../components/AppState";
import LanguageSelector from "../components/LanguageSelector";
import { useWorkspaceSession } from "../components/WorkspaceLogin";
import { useLocale } from "../i18n";
import { useInterviewAppearance, type ThemePreference } from "./appearance";
import { Icon, type IconName } from "./kit/Icon";
import { ConfirmDialog } from "./kit/MotionFeedback";
import { HardwareToggle, LiquidSegmented, TactileButton } from "./kit/TactileControls";
import { useTactileSoundPreference } from "./kit/tactileFeedback";

type Label = (zh: string, en: string) => string;
type LlmConfigSource = "db" | "env" | "none";

type ModelSettings = {
  active: boolean;
  api_key_set: boolean;
  provider?: string | null;
  base_url?: string | null;
  model?: string | null;
  source?: LlmConfigSource;
};

type LlmUpdatePayload = {
  provider: string;
  base_url: string;
  model: string;
  api_key?: string;
};

type LlmTestApiResponse = {
  ok: boolean;
  latency_ms?: number;
  model?: string | null;
  error?: string;
};

type LlmTestReceipt =
  { ok: true; latencyMs: number | null; model: string | null } | { ok: false; error: string };

type OpsHealth = {
  ok: boolean;
  database: boolean;
  llm?: { configured: boolean; model?: string | null };
  worker?: { alive: boolean; age_seconds?: number | null; last_seen?: string | null };
};

type TraceItem = {
  id: number;
  short_code: string;
  kind: string;
  title: string;
  status: string;
  duration_ms?: number | null;
  span_count?: number;
  fail_reason?: string | null;
  started_at?: string | null;
};

type HealthState =
  | { kind: "loading" }
  | { kind: "ok"; data: OpsHealth }
  | { kind: "restricted" }
  | { kind: "unavailable" };

type TracesState =
  { kind: "loading" } | { kind: "ok"; items: TraceItem[] } | { kind: "unavailable" };

function resolveSource(config: ModelSettings): LlmConfigSource {
  if (config.source === "db" || config.source === "env" || config.source === "none") {
    return config.source;
  }
  return config.active ? "env" : "none";
}

function errorMessage(reason: unknown): string {
  if (reason instanceof Error && reason.message) return reason.message;
  return String(reason);
}

function SettingsCard({
  title,
  detail,
  icon,
  badge,
  actions,
  highlight,
  sectionId,
  children,
}: {
  title: string;
  detail: string;
  icon: IconName;
  badge?: ReactNode;
  actions?: ReactNode;
  highlight?: boolean;
  sectionId?: string;
  children: ReactNode;
}) {
  return (
    <section
      className="ia-settings-card"
      data-section={sectionId}
      data-highlight={highlight ? "true" : undefined}
    >
      <header className="ia-settings-card-head">
        <span className="ia-settings-icon" aria-hidden="true">
          <Icon name={icon} size={18} />
        </span>
        <div className="ia-settings-card-title">
          <div className="ia-settings-card-title-row">
            <h2>{title}</h2>
            {badge}
          </div>
          <p>{detail}</p>
        </div>
        {actions ? <div className="ia-settings-card-actions">{actions}</div> : null}
      </header>
      {children}
    </section>
  );
}

function ModelForm({ label, highlightTest }: { label: Label; highlightTest: boolean }) {
  const [config, setConfig] = useState<ModelSettings>();
  const [provider, setProvider] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const [error, setError] = useState("");
  const [statusNotice, setStatusNotice] = useState("");
  const [testReceipt, setTestReceipt] = useState<LlmTestReceipt | null>(null);

  const loadSeqRef = useRef(0);
  const mountedRef = useRef(true);
  const resettingRef = useRef(false);
  const testButtonRef = useRef<HTMLButtonElement>(null);
  const focusedForQueryRef = useRef(false);

  const loadConfig = useCallback(async (signal?: AbortSignal): Promise<boolean> => {
    const seq = ++loadSeqRef.current;
    try {
      const value = await api.get<ModelSettings>("/settings/llm", signal);
      if (!mountedRef.current || seq !== loadSeqRef.current || signal?.aborted) return false;
      setConfig(value);
      setProvider(value.provider ?? "");
      setBaseUrl(value.base_url ?? "");
      setModel(value.model ?? "");
      setError("");
      return true;
    } catch (reason) {
      if (!mountedRef.current || seq !== loadSeqRef.current || signal?.aborted) return false;
      setError(errorMessage(reason));
      return false;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    const controller = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    void loadConfig(controller?.signal);
    return () => {
      mountedRef.current = false;
      controller?.abort();
    };
  }, [loadConfig]);

  useEffect(() => {
    if (!highlightTest) {
      focusedForQueryRef.current = false;
      return;
    }
    if (config && !focusedForQueryRef.current) {
      focusedForQueryRef.current = true;
      testButtonRef.current?.focus?.();
    }
  }, [highlightTest, config]);

  const anyBusy = busy || testing || resetting;
  const source = config ? resolveSource(config) : null;
  const sourceLabel =
    source === "db"
      ? label("数据库覆盖", "DB override")
      : source === "env"
        ? label("环境变量", "Environment")
        : source === "none"
          ? label("未配置", "Not configured")
          : null;

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields: LlmUpdatePayload = {
      provider: provider.trim(),
      base_url: baseUrl.trim(),
      model: model.trim(),
    };
    if (!fields.provider || !fields.base_url || !fields.model) {
      setError(
        label(
          "请完整填写服务商、接口地址和模型名称。",
          "Please fill in provider, API base URL, and model name.",
        ),
      );
      return;
    }
    if (key.trim()) fields.api_key = key.trim();
    setBusy(true);
    setError("");
    setStatusNotice("");
    setTestReceipt(null);
    try {
      const value = await api.put<ModelSettings>("/settings/llm", fields);
      if (!mountedRef.current) return;
      setConfig(value);
      setProvider(value.provider ?? fields.provider);
      setBaseUrl(value.base_url ?? fields.base_url);
      setModel(value.model ?? fields.model);
      setKey("");
      setStatusNotice(label("已保存", "Saved"));
      window.dispatchEvent(new Event("interview-context-changed"));
    } catch (reason) {
      if (mountedRef.current) setError(errorMessage(reason));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }

  async function runConnectivityTest() {
    setTesting(true);
    setError("");
    setStatusNotice("");
    setTestReceipt(null);
    const payload: Partial<LlmUpdatePayload> = {};
    if (provider.trim()) payload.provider = provider.trim();
    if (baseUrl.trim()) payload.base_url = baseUrl.trim();
    if (model.trim()) payload.model = model.trim();
    if (key.trim()) payload.api_key = key.trim();
    try {
      const result = await api.post<LlmTestApiResponse>("/settings/llm/test", payload);
      if (!mountedRef.current) return;
      if (result && result.ok) {
        setTestReceipt({
          ok: true,
          latencyMs: typeof result.latency_ms === "number" ? result.latency_ms : null,
          model: result.model ?? (model.trim() || config?.model || null),
        });
      } else {
        setTestReceipt({
          ok: false,
          error:
            result?.error ||
            label(
              "连通性测试未通过，请检查接口地址、模型名称和密钥。",
              "Connectivity test failed. Check base URL, model name, and API key.",
            ),
        });
      }
    } catch (reason) {
      if (!mountedRef.current) return;
      setTestReceipt({
        ok: false,
        error:
          errorMessage(reason) ||
          label("连通性测试请求失败，请稍后重试。", "Connectivity test request failed."),
      });
    } finally {
      if (mountedRef.current) setTesting(false);
    }
  }

  async function confirmReset() {
    if (resettingRef.current) return;
    resettingRef.current = true;
    setResetting(true);
    setError("");
    setStatusNotice("");
    setTestReceipt(null);
    try {
      await api.del("/settings/llm");
      if (!mountedRef.current) return;
      setResetOpen(false);
      setKey("");
      window.dispatchEvent(new Event("interview-context-changed"));
      const reloaded = await loadConfig();
      if (!mountedRef.current) return;
      if (reloaded) {
        setStatusNotice(label("已恢复环境变量默认配置", "Reset to environment defaults"));
      }
    } catch (reason) {
      if (mountedRef.current) {
        setResetOpen(false);
        setError(errorMessage(reason));
      }
    } finally {
      resettingRef.current = false;
      if (mountedRef.current) setResetting(false);
    }
  }

  return (
    <SettingsCard
      title={label("模型", "Model")}
      detail={label(
        "为教练对话和评分配置模型连接，支持在保存前测试连通性。",
        "Configure the model used for coaching and scoring, and test connectivity before saving.",
      )}
      icon="model"
      sectionId="llm"
      highlight={highlightTest}
      badge={
        source && sourceLabel ? (
          <span className="ia-settings-source-badge" data-source={source}>
            {sourceLabel}
          </span>
        ) : undefined
      }
    >
      {highlightTest && (
        <p className="ia-settings-focus-cue" role="status">
          {label(
            "已通过快捷命令定位至模型连通性测试。",
            "Focused on LLM connectivity test from command palette.",
          )}
        </p>
      )}
      {error && (
        <p role="alert" className="ia-form-error">
          {error}
        </p>
      )}
      {!config ? (
        !error && <p role="status">{label("正在读取模型配置…", "Loading model configuration…")}</p>
      ) : (
        <form className="ia-settings-form" onSubmit={save}>
          <div className="ia-form-status-row">
            <span className="ia-form-status" data-configured={config.active ? "true" : "false"}>
              {config.active
                ? label("模型已配置", "Model configured")
                : label("模型待配置", "Model setup required")}
            </span>
          </div>
          <label>
            {label("服务商", "Provider")}
            <input
              value={provider}
              disabled={anyBusy}
              onChange={(event) => {
                setProvider(event.target.value);
                setTestReceipt(null);
                setStatusNotice("");
              }}
              required
            />
          </label>
          <label>
            {label("接口地址", "API base URL")}
            <input
              type="url"
              value={baseUrl}
              disabled={anyBusy}
              onChange={(event) => {
                setBaseUrl(event.target.value);
                setTestReceipt(null);
                setStatusNotice("");
              }}
              required
            />
          </label>
          <label>
            {label("模型名称", "Model name")}
            <input
              value={model}
              disabled={anyBusy}
              onChange={(event) => {
                setModel(event.target.value);
                setTestReceipt(null);
                setStatusNotice("");
              }}
              required
            />
          </label>
          <label>
            {label("API 密钥", "API key")}
            <input
              type="password"
              autoComplete="off"
              value={key}
              disabled={anyBusy}
              onChange={(event) => {
                setKey(event.target.value);
                setTestReceipt(null);
                setStatusNotice("");
              }}
              required={!config.api_key_set}
              placeholder={
                config.api_key_set
                  ? label("已配置，留空保留当前密钥", "Configured. Leave blank to keep it.")
                  : ""
              }
            />
          </label>
          <div className="ia-settings-actions" data-highlight={highlightTest ? "true" : undefined}>
            <TactileButton type="submit" variant="primary" disabled={anyBusy}>
              {label("保存模型", "Save model")}
            </TactileButton>
            <button
              ref={testButtonRef}
              type="button"
              data-testid="llm-test-btn"
              className="cp-btn cp-btn--secondary cp-btn--md"
              disabled={anyBusy}
              onClick={() => void runConnectivityTest()}
            >
              <span className="cp-btn-icon" aria-hidden="true">
                <Icon name="sparkles" size={15} />
              </span>
              <span>
                {testing ? label("测试中…", "Testing…") : label("测试连通性", "Test connection")}
              </span>
            </button>
            {config.source === "db" && (
              <TactileButton variant="ghost" disabled={anyBusy} onClick={() => setResetOpen(true)}>
                {label("恢复环境变量默认", "Reset to environment defaults")}
              </TactileButton>
            )}
            {statusNotice && (
              <span role="status" className="ia-settings-inline-status">
                {statusNotice}
              </span>
            )}
          </div>
          {testReceipt &&
            (testReceipt.ok ? (
              <div role="status" className="ia-llm-receipt is-ok">
                <span className="ia-llm-receipt-icon" aria-hidden="true">
                  <Icon name="check" size={15} />
                </span>
                <span className="ia-llm-receipt-label">
                  {label("连接正常", "Connection verified")}
                </span>
                {testReceipt.latencyMs !== null && (
                  <span className="ia-llm-receipt-metric cp-tabular">
                    {`${testReceipt.latencyMs} ms`}
                  </span>
                )}
                {testReceipt.model && (
                  <span className="ia-llm-receipt-model cp-tabular">{testReceipt.model}</span>
                )}
              </div>
            ) : (
              <div role="alert" className="ia-llm-receipt is-error">
                <span className="ia-llm-receipt-icon" aria-hidden="true">
                  <Icon name="alert" size={15} />
                </span>
                <span>{testReceipt.error}</span>
              </div>
            ))}
        </form>
      )}
      <ConfirmDialog
        open={resetOpen}
        title={label("恢复环境变量默认配置？", "Reset to environment defaults?")}
        description={label(
          "将清除数据库中保存的模型覆盖配置，并立即回退到环境变量中的默认模型连接。",
          "This clears the database model override and falls back to the environment configuration immediately.",
        )}
        confirmLabel={label("确认恢复", "Reset defaults")}
        cancelLabel={label("取消", "Cancel")}
        closeLabel={label("关闭对话框", "Close dialog")}
        danger={true}
        onCancel={() => {
          if (!resettingRef.current) setResetOpen(false);
        }}
        onConfirm={() => void confirmReset()}
      />
    </SettingsCard>
  );
}

function AccountForm({ label }: { label: Label }) {
  const { setWsOpen } = useAppState();
  const { canSignOut, signOut } = useWorkspaceSession();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    const controller = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    void api
      .get<SettingsOverview>("/settings/overview", controller?.signal)
      .then((value) => {
        if (!mountedRef.current) return;
        setDisplayName(value.account?.display_name ?? "");
        setEmail(value.account?.email ?? "");
        setLoaded(true);
      })
      .catch((reason) => {
        if (mountedRef.current && !controller?.signal.aborted) setError(errorMessage(reason));
      });
    return () => {
      mountedRef.current = false;
      controller?.abort();
    };
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await api.patch("/settings/account", {
        display_name: displayName.trim(),
        email: email.trim(),
      });
      if (!mountedRef.current) return;
      setMessage(label("账户已保存", "Account saved"));
      window.dispatchEvent(new Event("interview-context-changed"));
    } catch (reason) {
      if (mountedRef.current) setError(errorMessage(reason));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }

  async function exportData() {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const archive = await downloadWorkspaceExport();
      if (!mountedRef.current) return;
      const url = URL.createObjectURL(archive);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "careerpilot-workspace.json";
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1_000);
    } catch (reason) {
      if (mountedRef.current) setError(errorMessage(reason));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }

  return (
    <SettingsCard
      title={label("账号与工作区", "Account and workspace")}
      icon="user"
      sectionId="account"
      detail={label(
        "管理个人资料、工作区和本地备份。",
        "Manage your profile, workspace and local export.",
      )}
    >
      {error && (
        <p role="alert" className="ia-form-error">
          {error}
        </p>
      )}
      {loaded ? (
        <form className="ia-settings-form" onSubmit={save}>
          <label>
            {label("显示名称", "Display name")}
            <input
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
              required
            />
          </label>
          <label>
            {label("邮箱", "Email")}
            <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} />
          </label>
          <div className="ia-settings-actions">
            <TactileButton type="submit" variant="primary" disabled={busy}>
              {label("保存账号", "Save account")}
            </TactileButton>
            <TactileButton variant="secondary" onClick={() => setWsOpen(true)}>
              {label("管理工作区", "Manage workspaces")}
            </TactileButton>
            <TactileButton variant="secondary" onClick={() => void exportData()} disabled={busy}>
              {label("导出工作区数据", "Export workspace data")}
            </TactileButton>
            {canSignOut && (
              <TactileButton variant="ghost" onClick={signOut}>
                {label("退出登录", "Sign out")}
              </TactileButton>
            )}
          </div>
          {message && (
            <p role="status" className="ia-settings-inline-status">
              {message}
            </p>
          )}
        </form>
      ) : (
        canSignOut && (
          <div className="ia-settings-actions">
            <TactileButton variant="ghost" onClick={signOut}>
              {label("退出登录", "Sign out")}
            </TactileButton>
          </div>
        )
      )}
    </SettingsCard>
  );
}

function DiagnosticsCard({ label }: { label: Label }) {
  const [health, setHealth] = useState<HealthState>({ kind: "loading" });
  const [traces, setTraces] = useState<TracesState>({ kind: "loading" });
  const [refreshing, setRefreshing] = useState(false);

  const reqSeqRef = useRef(0);
  const controllerRef = useRef<AbortController | null>(null);
  const mountedRef = useRef(true);

  const loadDiagnostics = useCallback(async () => {
    controllerRef.current?.abort();
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    controllerRef.current = controller;
    const seq = ++reqSeqRef.current;
    setRefreshing(true);

    const [healthOutcome, tracesOutcome] = await Promise.allSettled([
      api.get<OpsHealth>("/ops/health", controller?.signal),
      api.get<{ items?: TraceItem[] }>("/observatory/traces?limit=5", controller?.signal),
    ]);

    if (!mountedRef.current || seq !== reqSeqRef.current || controller?.signal.aborted) return;

    if (healthOutcome.status === "fulfilled" && healthOutcome.value) {
      setHealth({ kind: "ok", data: healthOutcome.value });
    } else if (
      healthOutcome.status === "rejected" &&
      healthOutcome.reason instanceof ApiError &&
      (healthOutcome.reason.status === 401 || healthOutcome.reason.status === 403)
    ) {
      setHealth({ kind: "restricted" });
    } else {
      setHealth({ kind: "unavailable" });
    }

    if (tracesOutcome.status === "fulfilled" && Array.isArray(tracesOutcome.value?.items)) {
      setTraces({ kind: "ok", items: tracesOutcome.value.items });
    } else {
      setTraces({ kind: "unavailable" });
    }

    setRefreshing(false);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    void loadDiagnostics();
    return () => {
      mountedRef.current = false;
      controllerRef.current?.abort();
    };
  }, [loadDiagnostics]);

  function traceStatusKind(status: string): "pass" | "gap" | "partial" {
    if (status === "SUCCESS") return "pass";
    if (status === "FAILED") return "gap";
    return "partial";
  }

  function traceStatusLabel(status: string): string {
    if (status === "SUCCESS") return label("成功", "Success");
    if (status === "FAILED") return label("失败", "Failed");
    return status;
  }

  return (
    <SettingsCard
      title={label("运行诊断与追踪", "Runtime diagnostics & traces")}
      detail={label(
        "检查数据库、模型配置、后台 Worker 心跳与最近执行链路。",
        "Inspect database, LLM readiness, worker heartbeat, and recent execution traces.",
      )}
      icon="chart"
      sectionId="diagnostics"
      actions={
        <TactileButton
          variant="secondary"
          size="sm"
          disabled={refreshing}
          onClick={() => void loadDiagnostics()}
        >
          {refreshing ? label("刷新中…", "Refreshing…") : label("刷新诊断", "Refresh diagnostics")}
        </TactileButton>
      }
    >
      <div className="ia-diag-block">
        {health.kind === "loading" && (
          <p role="status" className="ia-diag-muted">
            {label("正在读取运行健康状态…", "Checking runtime health…")}
          </p>
        )}
        {health.kind === "restricted" && (
          <p className="ia-diag-notice">
            {label(
              "运行健康探测仅对本地所有者开放，当前演示或受限工作区已安全降级。",
              "Runtime health probes are restricted to local owners and are hidden in demo or non-owner workspaces.",
            )}
          </p>
        )}
        {health.kind === "unavailable" && (
          <p className="ia-diag-notice">
            {label(
              "当前无法读取运行健康状态，可稍后点击刷新重试。",
              "Runtime health status is currently unavailable. Try refreshing later.",
            )}
          </p>
        )}
        {health.kind === "ok" && (
          <div className="ia-diag-pills">
            <div className="ia-diag-pill" data-status={health.data.database ? "pass" : "gap"}>
              <span className="ia-diag-pill-label">{label("数据库", "Database")}</span>
              <strong>
                {health.data.database ? label("正常", "Healthy") : label("异常", "Unhealthy")}
              </strong>
            </div>
            <div
              className="ia-diag-pill"
              data-status={health.data.llm?.configured ? "pass" : "partial"}
            >
              <span className="ia-diag-pill-label">{label("模型", "LLM")}</span>
              <strong className={health.data.llm?.model ? "cp-tabular" : undefined}>
                {health.data.llm?.configured
                  ? health.data.llm.model || label("已配置", "Configured")
                  : label("未配置", "Not configured")}
              </strong>
            </div>
            <div
              className="ia-diag-pill"
              data-status={health.data.worker?.alive ? "pass" : "unknown"}
            >
              <span className="ia-diag-pill-label">{label("Worker", "Worker")}</span>
              <strong>
                {health.data.worker?.alive ? label("在线", "Alive") : label("离线", "Offline")}
              </strong>
              {typeof health.data.worker?.age_seconds === "number" && (
                <span className="ia-diag-pill-meta cp-tabular">
                  {label(
                    `${health.data.worker.age_seconds}s 前`,
                    `${health.data.worker.age_seconds}s ago`,
                  )}
                </span>
              )}
            </div>
          </div>
        )}
      </div>

      <div className="ia-diag-block">
        <h3 className="ia-diag-subhead">{label("最近执行追踪", "Recent traces")}</h3>
        {traces.kind === "loading" && (
          <p role="status" className="ia-diag-muted">
            {label("正在读取追踪记录…", "Loading recent traces…")}
          </p>
        )}
        {traces.kind === "unavailable" && (
          <p className="ia-diag-notice">
            {label(
              "当前工作区暂时无法读取执行追踪记录。",
              "Recent execution traces are currently unavailable for this workspace.",
            )}
          </p>
        )}
        {traces.kind === "ok" &&
          (traces.items.length > 0 ? (
            <ul className="ia-diag-traces">
              {traces.items.map((item) => (
                <li key={item.id} className="ia-diag-trace-row">
                  <div className="ia-diag-trace-main">
                    <span className="ia-diag-trace-code cp-tabular">{item.short_code}</span>
                    <span className="ia-diag-trace-title">{item.title || item.kind}</span>
                    <span className="ia-diag-trace-kind">{item.kind}</span>
                  </div>
                  <div className="ia-diag-trace-meta">
                    <span
                      className="ia-diag-trace-status"
                      data-status={traceStatusKind(item.status)}
                    >
                      {traceStatusLabel(item.status)}
                    </span>
                    {typeof item.duration_ms === "number" && (
                      <span className="ia-diag-trace-metric cp-tabular">
                        {`${item.duration_ms} ms`}
                      </span>
                    )}
                    {typeof item.span_count === "number" && (
                      <span className="ia-diag-trace-metric cp-tabular">
                        {label(
                          `${item.span_count} 个跨度`,
                          `${item.span_count} ${item.span_count === 1 ? "span" : "spans"}`,
                        )}
                      </span>
                    )}
                  </div>
                  {item.fail_reason && <p className="ia-diag-trace-fail">{item.fail_reason}</p>}
                </li>
              ))}
            </ul>
          ) : (
            <p className="ia-diag-muted">
              {label(
                "当前工作区暂无执行追踪记录。",
                "No recent traces recorded in this workspace.",
              )}
            </p>
          ))}
      </div>

      <div className="ia-diag-otel-slot" data-slot="otel-k3">
        <span className="ia-diag-otel-tag cp-tabular">OTel · K3</span>
        <p>
          {label(
            "OpenTelemetry 追踪接入位（K3）已预留，接入 OTel Exporter 后将在此展示跨度瀑布图与链路指标。",
            "OpenTelemetry trace slot (K3) reserved — span waterfalls and exporter metrics will land here once OTel is enabled.",
          )}
        </p>
      </div>
    </SettingsCard>
  );
}

export default function InterviewSettings() {
  const english = useLocale() === "en";
  const label: Label = (zh, en) => (english ? en : zh);
  const { preference, setPreference } = useInterviewAppearance();
  const { soundEnabled, setSoundEnabled } = useTactileSoundPreference();
  const [searchParams] = useSearchParams();
  const highlightLlmTest = searchParams.get("testLlm") === "1";

  const themeOptions = [
    { value: "light" as ThemePreference, label: label("浅色", "Light") },
    { value: "dark" as ThemePreference, label: label("深色", "Dark") },
    { value: "system" as ThemePreference, label: label("跟随系统", "System") },
  ] as const;

  return (
    <div className="ia-settings">
      <header className="ia-settings-heading">
        <h1>{label("设置", "Settings")}</h1>
        <p>
          {label(
            "管理外观、模型连通性、账号工作区、运行诊断与候选记忆审核。",
            "Manage appearance, model connectivity, account workspaces, diagnostics, and memory review.",
          )}
        </p>
      </header>
      <SettingsCard
        title={label("界面偏好", "Appearance")}
        detail={label("应用于工作台和正式考试。", "Applies to the workspace and exams.")}
        icon="settings"
        sectionId="appearance"
      >
        <div className="ia-settings-appearance">
          <LiquidSegmented<ThemePreference>
            value={preference}
            onChange={setPreference}
            ariaLabel={label("显示模式", "Appearance mode")}
            options={themeOptions}
          />
          <LanguageSelector />
        </div>
        <div className="cp-tactile-pref-row">
          <div className="cp-tactile-pref-copy">
            <label htmlFor="cp-tactile-sound-toggle">
              {label("精密硬件微声与触感反馈", "Precision tactile & micro-sound feedback")}
            </label>
            <p>
              {label(
                "旋转刻度盘、拨动开关与滑动游标时播放轻微机械咔嗒声（移动端同步触发震动）。",
                "Play subtle mechanical ticks on dials, switches, and vernier sliders (with haptics on mobile).",
              )}
            </p>
          </div>
          <HardwareToggle
            id="cp-tactile-sound-toggle"
            checked={soundEnabled}
            onChange={setSoundEnabled}
            tactile={false}
            label={label("精密硬件微声与触感反馈", "Precision tactile & micro-sound feedback")}
          />
        </div>
      </SettingsCard>
      <ModelForm label={label} highlightTest={highlightLlmTest} />
      <AccountForm label={label} />
      <DiagnosticsCard label={label} />
      <SettingsCard
        title={label("记忆与候选审核", "Memories and candidate review")}
        detail={label(
          "审核待入库的候选记忆、编辑已确认记忆，并查看当前会话的引用来源。",
          "Review pending memory candidates, edit confirmed memories, and inspect conversation sources.",
        )}
        icon="memory"
        sectionId="memory"
      >
        <Link className="ia-settings-link" to="/chat?memory=1">
          {label("打开记忆审核", "Open memory review")}
        </Link>
      </SettingsCard>
    </div>
  );
}
