from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import pytest

from app.entrypoints.workers import project_worker as worker
from app.domains.assessment import jobs as assessment_jobs
from app.domains.assessment import worker as assessment_worker
from app.domains.study import notes as study_notes
from app.domains.project import scheduler as project_scheduler


@pytest.mark.asyncio
async def test_continuous_grading_and_notes_leave_a_turn_for_project_work(monkeypatch, db_session):
    session = AsyncMock()
    session.get.return_value = None
    session.execute.side_effect = db_session.execute
    session.get_bind = Mock(return_value=db_session.get_bind())

    @asynccontextmanager
    async def sessions():
        yield session

    serviced = []

    async def grade(*args):
        serviced.append("grade")
        if len(serviced) > 3:
            pytest.fail("worker kept servicing an earlier queue")

    async def note(*args):
        serviced.append("note")
        return True

    class EndOfRound(Exception):
        pass

    async def project(*args):
        serviced.append("project")
        raise EndOfRound

    monkeypatch.setattr(worker, "worker_heartbeat", AsyncMock())
    monkeypatch.setattr(project_scheduler, "tick", AsyncMock())
    monkeypatch.setattr(worker, "reconcile", AsyncMock())
    monkeypatch.setattr(assessment_worker, "reconcile", AsyncMock())
    monkeypatch.setattr(assessment_worker, "sweep_outbox", AsyncMock())
    monkeypatch.setattr(assessment_jobs, "claim_step", AsyncMock(return_value=object()))
    monkeypatch.setattr(worker.jobs, "claim_step", AsyncMock(return_value=object()))
    monkeypatch.setattr(assessment_worker, "execute_claim", grade)
    monkeypatch.setattr(study_notes, "process_next_note_job", note)
    monkeypatch.setattr(worker, "execute_claim", project)
    with pytest.raises(EndOfRound):
        await worker.serve(factory=sessions)
    assert serviced == ["grade", "note", "project"]
