"""Competency benchmark & rubric focus NL tool + HITL committers (preserves SkillState evidence immutability)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.bank.taxonomy import normalize_industry_key, sync_workspace_skills_from_profile
from app.domains.config_control import (
    inspect_benchmark_state,
    record_config_audit,
    update_skill_targets_and_focus,
)
from app.domains.study.agent_tools.config_tools.helpers import (
    build_diff_row,
    build_status_card,
    persist_config_proposal,
)
from app.models import LearningTask, Skill, ToolInvocation, Workspace


class SkillTargetUpdateItem(StrictToolArgs):
    skill: str = Field(min_length=1, max_length=120, description="Competency domain name or key (e.g. 'RAG 与知识检索架构' or 'rag').")
    target_level: float | None = Field(default=None, ge=1.0, le=5.0, description="Target benchmark level (1.0 - 5.0).")
    weight_pct: int | None = Field(default=None, ge=1, le=90, description="Relative weight percentage (auto-normalized to 100 across all domains).")
    focus_notes: str | None = Field(default=None, max_length=1000, description="Custom rubric emphasis / evaluation focus notes for this competency domain.")


class ManageCompetencyBenchmarkArgs(StrictToolArgs):
    action: Literal[
        "inspect",
        "propose_update_profile",
        "propose_update_domains",
        "propose_update_skill_targets",
        "propose_create_learning_task",
    ] = Field(description="Competency benchmark action (never alters measured SkillState scores).")
    target_role: str | None = Field(default=None, max_length=160)
    target_level: str | None = Field(default=None, max_length=32)
    industry_key: str | None = Field(default=None, max_length=48)
    custom_level_label: str | None = Field(default=None, max_length=64)
    domains: list[str] | None = Field(default=None, min_length=1, max_length=8, description="1 to 8 custom competency domain names.")
    skill_updates: list[SkillTargetUpdateItem] | None = Field(default=None, max_length=8)
    task_title: str | None = Field(default=None, max_length=200)
    task_skill_key: str | None = Field(default=None, max_length=64)
    task_est_minutes: int = Field(default=30, ge=10, le=180)
    task_due_in_days: int = Field(default=2, ge=0, le=60)


async def _exec_manage_competency_benchmark(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: ManageCompetencyBenchmarkArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    act = args.action
    bm = await inspect_benchmark_state(session, ws)

    if act == "inspect":
        return {
            "ok": True,
            "benchmark": bm,
            "_ui_config_card": build_status_card(
                domain="benchmark",
                title="当前能力对标标准",
                summary=f"{bm['target_role']} · {bm['target_level']}（仅可改目标标准，实测分由作答证据驱动）",
                items=[
                    {
                        "label": f"{s['name']} ({s['weight_pct']}%)",
                        "value": f"目标 L{s['target_level']} · 实测 {('L' + str(round(s['measured_level'], 1))) if s['measured_level'] is not None else 'UNKNOWN'}",
                    }
                    for s in bm["skills"][:8]
                ],
                link_to="/competency",
                link_label="查看完整能力雷达",
            ),
        }

    if act == "propose_update_profile":
        diffs = []
        if args.target_role is not None:
            diffs.append(build_diff_row("目标岗位", bm["target_role"], args.target_role))
        if args.target_level is not None:
            diffs.append(build_diff_row("目标职级", bm["target_level"], args.target_level))
        if args.industry_key is not None:
            diffs.append(build_diff_row("目标行业", bm["industry_key"], normalize_industry_key(args.industry_key)))
        if args.custom_level_label is not None:
            diffs.append(build_diff_row("自定义职级标签", bm.get("custom_level_label"), args.custom_level_label))
        if not diffs:
            return {"ok": False, "status": "error", "error_code": "no_profile_changes"}
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_benchmark_profile_update",
            title="更新目标岗位、职级与行业对标",
            summary="将更新工作区目标对标画像并同步能力维度，不影响已有作答评测记录。",
            arguments={
                "target_role": args.target_role,
                "target_level": args.target_level,
                "industry_key": normalize_industry_key(args.industry_key) if args.industry_key else None,
                "custom_level_label": args.custom_level_label,
            },
            diff_fields=diffs,
            risk_tier="T2",
        )

    if act == "propose_update_domains":
        clean_domains = [d.strip()[:80] for d in (args.domains or []) if d.strip()][:8]
        if not clean_domains:
            return {"ok": False, "status": "error", "error_code": "missing_domains"}
        old_names = "、".join(s["name"] for s in bm["skills"])
        new_names = "、".join(clean_domains)
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_benchmark_domains_update",
            title=f"重构能力对标维度（{len(clean_domains)} 个维度）",
            summary="将替换工作区核心能力对标维度列表，权重自动重新分配至 100%。",
            arguments={"domains": clean_domains},
            diff_fields=[build_diff_row("能力维度", old_names, new_names)],
            risk_tier="T2",
        )

    if act == "propose_update_skill_targets":
        if not args.skill_updates:
            return {"ok": False, "status": "error", "error_code": "missing_skill_updates"}
        diffs = []
        serialized_updates = [u.model_dump(mode="json") for u in args.skill_updates]
        for u in args.skill_updates:
            parts = []
            if u.target_level is not None:
                parts.append(f"目标线 L{u.target_level}")
            if u.weight_pct is not None:
                parts.append(f"权重 {u.weight_pct}%")
            if u.focus_notes is not None:
                parts.append(f"考察侧重：{u.focus_notes[:60]}")
            diffs.append(build_diff_row(f"能力域：{u.skill}", "当前标准", " · ".join(parts) or "无改动"))
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_benchmark_targets_update",
            title="定制能力域目标线、权重与考察侧重点",
            summary="仅调整对标基准与考察侧重说明，绝不篡改已评测掌握度（SkillState）。",
            arguments={"updates": serialized_updates},
            diff_fields=diffs,
            risk_tier="T2",
        )

    # propose_create_learning_task
    if not args.task_title:
        return {"ok": False, "status": "error", "error_code": "missing_task_title"}
    return await persist_config_proposal(
        session,
        ctx=ctx,
        committer_name="propose_create_learning_task",
        title=f"新增学习任务：{args.task_title}",
        summary=f"预计 {args.task_est_minutes} 分钟，{args.task_due_in_days} 天内到期。",
        arguments={
            "title": args.task_title,
            "skill_key": args.task_skill_key or (bm["skills"][0]["key"] if bm["skills"] else "agent"),
            "est_minutes": args.task_est_minutes,
            "due_in_days": args.task_due_in_days,
        },
        diff_fields=[build_diff_row("新学习任务", "未安排", f"{args.task_title} ({args.task_est_minutes}min)")],
        risk_tier="T2",
    )


async def commit_benchmark_profile_update(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    ws = await session.get(Workspace, inv.workspace_id)
    if ws is None:
        raise HTTPException(404, "Workspace not found")
    prefs = dict(ws.preferences or {})
    onb = dict(prefs.get("onboarding") or {})
    before = {
        "target_role": ws.target_role,
        "target_level": ws.target_level,
        "industry_key": getattr(ws, "industry_key", "tech_ai"),
        "onboarding": dict(onb),
    }
    if args.get("target_role"):
        ws.target_role = str(args["target_role"]).strip()[:160]
    if args.get("target_level"):
        ws.target_level = str(args["target_level"]).strip()[:32]
    if args.get("industry_key") and hasattr(ws, "industry_key"):
        ws.industry_key = normalize_industry_key(args["industry_key"])
    if args.get("custom_level_label") is not None:
        onb["custom_level_label"] = str(args["custom_level_label"]).strip()[:64] or None
    prefs["onboarding"] = onb
    ws.preferences = prefs
    await sync_workspace_skills_from_profile(
        session,
        ws,
        industry_key=getattr(ws, "industry_key", "tech_ai"),
        target_level=ws.target_level,
        focus_domains=onb.get("focus_domains") if isinstance(onb.get("focus_domains"), list) else None,
    )
    after = {
        "target_role": ws.target_role,
        "target_level": ws.target_level,
        "industry_key": getattr(ws, "industry_key", "tech_ai"),
    }
    audit = await record_config_audit(
        session,
        workspace_id=ws.id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="benchmark",
        action="update_benchmark_profile",
        risk_tier="T2",
        summary=f"更新岗位对标：{ws.target_role} · {ws.target_level}",
        before=before,
        after=after,
        undo_supported=True,
    )
    return {"entity": "benchmark_profile", **after, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_benchmark_domains_update(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    domains = list((inv.arguments_json or {}).get("domains") or [])
    ws = await session.get(Workspace, inv.workspace_id)
    if ws is None:
        raise HTTPException(404, "Workspace not found")
    prefs = dict(ws.preferences or {})
    onb = dict(prefs.get("onboarding") or {})
    onb["focus_domains"] = domains
    prefs["onboarding"] = onb
    ws.preferences = prefs
    await sync_workspace_skills_from_profile(
        session,
        ws,
        industry_key=getattr(ws, "industry_key", "tech_ai"),
        target_level=ws.target_level,
        focus_domains=domains,
    )
    audit = await record_config_audit(
        session,
        workspace_id=ws.id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="benchmark",
        action="update_benchmark_domains",
        risk_tier="T2",
        summary=f"重构能力维度（{len(domains)} 项）：{'、'.join(domains[:4])}",
        after={"domains": domains},
        undo_supported=False,
    )
    return {"entity": "benchmark_domains", "domains": domains, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_benchmark_targets_update(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    updates = list((inv.arguments_json or {}).get("updates") or [])
    ws = await session.get(Workspace, inv.workspace_id)
    if ws is None:
        raise HTTPException(404, "Workspace not found")
    try:
        before_skills, after_skills = await update_skill_targets_and_focus(session, ws, updates)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    audit = await record_config_audit(
        session,
        workspace_id=ws.id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="benchmark",
        action="update_benchmark_targets",
        risk_tier="T2",
        summary=f"更新 {len(updates)} 个能力域目标线/权重/考察侧重点",
        before={"skills": before_skills},
        after={"skills": after_skills},
        undo_supported=True,
    )
    return {"entity": "benchmark_targets", "skills": after_skills, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_create_learning_task(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    args = dict(inv.arguments_json or {})
    due_date = (now + timedelta(days=int(args.get("due_in_days", 2)))).date()
    sk_key = str(args.get("skill_key") or "agent")[:64]
    sk_id = await session.scalar(select(Skill.id).where(Skill.key == sk_key))
    if sk_id is None:
        sk_id = await session.scalar(select(Skill.id).limit(1))
    task = LearningTask(
        workspace_id=inv.workspace_id,
        skill_id=sk_id,
        title=str(args.get("title") or "专项巩固任务")[:200],
        kind="STUDY",
        status="TODO",
        est_minutes=int(args.get("est_minutes", 30)),
        due_date=due_date,
    )
    session.add(task)
    await session.flush()
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="benchmark",
        action="create_learning_task",
        risk_tier="T2",
        target_ref=f"task:{task.id}",
        summary=f"新建学习任务：{task.title}",
        undo_supported=False,
    )
    return {"entity": "learning_task", "task_id": task.id, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


MANAGE_BENCHMARK_TOOL_SPEC = AgentToolSpec(
    name="manage_competency_benchmark",
    description=(
        "Inspect or customize competency benchmarks via NL: target role/level/industry, 1-8 focus domains, "
        "per-domain target_level (1.0-5.0), weight_pct, and custom rubric focus_notes, or schedule a learning task. "
        "Strictly read-only for measured SkillState mastery scores."
    ),
    args_model=ManageCompetencyBenchmarkArgs,
    side_effect_level="AUTONOMOUS_MEMORY_WRITE",
    handler=_exec_manage_competency_benchmark,
)
