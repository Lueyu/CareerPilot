"""Tier-1 Human-in-the-Loop (HITL) Domain Write Proposal Tools & Idempotent Executor (Wave 3 K2).

Implements 3 real CareerPilot domain write-proposal tools (`PROPOSAL_WRITE`):
1. `propose_study_note` — Drafts a structured Markdown study note for user approval.
2. `propose_memory_candidate` — Proposes a user-confirmable goal/preference/decision memory (with optional `supersedes_id`).
3. `propose_practice_question` — Proposes a workspace-private `PRACTICE_ONLY` (`UNCALIBRATED`) follow-up practice question.

Invariants:
- Invoking a `PROPOSAL_WRITE` tool NEVER mutates `study_notes`, `memory_items`, or `questions` directly;
  it atomically upserts a `ToolInvocation` row (`status='PENDING_APPROVAL'`) keyed by `(workspace_id, idempotency_key)`.
- Approving a `ToolInvocation` acquires `Workspace FOR UPDATE` -> `ToolInvocation FOR UPDATE`,
  is 100% idempotent on replay/crash/concurrent double-click, and commits the domain entity in the same transaction.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MemoryItem, Question, Skill, ToolInvocation, Workspace
from app.models.question import SOURCE_PRIVATE
from app.models.study_chat import StudySession
from app.models.study_notes import StudyNote, StudyNoteVersion
from app.services.agent_tools import (
    AgentToolContext,
    AgentToolSpec,
    StrictToolArgs,
)
from app.services.learning_memory import LEARNING_TYPES, invalidate_memory_dependents

ALLOWED_HITL_MEMORY_TYPES = frozenset(
    {"CareerGoal", "Preference", "LearningPreference", "ProjectDecision"}
)


class ProposeStudyNoteArgs(StrictToolArgs):
    title: str = Field(min_length=2, max_length=160, description="Concise title for the proposed study note.")
    body_markdown: str = Field(
        min_length=10,
        max_length=12_000,
        description="Structured Markdown note body summarizing key mechanisms, pitfalls, and takeaways.",
    )
    tags: list[str] = Field(default_factory=list, max_length=8, description="Up to 8 short topic tags.")

    @field_validator("tags")
    @classmethod
    def _clean_tags(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for item in value:
            t = item.strip()[:32]
            if t and t not in out:
                out.append(t)
        return out[:8]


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


def serialize_invocation(row: ToolInvocation) -> dict[str, Any]:
    summary = dict(row.summary_json or {})
    return {
        "invocation_id": row.id,
        "workspace_id": row.workspace_id,
        "session_id": row.session_id,
        "message_id": row.message_id,
        "tool_call_id": row.tool_call_id,
        "tool_name": row.tool_name,
        "side_effect_level": row.side_effect_level,
        "idempotency_key": row.idempotency_key,
        "status": row.status,
        "title": summary.get("title", row.tool_name),
        "summary": summary.get("summary", ""),
        "preview_fields": summary.get("preview_fields", []),
        "arguments": row.arguments_json or {},
        "result": row.result_json,
        "reject_reason": row.reject_reason,
        "revision": row.revision,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
        "executed_at": row.executed_at.isoformat() if row.executed_at else None,
        "rejected_at": row.rejected_at.isoformat() if row.rejected_at else None,
    }


async def _persist_proposal_idempotent(
    session: AsyncSession,
    *,
    ctx: AgentToolContext,
    tool_name: str,
    idem_key: str,
    args_dict: dict[str, Any],
    summary_meta: dict[str, Any],
) -> dict[str, Any]:
    stmt = (
        pg_insert(ToolInvocation)
        .values(
            workspace_id=ctx.workspace_id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            tool_call_id=ctx.tool_call_id or "",
            tool_name=tool_name,
            side_effect_level="PROPOSAL_WRITE",
            idempotency_key=idem_key,
            status=ToolInvocation.STATUS_PENDING,
            arguments_json=args_dict,
            summary_json=summary_meta,
            revision=1,
        )
        .on_conflict_do_nothing(constraint="uq_tool_invocations_ws_idem")
    )
    await session.execute(stmt)
    await session.flush()

    inv = await session.scalar(
        select(ToolInvocation).where(
            ToolInvocation.workspace_id == ctx.workspace_id,
            ToolInvocation.idempotency_key == idem_key,
        )
    )
    assert inv is not None
    ui_card = serialize_invocation(inv)
    ui_card["type"] = "tool_proposal"
    return {
        "ok": True,
        "status": "pending_approval",
        "invocation_id": inv.id,
        "tool_name": tool_name,
        "side_effect_level": "PROPOSAL_WRITE",
        "idempotency_key": idem_key,
        "current_status": inv.status,
        "governance_notice": (
            "Proposal persisted as PENDING_APPROVAL. Do NOT state that the item has already been saved; "
            "inform the user they can review and click Approve on the confirmation card."
        ),
        "_ui_proposal_block": ui_card,
    }


async def _exec_propose_study_note(
    session: AsyncSession, ctx: AgentToolContext, args: ProposeStudyNoteArgs
) -> dict[str, Any]:
    idem_key = PROPOSE_STUDY_NOTE_SPEC.compute_idempotency_key(ctx, args)
    excerpt = " ".join(args.body_markdown.split())[:140]
    summary_meta = {
        "title": f"保存学习笔记：《{args.title}》",
        "summary": excerpt + ("…" if len(args.body_markdown) > 140 else ""),
        "preview_fields": [
            {"label": "标题", "value": args.title},
            {"label": "标签", "value": ", ".join(args.tags) if args.tags else "无"},
            {"label": "篇幅", "value": f"{len(args.body_markdown)} 字符"},
        ],
    }
    return await _persist_proposal_idempotent(
        session,
        ctx=ctx,
        tool_name="propose_study_note",
        idem_key=idem_key,
        args_dict=args.model_dump(mode="json"),
        summary_meta=summary_meta,
    )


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


PROPOSE_STUDY_NOTE_SPEC = AgentToolSpec(
    name="propose_study_note",
    description="Propose saving or updating a structured Markdown StudyNote (requires explicit user approval before writing).",
    args_model=ProposeStudyNoteArgs,
    side_effect_level="PROPOSAL_WRITE",
    handler=_exec_propose_study_note,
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


async def _commit_study_note_proposal(
    session: AsyncSession, inv: ToolInvocation, now: datetime
) -> dict[str, Any]:
    args = ProposeStudyNoteArgs.model_validate(inv.arguments_json or {})
    lineage_sessions: list[int] = []
    origin_sid = inv.session_id
    if origin_sid is not None:
        exists_sid = await session.scalar(
            select(StudySession.id).where(
                StudySession.id == origin_sid,
                StudySession.workspace_id == inv.workspace_id,
            )
        )
        if exists_sid is not None:
            lineage_sessions.append(origin_sid)
        else:
            origin_sid = None

    # Never overwrite an existing StudyNote bound to `origin_sid` (preserves formal session summary notes
    # and allows approving multiple distinct HITL topic notes inside one conversation).
    if origin_sid is not None:
        occupied = await session.scalar(
            select(StudyNote.id).where(
                StudyNote.workspace_id == inv.workspace_id,
                StudyNote.origin_session_id == origin_sid,
            )
        )
        if occupied is not None:
            origin_sid = None

    if origin_sid is None:
        anchor_sess = StudySession(
            workspace_id=inv.workspace_id,
            title=args.title[:80],
            hidden_at=now,
            context={
                "origin": "hitl_tool_proposal",
                "parent_session_id": inv.session_id,
                "invocation_id": inv.id,
            },
        )
        session.add(anchor_sess)
        await session.flush()
        origin_sid = anchor_sess.id
        if not lineage_sessions:
            lineage_sessions.append(origin_sid)

    note = StudyNote(
        workspace_id=inv.workspace_id,
        origin_session_id=origin_sid,
        title=args.title,
        updated_at=now,
    )
    session.add(note)
    await session.flush()

    body = args.body_markdown
    if args.tags:
        tag_line = "Tags: " + ", ".join(f"`{t}`" for t in args.tags)
        body = f"{body}\n\n---\n{tag_line}"

    version = StudyNoteVersion(
        note_id=note.id,
        base_version_id=None,
        source_version_id=None,
        title=args.title,
        body=body,
        author="HITL_APPROVED",
        model="hitl",
        sources=[],
        session_ids=lineage_sessions,
        coverage=[inv.message_id] if inv.message_id else [],
    )
    session.add(version)
    await session.flush()

    note.current_version_id = version.id
    note.updated_at = now
    return {
        "entity": "study_note",
        "note_id": note.id,
        "version_id": version.id,
        "title": note.title,
    }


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


async def approve_tool_invocation(
    session: AsyncSession,
    workspace_id: int,
    invocation_id: int,
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Atomically approve and execute a Tier-1 `ToolInvocation` with strict idempotency."""
    # Lock Workspace first -> ToolInvocation second to prevent AB-BA deadlocks
    await session.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    inv = await session.scalar(
        select(ToolInvocation)
        .where(
            ToolInvocation.id == invocation_id,
            ToolInvocation.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if inv is None:
        raise HTTPException(404, "Tool invocation not found")

    if inv.status == ToolInvocation.STATUS_EXECUTED:
        return {**serialize_invocation(inv), "already_executed": True}

    if inv.status == ToolInvocation.STATUS_REJECTED:
        raise HTTPException(409, "Rejected tool proposal cannot be approved")

    if expected_revision is not None and inv.revision != expected_revision:
        raise HTTPException(409, f"Revision conflict: expected {expected_revision}, got {inv.revision}")

    now = datetime.now(timezone.utc)
    inv.status = ToolInvocation.STATUS_APPROVED
    inv.approved_at = now

    if inv.tool_name == "propose_study_note":
        result = await _commit_study_note_proposal(session, inv, now)
    elif inv.tool_name == "propose_memory_candidate":
        result = await _commit_memory_proposal(session, inv, now)
    elif inv.tool_name == "propose_practice_question":
        result = await _commit_practice_question_proposal(session, inv)
    else:
        raise HTTPException(422, f"Unsupported proposal tool: {inv.tool_name}")

    inv.status = ToolInvocation.STATUS_EXECUTED
    inv.executed_at = now
    inv.result_json = result
    inv.revision = int(inv.revision or 1) + 1
    await session.commit()
    return {**serialize_invocation(inv), "already_executed": False}


async def reject_tool_invocation(
    session: AsyncSession,
    workspace_id: int,
    invocation_id: int,
    *,
    reason: str | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Atomically reject a pending Tier-1 `ToolInvocation`."""
    await session.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    inv = await session.scalar(
        select(ToolInvocation)
        .where(
            ToolInvocation.id == invocation_id,
            ToolInvocation.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if inv is None:
        raise HTTPException(404, "Tool invocation not found")

    if inv.status == ToolInvocation.STATUS_REJECTED:
        return {**serialize_invocation(inv), "already_rejected": True}

    if inv.status == ToolInvocation.STATUS_EXECUTED:
        raise HTTPException(409, "Executed tool proposal cannot be rejected")

    if expected_revision is not None and inv.revision != expected_revision:
        raise HTTPException(409, f"Revision conflict: expected {expected_revision}, got {inv.revision}")

    now = datetime.now(timezone.utc)
    inv.status = ToolInvocation.STATUS_REJECTED
    inv.rejected_at = now
    inv.reject_reason = (reason or "").strip()[:300] or None
    inv.revision = int(inv.revision or 1) + 1
    await session.commit()
    return {**serialize_invocation(inv), "already_rejected": False}
