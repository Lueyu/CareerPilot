"""Bounded ReAct Loop with Triple Hard Budgets, Error Self-Healing & Observation Masking (B1).

Architectural Contract ("Deterministic Workflow 保评价公正, Bounded Agent 保探索灵活"):
- Enforces 3 hard budgets simultaneously:
  1. `max_rounds` (default 5): caps iterative tool-calling turns; forces final synthesis
     with `tool_choice="none"` (while pinning static `tools` list for Prefix KV-Cache).
  2. `max_tool_calls` (default 12): caps cumulative tool executions across rounds.
  3. `max_total_tokens` & `wall_time_deadline`: prevents token or wall-clock runaway.
- Converts malformed JSON, Pydantic validation errors, unknown/disallowed tools, and
  per-tool timeouts into structured `error observation` messages (`status="error"`) so
  the model self-heals on the next step instead of crashing with HTTP 500.
- Bounds individual tool outputs via `bound_tool_output` and folds older rounds via
  `ObservationMasker` (preserving `tool_call_id`, `status=ok|error`, and fixed `round=k`).
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import nullcontext
import json
import time
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.harness.context.masking import ObservationMasker
from app.ai.harness.loop.trajectory import TrajectoryCapture, build_tool_observation_entry
from app.ai.harness.loop.react_helpers import (
    _BUDGET_EXHAUSTED_GUIDANCE,
    _VISUAL_FOLLOWUP_GUIDANCE,
    DEFAULT_REACT_BUDGET,
    PER_TOOL_OUTPUT_BUDGET,
    BoundedReActBudget,
    BoundedReActOutcome,
    LLMCaller,
    ReActStepRecord,
    _canonical_tool_signature,
    _estimate_turn_tokens,
    _extract_allowed_tool_names,
    _extract_visual_dedup_key,
    _normalize_visual_title,
    execute_single_agent_tool,
)
from app.ai.harness.tools import (
    AgentToolContext,
    get_agent_tool_registry,
    get_visual_tools_runtime,
)
from app.ai.llm.adapter.types import LLMCallResult
from app.ai.llm.stream import strip_dsml_markup


async def run_bounded_react_loop(
    *,
    initial_result: LLMCallResult,
    base_messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]] | None,
    llm_caller: LLMCaller,
    session_factory: async_sessionmaker[AsyncSession],
    ctx: AgentToolContext,
    sources: Sequence[dict[str, Any]] = (),
    allow_visual_tools: bool = True,
    include_proposal_tools: bool = True,
    budget: BoundedReActBudget = DEFAULT_REACT_BUDGET,
    wall_deadline: float | None = None,
    on_step: Callable[[ReActStepRecord], None] | None = None,
    trajectory_capture: TrajectoryCapture | None = None,
    step_index_offset: int = 0,
    tool_executor: Callable[..., Awaitable[tuple[dict[str, Any], ReActStepRecord, dict[str, Any] | None]]] | None = None,
) -> BoundedReActOutcome:
    """Drive up to `budget.max_rounds` of tool execution + ObservationMasking from `initial_result`."""
    from app.ai.harness.subagents import (
        TreeBudget,
        get_active_tree_budget,
        use_subagent_session_factory,
        use_tree_budget,
    )

    allowed_tool_names = _extract_allowed_tool_names(tools) if tools is not None else None
    registry = get_agent_tool_registry(
        include_proposal_tools=include_proposal_tools,
        include_deep_dive_subagent=bool(allowed_tool_names and "deep_dive_project_source" in allowed_tool_names),
    )
    if allowed_tool_names is not None:
        registry = {k: v for k, v in registry.items() if k in allowed_tool_names}
    max_visual_blocks, visual_validator = get_visual_tools_runtime()
    masker = ObservationMasker(keep_recent_rounds=1, fold_threshold_chars=360, preview_chars=140)
    effective_tool_executor = tool_executor or execute_single_agent_tool

    working_messages: list[dict[str, Any]] = [dict(m) for m in base_messages]
    current_result = initial_result
    current_step_index = int(step_index_offset)
    if trajectory_capture is not None and current_step_index not in trajectory_capture.steps_by_index:
        trajectory_capture.record_step(
            step_index=current_step_index,
            round_no=current_step_index + 1,
            messages=working_messages,
            tools=tools,
            tool_choice="auto" if tools else None,
            result=initial_result,
        )
    rounds_used = 0
    tool_calls_executed = 0
    non_visual_tool_calls_executed = 0
    visual_followup_retries = 0
    total_tokens = _estimate_turn_tokens(initial_result, working_messages, tools)
    steps: list[ReActStepRecord] = []
    visual_blocks: list[dict[str, Any]] = []
    visual_warnings: list[str] = []
    proposal_blocks: list[dict[str, Any]] = []
    memory_events: list[dict[str, Any]] = []
    seen_visual_keys: set[tuple[str, str]] = set()
    seen_tool_signatures: set[tuple[str, str]] = set()
    stop_reason = "completed"

    while current_result.ok and current_result.tool_calls:
        rounds_used += 1
        clean_assistant_content, _ = strip_dsml_markup(current_result.content or "")
        assistant_wire = {
            "role": "assistant",
            "content": clean_assistant_content,
            "tool_calls": [tc.to_wire() for tc in current_result.tool_calls],
        }
        working_messages.append(assistant_wire)

        tool_wire_msgs: list[dict[str, Any]] = []
        step_observations: list[dict[str, Any]] = []
        budget_hit_mid_round = False

        only_visual_calls = all(tc.name.startswith("render_") for tc in current_result.tool_calls)
        for tc in current_result.tool_calls:
            tc_sig = _canonical_tool_signature(tc.name, tc.arguments)
            # Handle UI visual teaching tools (`render_*`) deterministically in-memory
            if tc.name.startswith("render_"):
                v_key = _extract_visual_dedup_key(tc.name, tc.arguments)
                if v_key in seen_visual_keys:
                    tool_calls_executed += 1
                    dup_content = json.dumps(
                        {
                            "status": "duplicate_skipped",
                            "tool": tc.name,
                            "message": "Visual block already rendered; deliver prose explanation directly.",
                        }
                    )
                    tool_wire_msgs.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": dup_content,
                        }
                    )
                    v_step = ReActStepRecord(
                        round_no=rounds_used,
                        tool_call_id=tc.id,
                        tool_name=tc.name,
                        side_effect_level="UI_RENDER",
                        status="rendered",
                        elapsed_ms=0.0,
                    )
                    steps.append(v_step)
                    step_observations.append(
                        build_tool_observation_entry(
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            side_effect_level="UI_RENDER",
                            status="duplicate_skipped",
                            error_code=None,
                            truncated=False,
                            elapsed_ms=0.0,
                            content=dup_content,
                        )
                    )
                    if on_step is not None:
                        on_step(v_step)
                    continue
                if allow_visual_tools and visual_validator is not None and len(visual_blocks) < max_visual_blocks:
                    tool_calls_executed += 1
                    block, warn = visual_validator(tc.name, tc.arguments, list(sources), len(visual_blocks))
                    if block is not None:
                        seen_visual_keys.add(v_key)
                        seen_tool_signatures.add(tc_sig)
                        block_title_key = _normalize_visual_title(block.get("title"))
                        if block_title_key:
                            seen_visual_keys.add((str(block.get("type") or tc.name), block_title_key))
                        visual_blocks.append(block)
                        rendered_content = json.dumps({"status": "rendered", "card_id": block["id"], "type": block["type"]})
                        tool_wire_msgs.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": rendered_content,
                            }
                        )
                        v_step = ReActStepRecord(
                            round_no=rounds_used,
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            side_effect_level="UI_RENDER",
                            status="rendered",
                            elapsed_ms=0.1,
                        )
                        steps.append(v_step)
                        step_observations.append(
                            build_tool_observation_entry(
                                tool_call_id=tc.id,
                                tool_name=tc.name,
                                side_effect_level="UI_RENDER",
                                status="rendered",
                                error_code=None,
                                truncated=False,
                                elapsed_ms=0.1,
                                content=rendered_content,
                            )
                        )
                        if on_step is not None:
                            on_step(v_step)
                    else:
                        visual_warnings.append(warn or f"validation_failed:{tc.name}")
                        rej_content = json.dumps({"status": "rejected", "error_code": "invalid_visual_schema", "reason": warn or "invalid_schema"})
                        tool_wire_msgs.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": rej_content,
                            }
                        )
                        steps.append(
                            ReActStepRecord(
                                round_no=rounds_used,
                                tool_call_id=tc.id,
                                tool_name=tc.name,
                                side_effect_level="UI_RENDER",
                                status="error",
                                elapsed_ms=0.1,
                                error_code="invalid_visual_schema",
                            )
                        )
                        step_observations.append(
                            build_tool_observation_entry(
                                tool_call_id=tc.id,
                                tool_name=tc.name,
                                side_effect_level="UI_RENDER",
                                status="error",
                                error_code="invalid_visual_schema",
                                truncated=False,
                                elapsed_ms=0.1,
                                content=rej_content,
                            )
                        )
                else:
                    skip_content = json.dumps({"status": "skipped", "reason": "visual_tools_disabled_or_full"})
                    tool_wire_msgs.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": skip_content,
                        }
                    )
                    step_observations.append(
                        build_tool_observation_entry(
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            side_effect_level="UI_RENDER",
                            status="skipped",
                            error_code=None,
                            truncated=False,
                            elapsed_ms=0.0,
                            content=skip_content,
                        )
                    )
                continue

            if non_visual_tool_calls_executed >= budget.max_tool_calls:
                budget_hit_mid_round = True
                stop_reason = "tool_budget_exhausted"
                budget_content = json.dumps(
                    {
                        "ok": False,
                        "status": "error",
                        "error_code": "tool_call_budget_exhausted",
                        "max_tool_calls": budget.max_tool_calls,
                        "recovery_hint": "Tool call budget reached; synthesize final answer from gathered observations now.",
                    }
                )
                tool_wire_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": budget_content,
                    }
                )
                steps.append(
                    ReActStepRecord(
                        round_no=rounds_used,
                        tool_call_id=tc.id,
                        tool_name=tc.name,
                        side_effect_level="BUDGET_GATE",
                        status="error",
                        elapsed_ms=0.0,
                        error_code="tool_call_budget_exhausted",
                    )
                )
                step_observations.append(
                    build_tool_observation_entry(
                        tool_call_id=tc.id,
                        tool_name=tc.name,
                        side_effect_level="BUDGET_GATE",
                        status="error",
                        error_code="tool_call_budget_exhausted",
                        truncated=False,
                        elapsed_ms=0.0,
                        content=budget_content,
                    )
                )
                continue

            tool_calls_executed += 1
            non_visual_tool_calls_executed += 1
            seen_tool_signatures.add(tc_sig)
            existing_tb = get_active_tree_budget()
            if existing_tb is None:
                active_tb = TreeBudget(
                    max_tokens=budget.max_total_tokens,
                    used_tokens=total_tokens,
                    max_rounds=budget.max_rounds,
                    used_rounds=rounds_used,
                    max_tool_calls=budget.max_tool_calls,
                    used_tool_calls=non_visual_tool_calls_executed,
                    wall_deadline=wall_deadline,
                )
                tb_cm = use_tree_budget(active_tb)
                sf_cm = use_subagent_session_factory(session_factory)
            else:
                active_tb = existing_tb
                tb_cm = nullcontext(active_tb)
                sf_cm = nullcontext(session_factory)

            tokens_before = int(active_tb.used_tokens)
            calls_before = int(active_tb.used_tool_calls)
            with tb_cm, sf_cm:
                wire_msg, step_rec, prop_blk = await effective_tool_executor(
                    session_factory,
                    ctx,
                    tc_id=tc.id,
                    tc_name=tc.name,
                    tc_arguments=tc.arguments,
                    round_no=rounds_used,
                    registry=registry,
                    budget=budget,
                )
            total_tokens += max(0, int(active_tb.used_tokens) - tokens_before)
            non_visual_tool_calls_executed += max(0, int(active_tb.used_tool_calls) - calls_before)
            tool_wire_msgs.append(wire_msg)
            steps.append(step_rec)
            step_observations.append(
                build_tool_observation_entry(
                    tool_call_id=tc.id,
                    tool_name=step_rec.tool_name,
                    side_effect_level=step_rec.side_effect_level,
                    status=step_rec.status,
                    error_code=step_rec.error_code,
                    truncated=step_rec.truncated,
                    elapsed_ms=step_rec.elapsed_ms,
                    content=wire_msg.get("content"),
                )
            )
            if on_step is not None:
                on_step(step_rec)
            if prop_blk is not None:
                proposal_blocks.append(prop_blk)
            if step_rec.memory_event is not None:
                memory_events.append(step_rec.memory_event)

        working_messages.extend(tool_wire_msgs)
        if trajectory_capture is not None:
            trajectory_capture.attach_observations(current_step_index, step_observations)

        # Only stop early when ALL tool calls were in-memory UI cards (`render_*`) accompanied by substantive prose
        if only_visual_calls and clean_assistant_content.strip() and current_result.finish_reason != "tool_calls":
            break

        # Check triple budgets before issuing next LLM call
        rem_wall = (wall_deadline - time.monotonic()) if wall_deadline is not None else 999.0
        if rem_wall < budget.min_remaining_wall_seconds:
            stop_reason = "wall_time_exhausted"
            break

        hard_budget_stop = False
        if rounds_used >= budget.max_rounds:
            stop_reason = "max_rounds_reached"
            hard_budget_stop = True
        elif budget_hit_mid_round or non_visual_tool_calls_executed >= budget.max_tool_calls:
            stop_reason = "tool_budget_exhausted"
            hard_budget_stop = True
        elif total_tokens >= budget.max_total_tokens:
            stop_reason = "token_budget_exhausted"
            hard_budget_stop = True

        if hard_budget_stop:
            working_messages.append({"role": "user", "content": _BUDGET_EXHAUSTED_GUIDANCE})
        elif only_visual_calls:
            working_messages.append({"role": "user", "content": _VISUAL_FOLLOWUP_GUIDANCE})

        masked_for_llm = masker.mask_messages(working_messages)
        # Normal multi-round ReAct (including only_visual_calls) keeps tool_choice="auto"
        # so Prefix KV-Cache stays hot; only hard budget exhaustion forces tool_choice="none".
        next_tool_choice: str | None = (
            "none" if (tools and hard_budget_stop) else ("auto" if tools else None)
        )
        next_result = await llm_caller(masked_for_llm, tools, next_tool_choice, rounds_used)
        current_step_index += 1
        if trajectory_capture is not None:
            trajectory_capture.record_step(
                step_index=current_step_index,
                round_no=current_step_index + 1,
                messages=masked_for_llm,
                tools=tools,
                tool_choice=next_tool_choice,
                result=next_result,
            )
        total_tokens += _estimate_turn_tokens(next_result, masked_for_llm, tools)
        current_result = next_result

        if not current_result.ok:
            stop_reason = "llm_error"
            break
        if hard_budget_stop:
            break
        if only_visual_calls:
            if not current_result.tool_calls:
                break
            has_non_duplicate = any(
                (
                    _extract_visual_dedup_key(tc.name, tc.arguments) not in seen_visual_keys
                    if tc.name.startswith("render_")
                    else _canonical_tool_signature(tc.name, tc.arguments) not in seen_tool_signatures
                )
                for tc in current_result.tool_calls
            )
            if not has_non_duplicate or visual_followup_retries >= budget.max_visual_followup_retries:
                break
            visual_followup_retries += 1

    final_text, _ = strip_dsml_markup(current_result.content or "")
    final_text = final_text.strip()

    if trajectory_capture is not None:
        trajectory_capture.stop_reason = stop_reason
        trajectory_capture.final_text = final_text
        trajectory_capture.total_tokens = total_tokens

    return BoundedReActOutcome(
        final_result=current_result,
        final_text=final_text,
        rounds_used=rounds_used,
        tool_calls_executed=tool_calls_executed,
        total_tokens_used=total_tokens,
        stop_reason=stop_reason,
        steps=steps,
        visual_blocks=visual_blocks,
        visual_warnings=visual_warnings,
        proposal_blocks=proposal_blocks,
        memory_events=memory_events,
        messages_history=masker.mask_messages(working_messages),
        non_visual_tool_calls_executed=non_visual_tool_calls_executed,
    )
