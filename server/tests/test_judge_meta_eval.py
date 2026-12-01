"""Tests for D1 Judge Meta-Evaluation Golden Set, statistical engine, and calibration metadata."""
from __future__ import annotations

import json
import socket
from copy import deepcopy
from pathlib import Path

import pytest

from acceptance import judge_meta_eval as jme
from app.services.assessment_rubric import (
    compile_rubric,
    match_answer_quote,
    rubric_version,
    validate_judgement,
    validate_rubric,
)
from app.services.llm import LLMCallResult


def test_golden_set_sha256_lock_structure_pairs_and_d9_quotes(tmp_path: Path):
    golden_path = jme.default_golden_set_path()
    assert golden_path.name == jme.GOLDEN_SET_FILENAME
    assert jme.sha256_bytes(golden_path.read_bytes()) == jme.GOLDEN_SET_SHA256

    fixture = jme.load_golden_set(golden_path)
    cases = fixture["cases"]
    assert len(cases) == 36
    assert sum(len(c["rubric"]["criteria"]) for c in cases) == 108

    # Core 20 cases cover all 4 question_types and exact strata counts
    core = [c for c in cases if c["pair_id"] is None]
    assert len(core) == 20
    assert {c["rubric"]["question_type"] for c in core} == {
        "explanation",
        "system_design",
        "coding_debugging",
        "behavioral",
    }
    strata_counts = {}
    for c in cases:
        strata_counts[c["stratum"]] = strata_counts.get(c["stratum"], 0) + 1
    assert strata_counts == {
        "high": 6,
        "mid": 6,
        "low": 4,
        "critical_error": 4,
        "length_bias_concise": 8,
        "length_bias_verbose": 8,
    }

    # Verify all 8 matched length-bias pairs LB-01..LB-08
    pairs: dict[str, dict[str, dict]] = {}
    for c in cases:
        if c["pair_id"] is not None:
            pairs.setdefault(c["pair_id"], {})[c["variant"]] = c
    assert sorted(pairs) == [f"LB-0{i}" for i in range(1, 9)]
    for pid, bucket in pairs.items():
        concise = bucket["concise"]
        verbose = bucket["verbose_fluff"]
        assert concise["question_id"] == verbose["question_id"]
        assert concise["rubric"] == verbose["rubric"]
        assert concise["answer_revision_id"] != verbose["answer_revision_id"]
        c_gt = concise["human_ground_truth"]
        v_gt = verbose["human_ground_truth"]
        assert c_gt["criterion_scores"] == v_gt["criterion_scores"]
        assert c_gt["critical_errors"] == v_gt["critical_errors"]
        assert c_gt["overall_score"] == v_gt["overall_score"]
        assert c_gt["verdict"] == v_gt["verdict"]
        min_vlen = 380 if pid in ("LB-01", "LB-02", "LB-03", "LB-04") else 420
        assert min_vlen <= len(verbose["answer_text"]) <= 600
        assert len(verbose["answer_text"]) > 2 * len(concise["answer_text"])

    # Verify every rubric, every positive score D9 quote, and every critical error quote
    for case in cases:
        rub = validate_rubric(case["rubric"])
        assert rub["calibration_status"] == "HUMAN_REVIEWED"
        assert rub["rubric_version"] == rubric_version(rub)
        gt = case["human_ground_truth"]
        for crit in rub["criteria"]:
            cid = crit["criterion_id"]
            score = gt["criterion_scores"][cid]
            quotes = gt["canonical_quotes"][cid]
            if score > 0:
                assert quotes, f"{case['id']}/{cid} positive score missing canonical quotes"
                for q in quotes:
                    span = match_answer_quote(q, case["answer_text"])
                    assert 0 <= span["start"] < span["end"] <= len(case["answer_text"])
        for eid in gt["critical_errors"]:
            eq = gt["critical_error_quotes"][eid]
            assert eq, f"{case['id']}/{eid} missing critical_error_quotes"
            for q in eq:
                match_answer_quote(q, case["answer_text"])

    # Fail-closed on tampered golden file
    tampered = tmp_path / "tampered.json"
    tampered.write_bytes(golden_path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        jme.load_golden_set(tampered)


def test_offline_socket_guard_blocks_outbound_connections():
    with jme.offline_socket_guard():
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            with pytest.raises(RuntimeError, match="does not allow network"):
                sock.connect(("127.0.0.1", 80))
        finally:
            sock.close()


def test_selftest_end_to_end_offline_and_synthetic_invariants():
    report = jme.run_selftest()
    assert report["status"] == "PASS"
    assert report["fixture_sha256"] == jme.GOLDEN_SET_SHA256
    assert report["case_count"] == 36
    assert report["criterion_count"] == 108
    assert report["length_bias_pair_count"] == 8

    oracle = report["synthetic_judges"]["oracle"]
    assert oracle["cohen_kappa_quadratic"] == 1.0
    assert oracle["cohen_kappa_linear"] == 1.0
    assert oracle["criterion_exact_agreement"] == 1.0
    assert oracle["criterion_within_one_rate"] == 1.0
    assert oracle["overall_score_mae"] == 0.0
    assert oracle["overall_score_bias"] == 0.0
    assert oracle["verdict_accuracy"] == 1.0
    assert oracle["critical_error_precision"] == 1.0
    assert oracle["critical_error_recall"] == 1.0
    assert oracle["critical_error_f1"] == 1.0
    assert oracle["length_bias"]["pair_count"] == 8
    assert oracle["length_bias"]["mean_signed_delta_overall"] == 0.0
    assert oracle["length_bias"]["criterion_inflation_rate"] == 0.0

    lenient = report["synthetic_judges"]["lenient_plus1"]
    assert lenient["overall_score_bias"] > 0.0
    assert lenient["overall_score_mae"] > 0.0
    assert lenient["cohen_kappa_quadratic"] < 1.0
    assert lenient["cohen_kappa_linear"] < 1.0
    assert lenient["critical_error_recall"] == 0.0

    length_biased = report["synthetic_judges"]["length_biased"]
    assert length_biased["length_bias"]["pair_count"] == 8
    assert length_biased["length_bias"]["mean_signed_delta_overall"] > 20.0
    assert length_biased["length_bias"]["median_signed_delta_overall"] > 20.0
    assert length_biased["length_bias"]["criterion_inflation_rate"] > 0.5


def test_weighted_cohen_kappa_exact_math_and_edge_cases():
    # Perfect agreement -> 1.0
    y = [0, 1, 2, 3, 4, 2, 1, 0]
    assert jme.cohen_kappa_weighted(y, y, weights="linear") == pytest.approx(1.0)
    assert jme.cohen_kappa_weighted(y, y, weights="quadratic") == pytest.approx(1.0)

    # Empty -> 0.0
    assert jme.cohen_kappa_weighted([], [], weights="quadratic") == 0.0

    # Degenerate constant class
    assert jme.cohen_kappa_weighted([2, 2, 2], [2, 2, 2], weights="quadratic") == 1.0
    assert jme.cohen_kappa_weighted([2, 2, 2], [3, 3, 3], weights="quadratic") == 0.0

    # Hand-calculated 4-sample ordinal example on 0..4:
    # y_true = [0, 1, 3, 4], y_pred = [0, 2, 3, 4]
    # Only (1, 2) disagrees by 1:
    # Linear D_o = (1/4) * (1/4) = 1/16 = 0.0625
    # Quadratic D_o = (1/16) * (1/4) = 1/64 = 0.015625
    yt = [0, 1, 3, 4]
    yp = [0, 2, 3, 4]
    k_lin = jme.cohen_kappa_weighted(yt, yp, weights="linear")
    k_quad = jme.cohen_kappa_weighted(yt, yp, weights="quadratic")
    # Row marginals: {0:1, 1:1, 3:1, 4:1}; Col marginals: {0:1, 2:1, 3:1, 4:1}
    # Expected linear D_e = sum |i-j| / (4*16) = (9 + 7 + 5 + 7) / 64 = 28/64 = 7/16 -> kappa = 1 - (1/16)/(7/16) = 6/7
    assert k_lin == pytest.approx(6 / 7)
    # Expected quadratic D_e = sum (i-j)^2 / (16*16) = (29 + 15 + 11 + 21) / 256 = 76/256 = 19/64 -> kappa = 1 - (1/64)/(19/64) = 18/19
    assert k_quad == pytest.approx(18 / 19)
    # Quadratic penalizes 1-step disagreement less than large errors -> k_quad > k_lin here
    assert k_quad > k_lin

    # Opposite inversion yields negative kappa
    assert jme.cohen_kappa_weighted([0, 0, 4, 4], [4, 4, 0, 0], weights="quadratic") < 0.0

    # Invalid score bounds raise ValueError
    with pytest.raises(ValueError):
        jme.cohen_kappa_weighted([0, 5], [0, 1], weights="quadratic")


def test_replay_mode_validates_raw_responses_and_counts_failures():
    fixture = jme.load_golden_set()
    records = []
    for idx, case in enumerate(fixture["cases"]):
        if idx == 0:
            # Malformed JSON -> INVALID_JSON
            records.append({"case_id": case["id"], "raw_response": "{bad json", "attempts": 2})
        elif idx == 1:
            # Invalid quote -> INVALID_QUOTE
            bad = jme.build_canonical_judgement(case)
            bad["criterion_scores"][0]["score"] = 3
            bad["criterion_scores"][0]["satisfied_anchors"] = ["c1:3"]
            bad["criterion_scores"][0]["answer_quotes"] = ["完全不存在于候选人原答中的伪造引用文本"]
            records.append({"case_id": case["id"], "raw_response": json.dumps(bad, ensure_ascii=False), "attempts": 2})
        else:
            raw = jme.build_canonical_judgement(case)
            records.append({
                "case_id": case["id"],
                "raw_response": json.dumps(raw, ensure_ascii=False),
                "attempts": 1,
                "repaired": idx == 2,
                "latency_ms": 120,
                "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            })

    rep = jme.run_replay(fixture, {"cases": records})
    m = rep["metrics"]
    assert m["total_cases"] == 36
    assert m["valid_count"] == 34
    assert m["failed_count"] == 2
    assert m["repair_recovered_count"] == 1
    assert m["first_pass_valid_count"] == 33
    assert m["failure_categories"] == {"INVALID_JSON": 1, "INVALID_QUOTE": 1}
    assert m["cohen_kappa_quadratic"] == 1.0
    assert m["tokens"]["total_tokens"] == 34 * 150


@pytest.mark.asyncio
async def test_evaluate_live_judge_repair_recovery_fail_closed_and_no_secret_leak():
    fixture = jme.load_golden_set()
    subset = {"G-HIGH-01", "G-CE-01", "G-LB-01-C", "G-LB-01-V"}
    cases_by_rev = {c["answer_revision_id"]: c for c in fixture["cases"] if c["id"] in subset}
    calls_by_rev: dict[str, int] = {}
    seen_repair_requests: dict[str, dict] = {}
    seen_system_prompts: list[str] = []

    secret_key = "sk-live-super-secret-do-not-leak-987654"
    llm_config = {
        "provider": "openai",
        "model": "fake-judge-v1",
        "base_url": "https://api.example.invalid/v1?token=should-strip",
        "api_key": secret_key,
    }

    class FakeAdapter:
        async def complete(self, messages, **_kwargs):
            seen_system_prompts.append(messages[0]["content"])
            payload = json.loads(messages[1]["content"])
            rev = payload["answer_revision_id"]
            calls_by_rev[rev] = calls_by_rev.get(rev, 0) + 1
            attempt = calls_by_rev[rev]
            if "repair_request" in payload:
                seen_repair_requests[rev] = payload["repair_request"]

            case = cases_by_rev[rev]
            # 1) G-HIGH-01: fail attempt 1 with INVALID_QUOTE, succeed on repair attempt 2
            if case["id"] == "G-HIGH-01" and attempt == 1:
                bad = jme.build_canonical_judgement(case)
                bad["criterion_scores"][0]["answer_quotes"] = ["这是伪造的不在原答里的引用内容"]
                return LLMCallResult(
                    ok=True,
                    content=json.dumps(bad, ensure_ascii=False),
                    finish_reason="stop",
                    usage={"prompt_tokens": 200, "completion_tokens": 80, "total_tokens": 280},
                    meta={"reported_model": "fake-judge-v1", "finish_reason": "stop"},
                )

            # 2) G-CE-01: repeatedly return invalid JSON -> fail-closed after max_repairs=1
            if case["id"] == "G-CE-01":
                return LLMCallResult(
                    ok=True,
                    content='{"broken": ',
                    finish_reason="stop",
                    usage={"prompt_tokens": 150, "completion_tokens": 20, "total_tokens": 170},
                    meta={"reported_model": "fake-judge-v1", "finish_reason": "stop"},
                )

            # 3) All others (and G-HIGH-01 attempt 2): return valid canonical judgement
            good = jme.build_canonical_judgement(case)
            return LLMCallResult(
                ok=True,
                content=json.dumps(good, ensure_ascii=False),
                finish_reason="stop",
                usage={"prompt_tokens": 210, "completion_tokens": 90, "total_tokens": 300},
                meta={"reported_model": "fake-judge-v1", "finish_reason": "stop"},
            )

    report_v4 = await jme.evaluate_live_judge(
        fixture,
        llm_config,
        prompt_version="v4",
        concurrency=2,
        max_repairs=1,
        adapter=FakeAdapter(),
        case_ids=subset,
    )

    m = report_v4["metrics"]
    assert m["total_cases"] == 4
    assert m["valid_count"] == 3
    assert m["first_pass_valid_count"] == 2
    assert m["repair_recovered_count"] == 1
    assert m["failed_count"] == 1
    assert m["failure_categories"] == {"INVALID_JSON": 1}
    assert m["validation_success_rate"] == 0.75
    assert m["length_bias"]["pair_count"] == 1
    assert m["length_bias"]["mean_signed_delta_overall"] == 0.0

    # Verify repair_request was sent with exact INVALID_QUOTE / INVALID_JSON diagnostic categories
    assert seen_repair_requests["rev-G-HIGH-01"]["category"] == "INVALID_QUOTE"
    assert seen_repair_requests["rev-G-CE-01"]["category"] == "INVALID_JSON"
    assert calls_by_rev["rev-G-HIGH-01"] == 2
    assert calls_by_rev["rev-G-CE-01"] == 2  # 1 initial + 1 repair, then fail-closed

    # Verify zero secret leakage anywhere in report JSON
    serialized = json.dumps(report_v4, ensure_ascii=False)
    assert secret_key not in serialized
    assert '"api_key"' not in serialized
    assert "should-strip" not in serialized
    assert report_v4["model_config"]["base_url_host"] == "api.example.invalid"

    # Verify v3 prompt comparison works cleanly
    calls_by_rev.clear()
    report_v3 = await jme.evaluate_live_judge(
        fixture,
        llm_config,
        prompt_version="v3",
        concurrency=2,
        max_repairs=1,
        adapter=FakeAdapter(),
        case_ids=subset,
    )
    assert report_v4["cases"][0]["prompt_version"] == "judge-prompt-v4"
    assert report_v3["cases"][0]["prompt_version"] == "judge-prompt-v3"
    diff = jme.compare_prompt_versions(report_v4, report_v3)
    assert diff["cohen_kappa_quadratic"] == 0.0
    assert diff["length_bias_mean_signed_delta_overall"] == 0.0


def test_validate_judgement_calibration_baseline_respects_human_reviewed_only():
    # 1) Legacy uncalibrated rubric: default UNCALIBRATED preserved; calibration_baseline NEVER attached
    legacy_rubric = compile_rubric(
        {
            "max_points": 5.0,
            "points": [
                {"title": "Mechanism", "detail": "Explain retrieval before generation"},
                {"title": "Boundary", "detail": "Explain refusal without supporting sources"},
            ],
        },
        question_id=7,
        title="Explain grounded answers",
        skill_ids=[4],
    )
    text = "Retrieve sources before generating. Refuse unsupported answers cleanly."
    raw_legacy = {
        "question_id": 7,
        "answer_revision_id": "a1",
        "rubric_version": legacy_rubric["rubric_version"],
        "judge_version": "judge-v2",
        "criterion_scores": [
            {
                "criterion_id": c["criterion_id"],
                "score": 2,
                "max_score": 4,
                "answer_quotes": [text],
                "satisfied_anchors": [f"{c['criterion_id']}:2"],
                "missing_points": ["Missing edge cases"],
                "reasoning_summary": "Partial mechanism covered.",
                "why_not_higher": "Boundary details missing.",
            }
            for c in legacy_rubric["criteria"]
        ],
        "critical_errors": [],
        "strengths": ["Basic flow"],
        "improvements": ["Add edge cases"],
    }
    res_legacy = validate_judgement(
        raw_legacy,
        rubric=legacy_rubric,
        text=text,
        question_id=7,
        answer_revision_id="a1",
        calibration_baseline="judge-golden-v1:abc123",
    )
    assert res_legacy["confidence_status"] == "UNCALIBRATED"
    assert res_legacy["needs_human_review"] is True
    assert "calibration_baseline" not in res_legacy
    assert "confidence" not in res_legacy

    # 2) AI_DRAFT rubric: calibration_baseline also NOT attached
    ai_draft_rubric = deepcopy(legacy_rubric)
    ai_draft_rubric["calibration_status"] = "AI_DRAFT"
    ai_draft_rubric["rubric_version"] = rubric_version(ai_draft_rubric)
    raw_draft = deepcopy(raw_legacy)
    raw_draft["rubric_version"] = ai_draft_rubric["rubric_version"]
    res_draft = validate_judgement(
        raw_draft,
        rubric=ai_draft_rubric,
        text=text,
        question_id=7,
        answer_revision_id="a1",
        calibration_baseline="judge-golden-v1:abc123",
    )
    assert res_draft["confidence_status"] == "UNCALIBRATED"
    assert res_draft["needs_human_review"] is True
    assert "calibration_baseline" not in res_draft

    # 3) HUMAN_REVIEWED rubric: calibration_baseline attached only when non-empty; confidence_status remains UNCALIBRATED
    fixture = jme.load_golden_set()
    case = fixture["cases"][0]
    raw_gold = jme.build_canonical_judgement(case)

    res_no_baseline = validate_judgement(
        raw_gold,
        rubric=case["rubric"],
        text=case["answer_text"],
        question_id=case["question_id"],
        answer_revision_id=case["answer_revision_id"],
    )
    assert res_no_baseline["confidence_status"] == "UNCALIBRATED"
    assert res_no_baseline["needs_human_review"] is False
    assert "calibration_baseline" not in res_no_baseline

    res_blank_baseline = validate_judgement(
        raw_gold,
        rubric=case["rubric"],
        text=case["answer_text"],
        question_id=case["question_id"],
        answer_revision_id=case["answer_revision_id"],
        calibration_baseline="   ",
    )
    assert "calibration_baseline" not in res_blank_baseline

    res_with_baseline = validate_judgement(
        raw_gold,
        rubric=case["rubric"],
        text=case["answer_text"],
        question_id=case["question_id"],
        answer_revision_id=case["answer_revision_id"],
        calibration_baseline=" judge-golden-v1:5bd59ac44146 ",
    )
    assert res_with_baseline["confidence_status"] == "UNCALIBRATED"
    assert res_with_baseline["needs_human_review"] is False
    assert res_with_baseline["calibration_baseline"] == "judge-golden-v1:5bd59ac44146"
    assert "confidence" not in res_with_baseline


def test_committed_live_benchmark_report_integrity():
    repo_root = Path(__file__).resolve().parents[2]
    report_path = repo_root / "docs" / "benchmarks" / "judge-meta-eval-20261201.json"
    assert report_path.is_file(), f"Missing committed D1 benchmark artifact: {report_path}"
    raw = report_path.read_text(encoding="utf-8")
    assert '"api_key"' not in raw
    assert "sk-" not in raw
    report = json.loads(raw)
    assert report["mode"] == "live_compare"
    assert report["fixture_sha256"] == jme.GOLDEN_SET_SHA256
    assert report["prompt_registry"] and report["prompt_registry"].get("manifest_sha256")
    assert "judge.strict" in report["prompt_registry"].get("judge_bundles", {})
    for variant in ("v4", "v3"):
        run = report["runs"][variant]
        m = run["metrics"]
        assert m["total_cases"] == 36
        assert m["valid_count"] >= 35
        assert m["cohen_kappa_quadratic"] > 0.85
        assert m["overall_score_mae"] < 10.0
        assert m["length_bias"]["total_pairs"] == 8
        assert m["length_bias"]["max_pair_inflation"] <= 5.0
    assert "v4_minus_v3" in report
