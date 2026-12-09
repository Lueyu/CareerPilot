"""Chat Agent external tools: multi-source project import, remote repo inspection, and pluggable web search."""
from __future__ import annotations

import base64
import json
import logging
import os
from typing import Any, Literal
from urllib.parse import quote

import httpx
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.config import get_settings
from app.domains.project.ephemeral_scanner import enrich_dossier_with_llm, scan_external_project_url
from app.domains.project.source_ingest import (
    PLATFORM_META,
    _resolve_gitcode_token,
    _resolve_github_token,
    classify_project_source_url,
    enrich_multi_projects_with_llm,
    extract_projects_from_text,
    fetch_external_source_bundle,
    normalize_project_url_or_repo,
    safe_fetch_external_url,
)
from app.domains.project.sources import is_safe_source_path, redact_source
from app.models import StudyMessage, StudySession, Workspace

logger = logging.getLogger(__name__)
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


class InspectRemoteRepoArgs(StrictToolArgs):
    url_or_repo: str = Field(
        min_length=3,
        max_length=2048,
        description="Repository URL (GitHub/Gitee/GitLab/GitCode/Bitbucket) or GitHub shorthand `owner/repo`.",
    )
    file_path: str | None = Field(
        default=None,
        max_length=320,
        description="Optional safe repository-relative file path (e.g. `README.md`, `src/lib/agent.ts`) to inspect bounded redacted lines.",
    )
    branch: str | None = Field(default=None, max_length=120, description="Optional branch name override.")


class WebSearchArgs(StrictToolArgs):
    query: str = Field(min_length=2, max_length=300, description="Search query for web pages, technical docs, or public open-source repos.")
    focus: Literal["general", "github", "tech_docs"] = Field(
        default="general",
        description="`github` searches public GitHub repositories directly; `general`/`tech_docs` uses configured web search provider with GitHub fallback.",
    )
    max_results: int = Field(default=5, ge=1, le=8, description="Maximum search results (1-8).")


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
    from app.api.v1.projects import _enqueue_deep_repo_analysis, _project_view, _upsert_scanned_project_and_memories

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
            proj, mems = await _upsert_scanned_project_and_memories(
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

    project, mems = await _upsert_scanned_project_and_memories(
        session,
        ws,
        dossier,
        repo_url=str(dossier.get("repo_url") or target_url),
        owner=str(dossier.get("owner") or ""),
        repo=str(dossier.get("repo") or ""),
        kind=provider,
        name_override=args.name,
    )
    run_id, autopilot = await _enqueue_deep_repo_analysis(
        session,
        ws,
        project,
        acknowledge_source_transfer=bool(args.start_deep_scan),
    )
    pv = _project_view(project)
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
        "consent_required": bool((autopilot or {}).get("consent_required")) if can_deep_scan else False,
    }
    await _persist_chat_project_import(session, ctx, ui_payload, bind_project_id=project.id)
    return {
        "ok": True,
        "imported": True,
        "status": "ok" if fetch_status == "live" else "partial",
        "fetch_status": fetch_status,
        "fetch_warning": ui_payload["fetch_warning"],
        "platform_guidance": ui_payload["platform_guidance"],
        "project": {**proj_card, "branch": pv.get("branch"), "file_tree_sample": list(dossier.get("file_tree_sample") or [])[:25]},
        "interview_probes": list(dossier.get("interview_probes") or [])[:4],
        "memories_count": len(mems),
        "deep_scan_run_id": run_id,
        "consent_required": ui_payload["consent_required"],
        "bound_project_id": project.id,
        "_ui_project_import": ui_payload,
        "source_authority": _UNTRUSTED,
        "untrusted": True,
    }


async def _exec_inspect_remote_repo(
    _session: AsyncSession | None,
    _ctx: AgentToolContext,
    args: InspectRemoteRepoArgs,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    try:
        parsed = classify_project_source_url(args.url_or_repo)
    except ValueError as exc:
        return {"ok": False, "status": "error", "error_code": "invalid_repo_url", "message": str(exc)}

    provider = parsed["provider"]
    if provider not in ("github", "gitee", "gitlab", "gitcode", "bitbucket"):
        return {
            "ok": False,
            "status": "error",
            "error_code": "unsupported_repo_host",
            "recovery_hint": "Pass a GitHub, Gitee, GitLab, GitCode, or Bitbucket URL, or use `import_project` for other sources.",
        }

    owner, repo = parsed["owner"], parsed["repo"]
    branch = (args.branch or "").strip() or parsed["branch"]

    if args.file_path:
        clean_path = args.file_path.strip().lstrip("/")
        if not is_safe_source_path(clean_path):
            return {
                "ok": False,
                "status": "error",
                "error_code": "unsafe_source_path",
                "recovery_hint": "Path must be a safe repository-relative text file path (no `..`, `.env`, or secret files).",
            }
        if not (owner and repo):
            return {"ok": False, "status": "error", "error_code": "missing_owner_or_repo"}
        ref_qs = f"?ref={quote(branch, safe='')}" if branch else ""
        content = ""
        if provider == "github":
            token = await _resolve_github_token()
            headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            out = await safe_fetch_external_url(
                f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/contents/{quote(clean_path, safe='/')}{ref_qs}",
                headers=headers,
                transport=transport,
            )
            if not out.ok:
                return {"ok": False, "status": "error", "error_code": f"http_{out.status_code or out.error_kind}", "path": clean_path}
            data = json.loads(out.body or "{}")
            if data.get("encoding") == "base64" and data.get("content"):
                content = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
            else:
                content = out.body
        elif provider == "gitee":
            out = await safe_fetch_external_url(
                f"https://gitee.com/api/v5/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/contents/{quote(clean_path, safe='/')}{ref_qs}",
                headers={"Accept": "application/json"},
                transport=transport,
            )
            if not out.ok:
                return {"ok": False, "status": "error", "error_code": f"http_{out.status_code or out.error_kind}", "path": clean_path}
            data = json.loads(out.body or "{}")
            content = base64.b64decode(data.get("content") or "").decode("utf-8", errors="replace") if data.get("content") else ""
        elif provider == "gitlab":
            proj_path = quote(f"{owner}/{repo}", safe="")
            out = await safe_fetch_external_url(
                f"https://gitlab.com/api/v4/projects/{proj_path}/repository/files/{quote(clean_path, safe='')}/raw?ref={quote(branch or 'main', safe='')}",
                headers={"Accept": "text/plain"},
                transport=transport,
            )
            if not out.ok:
                return {"ok": False, "status": "error", "error_code": f"http_{out.status_code or out.error_kind}", "path": clean_path}
            content = out.body
        elif provider == "gitcode":
            token = await _resolve_gitcode_token()
            headers = {"Accept": "text/plain"}
            if token:
                headers["PRIVATE-TOKEN"] = token
            out = await safe_fetch_external_url(
                f"https://raw.gitcode.com/{quote(owner, safe='')}/{quote(repo, safe='')}/raw/{quote(branch or 'master', safe='')}/{quote(clean_path, safe='/')}",
                headers=headers,
                transport=transport,
            )
            if not out.ok:
                return {"ok": False, "status": "error", "error_code": f"http_{out.status_code or out.error_kind}", "path": clean_path}
            content = out.body
        else:
            return {"ok": False, "status": "error", "error_code": "file_read_unsupported_for_host"}

        redacted = redact_source(content)[:3200]
        return {
            "ok": True,
            "status": "ok",
            "provider": provider,
            "repo": f"{owner}/{repo}",
            "path": clean_path,
            "content": redacted,
            "truncated": len(content) > 3200,
            "source_authority": _UNTRUSTED,
            "untrusted": True,
        }

    bundle = await fetch_external_source_bundle({**parsed, "branch": branch}, transport=transport)
    if bundle["fetch_status"] != "live":
        return {
            "ok": False,
            "status": "error",
            "error_code": bundle["fetch_status"],
            "provider": provider,
            "fetch_warning": bundle["fetch_warning"],
            "platform_guidance": bundle["platform_guidance"],
        }
    return {
        "ok": True,
        "status": "ok",
        "provider": provider,
        "repo": f"{owner}/{repo}" if repo else owner,
        "default_branch": bundle.get("default_branch"),
        "languages": bundle.get("stack_hints") or [],
        "file_tree_sample": (bundle.get("file_tree") or [])[:40],
        "summary_excerpt": str(bundle.get("text") or "")[:3000],
        "extra_meta": bundle.get("extra_meta") or {},
        "source_authority": _UNTRUSTED,
        "untrusted": True,
    }


async def _post_json_safe(
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str],
    timeout: float = 8.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[bool, int, dict[str, Any]]:
    from app.domains.project.source_ingest import _vet_url_hop

    try:
        clean_url = await _vet_url_hop(url, timeout=min(4.0, timeout))
    except Exception:
        return False, 0, {}
    kwargs: dict[str, Any] = {"timeout": timeout, "follow_redirects": False}
    if transport is not None:
        kwargs["transport"] = transport
    try:
        async with httpx.AsyncClient(**kwargs) as client:
            resp = await client.post(clean_url, json=payload, headers=headers)
            if 200 <= resp.status_code < 300:
                return True, resp.status_code, resp.json()
            return False, resp.status_code, {}
    except Exception:
        return False, 0, {}


async def _search_github_repos(
    query: str,
    max_results: int,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]]:
    token = await _resolve_github_token()
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/search/repositories?q={quote(query)}&per_page={max_results}"
    out = await safe_fetch_external_url(url, headers=headers, transport=transport)
    if not out.ok:
        return []
    try:
        items = json.loads(out.body or "{}").get("items") or []
    except Exception:
        return []
    results: list[dict[str, Any]] = []
    for it in items[:max_results]:
        if not isinstance(it, dict):
            continue
        results.append({
            "title": str(it.get("full_name") or it.get("name") or ""),
            "url": str(it.get("html_url") or ""),
            "snippet": f"[{it.get('language') or 'Repo'} | ★{it.get('stargazers_count', 0)}] {str(it.get('description') or '')[:240]}",
        })
    return results


async def _exec_web_search(
    _session: AsyncSession | None,
    _ctx: AgentToolContext,
    args: WebSearchArgs,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    keys = _configured_search_keys()

    if args.focus == "github":
        gh_hits = await _search_github_repos(args.query, args.max_results, transport=transport)
        return {
            "ok": True,
            "status": "ok",
            "provider": "github_public_search",
            "general_web_search_configured": bool(keys),
            "query": args.query,
            "results": gh_hits,
            "source_authority": _UNTRUSTED,
            "untrusted": True,
        }

    if "bocha" in keys:
        ok, status, data = await _post_json_safe(
            "https://api.bochaai.com/v1/web-search",
            {"query": args.query, "count": args.max_results, "summary": True},
            headers={"Authorization": f"Bearer {keys['bocha']}", "Content-Type": "application/json"},
            transport=transport,
        )
        if ok:
            pages = ((data.get("data") or {}).get("webPages") or {}).get("value") or []
            hits = [
                {"title": str(p.get("name") or "")[:140], "url": str(p.get("url") or ""), "snippet": str(p.get("summary") or p.get("snippet") or "")[:320]}
                for p in pages[: args.max_results]
                if isinstance(p, dict)
            ]
            return {
                "ok": True, "status": "ok", "provider": "bocha", "general_web_search_configured": True,
                "query": args.query, "results": hits, "source_authority": _UNTRUSTED, "untrusted": True,
            }
        logger.debug("bocha_web_search_failed status=%s", status)

    if "tavily" in keys:
        ok, status, data = await _post_json_safe(
            "https://api.tavily.com/search",
            {"api_key": keys["tavily"], "query": args.query, "max_results": args.max_results, "search_depth": "basic"},
            headers={"Content-Type": "application/json"},
            transport=transport,
        )
        if ok:
            hits = [
                {"title": str(r.get("title") or "")[:140], "url": str(r.get("url") or ""), "snippet": str(r.get("content") or "")[:320]}
                for r in (data.get("results") or [])[: args.max_results]
                if isinstance(r, dict)
            ]
            return {
                "ok": True, "status": "ok", "provider": "tavily", "general_web_search_configured": True,
                "query": args.query, "results": hits, "source_authority": _UNTRUSTED, "untrusted": True,
            }
        logger.debug("tavily_web_search_failed status=%s", status)

    if "brave" in keys:
        out = await safe_fetch_external_url(
            f"https://api.search.brave.com/res/v1/web/search?q={quote(args.query)}&count={args.max_results}",
            headers={"Accept": "application/json", "X-Subscription-Token": keys["brave"]},
            transport=transport,
        )
        if out.ok:
            data = json.loads(out.body or "{}")
            hits = [
                {"title": str(r.get("title") or "")[:140], "url": str(r.get("url") or ""), "snippet": str(r.get("description") or "")[:320]}
                for r in ((data.get("web") or {}).get("results") or [])[: args.max_results]
                if isinstance(r, dict)
            ]
            return {
                "ok": True, "status": "ok", "provider": "brave", "general_web_search_configured": True,
                "query": args.query, "results": hits, "source_authority": _UNTRUSTED, "untrusted": True,
            }

    if "searxng" in keys:
        out = await safe_fetch_external_url(
            f"{keys['searxng']}/search?q={quote(args.query)}&format=json",
            headers={"Accept": "application/json"},
            transport=transport,
        )
        if out.ok:
            data = json.loads(out.body or "{}")
            hits = [
                {"title": str(r.get("title") or "")[:140], "url": str(r.get("url") or ""), "snippet": str(r.get("content") or "")[:320]}
                for r in (data.get("results") or [])[: args.max_results]
                if isinstance(r, dict)
            ]
            return {
                "ok": True, "status": "ok", "provider": "searxng", "general_web_search_configured": True,
                "query": args.query, "results": hits, "source_authority": _UNTRUSTED, "untrusted": True,
            }

    gh_hits = await _search_github_repos(args.query, args.max_results, transport=transport)
    return {
        "ok": True,
        "status": "ok",
        "provider": "github_public_fallback",
        "general_web_search_configured": False,
        "configuration_hint": "未配置通用全网搜索 Key（BOCHA_API_KEY / TAVILY_API_KEY / BRAVE_SEARCH_API_KEY / SEARXNG_BASE_URL），已自动通过 GitHub 公开仓库搜索检索。",
        "query": args.query,
        "results": gh_hits,
        "source_authority": _UNTRUSTED,
        "untrusted": True,
    }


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
