"""Prompt fitting with native-tool headroom guard and Prompt Inspector 2.0 debug attachment."""
from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any, Callable

from app.ai.harness.context.token_counter import DEFAULT_TOKEN_COUNTER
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
        t_flags = turn.get("tool_flags") or select_turn_tool_flags(turn, question)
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


def _extract_msg_text(msg: Mapping[str, Any]) -> str:
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
            elif isinstance(part, str):
                parts.append(part)
        return "\n".join(parts)
    return "" if content is None else json.dumps(content, ensure_ascii=False, default=str)


def _extract_semantic_memories_from_sources(sources: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for src in sources or []:
        if not isinstance(src, Mapping) or str(src.get("kind") or "") != "user_memory":
            continue
        raw_text = str(src.get("text") or "")
        parsed: dict[str, Any] = {}
        try:
            obj = json.loads(raw_text)
            if isinstance(obj, dict):
                parsed = obj
        except Exception:
            parsed = {}
        content = str(parsed.get("content") or raw_text).strip()
        if not content:
            continue
        out.append(
            {
                "id": parsed.get("memory_id") or src.get("id"),
                "mtype": str(parsed.get("type") or parsed.get("mtype") or "Memory"),
                "tier": str(parsed.get("tier") or "long_term"),
                "score": parsed.get("relevance_score"),
                "content": content,
                "label": str(src.get("label") or "").strip() or None,
            }
        )
    return out


def refresh_prompt_assembly_snapshot(
    trace: dict[str, Any],
    *,
    messages: list[dict[str, Any]],
    call_tools: list[dict[str, Any]] | None,
    selected: Any,
    turn: dict[str, Any],
    fit_meta: dict[str, object] | None = None,
    react_outcome: Any = None,
) -> dict[str, Any] | None:
    """Compute an honest `prompt_assembly_snapshot` from the real fitted messages & tools."""
    from app.ai.harness.context.progressive_assembler import (
        DEFAULT_LAYER2_TOOLS,
        assemble_progressive_context,
    )

    cfg = getattr(selected, "config", None) or {}
    provider = cfg.get("provider")
    model = cfg.get("model")

    sys_texts = [_extract_msg_text(m) for m in (messages or []) if isinstance(m, Mapping) and m.get("role") == "system"]
    full_system_raw = "\n\n".join(t for t in sys_texts if t)
    base_instruction = str(turn.get("instruction") or "").strip() or full_system_raw

    core_memories = [m for m in (turn.get("core_memories") or []) if isinstance(m, Mapping)]
    sources = turn.get("sources") if isinstance(turn.get("sources"), list) else []
    semantic_memories = _extract_semantic_memories_from_sources(sources)

    coach = turn.get("coach") if isinstance(turn.get("coach"), dict) else {}
    row = turn.get("row")
    ctx = getattr(row, "context", None) if row is not None else turn.get("context")
    ctx = ctx if isinstance(ctx, dict) else {}
    request_data = turn.get("request_data") if isinstance(turn.get("request_data"), dict) else {}
    turn_directives = request_data.get("turn_directives") if isinstance(request_data.get("turn_directives"), dict) else {}
    hd_obj = turn.get("hybrid_decision")

    active_tools_list = [t for t in (call_tools or []) if isinstance(t, Mapping)]
    active_tool_names: list[str] = []
    for t in active_tools_list:
        fn = t.get("function") if isinstance(t.get("function"), Mapping) else t
        tname = str(fn.get("name") or "").strip()
        if tname:
            active_tool_names.append(tname)
    active_tool_name_set = set(active_tool_names)
    tools_signature = json.dumps(active_tools_list, ensure_ascii=False, sort_keys=True, default=str) if active_tools_list else ""

    raw_steps = []
    if react_outcome is not None and getattr(react_outcome, "steps", None):
        raw_steps = list(react_outcome.steps)
    elif isinstance(trace.get("agent_react"), dict) and isinstance(trace["agent_react"].get("steps"), list):
        raw_steps = list(trace["agent_react"]["steps"])
    layer2_pulls: list[dict[str, Any]] = []
    for st in raw_steps[:16]:
        if isinstance(st, Mapping):
            layer2_pulls.append(
                {
                    "tool": st.get("tool") or st.get("tool_name"),
                    "status": st.get("status"),
                    "round": st.get("round"),
                    "elapsed_ms": st.get("elapsed_ms"),
                }
            )
        else:
            layer2_pulls.append(
                {
                    "tool": getattr(st, "tool_name", None),
                    "status": getattr(st, "status", None),
                    "round": getattr(st, "round_no", None),
                    "elapsed_ms": getattr(st, "elapsed_ms", None),
                }
            )

    dossier_val = (
        turn.get("project_dossier_summary")
        or request_data.get("project_dossier_summary")
        or ctx.get("project_dossier_summary")
    )
    proj_relevant = bool(
        turn.get("project_relevant")
        or turn.get("project_id") is not None
        or turn.get("nl_bound_project_id") is not None
    )

    att_list = coach.get("context_attachments")
    safe_attachments = att_list if isinstance(att_list, (list, tuple)) else ()
    try:
        prog = assemble_progressive_context(
            base_system_prompt=base_instruction,
            core_memories=core_memories,
            tool_schemas_signature=tools_signature,
            route_role=str(getattr(hd_obj, "role", None) or trace.get("agent_role") or trace.get("role") or "coach"),
            route_action=str(getattr(hd_obj, "action", None) or turn.get("action") or "explain"),
            panel_intent=str(getattr(hd_obj, "panel_intent", None) or "") or None,
            active_skill=str(coach.get("active_skill") or "") or None,
            skill_directive=str(turn_directives.get("active_skill_directive") or ""),
            explicit_attachments=safe_attachments,
            semantic_memories=semantic_memories,
            study_plan_snapshot=ctx.get("study_plan_snapshot"),
            project_dossier=dossier_val,
            project_relevant=proj_relevant,
            pressure_directive=coach.get("pressure_directive"),
            layer2_available_tools=[name for name in DEFAULT_LAYER2_TOOLS if name in active_tool_name_set],
            layer2_tool_pulls=layer2_pulls,
            provider=provider,
            model=model,
        )
        snap = dict(prog.snapshot)
    except Exception:
        snap = {
            "total_tokens": 0,
            "prefix_cache_tokens": 0,
            "prefix_sha256": "",
            "turn_profile": "general_coaching",
            "layer0_blocks": [
                {
                    "kind": "base_system_prompt",
                    "label": "核心系统角色与安全契约",
                    "tokens": int(DEFAULT_TOKEN_COUNTER.count_text(base_instruction, provider=provider, model=model).tokens) if base_instruction else 0,
                    "cache_stable": True,
                }
            ] if base_instruction else [],
            "layer1_injected": [],
            "layer2_available_tools": [name for name in DEFAULT_LAYER2_TOOLS if name in active_tool_name_set],
            "layer2_tool_pulls": layer2_pulls,
            "skipped_blocks": [],
        }
    system_tokens = int(DEFAULT_TOKEN_COUNTER.count_text(full_system_raw, provider=provider, model=model).tokens) if full_system_raw else 0
    if not active_tools_list:
        tools_tokens = 0
    else:
        tools_tokens = int((fit_meta or {}).get("tools_tokens_est") or 0)
        if tools_tokens <= 0:
            try:
                probe_msg = [{"role": "user", "content": "x"}]
                with_tools = int(_messages_tokens(probe_msg, tools=active_tools_list, provider=provider, model=model))
                without_tools = int(_messages_tokens(probe_msg, tools=None, provider=provider, model=model))
                tools_tokens = max(0, with_tools - without_tools)
            except Exception:
                tools_tokens = 0
            if tools_tokens <= 0:
                tools_tokens = int(DEFAULT_TOKEN_COUNTER.count_text(tools_signature, provider=provider, model=model).tokens)
    try:
        real_prompt_tokens = int(_messages_tokens(messages or [], tools=active_tools_list or None, provider=provider, model=model))
    except Exception:
        real_prompt_tokens = system_tokens + tools_tokens
    if real_prompt_tokens < system_tokens + tools_tokens:
        real_prompt_tokens = system_tokens + tools_tokens
    history_tokens = max(0, real_prompt_tokens - system_tokens - tools_tokens)

    updated_l0: list[dict[str, Any]] = []
    saw_tool_schemas_blk = False
    for blk in snap.get("layer0_blocks") or []:
        entry = dict(blk)
        if entry.get("kind") == "tool_schemas":
            if not active_tools_list:
                continue
            entry["tokens"] = tools_tokens
            entry["tool_count"] = len(active_tools_list)
            saw_tool_schemas_blk = True
        updated_l0.append(entry)
    if not saw_tool_schemas_blk and active_tools_list:
        updated_l0.append(
            {
                "kind": "tool_schemas",
                "label": "工具协议契约",
                "tokens": tools_tokens,
                "tool_count": len(active_tools_list),
                "cache_stable": True,
            }
        )
    snap["layer0_blocks"] = updated_l0
    snap["prefix_cache_tokens"] = system_tokens + tools_tokens
    snap["system_tokens"] = system_tokens
    snap["tool_schemas_tokens"] = tools_tokens
    snap["tool_schema_tokens"] = tools_tokens
    snap["history_tokens"] = history_tokens
    snap["total_tokens"] = real_prompt_tokens
    snap["active_tool_count"] = len(active_tools_list)
    trace["prompt_assembly_snapshot"] = snap
    return snap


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
        refresh_prompt_assembly_snapshot(
            trace,
            messages=messages,
            call_tools=call_tools,
            selected=selected,
            turn=turn,
            fit_meta=fit_meta,
            react_outcome=react_outcome,
        )
    except Exception:
        pass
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
