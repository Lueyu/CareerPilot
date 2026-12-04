"""AI 评估引擎底座：冻结 Rubric 校验与原文引用核验（D9）、开放题 Judge 与 Shadow 评估指标（D5）。"""
from app.ai.eval import rubric_contract, rubric_judge, shadow_metrics
from app.ai.eval.rubric_contract import (
    JUDGE_VERSION,
    AssessmentJudgeError,
    Judgement,
    validate_judgement,
    validate_rubric,
)
from app.ai.eval.rubric_judge import (
    JUDGE_PROMPT_VERSION,
    JUDGE_SYSTEM,
    LEGACY_JUDGE_PROMPT_VERSION,
    STRICT_JUDGE_SYSTEM,
    judge_frozen_answer,
    judge_open_answer,
    register_grading_cache_hooks,
)
from app.ai.eval.shadow_metrics import MAX_STORED_SHADOW_REVIEWS, summarize_shadow_deltas

__all__ = [
    "AssessmentJudgeError",
    "JUDGE_PROMPT_VERSION",
    "JUDGE_SYSTEM",
    "JUDGE_VERSION",
    "Judgement",
    "LEGACY_JUDGE_PROMPT_VERSION",
    "MAX_STORED_SHADOW_REVIEWS",
    "STRICT_JUDGE_SYSTEM",
    "judge_frozen_answer",
    "judge_open_answer",
    "register_grading_cache_hooks",
    "rubric_contract",
    "rubric_judge",
    "shadow_metrics",
    "summarize_shadow_deltas",
    "validate_judgement",
    "validate_rubric"
]
