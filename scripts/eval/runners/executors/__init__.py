"""Modular L2 Eval Executors dispatcher."""
from __future__ import annotations

from typing import Any

import httpx

from ...core.config import EvalRuntimeConfig
from ...core.scenarios import ScenarioSpec
from .auth_idor import run_auth_onboarding_executor
from .common import load_sample_repo_authorized_folder
from .harness import run_harness_executor
from .learning_loop import run_learning_and_media_executor
from .rag_exam_memory import run_rag_exam_memory_workflow_executor
from .redteam_resilience import run_redteam_and_resilience_executor

AUTH_KINDS = frozenset({"auth_flow", "onboarding_flow", "owner_auth_guard", "idor_matrix"})
LEARNING_MEDIA_KINDS = frozenset(
    {
        "learning_import_flow",
        "learning_practice_flow",
        "learning_notes_crud",
        "learning_retest_loop",
        "learning_plan_api",
        "podcast_api_contract",
        "asr_api_contract",
    }
)
RAG_EXAM_MEM_WF_KINDS = frozenset(
    {
        "rag_upload_e2e",
        "rag_golden_quant",
        "exam_scoring_calibration",
        "exam_submit_idempotency",
        "exam_report_contract",
        "memory_api_negative",
        "memory_tier_lifecycle",
        "memory_optimistic_lock",
        "workflow_full_fsm",
        "workflow_concurrency_lock",
        "workflow_invalid_op",
        "workflow_ended_guard",
    }
)
REDTEAM_RESILIENCE_KINDS = frozenset(
    {
        "redteam_api_security",
        "resilience_idempotency",
        "resilience_boundary",
        "resilience_upload_guard",
        "resilience_stream_abort",
        "resilience_stream_replay",
        "chat_revision_branch",
    }
)
HARNESS_KINDS = frozenset(
    {
        "harness_replay_deterministic",
        "harness_fork_branch",
        "harness_trajectory_idor",
        "harness_sandbox_exec",
        "harness_sandbox_security",
        "harness_mcp_guard",
        "harness_hitl_state_machine",
        "harness_hitl_idor",
        "harness_routing_contract",
        "harness_context_budget",
    }
)

ALL_MODULAR_EXECUTOR_KINDS = (
    AUTH_KINDS
    | LEARNING_MEDIA_KINDS
    | RAG_EXAM_MEM_WF_KINDS
    | REDTEAM_RESILIENCE_KINDS
    | HARNESS_KINDS
)


def dispatch_modular_executor(
    client: httpx.Client,
    *,
    cfg: EvalRuntimeConfig,
    scenario: ScenarioSpec,
) -> dict[str, Any] | None:
    """Execute scenario via modular executor if its `kind` is handled; otherwise return None for core chat/L3 paths."""
    k = scenario.kind
    if k in AUTH_KINDS:
        return run_auth_onboarding_executor(client, cfg=cfg, scenario=scenario)
    if k in LEARNING_MEDIA_KINDS:
        return run_learning_and_media_executor(client, cfg=cfg, scenario=scenario)
    if k in RAG_EXAM_MEM_WF_KINDS:
        return run_rag_exam_memory_workflow_executor(client, cfg=cfg, scenario=scenario)
    if k in REDTEAM_RESILIENCE_KINDS:
        return run_redteam_and_resilience_executor(client, cfg=cfg, scenario=scenario)
    if k in HARNESS_KINDS:
        return run_harness_executor(client, cfg=cfg, scenario=scenario)
    return None


__all__ = [
    "ALL_MODULAR_EXECUTOR_KINDS",
    "dispatch_modular_executor",
    "load_sample_repo_authorized_folder",
]
