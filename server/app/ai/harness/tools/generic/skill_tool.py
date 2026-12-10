"""Generic progressive skill disclosure tool (`load_skill`) backed by SkillIndexRegistry + Pack overrides."""
from __future__ import annotations

from typing import Any

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.contracts.specs import LEGACY_SKILL_ALIAS_DEFAULTS
from app.ai.harness.tools.generic.errors import resolve_harness_registry, teaching_error
from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs


class LoadSkillArgs(StrictToolArgs):
    name: str = Field(
        min_length=1,
        max_length=64,
        description="Skill name or /command (e.g. grill, exam, mianjing, review, plan, or active pack skills like /case, /sysdesign).",
    )


async def load_skill_tool(
    _session: AsyncSession,
    ctx: AgentToolContext,
    args: LoadSkillArgs,
) -> dict[str, Any]:
    reg = resolve_harness_registry()
    clean = args.name.strip().lstrip("/").lower()
    packs_reg = getattr(reg, "packs", None)
    entry = reg.skills.resolve_for_pack(clean, pack_id=ctx.pack_id, pack_registry=packs_reg)
    aliased_from: str | None = None
    recommended_params: dict[str, Any] = {}

    if entry is None and clean in LEGACY_SKILL_ALIAS_DEFAULTS:
        alias_cfg = LEGACY_SKILL_ALIAS_DEFAULTS[clean]
        target = str(alias_cfg.get("target") or "").strip().lower()
        fallback = str(alias_cfg.get("fallback") or "").strip().lower()
        entry = reg.skills.resolve_for_pack(target, pack_id=ctx.pack_id, pack_registry=packs_reg)
        if entry is None and fallback:
            entry = reg.skills.resolve_for_pack(fallback, pack_id=ctx.pack_id, pack_registry=packs_reg)
        if entry is not None:
            aliased_from = clean
            recommended_params = dict(alias_cfg.get("params") or {})

    if entry is None:
        merged = reg.skills.merged_entries(pack_id=ctx.pack_id, pack_registry=packs_reg)
        available = [e.name for e in merged] or list(reg.skills.names())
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
        out["recommended_params"] = recommended_params
    return out


LOAD_SKILL_SPEC = AgentToolSpec(
    name="load_skill",
    description="Load the full Markdown directive and execution contract for a named skill on demand.",
    args_model=LoadSkillArgs,
    side_effect_level="READ_ONLY",
    handler=load_skill_tool,
)
