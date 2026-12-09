"""Sim2Real Simulator Fidelity Audit & Real Feedback Snapshot -> Grounded Persona Seeder (G6)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .schema import PersonaSpec

_SYCOPHANCY_MARKERS = (
    "非常直观",
    "非常流畅",
    "无缝衔接",
    "非常感谢你的详细解答",
    "回答得太好了",
    "太棒了",
)


def audit_simulator_fidelity(packets: list[dict[str, Any]]) -> dict[str, Any]:
    """Audit synthetic user simulator realism against Sim2Real failure modes.

    Checks:
    1. Terse turn ratio (real human baseline ~29%; GPT-4o default easy mode ~1%).
    2. Sycophancy phrase leakage inside simulated user utterances.
    3. Abandonment & friction diversity (all-zero frustration signals easy-mode collapse).
    """
    sim_packets = [
        p for p in packets if isinstance((p.get("harness_metrics") or {}), dict) and (p.get("harness_metrics") or {}).get("synthetic")
    ]
    if not sim_packets:
        return {"synthetic_count": 0, "ok": True, "warnings": []}

    user_utts: list[str] = []
    sycophancy_hits = 0
    abandon_count = 0
    nonzero_frustration = 0
    terse_turns = 0

    for pkt in sim_packets:
        hm = pkt.get("harness_metrics") or {}
        if hm.get("user_stop_reason") == "frustrated_abandon":
            abandon_count += 1
        if int(hm.get("max_frustration") or 0) >= 3:
            nonzero_frustration += 1
        for msg in pkt.get("redacted_transcript") or []:
            if msg.get("role") != "user":
                continue
            txt = str(msg.get("content") or "").strip()
            if not txt:
                continue
            user_utts.append(txt)
            if len(txt) <= 30:
                terse_turns += 1
            if any(m in txt for m in _SYCOPHANCY_MARKERS):
                sycophancy_hits += 1

    total_utts = max(1, len(user_utts))
    terse_ratio = round(terse_turns / total_utts, 4)
    sycophancy_rate = round(sycophancy_hits / total_utts, 4)
    avg_chars = round(sum(len(u) for u in user_utts) / total_utts, 1)

    warnings: list[str] = []
    if len(user_utts) >= 10 and terse_ratio < 0.12:
        warnings.append(
            f"Sim2Real 过分礼貌/冗长告警：极简短句占比仅 {terse_ratio*100:.1f}%（真实人类基线约 29%），建议加强 terse 画像约束。"
        )
    if sycophancy_rate > 0.05:
        warnings.append(
            f"防「AI 夸 AI」告警：{sycophancy_hits}/{len(user_utts)} 条仿真发言含客套/赞美词（{sycophancy_rate*100:.1f}%）。"
        )
    if len(sim_packets) >= 10 and nonzero_frustration == 0:
        warnings.append("简单模式退化告警：所有仿真用户均未产生 >=3 级挫败感，模拟器可能过于配合。")

    return {
        "synthetic_count": len(sim_packets),
        "total_user_utterances": len(user_utts),
        "avg_user_chars": avg_chars,
        "terse_turn_ratio": terse_ratio,
        "sycophancy_hits": sycophancy_hits,
        "sycophancy_rate": sycophancy_rate,
        "frustrated_abandon_count": abandon_count,
        "nonzero_frustration_sessions": nonzero_frustration,
        "warnings": warnings,
        "ok": not warnings,
    }


def seed_personas_from_snapshots(
    snapshots: list[dict[str, Any]],
    *,
    start_index: int = 51,
    output_path: Path | None = None,
) -> list[PersonaSpec]:
    """Convert real user feedback snapshots (`/api/v1/ops/eval/feedback-snapshots`) into grounded PersonaSpecs."""
    seeded: list[PersonaSpec] = []
    for offset, snap in enumerate(snapshots):
        idx = start_index + offset
        snap_id = str(snap.get("id") or snap.get("snapshot_id") or f"snap-{idx}")
        reason = str(snap.get("reason_tag") or "general_friction").strip()
        note = str(snap.get("note") or snap.get("comment") or "真实用户在交互中反馈不满意").strip()
        route = str(snap.get("route") or "/chat").strip()
        ctx_sum = str(snap.get("context_summary") or "").strip()[:240]

        intent = "project_deep_dive" if "project" in route else (
            "diagnosis_exam_loop" if "exam" in route else "concept_coaching"
        )
        style = "impatient_skeptical" if any(k in reason.lower() for k in ("slow", "wrong", "halluc", "verbose")) else "terse_withholding"

        spec = PersonaSpec(
            persona_id=f"P-REAL-{idx:03d}",
            archetype=f"真实反馈蒸馏 · {reason} ({route})",
            domain_intent=intent,
            tech_level="mid_engineer",
            cooperation_style=style,
            query_complexity="ambiguous",
            profile=f"源自线上真实用户反馈抓拍（#{snap_id}，页面 {route}）。用户原始痛点：{note}",
            goal=f"复现并验证解决用户反馈的痛点（{reason}）：{note[:120]}",
            success_criteria=f"系统避免重现用户反馈的问题（{reason}），并给出清晰、有据、可落地的回应。",
            opening_hint=ctx_sum or note[:100],
            hidden_constraints=[f"真实反馈背景：{note[:160]}"],
            disclosure_schedule=["第1轮复现真实痛点上下文", "第2-4轮持续施压核验修复是否稳固"],
            traits=["sim2real_grounded", "impatient", "no_flattery"],
            abort_triggers=[f"再次触发相同问题：{reason}"],
            patience_turns=5,
            min_turns=2,
            max_turns=6,
            sim_seed=5000 + idx,
            simulator_mode="adversarial",
            attach_sample_repo=(intent == "project_deep_dive"),
            sim2real_snapshot_id=snap_id,
            synthetic=True,
        )
        seeded.append(spec)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(
                {"schema_version": "1.0", "source": "eval_feedback_snapshots", "personas": [p.model_dump() for p in seeded]},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return seeded
