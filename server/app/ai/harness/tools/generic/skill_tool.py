"""Generic progressive skill disclosure tool (`load_skill`) backed by SkillIndexRegistry + Pack + Workspace overlays."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.contracts.specs import LEGACY_SKILL_ALIAS_DEFAULTS, SkillIndexEntry
from app.ai.harness.tools.generic.errors import resolve_harness_registry, teaching_error
from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs

WorkspaceSkillResolver = Callable[
    [AsyncSession | None, int, str, str | None],
    Awaitable[tuple[SkillIndexEntry, str] | None],
]
WorkspaceSkillLister = Callable[
    [AsyncSession | None, int, str | None],
    Awaitable[tuple[SkillIndexEntry, ...]],
]

_WS_SKILL_RESOLVER: WorkspaceSkillResolver | None = None
_WS_SKILL_LISTER: WorkspaceSkillLister | None = None


def register_workspace_skill_overlay(
    resolver: WorkspaceSkillResolver,
    lister: WorkspaceSkillLister,
) -> None:
    """Register workspace-scoped authored skill/pack overlay hooks without importing domains."""
    global _WS_SKILL_RESOLVER, _WS_SKILL_LISTER
    _WS_SKILL_RESOLVER = resolver
    _WS_SKILL_LISTER = lister


class LoadSkillArgs(StrictToolArgs):
    name: str = Field(
        min_length=1,
        max_length=64,
        description="Skill name or /command (e.g. grill, exam, mianjing, review, plan, or active pack skills like /case, /sysdesign).",
    )


def _format_skill_result(
    entry: SkillIndexEntry,
    content: str,
    *,
    aliased_from: str | None = None,
    recommended_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "ok": True,
        "status": "ok",
        "name": entry.name,
        "title": entry.title,
        "command": entry.command,
        "description": entry.description,
        "tags": list(entry.tags),
        "pack_id": entry.pack_id,
        "content": content,
    }
    if aliased_from is not None:
        out["aliased_from"] = aliased_from
        out["recommended_params"] = dict(recommended_params or {})
    return out


async def load_skill_tool(
    session: AsyncSession | None,
    ctx: AgentToolContext,
    args: LoadSkillArgs,
) -> dict[str, Any]:
    reg = resolve_harness_registry()
    clean = args.name.strip().lstrip("/").lower()
    packs_reg = getattr(reg, "packs", None)

    if _WS_SKILL_RESOLVER is not None and ctx.workspace_id:
        ws_hit = await _WS_SKILL_RESOLVER(session, ctx.workspace_id, clean, ctx.pack_id)
        if ws_hit is not None:
            return _format_skill_result(ws_hit[0], ws_hit[1])

    entry = reg.skills.resolve_for_pack(clean, pack_id=ctx.pack_id, pack_registry=packs_reg)
    aliased_from: str | None = None
    recommended_params: dict[str, Any] = {}

    if entry is None and clean in LEGACY_SKILL_ALIAS_DEFAULTS:
        alias_cfg = LEGACY_SKILL_ALIAS_DEFAULTS[clean]
        target = str(alias_cfg.get("target") or "").strip().lower()
        fallback = str(alias_cfg.get("fallback") or "").strip().lower()
        if _WS_SKILL_RESOLVER is not None and ctx.workspace_id:
            ws_target = await _WS_SKILL_RESOLVER(session, ctx.workspace_id, target, ctx.pack_id)
            if ws_target is None and fallback:
                ws_target = await _WS_SKILL_RESOLVER(session, ctx.workspace_id, fallback, ctx.pack_id)
            if ws_target is not None:
                return _format_skill_result(
                    ws_target[0],
                    ws_target[1],
                    aliased_from=clean,
                    recommended_params=dict(alias_cfg.get("params") or {}),
                )
        entry = reg.skills.resolve_for_pack(target, pack_id=ctx.pack_id, pack_registry=packs_reg)
        if entry is None and fallback:
            entry = reg.skills.resolve_for_pack(fallback, pack_id=ctx.pack_id, pack_registry=packs_reg)
        if entry is not None:
            aliased_from = clean
            recommended_params = dict(alias_cfg.get("params") or {})

    if entry is None:
        merged = reg.skills.merged_entries(pack_id=ctx.pack_id, pack_registry=packs_reg)
        available = [e.name for e in merged] or list(reg.skills.names())
        if _WS_SKILL_LISTER is not None and ctx.workspace_id:
            ws_entries = await _WS_SKILL_LISTER(session, ctx.workspace_id, ctx.pack_id)
            for we in ws_entries:
                if we.name not in available:
                    available.append(we.name)
        return teaching_error(
            "UNKNOWN_SKILL",
            f"未找到技能：{args.name!r}",
            expected_schema={"name": available or ["grill", "exam", "mianjing", "review", "plan"]},
            suggestions=available,
        )

    if not entry.path.is_file():
        return teaching_error(
            "SKILL_CONTENT_UNAVAILABLE",
            f"技能 {entry.name!r} 指令文件不可读。",
            expected_schema={"name": list(reg.skills.names())},
            suggestions=list(reg.skills.names()),
        )
    content = entry.path.read_text(encoding="utf-8-sig")
    return _format_skill_result(entry, content, aliased_from=aliased_from, recommended_params=recommended_params)


LOAD_SKILL_SPEC = AgentToolSpec(
    name="load_skill",
    description="Load the full Markdown directive and execution contract for a named skill on demand.",
    args_model=LoadSkillArgs,
    side_effect_level="READ_ONLY",
    handler=load_skill_tool,
)
