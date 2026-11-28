"""Five scoped evidence populations. UNKNOWN is never a healthy measurement."""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

from sqlalchemy import Numeric, cast, func, select

from app.models import (
    AgentMetric,
    AnalysisStep,
    Exam,
    Project,
    ProjectAnalysis,
    ScoringRun,
    ScoringStep,
    WorkerHeartbeat,
)
from app.models.private_model import PrivateModelCall
from app.models.study_notes import StudyNoteJob
from app.services.private_model_billing import CHINA, NANO_CNY, money


class ObservationState(StrEnum):
    OK = 'OK'
    ALERT = 'ALERT'
    UNKNOWN = 'UNKNOWN'


@dataclass(frozen=True)
class Observation:
    monitor: str
    state: ObservationState
    observed_at: datetime
    reason: str
    facts: dict


def measured(key, at, unhealthy, reason, facts):
    return Observation(key, ObservationState.ALERT if unhealthy else ObservationState.OK, at, reason, facts)


def unknown(key, at, reason, facts=None):
    return Observation(key, ObservationState.UNKNOWN, at, reason, facts or {})


async def heartbeat(db, cfg, at):
    seen = await db.scalar(select(func.max(WorkerHeartbeat.last_seen_at)).where(
        WorkerHeartbeat.role == cfg.expected_role, WorkerHeartbeat.deployment == cfg.deployment))
    if seen is None:
        return unknown('heartbeat', at, 'heartbeat_missing')
    if seen > at:
        return unknown('heartbeat', at, 'heartbeat_future')
    age = int((at - seen).total_seconds())
    return measured('heartbeat', at, age >= cfg.heartbeat_max_seconds, 'heartbeat_age', {'age_seconds': age})


async def queue(db, cfg, at):
    active = ('QUEUED', 'RUNNING', 'RETRY_WAIT')
    waiting = ('QUEUED', 'RETRY_WAIT')
    queries = (
        select(func.count(), func.min(AnalysisStep.updated_at), func.max(AnalysisStep.updated_at)).select_from(AnalysisStep).join(
            ProjectAnalysis, AnalysisStep.run_id == ProjectAnalysis.id).join(Project, AnalysisStep.project_id == Project.id)
        .where(AnalysisStep.status.in_(waiting), ProjectAnalysis.status.in_(active), Project.archived_at.is_(None),
               ProjectAnalysis.generation == Project.generation),
        select(func.count(), func.min(ScoringStep.created_at), func.max(ScoringStep.created_at)).select_from(ScoringStep).join(ScoringRun).join(
            Exam, ScoringRun.exam_id == Exam.id).where(ScoringStep.status.in_(waiting), ScoringRun.status.in_(active),
            Exam.active_scoring_run_id == ScoringRun.id, Exam.scoring_generation == ScoringRun.generation,
            Exam.status.not_in(('ABORTED', 'COMPLETED'))),
        select(func.count(), func.min(StudyNoteJob.created_at), func.max(StudyNoteJob.created_at)).where(StudyNoteJob.status == 'QUEUED'),
    )
    populations = [tuple((await db.execute(query)).one()) for query in queries]
    count = sum(item[0] for item in populations)
    oldest = min((item[1] for item in populations if item[1] is not None), default=None)
    age = int((at - oldest).total_seconds()) if oldest else None
    facts = {'count': count, 'oldest_seconds': age,
             'project_steps': populations[0][0], 'scoring_steps': populations[1][0], 'note_jobs': populations[2][0]}
    if any(item[2] and item[2] > at for item in populations):
        return unknown('queue', at, 'queue_future', facts)
    return measured('queue', at, count >= cfg.queue_count or (age is not None and age >= cfg.queue_oldest_seconds),
                    'queue_backlog', facts)


def real_metrics():
    return AgentMetric.provider.is_distinct_from('fixture') | AgentMetric.billing_call_id.is_not(None)


async def daily_cost(db, cfg, at):
    today = at.astimezone(CHINA).date()
    yesterday = today - timedelta(days=1)
    days = {}
    for day in (yesterday, today):
        row = (await db.execute(select(
            func.count(),
            func.coalesce(func.sum(PrivateModelCall.actual_nano_cny).filter(PrivateModelCall.state == 'SETTLED'), 0),
            func.coalesce(func.sum(PrivateModelCall.charged_nano_cny).filter(PrivateModelCall.state == 'RESERVED'), 0),
            func.coalesce(func.sum(PrivateModelCall.charged_nano_cny).filter(PrivateModelCall.state == 'UNKNOWN'), 0),
            func.count().filter(PrivateModelCall.state != 'SETTLED'),
        ).where(PrivateModelCall.day == day))).one()
        start = datetime.combine(day, datetime.min.time(), CHINA)
        end = min(start + timedelta(days=1), at)
        estimate, unpriced, metrics = (await db.execute(select(
            func.coalesce(func.sum(cast(AgentMetric.cost_cny, Numeric(30, 9)) * NANO_CNY).filter(
                AgentMetric.cost_basis == 'configured_price', AgentMetric.cost_cny >= 0), 0),
            func.count().filter((AgentMetric.cost_basis != 'configured_price') | AgentMetric.cost_cny.is_(None)
                                | (AgentMetric.cost_cny < 0)), func.count(),
        ).where(real_metrics(), AgentMetric.billing_call_id.is_(None),
                AgentMetric.created_at >= start, AgentMetric.created_at < end))).one()
        days[day] = {'known_nano_cny': int(row[1]), 'estimated_nano_cny': int(estimate),
                     'reserved_nano_cny': int(row[2]), 'unknown_exposure_nano_cny': int(row[3]),
                     'unsettled_calls': row[4], 'unpriced_calls': unpriced, 'calls': row[0] + metrics}
    current, prior = days[today], days[yesterday]
    exposure = sum(current[k] for k in ('known_nano_cny', 'estimated_nano_cny', 'reserved_nano_cny',
                                      'unknown_exposure_nano_cny'))
    denominator = prior['known_nano_cny'] + prior['estimated_nano_cny']
    complete = not any(day['unsettled_calls'] or day['unpriced_calls'] for day in days.values())
    ratio = ((current['known_nano_cny'] + current['estimated_nano_cny']) * 100 // denominator
             if denominator > 0 and complete else None)
    facts = {'coverage': 'private_model_ledger_and_unlinked_adapter_estimates',
             'today': current, 'previous_day': prior, 'ratio_percent': ratio, 'exposure_nano_cny': exposure,
             'current_day_partial': True, 'timezone_offset_hours': 8}
    if exposure >= money(cfg.daily_cap_cny) or (ratio is not None and ratio >= cfg.daily_ratio_percent):
        return measured('daily_cost', at, True, 'daily_cost_threshold', facts)
    if ratio is None:
        return unknown('daily_cost', at, 'cost_ratio_na_or_usage_unknown', facts)
    return measured('daily_cost', at, False, 'daily_cost_below_threshold', facts)


async def model_errors(db, cfg, at):
    total, errors = (await db.execute(select(func.count(), func.count().filter(AgentMetric.ok.is_(False))).where(
        real_metrics(), AgentMetric.created_at >= at - timedelta(seconds=cfg.error_window_seconds),
        AgentMetric.created_at <= at))).one()
    facts = {'coverage': 'persisted_adapter_outcomes_best_effort',
             'recorded_model_calls': total, 'failed_model_calls': errors, 'min_sample': cfg.error_min_sample,
             'window_seconds': cfg.error_window_seconds, 'rate_percent': errors * 100 / total if total else None}
    if total < cfg.error_min_sample:
        return unknown('model_errors', at, 'model_sample_insufficient', facts)
    return measured('model_errors', at, errors * 100 >= cfg.error_percent * total, 'model_error_rate', facts)


def _read_json(path):
    with path.open('rb') as file:
        raw = file.read(65537)
    if len(raw) > 65536:
        raise ValueError
    return json.loads(raw.decode('utf-8-sig'))


def backup_receipt(cfg, at):
    """Only the real F6 producer publishes a bound local-success receipt."""
    if not cfg.backup_receipt:
        return unknown('backup', at, 'backup_not_configured')
    try:
        manifest = _read_json(Path(cfg.backup_receipt))
        if (manifest['owner'] != 'careerpilot-encrypted-backup-v1' or type(manifest['version']) is not int
                or manifest['version'] != 1 or manifest['owner_id'] != cfg.backup_owner_id
                or manifest['source_database'] != cfg.backup_database
                or manifest['status'] != 'ENCRYPTED_LOCAL_VERIFIED'
                or not re.fullmatch('[a-f0-9]{32}', manifest['backup_id'])
                or not re.fullmatch('[a-fA-F0-9]{64}', manifest['manifest_sha256'])):
            raise ValueError
        for name in ('database.dump.age', 'metadata.age'):
            member = manifest['files'][name]
            if (not re.fullmatch('[a-fA-F0-9]{64}', member['sha256']) or type(member['bytes']) is not int
                    or member['bytes'] <= 0):
                raise ValueError
        created = datetime.fromisoformat(manifest['created_at'].replace('Z', '+00:00'))
        completed = datetime.fromisoformat(manifest['completed_at'].replace('Z', '+00:00'))
        if created.tzinfo is None or completed.tzinfo is None or not created <= completed <= at:
            raise ValueError
        age = int((at - created).total_seconds())
        return measured('backup', at, age >= cfg.backup_max_seconds, 'backup_local_age',
                        {'age_seconds': age, 'coverage': 'local_encrypted_publication_receipt',
                         'offsite_status': 'NOT_OBSERVED', 'restore_verified': False})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return unknown('backup', at, 'backup_receipt_invalid')


async def backup(db, cfg, at):
    # A bounded local receipt read; no archive, remote access, or decryption.
    return backup_receipt(cfg, at)


MONITORS = {'heartbeat': heartbeat, 'queue': queue, 'daily_cost': daily_cost,
            'model_errors': model_errors, 'backup': backup}
