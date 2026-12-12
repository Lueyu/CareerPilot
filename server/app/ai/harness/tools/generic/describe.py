"""Generic introspection tool: `describe_capabilities`."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.generic.errors import build_runtime_capabilities, resolve_harness_registry, teaching_error
from app.ai.harness.tools.generic.local_plugin_tool import describe_local_plugins
from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs

_VALID_SCOPES = ("all", "settings", "resources", "workflows", "skills", "visuals", "packs", "local_plugins")


class DescribeCapabilitiesArgs(StrictToolArgs):
    scope: Literal["all", "settings", "resources", "workflows", "skills", "visuals", "packs", "local_plugins"] = Field(
        default="all",
        description="Capability category to inspect: all | settings | resources | workflows | skills | visuals | packs | local_plugins.",
    )
    query: str | None = Field(
        default=None,
        max_length=200,
        description="Optional keyword filter across names, descriptions, and synonyms.",
    )


async def describe_capabilities_tool(
    _session: AsyncSession,
    ctx: AgentToolContext,
    args: DescribeCapabilitiesArgs,
) -> dict[str, Any]:
    if args.scope not in _VALID_SCOPES:
        return teaching_error(
            "INVALID_CAPABILITY_SCOPE",
            f"不支持的能力查询范围：{args.scope!r}",
            expected_schema={"scope": list(_VALID_SCOPES), "query": "string|null"},
            suggestions=list(_VALID_SCOPES),
        )
    reg = resolve_harness_registry()
    desc = reg.describe(scope=args.scope, query=args.query)
    if ctx.pack_id and args.scope in ("all", "skills"):
        packs_reg = getattr(reg, "packs", None)
        if packs_reg is not None:
            desc["skills"] = reg.skills.describe(args.query, pack_id=ctx.pack_id, pack_registry=packs_reg)
    if args.scope in ("all", "local_plugins"):
        desc["local_plugins"] = describe_local_plugins(ctx.workspace_id, query=args.query)
    rt = build_runtime_capabilities(ctx)
    return {
        "ok": True,
        "status": "ok",
        "scope": args.scope,
        "query": args.query,
        "runtime": {
            "channel": ctx.channel,
            "is_demo": ctx.is_demo,
            "pack_id": ctx.pack_id,
            "session_write_mode": rt.session_write_mode,
            "paired_devices": list(rt.paired_devices),
            "web_search_enabled": rt.web_search_enabled,
        },
        **desc,
    }


DESCRIBE_CAPABILITIES_SPEC = AgentToolSpec(
    name="describe_capabilities",
    description="Inspect all registered settings, resources, workflows, skill index entries, visual block kinds, and code source status.",
    args_model=DescribeCapabilitiesArgs,
    side_effect_level="READ_ONLY",
    handler=describe_capabilities_tool,
)
