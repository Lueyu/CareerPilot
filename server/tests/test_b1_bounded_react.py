"""Wave 3 B1 Tests: Bounded ReAct Loop, 5 Read-Only Tools, Error Self-Healing & Triple Budgets."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1 import study_chat as api
from app.models import (
    MemoryItem,
    Project,
    ProjectAnalysis,
    Workspace,
)
from app.models.study_chat import StudyMessage, StudySession
from app.models.study_notes import StudyNote, StudyNoteVersion
from app.services import study_chat as worker
from app.services.agent_react import (
    BoundedReActBudget,
    execute_single_agent_tool,
    run_bounded_react_loop,
)
from app.services.agent_tools import (
    READ_ONLY_TOOL_SPECS,
    AgentToolContext,
    AgentToolSpec,
    StrictToolArgs,
    get_agent_tool_registry,
    validate_tool_arguments,
)
from app.services.llm import LLMCallResult, ToolCallItem


def test_b1_five_read_only_tools_whitelist_and_idempotency():
    names = [spec.name for spec in READ_ONLY_TOOL_SPECS]
    assert names == [
        "search_bank",
        "read_note",
        "search_code",
        "read_file_lines",
        "get_user_memory",
    ]
    for spec in READ_ONLY_TOOL_SPECS:
        assert spec.side_effect_level == "READ_ONLY"
        schema = spec.to_openai_schema()
        assert schema["type"] == "function"
        assert schema["function"]["name"] == spec.name
        assert schema["function"]["parameters"]["additionalProperties"] is False

    ctx = AgentToolContext(workspace_id=7, session_id=11, message_id=19)
    spec_bank = get_agent_tool_registry()["search_bank"]
    parsed1, err1 = validate_tool_arguments(spec_bank, '{"query":"RRF 融合","limit":4}')
    parsed2, err2 = validate_tool_arguments(spec_bank, '{"limit":4,"query":"RRF 融合"}')
    assert err1 is None and err2 is None and parsed1 is not None and parsed2 is not None
    assert spec_bank.compute_idempotency_key(ctx, parsed1) == spec_bank.compute_idempotency_key(ctx, parsed2)

    # Strict validation rejects bool-as-int, NaN, unknown extra fields, and unsafe source paths
    _, bool_err = validate_tool_arguments(spec_bank, '{"query":"rag","limit":true}')
    assert bool_err is not None and bool_err["error_code"] == "invalid_tool_arguments"

    _, nan_err = validate_tool_arguments(spec_bank, '{"query":"rag","limit":NaN}')
    assert nan_err is not None and nan_err["error_code"] == "malformed_json_arguments"

    spec_lines = get_agent_tool_registry()["read_file_lines"]
    for unsafe in ("../.env", "config/.env.local", "secrets/private_key.pem", "app/main.py\x00"):
        _, path_err = validate_tool_arguments(spec_lines, json.dumps({"path": unsafe, "start_line": 1, "end_line": 10}))
        assert path_err is not None and path_err["error_code"] == "invalid_tool_arguments"

    _, span_err = validate_tool_arguments(spec_lines, '{"path":"app/worker.py","start_line":1,"end_line":200}')
    assert span_err is not None and span_err["error_code"] == "invalid_tool_arguments"


@pytest.mark.asyncio
async def test_b1_five_tools_execution_and_workspace_isolation(db_session, test_workspace):
    now = datetime.now(timezone.utc)
    foreign_ws = Workspace(
        slug=f"b1-foreign-{uuid4().hex[:8]}",
        name="Foreign WS",
    )
    db_session.add(foreign_ws)
    await db_session.flush()

    own_sess = StudySession(workspace_id=test_workspace.id, title="Own Note Origin", context={})
    for_sess = StudySession(workspace_id=foreign_ws.id, title="Foreign Note Origin", context={})
    db_session.add_all([own_sess, for_sess])
    await db_session.flush()

    own_note = StudyNote(workspace_id=test_workspace.id, origin_session_id=own_sess.id, title="HNSW efSearch 与 RRF 笔记")
    foreign_note = StudyNote(workspace_id=foreign_ws.id, origin_session_id=for_sess.id, title="Foreign Secret Note")
    db_session.add_all([own_note, foreign_note])
    await db_session.flush()

    own_ver = StudyNoteVersion(
        note_id=own_note.id,
        title=own_note.title,
        body="## HNSW 检索参数\nefSearch 控制查询候选队列宽度，配合 k=60 的 RRF 融合可兼顾精度与延迟。\n" + ("细节补充行\n" * 30),
        author="user",
        sources=[],
        session_ids=[own_sess.id],
        coverage=[],
    )
    foreign_ver = StudyNoteVersion(
        note_id=foreign_note.id,
        title=foreign_note.title,
        body="TOP_SECRET_FOREIGN_WORKSPACE_NOTE",
        author="user",
        sources=[],
        session_ids=[for_sess.id],
        coverage=[],
    )
    db_session.add_all([own_ver, foreign_ver])
    await db_session.flush()
    own_note.current_version_id = own_ver.id
    foreign_note.current_version_id = foreign_ver.id

    proj = Project(
        workspace_id=test_workspace.id,
        name="GatewayCore",
        repo_url="https://example.invalid/gw",
        owner="",
        repo="",
    )
    db_session.add(proj)
    await db_session.flush()

    analysis = ProjectAnalysis(
        workspace_id=test_workspace.id,
        project_id=proj.id,
        request_key=f"b1-req-{uuid4().hex[:8]}",
        status="READY",
        report_status="VALID",
        source_revision="deadbeef01",
        snapshot={
            "files": [
                {
                    "path": "server/gateway/egress.py",
                    "source_revision": "deadbeef01",
                    "content": (
                        "def verify_target(ip_addr: str) -> bool:\n"
                        "    # Pin vetted dial IP to defeat DNS rebinding\n"
                        "    API_SECRET = 'sk-1234567890abcdefghijklmnop'\n"
                        "    return not ip_addr.startswith('127.')\n"
                    ),
                }
            ]
        },
        report={"summary": "Uses verify_target in server/gateway/egress.py."},
    )
    db_session.add(analysis)
    await db_session.flush()
    proj.latest_valid_analysis_id = analysis.id

    mem = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="CareerGoal",
        content="目标冲刺 AI Agent 基础设施后端岗位，重点突破工具幂等与有界 ReAct",
        source="USER",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    db_session.add(mem)
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    ctx = AgentToolContext(workspace_id=test_workspace.id, project_id=proj.id)
    reg = get_agent_tool_registry(include_proposal_tools=False)
    budget = BoundedReActBudget()

    # 1. search_bank
    w_bank, s_bank, _ = await execute_single_agent_tool(
        factory, ctx, tc_id="c1", tc_name="search_bank",
        tc_arguments={"query": "HNSW efSearch RRF", "limit": 5}, round_no=1, registry=reg, budget=budget,
    )
    bank_obs = json.loads(w_bank["content"])
    assert s_bank.status == "ok" and bank_obs["returned"] >= 1
    assert all("TOP_SECRET_FOREIGN" not in json.dumps(it) for it in bank_obs["items"])

    # 2. read_note (own succeeds; foreign blocked!)
    w_note, s_note, _ = await execute_single_agent_tool(
        factory, ctx, tc_id="c2", tc_name="read_note",
        tc_arguments={"note_id": own_note.id, "offset_chars": 0, "max_chars": 300},
        round_no=1, registry=reg, budget=budget,
    )
    note_obs = json.loads(w_note["content"])
    assert s_note.status == "ok" and "efSearch" in note_obs["content"]

    w_for, s_for, _ = await execute_single_agent_tool(
        factory, ctx, tc_id="c3", tc_name="read_note",
        tc_arguments={"note_id": foreign_note.id}, round_no=1, registry=reg, budget=budget,
    )
    assert s_for.status == "error" and json.loads(w_for["content"])["error_code"] == "note_not_found"

    # 3. search_code + 4. read_file_lines (with automatic secret redaction!)
    w_code, s_code, _ = await execute_single_agent_tool(
        factory, ctx, tc_id="c4", tc_name="search_code",
        tc_arguments={"query": "verify_target DNS rebinding"}, round_no=1, registry=reg, budget=budget,
    )
    assert s_code.status == "ok"

    w_lines, s_lines, _ = await execute_single_agent_tool(
        factory, ctx, tc_id="c5", tc_name="read_file_lines",
        tc_arguments={"path": "server/gateway/egress.py", "start_line": 1, "end_line": 4},
        round_no=1, registry=reg, budget=budget,
    )
    lines_obs = json.loads(w_lines["content"])
    assert s_lines.status == "ok"
    assert "verify_target" in lines_obs["content"]
    assert "sk-1234567890abcdefghijklmnop" not in lines_obs["content"]

    # 5. get_user_memory
    w_mem, s_mem, _ = await execute_single_agent_tool(
        factory, ctx, tc_id="c6", tc_name="get_user_memory",
        tc_arguments={"query": "Agent 工具幂等", "limit": 5}, round_no=1, registry=reg, budget=budget,
    )
    mem_obs = json.loads(w_mem["content"])
    assert s_mem.status == "ok" and any("有界 ReAct" in m["content"] for m in mem_obs["items"])


@pytest.mark.asyncio
async def test_b1_error_self_healing_observation_masking_and_triple_budgets(db_session, test_workspace):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    ctx = AgentToolContext(workspace_id=test_workspace.id)

    # Case A: Error self-healing + ObservationMasker across 3 rounds
    seen_Payloads: list[tuple[list[dict], str | None]] = []

    async def self_heal_caller(msgs, tools, tool_choice, round_no):
        seen_Payloads.append((msgs, tool_choice))
        if round_no == 1:
            # Verify round 1 produced structured error observation for malformed args
            last_tool = [m for m in msgs if m["role"] == "tool"][-1]
            err_obj = json.loads(last_tool["content"])
            assert err_obj["status"] == "error" and err_obj["error_code"] == "invalid_tool_arguments"
            # Self-heal with valid arguments
            return LLMCallResult(
                ok=True,
                content="",
                finish_reason="tool_calls",
                tool_calls=(ToolCallItem(id="tc2", name="get_user_memory", arguments='{"query":"RRF","limit":5}'),),
                usage={"total_tokens": 300},
            )
        if round_no == 2:
            # Trigger one more round so round 1 bulky error observation (>360 chars) gets folded by ObservationMasker
            return LLMCallResult(
                ok=True,
                content="",
                finish_reason="tool_calls",
                tool_calls=(ToolCallItem(id="tc3", name="search_bank", arguments='{"query":"HNSW","limit":3}'),),
                usage={"total_tokens": 350},
            )
        # Round 3: check earlier round 1 observation is masked with fixed `round=1`
        tool_msgs = [m for m in msgs if m["role"] == "tool"]
        assert any(m["content"].startswith("[observation_masked round=1 status=error") for m in tool_msgs)
        return LLMCallResult(ok=True, content="自愈检索完成并给出最终回答。", finish_reason="stop", usage={"total_tokens": 200})

    initial_bad = LLMCallResult(
        ok=True,
        content="",
        finish_reason="tool_calls",
        tool_calls=(
            ToolCallItem(
                id="tc1",
                name="read_file_lines",
                arguments=json.dumps({
                    "path": "../secret/.env",
                    "start_line": 50,
                    "end_line": 10,
                    "extra_bad_1": "x",
                    "extra_bad_2": "y",
                    "extra_bad_3": "z",
                    "extra_bad_4": "w",
                }),
            ),
        ),
        usage={"total_tokens": 250},
    )
    outcome_a = await run_bounded_react_loop(
        initial_result=initial_bad,
        base_messages=[{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}],
        tools=[s.to_openai_schema() for s in READ_ONLY_TOOL_SPECS],
        llm_caller=self_heal_caller,
        session_factory=factory,
        ctx=ctx,
    )
    assert outcome_a.stop_reason == "completed"
    assert outcome_a.rounds_used == 3
    assert outcome_a.steps[0].status == "error" and outcome_a.steps[1].status == "ok"
    assert "自愈检索完成" in outcome_a.final_text

    # Case B: Infinite-looping model capped at max_rounds=5 with forced `tool_choice="none"`
    infinite_choices: list[str | None] = []

    async def runaway_caller(msgs, tools, tool_choice, round_no):
        infinite_choices.append(tool_choice)
        if tool_choice == "none":
            return LLMCallResult(ok=True, content="达到 5 轮硬上限后收敛总结。", finish_reason="stop", usage={"total_tokens": 100})
        return LLMCallResult(
            ok=True,
            content="",
            finish_reason="tool_calls",
            tool_calls=(ToolCallItem(id=f"loop-{round_no}", name="get_user_memory", arguments='{"query":"loop"}'),),
            usage={"total_tokens": 100},
        )

    outcome_b = await run_bounded_react_loop(
        initial_result=LLMCallResult(
            ok=True,
            content="",
            finish_reason="tool_calls",
            tool_calls=(ToolCallItem(id="loop-0", name="get_user_memory", arguments='{"query":"loop"}'),),
            usage={"total_tokens": 100},
        ),
        base_messages=[{"role": "user", "content": "loop forever"}],
        tools=[s.to_openai_schema() for s in READ_ONLY_TOOL_SPECS],
        llm_caller=runaway_caller,
        session_factory=factory,
        ctx=ctx,
        budget=BoundedReActBudget(max_rounds=5, max_tool_calls=12, max_total_tokens=16_000),
    )
    assert outcome_b.rounds_used == 5
    assert outcome_b.stop_reason == "max_rounds_reached"
    assert infinite_choices == ["auto", "auto", "auto", "auto", "none"]
    assert outcome_b.final_text == "达到 5 轮硬上限后收敛总结。"

    # Case C: Per-tool timeout converts slow tool into structured `tool_timeout` error observation
    class SlowArgs(StrictToolArgs):
        delay: int = 1

    async def _slow_handler(_s, _c, _a):
        await asyncio.sleep(2.0)
        return {"ok": True}

    slow_spec = AgentToolSpec(
        name="slow_probe",
        description="slow",
        args_model=SlowArgs,
        side_effect_level="READ_ONLY",
        handler=_slow_handler,
    )
    w_slow, s_slow, _ = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="slow-1",
        tc_name="slow_probe",
        tc_arguments={"delay": 1},
        round_no=1,
        registry={"slow_probe": slow_spec},
        budget=BoundedReActBudget(per_tool_timeout_seconds=0.05),
    )
    assert s_slow.status == "error" and s_slow.error_code == "tool_timeout"
    assert json.loads(w_slow["content"])["error_code"] == "tool_timeout"


@pytest.mark.asyncio
async def test_b1_study_chat_end_to_end_multi_step_react_trace(monkeypatch, db_session, test_workspace):
    origin_sess = StudySession(workspace_id=test_workspace.id, title="Origin Note Session", context={})
    db_session.add(origin_sess)
    await db_session.flush()
    note = StudyNote(workspace_id=test_workspace.id, origin_session_id=origin_sess.id, title="Outbox 事务发件箱防双写")
    db_session.add(note)
    await db_session.flush()
    ver = StudyNoteVersion(
        note_id=note.id,
        title=note.title,
        body="Transactional Outbox 将业务状态变更与消息投递置于同一本地数据库事务中，由后台 Relay 轮询投递。",
        author="user",
        sources=[],
        session_ids=[origin_sess.id],
        coverage=[],
    )
    db_session.add(ver)
    await db_session.flush()
    note.current_version_id = ver.id
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    async def fake_cfg():
        return {"provider": "openai", "api_key": "sk-test", "base_url": "https://api.example.com/v1", "model": "gpt-4o"}

    monkeypatch.setattr(worker, "get_llm_config", fake_cfg)
    step_idx = {"n": 0}

    class MultiStepReActAdapter:
        async def complete(self, messages, *, tools=None, tool_choice=None, on_content=None, **kwargs):
            step_idx["n"] += 1
            if step_idx["n"] == 1:
                return LLMCallResult(
                    ok=True,
                    content="",
                    finish_reason="tool_calls",
                    tool_calls=(
                        ToolCallItem(
                            id="react-1",
                            name="search_bank",
                            arguments=json.dumps({"query": "Outbox 事务发件箱", "source_kinds": ["library_note"], "limit": 3}, ensure_ascii=False),
                        ),
                    ),
                    usage={"prompt_tokens": 300, "completion_tokens": 50, "total_tokens": 350},
                )
            if step_idx["n"] == 2:
                return LLMCallResult(
                    ok=True,
                    content="",
                    finish_reason="tool_calls",
                    tool_calls=(
                        ToolCallItem(
                            id="react-2",
                            name="read_note",
                            arguments=json.dumps({"note_id": note.id, "offset_chars": 0, "max_chars": 500}),
                        ),
                    ),
                    usage={"prompt_tokens": 420, "completion_tokens": 45, "total_tokens": 465},
                )
            text = "根据你的笔记《Outbox 事务发件箱防双写》，本地事务同时写入业务表与 Outbox 表，由 Relay 异步投递保障最终一致。"
            if on_content:
                await on_content(text)
            return LLMCallResult(
                ok=True,
                content=text,
                finish_reason="stop",
                usage={"prompt_tokens": 520, "completion_tokens": 80, "total_tokens": 600},
            )

    monkeypatch.setattr(worker, "AgentAdapter", MultiStepReActAdapter)
    sid = (await api.create(api.StartSession(topic="分布式一致性"), db_session, test_workspace))["id"]
    sent = await api.send(
        sid,
        api.NewMessage(request_id="b1-e2e-1", content="查一下我笔记里关于 Outbox 事务发件箱的核心原理"),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await worker.generate_reply(sent["assistant_message_id"], 1)

    row = await db_session.scalar(select(StudyMessage).where(StudyMessage.id == sent["assistant_message_id"]))
    assert row is not None and row.status == "completed"
    assert "Outbox" in row.content
    react_trace = ((row.coach or {}).get("trace") or {}).get("agent_react")
    assert react_trace is not None
    assert react_trace["rounds_used"] == 2
    assert react_trace["tool_calls_executed"] == 2
    assert react_trace["stop_reason"] == "completed"
    assert [s["tool"] for s in react_trace["steps"]] == ["search_bank", "read_note"]
