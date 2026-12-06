import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, type TracesData, workspaceStorageKey } from "../../api/client";
import StudyMarkdown from "../../components/StudyMarkdown";
import GenAISpanTree, {
  buildClientOtlpBundle,
  type OTelSpanNode,
  triggerOtlpDownload,
} from "../../components/observability/GenAISpanTree";
import { useLocale, useT } from "../../i18n";
import { Icon } from "../kit/Icon";
import { anchorStepForDetent, detentIndexForGearStep, RotaryKnob } from "../kit/RotaryKnob";
import { HardwareToggle, LiquidSegmented } from "../kit/TactileControls";
import { useWorkspaceSession } from "../../components/WorkspaceLogin";
import { KnowledgeCitationCard } from "../library/KnowledgeCitationCard";
import { MemoryPanel } from "./MemoryPanel";
import { roles, type ChatSource, type InterviewerPressure, type Message } from "./model";

export type InspectorTab = "memory" | "reference" | "trace" | "pressure";

interface ContextInspectorProps {
  open: boolean;
  tab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  onClose: () => void;
  sources: ChatSource[];
  memoryRefreshKey: number;
  pendingMemoryCount: number;
  onPendingCountChange: (count: number) => void;
  inspectedMessage?: Message;
  pressure: InterviewerPressure;
  onPressureChange: (pressure: InterviewerPressure) => void;
  interruptEnabled: boolean;
  onInterruptEnabledChange: (enabled: boolean) => void;
}

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

const HIGHER_MODAL_SELECTOR =
  "dialog[open], .cp-cmdk-dialog, .cp-dialog-panel, .ia-drawer, .modal-mask";

const DOCKED_POPOVER_SELECTOR = ".ia-podcast-popover, .ia-chat-palette";

type Focusable = { focus: () => void; isConnected?: boolean };

function isFocusable(value: unknown): value is Focusable {
  return (
    typeof value === "object" && value !== null && typeof (value as Focusable).focus === "function"
  );
}

function isOverlayViewport(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(max-width: 1120px)").matches
  );
}

function hasBlockingOverlay(isOverlay: boolean): boolean {
  const selector = isOverlay
    ? HIGHER_MODAL_SELECTOR
    : `${HIGHER_MODAL_SELECTOR}, ${DOCKED_POPOVER_SELECTOR}`;
  return (
    typeof document !== "undefined" &&
    typeof document.querySelector === "function" &&
    Boolean(document.querySelector(selector))
  );
}

function formatDuration(ms?: number): string {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) return "—";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

function cleanMessageProse(content: string): string {
  return content.split(/(?:^|\n)```study-blocks\s*(?:\n|$)/, 1)[0].trim();
}

const PRESSURE_GEAR_STEPS = 25;
const PRESSURE_STEP_KEY = "cp-pressure-gear-step";
const PRESSURE_TIERS: readonly InterviewerPressure[] = ["gentle", "realistic", "stress"];

function readInitialPressureStep(pressure: InterviewerPressure): number {
  const tierIdx = Math.max(0, PRESSURE_TIERS.indexOf(pressure));
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      const stored = window.localStorage.getItem(workspaceStorageKey(PRESSURE_STEP_KEY));
      if (stored !== null && stored.trim() !== "") {
        const raw = Number(stored);
        if (
          Number.isInteger(raw) &&
          raw >= 0 &&
          raw < PRESSURE_GEAR_STEPS &&
          detentIndexForGearStep(raw, PRESSURE_GEAR_STEPS, PRESSURE_TIERS.length) === tierIdx
        ) {
          return raw;
        }
      }
    }
  } catch {
    // Ignore restricted storage environments.
  }
  return anchorStepForDetent(tierIdx, PRESSURE_TIERS.length, PRESSURE_GEAR_STEPS);
}

export function ContextInspector({
  open,
  tab,
  onTabChange,
  onClose,
  sources,
  memoryRefreshKey,
  pendingMemoryCount,
  onPendingCountChange,
  inspectedMessage,
  pressure,
  onPressureChange,
  interruptEnabled,
  onInterruptEnabledChange,
}: ContextInspectorProps) {
  const english = useLocale() === "en";
  const t = useT();
  const label = (zh: string, en: string) => (english ? en : zh);
  const { isDeveloper, accountTier, isOwner } = useWorkspaceSession();
  const canInspectTrace = isDeveloper || accountTier === "developer" || isOwner;
  const effectiveTab: InspectorTab = tab === "trace" && !canInspectTrace ? "reference" : tab;

  const [isOverlay, setIsOverlay] = useState<boolean>(() => isOverlayViewport());
  const [pressureStep, setPressureStep] = useState<number>(() => readInitialPressureStep(pressure));

  useEffect(() => {
    const expectedTier = Math.max(0, PRESSURE_TIERS.indexOf(pressure));
    setPressureStep((prev) =>
      detentIndexForGearStep(prev, PRESSURE_GEAR_STEPS, PRESSURE_TIERS.length) === expectedTier
        ? prev
        : anchorStepForDetent(expectedTier, PRESSURE_TIERS.length, PRESSURE_GEAR_STEPS),
    );
  }, [pressure]);

  const handlePressureStepChange = (nextStep: number) => {
    setPressureStep(nextStep);
    try {
      if (typeof window !== "undefined" && window.localStorage) {
        window.localStorage.setItem(workspaceStorageKey(PRESSURE_STEP_KEY), String(nextStep));
      }
    } catch {
      // Ignore storage failures.
    }
  };
  const panelRef = useRef<HTMLElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const prevFocusRef = useRef<Focusable | null>(null);
  const backdropDownRef = useRef(false);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(max-width: 1120px)");
    setIsOverlay(Boolean(mq.matches));
    const onChange = (event?: MediaQueryListEvent) => {
      setIsOverlay(Boolean(event ? event.matches : mq.matches));
    };
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);

  useLayoutEffect(() => {
    if (!open || !isOverlay) return;
    const panel = panelRef.current;
    const focused = typeof document !== "undefined" ? document.activeElement : null;
    const alreadyInside =
      focused !== null &&
      panel !== null &&
      (focused === panel ||
        (typeof panel.contains === "function" && panel.contains(focused as Node)));
    if (!alreadyInside) {
      prevFocusRef.current = isFocusable(focused) ? focused : null;
    }
    if (closeBtnRef.current?.focus) closeBtnRef.current.focus();
    else panel?.focus?.();

    return () => {
      backdropDownRef.current = false;
      const previous = prevFocusRef.current;
      prevFocusRef.current = null;
      if (previous && previous.isConnected !== false) {
        previous.focus();
      }
    };
  }, [open, isOverlay]);

  useEffect(() => {
    if (!open || typeof window === "undefined" || typeof window.addEventListener !== "function") {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
      if (hasBlockingOverlay(isOverlay)) return;

      if (event.key === "Escape") {
        event.preventDefault?.();
        onCloseRef.current();
        return;
      }

      if (isOverlay && event.key === "Tab") {
        const panel = panelRef.current;
        if (!panel || typeof panel.querySelectorAll !== "function") return;
        const items = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
        if (items.length === 0) return;
        const first = items[0];
        const last = items[items.length - 1];
        const activeEl = typeof document !== "undefined" ? document.activeElement : null;
        const insidePanel =
          activeEl !== null &&
          (activeEl === panel ||
            (typeof panel.contains === "function"
              ? panel.contains(activeEl as Node)
              : items.includes(activeEl as HTMLElement)));
        if (!insidePanel) {
          event.preventDefault?.();
          (event.shiftKey ? last : first).focus?.();
          return;
        }
        if (event.shiftKey) {
          if (activeEl === first || activeEl === panel) {
            event.preventDefault?.();
            last.focus?.();
          }
        } else if (activeEl === last) {
          event.preventDefault?.();
          first.focus?.();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener?.("keydown", onKeyDown);
  }, [open, isOverlay]);

  const [hydratedTrace, setHydratedTrace] = useState<{
    messageId: number;
    traceDbId?: number | null;
    spans: OTelSpanNode[];
    otelTraceId?: string | null;
    shortCode?: string;
    costCny?: number | null;
  } | null>(null);

  const inspectedMessageId = inspectedMessage?.id;
  const traceDbId = inspectedMessage?.trace?.trace_db_id;
  const inlineSpansCount = inspectedMessage?.trace?.spans?.length ?? 0;
  useEffect(() => {
    if (
      !open ||
      !canInspectTrace ||
      effectiveTab !== "trace" ||
      inspectedMessageId == null ||
      !traceDbId ||
      inlineSpansCount > 0
    ) {
      return;
    }
    let active = true;
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    api
      .get<TracesData["items"][number]>(`/observatory/traces/${traceDbId}`, ctrl?.signal)
      .then((detail) => {
        if (!active || !detail?.spans?.length) return;
        setHydratedTrace({
          messageId: inspectedMessageId,
          traceDbId,
          spans: detail.spans,
          otelTraceId: detail.otel_trace_id,
          shortCode: detail.short_code,
          costCny: detail.cost_cny,
        });
      })
      .catch(() => undefined);
    return () => {
      active = false;
      ctrl?.abort();
    };
  }, [open, canInspectTrace, effectiveTab, inspectedMessageId, traceDbId, inlineSpansCount]);

  if (!open) return null;

  const tabs: { value: InspectorTab; label: string; badge?: string }[] = [
    {
      value: "memory",
      label: label("记忆", "Memory"),
      badge: pendingMemoryCount > 0 ? String(pendingMemoryCount) : undefined,
    },
    { value: "reference", label: label("解析", "Reference") },
    ...(canInspectTrace ? [{ value: "trace" as const, label: label("轨迹", "Trace") }] : []),
    { value: "pressure", label: label("压力", "Pressure") },
  ];

  const pressureDetents: readonly {
    value: InterviewerPressure;
    label: string;
    shortLabel: string;
  }[] = [
    {
      value: "gentle",
      label: label("温和引导", "Gentle"),
      shortLabel: label("温和", "Mild"),
    },
    {
      value: "realistic",
      label: label("真实面试", "Realistic"),
      shortLabel: label("真实", "Real"),
    },
    {
      value: "stress",
      label: label("压力追问", "Stress"),
      shortLabel: label("压力", "High"),
    },
  ];

  const pressureDescription: Record<InterviewerPressure, string> = {
    gentle: label(
      "温和引导：注重拆解思路与循序提示，适合初次演练或补齐基础表达。",
      "Gentle guidance: emphasizes structured hints and collaborative framing for early practice.",
    ),
    realistic: label(
      "真实面试：保持一线技术面试官的节奏，围绕架构取舍、故障排查和项目贡献追问。",
      "Realistic interview: matches standard technical interview pacing on tradeoffs, debugging, and ownership.",
    ),
    stress: label(
      "压力追问：高频质疑边界条件、容量瓶颈与指标真实性，检验抗压表达与证据严谨度。",
      "Stress follow-ups: aggressively probes edge cases, bottlenecks, and metric rigor under pressure.",
    ),
  };

  const roleMeta = inspectedMessage?.agent_role
    ? roles.find((item) => item.id === inspectedMessage.agent_role)
    : undefined;
  const roleTitle = roleMeta
    ? t("interview.role." + roleMeta.id)
    : label("面试 AI 助手", "Interview AI assistant");
  const modelName = inspectedMessage?.model || inspectedMessage?.trace?.model || "";
  const elapsedMs = inspectedMessage?.trace?.duration_ms ?? inspectedMessage?.trace?.totalMs;
  const ttftMs =
    typeof inspectedMessage?.trace?.latency?.first_visible_body_ms === "number"
      ? inspectedMessage.trace.latency.first_visible_body_ms
      : undefined;
  const prefixCache = inspectedMessage?.trace?.prefix_cache;
  const cacheHitPct =
    typeof prefixCache?.cache_hit_rate === "number"
      ? `${Math.round(prefixCache.cache_hit_rate * 100)}%`
      : null;
  const cachedTokText =
    typeof prefixCache?.cached_tokens === "number" && prefixCache.cached_tokens > 0
      ? ` (${prefixCache.cached_tokens >= 1000 ? `${(prefixCache.cached_tokens / 1000).toFixed(2)}k` : prefixCache.cached_tokens} tok)`
      : "";
  const traceSteps = inspectedMessage?.trace?.steps ?? [];
  const activeHydrated =
    hydratedTrace &&
    inspectedMessage &&
    hydratedTrace.messageId === inspectedMessage.id &&
    (!hydratedTrace.traceDbId || hydratedTrace.traceDbId === traceDbId)
      ? hydratedTrace
      : null;
  const inlineSpans = (inspectedMessage?.trace?.spans as OTelSpanNode[] | undefined) ?? [];
  const spanTreeNodes: OTelSpanNode[] = inlineSpans.length
    ? inlineSpans
    : activeHydrated?.spans?.length
      ? activeHydrated.spans
      : traceSteps.map((step, idx) => ({
          id: `step-${idx}`,
          name: step.label || step.stage || `step-${idx + 1}`,
          status: "OK",
          duration_ms: typeof step.durationMs === "number" ? step.durationMs : 0,
          depth: idx === 0 ? 0 : 1,
          cost_cny: null,
        }));
  const traceShortCode =
    activeHydrated?.shortCode ||
    inspectedMessage?.trace?.trace_short_code ||
    (inspectedMessage ? `#${inspectedMessage.id}` : undefined);
  const prose = inspectedMessage ? cleanMessageProse(inspectedMessage.content) : "";

  const statusText = (status: Message["status"]) => {
    if (status === "completed") return label("已完成", "Completed");
    if (status === "generating") return label("生成中", "Generating");
    if (status === "interrupted") return label("已停止", "Interrupted");
    return label("失败", "Failed");
  };

  return (
    <>
      <div
        className="ia-inspector-backdrop"
        aria-hidden="true"
        onMouseDown={(event) => {
          backdropDownRef.current = event.target === event.currentTarget;
        }}
        onClick={(event) => {
          const shouldClose = backdropDownRef.current && event.target === event.currentTarget;
          backdropDownRef.current = false;
          if (shouldClose) onClose();
        }}
      />
      <aside
        ref={panelRef}
        className="ia-inspector"
        data-inspector-tab={effectiveTab}
        role={isOverlay ? "dialog" : undefined}
        aria-modal={isOverlay ? "true" : undefined}
        tabIndex={-1}
        aria-label={label("上下文检查器", "Context inspector")}
      >
        <div className="ia-inspector-handle" aria-hidden="true" />
        <header className="ia-inspector-head">
          <div className="ia-inspector-head-row">
            <div className="ia-inspector-title">
              <Icon name="panel-right" size={16} />
              <h2>{label("上下文检查器", "Context inspector")}</h2>
            </div>
            <button
              ref={closeBtnRef}
              type="button"
              className="ia-inspector-close"
              aria-label={label("关闭检查器", "Close inspector")}
              onClick={onClose}
            >
              <Icon name="close" size={16} />
            </button>
          </div>
          <LiquidSegmented<InspectorTab>
            value={effectiveTab}
            options={tabs}
            onChange={onTabChange}
            ariaLabel={label("检查器标签", "Inspector tabs")}
            size="sm"
          />
        </header>

        <div className="ia-inspector-body">
          {effectiveTab === "memory" && (
            <MemoryPanel
              embedded
              sources={sources}
              refreshTrigger={memoryRefreshKey}
              onPendingCountChange={onPendingCountChange}
            />
          )}

          {effectiveTab === "reference" && (
            <div className="ia-inspector-pane">
              {inspectedMessage ? (
                <>
                  <div className="ia-inspector-meta-pills">
                    <span className="ia-inspector-chip cp-tabular">
                      {`#${inspectedMessage.id}`}
                    </span>
                    <span className="ia-inspector-chip">{roleTitle}</span>
                    {inspectedMessage.action && (
                      <span className="ia-inspector-chip">{inspectedMessage.action}</span>
                    )}
                    {modelName && <span className="ia-inspector-chip cp-tabular">{modelName}</span>}
                  </div>
                  {prose ? (
                    <div className="ia-chat-prose ia-inspector-prose">
                      <StudyMarkdown text={prose} allowLinks={false} />
                    </div>
                  ) : (
                    <p className="ia-inspector-empty">
                      {label(
                        "该条回复暂无正文解析内容。",
                        "No prose explanation recorded on this reply.",
                      )}
                    </p>
                  )}
                  <section className="ia-inspector-section">
                    <h3>{label("引用来源", "Source citations")}</h3>
                    {inspectedMessage.sources?.length ? (
                      <ul className="ia-inspector-sources">
                        {inspectedMessage.sources.map((source, idx) => (
                          <li key={source.kind + ":" + source.id + ":" + idx}>
                            {source.kind === "knowledge_doc" || source.kind === "library_note" ? (
                              <KnowledgeCitationCard source={source} isDeveloper={isDeveloper} />
                            ) : (
                              <>
                                <strong>{source.label}</strong>
                                {isDeveloper && source.provenance && (
                                  <small className="ia-inspector-chip">{source.provenance}</small>
                                )}
                                {source.text && <p>{source.text}</p>}
                              </>
                            )}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="ia-inspector-empty">
                        {label(
                          "该条回复未附带外部引用来源。",
                          "No external source citations attached to this reply.",
                        )}
                      </p>
                    )}
                  </section>
                </>
              ) : (
                <p className="ia-inspector-empty">
                  {label(
                    "点击任意一条助手回复下方的「完整解析」，即可在此对照阅读结构化解析与引用来源。",
                    'Select "Full reference" on any assistant reply to inspect its structured explanation and sources here.',
                  )}
                </p>
              )}
            </div>
          )}

          {effectiveTab === "trace" && canInspectTrace && (
            <div className="ia-inspector-pane">
              {inspectedMessage ? (
                <>
                  <div className="ia-trace-grid">
                    <div className="ia-trace-stat">
                      <span>{label("追踪 / 消息", "Trace / Message")}</span>
                      <strong className="cp-tabular">
                        {inspectedMessage.trace?.trace_short_code
                          ? `${inspectedMessage.trace.trace_short_code} · #${inspectedMessage.id}`
                          : `#${inspectedMessage.id}`}
                      </strong>
                    </div>
                    <div className="ia-trace-stat">
                      <span>{label("前缀缓存命中", "Prefix Cache")}</span>
                      <strong className="cp-tabular">
                        {cacheHitPct ? `${cacheHitPct}${cachedTokText}` : "—"}
                      </strong>
                    </div>
                    <div className="ia-trace-stat">
                      <span>{label("模型 · 状态", "Model · Status")}</span>
                      <strong className="cp-tabular">
                        {(modelName || label("未记录", "Not recorded")) +
                          " · " +
                          statusText(inspectedMessage.status)}
                      </strong>
                    </div>
                    <div className="ia-trace-stat">
                      <span>{label("总耗时 / TTFT", "Elapsed / TTFT")}</span>
                      <strong className="cp-tabular">
                        {formatDuration(elapsedMs)}
                        {ttftMs != null ? ` / ${formatDuration(ttftMs)}` : ""}
                      </strong>
                    </div>
                  </div>

                  {(inspectedMessage.trace?.error_kind || inspectedMessage.error) && (
                    <div role="alert" className="ia-trace-error">
                      {inspectedMessage.trace?.error_kind && (
                        <strong className="cp-tabular">{inspectedMessage.trace.error_kind}</strong>
                      )}
                      {inspectedMessage.error && <p>{inspectedMessage.error}</p>}
                    </div>
                  )}

                  <section className="ia-inspector-section">
                    <h3>{label("OTel 调用树与执行时间线", "OTel Span Tree & Timeline")}</h3>
                    {spanTreeNodes.length > 0 ? (
                      <GenAISpanTree
                        shortCode={traceShortCode}
                        otelTraceId={
                          activeHydrated?.otelTraceId ?? inspectedMessage.trace?.otel_trace_id
                        }
                        spans={spanTreeNodes}
                        totalDurationMs={elapsedMs}
                        totalCostCny={activeHydrated?.costCny ?? null}
                        cacheHitRate={prefixCache?.cache_hit_rate ?? null}
                        cacheSavingsCny={prefixCache?.cache_savings_cny ?? null}
                        compact
                        locale={english ? "en" : "zh-CN"}
                        onExportOtlp={async () => {
                          if (traceDbId) {
                            try {
                              const payload = await api.get(`/observatory/traces/${traceDbId}/otlp`);
                              triggerOtlpDownload(`${traceShortCode || "trace"}-otlp.json`, payload);
                              return;
                            } catch {
                              // Fall back to client bundle below.
                            }
                          }
                          triggerOtlpDownload(
                            `${traceShortCode || "trace"}-otlp.json`,
                            buildClientOtlpBundle(
                              traceShortCode,
                              activeHydrated?.otelTraceId ?? inspectedMessage.trace?.otel_trace_id,
                              spanTreeNodes,
                            ),
                          );
                        }}
                      />
                    ) : inspectedMessage.trace?.stage ? (
                      <p className="ia-inspector-empty">{inspectedMessage.trace.stage}</p>
                    ) : (
                      <p className="ia-inspector-empty">
                        {label(
                          "该历史回复仅保留基础元数据，实时流式回复将自动记录阶段耗时。",
                          "Only base metadata is stored for this reply; live streamed replies record step timings automatically.",
                        )}
                      </p>
                    )}
                  </section>

                  {inspectedMessage.trace?.reasoning && (
                    <details className="ia-trace-reasoning">
                      <summary>{label("推理过程摘要", "Reasoning summary")}</summary>
                      <p>{inspectedMessage.trace.reasoning}</p>
                    </details>
                  )}

                  {!!inspectedMessage.sources?.length && (
                    <section className="ia-inspector-section">
                      <h3>{label("检索引用", "Retrieved references")}</h3>
                      <ul className="ia-inspector-sources">
                        {inspectedMessage.sources.map((source, idx) => (
                          <li key={source.kind + ":" + source.id + ":" + idx}>
                            <strong>{source.label}</strong>
                          </li>
                        ))}
                      </ul>
                    </section>
                  )}
                </>
              ) : (
                <p className="ia-inspector-empty">
                  {label(
                    "选择一条助手回复查看执行轨迹、模型与耗时明细。",
                    "Select an assistant reply to inspect its execution trace, model, and timing.",
                  )}
                </p>
              )}

              <footer className="ia-inspector-foot">
                <Link to="/settings" className="ia-inspector-link">
                  <Icon name="settings" size={14} />
                  <span>
                    {label("前往运行诊断与 OTel 链路", "Runtime Diagnostics & OTel Trace")}
                  </span>
                  <Icon name="arrow-right" size={14} />
                </Link>
              </footer>
            </div>
          )}

          {effectiveTab === "pressure" && (
            <div className="ia-inspector-pane ia-pressure-pod">
              <div className="ia-pressure-knob-wrap">
                <RotaryKnob<InterviewerPressure>
                  title={label("面试官压力档位", "INTERVIEWER PRESSURE")}
                  value={pressure}
                  detents={pressureDetents}
                  onChange={onPressureChange}
                  precisionSteps={PRESSURE_GEAR_STEPS}
                  fineStep={pressureStep}
                  onFineStepChange={handlePressureStepChange}
                  muteSoundLabel={label("静音机械刻度声", "Mute tactile click sound")}
                  enableSoundLabel={label("开启机械刻度声", "Enable tactile click sound")}
                  formatValue={(detent, step, total) => {
                    const pct = Math.round((step / Math.max(1, total - 1)) * 100);
                    return `${detent.label} · ${pct}%`;
                  }}
                  accentTone={
                    pressure === "stress" ? "amber" : pressure === "gentle" ? "emerald" : "indigo"
                  }
                />
              </div>

              <div className="ia-pressure-toggle-row">
                <div className="ia-pressure-toggle-copy">
                  <label htmlFor="cp-pressure-interrupt">
                    {label("允许打断追问", "Allow follow-up interruptions")}
                  </label>
                  <p>
                    {label(
                      "开启后，模拟面试提问会更主动深挖边界条件与量化证据。",
                      "When enabled, mock interview questions proactively probe edge cases and metrics.",
                    )}
                  </p>
                </div>
                <HardwareToggle
                  id="cp-pressure-interrupt"
                  checked={interruptEnabled}
                  onChange={onInterruptEnabledChange}
                  label={label("允许打断追问", "Allow follow-up interruptions")}
                />
              </div>

              <div className="ia-pressure-note">
                <p>{pressureDescription[pressure]}</p>
                <small>
                  {label(
                    "档位偏好保存在本机，仅影响模拟面试提问风格，不会改变正式考试的独立评分标准。",
                    "Saved locally. Guides mock interview questioning style without changing independent formal exam scoring.",
                  )}
                </small>
              </div>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}

export default ContextInspector;
