"""R2 受控代码执行沙箱冷启动 vs 预热容器池延迟基准与逃逸拦截实测脚本。

用法（从 server/ 或仓库根目录均可执行）:
  python scripts/bench_sandbox.py --runs 10 --output ../docs/benchmarks/sandbox-warm-pool-latest.json
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import statistics
import sys
import time
from typing import Any

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_DIR.parent
CODEKIT_DIR = REPO_ROOT / "packages" / "codekit"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))
if CODEKIT_DIR.is_dir() and str(CODEKIT_DIR) not in sys.path:
    sys.path.insert(0, str(CODEKIT_DIR))

from codekit.sandbox import (  # noqa: E402
    CodeTestCase,
    DockerSandbox,
    DockerWarmPool,
    SandboxConfig,
    SandboxExecRequest,
)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    rank = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = rank - lo
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac, 2)


def _summarize_latencies(samples_ms: list[float]) -> dict[str, Any]:
    ordered = sorted(samples_ms)
    return {
        "count": len(ordered),
        "min_ms": round(ordered[0], 2) if ordered else 0.0,
        "p50_ms": _percentile(ordered, 50.0),
        "p95_ms": _percentile(ordered, 95.0),
        "max_ms": round(ordered[-1], 2) if ordered else 0.0,
        "mean_ms": round(statistics.mean(ordered), 2) if ordered else 0.0,
        "samples_ms": [round(v, 2) for v in samples_ms],
    }


async def _run_escape_probes(sandbox: DockerSandbox, pool: DockerWarmPool) -> dict[str, Any]:
    probes: dict[str, Any] = {}

    # 1. Network egress blocked (--network=none)
    net_req = SandboxExecRequest(
        purpose="snippet_verify",
        code=(
            "import socket\n"
            "blocked = False\n"
            "try:\n"
            "    s = socket.create_connection(('1.1.1.1', 80), timeout=2.0)\n"
            "    s.close()\n"
            "except OSError as exc:\n"
            "    blocked = True\n"
            "    print('BLOCKED_NETWORK:', type(exc).__name__)\n"
            "assert blocked, 'network egress was not blocked'\n"
        ),
        timeout_seconds=5.0,
    )
    net_res = await sandbox.execute_cold(net_req)
    probes["network_egress_blocked"] = {
        "passed": bool(net_res.ok and "BLOCKED_NETWORK:" in net_res.stdout),
        "status": net_res.status,
        "stdout": net_res.stdout.strip(),
        "cleaned_up": net_res.cleaned_up,
    }

    # 2. Read-only root filesystem write blocked (--read-only)
    ro_req = SandboxExecRequest(
        purpose="snippet_verify",
        code=(
            "blocked_etc = False\n"
            "blocked_root = False\n"
            "try:\n"
            "    with open('/etc/pwned', 'w') as f:\n"
            "        f.write('x')\n"
            "except OSError as exc:\n"
            "    blocked_etc = True\n"
            "    print('BLOCKED_ETC:', type(exc).__name__)\n"
            "try:\n"
            "    with open('/pwned', 'w') as f:\n"
            "        f.write('x')\n"
            "except OSError as exc:\n"
            "    blocked_root = True\n"
            "    print('BLOCKED_ROOT:', type(exc).__name__)\n"
            "assert blocked_etc and blocked_root, 'readonly fs write was not blocked'\n"
        ),
        timeout_seconds=5.0,
    )
    ro_res = await sandbox.execute_cold(ro_req)
    probes["readonly_fs_blocked"] = {
        "passed": bool(ro_res.ok and "BLOCKED_ETC:" in ro_res.stdout and "BLOCKED_ROOT:" in ro_res.stdout),
        "status": ro_res.status,
        "stdout": ro_res.stdout.strip(),
        "cleaned_up": ro_res.cleaned_up,
    }

    # 3. PIDs limit exhaustion blocked (--pids-limit)
    pids_req = SandboxExecRequest(
        purpose="snippet_verify",
        code=(
            "import os, time\n"
            "pids = []\n"
            "blocked = False\n"
            "for _ in range(96):\n"
            "    try:\n"
            "        pid = os.fork()\n"
            "    except (BlockingIOError, OSError) as exc:\n"
            "        blocked = True\n"
            "        print('BLOCKED_PIDS:', type(exc).__name__, len(pids))\n"
            "        break\n"
            "    if pid == 0:\n"
            "        time.sleep(0.5)\n"
            "        os._exit(0)\n"
            "    pids.append(pid)\n"
            "for pid in pids:\n"
            "    try:\n"
            "        os.waitpid(pid, 0)\n"
            "    except OSError:\n"
            "        pass\n"
            "assert blocked, f'pids limit did not trigger (forked {len(pids)})'\n"
        ),
        timeout_seconds=5.0,
    )
    pids_res = await sandbox.execute_cold(pids_req)
    probes["pids_limit_blocked"] = {
        "passed": bool(
            (pids_res.ok and "BLOCKED_PIDS:" in pids_res.stdout)
            or pids_res.status == "resource_exceeded"
        ),
        "status": pids_res.status,
        "stdout": pids_res.stdout.strip(),
        "cleaned_up": pids_res.cleaned_up,
    }

    # 4. Infinite loop timeout + docker kill + zero leaked containers
    timeout_req = SandboxExecRequest(
        purpose="snippet_verify",
        code="while True:\n    pass\n",
        timeout_seconds=1.5,
    )
    timeout_res = await sandbox.execute_cold(timeout_req)
    leaked_after_timeout = await _count_labeled_containers(
        sandbox, container_name=timeout_res.container_name
    )
    probes["infinite_loop_timeout_and_cleanup"] = {
        "passed": bool(
            timeout_res.status == "timeout"
            and timeout_res.cleaned_up
            and leaked_after_timeout == 0
        ),
        "status": timeout_res.status,
        "duration_ms": timeout_res.duration_ms,
        "cleaned_up": timeout_res.cleaned_up,
        "leaked_containers": leaked_after_timeout,
    }

    await pool.reap_all()
    return probes


async def _count_labeled_containers(
    sandbox: DockerSandbox, *, container_name: str | None = None
) -> int:
    if not sandbox.is_available:
        return 0
    args = ["ps", "-aq", "--filter", "label=interviewbuddy.sandbox=true"]
    if container_name:
        args.extend(["--filter", f"name=^{container_name}$"])
    rc, out, _ = await sandbox._run_subproc(
        sandbox.docker_cmd(*args),
        timeout=8.0,
    )
    if rc != 0:
        return -1
    return len([line for line in out.splitlines() if line.strip()])


async def run_benchmark(runs: int, output_path: Path, allow_mock: bool) -> int:
    cfg = SandboxConfig(
        enabled=True,
        warm_pool_size=2,
        max_concurrent_containers=2,
        pids_limit=32,
        timeout_seconds=5.0,
    )
    sandbox = DockerSandbox(cfg)
    probe = await sandbox.probe()

    if not probe["docker_available"]:
        if not allow_mock:
            print(
                json.dumps(
                    {
                        "error": "Docker daemon unavailable and --mock not set",
                        "probe": probe,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                file=sys.stderr,
            )
            return 1
        # Explicit --mock fallback ONLY when Docker is unavailable and --mock is passed
        report = {
            "benchmark": "r2_docker_sandbox_warm_pool",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "simulated": True,
            "probe": probe,
            "runs": runs,
            "note": "Explicit --mock run because Docker daemon was unreachable.",
        }
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    await sandbox.reap_labeled_containers()
    pool = DockerWarmPool(cfg, sandbox=sandbox)
    await pool.start()

    sample_req = SandboxExecRequest(
        purpose="coding_question",
        code="def two_sum(nums, target):\n    seen = {}\n    for i, x in enumerate(nums):\n        if target - x in seen:\n            return [seen[target - x], i]\n        seen[x] = i\n    return []\n",
        test_cases=[
            CodeTestCase(name="tc1", assert_expr="two_sum([2, 7, 11, 15], 9) == [0, 1]"),
            CodeTestCase(name="tc2", assert_expr="two_sum([3, 2, 4], 6) == [1, 2]"),
        ],
        timeout_seconds=5.0,
    )

    cold_latencies: list[float] = []
    warm_latencies: list[float] = []
    warm_acquire_latencies: list[float] = []
    warm_hits = 0
    cold_passes = 0
    warm_passes = 0
    audit_flags: list[str] = []

    try:
        for _ in range(runs):
            t0 = time.perf_counter()
            res = await sandbox.execute_cold(sample_req)
            wall_ms = (time.perf_counter() - t0) * 1000.0
            cold_latencies.append(wall_ms)
            if res.ok:
                cold_passes += 1
            if not audit_flags:
                audit_flags = res.docker_args_audit

        for _ in range(runs):
            if pool.ready_count == 0:
                await pool.replenish()
            t0 = time.perf_counter()
            res = await pool.execute_warm(sample_req)
            wall_ms = (time.perf_counter() - t0) * 1000.0
            warm_latencies.append(wall_ms)
            warm_acquire_latencies.append(res.acquire_ms)
            if res.exec_mode == "warm_pool":
                warm_hits += 1
            if res.ok:
                warm_passes += 1

        escape_probes = await _run_escape_probes(sandbox, pool)
    finally:
        await pool.shutdown()

    remaining_containers = await _count_labeled_containers(sandbox)
    cold_summary = _summarize_latencies(cold_latencies)
    warm_summary = _summarize_latencies(warm_latencies)
    acquire_summary = _summarize_latencies(warm_acquire_latencies)
    speedup_p50 = round(cold_summary["p50_ms"] / warm_summary["p50_ms"], 2) if warm_summary["p50_ms"] > 0 else 0.0
    speedup_p95 = round(cold_summary["p95_ms"] / warm_summary["p95_ms"], 2) if warm_summary["p95_ms"] > 0 else 0.0

    all_probes_passed = all(p.get("passed") for p in escape_probes.values()) and remaining_containers == 0
    report = {
        "benchmark": "r2_docker_sandbox_warm_pool",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "simulated": False,
        "probe": probe,
        "config": {
            "image": cfg.image,
            "memory_limit": cfg.memory_limit,
            "cpus": cfg.cpus,
            "pids_limit": cfg.pids_limit,
            "warm_pool_size": cfg.warm_pool_size,
            "max_concurrent_containers": cfg.max_concurrent_containers,
            "security_flags": sandbox.security_flags(),
        },
        "runs": runs,
        "cold_start": {
            **cold_summary,
            "passed_runs": cold_passes,
        },
        "warm_pool": {
            **warm_summary,
            "passed_runs": warm_passes,
            "warm_pool_hits": warm_hits,
            "acquire_ms": acquire_summary,
        },
        "speedup": {
            "p50_factor": speedup_p50,
            "p95_factor": speedup_p95,
        },
        "escape_probes": escape_probes,
        "leaked_containers_after_shutdown": remaining_containers,
        "all_checks_passed": bool(
            cold_passes == runs
            and warm_passes == runs
            and warm_hits == runs
            and all_probes_passed
        ),
        "docker_args_audit_sample": audit_flags,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["all_checks_passed"] else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="R2 Docker Sandbox cold vs warm pool benchmark")
    parser.add_argument("--runs", type=int, default=10, help="Number of cold and warm runs (default: 10)")
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "docs" / "benchmarks" / "sandbox-warm-pool-latest.json",
        help="Output JSON path",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Allow simulated fallback ONLY if Docker daemon is unreachable",
    )
    args = parser.parse_args()
    return asyncio.run(run_benchmark(max(1, args.runs), args.output, args.mock))


if __name__ == "__main__":
    raise SystemExit(main())
