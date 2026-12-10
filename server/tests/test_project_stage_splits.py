"""Server-side run_compatibility guard against missing source-split merge artifacts."""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.domains.project.run_compatibility import assert_compatible
from app.domains.project.sources import _ensure_codekit

_ensure_codekit()
from codekit import autopilot as api  # noqa: E402
from codekit.autopilot import stage_splits  # noqa: E402
from codekit.autopilot.stage_splits import row_fingerprint as split_fingerprint  # noqa: E402


def test_missing_merge_prevents_module_or_final_report_publication():
    sha = "a" * 40
    source = {
        "source_id": "s1",
        "path": "src/a.py",
        "source_revision": sha,
        "content": "def a():\n    return 1\n",
        "blob_oid": "1" * 40,
        "content_sha256": "c" * 64,
    }
    chunk1 = {"source_id": "s1", "source_version": sha, "path": "src/a.py", "start_line": 1, "end_line": 1}
    chunk2 = {"source_id": "s1", "source_version": sha, "path": "src/a.py", "start_line": 2, "end_line": 2}
    ref1 = {"source_id": "s1", "path": "src/a.py", "start_line": 1, "end_line": 1}
    ref2 = {"source_id": "s1", "path": "src/a.py", "start_line": 2, "end_line": 2}
    ctx = {
        "run_id": 7,
        "workspace_id": 1,
        "project_id": 2,
        "target_sha": sha,
        "model_config_fingerprint": "model-fixture",
        "pipeline_version": api.PIPELINE_VERSION,
        "prompt_bundle_version": api.PROMPT_BUNDLE_VERSION,
        "project": {"id": 2},
    }
    provenance = api._provenance(ctx)
    read_key = api._read_key("src/a.py")
    artifacts = {
        "resolve": {"target_sha": sha, "provenance": provenance},
        "manifest": {
            "entries": [{"path": "src/a.py", "included": True, "blob_oid": "1" * 40}],
            "complete": True,
            "provenance": provenance,
        },
        read_key: {"source": source, "chunks": [chunk1, chunk2], "provenance": provenance},
        "plan:1": {
            "modules": [{"key": "m1", "name": "core", "purpose": "core", "paths": ["src/a.py"]}],
            "provenance": provenance,
        },
    }
    payload = {
        "module": {"key": "m1", "name": "core", "purpose": "core", "paths": ["src/a.py"]},
        "sources": [ref1, ref2],
        "analysis_key": "analyze:m1:0:0",
    }
    parent = {
        "id": 22,
        "run_id": 7,
        "workspace_id": 1,
        "project_id": 2,
        "step_key": "analyze:m1:0:0",
        "stage": "analyze_module",
        "module_key": "m1",
        "status": "BLOCKED",
        "input_json": deepcopy(payload),
        "requires": ["plan:1", "manifest", read_key],
        "attempt_count": 1,
        "retry_count": 1,
        "attempts": [{"outcome": "OUTPUT_TRUNCATED"}],
        "uses_model": True,
        "input_hash": split_fingerprint(
            {
                "payload": payload,
                "model": ctx["model_config_fingerprint"],
                "pipeline": ctx["pipeline_version"],
                "prompt": ctx["prompt_bundle_version"],
                "target": sha,
            }
        ),
    }
    plan = stage_splits.create_plan(ctx, parent, [[ref1], [ref2]], artifacts=artifacts)
    run = SimpleNamespace(**ctx, result_meta={"source_splits": [plan]})
    with pytest.raises(api.StageError) as caught:
        assert_compatible(run, {**artifacts, "module:m1": {"provenance": provenance}})
    assert caught.value.category == "CONFIG_CHANGED"
