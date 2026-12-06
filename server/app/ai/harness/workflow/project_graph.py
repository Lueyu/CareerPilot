"""项目深挖子代理确定性条件路由状态图（B3/B9）。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.ai.harness.workflow.session_mode import ProjectTransition, _CALL_CHAIN_QUERY_RE


@dataclass(frozen=True)
class ProjectConditionalEval:
    transition: ProjectTransition
    badge_code: str
    title_zh: str
    title_en: str
    reason_zh: str
    reason_en: str
    coach_title_zh: str
    coach_title_en: str
    coach_reason_zh: str
    coach_reason_en: str
    signals: dict[str, Any]
    prompt_directive: str


def evaluate_project_subagent_signals(
    *,
    project_id: int | None,
    sources: list[dict[str, Any]],
    question: str,
    action: str,
    prior_revision: int = 0,
) -> tuple[ProjectConditionalEval, dict[str, Any]]:
    """Deterministic conditional state graph for `project` read-only subagent code deep-dives."""
    code_sources = [s for s in sources if str(s.get("kind", "")).startswith("project_code")]
    doc_sources = [s for s in sources if str(s.get("kind", "")).startswith("project_") and s not in code_sources]
    gap_sources = [s for s in sources if s.get("kind") == "scope_gap"]
    wants_chain = bool(_CALL_CHAIN_QUERY_RE.search(question or ""))

    signals = {
        "project_bound": project_id is not None,
        "code_span_count": len(code_sources),
        "project_doc_count": len(doc_sources),
        "scope_gap_count": len(gap_sources),
        "call_chain_requested": wants_chain,
    }

    if project_id is None:
        title_zh = "项目深挖 · 待关联项目仓库"
        title_en = "Project Deep-Dive · Link a Repository"
        reason_zh = "当前未关联项目仓库，将基于你的口述内容协助梳理，不臆造代码实现细节。"
        reason_en = "No repository linked yet — structuring your narrative strictly from what you share."
        ev = ProjectConditionalEval(
            transition="REQUIRE_PROJECT_BINDING",
            badge_code="NO_REPO -> BIND",
            title_zh=title_zh,
            title_en=title_en,
            reason_zh=reason_zh,
            reason_en=reason_en,
            coach_title_zh=title_zh,
            coach_title_en=title_en,
            coach_reason_zh=reason_zh,
            coach_reason_en=reason_en,
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: REQUIRE_PROJECT_BINDING]\n"
                "No project repository is currently bound (`project_id=None`). Help structure the user's "
                "experience based strictly on their statements, and explicitly note which code-level evidence "
                "requires binding a project repository first."
            ),
        )
    elif len(code_sources) == 0:
        title_zh = "项目深挖 · 正在定位相关源码"
        title_en = "Project Deep-Dive · Locating Relevant Code"
        reason_zh = "将优先检索对应代码入口与核心实现片段，基于真实源码帮你展开分析。"
        reason_en = "Inspecting repository symbols and file spans first so feedback stays grounded in actual code."
        ev = ProjectConditionalEval(
            transition="LOCATE_ENTRY_SYMBOLS",
            badge_code="INIT -> LOCATE_SYMBOLS",
            title_zh=title_zh,
            title_en=title_en,
            reason_zh=reason_zh,
            reason_en=reason_en,
            coach_title_zh=title_zh,
            coach_title_en=title_en,
            coach_reason_zh=reason_zh,
            coach_reason_en=reason_en,
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: LOCATE_ENTRY_SYMBOLS]\n"
                "Pre-gathered sources contain 0 code file spans. Before making claims about implementation details, "
                "use read-only tools (`search_project_symbols` and `read_repo_file_span`) to locate exact files and "
                "line ranges, separating `repository_observation` from `user_statement`."
            ),
        )
    elif action == "improve" or len(gap_sources) > 0:
        title_zh = f"项目深挖 · 架构短板与优化建议（已对照 {len(code_sources)} 处源码）"
        title_en = f"Project Deep-Dive · Improvement Plan ({len(code_sources)} code spans)"
        reason_zh = "结合当前项目中的真实实现，为你拆解可落地的优化方向与面试应对要点。"
        reason_en = "Grounding improvement suggestions and interview follow-ups directly in verified code spans."
        ev = ProjectConditionalEval(
            transition="PROPOSE_GAP_REMEDIATION",
            badge_code="GAPS -> REMEDIATE",
            title_zh=title_zh,
            title_en=title_en,
            reason_zh=reason_zh,
            reason_en=reason_en,
            coach_title_zh=title_zh,
            coach_title_en=title_en,
            coach_reason_zh=reason_zh,
            coach_reason_en=reason_en,
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: PROPOSE_GAP_REMEDIATION]\n"
                "Ground every architectural bottleneck and remediation step in verified repository file spans "
                "(or invoke `read_repo_file_span` to inspect adjacent lines). Never claim unimplemented work was done."
            ),
        )
    elif wants_chain or len(code_sources) < 2:
        title_zh = f"项目深挖 · 执行链路梳理（已对照 {len(code_sources)} 处源码）"
        title_en = f"Project Deep-Dive · Execution Path Walkthrough ({len(code_sources)} spans)"
        reason_zh = "已定位核心入口片段，正在顺着上下游模块边界梳理完整执行链路。"
        reason_en = "Entry span located — tracing caller-to-callee boundaries across verified repository files."
        ev = ProjectConditionalEval(
            transition="TRACE_CALL_CHAIN",
            badge_code="SPAN -> TRACE_CHAIN",
            title_zh=title_zh,
            title_en=title_en,
            reason_zh=reason_zh,
            reason_en=reason_en,
            coach_title_zh=title_zh,
            coach_title_en=title_en,
            coach_reason_zh=reason_zh,
            coach_reason_en=reason_en,
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: TRACE_CALL_CHAIN]\n"
                "Trace the concrete execution path from entry point to downstream effect boundaries. "
                "If a downstream callee is referenced but not yet in sources, call `search_project_symbols` / "
                "`read_repo_file_span` (read-only) to verify it before citing."
            ),
        )
    else:
        title_zh = f"项目深挖 · STAR 面试表达打磨（已对照 {len(code_sources)} 处源码）"
        title_en = f"Project Deep-Dive · STAR Interview Narrative ({len(code_sources)} spans)"
        reason_zh = "已汇总多处跨文件代码证据，区分代码事实与个人贡献，协助打磨面试答辩话术。"
        reason_en = "Multi-file evidence verified — synthesizing an interview-ready STAR narrative with clear attribution."
        ev = ProjectConditionalEval(
            transition="SYNTHESIZE_STAR_DEFENSE",
            badge_code="VERIFIED -> STAR_DEFENSE",
            title_zh=title_zh,
            title_en=title_en,
            reason_zh=reason_zh,
            reason_en=reason_en,
            coach_title_zh=title_zh,
            coach_title_en=title_en,
            coach_reason_zh=reason_zh,
            coach_reason_en=reason_en,
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: SYNTHESIZE_STAR_DEFENSE]\n"
                "Multiple repository code spans are verified. Synthesize an interview-ready STAR narrative and "
                "anticipate 2 deep interviewer follow-ups, strictly distinguishing `repository_observation` from "
                "`user_statement`."
            ),
        )

    next_rev = prior_revision + 1
    persisted = {
        "mode": "project_subagent",
        "revision": next_rev,
        "project_id": project_id,
        "transition": ev.transition,
        "badge_code": ev.badge_code,
        "signal_source": "deterministic_repo_evidence",
        "title_zh": ev.title_zh,
        "title_en": ev.title_en,
        "reason_zh": ev.reason_zh,
        "reason_en": ev.reason_en,
        "coach_title_zh": ev.coach_title_zh,
        "coach_title_en": ev.coach_title_en,
        "coach_reason_zh": ev.coach_reason_zh,
        "coach_reason_en": ev.coach_reason_en,
        "signals": ev.signals,
    }
    return ev, persisted
