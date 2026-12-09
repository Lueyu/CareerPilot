"""Batch 1A verification suite: multi-model registry, 11 builtin skills, 3-layer progressive context, pressure route/tools, and direct memory CRUD."""
from __future__ import annotations

from datetime import date, timedelta
import httpx
from fastapi import FastAPI
import pytest
from sqlalchemy import delete, select, text

from app.ai.harness.context import assemble_progressive_context
from app.ai.harness.routing import clear_route_decision_cache, parse_prompt_shared, route_hybrid_intent
from app.ai.harness.tools import AgentToolContext, get_agent_tool_registry
from app.ai.llm.adapter.config_store import (
    get_llm_registry,
    normalize_llm_registry_payload,
    resolve_effective_llm_config,
    save_llm_registry,
)
from app.ai.llm.presets import model_capabilities_for, serialize_presets
from app.api.deps import get_workspace, require_auth
from app.api.v1 import memory as memory_api
from app.api.v1.model_registry import router as model_registry_router
from app.db import get_session
from app.domains.study.builtin_skills import (
    SKILL_SPECS,
    build_skill_directive,
    get_skill_spec,
    serialize_skill_catalog,
)
from app.models import AppSetting, Project, StudySession
from app.platform.auth.local_credentials import AuthenticatedPrincipal
from app.platform.auth.secret_storage import open_setting


def test_model_capabilities_and_legacy_registry_migration():
    assert model_capabilities_for("gemini-2.5-pro") == {"vision": True, "native_pdf": True, "reasoning": True}
    assert model_capabilities_for("gemini-2.5-flash") == {"vision": True, "native_pdf": True, "reasoning": False}
    assert model_capabilities_for("gpt-4.1") == {"vision": True, "native_pdf": True, "reasoning": False}
    assert model_capabilities_for("gpt-4.1-mini") == {"vision": True, "native_pdf": True, "reasoning": False}
    assert model_capabilities_for("gpt-4o") == {"vision": True, "native_pdf": True, "reasoning": False}
    assert model_capabilities_for("claude-sonnet-4") == {"vision": True, "native_pdf": True, "reasoning": True}
    assert model_capabilities_for("claude-3-7-sonnet") == {"vision": True, "native_pdf": True, "reasoning": True}
    assert model_capabilities_for("deepseek-chat") == {"vision": False, "native_pdf": False, "reasoning": False}
    assert model_capabilities_for("deepseek-reasoner") == {"vision": False, "native_pdf": False, "reasoning": True}
    assert model_capabilities_for("gemini::gemini-2.5-pro")["native_pdf"] is True

    presets = serialize_presets()
    assert [p["id"] for p in presets] == ["deepseek", "openai", "anthropic", "qwen", "zhipu", "gemini", "custom"]

    legacy = {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "api_key": "sk-legacy-synthetic",
    }
    reg = normalize_llm_registry_payload(legacy)
    assert reg["version"] == 2
    assert reg["default_model_id"] == "deepseek::deepseek-chat"
    assert reg["fast_model_id"] is None
    assert len(reg["providers"]) == 1
    assert reg["providers"][0]["api_key"] == "sk-legacy-synthetic"
    assert reg["providers"][0]["models"][0]["capabilities"] == {"vision": False, "native_pdf": False, "reasoning": False}


@pytest.mark.asyncio
async def test_model_registry_encrypted_persistence_routing_and_api(
    db_session, test_workspace, secrets_key, synthetic_model_dns
):
    await db_session.execute(delete(AppSetting).where(AppSetting.key.in_(["llm", "llm_registry"])))
    await db_session.commit()

    secret_gemini = "synthetic-gemini-key-9876"
    secret_ds = "synthetic-deepseek-key-4321"
    saved = await save_llm_registry(
        {
            "version": 2,
            "default_model_id": "gemini::gemini-2.5-pro",
            "fast_model_id": "deepseek::deepseek-chat",
            "providers": [
                {
                    "id": "gemini",
                    "provider": "gemini",
                    "name": "Google Gemini",
                    "base_url": "https://gemini.example/v1",
                    "api_key": secret_gemini,
                    "models": [
                        {"model": "gemini-2.5-pro", "enabled": True},
                        {"model": "gemini-2.5-flash", "enabled": True},
                    ],
                },
                {
                    "id": "deepseek",
                    "provider": "deepseek",
                    "name": "DeepSeek",
                    "base_url": "https://deepseek.example/v1",
                    "api_key": secret_ds,
                    "models": [{"model": "deepseek-chat", "enabled": True}],
                },
            ],
        },
        session=db_session,
    )
    assert saved["default_model_id"] == "gemini::gemini-2.5-pro"
    assert saved["fast_model_id"] == "deepseek::deepseek-chat"

    raw_reg = await db_session.scalar(text("SELECT value::text FROM app_settings WHERE key='llm_registry'"))
    raw_legacy = await db_session.scalar(text("SELECT value::text FROM app_settings WHERE key='llm'"))
    assert raw_reg and secret_gemini not in raw_reg and secret_ds not in raw_reg
    assert raw_legacy and secret_gemini not in raw_legacy

    legacy_row = await db_session.get(AppSetting, "llm")
    opened_legacy = open_setting("llm", legacy_row.value)
    assert opened_legacy["model"] == "gemini-2.5-pro"
    assert opened_legacy["api_key"] == secret_gemini

    primary = await resolve_effective_llm_config(slot="primary", session=db_session)
    fast = await resolve_effective_llm_config(slot="fast", session=db_session)
    override = await resolve_effective_llm_config(override_model_id="gemini::gemini-2.5-flash", session=db_session)
    assert primary["model"] == "gemini-2.5-pro" and primary["vision"] is True and primary["reasoning"] is True
    assert fast["model"] == "deepseek-chat" and fast["vision"] is False
    assert override["model"] == "gemini-2.5-flash" and override["native_pdf"] is True

    # Exercise FastAPI router endpoints end-to-end
    app = FastAPI()
    app.include_router(model_registry_router, prefix="/api/v1")

    async def _override_session():
        yield db_session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_workspace] = lambda: test_workspace
    app.dependency_overrides[require_auth] = lambda: AuthenticatedPrincipal(
        credential_id="test-owner", generation="1", kind="OWNER", workspace_id=None
    )

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1") as client:
        res_get = await client.get("/settings/models")
        assert res_get.status_code == 200
        body = res_get.json()
        assert secret_gemini not in res_get.text and secret_ds not in res_get.text
        assert body["default_model_id"] == "gemini::gemini-2.5-pro"
        assert len(body["models"]) == 3
        assert all(p["has_key"] is True and "api_key" not in p for p in body["providers"])

        # SSRF / loopback URL must be rejected by validate_model_url
        res_ssrf = await client.put(
            "/settings/models/providers/bad",
            json={
                "provider": "custom",
                "base_url": "http://127.0.0.1:8080/v1",
                "api_key": "synthetic-key",
                "models": [{"model": "foo", "enabled": True}],
            },
        )
        assert res_ssrf.status_code in (400, 403, 422)

        # Upsert new provider (OpenAI) and switch routing
        res_put = await client.put(
            "/settings/models/providers/openai",
            json={
                "provider": "openai",
                "name": "OpenAI",
                "base_url": "https://openai.example/v1",
                "api_key": "synthetic-openai-key-5555",
                "models": [{"model": "gpt-4.1", "enabled": True}],
            },
        )
        assert res_put.status_code == 200, res_put.text
        assert "synthetic-openai-key-5555" not in res_put.text

        res_route = await client.put(
            "/settings/models/routing",
            json={"default_model_id": "openai::gpt-4.1", "fast_model_id": "gemini::gemini-2.5-flash"},
        )
        assert res_route.status_code == 200
        assert res_route.json()["default_model_id"] == "openai::gpt-4.1"
        assert res_route.json()["fast_model_id"] == "gemini::gemini-2.5-flash"

        res_del = await client.delete("/settings/models/providers/deepseek")
        assert res_del.status_code == 200
        assert all(p["id"] != "deepseek" for p in res_del.json()["providers"])

    reloaded = await get_llm_registry(session=db_session)
    assert reloaded["default_model_id"] == "openai::gpt-4.1"

    await db_session.execute(delete(AppSetting).where(AppSetting.key.in_(["llm", "llm_registry"])))
    await db_session.commit()


def test_eleven_builtin_skills_and_grill_directive():
    expected_ids = ["mock", "grill", "exam", "sysdesign", "star", "feynman", "postmortem", "drill", "plan", "profile", "jd"]
    assert [s.id for s in SKILL_SPECS] == expected_ids

    catalog_zh = serialize_skill_catalog("zh-CN")
    catalog_en = serialize_skill_catalog("en")
    assert len(catalog_zh) == 11 and len(catalog_en) == 11
    assert get_skill_spec("/grill") is not None
    assert get_skill_spec("exam").params[0].key == "count"

    grill_zh = build_skill_directive("grill", {"focus": "project", "intensity": "hardcore"}, locale="zh-CN")
    assert "决策树" in grill_zh and "1–2" in grill_zh and "严禁过早说教" in grill_zh and "防守盲区卡" in grill_zh
    grill_en = build_skill_directive("grill", {"focus": "architecture"}, locale="en")
    assert "1-2 Sharp Probes" in grill_en and "Defense Blindspot Card" in grill_en

    sysdesign = build_skill_directive("sysdesign", locale="zh-CN")
    assert "Phase 1" in sysdesign and "Phase 4" in sysdesign
    star = build_skill_directive("star", locale="zh-CN")
    assert "30 秒" in star and "2 分钟" in star
    feynman = build_skill_directive("feynman", locale="zh-CN")
    assert "角色反转" in feynman
    postmortem = build_skill_directive("postmortem", locale="zh-CN")
    assert "WorkingFocus" in postmortem


def test_three_layer_progressive_context_gating_and_kv_prefix_stability():
    core = [
        {"mtype": "Identity", "content": "候选人目标岗位为高级 AI Agent 工程师"},
        {"mtype": "StandingRule", "content": "所有回答必须结论前置，给出工程权衡与可验证指标"},
    ]
    plan_payload = {"deadline": "2027-01-15", "today": ["完成 2 题 RAG 检索专项练习", "复测混合召回"], "weekly_attainment": "3/5"}
    gap_payload = {"top_gaps": [{"domain": "eval", "gap": 1.4}, {"domain": "rag", "gap": 0.9}]}
    dossier_payload = {"project": "InterviewBuddy", "summary": "FastAPI + pgvector + ReAct Agent 架构"}
    jd_payload = {"title": "高级 Agent 工程师", "requirements": ["精通 RAG 与 Tool Use"]}
    memories = [
        {"id": 1, "mtype": "LearningPreference", "tier": "long_term", "content": "偏好先给直觉再给数学公式", "score": 0.88},
        {"id": 2, "mtype": "KnowledgeGapSignal", "tier": "long_term", "content": "RRF k 参数敏感度理解偏弱", "score": 0.79},
        {"id": 3, "mtype": "Preference", "tier": "long_term", "content": "喜欢对比 PostgreSQL 与 Milvus", "score": 0.65},
        {"id": 4, "mtype": "EpisodicNote", "tier": "long_term", "content": "第四条高分记忆应被 top-3 截断", "score": 0.63},
        {"id": 5, "mtype": "EpisodicNote", "tier": "long_term", "content": "低相关性记忆不应注入", "score": 0.41},
    ]

    # 1. Single-question conceptual turn -> skips study_plan & unrelated project_dossier, caps memories to top-3 >= 0.62
    r_single = assemble_progressive_context(
        base_system_prompt="You are InterviewBuddy coach.",
        core_memories=core,
        route_role="coach",
        route_action="why",
        explicit_attachments=[{"kind": "question", "ref_id": "q:42", "label": "当前题目", "content": "为什么 RRF 常用 k=60?"}],
        semantic_memories=memories,
        study_plan_snapshot=plan_payload,
        competency_gap_summary=gap_payload,
        project_dossier=dossier_payload,
        target_jd=jd_payload,
    )
    skipped_kinds = {s["kind"]: s for s in r_single.snapshot["skipped_blocks"]}
    assert "study_plan" in skipped_kinds and skipped_kinds["study_plan"]["saved_tokens"] > 0
    assert "project_dossier" in skipped_kinds and skipped_kinds["project_dossier"]["saved_tokens"] > 0
    assert "study_plan_snapshot" not in {b["kind"] for b in r_single.snapshot["layer1_injected"]}
    assert "project_dossier" not in {b["kind"] for b in r_single.snapshot["layer1_injected"]}
    injected_mems = [b for b in r_single.snapshot["layer1_injected"] if b["kind"] == "semantic_memory"]
    assert len(injected_mems) == 3 and all(m["score"] >= 0.62 for m in injected_mems)
    assert any(b["kind"] == "explicit_context" for b in r_single.snapshot["layer1_injected"])

    # 2. Planning turn -> injects study_plan_snapshot + competency_gap_summary, while keeping IDENTICAL Layer 0 prefix_sha256!
    r_plan = assemble_progressive_context(
        base_system_prompt="You are InterviewBuddy coach.",
        core_memories=core,
        route_role="coach",
        route_action="explain",
        active_skill="plan",
        panel_intent="plan",
        study_plan_snapshot=plan_payload,
        competency_gap_summary=gap_payload,
        project_dossier=dossier_payload,
    )
    assert r_plan.prefix_sha256 == r_single.prefix_sha256
    assert r_plan.prefix_cache_tokens == r_single.prefix_cache_tokens
    plan_injected = {b["kind"] for b in r_plan.snapshot["layer1_injected"]}
    assert {"study_plan_snapshot", "competency_gap_summary"} <= plan_injected

    # 3. Mock/Grill turn -> injects project_dossier + target_jd + pressure_directive, STILL skipping daily study calendar!
    r_grill = assemble_progressive_context(
        base_system_prompt="You are InterviewBuddy coach.",
        core_memories=core,
        route_role="interviewer",
        route_action="interview",
        active_skill="grill",
        study_plan_snapshot=plan_payload,
        project_dossier=dossier_payload,
        target_jd=jd_payload,
        pressure_directive="高压追问模式：每轮追问 1-2 个边界故障点。",
    )
    assert r_grill.prefix_sha256 == r_single.prefix_sha256
    grill_injected = {b["kind"] for b in r_grill.snapshot["layer1_injected"]}
    assert {"project_dossier", "target_jd", "pressure_directive"} <= grill_injected
    assert any(s["kind"] == "study_plan" and s["saved_tokens"] > 0 for s in r_grill.snapshot["skipped_blocks"])

    # 4. Core identity budget strictly enforced <= 300 tokens
    huge_core = [{"mtype": "StandingRule", "content": f"规则编号 {i}：保持高质量结构化输出与严谨量化验证。" * 8} for i in range(20)]
    r_capped = assemble_progressive_context(base_system_prompt="Base", core_memories=huge_core)
    core_blk = next(b for b in r_capped.snapshot["layer0_blocks"] if b["kind"] == "core_identity_rules")
    assert core_blk["tokens"] <= 300


@pytest.mark.asyncio
async def test_pressure_deterministic_routing_and_v5_coach_tools(db_session, test_workspace):
    from app.domains.study.builtin_skills import match_pressure_control_intent

    m_open = match_pressure_control_intent("调整面试官压力挡位")
    assert m_open is not None and m_open["open_widget"] is True and m_open["requested_mode"] is None
    assert m_open["rule_id"] == "v5_pressure_control"

    m_stress = match_pressure_control_intent("把面试官压力调成高压模式")
    assert m_stress is not None and m_stress["requested_mode"] == "stress"

    m_en = match_pressure_control_intent("adjust interviewer pressure mode")
    assert m_en is not None and m_en["open_widget"] is True
    assert match_pressure_control_intent("请解释一下 Raft 共识算法") is None

    registry = get_agent_tool_registry(include_proposal_tools=True)
    expected_tools = {
        "get_study_plan_status",
        "get_competency_gaps",
        "get_project_dossier",
        "adjust_interviewer_pressure",
        "upsert_study_plan",
        "manage_target_jd",
    }
    assert expected_tools <= set(registry.keys())

    study_sess = StudySession(workspace_id=test_workspace.id, title="Pressure Test", context={})
    proj = Project(
        workspace_id=test_workspace.id,
        name="InterviewBuddy",
        repo_url="https://github.com/example/interviewbuddy",
        owner="example",
        repo="interviewbuddy",
        meta={"description": "AI Interview Coach"},
    )
    db_session.add_all([study_sess, proj])
    await db_session.flush()
    ctx = AgentToolContext(workspace_id=test_workspace.id, session_id=study_sess.id)

    # 1. adjust_interviewer_pressure
    p_spec = registry["adjust_interviewer_pressure"]
    p_out = await p_spec.handler(db_session, ctx, p_spec.args_model.model_validate({"mode": "stress", "allow_interrupt": True}))
    assert p_out["status"] == "ok" and p_out["ui_widget"] == "pressure_control"
    assert p_out["mode"] == "stress" and p_out["allow_interrupt"] is True
    assert study_sess.context["interviewer_pressure"] == {"mode": "stress", "allow_interrupt": True}

    # 2. upsert_study_plan + get_study_plan_status
    target_day = (date.today() + timedelta(days=30)).isoformat()
    u_spec = registry["upsert_study_plan"]
    u_out = await u_spec.handler(
        db_session, ctx, u_spec.args_model.model_validate({"deadline": target_day, "daily_minutes": 90, "focus_domains": ["rag", "eval"]})
    )
    assert u_out["status"] == "ok" and u_out["deadline"] == target_day and u_out["daily_minutes"] == 90

    s_spec = registry["get_study_plan_status"]
    s_out = await s_spec.handler(db_session, ctx, s_spec.args_model.model_validate({"include_upcoming_days": 5}))
    assert s_out["status"] == "ok" and s_out["deadline"] == target_day and s_out["focus_domains"] == ["rag", "eval"]

    # 3. manage_target_jd + get_competency_gaps + get_project_dossier
    jd_spec = registry["manage_target_jd"]
    jd_out = await jd_spec.handler(
        db_session, ctx, jd_spec.args_model.model_validate({"action": "synthesize", "role": "AI Agent 工程师", "level": "P6"})
    )
    assert jd_out["status"] == "ok" and jd_out["source_type"] == "ai_synthesized"

    gap_spec = registry["get_competency_gaps"]
    gap_out = await gap_spec.handler(db_session, ctx, gap_spec.args_model.model_validate({"limit": 4}))
    assert gap_out["status"] == "ok" and gap_out["total_domains"] >= 1

    dos_spec = registry["get_project_dossier"]
    dos_out = await dos_spec.handler(db_session, ctx, dos_spec.args_model.model_validate({"query": "InterviewBuddy"}))
    assert dos_out["status"] == "ok" and dos_out["count"] == 1 and dos_out["dossiers"][0]["name"] == "InterviewBuddy"


@pytest.mark.asyncio
async def test_direct_memory_crud_post_patch_and_delete(db_session, test_workspace):
    # Direct POST /memory -> immediate ACTIVE with source="USER" for both core and long_term
    created_lt = await memory_api.create_memory(
        memory_api.CreateMemoryReq(mtype="Preference", content="技术讲解优先使用系统时序图与量化对比", tier="long_term"),
        ws=test_workspace,
        session=db_session,
    )
    lt_item = created_lt["item"]
    assert lt_item["status"] == "ACTIVE" and lt_item["source"] == "USER" and lt_item["tier"] == "long_term"

    created_wf = await memory_api.create_memory(
        memory_api.CreateMemoryReq(mtype="WorkingFocus", content="本周集中准备字节二面系统设计", tier="short_term", ttl_days=14),
        ws=test_workspace,
        session=db_session,
    )
    wf_item = created_wf["item"]
    assert wf_item["status"] == "ACTIVE" and wf_item["tier"] == "short_term"

    # PATCH /memory/{id}: toggle tier long_term -> core AND change mtype
    patched_meta = await memory_api.patch_memory(
        lt_item["id"],
        memory_api.PatchMemoryReq(mtype="StandingRule", tier="core"),
        ws=test_workspace,
        session=db_session,
    )
    assert patched_meta["item"]["mtype"] == "StandingRule" and patched_meta["item"]["tier"] == "core"

    # PATCH /memory/{id}: inline edit content + toggle core -> long_term
    patched_content = await memory_api.patch_memory(
        lt_item["id"],
        memory_api.PatchMemoryReq(content="目标冲刺 P6 Agent 架构岗，优先练高并发检索题", mtype="CareerGoal", tier="long_term"),
        ws=test_workspace,
        session=db_session,
    )
    edited = patched_content["item"]
    assert edited["status"] == "ACTIVE" and edited["mtype"] == "CareerGoal" and edited["tier"] == "long_term"
    assert patched_content["superseded"] == lt_item["id"]

    # DELETE /memory/{id} cleanly dismisses BOTH short-term WorkingFocus and long-term items
    del_wf = await memory_api.delete_memory(wf_item["id"], ws=test_workspace, session=db_session)
    del_lt = await memory_api.delete_memory(edited["id"], ws=test_workspace, session=db_session)
    assert del_wf["status"] == "DISMISSED" and del_wf["mtype"] == "WorkingFocus"
    assert del_lt["status"] == "DISMISSED" and del_lt["tier"] == "long_term"

    listed = await memory_api.list_memory(ws=test_workspace, session=db_session)
    remaining_ids = {i["id"] for i in listed["items"]}
    assert wf_item["id"] not in remaining_ids and edited["id"] not in remaining_ids
