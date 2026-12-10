"""MCP Prompts bridge exposing Core skills, active Pack skills, and workspace authored skills."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import mcp.types as mcp_types
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.contracts.specs import SkillIndexEntry
from app.ai.harness.mcp.auth import ALL_MCP_SCOPES, MCP_SCOPE_READ
from app.ai.harness.tools.generic import skill_tool
from app.ai.harness.tools.generic.errors import resolve_harness_registry, resolve_pack_contract
from app.ai.harness.tools.generic.skill_tool import LoadSkillArgs, load_skill_tool
from app.ai.harness.tools.registry import AgentToolContext
from app.platform.security.chat_secret_guard import scrub_chat_secrets


def _require_prompt_scope(ctx: AgentToolContext) -> None:
    scopes = ALL_MCP_SCOPES if ctx.mcp_scopes is None else frozenset(ctx.mcp_scopes)
    if MCP_SCOPE_READ not in scopes:
        raise PermissionError("MCP token missing required `mcp:read` scope for prompts.")


async def list_prompts_for_context(
    session: AsyncSession,
    ctx: AgentToolContext,
) -> list[mcp_types.Prompt]:
    """List Core skills + active Pack skills + workspace authored skills as MCP Prompts."""
    _require_prompt_scope(ctx)
    reg = resolve_harness_registry()
    pack = resolve_pack_contract(ctx)
    pack_id = pack.id if pack is not None else ctx.pack_id

    entries: dict[str, SkillIndexEntry] = {}
    for entry in reg.skills.merged_entries(pack_id=pack_id, pack_registry=getattr(reg, "packs", None)):
        entries[entry.name] = entry

    lister = skill_tool._WS_SKILL_LISTER
    if lister is not None and ctx.workspace_id:
        for ws_entry in await lister(session, ctx.workspace_id, pack_id):
            entries[ws_entry.name] = ws_entry

    prompts: list[mcp_types.Prompt] = []
    for name in sorted(entries):
        item = entries[name]
        desc = item.description_en or item.description or item.title
        prompts.append(
            mcp_types.Prompt(
                name=item.name,
                title=item.title or item.name,
                description=desc,
                arguments=[
                    mcp_types.PromptArgument(
                        name="topic",
                        description="Optional topic, question, or context for this skill.",
                        required=False,
                    )
                ],
            )
        )
    return prompts


async def get_prompt_for_context(
    session: AsyncSession,
    ctx: AgentToolContext,
    *,
    name: str,
    arguments: Mapping[str, Any] | None = None,
) -> mcp_types.GetPromptResult:
    """Resolve and render a Core, Pack, or workspace Skill into an MCP GetPromptResult."""
    _require_prompt_scope(ctx)
    res = await load_skill_tool(session, ctx, LoadSkillArgs(name=name))
    if not res.get("ok"):
        raise ValueError(str(res.get("message") or f"Unknown prompt skill `{name}`"))

    skill_content = scrub_chat_secrets(str(res.get("content") or "")).scrubbed_text
    args_dict = {str(k): str(v) for k, v in (arguments or {}).items() if v is not None and str(v).strip()}
    rendered_parts = [f"# Skill: {res.get('title') or res.get('name')}", "", skill_content]
    if args_dict:
        arg_lines = "\n".join(f"- {k}: {scrub_chat_secrets(v).scrubbed_text}" for k, v in args_dict.items())
        rendered_parts.extend(["", "## Context Arguments", arg_lines])

    return mcp_types.GetPromptResult(
        description=str(res.get("description") or res.get("title") or name),
        messages=[
            mcp_types.PromptMessage(
                role="user",
                content=mcp_types.TextContent(
                    type="text",
                    text="\n".join(rendered_parts).strip(),
                ),
            )
        ],
    )
