import { useState, type CSSProperties } from "react";
import { useLocale } from "../../i18n";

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
  border: "1px solid var(--cp-border, rgba(128,128,128,0.28))",
  borderRadius: 12,
  padding: 14,
  background: "var(--cp-surface, transparent)",
  color: "var(--cp-text, inherit)",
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
        await fetch("/api/v1/twin/retake", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...payload, evidence_anchors: anchors, content_points: points }),
        });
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
      await fetch(`/api/v1/twin/habits/${issue.memory_id}/dismiss`, {
        method: "POST",
        credentials: "include",
      });
    }
    setHabitDismissed(true);
  }

  return (
    <section className="cp-coach-retake-card" style={CARD_STYLE} aria-label={block.title || "Coach Retake"}>
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <strong style={{ fontSize: 15 }}>
          {block.title || (isEn ? "Coach Retake Card" : "改口重练建议")}
        </strong>
        <button
          type="button"
          onClick={() => setCoveredMode((v) => !v)}
          style={{
            fontSize: 12,
            padding: "4px 10px",
            borderRadius: 999,
            border: "1px solid var(--cp-border, rgba(128,128,128,0.35))",
            background: coveredMode ? "var(--cp-accent, #2563eb)" : "transparent",
            color: coveredMode ? "#fff" : "inherit",
            cursor: "pointer",
          }}
        >
          {isEn ? (coveredMode ? "Covered Mode ON (ASSISTED)" : "Practice Covered (Blind Retake)") : (coveredMode ? "遮住重说中 (ASSISTED)" : "遮住重说")}
        </button>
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
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
          <span style={{ fontSize: 12, opacity: 0.75 }}>{isEn ? "Evidence Anchors:" : "证据锚点："}</span>
          {anchors.map((a, i) => (
            <span
              key={i}
              style={{
                fontSize: 11,
                padding: "2px 8px",
                borderRadius: 6,
                background: "var(--cp-surface-2, rgba(128,128,128,0.14))",
              }}
            >
              {a}
            </span>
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
        <div
          style={{
            border: "1px dashed var(--cp-border, rgba(217,119,6,0.5))",
            borderRadius: 8,
            padding: 10,
            display: "flex",
            flexDirection: "column",
            gap: 4,
          }}
        >
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 6 }}>
            <span style={{ fontSize: 12, fontWeight: 600 }}>
              {isEn ? `Delivery Habit Reminder (${issue.habit_id})` : `习惯提醒 (${issue.habit_id})`}
            </span>
            <button
              type="button"
              onClick={handleDismissIssue}
              style={{ fontSize: 12, padding: "2px 8px", borderRadius: 6, cursor: "pointer" }}
            >
              {issue.dismiss_action || (isEn ? "Inaccurate" : "这条不准")}
            </button>
          </div>
          <div style={{ fontSize: 12, opacity: 0.85 }}>
            {isEn ? `Verbatim quote: "${issue.user_quote}"` : `你的原话：「${issue.user_quote}」`}
          </div>
          <div style={{ fontSize: 13 }}>{issue.coach_tip}</div>
        </div>
      )}

      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <textarea
          value={retakeText}
          onChange={(e) => setRetakeText(e.target.value)}
          rows={2}
          placeholder={
            coveredMode
              ? isEn
                ? "Speak/type your covered retake here (ASSISTED, zero SkillState mutation)..."
                : "遮住逐字稿后按骨架重说一版（将记为 ASSISTED，不影响真实战力分）..."
              : isEn
                ? "Refine and retake your answer..."
                : "输入改口重练后的作答..."
          }
          style={{
            width: "100%",
            boxSizing: "border-box",
            padding: 8,
            borderRadius: 8,
            border: "1px solid var(--cp-border, rgba(128,128,128,0.3))",
            background: "transparent",
            color: "inherit",
            fontSize: 13,
          }}
        />
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
          <span style={{ fontSize: 12, opacity: 0.75 }}>
            {submittedNotice || (coveredMode ? (isEn ? "Tag: ASSISTED" : "标记: ASSISTED") : "")}
          </span>
          <button
            type="button"
            disabled={submitting}
            onClick={handleSubmit}
            style={{
              padding: "6px 12px",
              borderRadius: 8,
              border: "none",
              background: "var(--cp-accent, #2563eb)",
              color: "#fff",
              fontSize: 13,
              cursor: "pointer",
            }}
          >
            {isEn ? "Help Me Retake" : "帮我改口重练"}
          </button>
        </div>
      </div>
    </section>
  );
}

export default CoachRetakeCard;
