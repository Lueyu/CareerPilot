"""Interview dimension coverage matrix & gap identification for ProjectCard v1."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

AI_DEFAULT_DIMENSIONS: tuple[str, ...] = (
    "背景动机",
    "架构",
    "关键模块",
    "选型权衡",
    "难点",
    "性能与规模",
    "可靠性",
    "测试",
    "上线运维",
    "个人贡献",
    "复盘改进",
)

CONSULTING_DIMENSIONS: tuple[str, ...] = (
    "问题定义",
    "假设树",
    "分析方法",
    "关键发现",
    "建议与落地",
    "客户影响",
    "个人角色",
)

# Dimensions requiring explicit human confirmation / reflection rather than repo files alone.
_HUMAN_OWNED_DIMENSIONS = frozenset({"背景动机", "个人贡献", "复盘改进", "客户影响", "个人角色"})

_DIMENSION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "背景动机": ("background", "motivation", "goal", "problem", "背景", "动机", "目标", "痛点"),
    "架构": ("architecture", "pipeline", "dag", "flow", "router", "service", "layer", "架构", "分层", "数据流"),
    "关键模块": ("module", "component", "class", "engine", "retriever", "worker", "handler", "模块", "核心"),
    "选型权衡": ("tradeoff", "trade-off", "choice", "sqlite", "postgres", "redis", "alternative", "选型", "权衡", "对比"),
    "难点": ("bottleneck", "challenge", "edge", "race", "lock", "deadlock", "limit", "难点", "瓶颈", "坑"),
    "性能与规模": ("latency", "throughput", "qps", "batch", "cache", "index", "fts5", "vector", "async", "性能", "规模", "吞吐"),
    "可靠性": ("retry", "backoff", "idempoten", "timeout", "circuit", "fallback", "wal", "checkpoint", "recover", "可靠性", "重试", "幂等", "降级"),
    "测试": ("test", "pytest", "vitest", "unittest", "assert", "coverage", "mock", "测试", "回归"),
    "上线运维": ("docker", "compose", "deploy", "helm", "k8s", "ci", "workflow", "health", "metric", "log", "部署", "运维", "监控"),
    "个人贡献": ("owner", "author", "authored", "my role", "responsible", "个人贡献", "本人负责", "主导"),
    "复盘改进": ("retro", "improve", "lesson", "next step", "limitation", "todo", "复盘", "改进", "不足"),
    "问题定义": ("problem", "scope", "framing", "issue tree", "问题定义"),
    "假设树": ("hypothesis", "mece", "tree", "假设"),
    "分析方法": ("method", "analysis", "model", "benchmark", "cohort", "分析方法"),
    "关键发现": ("finding", "insight", "conclusion", "关键发现"),
    "建议与落地": ("recommend", "action", "roadmap", "rollout", "建议", "落地"),
    "客户影响": ("impact", "roi", "revenue", "cost", "customer", "客户影响"),
    "个人角色": ("role", "led", "owner", "stakeholder", "个人角色"),
}

_FOLLOWUP_SUGGESTIONS: dict[str, str] = {
    "背景动机": "这个项目当时是在什么业务痛点或技术限制下立项的？你定义的首要成功指标是什么？",
    "架构": "如果画一张端到端核心数据流图，最关键的边界和状态流转在哪里？",
    "关键模块": "哪一个核心模块最复杂？请结合具体文件说明它的输入输出与状态不变式。",
    "选型权衡": "核心组件/存储/框架为什么选当前方案？当时对比过哪些备选以及各自代价是什么？",
    "难点": "开发或线上调试中最棘手的一个问题是什么？如何定位与彻底解决的？",
    "性能与规模": "当前数据量、延迟和吞吐指标是多少？瓶颈出现在哪里、做过哪些实测优化？",
    "可靠性": "遇到超时、重试、部分失败或崩溃中断时，系统如何保证幂等和状态一致？",
    "测试": "关键路径和异常边界有哪些自动化测试？还缺少哪类回归或压测验证？",
    "上线运维": "构建、部署、灰度/回滚与线上可观测指标是怎么落地的？",
    "个人贡献": "在这个项目中，哪些模块、关键决策或故障排查是由你独立设计并实现的？",
    "复盘改进": "如果重新做一次或再给你两周迭代时间，你最想重构哪部分设计？为什么？",
}


def _claim_has_code_evidence(claim: Mapping[str, Any]) -> bool:
    if claim.get("kind") == "UNASSESSED":
        return False
    citations = claim.get("citations") or claim.get("evidence") or []
    return bool(citations)


def _match_text_to_dimension(text: str, dimension: str) -> bool:
    low = text.lower()
    if dimension.lower() in low:
        return True
    keywords = _DIMENSION_KEYWORDS.get(dimension, ())
    return any(kw in low for kw in keywords)


def assess_coverage(
    *,
    modules: Sequence[Mapping[str, Any]],
    claims: Sequence[Mapping[str, Any]],
    weak_points: Sequence[Mapping[str, Any]] = (),
    user_statements: Mapping[str, str] | None = None,
    dimensions: Sequence[str] | None = None,
    indexed_paths: Sequence[str] = (),
) -> dict[str, Any]:
    """Compute per-dimension status (`code_evidenced | user_stated | unknown`), completeness score, and gaps."""
    dims = tuple(dimensions) if dimensions else AI_DEFAULT_DIMENSIONS
    statements = {str(k).strip(): str(v).strip() for k, v in (user_statements or {}).items() if str(v or "").strip()}
    evidenced_claims = [c for c in claims if _claim_has_code_evidence(c)]
    evidenced_wps = [wp for wp in weak_points if wp.get("evidence")]
    paths_lower = [str(p).lower() for p in indexed_paths]

    dim_rows: list[dict[str, Any]] = []
    gaps: list[dict[str, str]] = []
    covered = 0

    for dim in dims:
        stated_text = statements.get(dim, "")
        explicit_claim_hits = [
            c
            for c in evidenced_claims
            if c.get("dimension") == dim
            or _match_text_to_dimension(f"{c.get('title', '')} {c.get('text', '')}", dim)
        ]
        wp_hits = [
            wp
            for wp in evidenced_wps
            if _match_text_to_dimension(str(wp.get("claim", "")), dim)
        ]

        path_evidenced = False
        if dim == "测试" and any("/test" in f"/{p}" or p.startswith("test") or "pytest" in p for p in paths_lower):
            path_evidenced = True
        elif dim == "上线运维" and any(
            name in p for p in paths_lower for name in ("dockerfile", "docker-compose", ".github/workflows", "helm", "deploy")
        ):
            path_evidenced = True
        elif dim == "架构" and modules and evidenced_claims:
            path_evidenced = True
        elif dim == "关键模块" and modules and (evidenced_claims or len(paths_lower) >= 1):
            path_evidenced = True

        evidence_count = len(explicit_claim_hits) + len(wp_hits) + (1 if path_evidenced and not explicit_claim_hits else 0)

        if dim in _HUMAN_OWNED_DIMENSIONS:
            if stated_text:
                status = "user_stated"
                evidence_count = max(1, evidence_count)
                notes = stated_text[:200]
            else:
                status = "unknown"
                evidence_count = 0
                notes = "需要本人补充说明"
        elif evidence_count > 0:
            status = "code_evidenced"
            notes = None
        elif stated_text:
            status = "user_stated"
            evidence_count = 1
            notes = stated_text[:200]
        else:
            status = "unknown"
            notes = "仓库与陈述均未覆盖"

        if status != "unknown":
            covered += 1
        else:
            gaps.append(
                {
                    "dimension": dim,
                    "suggested_question": _FOLLOWUP_SUGGESTIONS.get(
                        dim, f"请围绕「{dim}」维度补充具体的工程决策、实现细节或可验证结果。"
                    ),
                }
            )
        dim_rows.append(
            {
                "dimension": dim,
                "status": status,
                "evidence_count": evidence_count,
                "notes": notes,
            }
        )

    score = round(covered / len(dims), 4) if dims else 0.0
    return {
        "dimensions": dim_rows,
        "score": score,
        "gaps": gaps,
    }


__all__ = [
    "AI_DEFAULT_DIMENSIONS",
    "CONSULTING_DIMENSIONS",
    "assess_coverage",
]
