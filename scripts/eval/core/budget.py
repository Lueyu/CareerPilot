"""Hard CNY budget circuit breaker and token-only pricing ledger."""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
from typing import Any

# Hard tier / profile ceilings (CNY)
SMOKE_BUDGET_CAP_CNY = 5.0
QUICK_BUDGET_CAP_CNY = 10.0
HARNESS_BUDGET_CAP_CNY = 35.0
UI_BUDGET_CAP_CNY = 25.0
SECURITY_BUDGET_CAP_CNY = 30.0
E2E_BUDGET_CAP_CNY = 25.0
AI_QUALITY_BUDGET_CAP_CNY = 80.0
PERSONA_SIM_BUDGET_CAP_CNY = 120.0
FULL_PROFILE_BUDGET_CAP_CNY = 200.0
FULL_BUDGET_CAP_CNY = 300.0
RECHECK_BUDGET_CAP_CNY = 15.0

# CNY per 1M tokens (input, output, cached_input) synced with server/app/ai/llm/presets.py
EVAL_MODEL_PRICING_CNY_PER_M: dict[str, tuple[float, float, float]] = {
    "deepseek-v4-flash": (0.8, 3.2, 0.2),
    "deepseek-chat": (2.0, 8.0, 0.5),
    "deepseek-reasoner": (4.0, 16.0, 1.0),
    "kimi-k3.1-pro": (4.0, 16.0, 1.0),
    "qwen4-max": (2.4, 9.6, 0.6),
    "qwen-max": (2.4, 9.6, 0.6),
    "qwen-plus": (0.8, 2.0, 0.2),
    "qwen3.8-flash": (0.3, 0.9, 0.1),
    "qwen-turbo": (0.3, 0.6, 0.1),
    "glm-5.4": (3.0, 12.0, 0.8),
    "glm-4.5": (3.0, 12.0, 0.8),
    "glm-4.5-air": (0.8, 2.0, 0.2),
    "gemini-4-neon": (2.5, 10.0, 0.6),
    "gemini-2.5-flash": (1.1, 4.4, 0.3),
    "gemini-2.5-pro": (9.0, 36.0, 2.2),
}

# Conservative non-zero fallback if an uncataloged model alias is used
FALLBACK_PRICING_CNY_PER_M: tuple[float, float, float] = (3.0, 12.0, 0.8)


class BudgetExceededError(RuntimeError):
    """Raised when pre-flight or post-call spend reaches or exceeds budget_cap_cny."""

    def __init__(self, spent_cny: float, cap_cny: float, context: str = "") -> None:
        self.spent_cny = round(float(spent_cny), 6)
        self.cap_cny = round(float(cap_cny), 6)
        msg = f"Eval budget circuit breaker triggered: spent ¥{self.spent_cny:.4f} >= cap ¥{self.cap_cny:.2f}"
        if context:
            msg += f" ({context})"
        super().__init__(msg)


def resolve_tier_budget_cap(
    tier: str,
    requested_cap: float | None = None,
    *,
    allow_cap_override: bool = False,
    profile: str | None = None,
) -> float:
    """Resolve hard budget cap; downward overrides allowed, upward requires `--allow-cap-override`."""
    tier_defaults = {
        "smoke": SMOKE_BUDGET_CAP_CNY,
        "full": FULL_BUDGET_CAP_CNY,
        "recheck": RECHECK_BUDGET_CAP_CNY,
    }
    profile_defaults = {
        "quick": QUICK_BUDGET_CAP_CNY,
        "harness": HARNESS_BUDGET_CAP_CNY,
        "ui": UI_BUDGET_CAP_CNY,
        "security": SECURITY_BUDGET_CAP_CNY,
        "e2e": E2E_BUDGET_CAP_CNY,
        "ai-quality": AI_QUALITY_BUDGET_CAP_CNY,
        "persona-sim": PERSONA_SIM_BUDGET_CAP_CNY,
        "full": FULL_PROFILE_BUDGET_CAP_CNY,
    }
    p_key = (profile or "").strip().lower()
    ceiling = profile_defaults[p_key] if p_key in profile_defaults else tier_defaults.get(tier, FULL_BUDGET_CAP_CNY)
    if requested_cap is None:
        return ceiling
    val = max(0.01, float(requested_cap))
    if val > ceiling and not allow_cap_override:
        return ceiling
    return round(val, 4)


def lookup_model_pricing(model_id: str | None) -> tuple[float, float, float]:
    norm = (model_id or "").strip().lower()
    if norm in EVAL_MODEL_PRICING_CNY_PER_M:
        return EVAL_MODEL_PRICING_CNY_PER_M[norm]
    for key, rates in EVAL_MODEL_PRICING_CNY_PER_M.items():
        if key in norm or norm in key:
            return rates
    return FALLBACK_PRICING_CNY_PER_M


def compute_cost_cny(
    model_id: str | None,
    *,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cached_tokens: int = 0,
    charged_nano_cny: int | float | None = None,
) -> float:
    """Return authoritative CNY spend; falls back to Eval pricing table when backend is in token_only."""
    if charged_nano_cny is not None:
        try:
            nano = float(charged_nano_cny)
            if nano > 0:
                return round(nano / 1_000_000_000.0, 6)
        except (TypeError, ValueError):
            pass

    in_rate, out_rate, cache_rate = lookup_model_pricing(model_id)
    p_tok = max(0, int(prompt_tokens or 0))
    c_tok = max(0, int(completion_tokens or 0))
    cached = max(0, min(p_tok, int(cached_tokens or 0)))
    uncached_in = p_tok - cached
    cost = (uncached_in * in_rate + cached * cache_rate + c_tok * out_rate) / 1_000_000.0
    return round(max(0.0, cost), 6)


@dataclass
class BudgetTracker:
    budget_cap_cny: float
    tier: str = "smoke"
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    spent_cny: float = 0.0
    by_category: dict[str, float] = field(
        default_factory=lambda: {"target_llm": 0.0, "l2_simulator": 0.0, "stage_b_judge": 0.0}
    )
    by_model: dict[str, float] = field(default_factory=dict)
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    call_count: int = 0

    def preflight_check(self, context: str = "") -> None:
        with self._lock:
            if self.spent_cny >= self.budget_cap_cny:
                raise BudgetExceededError(self.spent_cny, self.budget_cap_cny, context=context)

    def record_usage(
        self,
        *,
        category: str,
        model_id: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cached_tokens: int = 0,
        charged_nano_cny: int | float | None = None,
        explicit_cny: float | None = None,
        check_cap: bool = True,
    ) -> float:
        cost = (
            round(max(0.0, float(explicit_cny)), 6)
            if explicit_cny is not None and explicit_cny > 0
            else compute_cost_cny(
                model_id,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cached_tokens=cached_tokens,
                charged_nano_cny=charged_nano_cny,
            )
        )
        with self._lock:
            self.spent_cny = round(self.spent_cny + cost, 6)
            self.by_category[category] = round(self.by_category.get(category, 0.0) + cost, 6)
            self.by_model[model_id] = round(self.by_model.get(model_id, 0.0) + cost, 6)
            self.total_prompt_tokens += max(0, int(prompt_tokens or 0))
            self.total_completion_tokens += max(0, int(completion_tokens or 0))
            self.call_count += 1
            if check_cap and self.spent_cny >= self.budget_cap_cny:
                raise BudgetExceededError(self.spent_cny, self.budget_cap_cny, context=f"{category}:{model_id}")
        return cost

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "tier": self.tier,
                "budget_cap_cny": self.budget_cap_cny,
                "spent_cny": round(self.spent_cny, 6),
                "remaining_cny": round(max(0.0, self.budget_cap_cny - self.spent_cny), 6),
                "by_category": dict(self.by_category),
                "by_model": dict(self.by_model),
                "total_prompt_tokens": self.total_prompt_tokens,
                "total_completion_tokens": self.total_completion_tokens,
                "call_count": self.call_count,
            }
