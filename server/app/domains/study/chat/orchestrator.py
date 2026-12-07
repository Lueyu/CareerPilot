"""伴学双轨制生成主控：模型档位选择、工具拒绝降级、D6 缩容重试、产物修复与并发准入。"""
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

from app.config import get_settings
from app.platform.i18n.generation import generation_message
from app.platform.i18n.core import Locale
from app.platform.i18n.core import message as localized_message
from app.models.study_chat import StudyMessage
from app.ai.telemetry.http_middleware import bind_correlation_context, current_correlation_id, current_trace_id
from app.platform.errors import build_error_object, classify_llm_error
from app.ai.llm.adapter import LLMCallResult, is_context_length_result
from app.domains.study.chat.capacity import generation_event, select_turn_tool_flags
from app.domains.study.routing_policy import (
    POLICY_VERSION,
    STREAM_CAPABILITIES,
    transient_failure,
    tutoring_intent,
    tutoring_profiles,
)

from app.domains.study.chat.channels import (
    _messages_tokens,
    execution_slots,
    fit_messages,
    interrupt_content,
    lease_deadline,
)
from app.domains.study.chat.prompt_composer import attempt_deadline
from app.domains.study.chat.streaming import (
    execute_study_react_turn,
    record_call_telemetry,
    run_stream_attempt,
)

def _pkg():
    return sys.modules[__package__]

async def _generate(turn, settings, deadline, trace, save, fail, language: Locale):
    """Run the selected profile and at most one pre-publication retry."""
    from app.ai.harness.tools import AGENT_TOOLS_VERSION, get_study_chat_native_tools
    from app.domains.study.blocks import TEXT_ONLY, extract_blocks, teaching_diagram_fallback
    from app.domains.study.teaching_tools import (
        MAX_VISUAL_BLOCKS,
        TOOL_SCHEMAS_VERSION,
    )
    timing = trace["latency"]
    base = await _pkg().resolve_turn_llm_config(_pkg(), turn, deadline)
    budget = max(0, min(settings.study_output_budget, 32000))
    mode = turn["mode"]
    intent = turn["intent"]
    artifact = turn["artifact"]
    question = turn["question"]
    sources = turn["sources"]
    prior = turn["prior"]
    coach = turn["coach"]
    request_data = turn["request_data"]
    output_language = generation_message("study_chat.output_language", language)
    instruction = f"{turn['instruction']}\n\n{output_language}"
    proactive_diagram = turn["proactive_diagram"]
    message_id = turn["message_id"]
    attempt = turn["attempt"]
    profiles, skipped = tutoring_profiles(base, settings, mode, intent)
    trace.update(profile_skips=skipped, max_output_tokens=budget)

    text_only_request = bool(TEXT_ONLY.search(question))
    active_skill_set = {
        str(s).strip().lower()
        for s in [*(coach.get("active_skills") or []), coach.get("active_skill") or "", *(turn.get("active_skills") or [])]
        if str(s).strip()
    }
    is_grill_active = bool((turn.get("grill_state") or {}).get("active")) or ("grill" in active_skill_set)
    allow_native_tools = (
        not text_only_request
        and (turn["action"] not in ("interview", "interview_question", "notes") or is_grill_active)
        and not coach.get("workflow")
    )

    fit_meta: dict[str, object] = {
        "total_available_tools": 0,
        "tools_pruned_reason": None,
        "headroom_guard_triggered": False,
        "tools_tokens_est": 0,
        "saved_tool_tokens_est": 0,
    }

    def fit(
        candidate,
        system,
        remaining_budget,
        *,
        use_tools: bool = allow_native_tools,
        shrink_ratio: float | None = None,
        target_prompt_limit: int | None = None,
    ):
        # Each candidate starts with the same branch context. Fitting a profile
        # may append an excerpt when it moves an older turn out of the prompt.
        provider = candidate.config.get("provider")
        model = candidate.config.get("model")

        def _try(active_tools):
            data = dict(request_data)
            if "earlier_excerpts" in data:
                data["earlier_excerpts"] = list(data["earlier_excerpts"])
            msgs = fit_messages(
                data,
                question,
                system,
                candidate.context,
                tools=active_tools,
                language=language,
                provider=provider,
                model=model,
                shrink_ratio=shrink_ratio,
                target_prompt_limit=target_prompt_limit,
            )
            prompt_tokens = _messages_tokens(msgs, tools=active_tools, provider=provider, model=model)
            available = candidate.context - prompt_tokens - 64
            return msgs, min(remaining_budget, available, candidate.output_tokens), active_tools, prompt_tokens

        if use_tools:
            t_flags = turn.get("tool_flags") or select_turn_tool_flags(turn)
            raw_full_tools = get_study_chat_native_tools(**t_flags)
            if is_grill_active:
                from app.domains.study.grill_engine import filter_tools_for_grill

                full_tools = filter_tools_for_grill(raw_full_tools)
                fit_meta["total_available_tools"] = len(raw_full_tools or [])
                fit_meta["tools_pruned_reason"] = "grill_safe_whitelist"
            else:
                full_tools = raw_full_tools
                fit_meta["total_available_tools"] = len(full_tools or [])
                fit_meta["tools_pruned_reason"] = None
            msgs, allow, active_tools, full_tok = _try(full_tools)
            no_tool_tok = _messages_tokens(msgs, tools=None, provider=provider, model=model)
            full_tools_tok = max(0, full_tok - no_tool_tok)
            fit_meta["tools_tokens_est"] = full_tools_tok
            fit_meta["headroom_guard_triggered"] = False
            fit_meta["saved_tool_tokens_est"] = 0
            min_headroom = min(remaining_budget, candidate.output_tokens, 4096)
            if allow < min_headroom and t_flags.get("include_visual_tools") and not artifact and not proactive_diagram:
                pruned_tools = get_study_chat_native_tools(**{**t_flags, "include_visual_tools": False})
                msgs, allow, active_tools, pruned_tok = _try(pruned_tools)
                no_tool_pruned = _messages_tokens(msgs, tools=None, provider=provider, model=model)
                pruned_tools_tok = max(0, pruned_tok - no_tool_pruned)
                fit_meta["tools_tokens_est"] = pruned_tools_tok
                fit_meta["saved_tool_tokens_est"] = max(0, full_tools_tok - pruned_tools_tok)
                fit_meta["tools_pruned_reason"] = "visual_tools_pruned_for_headroom"
            # Hard headroom floor: never dispatch a reply starved to ~300 output tokens by tool schemas
            safe_floor = min(remaining_budget, candidate.output_tokens, 1024)
            if allow >= safe_floor:
                return msgs, allow, active_tools
            fit_meta["headroom_guard_triggered"] = True
            fit_meta["tools_pruned_reason"] = "headroom_below_1024_dropped_tools"
            fit_meta["tools_tokens_est"] = 0
            fit_meta["saved_tool_tokens_est"] = full_tools_tok
        else:
            fit_meta["tools_tokens_est"] = 0
            fit_meta["tools_pruned_reason"] = (
                "text_only_request" if text_only_request
                else "action_disabled_tools" if turn["action"] in ("interview", "interview_question", "notes")
                else "workflow_active" if coach.get("workflow")
                else "tools_disabled"
            )
        msgs, allow, active_tools, _ = _try(None)
        return msgs, allow, active_tools

    options = []
    for candidate in profiles:
        messages, allowance, active_tools = fit(candidate, instruction, budget)
        if allowance >= 128:
            options.append((candidate, messages, allowance, active_tools))
        else:
            skipped[candidate.tier] = "budget"
    if not options:
        timing["routing_finished_ms"] = round((time.monotonic() - turn["submitted_at"]) * 1000, 2)
        if profiles:
            await fail("budget", localized_message("study.error.budget"))
        elif "capability" in skipped.values():
            await fail("capability", localized_message("study.error.capability"))
        else:
            await fail("unavailable", localized_message("study.error.unavailable"))
        return

    selected, messages, allowance, selected_tools = options[0]
    alternate = next((candidate for candidate, _, _, _ in options[1:]
                      if candidate.identity != selected.identity and not (
                          settings.study_relay_same_upstream and candidate.config["model"] == selected.config["model"]
                      )), None)
    if len(options) > 1 and alternate is None:
        skipped[options[1][0].tier] = "same_endpoint_and_model"
    preferred = trace["preferred_tier"]
    if selected.tier != preferred:
        explanation = {
            "unavailable": "偏好档位未配置",
            "capability": "偏好档位缺少文本流式能力",
            "budget": "偏好档位无法容纳本轮请求",
        }.get(skipped.get(preferred), "所选档位更符合本轮能力需求")
        trace["reason"] += localized_message("route.separator") + explanation

    if selected_tools is not None:
        trace["visual_tools_schema_version"] = TOOL_SCHEMAS_VERSION
        trace["agent_tools_schema_version"] = AGENT_TOOLS_VERSION
    tools_enabled_for_call = selected_tools is not None
    max_calls = 2 if mode == "auto" and (alternate or artifact) else 1

    trace.update(initial_tier=selected.tier, max_calls=max_calls)
    timing["routing_finished_ms"] = round((time.monotonic() - turn["submitted_at"]) * 1000, 2)
    repair_draft = None
    retry_kind = None
    tools_fallback_used = False
    context_shrink_used = False
    for index in range(max_calls):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        cfg = selected.config
        model = str(cfg["model"])[:200]
        missing = sorted(intent.specialties - selected.capabilities)
        adapter = _pkg().AgentAdapter()
        call = dict(provider=cfg["provider"], requested_model=model, reported_model=None,
                    usage=None, cost=None, outcome="unknown", attempt=attempt, generation=index + 1,
                    escalation=int(bool(index) and selected.tier == "strong" and trace["initial_tier"] == "flash"),
                    elapsed_ms=None, error=None, tier=selected.tier,
                    retry_kind=retry_kind, output_limit=allowance, capability_gaps=missing)
        if "thinking" in cfg:
            call["thinking_mode"] = cfg["thinking"]
        trace.update(tier=selected.tier, capabilities=sorted(selected.capabilities), capability_gaps=missing)
        if missing and not index and mode == "auto":
            trace["reason"] += "；配置中缺少本轮偏好的专长，使用可用档位尝试"
        trace["calls"].append(call)
        await save("generating", model=model, content="")
        remaining = attempt_deadline(deadline - time.monotonic(), max_calls, settings)
        if remaining <= 0:
            raise TimeoutError
        first_content_timeout = min(float(settings.study_first_content_timeout_seconds), remaining)
        call_tools = selected_tools if tools_enabled_for_call else None
        result, fragments = await run_stream_attempt(
            adapter, cfg, model, messages, allowance, call, remaining,
            first_content_timeout,
            turn=turn, artifact=artifact, message_id=message_id, attempt=attempt, trace=trace, save=save,
            tools=call_tools, tool_choice="auto" if call_tools else None,
        )
        record_call_telemetry(trace, call, result)
        # If an upstream relay rejects OpenAI `tools` with HTTP 400/404/422 before emitting text,
        # preserve the failed call audit entry and fall back cleanly with a separate fb_call.
        if (
            not result.ok
            and call_tools is not None
            and not tools_fallback_used
            and "first_visible_body_ms" not in call
            and (result.error or {}).get("kind") == "http"
            and (result.error or {}).get("tools_rejected") is True
        ):
            call["error"] = (result.error or {}).get("kind", "http")
            call["http_status"] = (result.error or {}).get("status")
            call["outcome"] = "failed"
            tools_fallback_used = True
            tools_enabled_for_call = False
            selected_tools = None
            trace["visual_tools_fallback"] = "provider_rejected_tools"
            fb_messages, fb_allowance, _ = fit(selected, instruction, budget, use_tools=False)
            remaining_fb = attempt_deadline(deadline - time.monotonic(), max_calls, settings)
            if fb_allowance >= 128 and remaining_fb > 2.0:
                messages, allowance = fb_messages, fb_allowance
                call = dict(
                    provider=cfg["provider"], requested_model=model, reported_model=None,
                    usage=None, cost=None, outcome="unknown", attempt=attempt, generation=index + 1,
                    escalation=0, elapsed_ms=None, error=None, tier=selected.tier,
                    retry_kind="tools_fallback", output_limit=allowance, capability_gaps=missing,
                )
                if "thinking" in cfg:
                    call["thinking_mode"] = cfg["thinking"]
                trace["calls"].append(call)
                call_tools = None
                result, fragments = await run_stream_attempt(
                    adapter, cfg, model, messages, allowance, call, remaining_fb,
                    min(float(settings.study_first_content_timeout_seconds), remaining_fb),
                    turn=turn, artifact=artifact, message_id=message_id, attempt=attempt, trace=trace, save=save,
                )
                record_call_telemetry(trace, call, result)
        # D6: If provider rejects prompt due to context length before streaming visible text,
        # refit once with aggressive material/turn trimming while preserving Pinned Facts.
        if (
            not result.ok
            and not context_shrink_used
            and "first_visible_body_ms" not in call
            and is_context_length_result(result)
        ):
            before_tokens = _messages_tokens(
                messages,
                tools=call_tools,
                provider=cfg.get("provider"),
                model=cfg.get("model"),
            )
            shrunk_target = max(192, int(before_tokens * 0.55))
            shrunk_msgs, shrunk_allow, shrunk_tools = fit(
                selected,
                instruction,
                budget,
                use_tools=tools_enabled_for_call,
                shrink_ratio=0.55,
                target_prompt_limit=shrunk_target,
            )
            remaining_shrink = attempt_deadline(deadline - time.monotonic(), max_calls, settings)
            if shrunk_allow >= 128 and remaining_shrink > 2.0:
                call["error"] = (result.error or {}).get("kind", "http")
                if "status" in (result.error or {}):
                    call["http_status"] = result.error["status"]
                call["outcome"] = "failed"
                context_shrink_used = True
                after_tokens = _messages_tokens(
                    shrunk_msgs,
                    tools=shrunk_tools,
                    provider=cfg.get("provider"),
                    model=cfg.get("model"),
                )
                trace["context_shrink_retry"] = {
                    "triggered": True,
                    "before_tokens": before_tokens,
                    "after_tokens": after_tokens,
                }
                messages, allowance, selected_tools = shrunk_msgs, shrunk_allow, shrunk_tools
                tools_enabled_for_call = selected_tools is not None
                call_tools = selected_tools if tools_enabled_for_call else None
                sh_call = dict(
                    provider=cfg["provider"],
                    requested_model=model,
                    reported_model=None,
                    usage=None,
                    cost=None,
                    outcome="unknown",
                    attempt=attempt,
                    generation=index + 1,
                    escalation=0,
                    elapsed_ms=None,
                    error=None,
                    tier=selected.tier,
                    retry_kind="context_shrink",
                    output_limit=allowance,
                    capability_gaps=missing,
                )
                if "thinking" in cfg:
                    sh_call["thinking_mode"] = cfg["thinking"]
                trace["calls"].append(sh_call)
                call = sh_call
                result, fragments = await run_stream_attempt(
                    adapter, cfg, model, messages, allowance, call, remaining_shrink,
                    min(float(settings.study_first_content_timeout_seconds), remaining_shrink),
                    turn=turn, artifact=artifact, message_id=message_id, attempt=attempt, trace=trace, save=save,
                    tools=call_tools, tool_choice="auto" if call_tools else None,
                )
                record_call_telemetry(trace, call, result)
        meta = result.meta or {}
        used = (result.usage or {}).get("completion_tokens")
        budget -= used if type(used) is int and used >= 0 else allowance
        has_tool_calls = bool(result.tool_calls)
        has_content = bool((result.content or "").strip())
        if result.ok and (has_content or has_tool_calls):
            tool_blocks: list[dict] = []
            proposal_blocks: list[dict] = []
            tool_warnings: list[str] = []
            raw_text = result.content or ""
            react_outcome = None

            if has_tool_calls and not text_only_request:
                budget_ref = [budget]
                react_outcome, tool_blocks, proposal_blocks, tool_warnings, raw_text = await execute_study_react_turn(
                    turn=turn, result=result, messages=messages, call_tools=call_tools, sources=sources,
                    text_only_request=text_only_request, message_id=message_id, attempt=attempt, index=index,
                    selected=selected, cfg=cfg, model=model, allowance=allowance, missing=missing,
                    deadline=deadline, settings=settings, adapter=adapter, trace=trace, save=save, budget_ref=budget_ref,
                )
                budget = budget_ref[0]

            if tool_warnings:
                trace["visual_tool_warnings"] = tool_warnings
                logging.getLogger(__name__).warning(
                    "visual teaching tool validation warnings for message %s: %s", message_id, tool_warnings
                )

            content, fence_blocks = extract_blocks(raw_text, sources)
            blocks = [*tool_blocks, *fence_blocks][:MAX_VISUAL_BLOCKS]
            for pos, block in enumerate(blocks):
                block["id"] = f"b{pos + 1}"
            if text_only_request:
                blocks = []
            if blocks:
                trace["visual_tools"] = [b.get("tool") or b.get("type") for b in blocks]
            if proposal_blocks:
                trace["proposal_tools"] = [b.get("tool_name") or b.get("type") for b in proposal_blocks]
            if not content.strip() and (blocks or proposal_blocks):
                summary_src = [*blocks, *proposal_blocks]
                content = "\n\n".join(
                    f"**{b['title']}**：{b['summary']}" for b in summary_src[:3] if b.get("title") and b.get("summary")
                )
            can_retry = index == 0 and max_calls == 2 and budget >= 256 and deadline - time.monotonic() >= 5
            react_failed = (
                react_outcome is not None
                and react_outcome.tool_calls_executed > 0
                and react_outcome.stop_reason in ("llm_error", "wall_time_exhausted")
                and not raw_text.strip()
            )
            if react_failed or (not content.strip() and not blocks and not proposal_blocks):
                # Propagate genuine ReAct synthesis failure (timeout/HTTP) for alternate failover
                call["outcome"] = "failed"
                if react_outcome is not None and not react_outcome.final_result.ok:
                    result = react_outcome.final_result
                    meta = result.meta or meta
                elif react_outcome is not None and react_outcome.stop_reason == "wall_time_exhausted":
                    result = LLMCallResult(ok=False, error={"kind": "timeout"}, meta=meta)
                else:
                    result = LLMCallResult(ok=False, error={"kind": "invalid_response"}, meta=meta)
            else:
                call["outcome"] = "completed"
                if proactive_diagram and not any(block['type'] == 'diagram' for block in blocks):
                    fallback = teaching_diagram_fallback(question, language)
                    if fallback:
                        fallback['id'] = f'b{min(len(blocks), MAX_VISUAL_BLOCKS - 1) + 1}'
                        blocks = [*blocks[: MAX_VISUAL_BLOCKS - 1], fallback]
                        trace['diagram_result'] = 'teaching_fallback'
                    else:
                        trace["diagram_result"] = "text_only"
                if artifact and not any(
                    block["type"] == artifact or (artifact == "demo" and block["type"] == "interactive_lab")
                    for block in blocks
                ):
                    call["error"] = "invalid_artifact"
                    repair_draft = content or raw_text
                    if can_retry:
                        repair = generation_message("study_chat.artifact_repair", language)
                        repair_instruction = f"{turn['instruction']}\n{repair}\n\n{output_language}"
                        next_messages, next_allowance, next_tools = fit(
                            selected, repair_instruction, budget, use_tools=tools_enabled_for_call
                        )
                        if next_allowance >= 256:
                            call["saved_output"] = repair_draft[:16000]
                            instruction, messages, allowance, selected_tools = (
                                repair_instruction, next_messages, next_allowance, next_tools
                            )
                            retry_kind = "artifact_repair"
                            trace["reason"] += "；首版教学产物未通过校验，尝试修复一次"
                            await save("repairing")
                            continue
                    trace["error_kind"] = "invalid_artifact"
                    await save("failed", status="failed", content=repair_draft,
                               error=localized_message("study.error.diagram"), expires_at=None)
                    return
                for block in blocks:
                    block["version_message_id"] = message_id
                    block["parent_message_id"] = coach.get("revision_of") or (prior.id if prior else None)
                coach["blocks"] = blocks
                if proposal_blocks:
                    coach["tool_proposals"] = proposal_blocks
                if react_outcome is not None and getattr(react_outcome, "memory_events", None):
                    coach["memory_events"] = list(react_outcome.memory_events)
                turn["final_content"] = content or raw_text
                try:
                    from app.domains.study.chat.prompt_debug import build_prompt_debug_payload

                    trace["prompt_debug"] = build_prompt_debug_payload(
                        messages=messages,
                        active_tools=call_tools,
                        selected=selected,
                        call=call,
                        turn=turn,
                        trace=trace,
                        allowance=allowance,
                        total_available_tools=int(fit_meta.get("total_available_tools") or 0),
                        tools_pruned_reason=(
                            "provider_rejected_tools" if tools_fallback_used else fit_meta.get("tools_pruned_reason")
                        ),
                        headroom_guard_triggered=bool(fit_meta.get("headroom_guard_triggered")),
                        tools_tokens_est=int(fit_meta.get("tools_tokens_est") or 0),
                        saved_tool_tokens_est=int(fit_meta.get("saved_tool_tokens_est") or 0),
                        react_outcome=react_outcome,
                    )
                except Exception:
                    pass
                await save("completed", status="completed", content=content or raw_text,
                           error=None, expires_at=None)
                return
        can_retry = index == 0 and max_calls == 2 and budget >= 256 and deadline - time.monotonic() >= 5
        error = result.error or {"kind": "invalid_response"}
        call["error"] = error["kind"]
        if "status" in error:
            call["http_status"] = error["status"]
        if error["kind"] == "configuration" or (
            error["kind"] == "http" and 400 <= error["status"] < 500 and error["status"] != 408
        ):
            call["outcome"] = "failed"
        streamed_answer = "first_visible_body_ms" in call
        if streamed_answer:
            call["fallback_blocked"] = "answer_started"
        elif can_retry and alternate and transient_failure(error, meta.get("stream_error")):
            next_messages, next_allowance, next_tools = fit(
                alternate, instruction, budget, use_tools=tools_enabled_for_call
            )
            if next_allowance >= 256:
                selected, messages, allowance, selected_tools = alternate, next_messages, next_allowance, next_tools
                tools_enabled_for_call = selected_tools is not None
                retry_kind = "transport_failover"
                trace["reason"] += "；首档未完成回复，切换到另一可用档位"
                await save("escalating")
                continue
        trace["error_kind"] = call["error"]
        err_code, err_ctx, err_retry = classify_llm_error(
            error,
            cfg=cfg,
            upstream_error=getattr(result, "upstream_error", None),
            stream_error=meta.get("stream_error"),
        )
        err_obj = build_error_object(
            err_code,
            lang=language,
            context=err_ctx,
            retry_after=err_retry,
            request_id=current_correlation_id(),
        )
        turn["coach"]["error_detail"] = err_obj
        try:
            from app.domains.study.chat.prompt_debug import build_prompt_debug_payload

            trace["prompt_debug"] = build_prompt_debug_payload(
                messages=messages,
                active_tools=call_tools,
                selected=selected,
                call=call,
                turn=turn,
                trace=trace,
                allowance=allowance,
                total_available_tools=int(fit_meta.get("total_available_tools") or 0),
                tools_pruned_reason=(
                    "provider_rejected_tools" if tools_fallback_used else fit_meta.get("tools_pruned_reason")
                ),
                headroom_guard_triggered=bool(fit_meta.get("headroom_guard_triggered")),
                tools_tokens_est=int(fit_meta.get("tools_tokens_est") or 0),
                saved_tool_tokens_est=int(fit_meta.get("saved_tool_tokens_est") or 0),
                react_outcome=None,
            )
        except Exception:
            pass
        await save("failed", status="failed", content=repair_draft or ("".join(fragments) if streamed_answer else ""),
                   error=err_obj["message"], expires_at=None)
        return


async def _keep_generation_lease(message_id: int, attempt: int, stop_at: float):
    """Renew only this attempt, including when the provider is quiet."""
    while (started := time.monotonic()) < stop_at:
        remaining = stop_at - started
        extension = timedelta(seconds=min(remaining, _pkg().GENERATION_LEASE_SECONDS))
        try:
            async with asyncio.timeout(min(remaining, _pkg().GENERATION_HEARTBEAT_SECONDS)):
                if not await _pkg().publish(message_id, attempt, expires_at=func.statement_timestamp() + extension):
                    return
        except (SQLAlchemyError, TimeoutError) as exc:
            logging.getLogger(__name__).warning(
                "study lease renewal failed for message %s attempt %s (%s)", message_id, attempt, type(exc).__name__)
        await asyncio.sleep(max(0, started + _pkg().GENERATION_HEARTBEAT_SECONDS - time.monotonic()))


async def generate_reply(
    message_id: int,
    attempt: int,
    *,
    submitted_at=None,
    accepted_at=None,
    correlation_id: str | None = None,
    trace_id: str | None = None,
):
    current_task = asyncio.current_task()
    if current_task is not None:
        _pkg()._ACTIVE_GENERATIONS.add(current_task)
    try:
        async with _pkg().SessionLocal() as session:
            reply = await session.scalar(select(StudyMessage).where(
                StudyMessage.id == message_id, StudyMessage.attempt == attempt,
                StudyMessage.status == "generating", StudyMessage.expires_at > func.clock_timestamp(),
            ))
        if reply is None:
            return
        saved_trace = (reply.coach or {}).get("trace") or {}
        resolved_corr = correlation_id or saved_trace.get("correlation_id") or current_correlation_id()
        resolved_trace = trace_id if trace_id is not None else (saved_trace.get("trace_id") or current_trace_id())
        with bind_correlation_context(resolved_corr, resolved_trace):
            slots = execution_slots()
            remaining = (reply.expires_at - datetime.now(timezone.utc)).total_seconds()
            try:
                settings = _pkg().get_settings()
                if _pkg()._WAITING_GENERATIONS >= settings.study_generation_global_limit:
                    raise TimeoutError
                _pkg()._WAITING_GENERATIONS += 1
                try:
                    await asyncio.wait_for(slots.acquire(), min(settings.study_generation_wait_seconds, max(0, remaining)))
                finally:
                    _pkg()._WAITING_GENERATIONS -= 1
            except (TimeoutError, asyncio.CancelledError) as exc:
                coach = {**reply.coach, "trace": dict((reply.coach or {}).get("trace") or {})}
                cancelled = isinstance(exc, asyncio.CancelledError)
                trace = coach["trace"]
                trace.update(stage="interrupted" if cancelled else "failed", error_kind="cancelled" if cancelled else "capacity")
                generation_event(trace, "cancelled" if cancelled else "failed", attempt)
                with suppress(Exception):
                    async with asyncio.timeout(2):
                        await _pkg().publish(
                            message_id,
                            attempt,
                            coach=coach,
                            status="interrupted" if cancelled else "failed",
                            expires_at=None,
                            error=localized_message(
                                "study.error.interrupted" if cancelled else "study.error.failed",
                                coach.get("response_language", "zh-CN"),
                            ),
                        )
                if cancelled:
                    raise
                return
            try:
                await _pkg()._execute_reply(message_id, attempt, submitted_at=submitted_at, accepted_at=accepted_at)
            finally:
                slots.release()
    finally:
        if current_task is not None:
            _pkg()._ACTIVE_GENERATIONS.discard(current_task)

