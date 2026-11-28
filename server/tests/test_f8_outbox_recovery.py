"""Retained corrupt producers must not hide a valid already-paid result."""
from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import ScoringStep
from app.services import assessment_jobs as jobs
from app.services import assessment_worker as worker
from app.services.assessment_rubric import AssessmentJudgeError
from test_assessment_reliability import prepared, result_for


@pytest.mark.asyncio
@pytest.mark.parametrize('corruption', ['json', 'utf8'])
async def test_corrupt_producer_does_not_block_valid_replay(
    db_session, test_workspace, monkeypatch, tmp_path, corruption,
):
    exam, run, config = await prepared(db_session, test_workspace, monkeypatch)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, 'OUTBOX_ROOT', tmp_path)

    async def runtime(*args, **kwargs):
        return config, {}, {}

    async def no_provider(*args, **kwargs):
        pytest.fail('A valid stored result must replay without another provider call')

    monkeypatch.setattr(worker, 'runtime_config', runtime)
    monkeypatch.setattr(worker, 'evaluate', no_provider)
    original = await jobs.claim_step(db_session, 'original')
    base = worker.outbox_path(str(db_session.get_bind().url), original)
    corrupt = worker.save_outbox(base, original, result_for(original))
    corrupt.write_bytes(b'{' if corruption == 'json' else b'\xff')
    await jobs.fail_step(db_session, original, AssessmentJudgeError('OUTCOME_UNKNOWN', 'Synthetic interruption'))
    await worker.reconcile(factory)
    await jobs.resume(db_session, test_workspace, exam)
    await db_session.commit()
    producer = await jobs.claim_step(db_session, 'explicit-authorized-retry')
    valid = worker.save_outbox(base, producer, result_for(producer))
    identity = worker.outbox_identity(valid)
    step = await db_session.get(ScoringStep, producer.step_id)
    step.lease_expires_at = jobs.now()-timedelta(seconds=1)
    await db_session.commit()
    recovery = await jobs.claim_step(db_session, 'recovery-only')
    assert recovery.fencing_token > identity['fencing_token']
    await worker.execute_claim(recovery, 'recovery-only', factory)
    await db_session.refresh(step)
    assert step.status == 'SUCCEEDED', (step.status, step.error_category)
    assert any(attempt.get('outbox_identity') == identity for attempt in step.attempts)
    assert corrupt.exists() and not valid.exists()
    await db_session.refresh(run)
    assert run.id == recovery.run_id


@pytest.mark.asyncio
async def test_only_corrupt_unknown_result_never_grants_a_new_call(db_session, test_workspace, monkeypatch, tmp_path):
    _, _, config = await prepared(db_session, test_workspace, monkeypatch)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, 'OUTBOX_ROOT', tmp_path)

    async def runtime(*args, **kwargs):
        return config, {}, {}

    async def no_provider(*args, **kwargs):
        pytest.fail('An unknown corrupt result cannot authorize another provider call')

    monkeypatch.setattr(worker, 'runtime_config', runtime)
    monkeypatch.setattr(worker, 'evaluate', no_provider)
    original = await jobs.claim_step(db_session, 'original')
    base = worker.outbox_path(str(db_session.get_bind().url), original)
    corrupt = worker.save_outbox(base, original, result_for(original))
    corrupt.write_text('{', encoding='utf-8')
    step = await db_session.get(ScoringStep, original.step_id)
    step.lease_expires_at = jobs.now()-timedelta(seconds=1)
    await db_session.commit()
    recovery = await jobs.claim_step(db_session, 'recovery-only')
    await worker.execute_claim(recovery, 'recovery-only', factory)
    await db_session.refresh(step)
    assert step.status == 'FAILED' and step.error_category == 'OUTCOME_UNKNOWN'
    assert corrupt.exists()
