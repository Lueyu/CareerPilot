"""Wave 4 C2 + D6 tests: Pinned Facts, Epoch Rolling Summary, B8 Isolation & One-Shot Context Shrink Retry."""
from __future__ import annotations

from dataclasses import replace
import json
from uuid import uuid4

from fastapi import BackgroundTasks
import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from acceptance.c2_long_context_bench import PLANTED_CONSTRAINTS, _build_dialogue
from app import db as app_db
from app.api.v1 import study_chat as chat_api
from app.config import get_settings
from app.models import StudyMessage, StudySession
from app.domains.study import chat as chat_worker
from app.ai.harness import tools as agent_tools
from app.ai.llm import adapter as llm_service
from app.ai.llm import billing
from app.ai.llm import structured_output
from app.ai.memory.short_term import EPOCH_CHUNK_SIZE, RollingSummary, compact_session_memory_epoch, extract_pinned_facts_from_turns
from app.ai.llm.adapter import AgentAdapter, is_context_length_result, prompt_messages
from app.ai.llm.billing import BillingScope
from model_transport_fixtures import install_model_transport


class _SettingsProxy:
    def __init__(self, base, **overrides):
        self._base = base
        self._overrides = overrides

    def __getattr__(self, name):
        if name in self._overrides:
            return self._overrides[name]
        return getattr(self._base, name)


def _wire_study_chat(monkeypatch, db_session, *, max_context: int = 8192):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(chat_worker, "SessionLocal", factory)
    monkeypatch.setattr(billing, "SessionLocal", factory)
    monkeypatch.setattr(app_db, "SessionLocal", factory)

    async def _cfg():
        return {
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-chat",
            "api_key": "sk-c2d6-test",
            "source": "env",
            "context_limit": max_context,
        }

    proxy = _SettingsProxy(
        get_settings(),
        llm_provider="deepseek",
        llm_base_url="https://api.deepseek.com",
        llm_model="deepseek-chat",
        llm_api_key="sk-c2d6-test",
        study_attempt_timeout_seconds=15,
        study_first_content_timeout_seconds=10,
        study_output_budget=1500,
        private_llm_prices=[
            {
                "provider": "deepseek",
                "base_url": "https://api.deepseek.com",
                "model": "deepseek-chat",
                "input_cny_per_million": "2",
                "output_cny_per_million": "8",
            }
        ],
        private_llm_daily_budget_cny="100",
        private_llm_billing_mode="metered",
    )
    monkeypatch.setattr(chat_worker, "get_settings", lambda: proxy)
    monkeypatch.setattr(chat_worker, "get_llm_config", _cfg)
    monkeypatch.setattr(llm_service, "get_settings", lambda: proxy)
    monkeypatch.setattr(billing, "get_settings", lambda: proxy)
    return factory


def test_c2_pinned_facts_never_truncated_across_long_dialogue():
    turns = _build_dialogue(24)
    bulky = [
        {"kind": "project_code", "id": i, "label": f"mod_{i}.py", "text": "x = 1\n" * 180, "provenance": "project_code"}
        for i in range(6)
    ]
    facts, changed = extract_pinned_facts_from_turns(turns)
    assert changed is True and len(facts) == 7
    fact_blob = json.dumps(facts, ensure_ascii=False)
    assert "Redis Streams" not in fact_blob  # Superseded cleanly by C8
    assert "PostgreSQL Outbox + SKIP LOCKED" in fact_blob

    msgs = chat_worker.fit_messages(
        {"topic": "LLM Infra", "materials": bulky, "turns": turns},
        "总结前面所有限制",
        "Strict architect coach",
        3000,
    )
    rendered = "\n".join(str(m.get("content") or "") for m in msgs).replace("\\u003c", "<")
    for c in PLANTED_CONSTRAINTS:
        if not c["superseded"]:
            assert c["needle"] in rendered, f"Missing constraint {c['id']}"


@pytest.mark.asyncio
async def test_c2_epoch_compaction_threshold_structured_llm_and_fallback(monkeypatch, db_session, test_workspace):
    _wire_study_chat(monkeypatch, db_session)
    turns = _build_dialogue(8)  # 16 messages -> older = 10 messages -> 1 chunk of 6 turns, 4 remainder

    # Inside first epoch (< 6 older turns) -> noop (preserves C3 prefix cache)
    facts_small, summary_small, meta_small = await compact_session_memory_epoch(turns[:10], context={})
    assert summary_small is None and meta_small["compaction_mode"] == "noop"
    assert len(facts_small) >= 3

    calls = 0

    def summary_handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        out = RollingSummary(
            covered_until_message_id=106,
            covered_turn_count=EPOCH_CHUNK_SIZE,
            topics_covered=["Continuous Batching", "Chunked Prefill"],
            user_mastery_and_gaps=["Strong grasp of KV block allocation"],
            open_questions=["How does P99 stay < 420ms?"],
            commitments_and_constraints=["24GB VRAM FP8", "No pseudocode"],
            summary_prose="Covered continuous batching and KV pool allocation under 24GB VRAM.",
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": out.model_dump_json()}}],
                "usage": {"prompt_tokens": 300, "completion_tokens": 90, "total_tokens": 390},
            },
        )

    install_model_transport(monkeypatch, httpx.MockTransport(summary_handler))
    cfg = {"provider": "deepseek", "base_url": "https://api.deepseek.com", "model": "deepseek-chat", "api_key": "sk-c2"}
    facts, summary, meta = await compact_session_memory_epoch(
        turns[:12],  # 12 messages -> older = 6 messages -> compacts 1 epoch [101..106]
        context={},
        adapter=AgentAdapter(),
        llm_config=cfg,
        billing_scope=BillingScope(test_workspace.id, "c2:summary"),
    )
    assert calls == 1
    assert meta["epoch_compacted"] is True
    assert meta["newly_compacted_turns"] == EPOCH_CHUNK_SIZE
    assert summary is not None and "Continuous Batching" in summary["topics_covered"]

    # Subsequent turns within the next epoch (16 msgs -> older=10, uncovered=4 < 6) must NOT re-trigger compaction
    facts2, summary2, meta2 = await compact_session_memory_epoch(
        turns,
        context={"pinned_facts": facts, "rolling_summary": summary},
        adapter=AgentAdapter(),
        llm_config=cfg,
        billing_scope=BillingScope(test_workspace.id, "c2:noop2"),
    )
    assert meta2["compaction_mode"] == "noop" and calls == 1 and summary2 == summary

    # Deterministic fallback when upstream fails with HTTP 500
    install_model_transport(monkeypatch, httpx.MockTransport(lambda _r: httpx.Response(500, json={"error": {"message": "down"}})))
    facts3, summary3, meta3 = await compact_session_memory_epoch(
        turns,
        context={},
        adapter=AgentAdapter(),
        llm_config=cfg,
        billing_scope=BillingScope(test_workspace.id, "c2:fallback"),
    )
    assert meta3["epoch_compacted"] is True and meta3["compaction_mode"] == "deterministic"
    assert summary3 is not None and summary3["covered_turn_count"] == EPOCH_CHUNK_SIZE


@pytest.mark.asyncio
async def test_d6_context_length_400_never_poisons_b8_schema_or_tools_cache(monkeypatch, mock_private_billing):
    from pydantic import BaseModel

    class _MiniSchema(BaseModel):
        answer: str

    structured_output.clear_schema_capability_cache()

    cfg = {
        "provider": "openai",
        "base_url": "https://api.c2d6-test.invalid/v1",
        "model": "gpt-4.1-mini",
        "api_key": "sk-d6-b8",
        "output_limit": 800,
    }
    tools = [{"type": "function", "function": {"name": "search_bank", "parameters": {"type": "object", "properties": {}}}}]

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": "context_length_exceeded",
                    "type": "invalid_request_error",
                    "message": "This model's maximum context length is 8192 tokens. However, your messages, json_schema and tools resulted in 9100 tokens.",
                }
            },
        )

    install_model_transport(monkeypatch, httpx.MockTransport(handler))
    res = await AgentAdapter().complete(
        prompt_messages("system", "very long user prompt"),
        cfg=cfg,
        response_format={"type": "json_schema", "json_schema": {"name": "S", "strict": True, "schema": {"type": "object", "properties": {}}}},
        tools=tools,
    )
    assert not res.ok
    assert res.error["context_too_long"] is True
    assert res.error.get("tools_rejected") is None
    assert res.error.get("schema_rejected") is None
    assert res.meta["error_code"] == "LLM_CONTEXT_TOO_LONG"
    assert is_context_length_result(res) is True
    assert structured_output._is_endpoint_schema_unsupported(cfg) is False

    # Even when invoked via run_structured_completion, context overflow must NOT mark endpoint schema-unsupported.
    s_res = await structured_output.run_structured_completion(
        AgentAdapter(),
        prompt_messages("sys", "overflow"),
        _MiniSchema,
        cfg=cfg,
    )
    assert not s_res.ok
    assert structured_output._is_endpoint_schema_unsupported(cfg) is False


@pytest.mark.asyncio
async def test_d6_study_chat_auto_shrink_retry_and_double_overflow(monkeypatch, db_session, test_workspace):
    _wire_study_chat(monkeypatch, db_session)
    # Seed multi-turn dialogue with Pinned Facts + verbose assistant replies
    sess = await chat_api.create(chat_api.StartSession(mode="flash"), db_session, test_workspace)

    seen_payloads: list[dict] = []

    def shrink_recover_handler(req: httpx.Request) -> httpx.Response:
        payload = json.loads(req.content)
        seen_payloads.append(payload)
        if len(seen_payloads) == 1:
            return httpx.Response(
                400,
                json={"error": {"code": "context_length_exceeded", "message": "maximum context length exceeded (prompt too long)"}},
            )
        sse = (
            'data: {"id":"d6-rec","model":"deepseek-chat","choices":[{"index":0,"delta":{"content":"Recovered without pseudocode!"}}]}\n\n'
            'data: {"id":"d6-rec","model":"deepseek-chat","choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":180,"completion_tokens":12,"total_tokens":192}}\n\n'
            "data: [DONE]\n\n"
        ).encode("utf-8")
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    install_model_transport(monkeypatch, httpx.MockTransport(shrink_recover_handler))
    # Populate 4 earlier bulky turns in the same session directly via StudyMessage
    for i in range(4):
        db_session.add(StudyMessage(
            session_id=sess["id"],
            request_id=f"d6-hist-u-{i}-{uuid4().hex[:6]}",
            action="explain",
            role="user",
            content=("严格约束：禁止用伪代码回答，控制 TTFT P99 < 250ms。 " if i == 0 else "") + f"Turn {i} " + ("细节讨论 " * 220),
            status="completed",
        ))
        db_session.add(StudyMessage(
            session_id=sess["id"],
            request_id=f"d6-hist-a-{i}-{uuid4().hex[:6]}",
            action="explain",
            role="assistant",
            content=f"Reply {i} " + ("完整源码解释 " * 260),
            status="completed",
        ))
    await db_session.commit()

    sent = await chat_api.send(
        sess["id"],
        chat_api.NewMessage(request_id="d6-req-1", content="总结我之前的约束和核心回答"),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await chat_worker.generate_reply(sent["assistant_message_id"], 1)

    msg = await db_session.get(StudyMessage, sent["assistant_message_id"])
    await db_session.refresh(msg)
    assert len(seen_payloads) == 2
    first_size = len(json.dumps(seen_payloads[0], ensure_ascii=False))
    second_size = len(json.dumps(seen_payloads[1], ensure_ascii=False))
    assert second_size < first_size
    second_blob = "\n".join(str(m.get("content") or "") for m in seen_payloads[1]["messages"]).replace("\\u003c", "<")
    assert "禁止用伪代码" in second_blob and "250ms" in second_blob
    assert msg.status == "completed" and "Recovered without pseudocode" in msg.content
    calls = msg.coach["trace"]["calls"]
    assert len(calls) == 2 and calls[1]["retry_kind"] == "context_shrink"
    assert msg.coach["trace"]["context_shrink_retry"]["triggered"] is True

    # Verify double context overflow stops after 2 attempts cleanly without looping
    double_calls = 0

    def always_too_long(_req: httpx.Request) -> httpx.Response:
        nonlocal double_calls
        double_calls += 1
        return httpx.Response(400, content=b"prompt is too long for context window")

    install_model_transport(monkeypatch, httpx.MockTransport(always_too_long))
    sent2 = await chat_api.send(
        sess["id"],
        chat_api.NewMessage(request_id="d6-req-2", content="再问一次依然超长"),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await chat_worker.generate_reply(sent2["assistant_message_id"], 1)
    msg2 = await db_session.get(StudyMessage, sent2["assistant_message_id"])
    await db_session.refresh(msg2)
    assert double_calls == 2
    assert msg2.status == "failed"
    assert msg2.coach["error_detail"]["code"] == "LLM_CONTEXT_TOO_LONG"


@pytest.mark.asyncio
async def test_d6_react_followup_context_overflow_shrinks_tool_outputs(monkeypatch, db_session, test_workspace):
    _wire_study_chat(monkeypatch, db_session, max_context=12000)
    sess = await chat_api.create(chat_api.StartSession(mode="flash"), db_session, test_workspace)

    async def fake_search_bank(session, ctx, args):
        return {
            "ok": True,
            "query": args.query,
            "matches": [{"short_code": f"Q-{i}", "excerpt": "VERY_LONG_OBSERVATION " * 35} for i in range(5)],
        }

    monkeypatch.setattr(
        agent_tools,
        "READ_ONLY_TOOL_SPECS",
        tuple(replace(s, handler=fake_search_bank) if s.name == "search_bank" else s for s in agent_tools.READ_ONLY_TOOL_SPECS),
    )
    calls: list[dict] = []

    def react_handler(req: httpx.Request) -> httpx.Response:
        payload = json.loads(req.content)
        calls.append(payload)
        idx = len(calls)
        if idx == 1:
            sse = (
                'data: {"id":"d6-r1","model":"deepseek-chat","choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"tc1","type":"function","function":{"name":"search_bank","arguments":"{\\"query\\":\\"pgvector\\"}"}}]}}]}\n\n'
                'data: {"id":"d6-r1","model":"deepseek-chat","choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":120,"completion_tokens":20,"total_tokens":140}}\n\n'
                "data: [DONE]\n\n"
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)
        if idx == 2:
            # Ensure tool observation came from a read_only call, trigger D6 shrink!
            return httpx.Response(
                400,
                json={"error": {"code": "context_length_exceeded", "message": "too many tokens in messages"}},
            )
        sse = (
            'data: {"id":"d6-r3","model":"deepseek-chat","choices":[{"index":0,"delta":{"content":"ReAct recovered after compacting tool output."}}]}\n\n'
            'data: {"id":"d6-r3","model":"deepseek-chat","choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":220,"completion_tokens":18,"total_tokens":238}}\n\n'
            "data: [DONE]\n\n"
        ).encode("utf-8")
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    install_model_transport(monkeypatch, httpx.MockTransport(react_handler))
    sent = await chat_api.send(
        sess["id"],
        chat_api.NewMessage(request_id="d6-react-1", content="帮我从题库检索 pgvector 索引细节"),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await chat_worker.generate_reply(sent["assistant_message_id"], 1)
    msg = await db_session.get(StudyMessage, sent["assistant_message_id"])
    await db_session.refresh(msg)
    assert msg.status == "completed"
    assert "ReAct recovered after compacting tool output" in msg.content
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_current_question_supersedes_old_fact_and_llm_cursor_cannot_stall_epoch(monkeypatch, db_session, test_workspace):
    from app.ai.memory.short_term import compact_session_memory_epoch, fit_c2_messages

    _wire_study_chat(monkeypatch, db_session)
    turns = [
        {"id": 1, "speaker": "user", "text": "必须使用 Redis 做状态缓存。"},
        {"id": 2, "speaker": "assistant", "text": "明白。"},
    ]
    question = "从现在起不再考虑 Redis，改用 PostgreSQL 状态表。"
    pinned, _ = extract_pinned_facts_from_turns(turns)
    msgs = fit_c2_messages(
        {"turns": turns, "pinned_facts": pinned, "materials": []},
        question,
        "system\n\n<session_memory>mem</session_memory>",
        4096,
        token_counter=lambda m, **_: sum(len(json.dumps(x, ensure_ascii=False)) for x in m) // 2,
        inst_tokens=20,
        tools_tokens=0,
        tail="Question:",
    )
    user_payload = msgs[-1]["content"]
    assert "必须使用 redis" not in user_payload.lower()
    assert "postgresql" in user_payload.lower() or "pg" in user_payload.lower()

    hallucinated = RollingSummary(
        covered_until_message_id=999999,
        covered_turn_count=10,
        topics_covered=["epochs"],
        user_mastery_and_gaps=["tested"],
        open_questions=[],
        commitments_and_constraints=[],
        summary_prose="decided pg",
    )
    install_model_transport(
        monkeypatch,
        httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "choices": [{"finish_reason": "stop", "message": {"content": hallucinated.model_dump_json()}}],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 15, "total_tokens": 35},
                },
            )
        ),
    )

    chunk = [{"id": 11 + i, "speaker": "user" if i % 2 == 0 else "assistant", "text": f"turn {i}"} for i in range(12)]
    cfg = {"provider": "deepseek", "base_url": "https://api.deepseek.com", "model": "deepseek-chat", "api_key": "sk-c2"}
    _facts, summary, tel = await compact_session_memory_epoch(
        chunk,
        context={},
        adapter=AgentAdapter(),
        llm_config=cfg,
        billing_scope=BillingScope(test_workspace.id, "c2:cursor-clamp"),
    )
    assert summary is not None
    assert summary["covered_until_message_id"] == 16
    assert tel["covered_until_message_id"] == 16

