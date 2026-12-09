"""Red->Green regression tests for assessment_scoring Trace stuck in RUNNING on failed/cancelled runs (fp=dd670c9a83b6e6b8)."""
from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_assessment_reliability import prepared

from app.ai.eval.rubric_contract import AssessmentJudgeError
from app.domains.assessment import jobs, worker
from app.models import Trace


@pytest.mark.asyncio
async def test_reconcile_finalizes_trace_when_scoring_fails_terminally(db_session, test_workspace, monkeypatch):
    """Terminal step failure (e.g. PROVIDER_REJECTED) must finalize Trace instead of leaving it RUNNING forever."""
    exam, run, _ = await prepared(db_session, test_workspace, monkeypatch, count=1)
    run_id, exam_id = run.id, exam.id
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)

    claim = await jobs.claim_step(db_session, "fail-worker")
    assert claim is not None
    await jobs.fail_step(
        db_session,
        claim,
        AssessmentJudgeError("PROVIDER_REJECTED", "本题模型请求未得到有效评分响应，原答及已成功题目保留"),
    )
    await db_session.commit()

    await worker.reconcile(factory)

    db_session.expire_all()
    refreshed_run = await db_session.get(type(run), run_id)
    refreshed_exam = await db_session.get(type(exam), exam_id)
    trace = await db_session.get(Trace, refreshed_run.trace_id)
    assert refreshed_run.status == "FAILED"
    assert refreshed_exam.status == "SCORING_FAILED"
    assert trace is not None
    assert trace.status == "FAILED"
    assert trace.finished_at is not None
    assert trace.fail_reason == "本题模型请求未得到有效评分响应，原答及已成功题目保留"


@pytest.mark.asyncio
async def test_reconcile_finalizes_trace_when_scoring_cancelled(db_session, test_workspace, monkeypatch):
    """Aborted exam cancelling active scoring run must also finalize its Trace out of RUNNING."""
    exam, run, _ = await prepared(db_session, test_workspace, monkeypatch, count=1)
    run_id = run.id
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    exam.status = "ABORTED"
    await db_session.commit()

    await worker.reconcile(factory)

    db_session.expire_all()
    refreshed_run = await db_session.get(type(run), run_id)
    trace = await db_session.get(Trace, refreshed_run.trace_id)
    assert refreshed_run.status == "CANCELLED"
    assert trace is not None
    assert trace.status == "FAILED"
    assert trace.finished_at is not None
