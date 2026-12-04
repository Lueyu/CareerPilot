"""模拟面试确定性条件工作流状态图（B3）。"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.ai.harness.workflow.session_mode import (
    MAX_STAGE_CLARIFICATIONS,
    MAX_STAGE_FOLLOWUPS,
    MAX_STAGE_HINTS,
    MockTransition,
    _CLARIFYING_QUESTION_RE,
    _MECHANISM_PRIMITIVES_RE,
    _STUCK_SIGNAL_RE,
    _TRADEOFF_BOUNDARY_RE,
    english_stage_name,
)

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

