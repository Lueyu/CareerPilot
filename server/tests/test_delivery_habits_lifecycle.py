"""TDD tests for Pack-driven delivery_habits opportunity-streak lifecycle."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.ai.harness.contracts.specs import PolicyPrincipal, RuntimeCapabilities
from app.domains.learning.delivery_habits import (
    STATUS_MASTERED_RETIRED,
    STATUS_OBSERVED_ONCE,
    STATUS_PINNED_ACTIVE,
    dismiss_habit_observation,
    list_delivery_habits,
    pop_retired_habit_notices,
    record_habit_turn_observation,
)
from app.models import ConfigAuditLog, Event, MemoryItem


def _principal(ws_id: int) -> PolicyPrincipal:
    return PolicyPrincipal(is_owner=True, is_demo=False, channel="web", account_id=None, workspace_id=ws_id)


def _runtime() -> RuntimeCapabilities:
    return RuntimeCapabilities()


@pytest.mark.asyncio
async def test_habit_requires_verbatim_quote_and_cross_session_promotion(db_session, test_workspace):
    answer = "就是怎么说呢，我们当时那个系统大概加了一个缓存吧。"

    # Missing or non-verbatim quote must be rejected cleanly.
    rejected = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="no_governing_thought",
        session_id=101,
        scenario="project_intro",
        hit=True,
        user_quote="不存在的编造原话",
        user_answer=answer,
        pack_id="ai-engineering",
    )
    assert rejected is None

    # 1st valid hit in session 101 -> ObservedOnce
    row1 = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="no_governing_thought",
        session_id=101,
        scenario="project_intro",
        hit=True,
        user_quote="就是怎么说呢，我们当时那个系统大概加了一个缓存吧",
        user_answer=answer,
        pack_id="ai-engineering",
    )
    assert row1 is not None
    assert row1.slot_key == "delivery_habit:no_governing_thought"
    assert row1.meta["status"] == STATUS_OBSERVED_ONCE
    assert row1.meta["occurrence_count"] == 1
    assert row1.meta["opportunity_streak_clean"] == 0

    # Repeat hit in the SAME session does NOT promote to PinnedActive.
    same_sess = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="no_governing_thought",
        session_id=101,
        scenario="project_intro",
        hit=True,
        user_quote="大概加了一个缓存",
        user_answer=answer,
        pack_id="ai-engineering",
    )
    assert same_sess.meta["status"] == STATUS_OBSERVED_ONCE

    # Cross-session hit in session 102 -> promotes to PinnedActive.
    row2 = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="no_governing_thought",
        session_id=102,
        scenario="sysdesign_answer",
        hit=True,
        user_quote="然后就是说先做一下再看吧",
        user_answer="然后就是说先做一下再看吧。",
        pack_id="ai-engineering",
    )
    assert row2.meta["status"] == STATUS_PINNED_ACTIVE
    assert row2.meta["occurrence_count"] >= 2


@pytest.mark.asyncio
async def test_casual_chat_turns_never_advance_streak_only_opportunity_turns_retire(db_session, test_workspace):
    # Promote to PinnedActive across 2 sessions.
    await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="missing_quant_metrics",
        session_id=201,
        scenario="behavioral",
        hit=True,
        user_quote="大概有几千吧",
        user_answer="我大概有几千吧 QPS。",
        pack_id="ai-engineering",
    )
    pinned = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="missing_quant_metrics",
        session_id=202,
        scenario="project_intro",
        hit=True,
        user_quote="明显降低了延迟",
        user_answer="明显降低了延迟，不太确定具体数字。",
        pack_id="ai-engineering",
    )
    assert pinned.meta["status"] == STATUS_PINNED_ACTIVE

    # 3 casual unrelated turns (concept_explain is NOT in missing_quant_metrics.applies_to) -> streak remains 0!
    for idx in range(3):
        after_casual = await record_habit_turn_observation(
            db_session,
            test_workspace.id,
            habit_id="missing_quant_metrics",
            session_id=203 + idx,
            scenario="concept_explain",
            hit=False,
            pack_id="ai-engineering",
        )
        assert after_casual.meta["status"] == STATUS_PINNED_ACTIVE
        assert after_casual.meta["opportunity_streak_clean"] == 0

    # 2 clean opportunity turns -> streak = 2, still PinnedActive.
    for s_idx, scen in enumerate(["project_intro", "sysdesign_answer"]):
        res = await record_habit_turn_observation(
            db_session,
            test_workspace.id,
            habit_id="missing_quant_metrics",
            session_id=210 + s_idx,
            scenario=scen,
            hit=False,
            pack_id="ai-engineering",
        )
        assert res.meta["opportunity_streak_clean"] == s_idx + 1
        assert res.meta["status"] == STATUS_PINNED_ACTIVE

    # Hit during active streak resets opportunity_streak_clean to 0.
    relapse = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="missing_quant_metrics",
        session_id=215,
        scenario="behavioral",
        hit=True,
        user_quote="大幅降本",
        user_answer="大幅降本并且效果明显。",
        pack_id="ai-engineering",
    )
    assert relapse.meta["opportunity_streak_clean"] == 0
    assert relapse.meta["status"] == STATUS_PINNED_ACTIVE

    # Now 3 consecutive clean opportunity turns -> MasteredRetired + retired_pending_notice + telemetry event.
    for idx, scen in enumerate(["project_intro", "sysdesign_answer", "behavioral"]):
        res = await record_habit_turn_observation(
            db_session,
            test_workspace.id,
            habit_id="missing_quant_metrics",
            session_id=220 + idx,
            scenario=scen,
            hit=False,
            pack_id="ai-engineering",
        )
    assert res.meta["status"] == STATUS_MASTERED_RETIRED
    assert res.meta["opportunity_streak_clean"] >= 3
    assert res.meta["retired_pending_notice"] is True

    evt = await db_session.scalar(
        select(Event).where(Event.workspace_id == test_workspace.id, Event.kind == "twin.habit_retired")
    )
    assert evt is not None and evt.payload.get("habit_id") == "missing_quant_metrics"

    # Next turn consumes pending notice once.
    notices = await pop_retired_habit_notices(db_session, test_workspace.id)
    assert len(notices) == 1
    assert await pop_retired_habit_notices(db_session, test_workspace.id) == []

    # Re-pin only after >= 2 hits in MasteredRetired.
    post1 = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="missing_quant_metrics",
        session_id=230,
        scenario="project_intro",
        hit=True,
        user_quote="高并发",
        user_answer="支撑了高并发请求。",
        pack_id="ai-engineering",
    )
    assert post1.meta["status"] == STATUS_MASTERED_RETIRED
    post2 = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="missing_quant_metrics",
        session_id=231,
        scenario="behavioral",
        hit=True,
        user_quote="效果很好",
        user_answer="上线后效果很好。",
        pack_id="ai-engineering",
    )
    assert post2.meta["status"] == STATUS_PINNED_ACTIVE


@pytest.mark.asyncio
async def test_dismiss_habit_downgrades_pinned_or_dismisses_observed_with_audit(db_session, test_workspace):
    obs = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="no_top_down_conclusion",
        session_id=301,
        scenario="case_answer",
        hit=True,
        user_quote="首先来看背景",
        user_answer="首先来看背景，然后再分析。",
        pack_id="management-consulting",
    )
    assert obs.meta["status"] == STATUS_OBSERVED_ONCE

    out_dismiss = await dismiss_habit_observation(
        db_session,
        test_workspace.id,
        obs.id,
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
        pack_id="management-consulting",
    )
    assert out_dismiss["status"] == MemoryItem.STATUS_DISMISSED

    # PinnedActive -> downgrades to ObservedOnce on dismiss.
    await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="we_instead_of_i",
        session_id=302,
        scenario="project_intro",
        hit=True,
        user_quote="我们做了架构",
        user_answer="我们做了架构设计与上线。",
        pack_id="ai-engineering",
    )
    pinned = await record_habit_turn_observation(
        db_session,
        test_workspace.id,
        habit_id="we_instead_of_i",
        session_id=303,
        scenario="behavioral",
        hit=True,
        user_quote="团队推进了灰度",
        user_answer="团队推进了灰度然后完成上线。",
        pack_id="ai-engineering",
    )
    assert pinned.meta["status"] == STATUS_PINNED_ACTIVE

    out_downgrade = await dismiss_habit_observation(
        db_session,
        test_workspace.id,
        pinned.id,
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
        pack_id="ai-engineering",
    )
    assert out_downgrade["status"] == MemoryItem.STATUS_ACTIVE
    assert out_downgrade["habit_status"] == STATUS_OBSERVED_ONCE

    audits = (
        await db_session.scalars(
            select(ConfigAuditLog).where(
                ConfigAuditLog.workspace_id == test_workspace.id,
                ConfigAuditLog.action.like("%habit%"),
            )
        )
    ).all()
    assert len(audits) == 2
    assert all(a.risk_tier == "T1" and a.undo_supported is True for a in audits)

    active_list = await list_delivery_habits(db_session, test_workspace.id)
    assert any(h["habit_id"] == "we_instead_of_i" and h["status"] == STATUS_OBSERVED_ONCE for h in active_list)
    assert not any(h["habit_id"] == "no_top_down_conclusion" and h["status"] != MemoryItem.STATUS_DISMISSED for h in active_list)
