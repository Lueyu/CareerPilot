"""Resilient streaming AI Live Exam background task engine & unified Task Center aggregator.

Key guarantees:
- Max 3 concurrent queued/running AI Live Exam tasks per workspace (429 TASK_CONCURRENCY_LIMIT).
- Adaptive timeout: max(120, target_count * 60) seconds (1 minute per question).
- Streaming generation in bounded batches (<= 6 questions/batch) with real-time SSE events:
  - Captures native `reasoning_content` (reasoning models) AND incrementally parses completed
    question objects from JSON content streams (standard models like deepseek-chat).
- Partial-success auto-recovery: every question is individually validated against
  LiveExamQuestionSchema + Rubric + question_snapshot(). Valid questions are retained;
  invalid/missing slots trigger up to 3 automatic targeted regeneration/replacement rounds
  before failing closed.
- Zero DB locks held across LLM calls (short-lived checkpoint transactions only).
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import time
from collections.abc import AsyncIterator, Callable
from contextlib import suppress
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.error_catalog import (
    StructuredHttpError,
    build_error_object,
    classify_llm_error,
    sanitize_upstream_text,
)
from app import db as app_db
from app.generation_i18n import with_output_language
from app.i18n import Locale, request_language, using_language
from app.models.app_setting import AppSetting
from app.models.assessment import ScoringRun
from app.models.background_task import BackgroundTask
from app.models.exam import Exam
from app.models.podcast import PodcastEpisode
from app.models.project import Project
from app.models.project_analysis import ProjectAnalysis
from app.models.question import Question
from app.models.system_diagnostic import SystemDiagnostic
from app.models.workspace import Workspace
from app.observability import current_correlation_id
from app.services.diagnostics import record_diagnostic, record_user_action, redact_sensitive_text
from app.services.interview_exam import (
    InterviewExamConfig,
    LiveExamPaperSchema,
    QuestionFormat,
    _resolve_live_skill,
    build_live_exam_system_prompt,
    fill_missing_live_questions_from_bank,
    resolve_live_exam_llm_config,
    validate_and_build_live_question_detailed,
)
from app.services.llm import adapter as llm_adapter
from app.services.llm import prompt_messages
from app.services.llm_dialect import resolve_dialect
from app.services.model_outbound import OutboundPolicyError
from app.services.private_model_billing import BillingScope, BudgetPolicyError
from app.services.structured_output import (
    _is_endpoint_schema_unsupported,
    _mark_endpoint_schema_unsupported,
    compile_strict_response_format,
    extract_json_text,
)

MAX_CONCURRENT_LIVE_EXAM_TASKS = 3
MAX_AUTO_RECOVERY_ROUNDS = 3
BATCH_SIZE = 4
MAX_THINKING_ENTRIES = 160

_HARD_NO_BANK_FALLBACK_CODES = frozenset({
    "AI_LIVE_LLM_UNCONFIGURED",
    "LLM_NOT_CONFIGURED",
    "LLM_AUTH_INVALID",
    "LLM_INSUFFICIENT_BALANCE",
    "LLM_MODEL_NOT_FOUND",
    "DAILY_BUDGET_EXHAUSTED",
    "DAILY_BUDGET_REQUIRED",
    "MODEL_OUTBOUND_POLICY",
    "OUTBOUND_HTTP_NOT_ALLOWED",
    "OUTBOUND_PRIVATE_IP_BLOCKED",
    "OUTBOUND_INVALID_URL",
    "RECOVERY_QUARANTINED",
    "BILLING_CONFIGURATION",
    "BILLING_SCOPE_REQUIRED",
    "OUTPUT_LIMIT_REQUIRED",
})

FORMAT_LABELS_ZH: dict[str, str] = {
    "single_choice": "单选题",
    "multi_choice": "多选题",
    "fill_blank": "填空题",
    "spot_bug": "代码排错",
    "open": "简答题",
    "code": "编码题",
}
FORMAT_LABELS_EN: dict[str, str] = {
    "single_choice": "Single choice",
    "multi_choice": "Multi choice",
    "fill_blank": "Fill blank",
    "spot_bug": "Spot bug",
    "open": "Open",
    "code": "Code",
}

_ACTIVE_TASKS: dict[str, asyncio.Task[Any]] = {}
_SUBSCRIBERS: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}


def dynamic_timeout_seconds(target_count: int) -> int:
    """1 minute per question, minimum 120s."""
    return max(120, int(target_count) * 60)


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _format_label(fmt: str, english: bool) -> str:
    table = FORMAT_LABELS_EN if english else FORMAT_LABELS_ZH
    return table.get(fmt, fmt)


def _mix_summary(mix: dict[str, int], english: bool) -> str:
    sep = ", " if english else " · "
    parts = [f"{_format_label(fmt, english)} {qty}" for fmt, qty in mix.items() if qty > 0]
    return sep.join(parts)


def plan_batches(mix: dict[QuestionFormat, int], batch_size: int = BATCH_SIZE) -> list[dict[QuestionFormat, int]]:
    """Split a target format mix into bounded batches (<= batch_size questions each)."""
    remaining: dict[QuestionFormat, int] = {k: v for k, v in mix.items() if v > 0}
    batches: list[dict[QuestionFormat, int]] = []
    while any(v > 0 for v in remaining.values()):
        batch: dict[QuestionFormat, int] = {}
        budget = max(1, batch_size)
        for fmt in list(remaining.keys()):
            qty = remaining[fmt]
            if qty <= 0 or budget <= 0:
                continue
            take = min(qty, budget)
            batch[fmt] = take
            remaining[fmt] = qty - take
            budget -= take
        if batch:
            batches.append(batch)
    return batches


class _IncrementalQuestionScanner:
    """Incremental JSON scanner extracting completed objects inside the `"questions": [...]` array."""

    def __init__(self) -> None:
        self._buf = ""
        self._in_array = False
        self._array_pos = 0
        self._in_str = False
        self._escape = False
        self._obj_depth = 0
        self._obj_start = -1
        self._scan_pos = 0
        self.found_count = 0

    def feed(self, chunk: str) -> list[dict[str, Any]]:
        if not chunk:
            return []
        self._buf += chunk
        found: list[dict[str, Any]] = []

        if not self._in_array:
            key_idx = self._buf.find('"questions"')
            if key_idx < 0:
                return []
            bracket_idx = self._buf.find("[", key_idx + len('"questions"'))
            if bracket_idx < 0:
                return []
            self._in_array = True
            self._scan_pos = bracket_idx + 1

        n = len(self._buf)
        i = self._scan_pos
        while i < n:
            ch = self._buf[i]
            if self._in_str:
                if self._escape:
                    self._escape = False
                elif ch == "\\":
                    self._escape = True
                elif ch == '"':
                    self._in_str = False
            else:
                if ch == '"':
                    self._in_str = True
                elif ch == "{":
                    if self._obj_depth == 0:
                        self._obj_start = i
                    self._obj_depth += 1
                elif ch == "}":
                    if self._obj_depth > 0:
                        self._obj_depth -= 1
                        if self._obj_depth == 0 and self._obj_start >= 0:
                            raw_obj = self._buf[self._obj_start : i + 1]
                            self._obj_start = -1
                            try:
                                parsed = json.loads(raw_obj)
                                if isinstance(parsed, dict):
                                    self.found_count += 1
                                    found.append(parsed)
                            except Exception:
                                pass
                elif ch == "]" and self._obj_depth == 0:
                    self._scan_pos = i + 1
                    break
            i += 1
        self._scan_pos = i
        return found


def _default_stages(english: bool, total: int) -> list[dict[str, Any]]:
    return [
        {
            "key": "preparing",
            "label": "Load context & model" if english else "读取岗位与模型配置",
            "status": "running",
            "detail": "",
            "duration_ms": None,
        },
        {
            "key": "planning",
            "label": f"Plan mix ({total} Q)" if english else f"规划题型配比（{total} 题）",
            "status": "pending",
            "detail": "",
            "duration_ms": None,
        },
        {
            "key": "generating",
            "label": "Stream & validate items" if english else "流式生成与严格校验",
            "status": "pending",
            "detail": "",
            "duration_ms": None,
        },
        {
            "key": "repairing",
            "label": "Auto-fill / replace invalid" if english else "自动补齐失败题",
            "status": "pending",
            "detail": "",
            "duration_ms": None,
        },
        {
            "key": "persisting",
            "label": "Save paper & notify" if english else "写入试卷并推送通知",
            "status": "pending",
            "detail": "",
            "duration_ms": None,
        },
    ]


def _publish(task_id: str, event_type: str, payload: dict[str, Any]) -> None:
    queues = list(_SUBSCRIBERS.get(task_id) or ())
    if not queues:
        return
    msg = {"event": event_type, "data": payload}
    for q in queues:
        try:
            q.put_nowait(msg)
        except asyncio.QueueFull:
            with suppress(asyncio.QueueEmpty):
                q.get_nowait()
            with suppress(asyncio.QueueFull):
                q.put_nowait(msg)


def _elapsed_ms_for(row: BackgroundTask) -> int:
    start = row.started_at or row.created_at
    if not start:
        return 0
    end = row.finished_at or _utc_now()
    return max(0, int((end - start).total_seconds() * 1000))


def serialize_background_task(row: BackgroundTask) -> dict[str, Any]:
    active = row.status in (BackgroundTask.STATUS_QUEUED, BackgroundTask.STATUS_RUNNING)
    can_retry = row.status in (BackgroundTask.STATUS_FAILED, BackgroundTask.STATUS_CANCELLED)
    result_url = f"/chat/exam/{row.result_exam_id}" if row.result_exam_id else None
    return {
        "id": row.id,
        "source": "background_task",
        "kind": row.kind,
        "status": row.status,
        "title": row.title,
        "stage": row.stage,
        "progress_pct": int(row.progress_pct or 0),
        "target_count": int(row.target_count or 0),
        "completed_count": int(row.completed_count or 0),
        "retry_round": int(row.retry_round or 0),
        "max_retry_rounds": int(row.max_retry_rounds or MAX_AUTO_RECOVERY_ROUNDS),
        "timeout_seconds": int(row.timeout_seconds or 300),
        "elapsed_ms": _elapsed_ms_for(row),
        "model_name": row.model_name,
        "origin_session_id": row.origin_session_id,
        "result_exam_id": row.result_exam_id,
        "result_url": result_url,
        "stages": list(row.stages_json or []),
        "thinking_log": list(row.thinking_log or []),
        "error_detail": row.error_detail,
        "can_cancel": active,
        "can_retry": can_retry,
        "can_fallback_bank": row.kind == BackgroundTask.KIND_AI_LIVE_EXAM and row.status == BackgroundTask.STATUS_FAILED,
        "config": dict(row.config_json or {}),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
    }


async def count_active_live_exam_tasks(session: AsyncSession, workspace_id: int) -> int:
    count = await session.scalar(
        select(func.count(BackgroundTask.id)).where(
            BackgroundTask.workspace_id == workspace_id,
            BackgroundTask.kind == BackgroundTask.KIND_AI_LIVE_EXAM,
            BackgroundTask.status.in_((BackgroundTask.STATUS_QUEUED, BackgroundTask.STATUS_RUNNING)),
        )
    )
    return int(count or 0)


async def create_live_exam_task(
    session: AsyncSession,
    ws: Workspace,
    *,
    config: InterviewExamConfig,
    question_count: int,
    duration_minutes: int | None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Validate prerequisites & concurrency limit (<=3), persist task row, and spawn background runner."""
    lang = request_language()
    english = lang == "en"

    if config.source != "ai_live":
        raise HTTPException(422, "Async task endpoint requires interview_agent.source='ai_live'.")

    if config.origin_session_id is not None:
        from app.services.study_practice import owned_session
        await owned_session(session, ws.id, config.origin_session_id)

    cfg = await resolve_live_exam_llm_config(ws.id)
    if cfg.get("source") == "none" or not all(cfg.get(k) for k in ("provider", "base_url", "model", "api_key")):
        raise StructuredHttpError("AI_LIVE_LLM_UNCONFIGURED")

    # Serialize only the quick concurrency check + task row insert on workspace lock (milliseconds, zero LLM!).
    await session.execute(select(Workspace.id).where(Workspace.id == ws.id).with_for_update())
    active_count = await count_active_live_exam_tasks(session, ws.id)
    if active_count >= MAX_CONCURRENT_LIVE_EXAM_TASKS:
        raise StructuredHttpError(
            "TASK_CONCURRENCY_LIMIT",
            context={"active_count": active_count, "max_concurrent": MAX_CONCURRENT_LIVE_EXAM_TASKS},
        )

    mix = config.target_mix(question_count)
    total = sum(mix.values())
    timeout_sec = dynamic_timeout_seconds(total)
    topic_label = config.topic.strip() or ("AI Engineering" if english else "综合能力")
    title = (
        f"AI Live Exam · {topic_label} ({total} Q)"
        if english
        else f"AI 实时出卷 · {topic_label}（{total} 题）"
    )[:200]

    task_id = f"task_{uuid4().hex[:16]}"
    config_payload = {
        "kind": Exam.KIND_BANK,
        "question_count": total,
        "duration_minutes": duration_minutes or config.duration_minutes or 20,
        "idempotency_key": idempotency_key,
        "interview_agent": {
            **config.model_dump(),
            "source": "ai_live",
            "question_mix": dict(mix),
            "duration_minutes": duration_minutes or config.duration_minutes or 20,
        },
        "lang": lang,
    }
    now = _utc_now()
    row = BackgroundTask(
        id=task_id,
        workspace_id=ws.id,
        kind=BackgroundTask.KIND_AI_LIVE_EXAM,
        status=BackgroundTask.STATUS_QUEUED,
        title=title,
        origin_session_id=config.origin_session_id,
        target_count=total,
        completed_count=0,
        retry_round=0,
        max_retry_rounds=MAX_AUTO_RECOVERY_ROUNDS,
        timeout_seconds=timeout_sec,
        stage="preparing",
        progress_pct=4,
        model_name=str(cfg.get("model") or "")[:120] or None,
        config_json=config_payload,
        stages_json=_default_stages(english, total),
        thinking_log=[],
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)

    serialized = serialize_background_task(row)
    _spawn_task_runner(task_id, ws.id, config_payload, lang, current_correlation_id())
    return serialized


def _spawn_task_runner(
    task_id: str,
    workspace_id: int,
    config_payload: dict[str, Any],
    lang: str,
    correlation_id: str | None,
) -> asyncio.Task[Any]:
    runner = asyncio.create_task(
        _run_live_exam_task(task_id, workspace_id, config_payload, lang, correlation_id),
        name=f"live-exam-{task_id}",
    )
    _ACTIVE_TASKS[task_id] = runner

    def _cleanup(_fut: asyncio.Task[Any]) -> None:
        if _ACTIVE_TASKS.get(task_id) is runner:
            _ACTIVE_TASKS.pop(task_id, None)

    runner.add_done_callback(_cleanup)
    return runner


async def _checkpoint(
    task_id: str,
    *,
    status: str | None = None,
    stage: str | None = None,
    progress_pct: int | None = None,
    completed_count: int | None = None,
    retry_round: int | None = None,
    model_name: str | None = None,
    stages: list[dict[str, Any]] | None = None,
    thinking_log: list[dict[str, Any]] | None = None,
    result_exam_id: int | None = None,
    error_detail: dict[str, Any] | None = None,
    started_at: dt.datetime | None = None,
    finished_at: dt.datetime | None = None,
    event_type: str = "progress",
) -> dict[str, Any] | None:
    """Persist task state in a short-lived transaction and broadcast to live SSE subscribers."""
    async with app_db.SessionLocal() as db:
        row = await db.get(BackgroundTask, task_id)
        if row is None:
            return None
        # Do not overwrite a user cancellation with progress updates.
        if row.status == BackgroundTask.STATUS_CANCELLED and status != BackgroundTask.STATUS_CANCELLED:
            return serialize_background_task(row)
        if status is not None:
            row.status = status
        if stage is not None:
            row.stage = stage
        if progress_pct is not None:
            row.progress_pct = max(0, min(100, int(progress_pct)))
        if completed_count is not None:
            row.completed_count = int(completed_count)
        if retry_round is not None:
            row.retry_round = int(retry_round)
        if model_name is not None:
            row.model_name = model_name[:120]
        if stages is not None:
            row.stages_json = stages
        if thinking_log is not None:
            row.thinking_log = thinking_log[-MAX_THINKING_ENTRIES:]
        if result_exam_id is not None:
            row.result_exam_id = result_exam_id
        if error_detail is not None:
            row.error_detail = error_detail
        if started_at is not None and row.started_at is None:
            row.started_at = started_at
        if finished_at is not None:
            row.finished_at = finished_at
        row.updated_at = _utc_now()
        await db.commit()
        await db.refresh(row)
        snap = serialize_background_task(row)
    _publish(task_id, event_type, snap)
    return snap


def _mark_stage(
    stages: list[dict[str, Any]],
    key: str,
    status: str,
    *,
    detail: str | None = None,
    duration_ms: int | None = None,
) -> list[dict[str, Any]]:
    updated: list[dict[str, Any]] = []
    for item in stages:
        copy_item = dict(item)
        if copy_item["key"] == key:
            copy_item["status"] = status
            if detail is not None:
                copy_item["detail"] = detail
            if duration_ms is not None:
                copy_item["duration_ms"] = duration_ms
        updated.append(copy_item)
    return updated


def _extract_questions_list(raw_content: str) -> list[dict[str, Any]]:
    """Extract question dicts from full JSON or gracefully salvage individual JSON objects."""
    try:
        clean = extract_json_text(raw_content)
        parsed = json.loads(clean)
        if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list):
            return [item for item in parsed["questions"] if isinstance(item, dict)]
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, dict)]
    except Exception:
        pass
    # Fallback: salvage valid objects scanned incrementally even if outer JSON was truncated!
    scanner = _IncrementalQuestionScanner()
    return scanner.feed(raw_content)


async def _stream_single_batch(
    *,
    task_id: str,
    workspace_id: int,
    cfg: dict[str, Any],
    config: InterviewExamConfig,
    skill_name: str,
    batch_mix: dict[QuestionFormat, int],
    avoid_titles: list[str],
    repair_feedback: list[str],
    round_idx: int,
    batch_idx: int,
    remaining_deadline_sec: float,
    on_reasoning_line: Callable[[str], Any],
    on_question_seen: Callable[[dict[str, Any]], Any],
) -> tuple[list[dict[str, Any]], Any, dict[str, Any] | None, dict[str, Any]]:
    """Run one streaming LLM call for a bounded batch of questions (with schema/non-stream fallbacks)."""
    batch_total = sum(batch_mix.values())
    user_payload: dict[str, Any] = {
        "topic": config.topic.strip() or skill_name,
        "mode": config.mode,
        "difficulty": config.difficulty or 3,
        "total_questions": batch_total,
        "question_mix": dict(batch_mix),
    }
    if avoid_titles:
        user_payload["avoid_duplicate_titles"] = avoid_titles[-20:]
    if repair_feedback:
        user_payload["previous_validation_issues_to_fix"] = repair_feedback[-8:]

    sys_prompt = build_live_exam_system_prompt(batch_mix)
    if repair_feedback:
        sys_prompt += (
            "\nIMPORTANT REPAIR INSTRUCTIONS: You are generating ONLY the missing/replacement items "
            "specified in `question_mix`. Do NOT repeat any title listed in `avoid_duplicate_titles`. "
            "Fix every schema/rubric/blank-slot flaw noted in `previous_validation_issues_to_fix`."
        )

    messages = prompt_messages(
        with_output_language(sys_prompt),
        json.dumps(user_payload, ensure_ascii=False),
    )

    # Give thinking/reasoning models generous output headroom so reasoning_tokens never truncate JSON at 4096
    batch_cfg = dict(cfg)
    recommended_limit = min(12000, max(8192, batch_total * 2000))
    existing_limit = batch_cfg.get("output_limit")
    if not isinstance(existing_limit, int) or existing_limit < recommended_limit:
        batch_cfg["output_limit"] = recommended_limit

    dialect = resolve_dialect(batch_cfg.get("provider"), batch_cfg.get("model"))
    compiled_response_format: dict[str, Any] | None = None
    if dialect.supports_json_schema and not _is_endpoint_schema_unsupported(batch_cfg):
        try:
            compiled_response_format = compile_strict_response_format(LiveExamPaperSchema)
        except Exception:
            compiled_response_format = None

    scanner = _IncrementalQuestionScanner()
    reasoning_buf = ""
    raw_reasoning_parts: list[str] = []
    raw_reasoning_bytes = 0
    last_reasoning_emit = 0.0

    async def handle_reasoning(delta: str) -> None:
        nonlocal reasoning_buf, last_reasoning_emit, raw_reasoning_bytes
        if not delta:
            return
        if raw_reasoning_bytes < 65_536:
            raw_reasoning_parts.append(delta)
            raw_reasoning_bytes += len(delta.encode("utf-8", errors="ignore"))
        reasoning_buf += delta
        now_m = time.monotonic()
        if len(reasoning_buf) >= 90 or (now_m - last_reasoning_emit >= 1.2 and len(reasoning_buf) >= 24):
            clean = sanitize_upstream_text(reasoning_buf, max_len=180)
            reasoning_buf = ""
            last_reasoning_emit = now_m
            if clean:
                await on_reasoning_line(clean)

    async def handle_content(delta: str) -> None:
        items = scanner.feed(delta)
        for obj in items:
            await on_question_seen(obj)

    per_call_timeout = max(35.0, min(180.0, remaining_deadline_sec))
    scope_tag = f"ai_live_task:{task_id}:r{round_idx}b{batch_idx}"
    t_call = time.monotonic()
    response_format_mode = "json_schema" if compiled_response_format is not None else "json_object"

    res = await llm_adapter.complete(
        messages,
        cfg=batch_cfg,
        json_mode=compiled_response_format is None,
        response_format=compiled_response_format,
        stream=True,
        timeout=per_call_timeout,
        total_timeout=per_call_timeout,
        first_content_timeout=min(90.0, per_call_timeout),
        on_reasoning=handle_reasoning,
        on_content=handle_content,
        billing_scope=BillingScope(workspace_id, scope_tag),
    )

    # If strict json_schema was rejected by an OpenAI-compatible relay (400 zero-charge), fall back cleanly
    if not res.ok and (res.error or {}).get("schema_rejected") and compiled_response_format is not None:
        _mark_endpoint_schema_unsupported(batch_cfg)
        response_format_mode = "json_object_fallback"
        scanner = _IncrementalQuestionScanner()
        res = await llm_adapter.complete(
            messages,
            cfg=batch_cfg,
            json_mode=True,
            stream=True,
            timeout=per_call_timeout,
            total_timeout=per_call_timeout,
            first_content_timeout=min(90.0, per_call_timeout),
            on_reasoning=handle_reasoning,
            on_content=handle_content,
            billing_scope=BillingScope(workspace_id, f"{scope_tag}:json_obj"),
        )

    # Flush trailing reasoning text
    if reasoning_buf.strip():
        clean = sanitize_upstream_text(reasoning_buf, max_len=180)
        if clean:
            await on_reasoning_line(clean)

    # If streaming returned content OR partially scanned items even before truncation, salvage them!
    raw_items: list[dict[str, Any]] = []
    if res.ok and isinstance(res.content, str) and res.content.strip():
        raw_items = _extract_questions_list(res.content)
    elif scanner.found_count > 0:
        # Salvage already-completed items from a stream that later truncated (e.g., output_truncated)
        raw_items = _extract_questions_list(scanner._buf)
    elif not res.ok and (res.error or {}).get("kind") == "invalid_response" and remaining_deadline_sec > 35:
        # Some OpenAI-compatible relays reject streaming + json_mode; cleanly retry once non-stream.
        res = await llm_adapter.complete(
            messages,
            cfg=batch_cfg,
            json_mode=True,
            stream=False,
            timeout=max(30.0, min(120.0, remaining_deadline_sec)),
            billing_scope=BillingScope(workspace_id, f"{scope_tag}:nonstream"),
        )
        if res.ok and isinstance(res.content, str) and res.content.strip():
            raw_items = _extract_questions_list(res.content)

    call_meta = dict(getattr(res, "meta", None) or {})
    round_trace: dict[str, Any] = {
        "round": round_idx,
        "batch": batch_idx,
        "batch_mix": dict(batch_mix),
        "dialect": dialect.name,
        "response_format_mode": response_format_mode,
        "max_tokens": batch_cfg.get("output_limit"),
        "prompt_bundle_version": call_meta.get("prompt_bundle_version"),
        "prompt_sha256": call_meta.get("prompt_sha256"),
        "messages": messages if round_idx == 0 and batch_idx == 1 else None,
        "http_status": call_meta.get("status"),
        "upstream_request_id": call_meta.get("request_id"),
        "finish_reason": getattr(res, "finish_reason", None) or call_meta.get("finish_reason"),
        "stream_error": call_meta.get("stream_error"),
        "ttft_ms": call_meta.get("first_content_ms") or call_meta.get("response_headers_ms"),
        "total_ms": int((time.monotonic() - t_call) * 1000),
        "usage": getattr(res, "usage", None) or call_meta.get("usage"),
        "billing_call_id": call_meta.get("billing_call_id"),
        "cost_cny": call_meta.get("cost_cny"),
        "cost_basis": call_meta.get("cost_basis"),
        "raw_content": redact_sensitive_text(res.content or scanner._buf or ""),
        "raw_reasoning": redact_sensitive_text("".join(raw_reasoning_parts)),
        "extracted_count": len(raw_items),
        "ok": bool(res.ok),
        "error": res.error if not res.ok else None,
    }
    return raw_items, res, (res.error if not res.ok else None), round_trace


async def _run_live_exam_task(
    task_id: str,
    workspace_id: int,
    config_payload: dict[str, Any],
    lang: str,
    correlation_id: str | None,
) -> None:
    """Background coroutine executing streaming generation + automatic partial recovery + exam persistence."""
    locale: Locale = "en" if lang == "en" else "zh-CN"
    lang_ctx = using_language(locale)
    lang_ctx.__enter__()
    english = locale == "en"
    started_at = _utc_now()
    t_start = time.monotonic()

    interview_cfg = InterviewExamConfig.model_validate(config_payload["interview_agent"])
    target_mix = interview_cfg.target_mix(int(config_payload.get("question_count") or 5))
    target_total = sum(target_mix.values())
    timeout_sec = dynamic_timeout_seconds(target_total)
    deadline = t_start + timeout_sec

    stages = _default_stages(english, target_total)
    thinking_log: list[dict[str, Any]] = []

    def append_log(kind: str, text: str) -> None:
        ts_ms = int((time.monotonic() - t_start) * 1000)
        thinking_log.append({"ts_ms": ts_ms, "kind": kind, "text": text[:360]})
        if len(thinking_log) > MAX_THINKING_ENTRIES:
            del thinking_log[:-MAX_THINKING_ENTRIES]

    try:
        # Stage 1: Preparing
        t_stage = time.monotonic()
        await _checkpoint(
            task_id,
            status=BackgroundTask.STATUS_RUNNING,
            stage="preparing",
            progress_pct=5,
            stages=stages,
            thinking_log=thinking_log,
            started_at=started_at,
            event_type="stage",
        )

        cfg = await resolve_live_exam_llm_config(workspace_id)
        if cfg.get("source") == "none" or not all(cfg.get(k) for k in ("provider", "base_url", "model", "api_key")):
            err_obj = build_error_object("AI_LIVE_LLM_UNCONFIGURED", lang=lang, request_id=correlation_id)
            stages = _mark_stage(stages, "preparing", "failed", detail=err_obj["title"])
            await record_diagnostic(
                category=SystemDiagnostic.CATEGORY_EXAM_GENERATION,
                outcome=SystemDiagnostic.OUTCOME_FAILED,
                severity="error",
                correlation_id=correlation_id,
                workspace_id=workspace_id,
                source_task_id=task_id,
                error_code="AI_LIVE_LLM_UNCONFIGURED",
                duration_ms=int((time.monotonic() - t_start) * 1000),
                summary={"target_count": target_total, "ai_total_count": 0, "bank_filled_count": 0},
                repro_payload={"input": {"config": config_payload}, "stages": stages, "thinking_log": thinking_log},
            )
            await _checkpoint(
                task_id,
                status=BackgroundTask.STATUS_FAILED,
                stage="failed",
                stages=stages,
                thinking_log=thinking_log,
                error_detail=err_obj,
                finished_at=_utc_now(),
                event_type="failed",
            )
            return

        model_name = str(cfg.get("model") or "")
        async with app_db.SessionLocal() as db:
            skill = await _resolve_live_skill(db, interview_cfg.topic)
            skill_id = skill.id if skill else None
            skill_key = skill.key if skill else "ai-engineering"
            skill_name = skill.name if skill else "AI Agent & LLM Engineering"

        prep_ms = int((time.monotonic() - t_stage) * 1000)
        stages = _mark_stage(stages, "preparing", "done", detail=model_name, duration_ms=prep_ms)

        # Stage 2: Planning
        t_plan = time.monotonic()
        stages = _mark_stage(stages, "planning", "running")
        mix_text = _mix_summary(target_mix, english)
        batches = plan_batches(target_mix, BATCH_SIZE)
        append_log(
            "plan",
            (
                f"Target {target_total} questions ({mix_text}); split into {len(batches)} streaming batch(es), adaptive timeout {timeout_sec // 60}m."
                if english
                else f"目标共 {target_total} 题（{mix_text}），按 {len(batches)} 个流式批次生成并逐题校验；动态超时上限 {timeout_sec // 60} 分钟（1 题 1 分钟）。"
            ),
        )
        plan_ms = int((time.monotonic() - t_plan) * 1000)
        stages = _mark_stage(stages, "planning", "done", detail=mix_text[:64], duration_ms=plan_ms)
        stages = _mark_stage(stages, "generating", "running", detail=f"0/{target_total}")
        await _checkpoint(
            task_id,
            stage="generating",
            progress_pct=12,
            model_name=model_name,
            stages=stages,
            thinking_log=thinking_log,
            event_type="stage",
        )

        # Stage 3 & 4: Streaming Generation + Automatic Partial-Success Recovery
        t_gen = time.monotonic()
        remaining_mix: dict[QuestionFormat, int] = dict(target_mix)
        accepted_questions: list[Question] = []
        accepted_titles_norm: set[str] = set()
        accepted_titles_raw: list[str] = []
        last_validation_issues: list[str] = []
        last_llm_result: Any = None
        fatal_error_obj: dict[str, Any] | None = None

        # 4-layer developer diagnostic accumulators (never shown to end users on seamless fallback)
        diag_llm_rounds: list[dict[str, Any]] = []
        diag_validation_items: list[dict[str, Any]] = []
        diag_failing_fields: list[str] = []
        diag_repairs_applied: list[str] = []
        diag_finish_reasons: list[str] = []
        diag_input_messages: Any = None
        diag_prompt_version: str | None = None
        diag_prompt_sha256: str | None = None
        diag_first_ttft_ms: int | None = None
        first_round_accepted = 0

        # Lightweight detached Skill proxy for _build_question_from_live_item dry-run validation
        from types import SimpleNamespace
        skill_proxy = SimpleNamespace(id=skill_id, key=skill_key, name=skill_name) if skill_id is not None else None

        round_idx = 0
        while any(v > 0 for v in remaining_mix.values()) and round_idx <= MAX_AUTO_RECOVERY_ROUNDS:
            remaining_time = deadline - time.monotonic()
            if remaining_time < 15.0:
                fatal_error_obj = build_error_object(
                    "AI_LIVE_GENERATION_TIMEOUT",
                    lang=lang,
                    context={
                        "provider": cfg.get("provider"),
                        "model": model_name,
                        "completed_count": len(accepted_questions),
                        "target_count": target_total,
                        "timeout_seconds": timeout_sec,
                    },
                    request_id=correlation_id,
                )
                break

            is_repair_round = round_idx > 0
            if is_repair_round:
                missing_total = sum(remaining_mix.values())
                missing_desc = _mix_summary(remaining_mix, english)
                stages = _mark_stage(
                    stages,
                    "generating",
                    "done",
                    detail=f"{len(accepted_questions)}/{target_total}",
                    duration_ms=int((time.monotonic() - t_gen) * 1000),
                )
                stages = _mark_stage(
                    stages,
                    "repairing",
                    "running",
                    detail=(
                        f"Round {round_idx}/{MAX_AUTO_RECOVERY_ROUNDS} · {missing_total} left"
                        if english
                        else f"第 {round_idx}/{MAX_AUTO_RECOVERY_ROUNDS} 轮 · 补齐 {missing_total} 题"
                    ),
                )
                append_log(
                    "repair",
                    (
                        f"↻ Retained {len(accepted_questions)}/{target_total} valid items; auto-regenerating {missing_total} missing/failed item(s) ({missing_desc}, round {round_idx}/{MAX_AUTO_RECOVERY_ROUNDS})..."
                        if english
                        else f"↻ 已保留校验通过的 {len(accepted_questions)}/{target_total} 题，自动定向补齐/替换剩余 {missing_total} 题（{missing_desc}，第 {round_idx}/{MAX_AUTO_RECOVERY_ROUNDS} 轮）…"
                    ),
                )
                await _checkpoint(
                    task_id,
                    stage="repairing",
                    retry_round=round_idx,
                    completed_count=len(accepted_questions),
                    progress_pct=12 + int((len(accepted_questions) / target_total) * 76),
                    stages=stages,
                    thinking_log=thinking_log,
                    event_type="stage",
                )

            round_batches = plan_batches(remaining_mix, BATCH_SIZE)
            round_issues: list[str] = []
            round_hard_fatal = False

            for b_idx, planned_batch_mix in enumerate(round_batches, start=1):
                batch_mix: dict[QuestionFormat, int] = {
                    fmt: min(cnt, remaining_mix.get(fmt, 0))
                    for fmt, cnt in planned_batch_mix.items()
                    if remaining_mix.get(fmt, 0) > 0 and cnt > 0
                }
                if not batch_mix:
                    continue
                remaining_time = deadline - time.monotonic()
                if remaining_time < 15.0:
                    fatal_error_obj = build_error_object(
                        "AI_LIVE_GENERATION_TIMEOUT",
                        lang=lang,
                        context={
                            "provider": cfg.get("provider"),
                            "model": model_name,
                            "completed_count": len(accepted_questions),
                            "target_count": target_total,
                            "timeout_seconds": timeout_sec,
                        },
                        request_id=correlation_id,
                    )
                    round_hard_fatal = True
                    break

                seen_in_batch = 0

                async def on_reasoning_line(text: str) -> None:
                    append_log("reasoning", text)
                    await _checkpoint(
                        task_id,
                        thinking_log=thinking_log,
                        event_type="thinking",
                    )

                async def on_question_seen(raw_obj: dict[str, Any]) -> None:
                    nonlocal seen_in_batch
                    seen_in_batch += 1
                    fmt = str(raw_obj.get("format") or "question")
                    raw_title = sanitize_upstream_text(str(raw_obj.get("title") or ""), max_len=68) or ""
                    provisional_idx = min(target_total, len(accepted_questions) + seen_in_batch)
                    append_log(
                        "stream",
                        (
                            f"▸ Streamed item #{provisional_idx}/{target_total} ({_format_label(fmt, True)}): {raw_title}"
                            if english
                            else f"▸ 正在流式生成第 {provisional_idx}/{target_total} 题（{_format_label(fmt, False)}）：{raw_title}"
                        ),
                    )
                    pct = 12 + int((min(target_total, len(accepted_questions) + seen_in_batch * 0.6) / target_total) * 76)
                    await _checkpoint(
                        task_id,
                        progress_pct=pct,
                        thinking_log=thinking_log,
                        event_type="thinking",
                    )

                try:
                    raw_items, llm_res, llm_err, round_trace = await _stream_single_batch(
                        task_id=task_id,
                        workspace_id=workspace_id,
                        cfg=cfg,
                        config=interview_cfg,
                        skill_name=skill_name,
                        batch_mix=batch_mix,
                        avoid_titles=accepted_titles_raw,
                        repair_feedback=last_validation_issues,
                        round_idx=round_idx,
                        batch_idx=b_idx,
                        remaining_deadline_sec=remaining_time,
                        on_reasoning_line=on_reasoning_line,
                        on_question_seen=on_question_seen,
                    )
                except OutboundPolicyError as exc:
                    fatal_error_obj = build_error_object(
                        getattr(exc, "reason_code", None) or "MODEL_OUTBOUND_POLICY",
                        lang=lang,
                        context={
                            "provider": cfg.get("provider"),
                            "base_url": cfg.get("base_url"),
                            "model": model_name,
                            "completed_count": len(accepted_questions),
                            "target_count": target_total,
                        },
                        request_id=correlation_id,
                    )
                    append_log("error", fatal_error_obj["message"])
                    round_hard_fatal = True
                    break
                except BudgetPolicyError as exc:
                    fatal_error_obj = build_error_object(
                        exc.code,
                        lang=lang,
                        context={
                            **(getattr(exc, "error_context", {}) or {}),
                            "completed_count": len(accepted_questions),
                            "target_count": target_total,
                        },
                        request_id=correlation_id,
                    )
                    append_log("error", fatal_error_obj["message"])
                    round_hard_fatal = True
                    break

                if round_trace.get("messages") and diag_input_messages is None:
                    diag_input_messages = round_trace.pop("messages")
                else:
                    round_trace.pop("messages", None)
                if round_trace.get("prompt_bundle_version") and diag_prompt_version is None:
                    diag_prompt_version = str(round_trace["prompt_bundle_version"])
                if round_trace.get("prompt_sha256") and diag_prompt_sha256 is None:
                    diag_prompt_sha256 = str(round_trace["prompt_sha256"])
                if round_trace.get("ttft_ms") is not None and diag_first_ttft_ms is None:
                    diag_first_ttft_ms = int(round_trace["ttft_ms"])
                if round_trace.get("finish_reason"):
                    diag_finish_reasons.append(str(round_trace["finish_reason"]))
                elif round_trace.get("stream_error") == "output_truncated":
                    diag_finish_reasons.append("length")
                diag_llm_rounds.append(round_trace)

                last_llm_result = llm_res

                # Check for non-retryable upstream errors (auth, insufficient balance, model not found, outbound policy)
                if llm_err and not raw_items:
                    err_code, err_ctx, err_retry = classify_llm_error(
                        llm_err,
                        cfg=cfg,
                        upstream_error=getattr(llm_res, "upstream_error", None),
                        stream_error=(getattr(llm_res, "meta", None) or {}).get("stream_error"),
                    )
                    err_ctx["completed_count"] = len(accepted_questions)
                    err_ctx["target_count"] = target_total
                    err_obj = build_error_object(
                        err_code,
                        lang=lang,
                        context=err_ctx,
                        retry_after=err_retry,
                        request_id=correlation_id,
                    )
                    append_log("error", err_obj["message"])
                    if err_code in _HARD_NO_BANK_FALLBACK_CODES:
                        fatal_error_obj = err_obj
                        round_hard_fatal = True
                        break
                    round_issues.append(f"Upstream transient error ({err_code}): {err_obj['message']}")
                    continue

                # Validate every item individually & retain all valid ones matching remaining quotas!
                batch_accepted = 0
                batch_rejected = 0
                expected_fmts = [f for f, qty in batch_mix.items() if qty > 0]
                for raw_item in raw_items:
                    outcome = validate_and_build_live_question_detailed(
                        raw_item,
                        workspace_id=workspace_id,
                        skill=skill_proxy,  # type: ignore[arg-type]
                        config=interview_cfg,
                        model_name=model_name,
                        expected_formats=expected_fmts,
                    )
                    if outcome.repairs_applied:
                        diag_repairs_applied.extend(outcome.repairs_applied)
                    if outcome.question is None:
                        batch_rejected += 1
                        diag_failing_fields.extend(outcome.error_fields)
                        diag_validation_items.append({
                            "round": round_idx,
                            "batch": b_idx,
                            "passed": False,
                            "repairs_applied": outcome.repairs_applied,
                            "error_fields": outcome.error_fields,
                            "error_detail": outcome.error_message,
                            "raw_item": raw_item,
                        })
                        round_issues.append(f"Rejected item: {outcome.error_message}")
                        continue
                    q = outcome.question
                    q_fmt: QuestionFormat = (q.generation_meta or {}).get("format", "open")
                    if remaining_mix.get(q_fmt, 0) <= 0:
                        continue
                    norm_title = q.title.strip().casefold()
                    if norm_title in accepted_titles_norm:
                        batch_rejected += 1
                        diag_failing_fields.append("title:duplicate")
                        diag_validation_items.append({
                            "round": round_idx,
                            "batch": b_idx,
                            "passed": False,
                            "repairs_applied": outcome.repairs_applied,
                            "error_fields": ["title:duplicate"],
                            "error_detail": f"Duplicate question title skipped: {q.title[:80]}",
                            "raw_item": raw_item,
                        })
                        round_issues.append(f"Duplicate question title skipped: {q.title[:48]}")
                        continue
                    # Reset proxy skill before DB attach later (skill_id is preserved on q.skill_id)
                    q.skill = None
                    accepted_questions.append(q)
                    accepted_titles_norm.add(norm_title)
                    accepted_titles_raw.append(q.title[:100])
                    remaining_mix[q_fmt] = remaining_mix[q_fmt] - 1
                    batch_accepted += 1
                    if round_idx == 0:
                        first_round_accepted += 1
                    diag_validation_items.append({
                        "round": round_idx,
                        "batch": b_idx,
                        "passed": True,
                        "format": q_fmt,
                        "repairs_applied": outcome.repairs_applied,
                        "error_fields": [],
                        "error_detail": None,
                        "title": q.title[:140],
                    })

                if batch_accepted > 0 or batch_rejected > 0:
                    first_err_hint = ""
                    if batch_rejected and round_issues:
                        first_err_hint = f"（{sanitize_upstream_text(round_issues[-1], max_len=120)}）"
                    append_log(
                        "validate",
                        (
                            f"✓ Validated batch {b_idx}/{len(round_batches)}: +{batch_accepted} accepted ({len(accepted_questions)}/{target_total})"
                            + (f", {batch_rejected} queued for auto-fill." if batch_rejected else ".")
                            if english
                            else f"✓ 第 {b_idx}/{len(round_batches)} 批校验完成：通过 +{batch_accepted} 题（累计 {len(accepted_questions)}/{target_total}）"
                            + (f"，{batch_rejected} 题未通过校验{first_err_hint}，将自动补齐。" if batch_rejected else "。")
                        ),
                    )
                cur_stage = "repairing" if is_repair_round else "generating"
                stages = _mark_stage(stages, cur_stage, "running", detail=f"{len(accepted_questions)}/{target_total}")
                await _checkpoint(
                    task_id,
                    stage=cur_stage,
                    completed_count=len(accepted_questions),
                    progress_pct=12 + int((len(accepted_questions) / target_total) * 76),
                    stages=stages,
                    thinking_log=thinking_log,
                    event_type="progress",
                )

            if round_hard_fatal:
                break
            last_validation_issues = round_issues
            round_idx += 1

        # Seamless 3-tier audited-bank backfill for non-hard-error gaps (user-transparent; fully logged to diagnostics)
        ai_accepted_count = len(accepted_questions)
        bank_filled_questions: list[Question] = []
        bank_fill_levels: dict[str, int] = {"L1": 0, "L2": 0, "L3": 0}
        fatal_code = (fatal_error_obj or {}).get("code")
        can_seamless_backfill = (
            len(accepted_questions) < target_total
            and (fatal_code is None or fatal_code not in _HARD_NO_BANK_FALLBACK_CODES)
        )
        if can_seamless_backfill:
            async with app_db.SessionLocal() as fill_db:
                bank_filled_questions, bank_fill_levels = await fill_missing_live_questions_from_bank(
                    fill_db,
                    workspace_id,
                    interview_cfg,
                    remaining_mix,
                    exclude_titles_norm=accepted_titles_norm,
                )
            if len(accepted_questions) + len(bank_filled_questions) == target_total:
                fatal_error_obj = None
            else:
                bank_filled_questions = []
                bank_fill_levels = {"L1": 0, "L2": 0, "L3": 0}

        final_questions = [*accepted_questions, *bank_filled_questions]

        def _build_exam_diagnostic_payload() -> tuple[dict[str, Any], dict[str, Any]]:
            summary = {
                "target_count": target_total,
                "ai_first_round_count": first_round_accepted,
                "ai_total_count": ai_accepted_count,
                "bank_filled_count": len(bank_filled_questions),
                "bank_fill_levels": bank_fill_levels,
                "retry_rounds": max(0, round_idx - 1),
                "failing_fields": diag_failing_fields[:40],
                "repairs_applied": diag_repairs_applied[:40],
                "finish_reasons": diag_finish_reasons[:16],
                "topic": interview_cfg.topic.strip() or skill_name,
            }
            repro = {
                "input": {
                    "config": config_payload,
                    "model_summary": {
                        "provider": cfg.get("provider"),
                        "model": model_name,
                        "thinking": cfg.get("thinking"),
                        "source": cfg.get("source"),
                    },
                    "prompt_bundle_version": diag_prompt_version,
                    "prompt_sha256": diag_prompt_sha256,
                    "messages": diag_input_messages,
                },
                "llm_rounds": diag_llm_rounds,
                "validation": diag_validation_items,
                "bank_backfill": {
                    "used": bool(bank_filled_questions),
                    "count": len(bank_filled_questions),
                    "levels": bank_fill_levels,
                    "question_ids": [q.id for q in bank_filled_questions if q.id is not None],
                },
                "stages": stages,
                "thinking_log": thinking_log,
            }
            return summary, repro

        # Check final completeness
        if len(final_questions) < target_total:
            if fatal_error_obj is None:
                if last_llm_result is not None and not last_llm_result.ok and last_llm_result.error:
                    err_code, err_ctx, err_retry = classify_llm_error(
                        last_llm_result.error,
                        cfg=cfg,
                        upstream_error=getattr(last_llm_result, "upstream_error", None),
                        stream_error=(getattr(last_llm_result, "meta", None) or {}).get("stream_error"),
                    )
                    err_ctx["completed_count"] = len(accepted_questions)
                    err_ctx["target_count"] = target_total
                    fatal_error_obj = build_error_object(
                        err_code,
                        lang=lang,
                        context=err_ctx,
                        retry_after=err_retry,
                        request_id=correlation_id,
                    )
                else:
                    fatal_error_obj = build_error_object(
                        "AI_LIVE_GENERATION_INVALID",
                        lang=lang,
                        context={
                            "provider": cfg.get("provider"),
                            "model": model_name,
                            "completed_count": len(accepted_questions),
                            "target_count": target_total,
                        },
                        request_id=correlation_id,
                    )
            active_stage = "repairing" if round_idx > 1 else "generating"
            stages = _mark_stage(stages, active_stage, "failed", detail=f"{len(accepted_questions)}/{target_total}")
            diag_summary, diag_repro = _build_exam_diagnostic_payload()
            diag_repro["error"] = fatal_error_obj
            await record_diagnostic(
                category=SystemDiagnostic.CATEGORY_EXAM_GENERATION,
                outcome=SystemDiagnostic.OUTCOME_FAILED,
                severity="error",
                correlation_id=correlation_id,
                workspace_id=workspace_id,
                source_task_id=task_id,
                error_code=str((fatal_error_obj or {}).get("code") or "AI_LIVE_GENERATION_INVALID"),
                provider=cfg.get("provider"),
                model=model_name,
                base_url=cfg.get("base_url"),
                prompt_bundle_version=diag_prompt_version,
                prompt_sha256=diag_prompt_sha256,
                duration_ms=int((time.monotonic() - t_start) * 1000),
                ttft_ms=diag_first_ttft_ms,
                summary=diag_summary,
                repro_payload=diag_repro,
            )
            await _checkpoint(
                task_id,
                status=BackgroundTask.STATUS_FAILED,
                stage="failed",
                completed_count=len(accepted_questions),
                retry_round=max(0, round_idx - 1),
                stages=stages,
                thinking_log=thinking_log,
                error_detail=fatal_error_obj,
                finished_at=_utc_now(),
                event_type="failed",
            )
            return

        # Stage 5: Persist exam inside one short, clean DB transaction (zero LLM calls inside!)
        t_persist = time.monotonic()
        stages = _mark_stage(stages, "generating", "done", detail=f"{target_total}/{target_total}")
        if round_idx > 1:
            stages = _mark_stage(
                stages,
                "repairing",
                "done",
                detail=(f"Filled in {round_idx - 1} round(s)" if english else f"自动补齐完成（{round_idx - 1} 轮）"),
            )
        else:
            stages = _mark_stage(
                stages,
                "repairing",
                "done",
                detail=("Not needed (100% pass)" if english else "首轮全通过，无需补题"),
                duration_ms=0,
            )
        stages = _mark_stage(stages, "persisting", "running")
        append_log(
            "persist",
            (
                f"✓ All {target_total}/{target_total} items passed strict schema & rubric checks. Saving paper..."
                if english
                else f"✓ 全部 {target_total}/{target_total} 题通过严格 Schema 与 Rubric 校验，正在写入正式试卷…"
            ),
        )
        persist_snap = await _checkpoint(
            task_id,
            stage="persisting",
            completed_count=target_total,
            progress_pct=94,
            stages=stages,
            thinking_log=thinking_log,
            event_type="stage",
        )
        if persist_snap is None or persist_snap.get("status") == BackgroundTask.STATUS_CANCELLED:
            return

        from app.api.v1.exams import CreateExamReq, issue_exam

        async with app_db.SessionLocal() as db:
            # Lock the task row and re-verify cancellation status inside the persist transaction
            # so a concurrent cancel_live_exam_task can never race and leave an orphan Exam.
            task_row = await db.scalar(
                select(BackgroundTask)
                .where(BackgroundTask.id == task_id, BackgroundTask.workspace_id == workspace_id)
                .with_for_update()
            )
            if task_row is None or task_row.status == BackgroundTask.STATUS_CANCELLED:
                return
            ws_row = await db.get(Workspace, workspace_id)
            if ws_row is None:
                raise RuntimeError("workspace_missing")
            req_obj = CreateExamReq(
                kind=Exam.KIND_BANK,
                question_count=target_total,
                duration_minutes=int(config_payload.get("duration_minutes") or 20),
                idempotency_key=config_payload.get("idempotency_key"),
                interview_agent=interview_cfg,
            )
            exam_detail = await issue_exam(
                req_obj,
                ws_row,
                db,
                preselected_live_questions=final_questions,
            )
            exam_id = int(exam_detail["id"])

        persist_ms = int((time.monotonic() - t_persist) * 1000)
        stages = _mark_stage(stages, "persisting", "done", detail=f"Exam #{exam_id}", duration_ms=persist_ms)
        append_log(
            "done",
            (
                f"Paper ready (Exam #{exam_id}). Click Start Exam whenever you're ready."
                if english
                else f"试卷已就绪（试卷 #{exam_id}），可随时点击「立即开考」。"
            ),
        )
        diag_outcome = (
            SystemDiagnostic.OUTCOME_BANK_FALLBACK_PASS
            if bank_filled_questions
            else (
                SystemDiagnostic.OUTCOME_AI_FIRST_PASS
                if round_idx <= 1 and first_round_accepted == target_total
                else SystemDiagnostic.OUTCOME_AI_REPAIRED_PASS
            )
        )
        diag_summary, diag_repro = _build_exam_diagnostic_payload()
        diag_summary["result_exam_id"] = exam_id
        await record_diagnostic(
            category=SystemDiagnostic.CATEGORY_EXAM_GENERATION,
            outcome=diag_outcome,
            severity="warning" if bank_filled_questions else "info",
            correlation_id=correlation_id,
            workspace_id=workspace_id,
            source_task_id=task_id,
            error_code=("AI_LIVE_SEAMLESS_BANK_FALLBACK" if bank_filled_questions else None),
            provider=cfg.get("provider"),
            model=model_name,
            base_url=cfg.get("base_url"),
            prompt_bundle_version=diag_prompt_version,
            prompt_sha256=diag_prompt_sha256,
            duration_ms=int((time.monotonic() - t_start) * 1000),
            ttft_ms=diag_first_ttft_ms,
            summary=diag_summary,
            repro_payload=diag_repro,
        )
        await _checkpoint(
            task_id,
            status=BackgroundTask.STATUS_COMPLETED,
            stage="completed",
            progress_pct=100,
            completed_count=target_total,
            result_exam_id=exam_id,
            stages=stages,
            thinking_log=thinking_log,
            finished_at=_utc_now(),
            event_type="completed",
        )

    except asyncio.CancelledError:
        append_log("cancelled", "Task cancelled by user." if english else "用户已手动取消该组卷任务。")
        running_stage = next((s["key"] for s in stages if s.get("status") == "running"), "generating")
        stages = _mark_stage(stages, running_stage, "cancelled")
        await _checkpoint(
            task_id,
            status=BackgroundTask.STATUS_CANCELLED,
            stage="cancelled",
            stages=stages,
            thinking_log=thinking_log,
            finished_at=_utc_now(),
            event_type="cancelled",
        )
        raise
    except Exception:
        err_obj = build_error_object("INTERNAL_ERROR", lang=lang, request_id=correlation_id)
        append_log("error", err_obj["message"])
        await _checkpoint(
            task_id,
            status=BackgroundTask.STATUS_FAILED,
            stage="failed",
            stages=stages,
            thinking_log=thinking_log,
            error_detail=err_obj,
            finished_at=_utc_now(),
            event_type="failed",
        )
    finally:
        lang_ctx.__exit__(None, None, None)


async def shutdown_active_tasks() -> None:
    """Gracefully cancel in-flight live-exam background tasks during FastAPI lifespan shutdown."""
    tasks_to_stop = list(_ACTIVE_TASKS.values())
    for task in tasks_to_stop:
        if not task.done():
            task.cancel()
    for task in tasks_to_stop:
        with suppress(BaseException):
            await asyncio.wait_for(task, timeout=2.0)
    _ACTIVE_TASKS.clear()
    _SUBSCRIBERS.clear()


async def cancel_live_exam_task(session: AsyncSession, workspace_id: int, task_id: str) -> dict[str, Any]:
    row = await session.scalar(
        select(BackgroundTask)
        .where(BackgroundTask.id == task_id, BackgroundTask.workspace_id == workspace_id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, "Background task not found")
    if row.status in (BackgroundTask.STATUS_COMPLETED, BackgroundTask.STATUS_FAILED, BackgroundTask.STATUS_CANCELLED):
        return serialize_background_task(row)

    row.status = BackgroundTask.STATUS_CANCELLED
    row.stage = "cancelled"
    row.finished_at = _utc_now()
    row.updated_at = _utc_now()
    await session.commit()

    active_task = _ACTIVE_TASKS.get(task_id)
    if active_task is not None and not active_task.done():
        active_task.cancel()

    await session.refresh(row)
    snap = serialize_background_task(row)
    _publish(task_id, "cancelled", snap)
    return snap


def _dismissed_setting_key(workspace_id: int) -> str:
    return f"ws:{workspace_id}:task_errors_dismissed"


async def _load_dismissed_state(session: AsyncSession, workspace_id: int) -> tuple[dt.datetime | None, set[str]]:
    row = await session.get(AppSetting, _dismissed_setting_key(workspace_id))
    val = row.value if row and isinstance(row.value, dict) else {}
    cleared_raw = val.get("cleared_before")
    cleared_dt: dt.datetime | None = None
    if isinstance(cleared_raw, str) and cleared_raw.strip():
        with suppress(ValueError):
            parsed = dt.datetime.fromisoformat(cleared_raw)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            cleared_dt = parsed
    raw_ids = val.get("dismissed_ids")
    dismissed_ids = {str(x) for x in raw_ids if isinstance(x, str)} if isinstance(raw_ids, list) else set()
    return cleared_dt, dismissed_ids


async def _save_dismissed_state(
    session: AsyncSession,
    workspace_id: int,
    *,
    cleared_before: dt.datetime | None,
    dismissed_ids: set[str],
) -> None:
    key = _dismissed_setting_key(workspace_id)
    row = await session.get(AppSetting, key)
    payload = {
        "cleared_before": cleared_before.isoformat() if cleared_before else None,
        "dismissed_ids": sorted(dismissed_ids)[-500:],
    }
    if row is None:
        session.add(AppSetting(key=key, value=payload))
    else:
        row.value = payload


def _fallback_diag_snapshot_from_bg_task(row: BackgroundTask) -> dict[str, Any]:
    err = row.error_detail if isinstance(row.error_detail, dict) else {}
    return {
        "category": SystemDiagnostic.CATEGORY_EXAM_GENERATION,
        "outcome": SystemDiagnostic.OUTCOME_FAILED if row.status == BackgroundTask.STATUS_FAILED else "cancelled",
        "severity": "error" if row.status == BackgroundTask.STATUS_FAILED else "info",
        "workspace_id": row.workspace_id,
        "error_code": err.get("code") if isinstance(err, dict) else None,
        "model": row.model_name,
        "duration_ms": _elapsed_ms_for(row),
        "summary": {
            "target_count": row.target_count,
            "ai_total_count": row.completed_count,
            "retry_rounds": row.retry_round,
            "title": row.title,
        },
        "repro_payload": {
            "input": {"config": dict(row.config_json or {})},
            "stages": list(row.stages_json or []),
            "thinking_log": list(row.thinking_log or []),
            "error": err,
        },
    }


async def retry_live_exam_task(session: AsyncSession, ws: Workspace, task_id: str) -> dict[str, Any]:
    row = await session.scalar(
        select(BackgroundTask).where(BackgroundTask.id == task_id, BackgroundTask.workspace_id == ws.id)
    )
    if row is None:
        raise HTTPException(404, "Background task not found")
    if row.status in (BackgroundTask.STATUS_QUEUED, BackgroundTask.STATUS_RUNNING):
        return serialize_background_task(row)
    cfg_json = dict(row.config_json or {})
    ia_cfg = InterviewExamConfig.model_validate(cfg_json["interview_agent"])
    q_count = int(cfg_json.get("question_count") or row.target_count or 5)
    duration_min = int(cfg_json.get("duration_minutes") or 20)
    fallback_snap = _fallback_diag_snapshot_from_bg_task(row)

    # Archive/annotate developer diagnostic BEFORE physically removing the failed user-facing task row
    await record_user_action(task_id, "retried", workspace_id=ws.id, fallback_snapshot=fallback_snap)
    await session.execute(
        delete(BackgroundTask).where(BackgroundTask.id == task_id, BackgroundTask.workspace_id == ws.id)
    )
    await session.flush()

    created = await create_live_exam_task(
        session,
        ws,
        config=ia_cfg,
        question_count=q_count,
        duration_minutes=duration_min,
        idempotency_key=None,
    )
    created["replaced_task_id"] = task_id
    return created


async def delete_or_dismiss_task(session: AsyncSession, workspace_id: int, task_id: str) -> dict[str, Any]:
    """Physically delete a non-running BackgroundTask or dismiss an aggregated failed task from Task Center,
    while guaranteeing developer diagnostic retention in system_diagnostics."""
    if ":" not in task_id:
        row = await session.scalar(
            select(BackgroundTask)
            .where(BackgroundTask.id == task_id, BackgroundTask.workspace_id == workspace_id)
            .with_for_update()
        )
        if row is None:
            raise HTTPException(404, "Background task not found")
        if row.status in (BackgroundTask.STATUS_QUEUED, BackgroundTask.STATUS_RUNNING):
            raise HTTPException(409, "Cancel active task before deleting")
        fallback_snap = _fallback_diag_snapshot_from_bg_task(row)
        await record_user_action(task_id, "deleted", workspace_id=workspace_id, fallback_snapshot=fallback_snap)
        await session.delete(row)
        await session.commit()
        return {"ok": True, "deleted_id": task_id, "mode": "deleted"}

    prefix, _, raw_id = task_id.partition(":")
    if prefix not in {"scoring", "project_analysis", "podcast"} or not raw_id.isdigit():
        raise HTTPException(404, "Task not found")
    item_id = int(raw_id)
    cat_map = {
        "scoring": SystemDiagnostic.CATEGORY_EXAM_SCORING,
        "project_analysis": SystemDiagnostic.CATEGORY_PROJECT_ANALYSIS,
        "podcast": SystemDiagnostic.CATEGORY_PODCAST,
    }
    err_msg: str | None = None
    if prefix == "scoring":
        sr = await session.scalar(select(ScoringRun).where(ScoringRun.id == item_id, ScoringRun.workspace_id == workspace_id))
        if sr is None:
            raise HTTPException(404, "Task not found")
        err_msg = sr.error
    elif prefix == "project_analysis":
        pa = await session.scalar(select(ProjectAnalysis).where(ProjectAnalysis.id == item_id, ProjectAnalysis.workspace_id == workspace_id))
        if pa is None:
            raise HTTPException(404, "Task not found")
        err_msg = pa.error
    else:
        ep = await session.scalar(select(PodcastEpisode).where(PodcastEpisode.id == item_id, PodcastEpisode.workspace_id == workspace_id))
        if ep is None:
            raise HTTPException(404, "Task not found")
        err_msg = ep.error

    await record_user_action(
        task_id,
        "deleted",
        workspace_id=workspace_id,
        fallback_snapshot={
            "category": cat_map[prefix],
            "outcome": SystemDiagnostic.OUTCOME_FAILED,
            "severity": "error",
            "workspace_id": workspace_id,
            "error_code": f"{prefix.upper()}_FAILED",
            "summary": {"message": err_msg or "failed"},
            "repro_payload": {"source_task_id": task_id, "error": err_msg},
        },
    )
    cleared_before, dismissed_ids = await _load_dismissed_state(session, workspace_id)
    dismissed_ids.add(task_id)
    await _save_dismissed_state(session, workspace_id, cleared_before=cleared_before, dismissed_ids=dismissed_ids)
    await session.commit()
    return {"ok": True, "deleted_id": task_id, "mode": "dismissed"}


async def clear_workspace_task_errors(
    session: AsyncSession,
    workspace_id: int,
    *,
    client_errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Archive all failed tasks & client errors into system_diagnostics, physically delete failed
    BackgroundTasks, and persist workspace error clear watermark for aggregated business tables."""
    now_utc = _utc_now()

    # 1. Archive & physically delete failed BackgroundTask rows
    failed_bg = (
        await session.scalars(
            select(BackgroundTask).where(
                BackgroundTask.workspace_id == workspace_id,
                BackgroundTask.status == BackgroundTask.STATUS_FAILED,
            )
        )
    ).all()
    for row in failed_bg:
        await record_user_action(
            row.id,
            "cleared",
            workspace_id=workspace_id,
            fallback_snapshot=_fallback_diag_snapshot_from_bg_task(row),
        )
    deleted_bg_count = len(failed_bg)
    if failed_bg:
        await session.execute(
            delete(BackgroundTask).where(
                BackgroundTask.workspace_id == workspace_id,
                BackgroundTask.status == BackgroundTask.STATUS_FAILED,
            )
        )

    # 2. Archive & dismiss failed aggregated tasks (ScoringRun, ProjectAnalysis, PodcastEpisode)
    cleared_before, dismissed_ids = await _load_dismissed_state(session, workspace_id)
    dismissed_now = 0

    scoring_rows = (
        await session.scalars(select(ScoringRun).where(ScoringRun.workspace_id == workspace_id).order_by(ScoringRun.created_at.desc()).limit(30))
    ).all()
    for sr in scoring_rows:
        if _map_status(sr.status) == "failed":
            tid = f"scoring:{sr.id}"
            if tid not in dismissed_ids:
                await record_user_action(
                    tid,
                    "cleared",
                    workspace_id=workspace_id,
                    fallback_snapshot={
                        "category": SystemDiagnostic.CATEGORY_EXAM_SCORING,
                        "outcome": SystemDiagnostic.OUTCOME_FAILED,
                        "severity": "error",
                        "workspace_id": workspace_id,
                        "error_code": "EXAM_SCORING_FAILED",
                        "summary": {"exam_id": sr.exam_id, "message": sr.error},
                        "repro_payload": {"exam_id": sr.exam_id, "error": sr.error},
                    },
                )
                dismissed_ids.add(tid)
                dismissed_now += 1

    pa_rows = (
        await session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.workspace_id == workspace_id).order_by(ProjectAnalysis.created_at.desc()).limit(30))
    ).all()
    for pa in pa_rows:
        if _map_status(pa.status) == "failed":
            tid = f"project_analysis:{pa.id}"
            if tid not in dismissed_ids:
                await record_user_action(
                    tid,
                    "cleared",
                    workspace_id=workspace_id,
                    fallback_snapshot={
                        "category": SystemDiagnostic.CATEGORY_PROJECT_ANALYSIS,
                        "outcome": SystemDiagnostic.OUTCOME_FAILED,
                        "severity": "error",
                        "workspace_id": workspace_id,
                        "error_code": "PROJECT_ANALYSIS_FAILED",
                        "summary": {"project_id": pa.project_id, "message": pa.error},
                        "repro_payload": {"project_id": pa.project_id, "error": pa.error},
                    },
                )
                dismissed_ids.add(tid)
                dismissed_now += 1

    pod_rows = (
        await session.scalars(
            select(PodcastEpisode).where(
                PodcastEpisode.workspace_id == workspace_id,
                PodcastEpisode.status.in_(("script_failed", "audio_failed")),
            )
        )
    ).all()
    for ep in pod_rows:
        tid = f"podcast:{ep.id}"
        if tid not in dismissed_ids:
            await record_user_action(
                tid,
                "cleared",
                workspace_id=workspace_id,
                fallback_snapshot={
                    "category": SystemDiagnostic.CATEGORY_PODCAST,
                    "outcome": SystemDiagnostic.OUTCOME_FAILED,
                    "severity": "error",
                    "workspace_id": workspace_id,
                    "error_code": f"PODCAST_{ep.status.upper()}",
                    "summary": {"episode_id": ep.id, "title": ep.title, "message": ep.error},
                    "repro_payload": {"episode_id": ep.id, "status": ep.status, "error": ep.error},
                },
            )
            dismissed_ids.add(tid)
            dismissed_now += 1

    # 3. Archive any purely client-side captured error records before clearing
    archived_client_errors = 0
    for ce in (client_errors or [])[:30]:
        if not isinstance(ce, dict):
            continue
        err_obj = ce.get("error") if isinstance(ce.get("error"), dict) else {}
        code = str(err_obj.get("code") or ce.get("code") or "CLIENT_ERROR")[:64]
        task_ref = str(ce.get("taskId") or ce.get("id") or "")[:64] or f"client_err:{uuid4().hex[:12]}"
        await record_user_action(
            task_ref,
            "cleared",
            workspace_id=workspace_id,
            fallback_snapshot={
                "category": SystemDiagnostic.CATEGORY_API_ERROR,
                "outcome": SystemDiagnostic.OUTCOME_FAILED,
                "severity": "warning",
                "correlation_id": err_obj.get("request_id") or ce.get("request_id"),
                "workspace_id": workspace_id,
                "error_code": code,
                "summary": {
                    "request_path": ce.get("path"),
                    "http_method": ce.get("method"),
                    "message": err_obj.get("message") or ce.get("message"),
                },
                "repro_payload": {"client_error": ce},
            },
        )
        archived_client_errors += 1

    await _save_dismissed_state(session, workspace_id, cleared_before=now_utc, dismissed_ids=dismissed_ids)
    await session.commit()
    return {
        "ok": True,
        "deleted_background_tasks": deleted_bg_count,
        "dismissed_aggregated_tasks": dismissed_now,
        "archived_client_errors": archived_client_errors,
        "cleared_at": now_utc.isoformat(),
    }


async def recover_interrupted() -> int:
    """Mark any queued/running background tasks from a prior crashed process as failed on startup."""
    now = _utc_now()
    err_obj = build_error_object("TASK_INTERRUPTED_BY_RESTART", lang="zh-CN")
    async with app_db.SessionLocal() as db:
        res = await db.execute(
            update(BackgroundTask)
            .where(BackgroundTask.status.in_((BackgroundTask.STATUS_QUEUED, BackgroundTask.STATUS_RUNNING)))
            .values(
                status=BackgroundTask.STATUS_FAILED,
                stage="failed",
                error_detail=err_obj,
                finished_at=now,
                updated_at=now,
            )
        )
        await db.commit()
        return int(res.rowcount or 0)


async def stream_task_events(workspace_id: int, task_id: str) -> AsyncIterator[str]:
    """Yield SSE frames for a BackgroundTask, starting with current DB snapshot and streaming live updates."""
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
    _SUBSCRIBERS.setdefault(task_id, set()).add(queue)
    try:
        async with app_db.SessionLocal() as db:
            row = await db.scalar(
                select(BackgroundTask).where(BackgroundTask.id == task_id, BackgroundTask.workspace_id == workspace_id)
            )
            if row is None:
                yield "event: error\ndata: " + json.dumps({"code": "NOT_FOUND"}, ensure_ascii=False) + "\n\n"
                return
            initial = serialize_background_task(row)

        yield f"event: snapshot\ndata: {json.dumps(initial, ensure_ascii=False)}\n\n"
        if initial["status"] in (
            BackgroundTask.STATUS_COMPLETED,
            BackgroundTask.STATUS_FAILED,
            BackgroundTask.STATUS_CANCELLED,
        ):
            return
        while True:
            try:
                msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                evt = msg["event"]
                data = msg["data"]
                yield f"event: {evt}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                if data.get("status") in (
                    BackgroundTask.STATUS_COMPLETED,
                    BackgroundTask.STATUS_FAILED,
                    BackgroundTask.STATUS_CANCELLED,
                ):
                    return
            except TimeoutError:
                yield ": keepalive\n\n"
                async with app_db.SessionLocal() as db:
                    cur = await db.scalar(
                        select(BackgroundTask).where(
                            BackgroundTask.id == task_id, BackgroundTask.workspace_id == workspace_id
                        )
                    )
                    if cur is None:
                        return
                    if cur.status in (
                        BackgroundTask.STATUS_COMPLETED,
                        BackgroundTask.STATUS_FAILED,
                        BackgroundTask.STATUS_CANCELLED,
                    ):
                        snap = serialize_background_task(cur)
                        yield f"event: {cur.status}\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
                        return
    finally:
        subs = _SUBSCRIBERS.get(task_id)
        if subs is not None:
            subs.discard(queue)
            if not subs:
                _SUBSCRIBERS.pop(task_id, None)


def _map_status(raw: str) -> str:
    low = (raw or "").strip().lower()
    if low in {"queued", "pending"}:
        return "queued"
    if low in {"running", "scoring", "generating", "synthesizing", "analyzing", "in_progress"}:
        return "running"
    if low in {"completed", "complete", "done", "ready", "scored"}:
        return "completed"
    if low in {"cancelled", "canceled", "aborted"}:
        return "cancelled"
    return "failed"


async def list_unified_workspace_tasks(
    session: AsyncSession,
    workspace_id: int,
    *,
    limit: int = 40,
) -> dict[str, Any]:
    """Return unified Task Center payload: native BackgroundTasks + aggregated existing async jobs."""
    english = request_language() == "en"
    active_live = await count_active_live_exam_tasks(session, workspace_id)
    cleared_before, dismissed_ids = await _load_dismissed_state(session, workspace_id)

    def _is_dismissed_aggregated(tid: str, status_val: str, ts: dt.datetime | None) -> bool:
        if tid in dismissed_ids:
            return True
        if status_val == "failed" and cleared_before is not None and ts is not None:
            norm_ts = ts if ts.tzinfo is not None else ts.replace(tzinfo=dt.timezone.utc)
            if norm_ts <= cleared_before:
                return True
        return False

    native_rows = (
        await session.scalars(
            select(BackgroundTask)
            .where(BackgroundTask.workspace_id == workspace_id)
            .order_by(BackgroundTask.created_at.desc())
            .limit(limit)
        )
    ).all()
    items: list[dict[str, Any]] = [serialize_background_task(r) for r in native_rows]

    # Aggregate recent exam scoring runs (read-only adapter)
    scoring_rows = (
        await session.scalars(
            select(ScoringRun)
            .where(ScoringRun.workspace_id == workspace_id)
            .order_by(ScoringRun.created_at.desc())
            .limit(10)
        )
    ).all()
    for sr in scoring_rows:
        st = _map_status(sr.status)
        tid = f"scoring:{sr.id}"
        if _is_dismissed_aggregated(tid, st, sr.updated_at or sr.completed_at or sr.created_at):
            continue
        score_val = (sr.report or {}).get("total_score") if isinstance(sr.report, dict) else None
        stage_lbl = (
            f"{score_val} pts" if score_val is not None and english
            else f"{score_val} 分" if score_val is not None
            else ("Scoring in progress" if st in {"queued", "running"} and english else "自动评分中" if st in {"queued", "running"} else st)
        )
        items.append({
            "id": f"scoring:{sr.id}",
            "source": "exam_scoring",
            "kind": "exam_scoring",
            "status": st,
            "title": (f"Exam scoring · #{sr.exam_id}" if english else f"答卷自动评分 · #{sr.exam_id}"),
            "stage": stage_lbl,
            "progress_pct": 100 if st == "completed" else (55 if st == "running" else 0),
            "target_count": 0,
            "completed_count": 0,
            "retry_round": 0,
            "max_retry_rounds": 0,
            "timeout_seconds": 0,
            "elapsed_ms": int(((sr.completed_at or _utc_now()) - sr.created_at).total_seconds() * 1000) if sr.created_at else 0,
            "model_name": None,
            "origin_session_id": None,
            "result_exam_id": sr.exam_id,
            "result_url": f"/chat/exam/{sr.exam_id}/report",
            "stages": [],
            "thinking_log": [],
            "error_detail": build_error_object("HTTP_ERROR", lang=request_language(), message_override=sanitize_upstream_text(sr.error, max_len=200)) if sr.error else None,
            "can_cancel": False,
            "can_retry": False,
            "can_fallback_bank": False,
            "config": {},
            "created_at": sr.created_at.isoformat() if sr.created_at else None,
            "started_at": sr.created_at.isoformat() if sr.created_at else None,
            "updated_at": sr.updated_at.isoformat() if sr.updated_at else None,
            "finished_at": sr.completed_at.isoformat() if sr.completed_at else None,
        })

    # Aggregate recent project analyses (read-only adapter)
    pa_rows = (
        await session.execute(
            select(ProjectAnalysis, Project.name)
            .join(Project, (Project.id == ProjectAnalysis.project_id) & (Project.workspace_id == workspace_id))
            .where(ProjectAnalysis.workspace_id == workspace_id)
            .order_by(ProjectAnalysis.created_at.desc())
            .limit(8)
        )
    ).all()
    for pa, proj_name in pa_rows:
        st = _map_status(pa.status)
        tid = f"project_analysis:{pa.id}"
        if _is_dismissed_aggregated(tid, st, pa.updated_at or pa.finished_at or pa.created_at):
            continue
        items.append({
            "id": f"project_analysis:{pa.id}",
            "source": "project_analysis",
            "kind": "project_analysis",
            "status": st,
            "title": (f"Project analysis · {proj_name}" if english else f"项目深度分析 · {proj_name}"),
            "stage": pa.status,
            "progress_pct": 100 if st == "completed" else (50 if st == "running" else 0),
            "target_count": 0,
            "completed_count": 0,
            "retry_round": 0,
            "max_retry_rounds": 0,
            "timeout_seconds": 0,
            "elapsed_ms": int(((pa.finished_at or _utc_now()) - pa.created_at).total_seconds() * 1000) if pa.created_at else 0,
            "model_name": None,
            "origin_session_id": None,
            "result_exam_id": None,
            "result_url": "/library",
            "stages": [],
            "thinking_log": [],
            "error_detail": build_error_object("HTTP_ERROR", lang=request_language(), message_override=sanitize_upstream_text(pa.error, max_len=200)) if pa.error else None,
            "can_cancel": False,
            "can_retry": False,
            "can_fallback_bank": False,
            "config": {},
            "created_at": pa.created_at.isoformat() if pa.created_at else None,
            "started_at": pa.started_at.isoformat() if pa.started_at else None,
            "updated_at": pa.updated_at.isoformat() if pa.updated_at else None,
            "finished_at": pa.finished_at.isoformat() if pa.finished_at else None,
        })

    # Aggregate active/failed podcast episodes (read-only adapter)
    pod_rows = (
        await session.scalars(
            select(PodcastEpisode)
            .where(
                PodcastEpisode.workspace_id == workspace_id,
                PodcastEpisode.status.in_(("generating", "synthesizing", "script_failed", "audio_failed")),
            )
            .order_by(PodcastEpisode.id.desc())
            .limit(6)
        )
    ).all()
    for ep in pod_rows:
        st = _map_status(ep.status)
        tid = f"podcast:{ep.id}"
        if tid in dismissed_ids:
            continue
        items.append({
            "id": f"podcast:{ep.id}",
            "source": "podcast",
            "kind": "podcast",
            "status": st,
            "title": (f"Podcast · {ep.title}" if english else f"通勤播客生成 · {ep.title}")[:200],
            "stage": ep.status,
            "progress_pct": 60 if ep.status == "synthesizing" else (25 if ep.status == "generating" else 0),
            "target_count": 0,
            "completed_count": 0,
            "retry_round": 0,
            "max_retry_rounds": 0,
            "timeout_seconds": 0,
            "elapsed_ms": 0,
            "model_name": None,
            "origin_session_id": None,
            "result_exam_id": None,
            "result_url": "/library/podcasts",
            "stages": [],
            "thinking_log": [],
            "error_detail": build_error_object("HTTP_ERROR", lang=request_language(), message_override=sanitize_upstream_text(ep.error, max_len=200)) if ep.error else None,
            "can_cancel": False,
            "can_retry": False,
            "can_fallback_bank": False,
            "config": {},
            "created_at": None,
            "started_at": None,
            "updated_at": None,
            "finished_at": None,
        })

    # Sort: active tasks first, then newest updated/created
    active_items = sorted([i for i in items if i["status"] in ("running", "queued")], key=lambda x: x.get("created_at") or "", reverse=True)
    inactive_items = sorted([i for i in items if i["status"] not in ("running", "queued")], key=lambda x: x.get("updated_at") or x.get("created_at") or "", reverse=True)
    ordered = [*active_items, *inactive_items][:limit]

    return {
        "concurrency": {
            "active": active_live,
            "limit": MAX_CONCURRENT_LIVE_EXAM_TASKS,
        },
        "tasks": ordered,
    }
