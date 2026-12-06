"""Post-turn autonomous memory consolidation hook for completed study chat turns."""
from __future__ import annotations

import logging
from typing import Any, Callable

from sqlalchemy import func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB, array

from app.ai.llm.billing import BillingScope
from app.ai.memory.long_term import consolidate_turn_memories
from app.models.study_chat import StudyMessage


async def run_post_turn_memory_consolidation(
    *,
    pkg: Any,
    message_id: int,
    turn: dict[str, Any],
    coach: dict[str, Any],
    notify_stream_fn: Callable[[Any], None],
) -> None:
    """Persist post-turn autonomous memories and broadcast SSE memory_events."""
    try:
        user_msg = turn["history"][0]
        existing_events = list(coach.get("memory_events") or [])
        consolidator_cfg = None
        try:
            consolidator_cfg = await pkg.get_llm_config()
        except Exception:
            consolidator_cfg = None
        scope_mem_billing = (
            BillingScope(turn["row"].workspace_id, "memory:consolidate")
            if consolidator_cfg
            else None
        )
        async with pkg.SessionLocal() as mem_session:
            new_events = await consolidate_turn_memories(
                mem_session,
                workspace_id=turn["row"].workspace_id,
                session_id=turn["row"].id,
                user_message_id=user_msg.id,
                user_text=user_msg.content,
                assistant_text=turn.get("final_content") or "",
                existing_turn_events=existing_events,
                llm_adapter=pkg.AgentAdapter() if consolidator_cfg else None,
                llm_config=consolidator_cfg,
                billing_scope=scope_mem_billing,
            )
            if new_events:
                combined_events = [*existing_events, *new_events]
                coach["memory_events"] = combined_events
                await mem_session.execute(
                    update(StudyMessage)
                    .where(StudyMessage.id == message_id)
                    .values(
                        coach=func.jsonb_set(
                            func.coalesce(StudyMessage.coach, literal({}, type_=JSONB)),
                            array(["memory_events"]),
                            literal(combined_events, type_=JSONB),
                            True,
                        )
                    )
                )
            if new_events or mem_session.dirty:
                await mem_session.commit()
            if new_events:
                updated_row = await mem_session.scalar(
                    select(StudyMessage).where(StudyMessage.id == message_id)
                )
                if updated_row is not None:
                    notify_stream_fn(updated_row)
    except Exception as mem_exc:
        logging.getLogger(__name__).warning(
            "post-turn memory consolidation skipped for message %s (%s)",
            message_id,
            type(mem_exc).__name__,
        )
