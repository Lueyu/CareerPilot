"""L1 Automated Suite & Acceptance Benchmark Runner (smoke vs full vs recheck)."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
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
)

DOMAIN_L1_MAP: dict[str, list[tuple[str, list[str]]]] = {
    "study_chat": [("trajectory_eval", ["acceptance/trajectory_eval.py"]), ("e6_ttft_live_bench", ["acceptance/e6_ttft_live_bench.py"])],
    "rag": [("rag_benchmark_v2_selftest", ["acceptance/rag_benchmark_v2.py", "--mode", "selftest"]), ("library_quality", ["acceptance/library_quality.py"])],
    "exam_engine": [("f1_f4_outbox_drain_bench", ["acceptance/f1_f4_outbox_drain_bench.py"]), ("d5_shadow_judge_bench", ["acceptance/d5_shadow_judge_bench.py"])],
    "memory": [("c8_memory_nli_bench", ["acceptance/c8_memory_nli_bench.py"]), ("c9_long_context_live_bench", ["acceptance/c9_long_context_live_bench.py"])],
    "routing_workflow": [("routing_b2_eval", ["acceptance/routing_b2_eval.py"]), ("b9_workflow_signals_bench", ["acceptance/b9_workflow_signals_bench.py"])],
    "project_analysis": [("trajectory_eval", ["acceptance/trajectory_eval.py"])],
    "ui_mobile_podcast": [("coach_review_verify", ["acceptance/coach_review_verify.py"])],
}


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
            checks.append(_run_subprocess(name, [sys.executable, *rel_cmd], cwd=server_dir, timeout_s=180))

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
                checks.append(_run_subprocess(name, [sys.executable, *rel_cmd], cwd=server_dir, timeout_s=240))

    else:
        # full tier
        checks.append(
            _run_subprocess(
                "backend_full_isolated_tests",
                [sys.executable, "run_isolated_tests.py", "tests", "-q", "--tb=short"],
                cwd=server_dir,
                timeout_s=900,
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
            checks.append(_run_subprocess(name, [sys.executable, *rel_cmd], cwd=server_dir, timeout_s=360))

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
