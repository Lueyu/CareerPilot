"""T0 Read-Only Workspace Configuration Inspector (`inspect_workspace_config`)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.ai.llm.model_registry import get_llm_registry, mask_llm_registry_for_api
from app.domains.config_control import (
    get_github_connection_status,
    get_llm_runtime_config,
    inspect_benchmark_state,
    list_config_audits,
)
from app.domains.study.agent_tools.config_tools.helpers import build_status_card
from app.models import (
    AppSetting,
    KnowledgeDocument,
    MemoryItem,
    PodcastEpisode,
    Project,
    Question,
    StudyNote,
    StudySession,
    Workspace,
)
from app.models.auth import AuthAccount
from app.models.workspace import User


class InspectWorkspaceConfigArgs(StrictToolArgs):
    domain: Literal[
        "overview",
        "models",
        "github",
        "projects",
        "benchmark",
        "library",
        "workspace",
        "audit_log",
    ] = Field(
        default="overview",
        description="Configuration domain to inspect: overview | models | github | projects | benchmark | library | workspace | audit_log.",
    )


async def _exec_inspect_workspace_config(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: InspectWorkspaceConfigArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    srow = await session.get(StudySession, ctx.session_id) if ctx.session_id else None
    dom = args.domain

    if dom == "models":
        scope_ws_id = None if ctx.is_owner else ws.id
        reg = await get_llm_registry(workspace_id=scope_ws_id, session=session)
        masked = mask_llm_registry_for_api(reg)
        runtime = get_llm_runtime_config(ws, srow)
        billing_row = await session.get(AppSetting, "llm_billing") if ctx.is_owner else None
        billing = dict(billing_row.value or {}) if billing_row and isinstance(billing_row.value, dict) else {}
        providers_summary = [
            f"{p.get('name') or p.get('id')} ({'已配Key' if p.get('api_key_set') else '未配Key'}, {len(p.get('models') or [])}模型)"
            for p in (masked.get("providers") or [])[:6]
        ]
        card = build_status_card(
            domain="models",
            title="模型与 Token 运行配置",
            summary=f"作用域：{'全局（管理员）' if ctx.is_owner else '当前工作区 BYOK'}",
            items=[
                {"label": "默认主模型", "value": str(masked.get("default_model_id") or "默认环境模型")},
                {"label": "快速后台模型", "value": str(masked.get("fast_model_id") or "未指定")},
                {"label": "当前会话模型", "value": str((srow.context or {}).get("active_model_id") or "跟随默认") if srow else "跟随默认"},
                {"label": "思考模式 / 输出档位", "value": f"{runtime['thinking_mode']} / {runtime['output_budget_preset']} (上限 {runtime['effective_max_output_tokens']} tokens)"},
                {"label": "已接 Provider", "value": "；".join(providers_summary) or "暂无自定义 Provider"},
                *(
                    [{"label": "每日费用预算", "value": f"¥{billing.get('daily_budget_cny')} ({billing.get('billing_mode', 'metered')})"}]
                    if ctx.is_owner and billing
                    else []
                ),
            ],
            link_to="/settings?tab=models",
            link_label="打开模型设置",
        )
        return {
            "ok": True,
            "domain": "models",
            "is_owner": ctx.is_owner,
            "registry": masked,
            "runtime": runtime,
            "session_model_id": (srow.context or {}).get("active_model_id") if srow else None,
            "billing": billing if ctx.is_owner else None,
            "_ui_config_card": card,
        }

    if dom == "github":
        gh = await get_github_connection_status(
            session,
            workspace_id=ws.id,
            account_id=ctx.account_id,
            is_owner=ctx.is_owner,
        )
        gitcode_row = await session.get(AppSetting, f"gitcode:{ws.id}")
        card = build_status_card(
            domain="github",
            title="GitHub / GitCode 连接状态",
            summary="已连接" if gh["connected"] else "尚未连接私人仓库令牌",
            items=[
                {"label": "GitHub 状态", "value": f"已连接（{gh['source']} · {gh.get('github_login') or gh.get('token_hint') or 'OK'}）" if gh["connected"] else "未连接（仅可导入公开仓）"},
                {"label": "GitHub OAuth 支持", "value": "可用" if gh["oauth_available"] else "未启用（可使用安全 PAT 卡片）"},
                {"label": "GitCode 状态", "value": "已配置工作区 Token" if gitcode_row else "未配置"},
            ],
            link_to="/library/projects",
            link_label="管理项目库",
        )
        return {
            "ok": True,
            "domain": "github",
            "github": gh,
            "gitcode_connected": gitcode_row is not None,
            "_ui_config_card": card,
        }

    if dom == "projects":
        projs = (
            await session.scalars(
                select(Project)
                .where(Project.workspace_id == ws.id, Project.archived_at.is_(None))
                .order_by(Project.id.desc())
                .limit(15)
            )
        ).all()
        bound_id = (srow.context or {}).get("project_id") if srow else None
        card = build_status_card(
            domain="projects",
            title=f"项目档案库（共 {len(projs)} 个）",
            summary=f"当前会话绑定项目 ID：{bound_id or '未绑定'}",
            items=[
                {"label": f"#{p.id} {p.name}", "value": (p.repo_url or p.kind or "manual")[:100]}
                for p in projs[:8]
            ] or [{"label": "状态", "value": "暂无项目，可发链接或让我帮你连接 GitHub 导入"}],
            link_to="/library/projects",
            link_label="查看全部项目",
        )
        return {
            "ok": True,
            "domain": "projects",
            "bound_project_id": bound_id,
            "projects": [
                {"id": p.id, "name": p.name, "repo_url": p.repo_url, "kind": p.kind, "branch": p.branch}
                for p in projs
            ],
            "_ui_config_card": card,
        }

    if dom == "benchmark":
        bm = await inspect_benchmark_state(session, ws)
        card = build_status_card(
            domain="benchmark",
            title="能力对标与岗位标准",
            summary=f"{bm['target_role']} · {bm['target_level']}（{bm['industry_key']}）",
            items=[
                {
                    "label": f"{s['name']} ({s['weight_pct']}%)",
                    "value": f"目标 L{s['target_level']} · 实测 {('L' + str(round(s['measured_level'], 1))) if s['measured_level'] is not None else 'UNKNOWN'}"
                    + (f" · 侧重：{s['focus_notes'][:40]}" if s.get("focus_notes") else ""),
                }
                for s in bm["skills"][:8]
            ],
            link_to="/competency",
            link_label="打开能力对标页",
        )
        return {"ok": True, "domain": "benchmark", "benchmark": bm, "_ui_config_card": card}

    if dom == "library":
        kb_cnt = int(await session.scalar(select(func.count(KnowledgeDocument.id)).where(KnowledgeDocument.workspace_id == ws.id)) or 0)
        q_cnt = int(await session.scalar(select(func.count(Question.id)).where(Question.workspace_id == ws.id)) or 0)
        note_cnt = int(await session.scalar(select(func.count(StudyNote.id)).where(StudyNote.workspace_id == ws.id)) or 0)
        pod_cnt = int(await session.scalar(select(func.count(PodcastEpisode.id)).where(PodcastEpisode.workspace_id == ws.id)) or 0)
        mem_cnt = int(
            await session.scalar(
                select(func.count(MemoryItem.id)).where(
                    MemoryItem.workspace_id == ws.id,
                    MemoryItem.status == MemoryItem.STATUS_ACTIVE,
                )
            )
            or 0
        )
        card = build_status_card(
            domain="library",
            title="资料库内容总览",
            summary="支持直接通过自然语言上传、改标签、合题、写笔记或生成播客",
            items=[
                {"label": "知识库文档 (RAG)", "value": f"{kb_cnt} 份"},
                {"label": "自有题库", "value": f"{q_cnt} 题"},
                {"label": "学习笔记", "value": f"{note_cnt} 篇"},
                {"label": "通勤播客集数", "value": f"{pod_cnt} 集"},
                {"label": "活跃长期记忆", "value": f"{mem_cnt} 条"},
            ],
            link_to="/library/materials",
            link_label="打开资料库",
        )
        return {
            "ok": True,
            "domain": "library",
            "counts": {"knowledge_docs": kb_cnt, "questions": q_cnt, "notes": note_cnt, "podcasts": pod_cnt, "memories": mem_cnt},
            "_ui_config_card": card,
        }

    if dom == "audit_log":
        audits = await list_config_audits(session, ws.id, limit=12)
        card = build_status_card(
            domain="audit_log",
            title="最近自然语言配置变更审计",
            summary=f"最近 {len(audits)} 条记录（支持撤销的条目可回滚）",
            items=[
                {
                    "label": f"#{a['id']} [{a['risk_tier']}] {a['domain']}",
                    "value": f"{a['summary']}" + ("（已撤销）" if a.get("undone_at") else ""),
                }
                for a in audits[:8]
            ] or [{"label": "记录", "value": "暂无配置变更记录"}],
        )
        return {"ok": True, "domain": "audit_log", "items": audits, "_ui_config_card": card}

    # overview or workspace
    acct = await session.get(AuthAccount, ctx.account_id) if ctx.account_id else None
    user_row = await session.get(User, acct.user_id) if acct else None
    gh = await get_github_connection_status(session, workspace_id=ws.id, account_id=ctx.account_id, is_owner=ctx.is_owner)
    runtime = get_llm_runtime_config(ws, srow)
    card = build_status_card(
        domain="workspace",
        title=f"工作区「{ws.name}」配置概览",
        summary=f"身份：{'管理员 Owner' if ctx.is_owner else '标准用户'} · slug={ws.slug}",
        items=[
            {"label": "目标岗位与职级", "value": f"{ws.target_role} · {ws.target_level}"},
            {"label": "展示昵称", "value": (acct.display_name if acct else None) or (user_row.display_name if user_row else "本地所有者")},
            {"label": "模型思考 / 输出档位", "value": f"{runtime['thinking_mode']} / {runtime['output_budget_preset']} ({runtime['effective_max_output_tokens']}t)"},
            {"label": "GitHub 仓库连接", "value": f"已连接（{gh['source']}）" if gh["connected"] else "未连接"},
        ],
        link_to="/settings",
        link_label="打开设置中心",
    )
    return {
        "ok": True,
        "domain": dom,
        "workspace": {"id": ws.id, "slug": ws.slug, "name": ws.name, "target_role": ws.target_role, "target_level": ws.target_level, "industry_key": getattr(ws, "industry_key", "tech_ai")},
        "account": {"display_name": acct.display_name, "email": user_row.email if user_row else None, "is_owner": ctx.is_owner} if acct else {"is_owner": ctx.is_owner},
        "github_connected": gh["connected"],
        "runtime": runtime,
        "_ui_config_card": card,
    }


INSPECT_WORKSPACE_CONFIG_SPEC = AgentToolSpec(
    name="inspect_workspace_config",
    description=(
        "Read-only T0 inspector for InterviewBuddy settings (models/tokens/routing/budget, GitHub/GitCode status, "
        "projects, competency benchmarks, library counts, workspace profile, or recent config audit log). All secrets are masked."
    ),
    args_model=InspectWorkspaceConfigArgs,
    side_effect_level="READ_ONLY",
    handler=_exec_inspect_workspace_config,
)
