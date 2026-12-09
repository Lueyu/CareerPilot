"""Domain-layer user feedback submission (product feedback inbox, message rating, defect snapshot, curation RL)."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.telemetry.diagnostics import redact_sensitive_payload, redact_sensitive_text
from app.models import (
    CurationDecisionTrace,
    EvalFeedbackSnapshot,
    FeedbackAttempt,
    FeedbackSubmission,
    MessageFeedback,
    StudyMessage,
    Workspace,
)
from app.platform.security import feedback_delivery

_WORKSPACE_LIMIT = 5
_GLOBAL_LIMIT = 100
_WINDOW = timedelta(hours=1)
_RESERVATION_LOCK = text("SELECT pg_advisory_xact_lock(725806112)")
_VALID_REASON_TAGS = frozenset(
    {
        "inaccurate",
        "off_topic",
        "too_slow",
        "bad_format",
        "context_lost",
        "ux_friction",
        "clear_explanation",
        "accurate_review",
        "great_visual",
        "practical_script",
    }
)


async def submit_product_feedback_domain(
    session: AsyncSession,
    ws: Workspace,
    *,
    message: str,
    session_id: int | None = None,
    reason_tag: str | None = None,
    submission_id: UUID | None = None,
) -> dict[str, Any]:
    """Submit product feedback into rate-limited delivery + RSI EvalFeedbackSnapshot inbox."""
    clean_msg = redact_sensitive_text((message or "").strip(), max_bytes=2000).strip()
    if not clean_msg:
        raise ValueError("反馈内容不能为空。")
    sid = submission_id or uuid4()
    digest = hashlib.sha256(clean_msg.encode("utf-8")).hexdigest()

    await session.execute(_RESERVATION_LOCK)
    existing = await session.get(FeedbackSubmission, (ws.id, sid))
    if existing is not None and existing.status == "sent":
        return {"ok": True, "status": "sent", "submission_id": str(sid), "deduplicated": True}

    cutoff = datetime.now(timezone.utc) - _WINDOW
    await session.execute(delete(FeedbackAttempt).where(FeedbackAttempt.created_at <= cutoff))
    total, ws_total = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(FeedbackAttempt.workspace_id == ws.id),
            ).select_from(FeedbackAttempt)
        )
    ).one()
    if total >= _GLOBAL_LIMIT or ws_total >= _WORKSPACE_LIMIT:
        raise ValueError("近 1 小时反馈提交已达上限（5 次/小时），请稍后再试。")

    session.add(FeedbackAttempt(workspace_id=ws.id))
    sub_row = existing or FeedbackSubmission(
        workspace_id=ws.id,
        submission_id=sid,
        message_digest=digest,
        status="in_progress",
    )
    if existing is None:
        session.add(sub_row)
    else:
        sub_row.status = "in_progress"
    await session.flush()

    delivery_mode = "inbox"
    try:
        await feedback_delivery.review_and_send(clean_msg, sid)
        delivery_mode = "mail"
        sub_row.status = "sent"
    except feedback_delivery.FeedbackRejected:
        sub_row.status = "rejected"
        await session.flush()
        raise ValueError("反馈内容未通过安全校验。") from None
    except (feedback_delivery.FeedbackMailNotConfigured, Exception):
        delivery_mode = "inbox"
        sub_row.status = "sent"

    route = f"/chat/{session_id}" if session_id else "/chat"
    safe_ctx = redact_sensitive_payload(
        {"submission_id": str(sid), "delivery": delivery_mode, "via": "nl_chat_tool", "session_id": session_id},
        max_str_bytes=2048,
    )
    snap = EvalFeedbackSnapshot(
        workspace_id=ws.id,
        is_eval=bool(getattr(ws, "is_eval", False)),
        source_kind="global_feedback",
        session_id=session_id,
        route=route[:255],
        viewport="chat_nl",
        reason_tag=(reason_tag[:48] if reason_tag else None),
        note=clean_msg[:2000],
        context_summary=safe_ctx if isinstance(safe_ctx, dict) else {},
        status="NEW",
    )
    session.add(snap)
    await session.flush()
    return {
        "ok": True,
        "status": "sent",
        "delivery": delivery_mode,
        "submission_id": str(sid),
        "snapshot_id": snap.id,
    }


async def submit_message_feedback_domain(
    session: AsyncSession,
    ws: Workspace,
    *,
    session_id: int,
    rating: str,
    message_id: int | None = None,
    reason_tag: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    if rating not in {"up", "down"}:
        raise ValueError("rating 仅支持 up 或 down。")
    tag = (reason_tag or "").strip().lower() or None
    if tag and tag not in _VALID_REASON_TAGS:
        tag = None

    target_msg: StudyMessage | None = None
    if message_id is not None:
        target_msg = await session.scalar(
            select(StudyMessage).where(
                StudyMessage.id == message_id,
                StudyMessage.session_id == session_id,
                StudyMessage.role == "assistant",
            )
        )
    if target_msg is None:
        target_msg = await session.scalar(
            select(StudyMessage)
            .where(
                StudyMessage.session_id == session_id,
                StudyMessage.role == "assistant",
                StudyMessage.status == "completed",
            )
            .order_by(StudyMessage.id.desc())
            .limit(1)
        )
    if target_msg is None:
        raise ValueError("当前会话暂无可评价的助手回复。")

    safe_note = redact_sensitive_text((note or "").strip(), max_bytes=1000).strip()[:1000] or None
    existing = await session.scalar(select(MessageFeedback).where(MessageFeedback.message_id == target_msg.id))
    if existing is None:
        fb = MessageFeedback(
            workspace_id=ws.id,
            session_id=session_id,
            message_id=target_msg.id,
            rating=rating,
            reason_tag=tag,
            note=safe_note,
            is_eval=bool(getattr(ws, "is_eval", False)),
        )
        session.add(fb)
    else:
        existing.rating = rating
        existing.reason_tag = tag
        existing.note = safe_note

    snap = EvalFeedbackSnapshot(
        workspace_id=ws.id,
        is_eval=bool(getattr(ws, "is_eval", False)),
        source_kind="chat_like" if rating == "up" else "chat_dislike",
        session_id=session_id,
        message_id=target_msg.id,
        route=f"/chat/{session_id}",
        viewport="chat_nl",
        reason_tag=tag,
        note=safe_note,
        context_summary={"via": "nl_chat_tool", "session_id": session_id},
        status="NEW",
    )
    session.add(snap)
    await session.flush()
    return {"ok": True, "message_id": target_msg.id, "rating": rating, "reason_tag": tag, "snapshot_id": snap.id}


async def submit_curation_feedback_domain(
    session: AsyncSession,
    ws: Workspace,
    *,
    trace_id: int,
    action: str,
    reason: str | None = None,
) -> dict[str, Any]:
    if action not in {"dismiss", "salvage"}:
        raise ValueError("curation action 仅支持 dismiss 或 salvage。")
    row = await session.scalar(
        select(CurationDecisionTrace).where(
            CurationDecisionTrace.id == trace_id,
            CurationDecisionTrace.workspace_id == ws.id,
        )
    )
    if row is None:
        raise ValueError(f"未找到策展记录 #{trace_id}。")
    row.explicit_reward = -1 if action == "dismiss" else 1
    row.explicit_feedback_at = datetime.now(timezone.utc)
    signals = dict(row.implicit_signals_json or {})
    signals["nl_action"] = action
    if reason:
        signals["feedback_reason"] = reason[:300]
    row.implicit_signals_json = signals
    await session.flush()
    return {"ok": True, "trace_id": trace_id, "action": action}
