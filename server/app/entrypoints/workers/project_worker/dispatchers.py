"""项目深度分析步骤上下文构建、修复诊断与租约单步执行器。"""
from __future__ import annotations

import asyncio
import logging
import sys
import time

from sqlalchemy import select

from app.models import AnalysisStep, MemoryItem, Project, ProjectAnalysis
from app.ai.telemetry.http_middleware import bind_correlation_context, current_correlation_id, current_trace_id, get_logger
from app.platform.i18n.generation import saved_language
from app.platform.runtime.recovery_control import require_normal
from app.domains.project.autopilot.config import CONSENT_VERSION, model_fingerprint
from app.domains.project.context import project_kind
from app.domains.project.memory import PROJECT_TYPES, active_project_memories

log = logging.getLogger('interviewbuddy.project_worker')

def _pkg():
    return sys.modules[__package__]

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


async def execute_claim(claim, worker_id, factory=None, lease_seconds=45, heartbeat_seconds=10, *, stop_event: asyncio.Event | None = None):
    from app.entrypoints.workers.project_worker.lifecycle import _CURRENT_STOP_EVENT
    from app.platform.runtime.failure_signals import FailureCode, record_failure
    from app.platform.runtime.lease_execution import ConfirmedLease, LostLease, run_with_lease, transient_io
    pw = _pkg()
    if factory is None:
        factory = pw.SessionLocal
    jobs = pw.jobs
    analysis = pw.analysis
    async with factory() as session:
        await pw.require_normal(session)
        if not await jobs.heartbeat(session, claim, lease_seconds): return
        run = await session.get(ProjectAnalysis, claim.run_id); project = await session.get(Project, claim.project_id)
        one_run_consent = (getattr(run, 'result_meta', None) or {}).get('source_transfer_consent') == CONSENT_VERSION
        try: config, credentials, settings = await pw.runtime_config(session, claim.workspace_id, not one_run_consent)
        except PermissionError:
            await jobs.fail_step(session, claim, 'CONSENT_REQUIRED', '请先确认此项目的源码传输范围'); return
        current_fp = model_fingerprint(config)
        if run.model_config_fingerprint and current_fp != run.model_config_fingerprint:
            await jobs.fail_step(session, claim, 'CONFIG_CHANGED', '模型配置已改变；本次任务保留原检查点，请新建完整分析'); return
        context, artifacts = await pw.context_for(session, run, project)
        try: pw.assert_compatible(run, artifacts)
        except analysis.StageError as exc:
            await jobs.fail_step(session, claim, exc.category, str(exc)); return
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
        get_logger('interviewbuddy.project_worker').info(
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
                    await pw.worker_heartbeat(factory, worker_id, claim.step_id)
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
                get_logger('interviewbuddy.project_worker').info(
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

