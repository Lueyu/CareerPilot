"""伴学回合模型配置解析与尝试子时限计算（从 prompt_composer 拆出）。"""
from __future__ import annotations

import asyncio
import time


def attempt_deadline(remaining: float, max_calls: int, settings) -> float:
    """Bound one attempt so a stalled first call cannot consume the retry budget.

    With two chances, the first attempt is also capped at half of what is left,
    leaving at least a minimal window for the alternate tier when the overall
    deadline itself is short.
    """
    cap = float(settings.study_attempt_timeout_seconds)
    if max_calls > 1:
        cap = min(cap, max(5.0, remaining / 2))
    return min(remaining, cap)


async def resolve_turn_llm_config(pkg, turn, deadline: float):
    """Resolve active LLM config honoring optional per-turn `model_id` from multi-model registry."""
    coach = turn.get("coach") if isinstance(turn.get("coach"), dict) else {}
    row = turn.get("row")
    row_ctx = getattr(row, "context", None) if row is not None else None
    raw_override = coach.get("model_id") or (row_ctx.get("active_model_id") if isinstance(row_ctx, dict) else None)
    override_id = raw_override.strip() if isinstance(raw_override, str) and raw_override.strip() else None
    trace = coach.get("trace") if isinstance(coach.get("trace"), dict) else None

    if override_id:
        override_short = override_id.split("::", 1)[1] if "::" in override_id else override_id
        try:
            from app.ai.llm.model_registry import get_llm_registry, resolve_effective_llm_config

            ws_id = getattr(row, "workspace_id", None)
            resolved = await asyncio.wait_for(
                resolve_effective_llm_config(ws_id, slot="primary", override_model_id=override_id),
                max(0, deadline - time.monotonic()),
            )
            has_creds = isinstance(resolved, dict) and bool(resolved.get("api_key")) and bool(resolved.get("model"))
            if has_creds:
                res_mid = resolved.get("model_id")
                if res_mid is not None:
                    matched_override = res_mid == override_id or (
                        "::" not in override_id and resolved.get("model") == override_short
                    )
                else:
                    matched_override = resolved.get("model") in (override_id, override_short)
            else:
                matched_override = False

            if matched_override:
                default_id: str | None = None
                try:
                    reg_scope = ws_id if resolved.get("source") == "byok" else None
                    reg = await asyncio.wait_for(
                        get_llm_registry(workspace_id=reg_scope),
                        max(0, deadline - time.monotonic()),
                    )
                    if isinstance(reg, dict) and reg.get("default_model_id"):
                        default_id = str(reg["default_model_id"]).strip() or None
                except Exception:
                    default_id = None

                is_same_as_default = bool(
                    default_id
                    and (
                        override_id == default_id
                        or ("::" in default_id and default_id.split("::", 1)[1] == override_id)
                    )
                )
                override_applied = (not is_same_as_default) or bool(coach.get("force_model_override"))
                out = {**resolved, "override_applied": override_applied}
                if trace is not None and override_applied:
                    trace["model_override_applied"] = resolved.get("model_id") or resolved.get("model")
                return out

            if trace is not None:
                trace["model_override_fallback"] = {
                    "requested": override_id,
                    "resolved_model": resolved.get("model") if isinstance(resolved, dict) else None,
                    "reason": "unresolvable_or_missing_key",
                }
            if has_creds:
                return {**resolved, "override_applied": False}
        except Exception as exc:
            if trace is not None:
                trace["model_override_fallback"] = {
                    "requested": override_id,
                    "resolved_model": None,
                    "reason": f"error:{type(exc).__name__}",
                }
    return await asyncio.wait_for(pkg.get_llm_config(), max(0, deadline - time.monotonic()))
