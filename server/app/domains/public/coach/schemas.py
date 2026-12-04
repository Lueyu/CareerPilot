"""公开版教练输入/输出严格契约、状态视图与对话消息组装。"""
from __future__ import annotations

import logging
from app.platform.i18n.core import request_language
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from app.models.public_coach import CoachCandidate, CoachThread, CoachTurn
from app.platform.i18n.core import message as localized_message
from app.domains.public.model_gateway import _MAX_INPUT_BYTES

from app.models.public_coach import CoachCandidate, CoachThread, CoachTurn
from app.domains.public.model_gateway import _MAX_INPUT_BYTES, PublicModelError, complete_text, stream_text

log = logging.getLogger(__name__)
MODEL_TIMEOUT = 135
TURN_LEASE = timedelta(seconds=MODEL_TIMEOUT + 15)
POLL_INTERVAL = 0.25

Mode = Literal["study", "interview"]
Action = Literal["chat", "generate", "hint", "answer", "followup_answer", "finish"]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=500, pattern=r"^[^\x00]+$")]
Paragraph = Annotated[str, StringConstraints(min_length=1, max_length=1800, pattern=r"^[^\x00]+$")]
UserText = Annotated[str, StringConstraints(min_length=1, max_length=6000, pattern=r"^[^\x00]+$")]
STUDY_ACTIONS = ("chat", "generate")
USER_ORIGINS = {
    "chat": "user_statement",
    "generate": "user_request",
    "answer": "independent_answer",
    "followup_answer": "followup_answer",
}
REPLY_ORIGINS = {
    "chat": "model_explanation",
    "generate": "model_candidates",
    "hint": "model_hint",
    "answer": "model_followup",
    "finish": "model_feedback",
}
OUTPUT_BUDGET = {"chat": 3200, "hint": 1800, "generate": 6000, "answer": 3000, "finish": 4000}


class EmptyReply(ValueError):
    pass


class InvalidReply(ValueError):
    pass


def now():
    return datetime.now(timezone.utc)


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ThreadInput(InputModel):
    mode: Mode
    question_id: int | None = Field(default=None, gt=0)
    direction: str = Field(default="", max_length=64, pattern=r"^[^\x00]*$")


class TurnInput(InputModel):
    request_id: UUID
    action: Action
    text: UserText | None = None
    target_number: int | None = Field(default=None, gt=0)


class ModelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class CandidateDraft(ModelOutput):
    title: ShortText
    reference: Paragraph | None = None
    replace_number: int | None = Field(default=None, gt=0)


class CandidateChanges(ModelOutput):
    reply: ShortText
    questions: list[CandidateDraft] = Field(min_length=1, max_length=8)


class Followup(ModelOutput):
    quote: ShortText
    question: ShortText


class CoveredPoint(ModelOutput):
    answer: Literal["initial", "followup"]
    quote: ShortText
    comment: ShortText


class Feedback(ModelOutput):
    covered: list[CoveredPoint]
    gaps: list[ShortText]
    next_steps: list[ShortText]


def effective_status(turn):
    if turn.status == "generating" and turn.expires_at and turn.expires_at <= now():
        return "failed"
    return turn.status


def turn_view(turn):
    status = effective_status(turn)
    origin = USER_ORIGINS.get(turn.action)
    if turn.action == "answer" and turn.assisted:
        origin = "assisted_answer"
    return {
        "id": turn.id,
        "action": turn.action,
        "user_text": turn.user_text,
        "user_origin": origin,
        "assisted": turn.assisted,
        "target_number": turn.target_number,
        "reply": turn.reply,
        "reply_origin": REPLY_ORIGINS.get(turn.action),
        "result": turn.result,
        "status": status,
        "error": turn.error or (localized_message("coach.expired", turn.response_language or "zh-CN") if status != turn.status else None),
        "attempt": turn.attempt,
        "created_at": turn.created_at.isoformat(),
    }


def interview_actions(turns):
    initial = next((turn for turn in turns if turn.action == "answer"), None)
    if initial is None:
        return ["answer"] if turns else ["answer", "hint"]
    if initial.status != "completed" or any(turn.action == "finish" for turn in turns):
        return []
    if any(turn.action == "followup_answer" for turn in turns):
        return ["finish"]
    actions = ["followup_answer", "finish"]
    if not any(turn.action == "hint" and turn.id > initial.id for turn in turns):
        actions.append("hint")
    return actions


async def thread_turns(db, thread_id):
    return list(await db.scalars(select(CoachTurn).where(CoachTurn.thread_id == thread_id).order_by(CoachTurn.id)))


async def thread_candidates(db, thread_id):
    return list(
        await db.scalars(
            select(CoachCandidate)
            .where(CoachCandidate.thread_id == thread_id)
            .order_by(CoachCandidate.number, CoachCandidate.id)
        )
    )


def _hint_exposure(turns):
    initial = next((turn for turn in turns if turn.action == "answer"), None)
    return any(
        turn.action == "hint" and bool(turn.reply) and (initial is None or turn.id > initial.id) for turn in turns
    )


def admit_turn(thread, turns, body):
    actions = STUDY_ACTIONS if thread.mode == "study" else interview_actions(turns)
    if turns and effective_status(turns[-1]) == "generating":
        raise HTTPException(409, localized_message("errors.wait_for_the_current_reply_to_finish"))
    if body.action not in actions:
        raise HTTPException(409, localized_message("errors.this_action_is_unavailable_at_the_current_step"))
    if body.action in USER_ORIGINS and body.text is None:
        raise HTTPException(422, localized_message("errors.enter_some_text"))
    if body.action not in USER_ORIGINS and body.text is not None:
        raise HTTPException(422, localized_message("errors.this_step_does_not_need_a_text_response"))
    if body.target_number is not None and body.action != "generate":
        raise HTTPException(422, localized_message("errors.specify_a_question_number_only_when_revising_a_candidate"))

    last = turns[-1] if turns else None
    assisted = _hint_exposure(turns) if body.action in {"answer", "followup_answer"} else None
    turn = CoachTurn(
        thread_id=thread.id,
        request_id=str(body.request_id),
        action=body.action,
        user_text=body.text,
        response_language=request_language(),
        assisted=assisted,
        target_number=body.target_number,
        status="completed" if body.action == "followup_answer" else "generating",
    )
    if turn.status == "generating":
        turn.expires_at = now() + TURN_LEASE
    # Fence off an expired worker before admitting a newer turn.
    if last and last.status == "generating":
        last.status = "failed"
        last.error = localized_message("coach.expired", last.response_language or "zh-CN")
        last.expires_at = None
    return turn


def _json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def _fit_context(retained, items, byte_limit):
    used = 0
    for key, item in items:
        if used >= byte_limit:
            break
        # json.dumps separates list entries with a comma and a space.
        size = _json_bytes(item) + (2 if retained else 0)
        if used + size <= byte_limit:
            retained[key] = item
            used += size
    return used


def _prompt_turn(item, study):
    return {
        "动作": item.action,
        "用户原文": item.user_text[:1200] if study and item.user_text else item.user_text,
        "助手回复": item.reply[:1600],
        "结构化结果": item.result,
        "已获提示": item.assisted,
    }


@dataclass
class TurnContext:
    thread: CoachThread
    turn: CoachTurn
    history: list[CoachTurn]
    candidates: list[CoachCandidate]
    memories: list[str]

    def messages(self):
        action = self.turn.action
        study = self.thread.mode == "study"
        language = self.turn.response_language or "zh-CN"
        system = "\n".join(localized_message(key, language) for key in ("coach.system", f"coach.{action}", "language"))
        history = {
            item.id: _prompt_turn(item, study)
            for item in self.history
            if not study and item.action in {"answer", "followup_answer"} and item.status == "completed"
        }
        context = {
            "岗位": self.thread.role,
            "方向": self.thread.direction or None,
            "题目": self.thread.question_title,
            "用户确认的经历": [],
            "近几轮记录": list(history.values()),
            "当前用户原文": self.turn.user_text,
            "已获提示": self.turn.assisted,
        }
        active = {}
        selected = {}
        if action == "generate":
            active = {item.number: item for item in self.candidates if not item.superseded}
            target = active.get(self.turn.target_number)
            if target is not None:
                selected[target.number] = {"题号": target.number, "题干": target.title}
            context["当前候选题"] = list(selected.values())
            context["明确指定的修改题号"] = self.turn.target_number

        remaining = _MAX_INPUT_BYTES - len(system.encode("utf-8")) - _json_bytes(context)
        recent = (
            (item.id, _prompt_turn(item, study))
            for item in reversed(self.history[-8:])
            if item.id not in history and (item.status == "completed" or item.action == "hint" and item.reply)
        )
        remaining -= _fit_context(history, recent, min(remaining, 16_000) if study else remaining)
        context["近几轮记录"] = [history[turn_id] for turn_id in sorted(history)]

        memories = {}
        remaining -= _fit_context(memories, enumerate(self.memories), min(remaining, 12_000))
        context["用户确认的经历"] = list(memories.values())

        if action == "generate":
            candidates = (
                (number, {"题号": number, "题干": active[number].title})
                for number in sorted(active)
                if number not in selected
            )
            target_bytes = _json_bytes(context["当前候选题"]) - 2
            _fit_context(selected, candidates, min(remaining, 12_000 - target_bytes))
            context["当前候选题"] = [selected[number] for number in sorted(selected)]

        return [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ]

