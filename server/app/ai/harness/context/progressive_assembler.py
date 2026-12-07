"""工业级 3 层渐进式上下文装配引擎（Layer 0 KV-Cache 稳定前缀 -> Layer 1 意图/相关性门控推送 -> Layer 2 按需拉取工具）。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
from typing import Any

from app.ai.harness.context.token_counter import DEFAULT_TOKEN_COUNTER

CORE_IDENTITY_MAX_TOKENS = 300
MEMORY_SIMILARITY_FLOOR = 0.62
SINGLE_QUESTION_MAX_MEMORIES = 3
SINGLE_QUESTION_ACTIONS = frozenset({"explain", "why", "mechanism", "diagram", "simplify"})
PLAN_OR_BENCHMARK_INTENTS = frozenset({"plan", "benchmark"})
INTERVIEW_OR_PROJECT_SKILLS = frozenset({"mock", "grill", "star", "profile", "postmortem", "project", "sysdesign"})
INTERVIEW_OR_PROJECT_ROLES = frozenset({"interviewer", "resume", "project_coach"})
DEFAULT_LAYER2_TOOLS: tuple[str, ...] = ("get_study_plan_status", "get_competency_gaps", "get_project_dossier")


@dataclass(frozen=True)
class PromptAssemblyResult:
    layer0_prefix: str
    prefix_sha256: str
    prefix_cache_tokens: int
    layer1_context_text: str
    layer1_blocks: tuple[dict[str, Any], ...]
    skipped_blocks: tuple[dict[str, Any], ...]
    layer2_available_tools: tuple[str, ...]
    total_tokens: int
    turn_profile: str
    snapshot: dict[str, Any]


def _count_tokens(text: str, *, provider: str | None = None, model: str | None = None) -> int:
    return int(DEFAULT_TOKEN_COUNTER.count_text(text, provider=provider, model=model).tokens) if text else 0


def _render_payload(value: Any) -> str:
    if value is None:
        return ""
    return value.strip() if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)


def _build_stable_core_rules(
    core_memories: Sequence[Mapping[str, Any] | str],
    *,
    max_tokens: int = CORE_IDENTITY_MAX_TOKENS,
    provider: str | None = None,
    model: str | None = None,
) -> tuple[str, int]:
    """Deterministically pack stable Core identity/rule statements within `<= max_tokens`."""
    lines: list[str] = []
    for raw in core_memories:
        if isinstance(raw, str) and raw.strip():
            lines.append(f"- {raw.strip()}")
        elif isinstance(raw, Mapping):
            content = str(raw.get("content") or raw.get("text") or "").strip()
            if content:
                mtype = str(raw.get("mtype") or raw.get("type") or "Core").strip()
                lines.append(f"- [{mtype}] {content}")
    if not lines:
        return "", 0

    header = "[Core Identity & Standing Rules]"
    kept = [header]
    used = _count_tokens(header, provider=provider, model=model)
    for line in sorted(dict.fromkeys(lines)):
        cost = _count_tokens("\n" + line, provider=provider, model=model)
        if used + cost <= max_tokens:
            kept.append(line)
            used += cost
        else:
            remaining = max_tokens - used
            if remaining >= 16 and len(kept) == 1:
                clipped = line[: max(24, remaining * 2)]
                while clipped and _count_tokens(header + "\n" + clipped, provider=provider, model=model) > max_tokens:
                    clipped = clipped[:-8]
                if clipped:
                    kept.append(clipped)
            break
    if len(kept) <= 1:
        return "", 0
    block = "\n".join(kept)
    return block, _count_tokens(block, provider=provider, model=model)


def _memory_score(item: Mapping[str, Any]) -> float:
    for key in ("score", "relevance_score", "similarity"):
        val = item.get(key)
        if isinstance(val, (int, float)):
            return float(val)
    return 0.0


def assemble_progressive_context(
    *,
    base_system_prompt: str,
    core_memories: Sequence[Mapping[str, Any] | str] = (),
    tool_schemas_signature: str = "",
    route_role: str = "coach",
    route_action: str = "explain",
    panel_intent: str | None = None,
    active_skill: str | None = None,
    skill_directive: str = "",
    explicit_attachments: Sequence[Mapping[str, Any]] = (),
    semantic_memories: Sequence[Mapping[str, Any]] = (),
    study_plan_snapshot: Mapping[str, Any] | str | None = None,
    competency_gap_summary: Mapping[str, Any] | str | None = None,
    project_dossier: Mapping[str, Any] | str | None = None,
    project_relevant: bool = False,
    target_jd: Mapping[str, Any] | str | None = None,
    pressure_directive: str | None = None,
    layer2_available_tools: Sequence[str] = DEFAULT_LAYER2_TOOLS,
    layer2_tool_pulls: Sequence[Mapping[str, Any]] = (),
    core_budget_tokens: int = CORE_IDENTITY_MAX_TOKENS,
    provider: str | None = None,
    model: str | None = None,
) -> PromptAssemblyResult:
    """Assemble KV-cache-safe Layer 0 prefix and intent/relevance-gated Layer 1 dynamic context."""
    layer0_parts: list[str] = []
    layer0_blocks: list[dict[str, Any]] = []

    base_clean = (base_system_prompt or "").strip()
    if base_clean:
        layer0_parts.append(base_clean)
        layer0_blocks.append({
            "kind": "base_system_prompt",
            "label": "核心系统角色与安全契约",
            "tokens": _count_tokens(base_clean, provider=provider, model=model),
            "cache_stable": True,
        })

    core_block, core_tokens = _build_stable_core_rules(
        core_memories,
        max_tokens=max(1, min(int(core_budget_tokens), CORE_IDENTITY_MAX_TOKENS)),
        provider=provider,
        model=model,
    )
    if core_block:
        layer0_parts.append(core_block)
        layer0_blocks.append({"kind": "core_identity_rules", "label": "核心身份与常驻规则", "tokens": core_tokens, "cache_stable": True})

    schema_clean = (tool_schemas_signature or "").strip()
    if schema_clean:
        layer0_parts.append(schema_clean)
        layer0_blocks.append({
            "kind": "tool_schemas",
            "label": "工具协议契约",
            "tokens": _count_tokens(schema_clean, provider=provider, model=model),
            "cache_stable": True,
        })

    layer0_prefix = "\n\n".join(layer0_parts)
    prefix_sha256 = hashlib.sha256(layer0_prefix.encode("utf-8")).hexdigest()
    prefix_cache_tokens = _count_tokens(layer0_prefix, provider=provider, model=model)

    role = (route_role or "coach").strip().lower()
    action = (route_action or "explain").strip().lower()
    intent = (panel_intent or "").strip().lower() or None
    skill = (active_skill or "").strip().lower().lstrip("/") or None

    is_plan_turn = skill == "plan" or intent in PLAN_OR_BENCHMARK_INTENTS
    is_interview_or_project_turn = (
        skill in INTERVIEW_OR_PROJECT_SKILLS
        or role in INTERVIEW_OR_PROJECT_ROLES
        or action in {"interview", "project", "improve"}
    )
    is_single_question_turn = (
        role == "coach"
        and action in SINGLE_QUESTION_ACTIONS
        and skill != "plan"
        and intent not in PLAN_OR_BENCHMARK_INTENTS
        and not is_interview_or_project_turn
    )
    turn_profile = (
        "planning_or_benchmark" if is_plan_turn
        else "interview_or_project" if is_interview_or_project_turn
        else "single_question_conceptual" if is_single_question_turn
        else "general_coaching"
    )

    layer1_sections: list[str] = []
    layer1_injected: list[dict[str, Any]] = []
    skipped_blocks: list[dict[str, Any]] = []

    def _inject(kind: str, label: str, body: str, *, score: float | None = None, source_id: str | None = None, extra: Mapping[str, Any] | None = None) -> None:
        text = body.strip()
        if not text:
            return
        layer1_sections.append(f"[{label}]\n{text}")
        entry: dict[str, Any] = {
            "kind": kind, "label": label, "tokens": max(1, _count_tokens(text, provider=provider, model=model)),
            "score": score, "source_id": source_id,
        }
        if extra:
            entry.update(extra)
        layer1_injected.append(entry)

    def _skip(kind: str, label: str, body: str, reason: str, *, source_id: str | None = None) -> None:
        text = body.strip()
        if not text:
            return
        entry: dict[str, Any] = {
            "kind": kind, "label": label, "reason": reason,
            "saved_tokens": max(1, _count_tokens(text, provider=provider, model=model)),
        }
        if source_id is not None:
            entry["source_id"] = source_id
        skipped_blocks.append(entry)

    if (skill_directive or "").strip():
        _inject("skill_directive", f"技能指令 /{skill}" if skill else "技能指令", skill_directive, score=1.0)

    has_explicit_project = False
    for idx, att in enumerate(explicit_attachments):
        if not isinstance(att, Mapping):
            continue
        att_kind = str(att.get("kind") or "attachment").strip().lower()
        has_explicit_project = has_explicit_project or att_kind in {"project", "project_dossier"}
        att_body = _render_payload(att.get("content") or att.get("content_preview") or att.get("text"))
        if att_body:
            _inject(
                "explicit_context",
                str(att.get("label") or f"@context #{idx + 1}").strip(),
                att_body,
                score=1.0,
                source_id=str(att.get("ref_id") or att.get("source_id") or f"ctx:{idx + 1}"),
                extra={"attachment_kind": att_kind, "pinned": bool(att.get("pinned", False))},
            )

    plan_text = _render_payload(study_plan_snapshot)
    if plan_text:
        if is_plan_turn:
            _inject("study_plan_snapshot", "备战计划快照", plan_text, score=1.0, source_id="study_plan")
        else:
            reason = "single_question_turn_gated" if is_single_question_turn else ("interview_turn_skips_daily_calendar" if is_interview_or_project_turn else "not_needed_for_turn_intent")
            _skip("study_plan", "每日学习计划", plan_text, reason, source_id="study_plan")

    gap_text = _render_payload(competency_gap_summary)
    if gap_text:
        if is_plan_turn or skill in {"drill", "exam", "jd"} or role == "analyst":
            _inject("competency_gap_summary", "能力差距摘要", gap_text, score=1.0, source_id="competency_gaps")
        else:
            _skip("competency_gap_summary", "能力差距摘要", gap_text, "not_needed_for_turn_intent", source_id="competency_gaps")

    dossier_text = _render_payload(project_dossier)
    if dossier_text:
        if is_interview_or_project_turn or has_explicit_project or project_relevant:
            _inject("project_dossier", "项目档案上下文", dossier_text, score=1.0, source_id="project_dossier")
        else:
            _skip("project_dossier", "项目档案上下文", dossier_text, "unrelated_to_single_question_turn" if is_single_question_turn else "not_needed_for_turn_intent", source_id="project_dossier")

    jd_text = _render_payload(target_jd)
    if jd_text:
        if is_interview_or_project_turn or skill == "jd" or intent == "jd" or action == "jd":
            _inject("target_jd", "目标岗位 JD", jd_text, score=1.0, source_id="target_jd")
        else:
            _skip("target_jd", "目标岗位 JD", jd_text, "not_needed_for_turn_intent", source_id="target_jd")

    pressure_text = _render_payload(pressure_directive)
    if pressure_text:
        if is_interview_or_project_turn or intent == "pressure":
            _inject("pressure_directive", "面试官压力指令", pressure_text, score=1.0, source_id="pressure")
        else:
            _skip("pressure_directive", "面试官压力指令", pressure_text, "not_interview_turn", source_id="pressure")

    mem_floor = MEMORY_SIMILARITY_FLOOR if (is_single_question_turn or turn_profile == "general_coaching") else 0.55
    mem_cap = SINGLE_QUESTION_MAX_MEMORIES if is_single_question_turn else 5
    candidates = sorted((m for m in semantic_memories if isinstance(m, Mapping)), key=_memory_score, reverse=True)
    kept_mem = 0
    for idx, mem in enumerate(candidates):
        content = str(mem.get("content") or mem.get("text") or "").strip()
        if not content:
            continue
        score = _memory_score(mem)
        mtype = str(mem.get("mtype") or mem.get("type") or "Memory").strip()
        tier = str(mem.get("tier") or "long_term").strip()
        src_id = str(mem.get("id") or mem.get("memory_id") or f"mem:{idx + 1}")
        label = str(mem.get("label") or f"相关记忆 · {mtype}").strip()
        if score < mem_floor:
            _skip("semantic_memory", label, content, f"below_similarity_threshold:{score:.2f}<{mem_floor:.2f}", source_id=src_id)
        elif kept_mem >= mem_cap:
            _skip("semantic_memory", label, content, f"top_k_memory_cap:{mem_cap}", source_id=src_id)
        else:
            _inject("semantic_memory", label, content, score=round(score, 4), source_id=src_id, extra={"mtype": mtype, "tier": tier})
            kept_mem += 1

    layer1_context_text = "\n\n".join(layer1_sections)
    total_tokens = prefix_cache_tokens + _count_tokens(layer1_context_text, provider=provider, model=model)
    tools_tuple = tuple(str(t).strip() for t in layer2_available_tools if str(t).strip())
    snapshot: dict[str, Any] = {
        "total_tokens": total_tokens,
        "prefix_cache_tokens": prefix_cache_tokens,
        "prefix_sha256": prefix_sha256,
        "turn_profile": turn_profile,
        "layer0_blocks": layer0_blocks,
        "layer1_injected": layer1_injected,
        "layer2_available_tools": list(tools_tuple),
        "layer2_tool_pulls": [dict(p) for p in layer2_tool_pulls if isinstance(p, Mapping)],
        "skipped_blocks": skipped_blocks,
    }
    return PromptAssemblyResult(
        layer0_prefix=layer0_prefix,
        prefix_sha256=prefix_sha256,
        prefix_cache_tokens=prefix_cache_tokens,
        layer1_context_text=layer1_context_text,
        layer1_blocks=tuple(layer1_injected),
        skipped_blocks=tuple(skipped_blocks),
        layer2_available_tools=tools_tuple,
        total_tokens=total_tokens,
        turn_profile=turn_profile,
        snapshot=snapshot,
    )
