"""三级混合意图路由器与前后端共享路由规格引擎（Wave 3 B2 / Wave 7 B10）。"""
from app.ai.harness.routing.router import (
    ROUTE_CACHE_MAX_ENTRIES,
    ROUTE_CACHE_TTL_SECONDS,
    RouteDecisionCache,
    align_decision_with_effective_turn,
    clear_route_decision_cache,
    format_router_tail_hint,
    route_hybrid_intent,
)
from app.ai.harness.routing.spec_loader import (
    CLARIFICATION_CONFIDENCE_FLOOR,
    FLASH_INTENT_ROUTER_SYSTEM,
    INTENT_ROUTER_VERSION,
    SHARED_SPEC_PATH,
    FlashIntentClassification,
    HybridRouteDecision,
    RouteMode,
    RouteTier,
    load_shared_intent_spec,
    parse_prompt_shared,
    teaching_action_shared,
)
from app.ai.harness.routing.telemetry_sink import (
    record_routing_decision,
    record_routing_decision_isolated,
)
from app.ai.harness.routing.vector_tier import _SEMANTIC_PROTOTYPES
from app.ai.llm.adapter import AgentAdapter

__all__ = [
    "AgentAdapter",
    "CLARIFICATION_CONFIDENCE_FLOOR",
    "FLASH_INTENT_ROUTER_SYSTEM",
    "FlashIntentClassification",
    "HybridRouteDecision",
    "INTENT_ROUTER_VERSION",
    "ROUTE_CACHE_MAX_ENTRIES",
    "ROUTE_CACHE_TTL_SECONDS",
    "RouteDecisionCache",
    "RouteMode",
    "RouteTier",
    "SHARED_SPEC_PATH",
    "_SEMANTIC_PROTOTYPES",
    "align_decision_with_effective_turn",
    "clear_route_decision_cache",
    "format_router_tail_hint",
    "load_shared_intent_spec",
    "parse_prompt_shared",
    "record_routing_decision",
    "record_routing_decision_isolated",
    "route_hybrid_intent",
    "teaching_action_shared",
]
