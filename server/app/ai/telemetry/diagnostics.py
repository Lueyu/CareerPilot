"""Append-only 4-layer developer diagnostics recorder & sensitive-data redactor.

Guarantees:
- Never stores API keys, Bearer tokens, cookies, passwords, or raw auth secrets.
- Every write runs in a short-lived independent transaction and fails safely so
  diagnostic storage errors can NEVER disrupt user requests, exam generation, or billing.
- Rolling retention (30 days / max 5000 rows) keeps storage bounded automatically.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import re
import time
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import delete, select

from app import db as app_db
from app.models.system_diagnostic import SystemDiagnostic
from app.platform.runtime.failure_signals import FailureCode, record_failure

MAX_RAW_OUTPUT_BYTES = 65_536
RETENTION_DAYS = 30
RETENTION_MAX_ROWS = 5_000
_PRUNE_INTERVAL_SECONDS = 600.0
_last_prune_mono = 0.0

_SENSITIVE_KEY_TOKENS = (
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "password",
    "secret",
    "token",
    "credential",
    "private_key",
    "session_id",
)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-~+/=]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}"), "sk-[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"), "AIza[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}"), "gh_[REDACTED]"),
    (re.compile(r"(?i)(api[_-]?key|secret|password|authorization|cookie)\s*[:=]\s*['\"]?[^\s'\",;}{]{6,}['\"]?"), r"\1=[REDACTED]"),
)

_IGNORED_API_ERROR_PREFIXES = (
    "/healthz",
    "/readyz",
    "/api/v1/auth/me",
    "/api/v1/auth/login",
    "/api/v1/auth/session",
    "/api/v1/telemetry/events",
)


def extract_base_url_host(base_url: str | None) -> str | None:
    raw = str(base_url or "").strip()
    if not raw:
        return None
    try:
        parsed = urlparse(raw)
        if parsed.hostname:
            host = parsed.hostname
            if parsed.port:
                host = f"{host}:{parsed.port}"
            return host[:160]
    except Exception:
        pass
    return None


def redact_sensitive_text(text: str, *, max_bytes: int = MAX_RAW_OUTPUT_BYTES) -> str:
    if not isinstance(text, str):
        text = str(text)
    cleaned = text
    for pattern, repl in _SECRET_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    encoded = cleaned.encode("utf-8", errors="ignore")
    if len(encoded) <= max_bytes:
        return cleaned
    truncated = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return truncated + "\n...[TRUNCATED_AT_64KB]"


def _is_sensitive_key(key: str) -> bool:
    low = key.strip().lower()
    # Allow safe counter/token-usage keys like prompt_tokens, max_tokens, token_only
    if low in {
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "reasoning_tokens",
        "max_tokens",
        "output_limit",
        "tokens",
        "token_only",
        "billing_mode",
    } or low.endswith("_tokens"):
        return False
    return any(tok in low for tok in _SENSITIVE_KEY_TOKENS)


def redact_sensitive_payload(
    value: Any,
    *,
    max_str_bytes: int = MAX_RAW_OUTPUT_BYTES,
    max_depth: int = 10,
    max_items: int = 120,
) -> Any:
    if max_depth <= 0:
        return "[MAX_DEPTH]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_sensitive_text(value, max_bytes=max_str_bytes)
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for idx, (k, v) in enumerate(value.items()):
            if idx >= max_items:
                out["__truncated_keys__"] = True
                break
            ks = str(k)
            if _is_sensitive_key(ks):
                out[ks] = "[REDACTED]"
            else:
                out[ks] = redact_sensitive_payload(
                    v,
                    max_str_bytes=max_str_bytes,
                    max_depth=max_depth - 1,
                    max_items=max_items,
                )
        return out
    if isinstance(value, (list, tuple, set)):
        seq = list(value)
        clipped = seq[:max_items]
        result = [
            redact_sensitive_payload(
                item,
                max_str_bytes=max_str_bytes,
                max_depth=max_depth - 1,
                max_items=max_items,
            )
            for item in clipped
        ]
        if len(seq) > max_items:
            result.append(f"...[{len(seq) - max_items} more items truncated]")
        return result
    return redact_sensitive_text(str(value), max_bytes=min(4096, max_str_bytes))


async def _maybe_prune(db) -> None:
    global _last_prune_mono
    now_m = time.monotonic()
    if now_m - _last_prune_mono < _PRUNE_INTERVAL_SECONDS:
        return
    _last_prune_mono = now_m
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=RETENTION_DAYS)
    await db.execute(delete(SystemDiagnostic).where(SystemDiagnostic.created_at < cutoff))
    nth_id = await db.scalar(
        select(SystemDiagnostic.id)
        .order_by(SystemDiagnostic.id.desc())
        .offset(RETENTION_MAX_ROWS)
        .limit(1)
    )
    if nth_id is not None:
        await db.execute(delete(SystemDiagnostic).where(SystemDiagnostic.id <= nth_id))


async def record_diagnostic(
    *,
    category: str,
    outcome: str,
    severity: str = "info",
    correlation_id: str | None = None,
    workspace_id: int | None = None,
    source_task_id: str | None = None,
    error_code: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    prompt_bundle_version: str | None = None,
    prompt_sha256: str | None = None,
    duration_ms: int | None = None,
    ttft_ms: int | None = None,
    user_action: str | None = None,
    summary: Mapping[str, Any] | None = None,
    repro_payload: Mapping[str, Any] | None = None,
    release_sha: str | None = None,
    experiment_id: int | None = None,
    variant: str | None = None,
    session_factory: Any | None = None,
) -> int | None:
    """Persist one redacted 4-layer diagnostic row inside an isolated transaction."""
    try:
        from app.ai.rsi.context import current_rsi_attribution

        rsi_attr = current_rsi_attribution()
        resolved_release = (release_sha or rsi_attr.release_sha or "")[:40] or None
        resolved_exp_id = experiment_id if experiment_id is not None else rsi_attr.experiment_id
        resolved_variant = (variant or rsi_attr.variant or "")[:16] or None
        safe_summary = redact_sensitive_payload(dict(summary or {}), max_str_bytes=4096)
        safe_repro = redact_sensitive_payload(dict(repro_payload or {}), max_str_bytes=MAX_RAW_OUTPUT_BYTES)
        now_utc = dt.datetime.now(dt.timezone.utc)
        factory = session_factory or app_db.SessionLocal
        async with factory.begin() as db:
            row = SystemDiagnostic(
                created_at=now_utc,
                category=str(category)[:32],
                outcome=str(outcome)[:32],
                severity=str(severity)[:16],
                correlation_id=(str(correlation_id)[:128] if correlation_id else None),
                workspace_id=workspace_id,
                source_task_id=(str(source_task_id)[:64] if source_task_id else None),
                error_code=(str(error_code)[:64] if error_code else None),
                provider=(str(provider)[:64] if provider else None),
                model=(str(model)[:120] if model else None),
                base_url_host=extract_base_url_host(base_url),
                prompt_bundle_version=(str(prompt_bundle_version)[:80] if prompt_bundle_version else None),
                prompt_sha256=(str(prompt_sha256)[:64] if prompt_sha256 else None),
                release_sha=resolved_release,
                experiment_id=resolved_exp_id,
                variant=resolved_variant,
                duration_ms=int(duration_ms) if isinstance(duration_ms, (int, float)) else None,
                ttft_ms=int(ttft_ms) if isinstance(ttft_ms, (int, float)) else None,
                user_action=(str(user_action)[:32] if user_action else None),
                user_action_at=now_utc if user_action else None,
                summary=safe_summary if isinstance(safe_summary, dict) else {},
                repro_payload=safe_repro if isinstance(safe_repro, dict) else {},
            )
            db.add(row)
            await db.flush()
            diag_id = int(row.id)
            await _maybe_prune(db)
            return diag_id
    except Exception:
        record_failure(FailureCode.DIAGNOSTIC_WRITE)
        return None


async def record_user_action(
    source_task_id: str,
    action: str,
    *,
    workspace_id: int | None = None,
    fallback_snapshot: Mapping[str, Any] | None = None,
) -> int | None:
    """Attach a user disposal action (retried/deleted/cleared/fallback_bank) to an existing diagnostic,
    or archive a new diagnostic row from fallback_snapshot before the source task is deleted."""
    if not source_task_id:
        return None
    try:
        now_utc = dt.datetime.now(dt.timezone.utc)
        async with app_db.SessionLocal.begin() as db:
            row = await db.scalar(
                select(SystemDiagnostic)
                .where(SystemDiagnostic.source_task_id == str(source_task_id)[:64])
                .order_by(SystemDiagnostic.id.desc())
                .limit(1)
            )
            if row is not None:
                row.user_action = str(action)[:32]
                row.user_action_at = now_utc
                return int(row.id)
        if fallback_snapshot is not None:
            snap = dict(fallback_snapshot)
            return await record_diagnostic(
                category=str(snap.get("category") or SystemDiagnostic.CATEGORY_EXAM_GENERATION),
                outcome=str(snap.get("outcome") or SystemDiagnostic.OUTCOME_FAILED),
                severity=str(snap.get("severity") or "error"),
                correlation_id=snap.get("correlation_id"),
                workspace_id=workspace_id if workspace_id is not None else snap.get("workspace_id"),
                source_task_id=source_task_id,
                error_code=snap.get("error_code"),
                provider=snap.get("provider"),
                model=snap.get("model"),
                base_url=snap.get("base_url"),
                prompt_bundle_version=snap.get("prompt_bundle_version"),
                prompt_sha256=snap.get("prompt_sha256"),
                duration_ms=snap.get("duration_ms"),
                ttft_ms=snap.get("ttft_ms"),
                user_action=action,
                summary=snap.get("summary") if isinstance(snap.get("summary"), Mapping) else {},
                repro_payload=snap.get("repro_payload") if isinstance(snap.get("repro_payload"), Mapping) else {},
            )
        return None
    except Exception:
        record_failure(FailureCode.DIAGNOSTIC_WRITE)
        return None


def should_record_api_error(path: str, status: int, error_code: str | None) -> bool:
    if status < 400:
        return False
    clean_path = str(path or "").strip()
    if not clean_path.startswith("/api/"):
        return False
    if any(clean_path.startswith(prefix) for prefix in _IGNORED_API_ERROR_PREFIXES):
        return False
    # Exclude routine unauthenticated/forbidden/not-found probes unless they carry a catalog business code
    if status in (401, 403, 404) and error_code in (None, "UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND", "HTTP_ERROR"):
        return False
    return True


_BACKGROUND_DIAG_TASKS: set[asyncio.Task[Any]] = set()


def schedule_api_error_diagnostic(
    *,
    path: str,
    method: str,
    status: int,
    error_code: str | None,
    correlation_id: str | None,
    error_obj: Mapping[str, Any] | None,
    context: Mapping[str, Any] | None = None,
) -> None:
    """Fire-and-forget safe archiving of structured API errors into system_diagnostics."""
    if not should_record_api_error(path, status, error_code):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if loop.is_closed():
        return

    ctx = dict(context or {})
    task = loop.create_task(
        record_diagnostic(
            category=SystemDiagnostic.CATEGORY_API_ERROR,
            outcome=SystemDiagnostic.OUTCOME_FAILED,
            severity="error" if status >= 500 else "warning",
            correlation_id=correlation_id,
            error_code=error_code or f"HTTP_{status}",
            provider=ctx.get("provider"),
            model=ctx.get("model"),
            base_url=ctx.get("base_url"),
            summary={
                "http_status": status,
                "request_path": path[:200],
                "http_method": method[:12],
                "message": (error_obj or {}).get("message") if isinstance(error_obj, Mapping) else None,
            },
            repro_payload={
                "input": {
                    "method": method,
                    "path": path,
                    "context": ctx,
                },
                "error": dict(error_obj or {}) if isinstance(error_obj, Mapping) else {},
            },
        )
    )
    _BACKGROUND_DIAG_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_DIAG_TASKS.discard)
