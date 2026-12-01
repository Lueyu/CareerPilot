"""Tests for KNOWN_ISSUES A4 frozen library retrieval evaluation suite."""
from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

from acceptance import library_quality as lq


def test_library_fixture_sha256_and_stratification():
    fixture = lq.read_fixture()
    assert fixture["version"] == "library-quality-v1"
    assert len(fixture["queries"]) == 72

    counts: dict[str, int] = {}
    q_keys = {q["key"] for q in fixture["corpus"]["questions"]}
    s_keys = {s["key"] for s in fixture["corpus"]["interview_sets"]}
    n_keys = {n["key"] for n in fixture["corpus"]["notes"]}
    valid_by_kind = {
        "library_question": q_keys,
        "library_interview_set": s_keys,
        "library_note": n_keys,
    }
    for case in fixture["queries"]:
        counts[case["stratum"]] = counts.get(case["stratum"], 0) + 1
        for rel in case["relevant"]:
            assert rel["key"] in valid_by_kind[rel["kind"]]
            assert rel["grade"] in (1, 2, 3)
            assert rel["span"]
    assert counts == {
        "exact_term": 20,
        "colloquial_paraphrase": 20,
        "cross_source_synthesis": 18,
        "unanswerable": 14,
    }


def test_library_fixture_rejects_tampered_sha256(tmp_path):
    tampered = tmp_path / "tampered.json"
    tampered.write_text('{"format": 1, "queries": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        lq.read_fixture(tampered)


def test_block_outbound_network_rejects_non_loopback():
    with lq.block_outbound_network():
        with pytest.raises(RuntimeError, match="Outbound network blocked"):
            socket.create_connection(("8.8.8.8", 443), timeout=1)


def test_metric_math_recall_mrr_ndcg_and_empty_precision():
    case_pos = {
        "id": "T-1",
        "stratum": "exact_term",
        "query": "q",
        "relevant": [
            {"kind": "library_question", "key": "k1", "grade": 3, "span": "HNSW"},
            {"kind": "library_note", "key": "n1", "grade": 2, "span": "RRF"},
        ],
    }
    key_map = {
        ("library_question", "1"): "noise",
        ("library_question", "2"): "k1",
        ("library_note", "3"): "n1",
    }
    sources = [
        {"kind": "library_summary", "id": 0, "text": json.dumps({"检索词": ["hnsw"]})},
        {"kind": "library_question", "id": 1, "text": "unrelated"},
        {"kind": "library_question", "id": 2, "text": "pgvector HNSW tuning"},
        {"kind": "library_note", "id": 3, "text": "Hybrid RRF k=60"},
    ]
    row = lq.score_query_result(case_pos, sources, key_map, set(), 1.5)
    assert row["recall_at"]["5"] == 1.0
    assert row["recall_at"]["12"] == 1.0
    assert row["reciprocal_rank"] == pytest.approx(0.5)
    assert row["span_hits"] == 2
    assert 0.5 < row["ndcg_at"]["5"] < 1.0

    case_neg = {"id": "T-2", "stratum": "unanswerable", "query": "missing", "relevant": []}
    neg_sources = [{"kind": "library_summary", "id": 0, "text": json.dumps({"提示": "无命中"})}]
    neg_row = lq.score_query_result(case_neg, neg_sources, key_map, set(), 0.5)
    assert neg_row["unanswerable_empty_ok"] is True
    assert neg_row["foreign_leaks"] == 0


@pytest.mark.asyncio
async def test_evaluate_library_suite_against_isolated_pg(db_session):
    fixture = lq.read_fixture()
    result = await lq.evaluate_library_suite(db_session, fixture)
    overall = result["metrics"]["overall"]
    by_stratum = result["metrics"]["by_stratum"]

    assert overall["count"] == 72
    assert overall["positives"] == 58
    assert overall["unanswerable"] == 14
    assert overall["foreign_workspace_leak_count"] == 0
    assert overall["unanswerable_empty_precision"] >= 0.85
    assert by_stratum["exact_term"]["recall_at"]["12"]["macro"] >= 0.85
    assert overall["mrr"] > 0.5


def test_committed_baseline_report_matches_frozen_fixture():
    repo_root = Path(__file__).resolve().parents[2]
    report_path = repo_root / "docs" / "benchmarks" / "library-retrieval-baseline-20261201.json"
    assert report_path.is_file(), f"Missing baseline benchmark artifact: {report_path}"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["fixture_sha256"] == lq.FIXTURE_SHA256
    assert report["candidate"]["library"]["overall"]["foreign_workspace_leak_count"] == 0
    assert report["candidate"]["library"]["overall"]["count"] == 72
    assert "baseline" in report and "delta_candidate_minus_baseline" in report
