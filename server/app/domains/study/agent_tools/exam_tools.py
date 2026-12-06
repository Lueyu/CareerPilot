"""Workspace-scoped Tier-0 read-only ReAct tools for inspecting recent exams and frozen reports."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.study.exam_context import (
    build_exam_overview_dict,
    build_question_detail_dict,
    load_exam_with_questions,
)
from app.models import Exam


class ListRecentExamsArgs(StrictToolArgs):
    limit: int = Field(default=5, ge=1, le=15, description="Maximum recent exams to return (1-15).")
    status: Literal["COMPLETED", "ALL"] = Field(
        default="COMPLETED",
        description="Filter exams: COMPLETED (default, graded reports) or ALL (including active/scoring).",
    )


class GetExamDetailArgs(StrictToolArgs):
    exam_id: int = Field(gt=0, description="Workspace Exam ID from list_recent_exams or session context.")
    order_no: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="Optional 1-based question order_no to inspect full frozen prompt, user answer, rubric breakdown, and reference answer.",
    )


async def _exec_list_recent_exams(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: ListRecentExamsArgs,
) -> dict[str, Any]:
    stmt = select(Exam).where(Exam.workspace_id == ctx.workspace_id)
    if args.status == "COMPLETED":
        stmt = stmt.where(Exam.status == Exam.STATUS_COMPLETED)
    stmt = stmt.order_by(Exam.created_at.desc(), Exam.id.desc()).limit(args.limit)
    rows = (await session.scalars(stmt)).all()
    items = []
    for ex in rows:
        weak = []
        if isinstance(ex.summary, dict):
            ov = ex.summary.get("overall") if isinstance(ex.summary.get("overall"), dict) else {}
            weak = list(ov.get("weak") or [])[:4]
        items.append({
            "exam_id": ex.id,
            "title": ex.title,
            "kind": ex.kind,
            "status": ex.status,
            "score": ex.score,
            "gained_points": ex.gained_points,
            "total_points": ex.total_points,
            "weak_domains": weak,
            "created_at": ex.created_at.isoformat() if ex.created_at else None,
            "completed_at": ex.completed_at.isoformat() if ex.completed_at else None,
        })
    return {
        "ok": True,
        "status": "ok",
        "count": len(items),
        "exams": items,
    }


async def _exec_get_exam_detail(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: GetExamDetailArgs,
) -> dict[str, Any]:
    exam, skill_names = await load_exam_with_questions(session, ctx.workspace_id, args.exam_id)
    if exam is None:
        return {
            "ok": False,
            "status": "error",
            "error_code": "exam_not_found",
            "recovery_hint": "Call list_recent_exams() first to find valid exam_id values in this workspace.",
        }

    overview = build_exam_overview_dict(exam, skill_names)
    if args.order_no is None:
        return {
            "ok": True,
            "status": "ok",
            "provenance": "assessment",
            **overview,
        }

    target = next((eq for eq in exam.questions if eq.order_no == args.order_no), None)
    if target is None:
        valid_orders = sorted(eq.order_no for eq in exam.questions)
        return {
            "ok": False,
            "status": "error",
            "error_code": "exam_question_not_found",
            "valid_order_nos": valid_orders,
            "recovery_hint": f"Exam #{exam.id} has questions {valid_orders}; pick a valid order_no.",
        }

    detail = build_question_detail_dict(target, skill_names)
    return {
        "ok": True,
        "status": "ok",
        "exam_id": exam.id,
        "exam_title": exam.title,
        "exam_status": exam.status,
        "exam_score": exam.score,
        "user_answer_provenance": "user_statement",
        "grading_provenance": "assessment",
        "question": detail,
    }


EXAM_READ_ONLY_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    AgentToolSpec(
        name="list_recent_exams",
        description="List recent graded or in-progress exams in the current workspace with scores and weak domains.",
        args_model=ListRecentExamsArgs,
        side_effect_level="READ_ONLY",
        handler=_exec_list_recent_exams,
    ),
    AgentToolSpec(
        name="get_exam_detail",
        description="Read a workspace exam report summary or a specific question's frozen prompt, candidate answer (user_statement), rubric breakdown (assessment), and reference answer.",
        args_model=GetExamDetailArgs,
        side_effect_level="READ_ONLY",
        handler=_exec_get_exam_detail,
    ),
)
