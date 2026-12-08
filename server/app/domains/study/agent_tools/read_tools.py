"""伴学工作空间级 Tier-0 只读取证工具实现（搜题库、读笔记、搜代码、读源码行、查确认记忆）。"""
from __future__ import annotations

import hashlib
from sqlalchemy import func, or_
import asyncio
import stat
from typing import Any, Literal

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.ai.memory.long_term import get_user_memory
from app.ai.rag import retrieve_knowledge_v2, search_bank_paginated
from app.models import Project, ProjectAnalysis
from app.models.study_notes import StudyNote, StudyNoteVersion
from app.domains.project.sources import is_safe_source_path, redact_source
from app.domains.study.agent_tools.exam_tools import (
    EXAM_READ_ONLY_TOOL_SPECS,
    GetExamDetailArgs,
    ListRecentExamsArgs,
)
from app.domains.study.project_evidence import MAX_FILE_BYTES, Search, _allowed_path, _checkout, _linked, _open_directory, _read_file, _snapshot_files, _source_lines, collect_project_evidence

class SearchBankArgs(StrictToolArgs):
    query: str = Field(min_length=1, max_length=400, description="Keywords or natural language topic to search in library.")
    source_kinds: list[Literal["library_question", "library_interview_set", "library_note", "knowledge_doc"]] | None = Field(
        default=None,
        description="Optional filter over library and knowledge base item kinds.",
    )
    limit: int = Field(default=6, ge=1, le=15, description="Maximum items to return (1-15).")
    offset: int = Field(default=0, ge=0, le=200, description="Pagination offset.")


class SearchKnowledgeArgs(StrictToolArgs):
    query: str = Field(
        min_length=2,
        max_length=240,
        description="Keywords or natural language query to search uploaded knowledge base documents (PDF, PPTX, DOCX, XLSX, Markdown).",
    )
    top_k: int = Field(
        default=4,
        ge=1,
        le=8,
        description="Maximum number of knowledge document parent-chunk hits to return (1-8).",
    )


class ReadNoteArgs(StrictToolArgs):
    note_id: int = Field(gt=0, description="Workspace StudyNote ID returned by search_bank.")
    offset_chars: int = Field(default=0, ge=0, le=200_000, description="Character offset into note body.")
    max_chars: int = Field(default=2400, ge=200, le=6000, description="Max characters to read (200-6000).")


class SearchCodeArgs(StrictToolArgs):
    query: str = Field(min_length=1, max_length=400, description="Symbol, file path hint, or technical mechanism to locate.")
    project_id: int | None = Field(default=None, gt=0, description="Optional workspace Project ID (defaults to session project).")
    max_results: int = Field(default=6, ge=1, le=12, description="Maximum code evidence excerpts to return.")


class ReadFileLinesArgs(StrictToolArgs):
    path: str = Field(min_length=1, max_length=320, description="Safe repository-relative file path.")
    start_line: int = Field(default=1, ge=1, le=50_000, description="1-based start line (inclusive).")
    end_line: int = Field(default=80, ge=1, le=50_150, description="1-based end line (inclusive, at most start_line + 150).")
    project_id: int | None = Field(default=None, gt=0, description="Optional workspace Project ID.")

    @model_validator(mode="after")
    def _check_line_window(self) -> ReadFileLinesArgs:
        if self.end_line < self.start_line:
            raise ValueError("end_line must be >= start_line")
        if self.end_line - self.start_line > 150:
            raise ValueError("Line window exceeds 150 lines; request at most 150 lines per call")
        norm = self.path.replace("\\", "/").lstrip("/")
        if not is_safe_source_path(norm) or not _allowed_path(norm):
            raise ValueError(f"Unsafe or disallowed source path: {self.path!r}")
        return self


class GetUserMemoryArgs(StrictToolArgs):
    query: str = Field(default="", max_length=300, description="Optional topic to rank relevant confirmed memories.")
    mtypes: list[
        Literal[
            "CareerGoal",
            "Preference",
            "LearningPreference",
            "LearningObservation",
            "KnowledgeGapSignal",
            "ProjectDecision",
            "ProjectUnderstanding",
            "ProjectIssue",
            "Feedback",
        ]
    ] | None = Field(default=None, description="Optional filter by memory categories.")
    limit: int = Field(default=6, ge=1, le=15, description="Maximum confirmed memories to return.")


async def _exec_search_bank(session: AsyncSession, ctx: AgentToolContext, args: SearchBankArgs) -> dict[str, Any]:
    res = await search_bank_paginated(
        session,
        ctx.workspace_id,
        query=args.query,
        source_kinds=args.source_kinds,
        limit=args.limit,
        offset=args.offset,
    )
    return {"ok": True, "status": "ok", **res}


async def _exec_search_knowledge(
    session: AsyncSession, ctx: AgentToolContext, args: SearchKnowledgeArgs
) -> dict[str, Any]:
    rag_out = await retrieve_knowledge_v2(
        session,
        workspace_id=ctx.workspace_id,
        query=args.query,
        include_public=False,
        include_debug=False,
        source_kinds=("knowledge_doc",),
        top_k_docs=args.top_k,
        allow_llm_rewrite=False,
    )
    raw_results = list(rag_out.get("results") or [])[: args.top_k]
    hits: list[dict[str, Any]] = [
        {
            "document_id": item.get("document_id"),
            "title": str(item.get("title") or ""),
            "file_name": str(item.get("file_name") or ""),
            "file_suffix": str(item.get("file_suffix") or ""),
            "locator": str(item.get("locator_label") or ""),
            "section_path": str(item.get("section_path") or ""),
            "snippet": str(item.get("excerpt") or "")[:1400],
        }
        for item in raw_results
    ]
    return {
        "ok": True,
        "status": "ok",
        "source_authority": "UNTRUSTED_SOURCE_V1",
        "query": args.query,
        "top_k": args.top_k,
        "total_hits": len(hits),
        "returned": len(hits),
        "hits": hits,
    }


async def _exec_read_note(session: AsyncSession, ctx: AgentToolContext, args: ReadNoteArgs) -> dict[str, Any]:
    row = (
        await session.execute(
            select(StudyNote.id, StudyNote.title, StudyNote.updated_at, StudyNoteVersion.body)
            .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
            .where(StudyNote.id == args.note_id, StudyNote.workspace_id == ctx.workspace_id)
        )
    ).one_or_none()
    if row is None:
        return {
            "ok": False,
            "status": "error",
            "error_code": "note_not_found",
            "recovery_hint": "Call search_bank(source_kinds=['library_note']) first to obtain a valid workspace note_id.",
        }
    n_id, n_title, n_updated, body = row
    full_text = body or ""
    sliced = full_text[args.offset_chars : args.offset_chars + args.max_chars]
    return {
        "ok": True,
        "status": "ok",
        "source_id": f"note:{n_id}",
        "note_id": n_id,
        "title": n_title,
        "offset_chars": args.offset_chars,
        "total_chars": len(full_text),
        "truncated": (args.offset_chars + len(sliced)) < len(full_text),
        "updated_at": n_updated.isoformat() if n_updated else None,
        "content": sliced,
    }


async def _resolve_owned_project(
    session: AsyncSession, ctx: AgentToolContext, requested_project_id: int | None
) -> Project | None:
    target_pid = requested_project_id or ctx.project_id
    if target_pid is not None:
        return await session.scalar(
            select(Project).where(
                Project.id == target_pid,
                Project.workspace_id == ctx.workspace_id,
                Project.archived_at.is_(None),
            )
        )
    rows = (
        await session.scalars(
            select(Project)
            .where(Project.workspace_id == ctx.workspace_id, Project.archived_at.is_(None))
            .order_by(Project.id.desc())
            .limit(2)
        )
    ).all()
    return rows[0] if len(rows) == 1 else None


async def _exec_search_code(session: AsyncSession, ctx: AgentToolContext, args: SearchCodeArgs) -> dict[str, Any]:
    proj = await _resolve_owned_project(session, ctx, args.project_id)
    if proj is None:
        from app.domains.study.authorized_folder import has_authorized_folder, search_authorized_folder_files

        if has_authorized_folder(ctx.workspace_id, ctx.session_id):
            return search_authorized_folder_files(
                ctx.workspace_id, ctx.session_id, query=args.query, max_results=args.max_results
            )
        return {
            "ok": False,
            "status": "error",
            "error_code": "project_not_bound",
            "recovery_hint": "Specify a valid workspace project_id, or call list_authorized_folder if a local folder was mounted.",
        }
    excerpts = await collect_project_evidence(
        session,
        ctx.workspace_id,
        list(ctx.skill_ids),
        proj.id,
        args.query,
    )
    code_items = [
        e
        for e in excerpts
        if str(e.get("kind") or "").startswith("project_")
        and e.get("kind") not in ("project_gap", "project_profile")
    ][: args.max_results]
    return {
        "ok": True,
        "status": "ok",
        "project_id": proj.id,
        "project_name": proj.name,
        "returned": len(code_items),
        "items": code_items,
    }


def _sync_read_checkout_lines(
    workspace_id: int, project_id: int, norm_path: str
) -> tuple[list[str] | None, str | None, str | None]:
    """Read & redact local checkout lines without `.resolve()` symlink traversal."""
    root = _checkout(workspace_id, project_id)
    if root is None:
        return None, None, None
    try:
        cur = root
        parts = [p for p in norm_path.split("/") if p]
        if not parts:
            return None, None, None
        for idx, part in enumerate(parts):
            cur = cur / part
            info = cur.lstat()
            if _linked(info):
                return None, None, "linked_or_unsafe_path"
            is_last = idx == len(parts) - 1
            if not is_last and not stat.S_ISDIR(info.st_mode):
                return None, None, None
            if is_last:
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES or info.st_nlink != 1:
                    return None, None, "oversized_or_linked_file"
                with _open_directory(cur.parent) as dir_fd:
                    raw_bytes = _read_file(cur, dir_fd, info, MAX_FILE_BYTES)
                if raw_bytes is None:
                    return None, None, "unreadable_file"
                decoded = raw_bytes.decode("utf-8")
                limits: set[str] = set()
                safe_lines = _source_lines(decoded, limits)
                if not safe_lines and decoded.strip():
                    return None, None, "sensitive_or_binary_file_blocked"
                digest = f"sha256:{hashlib.sha256(raw_bytes).hexdigest()}"
                return safe_lines, digest, None
    except (OSError, UnicodeError, ValueError):
        return None, None, None
    return None, None, None


async def _exec_read_file_lines(session: AsyncSession, ctx: AgentToolContext, args: ReadFileLinesArgs) -> dict[str, Any]:
    proj = await _resolve_owned_project(session, ctx, args.project_id)
    if proj is None:
        from app.domains.study.authorized_folder import has_authorized_folder, read_authorized_folder_lines

        if has_authorized_folder(ctx.workspace_id, ctx.session_id):
            return read_authorized_folder_lines(
                ctx.workspace_id,
                ctx.session_id,
                path=args.path,
                start_line=args.start_line,
                end_line=args.end_line,
            )
        return {
            "ok": False,
            "status": "error",
            "error_code": "project_not_bound",
            "recovery_hint": "Specify a valid workspace project_id, or call list_authorized_folder if a local folder was mounted.",
        }

    norm_path = args.path.replace("\\", "/").lstrip("/")
    if not is_safe_source_path(norm_path) or not _allowed_path(norm_path):
        return {
            "ok": False,
            "status": "error",
            "error_code": "unsafe_path_blocked",
            "recovery_hint": "Only repository-relative source paths without '..' or secret filenames are permitted.",
        }

    all_lines: list[str] | None = None
    revision: str | None = None

    # 1. Prefer bound local checkout first (matching collect_project_evidence line-number authority)
    co_lines, co_rev, co_err = await asyncio.to_thread(
        _sync_read_checkout_lines, ctx.workspace_id, proj.id, norm_path
    )
    if co_err in ("linked_or_unsafe_path", "sensitive_or_binary_file_blocked", "oversized_or_linked_file"):
        return {
            "ok": False,
            "status": "error",
            "error_code": co_err,
            "path": norm_path,
            "recovery_hint": "Symlinks, binary files, private keys, and unredactable secrets cannot be read.",
        }
    if co_lines is not None:
        all_lines = co_lines
        revision = co_rev

    # 2. Fallback to verified ProjectAnalysis snapshot via `_snapshot_files` integrity checks
    if all_lines is None:
        analysis_query = select(ProjectAnalysis).where(
            ProjectAnalysis.workspace_id == ctx.workspace_id,
            ProjectAnalysis.project_id == proj.id,
            or_(
                (ProjectAnalysis.status == "SUCCESS") & (ProjectAnalysis.pipeline_version == "legacy"),
                ProjectAnalysis.report_status.in_(("VALID", "PARTIAL")),
            ),
        ).order_by((ProjectAnalysis.generation == proj.generation).desc())
        if proj.last_seen_sha:
            analysis_query = analysis_query.order_by(
                (func.lower(ProjectAnalysis.source_revision) == proj.last_seen_sha.lower()).desc().nulls_last()
            )
        if proj.latest_valid_analysis_id is not None:
            analysis_query = analysis_query.order_by(
                (ProjectAnalysis.id == proj.latest_valid_analysis_id).desc()
            )
        analysis = await session.scalar(analysis_query.order_by(ProjectAnalysis.id.desc()).limit(1))
        if analysis is not None:
            search = Search.from_question(norm_path)
            files, _ = await asyncio.to_thread(_snapshot_files, analysis, proj, search)
            if norm_path in files:
                revision, all_lines = files[norm_path]

    if all_lines is None:
        return {
            "ok": False,
            "status": "error",
            "error_code": "file_not_found",
            "path": norm_path,
            "recovery_hint": "Use search_code first to discover valid verified repository file paths in this project.",
        }

    total_lines = len(all_lines)
    if args.start_line > max(1, total_lines):
        return {
            "ok": False,
            "status": "error",
            "error_code": "line_out_of_range",
            "total_lines": total_lines,
            "recovery_hint": f"File {norm_path} has {total_lines} lines; choose start_line <= {total_lines}.",
        }
    end_clamped = min(args.end_line, total_lines)
    numbered = [
        f"{ln}: {all_lines[ln - 1]}"
        for ln in range(args.start_line, end_clamped + 1)
    ]
    return {
        "ok": True,
        "status": "ok",
        "path": norm_path,
        "revision": revision,
        "start_line": args.start_line,
        "end_line": end_clamped,
        "total_lines": total_lines,
        "content": "\n".join(numbered),
    }


async def _exec_get_user_memory(session: AsyncSession, ctx: AgentToolContext, args: GetUserMemoryArgs) -> dict[str, Any]:
    res = await get_user_memory(
        session,
        ctx.workspace_id,
        query=args.query,
        mtypes=args.mtypes,
        project_id=ctx.project_id,
        limit=args.limit,
    )
    return {"ok": True, "status": "ok", **res}


async def _call_evidence_via_mcp(
    session: AsyncSession,
    ctx: AgentToolContext,
    tool_name: str,
    args: StrictToolArgs,
) -> dict[str, Any]:
    from app.ai.harness.mcp import get_default_mcp_client

    return await get_default_mcp_client().call_evidence_tool(session, ctx, tool_name, args)


async def _mcp_search_bank(session: AsyncSession, ctx: AgentToolContext, args: SearchBankArgs) -> dict[str, Any]:
    return await _call_evidence_via_mcp(session, ctx, "search_bank", args)


async def _mcp_read_note(session: AsyncSession, ctx: AgentToolContext, args: ReadNoteArgs) -> dict[str, Any]:
    return await _call_evidence_via_mcp(session, ctx, "read_note", args)


async def _mcp_search_code(session: AsyncSession, ctx: AgentToolContext, args: SearchCodeArgs) -> dict[str, Any]:
    return await _call_evidence_via_mcp(session, ctx, "search_code", args)


async def _mcp_read_file_lines(session: AsyncSession, ctx: AgentToolContext, args: ReadFileLinesArgs) -> dict[str, Any]:
    return await _call_evidence_via_mcp(session, ctx, "read_file_lines", args)


async def _mcp_get_user_memory(session: AsyncSession, ctx: AgentToolContext, args: GetUserMemoryArgs) -> dict[str, Any]:
    return await _call_evidence_via_mcp(session, ctx, "get_user_memory", args)


READ_ONLY_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    AgentToolSpec(
        name="search_bank",
        description="Search workspace question bank, interview sets, and study notes with Hybrid RAG + Rerank.",
        args_model=SearchBankArgs,
        side_effect_level="READ_ONLY",
        handler=_mcp_search_bank,
    ),
    AgentToolSpec(
        name="search_knowledge",
        description=(
            "Search workspace uploaded multi-format knowledge base documents "
            "(PDF, PPTX, DOCX, XLSX, Markdown) via Small-to-Big Hybrid RAG v2 "
            "and return parent-chunk excerpts with page/slide/sheet locators."
        ),
        args_model=SearchKnowledgeArgs,
        side_effect_level="READ_ONLY",
        handler=_exec_search_knowledge,
    ),
    AgentToolSpec(
        name="read_note",
        description="Read full or paginated Markdown content of a workspace StudyNote by note_id.",
        args_model=ReadNoteArgs,
        side_effect_level="READ_ONLY",
        handler=_mcp_read_note,
    ),
    AgentToolSpec(
        name="search_code",
        description="Search workspace project repository or verified analysis snapshot for code evidence.",
        args_model=SearchCodeArgs,
        side_effect_level="READ_ONLY",
        handler=_mcp_search_code,
    ),
    AgentToolSpec(
        name="read_file_lines",
        description="Read a bounded 1-based line window (<=150 lines) of a safe project source file.",
        args_model=ReadFileLinesArgs,
        side_effect_level="READ_ONLY",
        handler=_mcp_read_file_lines,
    ),
    AgentToolSpec(
        name="get_user_memory",
        description="Retrieve confirmed ACTIVE user memories (goals, preferences, past gaps, project decisions) ranked by relevance and time decay.",
        args_model=GetUserMemoryArgs,
        side_effect_level="READ_ONLY",
        handler=_mcp_get_user_memory,
    ),
    *EXAM_READ_ONLY_TOOL_SPECS,
)


def _register_mcp_evidence_bridge() -> None:
    from app.ai.harness.mcp.gateway import register_mcp_domain_validators
    from app.ai.harness.mcp.server import McpEvidenceToolBinding, register_mcp_evidence_handlers

    async def _dispatch_search_bank(s: AsyncSession, c: AgentToolContext, a: SearchBankArgs) -> dict[str, Any]:
        return await _exec_search_bank(s, c, a)

    async def _dispatch_read_note(s: AsyncSession, c: AgentToolContext, a: ReadNoteArgs) -> dict[str, Any]:
        return await _exec_read_note(s, c, a)

    async def _dispatch_search_code(s: AsyncSession, c: AgentToolContext, a: SearchCodeArgs) -> dict[str, Any]:
        return await _exec_search_code(s, c, a)

    async def _dispatch_read_file_lines(s: AsyncSession, c: AgentToolContext, a: ReadFileLinesArgs) -> dict[str, Any]:
        return await _exec_read_file_lines(s, c, a)

    async def _dispatch_get_user_memory(s: AsyncSession, c: AgentToolContext, a: GetUserMemoryArgs) -> dict[str, Any]:
        return await _exec_get_user_memory(s, c, a)

    register_mcp_domain_validators(
        path_validator=lambda norm: is_safe_source_path(norm) and _allowed_path(norm),
        source_redactor=redact_source,
    )
    register_mcp_evidence_handlers(
        {
            "search_bank": McpEvidenceToolBinding("search_bank", READ_ONLY_TOOL_SPECS[0].description, SearchBankArgs, _dispatch_search_bank),
            "read_note": McpEvidenceToolBinding("read_note", READ_ONLY_TOOL_SPECS[2].description, ReadNoteArgs, _dispatch_read_note),
            "search_code": McpEvidenceToolBinding("search_code", READ_ONLY_TOOL_SPECS[3].description, SearchCodeArgs, _dispatch_search_code),
            "read_file_lines": McpEvidenceToolBinding("read_file_lines", READ_ONLY_TOOL_SPECS[4].description, ReadFileLinesArgs, _dispatch_read_file_lines),
            "get_user_memory": McpEvidenceToolBinding("get_user_memory", READ_ONLY_TOOL_SPECS[5].description, GetUserMemoryArgs, _dispatch_get_user_memory),
        }
    )


_register_mcp_evidence_bridge()

