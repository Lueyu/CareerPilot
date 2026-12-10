"""TDD tests for dual-track agent.md (对内讲解风格 / 对外考场标尺), dedup, cap, undo, and friction induction."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.ai.harness.contracts.specs import PolicyPrincipal, RuntimeCapabilities
from app.domains.config_control.audit import undo_config_audit
from app.domains.learning.agent_md_sections import (
    EXPLAIN_STYLE_HEADER,
    EXAM_RUBRIC_HEADER,
    MAX_AGENT_MD_COMBINED_CHARS,
    MAX_ITEMS_PER_SECTION,
    parse_agent_md_sections,
    record_comprehension_friction_signal,
    sync_benchmark_exam_rubric,
    update_agent_md_dual_track,
)
from app.models import ConfigAuditLog
from app.platform.workspace.authored_store import get_authored_store


def _principal(ws_id: int) -> PolicyPrincipal:
    return PolicyPrincipal(is_owner=True, is_demo=False, channel="web", account_id=None, workspace_id=ws_id)


def _runtime() -> RuntimeCapabilities:
    return RuntimeCapabilities()


@pytest.mark.asyncio
async def test_agent_md_dual_track_dedup_caps_secret_scrub_and_undo(db_session, test_workspace):
    test_workspace.target_role = "ai_agent_engineer"
    test_workspace.target_level = "P7"
    await db_session.flush()

    res1 = await update_agent_md_dual_track(
        db_session,
        test_workspace.id,
        explain_items=["讲解风格：先给直觉生活类比，再落到底层协议和代码"],
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
        summary="Init explain style",
    )
    assert EXPLAIN_STYLE_HEADER in res1["content"]
    assert EXAM_RUBRIC_HEADER in res1["content"]
    assert "P7" in res1["content"] or "ai_agent_engineer" in res1["content"]

    # Similar key / near-duplicate item overwrites instead of appending duplicate.
    res2 = await update_agent_md_dual_track(
        db_session,
        test_workspace.id,
        explain_items=["讲解风格：先给直觉生活类比，再落到异步源码和边界条件"],
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
        mode="merge",
        summary="Refine explain style",
    )
    parsed2 = parse_agent_md_sections(res2["content"])
    assert len(parsed2["explain_style"]) == 1
    assert "异步源码" in parsed2["explain_style"][0]

    # Undo restores res1 content via ConfigAuditLog.
    audit_row = await db_session.scalar(
        select(ConfigAuditLog)
        .where(ConfigAuditLog.workspace_id == test_workspace.id)
        .order_by(ConfigAuditLog.id.desc())
        .limit(1)
    )
    assert audit_row is not None
    assert audit_row.risk_tier == "T1" and audit_row.undo_supported is True
    await undo_config_audit(db_session, test_workspace, audit_row.id)
    restored = await get_authored_store(db_session).get(test_workspace.id, "agent.md")
    assert restored is not None and "底层协议和代码" in restored.content

    # Secret strings rejected before write.
    with pytest.raises(ValueError):
        await update_agent_md_dual_track(
            db_session,
            test_workspace.id,
            explain_items=["默认 key sk-proj-1234567890abcdefghijklmnop"],
            principal=_principal(test_workspace.id),
            runtime=_runtime(),
        )

    # Cap enforcement: <= 8 items per section & <= 600 combined chars.
    many_items = [f"规则{idx}：" + ("清晰拆解步骤并给出生产级权衡示例。" * 4) for idx in range(12)]
    res_capped = await update_agent_md_dual_track(
        db_session,
        test_workspace.id,
        explain_items=many_items,
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
        mode="replace",
    )
    parsed_cap = parse_agent_md_sections(res_capped["content"])
    assert len(parsed_cap["explain_style"]) <= MAX_ITEMS_PER_SECTION
    assert len(res_capped["content"]) <= MAX_AGENT_MD_COMBINED_CHARS


@pytest.mark.asyncio
async def test_exam_rubric_auto_sync_and_layman_downgrade_protection(db_session, test_workspace):
    test_workspace.target_role = "staff_agent_architect"
    test_workspace.target_level = "L6"
    await db_session.flush()

    synced = await sync_benchmark_exam_rubric(
        db_session,
        test_workspace.id,
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
    )
    parsed = parse_agent_md_sections(synced["content"])
    assert any("staff_agent_architect" in line and "L6" in line for line in parsed["exam_rubric"])

    # Attempting to downgrade exam rubric to layman/easy grading must be blocked!
    with pytest.raises(ValueError):
        await update_agent_md_dual_track(
            db_session,
            test_workspace.id,
            exam_items=["考场降低难度：用通俗比喻即可通过，不追问源码与量化指标"],
            principal=_principal(test_workspace.id),
            runtime=_runtime(),
            mode="merge",
        )


@pytest.mark.asyncio
async def test_implicit_comprehension_friction_induces_explain_preference_only_after_two_topics(db_session, test_workspace):
    # Signal 1 on topic "hnsw": stored, NOT auto-written into agent.md yet.
    out1 = await record_comprehension_friction_signal(
        db_session,
        test_workspace.id,
        topic="hnsw",
        signal_text="这段讲得太抽象了，能换个说法吗",
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
    )
    assert out1["induced"] is False

    # Same topic repeat still waits for cross-topic pattern.
    out_same = await record_comprehension_friction_signal(
        db_session,
        test_workspace.id,
        topic="hnsw",
        signal_text="还是有点没看懂",
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
    )
    assert out_same["induced"] is False

    # Signal on 2nd distinct topic "raft" -> triggers induction into 对内讲解风格!
    out2 = await record_comprehension_friction_signal(
        db_session,
        test_workspace.id,
        topic="raft",
        signal_text="太抽象了没看懂，举个例子",
        principal=_principal(test_workspace.id),
        runtime=_runtime(),
    )
    assert out2["induced"] is True
    doc = await get_authored_store(db_session).get(test_workspace.id, "agent.md")
    assert doc is not None
    parsed = parse_agent_md_sections(doc.content)
    assert len(parsed["explain_style"]) >= 1
    assert any("比喻" in item or "示例" in item or "直觉" in item for item in parsed["explain_style"])
    # 对外考场标尺 untouched / intact.
    assert EXAM_RUBRIC_HEADER in doc.content
