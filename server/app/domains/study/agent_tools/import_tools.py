"""Agent tools for in-chat guided interview-experience teaching & staging progression (Sub-project A)."""
from __future__ import annotations

from typing import Any

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.study.import_staging import hydrate_import_staging, update_import_staging
from app.models import StudySession


class GetSessionImportChecklistArgs(StrictToolArgs):
    pass


class AdvanceImportQuestionArgs(StrictToolArgs):
    question_number: int | None = Field(
        default=None,
        ge=1,
        le=30,
        description="Optional 1-based question number to jump to. If omitted, advances to the next uncovered question.",
    )
    mark_current_covered: bool = Field(
        default=True,
        description="Whether to mark the previously active question as covered.",
    )
    open_commit_card: bool = Field(
        default=False,
        description="Set true when all questions are covered or the user asks to pick/save questions to the question bank.",
    )


async def _exec_get_session_import_checklist(
    session: AsyncSession,
    ctx: AgentToolContext,
    _args: GetSessionImportChecklistArgs,
) -> dict[str, Any]:
    if not ctx.session_id:
        return {"ok": False, "status": "error", "error_code": "no_session", "items": []}
    row = await session.scalar(
        select(StudySession).where(StudySession.id == ctx.session_id, StudySession.workspace_id == ctx.workspace_id)
    )
    if row is None:
        return {"ok": False, "status": "error", "error_code": "session_not_found", "items": []}
    staging = await hydrate_import_staging(session, ctx.workspace_id, row)
    if not staging:
        return {"ok": True, "status": "ok", "has_import": False, "items": []}
    return {
        "ok": True,
        "status": "ok",
        "has_import": True,
        "source_label": staging.get("source_label"),
        "parse_mode": staging.get("parse_mode"),
        "active_question_number": int(staging.get("active_index", 0)) + 1,
        "total": len(staging.get("items") or []),
        "show_commit_card": bool(staging.get("show_commit_card")),
        "items": [
            {
                "order_no": it["order_no"],
                "item_id": it["item_id"],
                "title": it["title"],
                "skill_key": it.get("suggested_skill_key"),
                "teach_status": it.get("teach_status"),
                "is_duplicate": it.get("is_duplicate_of") is not None,
                "selected_to_save": bool(it.get("selected_to_save")),
                "saved": it.get("saved_question_id") is not None,
            }
            for it in staging.get("items") or []
        ],
    }


async def _exec_advance_import_question(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: AdvanceImportQuestionArgs,
) -> dict[str, Any]:
    if not ctx.session_id:
        return {"ok": False, "status": "error", "error_code": "no_session"}
    row = await session.scalar(
        select(StudySession)
        .where(StudySession.id == ctx.session_id, StudySession.workspace_id == ctx.workspace_id)
        .with_for_update()
    )
    if row is None:
        return {"ok": False, "status": "error", "error_code": "session_not_found"}
    raw = (row.context or {}).get("interview_import")
    if not isinstance(raw, dict) or not (raw.get("items") or []):
        return {
            "ok": False,
            "status": "error",
            "error_code": "no_active_import_checklist",
            "recovery_hint": "No interview import checklist is attached to this chat session yet.",
        }

    items = raw["items"]
    n = len(items)
    cur_idx = int(raw.get("active_index", 0))
    mark_idx = cur_idx if args.mark_current_covered else None

    next_idx: int | None = None
    open_commit = args.open_commit_card
    if args.question_number is not None:
        next_idx = max(0, min(n - 1, args.question_number - 1))
    elif not open_commit:
        # Advance to next index; if already at the last question, open commit card!
        if cur_idx + 1 < n:
            next_idx = cur_idx + 1
        else:
            open_commit = True

    updated = await update_import_staging(
        session,
        ctx.workspace_id,
        row,
        active_index=next_idx,
        mark_covered_index=mark_idx,
        show_commit_card=True if open_commit else None,
    )
    active_i = int(updated.get("active_index", 0))
    cur_item = updated["items"][active_i] if updated.get("items") else None
    return {
        "ok": True,
        "status": "ok",
        "active_question_number": active_i + 1,
        "total": len(updated.get("items") or []),
        "current_question": cur_item,
        "show_commit_card": bool(updated.get("show_commit_card")),
        "all_covered": all(it.get("teach_status") == "covered" for it in (updated.get("items") or [])),
    }


GET_SESSION_IMPORT_CHECKLIST_SPEC = AgentToolSpec(
    name="get_session_import_checklist",
    description="Read the current chat session's extracted interview-experience questions (1..N), teaching status, duplicate flags, and user save selections.",
    args_model=GetSessionImportChecklistArgs,
    side_effect_level="READ_ONLY",
    handler=_exec_get_session_import_checklist,
)

ADVANCE_IMPORT_QUESTION_SPEC = AgentToolSpec(
    name="advance_import_question",
    description=(
        "Mark the current interview-experience question as covered and move to the next question "
        "(or a specified question_number 1..N), or open the in-chat multi-select bank commit card once finished."
    ),
    args_model=AdvanceImportQuestionArgs,
    side_effect_level="AUTONOMOUS_MEMORY_WRITE",
    handler=_exec_advance_import_question,
)

IMPORT_STAGING_TOOL_SPECS: tuple[AgentToolSpec, ...] = (
    GET_SESSION_IMPORT_CHECKLIST_SPEC,
    ADVANCE_IMPORT_QUESTION_SPEC,
)
