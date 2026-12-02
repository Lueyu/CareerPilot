"""Explicit Session Mode Governance (B4) & Deterministic Conditional Workflow State Graph (B3).

Invariants enforced:
1. LLM NEVER mutates session mode or workflow state directly. All state transitions are computed
   by deterministic Python evaluators and persisted with optimistic revision counters.
2. `StudySession.active_mode` (`free` | `interview` | `mock` | `project`) is the single authoritative
   conversational mode state, replacing brittle regex stickiness so candidate utterances like
   "我解释一下刚才的思路" or "如果并发翻倍怎么理解题意？" never accidentally drop interview mode,
   while `PATCH { active_mode: "free" }` cleanly exits without zombie history hijacking.
3. Both `mock` (adaptive follow-up / scaffold hint / early convergence / honest cap) and `project`
   (read-only subagent symbol locate -> call-chain trace -> STAR defense / gap remediation) execute
   as bounded deterministic signal-driven state graphs.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

SessionActiveMode = Literal["free", "interview", "mock", "project"]
VALID_ACTIVE_MODES: frozenset[str] = frozenset({"free", "interview", "mock", "project"})

MockTransition = Literal[
    "HOLD_FOR_CLARIFICATION",
    "GIVE_SCAFFOLD_HINT",
    "PROBE_DEEP_FOLLOWUP",
    "CONVERGE_TO_REPORT",
    "READY_NEXT_STAGE",
    "STAGE_CAP_REACHED",
]

ProjectTransition = Literal[
    "REQUIRE_PROJECT_BINDING",
    "LOCATE_ENTRY_SYMBOLS",
    "TRACE_CALL_CHAIN",
    "PROPOSE_GAP_REMEDIATION",
    "SYNTHESIZE_STAR_DEFENSE",
]

MAX_STAGE_FOLLOWUPS = 2
MAX_STAGE_HINTS = 1
MAX_STAGE_CLARIFICATIONS = 1

_EN_STAGE_MAP: dict[str, str] = {
    "面试准备": "Preparation",
    "自我介绍": "Introduction",
    "技术问答": "Technical",
    "系统设计": "System Design",
    "行为问题": "Behavioral",
    "复盘报告": "Review",
}

# Explicit mode-exit command (`/coach` prefix OR whole-utterance exit intent)
EXPLICIT_MODE_EXIT_RE = re.compile(
    r"^(?:/coach(?:\s|$).*|"
    r"(?:请|先|帮我)?(?:结束|退出|停止|关闭)(?:当前|本次|这场)?(?:模拟面试|面试模式|面试训练|面试态|项目深挖|项目模式|当前模式)[。！？!?.\s]*|"
    r"(?:切回|回到|返回|切换(?:到|回))(?:自由(?:对话|教练|提问)|普通(?:对话|模式)|教练模式)[。！？!?.\s]*|"
    r"不练面试了[，,。\s]*(?:直接讲|回到自由对话)?[。！？!?.\s]*|"
    r"(?:exit|quit|end|leave)\s+(?:the\s+)?(?:mock\s+)?(?:interview|project)\s*(?:mode)?[。！？!?.\s]*)$",
    re.I,
)

_CLARIFYING_QUESTION_RE = re.compile(
    r"(?:怎么理解题意|题意.{0,10}(?:是指|理解)|假设.{0,12}(?:规模|量级|并发|QPS|读写比)|"
    r"(?:并发|QPS|TPS|数据量|延迟要求|一致性要求|单机还是分布式).{0,14}(?:大概|是多少|怎么设|有约束吗|有限制吗)|"
    r"请问.{0,20}(?:场景|约束|边界|前提|规模)|"
    r"(?:what\s+(?:is\s+the\s+expected\s+scale|constraints?\s+should\s+I\s+assume)|can\s+I\s+clarify\s+the\s+scope))",
    re.I,
)

_STUCK_SIGNAL_RE = re.compile(
    r"^(?:(?:我|这题|这块)?(?:完全)?(?:没思路|不会答?|不太会|答不上来|卡住了|想不出来|忘了)|"
    r"(?:能|可以|麻烦)?给(?:一点|个|点)?(?:提示|方向|脚手架)(?:吗|吧)?|"
    r"(?:i(?:'m|\s+am)\s+stuck|no\s+idea|can\s+i\s+get\s+a\s+hint))[。！？!?.,\s]*$",
    re.I,
)

_MECHANISM_PRIMITIVES_RE = re.compile(
    r"(?:幂等|唯一(?:键|索引|约束)|乐观锁|悲观锁|分布式锁|租约|lease|fencing(?:\s*token)?|"
    r"事务|隔离级别|MVCC|WAL|Outbox|死信|重试|退避|超时|熔断|限流|降级|分片|分区|副本|共识|Raft|Paxos|"
    r"缓存(?:穿透|击穿|雪崩)|布隆过滤器|双删|消息队列|异步|批量|连接池|索引|HNSW|BM25|RRF|"
    r"重排|Cross[- ]?Encoder|切块|chunk|向量|embedding|上下文|Token|KV\s*Cache|流式|SSE|"
    r"状态机|契约|回滚|补偿|水位线|背压|backpressure|idempoten\w*|transaction|isolation|"
    r"quorum|shard\w*|index|cache|queue|timeout|retry|\b\d+(?:\.\d+)?\s*(?:ms|s|秒|毫秒|qps|tps|%|mb|gb|kb)\b)",
    re.I,
)

_TRADEOFF_BOUNDARY_RE = re.compile(
    r"(?:权衡|取舍|代价|缺点|局限|副作用|开销|瓶颈|风险|极端情况|边界(?:条件|场景)?|"
    r"(?:如果|一旦|当).{0,16}(?:宕机|崩溃|超时|丢包|并发冲突|网络分区|失败|打满|延迟飙升)|"
    r"兜底|降级|容错|回退|一致性与可用性|吞吐与延迟|"
    r"trade[- ]?offs?|downsides?|bottlenecks?|edge\s+cases?|failure\s+modes?|fallback|degrad\w*)",
    re.I,
)

_CALL_CHAIN_QUERY_RE = re.compile(
    r"(?:调用链|执行流|链路|入口到落库|上下游|怎么串起来|call\s+chain|execution\s+path|data\s+flow)",
    re.I,
)


def english_stage_name(step_name: str, step_index: int) -> str:
    if step_name in _EN_STAGE_MAP:
        return _EN_STAGE_MAP[step_name]
    defaults = ("Preparation", "Introduction", "Technical", "System Design", "Behavioral", "Review")
    if re.search(r"[\u4e00-\u9fff]", step_name or ""):
        return defaults[min(max(step_index, 0), len(defaults) - 1)]
    return step_name


def is_explicit_mode_exit(text: str) -> bool:
    return bool(EXPLICIT_MODE_EXIT_RE.match((text or "").strip()))


def resolve_session_mode_on_send(
    current_mode: str | None,
    *,
    explicit_action: str,
    agent_role: str | None,
    project_id: int | None,
    has_running_mock_workflow: bool,
    content: str,
    inferred_teaching_action: str,
) -> SessionActiveMode:
    """Deterministically compute the next `StudySession.active_mode` on user turn submission."""
    norm_cur: SessionActiveMode = (
        current_mode if current_mode in VALID_ACTIVE_MODES else "free"  # type: ignore[assignment]
    )

    if has_running_mock_workflow:
        return "mock"

    if is_explicit_mode_exit(content):
        return "free"

    if explicit_action == "interview" or agent_role == "interviewer" or inferred_teaching_action == "interview":
        return "interview"

    if explicit_action in ("project", "improve") or inferred_teaching_action in ("project", "improve"):
        return "project"

    if project_id is not None and agent_role == "resume":
        return "project"

    if agent_role in ("exam", "analyst", "collect"):
        return "free"

    if norm_cur in ("interview", "project"):
        return norm_cur

    return "free"


@dataclass(frozen=True)
class MockConditionalEval:
    transition: MockTransition
    badge_code: str
    title_zh: str
    title_en: str
    reason_zh: str
    reason_en: str
    signals: dict[str, Any]
    followup_count: int
    hints_given: int
    clarify_count: int
    allow_same_stage_reanswer: bool
    prompt_directive: str


def evaluate_mock_turn_signals(
    answer_text: str,
    *,
    step_index: int,
    step_name: str,
    completed_steps_count: int = 0,
    followup_count: int = 0,
    hints_given: int = 0,
    clarify_count: int = 0,
    prior_stage_answers: Sequence[str] = (),
    max_followups: int = MAX_STAGE_FOLLOWUPS,
) -> MockConditionalEval:
    """Pure deterministic signal evaluator for `mock` workflow answers (Wave 3 B3)."""
    clean = (answer_text or "").strip()
    en_name = english_stage_name(step_name, step_index)
    non_ws_len = len(re.sub(r"\s+", "", clean))
    ends_with_q = clean.endswith(("?", "？"))
    is_clarifying = bool(
        (ends_with_q and non_ws_len <= 90 and _CLARIFYING_QUESTION_RE.search(clean))
        or (_CLARIFYING_QUESTION_RE.search(clean) and non_ws_len <= 48)
    )
    is_stuck = bool(
        _STUCK_SIGNAL_RE.match(clean)
        or (step_index in (2, 3, 4) and non_ws_len < 18 and not is_clarifying)
    )

    # Accumulate mechanisms & trade-offs across all non-clarifying answers in the SAME stage
    combined_corpus = "\n".join([*prior_stage_answers, clean]) if not is_clarifying else clean
    combined_len = len(re.sub(r"\s+", "", combined_corpus))
    mech_matches = list({m.group(0).lower() for m in _MECHANISM_PRIMITIVES_RE.finditer(combined_corpus)})
    mech_count = len(mech_matches)
    has_tradeoff = bool(_TRADEOFF_BOUNDARY_RE.search(combined_corpus))

    signals = {
        "non_ws_chars": non_ws_len,
        "cumulative_stage_chars": combined_len,
        "is_clarifying_question": is_clarifying,
        "is_stuck_or_unsure": is_stuck,
        "mechanism_hits": mech_count,
        "matched_mechanisms": sorted(mech_matches)[:8],
        "tradeoff_present": has_tradeoff,
        "prior_followups": followup_count,
        "prior_hints": hints_given,
        "prior_clarifications": clarify_count,
    }

    total_stages = 6
    stage_num = min(step_index + 1, total_stages)

    # Branch 1: Clarifying constraint question (bounded <= MAX_STAGE_CLARIFICATIONS)
    if is_clarifying and clarify_count < MAX_STAGE_CLARIFICATIONS:
        next_clarify = clarify_count + 1
        return MockConditionalEval(
            transition="HOLD_FOR_CLARIFICATION",
            badge_code="CLARIFY -> HOLD",
            title_zh=f"第 {stage_num}/{total_stages} 阶段 · {step_name} (条件分支: 题意澄清保持)",
            title_en=f"Stage {stage_num}/{total_stages} · {en_name} (Branch: Scope Clarification)",
            reason_zh="确定性信号识别到候选人反问边界约束，解答前提后保持当前环节继续作答",
            reason_en="Deterministic signal detected a scope-clarifying question; holding current stage open.",
            signals=signals,
            followup_count=followup_count,
            hints_given=hints_given,
            clarify_count=next_clarify,
            allow_same_stage_reanswer=True,
            prompt_directive=(
                "[Conditional Workflow Decision: HOLD_FOR_CLARIFICATION]\n"
                "The candidate asked a clarifying question about problem scope/constraints rather than submitting "
                "a final answer. Answer their clarifying question concisely in 2-3 sentences with realistic "
                "production assumptions, do NOT reveal the solution, and invite them to submit their full answer "
                "for this stage."
            ),
        )

    # Branch 2: Stuck or ultra-brief answer -> Degrade gracefully with 1 scaffold hint
    if is_stuck and hints_given < MAX_STAGE_HINTS:
        next_hints = hints_given + 1
        return MockConditionalEval(
            transition="GIVE_SCAFFOLD_HINT",
            badge_code="STUCK -> HINT",
            title_zh=f"第 {stage_num}/{total_stages} 阶段 · {step_name} (条件分支: 降级脚手架提示 {next_hints}/{MAX_STAGE_HINTS})",
            title_en=f"Stage {stage_num}/{total_stages} · {en_name} (Branch: Scaffold Hint {next_hints}/{MAX_STAGE_HINTS})",
            reason_zh="确定性信号检测到作答受阻或篇幅过短，提供方向性脚手架提示并允许本环节补答",
            reason_en="Candidate signaled uncertainty or ultra-brief answer; providing one directional scaffold hint.",
            signals=signals,
            followup_count=followup_count,
            hints_given=next_hints,
            clarify_count=clarify_count,
            allow_same_stage_reanswer=True,
            prompt_directive=(
                "[Conditional Workflow Decision: GIVE_SCAFFOLD_HINT]\n"
                "The candidate's answer is stuck or missing core substance. Provide ONE structured directional "
                "hint (e.g., break the problem into data model, concurrency boundary, and failure recovery) "
                "WITHOUT giving away the reference answer. Encourage them to try answering again in this stage "
                "or advance when ready."
            ),
        )

    # Branch 3: Technical / System Design / Behavioral stages (2, 3, 4) missing mechanism depth or tradeoffs
    needs_depth = step_index in (2, 3) and (mech_count < 2 or not has_tradeoff)
    needs_star_depth = step_index == 4 and (combined_len < 40 or not has_tradeoff)
    has_unmet_gap = is_stuck or is_clarifying or needs_depth or needs_star_depth

    if (needs_depth or needs_star_depth) and followup_count < max_followups:
        next_fu = followup_count + 1
        missing_desc_zh = (
            "具体机制原语（如锁/幂等/索引/超时指标）"
            if mech_count < 2 and step_index in (2, 3)
            else "方案权衡与故障边界分析"
        )
        missing_desc_en = (
            "concrete mechanism primitives"
            if mech_count < 2 and step_index in (2, 3)
            else "trade-offs and failure boundaries"
        )
        return MockConditionalEval(
            transition="PROBE_DEEP_FOLLOWUP",
            badge_code="GAP -> PROBE",
            title_zh=f"第 {stage_num}/{total_stages} 阶段 · {step_name} (条件分支: 定向追问 {next_fu}/{max_followups})",
            title_en=f"Stage {stage_num}/{total_stages} · {en_name} (Branch: Targeted Probe {next_fu}/{max_followups})",
            reason_zh=f"确定性信号检测到缺少{missing_desc_zh}，保持当前阶段定向追问",
            reason_en=f"Deterministic signal detected missing {missing_desc_en}; probing in current stage.",
            signals=signals,
            followup_count=next_fu,
            hints_given=hints_given,
            clarify_count=clarify_count,
            allow_same_stage_reanswer=True,
            prompt_directive=(
                f"[Conditional Workflow Decision: PROBE_DEEP_FOLLOWUP ({next_fu}/{max_followups})]\n"
                f"Cite what the candidate answered well, point out the specific gap ({missing_desc_en}), "
                f"and ask ONE focused follow-up probe within this current stage so they can deepen their answer "
                f"(or advance to the next stage when ready)."
            ),
        )

    # Branch 4 (Honest Cap): Follow-up / hint budget exhausted while gaps remain -> NEVER fabricate mastery!
    if has_unmet_gap:
        return MockConditionalEval(
            transition="STAGE_CAP_REACHED",
            badge_code="CAP -> ADVANCE",
            title_zh=f"第 {stage_num}/{total_stages} 阶段 · {step_name} (条件分支: 本关追问封顶可推进)",
            title_en=f"Stage {stage_num}/{total_stages} · {en_name} (Branch: Probe Cap Reached)",
            reason_zh="本环节提示与追问轮次已达上限，如实保留待补强记录，可进入下一环节",
            reason_en="Stage probe budget reached with remaining gaps recorded honestly; ready to move on.",
            signals=signals,
            followup_count=followup_count,
            hints_given=hints_given,
            clarify_count=clarify_count,
            allow_same_stage_reanswer=False,
            prompt_directive=(
                "[Conditional Workflow Decision: STAGE_CAP_REACHED]\n"
                "The follow-up budget for this stage is exhausted, and key mechanisms or trade-offs are still "
                "incomplete. Give honest, constructive feedback summarizing what is still missing WITHOUT claiming "
                "the candidate mastered this stage. Tell them they can click the next-stage button to continue."
            ),
        )

    # Branch 5: System Design (step 3) or Behavioral (step 4) with strong cumulative evidence -> Early converge!
    if step_index in (3, 4) and completed_steps_count >= 2 and mech_count >= 2 and has_tradeoff:
        return MockConditionalEval(
            transition="CONVERGE_TO_REPORT",
            badge_code="STRONG -> REPORT",
            title_zh=f"第 {stage_num}/{total_stages} 阶段 · {step_name} (条件分支: 证据充分可提前收敛复盘)",
            title_en=f"Stage {stage_num}/{total_stages} · {en_name} (Branch: Ready for Early Review Convergence)",
            reason_zh="多阶段作答已覆盖核心机制与权衡边界，可继续下一关或一键提前收敛生成复盘报告",
            reason_en="Strong multi-stage evidence verified; candidate may advance or converge directly to final review.",
            signals=signals,
            followup_count=followup_count,
            hints_given=hints_given,
            clarify_count=clarify_count,
            allow_same_stage_reanswer=False,
            prompt_directive=(
                "[Conditional Workflow Decision: CONVERGE_TO_REPORT]\n"
                "The candidate demonstrated solid mechanism and trade-off depth across stages. Give concise "
                "grounded feedback citing their words and let them know they can either continue to the next stage "
                "or use the Converge button to jump directly to the final Review Report."
            ),
        )

    # Branch 6: Stage criteria genuinely satisfied -> Ready to advance
    return MockConditionalEval(
        transition="READY_NEXT_STAGE",
        badge_code="PASS -> ADVANCE",
        title_zh=f"第 {stage_num}/{total_stages} 阶段 · {step_name} (条件分支: 达标可推进)",
        title_en=f"Stage {stage_num}/{total_stages} · {en_name} (Branch: Criteria Met)",
        reason_zh="确定性信号校验通过（具体机制与权衡边界完整），可推进至下一环节",
        reason_en="Deterministic signal check passed with concrete mechanisms and trade-offs; ready to advance.",
        signals=signals,
        followup_count=followup_count,
        hints_given=hints_given,
        clarify_count=clarify_count,
        allow_same_stage_reanswer=False,
        prompt_directive=(
            "[Conditional Workflow Decision: READY_NEXT_STAGE]\n"
            "The candidate covered concrete mechanisms and trade-offs. Give grounded feedback citing their words "
            "(strengths + one refinement) and tell them to click the next-stage button when ready."
        ),
    )


def default_mock_conditional_state(run: dict) -> dict[str, Any]:
    steps = run.get("steps") or ("面试准备", "自我介绍", "技术问答", "系统设计", "行为问题", "复盘报告")
    idx = min(int(run.get("current", 0)), len(steps) - 1)
    step_name = steps[idx]
    en_name = english_stage_name(step_name, idx)
    return {
        "mode": "mock_adaptive",
        "step": idx,
        "transition": "STAGE_INIT",
        "badge_code": f"STAGE_{idx + 1} -> INIT",
        "title_zh": f"第 {idx + 1}/{len(steps)} 阶段 · {step_name} (条件状态机就绪)",
        "title_en": f"Stage {idx + 1}/{len(steps)} · {en_name} (Conditional Graph Active)",
        "reason_zh": "基于确定性作答信号自动判定：澄清保持 / 降级提示 / 定向追问(≤2轮) / 达标推进",
        "reason_en": "Driven by deterministic answer signals: clarify / scaffold hint / targeted probe (<=2) / advance.",
        "followup_count": 0,
        "hints_given": 0,
        "clarify_count": 0,
        "allow_same_stage_reanswer": False,
        "signals": {},
    }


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
