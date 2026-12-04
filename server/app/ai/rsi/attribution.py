"""Control-vs-Canary & Release SHA cohort attribution analytics for the RSI Control Plane (M3)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rsi.online_judge import check_judge_safety_fuse
from app.models.metric import AgentMetric
from app.models.rsi import MessageFeedback, RsiEvalJob, RsiExperiment, RsiOnlineEval


def _percentile(values: list[int], ratio: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(ratio * (len(ordered) - 1)))))
    return int(ordered[idx])


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _summarize_metric_rows(
    metrics: list[AgentMetric],
    evals: list[RsiOnlineEval],
    feedbacks: list[MessageFeedback],
) -> dict[str, Any]:
    calls = len(metrics)
    errors = sum(1 for m in metrics if not m.ok)
    durations = [int(m.duration_ms or 0) for m in metrics]
    ttfts = [int(m.ttft_ms) for m in metrics if m.ttft_ms is not None]
    costs = [float(m.cost_cny or 0.0) for m in metrics if m.cost_basis == "configured_price"]

    eval_scores = [float(e.overall_score) for e in evals]
    fb_total = len(feedbacks)
    fb_down = sum(1 for f in feedbacks if f.rating == "down")

    return {
        "calls": calls,
        "errors": errors,
        "error_rate_pct": round(100.0 * errors / calls, 2) if calls else None,
        "p95_latency_ms": _percentile(durations, 0.95),
        "p95_ttft_ms": _percentile(ttfts, 0.95),
        "avg_cost_cny": round(sum(costs) / len(costs), 6) if costs else None,
        "judge_count": len(eval_scores),
        "judge_avg_score": round(sum(eval_scores) / len(eval_scores), 3) if eval_scores else None,
        "feedback_total": fb_total,
        "feedback_down": fb_down,
        "feedback_down_rate_pct": round(100.0 * fb_down / fb_total, 1) if fb_total else None,
    }


async def compute_experiment_comparison(
    session: AsyncSession,
    exp: RsiExperiment,
    *,
    window_hours: int = 72,
) -> dict[str, Any]:
    """Compute side-by-side Control vs Canary (Tier 1) or Baseline vs Release SHA (Tier 2) cohort metrics."""
    since = max(
        exp.created_at or (datetime.now(timezone.utc) - timedelta(hours=window_hours)),
        datetime.now(timezone.utc) - timedelta(hours=window_hours),
    )

    if exp.tier == RsiExperiment.TIER_1:
        m_rows = (
            await session.scalars(
                select(AgentMetric).where(
                    AgentMetric.experiment_id == exp.id,
                    AgentMetric.created_at >= since,
                ).limit(4000)
            )
        ).all()
        e_rows = (
            await session.scalars(
                select(RsiOnlineEval).where(
                    RsiOnlineEval.experiment_id == exp.id,
                    RsiOnlineEval.created_at >= since,
                ).limit(2000)
            )
        ).all()
        f_rows = (
            await session.scalars(
                select(MessageFeedback).where(
                    MessageFeedback.experiment_id == exp.id,
                    MessageFeedback.created_at >= since,
                ).limit(2000)
            )
        ).all()

        ctrl_m = [m for m in m_rows if m.variant == "control"]
        can_m = [m for m in m_rows if m.variant == "canary"]
        ctrl_e = [e for e in e_rows if e.variant == "control"]
        can_e = [e for e in e_rows if e.variant == "canary"]
        ctrl_f = [f for f in f_rows if f.variant == "control"]
        can_f = [f for f in f_rows if f.variant == "canary"]
    else:
        target_sha = exp.release_sha or ""
        base_sha = exp.baseline_release_sha or ""
        shas = [s for s in (target_sha, base_sha) if s]
        m_rows = (
            await session.scalars(
                select(AgentMetric).where(
                    AgentMetric.release_sha.in_(shas) if shas else False,
                    AgentMetric.created_at >= datetime.now(timezone.utc) - timedelta(days=14),
                ).limit(4000)
            )
        ).all() if shas else []
        e_rows = (
            await session.scalars(
                select(RsiOnlineEval).where(
                    RsiOnlineEval.release_sha.in_(shas) if shas else False,
                    RsiOnlineEval.created_at >= datetime.now(timezone.utc) - timedelta(days=14),
                ).limit(2000)
            )
        ).all() if shas else []
        f_rows = (
            await session.scalars(
                select(MessageFeedback).where(
                    MessageFeedback.release_sha.in_(shas) if shas else False,
                    MessageFeedback.created_at >= datetime.now(timezone.utc) - timedelta(days=14),
                ).limit(2000)
            )
        ).all() if shas else []

        ctrl_m = [m for m in m_rows if base_sha and m.release_sha == base_sha]
        can_m = [m for m in m_rows if target_sha and m.release_sha == target_sha]
        ctrl_e = [e for e in e_rows if base_sha and e.release_sha == base_sha]
        can_e = [e for e in e_rows if target_sha and e.release_sha == target_sha]
        ctrl_f = [f for f in f_rows if base_sha and f.release_sha == base_sha]
        can_f = [f for f in f_rows if target_sha and f.release_sha == target_sha]

    control = _summarize_metric_rows(ctrl_m, ctrl_e, ctrl_f)
    canary = _summarize_metric_rows(can_m, can_e, can_f)

    def _delta(a: float | None, b: float | None) -> float | None:
        if a is None or b is None:
            return None
        return round(b - a, 3)

    return {
        "control": control,
        "canary": canary,
        "deltas": {
            "error_rate_pp": _delta(control["error_rate_pct"], canary["error_rate_pct"]),
            "judge_score_delta": _delta(control["judge_avg_score"], canary["judge_avg_score"]),
            "p95_ttft_ratio": (
                round(canary["p95_ttft_ms"] / control["p95_ttft_ms"], 3)
                if control["p95_ttft_ms"] and canary["p95_ttft_ms"]
                else None
            ),
            "avg_cost_ratio": (
                round(canary["avg_cost_cny"] / control["avg_cost_cny"], 3)
                if control["avg_cost_cny"] and canary["avg_cost_cny"]
                else None
            ),
        },
    }


def serialize_experiment(exp: RsiExperiment, comparison: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "id": exp.id,
        "slug": exp.slug,
        "tier": exp.tier,
        "target_domain": exp.target_domain,
        "hypothesis": exp.hypothesis,
        "ledger_run_id": exp.ledger_run_id,
        "status": exp.status,
        "traffic_pct": exp.traffic_pct,
        "override_payload": exp.override_payload or {},
        "release_sha": exp.release_sha,
        "baseline_release_sha": exp.baseline_release_sha,
        "prev_backup_dir": exp.prev_backup_dir,
        "guardrails": exp.guardrails or {},
        "soak_until": _iso(exp.soak_until),
        "rollback_reason": exp.rollback_reason,
        "created_at": _iso(exp.created_at),
        "updated_at": _iso(exp.updated_at),
        "comparison": comparison,
    }


async def build_rsi_overview(session: AsyncSession, *, days: int = 14) -> dict[str, Any]:
    """Aggregate Online Judge 4D trends, safety fuse, active experiments, and low-score queue for `/dev/telemetry`."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    evals = (
        await session.scalars(
            select(RsiOnlineEval)
            .where(RsiOnlineEval.created_at >= cutoff)
            .order_by(RsiOnlineEval.id.desc())
            .limit(2000)
        )
    ).all()

    scores = [float(e.overall_score) for e in evals]
    dim_sums: dict[str, float] = defaultdict(float)
    dim_counts: dict[str, int] = defaultdict(int)
    tag_counter: Counter[str] = Counter()
    by_kind_scores: dict[str, list[float]] = defaultdict(list)
    daily_scores: dict[str, list[float]] = defaultdict(list)
    same_family_count = 0

    for e in evals:
        by_kind_scores[e.target_kind].append(float(e.overall_score))
        day_key = (_iso(e.created_at) or "")[:10]
        if day_key:
            daily_scores[day_key].append(float(e.overall_score))
        if e.same_family_judge:
            same_family_count += 1
        for k, v in (e.dimension_scores or {}).items():
            if isinstance(v, (int, float)):
                dim_sums[str(k)] += float(v)
                dim_counts[str(k)] += 1
        for tag in (e.failure_tags or []):
            if isinstance(tag, str) and tag.strip():
                tag_counter[tag.strip()] += 1

    dim_avgs = {
        k: round(dim_sums[k] / dim_counts[k], 2)
        for k in sorted(dim_sums)
        if dim_counts[k] > 0
    }
    queue_rows = (
        await session.execute(
            select(RsiEvalJob.status, func.count(RsiEvalJob.id)).group_by(RsiEvalJob.status)
        )
    ).all()
    queue_by_status = {str(st): int(cnt) for st, cnt in queue_rows}

    fuse = await check_judge_safety_fuse(session)

    low_evals = [e for e in evals if float(e.overall_score) <= 3.0][:20]
    exps = (
        await session.scalars(
            select(RsiExperiment).order_by(RsiExperiment.updated_at.desc(), RsiExperiment.id.desc()).limit(30)
        )
    ).all()
    exp_items = []
    for exp in exps:
        comp = await compute_experiment_comparison(session, exp)
        exp_items.append(serialize_experiment(exp, comp))

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": days,
        "online_judge": {
            "total_evaluated": len(evals),
            "avg_overall_score": round(sum(scores) / len(scores), 2) if scores else None,
            "dimension_averages": dim_avgs,
            "by_kind": {
                k: {"count": len(vs), "avg_score": round(sum(vs) / len(vs), 2)}
                for k, vs in by_kind_scores.items()
            },
            "same_family_ratio": round(100.0 * same_family_count / len(evals), 1) if evals else None,
            "top_failure_tags": [{"tag": t, "count": int(c)} for t, c in tag_counter.most_common(10)],
            "daily_trend": [
                {"date": d, "count": len(vs), "avg_score": round(sum(vs) / len(vs), 2)}
                for d, vs in sorted(daily_scores.items())
            ],
            "queue_by_status": queue_by_status,
            "safety_fuse": fuse,
        },
        "experiments": exp_items,
        "low_score_evals": [
            {
                "id": e.id,
                "target_kind": e.target_kind,
                "target_id": e.target_id,
                "overall_score": e.overall_score,
                "dimension_scores": e.dimension_scores or {},
                "failure_tags": e.failure_tags or [],
                "rationale": e.rationale,
                "judge_model": e.judge_model,
                "release_sha": e.release_sha,
                "experiment_id": e.experiment_id,
                "variant": e.variant,
                "created_at": _iso(e.created_at),
            }
            for e in low_evals
        ],
    }
