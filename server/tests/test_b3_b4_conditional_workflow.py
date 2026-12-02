"""Wave 3 B3 + B4 Tests: Explicit Session Mode (`active_mode`) & Deterministic Conditional State Graphs."""
from __future__ import annotations

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1 import study_chat as api
from app.models.study_chat import StudyMessage, StudySession
from app.services import study_chat as worker
from app.services.conditional_workflow import (
    evaluate_mock_turn_signals,
    evaluate_project_subagent_signals,
)
from app.services.interview_workflow import WorkflowChange
from app.services.llm import LLMCallResult


@pytest.mark.asyncio
async def test_b4_explicit_active_mode_prevents_regex_misexit_and_supports_clean_exit(
    monkeypatch, db_session, test_workspace
):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    class StubInterviewerAdapter:
        active = True

        async def _effective(self):
            return {
                "provider": "openai",
                "model": "gpt-4o-mini",
                "base_url": "https://api.example.com/v1",
                "api_key": "sk-b4-test",
            }

        async def _effective_for_workspace(self, workspace_id: int):
            return await self._effective()

        async def complete(self, messages, *, on_content=None, **kwargs):
            txt = "请继续说明你在高并发冲突窗口下如何防止脏写？"
            if on_content:
                await on_content(txt)
            return LLMCallResult(ok=True, content=txt, finish_reason="stop", usage={"total_tokens": 80})

    monkeypatch.setattr(worker, "AgentAdapter", StubInterviewerAdapter)
    monkeypatch.setattr(
        worker,
        "get_llm_config",
        lambda: StubInterviewerAdapter()._effective(),
    )

    created = await api.create(api.StartSession(topic="缓存一致性面试"), db_session, test_workspace)
    sid = created["id"]
    assert created["active_mode"] == "free"

    # Turn 1: Enter explicit `interview` mode
    t1 = await api.send(
        sid,
        api.NewMessage(
            request_id="b4-turn-1",
            content="扮演面试官面试我 Redis 与 MySQL 双写一致性",
            agent_role="interviewer",
            action="interview",
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(t1["assistant_message_id"], 1)
    detail_1 = await api.detail(sid, db_session, test_workspace)
    assert detail_1["active_mode"] == "interview"

    # Turn 2: Candidate says "我解释一下刚才的思路，如果并发翻倍该怎么理解题意？"
    # Legacy regex (`解释`) used to drop interview mode; B4 `active_mode` MUST preserve it!
    t2 = await api.send(
        sid,
        api.NewMessage(
            request_id="b4-turn-2",
            content="我解释一下刚才的思路，如果并发翻倍该怎么理解题意？",
            agent_role="coach",
            action="explain",
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(t2["assistant_message_id"], 1)
    msg2 = await db_session.scalar(
        select(StudyMessage)
        .where(StudyMessage.id == t2["assistant_message_id"])
        .execution_options(populate_existing=True)
    )
    assert msg2 is not None and msg2.status == "completed"
    trace2 = (msg2.coach or {}).get("trace") or {}
    assert trace2.get("action") == "interview"
    assert trace2.get("agent_role") == "interviewer"

    s_row = await db_session.scalar(
        select(StudySession).where(StudySession.id == sid).execution_options(populate_existing=True)
    )
    assert s_row is not None and s_row.active_mode == "interview"

    # Explicit exit via PATCH API transitions cleanly back to `free`
    patched = await api.edit(sid, api.EditSession(active_mode="free"), db_session, test_workspace)
    assert patched["active_mode"] == "free"

    # Turn 3: Also verify explicit text exit command from `interview` mode
    await api.edit(sid, api.EditSession(active_mode="interview"), db_session, test_workspace)
    t3 = await api.send(
        sid,
        api.NewMessage(
            request_id="b4-turn-3",
            content="退出面试模式",
            agent_role="coach",
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(t3["assistant_message_id"], 1)
    detail_3 = await api.detail(sid, db_session, test_workspace)
    assert detail_3["active_mode"] == "free"


@pytest.mark.asyncio
async def test_b3_mock_conditional_state_graph_probe_hint_clarify_converge_and_optimistic_lock(
    monkeypatch, db_session, test_workspace
):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    captured_prompts: list[str] = []

    class StubMockAdapter:
        active = True

        async def _effective(self):
            return {
                "provider": "openai",
                "model": "gpt-4o-mini",
                "base_url": "https://api.example.com/v1",
                "api_key": "sk-b3-mock",
            }

        async def _effective_for_workspace(self, workspace_id: int):
            return await self._effective()

        async def complete(self, messages, *, on_content=None, **kwargs):
            sys_txt = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
            captured_prompts.append(sys_txt)
            reply = "收到，请围绕分布式任务队列的崩溃恢复机制展开设计。"
            if on_content:
                await on_content(reply)
            return LLMCallResult(ok=True, content=reply, finish_reason="stop", usage={"total_tokens": 90})

    monkeypatch.setattr(worker, "AgentAdapter", StubMockAdapter)
    monkeypatch.setattr(
        worker,
        "get_llm_config",
        lambda: StubMockAdapter()._effective(),
    )

    sid = (await api.create(api.StartSession(topic="Agent 可靠性模拟面试"), db_session, test_workspace))["id"]

    # Start `mock` workflow -> `active_mode == "mock"`
    wf = await api.edit_interview_workflow(
        sid,
        WorkflowChange(operation="start", workflow="mock", expected_revision=0),
        db_session,
        test_workspace,
    )
    assert wf["revision"] == 1
    assert wf["conditional_state"]["transition"] == "STAGE_INIT"
    assert (await api.detail(sid, db_session, test_workspace))["active_mode"] == "mock"

    # Optimistic lock (`expected_revision` mismatch -> 409)
    with pytest.raises(HTTPException) as exc_info:
        await api.edit_interview_workflow(
            sid,
            WorkflowChange(operation="skip", expected_revision=99),
            db_session,
            test_workspace,
        )
    assert exc_info.value.status_code == 409

    # Skip stages 0 and 1 to reach Technical stage (`step=2`)
    wf = await api.edit_interview_workflow(
        sid, WorkflowChange(operation="skip", expected_revision=wf["revision"]), db_session, test_workspace
    )
    wf = await api.edit_interview_workflow(
        sid, WorkflowChange(operation="skip", expected_revision=wf["revision"]), db_session, test_workspace
    )
    assert wf["current"] == 2

    # Ask stage question (`mock_question`)
    q_turn = await api.send(
        sid,
        api.NewMessage(
            request_id="b3-q-step2",
            content="请面试官提问",
            agent_role="interviewer",
            purpose="mock_question",
            workflow_run_id=wf["run_id"],
            workflow_step=2,
            workflow_revision=wf["revision"],
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(q_turn["assistant_message_id"], 1)

    # Answer 1: Clarifying question -> `HOLD_FOR_CLARIFICATION` (allows same-stage re-answer!)
    a1 = await api.send(
        sid,
        api.NewMessage(
            request_id="b3-a1-clarify",
            content="请问这里的任务并发 QPS 大概是多少？怎么理解题意里的跨节点约束？",
            agent_role="interviewer",
            purpose="mock_answer",
            workflow_run_id=wf["run_id"],
            workflow_step=2,
            workflow_revision=wf["revision"],
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(a1["assistant_message_id"], 1)
    assert "HOLD_FOR_CLARIFICATION" in captured_prompts[-1]

    # Answer 2 (same stage!): Shallow answer -> `PROBE_DEEP_FOLLOWUP` (1/2)
    a2 = await api.send(
        sid,
        api.NewMessage(
            request_id="b3-a2-shallow",
            content="直接用内存队列在后台跑任务，报错的时候重新提交一次就行。",
            agent_role="interviewer",
            purpose="mock_answer",
            workflow_run_id=wf["run_id"],
            workflow_step=2,
            workflow_revision=wf["revision"],
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(a2["assistant_message_id"], 1)
    assert "PROBE_DEEP_FOLLOWUP" in captured_prompts[-1]
    det_after_probe = await api.detail(sid, db_session, test_workspace)
    cs_probe = det_after_probe["conditional_workflow"]
    assert cs_probe["transition"] == "PROBE_DEEP_FOLLOWUP"
    assert cs_probe["followup_count"] == 1
    assert cs_probe["allow_same_stage_reanswer"] is True

    # Answer 3 (same stage!): Grounded mechanism + tradeoff answer -> `READY_NEXT_STAGE`
    a3 = await api.send(
        sid,
        api.NewMessage(
            request_id="b3-a3-deep",
            content=(
                "采用 PostgreSQL 持久化任务表加 30s 租约 lease 与单调递增 fencing token 防止僵尸 Worker 双写，"
                "配合幂等键与 Outbox 表避免崩溃重复计费；权衡点在于每次续租增加约 2ms DB 写入开销，极端宕机下需等待租约超时接管。"
            ),
            agent_role="interviewer",
            purpose="mock_answer",
            workflow_run_id=wf["run_id"],
            workflow_step=2,
            workflow_revision=wf["revision"],
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(a3["assistant_message_id"], 1)
    assert "READY_NEXT_STAGE" in captured_prompts[-1]
    det_ready = await api.detail(sid, db_session, test_workspace)
    cs_ready = det_ready["conditional_workflow"]
    assert cs_ready["transition"] == "READY_NEXT_STAGE"
    assert cs_ready["allow_same_stage_reanswer"] is False


def test_b3_deterministic_evaluators_cover_hint_convergence_and_project_subagent_branches():
    # Stuck candidate gets scaffold hint (capped at 1)
    hint_ev = evaluate_mock_turn_signals("没思路，给点提示吧", step_index=3, step_name="系统设计", hints_given=0)
    assert hint_ev.transition == "GIVE_SCAFFOLD_HINT"
    assert hint_ev.hints_given == 1

    # Behavioral stage with >=3 completed stages + strong mechanisms & tradeoffs -> CONVERGE_TO_REPORT
    conv_ev = evaluate_mock_turn_signals(
        "我主导重构了幂等账本与连接池熔断机制，把尾延迟压到 120ms，同时权衡了内存占用与故障降级边界。",
        step_index=4,
        step_name="行为问题",
        completed_steps_count=3,
    )
    assert conv_ev.transition == "CONVERGE_TO_REPORT"
    assert conv_ev.badge_code == "STRONG -> REPORT"

    # Project read-only subagent conditional branches
    ev_no_repo, _ = evaluate_project_subagent_signals(
        project_id=None, sources=[], question="梳理我的项目", action="project"
    )
    assert ev_no_repo.transition == "REQUIRE_PROJECT_BINDING"

    ev_locate, _ = evaluate_project_subagent_signals(
        project_id=7, sources=[], question="梳理我的项目", action="project"
    )
    assert ev_locate.transition == "LOCATE_ENTRY_SYMBOLS"

    ev_chain, _ = evaluate_project_subagent_signals(
        project_id=7,
        sources=[{"kind": "project_code", "id": 1, "label": "worker.py:10-40", "text": "async def run(): ..."}],
        question="追踪一下从 API 到 Worker 的调用链",
        action="project",
    )
    assert ev_chain.transition == "TRACE_CALL_CHAIN"

    ev_remed, _ = evaluate_project_subagent_signals(
        project_id=7,
        sources=[
            {"kind": "project_code", "id": 1, "label": "worker.py:10-40", "text": "pass"},
            {"kind": "scope_gap", "id": 2, "label": "gap", "text": "missing outbox"},
        ],
        question="这个项目有哪些短板需要补强",
        action="improve",
    )
    assert ev_remed.transition == "PROPOSE_GAP_REMEDIATION"

    ev_star, state_star = evaluate_project_subagent_signals(
        project_id=7,
        sources=[
            {"kind": "project_code", "id": 1, "label": "a.py:1-20", "text": "code1"},
            {"kind": "project_code", "id": 2, "label": "b.py:1-20", "text": "code2"},
        ],
        question="总结成二面 STAR 亮点",
        action="project",
        prior_revision=2,
    )
    assert ev_star.transition == "SYNTHESIZE_STAR_DEFENSE"
    assert state_star["revision"] == 3
