"""三级混合意图路由主引擎（规则层 -> 原型向量层 -> Flash 受限解码层，B2）。"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from uuid import uuid4
from app.ai.llm.billing import BudgetPolicyError
from collections.abc import Mapping
import logging
import sys
import time
from typing import Any

from app.ai.harness.routing.spec_loader import (
    CLARIFICATION_CONFIDENCE_FLOOR,
    FLASH_INTENT_ROUTER_SYSTEM,
    FlashIntentClassification,
    HybridRouteDecision,
    parse_prompt_shared,
)
from app.ai.harness.routing.vector_tier import (
    _DOMAIN_CUE_BOOSTS,
    _HESITATION_RE,
    _INTENT_HUMAN_LABELS,
    _UNDERSPECIFIED_RE,
    _WORKFLOW_CONCEPT_CUES,
    _detect_multi_workflow_conflict,
    _format_alt,
    _score_semantic_prototypes,
)
from app.ai.llm.adapter import prompt_messages
from app.ai.llm.billing import BillingScope

logger = logging.getLogger(__name__)

def _pkg():
    return sys.modules[__package__]

async def route_hybrid_intent(
    question: str,
    *,
    explicit_action: str = "explain",
    selected_role: str | None = None,
    workflow_active: bool = False,
    workspace_id: int | None = None,
    billing_scope: BillingScope | None = None,
    flash_llm_config: dict[str, Any] | None = None,
    flash_config_loader: Callable[[], Awaitable[dict[str, Any] | None]] | None = None,
) -> HybridRouteDecision:
    """Execute 3-tier hybrid intent routing:
    Tier 1 (0ms Deterministic Rules) -> Tier 2 (Flash / Calibrated Semantic Classifier) -> Tier 3 (Clarification Gate).
    """
    clean_q = (question or "").strip()

    # Active structured workflows (e.g. mock interview stages) and explicit UI actions
    # always take the 0ms deterministic fast-path and are NEVER hijacked by clarification gates.
    if workflow_active or explicit_action != "explain":
        rule_tag = "active_workflow" if workflow_active else f"explicit_action:{explicit_action}"
        return HybridRouteDecision(
            role=selected_role or "coach",
            action=explicit_action,
            panel_intent=None,
            tier_used="deterministic_rule",
            confidence=1.0,
            needs_clarification=False,
            clarification_options=(),
            matched_rule_id=rule_tag,
            rationale=f"Authoritative caller context ({rule_tag}) honoured at 0ms.",
            alternatives=(),
        )

    # Multi-workflow hesitation check BEFORE single-rule match so "不确定先组卷考试还是先做模拟面试"
    # asks a clarifying question instead of blindly picking whichever regex came first.
    conflicting_workflows = _detect_multi_workflow_conflict(clean_q)
    if conflicting_workflows:
        opts = tuple(_INTENT_HUMAN_LABELS[k] for k in conflicting_workflows[:3])
        return HybridRouteDecision(
            role=selected_role if selected_role not in (None, "coach") else "coach",
            action="explain",
            panel_intent=None,
            tier_used="clarification_gate",
            confidence=0.42,
            needs_clarification=True,
            clarification_options=opts,
            matched_rule_id=None,
            rationale="User explicitly hesitated between multiple distinct product workflows; requesting disambiguation.",
            alternatives=tuple(_format_alt(k, 0.45) for k in conflicting_workflows[:3]),
        )

    # Frontend sends `agent_role="coach"` even when the user did NOT lock a role.
    # Treat `"coach"` as unpinned unless explicitly selected via `/coach`.
    locked_role = selected_role if selected_role not in (None, "coach") else None
    t1 = parse_prompt_shared(clean_q, selected_role=locked_role)
    if t1.get("manual_role") == "coach":
        locked_role = "coach"

    if t1["kind"] == "select":
        return HybridRouteDecision(
            role=t1["role"],
            action="explain",
            panel_intent=t1["intent"],
            tier_used="deterministic_rule",
            confidence=1.0,
            needs_clarification=False,
            clarification_options=(),
            matched_rule_id=f"slash_select:{t1['role']}",
            rationale="Explicit slash role command.",
            alternatives=(),
        )

    if t1["rule_id"] is not None or t1["action"] != "explain":
        return HybridRouteDecision(
            role=locked_role or t1["role"],
            action=t1["action"],
            panel_intent=t1["intent"],
            tier_used="deterministic_rule",
            confidence=1.0,
            needs_clarification=False,
            clarification_options=(),
            matched_rule_id=t1["rule_id"] or f"teaching_action:{t1['action']}",
            rationale=f"Matched shared deterministic rule ({t1['rule_id'] or t1['action']}).",
            alternatives=(),
        )

    # Pronoun-only / targetless utterances trigger Tier 3 Clarification Gate
    if _UNDERSPECIFIED_RE.match(clean_q):
        return HybridRouteDecision(
            role=locked_role or "coach",
            action="explain",
            panel_intent=None,
            tier_used="clarification_gate",
            confidence=0.25,
            needs_clarification=True,
            clarification_options=(
                "核心技术概念与机制精讲（Concept Coaching）",
                "作答逻辑挑刺与点评（Critique）",
                "多轮追问模拟面试（Mock Interview）",
            ),
            matched_rule_id=None,
            rationale="Utterance is pronoun-only / underspecified without an actionable subject or target workflow.",
            alternatives=(
                _format_alt(("coach", "explain", None), 0.25),
                _format_alt(("coach", "critique", None), 0.22),
            ),
        )

    # Pre-score local semantic prototypes (0.2ms) to detect gray-zone workflow/role utterances
    ranked = _score_semantic_prototypes(clean_q)
    top_proto_score = ranked[0][1] if ranked else 0.0

    # Resolve Flash config lazily ONLY when explicitly supplied OR utterance is in the colloquial gray zone
    effective_flash_cfg = flash_llm_config
    if effective_flash_cfg is None and flash_config_loader is not None and 0.28 <= top_proto_score < 0.78:
        try:
            effective_flash_cfg = await flash_config_loader()
        except BudgetPolicyError as exc:
            if getattr(exc, "code", "") == "RECOVERY_QUARANTINED":
                raise
            logger.warning("intent_router flash_config_loader budget error (%s)", exc.code)
        except Exception as exc:
            logger.warning("intent_router flash_config_loader failed (%s)", type(exc).__name__)

    # Tier 2a: Live Flash Structured Classifier (strictly bounded <= 2.8s & <= 120 tokens)
    if (
        effective_flash_cfg
        and effective_flash_cfg.get("api_key")
        and effective_flash_cfg.get("base_url")
        and effective_flash_cfg.get("model")
    ):
        effective_scope = billing_scope
        if effective_scope is None and workspace_id is not None:
            effective_scope = BillingScope(workspace_id, f"intent_router:{uuid4().hex[:12]}")
        try:
            adapter = _pkg().AgentAdapter()
            structured = await asyncio.wait_for(
                adapter.complete_structured(
                    prompt_messages(FLASH_INTENT_ROUTER_SYSTEM, clean_q[:600]),
                    FlashIntentClassification,
                    cfg={**effective_flash_cfg, "output_limit": 120},
                    repair_shots=0,
                    timeout=2.8,
                    stream=False,
                    billing_scope=effective_scope,
                    prompt_bundle="study_chat.intent_router",
                ),
                timeout=3.2,
            )
            if structured.ok and structured.parsed is not None:
                parsed: FlashIntentClassification = structured.parsed
                cand_key = (parsed.role, parsed.action, parsed.panel_intent)
                if parsed.is_ambiguous or parsed.confidence < CLARIFICATION_CONFIDENCE_FLOOR:
                    try:
                        from app.ai.telemetry.diagnostics import record_diagnostic
                        from app.models.system_diagnostic import SystemDiagnostic

                        await record_diagnostic(
                            category=SystemDiagnostic.CATEGORY_ROUTING_LOW_CONF,
                            outcome=SystemDiagnostic.OUTCOME_FAILED,
                            severity="info",
                            workspace_id=workspace_id,
                            error_code="ROUTING_CLARIFICATION_GATE",
                            model=effective_flash_cfg.get("model"),
                            summary={
                                "tier_used": "clarification_gate",
                                "source": "flash_classifier",
                                "confidence": round(parsed.confidence, 4),
                                "is_ambiguous": bool(parsed.is_ambiguous),
                                "candidate": f"{parsed.role}:{parsed.action}",
                            },
                            repro_payload={
                                "input": {"query": clean_q[:400], "locked_role": locked_role},
                                "context": {"rationale": parsed.rationale},
                            },
                        )
                    except Exception:
                        pass
                    return HybridRouteDecision(
                        role=locked_role or "coach",
                        action="explain",
                        panel_intent=None,
                        tier_used="clarification_gate",
                        confidence=round(parsed.confidence, 4),
                        needs_clarification=True,
                        clarification_options=(
                            _INTENT_HUMAN_LABELS.get(cand_key, f"{parsed.role}:{parsed.action}"),
                            "核心技术概念与机制精讲（Concept Coaching）",
                        ),
                        matched_rule_id=None,
                        rationale=parsed.rationale,
                        alternatives=(_format_alt(cand_key, parsed.confidence),),
                    )
                return HybridRouteDecision(
                    role=locked_role or parsed.role,
                    action=parsed.action,
                    panel_intent=parsed.panel_intent,
                    tier_used="flash_classifier",
                    confidence=round(parsed.confidence, 4),
                    needs_clarification=False,
                    clarification_options=(),
                    matched_rule_id=None,
                    rationale=parsed.rationale,
                    alternatives=tuple(_format_alt(k, sc) for k, sc in ranked[:2]),
                )
        except BudgetPolicyError as exc:
            if getattr(exc, "code", "") == "RECOVERY_QUARANTINED":
                raise
            logger.warning("intent_router flash_classifier degraded on budget policy (%s)", exc.code)
        except Exception as exc:
            logger.warning("intent_router flash_classifier degraded to prototype (%s)", type(exc).__name__)

    # Tier 2b: Calibrated Hybrid Semantic Prototype Scorer (offline / Flash-unavailable fallback)
    if ranked and ranked[0][1] >= CLARIFICATION_CONFIDENCE_FLOOR:
        best_key, best_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        if second_score >= CLARIFICATION_CONFIDENCE_FLOOR and (best_score - second_score) < 0.04:
            k2 = ranked[1][0]
            try:
                from app.ai.telemetry.diagnostics import record_diagnostic
                from app.models.system_diagnostic import SystemDiagnostic

                await record_diagnostic(
                    category=SystemDiagnostic.CATEGORY_ROUTING_LOW_CONF,
                    outcome=SystemDiagnostic.OUTCOME_FAILED,
                    severity="info",
                    workspace_id=workspace_id,
                    error_code="ROUTING_PROTOTYPE_TIE",
                    summary={
                        "tier_used": "clarification_gate",
                        "source": "semantic_prototype",
                        "confidence": round(best_score, 4),
                        "top2_gap": round(best_score - second_score, 4),
                    },
                    repro_payload={
                        "input": {"query": clean_q[:400], "locked_role": locked_role},
                        "context": {"candidates": [f"{best_key[0]}:{best_key[1]}", f"{k2[0]}:{k2[1]}"]},
                    },
                )
            except Exception:
                pass
            return HybridRouteDecision(
                role=locked_role or "coach",
                action="explain",
                panel_intent=None,
                tier_used="clarification_gate",
                confidence=round(best_score, 4),
                needs_clarification=True,
                clarification_options=(
                    _INTENT_HUMAN_LABELS.get(best_key, f"{best_key[0]}:{best_key[1]}"),
                    _INTENT_HUMAN_LABELS.get(k2, f"{k2[0]}:{k2[1]}"),
                ),
                matched_rule_id=None,
                rationale="Top-2 colloquial workflow intents have near-identical confidence; asking user to clarify.",
                alternatives=tuple(_format_alt(k, sc) for k, sc in ranked[:3]),
            )
        return HybridRouteDecision(
            role=locked_role or best_key[0],
            action=best_key[1],
            panel_intent=best_key[2],
            tier_used="semantic_prototype",
            confidence=round(best_score, 4),
            needs_clarification=False,
            clarification_options=(),
            matched_rule_id=None,
            rationale=f"Classified colloquial long-tail intent via calibrated semantic prototype ({best_key[0]}:{best_key[1]}).",
            alternatives=tuple(_format_alt(k, sc) for k, sc in ranked[1:3]),
        )

    # Default clean conceptual explanation (`coach:explain`)
    return HybridRouteDecision(
        role=selected_role or "coach",
        action="explain",
        panel_intent=None,
        tier_used="deterministic_rule",
        confidence=0.85,
        needs_clarification=False,
        clarification_options=(),
        matched_rule_id="default_concept_explain",
        rationale="Direct conceptual or technical question routed to default coach explanation.",
        alternatives=tuple(_format_alt(k, sc) for k, sc in ranked[:2] if sc >= 0.20),
    )


def align_decision_with_effective_turn(
    decision: HybridRouteDecision,
    *,
    effective_role: str,
    effective_action: str,
) -> HybridRouteDecision:
    """Ensure persisted `DecisionRecord` reflects post-continuation effective `(role, action)`."""
    if decision.role == effective_role and decision.action == effective_action:
        return decision
    return replace(decision, role=effective_role, action=effective_action)

