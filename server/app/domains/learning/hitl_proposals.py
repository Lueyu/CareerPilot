"""学习与记忆领域 Tier-1 HITL 写提案工具（`propose_memory_candidate`、`propose_practice_question`）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.hitl import _persist_proposal_idempotent
from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.ai.memory.long_term import LEARNING_TYPES
from app.domains.study.agent_tools.note_proposal import PROPOSE_STUDY_NOTE_SPEC
from app.models import MemoryItem, Question, Skill, ToolInvocation
from app.models.question import SOURCE_PRIVATE
from app.domains.learning.memory import invalidate_memory_dependents

ALLOWED_HITL_MEMORY_TYPES = frozenset(
    {"CareerGoal", "Preference", "LearningPreference", "ProjectDecision"}
)


class ProposeMemoryCandidateArgs(StrictToolArgs):
    mtype: Literal["CareerGoal", "Preference", "LearningPreference", "ProjectDecision"] = Field(
        description="User-confirmable memory category (system-evidenced observation types are prohibited)."
    )
    content: str = Field(min_length=4, max_length=600, description="Clear, factual statement to remember upon user approval.")
    supersedes_id: int | None = Field(
        default=None,
        gt=0,
        description="Optional ID of an older conflicting ACTIVE user memory that this proposal supersedes.",
    )
    reason: str = Field(default="", max_length=240, description="Brief explanation shown on the approval card.")


class ProposePracticeQuestionArgs(StrictToolArgs):
    title: str = Field(min_length=6, max_length=500, description="Practice interview question prompt.")
    topic: str = Field(min_length=1, max_length=64, description="Topic slug such as 'rag', 'agent', 'system_design', or 'llm'.")
    qtype: Literal["open", "code"] = Field(default="open", description="Practice question format ('open' or 'code').")
    difficulty: int = Field(default=3, ge=1, le=5, description="Difficulty level from 1 to 5.")
    key_points: list[str] = Field(
        min_length=1,
        max_length=6,
        description="1 to 6 expected answer checkpoints (marked UNCALIBRATED and PRACTICE_ONLY).",
    )

    @field_validator("key_points")
    @classmethod
    def _clean_points(cls, value: list[str]) -> list[str]:
        cleaned = [pt.strip()[:240] for pt in value if pt.strip()]
        if not cleaned:
            raise ValueError("key_points must contain at least one non-empty checkpoint")
        return cleaned[:6]


async def _exec_propose_memory_candidate(
    session: AsyncSession, ctx: AgentToolContext, args: ProposeMemoryCandidateArgs
) -> dict[str, Any]:
    if args.supersedes_id is not None:
        old = await session.scalar(
            select(MemoryItem).where(
                MemoryItem.id == args.supersedes_id,
                MemoryItem.workspace_id == ctx.workspace_id,
            )
        )
        if old is None:
            return {
                "ok": False,
                "status": "error",
                "error_code": "supersedes_target_not_found",
                "recovery_hint": "Call get_user_memory first to verify an existing workspace memory id before setting supersedes_id.",
            }
        if old.mtype not in ALLOWED_HITL_MEMORY_TYPES:
            return {
                "ok": False,
                "status": "error",
                "error_code": "protected_memory_type",
                "recovery_hint": f"Memory #{args.supersedes_id} ({old.mtype}) is system-evidenced and cannot be superseded by chat.",
            }
        if old.status != "ACTIVE":
            return {
                "ok": False,
                "status": "error",
                "error_code": "supersedes_target_not_active",
                "recovery_hint": f"Memory #{args.supersedes_id} has status={old.status!r}; only ACTIVE memories can be superseded.",
            }

    idem_key = PROPOSE_MEMORY_CANDIDATE_SPEC.compute_idempotency_key(ctx, args)
    preview_fields = [
        {"label": "记忆类型", "value": args.mtype},
        {"label": "候选内容", "value": args.content},
    ]
    if args.supersedes_id is not None:
        preview_fields.append({"label": "替代旧记忆", "value": f"#{args.supersedes_id}"})
    summary_meta = {
        "title": f"写入确认记忆（{args.mtype}）",
        "summary": args.content,
        "preview_fields": preview_fields,
    }
    return await _persist_proposal_idempotent(
        session,
        ctx=ctx,
        tool_name="propose_memory_candidate",
        idem_key=idem_key,
        args_dict=args.model_dump(mode="json"),
        summary_meta=summary_meta,
    )


async def _exec_propose_practice_question(
    session: AsyncSession, ctx: AgentToolContext, args: ProposePracticeQuestionArgs
) -> dict[str, Any]:
    idem_key = PROPOSE_PRACTICE_QUESTION_SPEC.compute_idempotency_key(ctx, args)
    summary_meta = {
        "title": f"加入专项练习草稿题（{args.topic} · L{args.difficulty}）",
        "summary": args.title,
        "preview_fields": [
            {"label": "题型 / 难度", "value": f"{args.qtype.upper()} · L{args.difficulty}"},
            {"label": "主题域", "value": args.topic},
            {"label": "评测隔离", "value": "PRACTICE_ONLY · UNCALIBRATED"},
        ],
    }
    return await _persist_proposal_idempotent(
        session,
        ctx=ctx,
        tool_name="propose_practice_question",
        idem_key=idem_key,
        args_dict=args.model_dump(mode="json"),
        summary_meta=summary_meta,
    )


PROPOSE_MEMORY_CANDIDATE_SPEC = AgentToolSpec(
    name="propose_memory_candidate",
    description="Propose adding or superseding a user goal/preference/project-decision memory (requires explicit user approval).",
    args_model=ProposeMemoryCandidateArgs,
    side_effect_level="PROPOSAL_WRITE",
    handler=_exec_propose_memory_candidate,
)

PROPOSE_PRACTICE_QUESTION_SPEC = AgentToolSpec(
    name="propose_practice_question",
    description="Propose a workspace-private PRACTICE_ONLY follow-up interview question from exposed gaps (requires explicit user approval).",
    args_model=ProposePracticeQuestionArgs,
    side_effect_level="PROPOSAL_WRITE",
    handler=_exec_propose_practice_question,
)

HITL_PROPOSAL_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    PROPOSE_STUDY_NOTE_SPEC,
    PROPOSE_MEMORY_CANDIDATE_SPEC,
    PROPOSE_PRACTICE_QUESTION_SPEC,
)


async def _commit_memory_proposal(
    session: AsyncSession, inv: ToolInvocation, now: datetime
) -> dict[str, Any]:
    args = ProposeMemoryCandidateArgs.model_validate(inv.arguments_json or {})
    if args.mtype not in ALLOWED_HITL_MEMORY_TYPES:
        raise HTTPException(422, f"Disallowed HITL memory type: {args.mtype}")

    old_mem: MemoryItem | None = None
    superseded_id: int | None = None
    if args.supersedes_id is not None:
        old_mem = await session.scalar(
            select(MemoryItem)
            .where(
                MemoryItem.id == args.supersedes_id,
                MemoryItem.workspace_id == inv.workspace_id,
            )
            .with_for_update()
        )
        if old_mem is None:
            raise HTTPException(409, f"Target memory #{args.supersedes_id} no longer exists")
        if old_mem.mtype not in ALLOWED_HITL_MEMORY_TYPES:
            raise HTTPException(409, f"Memory #{args.supersedes_id} is system-protected and cannot be superseded")
        if old_mem.status != "ACTIVE":
            raise HTTPException(409, f"Memory #{args.supersedes_id} is already {old_mem.status} and cannot be superseded again")
        superseded_id = old_mem.id

    mem = MemoryItem(
        workspace_id=inv.workspace_id,
        mtype=args.mtype,
        content=args.content,
        source="USER",
        source_ref=f"memory:{superseded_id}" if superseded_id else f"hitl:{inv.id}",
        status="ACTIVE",
        freshness="CURRENT",
        supersedes_id=superseded_id,
        confirmed_at=now,
        meta={
            "origin": "hitl_tool_proposal",
            "invocation_id": inv.id,
            "session_id": inv.session_id,
            "message_id": inv.message_id,
            "reason": args.reason,
        },
    )
    session.add(mem)
    await session.flush()

    if old_mem is not None:
        old_mem.status = "SUPERSEDED"
        old_mem.freshness = "OUTDATED"
        old_mem.superseded_by = mem.id
        old_mem.revision = int(old_mem.revision or 1) + 1
        if old_mem.mtype in LEARNING_TYPES:
            await invalidate_memory_dependents(
                session, inv.workspace_id, old_mem.id, "用户在对话审批中更新了所引用的学习记忆"
            )

    return {
        "entity": "memory_item",
        "memory_id": mem.id,
        "mtype": mem.mtype,
        "supersedes_id": superseded_id,
    }


async def _commit_practice_question_proposal(
    session: AsyncSession, inv: ToolInvocation
) -> dict[str, Any]:
    args = ProposePracticeQuestionArgs.model_validate(inv.arguments_json or {})
    short_code = f"HITL-{inv.idempotency_key[:10].upper()}"
    existing_q = await session.scalar(
        select(Question).where(Question.short_code == short_code)
    )
    if existing_q is not None:
        if existing_q.workspace_id != inv.workspace_id:
            short_code = f"HITL-{inv.id}-{inv.idempotency_key[:6].upper()}"
        else:
            return {
                "entity": "practice_question",
                "question_id": existing_q.id,
                "short_code": existing_q.short_code,
                "assessment_use": "PRACTICE_ONLY",
            }

    matched_skill_id = await session.scalar(
        select(Skill.id).where(func.lower(Skill.key) == args.topic.lower()).limit(1)
    )
    q_row = Question(
        short_code=short_code,
        workspace_id=inv.workspace_id,
        title=args.title,
        qtype=args.qtype,
        topic=args.topic.lower()[:64],
        skill_id=matched_skill_id,
        difficulty=args.difficulty,
        source_type=SOURCE_PRIVATE,
        rubric={
            "points": [{"title": pt, "detail": ""} for pt in args.key_points],
            "key_points": list(args.key_points),
            "max_points": 5.0,
            "calibration_status": "UNCALIBRATED",
        },
        tags=["hitl-practice", args.topic.lower()[:32]],
        generation_meta={
            "assessment_use": "PRACTICE_ONLY",
            "origin": "hitl_practice",
            "hitl_invocation_id": inv.id,
            "session_id": inv.session_id,
            "rubric_calibration_status": "UNCALIBRATED",
        },
    )
    session.add(q_row)
    await session.flush()
    return {
        "entity": "practice_question",
        "question_id": q_row.id,
        "short_code": q_row.short_code,
        "assessment_use": "PRACTICE_ONLY",
        "rubric_calibration_status": "UNCALIBRATED",
    }


async def commit_practice_question_wrapper(session: AsyncSession, inv: ToolInvocation, _now: datetime) -> dict[str, Any]:
    return await _commit_practice_question_proposal(session, inv)
