"""C6: Practice prompt context_notes must render as clean bullets, never Python list literals."""
from datetime import datetime, timezone

import pytest
from test_learning_feedback import task_with_valid_origin

from app.models import MemoryItem, Question
from app.models.learning_feedback import LearningActivity
from app.services.learning_feedback import _format_context_notes, ensure_goal, prepare_path
from app.services.learning_memory import attach_learning_context


def test_format_context_notes_deduplicates_strips_and_handles_str_or_iterable():
    formatted = _format_context_notes(["  已确认偏好A  ", "已确认背景B", "", "   ", "已确认偏好A"])
    assert formatted == "\n相关已确认学习背景（不作为本次评分要求）：\n- 已确认偏好A\n- 已确认背景B"
    assert "['" not in formatted and "']" not in formatted

    single = _format_context_notes("  单条已确认偏好  ")
    assert single == "\n相关已确认学习背景（不作为本次评分要求）：\n- 单条已确认偏好"

    gen_formatted = _format_context_notes(item for item in ("条目一", "  ", "条目二", "条目一"))
    assert gen_formatted == "\n相关已确认学习背景（不作为本次评分要求）：\n- 条目一\n- 条目二"


@pytest.mark.parametrize("empty_notes", [None, "", "   ", [], ["  ", ""], (None, "\t\n "), {}])
def test_format_context_notes_returns_empty_for_missing_or_blank_inputs(empty_notes):
    assert _format_context_notes(empty_notes) == ""


@pytest.mark.asyncio
async def test_prepare_path_formats_context_notes_as_deduplicated_bullets_without_list_literals(
    db_session, test_workspace, monkeypatch
):
    task = await task_with_valid_origin(db_session, test_workspace, monkeypatch)
    goal = await ensure_goal(db_session, test_workspace, task)
    goal.meta = {"context_notes": ["已确认偏好A", "已确认背景B", "已确认偏好A"]}
    await db_session.flush()

    path = await prepare_path(db_session, test_workspace, task.id)
    assert len(path["activities"]) == 3

    expected_block = "\n相关已确认学习背景（不作为本次评分要求）：\n- 已确认偏好A\n- 已确认背景B"
    for item in path["activities"]:
        prompt = item["prompt"]
        assert expected_block in prompt
        assert prompt.count("已确认偏好A") == 1
        assert prompt.count("已确认背景B") == 1
        assert "['" not in prompt and "']" not in prompt

        activity = await db_session.get(LearningActivity, item["id"])
        assert activity is not None
        snapshot_prompt = activity.snapshot["prompt"]
        aq_title = activity.snapshot["assessment_question"]["title"]
        assert expected_block in snapshot_prompt
        assert expected_block in aq_title
        assert aq_title.count("已确认偏好A") == 1
        assert "['" not in snapshot_prompt and "']" not in snapshot_prompt
        assert "['" not in aq_title and "']" not in aq_title

        question = await db_session.get(Question, activity.question_id)
        assert question is not None
        assert expected_block in question.title
        assert "['" not in question.title and "']" not in question.title


@pytest.mark.asyncio
@pytest.mark.parametrize("empty_notes", [None, [], ["  ", ""], "   "])
async def test_prepare_path_omits_context_header_when_notes_empty_or_whitespace(
    db_session, test_workspace, monkeypatch, empty_notes
):
    task = await task_with_valid_origin(db_session, test_workspace, monkeypatch)
    goal = await ensure_goal(db_session, test_workspace, task)
    goal.meta = {"context_notes": empty_notes}
    await db_session.flush()

    path = await prepare_path(db_session, test_workspace, task.id)
    assert len(path["activities"]) == 3

    for item in path["activities"]:
        prompt = item["prompt"]
        assert "相关已确认学习背景" not in prompt
        assert "['" not in prompt and "']" not in prompt
        assert "[]" not in prompt
        assert not prompt.endswith("\n")

        activity = await db_session.get(LearningActivity, item["id"])
        assert activity is not None
        aq_title = activity.snapshot["assessment_question"]["title"]
        assert "相关已确认学习背景" not in activity.snapshot["prompt"]
        assert "相关已确认学习背景" not in aq_title
        assert "['" not in aq_title and "']" not in aq_title


@pytest.mark.asyncio
async def test_prepare_path_with_confirmed_learning_memory_renders_bullet_without_brackets(
    db_session, test_workspace, monkeypatch
):
    task = await task_with_valid_origin(db_session, test_workspace, monkeypatch)
    goal = await ensure_goal(db_session, test_workspace, task)
    assert goal.skill_ids
    memory = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="LearningPreference",
        content="偏好先看最小反例再归纳规则",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=datetime.now(timezone.utc),
        meta={"skill_ids": list(goal.skill_ids)},
    )
    db_session.add(memory)
    await attach_learning_context(db_session, goal)

    path = await prepare_path(db_session, test_workspace, task.id)
    assert len(path["activities"]) == 3
    for item in path["activities"]:
        activity = await db_session.get(LearningActivity, item["id"])
        for text in (item["prompt"], activity.snapshot["assessment_question"]["title"]):
            assert "\n相关已确认学习背景（不作为本次评分要求）：\n- 已确认的有限范围学习观察：偏好先看最小反例再归纳规则" in text
            assert "['" not in text and "']" not in text
