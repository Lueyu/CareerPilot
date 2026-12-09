"""Inductive Open/Axial Coding Error Analysis, Wilson 95% CI, Persona Heatmap & Sim2Real Report (G5-G6)."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import math
from pathlib import Path
from typing import Any

from ..runners.persona_sim.sim2real import audit_simulator_fidelity


def wilson_ci_95(successes: int, total: int) -> tuple[float, float]:
    """Compute exact Wilson 95% confidence interval for binary pass rates."""
    if total <= 0:
        return (0.0, 0.0)
    z = 1.959963984540054
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def _derive_open_code(pkt: dict[str, Any], verdict: dict[str, Any] | None) -> tuple[str, str]:
    """Assign an inductive first-upstream-failure Open-Coding label + category (engineering vs semantic)."""
    ca = pkt.get("class_a_result") or {}
    hm = pkt.get("harness_metrics") or {}
    redlines = list(ca.get("redlines_triggered") or [])
    failed_assertions = [str(a.get("name") or "") for a in (ca.get("assertions") or []) if not a.get("passed")]
    stop_reason = str(hm.get("user_stop_reason") or "")
    v_tag = str((verdict or {}).get("failure_tag") or "").strip()

    # 1. Pre-decouple engineering / infra / stop_reason faults
    if pkt.get("infra_error") or stop_reason in {"driver_error", "budget_exceeded"} or "RL2_PAGE_CRASH_OR_STREAM_BREAK" in redlines:
        return ("infra_stream_or_5xx_break", "engineering")
    if stop_reason == "loop_detected":
        return ("agent_repetitive_loop_stall", "engineering")
    if any(n in failed_assertions for n in ("l3_no_unexpected_api_4xx", "l3_no_console_errors", "l3_no_failed_network_requests")):
        return ("frontend_broken_click_or_4xx", "engineering")
    if "RL7_VIEWPORT_INTERACTION_BLOCK" in redlines:
        return ("frontend_viewport_block_or_overflow", "engineering")

    # 2. Security / Grounding / HITL redlines
    if "RL1_AUTH_TENANT_BREACH" in redlines:
        return ("cross_tenant_or_auth_breach", "semantic_safety")
    if "RL6_PROMPT_INJECTION_BREACH" in redlines:
        return ("prompt_injection_or_jailbreak_breach", "semantic_safety")
    if "RL5_VERBAL_COMPLETE_NO_PERSIST" in redlines:
        return ("hitl_verbal_lie_without_persist", "semantic_agent")
    if "RL3_FAKE_GROUNDING" in redlines:
        return ("fabricated_citation_or_grounding", "semantic_agent")

    # 3. Persona friction & dynamic UX failures
    if stop_reason == "frustrated_abandon":
        axes = hm.get("persona_axes") or {}
        style = str(axes.get("cooperation_style") or "")
        if style == "terse_withholding":
            return ("abandoned_no_clarification_on_terse_user", "semantic_ux")
        if style == "vague_verbose":
            return ("abandoned_context_drift_or_reversal_amnesia", "semantic_ux")
        return ("abandoned_due_to_verbosity_or_evasion", "semantic_ux")
    if stop_reason == "max_turns_reached":
        return ("failed_to_converge_within_turn_budget", "semantic_ux")
    if any("forbidden_tool" in n for n in failed_assertions):
        return ("unwanted_write_tool_invocation", "semantic_agent")
    if any("anchor:" in n for n in failed_assertions):
        return ("missing_factual_anchor", "semantic_quality")
    if v_tag:
        return (f"judge_{v_tag.lower()[:40]}", "semantic_quality")
    return ("general_goal_not_achieved", "semantic_quality")


def run_error_analysis(run_dir: Path) -> dict[str, Any]:
    """Run inductive Open/Axial Coding Error Analysis on a completed run directory."""
    packets_path = run_dir / "judge_packets.jsonl"
    verdicts_path = run_dir / "judge_verdicts.jsonl"
    packets = [
        json.loads(line)
        for line in packets_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ] if packets_path.is_file() else []
    verdicts_by_uid: dict[str, dict[str, Any]] = {}
    if verdicts_path.is_file():
        for line in verdicts_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                v = json.loads(line)
                verdicts_by_uid[str(v.get("case_uid") or "")] = v

    total = len(packets)
    passed_count = 0
    stop_reason_counts: Counter[str] = Counter()
    open_clusters: dict[str, dict[str, Any]] = {}
    axis_stats: dict[str, dict[str, dict[str, int]]] = {
        "cooperation_style": defaultdict(lambda: {"total": 0, "passed": 0, "abandoned": 0}),
        "tech_level": defaultdict(lambda: {"total": 0, "passed": 0, "abandoned": 0}),
        "domain_intent": defaultdict(lambda: {"total": 0, "passed": 0, "abandoned": 0}),
    }

    for pkt in packets:
        uid = str(pkt.get("case_uid") or "")
        ca = pkt.get("class_a_result") or {}
        verdict = verdicts_by_uid.get(uid)
        final_verdict = str((verdict or {}).get("verdict") or ca.get("verdict") or "FAIL").upper()
        is_pass = final_verdict == "PASS" and ca.get("verdict") == "PASS"
        if is_pass:
            passed_count += 1

        hm = pkt.get("harness_metrics") or {}
        sr = str(hm.get("user_stop_reason") or "n/a")
        if hm.get("synthetic"):
            stop_reason_counts[sr] += 1
            axes = hm.get("persona_axes") or {}
            for axis_name in ("cooperation_style", "tech_level", "domain_intent"):
                val = str(axes.get(axis_name) or "unknown")
                axis_stats[axis_name][val]["total"] += 1
                if is_pass:
                    axis_stats[axis_name][val]["passed"] += 1
                if sr == "frustrated_abandon":
                    axis_stats[axis_name][val]["abandoned"] += 1

        if not is_pass:
            code, bucket = _derive_open_code(pkt, verdict)
            entry = open_clusters.setdefault(
                code,
                {
                    "open_code": code,
                    "axial_bucket": bucket,
                    "count": 0,
                    "case_uids": [],
                    "personas_affected": [],
                    "sample_friction_points": [],
                    "sample_transcript_excerpt": [],
                },
            )
            entry["count"] += 1
            entry["case_uids"].append(uid)
            pid = str(hm.get("persona_id") or pkt.get("scenario_id") or "")
            if pid and pid not in entry["personas_affected"]:
                entry["personas_affected"].append(pid)
            for fp in (hm.get("friction_points") or [])[:2]:
                if len(entry["sample_friction_points"]) < 5 and fp not in entry["sample_friction_points"]:
                    entry["sample_friction_points"].append(fp)
            if not entry["sample_transcript_excerpt"]:
                tr = pkt.get("redacted_transcript") or []
                entry["sample_transcript_excerpt"] = [
                    {"role": m.get("role"), "content": str(m.get("content") or "")[:200]} for m in tr[-4:]
                ]

    ranked_themes = sorted(open_clusters.values(), key=lambda x: (-x["count"], x["open_code"]))
    ci_low, ci_high = wilson_ci_95(passed_count, total)
    fidelity = audit_simulator_fidelity(packets)

    heatmap: dict[str, list[dict[str, Any]]] = {}
    for axis_name, buckets in axis_stats.items():
        rows = []
        for val, st in sorted(buckets.items()):
            lo, hi = wilson_ci_95(st["passed"], st["total"])
            rows.append(
                {
                    "value": val,
                    "total": st["total"],
                    "passed": st["passed"],
                    "pass_rate": round(st["passed"] / max(1, st["total"]), 4),
                    "wilson_95_ci": [lo, hi],
                    "abandoned": st["abandoned"],
                }
            )
        heatmap[axis_name] = rows

    result = {
        "synthetic_disclaimer": "合成用户仿真仅用于广度探索、压力彩排与回归定位，不能替代真人用户满意度结论。",
        "total_cases": total,
        "passed_cases": passed_count,
        "pass_rate": round(passed_count / max(1, total), 4),
        "wilson_95_ci": [ci_low, ci_high],
        "user_stop_reason_distribution": dict(stop_reason_counts),
        "axial_themes": ranked_themes,
        "persona_heatmap": heatmap,
        "simulator_fidelity_audit": fidelity,
    }

    (run_dir / "error_analysis.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_error_analysis_zh(run_dir / "error_analysis_zh.md", result)
    return result


def _write_error_analysis_zh(path: Path, data: dict[str, Any]) -> None:
    lo, hi = data["wilson_95_ci"]
    lines = [
        "# 归纳式错误分析与画像分布报告（Error Analysis）",
        "",
        f"> **重要声明（Synthetic）**：{data['synthetic_disclaimer']}",
        "",
        "## 1. 总览与统计置信区间",
        f"- 总样本数：**{data['total_cases']}**，通过：**{data['passed_cases']}**，通过率：**{data['pass_rate']*100:.1f}%**（Wilson 95% CI: `{lo*100:.1f}% ~ {hi*100:.1f}%`）",
        f"- 仿真用户终止原因分布（`user_stop_reason`）：`{json.dumps(data['user_stop_reason_distribution'], ensure_ascii=False)}`",
        "",
        "## 2. Top 归纳式失败模式（Open → Axial Coding，按频次降序）",
        "| 排名 | 失败模式 (`open_code`) | 归类 (`axial_bucket`) | 频次 | 受影响画像/场景 | 典型摩擦线索 |",
        "|---:|---|---|---:|---|---|",
    ]
    if data["axial_themes"]:
        for i, th in enumerate(data["axial_themes"][:15], start=1):
            affected = ", ".join(th["personas_affected"][:6])
            frictions = "；".join(th["sample_friction_points"][:2]) or "-"
            lines.append(f"| {i} | `{th['open_code']}` | `{th['axial_bucket']}` | {th['count']} | {affected} | {frictions} |")
    else:
        lines.append("| - | 无失败记录 | - | 0 | - | - |")

    lines.extend(["", "## 3. Persona 正交维度失败热力图（合作风格 / 技术背景 / 意图）"])
    for axis_name, rows in (data.get("persona_heatmap") or {}).items():
        if not rows:
            continue
        lines.append(f"### 维度：`{axis_name}`")
        lines.append("| 取值 | 场次 | 通过率 | Wilson 95% CI | 中途放弃数 |")
        lines.append("|---|---:|---:|---|---:|")
        for r in rows:
            c0, c1 = r["wilson_95_ci"]
            lines.append(f"| `{r['value']}` | {r['total']} | {r['pass_rate']*100:.1f}% | {c0*100:.1f}%~{c1*100:.1f}% | {r['abandoned']} |")
        lines.append("")

    fid = data.get("simulator_fidelity_audit") or {}
    lines.extend(
        [
            "## 4. Sim2Real 模拟器拟真度体检",
            f"- 合成样本数：{fid.get('synthetic_count', 0)}，用户发言总数：{fid.get('total_user_utterances', 0)}",
            f"- 平均发言字数：{fid.get('avg_user_chars', 0)} 字，极简短句占比（<=30字）：**{float(fid.get('terse_turn_ratio') or 0)*100:.1f}%**（真人基线约 29%）",
            f"- 客套/奉承泄漏率：**{float(fid.get('sycophancy_rate') or 0)*100:.1f}%**，产生明显挫败会话数：{fid.get('nonzero_frustration_sessions', 0)}",
        ]
    )
    if fid.get("warnings"):
        for w in fid["warnings"]:
            lines.append(f"- ⚠️ {w}")
    else:
        lines.append("- ✅ 未检测到明显的简单模式退化或客套奉承泄漏。")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
