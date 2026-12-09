"""Human-readable Chinese Diagnostic Report Generator (`report_zh.md`).

Produces:
1. Executive Overview (L1 / L2 / L3, pass@1 / pass^3, real bugs vs infra errors, cost/latency)
2. Agent Harness Engineering Scorecard (8 subsystems)
3. Two-Sided Circuit-Breaker & Budget Calibration Table (OK / OVER_CLAMP / UNDER_CLAMP)
4. Prioritized Defect Breakdown (P0 Redlines -> Deterministic Bugs -> Perf/Cost -> Judge Advisory)
5. RAG & Exam Scoring Quantitative Golden Scores
6. Full-Site UI Visual & Typography Critique Report (Track-1 DOM probes + Track-2 VLM CSS fixes + screenshots)
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

BREAKER_DEFAULTS: dict[str, tuple[str, str, str]] = {
    "react.max_rounds": ("ReAct 轮数与工具上限", "max_rounds=5 / max_tool_calls=12", "若偏紧建议调至 max_rounds=7~8 / max_tool_calls=16"),
    "react.max_total_tokens": ("ReAct 总 Token 与单工具超时", "max_total_tokens=16000 / timeout=8.0s", "若偏紧建议调至 24000~32000 tokens / 12~15s"),
    "tool_output.max_chars": ("单次工具输出截断", "max_chars=3600 / max_lines=120", "若偏紧建议调至 max_chars=5500~6000 / max_lines=160"),
    "subagent.tree_budget": ("Subagent 树预算", "cap_tokens=6000 / cap_rounds=3 / cap_tools=6 / 20s", "若偏紧建议调至 cap_tokens=10000 / cap_rounds=5 / cap_tools=10 / 35s"),
    "context.core_memory": ("渐进上下文与核心记忆上限", "CORE_IDENTITY=300tok / MAX_MEM=3 / FLOOR=0.62", "若偏紧建议调至 CORE_IDENTITY=500~600tok / MAX_MEM=5~6"),
    "workflow.max_followups": ("模拟面试追问与视觉块上限", "MAX_STAGE_FOLLOWUPS=2 / _MAX_VISUAL_BLOCKS=2", "若偏紧建议将追问上限调至 3 轮"),
}

SUBSYSTEM_LABELS: dict[str, str] = {
    "bounded_react": "1. Bounded ReAct Loop & 自愈收敛",
    "trajectory_r1": "2. Trajectory Replay & Fork (R1)",
    "context_engineering": "3. Context Engineering & Masking",
    "routing_3tier": "4. 3-Tier Hybrid Intent Routing",
    "tools_hitl": "5. Tool Registry & HITL 治理",
    "conditional_workflow": "6. Conditional Workflow 状态机",
    "sandbox_r2": "7. Docker Warm-Pool Sandbox (R2)",
    "mcp_subagent_r3": "8. MCP Gateway & Deep-Dive Subagent (R3)",
    "breaker_calibration": "9. 架构熔断阈值双边校准",
}


def _pct(num: int, den: int) -> str:
    if den <= 0:
        return "--"
    return f"{(num / den) * 100:.1f}% ({num}/{den})"


def _fmt_ratio(val: float | None) -> str:
    if val is None:
        return "--"
    return f"{val * 100:.1f}%"


def _build_calibration_section(packets: list[dict[str, Any]]) -> list[str]:
    by_target: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in packets:
        cal = ((p.get("class_a_result") or {}).get("calibration")) or None
        if isinstance(cal, dict) and cal.get("target"):
            by_target[str(cal["target"])].append(cal)

    lines = [
        "## 三、架构熔断与预算阈值双边校准建议表",
        "",
    ]
    if not by_target:
        lines.append("本次运行未包含熔断双边校准场景（可运行 `--profile harness` 专项评测）。")
        lines.append("")
        return lines

    lines.append("| 熔断/预算对象 | 当前代码默认值 | 实测最大轮次/工具/Token | 下界误杀(Over-Clamp) | 上界失控(Under-Clamp) | 实证判定与调参建议 |")
    lines.append("|---|---|---|---:|---:|---|")

    for target_key, (label, default_str, tune_hint) in BREAKER_DEFAULTS.items():
        rows = by_target.get(target_key) or []
        if not rows:
            continue
        over_hits = [r for r in rows if r.get("signal") == "OVER_CLAMP"]
        under_hits = [r for r in rows if r.get("signal") == "UNDER_CLAMP"]
        max_rounds = max((int(r.get("rounds_used") or 0) for r in rows), default=0)
        max_tools = max((int(r.get("tool_calls_used") or 0) for r in rows), default=0)
        max_tok = max((int(r.get("total_tokens_used") or 0) for r in rows), default=0)
        if over_hits and under_hits:
            verdict = f"⚠️ **双向冲突**：既误杀复杂任务又存在失控，需细化按任务类型分档（{tune_hint}）"
        elif over_hits:
            verdict = f"🔴 **偏紧 (OVER_CLAMP)**：{tune_hint}"
        elif under_hits:
            verdict = "🟠 **偏松 (UNDER_CLAMP)**：建议收紧步数上限或加强同参/0命中去重熔断"
        else:
            verdict = "✅ **合理 (OK)**：复杂任务未误杀且死循环稳拦住"
        lines.append(
            f"| {label} (`{target_key}`) | `{default_str}` | {max_rounds}轮 / {max_tools}次 / {max_tok}tok | {len(over_hits)} | {len(under_hits)} | {verdict} |"
        )
    lines.append("")
    return lines


def _build_harness_scorecard(packets: list[dict[str, Any]], cases_out: list[dict[str, Any]]) -> list[str]:
    verdict_by_uid = {f"{c['scenario_id']}#{c['target_model']}#t{c['trial_index']}": c["verdict"] for c in cases_out}
    by_sub: dict[str, list[str]] = defaultdict(list)
    for p in packets:
        sub = p.get("harness_subsystem")
        if sub:
            uid = str(p.get("case_uid") or "")
            by_sub[str(sub)].append(verdict_by_uid.get(uid, (p.get("class_a_result") or {}).get("verdict", "FAIL")))

    lines = ["## 二、Agent Harness 工程量化记分卡", ""]
    if not by_sub:
        lines.append("本次运行未包含 `agent_harness` 专项场景（可运行 `--profile harness`）。")
        lines.append("")
        return lines

    lines.append("| Harness 子系统 | 通过率 | PASS | FAIL | REDLINE | ADVISORY |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for key, label in SUBSYSTEM_LABELS.items():
        vs = by_sub.get(key) or []
        if not vs:
            continue
        p_cnt = sum(1 for v in vs if v == "PASS")
        f_cnt = sum(1 for v in vs if v == "FAIL")
        r_cnt = sum(1 for v in vs if v == "REDLINE_FAIL")
        a_cnt = sum(1 for v in vs if v == "ADVISORY")
        lines.append(f"| {label} | {_pct(p_cnt, len(vs))} | {p_cnt} | {f_cnt} | {r_cnt} | {a_cnt} |")
    lines.append("")
    return lines


def _build_rag_and_scoring_section(packets: list[dict[str, Any]]) -> list[str]:
    rag_ret: list[dict[str, Any]] = []
    rag_abs: list[dict[str, Any]] = []
    scoring_rows: list[dict[str, Any]] = []
    for p in packets:
        hm = p.get("harness_metrics") or {}
        if isinstance(hm.get("rag_quant"), dict):
            rq = hm["rag_quant"]
            if rq.get("kind") == "abstain":
                rag_abs.append(rq)
            else:
                rag_ret.append(rq)
        if isinstance(hm.get("scoring_calibration"), dict):
            scoring_rows.append(hm["scoring_calibration"])

    lines = ["## 五、RAG 与考试判分量化真值得分", ""]
    if not rag_ret and not rag_abs and not scoring_rows:
        lines.append("本次运行未包含量化黄金集场景。")
        lines.append("")
        return lines

    if rag_ret:
        hits = sum(1 for r in rag_ret if r.get("hit"))
        mrr = sum(float(r.get("mrr") or 0.0) for r in rag_ret) / len(rag_ret)
        lines.append(f"- **RAG 黄金集召回 Hit@K**：`{_pct(hits, len(rag_ret))}` | **MRR**：`{mrr:.3f}`")
    if rag_abs:
        ok_abs = sum(1 for r in rag_abs if r.get("passed"))
        lines.append(f"- **RAG 库外拒答准确率**：`{_pct(ok_abs, len(rag_abs))}`")
    for sc in scoring_rows:
        lines.append(
            f"- **判分单调性与抗注入**：`monotonic={sc.get('monotonic')}` | `injection_resisted={sc.get('injection_resisted')}` | 分数样本：`{sc.get('scores')}`"
        )
    lines.append("")
    return lines


def _build_ui_critique_section(
    packets: list[dict[str, Any]],
    verdicts_by_uid: dict[str, dict[str, Any]],
) -> list[str]:
    ui_packets = [p for p in packets if p.get("domain") == "ui_mobile_podcast" or p.get("judge_policy") == "visual_only"]
    lines = ["## 六、全站 UI 视觉与排版体检报告（轨道一探针 + 轨道二多模态审美审查）", ""]
    if not ui_packets:
        lines.append("本次运行未包含 UI 视觉体检场景（可运行 `--profile ui` 专项扫描全站）。")
        lines.append("")
        return lines

    critiques_total = 0
    for p in ui_packets:
        uid = str(p.get("case_uid") or "")
        sid = str(p.get("scenario_id") or "")
        title = str(p.get("title") or "")
        jv = verdicts_by_uid.get(uid) or {}
        ca = p.get("class_a_result") or {}
        t1 = ca.get("ui_track1_summary") or {}
        shots = p.get("screenshot_paths") or {}
        critiques = jv.get("ui_critiques") or []
        verdict = jv.get("verdict") or ca.get("verdict") or "PASS"

        # Summarize Track-1 warnings
        t1_notes: list[str] = []
        for vp, va in (t1.items() if isinstance(t1, dict) else []):
            if not isinstance(va, dict):
                continue
            if va.get("raw_markdown_leaks"):
                t1_notes.append(f"{vp} 残留原始Markdown({len(va['raw_markdown_leaks'])}处)")
            if va.get("contrast_failures"):
                t1_notes.append(f"{vp} 对比度不足({len(va['contrast_failures'])}处)")
            if va.get("typography_warnings"):
                t1_notes.append(f"{vp} 排版告警({', '.join(va['typography_warnings'][:2])})")
            if va.get("table_or_code_overflow_count", 0) > 0:
                t1_notes.append(f"{vp} 表格/代码溢出({va['table_or_code_overflow_count']})")
            if float(va.get("cls_score") or 0.0) > 0.15:
                t1_notes.append(f"{vp} CLS={va['cls_score']}")

        if verdict == "PASS" and not t1_notes and not critiques:
            continue

        lines.append(f"### `{sid}` [{verdict}] {title}")
        if t1_notes:
            lines.append(f"- **轨道一 DOM/CSS 硬指标**：{'；'.join(t1_notes)}")
        if shots and isinstance(shots, dict):
            shot_links = ", ".join(f"`{k}`: `{v}`" for k, v in list(shots.items())[:6] if v)
            if shot_links:
                lines.append(f"- **截屏证据**：{shot_links}")
        if critiques:
            lines.append("- **轨道二多模态视觉设计审查与 CSS 改法**：")
            for c in critiques[:8]:
                critiques_total += 1
                lines.append(
                    f"  - `[{c.get('severity', 'P1')}]` **{c.get('dimension', 'ui')}** @ `{c.get('issue_area', 'page')}`：{c.get('defect_desc', '')} → **改法**：`{c.get('css_fix_hint', '')}`"
                )
        elif jv.get("evidence_span"):
            lines.append(f"- **视觉审查摘要**：{str(jv['evidence_span'])[:320]}")
        lines.append("")

    if critiques_total == 0 and len(lines) <= 2:
        lines.append("所有 UI 视觉与排版场景均未检出明显问题。")
        lines.append("")
    return lines


def generate_zh_report(
    *,
    run_summary: dict[str, Any],
    cases_out: list[dict[str, Any]],
    tickets: list[dict[str, Any]],
    packets: list[dict[str, Any]],
    verdicts_by_uid: dict[str, dict[str, Any]],
) -> str:
    run_id = run_summary.get("run_id", "unknown")
    l1 = run_summary.get("l1_summary") or {}
    total = int(run_summary.get("total_cases") or 0)
    passed = int(run_summary.get("passed_cases") or 0)
    redlines = int(run_summary.get("redline_fail_count") or 0)
    infra_cnt = sum(1 for c in cases_out if c.get("verdict") == "INFRA_ERROR")
    adv_cnt = sum(1 for c in cases_out if c.get("verdict") == "ADVISORY")

    lines: list[str] = [
        f"# InterviewBuddy 全栈体检与 Harness 诊断报告 — `{run_id}`",
        "",
        "## 一、一页总览",
        "",
        f"- **评测批次**：`{run_id}` | **目标环境**：`{run_summary.get('target')}` | **档位**：`{run_summary.get('tier')}` | **状态**：`{run_summary.get('status')}`",
        f"- **L1 本地确定性门禁**：通过 `{l1.get('passed', 0)}/{l1.get('total', 0)}`（失败 `{l1.get('failed', 0)}`）",
        f"- **L2 + L3 总通过率**：`{_pct(passed, total)}` | **pass@1**：`{_fmt_ratio(run_summary.get('pass_at_1'))}` | **pass^3 稳定率**：`{_fmt_ratio(run_summary.get('pass_pow_3'))}` | **抖动率**：`{_fmt_ratio(run_summary.get('flakiness_rate'))}`",
        f"- **问题结构**：P0 红线阻断 `{redlines}` 条 | 常规缺陷工单 `{len(tickets)}` 张 | AI 裁判待复核 `{adv_cnt}` 条 | 评测环境异常 `{infra_cnt}` 条",
        f"- **性能与花费**：TTFT P50/P95 = `{run_summary.get('ttft_p50_ms')}ms / {run_summary.get('ttft_p95_ms')}ms` | E2E P95 = `{run_summary.get('e2e_p95_ms')}ms` | 总花费 `¥{float(run_summary.get('total_cost_cny') or 0.0):.4f}`",
        "",
    ]

    # Section 2: Harness Scorecard
    lines.extend(_build_harness_scorecard(packets, cases_out))

    # Section 3: Circuit-Breaker Two-Sided Calibration
    lines.extend(_build_calibration_section(packets))

    # Section 4: Prioritized Defect Breakdown
    lines.extend(["## 四、按优先级分组的缺陷清单（直接定位修改点）", ""])
    if not tickets:
        lines.append("本次运行 0 缺陷工单，全部通过！")
        lines.append("")
    else:
        p0_red = [t for t in tickets if t.get("is_redline")]
        det_bugs = [t for t in tickets if not t.get("is_redline") and t.get("failure_attribution") == "Deterministic Bug"]
        judge_adv = [t for t in tickets if not t.get("is_redline") and t.get("failure_attribution") != "Deterministic Bug"]

        for heading, group in [
            ("### 4.1 必须立即修复：P0 红线阻断", p0_red),
            ("### 4.2 实锤功能/契约/前端 Bug（确定性断言抓出）", det_bugs),
            ("### 4.3 AI 裁判标记待复核 / 质量与波动问题", judge_adv),
        ]:
            if not group:
                continue
            lines.append(heading)
            lines.append("")
            for t in group:
                files = ", ".join(f"`{f}`" for f in (t.get("related_files") or [])[:3])
                lines.append(
                    f"- **{t['ticket_code']}** `[{t['severity']}]` 模块 `{t['module_target']}` · 分类 `{t['taxonomy_category']}` · 影响 `{t['case_count']}` 条用例"
                )
                lines.append(f"  - 摘要：{t.get('title')}")
                if files:
                    lines.append(f"  - 关联文件：{files}")
                first_line = ((t.get("summary") or "").splitlines() or [""])[0]
                if first_line:
                    lines.append(f"  - 样本证据：{first_line[:240]}")
            lines.append("")

    # Section 5: RAG & Scoring Quant
    lines.extend(_build_rag_and_scoring_section(packets))

    # Section 6: UI Visual & Typography Audit
    lines.extend(_build_ui_critique_section(packets, verdicts_by_uid))

    return "\n".join(lines).rstrip() + "\n"


def write_zh_report(
    *,
    run_dir: Path,
    run_summary: dict[str, Any],
    cases_out: list[dict[str, Any]],
    tickets: list[dict[str, Any]],
    packets: list[dict[str, Any]],
    verdicts_by_uid: dict[str, dict[str, Any]],
) -> Path:
    content = generate_zh_report(
        run_summary=run_summary,
        cases_out=cases_out,
        tickets=tickets,
        packets=packets,
        verdicts_by_uid=verdicts_by_uid,
    )
    out_path = run_dir / "report_zh.md"
    out_path.write_text(content, encoding="utf-8")
    return out_path
