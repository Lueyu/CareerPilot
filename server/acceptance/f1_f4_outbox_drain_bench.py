"""Wave 4 F1 + F4 benchmark: real kill -9 PG outbox zero-double-pay & SIGTERM graceful drain latency.

Outputs `docs/benchmarks/f1-f4-outbox-drain-20261203.json`.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import asyncpg
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = SERVER_DIR.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))


async def _provision_temp_db(base_db_url: str) -> tuple[str, str]:
    source = make_url(base_db_url)
    temp_name = f"careerpilot_f1f4bench_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}_test"
    admin_conn = await asyncpg.connect(
        source.set(database="postgres").render_as_string(hide_password=False).replace("+asyncpg", "")
    )
    try:
        await admin_conn.execute(f'CREATE DATABASE "{temp_name}"')
    finally:
        await admin_conn.close()
    temp_url = source.set(database=temp_name).render_as_string(hide_password=False)
    return temp_name, temp_url


async def _drop_temp_db(base_db_url: str, temp_name: str) -> None:
    source = make_url(base_db_url)
    admin_conn = await asyncpg.connect(
        source.set(database="postgres").render_as_string(hide_password=False).replace("+asyncpg", "")
    )
    try:
        await admin_conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = $1 AND pid <> pg_backend_pid()",
            temp_name,
        )
        await admin_conn.execute(f'DROP DATABASE IF EXISTS "{temp_name}"')
    finally:
        await admin_conn.close()


async def _prepare_schema(db_url: str) -> None:
    from app.models import Base
    from app.services.recovery_control import provision_known_installation

    conn = await asyncpg.connect(db_url.replace("+asyncpg", ""))
    eng = create_async_engine(db_url, poolclass=NullPool)
    try:
        async with eng.begin() as sa_conn:
            await sa_conn.run_sync(Base.metadata.create_all)
        for path in sorted((SERVER_DIR / "migrations").glob("*.sql")):
            await conn.execute(path.read_text(encoding="utf-8"))
        async with async_sessionmaker(eng).begin() as session:
            await provision_known_installation(session)
    finally:
        await conn.close()
        await eng.dispose()


def _make_judge_payload(rubric: dict, text: str, question_id: int, answer_revision_id: int) -> dict:
    from app.services.assessment_rubric import JUDGE_VERSION

    criteria = rubric["criteria"]
    return {
        "question_id": question_id,
        "answer_revision_id": answer_revision_id,
        "rubric_version": rubric["rubric_version"],
        "judge_version": JUDGE_VERSION,
        "criterion_scores": [
            {
                "criterion_id": c["criterion_id"],
                "score": 3,
                "max_score": 4,
                "answer_quotes": [text],
                "satisfied_anchors": [a["anchor_id"] for a in c["score_anchors"] if a["score"] == 3],
                "missing_points": ["Operational detail"],
                "reasoning_summary": "Accurate transactional outbox reasoning",
                "why_not_higher": "Minor edge-case omission",
            }
            for c in criteria
        ],
        "critical_errors": [],
        "strengths": ["Clear fencing + outbox invariant"],
        "improvements": ["Add operator runbook notes"],
    }


def _start_stub_judge_server(rubric: dict, text: str, question_id: int, answer_revision_id: int, *, delay_seconds: float = 0.0):
    calls = {"count": 0}
    lock = threading.Lock()
    entered_event = threading.Event()
    payload = _make_judge_payload(rubric, text, question_id, answer_revision_id)

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            _ = self.rfile.read(length) if length else b""
            with lock:
                calls["count"] += 1
            entered_event.set()
            if delay_seconds > 0:
                time.sleep(delay_seconds)
            body = json.dumps(
                {
                    "id": "chatcmpl-f1f4-bench",
                    "object": "chat.completion",
                    "model": "fixture-f1f4-model",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)},
                        }
                    ],
                    "usage": {"prompt_tokens": 180, "completion_tokens": 90, "total_tokens": 270},
                },
                ensure_ascii=False,
            ).encode("utf-8")
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, calls, entered_event


async def _seed_scoring_step(fac, cfg: dict) -> tuple[int, int, int, dict]:
    from app.models import Exam, ExamAnswer, ExamQuestion, Question, ScoringStep, Skill, Workspace
    from app.services import assessment_jobs as jobs
    from app.services.assessment_versions import question_snapshot
    from app.services.project_autopilot_config import model_fingerprint

    async with fac() as session:
        ws = Workspace(slug=f"f1f4-{uuid4().hex[:8]}", name="F1F4 Bench Workspace", is_demo=False)
        skill = Skill(key=f"f1f4-{uuid4().hex[:8]}", name="Distributed Reliability")
        session.add_all([ws, skill])
        await session.flush()

        exam = Exam(
            workspace_id=ws.id,
            title="F1 F4 Fault Injection Exam",
            kind="diagnosis",
            status="ACTIVE",
            questions=[],
            duration_minutes=30,
        )
        session.add(exam)
        await session.flush()

        q = Question(
            short_code=f"F14-{uuid4().hex[:8]}",
            workspace_id=ws.id,
            title="Explain PG outbox replay & graceful worker drain",
            qtype="open",
            topic="reliability",
            skill_id=skill.id,
            skill=skill,
            rubric={
                "max_points": 5,
                "points": [{"title": "Outbox & Drain", "detail": "Persist PG outbox before ACK and release leases on SIGTERM."}],
            },
        )
        session.add(q)
        await session.flush()

        eq = ExamQuestion(
            exam_id=exam.id,
            question_id=q.id,
            question=q,
            order_no=1,
            creation_snapshot=question_snapshot(q),
            answer=ExamAnswer(
                text_answer="Write result to PG outbox before step completion ACK and catch SIGTERM to drain or release leases.",
                revision=0,
                max_points=5,
            ),
        )
        exam.questions.append(eq)
        await session.flush()

        orig_runtime = jobs.runtime_config
        jobs.runtime_config = lambda *_a, **_kw: _async_tuple(cfg)
        try:
            run = await jobs.enqueue(session, ws, exam)
        finally:
            jobs.runtime_config = orig_runtime
        run.model_fingerprint = model_fingerprint(cfg)
        await session.commit()
        step = await session.scalar(select(ScoringStep).where(ScoringStep.run_id == run.id))
        return ws.id, run.id, step.id, step.input_json


async def _async_tuple(cfg: dict):
    return dict(cfg), {}, {}


async def run_benchmark() -> dict:
    raw_base = os.environ.get("CAREERPILOT_TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not raw_base:
        from app.config import get_settings
        raw_base = get_settings().database_url
    temp_name, db_url = await _provision_temp_db(raw_base)
    os.environ["DATABASE_URL"] = db_url
    os.environ["CAREERPILOT_TEST_DATABASE_URL"] = db_url
    api_token = os.environ.get("API_TOKEN")
    if not api_token or len(api_token) < 32:
        os.environ["API_TOKEN"] = secrets.token_urlsafe(32)
    from app.config import get_settings
    get_settings.cache_clear()

    eng = None
    try:
        await _prepare_schema(db_url)
        eng = create_async_engine(db_url, poolclass=NullPool)
        fac = async_sessionmaker(eng, expire_on_commit=False, autoflush=False)

        from app.models import AssessmentStepOutbox, ScoringStep
        from app.services import assessment_jobs as jobs

        base_cfg = {
            "provider": "openai",
            "model": "fixture-f1f4-model",
            "base_url": "http://127.0.0.1:1/v1",
            "api_key": "fixture-f1f4-key",
        }

        # 1) Scenario A: Real kill -9 after PG outbox save, Node B takeover zero double-pay
        _, _, step1_id, input1 = await _seed_scoring_step(fac, base_cfg)
        srv1, calls1, _ = _start_stub_judge_server(
            input1["rubric"], input1["submitted_answer"]["text_answer"], input1["question_id"], input1["answer_revision_id"]
        )
        try:
            origin1 = f"http://127.0.0.1:{srv1.server_address[1]}"
            cfg1 = {**base_cfg, "base_url": f"{origin1}/v1"}
            async with fac() as s:
                from app.models import ScoringRun
                from app.services.project_autopilot_config import model_fingerprint
                st1 = await s.get(ScoringStep, step1_id)
                run1 = await s.get(ScoringRun, st1.run_id)
                run1.model_fingerprint = model_fingerprint(cfg1)
                await s.commit()
            env1 = {
                **os.environ,
                "DATABASE_URL": db_url,
                "CAREERPILOT_TEST_DATABASE_URL": db_url,
                "LLM_PROVIDER": "openai",
                "LLM_MODEL": cfg1["model"],
                "LLM_API_KEY": cfg1["api_key"],
                "LLM_BASE_URL": cfg1["base_url"],
                "MODEL_LOCAL_ORIGINS": json.dumps([origin1]),
                "PYTHONUNBUFFERED": "1",
            }
            worker_a_code = (
                "import asyncio, os\n"
                "from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine\n"
                "from sqlalchemy.pool import NullPool\n"
                "from app.config import get_settings\n"
                "get_settings.cache_clear()\n"
                "from app.services import assessment_jobs as jobs, assessment_worker as worker\n"
                f"CFG = {json.dumps(cfg1)}\n"
                "async def _rt(*_a, **_kw): return dict(CFG), {}, {}\n"
                "worker.runtime_config = _rt\n"
                "async def main():\n"
                "    eng = create_async_engine(os.environ['CAREERPILOT_TEST_DATABASE_URL'], poolclass=NullPool)\n"
                "    fac = async_sessionmaker(eng, expire_on_commit=False, autoflush=False)\n"
                "    try:\n"
                "        orig = jobs.complete_step\n"
                "        async def stall(*_a, **_kw):\n"
                "            print('PG_OUTBOX_SAVED', flush=True)\n"
                "            await asyncio.sleep(30)\n"
                "            return await orig(*_a, **_kw)\n"
                "        jobs.complete_step = stall\n"
                "        async with fac() as s:\n"
                "            claim = await jobs.claim_step(s, 'bench-node-a-kill9', lease_seconds=45)\n"
                f"        assert claim and claim.step_id == {step1_id}\n"
                "        await worker.execute_claim(claim, 'bench-node-a-kill9', fac, lease_seconds=45)\n"
                "    finally:\n"
                "        await eng.dispose()\n"
                "asyncio.run(main())\n"
            )
            proc_a = subprocess.Popen(
                [sys.executable, "-c", worker_a_code],
                cwd=str(SERVER_DIR),
                env=env1,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                deadline = time.monotonic() + 20.0
                saw = False
                while time.monotonic() < deadline:
                    line = proc_a.stdout.readline()
                    if "PG_OUTBOX_SAVED" in line:
                        saw = True
                        break
                    if proc_a.poll() is not None:
                        break
                assert saw, proc_a.stderr.read()
                t_kill = time.perf_counter()
                proc_a.kill()
                proc_a.wait(timeout=10)
                kill_exit_ms = round((time.perf_counter() - t_kill) * 1000, 2)
            finally:
                if proc_a.poll() is None:
                    proc_a.kill()

            async with fac() as s:
                mid = await s.get(ScoringStep, step1_id)
                lingering_owner = mid.lease_owner
                passive_lease_ttl_seconds = 45.0
                mid.lease_expires_at = jobs.now() - timedelta(seconds=5)
                await s.commit()

            worker_b_code = (
                "import asyncio, os\n"
                "from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine\n"
                "from sqlalchemy.pool import NullPool\n"
                "from app.config import get_settings\n"
                "get_settings.cache_clear()\n"
                "from app.services import assessment_jobs as jobs, assessment_worker as worker\n"
                f"CFG = {json.dumps(cfg1)}\n"
                "async def _rt(*_a, **_kw): return dict(CFG), {}, {}\n"
                "worker.runtime_config = _rt\n"
                "async def main():\n"
                "    eng = create_async_engine(os.environ['CAREERPILOT_TEST_DATABASE_URL'], poolclass=NullPool)\n"
                "    fac = async_sessionmaker(eng, expire_on_commit=False, autoflush=False)\n"
                "    try:\n"
                "        async with fac() as s:\n"
                "            claim = await jobs.claim_step(s, 'bench-node-b-takeover', lease_seconds=45)\n"
                "        assert claim is not None\n"
                "        await worker.execute_claim(claim, 'bench-node-b-takeover', fac, lease_seconds=45)\n"
                "    finally:\n"
                "        await eng.dispose()\n"
                "asyncio.run(main())\n"
            )
            t_take = time.perf_counter()
            res_b = subprocess.run([sys.executable, "-c", worker_b_code], cwd=str(SERVER_DIR), env=env1, capture_output=True, text=True, timeout=25)
            takeover_ms = round((time.perf_counter() - t_take) * 1000, 2)
            assert res_b.returncode == 0, res_b.stderr

            async with fac() as s:
                done_step = await s.get(ScoringStep, step1_id)
                outbox_row = await s.scalar(select(AssessmentStepOutbox).where(AssessmentStepOutbox.step_id == step1_id))
        finally:
            srv1.shutdown()

        # Mark step1 fingerprint update isn't needed for remaining steps if we only test step2 next; clean step1 done.
        # 2) Scenario B: Graceful drain completes fast in-flight step (zero lost work)
        _, _, step2_id, input2 = await _seed_scoring_step(fac, base_cfg)
        srv2, calls2, entered2 = _start_stub_judge_server(
            input2["rubric"], input2["submitted_answer"]["text_answer"], input2["question_id"], input2["answer_revision_id"], delay_seconds=0.35
        )
        origin2 = f"http://127.0.0.1:{srv2.server_address[1]}"
        cfg2 = {**base_cfg, "base_url": f"{origin2}/v1"}
        async with fac() as s:
            from app.models import ScoringRun
            from app.services.project_autopilot_config import model_fingerprint
            st2 = await s.get(ScoringStep, step2_id)
            run2 = await s.get(ScoringRun, st2.run_id)
            run2.model_fingerprint = model_fingerprint(cfg2)
            await s.commit()

        from app import project_worker as pworker
        from app.services import assessment_worker as aworker

        os.environ["MODEL_LOCAL_ORIGINS"] = json.dumps([origin2])
        get_settings.cache_clear()
        orig_aw_rt = aworker.runtime_config
        aworker.runtime_config = lambda *_a, **_kw: _async_tuple(cfg2)
        stop_fast = asyncio.Event()
        try:
            serve_task = asyncio.create_task(
                pworker.serve(
                    poll_seconds=0.1,
                    lease_seconds=45,
                    heartbeat_seconds=10,
                    factory=fac,
                    stop_event=stop_fast,
                    drain_timeout_seconds=5.0,
                )
            )
            dl2 = time.monotonic() + 15.0
            while not entered2.is_set():
                if serve_task.done():
                    serve_task.result()
                    raise RuntimeError("Scenario B worker exited before entering stub server")
                if time.monotonic() > dl2:
                    async with fac() as diag_s:
                        st_diag = await diag_s.get(ScoringStep, step2_id)
                        raise RuntimeError(f"Scenario B entered2 timeout: status={st_diag.status} err={st_diag.error_category} {st_diag.error}")
                await asyncio.sleep(0.02)
            t_drain_fast = time.perf_counter()
            stop_fast.set()
            await asyncio.wait_for(serve_task, timeout=10)
            fast_drain_ms = round((time.perf_counter() - t_drain_fast) * 1000, 2)
        finally:
            aworker.runtime_config = orig_aw_rt
            srv2.shutdown()

        async with fac() as s:
            st2_done = await s.get(ScoringStep, step2_id)

        # 3) Scenario C: Slow in-flight step hits drain timeout -> immediate lease release vs 45s/180s passive TTL
        _, _, step3_id, input3 = await _seed_scoring_step(fac, base_cfg)
        srv3, calls3, entered3 = _start_stub_judge_server(
            input3["rubric"], input3["submitted_answer"]["text_answer"], input3["question_id"], input3["answer_revision_id"], delay_seconds=12.0
        )
        origin3 = f"http://127.0.0.1:{srv3.server_address[1]}"
        cfg3 = {**base_cfg, "base_url": f"{origin3}/v1"}
        async with fac() as s:
            from app.models import ScoringRun
            from app.services.project_autopilot_config import model_fingerprint
            st3 = await s.get(ScoringStep, step3_id)
            run3 = await s.get(ScoringRun, st3.run_id)
            run3.model_fingerprint = model_fingerprint(cfg3)
            await s.commit()

        os.environ["MODEL_LOCAL_ORIGINS"] = json.dumps([origin3])
        get_settings.cache_clear()
        stop_slow = asyncio.Event()
        aworker.runtime_config = lambda *_a, **_kw: _async_tuple(cfg3)
        try:
            serve_slow = asyncio.create_task(
                pworker.serve(
                    poll_seconds=0.1,
                    lease_seconds=45,
                    heartbeat_seconds=10,
                    factory=fac,
                    stop_event=stop_slow,
                    drain_timeout_seconds=0.25,
                )
            )
            dl3 = time.monotonic() + 15.0
            while not entered3.is_set():
                if serve_slow.done():
                    serve_slow.result()
                    raise RuntimeError("Scenario C worker exited before entering stub server")
                if time.monotonic() > dl3:
                    async with fac() as diag_s:
                        st_diag = await diag_s.get(ScoringStep, step3_id)
                        raise RuntimeError(f"Scenario C entered3 timeout: status={st_diag.status} err={st_diag.error_category} {st_diag.error}")
                await asyncio.sleep(0.02)
            t_drain_slow = time.perf_counter()
            stop_slow.set()
            await asyncio.wait_for(serve_slow, timeout=10)
            slow_release_ms = round((time.perf_counter() - t_drain_slow) * 1000, 2)
        finally:
            aworker.runtime_config = orig_aw_rt
            srv3.shutdown()

        async with fac() as s:
            st3_done = await s.get(ScoringStep, step3_id)

        # 4) Scenario D: Real subprocess cooperative shutdown latency
        tmp_dir = Path(tempfile.gettempdir())
        stop_flag_path = tmp_dir / f"f4_bench_{uuid4().hex[:8]}.stop"
        ready_flag_path = stop_flag_path.with_suffix(".ready")
        sub_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "app.project_worker",
                "--poll-seconds",
                "0.2",
                "--heartbeat-seconds",
                "5",
                "--drain-timeout",
                "2",
                "--ready-file",
                str(ready_flag_path),
                "--stop-file",
                str(stop_flag_path),
            ],
            cwd=str(SERVER_DIR),
            env=env1,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            dl = time.monotonic() + 20.0
            while not ready_flag_path.exists():
                if sub_proc.poll() is not None:
                    raise RuntimeError(f"Worker subprocess died early: {sub_proc.stderr.read()}")
                if time.monotonic() > dl:
                    raise RuntimeError("Worker subprocess ready timeout")
                time.sleep(0.05)
            t_sub = time.perf_counter()
            if os.name == "nt":
                stop_flag_path.write_text("drain", encoding="utf-8")
            else:
                os.kill(sub_proc.pid, signal.SIGTERM)
            rc = sub_proc.wait(timeout=10)
            sub_exit_ms = round((time.perf_counter() - t_sub) * 1000, 2)
        finally:
            if sub_proc.poll() is None:
                sub_proc.kill()
            stop_flag_path.unlink(missing_ok=True)
            ready_flag_path.unlink(missing_ok=True)

        return {
            "benchmark": "f1_f4_pg_outbox_and_graceful_drain",
            "measured_at": datetime.now(timezone.utc).isoformat(),
            "platform": sys.platform,
            "scenario_a_kill9_pg_outbox": {
                "lingering_lease_after_kill": lingering_owner is not None,
                "passive_wait_without_f4_lease_seconds": passive_lease_ttl_seconds,
                "kill_process_ms": kill_exit_ms,
                "node_b_takeover_replay_ms": takeover_ms,
                "total_paid_llm_calls": calls1["count"],
                "zero_double_pay_verified": calls1["count"] == 1 and done_step.status == "SUCCEEDED",
                "final_step_status": done_step.status,
                "pg_outbox_acknowledged": outbox_row is not None and outbox_row.acknowledged_at is not None,
            },
            "scenario_b_graceful_drain_fast_completion": {
                "drain_elapsed_ms": fast_drain_ms,
                "paid_llm_calls": calls2["count"],
                "final_step_status": st2_done.status,
                "lease_cleared": st2_done.lease_owner is None and st2_done.lease_expires_at is None,
                "zero_lost_work": st2_done.status == "SUCCEEDED",
            },
            "scenario_c_graceful_drain_timeout_immediate_lease_release": {
                "configured_drain_timeout_ms": 250.0,
                "actual_lease_release_ms": slow_release_ms,
                "passive_scoring_lease_ttl_ms": 45000.0,
                "passive_project_lease_ttl_ms": 180000.0,
                "final_step_status": st3_done.status,
                "error_category": st3_done.error_category,
                "lease_released_immediately": st3_done.lease_owner is None and st3_done.lease_expires_at is None,
                "paid_llm_calls": calls3["count"],
            },
            "scenario_d_real_subprocess_shutdown": {
                "mechanism": "stop_file_windows_cooperative" if os.name == "nt" else "posix_SIGTERM",
                "exit_code": rc,
                "shutdown_ms": sub_exit_ms,
            },
        }
    finally:
        if eng is not None:
            await eng.dispose()
        await _drop_temp_db(raw_base, temp_name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_DIR / "docs" / "benchmarks" / "f1-f4-outbox-drain-20261203.json",
    )
    args = parser.parse_args()
    result = asyncio.run(run_benchmark())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
