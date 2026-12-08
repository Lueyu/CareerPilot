"""系统四层诊断记录分页列表与单条详情脱敏查询。"""
from __future__ import annotations

import json
from app.ai.telemetry.analytics.attribution import _estimate_tokens
from app.ai.telemetry.diagnostics import redact_sensitive_text
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.telemetry.analytics.attribution import (
    _attribute_diagnostic,
    _iso,
    _window_start,
)
from app.ai.telemetry.diagnostics import redact_sensitive_payload
from app.models.system_diagnostic import SystemDiagnostic

def _serialize_list_item(r: SystemDiagnostic) -> dict[str, Any]:
    return {
        "id": r.id,
        "created_at": _iso(r.created_at),
        "category": r.category,
        "outcome": r.outcome,
        "severity": r.severity,
        "correlation_id": r.correlation_id,
        "workspace_id": r.workspace_id,
        "source_task_id": r.source_task_id,
        "error_code": r.error_code,
        "provider": r.provider,
        "model": r.model,
        "prompt_bundle_version": r.prompt_bundle_version,
        "prompt_sha256": r.prompt_sha256,
        "duration_ms": r.duration_ms,
        "ttft_ms": r.ttft_ms,
        "summary": r.summary or {},
        "user_action": r.user_action,
        "user_action_at": _iso(r.user_action_at),
        "has_repro_payload": bool(r.repro_payload),
    }


async def list_diagnostics(
    session: AsyncSession,
    *,
    days: int = 14,
    category: str | None = None,
    outcome: str | None = None,
    error_code: str | None = None,
    model: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
    include_eval: bool = False,
) -> dict[str, Any]:
    """Return lightweight paginated diagnostic items (omits 64KB repro_payload for fast list loads)."""
    cutoff = _window_start(days)
    filters = [SystemDiagnostic.created_at >= cutoff]
    if not include_eval:
        filters.append(SystemDiagnostic.is_eval.is_(False))
    if category and category.strip() and category.strip().lower() != "all":
        filters.append(SystemDiagnostic.category == category.strip())
    if outcome and outcome.strip() and outcome.strip().lower() != "all":
        filters.append(SystemDiagnostic.outcome == outcome.strip())
    if error_code and error_code.strip():
        filters.append(SystemDiagnostic.error_code == error_code.strip())
    if model and model.strip() and model.strip().lower() != "all":
        filters.append(SystemDiagnostic.model == model.strip())
    if search and search.strip():
        needle = f"%{search.strip()}%"
        filters.append(
            or_(
                SystemDiagnostic.error_code.ilike(needle),
                SystemDiagnostic.model.ilike(needle),
                SystemDiagnostic.source_task_id.ilike(needle),
                SystemDiagnostic.correlation_id.ilike(needle),
                SystemDiagnostic.category.ilike(needle),
                SystemDiagnostic.outcome.ilike(needle),
            )
        )

    total = int(
        (await session.execute(select(func.count(SystemDiagnostic.id)).where(*filters))).scalar() or 0
    )
    rows = list(
        (
            await session.scalars(
                select(SystemDiagnostic)
                .where(*filters)
                .order_by(SystemDiagnostic.id.desc())
                .offset(offset)
                .limit(limit)
            )
        ).all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_serialize_list_item(r) for r in rows],
    }


async def get_diagnostic_detail(
    session: AsyncSession, diag_id: int, *, include_eval: bool = False
) -> dict[str, Any] | None:
    """Return full 4-layer redacted diagnostic snapshot + deterministic attribution + 14d similar count."""
    row = await session.get(SystemDiagnostic, diag_id)
    if row is None or (not include_eval and getattr(row, "is_eval", False)):
        return None

    similar_filters = [
        SystemDiagnostic.created_at >= _window_start(14),
        SystemDiagnostic.category == row.category,
    ]
    if not include_eval:
        similar_filters.append(SystemDiagnostic.is_eval.is_(False))
    if row.error_code:
        similar_filters.append(SystemDiagnostic.error_code == row.error_code)
    else:
        similar_filters.append(SystemDiagnostic.outcome == row.outcome)

    similar_count = int(
        (await session.execute(select(func.count(SystemDiagnostic.id)).where(*similar_filters))).scalar() or 0
    )

    safe_summary = redact_sensitive_payload(row.summary or {})
    safe_repro = redact_sensitive_payload(row.repro_payload or {})
    attribution = _attribute_diagnostic(row)

    payload_text = json.dumps(safe_repro, ensure_ascii=False)
    return {
        **_serialize_list_item(row),
        "base_url": redact_sensitive_text(row.base_url_host or "") if row.base_url_host else None,
        "summary": safe_summary,
        "repro_payload": safe_repro,
        "similar_count_14d": similar_count,
        "attribution": attribution,
        "estimated_tokens": _estimate_tokens(payload_text),
    }

