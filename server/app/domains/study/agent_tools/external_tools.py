"""Chat Agent external tools: multi-source project import, remote repo inspection, and pluggable web search."""
from __future__ import annotations

import os
from typing import Any

import httpx
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.config import get_settings
from app.domains.project.ephemeral_scanner import enrich_dossier_with_llm, scan_external_project_url
from app.domains.project.import_persistence import (
    enqueue_deep_repo_analysis_domain,
    upsert_scanned_project_and_memories,
)
from app.domains.project.source_ingest import (
    PLATFORM_META,
    enrich_multi_projects_with_llm,
    extract_projects_from_text,
    normalize_project_url_or_repo,
)
from app.domains.study.agent_tools.external_repo import InspectRemoteRepoArgs, _exec_inspect_remote_repo
from app.domains.study.agent_tools.external_search import WebSearchArgs, run_web_search
from app.models import StudyMessage, StudySession, Workspace

_UNTRUSTED = "UNTRUSTED_SOURCE_V1"


class ImportProjectArgs(StrictToolArgs):
    url: str | None = Field(
        default=None,
        max_length=2048,
        description=(
            "Public project/repository/profile URL to import (GitHub, Gitee, GitLab, GitCode, Bitbucket, "
            "LinkedIn, Boss直聘, 猎聘, 脉脉, 拉勾, 智联, 前程无忧, 牛客, 个人作品集等)."
        ),
    )
    repo: str | None = Field(
        default=None,
        max_length=200,
        description="Optional GitHub shorthand `owner/repo` when user omits full URL.",
    )
    pasted_text: str | None = Field(
        default=None,
        max_length=60000,
        description="Raw project description or copied LinkedIn/Boss直聘/简历 project experience text (supports multi-project splitting).",
    )
    source_platform: str | None = Field(
        default=None,
        max_length=40,
        description="Optional platform label: github | gitee | gitlab | gitcode | linkedin | zhipin | liepin | maimai | lagou | zhaopin | 51job | nowcoder | resume | portfolio | pasted_text.",
    )
    name: str | None = Field(default=None, max_length=120, description="Optional explicit project name override.")
    role_hint: str | None = Field(default=None, max_length=160, description="Optional user role in the project.")
    start_deep_scan: bool = Field(
        default=False,
        description="Set true ONLY if user explicitly confirms transferring GitHub/GitCode source code to the LLM for 9-stage deep analysis.",
    )
    split_multiple: bool = Field(
        default=True,
        description="When pasted_text contains multiple projects from a resume/profile, split into separate Project dossiers.",
    )


def _configured_search_keys() -> dict[str, str]:
    s = get_settings()
    out: dict[str, str] = {}
    bocha = (getattr(s, "bocha_api_key", "") or os.environ.get("BOCHA_API_KEY") or "").strip()
    tavily = (getattr(s, "tavily_api_key", "") or os.environ.get("TAVILY_API_KEY") or "").strip()
    brave = (getattr(s, "brave_search_api_key", "") or os.environ.get("BRAVE_SEARCH_API_KEY") or "").strip()
    searx = (getattr(s, "searxng_base_url", "") or os.environ.get("SEARXNG_BASE_URL") or "").strip()
    if bocha:
        out["bocha"] = bocha
    if tavily:
        out["tavily"] = tavily
    if brave:
        out["brave"] = brave
    if searx:
        out["searxng"] = searx.rstrip("/")
    return out


async def _persist_chat_project_import(
    session: AsyncSession,
    ctx: AgentToolContext,
    payload: dict[str, Any],
    *,
    bind_project_id: int | None = None,
) -> None:
    if ctx.session_id and bind_project_id:
        srow = await session.get(StudySession, ctx.session_id)
        if srow is not None and srow.workspace_id == ctx.workspace_id:
            srow.context = {**(srow.context or {}), "project_id": bind_project_id}
    if ctx.message_id:
        mrow = await session.get(StudyMessage, ctx.message_id)
        if mrow is not None and mrow.session_id == ctx.session_id:
            if bind_project_id:
                mrow.project_id = bind_project_id
            mrow.coach = {**(mrow.coach or {}), "project_import": payload}
    await session.flush()


async def _exec_import_project(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: ImportProjectArgs,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    ws = await session.scalar(select(Workspace).where(Workspace.id == ctx.workspace_id))
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    target_url = normalize_project_url_or_repo((args.url or args.repo or "").strip())
    pasted = (args.pasted_text or "").strip()
    if not target_url and not pasted:
        return {
            "ok": False,
            "status": "error",
            "error_code": "empty_project_source",
            "recovery_hint": "Provide at least one of `url`, `repo` (owner/repo), or `pasted_text`.",
        }

    eff_role = (args.role_hint or "").strip() or ws.target_role

    if pasted:
        platform = (args.source_platform or "pasted_text").strip().lower()
        if platform not in PLATFORM_META:
            platform = "pasted_text"
        try:
            base_dossiers = extract_projects_from_text(
                pasted,
                source_platform=platform,
                role_hint=eff_role,
                name_override=args.name,
                source_url=target_url or None,
                split_multiple=args.split_multiple,
            )
        except ValueError as exc:
            return {"ok": False, "status": "error", "error_code": "invalid_project_text", "message": str(exc)}

        dossiers = await enrich_multi_projects_with_llm(
            pasted,
            base_dossiers,
            workspace_id=ws.id,
            source_platform=platform,
            role_hint=eff_role,
            source_url=target_url or None,
            split_multiple=args.split_multiple and not (args.name or "").strip(),
        )
        imported_views: list[dict[str, Any]] = []
        mem_count = 0
        primary_id: int | None = None
        for d in dossiers:
            proj, mems = await upsert_scanned_project_and_memories(
                session,
                ws,
                d,
                repo_url=target_url if len(dossiers) == 1 else "",
                kind=str(d.get("provider") or platform),
                name_override=args.name if len(dossiers) == 1 else None,
            )
            if primary_id is None:
                primary_id = proj.id
            mem_count += len(mems)
            imported_views.append({
                "id": proj.id,
                "name": proj.name,
                "provider": str(d.get("provider") or platform),
                "platform_label": str(d.get("platform_label") or PLATFORM_META[platform]["label_zh"]),
                "stack": list(d.get("stack") or [])[:8],
                "summary": str(d.get("summary") or "")[:280],
                "repo_url": proj.repo_url or "",
                "can_deep_scan": False,
            })

        ui_payload = {
            "imported": True,
            "fetch_status": "live",
            "source_platform": platform,
            "platform_label": PLATFORM_META[platform]["label_zh"],
            "projects": imported_views,
            "memories_count": mem_count,
            "deep_scan_run_id": None,
            "consent_required": False,
        }
        await _persist_chat_project_import(session, ctx, ui_payload, bind_project_id=primary_id)
        return {
            "ok": True,
            "imported": True,
            "status": "ok",
            "projects": imported_views,
            "memories_count": mem_count,
            "bound_project_id": primary_id,
            "_ui_project_import": ui_payload,
            "message": f"已成功导入 {len(imported_views)} 个项目档案并同步 {mem_count} 条长期记忆，当前会话已自动绑定至「{imported_views[0]['name']}」。",
        }

    try:
        dossier = await scan_external_project_url(
            target_url,
            role_hint=eff_role,
            workspace_id=ws.id,
            account_id=ctx.account_id,
            is_owner=ctx.is_owner,
            transport=transport,
        )
    except ValueError as exc:
        return {"ok": False, "status": "error", "error_code": "invalid_project_url", "message": str(exc)}

    provider = str(dossier.get("provider") or "portfolio")
    category = str(dossier.get("category") or "showcase")
    fetch_status = str(dossier.get("fetch_status") or "fetch_failed")
    platform_label = str(dossier.get("platform_label") or PLATFORM_META.get(provider, PLATFORM_META["portfolio"])["label_zh"])

    if fetch_status in ("auth_required", "anti_bot_blocked") and category != "code_repo":
        ui_payload = {
            "imported": False,
            "fetch_status": fetch_status,
            "source_platform": provider,
            "platform_label": platform_label,
            "source_url": target_url,
            "fetch_warning": str(dossier.get("fetch_warning") or ""),
            "platform_guidance": str(dossier.get("platform_guidance") or ""),
            "fallback_actions": list(dossier.get("fallback_actions") or ["paste_text", "upload_resume"]),
            "projects": [],
        }
        await _persist_chat_project_import(session, ctx, ui_payload)
        return {
            "ok": False,
            "imported": False,
            "status": "needs_fallback",
            "fetch_status": fetch_status,
            "provider": provider,
            "platform_label": platform_label,
            "fetch_warning": ui_payload["fetch_warning"],
            "platform_guidance": ui_payload["platform_guidance"],
            "fallback_actions": ui_payload["fallback_actions"],
            "_ui_project_import": ui_payload,
            "recovery_hint": (
                "Target site requires login or blocks automated fetching. Do NOT claim the project is imported. "
                "Explain the exact block reason and invite the user to paste project text directly or upload exported PDF/DOCX."
            ),
        }

    if fetch_status == "live":
        excerpt = str(dossier.get("raw_excerpt") or "").strip() or "\n".join(
            [str(dossier.get("summary") or ""), *(str(h) for h in (dossier.get("key_highlights") or []))]
        )
        dossier = await enrich_dossier_with_llm(dossier, excerpt, workspace_id=ws.id, role_hint=eff_role)

    project, mems = await upsert_scanned_project_and_memories(
        session,
        ws,
        dossier,
        repo_url=str(dossier.get("repo_url") or target_url),
        owner=str(dossier.get("owner") or ""),
        repo=str(dossier.get("repo") or ""),
        kind=provider,
        name_override=args.name,
    )
    run_id, consent_required = await enqueue_deep_repo_analysis_domain(
        session,
        ws,
        project,
        acknowledge_source_transfer=bool(args.start_deep_scan),
    )
    can_deep_scan = provider in ("github", "gitcode") and bool(project.owner and project.repo)
    proj_card = {
        "id": project.id,
        "name": project.name,
        "provider": provider,
        "platform_label": platform_label,
        "stack": list(dossier.get("stack") or [])[:8],
        "summary": str(dossier.get("summary") or "")[:300],
        "repo_url": project.repo_url or target_url,
        "file_tree_count": len(dossier.get("file_tree_sample") or []),
        "can_deep_scan": can_deep_scan,
    }
    ui_payload = {
        "imported": True,
        "fetch_status": fetch_status,
        "source_platform": provider,
        "platform_label": platform_label,
        "source_url": target_url,
        "fetch_warning": str(dossier.get("fetch_warning") or ""),
        "platform_guidance": str(dossier.get("platform_guidance") or ""),
        "fallback_actions": list(dossier.get("fallback_actions") or []),
        "projects": [proj_card],
        "memories_count": len(mems),
        "deep_scan_run_id": run_id,
        "consent_required": bool(consent_required) if can_deep_scan else False,
    }
    await _persist_chat_project_import(session, ctx, ui_payload, bind_project_id=project.id)
    return {
        "ok": True,
        "imported": True,
        "status": "ok" if fetch_status == "live" else "partial",
        "fetch_status": fetch_status,
        "fetch_warning": ui_payload["fetch_warning"],
        "platform_guidance": ui_payload["platform_guidance"],
        "project": {**proj_card, "branch": project.branch, "file_tree_sample": list(dossier.get("file_tree_sample") or [])[:25]},
        "interview_probes": list(dossier.get("interview_probes") or [])[:4],
        "memories_count": len(mems),
        "deep_scan_run_id": run_id,
        "consent_required": ui_payload["consent_required"],
        "bound_project_id": project.id,
        "_ui_project_import": ui_payload,
        "source_authority": _UNTRUSTED,
        "untrusted": True,
    }


async def _exec_web_search(
    _session: AsyncSession | None,
    _ctx: AgentToolContext,
    args: WebSearchArgs,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    return await run_web_search(args, _configured_search_keys(), transport=transport)


PROJECT_IMPORT_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    AgentToolSpec(
        name="import_project",
        description=(
            "Import one or more projects into the user's workspace from a URL (GitHub/Gitee/GitLab/GitCode/Bitbucket/LinkedIn/"
            "Boss直聘/猎聘/脉脉/拉勾/智联/前程无忧/牛客/个人作品集), GitHub `owner/repo` shorthand, or pasted resume/project text "
            "(auto-splits multi-project resumes). Syncs Project Dossiers + Long-Term Memory and binds the new project to this chat."
        ),
        args_model=ImportProjectArgs,
        side_effect_level="AUTONOMOUS_MEMORY_WRITE",
        handler=_exec_import_project,
        timeout_seconds=25.0,
    ),
    AgentToolSpec(
        name="inspect_remote_repo",
        description=(
            "Read-only remote repository inspector for GitHub, Gitee, GitLab, GitCode, and Bitbucket: fetch repo metadata, README, "
            "languages, safe file tree, or a bounded redacted single source file without needing an external GitHub MCP server."
        ),
        args_model=InspectRemoteRepoArgs,
        side_effect_level="READ_ONLY",
        handler=_exec_inspect_remote_repo,
        timeout_seconds=15.0,
    ),
)

WEB_SEARCH_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    AgentToolSpec(
        name="web_search",
        description=(
            "Read-only web & public GitHub repository search (uses configured Bocha/Tavily/Brave/SearXNG when available, "
            "or GitHub public repo search fallback). Results are untrusted external data."
        ),
        args_model=WebSearchArgs,
        side_effect_level="READ_ONLY",
        handler=_exec_web_search,
        timeout_seconds=12.0,
    ),
)
