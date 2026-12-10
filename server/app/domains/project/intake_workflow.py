"""Project intake reverse-interview workflow (WorkflowSpec) and 15-minute cold-start orchestrator."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.contracts.specs import OpSpec, PolicyPrincipal, RuntimeCapabilities, WorkflowSpec
from app.domains.learning.agent_md_sections import update_agent_md_dual_track
from app.domains.learning.knowledge_links import link_entities
from app.domains.learning.plugin_helpers import get_memory_edit_approval
from app.domains.learning.profile_card import build_profile_card
from app.domains.project.narratives import (
    CORE_DIMENSIONS,
    collect_project_evidence_bundle,
    generate_followup_bank_30,
)
from app.models import JdSource, MemoryItem, Project, ProjectCard

_DIMENSION_PROMPTS: dict[str, str] = {
    "scale_metrics": "请补充核心业务指标口径：上线前后峰值 QPS、P95/P99 延迟、召回率或成本变化是多少（及测试样本规模）？",
    "ownership": "这个项目里，哪些关键模块和架构决策是你独立主导拍板并亲自写代码落地的？与团队协作边界在哪？",
    "tradeoffs": "核心技术选型（存储/索引/模型/队列）当初舍弃了哪些备选方案，为此承担了什么显式代价？",
    "failures_incident": "线上发生过最惊险的一次故障、超时或 OOM 是什么？你用什么监控发现并做了哪些熔断降级？",
    "limitations": "客观来看，当前这套系统还存在哪些架构短板、性能瓶颈或暂未覆盖的边界条件？",
    "architecture": "请用 2 句话概括该系统的核心调用链路和最复杂的数据流转状态机。",
}


class IntakeAnswerItem(BaseModel):
    dimension: str = Field(default="architecture", max_length=64)
    question: str = Field(default="", max_length=400)
    answer: str = Field(..., min_length=1, max_length=2000)


class IntakeStartArgs(BaseModel):
    project_id: int | None = None


class IntakeAnswerArgs(BaseModel):
    project_id: int | None = None
    answers: list[IntakeAnswerItem] = Field(default_factory=list, max_length=12)
    explain_style_preference: str | None = Field(default=None, max_length=240)


class IntakeColdStartArgs(BaseModel):
    project_id: int | None = None
    answers: list[IntakeAnswerItem] = Field(default_factory=list, max_length=12)
    explain_style_preference: str | None = Field(default=None, max_length=240)


class IntakeStatusArgs(BaseModel):
    project_id: int | None = None


def _ws_id_from_ctx(ctx: Any) -> int:
    if isinstance(ctx, dict):
        return int(ctx["workspace_id"])
    return int(ctx.workspace_id)


def _principal_from_ctx(ctx: Any) -> PolicyPrincipal:
    ws_id = _ws_id_from_ctx(ctx)
    raw_ch = str(getattr(ctx, "channel", "web") or "web")
    channel = raw_ch if raw_ch in ("web", "cli", "mcp", "device") else "web"
    return PolicyPrincipal(
        is_owner=bool(getattr(ctx, "is_owner", True)),
        is_demo=bool(getattr(ctx, "is_demo", False)),
        channel=channel,  # type: ignore[arg-type]
        account_id=getattr(ctx, "account_id", None),
        workspace_id=ws_id,
    )


async def _resolve_project(session: AsyncSession, workspace_id: int, project_id: int | None) -> Project:
    if project_id is not None:
        proj = await session.scalar(
            select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
        )
        if proj is not None:
            return proj
    proj = await session.scalar(
        select(Project)
        .where(Project.workspace_id == workspace_id, Project.archived_at.is_(None))
        .order_by(Project.id.desc())
        .limit(1)
    )
    if proj is None:
        raise ValueError(f"No active project found in workspace {workspace_id}")
    return proj


def _build_reverse_questions(bundle: dict[str, Any], limit: int = 5) -> list[dict[str, str]]:
    by_dim = bundle["by_dim"]
    proj: Project = bundle["project"]
    questions: list[dict[str, str]] = []
    # Prioritize missing dimensions first, then sparse ones
    ordered_dims = sorted(CORE_DIMENSIONS, key=lambda d: len(by_dim.get(d) or []))
    for dim in ordered_dims:
        prompt = _DIMENSION_PROMPTS.get(dim, f"请补充 {proj.name} 在 {dim} 维度的真实事实。")
        questions.append(
            {
                "dimension": dim,
                "question": prompt,
                "priority": "high" if not by_dim.get(dim) else "medium",
            }
        )
        if len(questions) >= limit:
            break
    return questions[:limit]


async def intake_start_handler(session: AsyncSession, ctx: Any, params: IntakeStartArgs) -> dict[str, Any]:
    ws_id = _ws_id_from_ctx(ctx)
    proj = await _resolve_project(session, ws_id, params.project_id or getattr(ctx, "project_id", None))
    bundle = await collect_project_evidence_bundle(session, ws_id, proj.id)
    bank = await generate_followup_bank_30(session, ws_id, proj.id)
    by_dim = bundle["by_dim"]
    covered = sum(1 for d in CORE_DIMENSIONS if by_dim.get(d))
    questions = _build_reverse_questions(bundle, limit=5)
    return {
        "project_id": proj.id,
        "project_name": proj.name,
        "covered_dimensions": covered,
        "total_dimensions": len(CORE_DIMENSIONS),
        "coverage_score": round(covered / len(CORE_DIMENSIONS), 4),
        "answerability_rate": bank["answerability_rate"],
        "target_rate": 0.90,
        "questions": questions,
        "gaps": [d for d in CORE_DIMENSIONS if not by_dim.get(d)],
    }


async def intake_answer_handler(session: AsyncSession, ctx: Any, params: IntakeAnswerArgs) -> dict[str, Any]:
    ws_id = _ws_id_from_ctx(ctx)
    proj = await _resolve_project(session, ws_id, params.project_id or getattr(ctx, "project_id", None))
    approval_mode = await get_memory_edit_approval(session, ctx)
    target_status = MemoryItem.STATUS_ACTIVE if approval_mode == "auto" else MemoryItem.STATUS_CANDIDATE
    now = datetime.now(timezone.utc)

    latest_card = await session.scalar(
        select(ProjectCard)
        .where(ProjectCard.workspace_id == ws_id, ProjectCard.project_id == proj.id)
        .order_by(ProjectCard.updated_at.desc(), ProjectCard.id.desc())
        .limit(1)
    )

    saved_ids: list[int] = []
    for item in params.answers:
        dim = item.dimension.strip() or "architecture"
        text = item.answer.strip()
        if not text:
            continue
        mtype = "ProjectIssue" if dim in ("limitations", "failures_incident") else "ProjectDecision"
        digest = hashlib.sha256(f"{proj.id}:{dim}:{approval_mode}".encode("utf-8")).hexdigest()[:12]
        slot_key = f"intake:{proj.id}:{dim[:20]}:{digest}"[:64]

        existing = await session.scalar(
            select(MemoryItem).where(
                MemoryItem.workspace_id == ws_id,
                MemoryItem.slot_key == slot_key,
                MemoryItem.status == target_status,
            )
        )
        meta = {
            "project_id": proj.id,
            "dimension": dim,
            "question": item.question,
            "provenance": "user_statement",
            "intake_workflow": True,
        }
        if existing is None:
            row = MemoryItem(
                workspace_id=ws_id,
                mtype=mtype,
                content=f"[{proj.name}/{dim}] {text}",
                tier=MemoryItem.TIER_LONG_TERM,
                slot_key=slot_key,
                source="user_statement",
                source_ref=f"project:{proj.id}#intake:{dim}",
                status=target_status,
                meta=meta,
                confirmed_at=now if target_status == MemoryItem.STATUS_ACTIVE else None,
                freshness="CURRENT",
            )
            session.add(row)
            await session.flush()
        else:
            existing.content = f"[{proj.name}/{dim}] {text}"
            existing.meta = {**(existing.meta or {}), **meta}
            existing.updated_at = now
            existing.revision = int(existing.revision or 1) + 1
            row = existing
            await session.flush()

        saved_ids.append(row.id)
        await link_entities(
            session,
            ws_id,
            "memory",
            row.id,
            "project",
            proj.id,
            "evidences",
            provenance="project_intake",
            confidence=0.95,
            meta={"dimension": dim},
        )
        if latest_card is not None:
            await link_entities(
                session,
                ws_id,
                "memory",
                row.id,
                "project_card",
                latest_card.id,
                "evidences",
                provenance="project_intake",
                confidence=0.95,
                meta={"dimension": dim},
            )

    agent_md_out: dict[str, Any] | None = None
    if params.explain_style_preference and params.explain_style_preference.strip():
        agent_md_out = await update_agent_md_dual_track(
            session,
            ws_id,
            explain_items=[f"讲解风格：{params.explain_style_preference.strip()}"],
            mode="merge",
            principal=_principal_from_ctx(ctx),
            runtime=RuntimeCapabilities(),
            summary="项目反向访谈记录用户讲解风格偏好",
        )

    bank = await generate_followup_bank_30(session, ws_id, proj.id)
    if latest_card is not None and approval_mode == "auto":
        latest_card.answerability_score = bank["answerability_rate"]
        latest_card.updated_at = now
    await session.flush()

    return {
        "project_id": proj.id,
        "approval_mode": approval_mode,
        "memory_status": target_status,
        "saved_memory_ids": saved_ids,
        "answerability_rate": bank["answerability_rate"],
        "passed": bank["passed"],
        "requires_confirmation": approval_mode != "auto",
        "agent_md_updated": agent_md_out is not None,
    }


async def run_cold_start_flow(
    session: AsyncSession,
    workspace_id: int,
    *,
    project_id: int | None = None,
    intake_answers: list[dict[str, Any]] | None = None,
    explain_style_preference: str | None = None,
) -> dict[str, Any]:
    """Run 15-minute cold start: 1 project -> <=5 reverse Qs -> 8-Q quick mock handoff -> ProfileCard."""
    from types import SimpleNamespace

    ctx = SimpleNamespace(
        workspace_id=workspace_id,
        project_id=project_id,
        is_owner=True,
        is_demo=False,
        channel="web",
        account_id=None,
    )
    start_res = await intake_start_handler(session, ctx, IntakeStartArgs(project_id=project_id))
    resolved_pid = start_res["project_id"]

    answer_res: dict[str, Any] | None = None
    if intake_answers:
        parsed_answers = [IntakeAnswerItem.model_validate(a) for a in intake_answers[:5]]
        answer_res = await intake_answer_handler(
            session,
            ctx,
            IntakeAnswerArgs(
                project_id=resolved_pid,
                answers=parsed_answers,
                explain_style_preference=explain_style_preference,
            ),
        )

    bank = await generate_followup_bank_30(session, workspace_id, resolved_pid)
    jd = await session.scalar(
        select(JdSource).where(JdSource.workspace_id == workspace_id, JdSource.status == "active").order_by(JdSource.id.desc()).limit(1)
    )
    quick_mock_questions = list(bank["questions"][:6])
    if jd is not None:
        parsed_jd = jd.parsed if isinstance(jd.parsed, dict) else {}
        jd_reqs = parsed_jd.get("requirements") or []
        for idx, req in enumerate(jd_reqs[:2], start=len(quick_mock_questions) + 1):
            txt = req.get("text") if isinstance(req, dict) else str(req)
            quick_mock_questions.append(
                {
                    "index": idx,
                    "dimension": "jd_calibration",
                    "question": f"结合你的岗位目标，请说明你在「{str(txt)[:80]}」上的实际工程边界。",
                    "answerable": True,
                    "evidence_anchors": [f"JdSource:{jd.id}"],
                }
            )
    while len(quick_mock_questions) < 8 and len(bank["questions"]) > len(quick_mock_questions):
        quick_mock_questions.append(bank["questions"][len(quick_mock_questions)])

    card = await build_profile_card(session, workspace_id)
    return {
        "project_id": resolved_pid,
        "reverse_questions": start_res["questions"][:5],
        "intake_result": answer_res,
        "answerability_rate": bank["answerability_rate"],
        "quick_mock_questions": quick_mock_questions[:8],
        "profile_card": card.to_dict(),
    }


async def intake_cold_start_handler(session: AsyncSession, ctx: Any, params: IntakeColdStartArgs) -> dict[str, Any]:
    ws_id = _ws_id_from_ctx(ctx)
    return await run_cold_start_flow(
        session,
        ws_id,
        project_id=params.project_id or getattr(ctx, "project_id", None),
        intake_answers=[a.model_dump() for a in params.answers],
        explain_style_preference=params.explain_style_preference,
    )


async def intake_status_handler(session: AsyncSession, ctx: Any, params: IntakeStatusArgs) -> dict[str, Any]:
    return await intake_start_handler(session, ctx, IntakeStartArgs(project_id=params.project_id))


PROJECT_INTAKE_WORKFLOW_SPEC = WorkflowSpec(
    name="project_intake",
    description="项目反向访谈与 15 分钟冷启动建档工作流：补齐项目六维证据、构建 30 问可答率并生成初版数字分身档案。",
    actions={
        "start": OpSpec(
            name="start",
            args_model=IntakeStartArgs,
            risk="T0",
            handler=intake_start_handler,
            readonly=True,
            description="评估项目六维覆盖度并生成最多 5 个高价值反向访谈问题。",
        ),
        "answer": OpSpec(
            name="answer",
            args_model=IntakeAnswerArgs,
            risk="T2",
            handler=intake_answer_handler,
            description="记录用户补充的项目事实（遵循 memory.edit_approval 门禁）并建立 KnowledgeLink 证据边。",
        ),
        "cold_start": OpSpec(
            name="cold_start",
            args_model=IntakeColdStartArgs,
            risk="T1",
            handler=intake_cold_start_handler,
            description="执行 15 分钟冷启动建档流程并返回 8 题快测与初版 ProfileCard。",
        ),
        "status": OpSpec(
            name="status",
            args_model=IntakeStatusArgs,
            risk="T0",
            handler=intake_status_handler,
            readonly=True,
            description="查看当前项目维度覆盖度与 30 问可答率状态。",
        ),
    },
)


__all__ = [
    "IntakeAnswerArgs",
    "IntakeAnswerItem",
    "IntakeColdStartArgs",
    "IntakeStartArgs",
    "IntakeStatusArgs",
    "PROJECT_INTAKE_WORKFLOW_SPEC",
    "run_cold_start_flow",
]
