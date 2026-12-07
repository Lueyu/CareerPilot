"""Tier-0 read-only agent tools for inspecting a user-authorized local folder in Study Chat."""
from __future__ import annotations

from typing import Any

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.study.authorized_folder import (
    list_authorized_folder_files,
    read_authorized_folder_lines,
    search_authorized_folder_files,
)


class ListAuthorizedFolderArgs(StrictToolArgs):
    prefix: str | None = Field(default=None, max_length=200, description="Optional subdirectory prefix filter.")
    limit: int = Field(default=80, ge=1, le=200, description="Maximum number of file paths to return.")


class SearchAuthorizedFolderArgs(StrictToolArgs):
    query: str = Field(min_length=1, max_length=200, description="Keyword, symbol name, or phrase to search.")
    path_prefix: str | None = Field(default=None, max_length=200, description="Optional subdirectory prefix filter.")
    max_results: int = Field(default=12, ge=1, le=30, description="Maximum matching snippets.")


class ReadAuthorizedFolderFileArgs(StrictToolArgs):
    path: str = Field(min_length=1, max_length=300, description="Relative path from list_authorized_folder.")
    start_line: int = Field(default=1, ge=1, le=50000)
    end_line: int = Field(default=120, ge=1, le=50000)


async def _exec_list_authorized_folder(
    _session: AsyncSession, ctx: AgentToolContext, args: ListAuthorizedFolderArgs
) -> dict[str, Any]:
    return list_authorized_folder_files(ctx.workspace_id, ctx.session_id, prefix=args.prefix, limit=args.limit)


async def _exec_search_authorized_folder(
    _session: AsyncSession, ctx: AgentToolContext, args: SearchAuthorizedFolderArgs
) -> dict[str, Any]:
    return search_authorized_folder_files(
        ctx.workspace_id,
        ctx.session_id,
        query=args.query,
        path_prefix=args.path_prefix,
        max_results=args.max_results,
    )


async def _exec_read_authorized_folder_file(
    _session: AsyncSession, ctx: AgentToolContext, args: ReadAuthorizedFolderFileArgs
) -> dict[str, Any]:
    return read_authorized_folder_lines(
        ctx.workspace_id,
        ctx.session_id,
        path=args.path,
        start_line=args.start_line,
        end_line=args.end_line,
    )


LIST_AUTHORIZED_FOLDER_SPEC = AgentToolSpec(
    name="list_authorized_folder",
    description="List relative file paths inside the local folder the user authorized for this chat session.",
    args_model=ListAuthorizedFolderArgs,
    side_effect_level="READ_ONLY",
    handler=_exec_list_authorized_folder,
)

SEARCH_AUTHORIZED_FOLDER_SPEC = AgentToolSpec(
    name="search_authorized_folder",
    description="Search keywords, functions, or symbols across files in the session's authorized local folder.",
    args_model=SearchAuthorizedFolderArgs,
    side_effect_level="READ_ONLY",
    handler=_exec_search_authorized_folder,
)

READ_AUTHORIZED_FOLDER_FILE_SPEC = AgentToolSpec(
    name="read_authorized_folder_file",
    description="Read a bounded line range from a specific file in the session's authorized local folder.",
    args_model=ReadAuthorizedFolderFileArgs,
    side_effect_level="READ_ONLY",
    handler=_exec_read_authorized_folder_file,
)

FOLDER_READ_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    LIST_AUTHORIZED_FOLDER_SPEC,
    SEARCH_AUTHORIZED_FOLDER_SPEC,
    READ_AUTHORIZED_FOLDER_FILE_SPEC,
)
