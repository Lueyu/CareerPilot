"""统一后台 Worker 心跳上报、优雅排空（drain）与项目分析对账（reconcile）。"""
from __future__ import annotations

import asyncio
from contextlib import suppress
from contextvars import ContextVar
import os
import sys

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.models import Project, ProjectAnalysis, WorkerHeartbeat
from app.ai.telemetry.http_middleware import get_logger
from app.ai.telemetry.tracing import emit_event
from app.domains.project.candidates import invalidate_changed_sources
from app.domains.project.report_i18n import report_message
from app.entrypoints.workers.project_worker.dispatchers import affected_paths
from app.platform.i18n.generation import saved_language
from app.platform.runtime.recovery_control import require_normal

_CURRENT_STOP_EVENT: ContextVar[asyncio.Event | None] = ContextVar('_project_stop_event', default=None)

def _pkg():
    return sys.modules[__package__]

async def reconcile(factory=None):
    pw = _pkg()
    if factory is None:
        factory = pw.SessionLocal
    jobs = pw.jobs
    analysis = pw.analysis
    async with factory() as session:
        await pw.require_normal(session)
        ids = (await session.scalars(select(ProjectAnalysis.id).where(ProjectAnalysis.status.in_(jobs.ACTIVE),
            ProjectAnalysis.pipeline_version != 'legacy').order_by(ProjectAnalysis.id))).all()
    for run_id in ids:
        async with factory() as session:
            from sqlalchemy import text
            await session.execute(text('SELECT pg_advisory_xact_lock(20261117, 0)'))
            run = await session.scalar(select(ProjectAnalysis).where(ProjectAnalysis.id == run_id).with_for_update())
            if not run or run.status not in jobs.ACTIVE: continue
            project = await session.get(Project, run.project_id)
            if not project or project.archived_at:
                run.status = 'CANCELLED'; await session.commit(); continue
            context, artifacts = await pw.context_for(session, run, project)
            try: pw.assert_compatible(run, artifacts)
            except analysis.StageError as exc:
                run.status = 'BLOCKED'; run.error = str(exc)
                run.result_meta = {**(run.result_meta or {}), 'error_category': exc.category}
                await session.commit(); continue
            resolved=artifacts.get('resolve')
            if resolved:
                observed = resolved.get('target_sha')
                if observed and not run.target_sha and project.generation == run.generation:
                    project.last_seen_sha = observed
                run.target_sha=observed;project.branch=resolved.get('branch',project.branch)
            if 'manifest' in artifacts and not (run.result_meta or {}).get('memory_sources_checked'):
                await invalidate_changed_sources(session,project,
                    affected_paths(artifacts['manifest'],context.get('baseline') or {}),run.target_sha)
                run.result_meta={**(run.result_meta or {}),'memory_sources_checked':True}
            if 'impact' in artifacts and not (run.result_meta or {}).get('memory_impact_checked'):
                impact=artifacts['impact']
                affected=None if impact.get('unknown_dependencies') else set(impact.get('affected_paths',[]))
                await invalidate_changed_sources(session,project,affected,run.target_sha)
                run.result_meta={**(run.result_meta or {}),'memory_impact_checked':True}
            published=artifacts.get('report')
            if published and run.report_published_at is None:
                run.source_revision=published.get('source_revision',run.target_sha)
                run.snapshot=published.get('snapshot');run.report=published.get('report')
                run.coverage_status=published.get('coverage_status','PARTIAL')
                run.report_status='VALID' if run.coverage_status=='COMPLETE' else 'PARTIAL'
                run.report_published_at=jobs.utcnow()
                if run.report_status=='VALID' and project.generation==run.generation:
                    project.latest_valid_analysis_id=run.id
                    if not project.last_seen_sha:project.last_seen_sha=run.source_revision
                    if not (run.result_meta or {}).get('memory_sources_checked'):
                        await invalidate_changed_sources(session,project,None,run.source_revision)
                    await emit_event(session,run.workspace_id,'project.report.saved',{'coverage':'COMPLETE'},'project_analysis',run.id)
                elif run.report_status=='PARTIAL':
                    run.status='BLOCKED'
                    run.error=report_message('coverage.partial_saved', saved_language(context.get('generation_language')))
            if 'candidates' in artifacts and run.report_status == 'VALID' and run.status in jobs.ACTIVE:
                await pw.publish_candidates(session, run, artifacts['candidates'].get('candidates', []))
                run.status='COMPLETED';run.finished_at=jobs.utcnow();run.updated_at=jobs.utcnow()
                from app.models import Trace
                from app.ai.telemetry.tracing import finish_trace
                trace_id=(run.result_meta or {}).get('trace_id')
                trace=await session.get(Trace,trace_id) if trace_id else None
                if trace:await finish_trace(session,trace,'SUCCESS')
                await emit_event(session,run.workspace_id,'project.analysis.completed',{'memory_status':'PENDING_REVIEW'},'project_analysis',run.id)
            if run.status in jobs.ACTIVE:
                try:await jobs.ensure_steps(session,run,analysis.plan_steps(context,artifacts))
                except analysis.StageError as exc:
                    run.status='PAUSED_BUDGET' if exc.category=='BUDGET_EXHAUSTED' else 'BLOCKED'
                    run.error=str(exc)[:600]
            await session.commit()
            if run.status=='COMPLETED' and project.pending_update:
                # Scheduler checks latest head once, coalescing all intervening commits.
                project.next_check_at=jobs.utcnow()
                await session.commit()


async def worker_heartbeat(factory, worker_id, step_id=None, *, presence_only=False):
    jobs = _pkg().jobs
    async with factory() as session:
        deployment=os.environ.get('INTERVIEWBUDDY_DEPLOYMENT') or os.environ.get('CAREERPILOT_DEPLOYMENT') or 'default'
        from app.ai.telemetry.alerts.config import AlertConfig
        AlertConfig(deployment=deployment)
        stmt=insert(WorkerHeartbeat).values(worker_id=worker_id,pid=os.getpid(),last_seen_at=jobs.utcnow(),
            current_step_id=step_id,role='project_worker',deployment=deployment)
        updates={'last_seen_at':jobs.utcnow(),'role':'project_worker','deployment':deployment}
        if not presence_only:updates['current_step_id']=step_id
        await session.execute(stmt.on_conflict_do_update(index_elements=['worker_id'],set_=updates))
        await session.commit()


async def worker_presence(factory, worker_id, heartbeat_seconds, stop_event: asyncio.Event | None = None):
    """Combined-worker metadata only, independent of scoring/project leases."""
    from app.platform.runtime.failure_signals import FailureCode, record_failure
    pw = _pkg()
    while not (stop_event is not None and stop_event.is_set()):
        await _sleep_or_stop(heartbeat_seconds, stop_event)
        if stop_event is not None and stop_event.is_set():
            return
        try:
            async with asyncio.timeout(max(1, heartbeat_seconds)):
                await pw.worker_heartbeat(factory, worker_id, presence_only=True)
        except Exception:
            record_failure(FailureCode.WORKER_BEAT)

async def _sleep_or_stop(seconds: float, stop_event: asyncio.Event | None) -> None:
    if seconds <= 0:
        return
    if stop_event is None:
        await asyncio.sleep(seconds)
        return
    if stop_event.is_set():
        return
    with suppress(TimeoutError):
        await asyncio.wait_for(stop_event.wait(), timeout=seconds)


async def _run_drainable(
    coro,
    stop_event: asyncio.Event | None,
    drain_timeout_seconds: float,
    force_cancel_event: asyncio.Event | None = None,
):
    from app.domains.assessment import worker as assessment_worker

    proj_token = _CURRENT_STOP_EVENT.set(stop_event)
    assess_token = assessment_worker._CURRENT_STOP_EVENT.set(stop_event)
    try:
        if stop_event is None:
            return await coro
        task = asyncio.create_task(coro)
        stop_waiter = asyncio.create_task(stop_event.wait())
        try:
            done, _ = await asyncio.wait({task, stop_waiter}, return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            raise
        finally:
            if not stop_waiter.done():
                stop_waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await stop_waiter
        if task in done:
            return await task

        # Shutdown requested while step is in flight: drain cleanly up to drain_timeout_seconds,
        # unless a second signal triggers immediate cancellation.
        get_logger('interviewbuddy.project_worker').info(
            'worker.drain.waiting',
            drain_timeout_seconds=drain_timeout_seconds,
        )
        wait_targets: set[asyncio.Task] = {task}
        force_waiter = asyncio.create_task(force_cancel_event.wait()) if force_cancel_event is not None else None
        if force_waiter is not None:
            wait_targets.add(force_waiter)
        try:
            if drain_timeout_seconds > 0:
                await asyncio.wait(wait_targets, timeout=drain_timeout_seconds, return_when=asyncio.FIRST_COMPLETED)
        finally:
            if force_waiter is not None and not force_waiter.done():
                force_waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await force_waiter
        if task.done():
            return await task
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return None
    finally:
        _CURRENT_STOP_EVENT.reset(proj_token)
        assessment_worker._CURRENT_STOP_EVENT.reset(assess_token)

