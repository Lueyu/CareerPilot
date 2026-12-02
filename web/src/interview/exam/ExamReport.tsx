import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, normalizeError } from "../../api/client";
import ShadowJudgePanel from "../../components/ShadowJudgePanel";
import { sanitizeReviewAnswer } from "../../pages/BankReviewQueue";
import { ErrorNotice, type ErrorLike } from "../kit/ErrorNotice";
import { Icon } from "../kit/Icon";
import { TactileButton } from "../kit/TactileControls";
import { triggerTactile } from "../kit/tactileFeedback";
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
  type Attempt,
  type Report,
} from "./examState";

type ReportQuestion = Report["questions"][number];
type VerdictFilter = "ALL" | "WRONG" | "PARTIAL" | "CORRECT";

function submittedValue(question: ReportQuestion) {
  const ans = question.answer;
  if (!ans) return undefined;
  const fmt = canonicalFormat(question.answer_format ?? question.qtype);
  if (fmt === "single_choice") return ans.choice_index;
  if (fmt === "multi_choice" || fmt === "fill_blank" || fmt === "spot_bug") {
    return ans.structured_answer ?? ans.text_answer ?? ans.choice_index;
  }
  return ans.text_answer;
}

function verdictOf(question: ReportQuestion): string {
  return answered(submittedValue(question))
    ? (question.answer?.verdict ?? "UNKNOWN")
    : "UNANSWERED";
}

function verdictTier(verdict: string): "PASS" | "PARTIAL" | "WRONG" | "UNKNOWN" {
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
      return copy("未评分", "Unscored");
  }
}

function formatSubmittedDisplay(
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
  return ans.text_answer ?? "";
}

function storedReference(html: string) {
  return sanitizeReviewAnswer(html)
    .replace(/<a\b[^>]*>/gi, "<span>")
    .replace(/<\/a\s*>/gi, "</span>");
}

function AnswerDetails({
  question,
  title,
  observation,
  onClose,
}: {
  question: ReportQuestion;
  title: string;
  observation?: NonNullable<Report["observations"]>[number];
  onClose: () => void;
}) {
  const copy = useCopy();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);

  const fmt = canonicalFormat(question.answer_format ?? question.qtype);
  const original = formatSubmittedDisplay(question, copy);
  const correctSingle =
    question.correct_choice_index == null
      ? undefined
      : question.options?.[question.correct_choice_index];
  const correctMulti = question.correct_choice_indices?.length
    ? question.correct_choice_indices
        .map((i) => `${String.fromCharCode(65 + i)}. ${question.options?.[i] ?? ""}`)
        .join("；")
    : undefined;
  const feedback = question.answer?.feedback;
  const advice = feedback?.judge_reasoning || feedback?.advice;
  const provenance = question.provenance;
  const project = provenance?.interview_reference;
  const lists = [
    { label: copy("已覆盖", "Covered"), items: feedback?.hit_points },
    { label: copy("待改进", "Missed"), items: feedback?.missed_points },
  ];

  return (
    <dialog
      ref={dialog}
      onCancel={onClose}
      className="ia-exam ia-exam-drawer"
      aria-labelledby="ia-exam-evidence-title"
    >
      <header className="ia-exam-card-heading">
        <span className="cp-exam-pod-icon" aria-hidden="true">
          <Icon name="file" size={16} />
        </span>
        <div>
          <h2 id="ia-exam-evidence-title">
            {copy("评分依据与标准答案", "Scoring evidence and reference answer")}
          </h2>
          <p>
            {title} · {copy(`第 ${question.order_no} 题`, `Q${question.order_no}`)} ·{" "}
            {formatLabel(fmt, copy)}
          </p>
        </div>
        <button
          autoFocus
          className="cp-dialog-close ia-exam-drawer-close"
          type="button"
          onClick={onClose}
          aria-label={copy("关闭评分依据", "Close evidence")}
        >
          <Icon name="close" size={16} />
        </button>
      </header>

      <section>
        <h3>{copy("我的原答", "My original answer")}</h3>
        {fmt === "code" && original.trim() ? (
          <pre className="ia-exam-original ia-exam-code">{original}</pre>
        ) : (
          <p className="ia-exam-original">
            {original.trim() ? original : copy("本题未作答。", "This question was unanswered.")}
          </p>
        )}
      </section>

      <section>
        <h3>{copy("标准答案对比", "Reference answer")}</h3>
        {provenance?.ai_live && (
          <p className="cp-exam-source-tag">
            <Icon name="sparkles" size={13} />
            {copy(
              "来源：AI 实时出卷（已过严格 Schema 与 Rubric 校验）",
              "Source: AI Live Exam (strictly validated)",
            )}
          </p>
        )}
        {project?.project_name && (
          <p>
            {copy("面经来源项目", "Interview source project")} · {project.project_name}
          </p>
        )}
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
        {question.correct_blanks && question.correct_blanks.length > 0 && (
          <ul>
            {question.correct_blanks.map((slot, idx) => (
              <li key={idx}>
                <strong>{slot.label || copy(`空位 ${idx + 1}`, `Slot ${idx + 1}`)}</strong>:{" "}
                {slot.accepted_keywords.join(" / ")}
              </li>
            ))}
          </ul>
        )}
        {question.reference_answer ? (
          <div
            className="ia-exam-answer-html"
            dangerouslySetInnerHTML={{ __html: storedReference(question.reference_answer) }}
          />
        ) : (
          !correctSingle &&
          !correctMulti &&
          !question.correct_blanks?.length && (
            <p>
              {copy("此题暂无已保存的参考答案。", "This question has no saved reference answer.")}
            </p>
          )
        )}
      </section>

      <section>
        <h3>{copy("评分依据", "Scoring evidence")}</h3>
        <p className="cp-tabular">
          {verdictLabel(verdictOf(question), copy)}
          {question.answer?.points != null && (
            <>
              {" "}
              · {question.answer.points} / {question.answer.max_points}
            </>
          )}
          {question.answer?.judge_version && <> · {question.answer.judge_version}</>}
        </p>
        {advice && <p>{advice}</p>}
        {lists.map(
          ({ label, items }) =>
            Boolean(items?.length) && (
              <div key={label}>
                <h4>{label}</h4>
                <ul>
                  {items?.map((point, idx) => (
                    <li key={idx}>{typeof point === "string" ? point : point.title}</li>
                  ))}
                </ul>
              </div>
            ),
        )}
        {feedback?.criterion_scores?.map((criterion) => (
          <details key={criterion.criterion_id}>
            <summary className="cp-tabular">
              {criterion.title || criterion.criterion_id} · {criterion.score} /{" "}
              {criterion.max_score}
            </summary>
            {criterion.reasoning_summary && <p>{criterion.reasoning_summary}</p>}
            {criterion.why_not_higher && <p>{criterion.why_not_higher}</p>}
            {criterion.answer_quotes?.map((quote, idx) => (
              <blockquote key={idx}>{quote}</blockquote>
            ))}
          </details>
        ))}
        {observation?.independent === false && (
          <p>
            {copy("此作答未计为独立验证。", "This answer did not qualify as independent evidence.")}
          </p>
        )}
        {observation?.evidence_interpretation && <p>{observation.evidence_interpretation}</p>}
        {!!question.answer?.evidence_refs?.length && (
          <p className="cp-tabular">
            {copy("证据编号", "Evidence references")} · {question.answer.evidence_refs.join(" · ")}
          </p>
        )}
        {provenance?.question_version && (
          <details>
            <summary>{copy("冻结版本与溯源", "Frozen versions & provenance")}</summary>
            <p>
              {copy("题目", "Question")} · <code>{question.short_code}</code> ·{" "}
              <code>{provenance.question_version}</code>
            </p>
            {provenance.answer_revision != null && (
              <p>
                {copy("原答修订号", "Answer revision")} · {provenance.answer_revision}
              </p>
            )}
            {provenance.rubric_version && (
              <p>
                {copy("评分标准", "Rubric")} · <code>{provenance.rubric_version}</code>
              </p>
            )}
            {project?.source_item_id != null && (
              <p>
                {copy("面经条目", "Interview item")} · #{project.source_item_id}
              </p>
            )}
          </details>
        )}
      </section>
    </dialog>
  );
}

export function ExamReport({ attempt, routeSession }: { attempt: Attempt; routeSession?: number }) {
  const copy = useCopy();
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState<ErrorLike>(null);
  const [revision, setRevision] = useState(0);
  const [openOrder, setOpenOrder] = useState<number>();
  const [filter, setFilter] = useState<VerdictFilter>("ALL");
  const [rescoring, setRescoring] = useState(false);
  const action = useRef(false);
  const status = report?.status ?? attempt.status;
  const origin = report?.origin_session_id ?? attempt.origin_session_id ?? routeSession;
  const loading = !report && !error;
  const practice =
    (report?.kind ?? attempt.kind) === "practice" || Boolean(attempt.interview_set_id);
  const isAiLive =
    attempt.source === "ai_live" ||
    Boolean(report?.questions?.some((q) => q.provenance?.ai_live || q.ai_live));

  useEffect(() => {
    let ignore = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const result = await api.get<Report>(`/exams/${attempt.id}/report`);
        if (ignore) return;
        if (result.id !== attempt.id || !Array.isArray(result.questions)) {
          throw new Error(
            copy(
              "此答卷没有可在这里显示的考试报告。",
              "This attempt has no report available in the exam workspace.",
            ),
          );
        }
        setReport(result);
        setError(null);
        if (pendingStatuses.has(result.status)) timer = setTimeout(load, 1800);
      } catch (failure) {
        if (!ignore) setError(normalizeError(failure, errorMessage(failure)));
      }
    };
    void load();
    return () => {
      ignore = true;
      clearTimeout(timer);
    };
  }, [attempt.id, copy, revision]);

  const rescore = async () => {
    if (action.current) return;
    action.current = true;
    setRescoring(true);
    setError(null);
    try {
      await api.post(`/exams/${attempt.id}/rescore`);
      setRevision((value) => value + 1);
    } catch (failure) {
      setError(normalizeError(failure, errorMessage(failure)));
    } finally {
      action.current = false;
      setRescoring(false);
    }
  };

  const question = report?.questions.find((item) => item.order_no === openOrder);
  const elapsed =
    (Date.parse(report?.submitted_at ?? "") - Date.parse(report?.started_at ?? "")) / 1000;
  const score = report?.score;

  const counts = useMemo(() => {
    const list = report?.questions ?? [];
    let pass = 0;
    let partial = 0;
    let wrong = 0;
    for (const q of list) {
      const tier = verdictTier(verdictOf(q));
      if (tier === "PASS") pass += 1;
      else if (tier === "PARTIAL") partial += 1;
      else wrong += 1;
    }
    return { total: list.length, pass, partial, wrong };
  }, [report?.questions]);

  const sortedFilteredQuestions = useMemo(() => {
    const list = [...(report?.questions ?? [])];
    const rank = (q: ReportQuestion) => {
      const tier = verdictTier(verdictOf(q));
      if (tier === "WRONG") return 0;
      if (tier === "PARTIAL") return 1;
      if (tier === "PASS") return 2;
      return 3;
    };
    list.sort((a, b) => rank(a) - rank(b) || a.order_no - b.order_no);
    if (filter === "ALL") return list;
    return list.filter((q) => {
      const tier = verdictTier(verdictOf(q));
      if (filter === "WRONG") return tier === "WRONG";
      if (filter === "PARTIAL") return tier === "PARTIAL";
      return tier === "PASS";
    });
  }, [report?.questions, filter]);

  const gapCount = counts.wrong + counts.partial;

  return (
    <div className="cp-exam-report-shell">
      <header className="cp-report-topbar">
        <div className="cp-report-top-left">
          <Link className="cp-btn cp-btn--ghost cp-btn--sm" to={chatHref(origin)}>
            <Icon name="arrow-left" size={15} />
            <span>{copy("返回聊天工作台", "Back to chat")}</span>
          </Link>
          <h1 className="cp-report-top-title">
            {report?.title ?? attempt.title} <span className="cp-tabular">(#{attempt.id})</span>
          </h1>
          <span className="cp-report-provenance">
            {practice
              ? copy("自由练习回顾", "Practice review")
              : copy("正式独立证据", "Formal evidence")}
          </span>
          {isAiLive ? (
            <span className="cp-report-provenance is-live">
              <Icon name="sparkles" size={12} />
              {copy("AI 实时出卷", "AI Live")}
            </span>
          ) : null}
        </div>
        <div className="cp-report-top-actions">
          <Link className="cp-btn cp-btn--secondary cp-btn--sm" to={chatHref(origin, attempt.id)}>
            {copy("同步完整报告到聊天", "Sync report to chat")}
          </Link>
          {status === "COMPLETED" && gapCount > 0 ? (
            <Link
              className="cp-btn cp-btn--primary cp-btn--sm"
              to={chatHref(
                origin,
                attempt.id,
                copy(
                  `请结合考试 #${attempt.id} 中的 ${gapCount} 项失分与部分覆盖题，带我逐题复盘并安排针对练习。`,
                  `Review my ${gapCount} gap/partial questions from exam #${attempt.id} and plan targeted follow-up drills.`,
                ),
              )}
            >
              {copy(`带 ${gapCount} 项失分进入专项复盘 →`, `Review ${gapCount} gaps in chat →`)}
            </Link>
          ) : null}
        </div>
      </header>

      <main className="cp-report-main">
        {loading && (
          <section className="ia-exam-card">
            <p role="status">{copy("正在读取评分状态…", "Loading scoring status…")}</p>
          </section>
        )}

        {error && (
          <section className="ia-exam-card">
            <ErrorNotice error={error} onRetry={() => setRevision((v) => v + 1)} />
          </section>
        )}

        {report && pendingStatuses.has(status) && (
          <section className="ia-exam-card" role="status">
            <h2>
              {copy(
                "原答已冻结，后台评分进行中",
                "Answers locked — background scoring in progress",
              )}
            </h2>
            <p>
              {status === "SCORING_RETRY_WAIT"
                ? copy(
                    "评分暂时受阻，系统将自动重试。原答已锁定。",
                    "Scoring is temporarily delayed and will retry automatically.",
                  )
                : copy(
                    "独立 Worker 正在逐题校验与评分，完成后立即呈现三态诊断报告。",
                    "Worker is grading each question; the tri-state report will appear shortly.",
                  )}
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
                copy(
                  "报告尚未生成，原答仍然保留。",
                  "The report is unavailable. Your submitted answers are preserved.",
                )}
            </p>
            {report.scoring_task?.error?.code === "NOT_CONFIGURED" && (
              <p>
                {copy(
                  "简答/代码评分需要在设置中配置可用模型。",
                  "Written/code scoring requires a configured LLM in Settings.",
                )}{" "}
                <Link to="/settings?testLlm=1">{copy("前往设置 →", "Go to Settings →")}</Link>
              </p>
            )}
            {report.scoring_task?.can_retry !== false && (
              <TactileButton
                variant="primary"
                size="md"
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
              className="cp-report-kpis"
              aria-label={copy("三态诊断汇总", "Tri-state summary")}
            >
              <article className="cp-kpi-card is-pass">
                <span className="cp-kpi-label">{copy("达标通过 (PASS)", "PASS")}</span>
                <strong className="cp-kpi-num cp-tabular">
                  {counts.pass} / {counts.total} {copy("题", "")}
                </strong>
                <p>{copy("完整覆盖题目评分细则", "Fully meets rubric criteria")}</p>
              </article>
              <article className="cp-kpi-card is-partial">
                <span className="cp-kpi-label">{copy("部分覆盖 (PARTIAL)", "PARTIAL")}</span>
                <strong className="cp-kpi-num cp-tabular">
                  {counts.partial} / {counts.total} {copy("题", "")}
                </strong>
                <p>
                  {copy(
                    "主思路正确，存在遗漏或边界缺口",
                    "Core direction right, missing edge details",
                  )}
                </p>
              </article>
              <article className="cp-kpi-card is-wrong">
                <span className="cp-kpi-label">{copy("失分缺口 (WRONG)", "WRONG")}</span>
                <strong className="cp-kpi-num cp-tabular">
                  {counts.wrong} / {counts.total} {copy("题", "")}
                </strong>
                <p>
                  {copy("存在核心盲区，优先带入聊天专项攻克", "Core gap — review in chat first")}
                </p>
              </article>
              <article className="cp-kpi-card is-neutral">
                <span className="cp-kpi-label">{copy("得分与耗时", "SCORE & TIME")}</span>
                <strong className="cp-kpi-num cp-tabular">
                  {score == null ? "—" : `${score}%`}
                  {Number.isFinite(elapsed) && elapsed >= 0 ? ` · ${durationLabel(elapsed)}` : ""}
                </strong>
                <p>
                  {practice
                    ? copy("练习回顾模式（不更新画像）", "Practice only (profile unchanged)")
                    : copy(
                        "符合条件的独立作答已计入画像",
                        "Eligible independent evidence recorded",
                      )}
                </p>
              </article>
            </section>

            {report.overall?.priority?.advice && (
              <section className="cp-report-priority">
                <Icon name="target" size={16} />
                <div>
                  <strong>
                    {copy("优先补强域", "Priority domain")} · {report.overall.priority.skill_name}
                  </strong>
                  <p>{report.overall.priority.advice}</p>
                </div>
              </section>
            )}

            <div
              className="cp-report-filters"
              role="group"
              aria-label={copy("按结论筛选", "Filter by verdict")}
            >
              <span>{copy("按结论筛选：", "Filter:")}</span>
              {(
                [
                  {
                    id: "ALL",
                    label: copy(`全部 (${counts.total})`, `All (${counts.total})`),
                    tone: "neutral",
                  },
                  {
                    id: "WRONG",
                    label: copy(`仅看失分缺口 (${counts.wrong})`, `Wrong (${counts.wrong})`),
                    tone: "wrong",
                  },
                  {
                    id: "PARTIAL",
                    label: copy(`部分覆盖 (${counts.partial})`, `Partial (${counts.partial})`),
                    tone: "partial",
                  },
                  {
                    id: "CORRECT",
                    label: copy(`已达标 (${counts.pass})`, `Pass (${counts.pass})`),
                    tone: "pass",
                  },
                ] as const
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
                const missedTitles = (fb?.missed_points ?? [])
                  .map((p) => (typeof p === "string" ? p : p.title))
                  .filter(Boolean);
                const summaryLine =
                  fb?.judge_reasoning ||
                  fb?.advice ||
                  (missedTitles.length
                    ? copy(
                        `缺失要点：${missedTitles.join("；")}`,
                        `Missed: ${missedTitles.join("; ")}`,
                      )
                    : copy(
                        "已完成逐项校验，点击查看完整作答与依据。",
                        "Graded — open details for full evidence.",
                      ));

                return (
                  <li key={item.order_no} className={`cp-report-item is-${tier.toLowerCase()}`}>
                    <div className="cp-report-item-head">
                      <div className="cp-report-item-title">
                        <strong className="cp-tabular">
                          Q#{String(item.order_no).padStart(2, "0")}
                        </strong>
                        <span className="cp-report-format-chip">{formatLabel(fmt, copy)}</span>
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
                        {item.skill ? `${item.skill}` : copy("综合考察", "General")}
                        {item.provenance?.ai_live ? ` · ${copy("AI 实时出卷", "AI Live")}` : ""}
                      </span>
                      <div className="cp-report-item-actions">
                        {tier !== "PASS" ? (
                          <>
                            <Link
                              className="cp-btn cp-btn--primary cp-btn--sm"
                              to={chatHref(
                                origin,
                                attempt.id,
                                copy(
                                  `帮我专项复盘考试 #${attempt.id} 第 ${item.order_no} 题「${item.title.slice(0, 60)}」的失分原因并给出改进框架。`,
                                  `Help me review Q${item.order_no} from exam #${attempt.id}: "${item.title.slice(0, 60)}"`,
                                ),
                              )}
                            >
                              {copy("带入聊天专项复盘", "Review in chat")}
                            </Link>
                            <Link
                              className="cp-btn cp-btn--secondary cp-btn--sm"
                              to={examHref(
                                undefined,
                                false,
                                origin,
                                item.skill_key ?? item.skill ?? undefined,
                              )}
                            >
                              {copy("同域新题复测", "Retest domain")}
                            </Link>
                          </>
                        ) : null}
                        <TactileButton
                          variant="ghost"
                          size="sm"
                          onClick={() => setOpenOrder(item.order_no)}
                        >
                          {copy("查看完整作答与依据 ›", "View answer & evidence ›")}
                        </TactileButton>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          </>
        )}

        {report && !practice && ["COMPLETED", "SCORING_FAILED", "NEEDS_REVIEW", "FROZEN"].includes(status) && (
          <ShadowJudgePanel examId={attempt.id} />
        )}
      </main>

      {question && (
        <AnswerDetails
          question={question}
          title={report?.title ?? attempt.title}
          observation={report?.observations?.find((item) => item.order_no === question.order_no)}
          onClose={() => setOpenOrder(undefined)}
        />
      )}
    </div>
  );
}
