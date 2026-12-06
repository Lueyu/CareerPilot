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

import asyncio
import json
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.harness.tools import (
    AgentToolContext,
    AgentToolSpec,
    get_agent_tool_registry,
    get_visual_tools_runtime,
    validate_tool_arguments,
)
from app.ai.harness.context.masking import (
    ObservationMasker,
    ToolOutputBudget,
    bound_tool_output,
)
from app.ai.llm.adapter import LLMCallResult
from app.ai.harness.context.token_counter import DEFAULT_TOKEN_COUNTER
from app.ai.harness.context.untrusted_envelope import source_json

PER_TOOL_OUTPUT_BUDGET = ToolOutputBudget(
    max_chars=3_600,
    max_lines=120,
    head_lines=85,
    tail_lines=25,
)


@dataclass(frozen=True)
class BoundedReActBudget:
    max_rounds: int = 5
    max_tool_calls: int = 12
    max_total_tokens: int = 16_000
    per_tool_timeout_seconds: float = 8.0
    min_remaining_wall_seconds: float = 3.0


DEFAULT_REACT_BUDGET = BoundedReActBudget()


@dataclass
class ReActStepRecord:
    round_no: int
    tool_call_id: str
    tool_name: str
    side_effect_level: str
    status: str  # "ok" | "error" | "pending_approval" | "rendered"
    elapsed_ms: float
    truncated: bool = False
    error_code: str | None = None
    idempotency_key: str | None = None
    arguments_preview: str = ""
    memory_event: dict[str, Any] | None = None


@dataclass
class BoundedReActOutcome:
    final_result: LLMCallResult
    final_text: str
    rounds_used: int
    tool_calls_executed: int
    total_tokens_used: int
    stop_reason: str  # "completed" | "max_rounds_reached" | "tool_budget_exhausted" | "token_budget_exhausted" | "wall_time_exhausted" | "llm_error"
    steps: list[ReActStepRecord] = field(default_factory=list)
    visual_blocks: list[dict[str, Any]] = field(default_factory=list)
    visual_warnings: list[str] = field(default_factory=list)
    proposal_blocks: list[dict[str, Any]] = field(default_factory=list)
    memory_events: list[dict[str, Any]] = field(default_factory=list)
    messages_history: list[dict[str, Any]] = field(default_factory=list)


LLMCaller = Callable[
    [list[dict[str, Any]], Sequence[Mapping[str, Any]] | None, str | None, int],
    Awaitable[LLMCallResult],
]


async def execute_single_agent_tool(
    session_factory: async_sessionmaker[AsyncSession],
    ctx: AgentToolContext,
    *,
    tc_id: str,
    tc_name: str,
    tc_arguments: str | Mapping[str, Any],
    round_no: int,
    registry: Mapping[str, AgentToolSpec],
    budget: BoundedReActBudget,
) -> tuple[dict[str, Any], ReActStepRecord, dict[str, Any] | None]:
    """Validate and execute one agent tool call safely, returning `(wire_msg, step_record, proposal_block)`."""
    t0 = time.monotonic()
    arg_preview = (
        tc_arguments[:180]
        if isinstance(tc_arguments, str)
        else json.dumps(tc_arguments, ensure_ascii=False)[:180]
    )

    spec = registry.get(tc_name)
    if spec is None:
        err_payload = {
            "ok": False,
            "status": "error",
            "error_code": "unknown_or_forbidden_tool",
            "tool": tc_name,
            "allowed_tools": sorted(registry.keys()),
            "recovery_hint": "Only whitelisted tools in `allowed_tools` may be invoked.",
        }
        elapsed = round((time.monotonic() - t0) * 1000.0, 2)
        return (
            {"role": "tool", "tool_call_id": tc_id, "content": json.dumps(err_payload, ensure_ascii=False)},
            ReActStepRecord(
                round_no=round_no,
                tool_call_id=tc_id,
                tool_name=tc_name,
                side_effect_level="FORBIDDEN",
                status="error",
                elapsed_ms=elapsed,
                error_code="unknown_or_forbidden_tool",
                arguments_preview=arg_preview,
            ),
            None,
        )

    parsed_args, val_error = validate_tool_arguments(spec, tc_arguments)
    if val_error is not None or parsed_args is None:
        elapsed = round((time.monotonic() - t0) * 1000.0, 2)
        return (
            {"role": "tool", "tool_call_id": tc_id, "content": json.dumps(val_error, ensure_ascii=False)},
            ReActStepRecord(
                round_no=round_no,
                tool_call_id=tc_id,
                tool_name=tc_name,
                side_effect_level=spec.side_effect_level,
                status="error",
                elapsed_ms=elapsed,
                error_code=str((val_error or {}).get("error_code") or "invalid_tool_arguments"),
                arguments_preview=arg_preview,
            ),
            None,
        )

    call_ctx = replace(ctx, tool_call_id=tc_id)
    idem_key = spec.compute_idempotency_key(call_ctx, parsed_args)
    try:
        async with asyncio.timeout(budget.per_tool_timeout_seconds):
            async with session_factory() as tool_session:
                raw_out = await spec.handler(tool_session, call_ctx, parsed_args)
                if spec.side_effect_level in ("PROPOSAL_WRITE", "AUTONOMOUS_MEMORY_WRITE"):
                    await tool_session.commit()
                else:
                    await tool_session.rollback()
    except TimeoutError:
        elapsed = round((time.monotonic() - t0) * 1000.0, 2)
        timeout_obs = {
            "ok": False,
            "status": "error",
            "error_code": "tool_timeout",
            "tool": tc_name,
            "timeout_seconds": budget.per_tool_timeout_seconds,
            "recovery_hint": "Narrow the search query or line range, or synthesize from available evidence.",
        }
        return (
            {"role": "tool", "tool_call_id": tc_id, "content": json.dumps(timeout_obs, ensure_ascii=False)},
            ReActStepRecord(
                round_no=round_no,
                tool_call_id=tc_id,
                tool_name=tc_name,
                side_effect_level=spec.side_effect_level,
                status="error",
                elapsed_ms=elapsed,
                error_code="tool_timeout",
                idempotency_key=idem_key,
                arguments_preview=arg_preview,
            ),
            None,
        )
    except Exception as exc:
        elapsed = round((time.monotonic() - t0) * 1000.0, 2)
        err_obs = {
            "ok": False,
            "status": "error",
            "error_code": "tool_execution_failed",
            "tool": tc_name,
            "reason": type(exc).__name__,
            "recovery_hint": "Adjust parameters or continue with existing context.",
        }
        return (
            {"role": "tool", "tool_call_id": tc_id, "content": json.dumps(err_obs, ensure_ascii=False)},
            ReActStepRecord(
                round_no=round_no,
                tool_call_id=tc_id,
                tool_name=tc_name,
                side_effect_level=spec.side_effect_level,
                status="error",
                elapsed_ms=elapsed,
                error_code="tool_execution_failed",
                idempotency_key=idem_key,
                arguments_preview=arg_preview,
            ),
            None,
        )

    elapsed = round((time.monotonic() - t0) * 1000.0, 2)
    proposal_block = raw_out.pop("_ui_proposal_block", None) if isinstance(raw_out, dict) else None
    memory_event = raw_out.pop("_ui_memory_event", None) if isinstance(raw_out, dict) else None
    status = str(raw_out.get("status") or ("ok" if raw_out.get("ok", True) else "error"))
    error_code = str(raw_out["error_code"]) if isinstance(raw_out, dict) and raw_out.get("error_code") else None

    serialized = source_json(raw_out)
    bounded = bound_tool_output(
        serialized,
        source_id=str(raw_out.get("source_id")) if isinstance(raw_out, dict) and raw_out.get("source_id") else None,
        path=str(raw_out.get("path")) if isinstance(raw_out, dict) and raw_out.get("path") else None,
        start_line=raw_out.get("start_line") if isinstance(raw_out, dict) else None,
        end_line=raw_out.get("end_line") if isinstance(raw_out, dict) else None,
        budget=PER_TOOL_OUTPUT_BUDGET,
    )
    return (
        {"role": "tool", "tool_call_id": tc_id, "content": bounded.content},
        ReActStepRecord(
            round_no=round_no,
            tool_call_id=tc_id,
            tool_name=tc_name,
            side_effect_level=spec.side_effect_level,
            status=status,
            elapsed_ms=elapsed,
            truncated=bounded.truncated,
            error_code=error_code,
            idempotency_key=idem_key,
            arguments_preview=arg_preview,
            memory_event=memory_event if isinstance(memory_event, dict) else None,
        ),
        proposal_block,
    )


def _estimate_turn_tokens(
    res: LLMCallResult,
    msgs: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]] | None,
) -> int:
    usage = res.usage or {}
    tot = int(usage.get("total_tokens") or 0)
    if tot > 0:
        return tot
    pt = int(usage.get("prompt_tokens") or 0)
    ct = int(usage.get("completion_tokens") or 0)
    if pt + ct > 0:
        return pt + ct
    est_in = DEFAULT_TOKEN_COUNTER.count_messages(list(msgs), tools=tools).tokens
    est_out = max(1, len(res.content or "") // 4) + sum(len(tc.arguments or "") // 4 for tc in (res.tool_calls or ()))
    return est_in + est_out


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
) -> BoundedReActOutcome:
    """Drive up to `budget.max_rounds` of tool execution + ObservationMasking from `initial_result`."""
    registry = get_agent_tool_registry(include_proposal_tools=include_proposal_tools)
    max_visual_blocks, visual_validator = get_visual_tools_runtime()
    masker = ObservationMasker(keep_recent_rounds=1, fold_threshold_chars=360, preview_chars=140)

    working_messages: list[dict[str, Any]] = [dict(m) for m in base_messages]
    current_result = initial_result
    rounds_used = 0
    tool_calls_executed = 0
    total_tokens = _estimate_turn_tokens(initial_result, working_messages, tools)
    steps: list[ReActStepRecord] = []
    visual_blocks: list[dict[str, Any]] = []
    visual_warnings: list[str] = []
    proposal_blocks: list[dict[str, Any]] = []
    memory_events: list[dict[str, Any]] = []
    stop_reason = "completed"

    while current_result.ok and current_result.tool_calls:
        rounds_used += 1
        assistant_wire = {
            "role": "assistant",
            "content": current_result.content or "",
            "tool_calls": [tc.to_wire() for tc in current_result.tool_calls],
        }
        working_messages.append(assistant_wire)

        tool_wire_msgs: list[dict[str, Any]] = []
        budget_hit_mid_round = False

        only_visual_calls = all(tc.name.startswith("render_") for tc in current_result.tool_calls)
        for tc in current_result.tool_calls:
            # Handle UI visual teaching tools (`render_*`) deterministically in-memory
            if tc.name.startswith("render_"):
                if allow_visual_tools and visual_validator is not None and len(visual_blocks) < max_visual_blocks:
                    block, warn = visual_validator(tc.name, tc.arguments, list(sources), len(visual_blocks))
                    if block is not None:
                        visual_blocks.append(block)
                        tool_wire_msgs.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": json.dumps({"status": "rendered", "card_id": block["id"], "type": block["type"]}),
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
                        if on_step is not None:
                            on_step(v_step)
                    else:
                        visual_warnings.append(warn or f"validation_failed:{tc.name}")
                        tool_wire_msgs.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": json.dumps({"status": "rejected", "error_code": "invalid_visual_schema", "reason": warn or "invalid_schema"}),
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
                else:
                    tool_wire_msgs.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps({"status": "skipped", "reason": "visual_tools_disabled_or_full"}),
                        }
                    )
                continue

            if tool_calls_executed >= budget.max_tool_calls:
                budget_hit_mid_round = True
                stop_reason = "tool_budget_exhausted"
                tool_wire_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(
                            {
                                "ok": False,
                                "status": "error",
                                "error_code": "tool_call_budget_exhausted",
                                "max_tool_calls": budget.max_tool_calls,
                                "recovery_hint": "Tool call budget reached; synthesize final answer from gathered observations now.",
                            }
                        ),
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
                continue

            tool_calls_executed += 1
            wire_msg, step_rec, prop_blk = await execute_single_agent_tool(
                session_factory,
                ctx,
                tc_id=tc.id,
                tc_name=tc.name,
                tc_arguments=tc.arguments,
                round_no=rounds_used,
                registry=registry,
                budget=budget,
            )
            tool_wire_msgs.append(wire_msg)
            steps.append(step_rec)
            if on_step is not None:
                on_step(step_rec)
            if prop_blk is not None:
                proposal_blocks.append(prop_blk)
            if step_rec.memory_event is not None:
                memory_events.append(step_rec.memory_event)

        working_messages.extend(tool_wire_msgs)

        # Only stop early when ALL tool calls were in-memory UI cards (`render_*`) accompanied by substantive prose
        if only_visual_calls and (current_result.content or "").strip() and current_result.finish_reason != "tool_calls":
            break

        # Check triple budgets before issuing next LLM call
        rem_wall = (wall_deadline - time.monotonic()) if wall_deadline is not None else 999.0
        if rem_wall < budget.min_remaining_wall_seconds:
            stop_reason = "wall_time_exhausted"
            break

        force_final_synthesis = only_visual_calls
        if rounds_used >= budget.max_rounds:
            stop_reason = "max_rounds_reached"
            force_final_synthesis = True
        elif budget_hit_mid_round or tool_calls_executed >= budget.max_tool_calls:
            stop_reason = "tool_budget_exhausted"
            force_final_synthesis = True
        elif total_tokens >= budget.max_total_tokens:
            stop_reason = "token_budget_exhausted"
            force_final_synthesis = True

        masked_for_llm = masker.mask_messages(working_messages)
        next_tool_choice: str | None = "none" if force_final_synthesis else ("auto" if tools else None)
        next_result = await llm_caller(masked_for_llm, tools, next_tool_choice, rounds_used)
        total_tokens += _estimate_turn_tokens(next_result, masked_for_llm, tools)
        current_result = next_result

        if not current_result.ok:
            stop_reason = "llm_error"
            break
        if force_final_synthesis:
            break

    final_text = (current_result.content or "").strip()
    if (
        not final_text
        and stop_reason not in ("llm_error", "wall_time_exhausted")
        and tool_calls_executed == 0
        and (initial_result.content or "").strip()
    ):
        final_text = (initial_result.content or "").strip()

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
    )
