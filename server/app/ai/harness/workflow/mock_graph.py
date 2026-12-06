"""模拟面试语义信号驱动的确定性条件工作流状态图（B3/B9）。"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.ai.harness.workflow.semantic_signals import (
    MockAnswerSemanticSignals,
    fallback_structural_signals,
)
from app.ai.harness.workflow.session_mode import (
    MAX_STAGE_CLARIFICATIONS,
    MAX_STAGE_FOLLOWUPS,
    MAX_STAGE_HINTS,
    MockTransition,
    english_stage_name,
)

_INTERNAL_COPY_SCRUB_RE = re.compile(
    r"\s*[\(（]\s*(?:条件分支|Branch|条件状态机就绪|Conditional Graph Active)[^\)）]*[\)）]"
    r"|条件分支\s*[:：]\s*|Branch\s*[:：]\s*|确定性信号(?:识别到|检测到|校验通过)?",
    re.I,
)

_INTERNAL_ENUM_LEAK_RE = re.compile(
    r"\b(?:HOLD_FOR_CLARIFICATION|GIVE_SCAFFOLD_HINT|PROBE_DEEP_FOLLOWUP|"
    r"STAGE_CAP_REACHED|CONVERGE_TO_REPORT|READY_NEXT_STAGE|STAGE_INIT|"
    r"CLARIFY\s*->\s*HOLD|STUCK\s*->\s*HINT|GAP\s*->\s*PROBE|CAP\s*->\s*ADVANCE|"
    r"STRONG\s*->\s*REPORT|PASS\s*->\s*ADVANCE)\b",
    re.I,
)


def _clean_coach_text(raw: str, fallback: str) -> str:
    text = (raw or "").strip()
    if not text:
        return fallback
    if _INTERNAL_ENUM_LEAK_RE.search(text):
        return fallback
    scrubbed = _INTERNAL_COPY_SCRUB_RE.sub("", text).strip(" ·—-:")
    return scrubbed or fallback


@dataclass(frozen=True)
class MockConditionalEval:
    transition: MockTransition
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
    signal_source: str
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
    semantic_signals: MockAnswerSemanticSignals | None = None,
    signal_source: str = "fallback_structural",
) -> MockConditionalEval:
    """Pure deterministic state machine driven by structured semantic signals (B9).

    The LLM NEVER writes workflow state directly; Python decides every transition
    strictly from `semantic_signals` plus bounded stage counters.
    """
    clean = (answer_text or "").strip()
    en_name = english_stage_name(step_name, step_index)
    non_ws_len = len(re.sub(r"\s+", "", clean))

    if semantic_signals is None:
        sem = fallback_structural_signals(clean)
        effective_source = "fallback_structural"
    else:
        sem = semantic_signals
        effective_source = signal_source or "llm_structured"

    is_clarifying = bool(sem.is_clarifying_question)
    is_stuck = bool(sem.is_stuck_or_asking_hint) and not is_clarifying
    depth = sem.core_mechanism_depth
    tradeoff = sem.tradeoff_awareness
    depth_ok = depth in ("adequate", "deep")
    tradeoff_ok = tradeoff in ("mentioned", "analyzed")
    strong_tradeoff = tradeoff == "analyzed"

    combined_corpus = "\n".join([*prior_stage_answers, clean]) if not is_clarifying else clean
    combined_len = len(re.sub(r"\s+", "", combined_corpus))

    signals: dict[str, Any] = {
        "signal_source": effective_source,
        "non_ws_chars": non_ws_len,
        "cumulative_stage_chars": combined_len,
        "is_clarifying_question": is_clarifying,
        "is_stuck_or_asking_hint": is_stuck,
        "core_mechanism_depth": depth,
        "tradeoff_awareness": tradeoff,
        "ready_for_early_advance": bool(sem.ready_for_early_advance),
        "missing_angle_hint": sem.missing_angle_hint,
        "confidence": round(float(sem.confidence), 3),
        "prior_followups": followup_count,
        "prior_hints": hints_given,
        "prior_clarifications": clarify_count,
    }

    total_stages = 6
    stage_num = min(step_index + 1, total_stages)

    # Branch 1: Clarifying constraint question (bounded <= MAX_STAGE_CLARIFICATIONS)
    if is_clarifying and clarify_count < MAX_STAGE_CLARIFICATIONS:
        next_clarify = clarify_count + 1
        coach_title_zh = f"第 {stage_num}/{total_stages} 阶段 · {step_name} · 题意澄清"
        coach_title_en = f"Stage {stage_num}/{total_stages} · {en_name} · Scope Clarification"
        coach_reason_zh = _clean_coach_text(
            sem.coaching_note_zh,
            "很好的边界确认！已先明确前提假设，本环节保持开放，你可以继续完整作答。",
        )
        coach_reason_en = _clean_coach_text(
            sem.coaching_note_en,
            "Great scoping question! Assumptions are clarified — this stage stays open for your full answer.",
        )
        return MockConditionalEval(
            transition="HOLD_FOR_CLARIFICATION",
            badge_code="CLARIFY -> HOLD",
            title_zh=coach_title_zh,
            title_en=coach_title_en,
            reason_zh=coach_reason_zh,
            reason_en=coach_reason_en,
            coach_title_zh=coach_title_zh,
            coach_title_en=coach_title_en,
            coach_reason_zh=coach_reason_zh,
            coach_reason_en=coach_reason_en,
            signals=signals,
            signal_source=effective_source,
            followup_count=followup_count,
            hints_given=hints_given,
            clarify_count=next_clarify,
            allow_same_stage_reanswer=True,
            prompt_directive=(
                "[Conditional Workflow Decision: HOLD_FOR_CLARIFICATION]\n"
                "The candidate asked a clarifying question about problem scope/constraints rather than submitting "
                "a final answer. Answer their clarifying question concisely in 2-3 sentences with realistic "
                "domain assumptions, do NOT reveal the solution, and invite them to submit their full answer "
                "for this stage."
            ),
        )

    # Branch 2: Stuck or ultra-brief answer -> Degrade gracefully with 1 scaffold hint
    if is_stuck and hints_given < MAX_STAGE_HINTS:
        next_hints = hints_given + 1
        coach_title_zh = f"第 {stage_num}/{total_stages} 阶段 · {step_name} · 思路引导"
        coach_title_en = f"Stage {stage_num}/{total_stages} · {en_name} · Guided Hint"
        coach_reason_zh = _clean_coach_text(
            sem.coaching_note_zh,
            "先不急着给标准答案，面试官提供了一步拆解提示，你可以顺着思路再试着答一次。",
        )
        coach_reason_en = _clean_coach_text(
            sem.coaching_note_en,
            "No pressure — your interviewer shared a structured hint so you can try answering this stage again.",
        )
        return MockConditionalEval(
            transition="GIVE_SCAFFOLD_HINT",
            badge_code="STUCK -> HINT",
            title_zh=coach_title_zh,
            title_en=coach_title_en,
            reason_zh=coach_reason_zh,
            reason_en=coach_reason_en,
            coach_title_zh=coach_title_zh,
            coach_title_en=coach_title_en,
            coach_reason_zh=coach_reason_zh,
            coach_reason_en=coach_reason_en,
            signals=signals,
            signal_source=effective_source,
            followup_count=followup_count,
            hints_given=next_hints,
            clarify_count=clarify_count,
            allow_same_stage_reanswer=True,
            prompt_directive=(
                "[Conditional Workflow Decision: GIVE_SCAFFOLD_HINT]\n"
                "The candidate is stuck or missing core substance. Provide ONE structured directional "
                "hint tailored to the question's domain (breaking down core goals, key mechanisms, and "
                "trade-offs/risks) WITHOUT giving away the reference answer. Encourage them to try answering "
                "again in this stage or advance when ready."
            ),
        )

    # Stage depth requirements (domain-agnostic via structured semantic signals)
    needs_depth = step_index in (2, 3) and (not depth_ok or not tradeoff_ok)
    needs_star_depth = step_index == 4 and (not depth_ok or not tradeoff_ok)
    has_unmet_gap = is_stuck or is_clarifying or needs_depth or needs_star_depth

    # Branch 3: Targeted follow-up probe within bounded budget
    if (needs_depth or needs_star_depth) and followup_count < max_followups:
        next_fu = followup_count + 1
        hint_angle = (sem.missing_angle_hint or "").strip()
        missing_desc_zh = (
            hint_angle
            if hint_angle
            else ("核心方法与关键执行机制" if not depth_ok else "关键取舍、成本代价与边界风险")
        )
        missing_desc_en = (
            hint_angle
            if hint_angle
            else ("concrete core mechanisms and execution steps" if not depth_ok else "key trade-offs, costs, and edge-case boundaries")
        )
        coach_title_zh = f"第 {stage_num}/{total_stages} 阶段 · {step_name} · 深入追问 ({next_fu}/{max_followups})"
        coach_title_en = f"Stage {stage_num}/{total_stages} · {en_name} · Follow-Up ({next_fu}/{max_followups})"
        coach_reason_zh = _clean_coach_text(
            sem.coaching_note_zh,
            f"你的主干思路已收到，可以继续补充「{missing_desc_zh}」让回答更有说服力。",
        )
        coach_reason_en = _clean_coach_text(
            sem.coaching_note_en,
            f"Good start — deepen this answer by addressing {missing_desc_en}.",
        )
        return MockConditionalEval(
            transition="PROBE_DEEP_FOLLOWUP",
            badge_code="GAP -> PROBE",
            title_zh=coach_title_zh,
            title_en=coach_title_en,
            reason_zh=coach_reason_zh,
            reason_en=coach_reason_en,
            coach_title_zh=coach_title_zh,
            coach_title_en=coach_title_en,
            coach_reason_zh=coach_reason_zh,
            coach_reason_en=coach_reason_en,
            signals=signals,
            signal_source=effective_source,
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
        coach_title_zh = f"第 {stage_num}/{total_stages} 阶段 · {step_name} · 本环节小结"
        coach_title_en = f"Stage {stage_num}/{total_stages} · {en_name} · Stage Wrap-Up"
        coach_reason_zh = _clean_coach_text(
            sem.coaching_note_zh,
            "本环节的追问练习已告一段落，待补强的要点已如实记录，现在可以进入下一阶段。",
        )
        coach_reason_en = _clean_coach_text(
            sem.coaching_note_en,
            "We've wrapped up follow-ups for this stage and noted areas to strengthen — ready for the next stage.",
        )
        return MockConditionalEval(
            transition="STAGE_CAP_REACHED",
            badge_code="CAP -> ADVANCE",
            title_zh=coach_title_zh,
            title_en=coach_title_en,
            reason_zh=coach_reason_zh,
            reason_en=coach_reason_en,
            coach_title_zh=coach_title_zh,
            coach_title_en=coach_title_en,
            coach_reason_zh=coach_reason_zh,
            coach_reason_en=coach_reason_en,
            signals=signals,
            signal_source=effective_source,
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

    # Branch 5: Stage 3/4 with strong cumulative evidence -> Early converge option!
    if (
        step_index in (3, 4)
        and completed_steps_count >= 2
        and depth_ok
        and (strong_tradeoff or (tradeoff_ok and sem.ready_for_early_advance))
    ):
        coach_title_zh = f"第 {stage_num}/{total_stages} 阶段 · {step_name} · 表现扎实"
        coach_title_en = f"Stage {stage_num}/{total_stages} · {en_name} · Ready for Review"
        coach_reason_zh = _clean_coach_text(
            sem.coaching_note_zh,
            "这几轮作答已清晰覆盖核心思路与关键权衡，你可以继续下一环节，也可以提前进入复盘报告。",
        )
        coach_reason_en = _clean_coach_text(
            sem.coaching_note_en,
            "Strong depth and trade-off analysis across stages — continue onward or jump straight to your review report.",
        )
        return MockConditionalEval(
            transition="CONVERGE_TO_REPORT",
            badge_code="STRONG -> REPORT",
            title_zh=coach_title_zh,
            title_en=coach_title_en,
            reason_zh=coach_reason_zh,
            reason_en=coach_reason_en,
            coach_title_zh=coach_title_zh,
            coach_title_en=coach_title_en,
            coach_reason_zh=coach_reason_zh,
            coach_reason_en=coach_reason_en,
            signals=signals,
            signal_source=effective_source,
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
    coach_title_zh = f"第 {stage_num}/{total_stages} 阶段 · {step_name} · 表现完整"
    coach_title_en = f"Stage {stage_num}/{total_stages} · {en_name} · Ready to Advance"
    coach_reason_zh = _clean_coach_text(
        sem.coaching_note_zh,
        "本环节的核心思路与权衡分析已经比较完整，看完点评后即可进入下一阶段。",
    )
    coach_reason_en = _clean_coach_text(
        sem.coaching_note_en,
        "Your core approach and trade-off analysis are well-covered — review feedback and advance when ready.",
    )
    return MockConditionalEval(
        transition="READY_NEXT_STAGE",
        badge_code="PASS -> ADVANCE",
        title_zh=coach_title_zh,
        title_en=coach_title_en,
        reason_zh=coach_reason_zh,
        reason_en=coach_reason_en,
        coach_title_zh=coach_title_zh,
        coach_title_en=coach_title_en,
        coach_reason_zh=coach_reason_zh,
        coach_reason_en=coach_reason_en,
        signals=signals,
        signal_source=effective_source,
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
    coach_title_zh = f"第 {idx + 1}/{len(steps)} 阶段 · {step_name}"
    coach_title_en = f"Stage {idx + 1}/{len(steps)} · {en_name}"
    coach_reason_zh = "请直接作答；遇到不确定的前提可先提问澄清，面试官会根据你的回答灵活追问或推进。"
    coach_reason_en = "Answer directly; ask clarifying questions anytime and your interviewer will adapt follow-ups or advance."
    return {
        "mode": "mock_adaptive",
        "step": idx,
        "transition": "STAGE_INIT",
        "badge_code": f"STAGE_{idx + 1} -> INIT",
        "signal_source": "init",
        "title_zh": coach_title_zh,
        "title_en": coach_title_en,
        "reason_zh": coach_reason_zh,
        "reason_en": coach_reason_en,
        "coach_title_zh": coach_title_zh,
        "coach_title_en": coach_title_en,
        "coach_reason_zh": coach_reason_zh,
        "coach_reason_en": coach_reason_en,
        "followup_count": 0,
        "hints_given": 0,
        "clarify_count": 0,
        "allow_same_stage_reanswer": False,
        "can_converge": False,
        "signals": {},
    }


def sanitize_conditional_state_for_audience(
    state: Mapping[str, Any] | None,
    *,
    is_developer: bool,
) -> dict[str, Any] | None:
    """Scrub internal workflow diagnostics for standard users while preserving Developer Lens telemetry."""
    if not isinstance(state, Mapping):
        return None

    clean_title_zh = _clean_coach_text(
        str(state.get("coach_title_zh") or state.get("title_zh") or ""),
        "",
    )
    clean_title_en = _clean_coach_text(
        str(state.get("coach_title_en") or state.get("title_en") or ""),
        "",
    )
    clean_reason_zh = _clean_coach_text(
        str(state.get("coach_reason_zh") or state.get("reason_zh") or ""),
        "",
    )
    clean_reason_en = _clean_coach_text(
        str(state.get("coach_reason_en") or state.get("reason_en") or ""),
        "",
    )
    can_converge = bool(state.get("can_converge") or state.get("transition") == "CONVERGE_TO_REPORT")

    if not is_developer:
        out: dict[str, Any] = {
            "mode": state.get("mode"),
            "title_zh": clean_title_zh,
            "title_en": clean_title_en,
            "reason_zh": clean_reason_zh,
            "reason_en": clean_reason_en,
        }
        if "step" in state:
            out["step"] = state["step"]
        if "project_id" in state:
            out["project_id"] = state["project_id"]
        if "allow_same_stage_reanswer" in state or state.get("mode") == "mock_adaptive":
            out["allow_same_stage_reanswer"] = bool(state.get("allow_same_stage_reanswer", False))
        if can_converge or state.get("mode") == "mock_adaptive":
            out["can_converge"] = can_converge
        return out

    # Developer / owner retains full telemetry & _debug payload (still excludes raw prompt_directive).
    dev_out = {k: v for k, v in state.items() if k != "prompt_directive"}
    dev_out["title_zh"] = clean_title_zh
    dev_out["title_en"] = clean_title_en
    dev_out["reason_zh"] = clean_reason_zh
    dev_out["reason_en"] = clean_reason_en
    dev_out["coach_title_zh"] = clean_title_zh
    dev_out["coach_title_en"] = clean_title_en
    dev_out["coach_reason_zh"] = clean_reason_zh
    dev_out["coach_reason_en"] = clean_reason_en
    if "can_converge" in dev_out or dev_out.get("mode") == "mock_adaptive":
        dev_out["can_converge"] = can_converge
    sig_source = dev_out.get("signal_source") or (
        dev_out.get("signals", {}).get("signal_source") if isinstance(dev_out.get("signals"), Mapping) else None
    )
    if sig_source:
        dev_out["signal_source"] = sig_source
    dev_out["_debug"] = {
        "transition": dev_out.get("transition"),
        "badge_code": dev_out.get("badge_code"),
        "signal_source": sig_source or "deterministic",
        "signals": dev_out.get("signals") if isinstance(dev_out.get("signals"), Mapping) else {},
    }
    return dev_out
