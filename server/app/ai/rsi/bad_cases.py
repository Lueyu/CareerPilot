"""Redacted incremental Bad Case & Telemetry pull bundle builder for Antigravity RSI CLI (M3)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rsi.attribution import build_rsi_overview
from app.ai.rsi.context import get_release_sha
from app.ai.telemetry.diagnostics import redact_sensitive_payload
from app.models import TelemetryEvent
from app.models.rsi import MessageFeedback, RsiEvalJob, RsiOnlineEval
from app.models.system_diagnostic import SystemDiagnostic

_UX_REASON_TAGS = frozenset({"context_lost", "ux_friction"})
_UX_FRICTION_EVENT_NAMES = (
    "ux_report_chat_bounce",
    "ux_report_question_ask",
    "ux_unlinked_exam_review",
    "ux_code_ide_session",
)


def _parse_since(since: str | None, days: int) -> datetime:
    if since:
        try:
            dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            pass
    return datetime.now(timezone.utc) - timedelta(days=days)


async def build_rsi_pull_bundle(
    session: AsyncSession,
    *,
    ops_summary_data: dict[str, Any],
    since: str | None = None,
    days: int = 14,
    limit: int = 50,
) -> dict[str, Any]:
    """Build a cursor-based, defensively redacted telemetry + bad-case bundle for Antigravity CLI."""
    now = datetime.now(timezone.utc)
    cutoff = _parse_since(since, days)
    capped_limit = max(1, min(int(limit), 100))

    overview = await build_rsi_overview(session, days=days)

    diag_rows = (
        await session.scalars(
            select(SystemDiagnostic)
            .where(
                SystemDiagnostic.created_at >= cutoff,
                SystemDiagnostic.outcome.in_(
                    (SystemDiagnostic.OUTCOME_FAILED, SystemDiagnostic.OUTCOME_BANK_FALLBACK_PASS, SystemDiagnostic.OUTCOME_OVERRUN)
                ),
            )
            .order_by(SystemDiagnostic.created_at.desc(), SystemDiagnostic.id.desc())
            .limit(capped_limit)
        )
    ).all()

    low_eval_rows = (
        await session.execute(
            select(RsiOnlineEval, RsiEvalJob.payload_snapshot)
            .join(RsiEvalJob, RsiOnlineEval.job_id == RsiEvalJob.id)
            .where(RsiOnlineEval.created_at >= cutoff, RsiOnlineEval.overall_score <= 3.0)
            .order_by(RsiOnlineEval.created_at.desc(), RsiOnlineEval.id.desc())
            .limit(capped_limit)
        )
    ).all()

    down_fb_rows = (
        await session.scalars(
            select(MessageFeedback)
            .where(MessageFeedback.created_at >= cutoff, MessageFeedback.rating == "down")
            .order_by(MessageFeedback.created_at.desc(), MessageFeedback.id.desc())
            .limit(capped_limit)
        )
    ).all()

    up_fb_rows = (
        await session.scalars(
            select(MessageFeedback)
            .where(
                MessageFeedback.created_at >= cutoff,
                MessageFeedback.rating == "up",
                (MessageFeedback.note.is_not(None)) | (MessageFeedback.reason_tag.is_not(None)),
            )
            .order_by(MessageFeedback.created_at.desc(), MessageFeedback.id.desc())
            .limit(capped_limit)
        )
    ).all()

    friction_counts_rows = (
        await session.execute(
            select(TelemetryEvent.event, func.count(TelemetryEvent.id))
            .where(
                TelemetryEvent.created_at >= cutoff,
                TelemetryEvent.event.in_(_UX_FRICTION_EVENT_NAMES),
            )
            .group_by(TelemetryEvent.event)
        )
    ).all()
    ux_friction_counts = {str(event): int(cnt) for event, cnt in friction_counts_rows}

    bad_cases: list[dict[str, Any]] = []
    ux_feedback: list[dict[str, Any]] = []
    positive_goldens: list[dict[str, Any]] = []
    for ev, snap in low_eval_rows:
        bad_cases.append({
            "source": "online_judge",
            "case_key": f"judge:{ev.target_kind}:{ev.target_id}",
            "target_kind": ev.target_kind,
            "target_id": ev.target_id,
            "overall_score": ev.overall_score,
            "dimension_scores": ev.dimension_scores or {},
            "failure_tags": ev.failure_tags or [],
            "rationale": ev.rationale,
            "release_sha": ev.release_sha,
            "experiment_id": ev.experiment_id,
            "variant": ev.variant,
            "snapshot": snap or {},
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
        })
    for d in diag_rows:
        bad_cases.append({
            "source": "system_diagnostic",
            "case_key": f"diag:{d.category}:{d.id}",
            "diagnostic_id": d.id,
            "category": d.category,
            "outcome": d.outcome,
            "error_code": d.error_code,
            "model": d.model,
            "release_sha": d.release_sha,
            "experiment_id": d.experiment_id,
            "variant": d.variant,
            "summary": d.summary or {},
            "repro_excerpt": {
                "input": (d.repro_payload or {}).get("input") if isinstance(d.repro_payload, dict) else None,
                "validation": ((d.repro_payload or {}).get("validation") or [])[:4] if isinstance(d.repro_payload, dict) else [],
                "context": (d.repro_payload or {}).get("context") if isinstance(d.repro_payload, dict) else None,
            },
            "created_at": d.created_at.isoformat() if d.created_at else None,
        })
    for fb in down_fb_rows:
        item = {
            "source": "user_feedback_down",
            "case_key": f"feedback:msg:{fb.message_id}",
            "message_id": fb.message_id,
            "session_id": fb.session_id,
            "reason_tag": fb.reason_tag,
            "note": fb.note,
            "release_sha": fb.release_sha,
            "experiment_id": fb.experiment_id,
            "variant": fb.variant,
            "created_at": fb.created_at.isoformat() if fb.created_at else None,
        }
        bad_cases.append(item)
        if (fb.reason_tag in _UX_REASON_TAGS) or bool((fb.note or "").strip()):
            ux_feedback.append({
                **item,
                "track": "ux_product" if fb.reason_tag in _UX_REASON_TAGS else "agent_with_note",
            })

    for fb in up_fb_rows:
        positive_goldens.append({
            "source": "user_feedback_up",
            "case_key": f"golden:msg:{fb.message_id}",
            "message_id": fb.message_id,
            "session_id": fb.session_id,
            "reason_tag": fb.reason_tag,
            "note": fb.note,
            "release_sha": fb.release_sha,
            "experiment_id": fb.experiment_id,
            "variant": fb.variant,
            "created_at": fb.created_at.isoformat() if fb.created_at else None,
        })

    bundle = {
        "schema": "careerpilot.rsi_pull_bundle.v1",
        "pulled_at": now.isoformat(),
        "since": cutoff.isoformat(),
        "next_cursor": now.isoformat(),
        "current_release_sha": get_release_sha(),
        "redacted": True,
        "summary": ops_summary_data,
        "rsi_overview": overview,
        "bad_cases": bad_cases[:capped_limit * 2],
        "ux_feedback": ux_feedback[:capped_limit],
        "ux_friction_counts": ux_friction_counts,
        "positive_goldens": positive_goldens[:capped_limit],
    }
    return redact_sensitive_payload(bundle, max_str_bytes=8192)
