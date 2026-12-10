"""Projects & GitHub/GitCode connector NL configuration tool + HITL committers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.config_control import (
    get_github_connection_status,
    list_github_repos_for_user,
    record_config_audit,
)
from app.domains.project.import_persistence import enqueue_deep_repo_analysis_domain
from app.domains.study.agent_tools.config_tools.helpers import (
    build_audit_receipt_card,
    build_diff_row,
    persist_config_proposal,
)
from app.models import AppSetting, Project, StudySession, ToolInvocation, Workspace


class ManageProjectsAndGithubArgs(StrictToolArgs):
    action: Literal[
        "connect_github",
        "list_github_repos",
        "open_gitcode_token_card",
        "open_resume_upload_card",
        "update_project_profile",
        "bind_session_project",
        "propose_deep_scan",
        "propose_autopilot_settings",
        "propose_archive_project",
    ] = Field(description="Project & repository connection action.")
    query: str = Field(default="", max_length=120, description="Optional repo search filter for list_github_repos.")
    project_id: int | None = Field(default=None, gt=0, description="Target project ID (if omitted, resolves by project_name or bound project).")
    project_name: str | None = Field(default=None, max_length=120, description="Optional project name to match.")
    unbind: bool = Field(default=False, description="For bind_session_project: set true to unbind current project.")
    background: str | None = Field(default=None, max_length=3000)
    role: str | None = Field(default=None, max_length=500)
    responsibilities: str | None = Field(default=None, max_length=3000)
    stack: str | None = Field(default=None, max_length=500)
    decisions: str | None = Field(default=None, max_length=3000)
    challenges: str | None = Field(default=None, max_length=3000)
    outcomes: str | None = Field(default=None, max_length=3000)
    boundaries: str | None = Field(default=None, max_length=2000)
    autopilot_enabled: bool | None = Field(default=None)
    max_model_calls: int | None = Field(default=None, ge=1, le=500)
    check_interval_hours: int | None = Field(default=None, ge=1, le=720)


async def _resolve_project(
    session: AsyncSession,
    workspace_id: int,
    *,
    project_id: int | None,
    project_name: str | None,
    fallback_id: int | None,
) -> Project | None:
    if project_id:
        return await session.scalar(
            select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id, Project.archived_at.is_(None))
        )
    if project_name:
        rows = (
            await session.scalars(
                select(Project).where(Project.workspace_id == workspace_id, Project.archived_at.is_(None))
            )
        ).all()
        low = project_name.strip().lower()
        exact = next((p for p in rows if p.name.strip().lower() == low), None)
        if exact:
            return exact
        fuzzy = next((p for p in rows if low in p.name.strip().lower()), None)
        if fuzzy:
            return fuzzy
    if fallback_id:
        return await session.scalar(
            select(Project).where(Project.id == fallback_id, Project.workspace_id == workspace_id, Project.archived_at.is_(None))
        )
    return None


async def _exec_manage_projects_and_github(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: ManageProjectsAndGithubArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    act = args.action
    if act in ("connect_github", "list_github_repos"):
        gh_data = await list_github_repos_for_user(
            session,
            workspace_id=ws.id,
            account_id=ctx.account_id,
            is_owner=ctx.is_owner,
            query=args.query,
            limit=20,
        )
        redirect_path = f"/chat/{ctx.session_id}" if ctx.session_id else "/chat"
        card = {
            "kind": "github_connect",
            "title": "连接 GitHub 并导入项目仓库",
            "summary": (
                f"已连接 GitHub（{gh_data.get('github_login') or gh_data.get('source')}），勾选任意公开或私有仓库即可一键导入。"
                if gh_data.get("connected")
                else "支持一键 GitHub OAuth 仓库授权（返回当前对话）或内联安全输入 Personal Access Token（Fernet 加密）。"
            ),
            "connected": bool(gh_data.get("connected")),
            "source": gh_data.get("source"),
            "github_login": gh_data.get("github_login"),
            "token_hint": gh_data.get("token_hint") or "",
            "oauth_available": bool(gh_data.get("oauth_available")),
            "can_use_oauth": bool(gh_data.get("can_use_oauth")),
            "oauth_start_url": f"/api/v1/auth/oauth/github/start?intent=github_repo&redirect_to={redirect_path}",
            "repos": gh_data.get("repos") or [],
            "error": gh_data.get("error"),
        }
        return {
            "ok": True,
            "status": "ok" if gh_data.get("connected") else "card_opened",
            "connected": bool(gh_data.get("connected")),
            "repo_count": len(gh_data.get("repos") or []),
            "repos_preview": [r["full_name"] for r in (gh_data.get("repos") or [])[:10]],
            "_ui_config_card": card,
        }

    if act == "open_gitcode_token_card":
        return {
            "ok": True,
            "status": "card_opened",
            "_ui_config_card": {
                "kind": "secret_form",
                "secret_target": "gitcode_pat",
                "title": "安全配置 GitCode 访问令牌",
                "summary": "用于导入或深扫你的私有 GitCode 仓库；令牌经 Fernet 加密保存。",
                "is_owner": ctx.is_owner,
            },
        }

    if act == "open_resume_upload_card":
        return {
            "ok": True,
            "status": "card_opened",
            "_ui_config_card": {
                "kind": "upload_handoff",
                "upload_target": "ephemeral_project_upload",
                "title": "上传简历 / 项目压缩包（零落盘阅后即焚解析）",
                "summary": "支持 PDF / DOCX / Markdown / ZIP，内存提取项目档案与技术栈，原始文件不落盘。",
                "accept": ".pdf,.docx,.md,.markdown,.txt,.zip",
            },
        }

    if act == "bind_session_project":
        srow = await session.get(StudySession, ctx.session_id) if ctx.session_id else None
        if srow is None or srow.workspace_id != ws.id:
            return {"ok": False, "status": "error", "error_code": "session_not_found"}
        prev_pid = (srow.context or {}).get("project_id")
        if args.unbind:
            srow.context = {**(srow.context or {}), "project_id": None}
            new_pid = None
            label = "已解除当前会话的项目绑定"
        else:
            proj = await _resolve_project(session, ws.id, project_id=args.project_id, project_name=args.project_name, fallback_id=None)
            if proj is None:
                return {"ok": False, "status": "error", "error_code": "project_not_found", "recovery_hint": "Call inspect_workspace_config(domain='projects') to see available project IDs/names."}
            srow.context = {**(srow.context or {}), "project_id": proj.id}
            new_pid = proj.id
            label = f"已将当前会话绑定至项目「{proj.name}」"
        audit = await record_config_audit(
            session,
            workspace_id=ws.id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            actor_account_id=ctx.account_id,
            domain="projects",
            action="bind_session_project",
            risk_tier="T1",
            summary=label,
            before={"project_id": prev_pid},
            after={"project_id": new_pid},
            undo_supported=True,
        )
        return {
            "ok": True,
            "status": "applied",
            "project_id": new_pid,
            "audit_id": audit.id,
            "_ui_config_card": build_audit_receipt_card(audit_id=audit.id, domain="projects", title="项目绑定已更新", summary=label),
            "_client_effects": [{"type": "refresh_context"}],
        }

    proj = await _resolve_project(session, ws.id, project_id=args.project_id, project_name=args.project_name, fallback_id=ctx.project_id)
    if act != "propose_autopilot_settings" and proj is None:
        return {"ok": False, "status": "error", "error_code": "project_not_found", "recovery_hint": "Call inspect_workspace_config(domain='projects') first."}

    if act == "update_project_profile":
        assert proj is not None
        meta = dict(proj.meta or {})
        prev_profile = dict(meta.get("profile") or {})
        next_profile = dict(prev_profile)
        changed_details: list[dict[str, str]] = []
        for field_name in ("background", "role", "responsibilities", "stack", "decisions", "challenges", "outcomes", "boundaries"):
            val = getattr(args, field_name)
            if val is not None:
                next_profile[field_name] = val.strip()
                changed_details.append({"label": field_name, "value": val.strip()[:120]})
        if not changed_details:
            return {"ok": False, "status": "error", "error_code": "no_profile_fields", "recovery_hint": "Provide at least one project profile field."}
        meta["profile"] = next_profile
        proj.meta = meta
        audit = await record_config_audit(
            session,
            workspace_id=ws.id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            actor_account_id=ctx.account_id,
            domain="projects",
            action="update_project_profile",
            risk_tier="T1",
            target_ref=f"project:{proj.id}",
            summary=f"更新项目「{proj.name}」档案说明（{len(changed_details)} 项）",
            before={"project_id": proj.id, "profile": prev_profile},
            after={"project_id": proj.id, "profile": next_profile},
            undo_supported=True,
        )
        return {
            "ok": True,
            "status": "applied",
            "project_id": proj.id,
            "audit_id": audit.id,
            "_ui_config_card": build_audit_receipt_card(
                audit_id=audit.id,
                domain="projects",
                title=f"已更新项目「{proj.name}」背景信息",
                summary=f"修改字段：{', '.join(d['label'] for d in changed_details)}",
                details=changed_details[:6],
            ),
            "_client_effects": [{"type": "refresh_context"}],
        }

    if act == "propose_deep_scan":
        assert proj is not None
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_project_deep_scan",
            title=f"授权并启动「{proj.name}」9 阶段深度源码扫描",
            summary="批准即表示你明确授权将脱敏后的仓库源码发送给已配置的 LLM 进行 9 阶段深度架构与面试考点分析。",
            arguments={"project_id": proj.id, "project_name": proj.name},
            diff_fields=[
                build_diff_row("目标项目", proj.name, proj.repo_url or proj.name),
                build_diff_row("源码传输授权", "未授权", "明确同意脱敏传输给已配置模型"),
            ],
            risk_tier="T2",
        )

    if act == "propose_autopilot_settings":
        key = f"project-autopilot:{ws.id}"
        row = await session.get(AppSetting, key)
        cur = dict(row.value or {}) if row and isinstance(row.value, dict) else {}
        diffs = []
        if args.autopilot_enabled is not None:
            diffs.append(build_diff_row("自动巡检深扫开关", cur.get("enabled", False), args.autopilot_enabled))
        if args.max_model_calls is not None:
            diffs.append(build_diff_row("单次最大模型调用数", (cur.get("budget") or {}).get("max_model_calls", 120), args.max_model_calls))
        if args.check_interval_hours is not None:
            diffs.append(build_diff_row("巡检间隔(小时)", cur.get("check_interval_hours", 24), args.check_interval_hours))
        if not diffs:
            return {"ok": False, "status": "error", "error_code": "no_autopilot_fields"}
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_project_autopilot_settings",
            title="修改项目 Autopilot 自动深扫与预算配置",
            summary="更新工作区项目源码自动扫描策略与调用预算。",
            arguments={
                "enabled": args.autopilot_enabled,
                "max_model_calls": args.max_model_calls,
                "check_interval_hours": args.check_interval_hours,
            },
            diff_fields=diffs,
            risk_tier="T2",
        )

    # propose_archive_project (T3)
    assert proj is not None
    return await persist_config_proposal(
        session,
        ctx=ctx,
        committer_name="propose_archive_project",
        title=f"归档删除项目：{proj.name}",
        summary=f"高危操作：将归档项目「{proj.name}」并暂停关联分析。请输入项目名称确认。",
        arguments={"project_id": proj.id, "project_name": proj.name},
        diff_fields=[build_diff_row("项目状态", f"活跃（{proj.name}）", "已归档移除")],
        risk_tier="T3",
        confirm_phrase=proj.name,
    )


async def commit_project_deep_scan(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    pid = int((inv.arguments_json or {}).get("project_id") or 0)
    ws = await session.get(Workspace, inv.workspace_id)
    proj = await session.scalar(select(Project).where(Project.id == pid, Project.workspace_id == inv.workspace_id))
    if ws is None or proj is None:
        raise HTTPException(404, "项目不存在。")
    run_id = await enqueue_deep_repo_analysis_domain(session, ws, proj, acknowledge_source_transfer=True)
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="projects",
        action="start_project_deep_scan",
        risk_tier="T2",
        target_ref=f"project:{proj.id}",
        summary=f"启动项目「{proj.name}」深度源码分析（run #{run_id}）",
        undo_supported=False,
    )
    return {"entity": "project_deep_scan", "project_id": proj.id, "run_id": run_id, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_project_autopilot_settings(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    args = dict(inv.arguments_json or {})
    key = f"project-autopilot:{inv.workspace_id}"
    row = await session.get(AppSetting, key)
    cur = dict(row.value or {}) if row and isinstance(row.value, dict) else {}
    if args.get("enabled") is not None:
        cur["enabled"] = bool(args["enabled"])
        if cur["enabled"]:
            cur["consent_version"] = "v1"
            cur["consented_at"] = now.isoformat()
    budget = dict(cur.get("budget") or {})
    if args.get("max_model_calls") is not None:
        budget["max_model_calls"] = int(args["max_model_calls"])
    cur["budget"] = budget
    if args.get("check_interval_hours") is not None:
        cur["check_interval_hours"] = int(args["check_interval_hours"])
    if row is None:
        session.add(AppSetting(key=key, value=cur))
    else:
        row.value = cur
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="projects",
        action="update_project_autopilot",
        risk_tier="T2",
        summary="更新项目 Autopilot 自动深扫配置",
        after=cur,
        undo_supported=False,
    )
    return {"entity": "project_autopilot", "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_archive_project(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    pid = int((inv.arguments_json or {}).get("project_id") or 0)
    proj = await session.scalar(select(Project).where(Project.id == pid, Project.workspace_id == inv.workspace_id))
    if proj is None:
        raise HTTPException(404, "项目不存在。")
    proj.archived_at = now
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="projects",
        action="archive_project",
        risk_tier="T3",
        target_ref=f"project:{proj.id}",
        summary=f"归档移除项目「{proj.name}」",
        undo_supported=False,
    )
    return {"entity": "project_archived", "project_id": proj.id, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


MANAGE_PROJECTS_TOOL_SPEC = AgentToolSpec(
    name="manage_projects_and_github",
    description=(
        "Connect GitHub (OAuth repo picker + encrypted PAT card), list connected GitHub repos, configure GitCode PAT card, "
        "open ephemeral resume/ZIP upload card, edit project dossier profile, bind/unbind session project, "
        "or propose 9-stage deep scan, autopilot budget settings, or T3 project archival."
    ),
    args_model=ManageProjectsAndGithubArgs,
    side_effect_level="AUTONOMOUS_MEMORY_WRITE",
    handler=_exec_manage_projects_and_github,
)
