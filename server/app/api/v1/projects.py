"""项目 API：登记仓库、维护个人资料和读取历史记录。"""
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.i18n.core import message as localized_message
from app.api.deps import get_workspace
from app.db import get_session
from app.models.memory import MemoryItem
from app.models.project import Project, ProjectFinding, ProjectScan
from app.models.project_resume import ProjectResumeDraft
from app.models.workspace import Workspace
from app.domains.project.ephemeral_scanner import (
    enrich_dossier_with_llm,
    extract_text_from_upload_bytes,
    scan_ephemeral_upload_bytes,
    scan_external_project_url,
)
from app.domains.project.source_ingest import (
    enrich_multi_projects_with_llm,
    extract_projects_from_text,
)
from app.domains.project.static_analyzer import coverage_for_scan
from app.domains.project.context import project_kind, project_profile

router = APIRouter()


class ProjectProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    background: str = Field(default="", max_length=5000)
    role: str = Field(default="", max_length=5000)
    responsibilities: str = Field(default="", max_length=5000)
    stack: str = Field(default="", max_length=5000)
    decisions: str = Field(default="", max_length=5000)
    challenges: str = Field(default="", max_length=5000)
    outcomes: str = Field(default="", max_length=5000)
    boundaries: str = Field(default="", max_length=5000)


class ProjectProfileIn(BaseModel):
    profile: ProjectProfile


class ProjectIn(BaseModel):
    name: str = Field(default='', max_length=120)
    repo_url: str | None = None            # https://github.com/owner/repo 或 https://gitcode.com/owner/repo
    owner: str | None = None
    repo: str | None = None
    branch: str | None = None
    description: str | None = None
    kind: Literal["github", "gitcode", "manual"] = "github"
    profile: ProjectProfile = Field(default_factory=ProjectProfile)

    @field_validator("name")
    @classmethod
    def nonblank_name(cls, value: str) -> str:
        value = value.strip()
        return value


# 仓库宿主注册表: prefixes 用于从 URL 识别 provider, home 用于补全默认仓库地址。
_PROVIDERS = {
    "github": {
        "label": "GitHub", "home": "https://github.com",
        "prefixes": ("https://github.com/", "http://github.com/", "git@github.com:"),
    },
    "gitcode": {
        "label": "GitCode", "home": "https://gitcode.com",
        "prefixes": ("https://gitcode.com/", "http://gitcode.com/", "git@gitcode.com:"),
    },
}


def _detect_provider(url: str) -> str | None:
    for name, cfg in _PROVIDERS.items():
        if any(url.startswith(prefix) for prefix in cfg["prefixes"]):
            return name
    return None


def _parse_repo_url(p_in: ProjectIn) -> tuple[str, str, str]:
    """返回 (provider, owner, repo)。有 repo_url 时按 URL 识别宿主(优先于 kind)。"""
    if p_in.owner and p_in.repo:
        provider = p_in.kind if p_in.kind in _PROVIDERS else "github"
        return provider, p_in.owner.strip(), p_in.repo.strip()
    url = (p_in.repo_url or "").strip().rstrip("/").removesuffix(".git")
    provider = _detect_provider(url)
    if provider is None:
        raise HTTPException(
            status_code=422,
            detail=f"无法从 '{p_in.repo_url}' 解析 owner/repo; 请给 GitHub/GitCode 仓库链接或 owner+repo",
        )
    for prefix in _PROVIDERS[provider]["prefixes"]:
        if url.startswith(prefix):
            url = url[len(prefix):]
            break
    parts = [x for x in url.split("/") if x]
    if len(parts) != 2:
        raise HTTPException(
            status_code=422,
            detail=f"无法从 '{p_in.repo_url}' 解析 owner/repo; 请给 GitHub/GitCode 仓库链接或 owner+repo",
        )
    return provider, parts[0], parts[1]


async def _get_project(session: AsyncSession, ws: Workspace, project_id: int) -> Project:
    p = (
        await session.execute(select(Project).where(Project.id == project_id, Project.workspace_id == ws.id, Project.archived_at.is_(None)))
    ).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail=f"project {project_id} not found")
    return p


def _project_view(p: Project) -> dict:
    meta = p.meta or {}
    return {
        "id": p.id,
        "name": p.name,
        "kind": project_kind(p),
        "profile": project_profile(p),
        "repo_url": p.repo_url,
        "owner": p.owner,
        "repo": p.repo,
        "branch": p.branch,
        "description": meta.get("description"),
        "status": p.status,
        "last_commit_sha": p.last_commit_sha,
        "last_scanned_at": p.last_scanned_at.isoformat() if p.last_scanned_at else None,
        "latest_scan": None,
        "findings": None,
        "meta": meta,
    }


def _scan_view(s: ProjectScan | None) -> dict | None:
    if not s:
        return None
    return {
        "id": s.id, "status": s.status, "commit_sha": s.commit_sha,
        "stats": {key: value for key, value in (s.stats or {}).items() if key != "matrix"} | {"coverage": coverage_for_scan(s.stats)}, "error": s.error,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


@router.get("/projects")
async def list_projects(
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    projects = (
        await session.execute(select(Project).where(Project.workspace_id == ws.id, Project.archived_at.is_(None)).order_by(Project.id))
    ).scalars().all()
    draft_rows = await session.execute(select(ProjectResumeDraft.project_id, ProjectResumeDraft.updated_at).where(
        ProjectResumeDraft.workspace_id == ws.id,
    ))
    draft_dates = {project_id: updated_at for project_id, updated_at in draft_rows}
    items = []
    for p in projects:
        view = _project_view(p)
        draft_date = draft_dates.get(p.id)
        view['resume_draft_updated_at'] = draft_date.isoformat() if draft_date else None
        from app.api.v1.project_autopilot import autopilot_view
        view['autopilot'] = await autopilot_view(session, p)
        items.append(view)
    return {"items": items}


@router.post("/projects")
async def create_project(
    body: ProjectIn,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    if body.kind == "manual":
        if not body.name.strip():
            raise HTTPException(422, localized_message("errors.enter_a_name_for_the_manual_project"))
        if body.repo_url or body.owner or body.repo:
            raise HTTPException(status_code=422, detail=localized_message("errors.for_repository_scanning_choose_a_repository_project_instead_of"))
        owner, repo, provider = "", "", "manual"
    else:
        provider, owner, repo = _parse_repo_url(body)
        # 去重仅针对仓库项目，手工项目没有虚构的仓库地址。
        dup = (
            await session.execute(
                select(Project).where(Project.workspace_id == ws.id, Project.owner == owner, Project.repo == repo,
                    Project.archived_at.is_(None), func.coalesce(Project.meta['kind'].as_string(),'github')==provider,
                    (Project.branch==body.branch.strip()) if body.branch else True)
            )
        ).scalar_one_or_none()
        if dup:
            raise HTTPException(status_code=409, detail=f"仓库 {owner}/{repo} 已导入(project {dup.id})")
    p = Project(
        workspace_id=ws.id,
        name=body.name.strip() or repo,
        repo_url="" if provider == "manual" else (body.repo_url or f"{_PROVIDERS[provider]['home']}/{owner}/{repo}"),
        owner=owner, repo=repo,
        branch="" if provider == "manual" else (body.branch or "").strip(),
        status="NEVER",
        meta={"description": body.description, "kind": provider,
              "profile": {key: value.strip() for key, value in body.profile.model_dump().items()},
              "profile_version": 1},
    )
    session.add(p)
    await session.flush()
    run = None
    if provider != 'manual':
        from app.domains.project.autopilot.config import CONSENT_VERSION, model_fingerprint, runtime_config
        from app.domains.project.jobs import enqueue
        from app.domains.project.scheduler import versions
        config, _, settings = await runtime_config(session, ws.id, require_consent=False)
        if settings['enabled'] and settings['consent_version'] == CONSENT_VERSION:
            pipeline, prompt = versions()
            run = await enqueue(session, p, uuid4().hex, budget=settings['budget'],
                model_config_fingerprint=model_fingerprint(config),pipeline_version=pipeline,prompt_bundle_version=prompt)
    await session.commit()
    return {**_project_view(p), 'run_id':run.id if run else None, 'run_status':run.status if run else None}


@router.get("/projects/{project_id}")
async def get_project(
    project_id: int,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    p = await _get_project(session, ws, project_id)
    return _project_view(p)


@router.patch("/projects/{project_id}/profile")
async def update_project_profile(
    project_id: int,
    body: ProjectProfileIn,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    p = (await session.execute(select(Project).where(
        Project.id == project_id, Project.workspace_id == ws.id,
    ).with_for_update())).scalar_one_or_none()
    if p is None:
        raise HTTPException(status_code=404, detail=f"project {project_id} not found")
    changes = {key: value.strip() for key, value in body.profile.model_dump(exclude_unset=True).items()}
    meta = p.meta or {}
    p.meta = {**meta, "profile": {**project_profile(p), **changes},
              "profile_version": int(meta.get("profile_version") or 0) + 1,
              "profile_updated_at": datetime.now(timezone.utc).isoformat()}
    await session.commit()
    return await get_project(project_id, ws=ws, session=session)


@router.delete("/projects/{project_id}")
async def delete_project(
    project_id: int,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    from app.models import AnalysisStep, MemoryItem, ProjectAnalysis
    from app.domains.project.jobs import OPEN
    from app.domains.project.memory import lock_project_memories
    await session.execute(text('SELECT pg_advisory_xact_lock(20261117, 0)'))
    await lock_project_memories(session, ws.id)
    p = await _get_project(session, ws, project_id)
    memories=(await session.scalars(select(MemoryItem).where(MemoryItem.workspace_id==ws.id,
        MemoryItem.meta['project_id'].as_integer()==project_id))).all()
    for memory in memories:
        if memory.status in ('ACTIVE','PENDING_REVIEW'):memory.status = 'SUPERSEDED'
        memory.revision += 1
        memory.meta = {**(memory.meta or {}), 'project_deleted': True}
    p.archived_at = datetime.now(timezone.utc)
    p.pending_update = None
    runs=(await session.scalars(select(ProjectAnalysis).where(ProjectAnalysis.project_id==p.id,
        ProjectAnalysis.status.in_(OPEN)).with_for_update())).all()
    for run in runs:
        run.status='CANCELLED'
        steps=(await session.scalars(select(AnalysisStep).where(AnalysisStep.run_id==run.id,AnalysisStep.status!='SUCCEEDED'))).all()
        for step in steps:
            step.status='CANCELLED';step.fencing_token+=1;step.lease_owner=None;step.lease_expires_at=None
    await session.commit()
    return {"deleted": True, "id": project_id}


class ProjectScanUrlIn(BaseModel):
    url: str = Field(min_length=4, max_length=2048)
    role_hint: str | None = Field(default=None, max_length=160)
    name: str | None = Field(default=None, max_length=120)
    acknowledge_source_transfer: bool = False


class ProjectImportTextIn(BaseModel):
    text: str = Field(min_length=20, max_length=60000)
    source_platform: str = Field(default="pasted_text", max_length=40)
    role_hint: str | None = Field(default=None, max_length=160)
    name: str | None = Field(default=None, max_length=120)
    source_url: str | None = Field(default=None, max_length=2048)
    split_multiple: bool = True


class ProjectResyncIn(BaseModel):
    acknowledge_source_transfer: bool = False


async def _upsert_scanned_project_and_memories(
    session: AsyncSession,
    ws: Workspace,
    dossier: dict,
    *,
    project_id: int | None = None,
    repo_url: str = "",
    owner: str = "",
    repo: str = "",
    kind: str = "ephemeral_upload",
    name_override: str | None = None,
) -> tuple[Project, list[dict]]:
    now = datetime.now(timezone.utc)
    project_name = (name_override or "").strip() or dossier["name"]
    p: Project | None = None
    if project_id is not None:
        p = await _get_project(session, ws, project_id)
    elif repo_url:
        p = (
            await session.execute(
                select(Project).where(
                    Project.workspace_id == ws.id,
                    Project.repo_url == repo_url,
                    Project.archived_at.is_(None),
                ).limit(1)
            )
        ).scalar_one_or_none()
    else:
        p = (
            await session.execute(
                select(Project).where(
                    Project.workspace_id == ws.id,
                    Project.name == project_name,
                    Project.archived_at.is_(None),
                    func.coalesce(Project.meta["kind"].as_string(), "") == kind,
                ).limit(1)
            )
        ).scalar_one_or_none()

    existing_meta = dict(p.meta or {}) if p else {}
    merged_profile = {**(project_profile(p) if p else {}), **(dossier.get("profile") or {})}
    next_meta = {
        **existing_meta,
        "kind": kind,
        "description": dossier.get("summary") or existing_meta.get("description") or "",
        "profile": merged_profile,
        "profile_version": int(existing_meta.get("profile_version") or 0) + 1,
        "profile_updated_at": now.isoformat(),
        "stack": list(dossier.get("stack") or []),
        "key_highlights": list(dossier.get("key_highlights") or []),
        "interview_probes": list(dossier.get("interview_probes") or []),
        "file_tree_sample": list(dossier.get("file_tree_sample") or []),
        "source_kind": dossier.get("source_kind"),
        "source_filename": dossier.get("source_filename"),
        "source_url": repo_url or existing_meta.get("source_url"),
        "file_kind": dossier.get("file_kind"),
        "platform_label": dossier.get("platform_label") or existing_meta.get("platform_label"),
        "fetch_mode": dossier.get("fetch_mode"),
        "fetch_status": dossier.get("fetch_status") or existing_meta.get("fetch_status") or "live",
        "fetch_warning": dossier.get("fetch_warning") or "",
        "platform_guidance": dossier.get("platform_guidance") or "",
        "fallback_actions": list(dossier.get("fallback_actions") or []),
        "needs_manual_supplement": bool(dossier.get("needs_manual_supplement", False)),
        "raw_file_persisted": False,
    }
    if p is None:
        p = Project(
            workspace_id=ws.id,
            name=project_name[:255],
            repo_url=repo_url,
            owner=owner[:255],
            repo=repo[:255],
            branch=str(dossier.get("default_branch") or ("main" if repo_url else ""))[:128],
            status="SUCCESS",
            last_scanned_at=now,
            meta=next_meta,
        )
        session.add(p)
        await session.flush()
    else:
        p.name = project_name[:255]
        if repo_url:
            p.repo_url = repo_url
        if owner:
            p.owner = owner[:255]
        if repo:
            p.repo = repo[:255]
        p.status = "SUCCESS"
        p.last_scanned_at = now
        p.meta = next_meta
        await session.flush()

    memories_updated: list[dict] = []
    for entry in dossier.get("memories") or []:
        slot_key = str(entry.get("slot_key") or "")[:64] or None
        content = str(entry.get("content") or "").strip()
        if not content:
            continue
        existing_mem = None
        if slot_key:
            existing_mem = (
                await session.execute(
                    select(MemoryItem).where(
                        MemoryItem.workspace_id == ws.id,
                        MemoryItem.mtype == "ProjectUnderstanding",
                        MemoryItem.slot_key == slot_key,
                        MemoryItem.status == MemoryItem.STATUS_ACTIVE,
                    ).limit(1)
                )
            ).scalar_one_or_none()
        mem_meta = {
            "project_id": p.id,
            "project_name": p.name,
            "source_kind": dossier.get("source_kind"),
            "raw_file_persisted": False,
        }
        if existing_mem is not None:
            existing_mem.content = content
            existing_mem.tier = MemoryItem.TIER_LONG_TERM
            existing_mem.importance = float(entry.get("importance") or 0.85)
            existing_mem.updated_at = now
            existing_mem.confirmed_at = existing_mem.confirmed_at or now
            existing_mem.freshness = "CURRENT"
            existing_mem.revision = int(existing_mem.revision or 1) + 1
            existing_mem.meta = {**(existing_mem.meta or {}), **mem_meta}
            mem_row = existing_mem
        else:
            mem_row = MemoryItem(
                workspace_id=ws.id,
                mtype="ProjectUnderstanding",
                content=content,
                tier=MemoryItem.TIER_LONG_TERM,
                slot_key=slot_key,
                importance=float(entry.get("importance") or 0.85),
                source="AI_AUTO",
                source_ref=f"project-scan:{p.id}",
                status=MemoryItem.STATUS_ACTIVE,
                confirmed_at=now,
                freshness="CURRENT",
                meta=mem_meta,
            )
            session.add(mem_row)
            await session.flush()
        memories_updated.append({
            "id": mem_row.id,
            "mtype": mem_row.mtype,
            "tier": mem_row.tier,
            "slot_key": mem_row.slot_key,
            "content": mem_row.content,
            "status": mem_row.status,
        })
    await session.commit()
    return p, memories_updated


async def _enqueue_deep_repo_analysis(
    session: AsyncSession,
    ws: Workspace,
    project: Project,
    *,
    force_new: bool = False,
    acknowledge_source_transfer: bool = False,
) -> tuple[int | None, dict | None]:
    """Enqueue full 9-stage ProjectAutopilot deep source analysis for GitHub/GitCode repositories."""
    from app.api.v1.project_autopilot import autopilot_view
    from app.domains.project import jobs as project_jobs
    from app.domains.project.autopilot.config import CONSENT_VERSION, model_fingerprint, runtime_config
    from app.domains.project.scheduler import versions
    from app.models import AnalysisStep

    if project_kind(project) not in ("github", "gitcode") or not (project.owner and project.repo):
        return None, await autopilot_view(session, project)
    try:
        config, _, settings = await runtime_config(session, ws.id, require_consent=False)
        workspace_consented = bool(settings["enabled"] and settings.get("consent_version") == CONSENT_VERSION)
        if not acknowledge_source_transfer and not workspace_consented:
            return None, await autopilot_view(session, project)
        await session.execute(text("SELECT pg_advisory_xact_lock(20261117, 0)"))
        pipeline, prompt = versions()
        run = await project_jobs.enqueue(
            session,
            project,
            uuid4().hex,
            mode="full",
            budget=settings["budget"],
            reuse_open=not force_new,
            model_config_fingerprint=model_fingerprint(config),
            pipeline_version=pipeline,
            prompt_bundle_version=prompt,
        )
        if run.status in project_jobs.OPEN:
            await session.flush()
            await session.refresh(run, with_for_update=True)
            if acknowledge_source_transfer:
                run.result_meta = {**(run.result_meta or {}), "source_transfer_consent": CONSENT_VERSION}
                await session.flush()
            if run.status == "BLOCKED" and await session.scalar(
                select(AnalysisStep.id).where(
                    AnalysisStep.run_id == run.id,
                    AnalysisStep.status == "BLOCKED",
                    AnalysisStep.error_category == "CONSENT_REQUIRED",
                ).limit(1)
            ):
                await project_jobs.control_run(session, run.id, ws.id, "resume")
        await session.commit()
        return run.id, await autopilot_view(session, project)
    except Exception:
        await session.rollback()
        return None, await autopilot_view(session, project)


@router.post("/projects/scan-ephemeral-upload")
async def scan_ephemeral_upload(
    file: UploadFile = File(...),
    role_hint: str | None = Form(default=None),
    project_id: int | None = Form(default=None),
    source_platform: str | None = Form(default=None),
    split_multiple: bool = Form(default=True),
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    raw_buf: bytearray | None = None
    excerpt_for_llm = ""
    raw_extracted_text = ""
    file_kind = "text"
    try:
        raw_bytes = await file.read()
        raw_buf = bytearray(raw_bytes)
        del raw_bytes
        raw_extracted_text, _tree, file_kind = extract_text_from_upload_bytes(
            file.filename or "upload.txt",
            bytes(raw_buf),
        )
        dossier = scan_ephemeral_upload_bytes(
            file.filename or "upload.txt",
            bytes(raw_buf),
            role_hint=role_hint or ws.target_role,
            workspace_id=ws.id,
        )
        excerpt_for_llm = "\n".join(
            [
                str(dossier.get("summary") or ""),
                *(str(h) for h in (dossier.get("key_highlights") or [])),
                *(str(p) for p in (dossier.get("file_tree_sample") or [])[:30]),
            ]
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        if raw_buf is not None:
            if len(raw_buf):
                raw_buf[:] = b"\x00" * len(raw_buf)
            raw_buf.clear()
        await file.close()

    eff_role = role_hint or ws.target_role
    multi_dossiers: list[dict] = []
    if project_id is None and split_multiple and file_kind != "zip" and len(raw_extracted_text.strip()) >= 80:
        try:
            candidate_dossiers = extract_projects_from_text(
                raw_extracted_text,
                source_platform=(source_platform or "resume"),
                role_hint=eff_role,
                split_multiple=True,
            )
            if len(candidate_dossiers) >= 2:
                multi_dossiers = await enrich_multi_projects_with_llm(
                    raw_extracted_text,
                    candidate_dossiers,
                    workspace_id=ws.id,
                    source_platform=(source_platform or "resume"),
                    role_hint=eff_role,
                    split_multiple=True,
                )
        except ValueError:
            multi_dossiers = []

    if multi_dossiers:
        imported_projects: list[dict] = []
        all_memories: list[dict] = []
        for item_dossier in multi_dossiers:
            item_dossier["source_kind"] = "ephemeral_upload"
            item_dossier["source_filename"] = dossier.get("source_filename")
            item_dossier["file_kind"] = file_kind
            proj, mems = await _upsert_scanned_project_and_memories(
                session,
                ws,
                item_dossier,
                kind=(source_platform or "ephemeral_upload"),
            )
            imported_projects.append(_project_view(proj))
            all_memories.extend(mems)
        return {
            "imported": True,
            "project": imported_projects[0],
            "projects": imported_projects,
            "dossier": multi_dossiers[0],
            "dossiers": multi_dossiers,
            "memories_updated": all_memories,
            "raw_file_persisted": False,
        }

    dossier = await enrich_dossier_with_llm(
        dossier, excerpt_for_llm, workspace_id=ws.id, role_hint=eff_role
    )
    if source_platform:
        dossier["provider"] = source_platform
    project, memories_updated = await _upsert_scanned_project_and_memories(
        session, ws, dossier, project_id=project_id, kind=(source_platform or "ephemeral_upload"),
    )
    pv = _project_view(project)
    return {
        "imported": True,
        "project": pv,
        "projects": [pv],
        "dossier": dossier,
        "dossiers": [dossier],
        "memories_updated": memories_updated,
        "raw_file_persisted": False,
    }


@router.post("/projects/import-text")
async def import_project_text(
    body: ProjectImportTextIn,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    eff_role = body.role_hint or ws.target_role
    try:
        base_dossiers = extract_projects_from_text(
            body.text,
            source_platform=body.source_platform,
            role_hint=eff_role,
            name_override=body.name,
            source_url=(body.source_url or "").strip() or None,
            split_multiple=body.split_multiple,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    dossiers = await enrich_multi_projects_with_llm(
        body.text,
        base_dossiers,
        workspace_id=ws.id,
        source_platform=body.source_platform,
        role_hint=eff_role,
        source_url=(body.source_url or "").strip() or None,
        split_multiple=body.split_multiple and not (body.name or "").strip(),
    )
    imported_projects: list[dict] = []
    all_memories: list[dict] = []
    for item_dossier in dossiers:
        prov = str(item_dossier.get("provider") or body.source_platform or "pasted_text")
        proj, mems = await _upsert_scanned_project_and_memories(
            session,
            ws,
            item_dossier,
            repo_url=(body.source_url or "").strip() if len(dossiers) == 1 else "",
            kind=prov,
            name_override=body.name if len(dossiers) == 1 else None,
        )
        imported_projects.append(_project_view(proj))
        all_memories.extend(mems)
    return {
        "imported": True,
        "source_platform": body.source_platform,
        "project": imported_projects[0],
        "projects": imported_projects,
        "dossier": dossiers[0],
        "dossiers": dossiers,
        "memories_updated": all_memories,
    }


@router.post("/projects/scan-url")
async def scan_project_url(
    body: ProjectScanUrlIn,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    try:
        dossier = await scan_external_project_url(
            body.url,
            role_hint=body.role_hint or ws.target_role,
            workspace_id=ws.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    provider = str(dossier.get("provider") or "portfolio")
    category = str(dossier.get("category") or ("code_repo" if provider in ("github", "gitcode", "gitee", "gitlab", "bitbucket") else "showcase"))
    fetch_status = str(dossier.get("fetch_status") or ("live" if dossier.get("fetch_mode") == "live" else "fetch_failed"))

    # Never pollute the workspace with fake empty records when LinkedIn / CN job sites hit auth-wall or anti-bot WAF.
    if fetch_status in ("auth_required", "anti_bot_blocked") and category != "code_repo":
        return {
            "imported": False,
            "project": None,
            "projects": [],
            "dossier": dossier,
            "memories_updated": [],
            "deep_scan_run_id": None,
            "autopilot": None,
            "fetch_status": fetch_status,
            "fetch_warning": str(dossier.get("fetch_warning") or ""),
            "platform_guidance": str(dossier.get("platform_guidance") or ""),
            "fallback_actions": list(dossier.get("fallback_actions") or ["paste_text", "upload_resume"]),
        }

    if fetch_status == "live":
        excerpt = str(dossier.get("raw_excerpt") or "").strip() or "\n".join(
            [str(dossier.get("summary") or ""), *(str(h) for h in (dossier.get("key_highlights") or []))]
        )
        dossier = await enrich_dossier_with_llm(
            dossier,
            excerpt,
            workspace_id=ws.id,
            role_hint=body.role_hint or ws.target_role,
        )

    project, memories_updated = await _upsert_scanned_project_and_memories(
        session,
        ws,
        dossier,
        repo_url=dossier.get("repo_url") or body.url.strip(),
        owner=dossier.get("owner") or "",
        repo=dossier.get("repo") or "",
        kind=provider,
        name_override=body.name,
    )
    run_id, autopilot = await _enqueue_deep_repo_analysis(
        session,
        ws,
        project,
        acknowledge_source_transfer=bool(body.acknowledge_source_transfer),
    )
    proj_view = {**_project_view(project), "autopilot": autopilot}
    return {
        "imported": True,
        "project": proj_view,
        "projects": [proj_view],
        "dossier": dossier,
        "memories_updated": memories_updated,
        "deep_scan_run_id": run_id,
        "autopilot": autopilot,
        "fetch_status": fetch_status,
        "fetch_warning": str(dossier.get("fetch_warning") or ""),
        "platform_guidance": str(dossier.get("platform_guidance") or ""),
        "fallback_actions": list(dossier.get("fallback_actions") or []),
    }


@router.post("/projects/{project_id}/resync")
async def resync_project(
    project_id: int,
    body: ProjectResyncIn | None = Body(default=None),
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    p = await _get_project(session, ws, project_id)
    source_url = (p.repo_url or (p.meta or {}).get("source_url") or "").strip()
    if not source_url:
        raise HTTPException(status_code=422, detail="该项目未绑定在线链接，无法执行同步")
    try:
        dossier = await scan_external_project_url(
            source_url,
            role_hint=ws.target_role,
            workspace_id=ws.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    fetch_status = str(dossier.get("fetch_status") or ("live" if dossier.get("fetch_mode") == "live" else "fetch_failed"))
    if fetch_status == "live":
        excerpt = str(dossier.get("raw_excerpt") or "").strip() or "\n".join(
            [str(dossier.get("summary") or ""), *(str(h) for h in (dossier.get("key_highlights") or []))]
        )
        dossier = await enrich_dossier_with_llm(
            dossier,
            excerpt,
            workspace_id=ws.id,
            role_hint=ws.target_role,
        )

    project, memories_updated = await _upsert_scanned_project_and_memories(
        session,
        ws,
        dossier,
        project_id=p.id,
        repo_url=dossier.get("repo_url") or source_url,
        owner=dossier.get("owner") or p.owner,
        repo=dossier.get("repo") or p.repo,
        kind=dossier.get("provider") or project_kind(p),
        name_override=p.name,
    )
    run_id, autopilot = await _enqueue_deep_repo_analysis(
        session,
        ws,
        project,
        force_new=False,
        acknowledge_source_transfer=bool(body and body.acknowledge_source_transfer),
    )
    proj_view = {**_project_view(project), "autopilot": autopilot}
    return {
        "project": proj_view,
        "dossier": dossier,
        "memories_updated": memories_updated,
        "deep_scan_run_id": run_id,
        "autopilot": autopilot,
        "fetch_status": fetch_status,
        "fetch_warning": str(dossier.get("fetch_warning") or ""),
        "platform_guidance": str(dossier.get("platform_guidance") or ""),
        "fallback_actions": list(dossier.get("fallback_actions") or []),
    }


@router.get("/projects/{project_id}/scans")
async def list_scans(
    project_id: int,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    p = await _get_project(session, ws, project_id)
    scans = (
        await session.execute(select(ProjectScan).where(ProjectScan.project_id == p.id).order_by(ProjectScan.id.desc()))
    ).scalars().all()
    return {"items": [_scan_view(s) for s in scans]}


@router.get("/projects/{project_id}/findings")
async def list_findings(
    project_id: int,
    scan_id: int | None = None,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    p = await _get_project(session, ws, project_id)
    if scan_id is not None:
        sid = scan_id
    else:
        s = (
            await session.execute(
                select(ProjectScan).where(ProjectScan.project_id == p.id, ProjectScan.status == "SUCCESS").order_by(ProjectScan.id.desc()).limit(1)
            )
        ).scalar_one_or_none()
        if not s:
            return {"items": [], "coverage": None, "stats": {}}
        sid = s.id
    scan = (await session.execute(select(ProjectScan).where(
        ProjectScan.id == sid, ProjectScan.project_id == p.id, ProjectScan.workspace_id == ws.id,
    ))).scalar_one_or_none()
    if scan is None:
        raise HTTPException(status_code=404, detail="project scan not found")
    items = (
        await session.execute(select(ProjectFinding).where(
            ProjectFinding.scan_id == sid, ProjectFinding.project_id == p.id, ProjectFinding.workspace_id == ws.id,
        ).order_by(ProjectFinding.id))
    ).scalars().all()
    return {
        "items": [
            {
                "id": f.id, "domain": f.domain, "level": f.level, "title": f.title,
                "detail": f.detail, "file_path": f.file_path, "evidence_ref": f.evidence_ref,
            }
            for f in items
        ],
        "coverage": coverage_for_scan(scan.stats),
        "stats": (scan.stats or {}).get("stats", {}) if scan else {},
    }
