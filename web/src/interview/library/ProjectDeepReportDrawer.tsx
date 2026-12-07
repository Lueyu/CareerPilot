import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { api, normalizeError } from "../../api/client";
import { UnifiedProse } from "../kit/UnifiedProse";
import { ButtonLink, chatPromptLink, dateText } from "./ui";

export interface AutopilotRunSummary {
  id: number;
  status: string;
  stage?: string | null;
  coverage_status?: string | null;
  completed_modules?: number;
  total_modules?: number;
  error?: { code?: string; message?: string; recoverable?: boolean } | null;
  allowed_actions?: string[];
  report_id?: number | null;
  updated_at?: string | null;
}

export interface ProjectAutopilotStatus {
  user_status?: string;
  enabled?: boolean;
  consent_required?: boolean;
  worker?: { online?: boolean; last_seen_at?: string | null };
  latest_run?: AutopilotRunSummary | null;
  latest_valid_report?: {
    id: number;
    as_of?: string;
    summary?: string;
    source_revision?: string | null;
    coverage_status?: string;
    freshness?: string;
  } | null;
  pending_candidate_count?: number;
  allowed_actions?: string[];
}

interface DeepReportPayload {
  project_id: number;
  project: { id: number; name: string; owner?: string; repo?: string; kind?: string };
  latest_run?: AutopilotRunSummary | null;
  report?: {
    run_id: number;
    as_of?: string;
    summary?: string;
    coverage_status?: string;
    freshness?: string;
    report?: {
      summary?: string;
      sections?: Array<{ key?: string; title?: string; body?: string; claim_ids?: string[] }>;
      claims?: Array<{ id?: string; text?: string; citations?: Array<{ path?: string; start_line?: number; end_line?: number }> }>;
    };
    source_excerpts?: Array<{
      path?: string;
      start_line?: number;
      end_line?: number;
      text?: string;
    }>;
  } | null;
  partial_preview?: {
    summary?: string;
    modules?: Array<{ name?: string; summary?: string }>;
  } | null;
  worker?: { online?: boolean };
}

const STAGE_LABELS: Record<string, string> = {
  resolve: "解析仓库版本与元数据",
  manifest: "构建仓库文件清单",
  plan_modules: "规划核心架构模块",
  read_source: "精读关键源码文件",
  module: "逐模块深度源码剖析",
  reuse_module: "复用未变更模块分析",
  cross_module: "跨模块调用链与风险交叉验证",
  explain_section: "撰写分章节架构与取舍报告",
  report: "汇总校验完整深度报告",
  candidates: "提炼长期记忆与高难追问题",
};

export function describeAutopilotStage(stage?: string | null): string {
  if (!stage) return "准备启动源码分析";
  return STAGE_LABELS[stage] || stage;
}

export function isAutopilotRunActive(status?: string | null): boolean {
  return Boolean(status && ["QUEUED", "RUNNING", "WAITING_WORKER", "RETRY_WAIT"].includes(status));
}

export function ProjectDeepReportDrawer({
  projectId,
  projectName,
  consentRequired = false,
  onClose,
  onTriggerRescan,
}: {
  projectId: number;
  projectName: string;
  consentRequired?: boolean;
  onClose: () => void;
  onTriggerRescan?: () => void;
}) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [data, setData] = useState<DeepReportPayload | null>(null);

  useEffect(() => {
    let alive = true;
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    setLoading(true);
    setError("");
    void api
      .get<DeepReportPayload>(`/projects/${projectId}/report`, ctrl?.signal)
      .then((res) => {
        if (!alive) return;
        setData(res);
      })
      .catch((reason) => {
        if (!alive || ctrl?.signal.aborted) return;
        const norm = normalizeError(reason);
        setError(typeof norm === "string" ? norm : norm?.message || "加载深度架构报告失败");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
      ctrl?.abort();
    };
  }, [projectId]);

  const sections = data?.report?.report?.sections ?? [];
  const excerpts = (data?.report?.source_excerpts ?? []).slice(0, 8);
  const partialModules = data?.partial_preview?.modules ?? [];
  const latestRun = data?.latest_run;

  return (
    <div
      className="cp-drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={`${projectName} 深度架构与辅导报告`}
      data-testid="project-deep-report-drawer"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 80,
        background: "rgba(9, 13, 24, 0.62)",
        backdropFilter: "blur(6px)",
        display: "flex",
        justifyContent: "flex-end",
      }}
    >
      <div
        className="ial-panel"
        style={{
          width: "min(780px, 96vw)",
          height: "100%",
          margin: 0,
          borderRadius: 0,
          overflowY: "auto",
          display: "flex",
          flexDirection: "column",
          gap: 16,
          padding: 24,
        }}
      >
        <header style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
          <div>
            <h2 style={{ margin: 0 }}>{projectName} · 深度源码架构与辅导报告</h2>
            {data?.report?.as_of && (
              <small className="ial-muted cp-tabular">
                报告生成于 {dateText(data.report.as_of)} · 覆盖状态 {data.report.coverage_status || "COMPLETE"}
              </small>
            )}
          </div>
          <button type="button" className="ial-button" onClick={onClose} aria-label="关闭深度报告">
            <X size={15} aria-hidden="true" />
          </button>
        </header>

        <div className="ial-actions" style={{ flexWrap: "wrap" }}>
          <ButtonLink to={chatPromptLink(`/grill ${projectName}`, { projectId })} primary>
            🔥 用 /grill 极限拷打此项目
          </ButtonLink>
          <ButtonLink
            to={chatPromptLink(
              `请基于「${projectName}」的深度架构报告与源码证据，逐层拆解核心模块设计取舍、潜在薄弱点，并给我一套 3 分钟面试高分讲法。`,
            )}
          >
            💬 围绕此项目深度辅导
          </ButtonLink>
          {onTriggerRescan && (
            <button type="button" className="ial-button" onClick={onTriggerRescan}>
              {consentRequired || latestRun?.error?.code === "CONSENT_REQUIRED"
                ? "✓ 确认源码传输并启动 9 阶段深扫"
                : "↻ 触发全量源码重扫"}
            </button>
          )}
        </div>

        {!loading &&
          !isAutopilotRunActive(latestRun?.status) &&
          (consentRequired || latestRun?.error?.code === "CONSENT_REQUIRED") &&
          onTriggerRescan && (
            <div className="ial-inset" data-testid="drawer-consent-banner">
              <strong>需要确认源码传输授权</strong>
              <p className="ial-muted" style={{ margin: "6px 0 10px" }}>
                9 阶段深度扫描会将仓库核心源码片段发送至你配置的 LLM 以生成架构报告与追问点；未经明确确认不会自动传输源码。
              </p>
              <button
                type="button"
                className="ial-button ial-primary"
                data-testid="drawer-consent-deep-scan"
                onClick={onTriggerRescan}
              >
                确认源码传输并启动 9 阶段深扫
              </button>
            </div>
          )}

        {loading && <p className="ial-muted">正在加载项目深度源码报告…</p>}
        {error && <p role="alert">{error}</p>}

        {!loading && latestRun && isAutopilotRunActive(latestRun.status) && (
          <div className="ial-inset">
            <strong>
              正在深度精读仓库源码 · {describeAutopilotStage(latestRun.stage)}
              {latestRun.total_modules
                ? ` (${latestRun.completed_modules ?? 0}/${latestRun.total_modules} 模块)`
                : ""}
            </strong>
            <p className="ial-muted" style={{ marginBottom: 0 }}>
              后台 Worker 会按模块读取真实代码、验证调用链并生成带代码行号引用的完整报告，期间你可以先预览已完成模块。
            </p>
          </div>
        )}

        {!loading && latestRun?.error?.message && (
          <div className="ial-inset" role="alert">
            <strong>最近一次深扫受阻 ({latestRun.error.code || latestRun.status})</strong>
            <p style={{ marginBottom: 0 }}>{latestRun.error.message}</p>
          </div>
        )}

        {!loading && data?.report?.summary && (
          <section className="ial-inset">
            <h3 style={{ marginTop: 0 }}>全景架构摘要</h3>
            <UnifiedProse text={data.report.summary} allowLinks={false} />
          </section>
        )}

        {!loading && sections.length > 0 && (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {sections.map((sec, idx) => (
              <section key={sec.key || idx} className="ial-inset">
                {sec.title && <h3 style={{ marginTop: 0 }}>{sec.title}</h3>}
                {sec.body && <UnifiedProse text={sec.body} allowLinks={false} />}
              </section>
            ))}
          </div>
        )}

        {!loading && sections.length === 0 && partialModules.length > 0 && (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <h3>已完成模块预览（深扫进行中）</h3>
            {partialModules.map((mod, idx) => (
              <section key={mod.name || idx} className="ial-inset">
                <h4 style={{ marginTop: 0 }}>{mod.name || `模块 #${idx + 1}`}</h4>
                {mod.summary && <UnifiedProse text={mod.summary} allowLinks={false} />}
              </section>
            ))}
          </div>
        )}

        {!loading && excerpts.length > 0 && (
          <section className="ial-inset">
            <h3 style={{ marginTop: 0 }}>真实源码证据摘录 ({excerpts.length})</h3>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {excerpts.map((ex, idx) => (
                <details key={`${ex.path}:${ex.start_line}:${idx}`}>
                  <summary className="cp-tabular">
                    <code>
                      {ex.path}
                      {ex.start_line ? `:L${ex.start_line}${ex.end_line ? `-L${ex.end_line}` : ""}` : ""}
                    </code>
                  </summary>
                  {ex.text && (
                    <pre style={{ overflowX: "auto", fontSize: 12, marginTop: 8 }}>
                      <code>{ex.text.slice(0, 1200)}</code>
                    </pre>
                  )}
                </details>
              ))}
            </div>
          </section>
        )}

        {!loading && !error && !data?.report && partialModules.length === 0 && !isAutopilotRunActive(latestRun?.status) && (
          <div className="ial-inset">
            <p style={{ margin: 0 }}>
              该项目尚未生成完整的 9 阶段源码深度报告。点击上方「触发全量源码重扫」即可让后台 Worker 拉取仓库目录树、逐模块精读代码并生成架构辅导报告。
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

export default ProjectDeepReportDrawer;
