"""Error fingerprint normalization, deduplication merge helpers, and client/worker diagnostic emitters."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from collections.abc import Mapping
from typing import Any

from app.models.system_diagnostic import SystemDiagnostic

DEFAULT_DEDUP_WINDOW_SECONDS = 86_400
MAX_AFFECTED_WORKSPACES = 50
MAX_SAMPLE_CORRELATION_IDS = 5
MAX_SAMPLE_TASK_IDS = 20

FINGERPRINT_DEDUP_CATEGORIES = frozenset({
    SystemDiagnostic.CATEGORY_API_ERROR,
    SystemDiagnostic.CATEGORY_CLIENT_ERROR,
    SystemDiagnostic.CATEGORY_PROJECT_ANALYSIS,
    SystemDiagnostic.CATEGORY_PODCAST,
    SystemDiagnostic.CATEGORY_EXAM_GENERATION,
    SystemDiagnostic.CATEGORY_EXAM_SCORING,
})

DEDUP_OUTCOMES = frozenset({
    SystemDiagnostic.OUTCOME_FAILED,
    SystemDiagnostic.OUTCOME_OVERRUN,
})

_PROJECT_WARNING_CATEGORIES = frozenset({
    "BUDGET_EXHAUSTED",
    "DAILY_BUDGET_EXHAUSTED",
    "AUTH_BLOCKED",
    "RATE_LIMITED",
})

_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_HEX_SEG_RE = re.compile(r"/(?:task_|err_)?[0-9a-fA-F]{12,}\b")
_NUM_SEG_RE = re.compile(r"/\d+(?=/|$)")
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b")
_NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z_])#?\d+(?![A-Za-z_])")
_LONG_HEX_RE = re.compile(r"\b[0-9a-fA-F]{12,}\b")
_WS_COLLAPSE_RE = re.compile(r"\s+")


def normalize_error_path(path: str | None) -> str:
    raw = str(path or "").strip()
    if not raw:
        return ""
    clean = raw.split("?", 1)[0].split("#", 1)[0]
    clean = _UUID_RE.sub(":uuid", clean)
    clean = _HEX_SEG_RE.sub("/:id", clean)
    clean = _NUM_SEG_RE.sub("/:id", clean)
    return clean[:160]


def normalize_error_message(message: str | None, *, redact_fn) -> str:
    raw = redact_fn(str(message or "").strip(), max_bytes=1024)
    if not raw:
        return ""
    cleaned = _UUID_RE.sub("<uuid>", raw)
    cleaned = _ISO_TS_RE.sub("<ts>", cleaned)
    cleaned = _LONG_HEX_RE.sub("<hex>", cleaned)
    cleaned = _NUM_TOKEN_RE.sub("<n>", cleaned)
    cleaned = _WS_COLLAPSE_RE.sub(" ", cleaned).strip().lower()
    return cleaned[:140]


def compute_error_fingerprint(
    *,
    category: str,
    error_code: str | None = None,
    summary: Mapping[str, Any] | None = None,
    repro_payload: Mapping[str, Any] | None = None,
    release_sha: str | None = None,
    redact_fn=None,
) -> str:
    """Compute a stable 16-hex error fingerprint for deduplication and cross-user clustering."""
    if redact_fn is None:
        from app.ai.telemetry.diagnostics import redact_sensitive_text as redact_fn

    summ = summary if isinstance(summary, Mapping) else {}
    repro = repro_payload if isinstance(repro_payload, Mapping) else {}
    err_obj = repro.get("error") if isinstance(repro.get("error"), Mapping) else {}
    client_err = repro.get("client_error") if isinstance(repro.get("client_error"), Mapping) else {}
    repro_input = repro.get("input") if isinstance(repro.get("input"), Mapping) else {}
    raw_path = (
        summ.get("request_path")
        or repro_input.get("path")
        or client_err.get("path")
        or summ.get("client_page")
        or summ.get("page")
    )
    raw_msg = (
        summ.get("message")
        or err_obj.get("message")
        or err_obj.get("detail")
        or (repro.get("error") if isinstance(repro.get("error"), str) else None)
    )
    parts = [
        str(category or "").strip().lower(),
        str(error_code or "").strip().upper(),
        str(summ.get("http_status") or err_obj.get("status") or ""),
        normalize_error_path(str(raw_path or "")),
        str(summ.get("stage") or summ.get("error_category") or summ.get("exception_type") or "").strip().lower(),
        normalize_error_message(str(raw_msg or ""), redact_fn=redact_fn),
        str(release_sha or "").strip()[:40],
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8", errors="ignore")).hexdigest()[:16]


def merge_list_unique(existing: Any, additions: list[Any], *, max_items: int) -> list[Any]:
    out: list[Any] = []
    if isinstance(existing, list):
        for item in existing:
            if item is not None and item not in out:
                out.append(item)
    for item in additions:
        if item is not None and item not in out:
            out.append(item)
    return out[-max_items:]


def init_summary_metadata(
    safe_summary: dict[str, Any],
    *,
    fingerprint: str,
    now_iso: str,
    workspace_id: int | None,
    correlation_id: str | None,
    source_task_id: str | None,
    occurrence_delta: int,
) -> dict[str, Any]:
    merged = dict(safe_summary)
    merged["fingerprint"] = fingerprint
    merged["occurrence_count"] = max(1, int(merged.get("occurrence_count") or occurrence_delta or 1))
    merged.setdefault("first_seen_at", now_iso)
    merged["last_seen_at"] = now_iso
    ws_list = merge_list_unique(
        merged.get("affected_workspace_ids"),
        [workspace_id] if workspace_id is not None else [],
        max_items=MAX_AFFECTED_WORKSPACES,
    )
    if ws_list:
        merged["affected_workspace_ids"] = ws_list
    merged["affected_workspace_count"] = len(ws_list)
    corr_list = merge_list_unique(
        merged.get("sample_correlation_ids"),
        [correlation_id] if correlation_id else [],
        max_items=MAX_SAMPLE_CORRELATION_IDS,
    )
    if corr_list:
        merged["sample_correlation_ids"] = corr_list
    task_list = merge_list_unique(
        merged.get("sample_task_ids"),
        [source_task_id] if source_task_id else [],
        max_items=MAX_SAMPLE_TASK_IDS,
    )
    if task_list:
        merged["sample_task_ids"] = task_list
    return merged


def merge_into_existing_row(
    row: SystemDiagnostic,
    *,
    now_utc: dt.datetime,
    now_iso: str,
    fingerprint: str,
    workspace_id: int | None,
    correlation_id: str | None,
    source_task_id: str | None,
    safe_summary: dict[str, Any],
    safe_repro: dict[str, Any],
    occurrence_delta: int,
    increment_count: bool,
) -> None:
    cur_summary = dict(row.summary) if isinstance(row.summary, dict) else {}
    prev_count = max(1, int(cur_summary.get("occurrence_count") or 1))
    cur_summary["fingerprint"] = cur_summary.get("fingerprint") or fingerprint
    cur_summary["first_seen_at"] = cur_summary.get("first_seen_at") or (
        row.created_at.isoformat() if row.created_at else now_iso
    )
    cur_summary["last_seen_at"] = now_iso
    cur_summary["occurrence_count"] = prev_count + occurrence_delta if increment_count else prev_count

    ws_list = merge_list_unique(
        cur_summary.get("affected_workspace_ids"),
        [w for w in (row.workspace_id, workspace_id) if w is not None],
        max_items=MAX_AFFECTED_WORKSPACES,
    )
    if ws_list:
        cur_summary["affected_workspace_ids"] = ws_list
    cur_summary["affected_workspace_count"] = len(ws_list)

    corr_list = merge_list_unique(
        cur_summary.get("sample_correlation_ids"),
        [c for c in (row.correlation_id, correlation_id) if c],
        max_items=MAX_SAMPLE_CORRELATION_IDS,
    )
    if corr_list:
        cur_summary["sample_correlation_ids"] = corr_list

    task_list = merge_list_unique(
        cur_summary.get("sample_task_ids"),
        [t for t in (row.source_task_id, source_task_id) if t],
        max_items=MAX_SAMPLE_TASK_IDS,
    )
    if task_list:
        cur_summary["sample_task_ids"] = task_list

    for key in ("client_page", "request_path", "http_method", "http_status", "message"):
        if not cur_summary.get(key) and safe_summary.get(key):
            cur_summary[key] = safe_summary[key]

    row.summary = cur_summary
    if row.workspace_id is None and workspace_id is not None:
        row.workspace_id = workspace_id
    if source_task_id:
        row.source_task_id = source_task_id
    if increment_count:
        row.created_at = now_utc
    if safe_repro:
        cur_repro = dict(row.repro_payload) if isinstance(row.repro_payload, dict) else {}
        if "client_error" in safe_repro and "client_error" not in cur_repro:
            cur_repro["client_error"] = safe_repro["client_error"]
        if "error" in safe_repro and not cur_repro.get("error"):
            cur_repro["error"] = safe_repro["error"]
        row.repro_payload = cur_repro


async def record_client_error_batch(
    workspace_id: int,
    items: list[Mapping[str, Any]],
) -> dict[str, int]:
    """Ingest real-time client/Message-Center errors into system_diagnostics with deduplication."""
    from app.ai.telemetry.diagnostics import _record_diagnostic_internal

    recorded = 0
    deduplicated = 0
    for item in items[:20]:
        if not isinstance(item, Mapping):
            continue
        code = str(item.get("code") or "CLIENT_ERROR").strip()[:64] or "CLIENT_ERROR"
        status_raw = item.get("status")
        http_status = int(status_raw) if isinstance(status_raw, int) and not isinstance(status_raw, bool) else None
        path = str(item.get("path") or "").strip()[:200] or None
        method = str(item.get("method") or "").strip().upper()[:12] or None
        page = str(item.get("page") or "").strip()[:200] or None
        message = str(item.get("message") or "").strip()[:500] or None
        request_id = str(item.get("request_id") or "").strip()[:128] or None
        task_id = str(item.get("task_id") or "").strip()[:64] or None
        source = str(item.get("source") or "message_center").strip()[:32]
        occurrences_raw = item.get("occurrences")
        occurrences = max(1, min(int(occurrences_raw), 50)) if isinstance(occurrences_raw, int) else 1
        is_severe = (
            (http_status is not None and http_status >= 500)
            or code.startswith("FRONTEND_")
            or "CRASH" in code.upper()
            or "INTERNAL" in code.upper()
        )
        diag_id, was_dedup = await _record_diagnostic_internal(
            category=SystemDiagnostic.CATEGORY_CLIENT_ERROR,
            outcome=SystemDiagnostic.OUTCOME_FAILED,
            severity="error" if is_severe else "warning",
            correlation_id=request_id,
            workspace_id=workspace_id,
            source_task_id=task_id,
            error_code=code,
            summary={
                "source": source,
                "http_status": http_status,
                "request_path": path,
                "http_method": method,
                "client_page": page,
                "message": message,
            },
            repro_payload={
                "input": {"method": method, "path": path, "page": page, "source": source},
                "error": {
                    "code": code,
                    "status": http_status,
                    "message": message,
                    "detail": item.get("detail"),
                    "stack": item.get("stack"),
                },
                "client_error": dict(item),
            },
            deduplicate=True,
            occurrence_delta=occurrences,
        )
        if diag_id is not None:
            if was_dedup:
                deduplicated += 1
            else:
                recorded += 1
    return {"recorded": recorded, "deduplicated": deduplicated}


async def record_project_failure_diagnostic(
    *,
    workspace_id: int,
    project_id: int,
    run_id: int,
    stage: str,
    step_key: str,
    error_category: str,
    message: str,
    correlation_id: str | None = None,
    retry_count: int = 0,
    request_meta: Mapping[str, Any] | None = None,
) -> int | None:
    """Emit a deduplicated diagnostic row when a project analysis step reaches a terminal blocked state."""
    from app.ai.telemetry.diagnostics import record_diagnostic
    from app.ai.telemetry.http_middleware import current_correlation_id

    cat_norm = str(error_category or "FAILED").strip().upper()[:40]
    return await record_diagnostic(
        category=SystemDiagnostic.CATEGORY_PROJECT_ANALYSIS,
        outcome=SystemDiagnostic.OUTCOME_FAILED,
        severity="warning" if cat_norm in _PROJECT_WARNING_CATEGORIES else "error",
        correlation_id=correlation_id or current_correlation_id() or None,
        workspace_id=workspace_id,
        source_task_id=f"project_analysis:{run_id}",
        error_code=f"PROJECT_ANALYSIS_{cat_norm}",
        summary={
            "project_id": project_id,
            "run_id": run_id,
            "stage": stage,
            "error_category": cat_norm,
            "retry_count": retry_count,
            "message": str(message or "")[:500],
        },
        repro_payload={
            "input": {"project_id": project_id, "run_id": run_id, "stage": stage, "step_key": step_key},
            "error": {"category": cat_norm, "message": str(message or "")[:1000], "request_meta": dict(request_meta or {})},
        },
    )
