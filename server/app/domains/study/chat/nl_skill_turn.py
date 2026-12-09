"""Turn-loading and live-routing integration helpers for 3-tier NL Skill Triggering."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.ai.llm.billing import BillingScope
from app.domains.study.builtin_skills import resolve_skills_primary_route
from app.domains.study.chat.nl_context_resolver import FastSkillRouteDecision
from app.domains.study.skill_trigger import SkillTriggerDecision, resolve_nl_skill_trigger


async def build_default_flash_config_loader() -> dict[str, Any] | None:
    """Resolve production flash LLM config for Tier-3 skill triggering (fail-open to None)."""
    try:
        from app.ai.llm.adapter import get_llm_config
        from app.domains.study.routing_policy import profile

        base = await get_llm_config()
        if not isinstance(base, dict):
            return None
        flash = profile(base, "flash")
        return flash if isinstance(flash, dict) else base
    except Exception:
        return None


def _activate_triggered_skill(
    coach: dict[str, Any],
    decision: SkillTriggerDecision,
) -> tuple[list[str], FastSkillRouteDecision, bool]:
    assert decision.skill_id is not None
    new_ids = [decision.skill_id]
    coach["active_skills"] = list(new_ids)
    coach["active_skill"] = decision.skill_id
    role, action, panel_intent = resolve_skills_primary_route(new_ids)
    new_fast = FastSkillRouteDecision(
        tier_used=decision.tier_used,
        route_mode=decision.route_mode,
        cache_hit=decision.cache_hit,
        confidence=decision.confidence,
        role=role or "coach",
        action=action or "explain",
        panel_intent=panel_intent,
        matched_rule_id=f"nl_skill:{decision.skill_id}:{decision.matched_rule_id or decision.tier_used}",
    )
    return new_ids, new_fast, (decision.skill_id == "grill")


async def apply_nl_skill_trigger_for_turn(
    *,
    coach: dict[str, Any],
    trace: dict[str, Any],
    question: str,
    reply_action: str,
    active_skill_ids: list[str],
    fast_skill_decision: FastSkillRouteDecision | None,
    explicit_grill_invoked: bool,
    workspace_id: int | None = None,
    allow_live_llm: bool = False,
    flash_config_loader: Callable[[], Awaitable[dict[str, Any] | None]] | None = None,
    adapter_factory: Callable[[], Any] | None = None,
) -> tuple[list[str], FastSkillRouteDecision | None, bool]:
    """Apply NL skill trigger when no explicit `/skill`, active workflow, or persisted grill holds the turn.

    In `_load_turn` (`allow_live_llm=False`), runs strictly read-only Tier-1 regex + Tier-2 local ONNX vector.
    Gray-zone utterances are upgraded in `_resolve_turn_hybrid_routing` via `upgrade_turn_nl_skill_trigger`.
    """
    if active_skill_ids or fast_skill_decision is not None or coach.get("workflow") or reply_action != "explain":
        return active_skill_ids, fast_skill_decision, explicit_grill_invoked

    loader = flash_config_loader if allow_live_llm else None
    if allow_live_llm and loader is None:
        loader = build_default_flash_config_loader
    decision = await resolve_nl_skill_trigger(
        question,
        workspace_id=workspace_id,
        flash_config_loader=loader,
        adapter_factory=adapter_factory,
    )
    trace["nl_skill_trigger"] = decision.to_trace()
    if not decision.skill_id:
        return active_skill_ids, fast_skill_decision, explicit_grill_invoked

    new_ids, new_fast, is_grill = _activate_triggered_skill(coach, decision)
    return new_ids, new_fast, (explicit_grill_invoked or is_grill)


async def upgrade_turn_nl_skill_trigger(
    turn: dict[str, Any],
    trace: dict[str, Any],
    *,
    workspace_id: int | None,
    billing_scope: BillingScope | None,
    flash_config_loader: Callable[[], Awaitable[dict[str, Any] | None]],
    adapter_factory: Callable[[], Any] | None = None,
) -> SkillTriggerDecision | None:
    """Run Tier-3 live Flash LLM skill classification for gray-zone turns during `_resolve_turn_hybrid_routing`."""
    if turn.get("active_skills") or (turn.get("coach") or {}).get("workflow"):
        return None
    prior_meta = trace.get("nl_skill_trigger")
    if not isinstance(prior_meta, dict) or prior_meta.get("tier_used") != "vector_gray_no_llm":
        return None
    decision = await resolve_nl_skill_trigger(
        str(turn.get("question") or ""),
        workspace_id=workspace_id,
        billing_scope=billing_scope,
        flash_config_loader=flash_config_loader,
        enable_vector_tier=False,
        adapter_factory=adapter_factory,
    )
    tr = decision.to_trace()
    if tr["top_vector_skill"] is None and prior_meta.get("top_vector_skill") is not None:
        tr["top_vector_skill"] = prior_meta.get("top_vector_skill")
        tr["top_vector_score"] = prior_meta.get("top_vector_score")
        tr["second_vector_score"] = prior_meta.get("second_vector_score")
    trace["nl_skill_trigger"] = tr
    if decision.skill_id:
        coach = turn["coach"]
        new_ids, new_fast, _is_grill = _activate_triggered_skill(coach, decision)
        turn["active_skills"] = new_ids
        if turn.get("action") == "explain" and new_fast.action != "explain":
            turn["action"] = new_fast.action
        if not coach.get("agent_role") or coach.get("agent_role") == "coach":
            turn["effective_agent_role"] = new_fast.role
    return decision


__all__ = [
    "apply_nl_skill_trigger_for_turn",
    "build_default_flash_config_loader",
    "upgrade_turn_nl_skill_trigger",
]
