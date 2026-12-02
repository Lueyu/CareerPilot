"""Owner-only Developer Telemetry analytics, Zero-LLM deterministic insights & external Coding Agent export service.

Reads `system_diagnostics` (and existing `agent_metrics` summaries) to power `/dev/telemetry`
without deploying any cloud-side LLM/agent. All exported bundles are defensively redacted.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system_diagnostic import SystemDiagnostic
from app.services.diagnostics import redact_sensitive_payload, redact_sensitive_text


_VALID_INCLUDE_SLICES = frozenset({"kpi", "funnel", "errors", "repairs", "models", "billing", "samples"})
_VALID_LAYERS = frozenset({"input", "raw_output", "validation", "context"})

_TEMPLATE_META: dict[str, dict[str, str]] = {
    "optimize_prompt": {
        "title": "Prompt 与 Schema 校验优化任务",
        "goal": (
            "请基于以下生产环境脱敏遥测与失败样本，分析导致 live_exam 首轮通过率下降或触发题库补齐的根因，"
            "并给出最小可验证的 Prompt 契约、前置规范化规则或分批参数改动方案（附 pytest 回归用例）。"
        ),
    },
    "fix_bug": {
        "title": "线上报错根因定位与修复任务",
        "goal": (
            "请结合以下报错分布、高频失败字段与 4 层复现快照，定位后端或模型适配层代码缺陷，"
            "说明触发链路并给出可直接落地的修复 Patch 与单元测试。"
        ),
    },
    "perf_review": {
        "title": "TTFT / P95 延迟与模型路由性能调优任务",
        "goal": (
            "请结合以下分模型 TTFT P50/P95、总耗时分布、截断率与重试轮次，识别主要延迟瓶颈，"
            "提出分批大小、output_limit、超时预算或模型路由优化建议。"
        ),
    },
    "billing_audit": {
        "title": "模型计费超额与 Token-Only 兜底审计任务",
        "goal": (
            "请结合以下 billing_overrun 记录与未定价模型 token_only 降级统计，检查预留估算系数、"
            "价格表覆盖缺口与日预算控制是否合理，给出精确调整建议。"
        ),
    },
}


def _window_start(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _rate(part: int, total: int) -> float | None:
    if total <= 0:
        return None
    return round(100.0 * part / total, 1)


def _estimate_tokens(text: str) -> int:
    """Fast deterministic token estimate for export preview."""
    if not text:
        return 0
    return max(1, len(text) // 3)


def _related_files_for_diagnostic(diag: SystemDiagnostic) -> list[str]:
    cat = diag.category or ""
    code = (diag.error_code or "").upper()
    summary = diag.summary or {}
    fields = [str(f) for f in (summary.get("failing_fields") or [])]

    files: list[str] = []
    if cat == SystemDiagnostic.CATEGORY_EXAM_GENERATION or "LIVE" in code:
        files.extend([
            "server/app/services/interview_exam.py",
            "server/app/services/live_exam_tasks.py",
        ])
        if any("blank" in f or "rubric" in f or "options" in f for f in fields):
            files.append("server/app/services/prompt_registry.py")
    elif cat == SystemDiagnostic.CATEGORY_BILLING_OVERRUN or "BILLING" in code or "BUDGET" in code:
        files.append("server/app/services/private_model_billing.py")
    elif "LLM" in code:
        files.extend([
            "server/app/services/llm.py",
            "server/app/services/llm_dialect.py",
            "server/app/services/structured_output.py",
        ])
    else:
        files.extend([
            "server/app/api/errors.py",
            "server/app/services/live_exam_tasks.py",
        ])
    # Deduplicate preserving order
    return list(dict.fromkeys(files))


def _attribute_diagnostic(diag: SystemDiagnostic) -> dict[str, Any]:
    """Zero-LLM deterministic rule attribution for a single diagnostic incident."""
    summary = diag.summary or {}
    repro = diag.repro_payload or {}
    code = (diag.error_code or "").upper()
    finish_reasons = [str(x).lower() for x in (summary.get("finish_reasons") or [])]
    failing_fields = [str(x) for x in (summary.get("failing_fields") or [])]
    repairs = [str(x) for x in (summary.get("repairs_applied") or [])]
    llm_rounds = repro.get("llm_rounds") if isinstance(repro, dict) else []
    if not isinstance(llm_rounds, list):
        llm_rounds = []

    has_length_truncation = (
        any(r in ("length", "max_tokens", "output_truncated") for r in finish_reasons)
        or any(str(r.get("finish_reason") or "").lower() == "length" for r in llm_rounds if isinstance(r, dict))
    )

    if diag.category == SystemDiagnostic.CATEGORY_BILLING_OVERRUN:
        overrun = summary.get("overrun_cny")
        return {
            "rule_id": "billing_overrun_settlement",
            "severity": "warning",
            "headline": f"实际费用超出预留额度（差额 ¥{overrun if overrun is not None else '?'}）",
            "cause": "流式响应实际消耗 token（含思考 token）高于保守预留估算，已如实结算并放行后续调用。",
            "suggestion": "如频繁出现，可适当调高对应模型的保守预留系数或区分 thinking 模型的预留上限。",
            "related_files": _related_files_for_diagnostic(diag),
        }

    if has_length_truncation:
        return {
            "rule_id": "output_truncated_length",
            "severity": "critical",
            "headline": "模型输出因 max_tokens / length 被截断，导致尾部 JSON 不完整",
            "cause": "reasoning/thinking 模型在思考阶段消耗了大量输出 token，留给 JSON 题目的预算不足。",
            "suggestion": "增大 batch output_limit 上限（如 12000+）或降低 BATCH_SIZE（如 3~4 题/批）。",
            "related_files": _related_files_for_diagnostic(diag),
        }

    if code in ("LLM_AUTH_INVALID", "LLM_INSUFFICIENT_BALANCE", "LLM_MODEL_NOT_FOUND"):
        return {
            "rule_id": "upstream_account_or_model_config",
            "severity": "critical",
            "headline": f"上游模型凭据或配置错误（{code}）",
            "cause": "上游网关拒绝鉴权、余额不足或模型名称不可用；系统已按策略拦截，未静默降级题库。",
            "suggestion": "在「设置 → 模型」中核对 API Key、Base URL 与模型名称。",
            "related_files": ["server/app/services/llm.py", "server/app/api/v1/settings.py"],
        }

    if any("placeholder_mismatch" in f for f in failing_fields):
        return {
            "rule_id": "fill_blank_placeholder_mismatch",
            "severity": "warning",
            "headline": "填空题占位符 {{blank_i}} 与 blanks 数组长度/序号不匹配",
            "cause": "模型在题干中遗漏占位符或使用了非连续编号，前置规范化无法无损对齐。",
            "suggestion": "在 LIVE_EXAM_FORMAT_EXAMPLES['fill_blank'] 强化 {{blank_0}}..{{blank_n-1}} 对齐示例，或增强前置检测。",
            "related_files": _related_files_for_diagnostic(diag),
        }

    if any("rubric_points" in f for f in failing_fields):
        return {
            "rule_id": "missing_or_invalid_rubric",
            "severity": "warning",
            "headline": "开放题/编码题缺少结构化 rubric_points 评分要点",
            "cause": "模型省略了 rubric_points 或未输出必填 title 字段，为保证评分质量已被严格校验拦截。",
            "suggestion": "强化 live-exam-prompts-v5 中 open/code 题型对 rubric_points 的必选约束与字段示例。",
            "related_files": _related_files_for_diagnostic(diag),
        }

    if any("options" in f or "answer_index" in f for f in failing_fields):
        return {
            "rule_id": "choice_options_or_answer_invalid",
            "severity": "warning",
            "headline": "选择题选项数量不足或答案索引越界",
            "cause": "模型生成的 options 少于 2 项或 answer_index 超出选项范围，被严格校验拦截。",
            "suggestion": "检查该模型是否支持 json_schema strict；否则在修复轮次反馈具体越界详情。",
            "related_files": _related_files_for_diagnostic(diag),
        }

    if diag.outcome == SystemDiagnostic.OUTCOME_BANK_FALLBACK_PASS:
        levels = summary.get("bank_fill_levels") or {}
        return {
            "rule_id": "seamless_bank_backfill_triggered",
            "severity": "warning",
            "headline": f"AI 出题未满额，已无感从审核题库补齐 {summary.get('bank_filled_count', 0)} 题",
            "cause": f"补齐层级分布：L1={levels.get('L1', 0)} / L2={levels.get('L2', 0)} / L3={levels.get('L3', 0)}；用户侧无感成功。",
            "suggestion": "展开 Layer 2 原始输出与 Layer 3 校验明细，检查被拒题目的共性字段错误以提升 AI 首轮通过率。",
            "related_files": _related_files_for_diagnostic(diag),
        }

    if repairs and diag.outcome in (SystemDiagnostic.OUTCOME_AI_FIRST_PASS, SystemDiagnostic.OUTCOME_AI_REPAIRED_PASS):
        return {
            "rule_id": "normalizer_repaired_pass",
            "severity": "healthy",
            "headline": f"前置规范化自动修复了 {len(repairs)} 处格式偏差并成功通过校验",
            "cause": f"触发修复规则：{', '.join(dict.fromkeys(repairs[:5]))}。",
            "suggestion": "无需立即改动代码；如某项别名修复占比过高，可在下一版 Prompt 中进一步收紧措辞。",
            "related_files": _related_files_for_diagnostic(diag),
        }

    return {
        "rule_id": "general_diagnostic",
        "severity": "warning" if diag.outcome == SystemDiagnostic.OUTCOME_FAILED else "healthy",
        "headline": f"{diag.category} · {diag.error_code or diag.outcome}",
        "cause": "已完整留存 4 层脱敏复现上下文，可导出给本地 Coding Agent 做进一步根因排查。",
        "suggestion": "勾选下方复现层并点击「复制为 Agent Prompt」，直接粘贴到本地代码 Agent 分析。",
        "related_files": _related_files_for_diagnostic(diag),
    }


async def build_diagnostics_analytics(
    session: AsyncSession,
    *,
    days: int = 14,
    model: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    """Compute funnel, top failing fields/repairs, model matrix, billing overruns & Zero-LLM auto insights."""
    cutoff = _window_start(days)
    stmt = select(SystemDiagnostic).where(SystemDiagnostic.created_at >= cutoff)
    if model and model.strip() and model.strip().lower() != "all":
        stmt = stmt.where(SystemDiagnostic.model == model.strip())
    if category and category.strip() and category.strip().lower() != "all":
        stmt = stmt.where(SystemDiagnostic.category == category.strip())
    stmt = stmt.order_by(SystemDiagnostic.created_at.desc()).limit(5000)
    rows = list((await session.scalars(stmt)).all())

    exam_rows = [r for r in rows if r.category == SystemDiagnostic.CATEGORY_EXAM_GENERATION]
    billing_rows = [r for r in rows if r.category == SystemDiagnostic.CATEGORY_BILLING_OVERRUN]

    # Exam quality funnel
    first_pass = sum(1 for r in exam_rows if r.outcome == SystemDiagnostic.OUTCOME_AI_FIRST_PASS)
    repair_pass = sum(
        1 for r in exam_rows if r.outcome in (SystemDiagnostic.OUTCOME_AI_REPAIRED_PASS, "ai_repair_pass")
    )
    bank_pass = sum(1 for r in exam_rows if r.outcome == SystemDiagnostic.OUTCOME_BANK_FALLBACK_PASS)
    exam_failed = sum(1 for r in exam_rows if r.outcome == SystemDiagnostic.OUTCOME_FAILED)
    exam_total = len(exam_rows)

    total_ai_q = 0
    total_bank_q = 0
    bank_levels = {"L1": 0, "L2": 0, "L3": 0}
    daily_buckets: dict[str, dict[str, int]] = defaultdict(
        lambda: {"ai_first_pass": 0, "ai_repair_pass": 0, "bank_fallback_pass": 0, "failed": 0, "total": 0}
    )

    error_code_counter: Counter[str] = Counter()
    error_code_latest: dict[str, str] = {}
    failing_field_counter: Counter[str] = Counter()
    repair_counter: Counter[str] = Counter()
    finish_reason_counter: Counter[str] = Counter()
    user_action_counter: Counter[str] = Counter()
    category_counter: Counter[str] = Counter()

    by_model_map: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "total": 0,
            "exam_total": 0,
            "ai_first_pass": 0,
            "ai_repair_pass": 0,
            "bank_fallback_pass": 0,
            "failed": 0,
            "dur_sum": 0,
            "dur_n": 0,
            "ttft_sum": 0,
            "ttft_n": 0,
            "errors": Counter(),
        }
    )
    by_prompt_map: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "ai_first_pass": 0, "ai_repair_pass": 0, "bank_fallback_pass": 0, "failed": 0}
    )

    for r in rows:
        category_counter[r.category] += 1
        user_action_counter[r.user_action or "active"] += 1
        summary = r.summary if isinstance(r.summary, dict) else {}

        if r.error_code:
            error_code_counter[r.error_code] += 1
            iso_ts = _iso(r.created_at) or ""
            if r.error_code not in error_code_latest or iso_ts > error_code_latest[r.error_code]:
                error_code_latest[r.error_code] = iso_ts

        for f in summary.get("failing_fields") or []:
            if isinstance(f, str) and f.strip():
                failing_field_counter[f.strip()] += 1
        for rep in summary.get("repairs_applied") or []:
            if isinstance(rep, str) and rep.strip():
                repair_counter[rep.strip()] += 1
        for fr in summary.get("finish_reasons") or []:
            if isinstance(fr, str) and fr.strip():
                finish_reason_counter[fr.strip().lower()] += 1

        m_key = r.model or "unknown"
        mb = by_model_map[m_key]
        mb["total"] += 1
        if r.duration_ms is not None:
            mb["dur_sum"] += int(r.duration_ms)
            mb["dur_n"] += 1
        if r.ttft_ms is not None:
            mb["ttft_sum"] += int(r.ttft_ms)
            mb["ttft_n"] += 1
        if r.error_code:
            mb["errors"][r.error_code] += 1

        if r.category == SystemDiagnostic.CATEGORY_EXAM_GENERATION:
            mb["exam_total"] += 1
            norm_out = "ai_repair_pass" if r.outcome == SystemDiagnostic.OUTCOME_AI_REPAIRED_PASS else r.outcome
            if norm_out == SystemDiagnostic.OUTCOME_AI_FIRST_PASS:
                mb["ai_first_pass"] += 1
            elif norm_out == "ai_repair_pass":
                mb["ai_repair_pass"] += 1
            elif norm_out == SystemDiagnostic.OUTCOME_BANK_FALLBACK_PASS:
                mb["bank_fallback_pass"] += 1
            elif norm_out == SystemDiagnostic.OUTCOME_FAILED:
                mb["failed"] += 1

            total_ai_q += int(summary.get("ai_total_count") or 0)
            total_bank_q += int(summary.get("bank_filled_count") or 0)
            lv = summary.get("bank_fill_levels") if isinstance(summary.get("bank_fill_levels"), dict) else {}
            for k in ("L1", "L2", "L3"):
                bank_levels[k] += int(lv.get(k) or 0)

            day_key = (_iso(r.created_at) or "")[:10]
            if day_key:
                db = daily_buckets[day_key]
                db["total"] += 1
                if norm_out in db:
                    db[norm_out] += 1

            pv = r.prompt_bundle_version or "unversioned"
            pb = by_prompt_map[pv]
            pb["total"] += 1
            if norm_out in pb:
                pb[norm_out] += 1
        elif r.outcome == SystemDiagnostic.OUTCOME_FAILED:
            mb["failed"] += 1

    total_errors_n = sum(error_code_counter.values())
    total_fields_n = sum(failing_field_counter.values())
    total_repairs_n = sum(repair_counter.values())

    top_error_codes = [
        {
            "code": code,
            "count": int(cnt),
            "pct": _rate(cnt, total_errors_n),
            "latest_at": error_code_latest.get(code),
        }
        for code, cnt in error_code_counter.most_common(12)
    ]
    top_failing_fields = [
        {"field": field, "count": int(cnt), "pct": _rate(cnt, total_fields_n)}
        for field, cnt in failing_field_counter.most_common(12)
    ]
    top_repairs_applied = [
        {"repair": rep, "count": int(cnt), "pct": _rate(cnt, total_repairs_n)}
        for rep, cnt in repair_counter.most_common(12)
    ]

    by_model = []
    for m_name, b in sorted(by_model_map.items(), key=lambda kv: -kv[1]["total"])[:12]:
        ex_t = b["exam_total"]
        top_err = b["errors"].most_common(1)[0][0] if b["errors"] else None
        by_model.append({
            "model": m_name,
            "total": b["total"],
            "exam_total": ex_t,
            "ai_first_pass": b["ai_first_pass"],
            "ai_repair_pass": b["ai_repair_pass"],
            "bank_fallback_pass": b["bank_fallback_pass"],
            "failed": b["failed"],
            "first_pass_rate": _rate(b["ai_first_pass"], ex_t),
            "bank_fallback_rate": _rate(b["bank_fallback_pass"], ex_t),
            "avg_duration_ms": int(b["dur_sum"] / b["dur_n"]) if b["dur_n"] else None,
            "avg_ttft_ms": int(b["ttft_sum"] / b["ttft_n"]) if b["ttft_n"] else None,
            "top_error_code": top_err,
        })

    by_prompt_version = [
        {
            "prompt_bundle_version": pv,
            "total": b["total"],
            "ai_first_pass": b["ai_first_pass"],
            "ai_repair_pass": b["ai_repair_pass"],
            "bank_fallback_pass": b["bank_fallback_pass"],
            "failed": b["failed"],
            "first_pass_rate": _rate(b["ai_first_pass"], b["total"]),
            "bank_fallback_rate": _rate(b["bank_fallback_pass"], b["total"]),
        }
        for pv, b in sorted(by_prompt_map.items(), key=lambda kv: -kv[1]["total"])[:10]
    ]

    overrun_amounts = [
        float((r.summary or {}).get("overrun_cny") or 0.0)
        for r in billing_rows
        if isinstance(r.summary, dict)
    ]
    billing_overruns = {
        "count": len(billing_rows),
        "total_overrun_cny": round(sum(overrun_amounts), 6),
        "max_overrun_cny": round(max(overrun_amounts), 6) if overrun_amounts else 0.0,
        "recent": [
            {
                "id": r.id,
                "created_at": _iso(r.created_at),
                "model": r.model,
                "provider": r.provider,
                "overrun_cny": (r.summary or {}).get("overrun_cny"),
                "reserved_cny": (r.summary or {}).get("reserved_cny"),
                "actual_cny": (r.summary or {}).get("actual_cny"),
            }
            for r in billing_rows[:8]
        ],
    }

    exam_funnel = {
        "total": exam_total,
        "ai_first_pass": first_pass,
        "ai_repair_pass": repair_pass,
        "bank_fallback_pass": bank_pass,
        "failed": exam_failed,
        "first_pass_rate": _rate(first_pass, exam_total),
        "effective_success_rate": _rate(first_pass + repair_pass + bank_pass, exam_total),
        "bank_fallback_rate": _rate(bank_pass, exam_total),
        "total_ai_questions": total_ai_q,
        "total_bank_questions": total_bank_q,
        "bank_levels": bank_levels,
        "daily_trend": [
            {"date": day, **vals}
            for day, vals in sorted(daily_buckets.items())
        ],
    }

    # Zero-LLM deterministic auto-insights
    auto_insights: list[dict[str, Any]] = []
    length_trunc_n = finish_reason_counter.get("length", 0) + finish_reason_counter.get("max_tokens", 0)
    if length_trunc_n > 0:
        auto_insights.append({
            "id": "truncation_detected",
            "severity": "critical",
            "badge": "CRITICAL",
            "impact": f"{length_trunc_n} 次截断",
            "headline": "检测到模型输出被 length / max_tokens 截断",
            "detail": (
                f"近 {days} 天有 {length_trunc_n} 次出题轮次因输出长度上限截断，易引发 JSON 尾部缺失与校验失败。"
                "建议提高 output_limit 上限或进一步缩小单批题量。"
            ),
            "evidence_tag": f"finish_reason=length ({length_trunc_n})",
            "filter_hint": {"category": "exam_generation"},
            "related_files": ["server/app/services/live_exam_tasks.py"],
        })

    if top_failing_fields:
        top_f = top_failing_fields[0]
        if top_f["count"] >= 2 or (exam_total > 0 and (exam_failed + bank_pass) > 0):
            auto_insights.append({
                "id": "top_failing_field",
                "severity": "critical" if top_f["count"] >= 5 else "warning",
                "badge": "CRITICAL" if top_f["count"] >= 5 else "WARNING",
                "impact": f"占失败字段 {top_f['pct'] or 0}%",
                "headline": f"高频校验失败字段：{top_f['field']}（{top_f['count']} 次）",
                "detail": (
                    "导出相关样本给本地 Coding Agent，可直接针对该字段补充 Prompt 示例或无损前置规范化映射。"
                ),
                "evidence_tag": f"{top_f['field']} × {top_f['count']}",
                "filter_hint": {"category": "exam_generation", "search": top_f["field"].split(":")[0]},
                "related_files": [
                    "server/app/services/interview_exam.py",
                    "server/app/services/prompt_registry.py",
                ],
            })

    if exam_total > 0 and (exam_funnel["bank_fallback_rate"] or 0) >= 15.0:
        auto_insights.append({
            "id": "bank_fallback_rate_elevated",
            "severity": "warning",
            "badge": "WARNING",
            "impact": f"补齐率 {exam_funnel['bank_fallback_rate']}%",
            "headline": f"无感题库补齐触发偏高（{bank_pass}/{exam_total} 次试卷）",
            "detail": (
                f"虽已无感保障用户成功开考（L1={bank_levels['L1']} / L2={bank_levels['L2']} / L3={bank_levels['L3']}），"
                "但说明上游 AI 出题仍存在较多校验拒收，建议排查具体失败样本。"
            ),
            "evidence_tag": f"bank_fallback_pass={bank_pass}",
            "filter_hint": {"category": "exam_generation", "outcome": "bank_fallback_pass"},
            "related_files": ["server/app/services/interview_exam.py", "server/app/services/live_exam_tasks.py"],
        })

    if billing_overruns["count"] > 0:
        auto_insights.append({
            "id": "billing_overrun_observed",
            "severity": "warning",
            "badge": "WARNING",
            "impact": f"{billing_overruns['count']} 次 · ¥{billing_overruns['total_overrun_cny']:.4f}",
            "headline": f"记录到 {billing_overruns['count']} 次实际费用超出预留估算",
            "detail": (
                "已移除全站熔断并如实结算，未中断用户体验。建议导出计费审计包，复核高频超额模型的预留估算系数。"
            ),
            "evidence_tag": f"billing_overrun × {billing_overruns['count']}",
            "filter_hint": {"category": "billing_overrun"},
            "related_files": ["server/app/services/private_model_billing.py"],
        })

    if top_repairs_applied:
        top_r = top_repairs_applied[0]
        auto_insights.append({
            "id": "normalizer_rescues",
            "severity": "healthy",
            "badge": "HEALTHY",
            "impact": f"自动修复 {total_repairs_n} 处",
            "headline": f"前置规范化已无损拦截 {total_repairs_n} 处无害格式漂移",
            "detail": (
                f"最常见自动修复为 `{top_r['repair']}`（{top_r['count']} 次），有效避免了不必要的整轮重试。"
            ),
            "evidence_tag": f"{top_r['repair']} × {top_r['count']}",
            "filter_hint": {"category": "exam_generation"},
            "related_files": ["server/app/services/interview_exam.py"],
        })

    if not any(i["severity"] in ("critical", "warning") for i in auto_insights):
        auto_insights.insert(0, {
            "id": "baseline_healthy",
            "severity": "healthy",
            "badge": "HEALTHY",
            "impact": f"{len(rows)} 条诊断记录",
            "headline": (
                "当前时间窗内未发现高优异常热点"
                if rows
                else "诊断库已就绪，等待采集新运行数据"
            ),
            "detail": (
                "所有 4 层复现快照（脱敏入参、64KB 原始输出、逐题校验 diff、用户处置状态）均在后台自动留存。"
            ),
            "evidence_tag": f"window={days}d",
            "filter_hint": {},
            "related_files": ["server/app/services/diagnostics.py"],
        })

    available_models = sorted({r.model for r in rows if r.model})

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": days,
        "total_diagnostics": len(rows),
        "categories": dict(category_counter),
        "user_actions": dict(user_action_counter),
        "available_models": available_models,
        "exam_funnel": exam_funnel,
        "top_error_codes": top_error_codes,
        "top_failing_fields": top_failing_fields,
        "top_repairs_applied": top_repairs_applied,
        "finish_reasons": [
            {"name": k, "count": int(v)}
            for k, v in finish_reason_counter.most_common(8)
        ],
        "by_model": by_model,
        "by_prompt_version": by_prompt_version,
        "billing_overruns": billing_overruns,
        "auto_insights": auto_insights[:6],
    }


def _serialize_list_item(r: SystemDiagnostic) -> dict[str, Any]:
    return {
        "id": r.id,
        "created_at": _iso(r.created_at),
        "category": r.category,
        "outcome": r.outcome,
        "severity": r.severity,
        "correlation_id": r.correlation_id,
        "workspace_id": r.workspace_id,
        "source_task_id": r.source_task_id,
        "error_code": r.error_code,
        "provider": r.provider,
        "model": r.model,
        "prompt_bundle_version": r.prompt_bundle_version,
        "prompt_sha256": r.prompt_sha256,
        "duration_ms": r.duration_ms,
        "ttft_ms": r.ttft_ms,
        "summary": r.summary or {},
        "user_action": r.user_action,
        "user_action_at": _iso(r.user_action_at),
        "has_repro_payload": bool(r.repro_payload),
    }


async def list_diagnostics(
    session: AsyncSession,
    *,
    days: int = 14,
    category: str | None = None,
    outcome: str | None = None,
    error_code: str | None = None,
    model: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return lightweight paginated diagnostic items (omits 64KB repro_payload for fast list loads)."""
    cutoff = _window_start(days)
    filters = [SystemDiagnostic.created_at >= cutoff]
    if category and category.strip() and category.strip().lower() != "all":
        filters.append(SystemDiagnostic.category == category.strip())
    if outcome and outcome.strip() and outcome.strip().lower() != "all":
        filters.append(SystemDiagnostic.outcome == outcome.strip())
    if error_code and error_code.strip():
        filters.append(SystemDiagnostic.error_code == error_code.strip())
    if model and model.strip() and model.strip().lower() != "all":
        filters.append(SystemDiagnostic.model == model.strip())
    if search and search.strip():
        needle = f"%{search.strip()}%"
        filters.append(
            or_(
                SystemDiagnostic.error_code.ilike(needle),
                SystemDiagnostic.model.ilike(needle),
                SystemDiagnostic.source_task_id.ilike(needle),
                SystemDiagnostic.correlation_id.ilike(needle),
                SystemDiagnostic.category.ilike(needle),
                SystemDiagnostic.outcome.ilike(needle),
            )
        )

    total = int(
        (await session.execute(select(func.count(SystemDiagnostic.id)).where(*filters))).scalar() or 0
    )
    rows = list(
        (
            await session.scalars(
                select(SystemDiagnostic)
                .where(*filters)
                .order_by(SystemDiagnostic.id.desc())
                .offset(offset)
                .limit(limit)
            )
        ).all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_serialize_list_item(r) for r in rows],
    }


async def get_diagnostic_detail(session: AsyncSession, diag_id: int) -> dict[str, Any] | None:
    """Return full 4-layer redacted diagnostic snapshot + deterministic attribution + 14d similar count."""
    row = await session.get(SystemDiagnostic, diag_id)
    if row is None:
        return None

    similar_filters = [
        SystemDiagnostic.created_at >= _window_start(14),
        SystemDiagnostic.category == row.category,
    ]
    if row.error_code:
        similar_filters.append(SystemDiagnostic.error_code == row.error_code)
    else:
        similar_filters.append(SystemDiagnostic.outcome == row.outcome)

    similar_count = int(
        (await session.execute(select(func.count(SystemDiagnostic.id)).where(*similar_filters))).scalar() or 0
    )

    safe_summary = redact_sensitive_payload(row.summary or {})
    safe_repro = redact_sensitive_payload(row.repro_payload or {})
    attribution = _attribute_diagnostic(row)

    payload_text = json.dumps(safe_repro, ensure_ascii=False)
    return {
        **_serialize_list_item(row),
        "base_url": redact_sensitive_text(row.base_url_host or "") if row.base_url_host else None,
        "summary": safe_summary,
        "repro_payload": safe_repro,
        "similar_count_14d": similar_count,
        "attribution": attribution,
        "estimated_tokens": _estimate_tokens(payload_text),
    }


async def export_diagnostics_bundle(
    session: AsyncSession,
    *,
    ops_summary_data: dict[str, Any],
    fmt: str = "markdown",
    days: int = 14,
    include: str | None = None,
    template: str = "optimize_prompt",
    model: str | None = None,
    category: str | None = None,
) -> tuple[str, str, str]:
    """Generate a redacted, self-contained Markdown prompt pack or JSON bundle for an external Coding Agent."""
    slices = (
        {s.strip().lower() for s in include.split(",") if s.strip().lower() in _VALID_INCLUDE_SLICES}
        if include
        else set(_VALID_INCLUDE_SLICES)
    )
    if not slices:
        slices = set(_VALID_INCLUDE_SLICES)

    analytics = await build_diagnostics_analytics(session, days=days, model=model, category=category)
    sample_list = await list_diagnostics(
        session,
        days=days,
        model=model,
        category=category,
        limit=12,
        offset=0,
    )
    # Hydrate up to 5 non-first-pass samples with compact repro excerpts
    sample_details: list[dict[str, Any]] = []
    if "samples" in slices:
        interesting = [
            it for it in sample_list["items"]
            if it["outcome"] in (SystemDiagnostic.OUTCOME_FAILED, SystemDiagnostic.OUTCOME_BANK_FALLBACK_PASS)
        ][:5]
        if not interesting:
            interesting = sample_list["items"][:3]
        for it in interesting:
            detail = await get_diagnostic_detail(session, it["id"])
            if detail:
                repro = detail.get("repro_payload") or {}
                compact_repro = {
                    "model_summary": (repro.get("input") or {}).get("model_summary") if isinstance(repro, dict) else None,
                    "validation_failures": [
                        v for v in (repro.get("validation") or [])
                        if isinstance(v, dict) and not v.get("passed")
                    ][:4] if isinstance(repro, dict) else [],
                    "bank_backfill": repro.get("bank_backfill") if isinstance(repro, dict) else None,
                    "error": repro.get("error") if isinstance(repro, dict) else None,
                }
                sample_details.append({
                    "id": detail["id"],
                    "created_at": detail["created_at"],
                    "category": detail["category"],
                    "outcome": detail["outcome"],
                    "error_code": detail["error_code"],
                    "model": detail["model"],
                    "prompt_bundle_version": detail["prompt_bundle_version"],
                    "duration_ms": detail["duration_ms"],
                    "ttft_ms": detail["ttft_ms"],
                    "user_action": detail["user_action"],
                    "summary": detail["summary"],
                    "attribution": detail["attribution"],
                    "repro_excerpt": compact_repro,
                })

    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    tpl = _TEMPLATE_META.get(template, _TEMPLATE_META["optimize_prompt"])

    bundle_obj: dict[str, Any] = {
        "schema": "careerpilot.dev_telemetry_bundle.v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "window_days": days,
        "filters": {"model": model or "all", "category": category or "all"},
        "template": template,
        "redacted": True,
    }
    if "kpi" in slices:
        bundle_obj["performance_kpi"] = {
            "agent": ops_summary_data.get("agent"),
            "quality": ops_summary_data.get("quality"),
            "engine": ops_summary_data.get("engine"),
        }
    if "funnel" in slices:
        bundle_obj["exam_funnel"] = analytics["exam_funnel"]
    if "errors" in slices:
        bundle_obj["top_error_codes"] = analytics["top_error_codes"]
        bundle_obj["top_failing_fields"] = analytics["top_failing_fields"]
    if "repairs" in slices:
        bundle_obj["top_repairs_applied"] = analytics["top_repairs_applied"]
    if "models" in slices:
        bundle_obj["by_model"] = analytics["by_model"]
        bundle_obj["by_prompt_version"] = analytics["by_prompt_version"]
    if "billing" in slices:
        bundle_obj["billing_overruns"] = analytics["billing_overruns"]
    if "samples" in slices:
        bundle_obj["samples"] = sample_details
    bundle_obj["auto_insights"] = analytics["auto_insights"]

    safe_bundle = redact_sensitive_payload(bundle_obj)

    if fmt == "json":
        text = json.dumps(safe_bundle, ensure_ascii=False, indent=2)
        return text, "application/json; charset=utf-8", f"careerpilot-telemetry-{date_tag}.json"

    # Markdown Agent-Ready Prompt Pack
    lines: list[str] = [
        f"# CareerPilot 开发者遥测诊断导出包（{tpl['title']}）",
        "",
        f"> 导出时间：{safe_bundle['exported_at']} · 统计窗口：最近 {days} 天 · 脱敏状态：已脱敏（无 API Key / Token）",
        "",
        "## 给本地 Coding Agent 的任务指令",
        tpl["goal"],
        "",
        "### 关键源码定位",
        "- `server/app/services/interview_exam.py`（Live Exam Prompt 契约、前置规范化、严格校验、3 级无感题库补齐）",
        "- `server/app/services/live_exam_tasks.py`（流式分批生成、自动补题轮次、4 层诊断采集）",
        "- `server/app/services/private_model_billing.py`（模型定价解析、`auto_token_only`、结算与超额诊断）",
        "- `server/app/services/prompt_registry.py`（Prompt 版本清单与 Hash）",
        "",
        "## 规则引擎自动诊断结论（Zero-LLM）",
    ]
    for ins in analytics["auto_insights"]:
        lines.append(f"- **[{ins['badge']}] {ins['headline']}**（{ins['impact']}）：{ins['detail']}")

    if "kpi" in slices:
        ag = (ops_summary_data.get("agent") or {}) if isinstance(ops_summary_data, dict) else {}
        lat = ag.get("latency_ms") or {}
        ttft = ag.get("ttft_ms") or {}
        tok = ag.get("tokens") or {}
        lines.extend([
            "",
            "## 核心性能指标（AgentMetric）",
            f"- 总调用数：{ag.get('calls', 0)} · 成功率：{ag.get('ok_rate')}%",
            f"- TTFT：P50={ttft.get('p50')}ms / P95={ttft.get('p95')}ms",
            f"- 总耗时：P50={lat.get('p50')}ms / P95={lat.get('p95')}ms / P99={lat.get('p99')}ms / Avg={lat.get('avg')}ms",
            f"- Token：total={tok.get('total', 0)}（prompt={tok.get('prompt', 0)}, completion={tok.get('completion', 0)}）",
            f"- 费用（配置单价）：¥{ag.get('configured_cost_cny', 0)}（未定价调用：{ag.get('unknown_cost_calls', 0)}）",
        ])

    if "funnel" in slices:
        ef = analytics["exam_funnel"]
        bl = ef["bank_levels"]
        lines.extend([
            "",
            "## AI 实时出卷质量漏斗",
            f"- 总出卷任务：{ef['total']} · 首轮 AI 通过：{ef['ai_first_pass']}（{ef['first_pass_rate']}%）",
            f"- 自动补题通过：{ef['ai_repair_pass']} · 无感题库补齐：{ef['bank_fallback_pass']}（{ef['bank_fallback_rate']}%） · 最终失败：{ef['failed']}",
            f"- 题目来源：AI 产出 {ef['total_ai_questions']} 题 vs 题库无感补齐 {ef['total_bank_questions']} 题（L1={bl['L1']}, L2={bl['L2']}, L3={bl['L3']}）",
        ])

    if "errors" in slices:
        lines.extend(["", "## 高频报错与校验失败字段"])
        if analytics["top_error_codes"]:
            lines.append("**Top Error Codes:**")
            for ec in analytics["top_error_codes"][:8]:
                lines.append(f"- `{ec['code']}`: {ec['count']} 次（{ec['pct']}%）")
        if analytics["top_failing_fields"]:
            lines.append("**Top Failing Schema/Rubric Fields:**")
            for ff in analytics["top_failing_fields"][:8]:
                lines.append(f"- `{ff['field']}`: {ff['count']} 次（{ff['pct']}%）")

    if "repairs" in slices and analytics["top_repairs_applied"]:
        lines.extend(["", "## 前置规范化自动修复 Top 统计"])
        for rep in analytics["top_repairs_applied"][:8]:
            lines.append(f"- `{rep['repair']}`: {rep['count']} 次（{rep['pct']}%）")

    if "models" in slices and analytics["by_model"]:
        lines.extend([
            "",
            "## 分模型质量矩阵",
            "| Model | Total | AI首轮通过率 | 题库补齐率 | 失败 | Avg TTFT | Avg Latency | Top Error |",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ])
        for m in analytics["by_model"]:
            lines.append(
                f"| `{m['model']}` | {m['total']} | {m['first_pass_rate']}% | {m['bank_fallback_rate']}% "
                f"| {m['failed']} | {m['avg_ttft_ms']}ms | {m['avg_duration_ms']}ms | `{m['top_error_code'] or '-'}` |"
            )

    if "billing" in slices and analytics["billing_overruns"]["count"] > 0:
        bo = analytics["billing_overruns"]
        lines.extend([
            "",
            "## 计费超额记录（billing_overrun）",
            f"- 次数：{bo['count']} · 累计超额：¥{bo['total_overrun_cny']} · 单次最大超额：¥{bo['max_overrun_cny']}",
        ])

    if "samples" in slices and sample_details:
        lines.extend(["", "## 代表性失败 / 补齐复现样本（脱敏）"])
        for sp in sample_details:
            lines.extend([
                f"### Diagnostic #{sp['id']} · `{sp['error_code'] or sp['outcome']}` ({sp['model'] or 'unknown'})",
                f"- 时间：{sp['created_at']} · 分类：{sp['category']} · 结果：{sp['outcome']} · 用户处置：{sp['user_action'] or 'active'}",
                f"- 规则初诊：{sp['attribution']['headline']}",
                "```json",
                json.dumps(sp["repro_excerpt"], ensure_ascii=False, indent=2),
                "```",
            ])

    md_text = redact_sensitive_text("\n".join(lines) + "\n")
    return md_text, "text/markdown; charset=utf-8", f"careerpilot-agent-brief-{date_tag}.md"


async def export_single_diagnostic(
    session: AsyncSession,
    diag_id: int,
    *,
    fmt: str = "markdown",
    layers: str | None = None,
    include_similar: bool = True,
    include_prompt: bool = True,
) -> tuple[str, str, str] | None:
    """Export one diagnostic record as Agent-Ready Markdown, redacted JSON, or a runnable pytest scaffold."""
    detail = await get_diagnostic_detail(session, diag_id)
    if detail is None:
        return None

    selected_layers = (
        {s.strip().lower() for s in layers.split(",") if s.strip().lower() in _VALID_LAYERS}
        if layers
        else set(_VALID_LAYERS)
    )
    if not selected_layers:
        selected_layers = set(_VALID_LAYERS)

    repro = detail.get("repro_payload") if isinstance(detail.get("repro_payload"), dict) else {}
    filtered_repro: dict[str, Any] = {}
    if "input" in selected_layers and "input" in repro:
        filtered_repro["input"] = repro["input"]
    if "raw_output" in selected_layers and "llm_rounds" in repro:
        filtered_repro["llm_rounds"] = repro["llm_rounds"]
    if "validation" in selected_layers:
        if "validation" in repro:
            filtered_repro["validation"] = repro["validation"]
        if "bank_backfill" in repro:
            filtered_repro["bank_backfill"] = repro["bank_backfill"]
    if "context" in selected_layers:
        for k in ("stages", "thinking_log", "error", "client_error"):
            if k in repro:
                filtered_repro[k] = repro[k]
        # Preserve any non-exam repro fields (e.g. billing_overrun / api_error payload)
        for k, v in repro.items():
            if k not in ("input", "llm_rounds", "validation", "bank_backfill", "stages", "thinking_log", "error", "client_error"):
                filtered_repro[k] = v

    if fmt == "json":
        obj = {
            "schema": "careerpilot.dev_diagnostic_repro.v1",
            "id": detail["id"],
            "created_at": detail["created_at"],
            "category": detail["category"],
            "outcome": detail["outcome"],
            "error_code": detail["error_code"],
            "provider": detail["provider"],
            "model": detail["model"],
            "prompt_bundle_version": detail["prompt_bundle_version"],
            "duration_ms": detail["duration_ms"],
            "ttft_ms": detail["ttft_ms"],
            "user_action": detail["user_action"],
            "similar_count_14d": detail["similar_count_14d"] if include_similar else None,
            "attribution": detail["attribution"],
            "summary": detail["summary"],
            "layers": sorted(selected_layers),
            "repro_payload": filtered_repro,
        }
        text = json.dumps(redact_sensitive_payload(obj), ensure_ascii=False, indent=2)
        return text, "application/json; charset=utf-8", f"diag-{diag_id}-repro.json"

    if fmt == "pytest":
        failed_items = [
            v.get("raw_item")
            for v in (repro.get("validation") or [])
            if isinstance(v, dict) and not v.get("passed") and isinstance(v.get("raw_item"), dict)
        ]
        sample_item = failed_items[0] if failed_items else {"format": "single_choice", "title": "TODO: paste raw item"}
        py_src = (
            f'"""Auto-exported regression test from CareerPilot Diagnostic #{diag_id} ({detail.get("error_code") or detail.get("outcome")})."""\n'
            "from types import SimpleNamespace\n\n"
            "from app.services.interview_exam import (\n"
            "    InterviewExamConfig,\n"
            "    normalize_live_question_item,\n"
            "    validate_and_build_live_question_detailed,\n"
            ")\n\n\n"
            f"def test_regression_diag_{diag_id}():\n"
            f"    raw_item = {json.dumps(redact_sensitive_payload(sample_item), ensure_ascii=False, indent=4)}\n"
            "    cfg = InterviewExamConfig(\n"
            '        mode="practice",\n'
            '        source="ai_live",\n'
            f'        topic={json.dumps((detail.get("summary") or {}).get("topic") or "AI Engineering", ensure_ascii=False)},\n'
            '        question_types=["single_choice", "multi_choice", "fill_blank", "spot_bug", "open", "code"],\n'
            "        difficulty=3,\n"
            "    )\n"
            '    skill = SimpleNamespace(id=1, key="ai-eng", name="AI Engineering")\n'
            "    normalized, repairs = normalize_live_question_item(raw_item)\n"
            "    outcome = validate_and_build_live_question_detailed(\n"
            "        raw_item,\n"
            "        workspace_id=1,\n"
            "        skill=skill,\n"
            "        config=cfg,\n"
            f'        model_name={json.dumps(detail.get("model") or "unknown")},\n'
            "    )\n"
            "    # Inspect repairs and adjust assertion according to expected fix (accept or reject)\n"
            "    assert normalized is not None\n"
            "    assert outcome.error_message is None, f'Validation failed: {outcome.error_message} (repairs={repairs})'\n"
        )
        return redact_sensitive_text(py_src), "text/x-python; charset=utf-8", f"test_diag_{diag_id}_repro.py"

    # Default: Markdown single-incident repro prompt pack
    attr = detail["attribution"]
    lines = [
        f"# CareerPilot 单条故障 4 层复现包 · Diagnostic #{detail['id']}",
        "",
        f"- **错误码 / 结果**：`{detail['error_code'] or detail['outcome']}`（category=`{detail['category']}` / severity=`{detail['severity']}`）",
        f"- **时间**：{detail['created_at']} · **模型**：`{detail['provider'] or '-'}` / `{detail['model'] or '-'}`",
        f"- **Prompt 版本**：`{detail['prompt_bundle_version'] or '-'}` · **耗时 / TTFT**：{detail['duration_ms']}ms / {detail['ttft_ms']}ms",
        f"- **用户侧处置**：`{detail['user_action'] or 'active'}`（后台完整留存）",
    ]
    if include_similar:
        lines.append(f"- **近 14 天同类频次**：{detail['similar_count_14d']} 次")
    lines.extend([
        "",
        "## 规则引擎初诊（Zero-LLM）",
        f"- **结论**：{attr['headline']}",
        f"- **根因分析**：{attr['cause']}",
        f"- **建议方向**：{attr['suggestion']}",
        "- **关联源码**：" + ", ".join(f"`{f}`" for f in attr.get("related_files") or []),
    ])
    if include_prompt:
        lines.extend([
            "",
            "## 给本地 Coding Agent 的指令",
            "请基于以下脱敏 4 层复现数据，分析问题触发链，判断应该通过优化 Prompt、扩展前置无损规范化，还是修复服务端逻辑解决，并直接给出最小 Patch 与 pytest 回归测试。",
        ])
    lines.extend([
        "",
        "## 摘要（Summary）",
        "```json",
        json.dumps(detail["summary"], ensure_ascii=False, indent=2),
        "```",
        "",
        f"## 复现载荷（已选层级：{', '.join(sorted(selected_layers))}）",
        "```json",
        json.dumps(filtered_repro, ensure_ascii=False, indent=2),
        "```",
    ])
    md_text = redact_sensitive_text("\n".join(lines) + "\n")
    return md_text, "text/markdown; charset=utf-8", f"diag-{diag_id}-agent-repro.md"
