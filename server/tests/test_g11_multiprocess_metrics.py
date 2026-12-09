"""Wave 8 G11 tests: Cross-process worker Prometheus /metrics aggregation, dual-role auth & 2-process integration."""
from __future__ import annotations

import secrets
from pathlib import Path

import httpx
import pytest
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.telemetry.metrics import (
    LLM_REQUESTS_TOTAL,
    disable_worker_metric_rollup,
    enable_worker_metric_rollup,
    flush_worker_metric_rollups,
    record_llm_metric_for_prometheus,
    render_prometheus_metrics,
)
from app.api import rate_limits as gate
from app.config import get_settings
from app.db import get_session
from app.main import app
from app.models.auth import AuthAccount, AuthSession, AuthThrottle, DeveloperAccessToken
from app.models.rsi import WorkerMetricRollup
from credential_fixtures import enroll_token


def _parse_samples(payload_text: str) -> dict[str, list[tuple[dict[str, str], float]]]:
    out: dict[str, list[tuple[dict[str, str], float]]] = {}
    for family in text_string_to_metric_families(payload_text):
        for sample in family.samples:
            out.setdefault(sample.name, []).append((dict(sample.labels), float(sample.value)))
    return out


def _sample_value(samples: dict[str, list[tuple[dict[str, str], float]]], name: str, **labels: str) -> float:
    for lbl, val in samples.get(name, []):
        if all(lbl.get(k) == v for k, v in labels.items()):
            return val
    raise AssertionError(f"Metric {name}{labels} not found in {samples.get(name)}")


@pytest.mark.asyncio
async def test_g11_worker_rollup_aggregates_all_fields_without_double_counting(db_session):
    await db_session.execute(delete(WorkerMetricRollup))
    await db_session.commit()

    unique_kind = f"g11_assessment_grade_{secrets.token_hex(4)}"
    unique_provider = f"g11_prov_{secrets.token_hex(3)}"

    enable_worker_metric_rollup("worker-g11-unit-1")
    try:
        record_llm_metric_for_prometheus(
            provider=unique_provider,
            model="deepseek-chat",
            kind=unique_kind,
            ok=True,
            duration_ms=720,
            ttft_ms=160,
            prompt_tokens=1100,
            completion_tokens=250,
            cached_tokens=600,
            cache_savings_cny=0.0019,
        )
        record_llm_metric_for_prometheus(
            provider=unique_provider,
            model="deepseek-chat",
            kind=unique_kind,
            ok=False,
            duration_ms=210,
            error_kind="rate_limit",
        )
        flushed = await flush_worker_metric_rollups(db_session)
        assert flushed == 2
    finally:
        disable_worker_metric_rollup()

    # Worker calls must NOT increment in-process web LLM counters (zero double-counting).
    web_for_provider = [
        s
        for metric in LLM_REQUESTS_TOTAL.collect()
        for s in metric.samples
        if s.name == "interviewbuddy_llm_requests_total" and s.labels.get("provider") == unique_provider
    ]
    assert web_for_provider == []

    # Second distinct worker ID aggregates cumulatively into the same Prometheus gauges.
    enable_worker_metric_rollup("worker-g11-unit-2")
    try:
        record_llm_metric_for_prometheus(
            provider=unique_provider,
            model="deepseek-chat",
            kind="knowledge_index",
            ok=True,
            duration_ms=330,
            ttft_ms=80,
            prompt_tokens=400,
            completion_tokens=90,
            cached_tokens=150,
            cache_savings_cny=0.0005,
        )
        assert await flush_worker_metric_rollups(db_session) == 1
    finally:
        disable_worker_metric_rollup()

    payload, _ = await render_prometheus_metrics(db_session)
    samples = _parse_samples(payload.decode("utf-8"))

    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_requests_total",
        provider=unique_provider,
        model="deepseek-chat",
        kind=unique_kind,
        status="ok",
    ) == 1.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_requests_total",
        provider=unique_provider,
        model="deepseek-chat",
        kind=unique_kind,
        status="error",
    ) == 1.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_requests_total",
        provider=unique_provider,
        model="deepseek-chat",
        kind="knowledge_index",
        status="ok",
    ) == 1.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_tokens_total",
        provider=unique_provider,
        model="deepseek-chat",
        token_type="prompt",
    ) == 1500.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_tokens_total",
        provider=unique_provider,
        model="deepseek-chat",
        token_type="completion",
    ) == 340.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_tokens_total",
        provider=unique_provider,
        model="deepseek-chat",
        token_type="cached",
    ) == 750.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_duration_ms_sum",
        provider=unique_provider,
        model="deepseek-chat",
    ) == 1260.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_ttft_ms_sum",
        provider=unique_provider,
        model="deepseek-chat",
    ) == 240.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_ttft_count",
        provider=unique_provider,
        model="deepseek-chat",
    ) == 2.0
    assert _sample_value(
        samples,
        "interviewbuddy_worker_llm_errors_total",
        provider=unique_provider,
        error_kind="rate_limit",
    ) == 1.0
    assert abs(
        _sample_value(
            samples,
            "interviewbuddy_worker_llm_cache_savings_cny_total",
            provider=unique_provider,
            model="deepseek-chat",
        )
        - 0.0024
    ) < 1e-9


@pytest.mark.asyncio
async def test_g11_metrics_dual_role_auth_and_revocation_matrix(db_session, monkeypatch):
    await db_session.execute(delete(AuthSession))
    await db_session.execute(delete(DeveloperAccessToken))
    await db_session.execute(delete(AuthAccount))
    await db_session.execute(delete(AuthThrottle))
    await db_session.commit()

    cfg = get_settings()
    owner_pat = secrets.token_urlsafe(32)
    monkeypatch.setattr(cfg, "api_token", owner_pat)
    await enroll_token(db_session, owner_pat)
    owner_headers = {"Authorization": f"Bearer {owner_pat}"}

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(gate, "SessionLocal", factory)

    async def override_db():
        async with factory() as s:
            yield s

    monkeypatch.setitem(app.dependency_overrides, get_session, override_db)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as owner_client:
        issue = await owner_client.post(
            "/api/v1/auth/developer-tokens",
            headers=owner_headers,
            json={"note": "g11 dual role auth test", "days": 30},
        )
        assert issue.status_code == 201, issue.text
        dev_token_id = issue.json()["id"]
        dev_token = issue.json()["token"]

        # Unauthenticated -> 401
        r_unauth = await owner_client.get("/metrics")
        assert r_unauth.status_code == 401

        # Owner PAT -> 200 + Cache-Control: no-store
        r_owner = await owner_client.get("/metrics", headers=owner_headers)
        assert r_owner.status_code == 200
        assert r_owner.headers.get("cache-control") == "no-store"

    # Standard account -> 403 DEVELOPER_TIER_REQUIRED
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as std_client:
        r_reg_std = await std_client.post(
            "/api/v1/auth/register",
            json={
                "username": f"g11_std_{secrets.token_hex(3)}",
                "password": "standard-passphrase-2026",
                "account_tier": "standard",
            },
        )
        assert r_reg_std.status_code == 201, r_reg_std.text
        r_std = await std_client.get("/metrics")
        assert r_std.status_code == 403
        assert r_std.json()["detail"]["code"] == "DEVELOPER_TIER_REQUIRED"

    # Developer account -> 200 via cookie AND via Bearer cp_dev_live_... token
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as dev_client:
        r_reg_dev = await dev_client.post(
            "/api/v1/auth/register",
            json={
                "username": f"g11_dev_{secrets.token_hex(3)}",
                "password": "developer-passphrase-2026",
                "account_tier": "developer",
                "developer_token": dev_token,
            },
        )
        assert r_reg_dev.status_code == 201, r_reg_dev.text

        r_dev_cookie = await dev_client.get("/metrics")
        assert r_dev_cookie.status_code == 200
        assert r_dev_cookie.headers.get("cache-control") == "no-store"

        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as tok_client:
            r_dev_bearer = await tok_client.get(
                "/metrics",
                headers={"Authorization": f"Bearer {dev_token}"},
            )
            assert r_dev_bearer.status_code == 200
            assert r_dev_bearer.headers.get("cache-control") == "no-store"

        # Owner revokes developer token -> Bearer returns 403 DEV_TOKEN_REVOKED & cookie returns 401
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as owner_client:
            rev = await owner_client.post(
                f"/api/v1/auth/developer-tokens/{dev_token_id}/revoke",
                headers=owner_headers,
            )
            assert rev.status_code == 200

        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as tok_client:
            r_revoked = await tok_client.get(
                "/metrics",
                headers={"Authorization": f"Bearer {dev_token}"},
            )
            assert r_revoked.status_code == 403
            assert r_revoked.json()["detail"]["code"] == "DEV_TOKEN_REVOKED"

        r_revoked_cookie = await dev_client.get("/metrics")
        assert r_revoked_cookie.status_code == 401


@pytest.mark.asyncio
async def test_g11_real_two_process_worker_and_api_server_integration(tmp_path: Path):
    """End-to-end 2-OS-process verification: real worker subprocess + real uvicorn API subprocess."""
    from acceptance.g11_multiprocess_metrics_verify import run_verification

    receipt_file = tmp_path / "g11-verify-receipt.json"
    receipt = await run_verification(
        base_database_url=get_settings().database_url,
        output_path=receipt_file,
    )
    assert receipt["passed"] is True
    assert receipt["processes"]["distinct_os_processes"] is True
    assert receipt["processes"]["worker_pid"] != receipt["processes"]["api_pid"]
    assert receipt["auth_matrix"]["unauthenticated_status"] == 401
    assert receipt["auth_matrix"]["standard_user_status"] == 403
    assert receipt["auth_matrix"]["developer_cookie_status"] == 200
    assert receipt["auth_matrix"]["developer_bearer_status"] == 200
    assert receipt["auth_matrix"]["owner_pat_status"] == 200
    assert receipt["auth_matrix"]["revoked_developer_bearer_status"] == 403
    assert receipt["auth_matrix"]["revoked_developer_bearer_error_code"] == "DEV_TOKEN_REVOKED"
    assert receipt["developer_and_owner_payloads_match"] is True
    assert receipt["zero_web_llm_double_count"] is True
    assert receipt_file.exists()
