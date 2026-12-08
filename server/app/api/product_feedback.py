"""Authenticated product feedback shared by the native API and registered gateway."""
import hashlib
from datetime import timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models.product_feedback import FeedbackAttempt, FeedbackSubmission
from app.platform.security import feedback_delivery

_MAX_BODY_BYTES = 32 * 1024
_WORKSPACE_LIMIT = 5
_GLOBAL_LIMIT = 100
_WINDOW = timedelta(hours=1)
# Serializes quota checks and reservation writes across all processes on this database.
_RESERVATION_LOCK = text("SELECT pg_advisory_xact_lock(725806112)")
_CONFLICT = "Feedback delivery is in progress or its outcome cannot be confirmed."
_UNAVAILABLE = "Feedback delivery is temporarily unavailable."
_REJECTED = "Feedback content was rejected."


class FeedbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: UUID
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


async def _read_feedback(request: Request) -> FeedbackInput:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(422, "Expected a JSON feedback submission.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > _MAX_BODY_BYTES:
            raise HTTPException(413, "Feedback request is too large.")
        body.extend(chunk)
    try:
        return FeedbackInput.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Invalid feedback submission.") from None


async def _reserve(
    db: AsyncSession, workspace_id: int, body: FeedbackInput
) -> FeedbackSubmission | None:
    digest = hashlib.sha256(body.message.encode()).hexdigest()
    await db.execute(_RESERVATION_LOCK)
    row = await db.get(FeedbackSubmission, (workspace_id, body.submission_id))
    if row is not None:
        if row.message_digest != digest:
            raise HTTPException(409, "Submission ID was already used with different feedback.")
        if row.status == "sent":
            return None
        if row.status == "rejected":
            raise HTTPException(422, _REJECTED)
        if row.status != "retryable":
            raise HTTPException(409, _CONFLICT)

    cutoff = await db.scalar(select(func.clock_timestamp())) - _WINDOW
    await db.execute(delete(FeedbackAttempt).where(FeedbackAttempt.created_at <= cutoff))
    total, workspace_total = (
        await db.execute(select(
            func.count(),
            func.count().filter(FeedbackAttempt.workspace_id == workspace_id),
        ).select_from(FeedbackAttempt))
    ).one()
    if total >= _GLOBAL_LIMIT or workspace_total >= _WORKSPACE_LIMIT:
        raise HTTPException(429, "Feedback quota exceeded.")
    db.add(FeedbackAttempt(workspace_id=workspace_id))
    if row is None:
        row = FeedbackSubmission(
            workspace_id=workspace_id,
            submission_id=body.submission_id,
            message_digest=digest,
            status="in_progress",
        )
        db.add(row)
    else:
        row.status = "in_progress"
    await db.commit()
    return row


async def submit(request: Request, db: AsyncSession, workspace_id: int) -> dict[str, str]:
    # Release the auth connection before receiving the body.
    await db.rollback()
    body = await _read_feedback(request)
    row = await _reserve(db, workspace_id, body)
    if row is None:
        return {"status": "sent"}

    try:
        await feedback_delivery.review_and_send(body.message, body.submission_id)
    except feedback_delivery.FeedbackRejected:
        row.status = "rejected"
    except feedback_delivery.FeedbackUnavailable:
        row.status = "retryable"
    except feedback_delivery.FeedbackDeliveryUnknown:
        row.status = "unknown"
    except Exception:
        # An unexpected exception provides no proof that SMTP did not accept.
        row.status = "unknown"
    else:
        row.status = "sent"

    status = row.status
    try:
        await db.commit()
    except (SQLAlchemyError, OSError):
        raise HTTPException(409, _CONFLICT) from None

    if status == "rejected":
        raise HTTPException(422, _REJECTED)
    if status == "retryable":
        raise HTTPException(503, _UNAVAILABLE)
    if status == "unknown":
        raise HTTPException(409, _CONFLICT)
    return {"status": "sent"}


class FeedbackRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def feedback_handler(request: Request):
            try:
                return await handle(request)
            except (SQLAlchemyError, OSError):
                raise HTTPException(503, _UNAVAILABLE) from None

        return feedback_handler


Database = Annotated[AsyncSession, Depends(get_session)]


class FeedbackSnapshotInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_kind: Literal["chat_dislike", "chat_like", "global_feedback", "exam_ambiguity"]
    session_id: int | None = None
    message_id: int | None = None
    trace_id: str | None = Field(default=None, max_length=128)
    route: str = Field(min_length=1, max_length=255)
    viewport: str = Field(min_length=3, max_length=32)
    reason_tag: str | None = Field(default=None, max_length=48)
    note: str | None = Field(default=None, max_length=2000)
    context_summary: dict[str, Any] = Field(default_factory=dict)


async def persist_feedback_snapshot(
    session: AsyncSession,
    *,
    workspace: Any,
    payload: FeedbackSnapshotInput,
    commit: bool = True,
):
    """Persist one redacted `EvalFeedbackSnapshot` row into the unified defect pool."""
    from app.ai.telemetry.diagnostics import redact_sensitive_payload, redact_sensitive_text
    from app.models.eval import EvalFeedbackSnapshot
    from app.models.study_chat import StudyMessage, StudySession

    resolved_trace_id = (payload.trace_id or "").strip()[:128] or None
    resolved_session_id = payload.session_id if isinstance(payload.session_id, int) and payload.session_id > 0 else None

    if payload.message_id is not None and (resolved_trace_id is None or resolved_session_id is None):
        msg_row = await session.scalar(
            select(StudyMessage)
            .join(StudySession, StudyMessage.session_id == StudySession.id)
            .where(
                StudyMessage.id == payload.message_id,
                StudySession.workspace_id == workspace.id,
            )
        )
        if msg_row is not None:
            if resolved_session_id is None:
                resolved_session_id = msg_row.session_id
            if resolved_trace_id is None and isinstance(msg_row.coach, dict):
                trace_meta = msg_row.coach.get("trace")
                if isinstance(trace_meta, dict):
                    raw_tid = (
                        trace_meta.get("otel_trace_id")
                        or trace_meta.get("trace_id")
                        or trace_meta.get("correlation_id")
                    )
                    if raw_tid:
                        resolved_trace_id = str(raw_tid).strip()[:128] or None

    raw_ctx = dict(payload.context_summary or {})
    if resolved_session_id is not None and "session_id" not in raw_ctx:
        raw_ctx["session_id"] = resolved_session_id
    safe_ctx = redact_sensitive_payload(raw_ctx, max_str_bytes=2048)
    if not isinstance(safe_ctx, dict):
        safe_ctx = {}
    if resolved_session_id is not None and isinstance(resolved_session_id, int):
        safe_ctx["session_id"] = resolved_session_id

    safe_note: str | None = None
    if payload.note:
        cleaned = redact_sensitive_text(payload.note, max_bytes=2000).strip()
        safe_note = cleaned[:2000] or None

    row = EvalFeedbackSnapshot(
        workspace_id=workspace.id,
        is_eval=bool(getattr(workspace, "is_eval", False)),
        source_kind=payload.source_kind,
        session_id=resolved_session_id,
        message_id=payload.message_id if isinstance(payload.message_id, int) and payload.message_id > 0 else None,
        trace_id=resolved_trace_id,
        route=payload.route[:255],
        viewport=payload.viewport[:32],
        reason_tag=(payload.reason_tag[:48] if payload.reason_tag else None),
        note=safe_note,
        context_summary=safe_ctx,
        status="NEW",
    )
    session.add(row)
    await session.flush()
    if commit:
        await session.commit()
        await session.refresh(row)
    return row
