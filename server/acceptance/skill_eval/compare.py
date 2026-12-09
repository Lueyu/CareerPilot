"""Version comparison & KEEP/DISCARD gating script for Skill Eval (Q14=A, rsi_gate compatible).

Usage:
    python -m acceptance.skill_eval.compare --before before.json --after after.json [--output diff.json] [--markdown diff.md]
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
import json
from pathlib import Path
import sys
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[2]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from acceptance.skill_eval.schema import SKILL_COMPARE_SCHEMA  # noqa: E402

# Q14=A Four Hard Thresholds
VAL_SCORE_LIFT_MIN = 0.03
VAL_PASS_RATE_LIFT_MIN = 0.04
NL_VAL_F1_LIFT_MIN = 0.02
NL_VAL_RECALL_LIFT_MIN = 0.03
MAX_VAL_REGRESSIONS = 2
MAX_NL_FPR = 0.05
MAX_LATENCY_GROWTH_RATIO = 0.20
MAX_TOKEN_GROWTH_RATIO = 0.20


def _split_metric(report: Mapping[str, Any], split: str, key: str, default: float = 0.0) -> float:
    splits = report.get("summary", {}).get("by_split") or {}
    bucket = splits.get(split) if isinstance(splits, Mapping) else None
    if isinstance(bucket, Mapping) and bucket.get(key) is not None:
        return float(bucket[key])
    return float(report.get("summary", {}).get(key) or default)


def compare_reports(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """Compare two grader JSON reports and compute Q14=A KEEP / DISCARD verdict."""
    skill = str(after.get("skill") or before.get("skill") or "unknown")
    is_nl_trigger = skill == "nl_trigger"

    # Anti-fake guard (aligned with rsi_gate.py)
    real_llm_ok = bool(before.get("real_llm_only", False)) and bool(after.get("real_llm_only", False))

    before_cases = {str(c["id"]): c for c in (before.get("cases") or []) if isinstance(c, Mapping)}
    after_cases = {str(c["id"]): c for c in (after.get("cases") or []) if isinstance(c, Mapping)}
    common_ids = sorted(set(before_cases) & set(after_cases))

    case_diffs: list[dict[str, Any]] = []
    regressed: list[dict[str, Any]] = []
    improved: list[dict[str, Any]] = []
    val_regressed: list[dict[str, Any]] = []
    reg_split_regressed: list[dict[str, Any]] = []

    for cid in common_ids:
        b = before_cases[cid]
        a = after_cases[cid]
        b_score = float(b.get("score") or 0.0)
        a_score = float(a.get("score") or 0.0)
        b_pass = bool(b.get("passed"))
        a_pass = bool(a.get("passed"))
        delta = round(a_score - b_score, 4)
        split = str(a.get("split") or b.get("split") or "unknown")
        entry = {
            "id": cid,
            "split": split,
            "category": a.get("category") or b.get("category"),
            "before_score": b_score,
            "after_score": a_score,
            "score_delta": delta,
            "before_passed": b_pass,
            "after_passed": a_pass,
            "transition": "pass->fail" if (b_pass and not a_pass) else ("fail->pass" if (not b_pass and a_pass) else "unchanged"),
        }
        case_diffs.append(entry)
        if b_pass and not a_pass:
            regressed.append(entry)
            if split == "val":
                val_regressed.append(entry)
            elif split == "regression":
                reg_split_regressed.append(entry)
        elif not b_pass and a_pass:
            improved.append(entry)

    # Gate 1: Primary val improvement
    val_score_before = _split_metric(before, "val", "avg_score")
    val_score_after = _split_metric(after, "val", "avg_score")
    val_score_delta = round(val_score_after - val_score_before, 4)

    val_pass_before = _split_metric(before, "val", "pass_rate")
    val_pass_after = _split_metric(after, "val", "pass_rate")
    val_pass_delta = round(val_pass_after - val_pass_before, 4)

    if is_nl_trigger:
        val_f1_before = _split_metric(before, "val", "macro_f1")
        val_f1_after = _split_metric(after, "val", "macro_f1")
        val_f1_delta = round(val_f1_after - val_f1_before, 4)
        val_rec_before = _split_metric(before, "val", "positive_recall")
        val_rec_after = _split_metric(after, "val", "positive_recall")
        val_rec_delta = round(val_rec_after - val_rec_before, 4)
        val_fpr_before = _split_metric(before, "val", "negative_fpr")
        val_fpr_after = _split_metric(after, "val", "negative_fpr")
        val_fpr_delta = round(val_fpr_after - val_fpr_before, 4)
        gate1_pass = (val_f1_delta >= NL_VAL_F1_LIFT_MIN) or (val_rec_delta >= NL_VAL_RECALL_LIFT_MIN) or (val_score_delta >= VAL_SCORE_LIFT_MIN)
        gate3_pass = (val_rec_delta >= 0.0) and (val_fpr_after <= MAX_NL_FPR) and (val_fpr_delta <= 0.0001)
    else:
        val_f1_delta = None
        val_rec_delta = None
        val_fpr_after = None
        val_fpr_delta = None
        gate1_pass = (val_score_delta >= VAL_SCORE_LIFT_MIN) or (val_pass_delta >= VAL_PASS_RATE_LIFT_MIN)
        gate3_pass = True

    # Gate 2: Anti-regression redline
    reg_pass_before = _split_metric(before, "regression", "pass_rate")
    reg_pass_after = _split_metric(after, "regression", "pass_rate")
    reg_pass_delta = round(reg_pass_after - reg_pass_before, 4)
    gate2_pass = (reg_pass_delta >= -1e-9) and (len(val_regressed) <= MAX_VAL_REGRESSIONS)

    # Gate 4: Latency & token guardrails
    lat_before = float(before.get("summary", {}).get("avg_latency_ms") or 0.0)
    lat_after = float(after.get("summary", {}).get("avg_latency_ms") or 0.0)
    lat_growth = round((lat_after - lat_before) / lat_before, 4) if lat_before > 0 else 0.0

    tok_before = float(before.get("summary", {}).get("avg_tokens") or 0.0)
    tok_after = float(after.get("summary", {}).get("avg_tokens") or 0.0)
    tok_growth = round((tok_after - tok_before) / tok_before, 4) if tok_before > 0 else 0.0

    gate4_pass = (lat_growth <= MAX_LATENCY_GROWTH_RATIO) and (tok_growth <= MAX_TOKEN_GROWTH_RATIO)

    gates = {
        "real_llm_only": {"passed": real_llm_ok, "detail": "both reports real_llm_only=True" if real_llm_ok else "synthetic/fake report rejected"},
        "val_primary_lift": {
            "passed": gate1_pass,
            "val_score_delta": val_score_delta,
            "val_pass_rate_delta": val_pass_delta,
            "val_f1_delta": val_f1_delta,
            "val_recall_delta": val_rec_delta,
        },
        "anti_regression": {
            "passed": gate2_pass,
            "regression_pass_rate_delta": reg_pass_delta,
            "regression_split_regressed_count": len(reg_split_regressed),
            "val_regressed_count": len(val_regressed),
            "max_val_regressions": MAX_VAL_REGRESSIONS,
        },
        "nl_trigger_guardrail": {
            "passed": gate3_pass,
            "val_negative_fpr_after": val_fpr_after,
            "val_negative_fpr_delta": val_fpr_delta,
            "max_nl_fpr": MAX_NL_FPR,
        },
        "latency_and_token_guardrail": {
            "passed": gate4_pass,
            "latency_growth_ratio": lat_growth,
            "token_growth_ratio": tok_growth,
            "max_growth_ratio": MAX_LATENCY_GROWTH_RATIO,
        },
    }

    if not real_llm_ok:
        verdict = "NOT_ELIGIBLE"
    elif all(g["passed"] for g in gates.values()):
        verdict = "KEEP"
    else:
        verdict = "DISCARD"

    overall_before_avg = float(before.get("summary", {}).get("avg_score") or 0.0)
    overall_after_avg = float(after.get("summary", {}).get("avg_score") or 0.0)
    overall_before_pass = float(before.get("summary", {}).get("pass_rate") or 0.0)
    overall_after_pass = float(after.get("summary", {}).get("pass_rate") or 0.0)

    return {
        "schema_version": SKILL_COMPARE_SCHEMA,
        "skill": skill,
        "before_version": before.get("skill_version"),
        "after_version": after.get("skill_version"),
        "verdict": verdict,
        "recommendation": (
            f"KEEP: {skill} candidate passed all 4 hard gates on val/regression/guardrails."
            if verdict == "KEEP"
            else f"{verdict}: failed gates = {[k for k, v in gates.items() if not v['passed']]}"
        ),
        "overall": {
            "common_cases": len(common_ids),
            "avg_score_before": round(overall_before_avg, 4),
            "avg_score_after": round(overall_after_avg, 4),
            "avg_score_delta": round(overall_after_avg - overall_before_avg, 4),
            "pass_rate_before": round(overall_before_pass, 4),
            "pass_rate_after": round(overall_after_pass, 4),
            "pass_rate_delta": round(overall_after_pass - overall_before_pass, 4),
            "improved_count": len(improved),
            "regressed_count": len(regressed),
        },
        "gates": gates,
        "regressed_cases": regressed,
        "improved_cases": improved,
        "case_diffs": case_diffs,
        "rsi_gate_compat": {
            "verdict": verdict,
            "primary_metric": "val.macro_f1" if is_nl_trigger else "val.avg_score",
            "primary_delta": val_f1_delta if is_nl_trigger else val_score_delta,
            "real_llm_only": real_llm_ok,
        },
    }


def render_compare_markdown(diff: Mapping[str, Any]) -> str:
    ov = diff["overall"]
    lines = [
        f"# Skill Version Comparison: `{diff['skill']}` ({diff['before_version']} -> {diff['after_version']})",
        "",
        f"- **Verdict**: **{diff['verdict']}** — {diff['recommendation']}",
        f"- **Overall Avg Score**: `{ov['avg_score_before']:.4f}` -> `{ov['avg_score_after']:.4f}` (`{ov['avg_score_delta']:+.4f}`)",
        f"- **Overall Pass Rate**: `{ov['pass_rate_before']:.1%}` -> `{ov['pass_rate_after']:.1%}` (`{ov['pass_rate_delta']:+.1%}`)",
        f"- **Transitions**: `{ov['improved_count']}` improved (`fail->pass`), `{ov['regressed_count']}` regressed (`pass->fail`)",
        "",
        "## Hard Gates (Q14=A)",
        "| Gate | Status | Details |",
        "| --- | --- | --- |",
    ]
    for gname, gval in diff["gates"].items():
        status = "PASS" if gval["passed"] else "FAIL"
        detail_kv = ", ".join(f"{k}={v}" for k, v in gval.items() if k != "passed")
        lines.append(f"| `{gname}` | **{status}** | `{detail_kv}` |")
    if diff["regressed_cases"]:
        lines.extend(["", "## Regressed Cases (`pass -> fail`)", "| Case ID | Split | Before | After | Delta |", "| --- | --- | ---: | ---: | ---: |"])
        for r in diff["regressed_cases"]:
            lines.append(f"| `{r['id']}` | `{r['split']}` | {r['before_score']:.3f} | {r['after_score']:.3f} | {r['score_delta']:+.3f} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare before/after Skill Eval grader reports (Q14=A).")
    parser.add_argument("--before", required=True, type=Path)
    parser.add_argument("--after", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args(argv)

    before = json.loads(args.before.read_text(encoding="utf-8-sig"))
    after = json.loads(args.after.read_text(encoding="utf-8-sig"))
    diff = compare_reports(before, after)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(diff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = render_compare_markdown(diff)
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(md, encoding="utf-8")
    print(md)
    return 0 if diff["verdict"] == "KEEP" else 2


if __name__ == "__main__":
    raise SystemExit(main())
