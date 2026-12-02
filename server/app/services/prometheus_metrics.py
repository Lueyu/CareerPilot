"""Prometheus /metrics exporter for HTTP, LLM & worker queue telemetry (G2)."""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger("careerpilot.prometheus")

PROMETHEUS_REGISTRY = CollectorRegistry(auto_describe=True)

_PATH_ID_RE = re.compile(
    r"/(?:\d+|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{12,}|[A-Z]{1,8}-[A-Za-z0-9]{4,})(?=/|$)"
)

HTTP_REQUESTS_TOTAL = Counter(
    "careerpilot_http_requests_total",
    "Total HTTP requests processed by CareerPilot",
    ["method", "path", "status"],
    registry=PROMETHEUS_REGISTRY,
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "careerpilot_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
    registry=PROMETHEUS_REGISTRY,
)

LLM_REQUESTS_TOTAL = Counter(
    "careerpilot_llm_requests_total",
    "Total LLM provider calls recorded by AgentAdapter",
    ["provider", "model", "kind", "status"],
    registry=PROMETHEUS_REGISTRY,
)

LLM_DURATION_SECONDS = Histogram(
    "careerpilot_llm_duration_seconds",
    "End-to-end LLM completion latency in seconds",
    ["provider", "model"],
    buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 45.0, 90.0),
    registry=PROMETHEUS_REGISTRY,
)

LLM_TTFT_SECONDS = Histogram(
    "careerpilot_llm_ttft_seconds",
    "Time to first token (TTFT) for LLM streaming calls in seconds",
    ["provider", "model"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 15.0),
    registry=PROMETHEUS_REGISTRY,
)

LLM_TOKENS_TOTAL = Counter(
    "careerpilot_llm_tokens_total",
    "LLM token volume broken down by prompt, completion, and cached tokens",
    ["provider", "model", "token_type"],
    registry=PROMETHEUS_REGISTRY,
)

LLM_CACHE_SAVINGS_CNY_TOTAL = Counter(
    "careerpilot_llm_cache_savings_cny_total",
    "Cumulative estimated prefix/KV cache cost savings in CNY",
    ["provider", "model"],
    registry=PROMETHEUS_REGISTRY,
)

LLM_ERRORS_TOTAL = Counter(
    "careerpilot_llm_errors_total",
    "Total failed LLM calls grouped by provider and error kind",
    ["provider", "error_kind"],
    registry=PROMETHEUS_REGISTRY,
)

WORKER_QUEUE_DEPTH = Gauge(
    "careerpilot_worker_queue_depth",
    "Current background worker step count by queue and status",
    ["queue", "status"],
    registry=PROMETHEUS_REGISTRY,
)

WORKER_QUEUE_OLDEST_AGE_SECONDS = Gauge(
    "careerpilot_worker_queue_oldest_age_seconds",
    "Age in seconds of the oldest active/queued item in each worker queue",
    ["queue"],
    registry=PROMETHEUS_REGISTRY,
)


def normalize_http_path(scope: Mapping[str, Any], status_code: int | None = None) -> str:
    """Return a bounded, templated route path to prevent Prometheus label cardinality explosions."""
    route = scope.get("route")
    route_path = getattr(route, "path", None) if route is not None else None
    if route_path is None and status_code == 404:
        return "/__unmatched__"
    raw = str(route_path or scope.get("path") or "/")
    templated = _PATH_ID_RE.sub("/{id}", raw)
    return templated[:120]


def record_http_request(method: str, path: str, status_code: int, duration_seconds: float) -> None:
    try:
        m = (method or "GET").upper()[:12]
        p = (path or "/")[:120]
        s = str(int(status_code or 500))
        dur = max(0.0, float(duration_seconds))
        HTTP_REQUESTS_TOTAL.labels(method=m, path=p, status=s).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(method=m, path=p).observe(dur)
    except Exception:
        pass


def record_llm_call(
    *,
    provider: str | None,
    model: str | None,
    kind: str | None,
    ok: bool,
    duration_ms: int | float,
    ttft_ms: int | float | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    cached_tokens: int = 0,
    cache_savings_cny: float | None = None,
    error_kind: str | None = None,
) -> None:
    try:
        prov = (provider or "unknown")[:48]
        mod = (model or "unknown")[:80]
        k = (kind or "llm")[:48]
        status = "ok" if ok else "error"
        LLM_REQUESTS_TOTAL.labels(provider=prov, model=mod, kind=k, status=status).inc()
        LLM_DURATION_SECONDS.labels(provider=prov, model=mod).observe(max(0.0, float(duration_ms or 0) / 1000.0))
        if ttft_ms is not None and float(ttft_ms) >= 0:
            LLM_TTFT_SECONDS.labels(provider=prov, model=mod).observe(float(ttft_ms) / 1000.0)
        if prompt_tokens and prompt_tokens > 0:
            LLM_TOKENS_TOTAL.labels(provider=prov, model=mod, token_type="prompt").inc(int(prompt_tokens))
        if completion_tokens and completion_tokens > 0:
            LLM_TOKENS_TOTAL.labels(provider=prov, model=mod, token_type="completion").inc(int(completion_tokens))
        if cached_tokens and cached_tokens > 0:
            LLM_TOKENS_TOTAL.labels(provider=prov, model=mod, token_type="cached").inc(int(cached_tokens))
        if cache_savings_cny and cache_savings_cny > 0:
            LLM_CACHE_SAVINGS_CNY_TOTAL.labels(provider=prov, model=mod).inc(float(cache_savings_cny))
        if not ok:
            LLM_ERRORS_TOTAL.labels(provider=prov, error_kind=(error_kind or "unknown")[:48]).inc()
    except Exception:
        pass


_QUEUE_STATUSES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("assessment_scoring", ("QUEUED", "RUNNING", "RETRY_WAIT", "FAILED")),
    ("project_analysis", ("QUEUED", "RUNNING", "RETRY_WAIT", "FAILED")),
    ("podcast_episodes", ("generating", "draft", "synthesizing", "script_failed", "audio_failed")),
)


_QUEUE_STATUS_MAP: dict[str, tuple[str, ...]] = dict(_QUEUE_STATUSES)


async def refresh_queue_metrics(session: AsyncSession) -> None:
    """Query bounded queue depth and oldest pending age directly from PostgreSQL."""
    # Stage results locally before publishing synchronously so concurrent scrapes never see torn resets.
    depths: dict[str, dict[str, float]] = {
        q_name: {st: 0.0 for st in statuses} for q_name, statuses in _QUEUE_STATUSES
    }
    ages: dict[str, float] = {q_name: 0.0 for q_name, _ in _QUEUE_STATUSES}

    try:
        from app.models.assessment import ScoringStep

        allowed = _QUEUE_STATUS_MAP["assessment_scoring"]
        async with session.begin_nested():
            await session.execute(text("SET LOCAL lock_timeout = '1s'"))
            rows = (
                await session.execute(
                    select(ScoringStep.status, func.count())
                    .where(ScoringStep.status.in_(allowed))
                    .group_by(ScoringStep.status)
                )
            ).all()
            for st, cnt in rows:
                depths["assessment_scoring"][str(st)] = float(cnt)
            oldest_age = await session.scalar(
                select(func.extract("epoch", func.now() - func.min(ScoringStep.created_at))).where(
                    ScoringStep.status.in_(("QUEUED", "RUNNING", "RETRY_WAIT"))
                )
            )
            ages["assessment_scoring"] = max(0.0, float(oldest_age)) if oldest_age is not None else 0.0
    except Exception as exc:
        logger.debug("assessment_scoring queue scrape skipped (%s)", type(exc).__name__)

    try:
        from app.models.project_analysis import AnalysisStep

        allowed = _QUEUE_STATUS_MAP["project_analysis"]
        async with session.begin_nested():
            await session.execute(text("SET LOCAL lock_timeout = '1s'"))
            rows = (
                await session.execute(
                    select(AnalysisStep.status, func.count())
                    .where(AnalysisStep.status.in_(allowed))
                    .group_by(AnalysisStep.status)
                )
            ).all()
            for st, cnt in rows:
                depths["project_analysis"][str(st)] = float(cnt)
            oldest_age = await session.scalar(
                select(func.extract("epoch", func.now() - func.min(AnalysisStep.updated_at))).where(
                    AnalysisStep.status.in_(("QUEUED", "RUNNING", "RETRY_WAIT"))
                )
            )
            ages["project_analysis"] = max(0.0, float(oldest_age)) if oldest_age is not None else 0.0
    except Exception as exc:
        logger.debug("project_analysis queue scrape skipped (%s)", type(exc).__name__)

    try:
        from app.models.podcast import PodcastEpisode

        allowed = _QUEUE_STATUS_MAP["podcast_episodes"]
        async with session.begin_nested():
            await session.execute(text("SET LOCAL lock_timeout = '1s'"))
            rows = (
                await session.execute(
                    select(PodcastEpisode.status, func.count())
                    .where(PodcastEpisode.status.in_(allowed))
                    .group_by(PodcastEpisode.status)
                )
            ).all()
            for st, cnt in rows:
                depths["podcast_episodes"][str(st)] = float(cnt)
            oldest_lease = await session.scalar(
                select(func.extract("epoch", func.now() - func.min(PodcastEpisode.lease_until))).where(
                    PodcastEpisode.status.in_(("generating", "synthesizing")),
                    PodcastEpisode.lease_until.is_not(None),
                )
            )
            ages["podcast_episodes"] = max(0.0, float(oldest_lease)) if oldest_lease is not None else 0.0
    except Exception as exc:
        logger.debug("podcast_episodes queue scrape skipped (%s)", type(exc).__name__)

    for q_name, statuses in _QUEUE_STATUSES:
        WORKER_QUEUE_OLDEST_AGE_SECONDS.labels(queue=q_name).set(ages[q_name])
        for st in statuses:
            WORKER_QUEUE_DEPTH.labels(queue=q_name, status=st).set(depths[q_name][st])


async def render_prometheus_metrics(session: AsyncSession | None = None) -> tuple[bytes, str]:
    if session is not None:
        await refresh_queue_metrics(session)
    return generate_latest(PROMETHEUS_REGISTRY), CONTENT_TYPE_LATEST
