"""Workspace & session-scoped lightweight LLM runtime parameters (thinking mode & output token budget)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import StudySession, Workspace

VALID_THINKING_MODES: frozenset[str] = frozenset({"auto", "enabled", "disabled"})
OUTPUT_BUDGET_PRESETS: dict[str, int] = {
    "concise": 2048,
    "standard": 4096,
    "detailed": 12000,
}
MIN_OUTPUT_TOKENS = 512
MAX_RUNTIME_OUTPUT_TOKENS = 32000


def _server_hard_cap(server_budget: int | None = None) -> int:
    raw = server_budget if isinstance(server_budget, int) and server_budget > 0 else get_settings().study_output_budget
    return max(MIN_OUTPUT_TOKENS, min(int(raw or 8192), MAX_RUNTIME_OUTPUT_TOKENS))


def _normalize_runtime_dict(raw: Any, *, server_budget: int | None = None) -> dict[str, Any]:
    cap = _server_hard_cap(server_budget)
    data = raw if isinstance(raw, dict) else {}
    thinking = str(data.get("thinking_mode") or "auto").strip().lower()
    if thinking not in VALID_THINKING_MODES:
        thinking = "auto"
    preset = str(data.get("output_budget_preset") or "standard").strip().lower()
    if preset not in OUTPUT_BUDGET_PRESETS and preset != "custom":
        preset = "standard"
    explicit = data.get("max_output_tokens")
    if isinstance(explicit, int) and not isinstance(explicit, bool) and explicit >= MIN_OUTPUT_TOKENS:
        effective_tokens = min(explicit, cap)
    else:
        effective_tokens = min(OUTPUT_BUDGET_PRESETS.get(preset, 4096), cap)
        explicit = None
    return {
        "thinking_mode": thinking,
        "output_budget_preset": preset,
        "max_output_tokens": explicit,
        "effective_max_output_tokens": effective_tokens,
        "server_hard_cap": cap,
    }


def get_llm_runtime_config(
    ws: Workspace | None,
    study_session: StudySession | None = None,
    *,
    server_budget: int | None = None,
) -> dict[str, Any]:
    ws_prefs = (getattr(ws, "preferences", None) or {}) if ws is not None else {}
    ws_raw = ws_prefs.get("llm_runtime") if isinstance(ws_prefs, dict) else None
    sess_ctx = (getattr(study_session, "context", None) or {}) if study_session is not None else {}
    sess_raw = sess_ctx.get("llm_runtime") if isinstance(sess_ctx, dict) else None
    merged = {
        **(ws_raw if isinstance(ws_raw, dict) else {}),
        **(sess_raw if isinstance(sess_raw, dict) else {}),
    }
    out = _normalize_runtime_dict(merged, server_budget=server_budget)
    out["scope"] = "session" if isinstance(sess_raw, dict) and sess_raw else "workspace"
    return out


def resolve_effective_turn_runtime(
    ws_prefs: dict[str, Any] | None,
    session_ctx: dict[str, Any] | None,
    *,
    server_budget: int,
) -> dict[str, Any]:
    ws_raw = (ws_prefs or {}).get("llm_runtime") if isinstance(ws_prefs, dict) else None
    sess_raw = (session_ctx or {}).get("llm_runtime") if isinstance(session_ctx, dict) else None
    if not isinstance(ws_raw, dict) and not isinstance(sess_raw, dict):
        return {
            "override_active": False,
            "thinking_mode": "auto",
            "output_budget_preset": "standard",
            "effective_max_output_tokens": max(0, min(server_budget, 32000)),
        }
    merged = {
        **(ws_raw if isinstance(ws_raw, dict) else {}),
        **(sess_raw if isinstance(sess_raw, dict) else {}),
    }
    norm = _normalize_runtime_dict(merged, server_budget=server_budget)
    return {
        **norm,
        "override_active": True,
    }


async def update_llm_runtime_config(
    session: AsyncSession,
    ws: Workspace,
    *,
    thinking_mode: str | None = None,
    output_budget_preset: str | None = None,
    max_output_tokens: int | None = None,
    study_session: StudySession | None = None,
    scope: str = "workspace",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Update workspace or session runtime token/thinking settings. Returns (before, after)."""
    cap = _server_hard_cap()
    target_is_session = scope == "session" and study_session is not None
    if target_is_session:
        before = _normalize_runtime_dict((study_session.context or {}).get("llm_runtime"), server_budget=cap)
        cur = dict((study_session.context or {}).get("llm_runtime") or {})
    else:
        before = _normalize_runtime_dict((ws.preferences or {}).get("llm_runtime"), server_budget=cap)
        cur = dict((ws.preferences or {}).get("llm_runtime") or {})

    if thinking_mode is not None:
        t_clean = thinking_mode.strip().lower()
        if t_clean not in VALID_THINKING_MODES:
            raise ValueError(f"thinking_mode 仅支持 {', '.join(sorted(VALID_THINKING_MODES))}。")
        cur["thinking_mode"] = t_clean

    if output_budget_preset is not None:
        p_clean = output_budget_preset.strip().lower()
        if p_clean not in OUTPUT_BUDGET_PRESETS:
            raise ValueError(f"output_budget_preset 仅支持 {', '.join(OUTPUT_BUDGET_PRESETS.keys())}。")
        cur["output_budget_preset"] = p_clean
        cur["max_output_tokens"] = None

    if max_output_tokens is not None:
        if max_output_tokens < MIN_OUTPUT_TOKENS or max_output_tokens > cap:
            raise ValueError(f"max_output_tokens 须在 {MIN_OUTPUT_TOKENS} 到 {cap} 之间。")
        cur["max_output_tokens"] = int(max_output_tokens)
        cur["output_budget_preset"] = "custom"

    if target_is_session:
        assert study_session is not None
        study_session.context = {**(study_session.context or {}), "llm_runtime": cur}
    else:
        ws.preferences = {**(ws.preferences or {}), "llm_runtime": cur}
    await session.flush()
    after = _normalize_runtime_dict(cur, server_budget=cap)
    after["scope"] = "session" if target_is_session else "workspace"
    before["scope"] = after["scope"]
    return before, after
