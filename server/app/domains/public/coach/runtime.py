"""公开版教练回合后台运行器、租约心跳与增量事件轮询流。"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
from time import monotonic

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update

from app.domains.public.coach.schemas import (
    MODEL_TIMEOUT,
    OUTPUT_BUDGET,
    REPLY_ORIGINS,
    STUDY_ACTIONS,
    TURN_LEASE,
    CandidateChanges,
    EmptyReply,
    Feedback,
    Followup,
    InvalidReply,
    TurnContext,
    effective_status,
    now,
    thread_candidates,
    thread_turns,
    turn_view,
)
from app.domains.public.model_gateway import PublicModelError
from app.models.public_coach import CoachCandidate, CoachThread, CoachTurn
from app.platform.i18n.core import message as localized_message
from app.platform.i18n.core import request_language, using_language

log = logging.getLogger(__name__)

def _pkg():
    return sys.modules[__package__]

def _model_json(raw):
    value = raw.strip()
    first_line, _, body = value.partition("\n")
    if first_line.strip().lower() in {"```", "```json"} and body.endswith("```"):
        value = body[:-3].strip()
    if not value:
        raise EmptyReply
    return value


def _structured_result(context, raw):
    turn = context.turn
    value = _model_json(raw)
    if turn.action == "generate":
        changes = CandidateChanges.model_validate_json(value)
        available = {item.number for item in context.candidates if not item.superseded}
        replacements = [item.replace_number for item in changes.questions if item.replace_number is not None]
        if len(replacements) != len(set(replacements)) or not set(replacements).issubset(available):
            raise InvalidReply
        if turn.target_number is not None and (replacements != [turn.target_number] or len(changes.questions) != 1):
            raise InvalidReply
        return changes.reply, changes
    if turn.action == "answer":
        followup = Followup.model_validate_json(value)
        if followup.quote not in (turn.user_text or ""):
            raise InvalidReply
        return followup.question, followup

    feedback = Feedback.model_validate_json(value)
    answers = {
        "initial": next((item.user_text for item in context.history if item.action == "answer"), None),
        "followup": next((item.user_text for item in context.history if item.action == "followup_answer"), None),
    }
    feedback.covered = [point for point in feedback.covered if point.quote in (answers[point.answer] or "")][:5]
    feedback.gaps = feedback.gaps[:5]
    feedback.next_steps = feedback.next_steps[:4]
    return "", feedback


def _apply_candidates(db, thread, turn, candidates, changes):
    active = {item.number: item for item in candidates if not item.superseded}
    next_number = max(active, default=0) + 1
    for draft in changes.questions:
        number = draft.replace_number
        if number is None:
            number = next_number
            next_number += 1
        else:
            active[number].superseded = True
        db.add(
            CoachCandidate(
                thread_id=thread.id,
                turn_id=turn.id,
                number=number,
                title=draft.title,
                reference=draft.reference,
            )
        )


async def _load_context(workspace_id, thread_id, turn_id, attempt):
    from app.domains.public.memory_context import confirmed_context

    async with _pkg().SessionLocal() as db:
        thread = await db.scalar(
            select(CoachThread).where(
                CoachThread.id == thread_id,
                CoachThread.workspace_id == workspace_id,
            )
        )
        if thread is None:
            return None
        turns = await thread_turns(db, thread_id)
        turn = next((row for row in turns if row.id == turn_id), None)
        if turn is None or turn.attempt != attempt or effective_status(turn) != "generating":
            return None
        candidates = await thread_candidates(db, thread_id) if turn.action == "generate" else []
        memories = await confirmed_context(db, workspace_id)
        return TurnContext(thread, turn, [row for row in turns if row.id < turn.id], candidates, memories)


async def _update_turn(turn_id, attempt, **values):
    async with _pkg().SessionLocal() as db:
        changed = await db.execute(
            update(CoachTurn)
            .where(
                CoachTurn.id == turn_id,
                CoachTurn.attempt == attempt,
                CoachTurn.status == "generating",
                CoachTurn.expires_at > now(),
            )
            .values(**values)
        )
        await db.commit()
        return bool(changed.rowcount)


async def _finish_turn(context, reply, result=None):
    turn_id = context.turn.id
    async with _pkg().SessionLocal() as db:
        thread = await db.scalar(
            select(CoachThread)
            .where(
                CoachThread.id == context.thread.id,
                CoachThread.workspace_id == context.thread.workspace_id,
            )
            .with_for_update()
        )
        if thread is None:
            return
        turn = await db.scalar(
            select(CoachTurn)
            .where(
                CoachTurn.id == turn_id,
                CoachTurn.thread_id == thread.id,
            )
            .with_for_update()
        )
        if turn is None or turn.attempt != context.turn.attempt or effective_status(turn) != "generating":
            return
        if isinstance(result, CandidateChanges):
            _apply_candidates(db, thread, turn, await thread_candidates(db, thread.id), result)
        else:
            turn.result = result.model_dump() if result else None
        turn.reply = reply
        turn.status = "completed"
        turn.expires_at = None
        thread.updated_at = now()
        await db.commit()


def _public_error(exc, language=None):
    from app.platform.security.outbound import SAFE_MESSAGE
    if (isinstance(exc, PublicModelError) and isinstance(exc.detail, dict)
            and exc.detail.get("code") == "MODEL_OUTBOUND_POLICY"):
        return SAFE_MESSAGE
    if isinstance(exc, PublicModelError) and isinstance(exc.detail, str):
        return exc.detail
    status = getattr(exc, "status_code", None)
    if status == 429:
        return localized_message("coach.error.quota", language)
    if isinstance(exc, TimeoutError) or status in {408, 504}:
        return localized_message("coach.error.timeout", language)
    if isinstance(exc, EmptyReply):
        return localized_message("coach.error.empty", language)
    if isinstance(exc, (ValidationError, InvalidReply)):
        return localized_message("coach.error.format", language)
    return localized_message("coach.error.failed", language)


async def run_turn(workspace_id, thread_id, turn_id, attempt):
    context = None
    try:
        async with asyncio.timeout(MODEL_TIMEOUT):
            context = await _load_context(workspace_id, thread_id, turn_id, attempt)
            if context is None:
                return
            with using_language(context.turn.response_language or "zh-CN"):
                action = context.turn.action
                key = f"coach:{turn_id}:{attempt}"
                messages = context.messages()
                if action in {"chat", "hint"}:
                    reply = ""
                    last_saved = 0.0
                    async for fragment in _pkg().stream_text(
                        workspace_id,
                        key,
                        messages,
                        max_tokens=OUTPUT_BUDGET[action],
                    ):
                        reply += fragment.replace("\x00", "")
                        if reply.strip() and monotonic() - last_saved >= 0.15:
                            if not await _update_turn(turn_id, attempt, reply=reply):
                                return
                            last_saved = monotonic()
                    if not reply.strip():
                        raise EmptyReply
                    await _finish_turn(context, reply)
                else:
                    raw = await _pkg().complete_text(workspace_id, key, messages, max_tokens=OUTPUT_BUDGET[action])
                    reply, result = _structured_result(context, raw)
                    await _finish_turn(context, reply, result)
    except Exception as exc:
        log.warning(
            "Public coach turn failed",
            extra={
                "coach_turn_id": turn_id,
                "attempt": attempt,
                "error_type": type(exc).__name__,
            },
        )
        await _update_turn(turn_id, attempt, status="failed", error=_public_error(exc, context.turn.response_language if context else None), expires_at=None)


async def turn_events(workspace_id, thread_id, turn_id):
    previous = None
    last_heartbeat = monotonic()
    while True:
        async with _pkg().SessionLocal() as db:
            turn = await db.scalar(
                select(CoachTurn)
                .join(CoachThread)
                .where(
                    CoachTurn.id == turn_id,
                    CoachThread.id == thread_id,
                    CoachThread.workspace_id == workspace_id,
                )
            )
        if turn is None:
            yield "event: unavailable\ndata: {}\n\n"
            return
        snapshot = turn_view(turn)
        if snapshot != previous:
            yield "data: " + json.dumps(snapshot, ensure_ascii=False) + "\n\n"
            previous = snapshot
        if snapshot["status"] != "generating":
            return
        if monotonic() - last_heartbeat >= 10:
            yield ": keep-alive\n\n"
            last_heartbeat = monotonic()
        await asyncio.sleep(_pkg().POLL_INTERVAL)
