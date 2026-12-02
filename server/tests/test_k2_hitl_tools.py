"""Wave 3 K2 Tests: Tier-1 HITL Proposal Tools, Idempotency Keys, Restart Recovery & Replay Safety."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1 import study_chat as chat_api
from app.api.v1 import tool_invocations as hitl_api
from app.models import MemoryItem, Question, ToolInvocation, Workspace
from app.models.study_chat import StudyMessage
from app.models.study_notes import StudyNote, StudyNoteVersion
from app.services import study_chat as worker
from app.services.agent_react import BoundedReActBudget, execute_single_agent_tool
from app.services.agent_tools import AgentToolContext, get_agent_tool_registry
from app.services.bank_practice import is_private_library_question
from app.services.hitl_tools import approve_tool_invocation, reject_tool_invocation
from app.services.llm import LLMCallResult, ToolCallItem


@pytest.mark.asyncio
async def test_k2_three_proposal_tools_never_write_until_approved_and_replay_idempotently(
    db_session, test_workspace
):
    sess_res = await chat_api.create(
        chat_api.StartSession(topic="Agent 幂等与记忆治理"), db_session, test_workspace
    )
    sid = sess_res["id"]

    # Seed an older user memory + a protected system memory to verify superseding guards
    now = datetime.now(timezone.utc)
    old_goal = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="CareerGoal",
        content="旧目标：主攻传统 CRUD 后台开发",
        source="USER",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    protected_obs = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="LearningObservation",
        content="系统证据：上次考试在 RRF 归一化失分",
        source="SYSTEM",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    db_session.add_all([old_goal, protected_obs])
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    ctx = AgentToolContext(workspace_id=test_workspace.id, session_id=sid, message_id=None)
    reg = get_agent_tool_registry(include_proposal_tools=True)
    budget = BoundedReActBudget()

    # Protected system memory cannot be targeted by supersedes_id
    w_prot, s_prot, _ = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="p-bad",
        tc_name="propose_memory_candidate",
        tc_arguments={
            "mtype": "CareerGoal",
            "content": "试图覆盖系统学习观察",
            "supersedes_id": protected_obs.id,
        },
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert s_prot.status == "error" and json.loads(w_prot["content"])["error_code"] == "protected_memory_type"

    # 1. Invoke all 3 Tier-1 PROPOSAL_WRITE tools (including duplicate retry of note proposal!)
    note_args = {
        "title": "HITL 幂等状态机笔记",
        "body_markdown": "## 核心机制\n先持久化 ToolInvocation(PENDING_APPROVAL)，用户点击批准后在同一事务内落库。",
        "tags": ["hitl", "idempotency"],
    }
    w_n1, s_n1, blk_n1 = await execute_single_agent_tool(
        factory, ctx, tc_id="p-n1", tc_name="propose_study_note", tc_arguments=note_args, round_no=1, registry=reg, budget=budget
    )
    w_n2, s_n2, blk_n2 = await execute_single_agent_tool(
        factory, ctx, tc_id="p-n2", tc_name="propose_study_note", tc_arguments=note_args, round_no=2, registry=reg, budget=budget
    )
    assert s_n1.status == "pending_approval" and s_n2.status == "pending_approval"
    assert blk_n1 is not None and blk_n2 is not None
    # Identical (ws, session, message, tool, args) produces the EXACT SAME ToolInvocation row!
    assert blk_n1["invocation_id"] == blk_n2["invocation_id"]

    _, s_m1, blk_m1 = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="p-m1",
        tc_name="propose_memory_candidate",
        tc_arguments={
            "mtype": "CareerGoal",
            "content": "新目标：冲刺 AI Agent Infra 架构师（P6/P7）",
            "supersedes_id": old_goal.id,
            "reason": "用户在对话中更新求职目标",
        },
        round_no=1,
        registry=reg,
        budget=budget,
    )
    _, s_q1, blk_q1 = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="p-q1",
        tc_name="propose_practice_question",
        tc_arguments={
            "title": "请设计一套支持进程重启恢复与防并发重放的 Agent HITL 工具审批表结构。",
            "topic": "agent",
            "qtype": "open",
            "difficulty": 4,
            "key_points": ["唯一幂等键 (workspace_id, idempotency_key)", "FOR UPDATE 悲观锁防重放", "PRACTICE_ONLY 隔离正式评分"],
        },
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert s_m1.status == "pending_approval" and blk_m1 is not None
    assert s_q1.status == "pending_approval" and blk_q1 is not None

    # Verify ZERO domain side effects before human approval!
    note_count_before = await db_session.scalar(
        select(func.count(StudyNote.id)).where(StudyNote.workspace_id == test_workspace.id)
    )
    q_count_before = await db_session.scalar(
        select(func.count(Question.id)).where(Question.workspace_id == test_workspace.id)
    )
    assert note_count_before == 0
    assert q_count_before == 0

    # 2. Simulate concurrent double-click + replay on StudyNote approval across independent DB sessions
    async def _concurrent_approve(inv_id: int):
        async with factory() as independent_sess:
            return await approve_tool_invocation(independent_sess, test_workspace.id, inv_id)

    r1, r2, r3 = await asyncio.gather(
        _concurrent_approve(blk_n1["invocation_id"]),
        _concurrent_approve(blk_n1["invocation_id"]),
        _concurrent_approve(blk_n1["invocation_id"]),
    )
    assert {r1["status"], r2["status"], r3["status"]} == {"EXECUTED"}
    assert sum(1 for r in (r1, r2, r3) if not r["already_executed"]) == 1
    assert sum(1 for r in (r1, r2, r3) if r["already_executed"]) == 2

    # Confirm StudyNote + StudyNoteVersion exist ONCE
    notes_after = (
        await db_session.scalars(select(StudyNote).where(StudyNote.workspace_id == test_workspace.id))
    ).all()
    assert len(notes_after) == 1
    versions_after = (
        await db_session.scalars(select(StudyNoteVersion).where(StudyNoteVersion.note_id == notes_after[0].id))
    ).all()
    assert len(versions_after) == 1

    # 3. Approve a SECOND distinct note proposal in the same session -> creates a separate StudyNote without overwriting #1!
    _, s_n_second, blk_n_second = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="p-n-second",
        tc_name="propose_study_note",
        tc_arguments={
            "title": "第二篇独立子主题笔记：RRF 归一化",
            "body_markdown": "## RRF 归一化\nk=60 平滑排名差异。",
            "tags": ["rrf"],
        },
        round_no=2,
        registry=reg,
        budget=budget,
    )
    assert s_n_second.status == "pending_approval" and blk_n_second is not None
    await approve_tool_invocation(db_session, test_workspace.id, blk_n_second["invocation_id"])
    notes_two = (
        await db_session.scalars(select(StudyNote).where(StudyNote.workspace_id == test_workspace.id))
    ).all()
    assert len(notes_two) == 2

    # 4. Approve Memory proposal -> supersedes old_goal atomically and populates superseded_by
    mem_approved = await approve_tool_invocation(db_session, test_workspace.id, blk_m1["invocation_id"])
    assert mem_approved["status"] == "EXECUTED"
    await db_session.refresh(old_goal)
    assert old_goal.status == "SUPERSEDED" and old_goal.freshness == "OUTDATED"
    assert old_goal.superseded_by == mem_approved["result"]["memory_id"]

    # Attempting to supersede an already-SUPERSEDED memory is blocked
    _, s_stale_sup, _ = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="p-m-stale",
        tc_name="propose_memory_candidate",
        tc_arguments={"mtype": "CareerGoal", "content": "重复替代已失效旧记忆", "supersedes_id": old_goal.id},
        round_no=3,
        registry=reg,
        budget=budget,
    )
    assert s_stale_sup.status == "error"

    # Rejecting an already-executed proposal raises 409
    with pytest.raises(HTTPException) as exc_info:
        await reject_tool_invocation(db_session, test_workspace.id, blk_m1["invocation_id"])
    assert exc_info.value.status_code == 409

    # 5. Approve Practice Question proposal -> dict rubric + editable/practiceable private library question + PRACTICE_ONLY
    q_approved = await approve_tool_invocation(db_session, test_workspace.id, blk_q1["invocation_id"])
    assert q_approved["status"] == "EXECUTED"
    created_q = await db_session.scalar(
        select(Question).where(Question.id == q_approved["result"]["question_id"])
    )
    assert created_q is not None
    assert isinstance(created_q.rubric, dict)
    assert created_q.rubric.get("calibration_status") == "UNCALIBRATED"
    assert len(created_q.rubric.get("points") or []) == 3
    assert is_private_library_question(created_q, test_workspace.id) is True
    assert (created_q.generation_meta or {}).get("assessment_use") == "PRACTICE_ONLY"
    await db_session.execute(delete(Question).where(Question.id == created_q.id))
    await db_session.commit()


@pytest.mark.asyncio
async def test_k2_chat_message_hydrates_live_invocation_state_across_reload(
    monkeypatch, db_session, test_workspace
):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    async def fake_cfg():
        return {"provider": "openai", "api_key": "sk-test", "base_url": "https://api.example.com/v1", "model": "gpt-4o"}

    monkeypatch.setattr(worker, "get_llm_config", fake_cfg)
    calls = {"n": 0}

    class ProposalChatAdapter:
        async def complete(self, messages, *, tools=None, tool_choice=None, on_content=None, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                return LLMCallResult(
                    ok=True,
                    content="",
                    finish_reason="tool_calls",
                    tool_calls=(
                        ToolCallItem(
                            id="hitl-tc-1",
                            name="propose_study_note",
                            arguments=json.dumps(
                                {
                                    "title": "会话重载持久化测试笔记",
                                    "body_markdown": "验证刷新页面后 GET /study/sessions/{id} 从 ToolInvocation 表实时回填状态。",
                                    "tags": ["recovery"],
                                },
                                ensure_ascii=False,
                            ),
                        ),
                    ),
                    usage={"prompt_tokens": 200, "completion_tokens": 60, "total_tokens": 260},
                )
            text = "已为你生成学习笔记提案卡片，请确认后点击「批准执行」落库。"
            if on_content:
                await on_content(text)
            return LLMCallResult(ok=True, content=text, finish_reason="stop", usage={"total_tokens": 300})

    monkeypatch.setattr(worker, "AgentAdapter", ProposalChatAdapter)
    sid = (await chat_api.create(chat_api.StartSession(topic="断点恢复"), db_session, test_workspace))["id"]
    sent = await chat_api.send(
        sid,
        chat_api.NewMessage(request_id="k2-reload-1", content="帮我把刚才的要点存成学习笔记"),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(sent["assistant_message_id"], 1)

    # Before approval: detail() shows PENDING_APPROVAL
    detail_before = await chat_api.detail(sid, db_session, test_workspace)
    asst_before = [m for m in detail_before["messages"] if m["role"] == "assistant"][-1]
    assert len(asst_before["tool_proposals"]) == 1
    inv_id = asst_before["tool_proposals"][0]["invocation_id"]
    assert asst_before["tool_proposals"][0]["status"] == "PENDING_APPROVAL"

    # Cross-workspace isolation check: foreign workspace cannot approve or reject!
    foreign_ws = Workspace(slug=f"k2-foreign-{uuid4().hex[:8]}", name="Foreign")
    db_session.add(foreign_ws)
    await db_session.commit()
    try:
        with pytest.raises(HTTPException) as foreign_exc:
            await hitl_api.approve_endpoint(inv_id, db_session, foreign_ws, None)
        assert foreign_exc.value.status_code == 404
    finally:
        await db_session.execute(delete(Workspace).where(Workspace.id == foreign_ws.id))
        await db_session.commit()

    # Owner approves via API endpoint -> simulated page reload via detail() reflects EXECUTED!
    await hitl_api.approve_endpoint(
        inv_id, db_session, test_workspace, hitl_api.ApproveInvocationBody(expected_revision=1)
    )
    detail_after = await chat_api.detail(sid, db_session, test_workspace)
    asst_after = [m for m in detail_after["messages"] if m["role"] == "assistant"][-1]
    assert asst_after["tool_proposals"][0]["status"] == "EXECUTED"
    assert asst_after["tool_proposals"][0]["result"]["entity"] == "study_note"
