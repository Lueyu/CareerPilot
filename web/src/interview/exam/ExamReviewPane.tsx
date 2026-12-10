import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, normalizeError } from "../../api/client";
import ShadowJudgePanel from "../../components/ShadowJudgePanel";
import { sanitizeReviewAnswer } from "../../lib/sanitizeReviewAnswer";
import { ErrorNotice, type ErrorLike } from "../kit/ErrorNotice";
import { Icon } from "../kit/Icon";
import { TactileButton } from "../kit/TactileControls";
import { triggerTactile } from "../kit/tactileFeedback";
import { CodeDiffView } from "./CodeDiffView";
import { MobileBottomSheet } from "../mobile/MobileBottomSheet";
import { useIsMobile } from "../mobile/useMobileViewport";
import "./exam.css";
import {
  answered,
  canonicalFormat,
  chatHref,
  durationLabel,
  errorMessage,
  examHref,
  formatLabel,
  pendingStatuses,
  useCopy,
  type Report,
} from "./examState";

export type ReportQuestion = Report["questions"][number];
export type VerdictFilter = "ALL" | "WRONG" | "PARTIAL" | "CORRECT" | "UNKNOWN";

export interface ExamReviewAskPayload {
  examId: number;
  examTitle: string;
  orderNo: number | null;
  questionTitle?: string | null;
  verdict?: string | null;
  rubricCriterion?: string | null;
  prompt: string;
}

export interface ExamReviewPaneProps {
  examId: number;
  initialReport?: Report | null;
  activeOrderNo?: number | null;
  compact?: boolean;
  originSessionId?: number | null;
  onAskQuestion?: (payload: ExamReviewAskPayload) => void;
  onReportLoaded?: (report: Report) => void;
  onClose?: () => void;
}

export function submittedValue(question: ReportQuestion) {
  const ans = question.answer;
  if (!ans) return undefined;
  const fmt = canonicalFormat(question.answer_format ?? question.qtype);
  if (fmt === "single_choice") return ans.choice_index;
  if (fmt === "multi_choice" || fmt === "fill_blank" || fmt === "spot_bug" || fmt === "case_proposal") {
    return ans.structured_answer ?? ans.text_answer ?? ans.choice_index;
  }
  return ans.text_answer;
}

export function verdictOf(question: ReportQuestion): string {
  return answered(submittedValue(question))
    ? (question.answer?.verdict ?? "UNKNOWN")
    : "UNANSWERED";
}

export function verdictTier(verdict: string): "PASS" | "PARTIAL" | "WRONG" | "UNKNOWN" {
  if (verdict === "CORRECT") return "PASS";
  if (verdict === "PARTIAL") return "PARTIAL";
  if (verdict === "WRONG" || verdict === "UNANSWERED") return "WRONG";
  return "UNKNOWN";
}

function verdictLabel(verdict: string, copy: ReturnType<typeof useCopy>) {
  switch (verdict) {
    case "CORRECT":
      return copy("完全达标 · PASS", "Pass");
    case "PARTIAL":
      return copy("部分覆盖 · PARTIAL", "Partial");
    case "WRONG":
      return copy("失分缺口 · WRONG", "Gap");
    case "UNANSWERED":
      return copy("未作答 · WRONG", "Unanswered");
    default:
      return copy("未评分 · UNKNOWN", "Unscored");
  }
}

export function formatSubmittedDisplay(
  question: ReportQuestion,
  copy: ReturnType<typeof useCopy>,
): string {
  const fmt = canonicalFormat(question.answer_format ?? question.qtype);
  const ans = question.answer;
  if (!ans) return "";
  if (fmt === "single_choice") {
    const idx = ans.choice_index;
    if (typeof idx === "number" && question.options?.[idx] !== undefined) {
      return `${String.fromCharCode(65 + idx)}. ${question.options[idx]}`;
    }
    return "";
  }
  if (fmt === "multi_choice") {
    const picks = ans.structured_answer?.choice_indices ?? [];
    if (!picks.length) return "";
    return picks
      .map((i) => `${String.fromCharCode(65 + i)}. ${question.options?.[i] ?? ""}`)
      .join("\n");
  }
  if (fmt === "fill_blank") {
    const blanks = ans.structured_answer?.blanks ?? [];
    if (!blanks.some((b) => b.trim())) return "";
    return blanks
      .map((b, idx) => `${copy(`空位 ${idx + 1}`, `Slot ${idx + 1}`)}: ${b || "—"}`)
      .join("\n");
  }
  if (fmt === "spot_bug") {
    const sa = ans.structured_answer;
    const parts: string[] = [];
    const idx = sa?.choice_index ?? ans.choice_index;
    if (typeof idx === "number" && question.options?.[idx]) {
      parts.push(`${String.fromCharCode(65 + idx)}. ${question.options[idx]}`);
    }
    const reason = (sa?.reason ?? ans.text_answer ?? "").trim();
    if (reason) parts.push(reason);
    return parts.join("\n");
  }
  if (fmt === "case_proposal" && ans.structured_answer?.sections?.length) {
    return ans.structured_answer.sections
      .map((sec) => `${sec.title}\n${sec.body}`)
      .join("\n\n");
  }
  return ans.text_answer ?? "";
}

function storedReference(html: string) {
  return sanitizeReviewAnswer(html)
    .replace(/<a\b[^>]*>/gi, "<span>")
    .replace(/<\/a\s*>/gi, "</span>");
}

function ratioTone(ratio: number | null): "pass" | "partial" | "wrong" | "unknown" {
  if (ratio == null) return "unknown";
  if (ratio >= 0.8) return "pass";
  if (ratio >= 0.5) return "partial";
  return "wrong";
}

export function ExamReviewPane({
  examId,
  initialReport = null,
  activeOrderNo = null,
  compact = false,
  originSessionId,
  onAskQuestion,
  onReportLoaded,
  onClose,
}: ExamReviewPaneProps) {
  const copy = useCopy();
  const isMobile = useIsMobile();
  const navigate = useNavigate();
  const [report, setReport] = useState<Report | null>(initialReport);
  const [error, setError] = useState<ErrorLike>(null);
  const [revision, setRevision] = useState(0);
  const [expandedOrder, setExpandedOrder] = useState<number | null>(activeOrderNo ?? null);
  const [mobileDetailOrder, setMobileDetailOrder] = useState<number | null>(null);
  const [filter, setFilter] = useState<VerdictFilter>("ALL");
  const [skillFilter, setSkillFilter] = useState<string | null>(null);
  const [rescoring, setRescoring] = useState(false);
  const [retestingKey, setRetestingKey] = useState<string | null>(null);
  const [retestError, setRetestError] = useState<ErrorLike>(null);
  const actionRef = useRef(false);
  const onReportLoadedRef = useRef(onReportLoaded);
  onReportLoadedRef.current = onReportLoaded;

  useEffect(() => {
    if (initialReport) {
      setReport(initialReport);
      onReportLoadedRef.current?.(initialReport);
    }
  }, [initialReport]);

  useEffect(() => {
    if (activeOrderNo != null) {
      setExpandedOrder(activeOrderNo);
    }
  }, [activeOrderNo]);

  useEffect(() => {
    if (initialReport) return;
    let ignore = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const result = await api.get<Report>(`/exams/${examId}/report`);
        if (ignore) return;
        if (result.id !== examId || !Array.isArray(result.questions)) {
          throw new Error(
            copy(
              "此答卷没有可显示的考试报告。",
              "This attempt has no report available.",
            ),
          );
        }
        setReport(result);
        setError(null);
        onReportLoadedRef.current?.(result);
        if (pendingStatuses.has(result.status)) {
          timer = setTimeout(load, 1800);
        }
      } catch (failure) {
        if (!ignore) setError(normalizeError(failure, errorMessage(failure)));
      }
    };
    void load();
    return () => {
      ignore = true;
      clearTimeout(timer);
    };
  }, [copy, examId, initialReport, revision]);

  const status = report?.status ?? "";
  const loading = !report && !error;
  const origin = report?.origin_session_id ?? originSessionId ?? undefined;
  const practice = (report?.kind ?? "") === "practice";

  const counts = useMemo(() => {
    const list = report?.questions ?? [];
    let pass = 0;
    let partial = 0;
    let wrong = 0;
    let unknown = 0;
    for (const q of list) {
      const tier = verdictTier(verdictOf(q));
      if (tier === "PASS") pass += 1;
      else if (tier === "PARTIAL") partial += 1;
      else if (tier === "WRONG") wrong += 1;
      else unknown += 1;
    }
    return { total: list.length, pass, partial, wrong, unknown };
  }, [report?.questions]);

  const sortedFilteredQuestions = useMemo(() => {
    const list = [...(report?.questions ?? [])];
    const rank = (q: ReportQuestion) => {
      const tier = verdictTier(verdictOf(q));
      if (tier === "WRONG") return 0;
      if (tier === "PARTIAL") return 1;
      if (tier === "UNKNOWN") return 2;
      return 3;
    };
    list.sort((a, b) => rank(a) - rank(b) || a.order_no - b.order_no);
    return list.filter((q) => {
      if (skillFilter) {
        const matchesSkill =
          q.skill_key === skillFilter ||
          q.skill === skillFilter;
        if (!matchesSkill) return false;
      }
      if (filter === "ALL") return true;
      const tier = verdictTier(verdictOf(q));
      if (filter === "WRONG") return tier === "WRONG";
      if (filter === "PARTIAL") return tier === "PARTIAL";
      if (filter === "UNKNOWN") return tier === "UNKNOWN";
      return tier === "PASS";
    });
  }, [report?.questions, filter, skillFilter]);

  const elapsed =
    (Date.parse(report?.submitted_at ?? "") - Date.parse(report?.started_at ?? "")) / 1000;
  const gapCount = counts.wrong + counts.partial;

  const rescore = async () => {
    if (actionRef.current) return;
    actionRef.current = true;
    setRescoring(true);
    setError(null);
    try {
      await api.post(`/exams/${examId}/rescore`);
      setRevision((v) => v + 1);
    } catch (failure) {
      setError(normalizeError(failure, errorMessage(failure)));
    } finally {
      actionRef.current = false;
      setRescoring(false);
    }
  };

  function dispatchAsk(payload: ExamReviewAskPayload) {
    if (onAskQuestion) {
      onAskQuestion(payload);
      return;
    }
    const qs = new URLSearchParams();
    qs.set("report", String(payload.examId));
    if (payload.orderNo != null) qs.set("focus", String(payload.orderNo));
    if (payload.rubricCriterion) qs.set("rubric", payload.rubricCriterion);
    qs.set("prompt", payload.prompt);
    navigate(`/chat${origin ? `/${origin}` : ""}?${qs.toString()}`);
  }

  async function startMicroRetest(skillKey?: string | null, skillName?: string | null) {
    const tag = skillKey || skillName || "priority";
    if (retestingKey) return;
    setRetestingKey(tag);
    setRetestError(null);
    try {
      const created = await api.post<{ id: number }>("/exams", {
        kind: "focused",
        question_count: 2,
        duration_minutes: 10,
        skill_key: skillKey || undefined,
      });
      if (created?.id) {
        navigate(examHref(created.id, false, origin));
        return;
      }
      navigate(examHref(undefined, false, origin, skillKey || skillName || undefined));
    } catch {
      // Bank may not have unused questions for this skill; gracefully open AI Live Exam config pre-filled
      navigate(examHref(undefined, false, origin, skillName || skillKey || undefined));
    } finally {
      setRetestingKey(null);
    }
  }

  const prioritySkillKey =
    report?.overall?.priority?.skill_key ??
    report?.skill_breakdown?.find((s) => (s.ratio ?? 1) < 0.8)?.skill_key ??
    null;
  const prioritySkillName =
    report?.overall?.priority?.skill_name ??
    report?.skill_breakdown?.find((s) => (s.ratio ?? 1) < 0.8)?.skill_name ??
    null;

  return (
    <section
      className={`cp-review-pane${compact ? " is-compact" : ""}`}
      data-testid={`exam-review-pane-${examId}`}
      aria-label={copy(`考试 #${examId} 交互式诊断报告`, `Exam #${examId} interactive diagnostic report`)}
    >
      {compact && (
        <header className="cp-review-pane-head">
          <div className="cp-review-pane-title">
            <span className="cp-review-pane-badge cp-tabular">#{examId}</span>
            <div className="cp-review-pane-title-copy">
              <h2>{report?.title || copy(`考试报告 #${examId}`, `Exam Report #${examId}`)}</h2>
              <small className="cp-tabular">
                {report?.score != null ? `${report.score}%` : "—"}
                {report?.gained_points != null && report?.total_points != null
                  ? ` · ${report.gained_points}/${report.total_points}`
                  : ""}
                {Number.isFinite(elapsed) && elapsed >= 0 ? ` · ${durationLabel(elapsed)}` : ""}
              </small>
            </div>
          </div>
          <div className="cp-review-pane-head-actions">
            {status === "COMPLETED" && (
              <button
                type="button"
                className="cp-btn cp-btn--secondary cp-btn--sm"
                disabled={Boolean(retestingKey)}
                onClick={() => void startMicroRetest(prioritySkillKey, prioritySkillName)}
              >
                <Icon name="sparkles" size={13} />
                <span>
                  {retestingKey
                    ? copy("生成微复测…", "Starting…")
                    : copy("2 题定向微复测", "2Q Micro-Retest")}
                </span>
              </button>
            )}
            <Link
              className="cp-btn cp-btn--ghost cp-btn--sm"
              to={examHref(examId, true, origin)}
              title={copy("全屏打开考试报告", "Open full report page")}
            >
              {copy("全屏 ↗", "Full ↗")}
            </Link>
            {onClose && (
              <button
                type="button"
                className="cp-btn cp-btn--ghost cp-btn--sm"
                onClick={onClose}
                aria-label={copy("收起考试面板", "Close exam pane")}
              >
                <Icon name="close" size={14} />
              </button>
            )}
          </div>
        </header>
      )}

      <div className="cp-review-pane-body">
        {loading && (
          <section className="ia-exam-card">
            <p role="status">{copy("正在读取考试报告与逐题评分…", "Loading exam report & grading…")}</p>
          </section>
        )}

        {error && (
          <section className="ia-exam-card">
            <ErrorNotice error={error} onRetry={() => setRevision((v) => v + 1)} />
          </section>
        )}

        {retestError && <ErrorNotice error={retestError} compact />}

        {report && pendingStatuses.has(status) && (
          <section className="ia-exam-card" role="status">
            <h3>{copy("原答已冻结，后台评分进行中", "Answers locked — scoring in progress")}</h3>
            <p>
              {status === "SCORING_RETRY_WAIT"
                ? copy("评分暂时受阻，系统将自动重试。", "Scoring delayed — automatic retry scheduled.")
                : copy("独立 Worker 正在逐题校验评分，完成后将自动刷新。", "Worker is grading each question.")}
            </p>
            {report.scoring_task && (
              <progress
                value={report.scoring_task.completed_count}
                max={report.scoring_task.total_count || 1}
                aria-label={copy("评分进度", "Scoring progress")}
              />
            )}
          </section>
        )}

        {report && (status === "SCORING_FAILED" || status === "NEEDS_REVIEW") && (
          <section className="ia-exam-card">
            <p role="status">
              {report.scoring_task?.error?.message ||
                copy("报告尚未生成，原答仍然保留。", "Report unavailable. Your answers are preserved.")}
            </p>
            {report.scoring_task?.error?.code === "NOT_CONFIGURED" && (
              <p>
                {copy("简答/代码评分需要在设置中配置可用模型。", "Written/code grading requires an LLM in Settings.")}{" "}
                <Link to="/settings?testLlm=1">{copy("前往设置 →", "Go to Settings →")}</Link>
              </p>
            )}
            {report.scoring_task?.can_retry !== false && (
              <TactileButton
                variant="primary"
                size="sm"
                disabled={rescoring}
                onClick={() => void rescore()}
              >
                {rescoring ? copy("正在重试…", "Retrying…") : copy("重试评分", "Retry scoring")}
              </TactileButton>
            )}
          </section>
        )}

        {report && status === "COMPLETED" && (
          <>
            <section
              className={`cp-report-kpis${compact ? " is-compact" : ""}`}
              aria-label={copy("四态诊断汇总", "Four-state summary")}
            >
              <article className="cp-kpi-card is-pass">
                <span className="cp-kpi-label">{copy("达标通过 (PASS)", "PASS")}</span>
                <strong className="cp-kpi-num cp-tabular">
                  {counts.pass} / {counts.total} {copy("题", "")}
                </strong>
                {!compact && <p>{copy("完整覆盖题目评分细则", "Fully meets rubric criteria")}</p>}
              </article>
              <article className="cp-kpi-card is-partial">
                <span className="cp-kpi-label">{copy("部分覆盖 (PARTIAL)", "PARTIAL")}</span>
                <strong className="cp-kpi-num cp-tabular">
                  {counts.partial} / {counts.total} {copy("题", "")}
                </strong>
                {!compact && <p>{copy("主思路正确，存在遗漏或边界缺口", "Core direction right, missing edge details")}</p>}
              </article>
              <article className="cp-kpi-card is-wrong">
                <span className="cp-kpi-label">{copy("失分缺口 (WRONG)", "WRONG")}</span>
                <strong className="cp-kpi-num cp-tabular">
                  {counts.wrong} / {counts.total} {copy("题", "")}
                </strong>
                {!compact && <p>{copy("存在核心盲区，点击题目直接进入 AI 精讲", "Core gap — click to tutor in chat")}</p>}
              </article>
              {counts.unknown > 0 ? (
                <article className="cp-kpi-card is-unknown" data-testid="kpi-unknown-card">
                  <span className="cp-kpi-label">{copy("未评分 (UNKNOWN)", "UNKNOWN")}</span>
                  <strong className="cp-kpi-num cp-tabular">
                    {counts.unknown} / {counts.total} {copy("题", "")}
                  </strong>
                  {!compact && <p>{copy("评分数据待补全，未误计为失分", "Unscored — honestly separated from WRONG")}</p>}
                </article>
              ) : (
                <article className="cp-kpi-card is-neutral">
                  <span className="cp-kpi-label">{copy("得分与耗时", "SCORE & TIME")}</span>
                  <strong className="cp-kpi-num cp-tabular">
                    {report.score == null ? "—" : `${report.score}%`}
                    {Number.isFinite(elapsed) && elapsed >= 0 ? ` · ${durationLabel(elapsed)}` : ""}
                  </strong>
                  {!compact && (
                    <p>
                      {practice
                        ? copy("练习回顾模式（不更新画像）", "Practice only (profile unchanged)")
                        : copy("符合条件的独立作答已计入画像", "Eligible independent evidence recorded")}
                    </p>
                  )}
                </article>
              )}
            </section>

            {report.skill_breakdown && report.skill_breakdown.length > 0 && (
              <section
                className="cp-skill-breakdown"
                data-testid="exam-skill-breakdown"
                aria-label={copy("能力域得分拆解", "Skill domain breakdown")}
              >
                <div className="cp-skill-breakdown-head">
                  <h3>{copy("能力域掌握度（点击可筛选题目）", "Skill mastery breakdown (click to filter)")}</h3>
                  {skillFilter && (
                    <button
                      type="button"
                      className="cp-skill-clear-btn"
                      onClick={() => setSkillFilter(null)}
                    >
                      {copy("显示全部能力域", "Show all domains")}
                    </button>
                  )}
                </div>
                <div className="cp-skill-bars">
                  {report.skill_breakdown.map((sk) => {
                    const pct = sk.ratio != null ? Math.round(sk.ratio * 100) : null;
                    const tone = ratioTone(sk.ratio);
                    const isSelected = skillFilter === sk.skill_key || skillFilter === sk.skill_name;
                    return (
                      <div
                        key={sk.skill_key}
                        className={`cp-skill-bar-row${isSelected ? " is-selected" : ""}`}
                      >
                        <button
                          type="button"
                          className="cp-skill-bar-trigger"
                          aria-pressed={isSelected}
                          onClick={() => {
                            triggerTactile("tick");
                            setSkillFilter((cur) => (cur === sk.skill_key ? null : sk.skill_key));
                          }}
                        >
                          <div className="cp-skill-bar-label">
                            <strong>{sk.skill_name}</strong>
                            <span className="cp-tabular">
                              {pct != null ? `${pct}%` : copy("未评分", "N/A")} · {sk.q_count} {copy("题", "Q")}
                            </span>
                          </div>
                          <div className="cp-skill-bar-track">
                            <div
                              className={`cp-skill-bar-fill is-${tone}`}
                              style={{ width: `${pct != null ? Math.max(4, Math.min(100, pct)) : 0}%` }}
                            />
                          </div>
                        </button>
                        {(sk.ratio ?? 1) < 0.9 && (
                          <button
                            type="button"
                            className="cp-skill-retest-btn"
                            disabled={Boolean(retestingKey)}
                            onClick={() => void startMicroRetest(sk.skill_key, sk.skill_name)}
                            title={copy(`围绕「${sk.skill_name}」生成 2 题定向微复测`, `Start 2Q micro-retest on ${sk.skill_name}`)}
                          >
                            {copy("微复测", "Retest")}
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {report.overall?.priority?.advice && (
              <section className="cp-report-priority">
                <Icon name="target" size={16} />
                <div className="cp-report-priority-copy">
                  <strong>
                    {copy("优先补强域", "Priority domain")} · {report.overall.priority.skill_name}
                  </strong>
                  <p>{report.overall.priority.advice}</p>
                </div>
                {gapCount > 0 && (
                  <button
                    type="button"
                    className="cp-btn cp-btn--primary cp-btn--sm"
                    onClick={() =>
                      dispatchAsk({
                        examId,
                        examTitle: report.title,
                        orderNo: null,
                        prompt: copy(
                          `请结合考试 #${examId}「${report.title}」的整体诊断结果（重点关注 ${gapCount} 道失分/部分覆盖题和优先补强域「${report.overall?.priority?.skill_name ?? ""}」），先给出全局失分归因，再带我逐题复盘。`,
                          `Review exam #${examId} ("${report.title}") focusing on my ${gapCount} gap/partial questions and priority domain "${report.overall?.priority?.skill_name ?? ""}".`,
                        ),
                      })
                    }
                  >
                    {copy("复盘整场考试", "Review whole exam")}
                  </button>
                )}
              </section>
            )}

            <div
              className="cp-report-filters"
              role="group"
              aria-label={copy("按结论筛选", "Filter by verdict")}
            >
              <span>{copy("筛选：", "Filter:")}</span>
              {(
                [
                  { id: "ALL" as const, label: copy(`全部 (${counts.total})`, `All (${counts.total})`), tone: "neutral" },
                  { id: "WRONG" as const, label: copy(`失分 (${counts.wrong})`, `Wrong (${counts.wrong})`), tone: "wrong" },
                  { id: "PARTIAL" as const, label: copy(`部分 (${counts.partial})`, `Partial (${counts.partial})`), tone: "partial" },
                  { id: "CORRECT" as const, label: copy(`达标 (${counts.pass})`, `Pass (${counts.pass})`), tone: "pass" },
                  ...(counts.unknown > 0
                    ? [{ id: "UNKNOWN" as const, label: copy(`未评分 (${counts.unknown})`, `Unknown (${counts.unknown})`), tone: "unknown" }]
                    : []),
                ]
              ).map((pill) => (
                <button
                  key={pill.id}
                  type="button"
                  aria-pressed={filter === pill.id}
                  className={`cp-filter-pill is-${pill.tone}${filter === pill.id ? " is-active" : ""}`}
                  onClick={() => {
                    triggerTactile("tick");
                    setFilter(pill.id);
                  }}
                >
                  {pill.label}
                </button>
              ))}
            </div>

            <ul className="cp-report-cards">
              {sortedFilteredQuestions.map((item) => {
                const verdict = verdictOf(item);
                const tier = verdictTier(verdict);
                const fmt = canonicalFormat(item.answer_format ?? item.qtype);
                const fb = item.answer?.feedback;
                const isExpanded = expandedOrder === item.order_no;
                const isFocused = activeOrderNo === item.order_no;
                const original = formatSubmittedDisplay(item, copy);
                const missedTitles = (fb?.missed_points ?? [])
                  .map((p) => (typeof p === "string" ? p : p.title))
                  .filter(Boolean);
                const hitTitles = (fb?.hit_points ?? [])
                  .map((p) => (typeof p === "string" ? p : p.title))
                  .filter(Boolean);
                const summaryLine =
                  fb?.judge_reasoning ||
                  fb?.advice ||
                  (missedTitles.length
                    ? copy(`缺失要点：${missedTitles.join("；")}`, `Missed: ${missedTitles.join("; ")}`)
                    : copy("已完成逐项校验，点击展开原答、Rubric 与代码对照。", "Graded — expand for answer, rubric & diff."));
                const observation = report.observations?.find((o) => o.order_no === item.order_no);
                const correctSingle =
                  item.correct_choice_index == null
                    ? undefined
                    : item.options?.[item.correct_choice_index];
                const correctMulti = item.correct_choice_indices?.length
                  ? item.correct_choice_indices
                      .map((i) => `${String.fromCharCode(65 + i)}. ${item.options?.[i] ?? ""}`)
                      .join("；")
                  : undefined;

                return (
                  <li
                    key={item.order_no}
                    data-testid={`review-question-card-${item.order_no}`}
                    className={`cp-report-item is-${tier.toLowerCase()}${isExpanded ? " is-expanded" : ""}${isFocused ? " is-focused" : ""}`}
                  >
                    <div
                      className="cp-report-item-head cp-report-item-toggle"
                      role="button"
                      tabIndex={0}
                      aria-expanded={isMobile ? mobileDetailOrder === item.order_no : isExpanded}
                      onClick={() => {
                        if (isMobile) {
                          setMobileDetailOrder(item.order_no);
                        } else {
                          setExpandedOrder((cur) => (cur === item.order_no ? null : item.order_no));
                        }
                      }}
                      onKeyDown={(ev) => {
                        if (ev.key === "Enter" || ev.key === " ") {
                          ev.preventDefault();
                          if (isMobile) {
                            setMobileDetailOrder(item.order_no);
                          } else {
                            setExpandedOrder((cur) => (cur === item.order_no ? null : item.order_no));
                          }
                        }
                      }}
                    >
                      <div className="cp-report-item-title">
                        <strong className="cp-tabular">
                          Q#{String(item.order_no).padStart(2, "0")}
                        </strong>
                        <span className="cp-report-format-chip">{formatLabel(fmt, copy)}</span>
                        {isFocused && (
                          <span className="cp-review-focus-tag">
                            {copy("AI 精讲中", "Tutoring")}
                          </span>
                        )}
                        <h3>{item.title}</h3>
                      </div>
                      <span className={`cp-verdict-pill is-${tier.toLowerCase()} cp-tabular`}>
                        {verdictLabel(verdict, copy)}
                        {item.answer?.points != null
                          ? ` · ${item.answer.points}/${item.answer.max_points}`
                          : ""}
                      </span>
                    </div>

                    <p className="cp-report-item-summary">{summaryLine}</p>

                    <div className="cp-report-item-foot">
                      <span className="cp-report-item-skill">
                        {item.skill ? item.skill : copy("综合考察", "General")}
                        {item.provenance?.ai_live ? ` · ${copy("AI 实时出卷", "AI Live")}` : ""}
                      </span>
                      <div className="cp-report-item-actions">
                        <button
                          type="button"
                          className={`cp-btn ${tier === "PASS" ? "cp-btn--secondary" : "cp-btn--primary"} cp-btn--sm`}
                          data-testid={`ask-question-btn-${item.order_no}`}
                          onClick={() =>
                            dispatchAsk({
                              examId,
                              examTitle: report.title,
                              orderNo: item.order_no,
                              questionTitle: item.title,
                              verdict,
                              prompt:
                                tier === "PASS"
                                  ? copy(
                                      `我在考试 #${examId} 第 ${item.order_no} 题「${item.title.slice(0, 60)}」已达标，请帮我做 L2 生产级深挖追问，检查有没有隐藏的边界或扩展考点。`,
                                      `I passed Q${item.order_no} ("${item.title.slice(0, 60)}") in exam #${examId}. Challenge me with a production-level L2 follow-up on edge cases and tradeoffs.`,
                                    )
                                  : copy(
                                      `请帮我精讲考试 #${examId} 第 ${item.order_no} 题「${item.title.slice(0, 60)}」：对照我的原答和评分细则，指出根因缺口并教我改进。`,
                                      `Teach me Q${item.order_no} ("${item.title.slice(0, 60)}") from exam #${examId}: compare my answer against the rubric, pinpoint gaps, and guide me to fix them.`,
                                    ),
                            })
                          }
                        >
                          {tier === "PASS"
                            ? copy("深入追问 ›", "Deep dive ›")
                            : copy("进入 AI 精讲 →", "Tutor with AI →")}
                        </button>

                        {tier !== "PASS" && (
                          <button
                            type="button"
                            className="cp-btn cp-btn--secondary cp-btn--sm"
                            disabled={Boolean(retestingKey)}
                            onClick={() => void startMicroRetest(item.skill_key, item.skill)}
                          >
                            {copy("同域微复测", "Micro-retest")}
                          </button>
                        )}

                        <TactileButton
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            if (isMobile) {
                              setMobileDetailOrder(item.order_no);
                            } else {
                              setExpandedOrder((cur) => (cur === item.order_no ? null : item.order_no));
                            }
                          }}
                        >
                          {isMobile
                            ? copy("查看逐题诊断 ›", "Open detail ›")
                            : isExpanded
                              ? copy("收起依据 ▴", "Hide evidence ▴")
                              : copy("展开作答与依据 ▾", "View answer & evidence ▾")}
                        </TactileButton>
                      </div>
                    </div>

                    {!isMobile && isExpanded && (
                      <div
                        className="cp-report-accordion-body"
                        data-testid={`review-question-accordion-${item.order_no}`}
                      >
                        {fmt === "code" ? (
                          <CodeDiffView
                            myCode={original}
                            referenceCode={item.reference_answer}
                            language={item.code_language}
                          />
                        ) : (
                          <>
                            <div className="cp-accordion-block">
                              <h4>{copy("我的原答", "My original answer")}</h4>
                              <p className="ia-exam-original">
                                {original.trim()
                                  ? original
                                  : copy("本题未作答。", "This question was unanswered.")}
                              </p>
                            </div>
                            <div className="cp-accordion-block">
                              <h4>{copy("标准答案对比", "Reference answer")}</h4>
                              {correctSingle && (
                                <p>
                                  {copy("正确选项", "Correct option")} · {correctSingle}
                                </p>
                              )}
                              {correctMulti && (
                                <p>
                                  {copy("正确选项集合", "Correct options")} · {correctMulti}
                                </p>
                              )}
                              {item.correct_blanks && item.correct_blanks.length > 0 && (
                                <ul>
                                  {item.correct_blanks.map((slot, idx) => (
                                    <li key={idx}>
                                      <strong>{slot.label || copy(`空位 ${idx + 1}`, `Slot ${idx + 1}`)}</strong>:{" "}
                                      {slot.accepted_keywords.join(" / ")}
                                    </li>
                                  ))}
                                </ul>
                              )}
                              {item.reference_answer ? (
                                <div
                                  className="ia-exam-answer-html"
                                  dangerouslySetInnerHTML={{ __html: storedReference(item.reference_answer) }}
                                />
                              ) : (
                                !correctSingle &&
                                !correctMulti &&
                                !item.correct_blanks?.length && (
                                  <p>{copy("此题暂无已保存的参考答案。", "No saved reference answer.")}</p>
                                )
                              )}
                            </div>
                          </>
                        )}

                        {(hitTitles.length > 0 || missedTitles.length > 0) && (
                          <div className="cp-accordion-points">
                            {hitTitles.length > 0 && (
                              <div className="cp-point-box is-hit">
                                <h4>{copy("已覆盖要点", "Covered")}</h4>
                                <ul>
                                  {hitTitles.map((pt, i) => (
                                    <li key={i}>{pt}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                            {missedTitles.length > 0 && (
                              <div className="cp-point-box is-missed">
                                <h4>{copy("缺失 / 待改进要点", "Missed / Needs work")}</h4>
                                <ul>
                                  {missedTitles.map((pt, i) => (
                                    <li key={i}>{pt}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                          </div>
                        )}

                        {fb?.criterion_scores && fb.criterion_scores.length > 0 && (
                          <div className="cp-accordion-block">
                            <h4>{copy("逐项 Rubric 评分细则", "Per-criterion rubric breakdown")}</h4>
                            <ul className="cp-rubric-list">
                              {fb.criterion_scores.map((criterion) => {
                                const cTitle = criterion.title || criterion.criterion_id;
                                const isFull = criterion.score >= criterion.max_score;
                                return (
                                  <li
                                    key={criterion.criterion_id}
                                    className={`cp-rubric-item${isFull ? " is-full" : " is-gap"}`}
                                  >
                                    <div className="cp-rubric-item-head">
                                      <strong>{cTitle}</strong>
                                      <span className="cp-tabular">
                                        {criterion.score} / {criterion.max_score}
                                      </span>
                                      <button
                                        type="button"
                                        className="cp-rubric-ask-btn"
                                        data-testid={`ask-rubric-${item.order_no}-${criterion.criterion_id}`}
                                        onClick={() =>
                                          dispatchAsk({
                                            examId,
                                            examTitle: report.title,
                                            orderNo: item.order_no,
                                            questionTitle: item.title,
                                            verdict,
                                            rubricCriterion: cTitle,
                                            prompt: copy(
                                              `针对考试 #${examId} 第 ${item.order_no} 题的评分项「${cTitle}」（当前得分 ${criterion.score}/${criterion.max_score}），请单独拆解我为什么没拿满分，以及怎么写/答才能拿满？`,
                                              `For exam #${examId} Q${item.order_no}, rubric criterion "${cTitle}" (${criterion.score}/${criterion.max_score}): break down exactly what I missed and how to achieve full marks.`,
                                            ),
                                          })
                                        }
                                      >
                                        {copy("针对此评分项问 AI →", "Ask AI on this criterion →")}
                                      </button>
                                    </div>
                                    {criterion.reasoning_summary && <p>{criterion.reasoning_summary}</p>}
                                    {criterion.why_not_higher && (
                                      <p className="cp-rubric-why">{criterion.why_not_higher}</p>
                                    )}
                                    {criterion.answer_quotes?.map((qText, qi) => (
                                      <blockquote key={qi}>{qText}</blockquote>
                                    ))}
                                  </li>
                                );
                              })}
                            </ul>
                          </div>
                        )}

                        {(observation?.evidence_interpretation ||
                          item.answer?.evidence_refs?.length ||
                          item.provenance?.question_version) && (
                          <details className="cp-accordion-provenance">
                            <summary>{copy("冻结版本与证据溯源", "Frozen version & provenance")}</summary>
                            {observation?.independent === false && (
                              <p>{copy("此作答未计为独立验证。", "Not counted as independent evidence.")}</p>
                            )}
                            {observation?.evidence_interpretation && (
                              <p>{observation.evidence_interpretation}</p>
                            )}
                            {!!item.answer?.evidence_refs?.length && (
                              <p className="cp-tabular">
                                {copy("证据编号", "Evidence refs")} · {item.answer.evidence_refs.join(" · ")}
                              </p>
                            )}
                            {item.provenance?.question_version && (
                              <p className="cp-tabular">
                                <code>{item.short_code}</code> · <code>{item.provenance.question_version}</code>
                                {item.provenance.rubric_version
                                  ? ` · rubric:${item.provenance.rubric_version}`
                                  : ""}
                              </p>
                            )}
                          </details>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </>
        )}

        {report &&
          !practice &&
          ["COMPLETED", "SCORING_FAILED", "NEEDS_REVIEW", "FROZEN"].includes(status) && (
            <ShadowJudgePanel examId={examId} />
          )}
      </div>

      {isMobile &&
        mobileDetailOrder != null &&
        report &&
        (() => {
          const item = report.questions.find((q) => q.order_no === mobileDetailOrder);
          if (!item) return null;
          const verdict = verdictOf(item);
          const tier = verdictTier(verdict);
          const fmt = canonicalFormat(item.answer_format ?? item.qtype);
          const original = formatSubmittedDisplay(item, copy);
          const fb = item.answer?.feedback;
          const hitTitles = (fb?.hit_points ?? [])
            .map((p) => (typeof p === "string" ? p : p.title))
            .filter(Boolean);
          const missedTitles = (fb?.missed_points ?? [])
            .map((p) => (typeof p === "string" ? p : p.title))
            .filter(Boolean);
          const correctSingle =
            item.correct_choice_index == null ? undefined : item.options?.[item.correct_choice_index];
          const correctMulti = item.correct_choice_indices?.length
            ? item.correct_choice_indices
                .map((i) => `${String.fromCharCode(65 + i)}. ${item.options?.[i] ?? ""}`)
                .join("；")
            : undefined;

          return (
            <MobileBottomSheet
              open
              fullHeight
              onClose={() => setMobileDetailOrder(null)}
              title={copy(
                `第 ${item.order_no} / ${report.questions.length} 题 · 逐题诊断`,
                `Q#${item.order_no} / ${report.questions.length} · Detail`,
              )}
              subtitle={`${verdictLabel(verdict, copy)}${
                item.answer?.points != null
                  ? ` · ${item.answer.points}/${item.answer.max_points}`
                  : ""
              }${item.skill ? ` · ${item.skill}` : ""}`}
              testId={`mobile-question-detail-${item.order_no}`}
              closeLabel={copy("返回诊断报告", "Back to report")}
              footer={
                <div className="cp-m-qdetail-foot">
                  <button
                    type="button"
                    className="cp-btn cp-btn--primary cp-btn--md cp-m-qdetail-cta"
                    data-testid={`mobile-detail-ask-question-${item.order_no}`}
                    onClick={() => {
                      setMobileDetailOrder(null);
                      dispatchAsk({
                        examId,
                        examTitle: report.title,
                        orderNo: item.order_no,
                        questionTitle: item.title,
                        verdict,
                        prompt:
                          tier === "PASS"
                            ? copy(
                                `我在考试 #${examId} 第 ${item.order_no} 题「${item.title.slice(0, 60)}」已达标，请帮我做 L2 生产级深挖追问，检查有没有隐藏的边界或扩展考点。`,
                                `I passed Q${item.order_no} ("${item.title.slice(0, 60)}") in exam #${examId}. Challenge me with a production-level L2 follow-up.`,
                              )
                            : copy(
                                `请帮我精讲考试 #${examId} 第 ${item.order_no} 题「${item.title.slice(0, 60)}」：对照我的原答和评分细则，指出根因缺口并教我改进。`,
                                `Teach me Q${item.order_no} ("${item.title.slice(0, 60)}") from exam #${examId}: compare my answer against the rubric and guide me to fix gaps.`,
                              ),
                      });
                    }}
                  >
                    {tier === "PASS"
                      ? copy("带此题进入 L2 深挖追问 →", "Deep dive with AI →")
                      : copy("带此题聚焦进入 AI 精讲 →", "Tutor this question with AI →")}
                  </button>
                </div>
              }
            >
              <div className="cp-m-qdetail-body">
                <div className="cp-m-qdetail-head">
                  <span className={`cp-verdict-pill is-${tier.toLowerCase()} cp-tabular`}>
                    {verdictLabel(verdict, copy)}
                    {item.answer?.points != null
                      ? ` · ${item.answer.points}/${item.answer.max_points}`
                      : ""}
                  </span>
                  <span className="cp-report-format-chip">{formatLabel(fmt, copy)}</span>
                </div>
                <h3 className="cp-m-qdetail-title">{item.title}</h3>

                {fmt === "code" ? (
                  <CodeDiffView
                    myCode={original}
                    referenceCode={item.reference_answer}
                    language={item.code_language}
                  />
                ) : (
                  <>
                    <div className="cp-accordion-block">
                      <h4>{copy("我的原答", "My original answer")}</h4>
                      <p className="ia-exam-original">
                        {original.trim()
                          ? original
                          : copy("本题未作答。", "This question was unanswered.")}
                      </p>
                    </div>
                    <div className="cp-accordion-block">
                      <h4>{copy("标准答案对比", "Reference answer")}</h4>
                      {correctSingle && (
                        <p>
                          {copy("正确选项", "Correct option")} · {correctSingle}
                        </p>
                      )}
                      {correctMulti && (
                        <p>
                          {copy("正确选项集合", "Correct options")} · {correctMulti}
                        </p>
                      )}
                      {item.reference_answer ? (
                        <div
                          className="ia-exam-answer-html"
                          dangerouslySetInnerHTML={{ __html: storedReference(item.reference_answer) }}
                        />
                      ) : (
                        !correctSingle &&
                        !correctMulti && (
                          <p>{copy("此题暂无已保存的参考答案。", "No saved reference answer.")}</p>
                        )
                      )}
                    </div>
                  </>
                )}

                {(hitTitles.length > 0 || missedTitles.length > 0) && (
                  <div className="cp-accordion-points">
                    {hitTitles.length > 0 && (
                      <div className="cp-point-box is-hit">
                        <h4>{copy("已覆盖要点", "Covered")}</h4>
                        <ul>
                          {hitTitles.map((pt, i) => (
                            <li key={i}>{pt}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {missedTitles.length > 0 && (
                      <div className="cp-point-box is-missed">
                        <h4>{copy("缺失 / 待改进要点", "Missed / Needs work")}</h4>
                        <ul>
                          {missedTitles.map((pt, i) => (
                            <li key={i}>{pt}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                )}

                {fb?.criterion_scores && fb.criterion_scores.length > 0 && (
                  <div className="cp-accordion-block">
                    <h4>{copy("逐项 Rubric 评分细则", "Per-criterion rubric breakdown")}</h4>
                    <ul className="cp-rubric-list">
                      {fb.criterion_scores.map((criterion) => {
                        const cTitle = criterion.title || criterion.criterion_id;
                        const isFull = criterion.score >= criterion.max_score;
                        return (
                          <li
                            key={criterion.criterion_id}
                            className={`cp-rubric-item${isFull ? " is-full" : " is-gap"}`}
                          >
                            <div className="cp-rubric-item-head">
                              <strong>{cTitle}</strong>
                              <span className="cp-tabular">
                                {criterion.score} / {criterion.max_score}
                              </span>
                              <button
                                type="button"
                                className="cp-rubric-ask-btn"
                                data-testid={`mobile-ask-rubric-${item.order_no}-${criterion.criterion_id}`}
                                onClick={() => {
                                  setMobileDetailOrder(null);
                                  dispatchAsk({
                                    examId,
                                    examTitle: report.title,
                                    orderNo: item.order_no,
                                    questionTitle: item.title,
                                    verdict,
                                    rubricCriterion: cTitle,
                                    prompt: copy(
                                      `针对考试 #${examId} 第 ${item.order_no} 题的评分项「${cTitle}」（当前得分 ${criterion.score}/${criterion.max_score}），请单独拆解我为什么没拿满分，以及怎么写/答才能拿满？`,
                                      `For exam #${examId} Q${item.order_no}, rubric criterion "${cTitle}" (${criterion.score}/${criterion.max_score}): break down what I missed and how to get full marks.`,
                                    ),
                                  });
                                }}
                              >
                                {copy("追问此项 →", "Ask AI →")}
                              </button>
                            </div>
                            {criterion.reasoning_summary && <p>{criterion.reasoning_summary}</p>}
                            {criterion.why_not_higher && (
                              <p className="cp-rubric-why">{criterion.why_not_higher}</p>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                )}
              </div>
            </MobileBottomSheet>
          );
        })()}
    </section>
  );
}
