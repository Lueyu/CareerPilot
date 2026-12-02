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
