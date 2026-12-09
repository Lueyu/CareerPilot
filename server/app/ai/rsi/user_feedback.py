"""User feedback snapshot collector for the RSI pull bundle (Mode D)."""
from __future__ import annotations

from datetime import datetime
import hashlib
from typing import Any, Sequence

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.eval import EvalFeedbackSnapshot
from app.models.rsi import MessageFeedback

FEEDBACK_SNAPSHOT_ACTIONABLE_KINDS = ("global_feedback", "chat_dislike", "exam_ambiguity")
FEEDBACK_SNAPSHOT_OPEN_STATUSES = ("NEW", "TRIAGED", "IN_PROGRESS")


def _fb_content_fp(source_kind: str, route: str | None, note: str | None) -> str:
    raw = f"{source_kind}|{(route or '').strip()}|{' '.join((note or '').strip().lower().split())}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


async def collect_user_feedback_items(
    session: AsyncSession,
    *,
    cutoff: datetime,
    limit: int,
    down_fb_rows: Sequence[MessageFeedback],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Pull deduplicated non-eval user suggestions & chat feedback plus product ux entries.

    Always includes OPEN/unresolved rows regardless of cursor cutoff so unfixed feedback
    never disappears when the incremental pull cursor advances.
    """
    snapshot_rows = (
        await session.scalars(
            select(EvalFeedbackSnapshot)
            .where(
                EvalFeedbackSnapshot.is_eval.is_(False),
                EvalFeedbackSnapshot.source_kind.in_(FEEDBACK_SNAPSHOT_ACTIONABLE_KINDS),
                or_(
                    EvalFeedbackSnapshot.reason_tag.is_(None),
                    EvalFeedbackSnapshot.reason_tag != "eval_smoke_probe",
                ),
                or_(
                    EvalFeedbackSnapshot.status.in_(FEEDBACK_SNAPSHOT_OPEN_STATUSES),
                    EvalFeedbackSnapshot.created_at >= cutoff,
                    EvalFeedbackSnapshot.resolved_at >= cutoff,
                ),
            )
            .order_by(EvalFeedbackSnapshot.created_at.desc(), EvalFeedbackSnapshot.id.desc())
            .limit(limit * 2)
        )
    ).all()

    user_feedback_by_key: dict[str, dict[str, Any]] = {}
    ux_extra: list[dict[str, Any]] = []
    snap_message_ids: set[int] = set()

    for snap in snapshot_rows:
        if snap.source_kind == "chat_dislike" and snap.message_id is not None:
            fb_key = f"fb:msg:{snap.message_id}"
            snap_message_ids.add(snap.message_id)
        else:
            fb_key = f"fb:snap:{snap.id}"

        existing = user_feedback_by_key.get(fb_key)
        if existing is not None:
            if snap.id not in existing["all_snapshot_ids"]:
                existing["all_snapshot_ids"].append(snap.id)
            continue

        entry = {
            "feedback_key": fb_key,
            "snapshot_id": snap.id,
            "all_snapshot_ids": [snap.id],
            "source_kind": snap.source_kind,
            "status": snap.status,
            "workspace_id": snap.workspace_id,
            "session_id": snap.session_id,
            "message_id": snap.message_id,
            "trace_id": snap.trace_id,
            "route": snap.route,
            "viewport": snap.viewport,
            "reason_tag": snap.reason_tag,
            "note": snap.note,
            "context_summary": dict(snap.context_summary or {}),
            "content_fingerprint": _fb_content_fp(snap.source_kind, snap.route, snap.note),
            "resolved_run_id": snap.resolved_run_id,
            "resolved_branch": snap.resolved_branch,
            "resolved_note": snap.resolved_note,
            "resolved_at": snap.resolved_at.isoformat() if snap.resolved_at else None,
            "created_at": snap.created_at.isoformat() if snap.created_at else None,
        }
        user_feedback_by_key[fb_key] = entry
        if snap.source_kind in ("global_feedback", "exam_ambiguity") and snap.status in FEEDBACK_SNAPSHOT_OPEN_STATUSES:
            ux_extra.append({
                "source": "product_feedback" if snap.source_kind == "global_feedback" else snap.source_kind,
                "case_key": fb_key,
                "snapshot_id": snap.id,
                "session_id": snap.session_id,
                "message_id": snap.message_id,
                "route": snap.route,
                "reason_tag": snap.reason_tag,
                "note": snap.note,
                "status": snap.status,
                "created_at": snap.created_at.isoformat() if snap.created_at else None,
                "track": "product_suggestion" if snap.source_kind == "global_feedback" else "exam_ambiguity",
            })

    for fb in down_fb_rows:
        if fb.message_id in snap_message_ids:
            continue
        if not (bool((fb.note or "").strip()) or bool(fb.reason_tag)):
            continue
        fb_key = f"fb:msg:{fb.message_id}"
        route = f"/chat/{fb.session_id}" if fb.session_id else "/chat"
        user_feedback_by_key.setdefault(
            fb_key,
            {
                "feedback_key": fb_key,
                "snapshot_id": None,
                "all_snapshot_ids": [],
                "source_kind": "chat_dislike",
                "status": "NEW",
                "workspace_id": fb.workspace_id,
                "session_id": fb.session_id,
                "message_id": fb.message_id,
                "trace_id": None,
                "route": route,
                "viewport": None,
                "reason_tag": fb.reason_tag,
                "note": fb.note,
                "context_summary": {},
                "content_fingerprint": _fb_content_fp("chat_dislike", route, fb.note),
                "resolved_run_id": None,
                "resolved_branch": None,
                "resolved_note": None,
                "resolved_at": None,
                "created_at": fb.created_at.isoformat() if fb.created_at else None,
            },
        )

    items = list(user_feedback_by_key.values())
    items.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
    return items[: limit * 2], ux_extra
