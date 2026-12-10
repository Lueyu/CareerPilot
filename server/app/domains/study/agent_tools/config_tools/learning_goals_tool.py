"""Lightweight cognitive collaboration tool (`manage_learning_goals`) + HITL committers.

Strictly scoped to:
1. Adjusting learning target direction (target role/level/industry, focus domains, and per-domain target/weight/focus notes)
2. Creating study or retest learning tasks (`UNDERSTAND` | `PRACTICE` | `RETEST`)

Preserves `SkillState` evidence immutability (never alters measured competency scores).
"""
from __future__ import annotations

from datetime import datetime, timedelta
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
    persist_config_proposal,
)
from app.models import LearningTask, Skill, ToolInvocation, Workspace


class SkillTargetUpdateItem(StrictToolArgs):
    skill: str = Field(
        min_length=1,
        max_length=120,
        description="Competency domain name or key (e.g. 'RAG 与知识检索架构' or 'rag').",
    )
    target_level: float | None = Field(default=None, ge=1.0, le=5.0, description="Target benchmark level (1.0 - 5.0).")
    weight_pct: int | None = Field(
        default=None,
        ge=1,
        le=90,
        description="Relative weight percentage (auto-normalized to 100 across all domains).",
    )
    focus_notes: str | None = Field(
        default=None,
        max_length=1000,
        description="Custom rubric emphasis / study focus notes for this competency domain.",
    )


class ManageLearningGoalsArgs(StrictToolArgs):
    action: Literal["propose_update_learning_direction", "propose_create_learning_task"] = Field(
        description=(
            "Action to propose (HITL approval required): "
            "propose_update_learning_direction | propose_create_learning_task."
        )
    )
    target_role: str | None = Field(default=None, max_length=160)
    target_level: str | None = Field(default=None, max_length=32)
    industry_key: str | None = Field(default=None, max_length=48)
    focus_domains: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=8,
        description="1 to 8 learning / competency focus directions.",
    )
    skill_updates: list[SkillTargetUpdateItem] | None = Field(default=None, max_length=8)
    task_title: str | None = Field(default=None, max_length=200)
    task_kind: Literal["UNDERSTAND", "PRACTICE", "RETEST"] = Field(
        default="PRACTICE",
        description="Task kind: UNDERSTAND (concept study) | PRACTICE (hands-on drill) | RETEST (fresh retest).",
    )
    task_skill_key: str | None = Field(default=None, max_length=64)
    task_why: str | None = Field(default=None, max_length=500, description="Optional causal reason / gap note.")
    task_est_minutes: int = Field(default=30, ge=10, le=180)
    task_due_in_days: int = Field(default=2, ge=0, le=60)


async def _exec_manage_learning_goals(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: ManageLearningGoalsArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    bm = await inspect_benchmark_state(session, ws)

    if args.action == "propose_update_learning_direction":
        diffs: list[dict[str, str]] = []
        norm_industry = normalize_industry_key(args.industry_key) if args.industry_key else None
        clean_domains = (
            [d.strip()[:80] for d in args.focus_domains if d.strip()][:8]
            if args.focus_domains is not None
            else None
        )
        serialized_updates = (
            [u.model_dump(mode="json") for u in args.skill_updates]
            if args.skill_updates
            else None
        )

        if args.target_role is not None:
            diffs.append(build_diff_row("目标岗位", bm["target_role"], args.target_role))
        if args.target_level is not None:
            diffs.append(build_diff_row("目标职级", bm["target_level"], args.target_level))
        if norm_industry is not None:
            diffs.append(build_diff_row("目标行业", bm["industry_key"], norm_industry))
        if clean_domains:
            old_names = "、".join(s["name"] for s in bm["skills"])
            diffs.append(build_diff_row("学习与能力方向", old_names, "、".join(clean_domains)))
        if args.skill_updates:
            for u in args.skill_updates:
                parts: list[str] = []
                if u.target_level is not None:
                    parts.append(f"目标线 L{u.target_level}")
                if u.weight_pct is not None:
                    parts.append(f"权重 {u.weight_pct}%")
                if u.focus_notes is not None:
                    parts.append(f"侧重：{u.focus_notes[:60]}")
                diffs.append(build_diff_row(f"能力域：{u.skill}", "当前标准", " · ".join(parts) or "无改动"))

        if not diffs:
            return {
                "ok": False,
                "status": "error",
                "error_code": "no_learning_direction_changes",
                "recovery_hint": "Provide at least one of target_role, target_level, industry_key, focus_domains, or skill_updates.",
            }

        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_update_learning_direction",
            title="调整学习目标与能力对标方向",
            summary="将更新学习目标方向或能力域标准，绝不修改已有作答实测分（SkillState）。",
            arguments={
                "target_role": args.target_role,
                "target_level": args.target_level,
                "industry_key": norm_industry,
                "focus_domains": clean_domains,
                "skill_updates": serialized_updates,
            },
            diff_fields=diffs,
            risk_tier="T2",
        )

    # propose_create_learning_task
    if not args.task_title or not args.task_title.strip():
        return {
            "ok": False,
            "status": "error",
            "error_code": "missing_task_title",
            "recovery_hint": "Provide a non-empty task_title for the study or retest task.",
        }
    clean_title = args.task_title.strip()[:200]
    kind_label = {"UNDERSTAND": "概念精学", "PRACTICE": "实战演练", "RETEST": "同域复测"}[args.task_kind]
    resolved_skill_key = (
        args.task_skill_key.strip()[:64]
        if args.task_skill_key and args.task_skill_key.strip()
        else (bm["skills"][0]["key"] if bm["skills"] else "agent")
    )
    return await persist_config_proposal(
        session,
        ctx=ctx,
        committer_name="propose_create_learning_task",
        title=f"新增{kind_label}任务：{clean_title}",
        summary=f"类型：{args.task_kind} · 预计 {args.task_est_minutes} 分钟 · {args.task_due_in_days} 天内到期。",
        arguments={
            "title": clean_title,
            "kind": args.task_kind,
            "skill_key": resolved_skill_key,
            "why": (args.task_why.strip()[:500] if args.task_why and args.task_why.strip() else None),
            "est_minutes": args.task_est_minutes,
            "due_in_days": args.task_due_in_days,
        },
        diff_fields=[
            build_diff_row(
                f"新{kind_label}任务",
                "未安排",
                f"[{args.task_kind}] {clean_title} ({args.task_est_minutes}min)",
            )
        ],
        risk_tier="T2",
    )


async def commit_learning_direction_update(
    session: AsyncSession,
    inv: ToolInvocation,
    now: datetime,
) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    ws = await session.get(Workspace, inv.workspace_id)
    if ws is None:
        raise HTTPException(404, "Workspace not found")

    prefs = dict(ws.preferences or {})
    onb = dict(prefs.get("onboarding") or {})
    bm_before = await inspect_benchmark_state(session, ws)
    before: dict[str, Any] = {
        "target_role": ws.target_role,
        "target_level": ws.target_level,
        "industry_key": getattr(ws, "industry_key", "tech_ai"),
        "onboarding": dict(onb),
        "skills": [
            {
                "key": s["key"],
                "name": s["name"],
                "weight_pct": s["weight_pct"],
                "target_level": s["target_level"],
                "focus_notes": s["focus_notes"],
            }
            for s in bm_before["skills"]
        ],
    }

    industry_changed = False
    if args.get("target_role"):
        ws.target_role = str(args["target_role"]).strip()[:160]
    if args.get("target_level"):
        ws.target_level = str(args["target_level"]).strip()[:32]
    if args.get("industry_key") and hasattr(ws, "industry_key"):
        new_ind = normalize_industry_key(args["industry_key"])
        if new_ind != normalize_industry_key(getattr(ws, "industry_key", "tech_ai")):
            industry_changed = True
        ws.industry_key = new_ind

    domains_changed = False
    raw_domains = args.get("focus_domains")
    if isinstance(raw_domains, list) and raw_domains:
        clean_domains = [str(d).strip()[:80] for d in raw_domains if str(d).strip()][:8]
        if clean_domains:
            onb["focus_domains"] = clean_domains
            prefs["onboarding"] = onb
            ws.preferences = prefs
            domains_changed = True

    if industry_changed or domains_changed:
        await sync_workspace_skills_from_profile(
            session,
            ws,
            focus_domains=onb.get("focus_domains") if isinstance(onb.get("focus_domains"), list) else None,
        )

    raw_skill_updates = args.get("skill_updates")
    if isinstance(raw_skill_updates, list) and raw_skill_updates:
        try:
            await update_skill_targets_and_focus(session, ws, raw_skill_updates)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    bm_after = await inspect_benchmark_state(session, ws)
    after = {
        "target_role": ws.target_role,
        "target_level": ws.target_level,
        "industry_key": getattr(ws, "industry_key", "tech_ai"),
        "skills": [
            {
                "key": s["key"],
                "name": s["name"],
                "weight_pct": s["weight_pct"],
                "target_level": s["target_level"],
                "focus_notes": s["focus_notes"],
            }
            for s in bm_after["skills"]
        ],
    }
    audit = await record_config_audit(
        session,
        workspace_id=ws.id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="learning_goals",
        action="update_learning_direction",
        risk_tier="T2",
        summary=f"调整学习目标方向：{ws.target_role} · {ws.target_level}",
        before=before,
        after=after,
        undo_supported=not (domains_changed or industry_changed),
    )
    return {
        "entity": "learning_direction",
        **after,
        "audit_id": audit.id,
        "client_effects": [{"type": "refresh_context"}],
    }


async def commit_create_learning_task(
    session: AsyncSession,
    inv: ToolInvocation,
    now: datetime,
) -> dict[str, Any]:
    args = dict(inv.arguments_json or {})
    due_date = (now + timedelta(days=int(args.get("due_in_days", 2)))).date()
    sk_key = str(args.get("skill_key") or "agent")[:64]
    sk_id = await session.scalar(select(Skill.id).where(Skill.key == sk_key))
    if sk_id is None:
        sk_id = await session.scalar(select(Skill.id).limit(1))
    raw_kind = str(args.get("kind") or LearningTask.KIND_PRACTICE).strip().upper()
    kind = (
        raw_kind
        if raw_kind in (LearningTask.KIND_UNDERSTAND, LearningTask.KIND_PRACTICE, LearningTask.KIND_RETEST)
        else LearningTask.KIND_PRACTICE
    )
    task = LearningTask(
        workspace_id=inv.workspace_id,
        skill_id=sk_id,
        title=str(args.get("title") or "专项巩固任务")[:200],
        kind=kind,
        why=(str(args["why"])[:500] if args.get("why") else None),
        status=LearningTask.STATUS_PENDING,
        est_minutes=int(args.get("est_minutes", 30)),
        due_date=due_date,
        retest_round=1 if kind == LearningTask.KIND_RETEST else 0,
    )
    session.add(task)
    await session.flush()
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="learning_goals",
        action="create_learning_task",
        risk_tier="T2",
        target_ref=f"task:{task.id}",
        summary=f"新建学习任务 [{task.kind}]：{task.title}",
        undo_supported=False,
    )
    return {
        "entity": "learning_task",
        "task_id": task.id,
        "kind": task.kind,
        "status": task.status,
        "audit_id": audit.id,
        "client_effects": [{"type": "refresh_context"}],
    }


MANAGE_LEARNING_GOALS_TOOL_SPEC = AgentToolSpec(
    name="manage_learning_goals",
    description=(
        "Propose (HITL) learning goal updates: adjust target role/level/industry, learning focus directions, "
        "or per-domain target/weight/focus notes, or schedule an UNDERSTAND / PRACTICE / RETEST learning task. "
        "Strictly read-only for measured SkillState competency scores."
    ),
    args_model=ManageLearningGoalsArgs,
    side_effect_level="PROPOSAL_WRITE",
    handler=_exec_manage_learning_goals,
)
