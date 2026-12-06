import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  api,
  ApiError,
  downloadWorkspaceExport,
  normalizeError,
  type AsrSettingsData,
  type AsrTestResult,
  type ErrorAction,
  type SettingsOverview,
  type StructuredError,
} from "../api/client";
import { useAppState } from "../components/AppState";
import LanguageSelector from "../components/LanguageSelector";
import { useWorkspaceSession } from "../components/WorkspaceLogin";
import { useLocale } from "../i18n";
import { useInterviewAppearance, type ThemePreference } from "./appearance";
import { ErrorNotice, type ErrorLike } from "./kit/ErrorNotice";
import { Icon, type IconName } from "./kit/Icon";
import { ConfirmDialog } from "./kit/MotionFeedback";
import { HardwareToggle, LiquidSegmented, TactileButton } from "./kit/TactileControls";
import { useTactileSoundPreference } from "./kit/tactileFeedback";
import AccountSecuritySection from "./settings/AccountSecuritySection";

type Label = (zh: string, en: string) => string;
type LlmConfigSource = "db" | "env" | "none";
type BillingMode = "metered" | "token_only";
type PriceSource = "draft" | "ui" | "env" | "preset" | "auto_token_only" | "missing";

type PresetModelOption = {
  id: string;
  label: string;
  input_cny_per_million: string;
  output_cny_per_million: string;
  recommended?: boolean;
};

type ProviderPresetOption = {
  id: string;
  name: string;
  name_en: string;
  provider: string;
  base_url: string;
  default_model: string;
  key_placeholder: string;
  docs_url?: string;
  custom?: boolean;
  models: PresetModelOption[];
};

type BillingSnapshot = {
  daily_budget_cny: string;
  spent_today_cny: number;
  billing_mode: BillingMode;
  price_source: PriceSource;
  input_cny_per_million: string | null;
  output_cny_per_million: string | null;
};

type ModelSettings = {
  active: boolean;
  api_key_set: boolean;
  provider?: string | null;
  base_url?: string | null;
  model?: string | null;
  source?: LlmConfigSource;
  preset_id?: string;
  presets?: ProviderPresetOption[];
  billing?: BillingSnapshot;
};

type LlmBillingPayload = {
  daily_budget_cny?: string;
  billing_mode?: BillingMode;
  input_cny_per_million?: string;
  output_cny_per_million?: string;
  clear_model_override?: boolean;
};

type LlmUpdatePayload = {
  provider: string;
  base_url: string;
  model: string;
  api_key?: string;
  billing?: LlmBillingPayload;
};

type LlmTestApiResponse = {
  ok: boolean;
  saved?: boolean;
  latency_ms?: number;
  model?: string | null;
  error?: string;
  error_detail?: StructuredError | null;
  config?: ModelSettings;
};

type LlmTestReceipt =
  | { ok: true; saved: boolean; latencyMs: number | null; model: string | null }
  | { ok: false; error: StructuredError };

const DEFAULT_PRESETS: ProviderPresetOption[] = [
  {
    id: "deepseek",
    name: "DeepSeek",
    name_en: "DeepSeek",
    provider: "deepseek",
    base_url: "https://api.deepseek.com",
    default_model: "deepseek-chat",
    key_placeholder: "sk-...",
    models: [
      { id: "deepseek-chat", label: "DeepSeek Chat (V3)", input_cny_per_million: "2", output_cny_per_million: "8", recommended: true },
      { id: "deepseek-reasoner", label: "DeepSeek Reasoner (R1)", input_cny_per_million: "4", output_cny_per_million: "16" },
    ],
  },
  {
    id: "openai",
    name: "OpenAI",
    name_en: "OpenAI",
    provider: "openai",
    base_url: "https://api.openai.com/v1",
    default_model: "gpt-4.1-mini",
    key_placeholder: "sk-proj-...",
    models: [
      { id: "gpt-4.1-mini", label: "GPT-4.1 mini", input_cny_per_million: "3", output_cny_per_million: "12", recommended: true },
      { id: "gpt-4.1", label: "GPT-4.1", input_cny_per_million: "15", output_cny_per_million: "60" },
      { id: "gpt-4o-mini", label: "GPT-4o mini", input_cny_per_million: "1.1", output_cny_per_million: "4.4" },
      { id: "gpt-4o", label: "GPT-4o", input_cny_per_million: "18", output_cny_per_million: "72" },
    ],
  },
  {
    id: "anthropic",
    name: "Anthropic",
    name_en: "Anthropic (Claude)",
    provider: "anthropic",
    base_url: "https://api.anthropic.com/v1",
    default_model: "claude-sonnet-4-6",
    key_placeholder: "sk-ant-...",
    models: [
      { id: "claude-sonnet-4-6", label: "Claude Sonnet 4.6", input_cny_per_million: "22", output_cny_per_million: "110", recommended: true },
      { id: "claude-sonnet-4-5", label: "Claude Sonnet 4.5", input_cny_per_million: "22", output_cny_per_million: "110" },
      { id: "claude-haiku-4-5", label: "Claude Haiku 4.5", input_cny_per_million: "7.5", output_cny_per_million: "37.5" },
      { id: "claude-opus-4-6", label: "Claude Opus 4.6", input_cny_per_million: "110", output_cny_per_million: "550" },
    ],
  },
  {
    id: "qwen",
    name: "通义千问",
    name_en: "Qwen (DashScope)",
    provider: "qwen",
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    default_model: "qwen-plus",
    key_placeholder: "sk-...",
    models: [
      { id: "qwen-plus", label: "Qwen Plus", input_cny_per_million: "0.8", output_cny_per_million: "2", recommended: true },
      { id: "qwen-turbo", label: "Qwen Turbo", input_cny_per_million: "0.3", output_cny_per_million: "0.6" },
      { id: "qwen-max", label: "Qwen Max", input_cny_per_million: "2.4", output_cny_per_million: "9.6" },
    ],
  },
  {
    id: "zhipu",
    name: "智谱 GLM",
    name_en: "Zhipu GLM",
    provider: "zhipu",
    base_url: "https://open.bigmodel.cn/api/paas/v4",
    default_model: "glm-4.5-air",
    key_placeholder: "id.secret",
    models: [
      { id: "glm-4.5-air", label: "GLM-4.5 Air", input_cny_per_million: "0.8", output_cny_per_million: "2", recommended: true },
      { id: "glm-4.5", label: "GLM-4.5", input_cny_per_million: "3", output_cny_per_million: "12" },
      { id: "glm-4-plus", label: "GLM-4 Plus", input_cny_per_million: "5", output_cny_per_million: "5" },
    ],
  },
  {
    id: "gemini",
    name: "Google Gemini",
    name_en: "Google Gemini",
    provider: "gemini",
    base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
    default_model: "gemini-2.5-flash",
    key_placeholder: "AIza...",
    models: [
      { id: "gemini-2.5-flash", label: "Gemini 2.5 Flash", input_cny_per_million: "1.1", output_cny_per_million: "4.4", recommended: true },
      { id: "gemini-2.5-pro", label: "Gemini 2.5 Pro", input_cny_per_million: "9.5", output_cny_per_million: "72" },
    ],
  },
  {
    id: "custom",
    name: "自定义兼容",
    name_en: "Custom OpenAI-Compatible",
    provider: "custom",
    base_url: "",
    default_model: "",
    key_placeholder: "API Key",
    custom: true,
    models: [],
  },
];

function inferPresetId(
  presets: ProviderPresetOption[],
  provider?: string | null,
  baseUrl?: string | null,
): string {
  const p = (provider ?? "").trim().toLowerCase();
  const url = (baseUrl ?? "").trim().replace(/\/+$/, "").toLowerCase();
  if (!p && !url) return presets[0]?.id ?? "deepseek";
  for (const item of presets) {
    if (item.custom) continue;
    const presetUrl = item.base_url.replace(/\/+$/, "").toLowerCase();
    const urlMatch =
      url &&
      (url === presetUrl || (item.id === "deepseek" && url === `${presetUrl}/v1`));
    if (urlMatch && (!p || p === item.provider || (item.id === "anthropic" && p === "claude"))) {
      return item.id;
    }
  }
  return "custom";
}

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
  const english = useLocale() === "en";
  const [config, setConfig] = useState<ModelSettings>();
  const [presets, setPresets] = useState<ProviderPresetOption[]>(DEFAULT_PRESETS);
  const [selectedPresetId, setSelectedPresetId] = useState<string>("deepseek");
  const [provider, setProvider] = useState("deepseek");
  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com");
  const [model, setModel] = useState("deepseek-chat");
  const [key, setKey] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [billingHighlight, setBillingHighlight] = useState(false);

  const [dailyBudget, setDailyBudget] = useState("10");
  const [billingMode, setBillingMode] = useState<BillingMode>("metered");
  const [inputPrice, setInputPrice] = useState("");
  const [outputPrice, setOutputPrice] = useState("");
  const [billingDirty, setBillingDirty] = useState(false);

  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const [error, setError] = useState<ErrorLike>(null);
  const [statusNotice, setStatusNotice] = useState("");
  const [testReceipt, setTestReceipt] = useState<LlmTestReceipt | null>(null);

  const loadSeqRef = useRef(0);
  const mountedRef = useRef(true);
  const resettingRef = useRef(false);
  const testButtonRef = useRef<HTMLButtonElement>(null);
  const billingSectionRef = useRef<HTMLDivElement>(null);
  const focusedForQueryRef = useRef(false);

  const applyServerConfig = useCallback((value: ModelSettings) => {
    const nextPresets = value.presets && value.presets.length > 0 ? value.presets : DEFAULT_PRESETS;
    setConfig(value);
    setPresets(nextPresets);
    const hasExisting = Boolean(value.provider || value.base_url || value.model);
    const detectedId =
      value.preset_id && nextPresets.some((p) => p.id === value.preset_id)
        ? value.preset_id
        : inferPresetId(nextPresets, value.provider, value.base_url);
    const presetObj = nextPresets.find((p) => p.id === detectedId) ?? nextPresets[0];
    setSelectedPresetId(detectedId);
    if (hasExisting) {
      setProvider(value.provider ?? presetObj?.provider ?? "");
      setBaseUrl(value.base_url ?? presetObj?.base_url ?? "");
      setModel(value.model ?? presetObj?.default_model ?? "");
    } else if (presetObj) {
      setProvider(presetObj.provider);
      setBaseUrl(presetObj.base_url);
      setModel(presetObj.default_model);
    }
    if (detectedId === "custom" && hasExisting) {
      setAdvancedOpen(true);
    }
    if (value.billing) {
      setDailyBudget(value.billing.daily_budget_cny || "10");
      setBillingMode(value.billing.billing_mode === "token_only" ? "token_only" : "metered");
      setInputPrice(value.billing.price_source === "ui" ? (value.billing.input_cny_per_million ?? "") : "");
      setOutputPrice(value.billing.price_source === "ui" ? (value.billing.output_cny_per_million ?? "") : "");
    }
    setBillingDirty(false);
  }, []);

  const loadConfig = useCallback(
    async (signal?: AbortSignal): Promise<boolean> => {
      const seq = ++loadSeqRef.current;
      try {
        const value = await api.get<ModelSettings>("/settings/llm", signal);
        if (!mountedRef.current || seq !== loadSeqRef.current || signal?.aborted) return false;
        applyServerConfig(value);
        setError(null);
        return true;
      } catch (reason) {
        if (!mountedRef.current || seq !== loadSeqRef.current || signal?.aborted) return false;
        setError(normalizeError(reason));
        return false;
      }
    },
    [applyServerConfig],
  );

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

  const activePreset = presets.find((p) => p.id === selectedPresetId) ?? presets[0];
  const matchedPresetModel = activePreset?.models.find((m) => m.id === model.trim());
  const normalizedBaseUrl = baseUrl.trim().replace(/\/+$/, "");
  const savedBaseUrl = (config?.base_url ?? "").trim().replace(/\/+$/, "");
  const endpointChanged =
    Boolean(config?.api_key_set) &&
    ((config?.provider ?? "").trim() !== provider.trim() || savedBaseUrl !== normalizedBaseUrl);

  const effectivePriceSource: PriceSource = (() => {
    if (billingMode === "token_only") return "ui";
    if (inputPrice.trim() && outputPrice.trim()) return "ui";
    if (matchedPresetModel && !activePreset?.custom) return "preset";
    if (
      config?.billing &&
      config.billing.price_source === "env" &&
      (config.provider ?? "") === provider.trim() &&
      savedBaseUrl === normalizedBaseUrl &&
      (config.model ?? "") === model.trim()
    ) {
      return "env";
    }
    if (
      config?.billing &&
      config.billing.price_source === "ui" &&
      !billingDirty &&
      (config.provider ?? "") === provider.trim() &&
      savedBaseUrl === normalizedBaseUrl &&
      (config.model ?? "") === model.trim()
    ) {
      return "ui";
    }
    return "missing";
  })();

  function buildBillingPayload(): LlmBillingPayload | undefined {
    if (!billingDirty) return undefined;
    const payload: LlmBillingPayload = {};
    if (dailyBudget.trim()) payload.daily_budget_cny = dailyBudget.trim();
    if (billingMode === "token_only") {
      payload.billing_mode = "token_only";
      return payload;
    }
    payload.billing_mode = "metered";
    if (inputPrice.trim() || outputPrice.trim()) {
      payload.input_cny_per_million = inputPrice.trim();
      payload.output_cny_per_million = outputPrice.trim();
    } else if (config?.billing?.price_source === "ui") {
      payload.clear_model_override = true;
    }
    return payload;
  }

  function selectPreset(preset: ProviderPresetOption) {
    setSelectedPresetId(preset.id);
    setError(null);
    setTestReceipt(null);
    setStatusNotice("");
    setBillingHighlight(false);
    if (preset.custom) {
      setAdvancedOpen(true);
      if (presets.some((p) => !p.custom && p.provider === provider)) {
        setProvider("custom");
        setBaseUrl("");
        setModel("");
      }
      return;
    }
    setProvider(preset.provider);
    setBaseUrl(preset.base_url);
    setModel(preset.default_model);
    setBillingMode("metered");
    setInputPrice("");
    setOutputPrice("");
    setBillingDirty(false);
  }

  function handleErrorAction(action: ErrorAction) {
    if (action.type === "open_billing_config") {
      setAdvancedOpen(true);
      setBillingHighlight(true);
      billingSectionRef.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
    }
  }

  function validateRequiredFields(): boolean {
    if (!provider.trim() || !baseUrl.trim() || !model.trim()) {
      setAdvancedOpen(true);
      setError(
        label(
          "请完整填写服务商、接口地址和模型名称。",
          "Please fill in provider, API base URL, and model name.",
        ),
      );
      return false;
    }
    return true;
  }

  async function saveOnly(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    if (!validateRequiredFields()) return;
    const fields: LlmUpdatePayload = {
      provider: provider.trim(),
      base_url: baseUrl.trim(),
      model: model.trim(),
    };
    if (key.trim()) fields.api_key = key.trim();
    const billingPayload = buildBillingPayload();
    if (billingPayload) fields.billing = billingPayload;
    setBusy(true);
    setError(null);
    setStatusNotice("");
    setTestReceipt(null);
    try {
      const value = await api.put<ModelSettings>("/settings/llm", fields);
      if (!mountedRef.current) return;
      applyServerConfig(value);
      setKey("");
      setStatusNotice(label("已保存", "Saved"));
      window.dispatchEvent(new Event("interview-context-changed"));
    } catch (reason) {
      if (mountedRef.current) setError(normalizeError(reason));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }

  async function runConnectivityTest(saveOnSuccess: boolean) {
    if (!validateRequiredFields()) return;
    setTesting(true);
    setError(null);
    setStatusNotice("");
    setTestReceipt(null);
    const payload: Partial<LlmUpdatePayload> & { save_on_success?: boolean } = {};
    if (provider.trim()) payload.provider = provider.trim();
    if (baseUrl.trim()) payload.base_url = baseUrl.trim();
    if (model.trim()) payload.model = model.trim();
    if (key.trim()) payload.api_key = key.trim();
    if (saveOnSuccess) payload.save_on_success = true;
    const billingPayload = buildBillingPayload();
    if (billingPayload) payload.billing = billingPayload;
    try {
      const result = await api.post<LlmTestApiResponse>("/settings/llm/test", payload);
      if (!mountedRef.current) return;
      if (result && result.ok) {
        const wasSaved = Boolean(result.saved);
        if (result.config) {
          applyServerConfig(result.config);
          setKey("");
          window.dispatchEvent(new Event("interview-context-changed"));
        } else if (wasSaved) {
          setKey("");
          window.dispatchEvent(new Event("interview-context-changed"));
          await loadConfig();
        }
        setTestReceipt({
          ok: true,
          saved: wasSaved,
          latencyMs: typeof result.latency_ms === "number" ? result.latency_ms : null,
          model: result.model ?? (model.trim() || config?.model || null),
        });
      } else {
        const structured = result?.error_detail
          ? normalizeError(result.error_detail)
          : normalizeError(
              result?.error ||
                label(
                  "连通性测试未通过，请检查接口地址、模型名称和密钥。",
                  "Connectivity test failed. Check base URL, model name, and API key.",
                ),
            );
        setTestReceipt({ ok: false, error: structured });
      }
    } catch (reason) {
      if (!mountedRef.current) return;
      setTestReceipt({
        ok: false,
        error: normalizeError(
          reason,
          label("连通性测试请求失败，请稍后重试。", "Connectivity test request failed."),
        ),
      });
    } finally {
      if (mountedRef.current) setTesting(false);
    }
  }

  async function confirmReset() {
    if (resettingRef.current) return;
    resettingRef.current = true;
    setResetting(true);
    setError(null);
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
        setError(normalizeError(reason));
      }
    } finally {
      resettingRef.current = false;
      if (mountedRef.current) setResetting(false);
    }
  }

  const priceSummaryText = (() => {
    if (billingMode === "token_only") {
      return label("仅统计 token（不设金额上限）", "Token-only mode (no cost cap)");
    }
    if (inputPrice.trim() && outputPrice.trim()) {
      return label(
        `自定义单价 ¥${inputPrice.trim()}/¥${outputPrice.trim()} 每百万 token`,
        `Custom ¥${inputPrice.trim()}/¥${outputPrice.trim()} per 1M tokens`,
      );
    }
    if (matchedPresetModel) {
      return label(
        `内置参考价 ¥${matchedPresetModel.input_cny_per_million}/¥${matchedPresetModel.output_cny_per_million} 每百万 token`,
        `Built-in ref ¥${matchedPresetModel.input_cny_per_million}/¥${matchedPresetModel.output_cny_per_million} / 1M`,
      );
    }
    if (effectivePriceSource === "env") {
      return label("使用环境变量单价", "Using environment price table");
    }
    return label(
      "未配置单价 · 自动仅统计 token（可随时补充单价开启金额预算）",
      "Unpriced · auto token-only (add prices anytime to enable cost cap)",
    );
  })();

  const modelSelectValue = matchedPresetModel ? matchedPresetModel.id : "__custom__";

  return (
    <SettingsCard
      title={label("模型", "Model")}
      detail={label(
        "选择服务商并粘贴 API 密钥即可一键测通并连接，高级参数默认折叠。",
        "Choose a provider, paste your API key, and connect in one step. Advanced parameters stay folded.",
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
            "已通过快捷命令定位至模型连接设置。",
            "Focused on LLM connection setup from command palette.",
          )}
        </p>
      )}
      <ErrorNotice error={error} onAction={handleErrorAction} />
      {!config ? (
        !error && <p role="status">{label("正在读取模型配置…", "Loading model configuration…")}</p>
      ) : (
        <form className="ia-settings-form" onSubmit={saveOnly}>
          <div className="ia-form-status-row">
            <span className="ia-form-status" data-configured={config.active ? "true" : "false"}>
              {config.active
                ? label("模型已配置", "Model configured")
                : label("模型待配置", "Model setup required")}
            </span>
            {config.billing && (
              <span className="ia-billing-usage-pill cp-tabular">
                {label(
                  `今日已用 ¥${config.billing.spent_today_cny.toFixed(2)} / 日预算 ¥${config.billing.daily_budget_cny}`,
                  `Spent ¥${config.billing.spent_today_cny.toFixed(2)} / ¥${config.billing.daily_budget_cny} daily`,
                )}
              </span>
            )}
          </div>

          <div
            className="ia-provider-grid"
            role="group"
            aria-label={label("选择模型服务商", "Select model provider")}
          >
            {presets.map((preset) => {
              const selected = preset.id === selectedPresetId;
              return (
                <button
                  key={preset.id}
                  type="button"
                  aria-pressed={selected}
                  disabled={anyBusy}
                  data-testid={`provider-card-${preset.id}`}
                  className={`ia-provider-card${selected ? " is-selected" : ""}`}
                  onClick={() => selectPreset(preset)}
                >
                  <span className="ia-provider-card-name">
                    {english ? preset.name_en : preset.name}
                  </span>
                  <span className="ia-provider-card-sub">
                    {preset.custom
                      ? label("中转 / 本地服务", "Relay / Local")
                      : preset.default_model}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="ia-llm-preset-bar">
            <span className="ia-llm-preset-model cp-tabular">
              {model.trim() || label("待填写模型名称", "Model name required")}
            </span>
            <span
              className="ia-llm-preset-price"
              data-missing={effectivePriceSource === "missing" ? "true" : "false"}
            >
              {priceSummaryText}
            </span>
            <button
              type="button"
              className="ia-advanced-toggle"
              data-testid="llm-advanced-toggle"
              aria-expanded={advancedOpen}
              onClick={() => setAdvancedOpen((prev) => !prev)}
            >
              <span>{label("高级设置", "Advanced settings")}</span>
              <Icon name="chevron" size={14} className={advancedOpen ? "is-rotated" : undefined} />
            </button>
          </div>

          <label className="ia-key-field">
            <span className="ia-key-field-head">
              <span>{label("API 密钥", "API key")}</span>
              {activePreset?.docs_url ? (
                <a
                  href={activePreset.docs_url}
                  target="_blank"
                  rel="noreferrer"
                  className="ia-key-docs-link"
                >
                  {label("获取密钥 ↗", "Get API key ↗")}
                </a>
              ) : null}
            </span>
            <div className="ia-key-input-wrap">
              <input
                type={showKey ? "text" : "password"}
                autoComplete="off"
                value={key}
                disabled={anyBusy}
                onChange={(event) => {
                  setKey(event.target.value);
                  setTestReceipt(null);
                  setStatusNotice("");
                }}
                required={!config.api_key_set || endpointChanged}
                placeholder={
                  config.api_key_set && !endpointChanged
                    ? label("已配置，留空保留当前密钥", "Configured. Leave blank to keep it.")
                    : (activePreset?.key_placeholder || "sk-...")
                }
              />
              <button
                type="button"
                className="ia-key-visibility-btn"
                disabled={anyBusy}
                onClick={() => setShowKey((prev) => !prev)}
              >
                {showKey ? label("隐藏", "Hide") : label("显示", "Show")}
              </button>
            </div>
            {endpointChanged && !key.trim() && (
              <small className="ia-key-hint">
                {label(
                  "切换服务商或接口地址后，需要填写新端点对应的 API 密钥。",
                  "Switching provider or base URL requires entering the API key for the new endpoint.",
                )}
              </small>
            )}
          </label>

          {advancedOpen && (
            <div className="ia-advanced-panel" data-testid="llm-advanced-panel">
              {activePreset && !activePreset.custom && activePreset.models.length > 0 && (
                <label>
                  {label("推荐模型", "Preset model")}
                  <select
                    value={modelSelectValue}
                    disabled={anyBusy}
                    onChange={(event) => {
                      const chosen = event.target.value;
                      if (chosen !== "__custom__") {
                        setModel(chosen);
                        setInputPrice("");
                        setOutputPrice("");
                        setBillingMode("metered");
                        setBillingDirty(false);
                        setTestReceipt(null);
                        setStatusNotice("");
                      }
                    }}
                  >
                    {activePreset.models.map((item) => (
                      <option key={item.id} value={item.id}>
                        {`${item.label} (¥${item.input_cny_per_million} / ¥${item.output_cny_per_million})`}
                      </option>
                    ))}
                    <option value="__custom__">
                      {label("自定义模型名称…", "Custom model name…")}
                    </option>
                  </select>
                </label>
              )}

              <div className="ia-advanced-grid">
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
                    placeholder={activePreset?.default_model || "e.g. deepseek-chat"}
                    required
                  />
                </label>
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
              </div>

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
                  placeholder="https://api.example.com/v1"
                  required
                />
              </label>

              <div
                ref={billingSectionRef}
                className={`ia-billing-box${billingHighlight ? " is-highlighted" : ""}`}
                data-testid="llm-billing-section"
              >
                <div className="ia-billing-box-head">
                  <strong>{label("计费与每日预算", "Billing & daily budget")}</strong>
                  <span className="ia-billing-source-chip">
                    {effectivePriceSource === "preset"
                      ? label("内置参考价", "Built-in ref")
                      : effectivePriceSource === "ui"
                        ? label("UI 已自定义", "Custom in UI")
                        : effectivePriceSource === "env"
                          ? label("环境变量", "Env override")
                          : label("自动仅统计 Token", "Auto token-only")}
                  </span>
                </div>

                <div className="ia-billing-toggle-row">
                  <div className="ia-billing-toggle-copy">
                    <label htmlFor="ia-llm-token-only">
                      {label("仅统计 token，不设金额上限", "Track tokens only (no cost cap)")}
                    </label>
                    <small>
                      {label(
                        "适用于中转站、免费额度或未收录的新模型；费用页将诚实显示“费用未知”。",
                        "For relays, free tiers, or unlisted models; cost views will honestly show unknown cost.",
                      )}
                    </small>
                  </div>
                  <HardwareToggle
                    id="ia-llm-token-only"
                    checked={billingMode === "token_only"}
                    onChange={(next) => {
                      setBillingMode(next ? "token_only" : "metered");
                      setBillingDirty(true);
                      setTestReceipt(null);
                      setStatusNotice("");
                    }}
                    label={label("仅统计 token，不设金额上限", "Track tokens only (no cost cap)")}
                  />
                </div>

                {billingMode === "metered" && (
                  <div className="ia-billing-grid">
                    <label>
                      {label("每日预算上限（元）", "Daily budget (CNY)")}
                      <input
                        type="text"
                        inputMode="decimal"
                        value={dailyBudget}
                        disabled={anyBusy}
                        onChange={(event) => {
                          setDailyBudget(event.target.value);
                          setBillingDirty(true);
                          setStatusNotice("");
                        }}
                        placeholder="10"
                      />
                    </label>
                    <label>
                      {label("输入单价（元/百万 token）", "Input price (CNY / 1M)")}
                      <input
                        type="text"
                        inputMode="decimal"
                        value={inputPrice}
                        disabled={anyBusy}
                        onChange={(event) => {
                          setInputPrice(event.target.value);
                          setBillingDirty(true);
                          setStatusNotice("");
                        }}
                        placeholder={
                          matchedPresetModel
                            ? `${matchedPresetModel.input_cny_per_million} (${label("参考价", "ref")})`
                            : "2"
                        }
                      />
                    </label>
                    <label>
                      {label("输出单价（元/百万 token）", "Output price (CNY / 1M)")}
                      <input
                        type="text"
                        inputMode="decimal"
                        value={outputPrice}
                        disabled={anyBusy}
                        onChange={(event) => {
                          setOutputPrice(event.target.value);
                          setBillingDirty(true);
                          setStatusNotice("");
                        }}
                        placeholder={
                          matchedPresetModel
                            ? `${matchedPresetModel.output_cny_per_million} (${label("参考价", "ref")})`
                            : "8"
                        }
                      />
                    </label>
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="ia-settings-actions" data-highlight={highlightTest ? "true" : undefined}>
            <button
              ref={testButtonRef}
              type="button"
              data-testid="llm-test-btn"
              className="cp-btn cp-btn--primary cp-btn--md"
              disabled={anyBusy}
              onClick={() => void runConnectivityTest(true)}
            >
              <span className="cp-btn-icon" aria-hidden="true">
                <Icon name="sparkles" size={15} />
              </span>
              <span>
                {testing
                  ? label("正在测试并连接…", "Testing & connecting…")
                  : label("测试并连接", "Test & connect")}
              </span>
            </button>
            <TactileButton type="submit" variant="secondary" disabled={anyBusy}>
              {label("仅保存", "Save only")}
            </TactileButton>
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
                  {testReceipt.saved
                    ? label("已连接并保存", "Connected & saved")
                    : label("连接正常", "Connection verified")}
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
              <ErrorNotice
                error={testReceipt.error}
                onAction={handleErrorAction}
                onRetry={() => void runConnectivityTest(true)}
              />
            ))}
        </form>
      )}
      <ConfirmDialog
        open={resetOpen}
        title={label("恢复环境变量默认配置？", "Reset to environment defaults?")}
        description={label(
          "将清除数据库中保存的模型覆盖与自定义计费配置，并立即回退到环境变量中的默认模型连接。",
          "This clears the database model and billing overrides and falls back to the environment configuration immediately.",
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

const ASR_PRESETS = [
  {
    id: "siliconflow",
    zh: "硅基流动 · SenseVoiceSmall（推荐）",
    en: "SiliconFlow · SenseVoiceSmall (Recommended)",
    provider: "siliconflow",
    base_url: "https://api.siliconflow.cn/v1/audio/transcriptions",
    model: "FunAudioLLM/SenseVoiceSmall",
    key_placeholder: "sk-...",
  },
  {
    id: "openai",
    zh: "OpenAI Whisper",
    en: "OpenAI Whisper",
    provider: "openai",
    base_url: "https://api.openai.com/v1/audio/transcriptions",
    model: "whisper-1",
    key_placeholder: "sk-proj-...",
  },
  {
    id: "custom",
    zh: "自定义 OpenAI 兼容 ASR",
    en: "Custom OpenAI-Compatible ASR",
    provider: "custom",
    base_url: "",
    model: "",
    key_placeholder: "API Key",
  },
] as const;

function CloudAsrForm({ label, defaultOpen = false }: { label: Label; defaultOpen?: boolean }) {
  const [config, setConfig] = useState<AsrSettingsData | null>(null);
  const [expanded, setExpanded] = useState<boolean>(defaultOpen);
  const [presetId, setPresetId] = useState<string>("siliconflow");
  const [provider, setProvider] = useState<string>("siliconflow");
  const [baseUrl, setBaseUrl] = useState<string>("https://api.siliconflow.cn/v1/audio/transcriptions");
  const [model, setModel] = useState<string>("FunAudioLLM/SenseVoiceSmall");
  const [apiKey, setApiKey] = useState<string>("");
  const [loaded, setLoaded] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);
  const [testing, setTesting] = useState<boolean>(false);
  const [message, setMessage] = useState<string>("");
  const [testResult, setTestResult] = useState<AsrTestResult | null>(null);
  const [error, setError] = useState<ErrorLike>(null);
  const mountedRef = useRef(true);

  const hydrate = useCallback((data: AsrSettingsData) => {
    setConfig(data);
    const p = (data.provider || "siliconflow").toLowerCase();
    const matched = ASR_PRESETS.find((item) => item.id === p);
    setPresetId(matched ? matched.id : "custom");
    setProvider(data.provider || "siliconflow");
    setBaseUrl(data.base_url || "https://api.siliconflow.cn/v1/audio/transcriptions");
    setModel(data.model || "FunAudioLLM/SenseVoiceSmall");
    setApiKey("");
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    const controller = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    void api
      .get<AsrSettingsData>("/settings/asr", controller?.signal)
      .then((data) => {
        if (!mountedRef.current) return;
        hydrate(data);
        setLoaded(true);
      })
      .catch(() => {
        if (mountedRef.current && !controller?.signal.aborted) {
          setLoaded(true);
        }
      });
    return () => {
      mountedRef.current = false;
      controller?.abort();
    };
  }, [hydrate]);

  function selectPreset(id: string) {
    setPresetId(id);
    const found = ASR_PRESETS.find((item) => item.id === id);
    if (!found) return;
    setProvider(found.provider);
    if (found.id !== "custom") {
      setBaseUrl(found.base_url);
      setModel(found.model);
    }
    setMessage("");
    setTestResult(null);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage("");
    setTestResult(null);
    try {
      const payload: Record<string, string> = {
        provider: provider.trim() || "siliconflow",
        base_url: baseUrl.trim(),
        model: model.trim(),
      };
      if (apiKey.trim()) payload.api_key = apiKey.trim();
      const updated = await api.put<AsrSettingsData>("/settings/asr", payload);
      if (!mountedRef.current) return;
      hydrate(updated);
      setMessage(label("云端语音转写配置已加密保存", "Cloud ASR settings encrypted and saved"));
    } catch (reason) {
      if (mountedRef.current) setError(normalizeError(reason));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }

  async function runTest() {
    setTesting(true);
    setError(null);
    setMessage("");
    setTestResult(null);
    try {
      const payload: Record<string, string> = {
        provider: provider.trim() || "siliconflow",
        base_url: baseUrl.trim(),
        model: model.trim(),
      };
      if (apiKey.trim()) payload.api_key = apiKey.trim();
      const res = await api.post<AsrTestResult>("/settings/asr/test", payload);
      if (!mountedRef.current) return;
      setTestResult(res);
      if (res.config) hydrate(res.config);
    } catch (reason) {
      if (mountedRef.current) setError(normalizeError(reason));
    } finally {
      if (mountedRef.current) setTesting(false);
    }
  }

  async function resetToDefault() {
    setBusy(true);
    setError(null);
    setMessage("");
    setTestResult(null);
    try {
      const res = await api.del<AsrSettingsData>("/settings/asr");
      if (!mountedRef.current) return;
      hydrate(res);
      setMessage(label("已清除当前工作区 ASR 覆盖并恢复默认", "Cleared workspace ASR override"));
    } catch (reason) {
      if (mountedRef.current) setError(normalizeError(reason));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }

  return (
    <SettingsCard
      title={label("云端语音转写 (Cloud ASR)", "Cloud Speech-to-Text (ASR)")}
      icon="audio"
      sectionId="asr"
      detail={label(
        "按住说话将音频发往云端 ASR 转写为文字（默认硅基流动 SenseVoiceSmall，不下载本地离线模型；密钥采用 AES-GCM 加密落库）。",
        "Hold-to-talk audio transcribes via Cloud ASR (defaults to SiliconFlow SenseVoiceSmall, zero local model downloads; keys are AES-GCM encrypted).",
      )}
      actions={
        <TactileButton
          variant="secondary"
          size="sm"
          onClick={() => setExpanded((cur) => !cur)}
        >
          {expanded ? label("收起配置", "Hide config") : label("配置云端 ASR", "Configure ASR")}
        </TactileButton>
      }
    >
      <ErrorNotice error={error} />
      <div className="ia-settings-inline-meta">
        <span className="ia-diag-pill" data-status={config?.active ? "pass" : "partial"}>
          <span className="ia-diag-pill-label">{label("状态", "Status")}</span>
          <strong>
            {config?.active
              ? label(`已就绪 (${config.model})`, `Ready (${config.model})`)
              : label("未配置 API Key（可使用浏览器语音兜底）", "API Key missing (browser fallback available)")}
          </strong>
        </span>
      </div>
      {loaded && expanded && (
        <form className="ia-settings-form" onSubmit={(e) => void save(e)} data-testid="asr-settings-form">
          <div className="ia-settings-actions" role="group" aria-label={label("云端 ASR 服务预设", "Cloud ASR preset")}>
            {ASR_PRESETS.map((item) => (
              <TactileButton
                key={item.id}
                variant={presetId === item.id ? "primary" : "secondary"}
                size="sm"
                disabled={busy || testing}
                onClick={() => selectPreset(item.id)}
              >
                {label(item.zh, item.en)}
              </TactileButton>
            ))}
          </div>

          <label>
            {label("接口地址 (Transcriptions Endpoint)", "Endpoint URL")}
            <input
              type="url"
              value={baseUrl}
              onChange={(event) => setBaseUrl(event.target.value)}
              placeholder="https://api.siliconflow.cn/v1/audio/transcriptions"
              required
              disabled={busy || testing}
            />
          </label>

          <label>
            {label("转写模型", "Model")}
            <input
              value={model}
              onChange={(event) => setModel(event.target.value)}
              placeholder="FunAudioLLM/SenseVoiceSmall"
              required
              disabled={busy || testing}
            />
          </label>

          <label>
            {label(
              config?.api_key_set ? "API Key（已加密保存，留空表示保持不变）" : "API Key（必填，支持免费额度）",
              config?.api_key_set ? "API Key (encrypted — leave blank to keep)" : "API Key",
            )}
            <input
              type="password"
              autoComplete="off"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder={
                config?.api_key_set
                  ? label("••••••••（已配置，输入新 Key 可覆盖）", "•••••••• (saved; enter new key to replace)")
                  : "sk-..."
              }
              disabled={busy || testing}
            />
          </label>

          <div className="ia-settings-actions">
            <TactileButton type="submit" variant="primary" disabled={busy || testing}>
              {busy ? label("保存中…", "Saving…") : label("保存 ASR 配置", "Save ASR config")}
            </TactileButton>
            <TactileButton
              variant="secondary"
              disabled={busy || testing}
              onClick={() => void runTest()}
            >
              {testing ? label("探测中…", "Testing…") : label("测试连通性", "Test connectivity")}
            </TactileButton>
            {config?.source === "db" && (
              <TactileButton
                variant="ghost"
                disabled={busy || testing}
                onClick={() => void resetToDefault()}
              >
                {label("恢复默认", "Reset")}
              </TactileButton>
            )}
          </div>

          {message && (
            <p role="status" className="ia-settings-inline-status">
              {message}
            </p>
          )}
          {testResult && (
            <p
              role="status"
              className="ia-settings-inline-status"
              data-testid="asr-test-receipt"
            >
              {testResult.ok
                ? label(
                    `连通性正常 · ${testResult.model ?? model}${testResult.latency_ms != null ? ` · ${testResult.latency_ms}ms` : ""}`,
                    `Connected · ${testResult.model ?? model}${testResult.latency_ms != null ? ` · ${testResult.latency_ms}ms` : ""}`,
                  )
                : label(
                    `探测失败：${testResult.error || testResult.code || "请检查 API Key 或地址"}`,
                    `Test failed: ${testResult.error || testResult.code || "Check API key or URL"}`,
                  )}
            </p>
          )}
        </form>
      )}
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
  const [error, setError] = useState<ErrorLike>(null);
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
        if (mountedRef.current && !controller?.signal.aborted) setError(normalizeError(reason));
      });
    return () => {
      mountedRef.current = false;
      controller?.abort();
    };
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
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
      if (mountedRef.current) setError(normalizeError(reason));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }

  async function exportData() {
    setBusy(true);
    setError(null);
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
      if (mountedRef.current) setError(normalizeError(reason));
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
      <ErrorNotice error={error} />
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
  const { isOwner } = useWorkspaceSession();
  const [searchParams] = useSearchParams();
  const highlightLlmTest =
    searchParams.get("testLlm") === "1" || searchParams.get("focus") === "llm";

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
      {isOwner && <ModelForm label={label} highlightTest={highlightLlmTest} />}
      {isOwner && (
        <CloudAsrForm
          label={label}
          defaultOpen={
            searchParams.get("focus") === "asr" ||
            (typeof window !== "undefined" && window.location?.hash === "#asr")
          }
        />
      )}
      <AccountSecuritySection />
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
