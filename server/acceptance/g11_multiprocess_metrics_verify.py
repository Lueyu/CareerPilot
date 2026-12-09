"""G11 Real 2-Process Cross-Process Worker Prometheus /metrics & Dual-Role Auth Verification.

Spawns two distinct OS processes pointing at the same fresh isolated PostgreSQL *_test DB:
1. Standalone worker subprocess -> enables `enable_worker_metric_rollup`, records LLM calls via
   `record_llm_metric_for_prometheus` across `assessment_grade`, `project_analysis`, `knowledge_index`,
   and flushes via `flush_worker_metric_rollups`.
2. FastAPI/uvicorn API server subprocess -> serves `GET /metrics` on an ephemeral 127.0.0.1 port.

Verifies:
- Unauthenticated GET /metrics -> 401
- Standard user cookie -> 403 DEVELOPER_TIER_REQUIRED
- Developer user (cookie + Bearer token) -> 200, Cache-Control: no-store, exact non-zero worker metrics
- Owner PAT -> 200, identical non-zero worker metrics, zero double-counting in web `interviewbuddy_llm_*`
- Revoked developer token -> 403 DEV_TOKEN_REVOKED (and purged developer cookie -> 401)
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import asyncpg
import httpx
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_DIR.parent
DEFAULT_RECEIPT_PATH = REPO_ROOT / "docs" / "benchmarks" / "g11-multiprocess-metrics-20261207.json"

if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))


WORKER_SUBPROCESS_CODE = r"""
import asyncio
import json
import os
import sys

from app.ai.telemetry.metrics import (
    LLM_REQUESTS_TOTAL,
    disable_worker_metric_rollup,
    enable_worker_metric_rollup,
    flush_worker_metric_rollups,
    record_llm_metric_for_prometheus,
)
from app.db import SessionLocal, engine


async def main() -> None:
    worker_id = os.environ["G11_WORKER_ID"]
    enable_worker_metric_rollup(worker_id)
    try:
        record_llm_metric_for_prometheus(
            provider="deepseek",
            model="deepseek-chat",
            kind="assessment_grade",
            ok=True,
            duration_ms=640,
            ttft_ms=145,
            prompt_tokens=1200,
            completion_tokens=320,
            cached_tokens=800,
            cache_savings_cny=0.0024,
        )
        record_llm_metric_for_prometheus(
            provider="deepseek",
            model="deepseek-chat",
            kind="assessment_grade",
            ok=False,
            duration_ms=180,
            error_kind="timeout",
        )
        record_llm_metric_for_prometheus(
            provider="deepseek",
            model="deepseek-chat",
            kind="project_analysis",
            ok=True,
            duration_ms=1250,
            ttft_ms=260,
            prompt_tokens=2400,
            completion_tokens=680,
            cached_tokens=1600,
            cache_savings_cny=0.0048,
        )
        record_llm_metric_for_prometheus(
            provider="zhipu",
            model="glm-4-flash",
            kind="knowledge_index",
            ok=True,
            duration_ms=410,
            ttft_ms=95,
            prompt_tokens=900,
            completion_tokens=150,
            cached_tokens=300,
            cache_savings_cny=0.0006,
        )
        web_samples = [
            s for metric in LLM_REQUESTS_TOTAL.collect() for s in metric.samples if s.name == "interviewbuddy_llm_requests_total"
        ]
        if web_samples:
            raise RuntimeError(f"Expected 0 web-counter increments inside worker, got {web_samples}")
        async with SessionLocal() as session:
            flushed = await flush_worker_metric_rollups(session)
    finally:
        disable_worker_metric_rollup()
        await engine.dispose()

    print(json.dumps({
        "worker_pid": os.getpid(),
        "worker_id": worker_id,
        "flushed_buckets": flushed,
    }))


asyncio.run(main())
"""


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _parse_prometheus_samples(payload_text: str) -> dict[str, list[dict[str, Any]]]:
    parsed: dict[str, list[dict[str, Any]]] = {}
    for family in text_string_to_metric_families(payload_text):
        for sample in family.samples:
            parsed.setdefault(sample.name, []).append(
                {"labels": dict(sample.labels), "value": float(sample.value)}
            )
    return parsed


def _find_sample(samples: dict[str, list[dict[str, Any]]], metric_name: str, **labels: str) -> float:
    for item in samples.get(metric_name, []):
        if all(item["labels"].get(k) == v for k, v in labels.items()):
            return float(item["value"])
    raise AssertionError(f"Missing sample {metric_name}{labels}; got {samples.get(metric_name)}")


def _assert_expected_worker_metrics(samples: dict[str, list[dict[str, Any]]]) -> dict[str, float]:
    observed = {
        "requests_assessment_grade_ok": _find_sample(
            samples,
            "interviewbuddy_worker_llm_requests_total",
            provider="deepseek",
            model="deepseek-chat",
            kind="assessment_grade",
            status="ok",
        ),
        "requests_assessment_grade_error": _find_sample(
            samples,
            "interviewbuddy_worker_llm_requests_total",
            provider="deepseek",
            model="deepseek-chat",
            kind="assessment_grade",
            status="error",
        ),
        "requests_project_analysis_ok": _find_sample(
            samples,
            "interviewbuddy_worker_llm_requests_total",
            provider="deepseek",
            model="deepseek-chat",
            kind="project_analysis",
            status="ok",
        ),
        "requests_knowledge_index_ok": _find_sample(
            samples,
            "interviewbuddy_worker_llm_requests_total",
            provider="zhipu",
            model="glm-4-flash",
            kind="knowledge_index",
            status="ok",
        ),
        "tokens_deepseek_prompt": _find_sample(
            samples,
            "interviewbuddy_worker_llm_tokens_total",
            provider="deepseek",
            model="deepseek-chat",
            token_type="prompt",
        ),
        "tokens_deepseek_completion": _find_sample(
            samples,
            "interviewbuddy_worker_llm_tokens_total",
            provider="deepseek",
            model="deepseek-chat",
            token_type="completion",
        ),
        "tokens_deepseek_cached": _find_sample(
            samples,
            "interviewbuddy_worker_llm_tokens_total",
            provider="deepseek",
            model="deepseek-chat",
            token_type="cached",
        ),
        "tokens_zhipu_prompt": _find_sample(
            samples,
            "interviewbuddy_worker_llm_tokens_total",
            provider="zhipu",
            model="glm-4-flash",
            token_type="prompt",
        ),
        "duration_ms_sum_deepseek": _find_sample(
            samples,
            "interviewbuddy_worker_llm_duration_ms_sum",
            provider="deepseek",
            model="deepseek-chat",
        ),
        "duration_ms_sum_zhipu": _find_sample(
            samples,
            "interviewbuddy_worker_llm_duration_ms_sum",
            provider="zhipu",
            model="glm-4-flash",
        ),
        "ttft_ms_sum_deepseek": _find_sample(
            samples,
            "interviewbuddy_worker_llm_ttft_ms_sum",
            provider="deepseek",
            model="deepseek-chat",
        ),
        "ttft_count_deepseek": _find_sample(
            samples,
            "interviewbuddy_worker_llm_ttft_count",
            provider="deepseek",
            model="deepseek-chat",
        ),
        "ttft_ms_sum_zhipu": _find_sample(
            samples,
            "interviewbuddy_worker_llm_ttft_ms_sum",
            provider="zhipu",
            model="glm-4-flash",
        ),
        "ttft_count_zhipu": _find_sample(
            samples,
            "interviewbuddy_worker_llm_ttft_count",
            provider="zhipu",
            model="glm-4-flash",
        ),
        "errors_deepseek_timeout": _find_sample(
            samples,
            "interviewbuddy_worker_llm_errors_total",
            provider="deepseek",
            error_kind="timeout",
        ),
        "cache_savings_cny_deepseek": _find_sample(
            samples,
            "interviewbuddy_worker_llm_cache_savings_cny_total",
            provider="deepseek",
            model="deepseek-chat",
        ),
        "cache_savings_cny_zhipu": _find_sample(
            samples,
            "interviewbuddy_worker_llm_cache_savings_cny_total",
            provider="zhipu",
            model="glm-4-flash",
        ),
    }

    assert observed["requests_assessment_grade_ok"] == 1.0
    assert observed["requests_assessment_grade_error"] == 1.0
    assert observed["requests_project_analysis_ok"] == 1.0
    assert observed["requests_knowledge_index_ok"] == 1.0
    assert observed["tokens_deepseek_prompt"] == 3600.0
    assert observed["tokens_deepseek_completion"] == 1000.0
    assert observed["tokens_deepseek_cached"] == 2400.0
    assert observed["tokens_zhipu_prompt"] == 900.0
    assert observed["duration_ms_sum_deepseek"] == 2070.0
    assert observed["duration_ms_sum_zhipu"] == 410.0
    assert observed["ttft_ms_sum_deepseek"] == 405.0
    assert observed["ttft_count_deepseek"] == 2.0
    assert observed["ttft_ms_sum_zhipu"] == 95.0
    assert observed["ttft_count_zhipu"] == 1.0
    assert observed["errors_deepseek_timeout"] == 1.0
    assert abs(observed["cache_savings_cny_deepseek"] - 0.0072) < 1e-9
    assert abs(observed["cache_savings_cny_zhipu"] - 0.0006) < 1e-9

    web_llm_samples = samples.get("interviewbuddy_llm_requests_total", [])
    assert len(web_llm_samples) == 0, f"Expected zero web LLM samples (no double counting), got {web_llm_samples}"
    return observed


async def _prepare_isolated_db(base_database_url: str, owner_pat: str) -> tuple[str, str]:
    source = make_url(base_database_url)
    db_name = f"interviewbuddy_g11_verify_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}_test"
    admin_dsn = source.set(database="postgres").render_as_string(hide_password=False).replace("+asyncpg", "")
    conn = await asyncpg.connect(admin_dsn)
    try:
        await conn.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await conn.close()

    test_db_url = source.set(database=db_name).render_as_string(hide_password=False)
    raw_test_dsn = test_db_url.replace("+asyncpg", "")

    from app.models import Base
    from app.platform.auth.local_credentials import enroll
    from app.platform.runtime.recovery_control import provision_known_installation

    engine = create_async_engine(test_db_url, poolclass=NullPool)
    pg_conn = await asyncpg.connect(raw_test_dsn)
    try:
        async with engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        for path in sorted((SERVER_DIR / "migrations").glob("*.sql")):
            await pg_conn.execute(path.read_text(encoding="utf-8"))
        factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
        async with factory.begin() as session:
            await provision_known_installation(session)
        async with factory.begin() as session:
            await enroll(session, owner_pat)
    finally:
        await pg_conn.close()
        await engine.dispose()

    return db_name, test_db_url


def _terminate_proc(proc: subprocess.Popen[str] | None) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


async def run_verification(
    base_database_url: str | None = None,
    output_path: Path | None = DEFAULT_RECEIPT_PATH,
) -> dict[str, Any]:
    base_url = base_database_url or os.environ.get("DATABASE_URL") or os.environ.get("INTERVIEWBUDDY_TEST_DATABASE_URL")
    if not base_url:
        raise RuntimeError("DATABASE_URL must be set to a PostgreSQL 16 connection URL")

    owner_pat = f"cp_g11_owner_{secrets.token_urlsafe(28)}"
    db_name, test_db_url = await _prepare_isolated_db(base_url, owner_pat)

    child_env = os.environ.copy()
    child_env["DATABASE_URL"] = test_db_url
    child_env["API_TOKEN"] = owner_pat
    child_env["LOG_FILE"] = ""
    child_env["PYTHONIOENCODING"] = "utf-8"
    child_env["PYTHONPATH"] = str(SERVER_DIR)
    child_env["G11_WORKER_ID"] = "worker-g11-verify"

    # 1. Spawn REAL separate OS worker subprocess
    worker_proc: subprocess.Popen[str] | None = None
    api_proc: subprocess.Popen[str] | None = None
    try:
        worker_proc = subprocess.Popen(
            [sys.executable, "-c", WORKER_SUBPROCESS_CODE],
            cwd=str(SERVER_DIR),
            env=child_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        worker_stdout, worker_stderr = worker_proc.communicate(timeout=30)
        if worker_proc.returncode != 0:
            raise RuntimeError(
                f"Worker subprocess failed (rc={worker_proc.returncode}):\nSTDOUT:\n{worker_stdout}\nSTDERR:\n{worker_stderr}"
            )
        worker_info = json.loads(worker_stdout.strip().splitlines()[-1])
        worker_pid = int(worker_info["worker_pid"])
        assert worker_info["flushed_buckets"] == 4, f"Expected 4 flushed rollup buckets, got {worker_info}"

        # 2. Spawn REAL FastAPI/uvicorn API server subprocess on an ephemeral loopback port
        port = _pick_free_port()
        api_base = f"http://127.0.0.1:{port}"
        api_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=str(SERVER_DIR),
            env=child_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        api_pid = int(api_proc.pid)
        assert worker_pid != api_pid, f"Expected distinct PIDs, got worker={worker_pid} api={api_pid}"

        # Wait for API server readiness
        deadline = time.monotonic() + 30.0
        ready = False
        async with httpx.AsyncClient(base_url=api_base, timeout=5.0) as probe:
            while time.monotonic() < deadline:
                if api_proc.poll() is not None:
                    out, err = api_proc.communicate(timeout=5)
                    raise RuntimeError(f"API server exited early (rc={api_proc.returncode}):\n{out}\n{err}")
                try:
                    hz = await probe.get("/healthz")
                    if hz.status_code == 200:
                        ready = True
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.25)
        if not ready:
            raise RuntimeError("Timed out waiting for uvicorn API server /healthz")

        owner_headers = {"Authorization": f"Bearer {owner_pat}"}

        # 3. Provision developer token + standard & developer accounts via live API
        async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as owner_client:
            issue_resp = await owner_client.post(
                "/api/v1/auth/developer-tokens",
                headers=owner_headers,
                json={"note": "G11 multiprocess verify", "days": 30},
            )
            assert issue_resp.status_code == 201, issue_resp.text
            dev_token_id = int(issue_resp.json()["id"])
            dev_token_raw = str(issue_resp.json()["token"])

        async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as std_client:
            reg_std = await std_client.post(
                "/api/v1/auth/register",
                json={
                    "username": f"g11_std_{uuid4().hex[:6]}",
                    "password": "g11-standard-passphrase-2026",
                    "account_tier": "standard",
                },
            )
            assert reg_std.status_code == 201, reg_std.text

            # Check 1: Unauthenticated -> 401
            async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as anon_client:
                r_unauth = await anon_client.get("/metrics")
                assert r_unauth.status_code == 401, f"Expected 401, got {r_unauth.status_code}: {r_unauth.text}"

            # Check 2: Standard user cookie -> 403 DEVELOPER_TIER_REQUIRED
            r_std = await std_client.get("/metrics")
            assert r_std.status_code == 403, f"Expected 403, got {r_std.status_code}: {r_std.text}"
            assert r_std.json().get("detail", {}).get("code") == "DEVELOPER_TIER_REQUIRED"

        dev_username = f"g11_dev_{uuid4().hex[:6]}"
        dev_password = "g11-developer-passphrase-2026"
        async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as dev_client:
            reg_dev = await dev_client.post(
                "/api/v1/auth/register",
                json={
                    "username": dev_username,
                    "password": dev_password,
                    "account_tier": "developer",
                    "developer_token": dev_token_raw,
                },
            )
            assert reg_dev.status_code == 201, reg_dev.text

            # Check 3a: Developer user cookie -> 200, Cache-Control: no-store, exact worker metrics
            r_dev_cookie = await dev_client.get("/metrics")
            assert r_dev_cookie.status_code == 200, r_dev_cookie.text
            assert r_dev_cookie.headers.get("cache-control") == "no-store"
            dev_cookie_metrics = _assert_expected_worker_metrics(_parse_prometheus_samples(r_dev_cookie.text))

            # Check 3b: Developer Bearer token -> 200, Cache-Control: no-store, identical worker metrics
            async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as dev_tok_client:
                r_dev_bearer = await dev_tok_client.get(
                    "/metrics",
                    headers={"Authorization": f"Bearer {dev_token_raw}"},
                )
                assert r_dev_bearer.status_code == 200, r_dev_bearer.text
                assert r_dev_bearer.headers.get("cache-control") == "no-store"
                dev_bearer_metrics = _assert_expected_worker_metrics(_parse_prometheus_samples(r_dev_bearer.text))
                assert dev_bearer_metrics == dev_cookie_metrics

            # Check 4: Owner PAT -> 200, Cache-Control: no-store, identical worker metrics
            async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as owner_client:
                r_owner = await owner_client.get("/metrics", headers=owner_headers)
                assert r_owner.status_code == 200, r_owner.text
                assert r_owner.headers.get("cache-control") == "no-store"
                owner_metrics = _assert_expected_worker_metrics(_parse_prometheus_samples(r_owner.text))
                assert owner_metrics == dev_cookie_metrics

                # Check 5: Owner revokes developer token -> immediate rejection
                r_revoke = await owner_client.post(
                    f"/api/v1/auth/developer-tokens/{dev_token_id}/revoke",
                    headers=owner_headers,
                )
                assert r_revoke.status_code == 200, r_revoke.text
                assert r_revoke.json()["status"] == "REVOKED"

            # Revoked developer Bearer token -> 403 DEV_TOKEN_REVOKED
            async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as rev_client:
                r_rev_bearer = await rev_client.get(
                    "/metrics",
                    headers={"Authorization": f"Bearer {dev_token_raw}"},
                )
                assert r_rev_bearer.status_code == 403, f"Expected 403, got {r_rev_bearer.status_code}: {r_rev_bearer.text}"
                assert r_rev_bearer.json().get("detail", {}).get("code") == "DEV_TOKEN_REVOKED"

                # Revoked developer re-login -> 403 DEV_TOKEN_REVOKED
                r_rev_login = await rev_client.post(
                    "/api/v1/auth/login",
                    json={
                        "username": dev_username,
                        "password": dev_password,
                        "developer_token": dev_token_raw,
                    },
                )
                assert r_rev_login.status_code == 403
                assert r_rev_login.json().get("detail", {}).get("code") == "DEV_TOKEN_REVOKED"

            # Revoked developer old cookie -> 401 (session purged)
            r_rev_cookie = await dev_client.get("/metrics")
            assert r_rev_cookie.status_code == 401, f"Expected 401, got {r_rev_cookie.status_code}: {r_rev_cookie.text}"

        receipt: dict[str, Any] = {
            "benchmark": "g11_multiprocess_metrics_verify",
            "verified_at_utc": datetime.now(timezone.utc).isoformat(),
            "passed": True,
            "database_name": db_name,
            "processes": {
                "harness_pid": os.getpid(),
                "worker_pid": worker_pid,
                "api_pid": api_pid,
                "distinct_os_processes": (worker_pid != api_pid and worker_pid != os.getpid() and api_pid != os.getpid()),
                "api_bind": api_base,
                "worker_id": worker_info["worker_id"],
                "worker_flushed_buckets": worker_info["flushed_buckets"],
            },
            "auth_matrix": {
                "unauthenticated_status": r_unauth.status_code,
                "standard_user_status": r_std.status_code,
                "standard_user_error_code": r_std.json().get("detail", {}).get("code"),
                "developer_cookie_status": r_dev_cookie.status_code,
                "developer_cookie_cache_control": r_dev_cookie.headers.get("cache-control"),
                "developer_bearer_status": r_dev_bearer.status_code,
                "owner_pat_status": r_owner.status_code,
                "owner_pat_cache_control": r_owner.headers.get("cache-control"),
                "revoked_developer_bearer_status": r_rev_bearer.status_code,
                "revoked_developer_bearer_error_code": r_rev_bearer.json().get("detail", {}).get("code"),
                "revoked_developer_cookie_status": r_rev_cookie.status_code,
                "revoked_developer_relogin_status": r_rev_login.status_code,
                "revoked_developer_relogin_error_code": r_rev_login.json().get("detail", {}).get("code"),
            },
            "worker_metrics_observed": owner_metrics,
            "developer_and_owner_payloads_match": (owner_metrics == dev_cookie_metrics == dev_bearer_metrics),
            "zero_web_llm_double_count": True,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return receipt
    finally:
        _terminate_proc(api_proc)
        _terminate_proc(worker_proc)


def main() -> int:
    receipt = asyncio.run(run_verification())
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
