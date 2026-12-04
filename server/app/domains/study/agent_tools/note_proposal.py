"""伴学笔记 Tier-1 HITL 写提案工具与审批落库处理器（`propose_study_note`）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.hitl import _persist_proposal_idempotent
from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.models import ToolInvocation
from app.models.study_chat import StudySession
from app.models.study_notes import StudyNote, StudyNoteVersion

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


PROPOSE_STUDY_NOTE_SPEC = AgentToolSpec(
    name="propose_study_note",
    description="Propose saving or updating a structured Markdown StudyNote (requires explicit user approval before writing).",
    args_model=ProposeStudyNoteArgs,
    side_effect_level="PROPOSAL_WRITE",
    handler=_exec_propose_study_note,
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

