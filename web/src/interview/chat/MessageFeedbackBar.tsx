import { useState } from "react";
import { api } from "../../api/client";
import type { MessageFeedbackData, MessageFeedbackReason } from "./model";
import { sessionPath } from "./useConversation";

interface Props {
  sessionId: number;
  messageId: number;
  initial?: MessageFeedbackData | null;
  english?: boolean;
  onUpdated?: (next: MessageFeedbackData) => void;
}

const REASON_OPTIONS: { id: MessageFeedbackReason; zh: string; en: string }[] = [
  { id: "inaccurate", zh: "不准确", en: "Inaccurate" },
  { id: "off_topic", zh: "答非所问", en: "Off-topic" },
  { id: "too_slow", zh: "太慢", en: "Too slow" },
  { id: "bad_format", zh: "格式问题", en: "Formatting" },
];

export function MessageFeedbackBar({
  sessionId,
  messageId,
  initial = null,
  english = false,
  onUpdated,
}: Props) {
  const [rating, setRating] = useState<"up" | "down" | null>(initial?.rating ?? null);
  const [reasonTag, setReasonTag] = useState<MessageFeedbackReason | null>(
    initial?.reason_tag ?? null,
  );
  const [showReasons, setShowReasons] = useState<boolean>(initial?.rating === "down");
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const label = (zh: string, en: string) => (english ? en : zh);

  async function submit(nextRating: "up" | "down", nextReason: MessageFeedbackReason | null) {
    if (busy) return;
    const prevRating = rating;
    const prevReason = reasonTag;
    setRating(nextRating);
    setReasonTag(nextRating === "down" ? nextReason : null);
    setShowReasons(nextRating === "down");
    setError(null);
    setBusy(true);
    try {
      const res = await api.post<MessageFeedbackData>(
        `${sessionPath(sessionId)}/messages/${messageId}/feedback`,
        {
          rating: nextRating,
          reason_tag: nextRating === "down" ? nextReason : null,
        },
      );
      setRating(res.rating);
      setReasonTag(res.reason_tag ?? null);
      onUpdated?.(res);
    } catch {
      setRating(prevRating);
      setReasonTag(prevReason);
      setError(label("反馈提交失败，请重试", "Could not save feedback"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ia-msg-feedback" data-testid={`msg-feedback-${messageId}`}>
      <div className="ia-msg-feedback-btns" role="group" aria-label={label("回复质量反馈", "Reply feedback")}>
        <button
          type="button"
          className={`ia-minimal-action-btn ia-msg-fb-btn ${rating === "up" ? "is-up" : ""}`}
          aria-pressed={rating === "up"}
          aria-label={label("有帮助", "Helpful")}
          disabled={busy}
          onClick={() => void submit("up", null)}
        >
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d="M7 10v12" />
            <path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z" />
          </svg>
          <span>{label("有帮助", "Helpful")}</span>
        </button>
        <button
          type="button"
          className={`ia-minimal-action-btn ia-msg-fb-btn ${rating === "down" ? "is-down" : ""}`}
          aria-pressed={rating === "down"}
          aria-label={label("待改进", "Needs work")}
          disabled={busy}
          onClick={() => void submit("down", reasonTag)}
        >
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d="M17 14V2" />
            <path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z" />
          </svg>
          <span>{label("待改进", "Needs work")}</span>
        </button>
      </div>

      {showReasons && rating === "down" && (
        <div
          className="ia-msg-feedback-reasons"
          role="group"
          aria-label={label("选择主要问题", "Select main issue")}
        >
          <span className="ia-msg-feedback-prompt">{label("主要问题：", "Main issue:")}</span>
          {REASON_OPTIONS.map((opt) => (
            <button
              key={opt.id}
              type="button"
              className={`ia-msg-reason-chip ${reasonTag === opt.id ? "is-selected" : ""}`}
              aria-pressed={reasonTag === opt.id}
              disabled={busy}
              onClick={() => void submit("down", opt.id)}
            >
              {label(opt.zh, opt.en)}
            </button>
          ))}
        </div>
      )}

      {error && (
        <span className="ia-msg-feedback-error" role="status">
          {error}
        </span>
      )}
    </div>
  );
}
