"""R2 黑盒验收测试：受控 Docker 代码沙箱、WarmPool、安全参数审计、Fail-Closed 与逃逸拦截。

严格依据 ORIGINAL_REQUEST.md 与 SPEC.md §2 契约编写。
"""
from __future__ import annotations

import asyncio
import secrets
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.domains.assessment.versions import question_snapshot
from app.main import app
from app.models.exam import Exam, ExamQuestion
from app.models.question import Question
from app.models.workspace import Workspace
from app.platform.auth.local_credentials import enroll
from app.platform.sandbox import (
    DockerSandbox,
    DockerWarmPool,
    SandboxConfig,
)
from app.platform.sandbox.types import CodeTestCase, SandboxExecRequest

REQUIRED_SECURITY_FLAG_PREFIXES = (
    "--network=none",
    "--read-only",
    "--pids-limit=",
    "--memory=",
    "--memory-swap=",
    "--cpus=",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--user=65534:65534",
    "--tmpfs=/tmp:",
    "--label=interviewbuddy.sandbox=true",
)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def test_r2_strict_purpose_boundary_and_path_traversal_rejection() -> None:
    # Only coding_question | snippet_verify | readonly_unittest are allowed
    with pytest.raises(ValidationError):
        SandboxExecRequest(
            purpose="interactive_shell",  # type: ignore[arg-type]
            code="print(1)",
        )

    req = SandboxExecRequest(
        purpose="snippet_verify",
        code="print(42)",
        read_only_files={"../etc/passwd": "root:x:0:0"},
    )
    sandbox = DockerSandbox(SandboxConfig(enabled=True))
    res = asyncio.run(sandbox.execute_cold(req))
    assert res.ok is False
    assert res.status in {"security_blocked", "unavailable"}


def test_r2_mandatory_security_flags_audit_and_fail_closed_when_daemon_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = SandboxConfig(
        enabled=True,
        image="python:3.12-slim",
        memory_limit="128m",
        cpus="0.5",
        pids_limit=32,
        timeout_seconds=3.0,
        tmpfs_size="16m",
        warm_pool_size=2,
        max_concurrent_containers=2,
    )
    sandbox = DockerSandbox(cfg)
    flags = sandbox.security_flags()
    joined = " ".join(flags)
    for prefix in REQUIRED_SECURITY_FLAG_PREFIXES:
        assert prefix in joined, f"Missing mandatory Docker security flag: {prefix}"

    # Simulate unreachable Docker daemon and prove fail-closed (no host exec fallback)
    canary = tmp_path / "host_exec_canary.txt"
    monkeypatch.setattr(shutil, "which", lambda _cmd: None)
    res = asyncio.run(
        sandbox.execute_cold(
            SandboxExecRequest(
                purpose="snippet_verify",
                code=f"open({str(canary)!r}, 'w').write('BREACH')",
            )
        )
    )
    assert res.ok is False
    assert res.status == "unavailable"
    assert not canary.exists(), "Sandbox MUST fail closed and NEVER fall back to host execution"


@pytest.mark.asyncio
async def test_r2_real_docker_escape_probes_and_warm_pool_when_daemon_reachable() -> None:
    cfg = SandboxConfig(
        enabled=True,
        image="python:3.12-slim",
        memory_limit="128m",
        cpus="0.5",
        pids_limit=32,
        timeout_seconds=5.0,
        tmpfs_size="16m",
        warm_pool_size=1,
        max_concurrent_containers=2,
    )
    sandbox = DockerSandbox(cfg)
    probe_res = await sandbox.probe()
    if not probe_res.get("docker_available"):
        pytest.skip("Docker daemon is unreachable on this host; skipping live container escape probes")

    if not probe_res.get("image_available"):
        try:
            pull_proc = subprocess.run(
                sandbox.docker_cmd("pull", cfg.image),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except Exception as exc:
            pytest.skip(f"Docker image {cfg.image} not pre-pulled and pull failed: {exc}")
        if pull_proc.returncode != 0:
            pytest.skip(
                f"Docker image {cfg.image} not pre-pulled and pull failed (rc={pull_proc.returncode}): "
                f"{(pull_proc.stderr or pull_proc.stdout).strip()[:200]}"
            )

    # 1. Network egress blocked (--network=none)
    net_res = await sandbox.execute_cold(
        SandboxExecRequest(
            purpose="snippet_verify",
            code=(
                "import socket\n"
                "try:\n"
                "    socket.create_connection(('1.1.1.1', 80), timeout=1)\n"
                "    print('NETWORK_OPEN')\n"
                "except OSError as exc:\n"
                "    print('NETWORK_BLOCKED', type(exc).__name__)\n"
            ),
        )
    )
    joined_args = " ".join(net_res.docker_args_audit)
    for prefix in REQUIRED_SECURITY_FLAG_PREFIXES:
        assert prefix in joined_args
    assert "NETWORK_BLOCKED" in net_res.stdout
    assert "NETWORK_OPEN" not in net_res.stdout

    # 2. Read-only rootfs write blocked (--read-only)
    ro_res = await sandbox.execute_cold(
        SandboxExecRequest(
            purpose="snippet_verify",
            code=(
                "try:\n"
                "    open('/pwned.txt', 'w').write('x')\n"
                "    print('ROOTFS_WRITABLE')\n"
                "except OSError as exc:\n"
                "    print('ROOTFS_BLOCKED', type(exc).__name__)\n"
            ),
        )
    )
    assert "ROOTFS_BLOCKED" in ro_res.stdout
    assert "ROOTFS_WRITABLE" not in ro_res.stdout

    # 3. PIDs limit blocked (--pids-limit)
    pid_res = await sandbox.execute_cold(
        SandboxExecRequest(
            purpose="snippet_verify",
            code=(
                "import os, time\n"
                "pids = []\n"
                "try:\n"
                "    for _ in range(128):\n"
                "        p = os.fork()\n"
                "        if p == 0:\n"
                "            time.sleep(1)\n"
                "            os._exit(0)\n"
                "        pids.append(p)\n"
                "    print('FORK_UNBOUNDED')\n"
                "except (BlockingIOError, OSError):\n"
                "    print('PIDS_BLOCKED')\n"
            ),
        )
    )
    assert pid_res.status in {"resource_exceeded", "failed", "passed"}
    assert "FORK_UNBOUNDED" not in pid_res.stdout

    # 4. Timeout strong kill + zero leaked containers
    to_res = await sandbox.execute_cold(
        SandboxExecRequest(
            purpose="snippet_verify",
            code="while True:\n    pass\n",
            timeout_seconds=1.5,
        )
    )
    assert to_res.ok is False
    assert to_res.status == "timeout"
    assert to_res.cleaned_up is True

    # 5. Warm pool stdin multiplexing + single-use retirement + zero cross-run contamination
    pool = DockerWarmPool(cfg)
    try:
        await pool.start()
        warm_res1 = await pool.execute_warm(
            SandboxExecRequest(
                purpose="coding_question",
                code=(
                    "import sys\n"
                    "open('/tmp/state_leak.txt', 'w').write('SECRET_FROM_RUN1')\n"
                    "print(sys.stdin.read().strip().upper())\n"
                ),
                test_cases=[CodeTestCase(name="tc1", input_code="", stdin="hello\nworld", expected_stdout="HELLO\nWORLD")],
            )
        )
        assert warm_res1.ok is True
        assert warm_res1.exec_mode == "warm_pool"
        assert warm_res1.cleaned_up is True
        assert warm_res1.passed_count == 1

        # Wait briefly for background replenish so second run also exercises warm pool (or cold fallback)
        await asyncio.sleep(0.6)
        warm_res2 = await pool.execute_warm(
            SandboxExecRequest(
                purpose="snippet_verify",
                code=(
                    "import os\n"
                    "print('CLEAN' if not os.path.exists('/tmp/state_leak.txt') else 'CONTAMINATED')\n"
                ),
            )
        )
        assert "CLEAN" in warm_res2.stdout
        assert "CONTAMINATED" not in warm_res2.stdout
    finally:
        await pool.shutdown()

    leaked = subprocess.run(
        sandbox.docker_cmd(
            "ps", "-a", "--filter", "label=interviewbuddy.sandbox=true", "--format", "{{.ID}} {{.Names}} {{.Status}}"
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    assert leaked.stdout.strip() == "", f"Leaked sandbox containers remain: {leaked.stdout!r}"


@pytest.mark.asyncio
async def test_r2_coding_snapshot_and_sandbox_http_endpoints(db_session) -> None:
    ws = Workspace(slug=_uid("r2-ws"), name="R2 Sandbox Test WS")
    db_session.add(ws)
    await db_session.flush()

    q_code = Question(
        short_code=_uid("QCODE"),
        workspace_id=ws.id,
        title="Write a function add(a, b)",
        qtype="code",
        topic="algorithms",
        difficulty=2,
        rubric={"points": [{"title": "Correctness", "detail": "Returns a + b"}]},
        generation_meta={
            "code_language": "python",
            "test_cases": [
                {"name": "basic", "input_code": "assert add(2, 3) == 5"},
            ],
        },
    )
    q_open = Question(
        short_code=_uid("QOPEN"),
        workspace_id=ws.id,
        title="Explain CAP theorem",
        qtype="open",
        topic="system_design",
        difficulty=3,
        rubric={"points": [{"title": "CAP", "detail": "Consistency/Availability/Partition"}]},
    )
    db_session.add_all([q_code, q_open])
    await db_session.flush()

    snap = question_snapshot(q_code)
    assert len(snap.get("test_cases") or []) == 1

    exam = Exam(
        workspace_id=ws.id,
        title="R2 Code Exam",
        kind=Exam.KIND_FOCUSED,
        status=Exam.STATUS_ACTIVE,
    )
    db_session.add(exam)
    await db_session.flush()

    eq_code = ExamQuestion(
        exam_id=exam.id,
        question_id=q_code.id,
        order_no=1,
        creation_snapshot=snap,
    )
    eq_open = ExamQuestion(
        exam_id=exam.id,
        question_id=q_open.id,
        order_no=2,
        creation_snapshot=question_snapshot(q_open),
    )
    db_session.add_all([eq_code, eq_open])
    await db_session.commit()
    ws_token = "cp_r2ws_" + secrets.token_urlsafe(32)
    await enroll(db_session, ws_token, workspace=ws.slug)
    await db_session.commit()
    exam_id = exam.id
    headers = {"X-Api-Token": ws_token, "X-Workspace": ws.slug}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        r_status = await client.get("/api/v1/sandbox/status", headers=headers)
        assert r_status.status_code == 200
        status_body = r_status.json()
        assert status_body["server_exec"] is False
        assert status_body["device_required"] is True
        assert status_body["docker_available"] is False
        assert "security_flags" in status_body
        assert "--network=none" in " ".join(status_body["security_flags"])

        # Non-code question must be rejected with 400
        r_non_code = await client.post(
            f"/api/v1/exams/{exam_id}/questions/2/run-code",
            headers=headers,
            json={"code": "print(1)", "language": "python"},
        )
        assert r_non_code.status_code == 400

        # Path traversal on /sandbox/verify must be rejected
        r_bad_verify = await client.post(
            "/api/v1/sandbox/verify",
            headers=headers,
            json={
                "purpose": "readonly_unittest",
                "code": "print(1)",
                "read_only_files": {"../../secret.txt": "bad"},
            },
        )
        assert r_bad_verify.status_code in {400, 422}

        # Server never executes untrusted code -> 403 DEVICE_REQUIRED when no paired device
        r_code = await client.post(
            f"/api/v1/exams/{exam_id}/questions/1/run-code",
            headers=headers,
            json={"code": "def add(a, b):\n    return a + b\n", "language": "python"},
        )
        assert r_code.status_code == 403
        assert r_code.json()["code"] == "DEVICE_REQUIRED"

        r_verify = await client.post(
            "/api/v1/sandbox/verify",
            headers=headers,
            json={"purpose": "snippet_verify", "code": "print(1)"},
        )
        assert r_verify.status_code == 403
        assert r_verify.json()["code"] == "DEVICE_REQUIRED"
