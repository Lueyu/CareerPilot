"""TDD tests for local codekit.autopilot device.sqlite checkpoint store."""
from __future__ import annotations

from pathlib import Path


def test_checkpoint_store_roundtrip_resume_and_delete(tmp_path: Path) -> None:
    from codekit.autopilot.checkpoint import AutopilotCheckpointStore

    db_path = tmp_path / "device.sqlite"
    store = AutopilotCheckpointStore(db_path)
    run_id = store.start_run(
        repo_key="github:demo/repo",
        target_sha="a" * 40,
        context={"project": {"name": "repo"}, "generation_language": "zh-CN"},
    )
    assert run_id

    store.save_step(
        run_id=run_id,
        step_key="resolve",
        stage="resolve",
        status="SUCCEEDED",
        artifact={"target_sha": "a" * 40, "branch": "main"},
        usage={"model_calls": 0},
    )
    store.save_step(
        run_id=run_id,
        step_key="plan:1",
        stage="plan_modules",
        status="FAILED",
        error_category="REQUEST_TIMEOUT",
        error_message="network timeout",
    )

    # Re-open from disk to prove WAL persistence & crash recovery
    reopened = AutopilotCheckpointStore(db_path)
    loaded = reopened.load_run(run_id)
    assert loaded is not None
    assert loaded["status"] == "RUNNING"
    artifacts = reopened.load_artifacts(run_id)
    assert artifacts["resolve"]["target_sha"] == "a" * 40
    assert "plan:1" not in artifacts

    reopened.save_step(
        run_id=run_id,
        step_key="plan:1",
        stage="plan_modules",
        status="SUCCEEDED",
        artifact={"modules": [{"key": "m1", "name": "core", "purpose": "core", "paths": ["app.py"]}]},
    )
    reopened.complete_run(run_id, status="SUCCEEDED")
    assert reopened.load_run(run_id)["status"] == "SUCCEEDED"
    assert "plan:1" in reopened.load_artifacts(run_id)

    deleted = reopened.delete_repo_checkpoints("github:demo/repo")
    assert deleted >= 1
    assert reopened.load_run(run_id) is None
