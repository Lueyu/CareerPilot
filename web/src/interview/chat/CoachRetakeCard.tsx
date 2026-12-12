import { useState, type CSSProperties } from "react";
import { api } from "../../api/client";
import { useLocale } from "../../i18n";
import {
  DegradedNoLlmBanner,
  ProvenanceBadge,
  humanizeInternalEnum,
} from "../kit/EditorialProvenance";
import { useIsMobile } from "../mobile/useMobileViewport";

export interface CoachDeliveryIssue {
  habit_id: string;
  user_quote: string;
  coach_tip: string;
  dismiss_action?: string;
  memory_id?: number;
}

export interface CoachRetakeCardData {
  id?: string;
  type: "coach_retake_card";
  title?: string;
  summary?: string;
  content_points: string[];
  script_90s?: string | null;
  evidence_anchors?: string[];
  delivery_issue?: CoachDeliveryIssue | null;
  covered_mode_available?: boolean;
  force_retake?: boolean;
  generation_mode?: string | null;
  degraded?: boolean | null;
  degraded_reason?: string | null;
}

interface CoachRetakeCardProps {
  block: CoachRetakeCardData;
  language?: "zh-CN" | "en";
  sessionId?: number;
  onSubmitRetake?: (payload: {
    session_id?: number;
    user_answer: string;
    covered_mode: boolean;
    force_retake: boolean;
  }) => void | Promise<void>;
  onDismissHabit?: (habit: CoachDeliveryIssue) => void | Promise<void>;
}

const CARD_STYLE: CSSProperties = {
  border: "1px solid var(--cp-border-default, #DDD7C8)",
  borderRadius: 12,
  padding: 14,
  background: "var(--cp-bg-surface, #FAF8F3)",
  color: "var(--cp-text-primary, inherit)",
  display: "flex",
  flexDirection: "column",
  gap: 10,
  minWidth: 0,
  maxWidth: "100%",
  overflowWrap: "anywhere",
};

export function CoachRetakeCard({
  block,
  language,
  sessionId,
  onSubmitRetake,
  onDismissHabit,
}: CoachRetakeCardProps) {
  const ctxLocale = useLocale();
  const lang = language || (ctxLocale === "en" ? "en" : "zh-CN");
  const isEn = lang === "en";

  const [coveredMode, setCoveredMode] = useState(false);
  const [retakeText, setRetakeText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submittedNotice, setSubmittedNotice] = useState<string | null>(null);
  const [habitDismissed, setHabitDismissed] = useState(false);
  const [retestScheduled, setRetestScheduled] = useState(false);
  const [speakingScript, setSpeakingScript] = useState(false);
  const mqMobile = useIsMobile();
  const isStrictMobile =
    mqMobile ||
    (typeof window !== "undefined" &&
      typeof window.innerWidth === "number" &&
      window.innerWidth > 0 &&
      window.innerWidth <= 768);

  const anchors = Array.isArray(block.evidence_anchors) ? block.evidence_anchors.filter(Boolean) : [];
  const points = Array.isArray(block.content_points) ? block.content_points.filter(Boolean) : [];
  const hasScript = Boolean(block.script_90s && anchors.length > 0);
  const issue = !habitDismissed && block.delivery_issue ? block.delivery_issue : null;

  async function handleSubmit() {
    const trimmed = retakeText.trim();
    if (!trimmed || submitting) return;
    setSubmitting(true);
    try {
      const payload = {
        session_id: sessionId,
        user_answer: trimmed,
        covered_mode: coveredMode,
        force_retake: true,
      };
      if (onSubmitRetake) {
        await onSubmitRetake(payload);
      } else {
        await api.post("/twin/retake", { ...payload, evidence_anchors: anchors, content_points: points });
      }
      setSubmittedNotice(
        coveredMode
          ? isEn
            ? "Submitted as ASSISTED covered retake (SkillState unchanged)."
            : "已记录为 ASSISTED 遮住重说练习（不计入真实考场能力分）。"
          : isEn
            ? "Retake submitted."
            : "已提交本轮改口重练。",
      );
      setRetakeText("");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDismissIssue() {
    if (!issue) return;
    if (onDismissHabit) {
      await onDismissHabit(issue);
    } else if (issue.memory_id) {
      await api.post(`/twin/habits/${issue.memory_id}/dismiss`, {});
    }
    setHabitDismissed(true);
  }

  function handleSpeakScript() {
    if (!block.script_90s || typeof window === "undefined" || !("speechSynthesis" in window)) {
      return;
    }
    try {
      window.speechSynthesis.cancel();
      if (speakingScript) {
        setSpeakingScript(false);
        return;
      }
      const Utter = globalThis.SpeechSynthesisUtterance;
      if (!Utter) return;
      const u = new Utter(block.script_90s);
      u.lang = isEn ? "en-US" : "zh-CN";
      u.onend = () => setSpeakingScript(false);
      u.onerror = () => setSpeakingScript(false);
      setSpeakingScript(true);
      window.speechSynthesis.speak(u);
    } catch {
      setSpeakingScript(false);
    }
  }

  async function handleEnqueueRetest() {
    if (retestScheduled) return;
    try {
      await api.post("/learning/retests/schedule", {
        title: block.title || (isEn ? "Coach Retake" : "改口重练专项"),
        intervals_days: [1, 3, 7],
        evidence_anchors: anchors,
      });
    } catch {
      /* Optimistic personal retest enqueue */
    }
    setRetestScheduled(true);
  }

  return (
    <section className="cp-coach-retake-card" style={CARD_STYLE} aria-label={block.title || "Coach Retake"}>
      <DegradedNoLlmBanner
        generationMode={block.generation_mode}
        degraded={block.degraded}
        degradedReason={block.degraded_reason}
        testId="coach-retake-degraded-banner"
      />
      <div className="ib-v5-section-head">
        <strong>
          {block.title || (isEn ? "Coach Retake Card" : "改口重练建议")}
        </strong>
        <div className="ib-v5-hub-toolbar">
          {hasScript ? (
            <button
              type="button"
              className="ib-v5-btn ib-v5-btn--sm"
              data-testid="coach-retake-tts-btn"
              onClick={handleSpeakScript}
            >
              {speakingScript
                ? isEn
                  ? "Stop Audio"
                  : "停止朗读"
                : isEn
                  ? "▶ Listen 90s Model"
                  : "▶ 朗读 90s 口语示范"}
            </button>
          ) : null}
          <button
            type="button"
            className="ib-v5-btn ib-v5-btn--sm"
            data-testid="coach-retake-enqueue-retest-btn"
            onClick={() => void handleEnqueueRetest()}
          >
            {retestScheduled
              ? isEn
                ? "Queued 1/3/7d Retest"
                : "已入题库并排 1/3/7d 复测"
              : isEn
                ? "+ Save & Schedule 1/3/7d"
                : "+ 入个人题库 + 排 1/3/7d 复测"}
          </button>
          <button
            type="button"
            className={`ib-v5-btn ib-v5-btn--sm${coveredMode ? " ib-v5-btn--primary" : ""}`}
            onClick={() => setCoveredMode((v) => !v)}
          >
            {isEn
              ? coveredMode
                ? "Covered Mode ON (ASSISTED)"
                : "Practice Covered (Blind Retake)"
              : coveredMode
                ? "遮住重说中 (ASSISTED)"
                : "遮住重说"}
          </button>
        </div>
      </div>

      {points.length > 0 && (
        <div>
          <div style={{ fontSize: 12, fontWeight: 600, opacity: 0.8, marginBottom: 4 }}>
            {isEn ? "Key Content Skeleton" : "答题内容骨架"}
          </div>
          <ul style={{ margin: 0, paddingLeft: 18, display: "flex", flexDirection: "column", gap: 4 }}>
            {points.map((pt, i) => (
              <li key={i} style={{ fontSize: 13 }}>{pt}</li>
            ))}
          </ul>
        </div>
      )}

      {anchors.length > 0 && (
        <div className="ib-v5-hub-toolbar">
          <span className="ib-v5-section-sub">{isEn ? "Evidence Anchors:" : "证据锚点："}</span>
          {anchors.map((a, i) => (
            <ProvenanceBadge key={i} source="code_ast" anchor={a} />
          ))}
        </div>
      )}

      {hasScript ? (
        <div
          style={{
            padding: 10,
            borderRadius: 8,
            background: "var(--cp-surface-2, rgba(128,128,128,0.1))",
            filter: coveredMode ? "blur(5px)" : "none",
            userSelect: coveredMode ? "none" : "text",
          }}
        >
          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
            {isEn ? "90s Reference Script" : "90 秒参考逐字稿"}
          </div>
          <p style={{ margin: 0, fontSize: 13, lineHeight: 1.5 }}>{block.script_90s}</p>
        </div>
      ) : (
        <div style={{ fontSize: 12, opacity: 0.72 }}>
          {isEn
            ? "Outline-only mode: script_90s omitted because no verified evidence anchor is bound yet."
            : "仅提供要点骨架：当前缺少用户真实证据锚点，未生成代答逐字稿。"}
        </div>
      )}

      {issue && (
        <div className="ib-v5-card">
          <div className="ib-v5-section-head">
            <span className="ib-v5-section-title">
              {isEn
                ? `Delivery Habit Reminder (${humanizeInternalEnum(issue.habit_id, true)})`
                : `习惯提醒（${humanizeInternalEnum(issue.habit_id, false)}）`}
            </span>
            <button
              type="button"
              className="ib-v5-btn ib-v5-btn--sm"
              onClick={handleDismissIssue}
            >
              {issue.dismiss_action || (isEn ? "Inaccurate" : "这条不准")}
            </button>
          </div>
          <div className="ib-v5-section-sub">
            {isEn ? `Verbatim quote: "${issue.user_quote}"` : `你的原话：「${issue.user_quote}」`}
          </div>
          <div>{issue.coach_tip}</div>
        </div>
      )}

      <div className="ib-v5-hairline-list">
        {isStrictMobile ? (
          <input
            type="text"
            className="ib-v5-plugin-scope-input"
            value={retakeText}
            onChange={(e) => setRetakeText(e.target.value)}
            placeholder={
              coveredMode
                ? isEn
                  ? "Speak/enter covered retake summary (ASSISTED)..."
                  : "遮住逐字稿后按骨架口述/输入核心重练句（记为 ASSISTED）..."
                : isEn
                  ? "Enter your refined spoken retake..."
                  : "输入改口重练后的作答..."
            }
          />
        ) : (
          <textarea
            value={retakeText}
            onChange={(e) => setRetakeText(e.target.value)}
            rows={2}
            className="cp-exam-textarea"
            placeholder={
              coveredMode
                ? isEn
                  ? "Speak/type your covered retake here (ASSISTED, zero SkillState mutation)..."
                  : "遮住逐字稿后按骨架重说一版（将记为 ASSISTED，不影响真实战力分）..."
                : isEn
                  ? "Refine and retake your answer..."
                  : "输入改口重练后的作答..."
            }
          />
        )}
        <div className="ib-v5-section-head">
          <span className="ib-v5-section-sub">
            {submittedNotice || (coveredMode ? (isEn ? "Tag: ASSISTED" : "标记: ASSISTED") : "")}
          </span>
          <button
            type="button"
            className="ib-v5-btn ib-v5-btn--primary ib-v5-btn--sm"
            disabled={submitting}
            onClick={handleSubmit}
          >
            {isEn ? "Help Me Retake" : "帮我改口重练"}
          </button>
        </div>
      </div>
    </section>
  );
}

export default CoachRetakeCard;
