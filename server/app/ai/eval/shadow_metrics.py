"""旁路影子评测（Shadow Judge）校准误差、一致率与统计指标计算（D5）。"""
from __future__ import annotations

from typing import Any

MAX_STORED_SHADOW_REVIEWS = 10

def summarize_shadow_deltas(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute calibration & agreement metrics across compared questions."""
    compared = [i for i in items if i.get("official_points") is not None and i.get("shadow_points") is not None]
    abs_errors = [abs(float(i["shadow_points"]) - float(i["official_points"])) for i in compared]
    verdict_matches = [
        bool(i.get("official_verdict") and i.get("shadow_verdict") == i.get("official_verdict"))
        for i in compared
        if i.get("official_verdict")
    ]
    within_1pt = [err <= 1.0 for err in abs_errors]

    official_total = round(sum(float(i["official_points"]) for i in compared), 2) if compared else None
    shadow_total = round(sum(float(i["shadow_points"]) for i in items if i.get("shadow_points") is not None), 2)
    max_total = round(sum(float(i.get("max_points") or 0) for i in items), 2)
    shadow_score_100 = round(100.0 * shadow_total / max_total, 1) if max_total > 0 else None
    official_score_100 = (
        round(100.0 * official_total / max_total, 1)
        if official_total is not None and max_total > 0
        else None
    )

    return {
        "question_count": len(items),
        "compared_count": len(compared),
        "official_total_points": official_total,
        "shadow_total_points": shadow_total,
        "max_total_points": max_total,
        "official_score_100": official_score_100,
        "shadow_score_100": shadow_score_100,
        "mean_abs_error": round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else None,
        "max_abs_error": round(max(abs_errors), 4) if abs_errors else None,
        "verdict_agreement_rate": (
            round(sum(1 for m in verdict_matches if m) / len(verdict_matches), 4) if verdict_matches else None
        ),
        "within_1pt_rate": (
            round(sum(1 for w in within_1pt if w) / len(within_1pt), 4) if within_1pt else None
        ),
    }

