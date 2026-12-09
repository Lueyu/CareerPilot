"""L1 Automated Suite & Acceptance Benchmark Runner (smoke vs full vs recheck)."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from typing import Any
from urllib.parse import urlparse

from .config import REPO_ROOT, redact_text, resolve_main_repo_root

NPM_BIN = "npm.cmd" if os.name == "nt" else "npm"
DEFAULT_TEST_DATABASE_URL = "postgresql+asyncpg://careerpilot:careerpilot_dev@127.0.0.1:5432/careerpilot_core_test"

SMOKE_ACCEPTANCE_SCRIPTS: tuple[tuple[str, list[str]], ...] = (
    ("rag_benchmark_v2_selftest", ["acceptance/rag_benchmark_v2.py"]),
    ("trajectory_eval", ["acceptance/trajectory_eval.py"]),
    ("routing_b2_eval", ["acceptance/routing_b2_eval.py"]),
    ("b9_workflow_signals_bench", ["acceptance/b9_workflow_signals_bench.py"]),
    ("c8_memory_nli_bench", ["acceptance/c8_memory_nli_bench.py"]),
)

FULL_ACCEPTANCE_SCRIPTS: tuple[tuple[str, list[str]], ...] = (
    ("rag_benchmark_v2", ["acceptance/rag_benchmark_v2.py"]),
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
)

DOMAIN_L1_MAP: dict[str, list[tuple[str, list[str]]]] = {
    "study_chat": [("trajectory_eval", ["acceptance/trajectory_eval.py"]), ("e6_ttft_live_bench", ["acceptance/e6_ttft_live_bench.py"])],
    "rag": [("rag_benchmark_v2_selftest", ["acceptance/rag_benchmark_v2.py"]), ("library_quality", ["acceptance/library_quality.py"])],
    "exam_engine": [("f1_f4_outbox_drain_bench", ["acceptance/f1_f4_outbox_drain_bench.py"]), ("d5_shadow_judge_bench", ["acceptance/d5_shadow_judge_bench.py"])],
    "memory": [("c8_memory_nli_bench", ["acceptance/c8_memory_nli_bench.py"]), ("c9_long_context_live_bench", ["acceptance/c9_long_context_live_bench.py"])],
    "routing_workflow": [("routing_b2_eval", ["acceptance/routing_b2_eval.py"]), ("b9_workflow_signals_bench", ["acceptance/b9_workflow_signals_bench.py"])],
    "project_analysis": [("trajectory_eval", ["acceptance/trajectory_eval.py"])],
    "ui_mobile_podcast": [],
}

_OUTPUT_FLAG_CHECKS = frozenset(
    {
        "auto_quality",
        "rag_benchmark_v2",
        "rag_benchmark_v2_selftest",
        "trajectory_eval",
        "judge_meta_eval",
        "routing_b2_eval",
        "b9_workflow_signals_bench",
        "c8_memory_nli_bench",
        "c9_long_context_live_bench",
        "c10_prefix_cache_live_bench",
        "e6_ttft_live_bench",
        "d5_shadow_judge_bench",
    }
)
_OUT_FLAG_CHECKS = frozenset({"f1_f4_outbox_drain_bench", "library_quality"})
_REPO_FLAG_CHECKS = frozenset({"auto_quality", "library_quality"})
_SECRETS_FLAG_CHECKS = frozenset(
    {"routing_b2_eval", "b9_workflow_signals_bench", "c8_memory_nli_bench"}
)
_SECRETS_FILE_FLAG_CHECKS = frozenset({"trajectory_eval"})
_ENV_FILE_FLAG_CHECKS = frozenset(
    {"c9_long_context_live_bench", "c10_prefix_cache_live_bench", "e6_ttft_live_bench"}
)
_HARDCODED_RECEIPT_PATHS: dict[str, str] = {
    "g11_multiprocess_metrics_verify": "docs/benchmarks/g11-multiprocess-metrics-20261207.json",
    "k5_otlp_jaeger_verify": "docs/benchmarks/k5-otlp-jaeger-20261207.json",
}


def _resolve_isolated_test_db_url(env: dict[str, str]) -> str:
    test_val = env.get("CAREERPILOT_TEST_DATABASE_URL", "").strip()
    if test_val and urlparse(test_val).path.endswith("_test"):
        return test_val
    db_val = env.get("DATABASE_URL", "").strip()
    if db_val and urlparse(db_val).path.endswith("_test"):
        return db_val
    return DEFAULT_TEST_DATABASE_URL


def _build_acceptance_args(
    name: str,
    rel_cmd: list[str],
    *,
    repo_root: Path,
    temp_output_dir: Path,
) -> list[str]:
    args = list(rel_cmd)
    if name == "routing_b2_eval" and "--mode" not in args:
        args.extend(["--mode", "offline"])
    if name in _REPO_FLAG_CHECKS and "--repo" not in args:
        args.extend(["--repo", str(repo_root)])
    if name in _OUTPUT_FLAG_CHECKS and "--output" not in args:
        args.extend(["--output", str(temp_output_dir / f"{name}.json")])
    if name in _OUT_FLAG_CHECKS and "--out" not in args:
        args.extend(["--out", str(temp_output_dir / f"{name}.json")])
    secrets_path = resolve_main_repo_root(repo_root) / "personal" / "rsi-secrets.local.env"
    if secrets_path.is_file():
        if name in _SECRETS_FLAG_CHECKS and "--secrets" not in args:
            args.extend(["--secrets", str(secrets_path)])
        if name in _SECRETS_FILE_FLAG_CHECKS and "--secrets-file" not in args:
            args.extend(["--secrets-file", str(secrets_path)])
        if name in _ENV_FILE_FLAG_CHECKS and "--env-file" not in args:
            args.extend(["--env-file", str(secrets_path)])
    return args


def _run_subprocess(
    name: str,
    cmd: list[str],
    *,
    cwd: Path,
    timeout_s: int = 300,
) -> dict[str, Any]:
    started = time.monotonic()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    isolated_db = _resolve_isolated_test_db_url(env)
    if not env.get("CAREERPILOT_TEST_DATABASE_URL", "").strip():
        env["CAREERPILOT_TEST_DATABASE_URL"] = isolated_db
    db_existing = env.get("DATABASE_URL", "").strip()
    if not db_existing or not urlparse(db_existing).path.endswith("_test"):
        env["DATABASE_URL"] = isolated_db

    if cwd.name == "server":
        existing_pp = env.get("PYTHONPATH", "").strip()
        env["PYTHONPATH"] = f"{cwd}{os.pathsep}{existing_pp}" if existing_pp else str(cwd)

    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "check"
    check_tmp = Path(tempfile.gettempdir()) / "cp_eval_l1" / safe_name
    check_tmp.mkdir(parents=True, exist_ok=True)
    env["TEMP"] = str(check_tmp)
    env["TMP"] = str(check_tmp)
    env["TMPDIR"] = str(check_tmp)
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


def _run_acceptance_check(
    name: str,
    rel_cmd: list[str],
    *,
    repo_root: Path,
    server_dir: Path,
    temp_output_dir: Path,
    timeout_s: int,
) -> dict[str, Any]:
    args = _build_acceptance_args(name, rel_cmd, repo_root=repo_root, temp_output_dir=temp_output_dir)
    hardcoded_rel = _HARDCODED_RECEIPT_PATHS.get(name)
    receipt_path = (repo_root / hardcoded_rel) if hardcoded_rel else None
    existed = False
    prev_bytes: bytes | None = None
    if receipt_path is not None:
        existed = receipt_path.is_file()
        if existed:
            prev_bytes = receipt_path.read_bytes()
    try:
        return _run_subprocess(name, [sys.executable, *args], cwd=server_dir, timeout_s=timeout_s)
    finally:
        if receipt_path is not None:
            if existed and prev_bytes is not None:
                receipt_path.parent.mkdir(parents=True, exist_ok=True)
                receipt_path.write_bytes(prev_bytes)
            elif not existed and receipt_path.exists():
                receipt_path.unlink()


def run_l1(
    tier: str,
    *,
    repo_root: Path = REPO_ROOT,
    domain_filter: str | None = None,
    skip_l1: bool = False,
) -> dict[str, Any]:
    """Run L1 suites for `smoke`, `full`, or `recheck`."""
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
    temp_output_dir = Path(tempfile.gettempdir()) / "cp_eval_l1_outputs"
    temp_output_dir.mkdir(parents=True, exist_ok=True)
    checks: list[dict[str, Any]] = []

    if tier == "smoke":
        checks.append(_run_subprocess("web_typecheck", [NPM_BIN, "run", "typecheck"], cwd=web_dir, timeout_s=120))
        eval_test_files = sorted((server_dir / "tests").glob("test_eval_*.py")) if (server_dir / "tests").is_dir() else []
        if eval_test_files:
            rel_args = [f"tests/{p.name}" for p in eval_test_files]
            checks.append(
                _run_subprocess(
                    "backend_eval_unit_tests",
                    [sys.executable, "run_isolated_tests.py", *rel_args, "-q", "--tb=short"],
                    cwd=server_dir,
                    timeout_s=240,
                )
            )
        else:
            checks.append(
                {
                    "name": "backend_eval_unit_tests",
                    "command": "python run_isolated_tests.py tests/test_eval_*.py -q --tb=short",
                    "status": "SKIPPED",
                    "exit_code": 0,
                    "duration_ms": 0,
                    "output_tail": "No tests/test_eval_*.py files present yet.",
                }
            )
        for name, rel_cmd in SMOKE_ACCEPTANCE_SCRIPTS:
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
                continue
            checks.append(
                _run_acceptance_check(
                    name,
                    rel_cmd,
                    repo_root=repo_root,
                    server_dir=server_dir,
                    temp_output_dir=temp_output_dir,
                    timeout_s=180,
                )
            )

    elif tier == "recheck":
        if domain_filter in (None, "ui_mobile_podcast"):
            checks.append(_run_subprocess("web_typecheck", [NPM_BIN, "run", "typecheck"], cwd=web_dir, timeout_s=120))
        eval_test_files = sorted((server_dir / "tests").glob("test_eval_*.py")) if (server_dir / "tests").is_dir() else []
        if eval_test_files:
            rel_args = [f"tests/{p.name}" for p in eval_test_files]
            checks.append(
                _run_subprocess(
                    "backend_eval_unit_tests",
                    [sys.executable, "run_isolated_tests.py", *rel_args, "-q", "--tb=short"],
                    cwd=server_dir,
                    timeout_s=240,
                )
            )
        for name, rel_cmd in DOMAIN_L1_MAP.get(domain_filter or "", []):
            if (server_dir / rel_cmd[0]).is_file():
                checks.append(
                    _run_acceptance_check(
                        name,
                        rel_cmd,
                        repo_root=repo_root,
                        server_dir=server_dir,
                        temp_output_dir=temp_output_dir,
                        timeout_s=240,
                    )
                )

    else:
        # full tier
        checks.append(
            _run_subprocess(
                "backend_full_isolated_tests",
                [sys.executable, "run_isolated_tests.py", "tests", "-q", "--tb=short"],
                cwd=server_dir,
                timeout_s=int(os.environ.get("EVAL_L1_BACKEND_TIMEOUT_S", "3600")),
            )
        )
        checks.append(_run_subprocess("web_typecheck", [NPM_BIN, "run", "typecheck"], cwd=web_dir, timeout_s=180))
        checks.append(_run_subprocess("web_unit_tests", [NPM_BIN, "test"], cwd=web_dir, timeout_s=240))
        checks.append(_run_subprocess("web_build", [NPM_BIN, "run", "build"], cwd=web_dir, timeout_s=240))
        for name, rel_cmd in FULL_ACCEPTANCE_SCRIPTS:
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
                continue
            checks.append(
                _run_acceptance_check(
                    name,
                    rel_cmd,
                    repo_root=repo_root,
                    server_dir=server_dir,
                    temp_output_dir=temp_output_dir,
                    timeout_s=360,
                )
            )

    executed = [c for c in checks if c["status"] != "SKIPPED"]
    passed = sum(1 for c in executed if c["status"] == "PASS")
    failed = sum(1 for c in executed if c["status"] != "PASS")
    return {
        "skipped": False,
        "tier": tier,
        "total": len(executed),
        "passed": passed,
        "failed": failed,
        "skipped_count": len(checks) - len(executed),
        "checks": checks,
    }
