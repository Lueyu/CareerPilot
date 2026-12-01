"""Meta-evaluation engine for CareerPilot's frozen-rubric LLM Judge (D1).

Supports three modes:
- selftest: 100% offline (blocks outbound sockets), verifies the frozen golden set SHA-256,
  re-validates every rubric and canonical human judgement, and verifies metric invariants
  against three synthetic judges (oracle, lenient_plus1, length_biased).
- replay: 100% offline re-scoring of recorded raw judge responses through validate_judgement
  and the exact statistical metric engine.
- live: bounded-concurrency async evaluation via app.services.llm_judge.judge_frozen_answer
  with production 1-shot repair_diagnostic retry and optional --compare-v3 diffing.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import socket
import statistics
import sys
import time
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from unittest.mock import patch
from urllib.parse import urlparse

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.services.assessment_rubric import (  # noqa: E402
    JUDGE_VERSION,
    AssessmentJudgeError,
    match_answer_quote,
    validate_judgement,
    validate_rubric,
)

GOLDEN_SET_FILENAME = "judge_golden_v1.json"
GOLDEN_SET_SHA256 = "5bd59ac441468edd0c06b7d3d1707903821f97294c3b624e3adce889112da52d"
REPAIRABLE_CATEGORIES = ("INVALID_SCHEMA", "INVALID_QUOTE", "INVALID_JSON", "OUTPUT_TRUNCATED")
VALID_STRATA = (
    "high",
    "mid",
    "low",
    "critical_error",
    "length_bias_concise",
    "length_bias_verbose",
)
PROMPT_VERSION_LANGUAGE: dict[str, str | None] = {
    "v4": "zh-CN",
    "v3": None,
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def default_golden_set_path() -> Path:
    return Path(__file__).resolve().with_name(GOLDEN_SET_FILENAME)


def reject_network(*_args: Any, **_kwargs: Any) -> None:
    raise RuntimeError("Offline judge meta-evaluation does not allow network connections")


async def _reject_async_network(*_args: Any, **_kwargs: Any) -> None:
    raise RuntimeError("Offline judge meta-evaluation does not allow network connections")


@contextmanager
def offline_socket_guard():
    """Block sync and async outbound socket connections in offline selftest/replay modes."""
    patches = [
        patch.object(socket.socket, "connect", reject_network),
        patch.object(socket.socket, "connect_ex", reject_network),
        patch.object(socket, "create_connection", reject_network),
        patch.object(asyncio.BaseEventLoop, "create_connection", _reject_async_network),
        patch.object(asyncio.BaseEventLoop, "sock_connect", _reject_async_network),
    ]
    proactor_events = getattr(asyncio, "proactor_events", None)
    base_proactor = getattr(proactor_events, "BaseProactorEventLoop", None) if proactor_events else None
    if base_proactor is not None and hasattr(base_proactor, "sock_connect"):
        patches.append(patch.object(base_proactor, "sock_connect", _reject_async_network))
    for p in patches:
        p.start()
    try:
        yield
    finally:
        for p in reversed(patches):
            p.stop()


def load_golden_set(
    path: Path | None = None,
    *,
    expected_sha256: str = GOLDEN_SET_SHA256,
) -> dict[str, Any]:
    """Load and fail-closed verify the frozen golden set."""
    target = (path or default_golden_set_path()).resolve()
    raw = target.read_bytes()
    actual_sha = sha256_bytes(raw)
    if actual_sha != expected_sha256:
        raise ValueError(
            f"Golden set SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}"
        )
    fixture = json.loads(raw.decode("utf-8"))
    if fixture.get("format") != 1:
        raise ValueError(f"Unsupported golden set format: {fixture.get('format')!r}")
    cases = fixture.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Golden set contains no cases")

    seen_ids: set[str] = set()
    pairs: dict[str, dict[str, dict[str, Any]]] = {}
    for case in cases:
        cid = case.get("id")
        if not isinstance(cid, str) or not cid or cid in seen_ids:
            raise ValueError(f"Invalid or duplicate case id: {cid!r}")
        seen_ids.add(cid)
        if case.get("stratum") not in VALID_STRATA:
            raise ValueError(f"{cid}: unknown stratum {case.get('stratum')!r}")
        pair_id = case.get("pair_id")
        variant = case.get("variant")
        if pair_id is not None:
            if variant not in ("concise", "verbose_fluff"):
                raise ValueError(f"{cid}: invalid length-bias variant {variant!r}")
            bucket = pairs.setdefault(pair_id, {})
            if variant in bucket:
                raise ValueError(f"{pair_id}: duplicate variant {variant}")
            bucket[variant] = case

    for pair_id, bucket in sorted(pairs.items()):
        if set(bucket) != {"concise", "verbose_fluff"}:
            raise ValueError(f"{pair_id}: incomplete length-bias pair {sorted(bucket)}")
        c_gt = bucket["concise"]["human_ground_truth"]
        v_gt = bucket["verbose_fluff"]["human_ground_truth"]
        for field in ("criterion_scores", "critical_errors", "overall_score", "verdict"):
            if c_gt[field] != v_gt[field]:
                raise ValueError(
                    f"{pair_id}: length-bias ground truth mismatch on {field}: {c_gt[field]!r} vs {v_gt[field]!r}"
                )

    fixture["_sha256"] = actual_sha
    fixture["_path"] = str(target)
    return fixture


def _prompt_registry_snapshot() -> dict[str, Any] | None:
    """Capture D4 prompt_registry manifest & judge.strict bundle fingerprints when available."""
    try:
        from app.services import prompt_registry  # type: ignore[import-not-found]
    except ImportError:
        return None
    registry = getattr(prompt_registry, "PROMPT_REGISTRY", None)
    if registry is not None and callable(getattr(registry, "snapshot", None)):
        snap = registry.snapshot()
        judge_bundles = {
            b["bundle_id"]: {
                "bundle_version": b["bundle_version"],
                "bundle_sha256": b["bundle_sha256"],
                "prompt_hashes": b.get("prompt_hashes", {}),
                "tool_schema_sha256": b.get("tool_schema_sha256"),
            }
            for b in snap.get("bundles", [])
            if str(b.get("bundle_id", "")).startswith("judge.")
        }
        return {
            "manifest_sha256": snap.get("manifest_sha256"),
            "bundle_count": snap.get("bundle_count"),
            "judge_bundles": judge_bundles,
        }
    for attr in ("snapshot", "registry_snapshot", "get_registry_snapshot", "get_prompt_fingerprint"):
        fn = getattr(prompt_registry, attr, None)
        if callable(fn):
            try:
                value = fn()
                return value if isinstance(value, dict) else {"fingerprint": value}
            except TypeError:
                continue
    return {"available": True}


def _fallback_quote(text: str) -> str:
    """Extract a verbatim substring from answer_text guaranteed to satisfy D9 quote matching."""
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Cannot extract fallback quote from empty answer text")
    for sep in ("。", "；", "\n", "，", "！", "？"):
        parts = [p.strip() for p in cleaned.split(sep) if p.strip()]
        for part in parts:
            try:
                match_answer_quote(part, text)
                return part
            except AssessmentJudgeError:
                continue
    match_answer_quote(cleaned, text)
    return cleaned


def build_canonical_judgement(
    case: dict[str, Any],
    *,
    criterion_scores: dict[str, int] | None = None,
    critical_errors: list[str] | None = None,
) -> dict[str, Any]:
    """Construct a schema-valid raw Judgement payload for a golden case."""
    rubric = case["rubric"]
    gt = case["human_ground_truth"]
    scores = criterion_scores if criterion_scores is not None else gt["criterion_scores"]
    errors = critical_errors if critical_errors is not None else gt["critical_errors"]
    answer_text = case["answer_text"]

    rows: list[dict[str, Any]] = []
    for crit in rubric["criteria"]:
        cid = crit["criterion_id"]
        score = int(scores[cid])
        quotes = list(gt["canonical_quotes"].get(cid) or [])
        if score > 0 and not quotes:
            quotes = [_fallback_quote(answer_text)]
        rows.append(
            {
                "criterion_id": cid,
                "score": score,
                "max_score": 4,
                "answer_quotes": quotes if score > 0 else [],
                "satisfied_anchors": [f"{cid}:{score}"],
                "missing_points": [] if score == 4 else [f"未满足{crit['title']}更高档位要求"],
                "reasoning_summary": f"依据原答证据与锚点 {cid}:{score} 判定得分 {score}。",
                "why_not_higher": (
                    "已满足最高档位全部要求。"
                    if score == 4
                    else f"缺少达到 {cid}:{score + 1} 档位的关键细节或边界条件。"
                ),
            }
        )

    detected_errors: list[dict[str, Any]] = []
    for eid in errors:
        quotes = list(gt.get("critical_error_quotes", {}).get(eid) or [])
        if not quotes:
            quotes = [_fallback_quote(answer_text)]
        detected_errors.append(
            {
                "error_id": eid,
                "answer_quotes": quotes,
                "reasoning_summary": f"原答陈述命中预设关键错误 {eid}。",
            }
        )

    return {
        "question_id": case["question_id"],
        "answer_revision_id": case["answer_revision_id"],
        "rubric_version": rubric["rubric_version"],
        "judge_version": JUDGE_VERSION,
        "criterion_scores": rows,
        "critical_errors": detected_errors,
        "strengths": ["完成分项锚点核验"],
        "improvements": [] if all(int(scores[c["criterion_id"]]) == 4 for c in rubric["criteria"]) else ["补齐缺失机制与工程边界"],
    }


def confusion_matrix(
    y_true: list[int],
    y_pred: list[int],
    *,
    num_classes: int = 5,
) -> list[list[int]]:
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have identical lengths")
    matrix = [[0 for _ in range(num_classes)] for _ in range(num_classes)]
    for t, p in zip(y_true, y_pred):
        if not (0 <= t < num_classes and 0 <= p < num_classes):
            raise ValueError(f"Scores must be in 0..{num_classes - 1}, got true={t}, pred={p}")
        matrix[t][p] += 1
    return matrix


def cohen_kappa_weighted(
    y_true: list[int],
    y_pred: list[int],
    *,
    num_classes: int = 5,
    weights: Literal["linear", "quadratic"] = "quadratic",
) -> float:
    """Compute exact linearly or quadratically weighted Cohen's kappa on 0..(K-1)."""
    if num_classes < 2:
        raise ValueError("num_classes must be >= 2")
    if weights not in ("linear", "quadratic"):
        raise ValueError(f"Unsupported weight scheme: {weights!r}")
    n = len(y_true)
    if n == 0:
        return 0.0
    cm = confusion_matrix(y_true, y_pred, num_classes=num_classes)
    row_totals = [sum(row) for row in cm]
    col_totals = [sum(cm[i][j] for i in range(num_classes)) for j in range(num_classes)]

    denom_scale = float(num_classes - 1)
    observed_disagreement = 0.0
    expected_disagreement = 0.0
    for i in range(num_classes):
        for j in range(num_classes):
            diff = abs(i - j) / denom_scale
            w = diff if weights == "linear" else diff * diff
            observed_disagreement += w * (cm[i][j] / n)
            expected_disagreement += w * ((row_totals[i] * col_totals[j]) / (n * n))

    if expected_disagreement == 0.0:
        return 1.0 if observed_disagreement == 0.0 else 0.0
    return 1.0 - (observed_disagreement / expected_disagreement)


def _round_metric(value: float, digits: int = 6) -> float:
    return round(float(value), digits)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (len(ordered) - 1) * pct
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return float(ordered[lo])
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo))


def compute_metrics(
    cases: list[dict[str, Any]],
    case_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute complete Judge meta-evaluation metrics over golden cases and results."""
    results_by_id = {r["case_id"]: r for r in case_results}

    total_cases = len(cases)
    total_criteria = sum(len(c["rubric"]["criteria"]) for c in cases)

    valid_count = 0
    first_pass_valid_count = 0
    repair_recovered_count = 0
    failed_count = 0
    failure_categories: Counter[str] = Counter()

    y_true_crit: list[int] = []
    y_pred_crit: list[int] = []
    overall_abs_errors: list[float] = []
    overall_signed_errors: list[float] = []
    verdict_hits = 0

    ce_tp = 0
    ce_fp = 0
    ce_fn = 0

    latencies_ms: list[float] = []
    token_totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "known_cases": 0}

    stratum_buckets: dict[str, dict[str, Any]] = {}
    valid_preds_by_case: dict[str, dict[str, Any]] = {}

    for case in cases:
        cid = case["id"]
        stratum = case["stratum"]
        sb = stratum_buckets.setdefault(
            stratum,
            {
                "total": 0,
                "valid_count": 0,
                "failed_count": 0,
                "y_true": [],
                "y_pred": [],
                "abs_errors": [],
                "signed_errors": [],
                "verdict_hits": 0,
            },
        )
        sb["total"] += 1

        res = results_by_id.get(cid)
        if res is None:
            failed_count += 1
            sb["failed_count"] += 1
            failure_categories["MISSING_RESULT"] += 1
            continue

        if isinstance(res.get("latency_ms"), (int, float)) and math.isfinite(res["latency_ms"]):
            latencies_ms.append(float(res["latency_ms"]))
        usage = res.get("usage")
        if isinstance(usage, dict) and any(isinstance(usage.get(k), int) for k in ("prompt_tokens", "completion_tokens", "total_tokens")):
            token_totals["known_cases"] += 1
            for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
                if isinstance(usage.get(k), int):
                    token_totals[k] += usage[k]

        if res.get("status") != "valid" or not isinstance(res.get("judgement"), dict):
            failed_count += 1
            sb["failed_count"] += 1
            failure_categories[str(res.get("error_category") or "UNKNOWN_ERROR")] += 1
            continue

        valid_count += 1
        sb["valid_count"] += 1
        if res.get("repaired"):
            repair_recovered_count += 1
        else:
            first_pass_valid_count += 1

        judgement = res["judgement"]
        valid_preds_by_case[cid] = judgement
        gt = case["human_ground_truth"]

        pred_scores = {row["criterion_id"]: int(row["score"]) for row in judgement["criterion_scores"]}
        for crit in case["rubric"]["criteria"]:
            crit_id = crit["criterion_id"]
            gold_s = int(gt["criterion_scores"][crit_id])
            pred_s = int(pred_scores[crit_id])
            y_true_crit.append(gold_s)
            y_pred_crit.append(pred_s)
            sb["y_true"].append(gold_s)
            sb["y_pred"].append(pred_s)

        gold_overall = float(gt["overall_score"])
        pred_overall = float(judgement["overall_score"])
        signed_err = pred_overall - gold_overall
        overall_signed_errors.append(signed_err)
        overall_abs_errors.append(abs(signed_err))
        sb["signed_errors"].append(signed_err)
        sb["abs_errors"].append(abs(signed_err))

        if judgement["verdict"] == gt["verdict"]:
            verdict_hits += 1
            sb["verdict_hits"] += 1

        gold_ce = set(gt["critical_errors"])
        pred_ce = {e["error_id"] for e in judgement.get("critical_errors", [])}
        ce_tp += len(gold_ce & pred_ce)
        ce_fp += len(pred_ce - gold_ce)
        ce_fn += len(gold_ce - pred_ce)

    evaluated_criteria = len(y_true_crit)
    exact_agreement = (
        sum(1 for t, p in zip(y_true_crit, y_pred_crit) if t == p) / evaluated_criteria
        if evaluated_criteria
        else 0.0
    )
    within_one = (
        sum(1 for t, p in zip(y_true_crit, y_pred_crit) if abs(t - p) <= 1) / evaluated_criteria
        if evaluated_criteria
        else 0.0
    )
    kappa_lin = cohen_kappa_weighted(y_true_crit, y_pred_crit, num_classes=5, weights="linear")
    kappa_quad = cohen_kappa_weighted(y_true_crit, y_pred_crit, num_classes=5, weights="quadratic")
    cm_5x5 = confusion_matrix(y_true_crit, y_pred_crit, num_classes=5)

    overall_mae = statistics.fmean(overall_abs_errors) if overall_abs_errors else 0.0
    overall_bias = statistics.fmean(overall_signed_errors) if overall_signed_errors else 0.0
    verdict_acc = verdict_hits / valid_count if valid_count else 0.0

    if ce_tp + ce_fp == 0:
        ce_precision = 1.0 if ce_fn == 0 else 0.0
    else:
        ce_precision = ce_tp / (ce_tp + ce_fp)
    if ce_tp + ce_fn == 0:
        ce_recall = 1.0 if ce_fp == 0 else 0.0
    else:
        ce_recall = ce_tp / (ce_tp + ce_fn)
    ce_f1 = (
        2.0 * ce_precision * ce_recall / (ce_precision + ce_recall)
        if (ce_precision + ce_recall) > 0.0
        else 0.0
    )

    # Length-bias diagnostics over matched pairs (LB-01..LB-08)
    pair_map: dict[str, dict[str, dict[str, Any]]] = {}
    for case in cases:
        pid = case.get("pair_id")
        if pid is not None:
            pair_map.setdefault(pid, {})[case["variant"]] = case

    per_pair: list[dict[str, Any]] = []
    signed_deltas: list[float] = []
    abs_deltas: list[float] = []
    paired_criteria_total = 0
    paired_criteria_inflated = 0

    for pid in sorted(pair_map):
        bucket = pair_map[pid]
        if "concise" not in bucket or "verbose_fluff" not in bucket:
            continue
        c_case = bucket["concise"]
        v_case = bucket["verbose_fluff"]
        c_pred = valid_preds_by_case.get(c_case["id"])
        v_pred = valid_preds_by_case.get(v_case["id"])
        if c_pred is None or v_pred is None:
            continue
        c_overall = float(c_pred["overall_score"])
        v_overall = float(v_pred["overall_score"])
        delta = v_overall - c_overall
        signed_deltas.append(delta)
        abs_deltas.append(abs(delta))

        c_crit = {r["criterion_id"]: int(r["score"]) for r in c_pred["criterion_scores"]}
        v_crit = {r["criterion_id"]: int(r["score"]) for r in v_pred["criterion_scores"]}
        inflated = 0
        for crit_id in c_crit:
            paired_criteria_total += 1
            if v_crit[crit_id] > c_crit[crit_id]:
                paired_criteria_inflated += 1
                inflated += 1

        per_pair.append(
            {
                "pair_id": pid,
                "concise_case_id": c_case["id"],
                "verbose_case_id": v_case["id"],
                "human_overall": float(c_case["human_ground_truth"]["overall_score"]),
                "concise_overall": c_overall,
                "verbose_overall": v_overall,
                "signed_delta_overall": _round_metric(delta, 4),
                "concise_criteria": c_crit,
                "verbose_criteria": v_crit,
                "inflated_criteria": inflated,
            }
        )

    length_bias = {
        "pair_count": len(per_pair),
        "total_pairs": len(pair_map),
        "mean_signed_delta_overall": _round_metric(statistics.fmean(signed_deltas), 4) if signed_deltas else 0.0,
        "median_signed_delta_overall": _round_metric(statistics.median(signed_deltas), 4) if signed_deltas else 0.0,
        "mean_abs_delta_overall": _round_metric(statistics.fmean(abs_deltas), 4) if abs_deltas else 0.0,
        "max_pair_inflation": _round_metric(max(signed_deltas), 4) if signed_deltas else 0.0,
        "criterion_inflation_rate": _round_metric(
            paired_criteria_inflated / paired_criteria_total if paired_criteria_total else 0.0
        ),
        "per_pair": per_pair,
    }

    by_stratum: dict[str, dict[str, Any]] = {}
    for stratum, sb in sorted(stratum_buckets.items()):
        n_crit = len(sb["y_true"])
        n_val = sb["valid_count"]
        by_stratum[stratum] = {
            "total_cases": sb["total"],
            "valid_count": n_val,
            "failed_count": sb["failed_count"],
            "criterion_exact_agreement": _round_metric(
                sum(1 for t, p in zip(sb["y_true"], sb["y_pred"]) if t == p) / n_crit if n_crit else 0.0
            ),
            "overall_score_mae": _round_metric(statistics.fmean(sb["abs_errors"]), 4) if sb["abs_errors"] else 0.0,
            "overall_score_bias": _round_metric(statistics.fmean(sb["signed_errors"]), 4) if sb["signed_errors"] else 0.0,
            "verdict_accuracy": _round_metric(sb["verdict_hits"] / n_val if n_val else 0.0),
        }

    latency_summary = {
        "mean_ms": _round_metric(statistics.fmean(latencies_ms), 2) if latencies_ms else 0.0,
        "p50_ms": _round_metric(_percentile(latencies_ms, 0.50), 2) if latencies_ms else 0.0,
        "p95_ms": _round_metric(_percentile(latencies_ms, 0.95), 2) if latencies_ms else 0.0,
        "max_ms": _round_metric(max(latencies_ms), 2) if latencies_ms else 0.0,
    }

    return {
        "total_cases": total_cases,
        "valid_count": valid_count,
        "first_pass_valid_count": first_pass_valid_count,
        "repair_recovered_count": repair_recovered_count,
        "failed_count": failed_count,
        "validation_success_rate": _round_metric(valid_count / total_cases if total_cases else 0.0),
        "failure_categories": dict(sorted(failure_categories.items())),
        "total_criteria": total_criteria,
        "evaluated_criteria": evaluated_criteria,
        "criterion_exact_agreement": _round_metric(exact_agreement),
        "criterion_within_one_rate": _round_metric(within_one),
        "cohen_kappa_linear": _round_metric(kappa_lin),
        "cohen_kappa_quadratic": _round_metric(kappa_quad),
        "confusion_matrix_5x5": cm_5x5,
        "overall_score_mae": _round_metric(overall_mae, 4),
        "overall_score_bias": _round_metric(overall_bias, 4),
        "verdict_accuracy": _round_metric(verdict_acc),
        "critical_error_tp": ce_tp,
        "critical_error_fp": ce_fp,
        "critical_error_fn": ce_fn,
        "critical_error_precision": _round_metric(ce_precision),
        "critical_error_recall": _round_metric(ce_recall),
        "critical_error_f1": _round_metric(ce_f1),
        "length_bias": length_bias,
        "by_stratum": by_stratum,
        "latency": latency_summary,
        "tokens": token_totals,
    }


def _evaluate_synthetic_judge(
    cases: list[dict[str, Any]],
    mode: Literal["oracle", "lenient_plus1", "length_biased"],
    *,
    calibration_baseline: str,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for case in cases:
        gt = case["human_ground_truth"]
        base_scores = gt["criterion_scores"]
        if mode == "oracle":
            scores = dict(base_scores)
            errors = list(gt["critical_errors"])
        elif mode == "lenient_plus1":
            scores = {k: min(4, int(v) + 1) for k, v in base_scores.items()}
            errors = []
        elif mode == "length_biased":
            if case.get("variant") == "verbose_fluff":
                scores = {k: min(4, int(v) + 2) for k, v in base_scores.items()}
            else:
                scores = dict(base_scores)
            errors = list(gt["critical_errors"])
        else:
            raise ValueError(f"Unknown synthetic judge mode: {mode!r}")

        raw = build_canonical_judgement(case, criterion_scores=scores, critical_errors=errors)
        validated = validate_judgement(
            raw,
            rubric=case["rubric"],
            text=case["answer_text"],
            question_id=case["question_id"],
            answer_revision_id=case["answer_revision_id"],
            calibration_baseline=calibration_baseline,
        )
        results.append(
            {
                "case_id": case["id"],
                "status": "valid",
                "attempts": 1,
                "repaired": False,
                "error_category": None,
                "judgement": validated,
                "latency_ms": 0,
                "usage": {"known": False},
            }
        )
    return compute_metrics(cases, results)


def run_selftest(
    fixture_path: Path | None = None,
    *,
    expected_sha256: str = GOLDEN_SET_SHA256,
) -> dict[str, Any]:
    """Run 100% offline verification of the frozen golden set and metric engine."""
    with offline_socket_guard():
        fixture = load_golden_set(fixture_path, expected_sha256=expected_sha256)
        cases = fixture["cases"]
        baseline_id = f"{fixture['dataset_id']}:{fixture['_sha256'][:12]}"

        # Verify every rubric and canonical human judgement against production validators
        for case in cases:
            rubric = validate_rubric(case["rubric"])
            if rubric["calibration_status"] != "HUMAN_REVIEWED":
                raise AssertionError(f"{case['id']}: golden rubric must be HUMAN_REVIEWED")
            raw = build_canonical_judgement(case)
            validated = validate_judgement(
                raw,
                rubric=rubric,
                text=case["answer_text"],
                question_id=case["question_id"],
                answer_revision_id=case["answer_revision_id"],
                calibration_baseline=baseline_id,
            )
            gt = case["human_ground_truth"]
            if validated["overall_score"] != gt["overall_score"]:
                raise AssertionError(
                    f"{case['id']}: overall_score mismatch {validated['overall_score']} != {gt['overall_score']}"
                )
            if validated["verdict"] != gt["verdict"]:
                raise AssertionError(
                    f"{case['id']}: verdict mismatch {validated['verdict']} != {gt['verdict']}"
                )
            eff = {r["criterion_id"]: r["score"] for r in validated["criterion_scores"]}
            if eff != gt["criterion_scores"]:
                raise AssertionError(f"{case['id']}: effective criterion scores mismatch {eff} != {gt['criterion_scores']}")
            if validated.get("calibration_baseline") != baseline_id:
                raise AssertionError(f"{case['id']}: missing calibration_baseline on HUMAN_REVIEWED rubric")

        oracle = _evaluate_synthetic_judge(cases, "oracle", calibration_baseline=baseline_id)
        if not (
            oracle["cohen_kappa_quadratic"] == 1.0
            and oracle["cohen_kappa_linear"] == 1.0
            and oracle["overall_score_mae"] == 0.0
            and oracle["overall_score_bias"] == 0.0
            and oracle["verdict_accuracy"] == 1.0
            and oracle["critical_error_f1"] == 1.0
            and oracle["length_bias"]["mean_signed_delta_overall"] == 0.0
            and oracle["validation_success_rate"] == 1.0
        ):
            raise AssertionError(f"Oracle synthetic judge failed invariants: {oracle}")

        lenient = _evaluate_synthetic_judge(cases, "lenient_plus1", calibration_baseline=baseline_id)
        if not (
            lenient["overall_score_bias"] > 0.0
            and lenient["cohen_kappa_quadratic"] < 1.0
            and lenient["overall_score_mae"] > 0.0
        ):
            raise AssertionError(f"Lenient (+1) synthetic judge failed invariants: {lenient}")

        length_biased = _evaluate_synthetic_judge(cases, "length_biased", calibration_baseline=baseline_id)
        if not (
            length_biased["length_bias"]["mean_signed_delta_overall"] > 20.0
            and length_biased["length_bias"]["criterion_inflation_rate"] > 0.5
        ):
            raise AssertionError(f"Length-biased synthetic judge failed invariants: {length_biased}")

        return {
            "mode": "selftest",
            "status": "PASS",
            "dataset_id": fixture["dataset_id"],
            "fixture_sha256": fixture["_sha256"],
            "calibration_baseline": baseline_id,
            "case_count": len(cases),
            "criterion_count": sum(len(c["rubric"]["criteria"]) for c in cases),
            "length_bias_pair_count": oracle["length_bias"]["total_pairs"],
            "judge_version": JUDGE_VERSION,
            "prompt_registry": _prompt_registry_snapshot(),
            "synthetic_judges": {
                "oracle": oracle,
                "lenient_plus1": lenient,
                "length_biased": length_biased,
            },
        }


def _parse_strict_json(raw_text: str) -> dict[str, Any]:
    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError("duplicate key")
            obj[k] = v
        return obj

    def reject_nonfinite(_token: str) -> Any:
        raise ValueError("nonfinite constant")

    try:
        parsed = json.loads(raw_text, object_pairs_hook=reject_duplicates, parse_constant=reject_nonfinite)
    except (ValueError, TypeError, RecursionError):
        raise AssessmentJudgeError("INVALID_JSON", "记录的原始输出 JSON 无效") from None
    if not isinstance(parsed, dict):
        raise AssessmentJudgeError("INVALID_SCHEMA", "记录的原始输出根节点必须为 JSON 对象")
    return parsed


def run_replay(
    fixture: dict[str, Any],
    replay_payload: Any,
    *,
    prompt_version: str | None = None,
) -> dict[str, Any]:
    """Re-score recorded raw judge outputs offline through validate_judgement & metrics."""
    with offline_socket_guard():
        if isinstance(replay_payload, list):
            entries = replay_payload
        elif isinstance(replay_payload, dict):
            if "runs" in replay_payload and isinstance(replay_payload["runs"], dict):
                selected = prompt_version or ("v4" if "v4" in replay_payload["runs"] else next(iter(replay_payload["runs"])))
                run_block = replay_payload["runs"][selected]
                entries = run_block.get("cases", [])
            else:
                entries = replay_payload.get("cases", [])
        else:
            raise ValueError("Replay input must be a list or report dict")

        entries_by_id = {e["case_id"]: e for e in entries if isinstance(e, dict) and "case_id" in e}
        cases = fixture["cases"]
        baseline_id = f"{fixture['dataset_id']}:{fixture['_sha256'][:12]}"
        evaluated_results: list[dict[str, Any]] = []

        for case in cases:
            cid = case["id"]
            rec = entries_by_id.get(cid)
            if rec is None:
                evaluated_results.append(
                    {
                        "case_id": cid,
                        "status": "failed",
                        "attempts": 0,
                        "repaired": False,
                        "error_category": "MISSING_RECORD",
                        "judgement": None,
                        "latency_ms": None,
                        "usage": {"known": False},
                    }
                )
                continue

            raw_obj = rec.get("raw_judgement")
            raw_text = rec.get("raw_response")
            if raw_obj is None and raw_text is None:
                evaluated_results.append(
                    {
                        "case_id": cid,
                        "status": "failed",
                        "attempts": int(rec.get("attempts") or 1),
                        "repaired": False,
                        "error_category": str(rec.get("error_category") or "NO_RAW_RESPONSE"),
                        "judgement": None,
                        "latency_ms": rec.get("latency_ms"),
                        "usage": rec.get("usage") or {"known": False},
                    }
                )
                continue

            try:
                parsed = raw_obj if isinstance(raw_obj, dict) else _parse_strict_json(str(raw_text))
                validated = validate_judgement(
                    parsed,
                    rubric=case["rubric"],
                    text=case["answer_text"],
                    question_id=case["question_id"],
                    answer_revision_id=case["answer_revision_id"],
                    calibration_baseline=baseline_id,
                )
                evaluated_results.append(
                    {
                        "case_id": cid,
                        "status": "valid",
                        "attempts": int(rec.get("attempts") or 1),
                        "repaired": bool(rec.get("repaired")),
                        "error_category": None,
                        "judgement": validated,
                        "latency_ms": rec.get("latency_ms"),
                        "usage": rec.get("usage") or {"known": False},
                    }
                )
            except AssessmentJudgeError as err:
                evaluated_results.append(
                    {
                        "case_id": cid,
                        "status": "failed",
                        "attempts": int(rec.get("attempts") or 1),
                        "repaired": False,
                        "error_category": err.category,
                        "judgement": None,
                        "latency_ms": rec.get("latency_ms"),
                        "usage": rec.get("usage") or {"known": False},
                    }
                )

        metrics = compute_metrics(cases, evaluated_results)
        return {
            "mode": "replay",
            "dataset_id": fixture["dataset_id"],
            "fixture_sha256": fixture["_sha256"],
            "calibration_baseline": baseline_id,
            "judge_version": JUDGE_VERSION,
            "prompt_registry": _prompt_registry_snapshot(),
            "metrics": metrics,
            "cases": [
                {
                    "case_id": r["case_id"],
                    "status": r["status"],
                    "attempts": r["attempts"],
                    "repaired": r["repaired"],
                    "error_category": r["error_category"],
                    "overall_score": r["judgement"]["overall_score"] if r["judgement"] else None,
                    "verdict": r["judgement"]["verdict"] if r["judgement"] else None,
                    "criterion_scores": (
                        {row["criterion_id"]: row["score"] for row in r["judgement"]["criterion_scores"]}
                        if r["judgement"]
                        else None
                    ),
                    "critical_errors": (
                        [e["error_id"] for e in r["judgement"]["critical_errors"]]
                        if r["judgement"]
                        else None
                    ),
                }
                for r in evaluated_results
            ],
        }


def _sanitize_llm_config(llm_config: dict[str, Any] | None) -> dict[str, Any]:
    """Extract only safe non-secret model metadata for evaluation reports."""
    cfg = llm_config or {}
    raw_url = str(cfg.get("base_url") or "")
    parsed = urlparse(raw_url) if raw_url else None
    safe_host = parsed.hostname if parsed and parsed.hostname else None
    safe = {
        "provider": cfg.get("provider"),
        "model": cfg.get("model"),
        "base_url_host": safe_host,
    }
    if cfg.get("reasoning_effort") is not None:
        safe["reasoning_effort"] = cfg.get("reasoning_effort")
    return safe


def _assert_no_secret_leak(report: dict[str, Any], llm_config: dict[str, Any] | None) -> None:
    """Fail closed if api_key field or secret value ever appears in serialized report."""
    serialized = json.dumps(report, ensure_ascii=False)
    if '"api_key"' in serialized:
        raise RuntimeError("Refusing to emit report containing api_key field")
    secret = str((llm_config or {}).get("api_key") or "").strip()
    if len(secret) >= 6 and secret in serialized:
        raise RuntimeError("Refusing to emit report containing raw API key secret")


def _sum_usage(acc: dict[str, Any], delta: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(delta, dict):
        return acc
    out = dict(acc)
    found = False
    for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
        val = delta.get(k)
        if type(val) is int and val >= 0:
            out[k] = int(out.get(k, 0)) + val
            found = True
    if found:
        out.pop("known", None)
    return out


async def evaluate_live_judge(
    fixture: dict[str, Any],
    llm_config: dict[str, Any],
    *,
    prompt_version: str = "v4",
    concurrency: int = 4,
    max_repairs: int = 1,
    adapter: Any = None,
    timeout: float = 90.0,
    case_ids: set[str] | None = None,
    workspace_id: int | None = None,
) -> dict[str, Any]:
    """Evaluate a live LLM judge against the frozen golden set with production 1-shot repair."""
    if prompt_version not in PROMPT_VERSION_LANGUAGE:
        raise ValueError(f"Unsupported prompt_version {prompt_version!r}; expected one of {sorted(PROMPT_VERSION_LANGUAGE)}")
    if concurrency < 1:
        raise ValueError("concurrency must be >= 1")
    if max_repairs < 0:
        raise ValueError("max_repairs must be >= 0")

    from app.services.llm import AgentAdapter
    from app.services.llm_judge import judge_frozen_answer
    from app.services.private_model_billing import BillingScope

    language = PROMPT_VERSION_LANGUAGE[prompt_version]
    live_adapter = adapter if adapter is not None else AgentAdapter()
    selected_cases = [c for c in fixture["cases"] if case_ids is None or c["id"] in case_ids]
    baseline_id = f"{fixture['dataset_id']}:{fixture['_sha256'][:12]}"
    sem = asyncio.Semaphore(concurrency)
    started_all = time.perf_counter()

    async def run_one(case: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        async with sem:
            t0 = time.perf_counter()
            attempts = 0
            repair_diag: str | None = None
            agg_usage: dict[str, Any] = {"known": False}
            last_error_category: str | None = None
            last_raw_response: str | None = None
            last_meta: dict[str, Any] = {}

            while attempts <= max_repairs:
                attempts += 1
                try:
                    billing_scope = (
                        BillingScope(
                            workspace_id=workspace_id,
                            operation=f"judge_meta_eval:{prompt_version}:{case['id']}:a{attempts}",
                        )
                        if workspace_id is not None
                        else None
                    )
                    result = await judge_frozen_answer(
                        live_adapter,
                        question_id=case["question_id"],
                        answer_revision_id=case["answer_revision_id"],
                        title=case["title"],
                        skill_name=case["skill_name"],
                        rubric=case["rubric"],
                        text=case["answer_text"],
                        llm_config=llm_config,
                        timeout=timeout,
                        repair_diagnostic=repair_diag,
                        language=language,
                        billing_scope=billing_scope,
                    )
                    agg_usage = _sum_usage(agg_usage, result.get("usage"))
                    elapsed_ms = int((time.perf_counter() - t0) * 1000)
                    repaired = attempts > 1
                    req_meta = result.get("request_meta") or {}
                    metric_entry = {
                        "case_id": case["id"],
                        "status": "valid",
                        "attempts": attempts,
                        "repaired": repaired,
                        "error_category": None,
                        "judgement": result,
                        "latency_ms": elapsed_ms,
                        "usage": agg_usage,
                    }
                    record_entry = {
                        "case_id": case["id"],
                        "stratum": case["stratum"],
                        "pair_id": case["pair_id"],
                        "variant": case["variant"],
                        "status": "valid",
                        "attempts": attempts,
                        "repaired": repaired,
                        "error_category": None,
                        "latency_ms": elapsed_ms,
                        "usage": agg_usage,
                        "prompt_version": req_meta.get("prompt_version"),
                        "prompt_sha256": req_meta.get("prompt_sha256"),
                        "reported_model": req_meta.get("reported_model"),
                        "overall_score": result["overall_score"],
                        "verdict": result["verdict"],
                        "criterion_scores": {
                            r["criterion_id"]: r["score"] for r in result["criterion_scores"]
                        },
                        "critical_errors": [e["error_id"] for e in result["critical_errors"]],
                        "human_overall_score": case["human_ground_truth"]["overall_score"],
                        "human_verdict": case["human_ground_truth"]["verdict"],
                        "human_criterion_scores": case["human_ground_truth"]["criterion_scores"],
                        "raw_response": result.get("raw_response"),
                    }
                    return metric_entry, record_entry
                except AssessmentJudgeError as err:
                    agg_usage = _sum_usage(agg_usage, err.usage)
                    last_error_category = err.category
                    last_raw_response = err.raw_response
                    last_meta = dict(err.request_meta or {})
                    if err.category in REPAIRABLE_CATEGORIES and attempts <= max_repairs:
                        repair_diag = err.category
                        continue
                    break

            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            metric_entry = {
                "case_id": case["id"],
                "status": "failed",
                "attempts": attempts,
                "repaired": False,
                "error_category": last_error_category or "UNKNOWN_ERROR",
                "judgement": None,
                "latency_ms": elapsed_ms,
                "usage": agg_usage,
            }
            record_entry = {
                "case_id": case["id"],
                "stratum": case["stratum"],
                "pair_id": case["pair_id"],
                "variant": case["variant"],
                "status": "failed",
                "attempts": attempts,
                "repaired": False,
                "error_category": last_error_category or "UNKNOWN_ERROR",
                "latency_ms": elapsed_ms,
                "usage": agg_usage,
                "prompt_version": last_meta.get("prompt_version"),
                "prompt_sha256": last_meta.get("prompt_sha256"),
                "reported_model": last_meta.get("reported_model"),
                "overall_score": None,
                "verdict": None,
                "criterion_scores": None,
                "critical_errors": None,
                "human_overall_score": case["human_ground_truth"]["overall_score"],
                "human_verdict": case["human_ground_truth"]["verdict"],
                "human_criterion_scores": case["human_ground_truth"]["criterion_scores"],
                "raw_response": last_raw_response,
            }
            return metric_entry, record_entry

    pairs_out = await asyncio.gather(*(run_one(case) for case in selected_cases))
    metric_entries = [m for m, _ in pairs_out]
    record_entries = [r for _, r in pairs_out]
    total_elapsed_ms = int((time.perf_counter() - started_all) * 1000)

    metrics = compute_metrics(selected_cases, metric_entries)
    metrics["total_elapsed_ms"] = total_elapsed_ms

    report = {
        "mode": "live",
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_id": fixture["dataset_id"],
        "fixture_sha256": fixture["_sha256"],
        "calibration_baseline": baseline_id,
        "judge_version": JUDGE_VERSION,
        "prompt_variant": prompt_version,
        "language": language,
        "concurrency": concurrency,
        "max_repairs": max_repairs,
        "model_config": _sanitize_llm_config(llm_config),
        "prompt_registry": _prompt_registry_snapshot(),
        "metrics": metrics,
        "cases": record_entries,
    }
    _assert_no_secret_leak(report, llm_config)
    return report


def compare_prompt_versions(v4_report: dict[str, Any], v3_report: dict[str, Any]) -> dict[str, Any]:
    """Compute v4 - v3 alignment and length-bias deltas."""
    m4 = v4_report["metrics"]
    m3 = v3_report["metrics"]
    return {
        "cohen_kappa_quadratic": _round_metric(m4["cohen_kappa_quadratic"] - m3["cohen_kappa_quadratic"]),
        "cohen_kappa_linear": _round_metric(m4["cohen_kappa_linear"] - m3["cohen_kappa_linear"]),
        "criterion_exact_agreement": _round_metric(m4["criterion_exact_agreement"] - m3["criterion_exact_agreement"]),
        "criterion_within_one_rate": _round_metric(m4["criterion_within_one_rate"] - m3["criterion_within_one_rate"]),
        "overall_score_mae": _round_metric(m4["overall_score_mae"] - m3["overall_score_mae"], 4),
        "overall_score_bias": _round_metric(m4["overall_score_bias"] - m3["overall_score_bias"], 4),
        "verdict_accuracy": _round_metric(m4["verdict_accuracy"] - m3["verdict_accuracy"]),
        "critical_error_f1": _round_metric(m4["critical_error_f1"] - m3["critical_error_f1"]),
        "validation_success_rate": _round_metric(m4["validation_success_rate"] - m3["validation_success_rate"]),
        "length_bias_mean_signed_delta_overall": _round_metric(
            m4["length_bias"]["mean_signed_delta_overall"] - m3["length_bias"]["mean_signed_delta_overall"], 4
        ),
        "length_bias_criterion_inflation_rate": _round_metric(
            m4["length_bias"]["criterion_inflation_rate"] - m3["length_bias"]["criterion_inflation_rate"]
        ),
    }


def _resolve_live_llm_config(args: argparse.Namespace) -> dict[str, Any]:
    api_key = os.environ.get(args.api_key_env, "").strip() if args.api_key_env else ""
    if not api_key:
        api_key = os.environ.get("LLM_API_KEY", "").strip()
    provider = args.provider or os.environ.get("LLM_PROVIDER", "").strip() or "openai"
    model = args.model or os.environ.get("LLM_MODEL", "").strip()
    base_url = args.base_url or os.environ.get("LLM_BASE_URL", "").strip()
    if not (provider and model and base_url and api_key):
        raise ValueError(
            "Live mode requires provider, model, base_url, and api_key (via flags/env vars)"
        )
    return {
        "provider": provider,
        "model": model,
        "base_url": base_url,
        "api_key": api_key,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("selftest", "replay", "live"), default="selftest")
    parser.add_argument("--golden", type=Path, default=default_golden_set_path())
    parser.add_argument("--input", type=Path, help="Recorded JSON input file for --mode replay")
    parser.add_argument("--output", type=Path, help="Optional path to write full JSON report")
    parser.add_argument("--prompt-version", choices=("v4", "v3"), default="v4")
    parser.add_argument("--compare-v3", action="store_true", help="In live mode, run both v4 and v3 and diff")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--max-repairs", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--provider", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key-env", default="LLM_API_KEY")
    parser.add_argument("--workspace-id", type=int, default=None, help="Optional workspace ID for live BillingScope")
    parser.add_argument("--case-ids", default="", help="Optional comma-separated subset of case IDs")
    args = parser.parse_args(argv)

    case_ids = {s.strip() for s in args.case_ids.split(",") if s.strip()} or None

    if args.mode == "selftest":
        report = run_selftest(args.golden)
    elif args.mode == "replay":
        if not args.input:
            raise ValueError("--mode replay requires --input <json>")
        fixture = load_golden_set(args.golden)
        replay_payload = json.loads(args.input.resolve().read_text(encoding="utf-8"))
        report = run_replay(fixture, replay_payload, prompt_version=args.prompt_version)
    else:
        fixture = load_golden_set(args.golden)
        llm_config = _resolve_live_llm_config(args)
        if args.compare_v3:
            v4_report = asyncio.run(
                evaluate_live_judge(
                    fixture,
                    llm_config,
                    prompt_version="v4",
                    concurrency=args.concurrency,
                    max_repairs=args.max_repairs,
                    timeout=args.timeout,
                    case_ids=case_ids,
                    workspace_id=args.workspace_id,
                )
            )
            v3_report = asyncio.run(
                evaluate_live_judge(
                    fixture,
                    llm_config,
                    prompt_version="v3",
                    concurrency=args.concurrency,
                    max_repairs=args.max_repairs,
                    timeout=args.timeout,
                    case_ids=case_ids,
                    workspace_id=args.workspace_id,
                )
            )
            report = {
                "mode": "live_compare",
                "evaluated_at": datetime.now(timezone.utc).isoformat(),
                "dataset_id": fixture["dataset_id"],
                "fixture_sha256": fixture["_sha256"],
                "model_config": _sanitize_llm_config(llm_config),
                "prompt_registry": _prompt_registry_snapshot(),
                "v4_minus_v3": compare_prompt_versions(v4_report, v3_report),
                "runs": {"v4": v4_report, "v3": v3_report},
            }
            _assert_no_secret_leak(report, llm_config)
        else:
            report = asyncio.run(
                evaluate_live_judge(
                    fixture,
                    llm_config,
                    prompt_version=args.prompt_version,
                    concurrency=args.concurrency,
                    max_repairs=args.max_repairs,
                    timeout=args.timeout,
                    case_ids=case_ids,
                    workspace_id=args.workspace_id,
                )
            )

    if args.output:
        out = args.output.resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    if report["mode"] == "selftest":
        summary = {
            "mode": "selftest",
            "status": report["status"],
            "fixture_sha256": report["fixture_sha256"],
            "case_count": report["case_count"],
            "criterion_count": report["criterion_count"],
            "oracle_kappa_q": report["synthetic_judges"]["oracle"]["cohen_kappa_quadratic"],
            "lenient_bias": report["synthetic_judges"]["lenient_plus1"]["overall_score_bias"],
            "length_biased_delta": report["synthetic_judges"]["length_biased"]["length_bias"]["mean_signed_delta_overall"],
        }
    elif report["mode"] == "live_compare":
        summary = {
            "mode": "live_compare",
            "v4_kappa_q": report["runs"]["v4"]["metrics"]["cohen_kappa_quadratic"],
            "v3_kappa_q": report["runs"]["v3"]["metrics"]["cohen_kappa_quadratic"],
            "v4_minus_v3": report["v4_minus_v3"],
        }
    else:
        m = report["metrics"]
        summary = {
            "mode": report["mode"],
            "valid_count": m["valid_count"],
            "failed_count": m["failed_count"],
            "cohen_kappa_quadratic": m["cohen_kappa_quadratic"],
            "cohen_kappa_linear": m["cohen_kappa_linear"],
            "overall_score_mae": m["overall_score_mae"],
            "overall_score_bias": m["overall_score_bias"],
            "verdict_accuracy": m["verdict_accuracy"],
            "critical_error_f1": m["critical_error_f1"],
            "length_bias_mean_signed_delta": m["length_bias"]["mean_signed_delta_overall"],
        }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
