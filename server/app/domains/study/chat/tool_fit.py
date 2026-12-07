"""Prompt fitting with native-tool headroom guard and Prompt Inspector 2.0 debug attachment."""
from __future__ import annotations

from typing import Any, Callable

from app.domains.study.chat.capacity import select_turn_tool_flags
from app.domains.study.chat.channels import _messages_tokens, fit_messages
from app.platform.i18n.core import Locale


def new_fit_meta() -> dict[str, object]:
    return {
        "total_available_tools": 0,
        "tools_pruned_reason": None,
        "headroom_guard_triggered": False,
        "tools_tokens_est": 0,
        "saved_tool_tokens_est": 0,
    }


def fit_candidate_with_tools(
    candidate: Any,
    system: str,
    remaining_budget: int,
    *,
    turn: dict[str, Any],
    request_data: dict[str, Any],
    question: str,
    coach: dict[str, Any],
    artifact: Any,
    proactive_diagram: bool,
    text_only_request: bool,
    language: Locale,
    use_tools: bool,
    fit_meta: dict[str, object],
    shrink_ratio: float | None = None,
    target_prompt_limit: int | None = None,
    tool_filter: Callable[[list[dict[str, Any]] | None], list[dict[str, Any]] | None] | None = None,
    tool_filter_reason: str | None = None,
    fit_messages_fn: Callable[..., Any] = fit_messages,
    messages_tokens_fn: Callable[..., int] = _messages_tokens,
):
    """Fit prompt messages and native tool schemas for one candidate profile with headroom protection."""
    from app.ai.harness.tools import get_study_chat_native_tools

    provider = candidate.config.get("provider")
    model = candidate.config.get("model")

    def _try(active_tools):
        data = dict(request_data)
        if "earlier_excerpts" in data:
            data["earlier_excerpts"] = list(data["earlier_excerpts"])
        msgs = fit_messages_fn(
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
        prompt_tokens = messages_tokens_fn(msgs, tools=active_tools, provider=provider, model=model)
        available = candidate.context - prompt_tokens - 64
        return msgs, min(remaining_budget, available, candidate.output_tokens), active_tools, prompt_tokens

    if use_tools:
        t_flags = turn.get("tool_flags") or select_turn_tool_flags(turn)
        raw_full_tools = get_study_chat_native_tools(**t_flags)
        if tool_filter is not None:
            full_tools = tool_filter(raw_full_tools)
            fit_meta["total_available_tools"] = len(raw_full_tools or [])
            fit_meta["tools_pruned_reason"] = tool_filter_reason
        else:
            full_tools = raw_full_tools
            fit_meta["total_available_tools"] = len(full_tools or [])
            fit_meta["tools_pruned_reason"] = None
        msgs, allow, active_tools, full_tok = _try(full_tools)
        no_tool_tok = messages_tokens_fn(msgs, tools=None, provider=provider, model=model)
        full_tools_tok = max(0, full_tok - no_tool_tok)
        fit_meta["tools_tokens_est"] = full_tools_tok
        fit_meta["headroom_guard_triggered"] = False
        fit_meta["saved_tool_tokens_est"] = 0
        min_headroom = min(remaining_budget, candidate.output_tokens, 4096)
        if allow < min_headroom and t_flags.get("include_visual_tools") and not artifact and not proactive_diagram:
            raw_pruned = get_study_chat_native_tools(**{**t_flags, "include_visual_tools": False})
            pruned_tools = tool_filter(raw_pruned) if tool_filter is not None else raw_pruned
            msgs, allow, active_tools, pruned_tok = _try(pruned_tools)
            no_tool_pruned = messages_tokens_fn(msgs, tools=None, provider=provider, model=model)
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


def attach_prompt_debug(
    trace: dict[str, Any],
    *,
    messages: list[dict[str, Any]],
    call_tools: list[dict[str, Any]] | None,
    selected: Any,
    call: dict[str, Any],
    turn: dict[str, Any],
    allowance: int,
    fit_meta: dict[str, object],
    tools_fallback_used: bool,
    react_outcome: Any = None,
) -> None:
    """Safely build and attach the redacted Prompt Inspector 2.0 payload onto trace."""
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
