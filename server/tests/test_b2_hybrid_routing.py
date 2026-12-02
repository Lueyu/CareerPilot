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

from acceptance.routing_b2_eval import BLIND_CASES, run_b2_routing_benchmark
from app.api.v1 import study_chat as api
from app.models.study_chat import StudyMessage
from app.models.trace import DecisionRecord
from app.services import intent_router as router_mod
from app.services import study_chat as worker
from app.services.intent_router import (
    SHARED_SPEC_PATH,
    _SEMANTIC_PROTOTYPES,
    FlashIntentClassification,
    load_shared_intent_spec,
    parse_prompt_shared,
    route_hybrid_intent,
)
from app.services.llm import LLMCallResult
from app.services.private_model_billing import BillingScope, BudgetPolicyError

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_SHARED_SPEC_PATH = REPO_ROOT / "web" / "src" / "interview" / "chat" / "intent_routing_v1.json"
BENCHMARK_PATH = REPO_ROOT / "docs" / "benchmarks" / "routing-b2-hybrid-20261202.json"


def test_b2_frontend_and_backend_shared_intent_spec_byte_parity_and_contracts():
    assert WEB_SHARED_SPEC_PATH.is_file()
    web_bytes = WEB_SHARED_SPEC_PATH.read_bytes().replace(b"\r\n", b"\n")
    srv_bytes = SHARED_SPEC_PATH.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(web_bytes).hexdigest() == hashlib.sha256(srv_bytes).hexdigest()

    spec, _ = load_shared_intent_spec()
    assert len(spec["contract_cases"]) >= 21
    for case in spec["contract_cases"]:
        parsed = parse_prompt_shared(case["input"])
        assert parsed["role"] == case["expected_role"], f"{case['id']} role mismatch"
        assert parsed["intent"] == case["expected_intent"], f"{case['id']} intent mismatch"
        assert parsed["action"] == case["expected_action"], f"{case['id']} action mismatch"


@pytest.mark.asyncio
async def test_b2_three_tier_router_billing_scope_and_role_override_safety(monkeypatch):
    # Tier 1: 0ms deterministic rule + CJK/ASCII boundary without spaces
    t1 = await route_hybrid_intent("粘贴一份阿里P6岗位JD帮我对标", selected_role="coach")
    assert t1.tier_used == "deterministic_rule"
    assert (t1.role, t1.action, t1.panel_intent, t1.confidence) == ("resume", "jd", "jd", 1.0)

    # Technical tradeoff questions MUST NOT trigger clarification gate
    tech_q = await route_hybrid_intent("写操作时不知道是先更新数据库还是先删缓存？", selected_role="coach")
    assert tech_q.needs_clarification is False
    assert (tech_q.role, tech_q.action, tech_q.panel_intent) == ("coach", "explain", None)

    # Active workflow turn MUST NOT trigger clarification gate even on hesitant phrasing
    wf_q = await route_hybrid_intent(
        "我有点纠结该先组卷考试还是先导入面经",
        selected_role="interviewer",
        workflow_active=True,
    )
    assert wf_q.needs_clarification is False
    assert wf_q.matched_rule_id == "active_workflow"

    # Tier 2a: Live Flash structured classifier verifies BillingScope + unpinned `selected_role="coach"`
    captured_kwargs: dict = {}

    async def _fake_complete_structured(self, messages, schema, **kwargs):
        captured_kwargs.update(kwargs)
        return SimpleNamespace(
            ok=True,
            parsed=FlashIntentClassification(
                role="resume",
                action="project",
                panel_intent=None,
                confidence=0.89,
                is_ambiguous=False,
                rationale="User wants to polish project engineering story for interviews.",
            ),
            raw_text="{}",
            usage={"total_tokens": 90},
        )

    monkeypatch.setattr(router_mod.AgentAdapter, "complete_structured", _fake_complete_structured)
    t2_flash = await route_hybrid_intent(
        "我写了一个异步任务调度器，想在二面讲出彩一点",
        selected_role="coach",
        workspace_id=42,
        flash_llm_config={
            "provider": "openai",
            "model": "gpt-4o-mini",
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-test",
        },
    )
    assert t2_flash.tier_used == "flash_classifier"
    assert (t2_flash.role, t2_flash.action) == ("resume", "project")
    assert isinstance(captured_kwargs.get("billing_scope"), BillingScope)
    assert captured_kwargs["billing_scope"].workspace_id == 42
    assert captured_kwargs.get("prompt_bundle") == "study_chat.intent_router"
    assert "total_timeout" not in captured_kwargs or captured_kwargs["total_timeout"] is None

    # F6 Recovery Quarantine must propagate fail-closed (never swallowed)
    async def _quarantined_structured(self, messages, schema, **kwargs):
        raise BudgetPolicyError("RECOVERY_QUARANTINED", phase="admission")

    monkeypatch.setattr(router_mod.AgentAdapter, "complete_structured", _quarantined_structured)
    with pytest.raises(BudgetPolicyError) as exc_info:
        await route_hybrid_intent(
            "我写了一个异步任务调度器，想在二面讲出彩一点",
            workspace_id=42,
            flash_llm_config={
                "provider": "openai",
                "model": "gpt-4o-mini",
                "base_url": "https://api.example.com/v1",
                "api_key": "sk-test",
            },
        )
    assert exc_info.value.code == "RECOVERY_QUARANTINED"

    # Tier 2b: Calibrated semantic prototype fallback on unseen colloquial paraphrase (no exact boost words needed)
    t2_proto = await route_hybrid_intent("换一种入门新手也能立刻听明白的浅显方式讲一下", selected_role="coach")
    assert t2_proto.tier_used == "semantic_prototype"
    assert (t2_proto.role, t2_proto.action) == ("coach", "simplify")

    # Tier 3: Pronoun-only underspecified utterance triggers Clarification Gate
    t3 = await route_hybrid_intent("帮我弄一下刚才那个。")
    assert t3.tier_used == "clarification_gate"
    assert t3.needs_clarification is True
    assert len(t3.clarification_options) >= 2


@pytest.mark.asyncio
async def test_b2_study_chat_production_flash_wiring_read_only_load_and_observatory_schema(
    monkeypatch, db_session, test_workspace
):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, "SessionLocal", factory)
    import app.db as app_db

    monkeypatch.setattr(app_db, "SessionLocal", factory)

    flash_calls: list[dict] = []
    captured_sys: list[str] = []

    async def _fake_get_llm_config():
        return {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-live-wire-test",
        }

    monkeypatch.setattr(worker, "get_llm_config", _fake_get_llm_config)

    class ProductionWiredAdapter:
        active = True

        async def _effective(self):
            return await _fake_get_llm_config()

        async def _effective_for_workspace(self, workspace_id: int):
            return await _fake_get_llm_config()

        async def complete_structured(self, messages, schema, **kwargs):
            flash_calls.append(kwargs)
            return SimpleNamespace(
                ok=True,
                parsed=FlashIntentClassification(
                    role="resume",
                    action="project",
                    panel_intent=None,
                    confidence=0.91,
                    is_ambiguous=False,
                    rationale="Colloquial request to package scheduler work for round-2 interview.",
                ),
                raw_text="{}",
                usage={"total_tokens": 64},
            )

        async def complete(self, messages, *, on_content=None, **kwargs):
            sys_txt = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
            captured_sys.append(sys_txt)
            reply_txt = "我们可以按 STAR 结构提炼异步调度器的租约围栏与幂等重放贡献。"
            if on_content:
                await on_content(reply_txt)
            return LLMCallResult(ok=True, content=reply_txt, finish_reason="stop", usage={"total_tokens": 120})

    monkeypatch.setattr(worker, "AgentAdapter", ProductionWiredAdapter)
    monkeypatch.setattr(router_mod, "AgentAdapter", ProductionWiredAdapter)

    sid = (await api.create(api.StartSession(topic="混合路由全链路测试"), db_session, test_workspace))["id"]
    sent = await api.send(
        sid,
        api.NewMessage(
            request_id="b2-flash-wire-1",
            content="我写了一个异步任务调度引擎，想在二面讲出彩一点",
            agent_role="coach",
        ),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    mid = sent["assistant_message_id"]

    # Verify `_load_turn` is 100% read-only (does NOT insert DecisionRecord or commit)
    probe_coach: dict = {}
    probe_trace: dict = {"calls": [], "latency": {}}
    loaded = await worker._load_turn(db_session, mid, 1, probe_coach, probe_trace)
    assert loaded is not None
    pre_rec = await db_session.scalar(
        select(DecisionRecord).where(DecisionRecord.short_code == f"RT-{mid}-1")
    )
    assert pre_rec is None

    # Full `generate_reply` executes Tier 2a Flash classifier with BillingScope + isolated DecisionRecord
    await worker.generate_reply(mid, 1)

    assert len(flash_calls) == 1
    assert isinstance(flash_calls[0].get("billing_scope"), BillingScope)
    assert flash_calls[0]["billing_scope"].workspace_id == test_workspace.id

    msg = await db_session.scalar(
        select(StudyMessage).where(StudyMessage.id == mid).execution_options(populate_existing=True)
    )
    assert msg is not None and msg.status == "completed"
    trace = (msg.coach or {}).get("trace") or {}
    hr_trace = trace.get("hybrid_router")
    assert hr_trace is not None
    assert hr_trace["tier_used"] == "flash_classifier"
    assert hr_trace["role"] == "resume"
    assert hr_trace["action"] == "project"
    assert trace.get("agent_role") == "resume"
    assert "Behave as a resume adviser" in captured_sys[0]

    rec = await db_session.scalar(
        select(DecisionRecord).where(DecisionRecord.id == hr_trace["decision_record_id"])
    )
    assert rec is not None and rec.workspace_id == test_workspace.id
    assert rec.chosen == "resume:project"
    # Verify Observatory.tsx schema compatibility (`evidence_refs: string[]`, `alternatives: {text, why}[]`)
    assert isinstance(rec.evidence_refs, list) and len(rec.evidence_refs) >= 3
    assert all(isinstance(item, str) for item in rec.evidence_refs)
    assert isinstance(rec.alternatives, list)
    assert all(isinstance(a, dict) and "text" in a and "why" in a for a in rec.alternatives)


@pytest.mark.asyncio
async def test_b2_routing_benchmark_zero_leakage_and_matches_frozen_report():
    spec, _ = load_shared_intent_spec()
    contract_texts = {c["input"].strip().lower() for c in spec["contract_cases"]}
    proto_texts = {
        p.strip().lower()
        for _r, _a, _pi, phrases in _SEMANTIC_PROTOTYPES
        for p in phrases
    }

    for case in BLIND_CASES:
        norm = case["text"].strip().lower()
        assert norm not in contract_texts, f"Leakage: {case['id']} duplicates contract_cases"
        assert norm not in proto_texts, f"Leakage: {case['id']} duplicates _SEMANTIC_PROTOTYPES"

    report = await run_b2_routing_benchmark()
    ov = report["overall_metrics"]
    lt = report["colloquial_long_tail_metrics"]

    assert ov["hybrid_3tier"]["macro_f1"] >= 0.90
    assert ov["macro_f1_gain"] >= 0.35
    assert lt["macro_f1_gain"] >= 0.50
    assert report["technical_negative_specificity"] == 1.0
    assert report["clarification_gate_recall"] >= 0.83

    assert BENCHMARK_PATH.is_file()
    frozen = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    assert frozen["shared_spec_sha256"] == report["shared_spec_sha256"]
    assert frozen["overall_metrics"] == report["overall_metrics"]
