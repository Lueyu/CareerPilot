"""Unified Anti-Fake Offline Evaluation Gate for CareerPilot Agent RSI (M4).

Enforces:
1. `real_llm_only=true`: Rejects `selftest`, `synthetic_transport=True`, or `llm_calls==0`
   for LLM suites as `NOT_ELIGIBLE` (cannot produce `KEEP`).
2. Dev vs SHA-256 Locked Blind Holdout isolation: verifies `blind/manifest.sha256` before
   evaluating and ONLY emits aggregate `blind_summary` (zero individual case details).
3. Pareto multi-objective gate + hard ¥5.0 per-run live spend cap (`BUDGET_EXCEEDED`).
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

GATE_SCHEMA = "careerpilot.rsi_gate_result.v1"
DEFAULT_DEV_DIR = Path(__file__).resolve().parent / "rsi_regression" / "dev"
DEFAULT_BLIND_DIR = Path(__file__).resolve().parent / "rsi_regression" / "blind"
FORBIDDEN_FAKE_MODES = frozenset({"selftest", "mock", "stub", "fake", "offline_fake", "synthetic"})


def sha256_lf_bytes(path: Path) -> str:
    """Compute SHA-256 over LF-normalized file bytes so Windows/Linux checkouts match."""
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def verify_blind_manifest(blind_dir: Path = DEFAULT_BLIND_DIR) -> dict[str, Any]:
    """Verify blind holdout `cases.jsonl` against locked `manifest.sha256`."""
    cases_path = blind_dir / "cases.jsonl"
    manifest_path = blind_dir / "manifest.sha256"
    if not cases_path.is_file() or not manifest_path.is_file():
        return {
            "verified": False,
            "reason": "blind_manifest_or_cases_missing",
            "expected_sha256": None,
            "actual_sha256": None,
        }
    expected = ""
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split()
        if parts:
            expected = parts[0].lower()
            break
    actual = sha256_lf_bytes(cases_path)
    verified = bool(expected) and (actual == expected)
    return {
        "verified": verified,
        "reason": None if verified else "blind_manifest_sha256_mismatch",
        "expected_sha256": expected or None,
        "actual_sha256": actual,
    }


def load_jsonl_cases(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    cases: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        cases.append(json.loads(text))
    return cases


def validate_report_authenticity(
    report: Mapping[str, Any],
    *,
    require_llm: bool = True,
) -> dict[str, Any]:
    """Reject selftest, synthetic transport, or zero-LLM-call reports as `NOT_ELIGIBLE`."""
    reasons: list[str] = []

    def _inspect_one(label: str, payload: Mapping[str, Any], check_llm: bool) -> None:
        mode = str(payload.get("mode") or "").strip().lower()
        if mode in FORBIDDEN_FAKE_MODES:
            reasons.append(f"{label}:selftest_or_fake_mode_forbidden({mode})")
        if bool(payload.get("synthetic_transport")):
            reasons.append(f"{label}:synthetic_transport_forbidden")
        if payload.get("real_llm_only") is False:
            reasons.append(f"{label}:real_llm_only_disabled")
        if check_llm:
            llm_calls = payload.get("llm_calls")
            if llm_calls is None or int(llm_calls) <= 0:
                reasons.append(f"{label}:zero_llm_calls")

    _inspect_one("root", report, require_llm)

    suites = report.get("suites")
    if isinstance(suites, Mapping):
        for suite_name, suite_payload in suites.items():
            if isinstance(suite_payload, Mapping):
                suite_needs_llm = require_llm and bool(suite_payload.get("requires_llm", True))
                _inspect_one(f"suite:{suite_name}", suite_payload, suite_needs_llm)

    eligible = len(reasons) == 0
    return {
        "eligible": eligible,
        "status": "ELIGIBLE" if eligible else "NOT_ELIGIBLE",
        "reasons": reasons,
    }


def sanitize_blind_results(
    raw_case_results: Sequence[Mapping[str, Any]],
    *,
    manifest_verified: bool,
) -> dict[str, Any]:
    """Information barrier: collapse blind case results into aggregate numbers only (zero case leakage)."""
    total = len(raw_case_results)
    passed = sum(1 for item in raw_case_results if bool(item.get("passed")))
    scores = [
        float(item["score"])
        for item in raw_case_results
        if isinstance(item.get("score"), (int, float))
    ]
    return {
        "manifest_verified": bool(manifest_verified),
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else None,
        "avg_score": round(sum(scores) / len(scores), 4) if scores else None,
    }


def evaluate_pareto_gate(
    baseline: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    primary_metric: str,
    max_cost_cny: float = 5.0,
    min_primary_gain: float = 0.01,
    max_secondary_drop: float = 0.01,
    max_latency_ratio: float = 1.15,
    max_cost_ratio: float = 1.15,
    blind_summary: Mapping[str, Any] | None = None,
    require_real_llm: bool = True,
) -> dict[str, Any]:
    """Apply anti-fake, budget, regression, blind isolation, and Pareto checks to decide KEEP vs DISCARD."""
    auth = validate_report_authenticity(candidate, require_llm=require_real_llm)
    reasons: list[str] = []

    sanitized_blind: dict[str, Any] | None = None
    if blind_summary is not None:
        sanitized_blind = {
            "manifest_verified": bool(blind_summary.get("manifest_verified")),
            "total": int(blind_summary.get("total") or 0),
            "passed": int(blind_summary.get("passed") or 0),
            "pass_rate": blind_summary.get("pass_rate"),
            "avg_score": blind_summary.get("avg_score"),
        }

    # 1. Anti-fake real-LLM authenticity gate
    if not auth["eligible"]:
        return {
            "schema": GATE_SCHEMA,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "verdict": "NOT_ELIGIBLE",
            "keep": False,
            "authenticity": auth,
            "reasons": list(auth["reasons"]),
            "deltas": {},
            "blind_summary": sanitized_blind,
        }

    # 2. Locked blind manifest integrity check
    if sanitized_blind is not None and not sanitized_blind["manifest_verified"]:
        return {
            "schema": GATE_SCHEMA,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "verdict": "NOT_ELIGIBLE",
            "keep": False,
            "authenticity": auth,
            "reasons": ["blind_manifest_not_verified"],
            "deltas": {},
            "blind_summary": sanitized_blind,
        }

    # 3. Hard ¥5 per-run live spend cap
    total_cost = float(candidate.get("total_cost_cny") or 0.0)
    if total_cost > float(max_cost_cny):
        return {
            "schema": GATE_SCHEMA,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "verdict": "BUDGET_EXCEEDED",
            "keep": False,
            "authenticity": auth,
            "reasons": [f"gate_cost_cny:{total_cost:.4f}>{max_cost_cny:.2f}"],
            "deltas": {"total_cost_cny": round(total_cost, 6)},
            "blind_summary": sanitized_blind,
        }

    # 4. Pytest & Dev regression 100% gate
    if candidate.get("pytest_passed") is False:
        reasons.append("pytest_failed")

    dev_reg = candidate.get("dev_regression")
    if isinstance(dev_reg, Mapping):
        dev_total = int(dev_reg.get("total") or 0)
        dev_passed = int(dev_reg.get("passed") or 0)
        if dev_total > 0 and dev_passed < dev_total:
            reasons.append(f"dev_regression_failed:{dev_passed}/{dev_total}")

    # 5. Primary & Secondary metric Pareto comparison
    base_metrics = baseline.get("metrics") if isinstance(baseline.get("metrics"), Mapping) else {}
    cand_metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), Mapping) else {}
    deltas: dict[str, Any] = {"total_cost_cny": round(total_cost, 6)}

    base_primary = base_metrics.get(primary_metric)
    cand_primary = cand_metrics.get(primary_metric)
    if not isinstance(base_primary, (int, float)) or not isinstance(cand_primary, (int, float)):
        reasons.append(f"missing_primary_metric:{primary_metric}")
    else:
        primary_delta = round(float(cand_primary) - float(base_primary), 6)
        deltas[f"primary:{primary_metric}"] = primary_delta
        if primary_delta < float(min_primary_gain):
            reasons.append(
                f"primary_metric_gain_insufficient:{primary_metric}({primary_delta:+.4f}<+{min_primary_gain:.4f})"
            )

    for key, base_val in base_metrics.items():
        if key == primary_metric or not isinstance(base_val, (int, float)):
            continue
        cand_val = cand_metrics.get(key)
        if isinstance(cand_val, (int, float)):
            diff = round(float(cand_val) - float(base_val), 6)
            deltas[f"secondary:{key}"] = diff
            if diff < -float(max_secondary_drop):
                reasons.append(
                    f"secondary_metric_regressed:{key}({diff:+.4f}<-{max_secondary_drop:.4f})"
                )

    # 6. Blind holdout non-regression check (aggregate only)
    base_blind = baseline.get("blind_summary") if isinstance(baseline.get("blind_summary"), Mapping) else None
    if sanitized_blind and base_blind:
        b_rate = base_blind.get("pass_rate")
        c_rate = sanitized_blind.get("pass_rate")
        if isinstance(b_rate, (int, float)) and isinstance(c_rate, (int, float)):
            blind_delta = round(float(c_rate) - float(b_rate), 4)
            deltas["blind_pass_rate_delta"] = blind_delta
            if blind_delta < -float(max_secondary_drop):
                reasons.append(
                    f"blind_holdout_regressed:({blind_delta:+.4f}<-{max_secondary_drop:.4f})"
                )

    # 7. P95 latency & cost/turn ratio guardrails (<= +15%)
    base_p95 = baseline.get("p95_latency_ms")
    cand_p95 = candidate.get("p95_latency_ms")
    if isinstance(base_p95, (int, float)) and isinstance(cand_p95, (int, float)) and base_p95 > 0:
        lat_ratio = round(float(cand_p95) / float(base_p95), 4)
        deltas["p95_latency_ratio"] = lat_ratio
        if lat_ratio > float(max_latency_ratio):
            reasons.append(f"p95_latency_ratio_exceeded:{lat_ratio:.3f}x>{max_latency_ratio:.2f}x")

    base_cpt = baseline.get("cost_per_turn_cny")
    cand_cpt = candidate.get("cost_per_turn_cny")
    if isinstance(base_cpt, (int, float)) and isinstance(cand_cpt, (int, float)) and base_cpt > 0:
        cost_ratio = round(float(cand_cpt) / float(base_cpt), 4)
        deltas["cost_per_turn_ratio"] = cost_ratio
        if cost_ratio > float(max_cost_ratio):
            reasons.append(f"cost_per_turn_ratio_exceeded:{cost_ratio:.3f}x>{max_cost_ratio:.2f}x")

    keep = len(reasons) == 0
    return {
        "schema": GATE_SCHEMA,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "verdict": "KEEP" if keep else "DISCARD",
        "keep": keep,
        "authenticity": auth,
        "reasons": reasons,
        "deltas": deltas,
        "blind_summary": sanitized_blind,
    }


def run_pytest_targets(targets: Sequence[str], *, cwd: Path) -> bool:
    if not targets:
        return True
    cmd = [sys.executable, "-m", "pytest", *targets, "-q"]
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    return proc.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CareerPilot Anti-Fake RSI Offline Evaluation Gate")
    parser.add_argument("--baseline", type=Path, required=True, help="Baseline live eval JSON report")
    parser.add_argument("--candidate", type=Path, required=True, help="Candidate live eval JSON report")
    parser.add_argument("--primary-metric", type=str, required=True, help="Primary target metric key in metrics{}")
    parser.add_argument("--max-cost-cny", type=float, default=5.0, help="Hard per-run live eval spend cap (CNY)")
    parser.add_argument("--min-primary-gain", type=float, default=0.01)
    parser.add_argument("--max-secondary-drop", type=float, default=0.01)
    parser.add_argument("--max-latency-ratio", type=float, default=1.15)
    parser.add_argument("--max-cost-ratio", type=float, default=1.15)
    parser.add_argument("--dev-dir", type=Path, default=DEFAULT_DEV_DIR)
    parser.add_argument("--blind-dir", type=Path, default=DEFAULT_BLIND_DIR)
    parser.add_argument("--blind-results", type=Path, default=None, help="Optional raw blind run JSON (sanitized before output)")
    parser.add_argument("--pytest-targets", nargs="*", default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    candidate = json.loads(args.candidate.read_text(encoding="utf-8"))

    if args.pytest_targets:
        candidate["pytest_passed"] = run_pytest_targets(args.pytest_targets, cwd=Path(__file__).resolve().parents[1])

    manifest_check = verify_blind_manifest(args.blind_dir)
    blind_summary: dict[str, Any] | None = None
    if args.blind_results is not None and args.blind_results.is_file():
        raw_blind = json.loads(args.blind_results.read_text(encoding="utf-8"))
        rows = raw_blind.get("cases", raw_blind) if isinstance(raw_blind, dict) else raw_blind
        blind_summary = sanitize_blind_results(
            rows if isinstance(rows, list) else [],
            manifest_verified=bool(manifest_check["verified"]),
        )
    elif isinstance(candidate.get("blind_cases"), list):
        blind_summary = sanitize_blind_results(
            candidate["blind_cases"],
            manifest_verified=bool(manifest_check["verified"]),
        )
    elif not manifest_check["verified"]:
        blind_summary = {
            "manifest_verified": False,
            "total": 0,
            "passed": 0,
            "pass_rate": None,
            "avg_score": None,
        }

    result = evaluate_pareto_gate(
        baseline,
        candidate,
        primary_metric=args.primary_metric,
        max_cost_cny=args.max_cost_cny,
        min_primary_gain=args.min_primary_gain,
        max_secondary_drop=args.max_secondary_drop,
        max_latency_ratio=args.max_latency_ratio,
        max_cost_ratio=args.max_cost_ratio,
        blind_summary=blind_summary,
        require_real_llm=True,
    )
    result["dev_case_count"] = len(load_jsonl_cases(args.dev_dir / "cases.jsonl"))
    result["blind_manifest_verified"] = bool(manifest_check["verified"])

    encoded = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0 if result["keep"] else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
