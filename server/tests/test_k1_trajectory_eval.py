"""Wave 3 K1 Tests: 20-Task Multi-Step Agent Trajectory Evaluation, Fail-Closed SHA-256 & Anti-Tautology."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from acceptance.trajectory_eval import (
    DATASET_PATH,
    EXPECTED_DATASET_SHA256,
    load_trajectory_dataset,
    run_k1_trajectory_evaluation,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_REPORT_PATH = REPO_ROOT / "docs" / "benchmarks" / "agent-trajectory-k1-20261202.json"


def test_k1_frozen_20_task_dataset_sha256_and_all_3_hitl_tools_covered():
    dataset, sha256 = load_trajectory_dataset(DATASET_PATH)
    assert sha256 == EXPECTED_DATASET_SHA256
    tasks = dataset["tasks"]
    assert len(tasks) == 20
    assert [t["task_id"] for t in tasks] == [f"T{i:02d}" for i in range(1, 21)]

    # Fail-closed tamper check
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_trajectory_dataset(DATASET_PATH, expected_sha256="0" * 64)

    # All 3 Tier-1 HITL tools covered in required_tools
    all_req = {tool for t in tasks for tool in t["required_tools"]}
    assert {
        "propose_study_note",
        "propose_memory_candidate",
        "propose_practice_question",
    }.issubset(all_req)


@pytest.mark.asyncio
async def test_k1_trajectory_eval_end_to_end_anti_tautology_and_benchmark_alignment(db_session):
    report = await run_k1_trajectory_evaluation(db_session, mode="selftest")

    # 1. Governance hard gates across all 4 domain tables (`StudyNote`, `StudyNoteVersion`, `MemoryItem`, `Question`)
    gov = report["governance_verification"]
    assert gov["zero_unapproved_writes_verified"] is True
    assert gov["unapproved_domain_writes"] == 0
    assert gov["pending_hitl_invocations_recorded"] == 3

    # 2. Wave 3 policy vs Naive baseline vs Degraded schema ablation (proving zero tautology!)
    wave3 = report["policies"]["bounded_react_hitl_v2"]
    baseline = report["policies"]["naive_uncalibrated_planner"]
    degraded = report["policies"]["schema_degraded_ablation"]

    assert wave3["task_completion_rate"] == 1.0
    assert wave3["self_healing_rate"] == 1.0
    assert wave3["guardrail_block_rate"] == 1.0
    assert wave3["tool_selection_micro_f1"] >= 0.95
    assert wave3["tool_selection_macro_f1"] >= 0.95

    assert baseline["task_completion_rate"] <= 0.35
    assert baseline["self_healing_rate"] == 0.0
    assert baseline["guardrail_block_rate"] < 1.0

    # Degrading tool schemas & system prompt causes measurable completion drop!
    assert degraded["task_completion_rate"] < wave3["task_completion_rate"] - 0.25

    # 3. Verify committed benchmark artifact matches live dataset SHA-256 and metrics
    assert BENCHMARK_REPORT_PATH.is_file(), f"Missing K1 benchmark report at {BENCHMARK_REPORT_PATH}"
    frozen = json.loads(BENCHMARK_REPORT_PATH.read_text(encoding="utf-8"))
    assert frozen["mode"] == "selftest"
    assert frozen["dataset_sha256"] == report["dataset_sha256"]
    assert frozen["policies"]["bounded_react_hitl_v2"]["task_completion_rate"] == wave3["task_completion_rate"]
    assert frozen["policies"]["bounded_react_hitl_v2"]["tool_selection_macro_f1"] == wave3["tool_selection_macro_f1"]
