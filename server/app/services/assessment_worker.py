"""Per-question execution and atomic publication, used by the existing local Worker."""
import asyncio
from contextvars import ContextVar
import json
import logging
import os
import time
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.generation_i18n import generation_message, saved_language
from app.i18n import message as localized_message
from app.models import AssessmentStepOutbox, CompetencySnapshot, ScoringRun, ScoringStep, SkillState, Trace, Workspace
from app.observability import (
    bind_correlation_context,
    current_correlation_id,
    current_trace_id,
    get_logger,
)
from app.services import assessment_jobs as jobs
from app.services.assessment_rubric import JUDGE_VERSION, AssessmentJudgeError, Judgement, validate_judgement
from app.services.assessment_versions import digest
from app.services.bank_practice import is_bank_practice_snapshot
from app.services.failure_signals import FailureCode, record_failure
from app.services.lease_execution import ConfirmedLease, LostLease, run_with_lease
from app.services.llm import AgentAdapter
from app.services.llm_judge import judge_frozen_answer
from app.services.private_model_billing import BillingScope
from app.services.project_autopilot_config import model_fingerprint, runtime_config

log=logging.getLogger('careerpilot.assessment_worker')
_DEFAULT_OUTBOX_ROOT=Path(__file__).resolve().parents[3]/'personal'/'assessment-outbox'
OUTBOX_ROOT=_DEFAULT_OUTBOX_ROOT
OUTBOX_TTL_SECONDS=7*24*3600
OUTBOX_SWEEP_LIMIT=50
_outbox_scan=None
_outbox_scan_folder=None


def pg_outbox_identity(row: AssessmentStepOutbox) -> dict:
    return {
        'storage': 'postgresql',
        'run_id': int(row.run_id),
        'step_id': int(row.step_id),
        'input_hash': str(row.input_hash),
        'generation': int(row.generation),
        'fencing_token': int(row.fencing_token),
        'sha256': str(row.result_sha256),
    }


async def save_pg_outbox(factory, claim, result: dict) -> dict:
    """Persist validated paid grading result into PostgreSQL `assessment_step_outbox` idempotently."""
    result_sha = digest(result)
    workspace_id = getattr(claim, 'workspace_id', None)
    async with factory() as session:
        # Match global Exam -> ScoringRun -> ScoringStep -> AssessmentStepOutbox lock order
        # and verify DB fencing/ownership before writing so stale workers never overwrite newer steps.
        step, run = await jobs.owned(session, claim)
        if not step or not run:
            await session.commit()
            raise LostLease
        if workspace_id is None:
            workspace_id = run.workspace_id
        if workspace_id is None:
            raise ValueError('missing workspace_id for outbox')
        stmt = (
            pg_insert(AssessmentStepOutbox)
            .values(
                step_id=claim.step_id,
                run_id=claim.run_id,
                workspace_id=workspace_id,
                input_hash=claim.input_hash,
                generation=claim.generation,
                fencing_token=claim.fencing_token,
                result_sha256=result_sha,
                result_json=result,
            )
            .on_conflict_do_update(
                index_elements=['step_id', 'input_hash'],
                set_={
                    'run_id': claim.run_id,
                    'workspace_id': workspace_id,
                    'generation': claim.generation,
                    'fencing_token': claim.fencing_token,
                    'result_sha256': result_sha,
                    'result_json': result,
                    'acknowledged_at': None,
                },
                where=(
                    (AssessmentStepOutbox.generation < claim.generation)
                    | (
                        (AssessmentStepOutbox.generation == claim.generation)
                        & (AssessmentStepOutbox.fencing_token < claim.fencing_token)
                    )
                ),
            )
            .returning(AssessmentStepOutbox)
        )
        row = (await session.execute(stmt)).scalar_one_or_none()
        if row is not None:
            identity = pg_outbox_identity(row)
            await session.commit()
            return identity
        await session.commit()
        row = await session.scalar(
            select(AssessmentStepOutbox).where(
                AssessmentStepOutbox.step_id == claim.step_id,
                AssessmentStepOutbox.input_hash == claim.input_hash,
            )
        )
        if (
            row is None
            or row.generation != claim.generation
            or row.fencing_token != claim.fencing_token
            or row.result_sha256 != result_sha
            or row.result_sha256 != digest(row.result_json)
        ):
            raise ValueError('pg outbox collision or corrupt digest')
        return pg_outbox_identity(row)


async def recoverable_pg_outbox_in_session(session, claim) -> tuple[dict | None, dict | None]:
    """Load and strictly revalidate a cross-node PG outbox result using an existing session."""
    try:
        row = await session.scalar(
            select(AssessmentStepOutbox).where(
                AssessmentStepOutbox.step_id == claim.step_id,
                AssessmentStepOutbox.input_hash == claim.input_hash,
                AssessmentStepOutbox.generation == claim.generation,
            )
        )
        if row is None:
            return None, None
        claim_ws = getattr(claim, 'workspace_id', None)
        if (
            not isinstance(row.result_json, dict)
            or row.run_id != claim.run_id
            or (claim_ws is not None and row.workspace_id != claim_ws)
            or not (1 <= int(row.fencing_token) <= int(claim.fencing_token))
            or row.result_sha256 != digest(row.result_json)
        ):
            record_failure(FailureCode.OUTBOX_INVALID)
            return None, None
        identity = pg_outbox_identity(row)
        saved_result = row.result_json
        validated = _validate_outbox_result(saved_result, claim, source_flag='recovered_from_pg_outbox')
        return identity, validated
    except (OSError, ValueError, TypeError, KeyError, RecursionError, AssessmentJudgeError):
        record_failure(FailureCode.OUTBOX_INVALID)
        return None, None


async def recoverable_pg_outbox(factory, claim) -> tuple[dict | None, dict | None]:
    """Load and strictly revalidate a cross-node PG outbox result for `(step_id, input_hash)`."""
    try:
        async with factory() as session:
            return await recoverable_pg_outbox_in_session(session, claim)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, AssessmentJudgeError):
        record_failure(FailureCode.OUTBOX_INVALID)
        return None, None


async def sweep_pg_outbox(factory, *, ttl_seconds=OUTBOX_TTL_SECONDS, limit=OUTBOX_SWEEP_LIMIT) -> int:
    """Delete only acknowledged PG outbox rows past TTL whose step is durably SUCCEEDED."""
    try:
        async with factory() as session:
            from app.services.recovery_control import require_normal

            await require_normal(session)
            q = (
                select(AssessmentStepOutbox.id)
                .join(ScoringStep, ScoringStep.id == AssessmentStepOutbox.step_id)
                .join(ScoringRun, ScoringRun.id == AssessmentStepOutbox.run_id)
                .where(
                    AssessmentStepOutbox.acknowledged_at.is_not(None),
                    ScoringStep.status == 'SUCCEEDED',
                    ScoringStep.input_hash == AssessmentStepOutbox.input_hash,
                    ScoringRun.generation == AssessmentStepOutbox.generation,
                )
            )
            if ttl_seconds > 0:
                cutoff = jobs.now() - timedelta(seconds=ttl_seconds)
                q = q.where(AssessmentStepOutbox.acknowledged_at <= cutoff)
            ids = list((await session.scalars(q.order_by(AssessmentStepOutbox.id).limit(max(0, min(limit, OUTBOX_SWEEP_LIMIT))))).all())
            if not ids:
                return 0
            res = await session.execute(delete(AssessmentStepOutbox).where(AssessmentStepOutbox.id.in_(ids)))
            await session.commit()
            return int(res.rowcount or 0)
    except Exception:
        record_failure(FailureCode.OUTBOX_CLEANUP)
        return 0


def outbox_identity(path):
    if path.is_symlink() or path.stat().st_size > 2_000_000:
        raise ValueError('invalid outbox record')
    saved=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(saved,dict) or not isinstance(saved.get('result'),dict):
        raise ValueError('invalid outbox record')
    if saved.get('schema')!=2:return None  # Legacy records may replay, but never sweep.
    for key in ('run_id','step_id','generation','fencing_token'):
        if type(saved.get(key)) is not int or saved[key]<1:raise ValueError('invalid outbox identity')
    if not isinstance(saved.get('input_hash'),str):raise ValueError('invalid outbox identity')
    identity={key:saved[key] for key in ('database_scope','run_id','step_id','generation','input_hash','fencing_token','sha256')}
    if identity['sha256']!=digest(saved['result']) or identity['database_scope']!=path.parent.name:
        raise ValueError('invalid outbox digest or scope')
    if path.name!=_record_name(identity):raise ValueError('invalid outbox filename')
    return identity


def _record_name(identity):
    return (f"{identity['run_id']}-{identity['step_id']}-{identity['input_hash']}"
            f"-g{identity['generation']}-f{identity['fencing_token']}-{identity['sha256']}.json")


async def acknowledged_outbox(factory,identity):
    if identity is None:return False
    async with factory() as session:
        from app.services.recovery_control import require_normal
        await require_normal(session)
        row=(await session.execute(select(ScoringStep,ScoringRun).join(ScoringRun)
            .where(ScoringStep.id==identity['step_id'],ScoringRun.id==identity['run_id']))).first()
        if not row:return False
        step,run=row
        return (step.status=='SUCCEEDED' and step.input_hash==identity['input_hash']
            and run.generation==identity['generation']
            and any(attempt.get('outbox_identity')==identity and attempt.get('outcome')=='SUCCEEDED'
                    for attempt in step.attempts))


async def remove_acknowledged_outbox(factory,path,identity):
    # Result paths are immutable and include producer fence and result digest.
    # Writers use exclusive hard-link installation, never replacement of this path.
    try:
        if identity is None or outbox_identity(path)!=identity:return False
        if not await acknowledged_outbox(factory,identity):return False
        path.unlink()
        return True
    except (OSError,ValueError,TypeError,KeyError):
        record_failure(FailureCode.OUTBOX_CLEANUP)
        return False


async def sweep_outbox(factory,database_identity,*,ttl_seconds=OUTBOX_TTL_SECONDS,limit=OUTBOX_SWEEP_LIMIT):
    """Scan PG outbox (default) or legacy database folder; age never substitutes for application ACK."""
    global _outbox_scan,_outbox_scan_folder
    if OUTBOX_ROOT==_DEFAULT_OUTBOX_ROOT:
        return await sweep_pg_outbox(factory,ttl_seconds=ttl_seconds,limit=limit)
    folder=OUTBOX_ROOT/digest(database_identity)[:24]
    if folder.is_symlink() or not folder.is_dir():return 0
    removed=0
    try:
        async with factory() as session:
            from app.services.recovery_control import require_normal
            await require_normal(session)
        if _outbox_scan_folder!=folder or _outbox_scan is None:
            if _outbox_scan is not None:_outbox_scan.close()
            _outbox_scan=os.scandir(folder)
            _outbox_scan_folder=folder
        for _ in range(max(0,min(limit,OUTBOX_SWEEP_LIMIT))):
            entry=next(_outbox_scan,None)
            if entry is None:
                _outbox_scan.close();_outbox_scan=None
                break
            if entry.is_symlink() or not entry.name.endswith('.json'):continue
            path=Path(entry.path)
            if time.time()-entry.stat().st_mtime<ttl_seconds:continue
            try:identity=outbox_identity(path)
            except (OSError,ValueError,TypeError,KeyError):
                record_failure(FailureCode.OUTBOX_INVALID)
                continue
            removed+=bool(await remove_acknowledged_outbox(factory,path,identity))
    except Exception:
        record_failure(FailureCode.OUTBOX_CLEANUP)
    return removed


def recoverable_outbox(base,claim):
    paths=[]
    if base.exists():paths.append(base)
    if base.parent.is_symlink():raise ValueError('invalid outbox scope')
    if base.parent.exists():
        with os.scandir(base.parent) as entries:
            for entry in entries:
                if entry.name.startswith(base.stem+f'-g{claim.generation}-') and entry.name.endswith('.json'):
                    paths.append(Path(entry.path))
                    if len(paths)>OUTBOX_SWEEP_LIMIT:raise ValueError('outbox recovery limit')
    for path in sorted(paths):
        try:
            outbox_identity(path)
            result=cached_result(path,claim)
        except (OSError,ValueError,TypeError,KeyError,RecursionError,AssessmentJudgeError):
            record_failure(FailureCode.OUTBOX_INVALID)
            continue
        if result is not None:return path,result
    return None,None


def outbox_path(database_identity,claim):
    folder=OUTBOX_ROOT/digest(database_identity)[:24]
    path=folder/f'{claim.run_id}-{claim.step_id}-{claim.input_hash}.json'
    if not path.resolve().is_relative_to(OUTBOX_ROOT.resolve()):raise ValueError('invalid outbox scope')
    return path


def save_outbox(path,claim,result):
    path.parent.mkdir(parents=True,exist_ok=True)
    identity={'database_scope':path.parent.name,'run_id':claim.run_id,'step_id':claim.step_id,
        'input_hash':claim.input_hash,'generation':claim.generation,'fencing_token':claim.fencing_token,
        'sha256':digest(result)}
    payload={**identity,'schema':2,'completed_at':jobs.now().isoformat(),'result':result}
    target=path.parent/_record_name(identity)
    temp=path.with_suffix(f'.{uuid4().hex}.partial')
    try:
        with temp.open('x',encoding='utf-8') as stream:
            json.dump(payload,stream,ensure_ascii=False,allow_nan=False);stream.flush();os.fsync(stream.fileno())
        try:os.link(temp,target)  # Atomic exclusive install; no worker can replace a result.
        except FileExistsError:
            if outbox_identity(target)!=identity:raise ValueError('outbox collision')
    finally:
        temp.unlink(missing_ok=True)
    return target


def _format_rule_result(
    payload,
    result,
    *,
    reasoning: str | None = None,
    judge_version: str = 'rule-v2',
    semantic_matches: set[int] | None = None,
    usage: dict | None = None,
):
    language = saved_language(payload.get('generation_language'))
    qtype = payload.get('qtype', 'open')
    rubric = payload.get('rubric') or {}
    maximum = float(rubric.get('max_points', 5))
    criteria = [{
        'criterion_id': c['criterion_id'],
        'title': c['title'],
        'score': 0,
        'max_score': 4,
        'answer_quotes': [],
        'satisfied_anchors': [next(a['anchor_id'] for a in c['score_anchors'] if a['score'] == 0)],
        'missing_points': [c['title']],
        'reasoning_summary': generation_message('grade.blank_criterion', language),
        'why_not_higher': generation_message('grade.blank_improve', language),
    } for c in rubric.get('criteria', [])]

    def names(values):
        return [p.get('title', '') if isinstance(p, dict) else str(p) for p in values]

    default_reason = (
        generation_message('grade.blank_answer', language)
        if qtype in ('open', 'code')
        else generation_message('grade.multiple_choice', language)
    )
    formatted = {
        'verdict': result['verdict'],
        'points': float(result['points']),
        'hits': result.get('hits', []),
        'misses': result.get('misses', []),
        'max_points': maximum,
        'overall_score': round(100 * float(result['points']) / maximum, 1) if maximum else 0.0,
        'hit': names(result.get('hits', [])),
        'missing': names(result.get('misses', [])) or [c['title'] for c in criteria],
        'reasoning': reasoning or default_reason,
        'criterion_scores': criteria,
        'question_id': payload['question_id'],
        'answer_revision_id': payload['answer_revision_id'],
        'rubric_version': rubric.get('rubric_version', digest(rubric)),
        'judge_version': judge_version,
        'validation_status': 'VALID',
        'confidence_status': 'DETERMINISTIC_RULE' if judge_version == 'rule-v2' else 'HYBRID_SEMANTIC',
        'calibration_status': rubric.get('calibration_status', 'UNASSESSED'),
        'needs_human_review': False,
        'usage': usage or {'model_calls': 0},
        'request_meta': {'request_started': bool(usage and usage.get('model_calls'))},
    }
    if semantic_matches:
        formatted['semantic_matches'] = sorted(semantic_matches)
    return formatted


def rule_result(payload, *, semantic_matches: set[int] | None = None, semantic_usage: dict | None = None):
    from app.services.assessment_versions import (
        fill_blank_rubric,
        mcq_rubric,
        multi_choice_rubric,
        spot_bug_rubric,
    )
    from app.services.scorer import score_fill_blank, score_question

    payload = deepcopy(payload)
    qtype = payload['qtype']
    if qtype in ('mcq', 'single_choice'):
        payload['rubric'] = mcq_rubric(payload.get('rubric'), payload.get('options'))
    elif qtype == 'multi_choice':
        payload['rubric'] = multi_choice_rubric(payload.get('rubric'), payload.get('options'))
    elif qtype == 'fill_blank':
        payload['rubric'] = fill_blank_rubric(payload.get('rubric'), payload.get('title'))
    elif qtype == 'spot_bug':
        payload['rubric'] = spot_bug_rubric(payload.get('rubric'), payload.get('options'))

    q = SimpleNamespace(**payload)
    submitted = payload.get('submitted_answer') or {}
    structured = submitted.get('structured_answer')
    choice = submitted.get('choice_index')
    options = payload.get('options') or []
    if qtype in ('mcq', 'single_choice') and choice is not None and (type(choice) is not int or not 0 <= choice < len(options)):
        raise AssessmentJudgeError('INVALID_INPUT', '冻结选项不属于本题，不能生成有效成绩')
    if qtype == 'multi_choice' and structured is not None:
        indices = structured.get('choice_indices')
        if not isinstance(indices, list) or any(type(i) is not int or not 0 <= i < len(options) for i in indices):
            raise AssessmentJudgeError('INVALID_INPUT', '多选冻结选项不合法，不能生成有效成绩')
    if qtype == 'spot_bug':
        eff_choice = choice if choice is not None else (structured.get('choice_index') if isinstance(structured, dict) else None)
        if eff_choice is not None and (not options or type(eff_choice) is not int or not 0 <= eff_choice < len(options)):
            raise AssessmentJudgeError('INVALID_INPUT', '排错题冻结选项不合法，不能生成有效成绩')
    if qtype in ('open', 'code') and (submitted.get('text_answer') or '').strip():
        raise AssessmentJudgeError('INVALID_INPUT', '非空开放题不得规则降级评分')

    if qtype == 'fill_blank':
        blanks = (structured or {}).get('blanks')
        if blanks is None and isinstance(submitted.get('text_answer'), str) and submitted.get('text_answer').strip():
            blanks = [part.strip() for part in submitted['text_answer'].split('|')]
        spec_count = len((payload.get('rubric') or {}).get('blanks') or [])
        valid_semantic = {
            i for i in (semantic_matches or set())
            if type(i) is int and 0 <= i < spec_count and blanks and i < len(blanks) and str(blanks[i]).strip()
        }
        result = score_fill_blank(q, blanks, semantic_matches=valid_semantic)
        used_semantic = bool(valid_semantic)
        return _format_rule_result(
            payload,
            result,
            judge_version='rule-semantic-v2' if used_semantic else 'rule-v2',
            semantic_matches=valid_semantic if used_semantic else None,
            usage=semantic_usage if used_semantic else None,
        )

    result = score_question(
        q,
        choice_index=choice,
        text=submitted.get('text_answer') if qtype == 'spot_bug' else None,
        structured_answer=structured,
    )
    return _format_rule_result(payload, result)


def _validate_outbox_result(result: dict, claim, *, source_flag: str = 'recovered_from_local_outbox') -> dict:
    payload = claim.payload
    if result.get('judge_version') in ('rule-v2', 'rule-semantic-v2'):
        saved_sem = {i for i in (result.get('semantic_matches') or []) if type(i) is int}
        rebuilt = rule_result(payload, semantic_matches=saved_sem or None, semantic_usage=result.get('usage'))
        return {
            **rebuilt,
            'request_meta': {**(rebuilt.get('request_meta') or {}), source_flag: True, 'request_started': False},
        }
    if isinstance(result.get('raw_response'),str):
        fields=json.loads(result['raw_response'])
    else:
        from app.services.assessment_rubric import CriterionScore, DetectedError
        fields={k:result[k] for k in Judgement.model_fields if k in result}
        fields['criterion_scores']=[{**{k:r[k] for k in CriterionScore.model_fields if k in r},
            'score':r.get('judge_score',r['score'])} for r in result['criterion_scores']]
        fields['critical_errors']=[{k:r[k] for k in DetectedError.model_fields if k in r} for r in result['critical_errors']]
    valid=validate_judgement(fields,rubric=payload['rubric'],text=payload['submitted_answer'].get('text_answer') or '',
        question_id=payload['question_id'],answer_revision_id=payload['answer_revision_id'])
    recovered = {**valid,**{k:result.get(k) for k in ('usage','raw_response')},
        'request_meta':{**(result.get('request_meta') or {}),source_flag:True,'request_started':False}}
    return _validate_project_result(recovered, payload)


def cached_result(path, claim):
    if not path.exists():
        return None
    saved = json.loads(path.read_text(encoding='utf-8'))
    if any(saved.get(k) != getattr(claim, k) for k in ('run_id', 'step_id', 'input_hash', 'generation')):
        raise ValueError('outbox identity mismatch')
    return _validate_outbox_result(saved['result'], claim, source_flag='recovered_from_local_outbox')


def _validate_project_result(result, payload):
    if payload.get('learning_activity_kind') != 'PROJECT': return result
    from app.services.project_practice import validate_review_result
    try:
        return validate_review_result(result, payload)
    except AssessmentJudgeError as error:
        # Semantic checks happen after the paid, structurally valid response.
        # Preserve actual usage and the private response for the failed attempt.
        error.raw_response = result.get('raw_response')
        error.usage = result.get('usage') or error.usage
        error.request_meta = {**(result.get('request_meta') or {}), **(error.request_meta or {})}
        raise


FILL_BLANK_SEMANTIC_SYSTEM = (
    'You check strict technical equivalence for fill-in-the-blank answers. '
    'Return {"equivalent_indices": [int, ...]} listing only indices where the candidate answer is technically equivalent to accepted_keywords.'
)


async def _semantic_fill_blank_matches(claim, cfg, payload, blanks, unmatched_indices) -> tuple[set[int], dict | None]:
    """Optional semantic equivalence track for non-empty fill_blank slots when LLM is configured."""
    if not unmatched_indices or not all(cfg.get(k) for k in ('provider', 'model', 'base_url', 'api_key')):
        return set(), None
    from pydantic import BaseModel, Field

    class BlankCheck(BaseModel):
        equivalent_indices: list[int] = Field(default_factory=list)

    spec_blanks = (payload.get('rubric') or {}).get('blanks') or []
    items = []
    for idx in unmatched_indices:
        if idx < len(spec_blanks) and idx < len(blanks) and str(blanks[idx]).strip():
            spec = spec_blanks[idx]
            items.append({
                'index': idx,
                'label': spec.get('label', f'blank_{idx}'),
                'accepted_keywords': spec.get('accepted_keywords', []),
                'semantic_hint': spec.get('semantic_hint', ''),
                'candidate_answer': str(blanks[idx]).strip(),
            })
    if not items:
        return set(), None
    try:
        from app.services.llm import prompt_messages

        res = await AgentAdapter().complete_structured(
            prompt_messages(
                FILL_BLANK_SEMANTIC_SYSTEM,
                json.dumps({'question': payload.get('title', ''), 'blanks': items}, ensure_ascii=False),
            ),
            BlankCheck,
            cfg=cfg,
            timeout=30,
            billing_scope=BillingScope(claim.workspace_id, f"assessment:{claim.run_id}:step:{claim.step_id}:blank"),
        )
        if res.ok and res.parsed is not None:
            valid_set = set(unmatched_indices)
            matched = {i for i in res.parsed.equivalent_indices if type(i) is int and i in valid_set}
            usage = {**(res.usage or {}), 'model_calls': res.calls or 1}
            return matched, usage
    except Exception:
        log.warning('fill_blank semantic check fell back to deterministic keywords', exc_info=True)
    return set(), None


async def evaluate(claim, cfg, repair=None, *, use_cache: bool = True):
    payload = claim.payload
    qtype = payload['qtype']
    submitted = payload.get('submitted_answer') or {}
    if qtype in ('mcq', 'single_choice', 'multi_choice', 'spot_bug'):
        return rule_result(payload)
    if qtype == 'fill_blank':
        from app.services.assessment_versions import fill_blank_rubric
        from app.services.scorer import score_fill_blank

        validated_payload = deepcopy(payload)
        validated_payload['rubric'] = fill_blank_rubric(validated_payload.get('rubric'), validated_payload.get('title'))
        structured = submitted.get('structured_answer') or {}
        blanks = structured.get('blanks')
        if blanks is None and isinstance(submitted.get('text_answer'), str) and submitted.get('text_answer').strip():
            blanks = [part.strip() for part in submitted['text_answer'].split('|')]
        base = score_fill_blank(SimpleNamespace(**validated_payload), blanks)
        semantic, sem_usage = await _semantic_fill_blank_matches(
            claim, cfg, validated_payload, blanks or [], base.get('unmatched_indices') or []
        )
        return rule_result(validated_payload, semantic_matches=semantic, semantic_usage=sem_usage)
    if not (submitted.get('text_answer') or '').strip():
        return rule_result(payload)
    if not all(cfg.get(k) for k in ('provider', 'model', 'base_url', 'api_key')):
        raise AssessmentJudgeError('NOT_CONFIGURED', '尚未配置可用评分模型，原答已保存')
    lang = saved_language(payload['generation_language']) if 'generation_language' in payload else None
    qv = payload.get('question_version')
    from app.services.grading_cache import lookup_cached_judgement, store_cached_judgement

    if use_cache and not repair:
        cached = await lookup_cached_judgement(
            workspace_id=claim.workspace_id,
            question_id=payload['question_id'],
            answer_revision_id=payload['answer_revision_id'],
            title=payload['title'],
            qtype=qtype,
            rubric=payload['rubric'],
            text=submitted.get('text_answer') or '',
            cfg=cfg,
            language=lang,
            question_version=qv,
        )
        if cached is not None:
            try:
                return _validate_project_result(cached, payload)
            except AssessmentJudgeError:
                pass
    result = await judge_frozen_answer(
        AgentAdapter(),
        question_id=payload['question_id'],
        answer_revision_id=payload['answer_revision_id'],
        title=payload['title'],
        skill_name=payload.get('skill_name'),
        rubric=payload['rubric'],
        text=submitted.get('text_answer'),
        llm_config=cfg,
        timeout=90,
        repair_diagnostic=repair,
        billing_scope=BillingScope(claim.workspace_id, f"assessment:{claim.run_id}:step:{claim.step_id}"),
        language=lang,
    )
    validated = _validate_project_result(result, payload)
    if not repair:
        await store_cached_judgement(
            workspace_id=claim.workspace_id,
            question_id=payload['question_id'],
            title=payload['title'],
            qtype=qtype,
            rubric=payload['rubric'],
            text=submitted.get('text_answer') or '',
            cfg=cfg,
            result=validated,
            language=lang,
            question_version=qv,
        )
    return validated


_CURRENT_STOP_EVENT: ContextVar[asyncio.Event | None] = ContextVar("_assessment_stop_event", default=None)


async def execute_claim(claim,worker_id,factory,lease_seconds=45,heartbeat_seconds=10,*,stop_event:asyncio.Event|None=None):
    async with factory() as session:
        from app.services.recovery_control import require_normal
        await require_normal(session)
        if not await jobs.heartbeat(session,claim,lease_seconds):return
        run=await session.get(ScoringRun,claim.run_id)
        run_meta = run.meta or {}
        corr_id = getattr(claim, 'correlation_id', '') or run_meta.get('correlation_id') or current_correlation_id()
        trace_hdr = getattr(claim, 'trace_id', '') or run_meta.get('trace_id') or current_trace_id()
        with bind_correlation_context(corr_id, trace_hdr):
            cfg,_,_=await runtime_config(session,claim.workspace_id,require_consent=False)
            cfg = jobs.scoring_config(cfg, run_meta.get('scoring_route', 'default'))
            if run.model_fingerprint!=model_fingerprint(cfg) or run.judge_version!=JUDGE_VERSION:
                await jobs.fail_step(session,claim,AssessmentJudgeError('CONFIG_CHANGED',localized_message('errors.scoring_config_changed_shadow_review')))
                return
            if run.mode == 'PRACTICE' and not is_bank_practice_snapshot(claim.payload):
                from fastapi import HTTPException

                from app.models.learning_feedback import LearningGoal, LearningSubmission
                from app.services.learning_feedback import assert_goal_sources
                submission = await session.scalar(select(LearningSubmission).where(
                    LearningSubmission.scoring_run_id == run.id, LearningSubmission.workspace_id == run.workspace_id))
                goal = await session.get(LearningGoal, submission.goal_id) if submission else None
                try:
                    if goal is None:
                        raise HTTPException(409, localized_message("errors.the_practice_source_link_is_missing_and_needs_review"))
                    await assert_goal_sources(session, await session.get(Workspace, run.workspace_id), goal)
                except HTTPException as error:
                    await jobs.fail_step(session, claim, AssessmentJudgeError('SOURCE_CHANGED', str(error.detail)))
                    return
            step=await session.get(ScoringStep,claim.step_id)
            repair=step.error if step.repair_count else None
            unknown=bool(step.attempts and step.attempts[-1].get('outcome')=='OUTCOME_UNKNOWN')
            local_mirror=OUTBOX_ROOT!=_DEFAULT_OUTBOX_ROOT
            path=outbox_path(str(session.get_bind().url),claim) if local_mirror else None
            prefetched_pg=await recoverable_pg_outbox_in_session(session,claim)
            lease=ConfirmedLease.before_rpc(lease_seconds)
            if not await jobs.heartbeat(session,claim,lease_seconds):return
    active_stop = stop_event or _CURRENT_STOP_EVENT.get()
    if active_stop is not None and active_stop.is_set():
        async with factory() as rel_session:
            await jobs.release_step(rel_session, claim)
        get_logger('careerpilot.assessment_worker').info(
            'assessment.step.released_on_shutdown',
            run_id=claim.run_id,
            step_id=claim.step_id,
            exam_id=claim.exam_id,
        )
        return
    record_path=None
    identity=None
    async def evaluate_and_publish():
        nonlocal record_path,identity
        recovered=None
        if local_mirror and path is not None:
            record_path,recovered=recoverable_outbox(path,claim)
            if recovered is not None:
                identity=outbox_identity(record_path)
        if recovered is None:
            pg_identity,pg_recovered=prefetched_pg
            if pg_recovered is not None:
                recovered=pg_recovered
                identity=pg_identity
        if recovered is not None:
            result=recovered
        else:
            if unknown:
                raise AssessmentJudgeError('OUTCOME_UNKNOWN','调用结果与费用未知，未自动重复调用；请检查后显式重试')
            result=await evaluate(claim,cfg,repair)
            if lease.remaining()<=0:raise LostLease
            identity=await save_pg_outbox(factory,claim,result)
            if local_mirror and path is not None:
                record_path=save_outbox(path,claim,result)
                identity=outbox_identity(record_path)
        lease.publishing=True
        async with factory() as session:
            applied=await jobs.complete_step(session,claim,result,outbox_identity=identity)
        lease.applied=applied
        return applied
    async def renew():
        async with factory() as session:return await jobs.heartbeat(session,claim,lease_seconds)
    with bind_correlation_context(corr_id, trace_hdr):
        try:
            applied=await run_with_lease(evaluate_and_publish(),renew,lease,heartbeat_seconds)
            if applied:
                if record_path is not None:
                    await remove_acknowledged_outbox(factory,record_path,identity)
                get_logger('careerpilot.assessment_worker').info(
                    'assessment.step.completed',
                    run_id=claim.run_id,
                    step_id=claim.step_id,
                    exam_id=claim.exam_id,
                )
        except LostLease:
            pass
        except asyncio.CancelledError:
            try:
                async with asyncio.timeout(2):
                    async with factory() as session:
                        await jobs.fail_step(session,claim,AssessmentJudgeError('OUTCOME_UNKNOWN',
                            '后台任务已中断，调用结果与费用未知；请检查后显式重试'))
            except Exception:
                record_failure(FailureCode.OUTBOX_RETAINED)
        except Exception as exc:
            has_pg_outbox=isinstance(identity,dict) and identity.get('storage')=='postgresql'
            has_local_outbox=record_path is not None or (path is not None and path.exists())
            if (has_local_outbox or has_pg_outbox) and not isinstance(exc,AssessmentJudgeError):
                record_failure(FailureCode.OUTBOX_RETAINED)
            else:
                async with factory() as session:await jobs.fail_step(session,claim,exc)


PUBLICATION_MAX_ATTEMPTS=3
PUBLICATION_LEASE_SECONDS=60


def _publication_state(run):
    return deepcopy((run.meta or {}).get('publication') or {'attempt_count':0,'attempts':[]})


def _stop_publication(run,exam,state):
    state.update(status='FAILED',next_retry_at=None,lease_expires_at=None,token=None)
    run.meta={**(run.meta or {}),'publication':state}
    run.status='FAILED';run.error_category='PUBLICATION_FAILED'
    run.error='本次报告发布连续失败，成功评分已保存；可手动重试发布，无需重评成功题目'
    exam.status='SCORING_FAILED';exam.score=None;exam.gained_points=None
    exam.summary={'score':None,'scoring_task_id':run.id,'publication_failed':True,'scoring_failed':[]}


def _begin_publication(run,exam):
    """Reserve a finite durable publication attempt before its transaction.

    This is independent of model attempts. A crashed publisher leaves a lease;
    the next publisher records the unknown outcome and obeys the same bound.
    """
    at=jobs.now();state=_publication_state(run)
    if state.get('status')=='RUNNING':
        expiry=state.get('lease_expires_at')
        if expiry and datetime.fromisoformat(expiry)>at:return None
        state['attempts']=[{**a,'outcome':'OUTCOME_UNKNOWN','ended_at':at.isoformat()}
            if a.get('token')==state.get('token') else a for a in state.get('attempts',[])]
    retry=state.get('next_retry_at')
    if retry and datetime.fromisoformat(retry)>at:return None
    if state.get('attempt_count',0)>=PUBLICATION_MAX_ATTEMPTS:
        _stop_publication(run,exam,state);return None
    token=uuid4().hex;count=state.get('attempt_count',0)+1
    state.update(status='RUNNING',attempt_count=count,token=token,next_retry_at=None,
                 lease_expires_at=(at+timedelta(seconds=PUBLICATION_LEASE_SECONDS)).isoformat())
    state['attempts']=[*state.get('attempts',[]),{'attempt':count,'token':token,'outcome':'RUNNING','at':at.isoformat()}]
    run.meta={**(run.meta or {}),'publication':state};run.status='RUNNING';run.updated_at=at
    return token


async def _record_publication_failure(factory,run_id,token):
    async with factory() as session:
        run,exam=await jobs.lock_run(session,run_id)
        if not run or run.status not in jobs.ACTIVE:return
        state=_publication_state(run)
        if state.get('token')!=token:return
        at=jobs.now()
        state['attempts']=[{**a,'outcome':'PUBLICATION_FAILED','ended_at':at.isoformat()}
            if a.get('token')==token else a for a in state.get('attempts',[])]
        if state['attempt_count']>=PUBLICATION_MAX_ATTEMPTS:
            _stop_publication(run,exam,state)
        else:
            retry=at+timedelta(seconds=min(120,5*2**state['attempt_count']))
            state.update(status='RETRY_WAIT',next_retry_at=retry.isoformat(),token=None,lease_expires_at=None)
            run.meta={**(run.meta or {}),'publication':state};run.status='RETRY_WAIT'
            run.error_category='PUBLICATION_FAILED';run.error='报告发布暂时失败，成功评分已保存；稍后仅重试发布'
            exam.status='SCORING_RETRY_WAIT';exam.score=None;exam.gained_points=None
            exam.summary={'score':None,'scoring_task_id':run.id,'publication_failed':True,'scoring_failed':[]}
        run.updated_at=at
        await session.commit()


async def _publish(factory,run_id,token):
    async with factory() as session:
        run,exam=await jobs.lock_run(session,run_id)
        if not run or run.status not in jobs.ACTIVE:return
        publication=_publication_state(run)
        if (publication.get('token')!=token or publication.get('status')!='RUNNING'
                or datetime.fromisoformat(publication['lease_expires_at'])<=jobs.now()):return
        if run.mode not in ('OFFICIAL', 'PRACTICE'):
            run.status='NEEDS_REVIEW';run.error_category='NON_OFFICIAL_PUBLICATION'
            run.error=localized_message('errors.non_official_publication_no_auto_publish');await session.commit();return
        if exam.active_scoring_run_id!=run.id or exam.scoring_generation!=run.generation or exam.status=='ABORTED':
            run.status='CANCELLED';await session.commit();return
        rows=(await session.scalars(select(ScoringStep).where(ScoringStep.run_id==run.id)
            .order_by(ScoringStep.order_no).with_for_update())).all()
        if not rows or any(s.status!='SUCCEEDED' for s in rows):return
        # The complete report and all derived side effects are one transaction.
        # Its finite attempt reservation above remains durable after rollback.
        from app.api.v1 import exams
        by_id={eq.id:eq for eq in exam.questions}
        for step in rows:jobs.apply_result(by_id[step.exam_question_id].answer,step.result_json)
        exam.total_points=sum(s.result_json['max_points'] for s in rows)
        exam.gained_points=sum(s.result_json['points'] for s in rows)
        exam.score=round(100*exam.gained_points/exam.total_points,1) if exam.total_points else 0
        ws=await session.get(Workspace,run.workspace_id);trace=await session.get(Trace,run.trace_id)
        bank_practice = run.mode == 'PRACTICE' and all(is_bank_practice_snapshot(s.input_json) for s in rows)
        if run.mode == 'PRACTICE':
            if bank_practice:
                exam.status = 'COMPLETED'
                exam.completed_at = jobs.now()
                exam.summary = {'mode': 'PRACTICE', 'mastery_updated': False}
                from app.services.task_memory import sync_exam_completion_memory
                await sync_exam_completion_memory(session, ws.id)
            else:
                from app.services.learning_feedback import publish_practice
                await publish_practice(session, ws, exam, run, rows)
            from app.services.tracing import finish_trace
            await finish_trace(session, trace, 'SUCCESS', 0)
        else:
            await exams._finalize_exam(session,ws,exam,trace,time.perf_counter())
            states=(await session.scalars(select(SkillState).where(SkillState.workspace_id==ws.id))).all()
            session.add(CompetencySnapshot(workspace_id=ws.id,trigger='exam_completed',trigger_ref=f'scoring:{run.id}',
                evidence_count=sum(s.evidence_coverage or 0 for s in states),model_version='observation-v2-heuristic',
                skills=[{k:getattr(s,k) for k in ('skill_id','estimated_level','confidence','status','evidence_coverage','model_version')} for s in states]))
        run.status='COMPLETED';run.completed_at=jobs.now();run.error=None;run.error_category=None
        publication['attempts']=[{**a,'outcome':'SUCCEEDED','ended_at':jobs.now().isoformat()}
            if a.get('token')==token else a for a in publication.get('attempts',[])]
        publication.update(status='COMPLETED',token=None,lease_expires_at=None,next_retry_at=None)
        run.meta={**(run.meta or {}),'publication':publication}
        await session.flush()
        run.report=({'mode':'PRACTICE','exam_id':exam.id,'mastery_updated':False,
            'submission_id':(exam.summary or {}).get('submission_id'),
            'questions':[s.result_json for s in rows]} if run.mode == 'PRACTICE' and not bank_practice
            else deepcopy(await exams._exam_report(session,ws,exam.id)))
        await session.commit()


async def reconcile(factory):
    async with factory() as session:
        from app.services.recovery_control import require_normal
        await require_normal(session)
        ids=(await session.scalars(select(ScoringRun.id).where(ScoringRun.status.in_(jobs.ACTIVE)))).all()
    for run_id in ids:
        publication_token=None
        async with factory() as session:
            run,exam=await jobs.lock_run(session,run_id)
            if not run or run.status not in jobs.ACTIVE:continue
            if run.mode not in ('OFFICIAL', 'PRACTICE'):
                run.status='NEEDS_REVIEW';run.error_category='NON_OFFICIAL_PUBLICATION'
                run.error=localized_message('errors.non_official_publication_no_auto_publish');await session.commit();continue
            if exam.active_scoring_run_id!=run.id or exam.scoring_generation!=run.generation or exam.status=='ABORTED':
                run.status='CANCELLED';await session.commit();continue
            rows=(await session.scalars(select(ScoringStep).where(ScoringStep.run_id==run.id)
                .order_by(ScoringStep.order_no).with_for_update())).all()
            if not rows:continue
            pending=[s for s in rows if s.status in ('QUEUED','RUNNING','RETRY_WAIT')]
            if pending:
                waiting=all(s.status=='RETRY_WAIT' for s in pending)
                run.status='RETRY_WAIT' if waiting else 'RUNNING'
                exam.status='SCORING_RETRY_WAIT' if waiting else 'SCORING'
                await session.commit();continue
            failed=[s for s in rows if s.status!='SUCCEEDED']
            if failed:
                review=any(s.error_category in ('INVALID_JSON','INVALID_SCHEMA','INVALID_QUOTE','INVALID_CITATION','INVALID_RESPONSE','OUTPUT_TRUNCATED') for s in failed)
                run.status='NEEDS_REVIEW' if review else 'FAILED';exam.status='NEEDS_REVIEW' if review else 'SCORING_FAILED'
                run.error_category=failed[0].error_category;run.error=failed[0].error
                exam.score=None;exam.gained_points=None
                exam.summary={'score':None,'scoring_failed':[s.order_no for s in failed],'scoring_task_id':run.id}
                await session.commit();continue
            publication_token=_begin_publication(run,exam)
            await session.commit()
        if publication_token:
            try:
                await _publish(factory,run_id,publication_token)
            except Exception:
                # Never expose SQL parameters, private responses or exception text.
                try:await _record_publication_failure(factory,run_id,publication_token)
                except Exception:log.warning('grading publication recovery pending run=%s; durable lease retained',run_id)
