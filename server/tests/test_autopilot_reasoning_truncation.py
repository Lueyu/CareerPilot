"""Regression test for failed autopilot DB trace finalization."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.domains.project import jobs as project_jobs
from app.models import Trace


@pytest.mark.asyncio
async def test_record_span_sets_finished_at_and_duration_on_failed_autopilot_trace(db_session, test_workspace):
    """When autopilot transitions to BLOCKED/PAUSED_BUDGET, record_span must populate trace.finished_at & duration_ms."""
    started = datetime.now(timezone.utc) - timedelta(seconds=12)
    trace = Trace(
        short_code="TR-AUTOPILOT-FAIL",
        workspace_id=test_workspace.id,
        kind="project_autopilot",
        title="理解项目：InterviewBuddy",
        status="RUNNING",
        duration_ms=0,
        started_at=started,
    )
    db_session.add(trace)
    await db_session.flush()

    run = SimpleNamespace(
        id=2,
        status="PAUSED_BUDGET",
        error="本次分析的累计源码读取预算不足，已保存成功读取；提高预算后可继续",
        result_meta={"trace_id": trace.id},
    )
    step = SimpleNamespace(
        id=313,
        step_key="read:1386700734f034561fab7e43",
        stage="read_source",
        attempt_count=1,
        input_hash="h",
        usage={"known": False},
        request_meta={"elapsed_ms": 0},
        error_category="BUDGET_EXHAUSTED",
    )

    await project_jobs.record_span(db_session, run, step, "ERROR")
    await db_session.flush()

    assert trace.status == "FAILED"
    assert trace.fail_reason == run.error
    assert trace.finished_at is not None
    assert trace.duration_ms >= 10000
