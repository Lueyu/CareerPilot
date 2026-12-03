"""Independent durable project worker. Run: python -m app.project_worker."""
import argparse
import asyncio
from contextvars import ContextVar
import logging
import os
import signal
import time
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app import personal_startup as _personal_startup  # noqa: F401 (before database/worker imports)
from app.db import SessionLocal, engine
from app.generation_i18n import saved_language
from app.models import AnalysisStep, AppSetting, MemoryItem, Project, ProjectAnalysis, WorkerHeartbeat
from app.observability import (
    bind_correlation_context,
    configure_logging,
    current_correlation_id,
    current_trace_id,
    get_logger,
)
from app.services import project_autopilot_engine as analysis
from app.services import project_jobs as jobs
from app.services.project_autopilot_config import CONSENT_VERSION, model_fingerprint, runtime_config
from app.services.project_candidates import invalidate_changed_sources, publish_candidates
from app.services.project_context import project_kind
from app.services.project_memory import PROJECT_TYPES, active_project_memories
from app.services.project_report_i18n import report_message
from app.services.project_run_compatibility import assert_compatible
from app.services.recovery_control import RecoveryBlocked, require_normal
from app.services.tracing import emit_event

log=logging.getLogger('careerpilot.project_worker')

def _repair_diagnostic(step):
    """Keep all unresolved repair categories across transport failures, safely.

    Attempt bodies and arbitrary error fields are never echoed into prompts.
    A successful attempt closes the preceding repair history for this step.
    """
    if getattr(step,'status',None)=='SUCCEEDED':return None
    messages={
        'OUTPUT_TRUNCATED':'上次模型输出被截断；请保持完整结构并使用更精简的输出。',
        'INVALID_SCHEMA':'上次模型输出未通过完整 JSON 结构校验；请严格满足要求的结果结构。',
        'INVALID_CITATION':'上次模型引用未通过来源、版本、行号、依赖路径、claim_ids 或事实类型边界校验；请核对本阶段允许的来源、路径与结论关联，不将文档声明或推断提升为代码事实。',
    }
    selected=[]
    current=getattr(step,'error_category',None)
    if isinstance(current,str) and current in messages:selected.append(current)
    attempts=getattr(step,'attempts',None)
    if isinstance(attempts,(list,tuple)):
        for attempt in reversed(attempts):
            if not isinstance(attempt,dict):continue
            outcome=attempt.get('outcome')
            if outcome=='SUCCEEDED':break
            if isinstance(outcome,str) and outcome in messages and outcome not in selected:
                selected.append(outcome)
            if len(selected)==len(messages):break
    return ' '.join(messages[category] for category in selected) if selected else None


def affected_paths(manifest,baseline):
    diff=manifest.get('diff') or {}
    if not diff.get('complete'):return None
    paths={p for c in diff.get('changes',[]) for p in (c.get('path'),c.get('previous_path')) if p}
    modules=[v for k,v in (baseline.get('artifacts') or {}).items() if k.startswith('module:')]
    changed=True
    while changed:
        before=len(paths)
        for module in modules:
            if paths and (not module.get('dependency_scope_complete') or paths.intersection(module.get('dependencies',[]))):
                paths.update(module.get('paths',[]))
        changed=len(paths)!=before
    return paths

async def context_for(session,run,project):
    rows=(await session.scalars(select(AnalysisStep).where(AnalysisStep.run_id==run.id,
        AnalysisStep.workspace_id==run.workspace_id,AnalysisStep.status=='SUCCEEDED'))).all()
    artifacts={r.step_key:r.output_json for r in rows}
    baseline=await session.scalar(select(ProjectAnalysis).where(ProjectAnalysis.project_id==project.id,
        ProjectAnalysis.workspace_id==run.workspace_id,ProjectAnalysis.report_status=='VALID',
        ProjectAnalysis.id<run.id).order_by(ProjectAnalysis.id.desc()).limit(1))
    previous={}
    if baseline:
        steps=(await session.scalars(select(AnalysisStep).where(AnalysisStep.run_id==baseline.id,
            AnalysisStep.workspace_id==run.workspace_id,AnalysisStep.status=='SUCCEEDED'))).all()
        previous={'snapshot':baseline.snapshot,'report':baseline.report,
            'generation_language':saved_language((baseline.result_meta or {}).get('generation_language')),
            'artifacts':{s.step_key:s.output_json for s in steps}}
    info={k:getattr(project,k) for k in ('id','name','owner','repo','branch','repo_url')}
    info['kind']=project_kind(project)
    memories=await active_project_memories(session,run.workspace_id,project.id)
    historical=(await session.scalars(select(MemoryItem).where(MemoryItem.workspace_id==run.workspace_id,
        MemoryItem.mtype.in_(PROJECT_TYPES),MemoryItem.meta['project_id'].as_integer()==project.id)
        .order_by(MemoryItem.id.desc()).limit(100))).all()
    def bounded_memory(rows,limit=4000):
        result=[];used=0
        for m in rows:
            item={'id':m.id,'content':m.content[:800],'content_truncated':len(m.content)>800,
                'fact_key':(m.meta or {}).get('fact_key'),'fact_type':(m.meta or {}).get('fact_type'),
                'status':m.status,'freshness':m.freshness,'user_corrected':m.source=='USER',
                'source_revision':(m.meta or {}).get('source_revision'),
                'note':'历史对照资料；必须核对当前源码，不等于个人贡献或当前项目事实。'}
            if used+len(str(item))>limit:break
            result.append(item);used+=len(str(item))
        return result
    context={'run_id':run.id,'workspace_id':run.workspace_id,'project_id':project.id,'project':info,
        'pipeline_version':run.pipeline_version,'prompt_bundle_version':run.prompt_bundle_version,
        'mode':run.mode,'target_sha':run.target_sha,'base_sha':baseline.source_revision if baseline else None,
        'generation_language':saved_language((run.result_meta or {}).get('generation_language')),
        'baseline':previous,'model_config_fingerprint':run.model_config_fingerprint,'budget':run.budget,
        'claim_reviews':(run.result_meta or {}).get('claim_reviews', []),
        'source_splits':(run.result_meta or {}).get('source_splits', []),
        'claim_input_contract':(run.result_meta or {}).get('claim_input_contract', 'legacy'),
        'confirmed_memories':bounded_memory(memories),'existing_candidates':bounded_memory(historical),
        'history_context_scope':'有界项目历史摘要；完整忽略/确认/替代约束由数据库审核服务执行。'}
    return context,artifacts

async def reconcile(factory=SessionLocal):
    async with factory() as session:
        await require_normal(session)
        ids=(await session.scalars(select(ProjectAnalysis.id).where(ProjectAnalysis.status.in_(jobs.ACTIVE),
            ProjectAnalysis.pipeline_version!='legacy').order_by(ProjectAnalysis.id))).all()
    for run_id in ids:
        async with factory() as session:
            # Match controls/claim lock ordering and never call external services here.
            from sqlalchemy import text
            await session.execute(text('SELECT pg_advisory_xact_lock(20261117, 0)'))
            run=await session.scalar(select(ProjectAnalysis).where(ProjectAnalysis.id==run_id).with_for_update())
            if not run or run.status not in jobs.ACTIVE:continue
            project=await session.get(Project,run.project_id)
            if not project or project.archived_at:
                run.status='CANCELLED';await session.commit();continue
            context,artifacts=await context_for(session,run,project)
            try:assert_compatible(run,artifacts)
            except analysis.StageError as exc:
                run.status='BLOCKED';run.error=str(exc)
                run.result_meta={**(run.result_meta or {}),'error_category':exc.category}
                await session.commit();continue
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
            if 'candidates' in artifacts and run.report_status=='VALID' and run.status in jobs.ACTIVE:
                await publish_candidates(session,run,artifacts['candidates'].get('candidates',[]))
                run.status='COMPLETED';run.finished_at=jobs.utcnow();run.updated_at=jobs.utcnow()
                from app.models import Trace
                from app.services.tracing import finish_trace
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

async def worker_heartbeat(factory,worker_id,step_id=None,*,presence_only=False):
    async with factory() as session:
        deployment=os.environ.get('CAREERPILOT_DEPLOYMENT','default')
        from app.services.alert_config import AlertConfig
        AlertConfig(deployment=deployment)
        stmt=insert(WorkerHeartbeat).values(worker_id=worker_id,pid=os.getpid(),last_seen_at=jobs.utcnow(),
            current_step_id=step_id,role='project_worker',deployment=deployment)
        updates={'last_seen_at':jobs.utcnow(),'role':'project_worker','deployment':deployment}
        if not presence_only:updates['current_step_id']=step_id
        await session.execute(stmt.on_conflict_do_update(index_elements=['worker_id'],set_=updates))
        await session.commit()


async def worker_presence(factory, worker_id, heartbeat_seconds, stop_event: asyncio.Event | None = None):
    """Combined-worker metadata only, independent of scoring/project leases."""
    from app.services.failure_signals import FailureCode, record_failure
    while not (stop_event is not None and stop_event.is_set()):
        await _sleep_or_stop(heartbeat_seconds, stop_event)
        if stop_event is not None and stop_event.is_set():
            return
        try:
            async with asyncio.timeout(max(1, heartbeat_seconds)):
                await worker_heartbeat(factory, worker_id, presence_only=True)
        except Exception:
            record_failure(FailureCode.WORKER_BEAT)


_CURRENT_STOP_EVENT: ContextVar[asyncio.Event | None] = ContextVar("_project_stop_event", default=None)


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
    from app.services import assessment_worker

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
        get_logger('careerpilot.project_worker').info(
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


async def execute_claim(claim,worker_id,factory=SessionLocal,lease_seconds=45,heartbeat_seconds=10,*,stop_event:asyncio.Event|None=None):
    from app.services.failure_signals import FailureCode, record_failure
    from app.services.lease_execution import ConfirmedLease, LostLease, run_with_lease, transient_io
    async with factory() as session:
        await require_normal(session)
        if not await jobs.heartbeat(session,claim,lease_seconds):return
        run=await session.get(ProjectAnalysis,claim.run_id);project=await session.get(Project,claim.project_id)
        one_run_consent = (getattr(run, 'result_meta', None) or {}).get('source_transfer_consent') == CONSENT_VERSION
        try:config,credentials,settings=await runtime_config(session,claim.workspace_id,not one_run_consent)
        except PermissionError:
            await jobs.fail_step(session,claim,'CONSENT_REQUIRED','请先确认此项目的源码传输范围');return
        current_fp=model_fingerprint(config)
        if run.model_config_fingerprint and current_fp!=run.model_config_fingerprint:
            await jobs.fail_step(session,claim,'CONFIG_CHANGED','模型配置已改变；本次任务保留原检查点，请新建完整分析');return
        context,artifacts=await context_for(session,run,project)
        try:assert_compatible(run,artifacts)
        except analysis.StageError as exc:
            await jobs.fail_step(session,claim,exc.category,str(exc));return
        step=await session.get(AnalysisStep,claim.step_id)
        repair=_repair_diagnostic(step)
        run_meta = getattr(run, 'result_meta', None) or {}
        corr_id = getattr(claim, 'correlation_id', '') or run_meta.get('correlation_id') or current_correlation_id()
        http_trace = getattr(claim, 'http_trace_id', '') or run_meta.get('http_trace_id') or current_trace_id()
        runtime=analysis.RuntimeContext(workspace_id=claim.workspace_id,project_id=claim.project_id,
            llm_config=config,credentials=credentials,max_source_bytes=run.budget.get('max_source_bytes'),
            request_timeout=run.budget.get('request_timeout',180),input_chars=run.budget.get('input_chars',40000),
            transport_mode=run_meta.get('transport_mode','json'),
            stage_timeout=run_meta.get('stage_timeout_seconds'),
            language=saved_language(run_meta['generation_language']) if 'generation_language' in run_meta else None)
        # Recheck immediately before dispatch; a queued cancellation must not
        # launch a new external request merely because a lease was once valid.
        lease = ConfirmedLease.before_rpc(lease_seconds)
        if not await jobs.heartbeat(session,claim,lease_seconds):return
    active_stop = stop_event or _CURRENT_STOP_EVENT.get()
    if active_stop is not None and active_stop.is_set():
        async with factory() as rel_session:
            await jobs.release_step(rel_session, claim)
        get_logger('careerpilot.project_worker').info(
            'project.step.released_on_shutdown',
            run_id=claim.run_id,
            step_id=claim.step_id,
            stage=claim.stage,
        )
        return
    async def renew():
        async with factory() as session:
            return await jobs.heartbeat(session,claim,lease_seconds)
    async def report_presence():
        while True:
            await asyncio.sleep(heartbeat_seconds)
            try:
                async with asyncio.timeout(heartbeat_seconds):
                    await worker_heartbeat(factory,worker_id,claim.step_id)
            except Exception as error:
                record_failure(FailureCode.WORKER_BEAT)
                if not transient_io(error):return
    health_task=asyncio.create_task(report_presence())
    started=time.monotonic()
    async def execute_and_publish():
        result=await analysis.execute_stage(claim.stage,
            {'context':context,'payload':claim.payload,'artifacts':artifacts,'repair_diagnostic':repair},runtime)
        if lease.remaining()<=0:raise LostLease
        lease.publishing=True
        async with factory() as session:
            lease.applied=await jobs.complete_step(session,claim,result['artifact'],result.get('usage'),
                {**result.get('request_meta',{}),'elapsed_ms':int((time.monotonic()-started)*1000)})
    with bind_correlation_context(corr_id, http_trace):
        try:
            await run_with_lease(execute_and_publish(),renew,lease,heartbeat_seconds)
            if lease.applied:
                get_logger('careerpilot.project_worker').info(
                    'project.step.completed',
                    run_id=claim.run_id,
                    step_id=claim.step_id,
                    stage=claim.stage,
                )
        except LostLease:
            pass
        except asyncio.CancelledError:
            try:
                async with asyncio.timeout(2):
                    async with factory() as session:
                        await jobs.fail_step(session,claim,'OUTCOME_UNKNOWN',
                            '后台任务已中断，调用结果与费用未知；请检查后显式恢复。')
            except Exception:
                record_failure(FailureCode.LEASE_EXPIRED)
        except Exception as exc:
            category=getattr(exc,'category','INTERNAL_ERROR')
            message=str(exc) if getattr(exc,'safe_for_user',False) else '本阶段失败，已保留完成步骤；请检查高级详情。'
            async with factory() as session:
                await jobs.fail_step(session,claim,category,message,getattr(exc,'retry_after',None),getattr(exc,'request_id',None),
                    usage=getattr(exc,'usage',None),request_meta={**(getattr(exc,'request_meta',None) or {}),
                        'elapsed_ms':int((time.monotonic()-started)*1000)})
            log.warning('run=%s step=%s category=%s',claim.run_id,claim.step_id,category)
        finally:
            health_task.cancel()
            await asyncio.gather(health_task,return_exceptions=True)

async def serve(
    poll_seconds=2,
    lease_seconds=None,
    heartbeat_seconds=10,
    once=False,
    factory=SessionLocal,
    *,
    ready_file=None,
    stop_event: asyncio.Event | None = None,
    force_cancel_event: asyncio.Event | None = None,
    drain_timeout_seconds: float = 15.0,
    stop_file: Path | None = None,
):
    from app.config import get_settings
    get_settings().require_secure_personal_startup()
    async def allowed():
        try:
            async with factory() as session:
                await require_normal(session)
        except RecoveryBlocked:
            log.warning('Worker stopped: RECOVERY_QUARANTINED; jobs and leases unchanged')
            return False
        return True
    if not await allowed():
        return
    # Allow longer host scheduling stalls during streamed project analysis.
    # An explicit lease override still applies to both kinds of job.
    scoring_lease = 45 if lease_seconds is None else lease_seconds
    project_lease = 180 if lease_seconds is None else lease_seconds
    if heartbeat_seconds >= min(scoring_lease, project_lease):
        raise ValueError('heartbeat must be shorter than lease')
    worker_id=f'{os.getpid()}-{analysis.PROMPT_BUNDLE_VERSION}-{uuid4().hex}'

    if stop_file is not None:
        stop_event = stop_event or asyncio.Event()
        with suppress(OSError):
            stop_file.unlink(missing_ok=True)

    async def watch_stop_file():
        while stop_file is not None and not stop_event.is_set():
            if stop_file.exists():
                get_logger('careerpilot.project_worker').info('worker.stop_file.detected', stop_file=str(stop_file))
                stop_event.set()
                return
            await asyncio.sleep(0.15)

    def _stopping() -> bool:
        return stop_event is not None and stop_event.is_set()

    async def announce_worker():
        nonlocal ready_file
        await worker_heartbeat(factory, worker_id)
        if ready_file is not None:
            ready_file.touch(exist_ok=False)
            ready_file = None

    stop_watcher = asyncio.create_task(watch_stop_file()) if stop_file is not None else None
    try:
        # An upgraded worker may be launched by the ordinary personal startup
        # during the drain. Advertise its version without touching old checkpoints.
        while not _stopping():
            if not await allowed():
                return
            async with factory() as session:
                handoff = await session.get(AppSetting, jobs.HANDOFF_KEY)
            if not handoff or handoff.value.get('target_prompt') != analysis.PROMPT_BUNDLE_VERSION:
                break
            await announce_worker()
            if once or _stopping():
                break
            await _sleep_or_stop(poll_seconds, stop_event)
        if _stopping():
            return
    except BaseException:
        if stop_watcher is not None:
            stop_watcher.cancel()
            with suppress(asyncio.CancelledError):
                await stop_watcher
        raise
    else:
        if _stopping() and stop_watcher is not None:
            stop_watcher.cancel()
            with suppress(asyncio.CancelledError):
                await stop_watcher
    async def scheduler_loop():
        from app.services.project_scheduler import tick
        while not _stopping():
            if not await allowed():
                return
            try:await tick(factory)
            except Exception:log.warning('scheduler check failed; persisted due time retained')
            await _sleep_or_stop(30, stop_event)
    scheduler=asyncio.create_task(scheduler_loop()) if not once else None
    presence=asyncio.create_task(worker_presence(factory,worker_id,heartbeat_seconds,stop_event))
    next_outbox_sweep=0.0
    try:
        while not _stopping():
            if not await allowed():
                return
            await announce_worker()
            from app.services import assessment_jobs, assessment_worker
            if time.monotonic()>=next_outbox_sweep:
                async with factory() as session:
                    database_identity=str(session.get_bind().url)
                await assessment_worker.sweep_outbox(factory,database_identity)
                next_outbox_sweep=time.monotonic()+60
            await assessment_worker.reconcile(factory)
            if _stopping():
                break
            async with factory() as session:
                grading=await assessment_jobs.claim_step(session,worker_id,scoring_lease)
            if grading:
                await _run_drainable(
                    assessment_worker.execute_claim(grading,worker_id,factory,scoring_lease,heartbeat_seconds),
                    stop_event,
                    drain_timeout_seconds,
                    force_cancel_event,
                )
                await assessment_worker.reconcile(factory)
                if once or _stopping():return
            if _stopping():
                break
            from app.services.study_notes import process_next_note_job
            note = await _run_drainable(
                process_next_note_job(factory),
                stop_event,
                drain_timeout_seconds,
                force_cancel_event,
            )
            if _stopping():
                return
            if note and once: return
            await reconcile(factory)
            if _stopping():
                break
            async with factory() as session:claim=await jobs.claim_step(session,worker_id,project_lease)
            if claim:
                await _run_drainable(
                    execute_claim(claim,worker_id,factory,project_lease,heartbeat_seconds),
                    stop_event,
                    drain_timeout_seconds,
                    force_cancel_event,
                )
                await reconcile(factory)
                if _stopping():
                    return
            if once:return
            if not (grading or note or claim):await _sleep_or_stop(poll_seconds, stop_event)
    finally:
        if stop_watcher is not None:
            stop_watcher.cancel()
            with suppress(asyncio.CancelledError):await stop_watcher
        if presence:
            presence.cancel()
            with suppress(asyncio.CancelledError):await presence
        if scheduler:
            scheduler.cancel()
            with suppress(asyncio.CancelledError):await scheduler
        if _stopping():
            with suppress(Exception):
                async with asyncio.timeout(2):
                    await worker_heartbeat(factory, worker_id, step_id=None)

def main():
    from app.config import get_settings
    get_settings().require_secure_personal_startup()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--poll-seconds',type=float,default=2)
    parser.add_argument('--lease-seconds',type=float,help='override the lease for both scoring and project stages')
    parser.add_argument('--heartbeat-seconds',type=float,default=10)
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--ready-file', type=Path, help='create this file after the first persisted heartbeat')
    parser.add_argument('--drain-timeout', dest='drain_timeout_seconds', type=float, default=15.0,
                        help='seconds to wait for in-flight work before cancelling and releasing leases')
    parser.add_argument('--stop-file', type=Path, help='cooperative shutdown flag file (used on Windows)')
    args=parser.parse_args()
    settings = get_settings()
    worker_log = (
        "logs/careerpilot-worker.log"
        if "LOG_FILE" not in os.environ and settings.log_file == "logs/careerpilot.log"
        else None
    )
    configure_logging(settings, log_file=worker_log)
    async def run():
        from app.services.model_outbound import close_model_clients
        stop = asyncio.Event()
        force_cancel = asyncio.Event()
        stop_triggered = False
        loop = asyncio.get_running_loop()
        previous = {}

        def _on_signal(*_):
            nonlocal stop_triggered
            if not stop_triggered and not stop.is_set():
                stop_triggered = True
                loop.call_soon_threadsafe(stop.set)
            else:
                loop.call_soon_threadsafe(force_cancel.set)

        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, _on_signal)
        try:
            await serve(
                **vars(args),
                stop_event=stop,
                force_cancel_event=force_cancel,
            )
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            await close_model_clients()
            await engine.dispose()
    asyncio.run(run())

if __name__=='__main__':main()
