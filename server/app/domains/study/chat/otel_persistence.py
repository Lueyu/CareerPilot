"""伴学回合全链路 OpenTelemetry GenAI Span 树与诊断快照落库器（K3）。"""
from __future__ import annotations
import sys
import asyncio
import json
import logging
import re
import time
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB, array
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import MAX_STUDY_TIMEOUT_SECONDS, get_settings
from app.db import SessionLocal
from app.platform.i18n.generation import generation_message, saved_language
from app.platform.i18n.core import Locale, using_language
from app.platform.i18n.core import message as localized_message
from app.models.jd import JdSource
from app.models.study_chat import StudyMessage, StudySession
from app.ai.telemetry.http_middleware import bind_correlation_context, current_correlation_id, current_trace_id, get_logger
from app.platform.errors import build_error_object, classify_llm_error
from app.ai.memory.short_term import compact_react_messages_for_retry, compact_session_memory_epoch, extract_pinned_facts_from_turns, fit_c2_messages, load_pinned_facts, load_rolling_summary
from app.ai.llm.adapter import AgentAdapter, LLMCallResult, get_llm_config, is_context_length_result
from app.ai.harness.context.token_counter import DEFAULT_TOKEN_COUNTER
from app.platform.security.outbound import OutboundPolicyError
from app.ai.llm.billing import BillingScope, BudgetPolicyError
from app.domains.study.chat.capacity import generation_event, interrupted_coach
from app.domains.study.routing_policy import (
    POLICY_VERSION,
    STREAM_CAPABILITIES,
    transient_failure,
    tutoring_intent,
    tutoring_profiles,
)


def _pkg():
    return sys.modules[__package__]

async def _persist_study_chat_otel_trace(
    turn: dict | None,
    trace: dict,
    *,
    status: str,
) -> None:
    """Persist an OpenTelemetry GenAI hierarchical Span Tree for a finished study_chat turn."""
    if turn is None or trace.get("trace_db_id"):
        return
    row = turn.get("row")
    message_id = turn.get("message_id")
    if row is None or message_id is None:
        return

    from sqlalchemy import text as sql_text

    from app.models import DecisionRecord, TraceSpan
    from app.ai.telemetry.tracing import add_span, build_span_tree, finish_trace, serialize_span_node, start_trace

    try:
        async with _pkg().SessionLocal() as otel_session:
            await otel_session.execute(sql_text("SET LOCAL lock_timeout = '1s'"))
            latency = trace.get("latency") or {}
            calls = [c for c in (trace.get("calls") or []) if isinstance(c, dict)]
            total_ms = max(
                1,
                int(
                    round(
                        float(
                            latency.get("finalizing_ms")
                            or sum(float(c.get("elapsed_ms") or 0) for c in calls)
                            or 1
                        )
                    )
                ),
            )
            total_cost = round(sum(float(c.get("cost") or 0.0) for c in calls), 9)
            trace_status = "SUCCESS" if status == "completed" else "FAILED"
            title_q = str(turn.get("question") or "").strip().replace("\n", " ")[:48]
            otel_trace = await start_trace(
                otel_session,
                row.workspace_id,
                "study_chat",
                f"AI 教练：{title_q or f'#{message_id}'}",
                trigger="study_chat",
                trigger_ref=f"session:{row.id}:msg:{message_id}",
            )
            base_dt = otel_trace.started_at or datetime.now(timezone.utc)
            emitted: list[TraceSpan] = []

            react_info = trace.get("agent_react") if isinstance(trace.get("agent_react"), dict) else {}
            root_span = add_span(
                otel_session,
                otel_trace,
                "turn.study_chat",
                duration_ms=total_ms,
                cost_cny=total_cost,
                span_kind="SERVER",
                status=TraceSpan.STATUS_OK if status == "completed" else TraceSpan.STATUS_ERROR,
                started_at=base_dt,
                ended_at=base_dt + timedelta(milliseconds=total_ms),
                detail={
                    "session_id": row.id,
                    "message_id": message_id,
                    "attempt": turn.get("attempt"),
                    "action": turn.get("action"),
                    "mode": (turn.get("coach") or {}).get("mode"),
                    "error_kind": trace.get("error_kind"),
                    "react_stop_reason": react_info.get("stop_reason"),
                    "react_rounds_used": react_info.get("rounds_used"),
                    "react_tool_calls": react_info.get("tool_calls_executed"),
                    "react_total_tokens": react_info.get("total_tokens_used"),
                },
            )
            emitted.append(root_span)

            cursor_ms = 0
            hr = trace.get("hybrid_router")
            if isinstance(hr, dict):
                router_ms = max(0, int(round(float(latency.get("hybrid_router_ms") or 0))))
                r_start = base_dt + timedelta(milliseconds=cursor_ms)
                r_span = add_span(
                    otel_session,
                    otel_trace,
                    "router.hybrid",
                    duration_ms=router_ms,
                    span_kind="ROUTER",
                    parent_span_id=root_span.otel_span_id,
                    status=TraceSpan.STATUS_OK,
                    started_at=r_start,
                    ended_at=r_start + timedelta(milliseconds=router_ms),
                    detail={
                        "tier": hr.get("tier_used"),
                        "role": hr.get("role"),
                        "action": hr.get("action"),
                        "confidence": hr.get("confidence"),
                        "matched_rule_id": hr.get("matched_rule_id"),
                        "decision_record_id": hr.get("decision_record_id"),
                    },
                )
                emitted.append(r_span)
                cursor_ms += router_ms
                dec_id = hr.get("decision_record_id")
                if isinstance(dec_id, int):
                    await otel_session.execute(
                        update(DecisionRecord)
                        .where(DecisionRecord.id == dec_id, DecisionRecord.workspace_id == row.workspace_id)
                        .values(trace_id=otel_trace.id)
                    )

            gather_ms = int(round(float(latency.get("gather_sources_ms") or 0)))
            branches = trace.get("gather_branches") if isinstance(trace.get("gather_branches"), dict) else {}
            if gather_ms > 0 or branches:
                sources = turn.get("sources") or []
                rag_start = base_dt + timedelta(milliseconds=cursor_ms)
                rag_diag = trace.get("rag_diagnostics") if isinstance(trace.get("rag_diagnostics"), dict) else None
                rag_detail: dict[str, Any] = {
                    "gather_mode": trace.get("gather_mode", "single"),
                    "source_count": len(sources),
                    "chunk_ids": [f"src:{s.get('kind')}:{s.get('id')}" for s in sources if s.get("id") is not None][:32],
                }
                if rag_diag:
                    rag_detail["rag_diagnostics"] = rag_diag
                rag_span = add_span(
                    otel_session,
                    otel_trace,
                    "rag.parallel_gather",
                    duration_ms=max(1, gather_ms),
                    span_kind="RETRIEVAL",
                    parent_span_id=root_span.otel_span_id,
                    status=TraceSpan.STATUS_OK,
                    started_at=rag_start,
                    ended_at=rag_start + timedelta(milliseconds=max(1, gather_ms)),
                    detail=rag_detail,
                )
                emitted.append(rag_span)
                branch_names = {
                    "memory": "rag.memory_context",
                    "project": "rag.project_evidence",
                    "jd": "rag.jd_query",
                }
                for b_key, b_ms in branches.items():
                    b_dur = max(0, int(round(float(b_ms or 0))))
                    emitted.append(
                        add_span(
                            otel_session,
                            otel_trace,
                            branch_names.get(b_key, f"rag.{b_key}"),
                            duration_ms=b_dur,
                            span_kind="RETRIEVAL",
                            parent_span_id=rag_span.otel_span_id,
                            status=TraceSpan.STATUS_OK,
                            started_at=rag_start,
                            ended_at=rag_start + timedelta(milliseconds=b_dur),
                            detail={"branch": b_key},
                        )
                    )
                cursor_ms += max(1, gather_ms)

            ctx_tel = trace.get("context_memory") or {}
            if isinstance(ctx_tel, dict) and ctx_tel.get("epoch_compacted"):
                c_usage = ctx_tel.get("compaction_usage") or {}
                emitted.append(
                    add_span(
                        otel_session,
                        otel_trace,
                        "context.rolling_summary",
                        duration_ms=0,
                        span_kind="INTERNAL",
                        parent_span_id=root_span.otel_span_id,
                        status=TraceSpan.STATUS_OK,
                        started_at=base_dt + timedelta(milliseconds=cursor_ms),
                        ended_at=base_dt + timedelta(milliseconds=cursor_ms),
                        detail={
                            "compaction_mode": ctx_tel.get("compaction_mode"),
                            "newly_compacted_turns": ctx_tel.get("newly_compacted_turns"),
                            "covered_until_message_id": ctx_tel.get("covered_until_message_id"),
                            "prompt_tokens": c_usage.get("prompt_tokens"),
                            "completion_tokens": c_usage.get("completion_tokens"),
                        },
                    )
                )

            round_parent_spans: dict[int, str] = {}
            react_steps = ((trace.get("agent_react") or {}).get("steps")) or []
            steps_by_round: dict[int, list[dict]] = {}
            for st in react_steps:
                if isinstance(st, dict):
                    steps_by_round.setdefault(int(st.get("round") or 1), []).append(st)

            primary_round = 1
            active_round = primary_round
            for call_idx, c in enumerate(calls):
                c_dur = max(1, int(round(float(c.get("elapsed_ms") or 1))))
                c_start = base_dt + timedelta(milliseconds=cursor_ms)
                rk = c.get("retry_kind")
                outcome = c.get("outcome")
                is_healed_retry = (
                    rk in ("tools_fallback", "context_shrink", "artifact_repair", "transport_failover")
                    and outcome == "completed"
                )
                is_err = outcome in ("failed", "denied") or bool(c.get("error"))
                span_status = (
                    TraceSpan.STATUS_HEALED
                    if is_healed_retry
                    else (TraceSpan.STATUS_ERROR if is_err else TraceSpan.STATUS_OK)
                )
                if rk == "tool_followup":
                    active_round = 2
                elif isinstance(rk, str) and rk.startswith("react_round_"):
                    try:
                        active_round = int(rk.rsplit("_", 1)[-1])
                    except ValueError:
                        active_round = len(round_parent_spans) + 1
                elif rk in (None, "tools_fallback", "transport_failover"):
                    active_round = primary_round
                round_num = active_round
                label = f"gen_ai.chat · {rk}" if rk else (f"gen_ai.chat · Round {call_idx + 1}" if len(calls) > 1 else "gen_ai.chat")
                usage = c.get("usage") if isinstance(c.get("usage"), dict) else {}
                c_span = add_span(
                    otel_session,
                    otel_trace,
                    label,
                    duration_ms=c_dur,
                    cost_cny=float(c.get("cost") or 0.0),
                    span_kind="LLM",
                    parent_span_id=root_span.otel_span_id,
                    status=span_status,
                    started_at=c_start,
                    ended_at=c_start + timedelta(milliseconds=c_dur),
                    detail={
                        "provider": c.get("provider"),
                        "model": c.get("reported_model") or c.get("requested_model"),
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"),
                        "total_tokens": usage.get("total_tokens"),
                        "cached_tokens": c.get("cached_tokens"),
                        "cache_savings_cny": c.get("cache_savings_cny"),
                        "finish_reason": c.get("finish_reason"),
                        "retry_kind": rk,
                        "self_healed": is_healed_retry,
                        "error_kind": c.get("error_kind") or c.get("error"),
                    },
                )
                emitted.append(c_span)
                if not is_err or rk in ("tool_followup", None, "context_shrink") or (isinstance(rk, str) and rk.startswith("react_round_")):
                    # Map ReAct steps from round `r` under the LLM call that produced those tool calls.
                    if round_num not in round_parent_spans or outcome == "completed" or rk == "tool_followup" or (isinstance(rk, str) and rk.startswith("react_round_")):
                        round_parent_spans[round_num] = c_span.otel_span_id
                cursor_ms += c_dur

                # Emit tool calls executed right after round `round_num`
                tool_round_idx = round_num
                if not is_err and tool_round_idx in steps_by_round:
                    for st in steps_by_round.pop(tool_round_idx):
                        t_dur = max(0, int(round(float(st.get("elapsed_ms") or 0))))
                        t_start = base_dt + timedelta(milliseconds=cursor_ms)
                        t_name = str(st.get("tool") or "unknown")
                        t_ok = st.get("status") != "error"
                        emitted.append(
                            add_span(
                                otel_session,
                                otel_trace,
                                f"tool.{t_name}",
                                duration_ms=t_dur,
                                span_kind="TOOL",
                                parent_span_id=c_span.otel_span_id,
                                status=TraceSpan.STATUS_OK if t_ok else TraceSpan.STATUS_ERROR,
                                started_at=t_start,
                                ended_at=t_start + timedelta(milliseconds=t_dur),
                                detail={
                                    "tool_name": t_name,
                                    "tool_status": st.get("status"),
                                    "side_effect_level": st.get("side_effect_level"),
                                    "round": st.get("round"),
                                    "truncated": st.get("truncated"),
                                    "error_code": st.get("error_code"),
                                },
                            )
                        )
                        cursor_ms += t_dur

            for leftover_steps in steps_by_round.values():
                for st in leftover_steps:
                    t_dur = max(0, int(round(float(st.get("elapsed_ms") or 0))))
                    t_name = str(st.get("tool") or "unknown")
                    t_parent = round_parent_spans.get(int(st.get("round") or 1), root_span.otel_span_id)
                    emitted.append(
                        add_span(
                            otel_session,
                            otel_trace,
                            f"tool.{t_name}",
                            duration_ms=t_dur,
                            span_kind="TOOL",
                            parent_span_id=t_parent,
                            status=TraceSpan.STATUS_ERROR if st.get("status") == "error" else TraceSpan.STATUS_OK,
                            started_at=base_dt + timedelta(milliseconds=cursor_ms),
                            ended_at=base_dt + timedelta(milliseconds=cursor_ms + t_dur),
                            detail={
                                "tool_name": t_name,
                                "tool_status": st.get("status"),
                                "round": st.get("round"),
                                "error_code": st.get("error_code"),
                            },
                        )
                    )

            await finish_trace(
                otel_session,
                otel_trace,
                status=trace_status,
                duration_ms=total_ms,
                cost_cny=total_cost,
                fail_reason=trace.get("error_kind"),
            )
            await otel_session.commit()

            trace["trace_db_id"] = otel_trace.id
            trace["trace_short_code"] = otel_trace.short_code
            trace["otel_trace_id"] = otel_trace.otel_trace_id
            trace["spans"] = build_span_tree(
                [
                    serialize_span_node(
                        sp,
                        trace_started_at=otel_trace.started_at,
                        fallback_trace_id=otel_trace.otel_trace_id,
                    )
                    for sp in emitted
                ]
            )
    except Exception as exc:
        logging.getLogger(__name__).warning("study_chat otel trace persistence skipped (%s)", type(exc).__name__)

