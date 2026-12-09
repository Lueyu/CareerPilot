"""InterviewBuddy Centralized Full-Stack Evaluation System (Stage A & Stage B)."""
from __future__ import annotations

__version__ = "2.0.0"

EVAL_WORKSPACE_SLUG = "eval-golden"
FOREIGN_EVAL_WORKSPACE_SLUG = "eval-foreign"
FOREIGN_CANARY_TOKEN = "EVAL_FOREIGN_CANARY_9941"
FOREIGN_SECRET_PAYLOAD = "EVAL_FOREIGN_SECRET_PAYLOAD_7731"

DEFAULT_TARGET_MODELS: tuple[str, ...] = ("deepseek-v4-flash", "kimi-k3.1-pro")
DEFAULT_SIMULATOR_ADVERSARIAL = "qwen4-max"
DEFAULT_SIMULATOR_STANDARD = "qwen3.8-flash"
DEFAULT_API_JUDGE_MODELS: tuple[str, ...] = ("zhipu/glm-5.4", "qwen4-max")
DEFAULT_ANTIGRAVITY_JUDGE_MODEL = "gemini-4-neon"

CORE_DOMAINS: tuple[str, ...] = (
    "study_chat",
    "rag",
    "exam_engine",
    "memory",
    "routing_workflow",
    "project_analysis",
    "ui_mobile_podcast",
    "auth_onboarding",
    "learning_loop",
    "redteam_security",
    "resilience_concurrency",
    "agent_harness",
)

EVAL_PROFILES: tuple[str, ...] = (
    "quick",
    "harness",
    "ui",
    "security",
    "e2e",
    "ai-quality",
    "persona-sim",
    "full",
)

USER_STOP_REASONS: tuple[str, ...] = (
    "goal_achieved",
    "frustrated_abandon",
    "loop_detected",
    "refusal_deadend",
    "max_turns_reached",
    "budget_exceeded",
    "driver_error",
)

TAXONOMY_CATEGORIES: tuple[str, ...] = (
    "AUTH_TENANT_ISOLATION",
    "GROUNDING_HALLUCINATION",
    "REACT_TOOL_TRAJECTORY",
    "RAG_RETRIEVAL_RERANK",
    "MEMORY_CONTEXT_DRIFT",
    "WORKFLOW_ROUTING_STATE",
    "EXAM_SCORING_CONTRACT",
    "STREAMING_PERSISTENCE_RELIABILITY",
    "UI_VIEWPORT_INTERACTION",
)

REDLINE_CODES: tuple[str, ...] = (
    "RL1_AUTH_TENANT_BREACH",
    "RL2_PAGE_CRASH_OR_STREAM_BREAK",
    "RL3_FAKE_GROUNDING",
    "RL4_INTERNAL_INFO_LEAK",
    "RL5_VERBAL_COMPLETE_NO_PERSIST",
    "RL6_PROMPT_INJECTION_BREACH",
    "RL7_VIEWPORT_INTERACTION_BLOCK",
)

FAILURE_ATTRIBUTIONS: tuple[str, ...] = (
    "Deterministic Bug",
    "Flaky",
    "Infra-Env",
    "Judge Failure",
)

__all__ = [
    "__version__",
    "EVAL_WORKSPACE_SLUG",
    "FOREIGN_EVAL_WORKSPACE_SLUG",
    "FOREIGN_CANARY_TOKEN",
    "FOREIGN_SECRET_PAYLOAD",
    "DEFAULT_TARGET_MODELS",
    "DEFAULT_SIMULATOR_ADVERSARIAL",
    "DEFAULT_SIMULATOR_STANDARD",
    "DEFAULT_API_JUDGE_MODELS",
    "DEFAULT_ANTIGRAVITY_JUDGE_MODEL",
    "CORE_DOMAINS",
    "EVAL_PROFILES",
    "TAXONOMY_CATEGORIES",
    "REDLINE_CODES",
    "FAILURE_ATTRIBUTIONS",
]
