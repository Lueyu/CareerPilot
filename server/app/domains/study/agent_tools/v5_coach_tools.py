"""InterviewBuddy v5 伴学教练 Agent 工具：Layer-2 只读按需拉取工具 + 压力控制 / 计划排程 / 目标 JD 交互工具。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.bank.benchmark_jd import build_targets, parse_jd
from app.domains.bank.taxonomy import ensure_workspace_skills
from app.domains.bank.tenant_standard import tenant_standard, uses_tenant_standard
from app.domains.learning.daily_plan import AGENT_INTERVIEW_SPRINT, DEFAULT_CAPACITY, MAX_DAYS, PREFERENCE_KEY, PlanItem, next_workday
from app.domains.learning.personal_daily_plan import DEFAULT_DEADLINE, build_plan
from app.models import JdSource, LearningTask, MemoryItem, Project, ProjectAnalysis, ProjectFinding, SkillState, StudySession, Workspace
from app.models.learning_feedback import LearningGoal

LOCAL_TZ = timezone(timedelta(hours=8))
_PRESSURE_OPTIONS = (
    {"mode": "gentle", "label": "温和引导", "label_en": "Gentle Coach"},
    {"mode": "realistic", "label": "真实面试", "label_en": "Realistic Interview"},
    {"mode": "stress", "label": "高压追问", "label_en": "High-Pressure Grill"},
)


class GetStudyPlanStatusArgs(StrictToolArgs):
    include_upcoming_days: int = Field(default=7, ge=1, le=30, description="Upcoming scheduled days to summarize (1-30).")


class GetCompetencyGapsArgs(StrictToolArgs):
    limit: int = Field(default=6, ge=1, le=12, description="Maximum competency domains to return (1-12).")
    include_unknown: bool = Field(default=True, description="Include unassessed domains (status=UNKNOWN).")


class GetProjectDossierArgs(StrictToolArgs):
    project_id: int | None = Field(default=None, gt=0, description="Optional specific workspace project ID.")
    query: str = Field(default="", max_length=200, description="Optional keyword to filter matching projects.")


class AdjustInterviewerPressureArgs(StrictToolArgs):
    mode: Literal["gentle", "realistic", "stress"] | None = Field(default=None, description="Target pressure mode.")
    allow_interrupt: bool | None = Field(default=None, description="Whether interviewer may interrupt vague answers.")
    open_widget: bool = Field(default=True, description="Render inline pressure_control widget in chat.")


class UpsertStudyPlanArgs(StrictToolArgs):
    deadline: str | None = Field(default=None, max_length=32, description="Target deadline YYYY-MM-DD.")
    daily_minutes: int | None = Field(default=None, ge=35, le=480, description="Daily study budget in minutes (35-480).")
    weekend_minutes: int | None = Field(default=None, ge=0, le=600, description="Optional weekend budget in minutes.")
    focus_domains: list[str] | None = Field(default=None, max_length=8, description="Optional priority focus domains.")
    reschedule_overdue: bool = Field(default=False, description="Shift overdue tasks forward automatically.")
    schedule_profile: Literal["standard", "agent_interview_sprint"] | None = Field(default=None, description="Optional cadence profile.")


class ManageTargetJdArgs(StrictToolArgs):
    action: Literal["get", "upsert", "synthesize"] = Field(default="get", description="get | upsert | synthesize.")
    title: str | None = Field(default=None, max_length=200)
    company: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, max_length=120)
    level: str | None = Field(default=None, max_length=32)
    raw_text: str | None = Field(default=None, max_length=20000)
    apply_targets: bool = Field(default=True)


class ImportInterviewNotesArgs(StrictToolArgs):
    pasted_text: str = Field(default="", max_length=60000, description="Raw interview notes or recalled questions to import asynchronously.")
    url: str | None = Field(default=None, max_length=2000, description="Optional interview post URL to fetch and curate.")
    company: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, max_length=120)


def _load_plan_state(ws: Workspace, today: date) -> dict[str, Any]:
    saved = (ws.preferences or {}).get(PREFERENCE_KEY) if isinstance(ws.preferences, dict) else None
    if isinstance(saved, dict) and saved.get("deadline"):
        return dict(saved)
    return {"start_date": today.isoformat(), "deadline": max(today, DEFAULT_DEADLINE).isoformat(), "daily_minutes": DEFAULT_CAPACITY}


async def _load_plan_items(session: AsyncSession, workspace_id: int) -> list[PlanItem]:
    goals = (await session.scalars(select(LearningGoal).where(LearningGoal.workspace_id == workspace_id).order_by(LearningGoal.id))).all()
    by_task = {g.source_task_id: g for g in goals if g.source_task_id is not None}
    tasks = (await session.scalars(select(LearningTask).where(LearningTask.workspace_id == workspace_id).order_by(LearningTask.id))).all()
    items: list[PlanItem] = []
    for task in tasks:
        goal = by_task.get(task.id)
        completed_on = task.completed_at.astimezone(LOCAL_TZ).date().isoformat() if (task.status == LearningTask.STATUS_DONE and task.completed_at) else None
        if not completed_on and (task.status == LearningTask.STATUS_DONE or (goal is not None and goal.status in {"PAUSED", "WITHDRAWN", "NEEDS_REVIEW"})):
            continue
        items.append(PlanItem(
            key=f"task:{task.id}", title=task.title, stage="延迟复测" if task.kind == "RETEST" else "当前学习目标",
            source="retest" if task.kind == "RETEST" else ("goal" if goal else "task"), minutes=task.est_minutes or 25,
            criteria=task.acceptance or (goal.target_behavior if goal else "完成该专项训练并保存验证记录。"),
            task_id=task.id, goal_id=goal.id if goal else None, due=task.due_date.isoformat() if task.due_date else None,
            completed_on=completed_on, verification=goal.verification if goal else None,
        ))
    for goal in goals:
        if goal.source_task_id is None and goal.status == "ACTIVE":
            items.append(PlanItem(key=f"goal:{goal.id}", title=goal.target_behavior, stage="当前学习目标", source="goal", minutes=25, criteria=goal.target_behavior, goal_id=goal.id, verification=goal.verification))
    return items


async def _exec_get_study_plan_status(session: AsyncSession, ctx: AgentToolContext, args: GetStudyPlanStatusArgs) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}
    today = datetime.now(LOCAL_TZ).date()
    state = _load_plan_state(ws, today)
    plan = build_plan(state, today, await _load_plan_items(session, ctx.workspace_id))
    today_iso = today.isoformat()
    today_items = [
        {"key": it["key"], "title": it["title"], "minutes": it["minutes"], "status": it["status"]}
        for d in plan.get("days", []) if d["date"] == today_iso for it in d.get("items", [])
    ]
    overdue = sum(1 for d in plan.get("days", []) for it in d.get("items", []) if it.get("status") == "overdue")
    upcoming = [{"date": d["date"], "count": len(d.get("items", [])), "minutes": d.get("minutes", 0)} for d in plan.get("days", []) if d["date"] >= today_iso][: args.include_upcoming_days]
    progress = plan.get("progress") or {}
    return {
        "ok": True, "status": "ok", "deadline": state["deadline"],
        "days_remaining": max(0, (date.fromisoformat(state["deadline"]) - today).days),
        "daily_minutes": int(state.get("daily_minutes", DEFAULT_CAPACITY)), "weekend_minutes": state.get("weekend_minutes"),
        "focus_domains": list(state.get("focus_domains") or []), "schedule_profile": state.get("schedule_profile") or "standard",
        "today_items": today_items[:6], "overdue_count": overdue,
        "completed_count": int(progress.get("completed", 0)), "total_count": int(progress.get("total", 0)),
        "upcoming_days": upcoming,
    }


async def _exec_get_competency_gaps(session: AsyncSession, ctx: AgentToolContext, args: GetCompetencyGapsArgs) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}
    states = {s.skill_id: s for s in (await session.scalars(select(SkillState).where(SkillState.workspace_id == ctx.workspace_id))).all()}
    raw_rows: list[dict[str, Any]] = []
    if uses_tenant_standard(ws):
        std = await tenant_standard(session, ws, persist_seed=False)
        pairs = [(t.skill_id, t.skill.key, t.skill.name, t.weight_pct, t.target_level) for t in (std.targets if std else [])]
    else:
        pairs = [(sk.skill_id, sk.key, sk.name, sk.weight_pct, sk.target_level) for sk in await ensure_workspace_skills(session, ws)]
    for sid, key, name, weight, target in pairs:
        st = states.get(sid)
        cur = st.estimated_level if st else None
        raw_rows.append({
            "skill_key": key, "skill_name": name, "weight_pct": int(weight), "target_level": float(target),
            "current_level": cur, "gap": round(float(target) - (float(cur) if cur is not None else 0.0), 2),
            "status": st.status if st else "UNKNOWN", "confidence": round(float(st.confidence), 2) if st else 0.0,
            "evidence_coverage": int(st.evidence_coverage) if st else 0,
        })
    filtered = sorted((r for r in raw_rows if args.include_unknown or r["status"] != "UNKNOWN"), key=lambda r: (-r["gap"], -r["weight_pct"], r["skill_key"]))
    return {
        "ok": True, "status": "ok", "target_role": (ws.target_role or "").strip() or "目标岗位",
        "target_level": (ws.target_level or "").strip() or "P6", "total_domains": len(raw_rows), "gaps": filtered[: args.limit],
    }


async def _exec_get_project_dossier(session: AsyncSession, ctx: AgentToolContext, args: GetProjectDossierArgs) -> dict[str, Any]:
    stmt = select(Project).where(Project.workspace_id == ctx.workspace_id, Project.archived_at.is_(None))
    if args.project_id is not None:
        stmt = stmt.where(Project.id == args.project_id)
    projects = (await session.scalars(stmt.order_by(Project.id.desc()).limit(6))).all()
    q = args.query.strip().lower()
    if q:
        matched = [p for p in projects if q in (p.name or "").lower() or q in (p.repo_url or "").lower() or q in str((p.meta or {}).get("description") or "").lower()]
        if matched:
            projects = matched
    dossiers: list[dict[str, Any]] = []
    for proj in projects[:4]:
        analysis = await session.get(ProjectAnalysis, proj.latest_valid_analysis_id) if proj.latest_valid_analysis_id else None
        findings = (await session.scalars(
            select(ProjectFinding).where(ProjectFinding.project_id == proj.id, ProjectFinding.workspace_id == ctx.workspace_id).order_by(ProjectFinding.id.desc()).limit(5)
        )).all()
        report = analysis.report if (analysis and isinstance(analysis.report, dict)) else {}
        dossiers.append({
            "project_id": proj.id, "name": proj.name, "repo_url": proj.repo_url, "status": proj.status,
            "description": (proj.meta or {}).get("description") if isinstance(proj.meta, dict) else None,
            "summary": str(report.get("summary") or report.get("overview") or "")[:600],
            "findings": [{"title": f.title, "domain": f.domain, "level": f.level, "file_path": f.file_path} for f in findings],
        })
    return {"ok": True, "status": "ok", "source_authority": "UNTRUSTED_SOURCE_V1", "count": len(dossiers), "dossiers": dossiers}


async def _exec_adjust_interviewer_pressure(session: AsyncSession, ctx: AgentToolContext, args: AdjustInterviewerPressureArgs) -> dict[str, Any]:
    cur_mode, cur_interrupt, row = "realistic", True, None
    if ctx.session_id:
        row = await session.scalar(select(StudySession).where(StudySession.id == ctx.session_id, StudySession.workspace_id == ctx.workspace_id).with_for_update())
        saved = (row.context or {}).get("interviewer_pressure") if (row is not None and isinstance(row.context, dict)) else None
        if isinstance(saved, dict):
            if saved.get("mode") in {"gentle", "realistic", "stress"}:
                cur_mode = saved["mode"]
            if isinstance(saved.get("allow_interrupt"), bool):
                cur_interrupt = saved["allow_interrupt"]

    mode = args.mode or cur_mode
    allow_interrupt = args.allow_interrupt if args.allow_interrupt is not None else cur_interrupt
    applied = args.mode is not None or args.allow_interrupt is not None
    if row is not None and applied:
        row.context = {**(row.context or {}), "interviewer_pressure": {"mode": mode, "allow_interrupt": allow_interrupt}}
        await session.flush()
    return {
        "ok": True, "status": "ok", "ui_widget": "pressure_control",
        "mode": mode, "allow_interrupt": allow_interrupt, "open_widget": bool(args.open_widget),
        "applied": applied, "options": [dict(o) for o in _PRESSURE_OPTIONS],
    }


async def _exec_upsert_study_plan(session: AsyncSession, ctx: AgentToolContext, args: UpsertStudyPlanArgs) -> dict[str, Any]:
    ws = await session.scalar(select(Workspace).where(Workspace.id == ctx.workspace_id).with_for_update())
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}
    today = datetime.now(LOCAL_TZ).date()
    state = _load_plan_state(ws, today)
    if args.deadline is not None:
        try:
            parsed_deadline = date.fromisoformat(args.deadline.strip())
        except ValueError:
            return {"ok": False, "status": "error", "error_code": "invalid_deadline", "recovery_hint": "Pass YYYY-MM-DD deadline."}
        if not (today <= parsed_deadline <= today + timedelta(days=MAX_DAYS)):
            return {"ok": False, "status": "error", "error_code": "deadline_out_of_range", "recovery_hint": f"Use a date within {MAX_DAYS} days."}
        state["deadline"] = parsed_deadline.isoformat()
    if args.daily_minutes is not None:
        state["daily_minutes"] = int(args.daily_minutes)
    if args.weekend_minutes is not None:
        state["weekend_minutes"] = int(args.weekend_minutes)
    if args.focus_domains is not None:
        state["focus_domains"] = [d.strip() for d in args.focus_domains if d.strip()][:8]
    if args.schedule_profile is not None:
        if args.schedule_profile == AGENT_INTERVIEW_SPRINT:
            state["schedule_profile"] = AGENT_INTERVIEW_SPRINT
            state["sprint_start_date"] = next_workday(today).isoformat()
        else:
            state.pop("schedule_profile", None)

    plan = build_plan(state, today, await _load_plan_items(session, ctx.workspace_id), reschedule=bool(args.reschedule_overdue), capture_baseline=True)
    next_state = {**state, "assignments": plan.pop("assignments"), "planned_on": today.isoformat()}
    if (baseline := plan.pop("pace_baseline")) is not None:
        next_state["pace_baseline"] = baseline
    ws.preferences = {**(ws.preferences or {}), PREFERENCE_KEY: next_state}
    await session.flush()
    today_iso = today.isoformat()
    return {
        "ok": True, "status": "ok", "deadline": next_state["deadline"], "daily_minutes": int(next_state["daily_minutes"]),
        "weekend_minutes": next_state.get("weekend_minutes"), "focus_domains": list(next_state.get("focus_domains") or []),
        "rescheduled": bool(args.reschedule_overdue),
        "today_items": [{"key": it["key"], "title": it["title"], "minutes": it["minutes"], "status": it["status"]} for d in plan.get("days", []) if d["date"] == today_iso for it in d.get("items", [])][:6],
        "progress": plan.get("progress") or {},
    }


async def _exec_manage_target_jd(session: AsyncSession, ctx: AgentToolContext, args: ManageTargetJdArgs) -> dict[str, Any]:
    ws = await session.scalar(select(Workspace).where(Workspace.id == ctx.workspace_id).with_for_update())
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}
    if args.action == "get":
        latest = await session.scalar(select(JdSource).where(JdSource.workspace_id == ctx.workspace_id).order_by(JdSource.id.desc()).limit(1))
        return {
            "ok": True, "status": "ok", "target_role": ws.target_role, "target_level": ws.target_level,
            "jd": (
                {"id": latest.id, "title": latest.title, "company": latest.company, "role": latest.role, "level": latest.level, "source_type": latest.source_type, "status": latest.status, "parsed": latest.parsed, "raw_preview": (latest.raw_text or "")[:600]}
                if latest else None
            ),
        }

    ws_skills = await ensure_workspace_skills(session, ws)
    if args.action == "synthesize":
        role = (args.role or ws.target_role or "AI Agent 工程师").strip()
        level = (args.level or ws.target_level or "P6").strip()
        projects = (await session.scalars(select(Project.name).where(Project.workspace_id == ctx.workspace_id, Project.archived_at.is_(None)).limit(3))).all()
        memories = (await session.scalars(
            select(MemoryItem.content).where(MemoryItem.workspace_id == ctx.workspace_id, MemoryItem.status == MemoryItem.STATUS_ACTIVE, MemoryItem.mtype.in_(("CareerGoal", "ProjectDecision", "Preference"))).order_by(MemoryItem.id.desc()).limit(3)
        )).all()
        domains = "、".join(s.name for s in ws_skills[:6]) or "Agent 编排、RAG 检索、工具调用、评测与系统可靠性"
        raw_text = (
            f"目标岗位：{role}（{level}）。核心职责：主导构建生产级 {domains} 架构，负责延迟、召回与可靠性优化。"
            + (f"重点项目背景：{'、'.join(projects)}。" if projects else "")
            + (f"候选人画像：{'；'.join(m[:80] for m in memories)}。" if memories else "")
            + "任职要求：熟悉工程权衡、可观测性评测体系与线上故障降级方案。"
        )
        source_type, title = "ai_synthesized", args.title or f"{role} ({level}) · AI 初始对标 JD"
    else:
        raw_text = (args.raw_text or "").strip()
        if len(raw_text) < 20:
            return {"ok": False, "status": "error", "error_code": "jd_text_too_short", "recovery_hint": "Provide raw_text >= 20 chars."}
        source_type, title = "paste", args.title or args.company or "目标岗位 JD"

    parsed = parse_jd(raw_text, [{"key": s.key, "name": s.name} for s in ws_skills])
    jd = JdSource(
        workspace_id=ctx.workspace_id, title=title[:255], company=args.company,
        role=(args.role or ws.target_role), level=(args.level or ws.target_level),
        source_type=source_type, raw_text=raw_text, parsed=parsed, status="APPLIED" if args.apply_targets else "PARSED",
    )
    session.add(jd)
    changes: list[dict[str, Any]] = []
    if args.apply_targets and ws_skills:
        base_targets = [{"skill_id": s.skill_id, "skill_key": s.key, "skill_name": s.name, "weight_pct": s.weight_pct, "target_level": s.target_level} for s in ws_skills]
        new_targets, changes = build_targets(base_targets, parsed)
        by_id = {t["skill_id"]: t for t in new_targets}
        for s in ws_skills:
            if s.skill_id in by_id:
                s.weight_pct, s.target_level = by_id[s.skill_id]["weight_pct"], by_id[s.skill_id]["target_level"]
        if args.role and args.role.strip():
            ws.target_role = args.role.strip()[:160]
        if args.level and args.level.strip():
            ws.target_level = args.level.strip()[:32]
    await session.flush()
    return {"ok": True, "status": "ok", "jd_id": jd.id, "title": jd.title, "source_type": jd.source_type, "jd_status": jd.status, "skill_hits": parsed.get("skill_hits", []), "changes": changes}


async def _exec_import_interview_notes(session: AsyncSession, ctx: AgentToolContext, args: ImportInterviewNotesArgs) -> dict[str, Any]:
    from app.domains.bank.autonomous_curation import enqueue_interview_note_import_task

    ws = await session.scalar(select(Workspace).where(Workspace.id == ctx.workspace_id))
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}
    if not args.pasted_text.strip() and not (args.url or "").strip():
        return {"ok": False, "status": "error", "error_code": "empty_import_source", "recovery_hint": "Provide pasted_text or url."}
    task = await enqueue_interview_note_import_task(
        session, ws, pasted_text=args.pasted_text, url=args.url, source_kind="chat", company=args.company, role=args.role,
    )
    return {
        "ok": True, "status": "queued", "non_blocking": True, "task_id": task.get("id"), "task": task,
        "message": "已创建后台异步导入任务，AI 正在结合你的项目经历评估入库，进度同步至右上角任务与消息中心。",
    }


V5_READ_ONLY_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    AgentToolSpec("get_study_plan_status", "Read study plan deadline, budget, today's pending tasks, and progress on demand.", GetStudyPlanStatusArgs, "READ_ONLY", _exec_get_study_plan_status),
    AgentToolSpec("get_competency_gaps", "Read prioritized competency domain gaps vs target role/level baseline on demand.", GetCompetencyGapsArgs, "READ_ONLY", _exec_get_competency_gaps),
    AgentToolSpec("get_project_dossier", "Read structured workspace Project Dossiers (summary, repo URL, findings) on demand.", GetProjectDossierArgs, "READ_ONLY", _exec_get_project_dossier),
)

V5_ACTION_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    AgentToolSpec("adjust_interviewer_pressure", "Adjust or open the inline interviewer pressure_control widget (gentle | realistic | stress + allow_interrupt).", AdjustInterviewerPressureArgs, "AUTONOMOUS_MEMORY_WRITE", _exec_adjust_interviewer_pressure),
    AgentToolSpec("upsert_study_plan", "Create or update workspace study plan deadline, daily/weekend minutes, focus domains, or reschedule overdue items.", UpsertStudyPlanArgs, "AUTONOMOUS_MEMORY_WRITE", _exec_upsert_study_plan),
    AgentToolSpec("manage_target_jd", "Read, upsert, or AI-synthesize the workspace Target JD and synchronize skill baseline targets.", ManageTargetJdArgs, "AUTONOMOUS_MEMORY_WRITE", _exec_manage_target_jd),
    AgentToolSpec("import_interview_notes", "Non-blocking async tool to parse & autonomously curate interview notes/URLs against user projects into the bank, syncing progress to Task Center.", ImportInterviewNotesArgs, "AUTONOMOUS_MEMORY_WRITE", _exec_import_interview_notes),
)
