"""L1 Automated Suite & Acceptance Benchmark Runner (25 checks with automatic isolated DB/PYTHONPATH/TEMP setup)."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from typing import Any

from .config import REPO_ROOT, redact_text

NPM_BIN = "npm.cmd" if os.name == "nt" else "npm"

SMOKE_ACCEPTANCE_SCRIPTS: tuple[tuple[str, list[str]], ...] = (
    ("rag_benchmark_v2_selftest", ["acceptance/rag_benchmark_v2.py", "--mode", "selftest"]),
    ("trajectory_eval", ["acceptance/trajectory_eval.py"]),
    ("routing_b2_eval", ["acceptance/routing_b2_eval.py"]),
    ("b9_workflow_signals_bench", ["acceptance/b9_workflow_signals_bench.py"]),
    ("c8_memory_nli_bench", ["acceptance/c8_memory_nli_bench.py"]),
)

HARNESS_R1_R4_TEST_FILES: tuple[tuple[str, list[str]], ...] = (
    ("r1_trajectory_replay_fork_tests", ["run_isolated_tests.py", "tests/test_r1_trajectory_replay_fork.py", "-q", "--tb=short"]),
    ("r2_docker_sandbox_tests", ["run_isolated_tests.py", "tests/test_r2_docker_sandbox.py", "-q", "--tb=short"]),
    ("r3_mcp_subagent_tests", ["run_isolated_tests.py", "tests/test_r3_mcp_subagent.py", "-q", "--tb=short"]),
    ("r4_arch_guardrails_and_challenger", ["run_isolated_tests.py", "tests/test_r4_arch_guardrails.py", "tests/test_challenger_regressions.py", "-q", "--tb=short"]),
)

HARNESS_BENCH_SCRIPTS: tuple[tuple[str, list[str]], ...] = (
    ("r2_sandbox_warm_pool_bench", ["scripts/bench_sandbox.py"]),
    ("r3_subagent_mcp_bench", ["scripts/bench_subagent_mcp.py"]),
)

FULL_ACCEPTANCE_SCRIPTS: tuple[tuple[str, list[str]], ...] = (
    ("rag_benchmark_v2", ["acceptance/rag_benchmark_v2.py", "--mode", "selftest"]),
    ("trajectory_eval", ["acceptance/trajectory_eval.py"]),
    ("judge_meta_eval", ["acceptance/judge_meta_eval.py"]),
    ("routing_b2_eval", ["acceptance/routing_b2_eval.py"]),
    ("b9_workflow_signals_bench", ["acceptance/b9_workflow_signals_bench.py"]),
    ("c8_memory_nli_bench", ["acceptance/c8_memory_nli_bench.py"]),
    ("c9_long_context_live_bench", ["acceptance/c9_long_context_live_bench.py"]),
    ("c10_prefix_cache_live_bench", ["acceptance/c10_prefix_cache_live_bench.py"]),
    ("e6_ttft_live_bench", ["acceptance/e6_ttft_live_bench.py"]),
    ("f1_f4_outbox_drain_bench", ["acceptance/f1_f4_outbox_drain_bench.py"]),
    ("g11_multiprocess_metrics_verify", ["acceptance/g11_multiprocess_metrics_verify.py"]),
    ("k5_otlp_jaeger_verify", ["acceptance/k5_otlp_jaeger_verify.py"]),
    ("d5_shadow_judge_bench", ["acceptance/d5_shadow_judge_bench.py"]),
    ("auto_quality", ["acceptance/auto_quality.py"]),
    ("library_quality", ["acceptance/library_quality.py"]),
    ("coach_review_verify", ["acceptance/coach_review_verify.py"]),
    ("r2_sandbox_warm_pool_bench", ["scripts/bench_sandbox.py"]),
    ("r3_subagent_mcp_bench", ["scripts/bench_subagent_mcp.py"]),
)

DOMAIN_L1_MAP: dict[str, list[tuple[str, list[str]]]] = {
    "study_chat": [("trajectory_eval", ["acceptance/trajectory_eval.py"]), ("e6_ttft_live_bench", ["acceptance/e6_ttft_live_bench.py"])],
    "rag": [("rag_benchmark_v2_selftest", ["acceptance/rag_benchmark_v2.py", "--mode", "selftest"]), ("library_quality", ["acceptance/library_quality.py"])],
    "exam_engine": [("f1_f4_outbox_drain_bench", ["acceptance/f1_f4_outbox_drain_bench.py"]), ("d5_shadow_judge_bench", ["acceptance/d5_shadow_judge_bench.py"])],
    "memory": [("c8_memory_nli_bench", ["acceptance/c8_memory_nli_bench.py"]), ("c9_long_context_live_bench", ["acceptance/c9_long_context_live_bench.py"])],
    "routing_workflow": [("routing_b2_eval", ["acceptance/routing_b2_eval.py"]), ("b9_workflow_signals_bench", ["acceptance/b9_workflow_signals_bench.py"])],
    "project_analysis": [("trajectory_eval", ["acceptance/trajectory_eval.py"]), ("r3_subagent_mcp_bench", ["scripts/bench_subagent_mcp.py"])],
    "ui_mobile_podcast": [("coach_review_verify", ["acceptance/coach_review_verify.py"])],
    "agent_harness": [
        *HARNESS_R1_R4_TEST_FILES,
        ("trajectory_eval", ["acceptance/trajectory_eval.py"]),
        ("routing_b2_eval", ["acceptance/routing_b2_eval.py"]),
        ("b9_workflow_signals_bench", ["acceptance/b9_workflow_signals_bench.py"]),
        ("c10_prefix_cache_live_bench", ["acceptance/c10_prefix_cache_live_bench.py"]),
        *HARNESS_BENCH_SCRIPTS,
    ],
}

_ENV_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$")


def resolve_l1_database_url(repo_root: Path = REPO_ROOT, explicit_url: str | None = None) -> str | None:
    """Resolve an isolated PostgreSQL URL from CLI flag, env, or local server/.env files."""
    if explicit_url and explicit_url.strip():
        return explicit_url.strip()
    for key in ("EVAL_L1_DATABASE_URL", "TEST_DATABASE_URL", "DATABASE_URL"):
        val = (os.environ.get(key) or "").strip()
        if val.startswith("postgresql"):
            return val

    candidate_env_files = [
        repo_root / "server" / ".env",
        repo_root / ".env",
        REPO_ROOT / "server" / ".env",
        REPO_ROOT / ".env",
    ]
    for env_path in candidate_env_files:
        if not env_path.is_file():
            continue
        try:
            for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                m = _ENV_LINE_RE.match(line)
                if not m:
                    continue
                k, raw_v = m.group(1), m.group(2).strip().strip('"').strip("'")
                if k in {"TEST_DATABASE_URL", "DATABASE_URL"} and raw_v.startswith("postgresql"):
                    return raw_v
        except OSError:
            continue
    return None


def build_l1_subprocess_env(
    *,
    repo_root: Path,
    server_dir: Path,
    database_url: str | None = None,
    isolated_tmp_dir: Path | None = None,
) -> dict[str, str]:
    """Build deterministic environment with PYTHONPATH, DATABASE_URL, and Windows-safe TEMP."""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    existing_pp = env.get("PYTHONPATH", "")
    pp_parts = [str(server_dir), str(repo_root)]
    if existing_pp:
        pp_parts.append(existing_pp)
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(pp_parts))

    if database_url:
        env["DATABASE_URL"] = database_url

    if isolated_tmp_dir is not None:
        isolated_tmp_dir.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = str(isolated_tmp_dir)
        env["TMP"] = str(isolated_tmp_dir)
    return env


def _expand_script_cmd(
    name: str,
    rel_cmd: list[str],
    *,
    output_dir: Path,
) -> list[str]:
    cmd = [sys.executable, *rel_cmd]
    if name == "auto_quality" and "--output" not in cmd:
        output_dir.mkdir(parents=True, exist_ok=True)
        cmd.extend(["--output", str(output_dir / "l1_auto_quality.json")])
    return cmd


def _run_subprocess(
    name: str,
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout_s: int = 300,
) -> dict[str, Any]:
    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        dur_ms = int((time.monotonic() - started) * 1000)
        tail = "\n".join((proc.stdout + "\n" + proc.stderr).splitlines()[-25:])
        return {
            "name": name,
            "command": " ".join(cmd),
            "cwd": str(cwd),
            "status": "PASS" if proc.returncode == 0 else "FAIL",
            "exit_code": proc.returncode,
            "duration_ms": dur_ms,
            "output_tail": redact_text(tail, max_len=2000),
        }
    except subprocess.TimeoutExpired:
        dur_ms = int((time.monotonic() - started) * 1000)
        return {
            "name": name,
            "command": " ".join(cmd),
            "cwd": str(cwd),
            "status": "TIMEOUT",
            "exit_code": 124,
            "duration_ms": dur_ms,
            "output_tail": f"Timed out after {timeout_s}s",
        }
    except Exception as exc:
        dur_ms = int((time.monotonic() - started) * 1000)
        return {
            "name": name,
            "command": " ".join(cmd),
            "cwd": str(cwd),
            "status": "ERROR",
            "exit_code": 1,
            "duration_ms": dur_ms,
            "output_tail": redact_text(str(exc), max_len=800),
        }


def run_l1(
    tier: str,
    *,
    repo_root: Path = REPO_ROOT,
    domain_filter: str | None = None,
    profile: str | None = None,
    skip_l1: bool = False,
    database_url: str | None = None,
    run_dir: Path | None = None,
) -> dict[str, Any]:
    """Run L1 suites for `smoke`, `full`, `recheck`, or profile (`harness`, `ui`, `quick`, etc.)."""
    if skip_l1:
        return {
            "skipped": True,
            "tier": tier,
            "total": 0,
            "passed": 0,
            "failed": 0,
            "checks": [],
        }

    server_dir = repo_root / "server"
    web_dir = repo_root / "web"
    output_dir = (run_dir / "l1_artifacts") if run_dir else Path(tempfile.gettempdir()) / "cp_eval_l1"
    isolated_tmp = output_dir / "tmp"
    resolved_db_url = resolve_l1_database_url(repo_root=repo_root, explicit_url=database_url)
    py_env = build_l1_subprocess_env(repo_root=repo_root, server_dir=server_dir, database_url=resolved_db_url)
    web_env = build_l1_subprocess_env(
        repo_root=repo_root,
        server_dir=server_dir,
        database_url=resolved_db_url,
        isolated_tmp_dir=isolated_tmp,
    )

    checks: list[dict[str, Any]] = []

    def _run_py_script(name: str, rel_cmd: list[str], timeout_s: int = 300) -> None:
        script_path = server_dir / rel_cmd[0]
        if not script_path.is_file():
            checks.append(
                {
                    "name": name,
                    "command": " ".join(rel_cmd),
                    "status": "SKIPPED",
                    "exit_code": 0,
                    "duration_ms": 0,
                    "output_tail": f"Missing {script_path.name}",
                }
            )
            return
        cmd = _expand_script_cmd(name, rel_cmd, output_dir=output_dir)
        checks.append(_run_subprocess(name, cmd, cwd=server_dir, env=py_env, timeout_s=timeout_s))

    eff_profile = (profile or "").strip().lower()

    if eff_profile == "ui":
        checks.append(_run_subprocess("web_typecheck", [NPM_BIN, "run", "typecheck"], cwd=web_dir, env=web_env, timeout_s=180))
        checks.append(_run_subprocess("web_unit_tests", [NPM_BIN, "test"], cwd=web_dir, env=web_env, timeout_s=240))
        checks.append(_run_subprocess("web_build", [NPM_BIN, "run", "build"], cwd=web_dir, env=web_env, timeout_s=240))
    elif eff_profile == "harness" or domain_filter == "agent_harness":
        for name, rel_cmd in DOMAIN_L1_MAP["agent_harness"]:
            _run_py_script(name, rel_cmd, timeout_s=360)
    elif tier == "smoke" or eff_profile == "quick":
        checks.append(_run_subprocess("web_typecheck", [NPM_BIN, "run", "typecheck"], cwd=web_dir, env=web_env, timeout_s=120))
        eval_test_files = sorted((server_dir / "tests").glob("test_eval_*.py")) if (server_dir / "tests").is_dir() else []
        if eval_test_files:
            rel_args = [f"tests/{p.name}" for p in eval_test_files]
            checks.append(
                _run_subprocess(
                    "backend_eval_unit_tests",
                    [sys.executable, "run_isolated_tests.py", *rel_args, "-q", "--tb=short"],
                    cwd=server_dir,
                    env=py_env,
                    timeout_s=240,
                )
            )
        for name, rel_cmd in SMOKE_ACCEPTANCE_SCRIPTS:
            _run_py_script(name, rel_cmd, timeout_s=180)
    elif tier == "recheck":
        if domain_filter in (None, "ui_mobile_podcast"):
            checks.append(_run_subprocess("web_typecheck", [NPM_BIN, "run", "typecheck"], cwd=web_dir, env=web_env, timeout_s=120))
        eval_test_files = sorted((server_dir / "tests").glob("test_eval_*.py")) if (server_dir / "tests").is_dir() else []
        if eval_test_files:
            rel_args = [f"tests/{p.name}" for p in eval_test_files]
            checks.append(
                _run_subprocess(
                    "backend_eval_unit_tests",
                    [sys.executable, "run_isolated_tests.py", *rel_args, "-q", "--tb=short"],
                    cwd=server_dir,
                    env=py_env,
                    timeout_s=240,
                )
            )
        for name, rel_cmd in DOMAIN_L1_MAP.get(domain_filter or "", []):
            _run_py_script(name, rel_cmd, timeout_s=240)
    else:
        # Full tier: 25 checks total (1 full backend + 4 R1-R4 focused + 3 web + 18 acceptance/harness benchmarks)
        checks.append(
            _run_subprocess(
                "backend_full_isolated_tests",
                [sys.executable, "run_isolated_tests.py", "tests", "-q", "--tb=short"],
                cwd=server_dir,
                env=py_env,
                timeout_s=900,
            )
        )
        for name, rel_cmd in HARNESS_R1_R4_TEST_FILES:
            _run_py_script(name, rel_cmd, timeout_s=300)
        checks.append(_run_subprocess("web_typecheck", [NPM_BIN, "run", "typecheck"], cwd=web_dir, env=web_env, timeout_s=180))
        checks.append(_run_subprocess("web_unit_tests", [NPM_BIN, "test"], cwd=web_dir, env=web_env, timeout_s=240))
        checks.append(_run_subprocess("web_build", [NPM_BIN, "run", "build"], cwd=web_dir, env=web_env, timeout_s=240))
        for name, rel_cmd in FULL_ACCEPTANCE_SCRIPTS:
            _run_py_script(name, rel_cmd, timeout_s=360)

    executed = [c for c in checks if c["status"] != "SKIPPED"]
    passed = sum(1 for c in executed if c["status"] == "PASS")
    failed = sum(1 for c in executed if c["status"] != "PASS")
    return {
        "skipped": False,
        "tier": tier,
        "profile": eff_profile or None,
        "database_url_configured": bool(resolved_db_url),
        "total": len(executed),
        "passed": passed,
        "failed": failed,
        "skipped_count": len(checks) - len(executed),
        "checks": checks,
    }
