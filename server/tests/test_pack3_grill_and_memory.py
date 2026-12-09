"""Pack 3 tests — Grill 2.0 (Project 3-layer AI Agent Rubric + Non-AI Isolation + Interview Exp) & Memory 2.0."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.ai.memory.long_term.budget_assembler import build_layered_memory_context
from app.ai.memory.long_term.consolidator import apply_autonomous_memory_write
from app.ai.memory.long_term.taxonomy import (
    classify_high_value_memory_group,
    detect_legacy_noise_memory,
)
from app.api.v1 import memory as memory_api
from app.api.v1 import study_chat as chat_api
from app.domains.study.grill_engine import (
    advance_grill_session_state,
    build_grill_turn_directive,
    filter_tools_for_grill,
    normalize_grill_params,
    select_grill_rubric_pack,
)
from app.models import ImportItem, ImportSession, MemoryItem


def test_grill_param_normalization_handles_frontend_and_backend_aliases():
    assert normalize_grill_params({"target": "project", "intensity": "devil"}) == {
        "target": "project",
        "intensity": "devil",
    }
    assert normalize_grill_params({"focus": "architecture", "intensity": "standard"}) == {
        "target": "design",
        "intensity": "deep",
    }
    assert normalize_grill_params({"target": "面经", "intensity": "hardcore"}) == {
        "target": "interview_exp",
        "intensity": "devil",
    }


def test_grill_rubric_pack_isolates_ai_agent_from_other_industries():
    ai_pack = select_grill_rubric_pack(target="project", target_role="AI Agent 应用开发工程师")
    assert ai_pack.id == "tech_ai_agent"
    assert [s.id for s in ai_pack.stages] == ["functional", "design", "engineering", "debrief"]
    assert "功能层" in ai_pack.rubric_zh and "设计层" in ai_pack.rubric_zh and "工程层" in ai_pack.rubric_zh
    assert "LangChain" in ai_pack.rubric_zh and "放弃了什么" in ai_pack.rubric_zh

    backend_pack = select_grill_rubric_pack(target="project", target_role="资深 Go 后端架构师")
    assert backend_pack.id == "tech_general"
    assert "LangChain" not in backend_pack.rubric_zh

    finance_pack = select_grill_rubric_pack(target="project", target_role="金融投行并购顾问", industry="finance")
    assert finance_pack.id == "non_tech_general"
    assert "AI Agent" not in finance_pack.rubric_zh and "LangChain" not in finance_pack.rubric_zh

    exp_pack = select_grill_rubric_pack(target="interview_exp", target_role="AI Agent 应用开发工程师")
    assert exp_pack.id == "interview_exp"


def test_grill_state_persists_detects_stall_visual_teach_and_exits():
    s1 = advance_grill_session_state(
        None,
        explicit_grill_invoked=True,
        skill_params={"target": "project", "intensity": "devil"},
        user_text="/grill InterviewBuddy",
        session_context={"topic": "InterviewBuddy"},
        project_id=7,
        project_name="InterviewBuddy",
        target_role="AI Agent 应用开发工程师",
    )
    assert s1["active"] is True
    assert s1["rubric_pack_id"] == "tech_ai_agent"
    assert s1["current_stage_index"] == 0
    assert s1["stalled_this_turn"] is False

    # Turn 2: user stalls -> triggers visual breakdown + code evidence + fresh re-test directive
    s2 = advance_grill_session_state(
        s1,
        explicit_grill_invoked=False,
        skill_params=None,
        user_text="我现在不知道 harness 拦截后具体做哪些事情，能帮我讲讲吗？",
        session_context={"topic": "InterviewBuddy"},
        project_id=7,
        project_name="InterviewBuddy",
        target_role="AI Agent 应用开发工程师",
    )
    assert s2["active"] is True
    assert s2["stalled_this_turn"] is True
    assert s2["stall_count"] == 1
    directive = build_grill_turn_directive(s2, has_project_evidence=True)
    assert "render_diagram" in directive and "render_code_block" in directive
    assert "memory_save" in directive

    # Turn 3: explicit stage transition -> advances to Design layer
    s3 = advance_grill_session_state(
        s2,
        explicit_grill_invoked=False,
        skill_params=None,
        user_text="懂了，进入下一层设计层吧",
        session_context={"topic": "InterviewBuddy"},
        project_id=7,
        project_name="InterviewBuddy",
        target_role="AI Agent 应用开发工程师",
    )
    assert s3["current_stage_index"] == 1

    # Turn 4: exit grill
    s4 = advance_grill_session_state(
        s3,
        explicit_grill_invoked=False,
        skill_params=None,
        user_text="退出 grill",
        session_context={"topic": "InterviewBuddy"},
    )
    assert s4["active"] is False


def test_grill_tool_whitelist_keeps_read_visual_memory_and_drops_unrelated():
    sample_tools = [
        {"type": "function", "function": {"name": "read_file_lines"}},
        {"type": "function", "function": {"name": "render_diagram"}},
        {"type": "function", "function": {"name": "memory_save"}},
        {"type": "function", "function": {"name": "advance_import_question"}},
        {"type": "function", "function": {"name": "upsert_study_plan"}},
        {"type": "function", "function": {"name": "manage_target_jd"}},
    ]
    kept = [t["function"]["name"] for t in filter_tools_for_grill(sample_tools)]
    assert kept == ["read_file_lines", "render_diagram", "memory_save", "advance_import_question"]


def test_memory_noise_detection_and_four_class_grouping():
    assert detect_legacy_noise_memory("TaskCompletion", "已记录考试完成：限时练习")[0] is True
    assert detect_legacy_noise_memory("BankReviewFeedback", "无具体题目")[0] is True
    assert detect_legacy_noise_memory(
        "ProjectUnderstanding",
        "项目「InterviewBuddy」核心亮点与指标：InterviewBuddy；Primary language: Python",
    )[0] is True
    assert detect_legacy_noise_memory(
        "ProjectDecision",
        "独立设计有界 ReAct Harness 替代 LangGraph，以换取流式 SSE 透明与 1024 token 输出保底",
    )[0] is False

    assert classify_high_value_memory_group("KnowledgeGapSignal", "缺少 LLM-as-a-Judge 消偏实践") == "capability"
    assert classify_high_value_memory_group("ProjectDecision", "选用 pgvector 混合检索替代独立向量库") == "project"
    assert classify_high_value_memory_group("CareerGoal", "目标一线大厂 AI Agent 应用开发社招") == "profile"
    assert classify_high_value_memory_group("StandingRule", "回答先给结论再给量化对比") == "focus"


@pytest.mark.asyncio
async def test_memory_cleanup_noise_and_consolidator_rejection(db_session, test_workspace):
    # Consolidator rejects low-value noise writes
    rej = await apply_autonomous_memory_write(
        db_session,
        test_workspace.id,
        mtype="Feedback",
        content="无具体题目",
        embed=False,
    )
    assert rej["status"] == "rejected"

    # Seed legacy noise + real capability memory
    m_noise1 = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="TaskCompletion",
        content="已记录考试完成：模拟考试",
        tier="long_term",
        source="SYSTEM",
        status="ACTIVE",
        freshness="CURRENT",
    )
    m_noise2 = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="BankReviewFeedback",
        content="无具体题目",
        tier="long_term",
        source="USER",
        status="ACTIVE",
        freshness="CURRENT",
    )
    m_real = MemoryItem(
        workspace_id=test_workspace.id,
        mtype="ProjectDecision",
        content="InterviewBuddy 采用自研有界 ReAct Harness 与 1024 token 保底裁剪，拒绝黑盒编排框架",
        tier="long_term",
        source="USER",
        status="ACTIVE",
        freshness="CURRENT",
    )
    db_session.add_all([m_noise1, m_noise2, m_real])
    await db_session.commit()

    # Retrieval filters out legacy noise and returns retrieval_meta
    layered = await build_layered_memory_context(
        db_session,
        test_workspace.id,
        query="InterviewBuddy ReAct Harness 裁剪",
    )
    recalled_ids = layered["recalled_ids"]
    assert m_noise1.id not in recalled_ids
    assert m_noise2.id not in recalled_ids
    assert "retrieval_meta" in layered

    # GET /memory annotates legacy_noise_count
    listed = await memory_api.list_memory(ws=test_workspace, session=db_session, principal=None)
    assert listed["legacy_noise_count"] == 2

    # POST /memory/cleanup-noise archives only noise rows, leaving real memory ACTIVE
    cleaned = await memory_api.cleanup_legacy_noise_memories(req=None, ws=test_workspace, session=db_session)
    assert cleaned["archived_count"] == 2
    assert set(cleaned["archived_ids"]) == {m_noise1.id, m_noise2.id}

    refreshed_real = await db_session.scalar(select(MemoryItem).where(MemoryItem.id == m_real.id))
    assert refreshed_real.status == "ACTIVE"


@pytest.mark.asyncio
async def test_start_session_with_import_id_preloads_interview_exp_checklist(db_session, test_workspace):
    imp = ImportSession(
        workspace_id=test_workspace.id,
        short_code="IMP-GRILL-01",
        filename="字节AI一面面经.txt",
        status="REVIEW",
        meta={"parse_mode": "text", "interview_notes": ["面试官节奏很快，持续追问打断"]},
    )
    db_session.add(imp)
    await db_session.flush()
    db_session.add_all(
        [
            ImportItem(session_id=imp.id, title="项目介绍和深挖", suggested_skill_key="agent", status="DRAFT"),
            ImportItem(session_id=imp.id, title="Agent 评测体系怎么搭建", suggested_skill_key="eval", status="DRAFT"),
        ]
    )
    await db_session.commit()

    created = await chat_api.create(
        chat_api.StartSession(title="Grill 字节面经", import_id=imp.id),
        db_session,
        test_workspace,
    )
    staging = created["context"].get("interview_import")
    assert staging is not None
    assert staging["import_id"] == imp.id
    assert len(staging["items"]) == 2
    assert staging["interview_notes"] == ["面试官节奏很快，持续追问打断"]
