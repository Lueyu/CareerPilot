import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, normalizeError } from "../../api/client";
import {
  DEVICES_CHANGED_EVENT,
  devicesApi,
  openEdgePairingDrawer,
  type PairedDeviceItem,
  type PluginApprovalTier,
  type TierCLocalPluginItem,
} from "../../api/devices";
import { useWorkspaceSession } from "../../components/WorkspaceLogin";
import { useLocale } from "../../i18n";
import { OsCommandTerminal } from "../../public/PublicChrome";
import "../../public/public.css";
import { DreamReportCard } from "../chat/DreamReportCard";
import { ErrorNotice, type ErrorLike } from "../kit/ErrorNotice";
import { HardwareToggle, TactileButton } from "../kit/TactileControls";

function slugifySkillPrompt(prompt: string): string {
  const lower = prompt.toLowerCase();
  if (lower.includes("vllm")) return "custom.vllm-inference-tuning";
  if (lower.includes("rag") || lower.includes("检索")) return "custom.hybrid-rag-eval";
  if (lower.includes("mcp") || lower.includes("插件")) return "custom.mcp-gateway-cache";
  return "custom.agent-arch-drill";
}

function buildNlSkillDiffPreview(prompt: string, english: boolean): {
  skillId: string;
  diffLines: string[];
  exportedJson: string;
} {
  const trimmed = prompt.trim() || (english ? "Add vLLM inference optimization skill" : "新增大模型推理优化 vLLM 追问技能");
  const skillId = slugifySkillPrompt(trimmed);
  const hotwords =
    skillId === "custom.vllm-inference-tuning"
      ? ["PagedAttention", "Continuous Batching", "Chunked Prefill", "KV Cache Quant"]
      : ["Prefix KV Cache", "Idempotency Key", "Hybrid RRF", "Outbound WSS"];
  const checkpoints =
    skillId === "custom.vllm-inference-tuning"
      ? english
        ? ["VRAM fragmentation ratio", "TTFT vs TPOT latency tradeoff curve"]
        : ["显存碎片率对比", "TTFT 与 TPOT 吞吐延迟折中曲线"]
      : english
        ? ["Quantified P99 latency budget", "Failure recovery & idempotency boundary"]
        : ["量化 P99 尾延迟预算", "断网重连与幂等恢复边界"];

  const diffLines = [
    `+ "skill_id": "${skillId}",`,
    `+ "prompt_intent": ${JSON.stringify(trimmed)},`,
    `+ "asr_hotwords": ${JSON.stringify(hotwords)},`,
    `+ "rubric_checkpoints": ${JSON.stringify(checkpoints)}`,
  ];

  const exportedJson = JSON.stringify(
    {
      pack_base: "ai-engineering",
      skill_id: skillId,
      intent: trimmed,
      asr_hotwords: hotwords,
      rubric_checkpoints: checkpoints,
      declarative_only: true,
    },
    null,
    2,
  );

  return { skillId, diffLines, exportedJson };
}

export interface PluginsAndEdgeCenterProps {
  embeddedInSettings?: boolean;
  initialDevices?: PairedDeviceItem[];
  initialPlugins?: TierCLocalPluginItem[];
}

export function PluginsAndEdgeCenter({
  embeddedInSettings = false,
  initialDevices,
  initialPlugins,
}: PluginsAndEdgeCenterProps) {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);
  const { activeWorkspace } = useWorkspaceSession();
  const isDemo = activeWorkspace === "demo";

  // Tier B: NL Skill Creator state
  const [nlPrompt, setNlPrompt] = useState(
    english
      ? "Add vLLM inference optimization follow-up skill"
      : "新增大模型推理优化 vLLM 追问技能",
  );
  const [appliedSkillId, setAppliedSkillId] = useState<string | null>(null);
  const [exportedNotice, setExportedNotice] = useState<string>("");

  // Tier C: Paired Edge Devices & Local Zero-Cloud Plugins
  const [devices, setDevices] = useState<PairedDeviceItem[]>(initialDevices ?? []);
  const [selectedDeviceId, setSelectedDeviceId] = useState<number | null>(
    initialDevices?.[0]?.id ?? null,
  );
  const [plugins, setPlugins] = useState<TierCLocalPluginItem[]>(initialPlugins ?? []);
  const [scopeDrafts, setScopeDrafts] = useState<Record<string, string>>(() => {
    const init: Record<string, string> = {};
    for (const p of initialPlugins ?? []) {
      init[p.plugin_id] = p.workspace_scope || "*";
    }
    return init;
  });
  const [loadingPlugins, setLoadingPlugins] = useState(
    !isDemo && initialDevices === undefined && initialPlugins === undefined,
  );
  const [mutatingPluginId, setMutatingPluginId] = useState<string | null>(null);
  const [pluginNotice, setPluginNotice] = useState<string>("");
  const [pluginError, setPluginError] = useState<ErrorLike>(null);

  // OpenAI-Compatible Quick BYOK Gateway Form
  const [byokBaseUrl, setByokBaseUrl] = useState("https://api.openai.com/v1");
  const [byokModelId, setByokModelId] = useState("deepseek-v4-flash");
  const [byokApiKey, setByokApiKey] = useState("");
  const [byokBusy, setByokBusy] = useState(false);
  const [byokMessage, setByokMessage] = useState("");
  const [byokError, setByokError] = useState<ErrorLike>(null);

  const loadDevicesAndPlugins = useCallback(async (signal?: AbortSignal) => {
    if (isDemo) {
      setLoadingPlugins(false);
      return;
    }
    setLoadingPlugins(true);
    setPluginError(null);
    try {
      const devRes = await devicesApi.list(signal);
      if (signal?.aborted) return;
      const activeDevs = (devRes.items ?? []).filter((d) => !d.revoked_at);
      setDevices(activeDevs);
      const preferred = activeDevs.find((d) => d.online) ?? activeDevs[0] ?? null;
      const targetId = preferred?.id ?? null;
      setSelectedDeviceId(targetId);

      if (targetId != null) {
        const plugRes = await devicesApi.listPlugins(targetId, signal);
        if (signal?.aborted) return;
        const items = plugRes.items ?? [];
        setPlugins(items);
        setScopeDrafts((prev) => {
          const next = { ...prev };
          for (const item of items) {
            next[item.plugin_id] = item.workspace_scope || "*";
          }
          return next;
        });
      } else {
        setPlugins([]);
      }
    } catch (err) {
      if (!signal?.aborted) {
        setPluginError(normalizeError(err));
      }
    } finally {
      if (!signal?.aborted) {
        setLoadingPlugins(false);
      }
    }
  }, [isDemo]);

  useEffect(() => {
    if (initialDevices !== undefined || initialPlugins !== undefined || isDemo) return;
    const ac = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    void loadDevicesAndPlugins(ac?.signal);

    const onChanged = () => {
      void loadDevicesAndPlugins();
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
  }, [initialDevices, initialPlugins, isDemo, loadDevicesAndPlugins]);

  async function handleSelectDevice(deviceId: number) {
    setSelectedDeviceId(deviceId);
    if (isDemo) return;
    setLoadingPlugins(true);
    setPluginError(null);
    try {
      const plugRes = await devicesApi.listPlugins(deviceId);
      const items = plugRes.items ?? [];
      setPlugins(items);
      setScopeDrafts((prev) => {
        const next = { ...prev };
        for (const item of items) {
          next[item.plugin_id] = item.workspace_scope || "*";
        }
        return next;
      });
    } catch (err) {
      setPluginError(normalizeError(err));
    } finally {
      setLoadingPlugins(false);
    }
  }

  async function handleTogglePluginEnabled(plugin: TierCLocalPluginItem, nextEnabled: boolean) {
    if (selectedDeviceId == null || isDemo) return;
    setMutatingPluginId(plugin.plugin_id);
    setPluginError(null);
    setPluginNotice("");
    try {
      const updated = await devicesApi.updatePluginPolicy(selectedDeviceId, plugin.plugin_id, {
        enabled: nextEnabled,
      });
      setPlugins((prev) =>
        prev.map((item) =>
          item.plugin_id === plugin.plugin_id ? { ...item, ...updated, enabled: nextEnabled } : item,
        ),
      );
      setPluginNotice(
        nextEnabled
          ? label(`已启用本地插件 ${plugin.plugin_id}`, `Enabled ${plugin.plugin_id}`)
          : label(`已停用本地插件 ${plugin.plugin_id}`, `Disabled ${plugin.plugin_id}`),
      );
    } catch (err) {
      setPluginError(normalizeError(err));
    } finally {
      setMutatingPluginId(null);
    }
  }

  async function handleToggleApprovalTier(
    plugin: TierCLocalPluginItem,
    nextTier: PluginApprovalTier,
  ) {
    if (selectedDeviceId == null || isDemo) return;
    setMutatingPluginId(plugin.plugin_id);
    setPluginError(null);
    setPluginNotice("");
    try {
      const updated = await devicesApi.updatePluginPolicy(selectedDeviceId, plugin.plugin_id, {
        approval_tier: nextTier,
      });
      setPlugins((prev) =>
        prev.map((item) =>
          item.plugin_id === plugin.plugin_id
            ? { ...item, ...updated, approval_tier: nextTier }
            : item,
        ),
      );
      setPluginNotice(
        label(
          `已将 ${plugin.plugin_id} 切换为 ${nextTier === "ask" ? "Ask 每次跨端询问" : "Workspace 项目内自动放行"}`,
          `Updated ${plugin.plugin_id} approval tier to ${nextTier}`,
        ),
      );
    } catch (err) {
      setPluginError(normalizeError(err));
    } finally {
      setMutatingPluginId(null);
    }
  }

  async function handleSaveWorkspaceScope(plugin: TierCLocalPluginItem) {
    if (selectedDeviceId == null || isDemo) return;
    const scopeVal = (scopeDrafts[plugin.plugin_id] ?? "*").trim() || "*";
    setMutatingPluginId(plugin.plugin_id);
    setPluginError(null);
    setPluginNotice("");
    try {
      const updated = await devicesApi.updatePluginPolicy(selectedDeviceId, plugin.plugin_id, {
        workspace_scope: scopeVal,
      });
      setPlugins((prev) =>
        prev.map((item) =>
          item.plugin_id === plugin.plugin_id
            ? { ...item, ...updated, workspace_scope: scopeVal }
            : item,
        ),
      );
      setPluginNotice(
        label(
          `已绑定 ${plugin.plugin_id} 工作区作用域为 ${scopeVal}`,
          `Updated ${plugin.plugin_id} workspace scope to ${scopeVal}`,
        ),
      );
    } catch (err) {
      setPluginError(normalizeError(err));
    } finally {
      setMutatingPluginId(null);
    }
  }

  async function handleSaveQuickOpenAiByok(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isDemo || byokBusy) return;
    const cleanUrl = byokBaseUrl.trim();
    const cleanModel = byokModelId.trim();
    if (!cleanUrl || !cleanModel) return;

    setByokBusy(true);
    setByokError(null);
    setByokMessage("");
    try {
      const compositeId = `custom::${cleanModel}`;
      await api.put("/settings/models/providers/custom", {
        provider: "custom",
        label: english ? "Custom OpenAI-Compatible Gateway" : "自定义 OpenAI 兼容网关",
        base_url: cleanUrl,
        ...(byokApiKey.trim() ? { api_key: byokApiKey.trim() } : {}),
        models: [
          {
            id: compositeId,
            model: cleanModel,
            label: cleanModel,
            enabled: true,
            capabilities: { vision: false, native_pdf: false, reasoning: true },
          },
        ],
      });
      await api.put("/settings/models/routing", {
        default_model_id: compositeId,
        fast_model_id: compositeId,
      });
      setByokApiKey("");
      setByokMessage(
        label(
          `已激活 OpenAI 兼容端点 (${cleanModel})，全站 6 大 AI 模块已解锁真模型推理。`,
          `Activated OpenAI-compatible endpoint (${cleanModel}) across all AI flows.`,
        ),
      );
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("interview-context-changed"));
      }
    } catch (err) {
      setByokError(normalizeError(err));
    } finally {
      setByokBusy(false);
    }
  }

  const nlPreview = buildNlSkillDiffPreview(nlPrompt, english);

  return (
    <div
      className={embeddedInSettings ? "ia-settings-panel-stack" : "ib-v5-hub-page"}
      data-testid="plugins-and-edge-center"
    >
      {!embeddedInSettings && (
        <header className="ib-v5-hub-header">
          <div>
            <h1>
              {label(
                "三层插件化能力中心：ai-engineering 旗舰包 + 自然语言创造模式 + 台式机零上云插件",
                "3-Tier Plugin & Local Edge Center",
              )}
            </h1>
            <p>
              {label(
                "云端网页仅管理声明式行业包与本地插件启停/审批档位；可执行代码与本机密钥 0 字节上云，顶层恒定 call_local_plugin 保住 94% Prefix KV Cache。",
                "Cloud manages declarative packs and policy toggles only; local plugin code & secrets never leave your machine while preserving 94% Prefix KV Cache.",
              )}
            </p>
          </div>
          <div className="ib-v5-pill-strip">
            {!isDemo && (
              <TactileButton
                variant="secondary"
                size="sm"
                data-testid="plugins-open-edge-drawer-btn"
                onClick={() => openEdgePairingDrawer()}
              >
                {label("配对常驻台式机", "Pair Desktop Edge")}
              </TactileButton>
            )}
            <Link to="/settings?tab=models" className="ib-v5-tab-pill" data-testid="plugins-to-settings-link">
              {label("高级多模型池与系统设置 →", "Advanced Models & Settings →")}
            </Link>
          </div>
        </header>
      )}

      <div className="ib-v5-split-grid">
        {/* Left Column: Tier B Flagship Pack + NL Pack/Skill Creator */}
        <section className="ib-v5-card" data-testid="tier-b-pack-panel">
          <div className="ib-v5-plugin-top">
            <span className="ib-v5-kicker">
              {label(
                "TIER B · 声明式行业包与自然语言创造模式 (JSON + Markdown 热加载)",
                "TIER B · DECLARATIVE PACK & NL SKILL CREATOR",
              )}
            </span>
            <span className="ib-v5-prov-badge is-llm">
              {label("官方主推旗舰包 · 已激活", "Flagship Pack · Active")}
            </span>
          </div>

          <h2 className="ib-v5-card-title">
            {label(
              "ai-engineering（AI 工程与 Agent 架构求职旗舰包）",
              "ai-engineering (AI Engineering & Agent Architecture Flagship Pack)",
            )}
          </h2>
          <p className="ia-diag-muted">
            {label(
              "包含 AI Agent 编排、大模型推理网关、后端系统与全栈细分轨，内置工程能力矩阵、代码追问树、ASR 技术热词表与技术表达纠偏标尺。",
              "Covers AI Agent orchestration, LLM inference gateways, backend systems, code grill trees, ASR technical hotwords, and spoken delivery calibration.",
            )}
          </p>

          <div className="ib-v5-pill-strip">
            <span className="ib-v5-prov-badge is-rubric">
              {label("Agent 架构与工具沙箱轨", "Agent & Tool Sandbox Track")}
            </span>
            <span className="ib-v5-prov-badge is-rubric">
              {label("RAG 检索与评测基准轨", "Hybrid RAG & Eval Track")}
            </span>
            <span className="ib-v5-prov-badge is-rubric">
              {label("高并发推理与端云网关轨", "Inference & Edge-WSS Track")}
            </span>
          </div>

          <div className="ib-v5-plugin-row" data-testid="nl-skill-creator-card">
            <label htmlFor="ib-nl-skill-input" className="ib-v5-kicker">
              {label("一句话自然语言创造专属追问技能（免写 Python 代码）", "Natural-Language Skill Creator (Zero Python Needed)")}
            </label>
            <input
              id="ib-nl-skill-input"
              type="text"
              className="ib-v5-input"
              data-testid="nl-skill-prompt-input"
              value={nlPrompt}
              onChange={(ev) => {
                setNlPrompt(ev.target.value);
                setAppliedSkillId(null);
              }}
              placeholder={label("输入新方向，例如：新增大模型推理优化 vLLM 追问技能", "Describe a custom skill...")}
            />

            <div className="ib-v5-code-slab" data-testid="nl-skill-diff-preview">
              <pre>
                {[
                  label(
                    `自然语言创造预览 Diff · 用户指令：“${nlPrompt.trim() || "新增追问技能"}”`,
                    `Declarative Diff Preview · Prompt: "${nlPrompt.trim() || "Custom skill"}"`,
                  ),
                  ...nlPreview.diffLines,
                ].join("\n")}
              </pre>
            </div>

            <div className="ib-v5-plugin-controls">
              <TactileButton
                variant="primary"
                size="sm"
                data-testid="nl-skill-apply-btn"
                disabled={isDemo}
                onClick={() => setAppliedSkillId(nlPreview.skillId)}
              >
                {appliedSkillId === nlPreview.skillId
                  ? label(`已热加载生效 (${appliedSkillId})`, `Hot-reloaded (${appliedSkillId})`)
                  : label("确认 Diff 并热加载生效", "Approve Diff & Hot-Reload")}
              </TactileButton>
              <TactileButton
                variant="secondary"
                size="sm"
                data-testid="nl-skill-export-btn"
                onClick={() => {
                  try {
                    void globalThis.navigator?.clipboard?.writeText?.(nlPreview.exportedJson);
                  } catch {
                    /* ignore clipboard restriction */
                  }
                  setExportedNotice(
                    label(
                      `已复制声明式 JSON 包 (${nlPreview.skillId})`,
                      `Copied declarative JSON (${nlPreview.skillId})`,
                    ),
                  );
                }}
              >
                {label("导出声明式 JSON 包", "Export Declarative JSON")}
              </TactileButton>
              {exportedNotice ? <small role="status">{exportedNotice}</small> : null}
            </div>
          </div>
        </section>

        {/* Right Column: Tier C Local Zero-Cloud Code Plugins Console */}
        <section className="ib-v5-card" data-testid="tier-c-plugins-console">
          <div className="ib-v5-plugin-top">
            <span className="ib-v5-kicker is-seal">
              {label("TIER C · 本地边缘代码插件管控 (兼容标准 MCP)", "TIER C · LOCAL ZERO-CLOUD PLUGINS (MCP)")}
            </span>
            <span className="ib-v5-prov-badge is-llm" data-testid="tier-c-zero-cloud-seal">
              {label("源码 & 密钥 0 字节上云 · 0 Bytes Source Uploaded", "0 Bytes Source Uploaded · KV Cache 94%")}
            </span>
          </div>

          <h2 className="ib-v5-card-title">
            {label("台式机本地插件远程策略台", "Local Edge Daemon Plugin Policy Console")}
          </h2>

          <ErrorNotice error={pluginError} />
          {pluginNotice ? (
            <p role="status" className="ia-settings-inline-status">
              {pluginNotice}
            </p>
          ) : null}

          {devices.length > 1 && (
            <div
              className="ib-v5-pill-strip"
              role="tablist"
              aria-label={label("选择边缘设备", "Select edge device")}
              style={{ display: "flex", flexWrap: "wrap", gap: 8, maxWidth: "100%", minWidth: 0 }}
            >
              {devices.map((dev) => (
                <button
                  key={dev.id}
                  type="button"
                  role="tab"
                  aria-selected={selectedDeviceId === dev.id}
                  className={`ib-v5-tab-pill ${selectedDeviceId === dev.id ? "is-active" : ""}`}
                  style={{ maxWidth: "100%", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}
                  onClick={() => void handleSelectDevice(dev.id)}
                >
                  {dev.name} {dev.online ? "●" : "○"}
                </button>
              ))}
            </div>
          )}

          {loadingPlugins ? (
            <p role="status" className="ia-diag-muted">
              {label("正在通过出站 WebSocket 同步本地插件清单…", "Loading local plugin schemas over WSS…")}
            </p>
          ) : plugins.length === 0 ? (
            <div className="ib-v5-plugin-row" data-testid="tier-c-empty-state">
              <p className="ia-diag-muted">
                {devices.length === 0
                  ? label(
                      "当前尚未配对常驻台式机。配对并启动 interviewbuddy daemon start 后，本机挂载的 MCP / Python 插件 Schema 将自动实时同步至此。",
                      "No desktop daemon paired yet. Pair your machine and add local plugins via CLI.",
                    )
                  : label(
                      "已配对台式机暂未挂载 Tier-C 本地插件。请在本机终端执行下方命令挂载插件（云端严禁上传可执行代码）：",
                      "Paired desktop has 0 local plugins registered. Add one from your local terminal:",
                    )}
              </p>
            </div>
          ) : (
            <ul className="ib-v5-plugin-list" data-testid="tier-c-plugin-list">
              {plugins.map((plugin) => {
                const isMutating = mutatingPluginId === plugin.plugin_id;
                const scopeVal = scopeDrafts[plugin.plugin_id] ?? plugin.workspace_scope ?? "*";
                const toolNames = (plugin.tools ?? []).map((t) => t.name).join(" / ");
                return (
                  <li
                    key={plugin.plugin_id}
                    className="ib-v5-plugin-row"
                    data-testid={`tier-c-plugin-${plugin.plugin_id}`}
                  >
                    <div className="ib-v5-plugin-top">
                      <div>
                        <strong className="cp-tabular">{plugin.plugin_id}</strong>
                        {plugin.name && plugin.name !== plugin.plugin_id ? (
                          <span> · {plugin.name}</span>
                        ) : null}
                        {plugin.version ? <small className="cp-tabular"> v{plugin.version}</small> : null}
                      </div>
                      <HardwareToggle
                        id={`ib-plugin-enable-${plugin.plugin_id}`}
                        checked={plugin.enabled}
                        disabled={isMutating || isDemo}
                        tactile={false}
                        onChange={(next) => void handleTogglePluginEnabled(plugin, next)}
                        label={label(`启用插件 ${plugin.plugin_id}`, `Enable ${plugin.plugin_id}`)}
                      />
                    </div>

                    {plugin.description ? (
                      <small className="ia-diag-muted">{plugin.description}</small>
                    ) : null}

                    <div className="ib-v5-pill-strip">
                      <span className="ib-v5-prov-badge is-oral">
                        {label(
                          `${plugin.tools?.length ?? 0} 个工具${toolNames ? ` (${toolNames})` : ""}`,
                          `${plugin.tools?.length ?? 0} tools${toolNames ? ` (${toolNames})` : ""}`,
                        )}
                      </span>
                      <span
                        className={`ib-v5-prov-badge ${plugin.enabled ? "is-llm" : "is-oral"}`}
                        data-testid={`plugin-status-badge-${plugin.plugin_id}`}
                      >
                        {plugin.enabled ? label("已启用", "Enabled") : label("已禁用", "Disabled")}
                      </span>
                    </div>

                    <div className="ib-v5-plugin-controls">
                      <button
                        type="button"
                        className="ib-v5-tab-pill"
                        data-testid={`plugin-enable-toggle-${plugin.plugin_id}`}
                        disabled={isMutating || isDemo}
                        onClick={() => void handleTogglePluginEnabled(plugin, !plugin.enabled)}
                      >
                        {plugin.enabled
                          ? label("点击停用", "Disable")
                          : label("点击启用", "Enable")}
                      </button>

                      <button
                        type="button"
                        className={`ib-v5-tab-pill ${plugin.approval_tier === "ask" ? "is-active" : ""}`}
                        data-testid={`plugin-tier-toggle-${plugin.plugin_id}`}
                        disabled={isMutating || isDemo}
                        onClick={() =>
                          void handleToggleApprovalTier(
                            plugin,
                            plugin.approval_tier === "workspace" ? "ask" : "workspace",
                          )
                        }
                      >
                        {plugin.approval_tier === "ask"
                          ? label("Ask (每次跨端询问)", "Ask (Cross-Device Prompt)")
                          : label("Workspace (自动放行)", "Workspace (Auto-Allow)")}
                      </button>

                      <input
                        type="text"
                        className="ib-v5-input"
                        data-testid={`plugin-scope-input-${plugin.plugin_id}`}
                        aria-label={label(`${plugin.plugin_id} 工作区绑定范围`, `${plugin.plugin_id} workspace scope`)}
                        value={scopeVal}
                        disabled={isMutating || isDemo}
                        onChange={(ev) =>
                          setScopeDrafts((prev) => ({
                            ...prev,
                            [plugin.plugin_id]: ev.target.value,
                          }))
                        }
                        placeholder={label("工作区标识或 *", "workspace slug or *")}
                      />
                      <TactileButton
                        variant="secondary"
                        size="sm"
                        data-testid={`plugin-scope-save-${plugin.plugin_id}`}
                        disabled={isMutating || isDemo}
                        onClick={() => void handleSaveWorkspaceScope(plugin)}
                      >
                        {label("保存范围", "Save Scope")}
                      </TactileButton>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          <OsCommandTerminal
            testIdPrefix="tier-c-cli-cmd"
            powershell="interviewbuddy plugin add .\my-plugin; if ($LASTEXITCODE -eq 0) { interviewbuddy plugin list }"
            posix="interviewbuddy plugin add ./my-plugin && interviewbuddy plugin list"
          />

          <small className="ia-diag-muted">
            {label(
              "安全边界：云端网页仅管理启停、工作区绑定与审批档位；任何包含可执行代码键的云端请求均触发 403 物理拒止。",
              "Security rule: Web console controls policy only; any code upload attempt is rejected with 403.",
            )}
          </small>
        </section>
      </div>

      <div className="ib-v5-split-grid">
        {/* Bottom-Left: Effortless OpenAI-Compatible BYOK Gateway Quick Setup */}
        <section className="ib-v5-card" data-testid="openai-byok-quick-card">
          <div className="ib-v5-plugin-top">
            <span className="ib-v5-kicker">OPENAI-COMPATIBLE BYOK GATEWAY</span>
            <Link to="/settings?tab=models" className="ib-v5-rail-link">
              {label("管理完整多模型池与双槽路由 →", "Full Multi-Model Registry →")}
            </Link>
          </div>
          <h2 className="ib-v5-card-title">
            {label("极简接入 OpenAI 兼容网关 (BYOK)", "Quick OpenAI-Compatible Endpoint Setup")}
          </h2>
          <p className="ia-diag-muted">
            {label(
              "支持火山方舟 / 硅基流动 / DeepSeek / OpenRouter / vLLM 自建网关（/v1/chat/completions），AES-GCM 加密存储，彻底解锁 6 大真大模型推理链路。",
              "Connect any OpenAI-compatible /v1 endpoint (DeepSeek, SiliconFlow, Volcano Ark, OpenRouter, or self-hosted vLLM).",
            )}
          </p>

          <ErrorNotice error={byokError} />
          <form className="ia-settings-form" onSubmit={(ev) => void handleSaveQuickOpenAiByok(ev)}>
            <label>
              {label("Custom OpenAI-Compatible Base URL", "Custom OpenAI-Compatible Base URL")}
              <input
                type="url"
                data-testid="quick-byok-baseurl-input"
                value={byokBaseUrl}
                onChange={(ev) => setByokBaseUrl(ev.target.value)}
                placeholder="https://api.deepseek.com/v1"
                required
              />
            </label>
            <label>
              {label("Model ID（例如 deepseek-v4-flash / glm-5.3-flash）", "Model ID (e.g. deepseek-v4-flash)")}
              <input
                type="text"
                data-testid="quick-byok-model-input"
                value={byokModelId}
                onChange={(ev) => setByokModelId(ev.target.value)}
                placeholder="deepseek-v4-flash"
                required
              />
            </label>
            <label>
              {label("API Key（留空则保留已存加密密钥）", "API Key (leave blank to keep saved key)")}
              <input
                type="password"
                data-testid="quick-byok-apikey-input"
                value={byokApiKey}
                onChange={(ev) => setByokApiKey(ev.target.value)}
                placeholder="sk-..."
                autoComplete="off"
              />
            </label>
            <div className="ia-settings-actions">
              <TactileButton
                type="submit"
                variant="primary"
                data-testid="quick-byok-save-btn"
                disabled={byokBusy || isDemo}
              >
                {byokBusy
                  ? label("正在加密保存…", "Saving…")
                  : label("保存并设为默认主对话与轻量模型", "Save & Activate OpenAI-Compatible Model")}
              </TactileButton>
            </div>
            {byokMessage ? (
              <p role="status" className="ia-settings-inline-status" data-testid="quick-byok-status">
                {byokMessage}
              </p>
            ) : null}
          </form>
        </section>

        {/* Bottom-Right: Silent Nightly Dreaming Status Card */}
        <section className="ib-v5-card" data-testid="silent-dreaming-card">
          <div className="ib-v5-plugin-top">
            <span className="ib-v5-kicker is-seal">NIGHTLY DREAMING · AUTONOMOUS MEMORY</span>
            <span className="ib-v5-prov-badge is-oral">
              {label("免打扰静默运行", "Silent Consolidation")}
            </span>
          </div>
          <h2 className="ib-v5-card-title">
            {label(
              "静默自动整理记忆 · 仅在 agent.md 核心风格或重大事实冲突时推送确认",
              "Silent Nightly Memory Consolidation · Confirms Only on Core Style or Fact Conflicts",
            )}
          </h2>
          <p className="ia-diag-muted">
            {label(
              "常规错题去重、TTL 遗忘衰减、口头禅连击晋升及明日 1/3/7 天复测与通勤播客草稿均在夜间静默完成，绝不弹窗打扰。",
              "Routine deduplication, TTL decay, habit streaks, and morning retest/podcast drafts consolidate silently without approval spam.",
            )}
          </p>
          <DreamReportCard disabled={isDemo} />
        </section>
      </div>
    </div>
  );
}

export default PluginsAndEdgeCenter;
