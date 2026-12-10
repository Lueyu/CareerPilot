"""Generic progressive skill disclosure tool (`load_skill`) backed by SkillIndexRegistry."""
from __future__ import annotations

from typing import Any

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.generic.errors import resolve_harness_registry, teaching_error
from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs


class LoadSkillArgs(StrictToolArgs):
    name: str = Field(min_length=1, max_length=64, description="Skill name or /command (e.g. grill, mock, plan, /drill).")


async def load_skill_tool(
    _session: AsyncSession,
    _ctx: AgentToolContext,
    args: LoadSkillArgs,
) -> dict[str, Any]:
    reg = resolve_harness_registry()
    clean = args.name.strip().lstrip("/").lower()
    entry = reg.skills.get(clean)
    if entry is None:
        for candidate in reg.skills.all():
            if candidate.name.lower() == clean or (candidate.command or "").lstrip("/").lower() == clean:
                entry = candidate
                break

    if entry is None:
        available = list(reg.skills.names())
        return teaching_error(
            "UNKNOWN_SKILL",
            f"未找到技能：{args.name!r}",
            expected_schema={"name": available or ["grill", "mock", "drill", "plan", "exam", "jd", "profile", "postmortem", "star", "feynman", "sysdesign"]},
            suggestions=available,
        )

    content = reg.skills.read_content(entry.name)
    if content is None:
        return teaching_error(
            "SKILL_CONTENT_UNAVAILABLE",
            f"技能 {entry.name!r} 指令文件不可读。",
            expected_schema={"name": list(reg.skills.names())},
            suggestions=list(reg.skills.names()),
        )

    return {
        "ok": True,
        "status": "ok",
        "name": entry.name,
        "title": entry.title,
        "command": entry.command,
        "description": entry.description,
        "tags": list(entry.tags),
        "content": content,
    }


LOAD_SKILL_SPEC = AgentToolSpec(
    name="load_skill",
    description="Load the full Markdown directive and execution contract for a named skill on demand.",
    args_model=LoadSkillArgs,
    side_effect_level="READ_ONLY",
    handler=load_skill_tool,
)
