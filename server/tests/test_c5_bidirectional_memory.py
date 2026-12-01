"""End-to-end tests for C5: Bidirectional Memory Governance, Read Purity & Conflict Evolution."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

import httpx
import pytest
from fastapi import BackgroundTasks
from sqlalchemy import delete, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from test_llm_stream_transport import CONFIG, DONE, Body, frame, install

from app.api.v1 import study_chat as chat_api
from app.api.v1.memory import ImportDialogReq, confirm_memory, delete_memory, import_dialog, list_memory
from app.models import (
    Exam,
    ExamAnswer,
    ExamQuestion,
    ImportItem,
    ImportSession,
    MemoryItem,
    Project,
    Question,
    Skill,
    Workspace,
)
from app.models.study_chat import StudyMessage
from app.services import study_chat as chat_worker
from app.services.bank_review_memory import record_review_feedback
from app.services.memory_context import (
    build_memory_context,
    detect_conflicting_active_memory,
    extract_turn_candidates_deterministic,
    get_user_memory,
    infer_memory_slot,
)

def _sse_body(reply_text: str) -> Body:
    return Body([frame(reply_text), frame(finish="stop"), DONE])


@pytest.mark.asyncio
async def test_get_memory_is_strictly_read_only_no_sql_writes(db_session, test_workspace):
    """C5-1: GET /memory must execute zero DML/DDL/function side-effects and zero commits."""
    q = Question(
        short_code=f"c5-ro-{uuid4().hex[:12]}",
        workspace_id=test_workspace.id,
        title="Read-only purity check",
        topic="http",
        qtype="open",
    )
    exam = Exam(
        workspace_id=test_workspace.id,
        title="Completed exam without hook",
        kind="diagnosis",
        status="COMPLETED",
        completed_at=datetime.now(timezone.utc),
        questions=[ExamQuestion(question=q, order_no=1, answer=ExamAnswer(text_answer="My answer"))],
    )
    db_session.add(exam)
    await db_session.commit()

    executed_sql: list[str] = []
    sync_engine = db_session.bind.sync_engine

    def _capture_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        executed_sql.append(statement.strip())

    event.listen(sync_engine, "before_cursor_execute", _capture_sql)
    try:
        res = await list_memory(ws=test_workspace, session=db_session)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _capture_sql)

    assert res["items"] == []
    assert executed_sql, "Expected SELECT query on memory_items"
    for stmt in executed_sql:
        upper = stmt.upper()
        assert not upper.startswith(("INSERT", "UPDATE", "DELETE")), f"Write SQL leaked in GET /memory: {stmt}"
        assert "CAPTURE_EXAM_COMPLETION_MEMORY" not in upper


@pytest.mark.asyncio
async def test_build_memory_context_and_get_user_memory_boundaries(db_session, test_workspace):
    """C5-2: Unified budgeted context injects all eligible confirmed types with strict provenance."""
    now = datetime.now(timezone.utc)
    proj = Project(
        workspace_id=test_workspace.id,
        name="CareerPilotCore",
        repo_url="https://example.invalid/repo",
        owner="",
        repo="",
    )
    skill = Skill(key=f"c5-skill-{uuid4().hex[:8]}", name="Agent Memory")
    db_session.add_all([proj, skill])
    await db_session.flush()

    active_goal = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="CareerGoal",
        content="冲刺上海 AI Agent 后端研发岗",
        source="USER",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    active_pref = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="Preference",
        content="先用生活大白话打比方，再给关键源码行",
        source="USER",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    active_obs = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="LearningObservation",
        content="在分布式锁题型中曾遗漏 fencing token 校验",
        source="SYSTEM",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    active_proj_repo = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="ProjectUnderstanding",
        content="仓库使用 pg_advisory_xact_lock 控制工作区并发准入",
        source="SYSTEM",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
        meta={"project_id": proj.id, "source_revision": "abc1234", "scope": "repository_observation"},
    )
    unconfirmed_cand = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="CareerGoal",
        content="未确认候选：转行做游戏客户端",
        source="CHAT_AUTO",
        status="CANDIDATE",
        freshness="CURRENT",
    )
    stale_proj = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="ProjectIssue",
        content="已过期仓库观察：不应注入",
        source="SYSTEM",
        status="ACTIVE",
        freshness="NEEDS_REVIEW",
        confirmed_at=now,
        meta={"project_id": proj.id},
    )
    task_done = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="TaskCompletion",
        content="已记录考试完成：不应作为个性化记忆注入",
        source="SYSTEM",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    imp_source = ImportSession(
        short_code=f"C5-{uuid4().hex[:16]}",
        workspace_id=test_workspace.id,
        status="REVIEW",
    )
    imp_item = ImportItem(title="分布式锁场景题", suggested_skill_key=skill.key)
    imp_source.items = [imp_item]
    db_session.add_all(
        [active_goal, active_pref, active_obs, active_proj_repo, unconfirmed_cand, stale_proj, task_done, imp_source]
    )
    await db_session.flush()
    await record_review_feedback(
        db_session,
        test_workspace.id,
        import_id=imp_source.id,
        item_id=imp_item.id,
        skill_key=skill.key,
        action="reject",
        request_id=f"req-{uuid4().hex[:8]}",
        feedback="避免出纯背诵概念题，必须结合故障场景",
    )
    await db_session.commit()

    excerpts = await build_memory_context(
        db_session,
        test_workspace.id,
        query="帮我结合出题审核反馈设计一道分布式锁场景题",
        project_id=proj.id,
        skill_ids=[skill.id],
        token_budget=1200,
    )
    injected_ids = {item["id"] for item in excerpts if item["id"] > 0}
    assert injected_ids == {active_goal.id, active_pref.id, active_obs.id, active_proj_repo.id}
    assert any("题库审核历史偏好" in item["label"] for item in excerpts)

    by_id = {item["id"]: item for item in excerpts if item["id"] > 0}
    assert by_id[active_goal.id]["provenance"] == "user_statement"
    assert by_id[active_obs.id]["provenance"] == "learning_record"
    assert by_id[active_proj_repo.id]["provenance"] == "repository_observation"

    # Tight budget caps returned excerpts without crashing
    tight = await build_memory_context(db_session, test_workspace.id, query="目标岗位", token_budget=120)
    assert 1 <= len(tight) < len(excerpts)

    # Tool interface for B1 ReAct agent (project-scoped includes project memory; unscoped excludes PROJECT_TYPES)
    tool_unscoped = await get_user_memory(db_session, test_workspace.id, query="fencing token", limit=10)
    assert tool_unscoped["total_active"] == 3

    tool_out = await get_user_memory(
        db_session,
        test_workspace.id,
        query="fencing token",
        project_id=proj.id,
        skill_keys=[skill.key],
        limit=3,
    )
    assert tool_out["total_active"] == 4
    assert tool_out["returned"] == 3
    assert tool_out["truncated"] is True
    assert len(tool_out["review_feedback_cases"]) == 1

    # Non-AsyncSession (e.g. auto_quality FixtureSession) safely returns [] without AttributeError
    class _StubFixtureSession:
        pass

    assert await build_memory_context(_StubFixtureSession(), test_workspace.id, query="test") == []

    # Guard: confirm_memory rejects supersedes_id pointing to version-checked PROJECT_TYPES or stale revision
    from fastapi import HTTPException

    tampered = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="ProjectDecision",
        content="试图通过通用 confirm 覆盖仓库观察记忆",
        source="CHAT_AUTO",
        status="CANDIDATE",
        supersedes_id=active_proj_repo.id,
        freshness="CURRENT",
    )
    stale_rev_cand = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="Preference",
        content="更新讲解偏好但基线版本已变",
        source="CHAT_AUTO",
        status="CANDIDATE",
        supersedes_id=active_pref.id,
        meta={"supersedes_id": active_pref.id, "supersedes_revision": active_pref.revision + 9},
        freshness="CURRENT",
    )
    db_session.add_all([tampered, stale_rev_cand])
    await db_session.commit()

    with pytest.raises(HTTPException) as exc1:
        await confirm_memory(tampered.id, ws=test_workspace, session=db_session)
    assert exc1.value.status_code == 409

    with pytest.raises(HTTPException) as exc2:
        await confirm_memory(stale_rev_cand.id, ws=test_workspace, session=db_session)
    assert exc2.value.status_code == 409


def test_deterministic_extractor_ignores_questions_and_captures_durable_facts():
    assert extract_turn_candidates_deterministic("为什么大模型在长上下文里容易丢失中间信息？") == []
    assert extract_turn_candidates_deterministic("请问怎么配置 PostgreSQL 连接池？") == []

    facts = extract_turn_candidates_deterministic(
        "我目前的目标岗位是上海 AI Agent 研发工程师；另外在项目中我主要负责流式网关和持久队列；我喜欢先听大白话比喻再看源码。"
    )
    mtypes = {f["mtype"] for f in facts}
    assert {"CareerGoal", "ProjectDecision", "Preference"} <= mtypes
    assert infer_memory_slot("CareerGoal", "我的目标岗位是北京 Java 后端") == "career_target_role"
    assert infer_memory_slot("CareerGoal", "更正一下，我现在目标岗位改成上海 AI Agent 研发") == "career_target_role"


@pytest.mark.asyncio
async def test_chat_e2e_extract_confirm_conflict_supersede_and_withdraw(monkeypatch, db_session, test_workspace):
    """C5-4 E2E: Dialogue extract -> confirm -> conflict supersede -> withdraw -> no longer cited."""
    other_ws = Workspace(slug=f"c5-other-{uuid4().hex[:10]}", name="Other WS")
    db_session.add(other_ws)
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(chat_worker, "SessionLocal", factory)

    async def _cfg():
        return CONFIG

    async def _noop_help(*_args, **_kwargs):
        return None

    monkeypatch.setattr(chat_worker, "get_llm_config", _cfg)
    monkeypatch.setattr(chat_api, "mark_help", _noop_help)

    async def _fresh_sse(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_sse_body("收到，我们按你的最新背景推进。"),
        )

    captured_payloads = install(monkeypatch, None, handler=_fresh_sse)

    try:
        async def _run_turn(req_id: str, text: str, *, session_id: int | None = None) -> StudyMessage:
            target_sid = session_id or (await chat_api.create(chat_api.StartSession(), db_session, test_workspace))["id"]
            ticket = await chat_api.send(
                target_sid,
                chat_api.NewMessage(request_id=req_id, content=text),
                BackgroundTasks(),
                db_session,
                test_workspace,
            )
            await chat_worker.generate_reply(ticket["assistant_message_id"], ticket["attempt"])
            reply = await db_session.scalar(
                select(StudyMessage)
                .where(StudyMessage.id == ticket["assistant_message_id"])
                .execution_options(populate_existing=True)
            )
            assert reply is not None and reply.status == "completed"
            return reply

        # Turn 1: User declares initial career goal -> extracted as CANDIDATE (not yet injected)
        reply1 = await _run_turn("c5-t1", "我的求职目标岗位是北京 Java 后端开发工程师。")
        assert reply1.coach["trace"]["memory_context"]["injected_count"] == 0

        mem_list_1 = (await list_memory(ws=test_workspace, session=db_session))["items"]
        assert len(mem_list_1) == 1
        cand1 = mem_list_1[0]
        assert cand1["mtype"] == "CareerGoal"
        assert cand1["status"] == "CANDIDATE"
        assert cand1["supersedes_id"] is None
        assert "北京 Java" in cand1["content"]

        # While still CANDIDATE, Turn 2 (in a fresh session) must NOT inject unconfirmed candidate
        reply2 = await _run_turn("c5-t2", "帮我讲讲什么是幂等键？")
        assert reply2.coach["trace"]["memory_context"]["injected_count"] == 0
        assert "北京 Java" not in json.dumps(captured_payloads[-1], ensure_ascii=False)

        # User confirms candidate #1 -> becomes ACTIVE
        conf1 = await confirm_memory(cand1["id"], ws=test_workspace, session=db_session)
        assert conf1["status"] == "ACTIVE" and conf1["superseded"] is None

        # Multi-turn session sid_main verifies live confirm -> supersede -> withdraw in the SAME session too!
        sid_main = (await chat_api.create(chat_api.StartSession(), db_session, test_workspace))["id"]

        # Turn 3: Confirmed memory #1 IS injected into study_chat context; user expresses conflicting update
        reply3 = await _run_turn(
            "c5-t3",
            "更正一下，我现在目标岗位改成上海 AI Agent 研发工程师了。",
            session_id=sid_main,
        )
        assert reply3.coach["trace"]["memory_context"]["memory_ids"] == [cand1["id"]]
        assert "北京 Java" in captured_payloads[-1]["messages"][-1]["content"]

        # Post-turn extractor created CANDIDATE #2 pointing supersedes_id -> #1, while #1 stays ACTIVE until approved
        mem_list_3 = (await list_memory(ws=test_workspace, session=db_session))["items"]
        by_id_3 = {m["id"]: m for m in mem_list_3}
        cand2 = next(m for m in mem_list_3 if m["status"] == "CANDIDATE")
        assert cand2["mtype"] == "CareerGoal"
        assert cand2["supersedes_id"] == cand1["id"]
        assert "上海 AI Agent" in cand2["content"]
        assert by_id_3[cand1["id"]]["status"] == "ACTIVE"

        # One-click confirm #2 -> atomically activates #2 and supersedes #1
        conf2 = await confirm_memory(cand2["id"], ws=test_workspace, session=db_session)
        assert conf2 == {"id": cand2["id"], "status": "ACTIVE", "superseded": cand1["id"]}

        mem_list_4 = (await list_memory(ws=test_workspace, session=db_session))["items"]
        by_id_4 = {m["id"]: m for m in mem_list_4}
        assert by_id_4[cand1["id"]]["status"] == "SUPERSEDED"
        assert by_id_4[cand1["id"]]["superseded_by"] == cand2["id"]
        assert by_id_4[cand2["id"]]["status"] == "ACTIVE"

        # Turn 4 (same session sid_main!): Subsequent turn cites ONLY #2 ("上海 AI Agent") in <context_materials>, never #1
        reply4 = await _run_turn("c5-t4", "按我的目标方向该优先准备哪些系统设计题？", session_id=sid_main)
        assert reply4.coach["trace"]["memory_context"]["memory_ids"] == [cand2["id"]]
        last_user_msg_4 = captured_payloads[-1]["messages"][-1]["content"]
        assert "上海 AI Agent" in last_user_msg_4
        assert "北京 Java" not in last_user_msg_4

        # User withdraws/deletes #2 -> Turn 5 (same session sid_main + fresh session!) cites NEITHER #1 NOR #2
        del_res = await delete_memory(cand2["id"], ws=test_workspace, session=db_session)
        assert del_res["status"] == "DISMISSED"

        reply5 = await _run_turn("c5-t5", "再讲讲超时重试退避策略。", session_id=sid_main)
        assert reply5.coach["trace"]["memory_context"]["injected_count"] == 0
        assert reply5.coach["trace"]["memory_context"]["memory_ids"] == []
        last_user_msg_5 = captured_payloads[-1]["messages"][-1]["content"]
        assert f'"memory_id": {cand2["id"]}' not in last_user_msg_5
        assert f'"memory_id": {cand1["id"]}' not in last_user_msg_5

        reply6 = await _run_turn("c5-t6", "讲讲令牌桶限流。")
        assert "上海 AI Agent" not in json.dumps(captured_payloads[-1], ensure_ascii=False)
        assert "北京 Java" not in json.dumps(captured_payloads[-1], ensure_ascii=False)

        # Foreign workspace isolation check
        assert (await list_memory(ws=other_ws, session=db_session))["items"] == []
    finally:
        await db_session.execute(delete(Workspace).where(Workspace.id == other_ws.id))
        await db_session.commit()


@pytest.mark.asyncio
async def test_import_dialog_also_links_conflict_supersedes_id(monkeypatch, db_session, test_workspace):
    """Dialog import endpoint shares conflict-linking pipeline with post-turn chat extraction."""
    now = datetime.now(timezone.utc)
    existing = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="ProjectDecision",
        content="我们项目选了 Redis Streams 做后台队列",
        source="USER",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
        meta={"slot": "proj_queue"},
    )
    db_session.add(existing)
    await db_session.commit()

    async def _fake_extract(_text: str, *, billing_scope=None):
        return [{"mtype": "ProjectDecision", "content": "我们项目决定改成 PostgreSQL 租约队列替代 Redis", "confidence": 0.91}]

    monkeypatch.setattr("app.api.v1.memory._extract_memories", _fake_extract)
    res = await import_dialog(ImportDialogReq(text="我们项目决定改成 PostgreSQL 租约队列替代 Redis"), ws=test_workspace, session=db_session)
    assert len(res["candidates"]) == 1
    assert res["candidates"][0]["supersedes_id"] == existing.id
    conflict, is_dup = detect_conflicting_active_memory(
        [existing],
        mtype="ProjectDecision",
        content="我们项目决定改成 PostgreSQL 租约队列替代 Redis",
    )
    assert conflict is not None and conflict.id == existing.id and not is_dup


pytestmark = pytest.mark.usefixtures("mock_private_billing")
