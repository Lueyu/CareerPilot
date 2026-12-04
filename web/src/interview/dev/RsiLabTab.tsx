import { useState } from "react";
import type {
  RsiCohortMetrics,
  RsiExperimentItem,
  RsiExperimentStatus,
  RsiOverviewData,
} from "../../api/devTelemetry";

interface RsiLabTabProps {
  overview: RsiOverviewData | null;
  loading: boolean;
  onTransition: (
    expId: number,
    targetStatus: RsiExperimentStatus,
    reason?: string,
  ) => Promise<void>;
  onRefresh: () => void;
  onCopyPullCommand: () => void;
}

const ACTIVE_STATUSES = new Set<RsiExperimentStatus>([
  "DEV_ONLY",
  "CANARY_10",
  "CANARY_30",
  "FULL_100",
  "SOAK",
]);

function nextPromoteStage(exp: RsiExperimentItem): {
  status: RsiExperimentStatus;
  label: string;
} | null {
  if (exp.tier === "tier2_release") {
    if (exp.status === "DRAFT") return { status: "SOAK", label: "开始 24h 观察期" };
    if (exp.status === "SOAK") return { status: "COMPLETED", label: "确认通过并结束" };
    return null;
  }
  switch (exp.status) {
    case "DRAFT":
      return { status: "DEV_ONLY", label: "开启 DEV_ONLY 内测" };
    case "DEV_ONLY":
      return { status: "CANARY_10", label: "放量至 10% 灰度" };
    case "CANARY_10":
      return { status: "CANARY_30", label: "放量至 30% 灰度" };
    case "CANARY_30":
      return { status: "FULL_100", label: "全量 100% 发布" };
    case "FULL_100":
      return { status: "COMPLETED", label: "标记实验完成" };
    default:
      return null;
  }
}

function statusPillClass(status: RsiExperimentStatus): string {
  if (status === "COMPLETED" || status === "FULL_100") return "is-ok";
  if (status === "ROLLED_BACK") return "is-err";
  if (status === "DRAFT") return "";
  return "is-warn";
}

function fmtScore(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "--";
  return val.toFixed(2);
}

function fmtPct(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "--";
  return `${val.toFixed(1)}%`;
}

function fmtMs(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "--";
  if (val >= 1000) return `${(val / 1000).toFixed(2)}s`;
  return `${Math.round(val)}ms`;
}

function fmtCny(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "--";
  return `¥${val.toFixed(4)}`;
}

function fmtShortTime(iso: string | null | undefined): string {
  if (!iso) return "--";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16);
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  const hh = String(d.getHours()).padStart(2, "0");
  const mi = String(d.getMinutes()).padStart(2, "0");
  return `${mm}-${dd} ${hh}:${mi}`;
}

function CohortCell({ cohort, label }: { cohort: RsiCohortMetrics; label: string }) {
  return (
    <div className="cp-dev-rsi-cohort">
      <div className="cp-dev-rsi-cohort-head">
        <strong>{label}</strong>
        <span className="cp-dev-card-sub cp-dev-tabular">{cohort.calls} calls</span>
      </div>
      <div className="cp-dev-rsi-cohort-metrics cp-dev-tabular">
        <div>
          <span>错误率</span>
          <strong>{fmtPct(cohort.error_rate_pct)}</strong>
        </div>
        <div>
          <span>P95 TTFT</span>
          <strong>{fmtMs(cohort.p95_ttft_ms)}</strong>
        </div>
        <div>
          <span>Judge 均分</span>
          <strong>{fmtScore(cohort.judge_avg_score)}</strong>
        </div>
        <div>
          <span>单次成本</span>
          <strong>{fmtCny(cohort.avg_cost_cny)}</strong>
        </div>
        <div>
          <span>点踩率</span>
          <strong>{fmtPct(cohort.feedback_down_rate_pct)}</strong>
        </div>
      </div>
    </div>
  );
}

export function RsiLabTab({
  overview,
  loading,
  onTransition,
  onRefresh,
  onCopyPullCommand,
}: RsiLabTabProps) {
  const [busyExpId, setBusyExpId] = useState<number | null>(null);
  const [confirmRollbackId, setConfirmRollbackId] = useState<number | null>(null);

  const judge = overview?.online_judge;
  const fuse = judge?.safety_fuse;
  const experiments = overview?.experiments ?? [];
  const activeExperiments = experiments.filter((e) => ACTIVE_STATUSES.has(e.status));
  const lowEvals = overview?.low_score_evals ?? [];

  const queue = judge?.queue_by_status ?? {};
  const pendingCount =
    (queue.QUEUED ?? queue.pending ?? 0) + (queue.RUNNING ?? queue.running ?? 0);
  const completedCount = queue.COMPLETED ?? queue.done ?? 0;
  const skippedFuseCount = queue.SKIPPED_FUSE ?? queue.skipped_fuse ?? 0;
  const failedCount = queue.FAILED ?? queue.failed ?? 0;

  async function handleAction(
    expId: number,
    targetStatus: RsiExperimentStatus,
    reason?: string,
  ) {
    setBusyExpId(expId);
    try {
      await onTransition(expId, targetStatus, reason);
      setConfirmRollbackId(null);
    } finally {
      setBusyExpId(null);
    }
  }

  return (
    <div className="cp-dev-main-col cp-dev-rsi-root" data-testid="dev-view-rsi">
      {/* Top 4 KPI strip matching Figma 305:83 */}
      <div className="cp-dev-kpi-grid cp-dev-rsi-kpi-grid">
        <article className="cp-dev-kpi-card" data-testid="rsi-kpi-judge">
          <span className="cp-dev-kpi-label">Online Judge 综合评分</span>
          <strong className="cp-dev-kpi-value cp-dev-tabular">
            {fmtScore(judge?.avg_overall_score)} / 5.0
          </strong>
          <span className="cp-dev-kpi-sub cp-dev-tabular">
            已评 {judge?.total_evaluated ?? 0} 条 · 同源裁判占比{" "}
            {fmtPct(judge?.same_family_ratio)}
          </span>
        </article>

        <article className="cp-dev-kpi-card" data-testid="rsi-kpi-fuse">
          <span className="cp-dev-kpi-label">Judge 安全熔断器</span>
          <strong className="cp-dev-kpi-value">
            <span
              className={`cp-dev-status-pill ${fuse?.tripped ? "is-err" : "is-ok"}`}
              data-testid="rsi-fuse-badge"
            >
              <span className="cp-dev-dot" />
              {fuse?.tripped ? `已熔断 (${fuse.reason || "limit"})` : "运行正常"}
            </span>
          </strong>
          <span className="cp-dev-kpi-sub cp-dev-tabular">
            近1h {fuse?.hourly_calls ?? 0}/{fuse?.hourly_max_calls ?? 200} 次 · 今日 ¥
            {(fuse?.daily_cost_cny ?? 0).toFixed(2)}/¥
            {(fuse?.daily_max_cny ?? 30).toFixed(0)}
          </span>
        </article>

        <article className="cp-dev-kpi-card" data-testid="rsi-kpi-queue">
          <span className="cp-dev-kpi-label">异步评测队列</span>
          <strong className="cp-dev-kpi-value cp-dev-tabular">
            {pendingCount} 待处理
          </strong>
          <span className="cp-dev-kpi-sub cp-dev-tabular">
            完成 {completedCount} · 熔断跳过 {skippedFuseCount} · 失败 {failedCount}
          </span>
        </article>

        <article className="cp-dev-kpi-card" data-testid="rsi-kpi-experiments">
          <span className="cp-dev-kpi-label">灰度与观察期实验</span>
          <strong className="cp-dev-kpi-value cp-dev-tabular">
            {activeExperiments.length} 进行中
          </strong>
          <span className="cp-dev-kpi-sub cp-dev-tabular">
            总计 {experiments.length} 项实验 · 低分待处理 {lowEvals.length} 条
          </span>
        </article>
      </div>

      {/* 4D Dimension Averages + Top Failure Tags */}
      <section className="cp-dev-card">
        <div className="cp-dev-card-head">
          <div>
            <h3>Online Judge 4D 维度与高频失分标签</h3>
            <span className="cp-dev-card-sub">
              100% 异步低优先级评分（零用户延迟），覆盖 study_chat / exam_generation / exam_scoring
            </span>
          </div>
          <div className="cp-dev-action-row">
            <button type="button" className="cp-dev-btn" onClick={onCopyPullCommand}>
              复制 rsi_cli pull 命令
            </button>
            <button type="button" className="cp-dev-btn" disabled={loading} onClick={onRefresh}>
              刷新实验台
            </button>
          </div>
        </div>

        <div className="cp-dev-rsi-dim-strip">
          {Object.entries(judge?.dimension_averages ?? {}).length === 0 ? (
            <span className="cp-dev-card-sub">暂无维度评分数据</span>
          ) : (
            Object.entries(judge?.dimension_averages ?? {}).map(([dim, score]) => (
              <div key={dim} className="cp-dev-rsi-dim-chip cp-dev-tabular">
                <span className="cp-dev-rsi-dim-name">{dim}</span>
                <strong>{score.toFixed(2)}</strong>
              </div>
            ))
          )}
        </div>

        {(judge?.top_failure_tags?.length ?? 0) > 0 && (
          <div className="cp-dev-pill-row">
            {judge!.top_failure_tags.map((item) => (
              <span key={item.tag} className="cp-dev-tag-chip cp-dev-tabular">
                {item.tag} × {item.count}
              </span>
            ))}
          </div>
        )}
      </section>

      {/* Active & Recent Experiments (Control vs Canary + Promote / Rollback) */}
      <section className="cp-dev-card" data-testid="rsi-experiments-section">
        <div className="cp-dev-card-head">
          <div>
            <h3>RSI 灰度实验与发布观察期（Control vs Canary）</h3>
            <span className="cp-dev-card-sub">
              Tier 1 支持工作区哈希灰度与毫秒级热回滚；Tier 2 由 24h Soak Watchdog 自动守护
            </span>
          </div>
        </div>

        {experiments.length === 0 ? (
          <p className="cp-dev-empty">
            暂无 RSI 实验记录。通过 Antigravity 运行 rsi-flywheel 后可在此管理放量与回滚。
          </p>
        ) : (
          <div className="cp-dev-rsi-exp-list">
            {experiments.map((exp) => {
              const nextStage = nextPromoteStage(exp);
              const canRollback =
                exp.status !== "COMPLETED" && exp.status !== "ROLLED_BACK";
              const isBusy = busyExpId === exp.id;
              const isConfirming = confirmRollbackId === exp.id;
              const comp = exp.comparison;
              const controlLabel =
                exp.tier === "tier1_config"
                  ? "Control (Baseline)"
                  : `Baseline (${exp.baseline_release_sha?.slice(0, 7) || "prev"})`;
              const canaryLabel =
                exp.tier === "tier1_config"
                  ? `Canary (${exp.traffic_pct}%)`
                  : `Candidate (${exp.release_sha?.slice(0, 7) || "curr"})`;

              return (
                <article
                  key={exp.id}
                  className="cp-dev-rsi-exp-card"
                  data-testid={`rsi-exp-card-${exp.id}`}
                >
                  <div className="cp-dev-rsi-exp-head">
                    <div className="cp-dev-rsi-exp-meta">
                      <span className="cp-dev-tag-chip">
                        {exp.tier === "tier1_config" ? "Tier 1 参数灰度" : "Tier 2 架构发布"}
                      </span>
                      <span className={`cp-dev-status-pill ${statusPillClass(exp.status)}`}>
                        <span className="cp-dev-dot" />
                        {exp.status}
                      </span>
                      <strong className="cp-dev-rsi-exp-slug">{exp.slug}</strong>
                      <span className="cp-dev-card-sub">{exp.target_domain}</span>
                    </div>

                    <div className="cp-dev-rsi-exp-actions">
                      {nextStage && (
                        <button
                          type="button"
                          className="cp-dev-btn is-primary"
                          disabled={isBusy}
                          data-testid={`rsi-exp-promote-${exp.id}`}
                          onClick={() => void handleAction(exp.id, nextStage.status)}
                        >
                          {nextStage.label}
                        </button>
                      )}
                      {canRollback && !isConfirming && (
                        <button
                          type="button"
                          className="cp-dev-btn is-danger"
                          disabled={isBusy}
                          data-testid={`rsi-exp-rollback-${exp.id}`}
                          onClick={() => setConfirmRollbackId(exp.id)}
                        >
                          紧急回滚
                        </button>
                      )}
                      {canRollback && isConfirming && (
                        <>
                          <button
                            type="button"
                            className="cp-dev-btn is-danger"
                            disabled={isBusy}
                            data-testid={`rsi-exp-confirm-rollback-${exp.id}`}
                            onClick={() =>
                              void handleAction(
                                exp.id,
                                "ROLLED_BACK",
                                "owner_console_emergency_rollback",
                              )
                            }
                          >
                            确认回滚
                          </button>
                          <button
                            type="button"
                            className="cp-dev-btn"
                            disabled={isBusy}
                            onClick={() => setConfirmRollbackId(null)}
                          >
                            取消
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  <p className="cp-dev-rsi-exp-hypothesis">{exp.hypothesis}</p>

                  {exp.rollback_reason && (
                    <div className="cp-dev-rsi-rollback-banner">
                      回滚原因：{exp.rollback_reason}
                    </div>
                  )}

                  {comp && (
                    <div className="cp-dev-rsi-compare-grid">
                      <CohortCell cohort={comp.control} label={controlLabel} />
                      <CohortCell cohort={comp.canary} label={canaryLabel} />
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Low-Score Bad Case Queue */}
      <section className="cp-dev-card" data-testid="rsi-low-score-section">
        <div className="cp-dev-card-head">
          <div>
            <h3>低分 Bad Case 候选队列（Online Judge ≤ 3.0）</h3>
            <span className="cp-dev-card-sub">
              本地使用 rsi_cli.py pull 增量拉取并自动沉淀至 offline dev 回归集
            </span>
          </div>
        </div>
        <div className="cp-dev-table-wrap">
          <table className="cp-dev-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>场景</th>
                <th>Target</th>
                <th>总分</th>
                <th>失分标签</th>
                <th>评语摘要</th>
                <th>Release / Variant</th>
              </tr>
            </thead>
            <tbody>
              {lowEvals.length === 0 ? (
                <tr>
                  <td colSpan={7} className="cp-dev-empty">
                    当前时间窗口内无低分 Online Judge 记录
                  </td>
                </tr>
              ) : (
                lowEvals.map((ev) => (
                  <tr key={ev.id}>
                    <td className="cp-dev-tabular">{fmtShortTime(ev.created_at)}</td>
                    <td>{ev.target_kind}</td>
                    <td className="cp-dev-mono">{ev.target_id}</td>
                    <td className="cp-dev-tabular">
                      <span
                        className={`cp-dev-status-pill ${ev.overall_score <= 2.5 ? "is-err" : "is-warn"}`}
                      >
                        {ev.overall_score.toFixed(1)}
                      </span>
                    </td>
                    <td>
                      <div className="cp-dev-pill-row">
                        {(ev.failure_tags || []).map((tag) => (
                          <span key={tag} className="cp-dev-tag-chip">
                            {tag}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="cp-dev-rsi-rationale">{ev.rationale}</td>
                    <td className="cp-dev-mono">
                      {(ev.release_sha || "dev").slice(0, 7)}
                      {ev.variant ? ` · ${ev.variant}` : ""}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
