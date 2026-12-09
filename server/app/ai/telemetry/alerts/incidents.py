"""Durable incidents and delivery intents. SMTP acceptance is not inbox delivery."""
import asyncio
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import AlertChannel, AlertCondition, AlertDelivery
from app.ai.telemetry.alerts.observers import MONITORS, RSI_MONITORS, ObservationState, unknown
from app.ai.telemetry.alerts.transport import send_mail
from app.platform.runtime.failure_signals import FailureCode, record_failure
from app.platform.security.feedback_delivery import FeedbackUnavailable, smtp_settings
from app.platform.runtime.recovery_control import require_normal


def utcnow():
    return datetime.now(timezone.utc)


async def _intent(db, row, kind, at):
    await db.execute(insert(AlertDelivery).values(id=uuid4().hex, scope=row.scope, monitor=row.monitor,
        incident_no=row.incident_no, kind=kind, status='PENDING', attempts=0, next_attempt_at=at, updated_at=at)
        .on_conflict_do_nothing(constraint='uq_alert_delivery'))


async def persist(factory, cfg, observation):
    """Evidence-time CAS prevents slow old OK from overwriting newer ALERT."""
    async with factory.begin() as db:
        await require_normal(db)
        await db.execute(insert(AlertCondition).values(scope=cfg.scope, monitor=observation.monitor,
            observation='UNKNOWN', observed_at=datetime(1970, 1, 1, tzinfo=timezone.utc),
            stale_after_seconds=math.ceil(2 * cfg.interval_seconds + cfg.collection_timeout_seconds),
            reason='not_observed', facts={}, incident_state='NORMAL', incident_no=0, policy_hash=cfg.fingerprint)
            .on_conflict_do_nothing())
        row = await db.get(AlertCondition, (cfg.scope, observation.monitor), with_for_update=True)
        if row.policy_hash != cfg.fingerprint:
            raise ValueError('alert scope policy mismatch; use a new scope')
        if observation.observed_at <= row.observed_at:
            return False
        row.observation, row.observed_at = observation.state.value, observation.observed_at
        row.reason, row.facts = observation.reason, observation.facts
        deliveries = (await db.scalars(select(AlertDelivery).where(
            AlertDelivery.scope == row.scope, AlertDelivery.monitor == row.monitor))).all()
        if observation.state == ObservationState.ALERT:
            for delivery in deliveries:
                if delivery.kind == 'RECOVERY' and delivery.status in ('PENDING', 'FAILED'):
                    delivery.status, delivery.updated_at = 'CANCELLED', observation.observed_at
            if row.incident_state == 'NORMAL':
                row.incident_no += 1
                row.incident_state = 'ACTIVE'
                await _intent(db, row, 'ALERT', observation.observed_at)
        elif observation.state == ObservationState.OK:
            row.incident_state = 'NORMAL'
            initial = next((d for d in deliveries if d.incident_no == row.incident_no and d.kind == 'ALERT'), None)
            if initial and initial.status == 'DELIVERED':
                await _intent(db, row, 'RECOVERY', observation.observed_at)
            elif initial and initial.status in ('PENDING', 'FAILED'):
                initial.status, initial.updated_at = 'CANCELLED', observation.observed_at
    return True


def _lock_key(scope, monitor):
    return int.from_bytes(hashlib.sha256(f'G3:{scope}:{monitor}'.encode()).digest()[:8], 'big', signed=True)


async def deliver(factory, cfg, monitor):
    """A live session lock excludes senders across transaction commits."""
    engine = factory.kw['bind']
    key = _lock_key(cfg.scope, monitor)
    async with engine.connect() as connection:
        locked = False
        try:
            locked = await connection.scalar(text('SELECT pg_try_advisory_lock(:key)'), {'key': key})
            await connection.commit()
            if not locked:
                return
            async with AsyncSession(bind=connection, expire_on_commit=False) as db:
                await require_normal(db)
                condition = await db.get(AlertCondition, (cfg.scope, monitor))
                if condition is None or condition.policy_hash != cfg.fingerprint:
                    return
                rows = (await db.scalars(select(AlertDelivery).where(
                    AlertDelivery.scope == cfg.scope, AlertDelivery.monitor == monitor)
                    .order_by(AlertDelivery.incident_no, AlertDelivery.kind))).all()
                for row in rows:
                    if row.status == 'SENDING':
                        row.status, row.error_code, row.updated_at = 'UNCERTAIN', 'sender_ack_lost', utcnow()
                        record_failure(FailureCode.ALERT_UNCERTAIN)
                await db.commit()
                at = utcnow()
                fresh = timedelta(0) <= at - condition.observed_at <= timedelta(seconds=condition.stale_after_seconds)
                if not fresh:
                    return
                for row in rows:
                    if row.status not in ('PENDING', 'FAILED') or row.attempts >= cfg.max_attempts or row.next_attempt_at > at:
                        continue
                    await db.refresh(condition, with_for_update=True)
                    if row.incident_no != condition.incident_no:
                        row.status = 'CANCELLED'
                        await db.commit()
                        continue
                    if row.kind == 'ALERT' and condition.observation != 'ALERT':
                        continue
                    if row.kind == 'RECOVERY':
                        initial = next((d for d in rows if d.incident_no == row.incident_no and d.kind == 'ALERT'), None)
                        if condition.observation != 'OK' or initial is None or initial.status != 'DELIVERED':
                            continue
                    row.status, row.attempts, row.updated_at = 'SENDING', row.attempts + 1, at
                    row.error_code = None
                    await db.commit()
                    body = json.dumps({'monitor': monitor, 'notification': row.kind, 'incident': row.incident_no,
                        'observed_at': condition.observed_at.isoformat(), 'reason': condition.reason,
                        'facts': condition.facts,
                        'delivery_note': 'SMTP acceptance only; no inbox or exactly-once guarantee'}, sort_keys=True)
                    try:
                        status, code = await send_mail(body, f'InterviewBuddy {row.kind} {monitor}', row.id, cfg)
                    except asyncio.CancelledError:
                        row.status, row.error_code, row.updated_at = 'UNCERTAIN', 'sender_cancelled', utcnow()
                        await asyncio.shield(db.commit())
                        raise
                    except Exception:
                        status, code = 'UNCERTAIN', 'sender_failed_unknown'
                    row.status, row.error_code, row.updated_at = status, code, utcnow()
                    row.next_attempt_at = row.updated_at + timedelta(seconds=cfg.retry_seconds)
                    try:
                        await db.commit()
                    except SQLAlchemyError:
                        await db.rollback()
                        await db.refresh(row)
                        row.status, row.error_code, row.updated_at = 'UNCERTAIN', 'smtp_db_ack_unknown', utcnow()
                        await db.commit()
                        status = 'UNCERTAIN'
                    if status != 'DELIVERED':
                        record_failure(FailureCode.ALERT_UNCERTAIN if status == 'UNCERTAIN' else FailureCode.ALERT_SEND)
        finally:
            if locked:
                try:
                    await connection.rollback()
                    await connection.execute(text('SELECT pg_advisory_unlock(:key)'), {'key': key})
                    await connection.commit()
                except Exception:
                    await connection.invalidate()


async def snapshot(db, scope, at=None):
    at = at or utcnow()
    rows = (await db.scalars(select(AlertCondition).where(AlertCondition.scope == scope))).all()
    items = []
    for key in MONITORS:
        row = next((r for r in rows if r.monitor == key), None)
        fresh = bool(row and timedelta(0) <= at - row.observed_at <= timedelta(seconds=row.stale_after_seconds))
        items.append({'monitor': key, 'observation': row.observation if fresh else 'UNKNOWN',
            'reason': row.reason if fresh else 'monitor_not_observed_or_stale',
            'observed_at': row.observed_at.isoformat() if row else None,
            'incident_state': row.incident_state if row else 'NORMAL', 'incident_no': row.incident_no if row else 0,
            'facts': row.facts if fresh else {}})
    deliveries = (await db.scalars(select(AlertDelivery).where(AlertDelivery.scope == scope)
        .order_by(AlertDelivery.updated_at.desc()).limit(100))).all()
    problem = await db.scalar(select(AlertDelivery.id).where(AlertDelivery.scope == scope,
        AlertDelivery.status.in_(('PENDING', 'SENDING', 'FAILED', 'UNCERTAIN'))).limit(1))
    channel = await db.get(AlertChannel, scope)
    channel_fresh = bool(channel and timedelta(0) <= at-channel.checked_at <= timedelta(seconds=channel.stale_after_seconds))
    readiness = channel.readiness if channel_fresh else 'UNKNOWN'
    health = ('ALERT' if any(i['incident_state'] == 'ACTIVE' for i in items)
              else 'UNKNOWN' if problem or readiness != 'READY' or any(i['observation'] == 'UNKNOWN' for i in items) else 'OK')
    return {'scope': scope, 'health': health, 'delivery_problem': bool(problem), 'monitors': items,
        'notification_readiness': readiness,
        'notification_reason': channel.reason if channel_fresh else 'channel_not_checked_or_stale',
        'delivery_semantics': 'DELIVERED means SMTP acceptance acknowledged, not inbox delivery',
        'deliveries': [{'id': r.id, 'monitor': r.monitor, 'incident_no': r.incident_no, 'kind': r.kind,
                        'status': r.status, 'attempts': r.attempts, 'error_code': r.error_code,
                        'next_attempt_at': r.next_attempt_at.isoformat()} for r in deliveries]}


async def tick(factory, cfg, *, stop=None):
    failed = False
    at = utcnow()
    try:
        async with factory() as db:
            await require_normal(db)
        try:
            smtp_settings(loopback_test=cfg.smtp_loopback_test)
            channel_ready = True
        except FeedbackUnavailable:
            channel_ready = False
            record_failure(FailureCode.ALERT_SEND)
        async with factory.begin() as db:
            values = {'scope': cfg.scope, 'checked_at': at,
                      'stale_after_seconds': math.ceil(2*cfg.interval_seconds+cfg.collection_timeout_seconds),
                      'readiness': 'READY' if channel_ready else 'UNKNOWN',
                      'reason': 'smtp_declared_connectivity_unverified' if channel_ready else 'smtp_configuration_unavailable'}
            await db.execute(insert(AlertChannel).values(**values).on_conflict_do_update(
                index_elements=['scope'], set_=values, where=AlertChannel.checked_at < at))
        for key, collect in MONITORS.items():
            if stop is not None and stop.is_set():
                break
            try:
                async with asyncio.timeout(cfg.collection_timeout_seconds):
                    async with factory() as db:
                        observation = await collect(db, cfg, at)
            except Exception:
                record_failure(FailureCode.ALERT_COLLECT)
                observation = unknown(key, at, 'collector_failed')
            try:
                async with asyncio.timeout(cfg.collection_timeout_seconds):
                    await persist(factory, cfg, observation)
                if channel_ready:
                    async with asyncio.timeout(cfg.collection_timeout_seconds + cfg.smtp_timeout_seconds + 5):
                        await deliver(factory, cfg, key)
            except Exception:
                failed = True
                record_failure(FailureCode.ALERT_STATE)
        # Fail-open secondary pass for RSI observers (preserves G3 5-monitor core contract in snapshot())
        for key, collect in RSI_MONITORS.items():
            if stop is not None and stop.is_set():
                break
            try:
                async with asyncio.timeout(cfg.collection_timeout_seconds):
                    async with factory() as db:
                        rsi_obs = await collect(db, cfg, at)
                async with asyncio.timeout(cfg.collection_timeout_seconds):
                    await persist(factory, cfg, rsi_obs)
                if channel_ready:
                    async with asyncio.timeout(cfg.collection_timeout_seconds + cfg.smtp_timeout_seconds + 5):
                        await deliver(factory, cfg, key)
            except Exception:
                record_failure(FailureCode.RSI_WATCHDOG)
        if failed:
            async with factory.begin() as db:
                channel = await db.get(AlertChannel, cfg.scope, with_for_update=True)
                if channel and channel.checked_at <= at:
                    channel.readiness, channel.reason = 'UNKNOWN', 'monitor_state_write_failed'
        async with factory() as db:
            result = await snapshot(db, cfg.scope)
        result['exit_code'] = 2 if failed or result['health'] != 'OK' else 0
        return result
    except Exception:
        record_failure(FailureCode.ALERT_STATE)
        return {'scope': cfg.scope, 'health': 'UNKNOWN', 'exit_code': 2, 'reason': 'monitor_state_unavailable'}
