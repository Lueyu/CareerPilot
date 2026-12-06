import { track } from "../telemetry";
import type { ExamReviewMode } from "./chat/model";

/**
 * Zero-PII UX friction telemetry helpers for UX-RSI.
 * Only anonymous numeric IDs, enums, booleans, and elapsed milliseconds are emitted.
 */

export function trackReportChatBounce(examId: number, bounceMs: number): void {
  try {
    track("ux_report_chat_bounce", undefined, {
      exam_id: examId,
      bounce_ms: Math.max(0, Math.round(bounceMs)),
    });
  } catch {
    /* best-effort */
  }
}

export function trackReportQuestionAsk(params: {
  examId: number;
  orderNo: number | null;
  verdict?: string | null;
  reviewMode: ExamReviewMode;
  viaRubric?: boolean;
}): void {
  try {
    track("ux_report_question_ask", undefined, {
      exam_id: params.examId,
      order_no: params.orderNo ?? 0,
      verdict: params.verdict ?? "UNKNOWN",
      review_mode: params.reviewMode,
      via_rubric: Boolean(params.viaRubric),
    });
  } catch {
    /* best-effort */
  }
}

export function trackUnlinkedExamReview(sessionId?: number, hasExamReports = false): void {
  try {
    track("ux_unlinked_exam_review", undefined, {
      has_session: Boolean(sessionId),
      has_exam_reports: Boolean(hasExamReports),
    });
  } catch {
    /* best-effort */
  }
}

export function trackCodeIdeSession(params: {
  examId: number;
  orderNo: number;
  language: string;
  usedTab: boolean;
  resetCount: number;
  fullscreenUsed: boolean;
}): void {
  try {
    track("ux_code_ide_session", undefined, {
      exam_id: params.examId,
      order_no: params.orderNo,
      language: params.language,
      used_tab: params.usedTab,
      reset_count: params.resetCount,
      fullscreen_used: params.fullscreenUsed,
    });
  } catch {
    /* best-effort */
  }
}
