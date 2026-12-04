"""AI Live 组卷单批次流式请求、思维链推流与完成题目增量推送。"""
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

from app.platform.errors import (
    StructuredHttpError,
    build_error_object,
    classify_llm_error,
    sanitize_upstream_text,
)
from app import db as app_db
from app.platform.i18n.generation import with_output_language
from app.platform.i18n.core import Locale, request_language, using_language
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
from app.ai.telemetry.http_middleware import current_correlation_id
from app.ai.telemetry.diagnostics import record_diagnostic, record_user_action, redact_sensitive_text
from app.domains.assessment.exams import (
    InterviewExamConfig,
    LiveExamPaperSchema,
    QuestionFormat,
    _resolve_live_skill,
    build_live_exam_system_prompt,
    fill_missing_live_questions_from_bank,
    resolve_live_exam_llm_config,
    validate_and_build_live_question_detailed,
)
from app.ai.llm.adapter import adapter as llm_adapter
from app.ai.llm.adapter import prompt_messages
from app.ai.llm.dialect import resolve_dialect
from app.platform.security.outbound import OutboundPolicyError
from app.ai.llm.billing import BillingScope, BudgetPolicyError
from app.ai.llm.structured_output import _is_endpoint_schema_unsupported, _mark_endpoint_schema_unsupported, compile_strict_response_format, extract_json_text

from app.domains.assessment.live_tasks.state import (
    _IncrementalQuestionScanner,
    _publish,
)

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

