"""Wave 4 E4 tests: parallel _gather_sources with isolated sessions & hybrid_rag fast-path sync."""
from __future__ import annotations

import asyncio
import time
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select

from app.models import ImportSession, JdSource, Project, Question, SearchChunk, StudyNote, StudyNoteVersion, StudySession
from app.domains.study import chat as worker
from app.ai import rag as hybrid_rag


@pytest.mark.asyncio
async def test_e4_gather_sources_runs_concurrently_with_separate_sessions(db_session, test_workspace, monkeypatch):
    from app.domains.study import project_evidence as study_project_evidence
    from app.ai.memory import long_term as memory_context

    proj = Project(
        workspace_id=test_workspace.id,
        name="E4 Proj",
        repo_url="https://example.invalid/repo.git",
        owner="e4-owner",
        repo="e4-repo",
    )
    jd = JdSource(workspace_id=test_workspace.id, title="AI Engineer JD", raw_text="FastAPI + pgvector + OTel")
    sess = StudySession(
        workspace_id=test_workspace.id,
        title="E4 Gather",
        status="active",
        context={"topic": "architecture", "skill_ids": [], "sources": []},
    )
    db_session.add_all([proj, jd, sess])
    await db_session.commit()

    seen_sessions: dict[str, int] = {}
    active = 0
    max_active = 0
    both_entered = asyncio.Event()

    async def fake_project(sub_session, ws_id, skill_ids, project_id, subject):
        nonlocal active, max_active
        assert sub_session is not db_session
        seen_sessions["project"] = id(sub_session)
        active += 1
        max_active = max(max_active, active)
        if active >= 2:
            both_entered.set()
        await asyncio.wait_for(both_entered.wait(), timeout=2.0)
        # Verify the sub_session is a working independent AsyncSession
        cnt = await sub_session.scalar(select(func.count(Project.id)).where(Project.workspace_id == ws_id))
        assert cnt == 1
        await asyncio.sleep(0.05)
        active -= 1
        return [{"kind": "project_code", "id": "p1", "label": "code", "text": "def f(): pass", "provenance": "project_code"}]

    async def fake_memory(sub_session, ws_id, *, query, project_id=None, skill_ids=()):
        nonlocal active, max_active
        assert sub_session is not db_session
        seen_sessions["memory"] = id(sub_session)
        active += 1
        max_active = max(max_active, active)
        if active >= 2:
            both_entered.set()
        await asyncio.wait_for(both_entered.wait(), timeout=2.0)
        await asyncio.sleep(0.05)
        active -= 1
        return [{"kind": "user_memory", "id": 101, "label": "Memory", "text": "Target backend", "provenance": "memory"}]

    monkeypatch.setattr(study_project_evidence, "collect_project_evidence", fake_project)
    monkeypatch.setattr(memory_context, "build_memory_context", fake_memory)

    stages: list[str] = []

    async def fake_save(stage, **kwargs):
        stages.append(stage)

    trace = {"latency": {}}
    turn = {
        "question": "帮我讲解 jd 和项目代码调用链",
        "action": "jd",
        "project_id": proj.id,
        "row": sess,
        "history": [],
        "prior": None,
        "sources": [],
        "coach": {"trace": trace},
    }
    started = time.perf_counter()
    await worker._gather_sources(db_session, turn, 10.0, fake_save)
    elapsed = time.perf_counter() - started

    # Concurrent rendezvous (both_entered Event would timeout if executed sequentially)
    assert both_entered.is_set()
    assert max_active == 2
    assert elapsed >= 0.04
    assert seen_sessions["project"] != seen_sessions["memory"]
    assert "retrieving" in stages
    kinds = [s["kind"] for s in turn["sources"]]
    assert kinds == ["project_code", "user_memory", "jd"]
    assert trace["gather_mode"] == "parallel"
    assert isinstance(trace["latency"]["gather_sources_ms"], float)


@pytest.mark.asyncio
async def test_e4_hybrid_rag_fast_path_skips_unchanged_and_invalidates_on_mutations(db_session, test_workspace):
    hybrid_rag._SYNC_FINGERPRINT_CACHE.clear()
    q = Question(
        short_code="E4Q-" + uuid4().hex[:8],
        workspace_id=test_workspace.id,
        title="Original E4 RAG Question Title",
        qtype="open",
        topic="rag",
    )
    imp = ImportSession(
        short_code="E4I-" + uuid4().hex[:8],
        workspace_id=test_workspace.id,
        meta={"interview_sets": [{"id": "s1", "title": "E4 Set 1", "questions": [{"title": "Q1"}]}]},
    )
    note_sess = StudySession(
        workspace_id=test_workspace.id,
        title="E4 Note Session",
        status="active",
        context={"topic": "rag"},
    )
    db_session.add_all([q, imp, note_sess])
    await db_session.flush()
    note = StudyNote(workspace_id=test_workspace.id, origin_session_id=note_sess.id, title="E4 Note")
    db_session.add(note)
    await db_session.flush()
    ver = StudyNoteVersion(
        note_id=note.id,
        title="E4 Note",
        body="Initial E4 note body.",
        author="assistant",
        sources=[],
        session_ids=[note_sess.id],
        coverage=[],
    )
    db_session.add(ver)
    await db_session.flush()
    note.current_version_id = ver.id
    await db_session.commit()

    first = await hybrid_rag.sync_workspace_library_chunks(db_session, test_workspace.id)
    assert first["synced"] >= 3
    assert first.get("fast_path") is None

    second = await hybrid_rag.sync_workspace_library_chunks(db_session, test_workspace.id)
    assert second["synced"] == 0 and second["deleted"] == 0 and second["fast_path"] is True

    # Mutating a Question title must immediately bust the DB fingerprint without manual cache invalidation.
    q.title = "Mutated E4 RAG Question Title"
    await db_session.commit()
    third = await hybrid_rag.sync_workspace_library_chunks(db_session, test_workspace.id)
    assert third.get("fast_path") is None and third["synced"] >= 1

    # Deleting chunks directly in SQL must also bust the fingerprint cleanly.
    await db_session.execute(
        delete(SearchChunk).where(SearchChunk.workspace_id == test_workspace.id, SearchChunk.source_kind == "library_note")
    )
    await db_session.commit()
    fourth = await hybrid_rag.sync_workspace_library_chunks(db_session, test_workspace.id)
    assert fourth.get("fast_path") is None and fourth["synced"] >= 1


def test_wave7_c10_and_e6_live_benchmark_receipts_are_non_synthetic() -> None:
    """Verify Wave 7 C10 & E6 live receipts exist with synthetic_transport=false and zero fake sleeps."""
    import ast
    import json
    from pathlib import Path

    server_root = Path(__file__).resolve().parents[1]
    repo_root = server_root.parent
    c10_script = server_root / "acceptance" / "c10_prefix_cache_live_bench.py"
    e6_script = server_root / "acceptance" / "e6_ttft_live_bench.py"
    c10_receipt_path = repo_root / "docs" / "benchmarks" / "c10-prefix-cache-live-20261207.json"
    e6_receipt_path = repo_root / "docs" / "benchmarks" / "e6-ttft-live-20261207.json"

    for script_path in (c10_script, e6_script):
        assert script_path.is_file(), f"Missing live benchmark script: {script_path}"
        tree = ast.parse(script_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in ("MockTransport", "sleep"):
                if isinstance(node.value, ast.Name) and node.value.id in ("httpx", "asyncio", "time"):
                    raise AssertionError(
                        f"Forbidden synthetic call {node.value.id}.{node.attr} in {script_path.name}"
                    )

    c10 = json.loads(c10_receipt_path.read_text(encoding="utf-8"))
    assert c10["synthetic_transport"] is False
    assert c10["synthetic_sleep_ms"] == 0
    assert c10["live_real_llm"] is True
    for model_name in ("qwen4-max", "deepseek-v4-flash"):
        msum = c10["summary"][model_name]
        assert msum["turn1_prompt_tokens_stable"] >= 2800
        assert msum["stable_warm_cached_tokens"] > 0
        assert msum["stable_warm_cache_hit_rate"] > msum["volatile_warm_cache_hit_rate"]
    pg_cache = c10["summary"]["pg16_grading_cache"]
    assert pg_cache["external_llm_calls_executed"] == 1
    assert pg_cache["pg_persisted_hit_count"] == 5
    assert pg_cache["score_drift_pct"] == 0.0
    assert pg_cache["negative_isolation_passed"] is True

    e6 = json.loads(e6_receipt_path.read_text(encoding="utf-8"))
    assert e6["synthetic_transport"] is False
    assert e6["synthetic_sleep_ms"] == 0
    assert e6["live_real_llm"] is True
    assert e6["corpus"]["child_chunks"] >= 1500
    assert e6["corpus"]["child_chunks_with_embedding_512"] >= 1500
    assert e6["corpus"]["memory_items"] >= 30
    assert e6["summary"]["candidate_wave4_wave5_parallel_readonly_gather"]["readonly_zero_db_writes_verified"] is True
    assert len(e6["paired_trials"]) == 6

