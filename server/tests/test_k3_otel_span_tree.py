"""Wave 4 K3 tests: OpenTelemetry GenAI Semantic Conventions, parent_span_id Span Tree & OTLP export."""
from __future__ import annotations

import re

import httpx
import pytest

from app.main import app
from app.models import DecisionRecord, TraceSpan, Workspace
from app.services.tracing import (
    add_span,
    build_span_tree,
    export_trace_otlp,
    finish_trace,
    serialize_span_node,
    start_trace,
    summarize_trace_cache,
)

pytestmark = pytest.mark.usefixtures("enrolled_default_owner")


@pytest.mark.asyncio
async def test_k3_otel_span_tree_hierarchy_otlp_and_observatory_endpoints(
    db_session, test_workspace, enrolled_default_owner
):
    tr = await start_trace(
        db_session,
        test_workspace.id,
        "study_chat",
        "K3 OTel Hierarchy Trace",
        short_code="TR-K3HIER1",
        trigger="user",
    )
    assert tr.otel_trace_id and re.fullmatch(r"[0-9a-f]{32}", tr.otel_trace_id)

    root = add_span(
        db_session,
        tr,
        "turn.study_chat",
        duration_ms=1120,
        cost_cny=0.0024,
        span_kind="INTERNAL",
        detail={"io_summary": "user question -> coaching response"},
    )
    rag = add_span(
        db_session,
        tr,
        "rag.parallel_gather",
        duration_ms=48,
        span_kind="RETRIEVAL",
        parent_span_id=root.otel_span_id,
        detail={"chunk_ids": ["chk_a1_04", "chk_a1_19"]},
    )
    llm_r2 = add_span(
        db_session,
        tr,
        "gen_ai.chat · Round 2",
        duration_ms=290,
        cost_cny=0.0006,
        span_kind="LLM",
        parent_span_id=root.otel_span_id,
        detail={
            "provider": "deepseek",
            "model": "deepseek-chat",
            "prompt_tokens": 2480,
            "completion_tokens": 180,
            "cached_tokens": 1786,
            "total_tokens": 2660,
            "cache_savings_cny": 0.0042,
            "finish_reason": "stop",
        },
    )
    tool_err = add_span(
        db_session,
        tr,
        "tool.read_file",
        duration_ms=800,
        span_kind="TOOL",
        parent_span_id=llm_r2.otel_span_id,
        status=TraceSpan.STATUS_ERROR,
        detail={"tool_name": "read_file", "tool_status": "error", "error_code": "timeout"},
    )
    healed = add_span(
        db_session,
        tr,
        "gen_ai.chat · Retry",
        duration_ms=185,
        span_kind="LLM",
        parent_span_id=root.otel_span_id,
        status=TraceSpan.STATUS_HEALED,
        detail={"provider": "deepseek", "model": "deepseek-chat", "error_code": "context_length_exceeded"},
    )
    await finish_trace(db_session, tr, "SUCCESS", duration_ms=1120, cost_cny=0.0024)

    dec = DecisionRecord(
        short_code="RT-K3DEC1",
        workspace_id=test_workspace.id,
        trace_id=tr.id,
        question="How does PG Outbox work?",
        chosen="project_coach:project",
        alternatives=[{"text": "coach:explain", "why": "not codebase grounded"}],
        evidence_refs=["tier:rule", "confidence:0.95"],
        rationale="Direct project architecture query",
    )
    db_session.add(dec)

    # Create another workspace trace to verify cross-workspace OTLP isolation
    other_ws = Workspace(slug="k3-other-ws", name="Other Workspace")
    db_session.add(other_ws)
    await db_session.flush()
    other_tr = await start_trace(db_session, other_ws.id, "study_chat", "Other Trace")
    await db_session.commit()

    headers = {
        "X-Workspace": test_workspace.slug,
        "X-API-Token": enrolled_default_owner,
    }
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        list_res = await client.get("/api/v1/observatory/traces", headers=headers)
        assert list_res.status_code == 200
        item = next(x for x in list_res.json()["items"] if x["short_code"] == "TR-K3HIER1")
        assert item["otel_trace_id"] == tr.otel_trace_id
        assert item["span_count"] == 5
        assert item["cached_tokens"] == 1786
        assert item["cache_hit_rate"] == pytest.approx(1786 / 2480, rel=1e-3)
        assert item["cache_savings_cny"] == pytest.approx(0.0042, rel=1e-5)
        assert item["healed_count"] == 1

        det_res = await client.get(f"/api/v1/observatory/traces/{tr.id}", headers=headers)
        assert det_res.status_code == 200
        det = det_res.json()
        assert det["otel_trace_id"] == tr.otel_trace_id
        assert len(det["linked_decisions"]) == 1 and det["linked_decisions"][0]["short_code"] == "RT-K3DEC1"

        spans_by_name = {s["name"]: s for s in det["spans"]}
        assert spans_by_name["turn.study_chat"]["depth"] == 0
        assert spans_by_name["turn.study_chat"]["parent_span_id"] is None
        assert spans_by_name["rag.parallel_gather"]["depth"] == 1
        assert spans_by_name["rag.parallel_gather"]["parent_span_id"] == root.otel_span_id
        assert spans_by_name["rag.parallel_gather"]["attributes"]["retrieval.chunk_ids"] == ["chk_a1_04", "chk_a1_19"]
        assert spans_by_name["gen_ai.chat · Round 2"]["attributes"]["gen_ai.system"] == "deepseek"
        assert spans_by_name["gen_ai.chat · Round 2"]["attributes"]["gen_ai.usage.cached_tokens"] == 1786
        assert spans_by_name["tool.read_file"]["depth"] == 2
        assert spans_by_name["tool.read_file"]["parent_span_id"] == llm_r2.otel_span_id
        assert spans_by_name["gen_ai.chat · Retry"]["attributes"]["careerpilot.self_healed"] is True

        otlp_res = await client.get(f"/api/v1/observatory/traces/{tr.id}/otlp", headers=headers)
        assert otlp_res.status_code == 200
        otlp = otlp_res.json()
        otlp_spans = otlp["resourceSpans"][0]["scopeSpans"][0]["spans"]
        assert len(otlp_spans) == 5
        otlp_by_name = {s["name"]: s for s in otlp_spans}
        assert otlp_by_name["tool.read_file"]["parentSpanId"] == llm_r2.otel_span_id
        assert otlp_by_name["tool.read_file"]["status"]["code"] == 2
        assert otlp_by_name["gen_ai.chat · Retry"]["status"]["message"] == "HEALED"

        denied = await client.get(f"/api/v1/observatory/traces/{other_tr.id}/otlp", headers=headers)
        assert denied.status_code == 404


@pytest.mark.asyncio
async def test_k3_project_autopilot_redacts_private_costs_and_legacy_flat_spans_work(db_session, test_workspace):
    tr = await start_trace(db_session, test_workspace.id, "project_autopilot", "Private Repo Analysis")
    s1 = add_span(
        db_session,
        tr,
        "extract · attempt 1",
        duration_ms=250,
        cost_cny=0.1234,
        detail={"provider": "anthropic", "model": "claude-sonnet", "cache_savings_cny": 0.05},
    )
    s1.otel_span_id = None
    s1.parent_span_id = None
    s1.attributes = None
    await finish_trace(db_session, tr, "SUCCESS", duration_ms=250, cost_cny=0.1234)
    await db_session.commit()

    node = serialize_span_node(s1, trace_started_at=tr.started_at, fallback_trace_id=tr.otel_trace_id, redact_cost=True)
    assert node["cost_cny"] is None
    assert "cost_cny" not in node["attributes"]
    assert "cache_savings_cny" not in node["attributes"]
    assert re.fullmatch(r"[0-9a-f]{16}", node["otel_span_id"])

    tree = build_span_tree([node])
    assert tree[0]["depth"] == 0

    summary = summarize_trace_cache([s1], redact_cost=True)
    assert summary["cache_savings_cny"] is None

    otlp = export_trace_otlp(tr, [s1])
    attr_keys = {a["key"] for a in otlp["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"]}
    assert "cost_cny" not in attr_keys
    assert "cache_savings_cny" not in attr_keys


@pytest.mark.asyncio
async def test_k3_runtime_study_chat_emits_live_span_tree_with_react_and_healed_retry(
    db_session, test_workspace, enrolled_default_owner, synthetic_model_dns, monkeypatch
):
    import json
    from dataclasses import replace
    from fastapi import BackgroundTasks
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.api.v1 import study_chat as chat_api
    from app.config import get_settings
    from app.db import get_session
    from app.models import StudyMessage
    from app.services import (
        agent_tools,
        llm as llm_service,
        private_model_billing as billing,
        study_chat as chat_worker,
    )
    from model_transport_fixtures import install_model_transport

    class _SettingsProxy:
        def __init__(self, base, **overrides):
            self._base = base
            self._overrides = overrides

        def __getattr__(self, name):
            if name in self._overrides:
                return self._overrides[name]
            return getattr(self._base, name)

    async def _cfg():
        return {
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-chat",
            "api_key": "sk-k3-live",
        }

    proxy = _SettingsProxy(
        get_settings(),
        private_llm_models=[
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
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(chat_api, "SessionLocal", factory, raising=False)
    monkeypatch.setattr(chat_worker, "SessionLocal", factory)
    monkeypatch.setattr(chat_worker, "get_settings", lambda: proxy)
    monkeypatch.setattr(chat_worker, "get_llm_config", _cfg)
    monkeypatch.setattr(llm_service, "get_settings", lambda: proxy)
    monkeypatch.setattr(billing, "get_settings", lambda: proxy)

    sess = await chat_api.create(
        chat_api.StartSession(mode="flash", title="K3 Live Runtime Trace"),
        db_session,
        test_workspace,
    )

    async def fake_search_bank(session, ctx, args):
        return {
            "ok": True,
            "query": args.query,
            "matches": [{"short_code": "Q-K3-1", "excerpt": "pgvector HNSW index parameter sweep " * 20}],
        }

    monkeypatch.setattr(
        agent_tools,
        "READ_ONLY_TOOL_SPECS",
        tuple(
            replace(s, handler=fake_search_bank) if s.name == "search_bank" else s
            for s in agent_tools.READ_ONLY_TOOL_SPECS
        ),
    )

    calls = []

    def react_and_heal_handler(req: httpx.Request) -> httpx.Response:
        calls.append(json.loads(req.content))
        idx = len(calls)
        if idx == 1:
            sse = (
                'data: {"id":"k3-r1","model":"deepseek-chat","choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"tc1","type":"function","function":{"name":"search_bank","arguments":"{\\"query\\":\\"pgvector\\"}"}}]}}]}\n\n'
                'data: {"id":"k3-r1","model":"deepseek-chat","choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":140,"completion_tokens":24,"total_tokens":164}}\n\n'
                "data: [DONE]\n\n"
            ).encode("utf-8")
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)
        if idx == 2:
            return httpx.Response(
                400,
                json={"error": {"code": "context_length_exceeded", "message": "too many tokens"}},
            )
        sse = (
            'data: {"id":"k3-r3","model":"deepseek-chat","choices":[{"index":0,"delta":{"content":"Recovered runtime response."}}]}\n\n'
            'data: {"id":"k3-r3","model":"deepseek-chat","choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":180,"completion_tokens":22,"total_tokens":202}}\n\n'
            "data: [DONE]\n\n"
        ).encode("utf-8")
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    install_model_transport(monkeypatch, httpx.MockTransport(react_and_heal_handler))

    sent = await chat_api.send(
        sess["id"],
        chat_api.NewMessage(request_id="k3-live-msg-1", content="帮我从题库检索 pgvector 索引细节"),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    await chat_worker.generate_reply(sent["assistant_message_id"], 1)

    msg = await db_session.get(StudyMessage, sent["assistant_message_id"])
    await db_session.refresh(msg)
    assert msg.status == "completed"
    assert "Recovered runtime response" in msg.content

    coach_trace = (msg.coach or {}).get("trace") or {}
    trace_db_id = coach_trace.get("trace_db_id")
    assert isinstance(trace_db_id, int)
    assert re.fullmatch(r"[0-9a-f]{32}", str(coach_trace.get("otel_trace_id") or ""))
    assert coach_trace.get("trace_short_code")
    inline_spans = coach_trace.get("spans") or []
    assert len(inline_spans) >= 5

    by_name = {s["name"]: s for s in inline_spans}
    assert "turn.study_chat" in by_name
    root_sid = by_name["turn.study_chat"]["otel_span_id"]
    assert by_name["router.hybrid"]["parent_span_id"] == root_sid
    assert by_name["router.hybrid"]["span_kind"] == "ROUTER"
    assert by_name["rag.parallel_gather"]["parent_span_id"] == root_sid
    assert by_name["rag.memory_context"]["parent_span_id"] == by_name["rag.parallel_gather"]["otel_span_id"]
    assert "tool.search_bank" in by_name
    assert by_name["tool.search_bank"]["span_kind"] == "TOOL"

    healed_spans = [s for s in inline_spans if s["status"] == TraceSpan.STATUS_HEALED]
    assert len(healed_spans) == 1
    assert healed_spans[0]["attributes"].get("careerpilot.self_healed") is True

    # Verify DecisionRecord links back to persisted runtime Trace & /observatory APIs work
    async def override_db():
        async with factory() as s:
            yield s

    monkeypatch.setitem(app.dependency_overrides, get_session, override_db)
    headers = {"X-Workspace": test_workspace.slug, "X-Api-Token": enrolled_default_owner}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        detail = await client.get(f"/api/v1/observatory/traces/{trace_db_id}", headers=headers)
        assert detail.status_code == 200, detail.text
        detail_json = detail.json()
        assert detail_json["id"] == trace_db_id
        assert detail_json["linked_decisions"], "router DecisionRecord must link to Trace"
        otlp = await client.get(f"/api/v1/observatory/traces/{trace_db_id}/otlp", headers=headers)
        assert otlp.status_code == 200
        assert len(otlp.json()["resourceSpans"][0]["scopeSpans"][0]["spans"]) == len(inline_spans)


@pytest.mark.asyncio
async def test_k3_persist_trace_links_round_3_and_context_shrink_to_llm_parents(
    db_session,
    test_workspace,
    monkeypatch,
):
    from datetime import datetime, timezone

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.models import StudyMessage, StudySession
    from app.services import study_chat as chat_worker

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(chat_worker, "SessionLocal", factory)

    sess = StudySession(
        workspace_id=test_workspace.id,
        title="K3 Round 3 Parent Mapping",
        active_mode="free",
    )
    db_session.add(sess)
    await db_session.flush()
    msg = StudyMessage(
        session_id=sess.id,
        request_id="k3-r3-parent-map",
        role="assistant",
        status="generating",
        action="ask",
        content="done",
    )
    db_session.add(msg)
    await db_session.commit()

    trace_payload = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "latency": {"total_ms": 500},
        "hybrid_router": {"route": "free", "source": "rules", "elapsed_ms": 4},
        "calls": [
            {"retry_kind": None, "outcome": "completed", "elapsed_ms": 60, "provider": "deepseek", "requested_model": "deepseek-chat"},
            {"retry_kind": "tool_followup", "outcome": "completed", "elapsed_ms": 70, "provider": "deepseek", "requested_model": "deepseek-chat"},
            {"retry_kind": "react_round_3", "outcome": "failed", "error": "context_length_exceeded", "elapsed_ms": 20, "provider": "deepseek", "requested_model": "deepseek-chat"},
            {"retry_kind": "context_shrink", "outcome": "completed", "elapsed_ms": 80, "provider": "deepseek", "requested_model": "deepseek-chat"},
        ],
        "agent_react": {
            "steps": [
                {"round": 1, "tool": "search_bank", "status": "ok", "elapsed_ms": 15},
                {"round": 2, "tool": "read_note", "status": "ok", "elapsed_ms": 15},
                {"round": 3, "tool": "search_code", "status": "ok", "elapsed_ms": 20},
            ]
        },
    }
    coach: dict = {"mode": "flash"}
    turn = {
        "row": sess,
        "message_id": msg.id,
        "attempt": 1,
        "action": "ask",
        "question": "q",
        "coach": coach,
    }
    await chat_worker._persist_study_chat_otel_trace(turn, trace_payload, status="completed")

    spans = trace_payload["spans"]
    by_name = {s["name"]: s for s in spans}
    round1_llm = by_name["gen_ai.chat · Round 1"]
    round2_llm = by_name["gen_ai.chat · tool_followup"]
    round3_healed = by_name["gen_ai.chat · context_shrink"]
    assert round3_healed["status"] == TraceSpan.STATUS_HEALED
    assert by_name["tool.search_bank"]["parent_span_id"] == round1_llm["otel_span_id"]
    assert by_name["tool.read_note"]["parent_span_id"] == round2_llm["otel_span_id"]
    assert by_name["tool.search_code"]["parent_span_id"] == round3_healed["otel_span_id"]


