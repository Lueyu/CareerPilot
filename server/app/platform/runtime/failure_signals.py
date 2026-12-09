"""Bounded, process-local failure counts. Never accepts exception or user text."""
import logging
import os
from enum import StrEnum


class FailureCode(StrEnum):
    ALERT_COLLECT = 'alert_collect_failed'
    ALERT_STATE = 'alert_state_failed'
    ALERT_SEND = 'alert_send_failed'
    ALERT_UNCERTAIN = 'alert_send_uncertain'
    OPS_TELEMETRY = 'ops_telemetry_read'
    OPS_AGENT = 'ops_agent_read'
    OPS_ENGINE = 'ops_engine_read'
    OPS_QUALITY = 'ops_quality_read'
    OPS_TREND = 'ops_trend_read'
    OPS_USERS = 'ops_trend_users_read'
    OPS_DATABASE = 'ops_database_read'
    OPS_WORKER = 'ops_worker_read'
    OPS_CONFIG = 'ops_config_read'
    CONFIG_DENIED = 'llm_config_denied'
    CONFIG_READ = 'llm_config_read'
    SPAN_WRITE = 'llm_span_write'
    METRIC_WRITE = 'llm_metric_write'
    ADAPTER_FAILED = 'llm_adapter_failed'
    LEASE_TRANSIENT = 'lease_renewal_transient'
    LEASE_LOST = 'lease_ownership_lost'
    LEASE_EXPIRED = 'lease_confirmed_window_expired'
    KEEPER_FAILED = 'lease_keeper_failed'
    CLEANUP_PENDING = 'lease_cleanup_pending'
    WORKER_BEAT = 'worker_presence_write'
    OUTBOX_RETAINED = 'outbox_retained'
    OUTBOX_INVALID = 'outbox_invalid'
    OUTBOX_CLEANUP = 'outbox_cleanup_failed'
    NOTE_FAILED = 'note_generation_failed'
    DIAGNOSTIC_WRITE = 'diagnostic_write_failed'
    RSI_FEEDBACK = 'rsi_feedback_failed'
    RSI_EVAL_ENQUEUE = 'rsi_eval_enqueue_failed'
    RSI_EVAL_RUN = 'rsi_eval_run_failed'
    RSI_JUDGE_FUSE = 'rsi_judge_fuse_tripped'
    RSI_OVERRIDE = 'rsi_override_failed'
    RSI_WATCHDOG = 'rsi_watchdog_failed'
    WORKER_METRICS_FLUSH = 'worker_metrics_flush_failed'


MAX_COUNT = 2**31 - 1
_counts = dict.fromkeys(FailureCode, 0)
_log = logging.getLogger('interviewbuddy.failures')


def record_failure(code: FailureCode) -> None:
    if not isinstance(code, FailureCode):
        raise TypeError('failure code must be registered')
    _counts[code] = min(MAX_COUNT, _counts[code] + 1)
    _log.warning('failure_code=%s count=%d', code.value, _counts[code])


def failure_snapshot() -> dict:
    return {'scope': 'current_process_since_start', 'process_id': os.getpid(),
            'count_limit': MAX_COUNT, 'counts': {code.value: count for code, count in _counts.items()}}
