"""项目深挖子代理确定性条件路由状态图（B3）。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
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
    """Deterministic conditional state graph for `project` read-only subagent code deep-dives (Wave 3 B3)."""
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
        ev = ProjectConditionalEval(
            transition="REQUIRE_PROJECT_BINDING",
            badge_code="NO_REPO -> BIND",
            title_zh="项目代码深挖 · 待绑定目标项目仓库",
            title_en="Project Deep-Dive · Awaiting Repository Binding",
            reason_zh="尚未关联项目仓库，仅使用对话上下文分析，不伪造源码观察结论",
            reason_en="No repository bound yet; separating user statements from unverified code claims.",
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: REQUIRE_PROJECT_BINDING]\n"
                "No project repository is currently bound (`project_id=None`). Help structure the user's "
                "experience based strictly on their statements, and explicitly note which code-level evidence "
                "requires binding a project repository first."
            ),
        )
    elif len(code_sources) == 0:
        ev = ProjectConditionalEval(
            transition="LOCATE_ENTRY_SYMBOLS",
            badge_code="INIT -> LOCATE_SYMBOLS",
            title_zh="项目代码深挖 · 条件分支: 只读子代理入口符号定位",
            title_en="Project Deep-Dive · Branch: Read-Only Symbol Discovery",
            reason_zh="预取未命中源码片段，已指示只读子代理优先调用 search_project_symbols / read_repo_file_span 取证",
            reason_en="Zero pre-fetched code spans; instructing read-only tools to locate entry symbols first.",
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: LOCATE_ENTRY_SYMBOLS]\n"
                "Pre-gathered sources contain 0 code file spans. Before making claims about implementation details, "
                "use read-only tools (`search_project_symbols` and `read_repo_file_span`) to locate exact files and "
                "line ranges, separating `repository_observation` from `user_statement`."
            ),
        )
    elif action == "improve" or len(gap_sources) > 0:
        ev = ProjectConditionalEval(
            transition="PROPOSE_GAP_REMEDIATION",
            badge_code="GAPS -> REMEDIATE",
            title_zh=f"项目代码深挖 · 条件分支: 架构短板补强 ({len(code_sources)} 处源码证据)",
            title_en=f"Project Deep-Dive · Branch: Gap Remediation ({len(code_sources)} code spans)",
            reason_zh="确定性信号检测到待补强项或改进诉求，结合真实源码行号给出可落地的加固路径",
            reason_en="Gap remediation branch active; grounding architectural improvements in real file spans.",
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: PROPOSE_GAP_REMEDIATION]\n"
                "Ground every architectural bottleneck and remediation step in verified repository file spans "
                "(or invoke `read_repo_file_span` to inspect adjacent lines). Never claim unimplemented work was done."
            ),
        )
    elif wants_chain or len(code_sources) < 2:
        ev = ProjectConditionalEval(
            transition="TRACE_CALL_CHAIN",
            badge_code="SPAN -> TRACE_CHAIN",
            title_zh=f"项目代码深挖 · 条件分支: 只读子代理调用链追踪 ({len(code_sources)} 处源码证据)",
            title_en=f"Project Deep-Dive · Branch: Read-Only Call-Chain Trace ({len(code_sources)} spans)",
            reason_zh="已定位入口片段，按调用链追踪上下游模块边界并标注精确文件行号",
            reason_en="Entry span located; tracing caller-to-callee boundaries with read-only span verification.",
            signals=signals,
            prompt_directive=(
                "[Project Subagent State: TRACE_CALL_CHAIN]\n"
                "Trace the concrete execution path from entry point to persistence/side-effect boundary. "
                "If a downstream callee is referenced but not yet in sources, call `search_project_symbols` / "
                "`read_repo_file_span` (read-only) to verify it before citing."
            ),
        )
    else:
        ev = ProjectConditionalEval(
            transition="SYNTHESIZE_STAR_DEFENSE",
            badge_code="VERIFIED -> STAR_DEFENSE",
            title_zh=f"项目代码深挖 · 条件分支: STAR 实战答辩合成 ({len(code_sources)} 处源码证据)",
            title_en=f"Project Deep-Dive · Branch: Grounded STAR Synthesis ({len(code_sources)} spans)",
            reason_zh="源码跨文件证据充足，严格区分「仓库观察」与「候选人自述」生成面试深挖防御话术",
            reason_en="Multi-span repository evidence verified; synthesizing STAR defense with strict provenance.",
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
        "title_zh": ev.title_zh,
        "title_en": ev.title_en,
        "reason_zh": ev.reason_zh,
        "reason_en": ev.reason_en,
        "signals": ev.signals,
    }
    return ev, persisted
