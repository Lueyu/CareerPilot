"""Red->Green regression test for PostgreSQL JSONB/TEXT NUL/surrogate crash in interview curation (fp=71c1684d68c45ca0)."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.domains.bank import autonomous_curation as curation
from app.domains.project.ephemeral_scanner import extract_text_from_upload_bytes
from app.models.background_task import BackgroundTask
from app.models.curation_trace import CurationDecisionTrace
from app.models.question import Question


@pytest.mark.asyncio
async def test_extract_text_strips_nul_bytes_and_surrogates():
    """extract_text_from_upload_bytes must strip NUL (\\x00) bytes from uploaded text/document payloads."""
    raw_file = (
        "1. 在 RAG 系统中\x00如何设计混合检索与重排\x00以降低 P95 延迟？\n"
        "答：使用 BM25\x00 + 向量 RRF 融合并做分层缓存。\n"
    ).encode("utf-8")

    extracted, _, _ = extract_text_from_upload_bytes("minimax_notes.txt", raw_file)
    assert "\x00" not in extracted


@pytest.mark.asyncio
async def test_curation_sanitizes_nul_bytes_and_surrogates_before_pg_insert(db_session, test_workspace):
    """Uploaded bytes or text with NUL (\\x00) / lone UTF-16 surrogates must never crash PostgreSQL JSONB inserts."""
    raw_file = (
        "1. 在 RAG 系统中\x00如何设计混合检索与重排\x00以降低 P95 延迟？\n"
        "答：使用 BM25\x00 + 向量 RRF 融合并做分层缓存。\n"
        "2. Agent 工具调用失败时如何做有界重试与幂等保护？\n"
    ).encode("utf-8")

    pasted_with_surrogate = "3. 如何设计 LLM 评测集\ud800并防止测试集泄漏？\n"

    ws_id = test_workspace.id
    res = await curation.enqueue_interview_note_import_task(
        db_session,
        test_workspace,
        pasted_text=pasted_with_surrogate,
        files_mem=[("minimax_notes.txt", raw_file)],
        source_kind="upload",
        company="Minimax\x00",
        role="AI Agent\x00工程师",
    )
    task_id = res["id"]
    await curation.await_curation_task(task_id, timeout=15.0)

    db_session.expire_all()
    task = await db_session.get(BackgroundTask, task_id)
    assert task is not None
    assert task.status == BackgroundTask.STATUS_COMPLETED, f"Expected completed, got {task.status}: {task.error_detail}"

    traces = (
        await db_session.scalars(
            select(CurationDecisionTrace).where(
                CurationDecisionTrace.workspace_id == ws_id,
                CurationDecisionTrace.task_id == task_id,
            )
        )
    ).all()
    assert len(traces) >= 2
    for tr in traces:
        assert "\x00" not in (tr.rationale or "")
        assert "\x00" not in str(tr.raw_question_json or "")

    admitted_ids = [tr.admitted_question_id for tr in traces if tr.admitted_question_id is not None]
    assert admitted_ids, "Expected at least one admitted question"
    q = await db_session.get(Question, admitted_ids[0])
    assert q is not None
    assert "\x00" not in (q.title or "")
    assert "\x00" not in (q.answer_html or "")


@pytest.mark.asyncio
async def test_curation_error_detail_never_leaks_raw_sql(db_session, test_workspace, monkeypatch):
    """Unexpected DB/internal errors during curation must never leak raw SQL statements into error_detail."""
    async def _boom(*args, **kwargs):
        raise RuntimeError(
            "(sqlalchemy.dialects.postgresql.asyncpg.Error) unsupported Unicode escape sequence\n"
            "[SQL: INSERT INTO curation_decision_traces (workspace_id, task_id) VALUES ($1, $2)]"
        )

    monkeypatch.setattr(curation, "evaluate_question_for_curation", _boom)

    res = await curation.enqueue_interview_note_import_task(
        db_session,
        test_workspace,
        pasted_text="1. 如何在高并发 RAG 系统中设计多级缓存与索引更新？",
        source_kind="text",
        company="Minimax",
    )
    task_id = res["id"]
    await curation.await_curation_task(task_id, timeout=15.0)

    db_session.expire_all()
    task = await db_session.get(BackgroundTask, task_id)
    assert task is not None
    assert task.status == BackgroundTask.STATUS_FAILED
    msg = str((task.error_detail or {}).get("message") or "")
    assert "[SQL:" not in msg
    assert "INSERT INTO" not in msg
    assert "sqlalchemy" not in msg.lower()
