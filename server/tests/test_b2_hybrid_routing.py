"""Wave 3 B2 Tests: Shared Frontend/Backend Intent Contract, 3-Tier Hybrid Router & DecisionRecord."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from acceptance.routing_b2_eval import run_b2_routing_benchmark
from app.api.v1 import study_chat as api
from app.models.study_chat import StudyMessage
from app.models.trace import DecisionRecord
from app.services import study_chat as worker
from app.services.intent_router import (
    SHARED_SPEC_PATH,
    FlashIntentClassification,
    load_shared_intent_spec,
    parse_prompt_shared,
    route_hybrid_intent,
)
from app.services.llm import LLMCallResult

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_SHARED_SPEC_PATH = REPO_ROOT / "web" / "src" / "interview" / "chat" / "intent_routing_v1.json"
BENCHMARK_PATH = REPO_ROOT / "docs" / "benchmarks" / "routing-b2-hybrid-20261202.json"


def test_b2_frontend_and_backend_shared_intent_spec_byte_parity_and_contracts():
    assert WEB_SHARED_SPEC_PATH.is_file()
    web_bytes = WEB_SHARED_SPEC_PATH.read_bytes().replace(b"\r\n", b"\n")
    srv_bytes = SHARED_SPEC_PATH.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(web_bytes).hexdigest() == hashlib.sha256(srv_bytes).hexdigest()

    spec, _ = load_shared_intent_spec()
    for case in spec["contract_cases"]:
        parsed = parse_prompt_shared(case["input"])
        assert parsed["role"] == case["expected_role"], f"{case['id']} role mismatch"
        assert parsed["intent"] == case["expected_intent"], f"{case['id']} intent mismatch"
        assert parsed["action"] == case["expected_action"], f"{case['id']} action mismatch"


@pytest.mark.asyncio
async def test_b2_three_tier_router_flash_classifier_and_clarification_gate(monkeypatch):
    # Tier 1: 0ms deterministic rule
    t1 = await route_hybrid_intent("帮我组一套 RAG 正式考试试卷")
    assert t1.tier_used == "deterministic_rule"
    assert (t1.role, t1.panel_intent, t1.confidence) == ("exam", "exam", 1.0)
    assert t1.needs_clarification is False

    # Tier 2a: Live Flash structured classifier when configured
    async def _fake_complete_structured(self, messages, schema, **kwargs):
        return SimpleNamespace(
            ok=True,
            parsed=FlashIntentClassification(
                role="resume",
                action="project",
                panel_intent=None,
                confidence=0.89,
                is_ambiguous=False,
                rationale="User wants to polish project architecture story.",
            ),
            raw_text="{}",
            usage={"total_tokens": 90},
        )

    from app.services import intent_router as router_mod

    monkeypatch.setattr(router_mod.AgentAdapter, "complete_structured", _fake_complete_structured)
    t2_flash = await route_hybrid_intent(
        "我写了一个异步任务调度器，想在二面讲出彩一点",
        flash_llm_config={"provider": "openai", "model": "gpt-4o-mini", "base_url": "https://api.example.com/v1", "api_key": "sk-test"},
    )
    assert t2_flash.tier_used == "flash_classifier"
    assert (t2_flash.role, t2_flash.action) == ("resume", "project")
    assert t2_flash.confidence == 0.89

    # Tier 2b: Offline semantic prototype fallback on colloquial long-tail
    t2_proto = await route_hybrid_intent("还是云里雾里的，换个零基础小白能秒懂的讲法")
    assert t2_proto.tier_used == "semantic_prototype"
    assert (t2_proto.role, t2_proto.action) == ("coach", "simplify")

    # Tier 3: Low-confidence clarification gate
    t3 = await route_hybrid_intent("帮我弄一下刚才那个。")
    assert t3.tier_used == "clarification_gate"
    assert t3.needs_clarification is True
    assert len(t3.clarification_options) >= 2


@pytest.mark.asyncio
async def test_b2_study_chat_persists_decision_record_and_clarification_prompt(
    monkeypatch, db_session, test_workspace
):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    async def fake_cfg():
        return {"provider": "openai", "api_key": "sk-test", "base_url": "https://api.example.com/v1", "model": "gpt-4o"}

    monkeypatch.setattr(worker, "get_llm_config", fake_cfg)
    captured_sys: list[str] = []

    class ClarifyAdapter:
        async def complete(self, messages, *, on_content=None, **kwargs):
            captured_sys.append(messages[0]["content"])
            reply_txt = "请问你是希望针对刚才的话题做概念精讲、作答挑刺点评，还是进入多轮追问模拟面试？"
            if on_content:
                await on_content(reply_txt)
            return LLMCallResult(ok=True, content=reply_txt, finish_reason="stop", usage={"total_tokens": 120})

    monkeypatch.setattr(worker, "AgentAdapter", ClarifyAdapter)
    sid = (await api.create(api.StartSession(topic="混合路由测试"), db_session, test_workspace))["id"]
    sent = await api.send(
        sid,
        api.NewMessage(request_id="b2-clarify-1", content="帮我弄一下刚才那个。"),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    mid = sent["assistant_message_id"]
    await worker.generate_reply(mid, 1)

    msg = await db_session.scalar(select(StudyMessage).where(StudyMessage.id == mid))
    assert msg is not None and msg.status == "completed"
    hr_trace = ((msg.coach or {}).get("trace") or {}).get("hybrid_router")
    assert hr_trace is not None
    assert hr_trace["tier_used"] == "clarification_gate"
    assert hr_trace["needs_clarification"] is True
    assert hr_trace["decision_record_id"] is not None
    assert "Low-Confidence Intent Clarification Gate" in captured_sys[0]

    rec = await db_session.scalar(
        select(DecisionRecord).where(DecisionRecord.id == hr_trace["decision_record_id"])
    )
    assert rec is not None and rec.workspace_id == test_workspace.id


@pytest.mark.asyncio
async def test_b2_routing_f1_gain_benchmark_matches_frozen_report():
    report = await run_b2_routing_benchmark()
    ov = report["overall_metrics"]
    lt = report["colloquial_long_tail_metrics"]

    assert ov["hybrid_3tier"]["macro_f1"] >= 0.95
    assert ov["macro_f1_gain"] >= 0.35
    assert lt["macro_f1_gain"] >= 0.60
    assert report["clarification_gate_recall"] == 1.0

    assert BENCHMARK_PATH.is_file()
    frozen = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    assert frozen["shared_spec_sha256"] == report["shared_spec_sha256"]
    assert frozen["overall_metrics"] == report["overall_metrics"]
