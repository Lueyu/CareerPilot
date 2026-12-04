"""RSI Guardrail Circuit-Breaker & Auto-Rollback Watchdog (M3).

Supports both:
- Tier 1 (`tier1_config`): millisecond atomic DB flip to `ROLLED_BACK` (traffic=0%, zero downtime).
- Tier 2 (`tier2_release`): invokes `deploy/ops/rollback-release.ps1` to restore previous backup
  (`server/` + `web-dist/`, DB untouched under Expand-Contract rule, ~20-45s restart).

Callable from `alert_worker` (`RSI_MONITORS['rsi_guardrail']`) OR standalone via:
`python -m app.ai.rsi.watchdog --once [--dry-run] [--rollback-script ...]`
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rsi.attribution import compute_experiment_comparison
from app.ai.rsi.overrides import invalidate_override_cache
from app.models.rsi import RsiExperiment, RsiExperimentEvent
from app.platform.runtime.failure_signals import FailureCode, record_failure

DEFAULT_GUARDRAILS: dict[str, Any] = {
    "fatal_min_samples": 3,
    "quality_min_samples": 10,
    "max_5xx_rate_pct": 10.0,
    "max_worker_stale_sec": 180,
    "max_error_rate_delta_pp": 8.0,
    "max_p95_ttft_ratio": 1.40,
    "max_judge_drop": 0.60,
    "min_judge_abs": 2.80,
    "max_cost_ratio": 1.35,
}


def evaluate_guardrails(
    comparison: dict[str, Any],
    *,
    guardrails: dict[str, Any] | None = None,
    health_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic sliding-window guardrail evaluator returning breach verdict and exact reasons."""
    cfg = {**DEFAULT_GUARDRAILS, **(guardrails or {})}
    canary = comparison.get("canary") or {}
    deltas = comparison.get("deltas") or {}
    reasons: list[str] = []
    severity = "ok"

    # 1. Fatal infrastructure checks (low sample threshold N >= 3 or direct health probe)
    if isinstance(health_status, dict):
        if int(health_status.get("healthz_consecutive_failures") or 0) >= 2:
            reasons.append("healthz_consecutive_failures>=2")
            severity = "fatal"
        worker_age = health_status.get("worker_age_seconds")
        if worker_age is not None and float(worker_age) > float(cfg["max_worker_stale_sec"]):
            reasons.append(f"worker_heartbeat_stale:{worker_age}s>{cfg['max_worker_stale_sec']}s")
            severity = "fatal"
        http_5xx_rate = health_status.get("http_5xx_rate_pct")
        http_total = int(health_status.get("http_total") or 0)
        if (
            http_5xx_rate is not None
            and http_total >= int(cfg["fatal_min_samples"])
            and float(http_5xx_rate) > float(cfg["max_5xx_rate_pct"])
        ):
            reasons.append(f"http_5xx_rate:{http_5xx_rate}%>{cfg['max_5xx_rate_pct']}%")
            severity = "fatal"

    # 2. Quality & latency/cost degradation checks (guarded by quality_min_samples)
    min_n = int(cfg["quality_min_samples"])
    can_calls = int(canary.get("calls") or 0)
    if can_calls >= min_n:
        err_delta = deltas.get("error_rate_pp")
        if err_delta is not None and float(err_delta) > float(cfg["max_error_rate_delta_pp"]):
            reasons.append(f"error_rate_delta:+{err_delta}pp>+{cfg['max_error_rate_delta_pp']}pp")
            severity = "fatal" if severity == "fatal" else "degraded"
        ttft_ratio = deltas.get("p95_ttft_ratio")
        if ttft_ratio is not None and float(ttft_ratio) > float(cfg["max_p95_ttft_ratio"]):
            reasons.append(f"p95_ttft_ratio:{ttft_ratio}x>{cfg['max_p95_ttft_ratio']}x")
            severity = "fatal" if severity == "fatal" else "degraded"
        cost_ratio = deltas.get("avg_cost_ratio")
        if cost_ratio is not None and float(cost_ratio) > float(cfg["max_cost_ratio"]):
            reasons.append(f"avg_cost_ratio:{cost_ratio}x>{cfg['max_cost_ratio']}x")
            severity = "fatal" if severity == "fatal" else "degraded"

    can_judge_n = int(canary.get("judge_count") or 0)
    can_judge_avg = canary.get("judge_avg_score")
    if can_judge_n >= min_n and can_judge_avg is not None:
        if float(can_judge_avg) < float(cfg["min_judge_abs"]):
            reasons.append(f"online_judge_abs:{can_judge_avg}<{cfg['min_judge_abs']}")
            severity = "fatal" if severity == "fatal" else "degraded"
        j_delta = deltas.get("judge_score_delta")
        if j_delta is not None and float(j_delta) < -float(cfg["max_judge_drop"]):
            reasons.append(f"online_judge_drop:{j_delta}<-{cfg['max_judge_drop']}")
            severity = "fatal" if severity == "fatal" else "degraded"

    return {"breached": bool(reasons), "severity": severity, "reasons": reasons}


def invoke_tier2_rollback_script(
    script_path: Path,
    *,
    install_dir: Path,
    backup_dir: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run PowerShell rollback-release.ps1 for Tier 2 release soak breaches."""
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if not shell:
        raise FileNotFoundError("Neither 'powershell' nor 'pwsh' found in PATH")
    cmd = [shell, "-NoProfile"]
    if os.name == "nt":
        cmd.extend(["-ExecutionPolicy", "Bypass"])
    cmd.extend([
        "-File",
        str(script_path),
        "-InstallDir",
        str(install_dir),
        "-BackupDir",
        str(backup_dir),
    ])
    if dry_run:
        cmd.append("-DryRun")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return {
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "")[-2000:],
        "stderr": (proc.stderr or "")[-2000:],
        "dry_run": dry_run,
    }


async def run_watchdog_once(
    session: AsyncSession,
    *,
    health_status: dict[str, Any] | None = None,
    rollback_script: Path | None = None,
    install_dir: Path | None = None,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Evaluate all active RSI experiments and atomically trigger rollback on guardrail breach."""
    exps = (
        await session.scalars(
            select(RsiExperiment)
            .where(RsiExperiment.status.in_(RsiExperiment.ACTIVE_WATCHDOG_STATUSES))
            .order_by(RsiExperiment.id.asc())
        )
    ).all()

    results: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)
    for exp in exps:
        comparison = await compute_experiment_comparison(session, exp)
        verdict = evaluate_guardrails(
            comparison,
            guardrails=exp.guardrails if isinstance(exp.guardrails, dict) else None,
            health_status=health_status if exp.tier == RsiExperiment.TIER_2 else None,
        )
        entry: dict[str, Any] = {
            "experiment_id": exp.id,
            "slug": exp.slug,
            "tier": exp.tier,
            "status": exp.status,
            "verdict": verdict,
            "action": "none",
        }
        if verdict["breached"]:
            prev_status = exp.status
            reason = "; ".join(verdict["reasons"])
            detail: dict[str, Any] = {"reasons": verdict["reasons"], "comparison": comparison}
            if exp.tier == RsiExperiment.TIER_2 and rollback_script and exp.prev_backup_dir and install_dir:
                try:
                    script_res = invoke_tier2_rollback_script(
                        rollback_script,
                        install_dir=install_dir,
                        backup_dir=exp.prev_backup_dir,
                        dry_run=dry_run,
                    )
                    detail["rollback_script"] = script_res
                except Exception as exc:
                    detail["rollback_script_error"] = type(exc).__name__
                    record_failure(FailureCode.RSI_WATCHDOG)

            exp.status = RsiExperiment.STATUS_ROLLED_BACK
            exp.traffic_pct = 0
            exp.rollback_reason = reason[:500]
            exp.updated_at = now
            session.add(
                RsiExperimentEvent(
                    experiment_id=exp.id,
                    actor="watchdog",
                    action="auto_rollback",
                    from_status=prev_status,
                    to_status=RsiExperiment.STATUS_ROLLED_BACK,
                    detail=detail,
                )
            )
            await session.commit()
            invalidate_override_cache()
            entry["action"] = "auto_rollback"
            entry["status"] = RsiExperiment.STATUS_ROLLED_BACK
        elif exp.tier == RsiExperiment.TIER_2 and exp.status == RsiExperiment.STATUS_SOAK and exp.soak_until and now >= exp.soak_until:
            prev_status = exp.status
            exp.status = RsiExperiment.STATUS_COMPLETED
            exp.updated_at = now
            session.add(
                RsiExperimentEvent(
                    experiment_id=exp.id,
                    actor="watchdog",
                    action="soak_completed",
                    from_status=prev_status,
                    to_status=RsiExperiment.STATUS_COMPLETED,
                    detail={"comparison": comparison},
                )
            )
            await session.commit()
            entry["action"] = "soak_completed"
            entry["status"] = RsiExperiment.STATUS_COMPLETED
        results.append(entry)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CareerPilot RSI Guardrail Watchdog")
    parser.add_argument("--once", action="store_true", help="Run one evaluation pass and exit")
    parser.add_argument("--dry-run", action="store_true", help="Pass -DryRun to Tier 2 rollback script")
    parser.add_argument("--rollback-script", type=Path, default=None)
    parser.add_argument("--install-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    async def _run() -> list[dict[str, Any]]:
        from app.db import SessionLocal

        async with SessionLocal() as session:
            return await run_watchdog_once(
                session,
                rollback_script=args.rollback_script,
                install_dir=args.install_dir,
                dry_run=args.dry_run,
            )

    out = asyncio.run(_run())
    print(json.dumps({"checked": len(out), "results": out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
