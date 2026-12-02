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
async def test_b4_explicit_active_mode_prevents_regex_misexit_and_no_zombie_hijack_after_exit(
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
    monkeypatch.setattr(worker, "get_llm_config", lambda: StubInterviewerAdapter()._effective())

    created = await api.create(api.StartSession(topic="缓存一致性面试"), db_session, test_workspace)
    sid = created["id"]
    assert created["active_mode"] == "free"

    # Rejects setting `active_mode="mock"` without a running workflow
    with pytest.raises(HTTPException) as bad_mock_exc:
        await api.edit(sid, api.EditSession(active_mode="mock"), db_session, test_workspace)
    assert bad_mock_exc.value.status_code == 409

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
    assert (await api.detail(sid, db_session, test_workspace))["active_mode"] == "interview"

    # Turn 2: Candidate says "我解释一下刚才的思路，如果并发翻倍该怎么理解题意？" -> STAYS in `interview`!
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
    assert (trace2.get("action"), trace2.get("agent_role")) == ("interview", "interviewer")

    # Explicit exit via PATCH API (`{ active_mode: "free" }`)
    patched = await api.edit(sid, api.EditSession(active_mode="free"), db_session, test_workspace)
    assert patched["active_mode"] == "free"

    # Turn 3 (Regression for BLOCK-1): Normal coaching question right after PATCH `free` MUST NOT
    # be hijacked back into `interview` by `prior` assistant message!
    t3_free = await api.send(
        sid,
        api.NewMessage(
            request_id="b4-turn-3-free",
            content="帮我梳理一下 Cache Aside 的基本读写流程",
            agent_role="coach",
            action="explain",
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(t3_free["assistant_message_id"], 1)
    msg3 = await db_session.scalar(
        select(StudyMessage)
        .where(StudyMessage.id == t3_free["assistant_message_id"])
        .execution_options(populate_existing=True)
    )
    trace3 = (msg3.coach or {}).get("trace") or {}
    assert trace3.get("action") == "explain"
    assert trace3.get("agent_role") == "coach"

    # Turn 4: `/coach 讲一下原理` prefix also exits `interview` mode cleanly
    await api.edit(sid, api.EditSession(active_mode="interview"), db_session, test_workspace)
    t4 = await api.send(
        sid,
        api.NewMessage(
            request_id="b4-turn-4-slash-coach",
            content="/coach 讲一下一致性哈希虚拟节点",
            agent_role="coach",
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(t4["assistant_message_id"], 1)
    assert (await api.detail(sid, db_session, test_workspace))["active_mode"] == "free"


@pytest.mark.asyncio
async def test_b3_mock_cumulative_signals_multi_pair_report_and_early_converge(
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
    monkeypatch.setattr(worker, "get_llm_config", lambda: StubMockAdapter()._effective())

    sid = (await api.create(api.StartSession(topic="Agent 可靠性模拟面试"), db_session, test_workspace))["id"]
    wf = await api.edit_interview_workflow(
        sid,
        WorkflowChange(operation="start", workflow="mock", expected_revision=0),
        db_session,
        test_workspace,
    )

    # Complete stages 0 and 1 quickly so `completed_steps` has 2 stages
    for idx in (0, 1):
        qt = await api.send(
            sid,
            api.NewMessage(
                request_id=f"b3-q-{idx}",
                content="请提问",
                agent_role="interviewer",
                purpose="mock_question",
                workflow_run_id=wf["run_id"],
                workflow_step=idx,
                workflow_revision=wf["revision"],
            ),
            BackgroundTasks(),
            db_session,
            test_workspace,
        )
        await worker.generate_reply(qt["assistant_message_id"], 1)
        at = await api.send(
            sid,
            api.NewMessage(
                request_id=f"b3-a-{idx}",
                content="我目前冲刺高级 AI Agent 后端研发岗位，主导过异步评测与混合检索模块。",
                agent_role="interviewer",
                purpose="mock_answer",
                workflow_run_id=wf["run_id"],
                workflow_step=idx,
                workflow_revision=wf["revision"],
            ),
            BackgroundTasks(),
            db_session,
            test_workspace,
        )
        await worker.generate_reply(at["assistant_message_id"], 1)
        wf = await api.edit_interview_workflow(
            sid, WorkflowChange(operation="advance", expected_revision=wf["revision"]), db_session, test_workspace
        )

    assert wf["current"] == 2 and wf["completed_steps"] == [0, 1]

    # Ask stage 2 question (`Technical`)
    q2 = await api.send(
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
    await worker.generate_reply(q2["assistant_message_id"], 1)

    # Navigation / exit commands during `mock_answer` MUST be rejected with 409
    with pytest.raises(HTTPException) as nav_exc:
        await api.send(
            sid,
            api.NewMessage(
                request_id="b3-nav-reject",
                content="退出模拟面试",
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
    assert nav_exc.value.status_code == 409

    # Answer 1: Clarifying question -> `HOLD_FOR_CLARIFICATION`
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

    # Answer 2: Has concrete mechanisms (`租约 lease`, `fencing token`, `幂等`, `Outbox`), NO tradeoffs yet -> `PROBE_DEEP_FOLLOWUP`
    a2 = await api.send(
        sid,
        api.NewMessage(
            request_id="b3-a2-mech-only",
            content="采用 PostgreSQL 任务表加 30s 租约 lease、单调递增 fencing token 与幂等 Outbox 表来保证崩溃重放。",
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

    # Answer 3: Supplements ONLY trade-offs (without repeating mechanism words) -> cumulative stage signals reach `READY_NEXT_STAGE`!
    a3 = await api.send(
        sid,
        api.NewMessage(
            request_id="b3-a3-tradeoff-supplement",
            content="主要权衡代价是每次心跳续期多一次写库开销；极端宕机边界下会有最长一个窗口的接管延迟降级。",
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

    # Advance to Stage 3 (`System Design`) and verify BOTH substantive answers (a2 & a3, excluding clarifying a1) were recorded!
    wf = await api.edit_interview_workflow(
        sid, WorkflowChange(operation="advance", expected_revision=wf["revision"]), db_session, test_workspace
    )
    step2_accepted = [item for item in wf["accepted_answers"] if item["step"] == 2]
    assert [item["answer_message_id"] for item in step2_accepted] == [
        a2["user_message_id"],
        a3["user_message_id"],
    ]

    # Stage 3 (`System Design`): Strong answer unlocks cross-stage `CONVERGE_TO_REPORT` -> jumps over Stage 4 straight to Stage 5!
    q3 = await api.send(
        sid,
        api.NewMessage(
            request_id="b3-q-step3",
            content="请提问系统设计",
            agent_role="interviewer",
            purpose="mock_question",
            workflow_run_id=wf["run_id"],
            workflow_step=3,
            workflow_revision=wf["revision"],
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(q3["assistant_message_id"], 1)
    a4_strong = await api.send(
        sid,
        api.NewMessage(
            request_id="b3-a-step3-strong",
            content="检索层用 HNSW 向量索引加 BM25 做 RRF 融合并设 500ms 超时熔断降级，权衡了召回率与内存开销。",
            agent_role="interviewer",
            purpose="mock_answer",
            workflow_run_id=wf["run_id"],
            workflow_step=3,
            workflow_revision=wf["revision"],
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(a4_strong["assistant_message_id"], 1)
    det_s3 = await api.detail(sid, db_session, test_workspace)
    assert det_s3["conditional_workflow"]["transition"] == "CONVERGE_TO_REPORT"

    wf_conv = await api.edit_interview_workflow(
        sid, WorkflowChange(operation="converge", expected_revision=wf["revision"]), db_session, test_workspace
    )
    assert wf_conv["current"] == 5
    assert wf_conv["completed_steps"] == [0, 1, 2, 3]


def test_b3_deterministic_evaluators_honest_cap_clarify_limit_and_project_subagent():
    # Clarifying question capped at 1 (second consecutive question does NOT loop forever)
    c1 = evaluate_mock_turn_signals("请问并发 QPS 是多少？", step_index=2, step_name="技术问答", clarify_count=0)
    assert c1.transition == "HOLD_FOR_CLARIFICATION" and c1.clarify_count == 1
    c2 = evaluate_mock_turn_signals(
        "请问并发 QPS 是多少？",
        step_index=2,
        step_name="技术问答",
        clarify_count=1,
        hints_given=1,
        followup_count=2,
    )
    assert c2.transition == "STAGE_CAP_REACHED"
    assert c2.allow_same_stage_reanswer is False

    # Honest cap when follow-ups & hints are exhausted without mechanisms/trade-offs (never claims Criteria Met!)
    cap_ev = evaluate_mock_turn_signals(
        "还是不太清楚怎么做。",
        step_index=2,
        step_name="技术问答",
        hints_given=1,
        followup_count=2,
    )
    assert cap_ev.transition == "STAGE_CAP_REACHED"
    assert cap_ev.badge_code == "CAP -> ADVANCE"
    assert "Stage 3/6 · Technical" in cap_ev.title_en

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
