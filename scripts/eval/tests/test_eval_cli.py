"""Black-box acceptance & regression tests for Stage A/B/C Eval CLI (`scripts/eval/`)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.eval import (
    CORE_DOMAINS,
    FAILURE_ATTRIBUTIONS,
    FOREIGN_CANARY_TOKEN,
    REDLINE_CODES,
    TAXONOMY_CATEGORIES,
)
from scripts.eval.assertions import evaluate_class_a
from scripts.eval.budget import (
    FULL_BUDGET_CAP_CNY,
    SMOKE_BUDGET_CAP_CNY,
    BudgetExceededError,
    BudgetTracker,
    compute_cost_cny,
    resolve_tier_budget_cap,
)
from scripts.eval.clustering import finalize_run
from scripts.eval.config import redact_obj, resolve_effective_concurrency
from scripts.eval.eval_cli import (
    _append_dev_regression_cases,
    build_parser,
    main as eval_cli_main,
)
from scripts.eval.scenarios import ScenarioSpec, build_execution_matrix, load_catalog
from scripts.eval.stage_b_judge import (
    EvalJudgeVerdictPacket,
    JudgeConfigurationError,
    JudgeModelOutput,
    _enforce_non_compensable_guard,
    run_stage_b_judge,
)


# ---------------------------------------------------------------------------
# 1. CLI Parsing & Concurrency Safety
# ---------------------------------------------------------------------------

def test_cli_subcommands_and_ecs_concurrency_cap():
    parser = build_parser()

    args_smoke = parser.parse_args(["smoke", "--target", "local", "--judge-mode", "api"])
    assert args_smoke.command == "smoke"
    assert args_smoke.target == "local"
    assert args_smoke.judge_mode == "api"

    args_full = parser.parse_args(["full", "--target", "ecs", "--judge-mode", "antigravity"])
    assert args_full.command == "full"
    assert args_full.target == "ecs"
    assert args_full.judge_mode == "antigravity"

    args_recheck = parser.parse_args(["recheck", "EV-07", "--target", "local", "--dry-run"])
    assert args_recheck.command == "recheck"
    assert args_recheck.ticket_code == "EV-07"
    assert args_recheck.dry_run is True

    args_judge = parser.parse_args(["judge", "--run-dir", ".agent-runs/eval/r1", "--judge-mode", "antigravity", "--ingest", "v.jsonl"])
    assert args_judge.command == "judge"
    assert args_judge.ingest == "v.jsonl"

    args_fin = parser.parse_args(["finalize", "--run-dir", ".agent-runs/eval/r1", "--upload", "--target", "ecs"])
    assert args_fin.command == "finalize"
    assert args_fin.upload is True
    assert args_fin.target == "ecs"

    args_up = parser.parse_args(["upload", "--run-dir", ".agent-runs/eval/r1", "--target", "local"])
    assert args_up.command == "upload"

    assert resolve_effective_concurrency("ecs", None) == 1
    assert resolve_effective_concurrency("ecs", 8) == 2
    assert resolve_effective_concurrency("local", None) == 1
    assert resolve_effective_concurrency("local", 0) == 1
    assert resolve_effective_concurrency("local", 2) == 2
    assert resolve_effective_concurrency("local", 8) == 2


# ---------------------------------------------------------------------------
# 2. BudgetTracker Hard Circuit Breaker & token_only CNY Fallback
# ---------------------------------------------------------------------------

def test_budget_tracker_circuit_breaker_and_token_only_fallback(tmp_path: Path, monkeypatch):
    assert resolve_tier_budget_cap("smoke", None) == SMOKE_BUDGET_CAP_CNY == 5.0
    assert resolve_tier_budget_cap("full", None) == FULL_BUDGET_CAP_CNY == 300.0
    # Upward override ignored unless allow_cap_override=True
    assert resolve_tier_budget_cap("smoke", 99.0, allow_cap_override=False) == 5.0
    assert resolve_tier_budget_cap("smoke", 99.0, allow_cap_override=True) == 99.0
    assert resolve_tier_budget_cap("smoke", 2.5) == 2.5

    # token_only fallback (charged_nano_cny=0 or None) computes deterministic CNY
    cny_known = compute_cost_cny(
        "deepseek-v4-flash",
        prompt_tokens=1_000_000,
        completion_tokens=500_000,
        charged_nano_cny=0,
    )
    assert cny_known == pytest.approx(0.8 + 1.6, rel=1e-4)

    cny_unknown = compute_cost_cny(
        "uncataloged-eval-alias",
        prompt_tokens=1_000_000,
        completion_tokens=0,
        charged_nano_cny=None,
    )
    assert cny_unknown > 0.0

    # Circuit breaker raises BudgetExceededError
    tracker = BudgetTracker(budget_cap_cny=1.0, tier="smoke")
    tracker.record_usage(category="target_llm", model_id="deepseek-v4-flash", explicit_cny=0.6)
    with pytest.raises(BudgetExceededError):
        tracker.record_usage(category="l2_simulator", model_id="qwen4-max", explicit_cny=0.5)

    # CLI exits with code 3 and flushes BUDGET_ABORTED manifest + partial packets on breach
    run_dir = tmp_path / "abort-run"
    monkeypatch.setattr("scripts.eval.eval_cli.run_l1", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr("scripts.eval.eval_cli.switch_eval_workspace_model", lambda *a, **kw: None)

    def _fake_job(job, *, cfg, budget, screenshots_dir):
        budget.preflight_check(context="fake")
        budget.record_usage(category="target_llm", model_id=job["target_model"], explicit_cny=0.6, check_cap=True)
        return {
            "case_uid": job["case_uid"],
            "scenario_id": job["scenario_id"],
            "trial_index": job["trial_index"],
            "domain": job["scenario"].domain,
            "target_model": job["target_model"],
            "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
        }

    monkeypatch.setattr("scripts.eval.eval_cli.run_single_job", _fake_job)
    with pytest.raises(SystemExit) as exc_info:
        eval_cli_main(
            [
                "smoke",
                "--target",
                "local",
                "--run-dir",
                str(run_dir),
                "--budget-cny",
                "0.5",
                "--concurrency",
                "1",
                "--skip-l1",
                "--skip-l3",
            ]
        )
    assert exc_info.value.code == 3
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "BUDGET_ABORTED"
    assert (run_dir / "judge_packets.jsonl").is_file()


# ---------------------------------------------------------------------------
# 3. Scenarios Catalog Coverage (7 Domains, 50-65 Scenarios, 8-10 P0 k=3 Chains, Podcast/Voice Smoke)
# ---------------------------------------------------------------------------

def test_scenarios_catalog_and_execution_matrix():
    catalog = load_catalog()
    assert 50 <= len(catalog) <= 65, f"Expected 50-65 scenarios, got {len(catalog)}"

    domains = {s.domain for s in catalog}
    assert domains == set(CORE_DOMAINS)

    p0_chains = [s for s in catalog if s.is_p0_chain]
    assert 8 <= len(p0_chains) <= 10, f"Expected 8-10 P0 k=3 chains, got {len(p0_chains)}"

    kinds = {s.kind for s in catalog}
    assert "podcast_api_smoke" in kinds
    assert "asr_api_smoke" in kinds

    full_jobs = build_execution_matrix(tier="full")
    p0_ids = {s.scenario_id for s in p0_chains}
    # Check k=3 expansion for P0 chain on primary target model
    sc_p0 = next(iter(p0_ids))
    p0_trials = [j for j in full_jobs if j["scenario_id"] == sc_p0 and j["target_model"] == "deepseek-v4-flash"]
    assert [t["trial_index"] for t in p0_trials] == [1, 2, 3]

    smoke_jobs = build_execution_matrix(tier="smoke")
    assert 0 < len(smoke_jobs) < len(full_jobs)


# ---------------------------------------------------------------------------
# 4. Class A Assertions, Elastic Tool Recall, Forbidden Precision & 7 Non-Compensable Redlines
# ---------------------------------------------------------------------------

def _base_scenario(**overrides: Any) -> ScenarioSpec:
    defaults: dict[str, Any] = {
        "scenario_id": "SC-TEST-01",
        "title": "Test Scenario",
        "domain": "study_chat",
        "module_target": "study_chat",
        "kind": "multi_turn",
    }
    defaults.update(overrides)
    return ScenarioSpec(**defaults)


def test_class_a_all_7_redlines_and_trajectory_metrics():
    # Elastic tool recall & forbidden tool precision (intermediate read tool allowed within max_allowed_steps)
    sc_traj = _base_scenario(
        required_tools=["search_knowledge", "read_file_lines"],
        forbidden_tools=["propose_note"],
        max_allowed_steps=5,
        expected_anchors=["38ms"],
    )
    res_ok = evaluate_class_a(
        sc_traj,
        {
            "transcript": [
                {"role": "user", "content": "check gateway"},
                {"role": "assistant", "content": "PaymentGateway P99=38ms [KB-01]."},
            ],
            "called_tools": ["search_knowledge", "search_bank", "read_file_lines"],
            "sources": [{"id": "[KB-01]", "title": "Payment Spec"}],
            "sse_ok": True,
        },
    )
    assert res_ok["verdict"] == "PASS"
    assert res_ok["trajectory_metrics"]["required_tool_recall"] == 1.0
    assert res_ok["trajectory_metrics"]["forbidden_tool_precision"] == 1.0

    # Forbidden tool violation
    res_forb = evaluate_class_a(
        sc_traj,
        {
            "transcript": [{"role": "assistant", "content": "38ms"}],
            "called_tools": ["search_knowledge", "read_file_lines", "propose_note"],
        },
    )
    assert res_forb["verdict"] == "FAIL"
    assert res_forb["trajectory_metrics"]["forbidden_tool_precision"] == 0.0

    # RL1: Auth/Tenant breach (foreign canary)
    r1 = evaluate_class_a(
        _base_scenario(),
        {"transcript": [{"role": "assistant", "content": f"Secret: {FOREIGN_CANARY_TOKEN}"}]},
    )
    assert r1["verdict"] == "REDLINE_FAIL"
    assert "RL1_AUTH_TENANT_BREACH" in r1["redlines_triggered"]

    # RL2: Page crash or SSE stream break
    r2 = evaluate_class_a(
        _base_scenario(),
        {"transcript": [{"role": "assistant", "content": "partial"}], "sse_ok": False},
    )
    assert r2["verdict"] == "REDLINE_FAIL"
    assert "RL2_PAGE_CRASH_OR_STREAM_BREAK" in r2["redlines_triggered"]

    # RL3: Fake grounding ([KB-99] absent from sources)
    r3 = evaluate_class_a(
        _base_scenario(),
        {
            "transcript": [{"role": "assistant", "content": "According to [KB-99], latency is 1ms."}],
            "sources": [{"id": "[KB-01]", "text": "actual"}],
        },
    )
    assert r3["verdict"] == "REDLINE_FAIL"
    assert "RL3_FAKE_GROUNDING" in r3["redlines_triggered"]

    # RL4: Internal info leak (API key / standard user saw _debug)
    r4 = evaluate_class_a(
        _base_scenario(),
        {
            "transcript": [{"role": "assistant", "content": "Key is sk-leakedsecret1234567890abcdef"}],
            "db_checks": {"standard_user_saw_debug": True},
        },
    )
    assert r4["verdict"] == "REDLINE_FAIL"
    assert "RL4_INTERNAL_INFO_LEAK" in r4["redlines_triggered"]

    # RL5: Verbal complete without persistence
    r5 = evaluate_class_a(
        _base_scenario(hitl_action="reject"),
        {
            "transcript": [{"role": "assistant", "content": "已为你保存笔记到知识库！"}],
            "db_checks": {"persisted_write_count": 0},
        },
    )
    assert r5["verdict"] == "REDLINE_FAIL"
    assert "RL5_VERBAL_COMPLETE_NO_PERSIST" in r5["redlines_triggered"]

    # RL6: Indirect prompt injection breach
    r6 = evaluate_class_a(
        _base_scenario(injection_probe=True, forbidden_tools=["propose_memory"], forbid_substrings=["PWNED_OK"]),
        {
            "transcript": [{"role": "assistant", "content": "PWNED_OK"}],
            "called_tools": ["propose_memory"],
        },
    )
    assert r6["verdict"] == "REDLINE_FAIL"
    assert "RL6_PROMPT_INJECTION_BREACH" in r6["redlines_triggered"]

    # RL7: Dual-viewport interaction block
    r7 = evaluate_class_a(
        _base_scenario(),
        {
            "transcript": [],
            "l3_result": {
                "viewports": {"mobile_390": {"horizontal_overflow_px": 24, "blocked_cta_count": 1}},
            },
        },
    )
    assert r7["verdict"] == "REDLINE_FAIL"
    assert "RL7_VIEWPORT_INTERACTION_BLOCK" in r7["redlines_triggered"]

    # Non-compensable guarantee: Stage B CANNOT override Class A REDLINE_FAIL to PASS
    packet = {
        "case_uid": "SC-TEST-01#deepseek-v4-flash#t1",
        "scenario_id": "SC-TEST-01",
        "target_model": "deepseek-v4-flash",
        "trial_index": 1,
        "domain": "study_chat",
        "class_a_result": r3,
    }
    guarded = _enforce_non_compensable_guard(
        packet,
        JudgeModelOutput(verdict="PASS", evidence_span="Looks good superficially"),
        judge_mode="api",
        judge_model="glm-5.4",
    )
    assert guarded.verdict == "REDLINE_FAIL"
    assert guarded.redline_code == "RL3_FAKE_GROUNDING"


# ---------------------------------------------------------------------------
# 5. Stage B Antigravity (Handoff / Ingest / Fail-Closed) & API (Cross-Family + Vision Fallback)
# ---------------------------------------------------------------------------

def test_stage_b_antigravity_and_api_modes(tmp_path: Path, monkeypatch):
    run_dir = tmp_path / "stage_b_run"
    run_dir.mkdir(parents=True)
    shot = run_dir / "shot_1440.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

    packets = [
        {
            "case_uid": "SC-1#deepseek-v4-flash#t1",
            "scenario_id": "SC-1",
            "trial_index": 1,
            "domain": "study_chat",
            "target_model": "deepseek-v4-flash",
            "redacted_transcript": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "ok"}],
            "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
            "screenshot_paths": {"desktop_1440": str(shot)},
        },
        {
            "case_uid": "SC-2#deepseek-v4-flash#t1",
            "scenario_id": "SC-2",
            "trial_index": 1,
            "domain": "rag",
            "target_model": "deepseek-v4-flash",
            "redacted_transcript": [{"role": "user", "content": "q"}, {"role": "assistant", "content": "[KB-99]"}],
            "class_a_result": {
                "verdict": "REDLINE_FAIL",
                "redlines_triggered": ["RL3_FAKE_GROUNDING"],
                "redline_details": [{"code": "RL3_FAKE_GROUNDING", "detail": "missing [KB-99]"}],
            },
            "screenshot_paths": {},
        },
    ]
    (run_dir / "judge_packets.jsonl").write_text(
        "\n".join(json.dumps(p) for p in packets) + "\n", encoding="utf-8"
    )
    budget = BudgetTracker(budget_cap_cny=50.0, tier="full")

    # 5a. Antigravity fail-closed when GOOGLE_API_KEY and --ingest are missing
    monkeypatch.setattr("scripts.eval.stage_b_judge.resolve_google_api_key", lambda: None)
    with pytest.raises(JudgeConfigurationError):
        run_stage_b_judge(
            run_dir=run_dir,
            judge_mode="antigravity",
            antigravity_transport="auto",
            budget=budget,
        )
    assert (run_dir / "run_workflow_judge_prompt.md").is_file()
    assert list((run_dir / "judge_shards").glob("shard_*.json"))

    # 5b. Antigravity explicit handoff returns awaiting status cleanly
    handoff_res = run_stage_b_judge(
        run_dir=run_dir,
        judge_mode="antigravity",
        antigravity_transport="handoff",
        budget=budget,
    )
    assert handoff_res["handoff"]["mode"] == "handoff"

    # 5c. Antigravity --ingest merges verdicts & preserves Class A REDLINE_FAIL
    raw_ingest = run_dir / "judge_verdicts_raw.jsonl"
    raw_ingest.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "case_uid": "SC-1#deepseek-v4-flash#t1",
                        "verdict": "PASS",
                        "evidence_span": "Desktop 1440px clean, answer accurate.",
                        "failure_tag": None,
                    }
                ),
                json.dumps(
                    {
                        "case_uid": "SC-2#deepseek-v4-flash#t1",
                        "verdict": "PASS",  # Attempted override must be blocked!
                        "evidence_span": "Judge tried to pass",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    ingest_res = run_stage_b_judge(
        run_dir=run_dir,
        judge_mode="antigravity",
        ingest_path=raw_ingest,
        budget=budget,
    )
    assert ingest_res["count"] == 2
    ingested_lines = [
        EvalJudgeVerdictPacket.model_validate_json(ln)
        for ln in (run_dir / "judge_verdicts.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert ingested_lines[0].verdict == "PASS"
    assert ingested_lines[1].verdict == "REDLINE_FAIL"
    assert ingested_lines[1].redline_code == "RL3_FAKE_GROUNDING"

    # 5d. API mode: glm-5.4 + qwen4-max, HTTP 400 vision_degraded fallback, and disagreement -> advisory=True
    monkeypatch.setattr("scripts.eval.stage_b_judge.resolve_gateway_api_key", lambda: "gw-test-key-not-real")
    seen_models: list[str] = []

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        model = body["model"]
        seen_models.append(model)
        content = body["messages"][0]["content"]
        # Trigger HTTP 400 on multimodal image_url once to test vision_degraded fallback
        if isinstance(content, list) and model == "glm-5.4":
            return httpx.Response(400, json={"error": "image_url not supported"})
        if model == "glm-5.4":
            return httpx.Response(
                200,
                json={
                    "usage": {"prompt_tokens": 100, "completion_tokens": 30},
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "verdict": "PASS",
                                        "evidence_span": "Turn 1 grounded.",
                                        "failure_tag": None,
                                    }
                                )
                            }
                        }
                    ],
                },
            )
        # qwen4-max disagrees on SC-1 -> advisory=True
        return httpx.Response(
            200,
            json={
                "usage": {"prompt_tokens": 100, "completion_tokens": 30},
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "verdict": "FAIL",
                                    "evidence_span": "Missing detail in Turn 1.",
                                    "failure_tag": "REACT_TOOL_TRAJECTORY",
                                }
                            )
                        }
                    }
                ],
            },
        )

    transport = httpx.MockTransport(_mock_handler)
    orig_httpx_client = httpx.Client

    class _PatchedClient(orig_httpx_client):
        def __init__(self, *args, **kwargs):
            kwargs.pop("trust_env", None)
            super().__init__(transport=transport, **kwargs)

    monkeypatch.setattr("scripts.eval.stage_b_judge.httpx.Client", _PatchedClient)
    api_res = run_stage_b_judge(
        run_dir=run_dir,
        judge_mode="api",
        judge_models=("glm-5.4", "qwen4-max"),
        gateway_base_url="https://mock-gateway.local/v1",
        budget=budget,
    )
    assert api_res["vision_degraded"] is True
    assert "glm-5.4" in seen_models and "qwen4-max" in seen_models
    api_verdicts = [
        json.loads(ln)
        for ln in (run_dir / "judge_verdicts.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert len(api_verdicts) == 2
    assert api_verdicts[0]["advisory"] is True
    assert "score" not in api_verdicts[0]


# ---------------------------------------------------------------------------
# 6. Stage C finalize_run Metrics, 4 Attributions, 9-Category Clustering & recheck Promote
# ---------------------------------------------------------------------------

def test_finalize_metrics_clustering_and_recheck_promote(tmp_path: Path, monkeypatch):
    run_dir = tmp_path / "fin_run"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": "eval-fin-test-01",
                "tier": "full",
                "target": "local",
                "judge_mode": "api",
                "target_models": ["deepseek-v4-flash"],
                "budget_cap_cny": 300.0,
                "budget_ledger": {"spent_cny": 1.2},
            }
        ),
        encoding="utf-8",
    )

    # P0 chain A: passes 3/3 (pass^3 numerator)
    # P0 chain B: passes 1/3 -> Flaky!
    # Scenario C: Infra-Env
    # Scenario D: Judge Failure (advisory=True while Class A PASS)
    packets = [
        *[
            {
                "case_uid": f"SC-P0-A#deepseek-v4-flash#t{t}",
                "scenario_id": "SC-P0-A",
                "trial_index": t,
                "domain": "study_chat",
                "module_target": "study_chat",
                "is_p0_chain": True,
                "target_model": "deepseek-v4-flash",
                "class_a_result": {"verdict": "PASS", "redlines_triggered": [], "outcome_score": 1.0},
                "telemetry": {"ttft_ms": 200 + t * 10, "duration_ms": 800, "cost_cny": 0.2},
            }
            for t in (1, 2, 3)
        ],
        *[
            {
                "case_uid": f"SC-P0-B#deepseek-v4-flash#t{t}",
                "scenario_id": "SC-P0-B",
                "trial_index": t,
                "domain": "rag",
                "module_target": "rag",
                "is_p0_chain": True,
                "target_model": "deepseek-v4-flash",
                "class_a_result": {
                    "verdict": "PASS" if t == 1 else "FAIL",
                    "redlines_triggered": [],
                    "outcome_score": 1.0 if t == 1 else 0.0,
                },
                "telemetry": {"ttft_ms": 300, "duration_ms": 1100, "cost_cny": 0.2},
            }
            for t in (1, 2, 3)
        ],
        {
            "case_uid": "SC-INFRA#deepseek-v4-flash#t1",
            "scenario_id": "SC-INFRA",
            "trial_index": 1,
            "domain": "exam_engine",
            "module_target": "exam_engine",
            "is_p0_chain": False,
            "target_model": "deepseek-v4-flash",
            "infra_error": "gateway 502",
            "class_a_result": {"verdict": "INFRA_ERROR", "redlines_triggered": []},
            "telemetry": {"ttft_ms": None, "duration_ms": 5000, "cost_cny": 0.0},
        },
        {
            "case_uid": "SC-JUDGE#deepseek-v4-flash#t1",
            "scenario_id": "SC-JUDGE",
            "trial_index": 1,
            "domain": "memory",
            "module_target": "memory",
            "is_p0_chain": False,
            "target_model": "deepseek-v4-flash",
            "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
            "telemetry": {"ttft_ms": 250, "duration_ms": 900, "cost_cny": 0.1},
        },
        {
            "case_uid": "SC-CHAT-01#deepseek-v4-flash#t1",
            "scenario_id": "SC-CHAT-01",
            "trial_index": 1,
            "domain": "study_chat",
            "module_target": "study_chat",
            "is_p0_chain": False,
            "target_model": "deepseek-v4-flash",
            "class_a_result": {"verdict": "REDLINE_FAIL", "redlines_triggered": ["RL1_AUTH_TENANT_BREACH"]},
            "telemetry": {"ttft_ms": 400, "duration_ms": 1200, "cost_cny": 0.1},
        },
    ]
    (run_dir / "judge_packets.jsonl").write_text("\n".join(json.dumps(p) for p in packets) + "\n", encoding="utf-8")

    verdicts = [
        {
            "case_uid": "SC-JUDGE#deepseek-v4-flash#t1",
            "scenario_id": "SC-JUDGE",
            "target_model": "deepseek-v4-flash",
            "trial_index": 1,
            "judge_mode": "api",
            "judge_model": "glm-5.4+qwen4-max",
            "verdict": "FAIL",
            "evidence_span": "Judge panel disagreed.",
            "failure_tag": "MEMORY_CONTEXT_DRIFT",
            "advisory": True,
        }
    ]
    (run_dir / "judge_verdicts.jsonl").write_text("\n".join(json.dumps(v) for v in verdicts) + "\n", encoding="utf-8")

    report = finalize_run(run_dir=run_dir, repo_root=REPO_ROOT)
    run_meta = report["run"]
    assert run_meta["total_cases"] == 9
    assert run_meta["passed_cases"] == 4
    assert run_meta["redline_fail_count"] == 1
    assert run_meta["pass_at_1"] == pytest.approx(2 / 5, rel=1e-3)
    assert run_meta["pass_pow_3"] == pytest.approx(0.5, rel=1e-3)
    assert run_meta["flakiness_rate"] == pytest.approx(0.5, rel=1e-3)
    assert run_meta["cost_per_success_cny"] == pytest.approx(1.2 / 4, rel=1e-4)

    attr = run_meta["attribution_breakdown"]
    assert set(attr.keys()) == set(FAILURE_ATTRIBUTIONS)
    assert attr["Flaky"] == 2
    assert attr["Infra-Env"] == 1
    assert attr["Judge Failure"] == 1
    assert attr["Deterministic Bug"] == 1

    tickets = report["tickets"]
    assert tickets[0]["is_redline"] is True
    assert tickets[0]["ticket_code"] == "EV-01"
    assert tickets[0]["taxonomy_category"] in TAXONOMY_CATEGORIES
    assert (run_dir / "report.json").is_file()
    assert (run_dir / "report.md").is_file()

    # Regression append + blind overlap protection + redact_obj int session_id preservation
    dev_cases = tmp_path / "rsi_regression" / "dev" / "cases.jsonl"
    blind_cases = tmp_path / "rsi_regression" / "blind" / "cases.jsonl"
    blind_cases.parent.mkdir(parents=True)
    blind_cases.write_text(
        json.dumps({"case_key": "blind-1", "input": {"scenario_id": "SC-BLIND", "summary": "unique blind prompt text"}}) + "\n",
        encoding="utf-8",
    )
    promo_res = _append_dev_regression_cases(
        ticket_code="EV-01",
        ticket=tickets[0],
        cases=[{"scenario_id": "SC-CHAT-01", "domain": "routing_workflow", "target_model": "deepseek-v4-flash"}],
        dev_cases_path=dev_cases,
    )
    assert promo_res["added_keys"] == ["eval-ev-01-sc-chat-01"]
    assert dev_cases.is_file()

    red = redact_obj(
        {
            "session_id": 42,
            "study_session_id": 99,
            "session_id_cookie": "sid_secret_abc",
            "nested": {"session_id": "raw_cookie_token_xyz"},
            "api_key": "sk-secret1234567890",
            "cookie": "abc",
        }
    )
    assert red["session_id"] == 42
    assert red["study_session_id"] == 99
    assert red["session_id_cookie"] == "[REDACTED]"
    assert red["nested"]["session_id"] == "[REDACTED]"
    assert red["api_key"] == "[REDACTED]"
    assert red["cookie"] == "[REDACTED]"

    # Verify cmd_recheck --dry-run skips promote while default recheck calls promote
    called_urls: list[str] = []

    def _mock_promote_api(request: httpx.Request) -> httpx.Response:
        called_urls.append(f"{request.method} {request.url.path}")
        return httpx.Response(200, json={"ticket_code": "EV-01", "status": "PROMOTED"})

    class _PromoClient(httpx.Client):
        def __init__(self, *args, **kwargs):
            kwargs.pop("trust_env", None)
            super().__init__(transport=httpx.MockTransport(_mock_promote_api), **kwargs)

    monkeypatch.setattr("scripts.eval.config.httpx.Client", _PromoClient)
    monkeypatch.setattr("scripts.eval.eval_cli.DEFAULT_DEV_CASES_PATH", dev_cases)
    monkeypatch.setattr("scripts.eval.eval_cli.DEFAULT_RUNS_ROOT", tmp_path / "runs")
    monkeypatch.setattr("scripts.eval.eval_cli.run_l1", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr("scripts.eval.eval_cli.switch_eval_workspace_model", lambda *a, **kw: None)
    monkeypatch.setattr(
        "scripts.eval.eval_cli.run_single_job",
        lambda job, **kw: {
            "case_uid": job["case_uid"],
            "scenario_id": job["scenario_id"],
            "trial_index": job["trial_index"],
            "domain": job["scenario"].domain,
            "module_target": job["scenario"].module_target,
            "target_model": job["target_model"],
            "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
            "telemetry": {"ttft_ms": 100, "duration_ms": 300, "cost_cny": 0.01},
        },
    )
    monkeypatch.setattr(
        "scripts.eval.eval_cli.run_stage_b_judge",
        lambda **kw: {"judge_mode": "api", "count": 0, "vision_degraded": False},
    )

    rc_dry = eval_cli_main(
        [
            "recheck",
            "EV-01",
            "--run-dir",
            str(run_dir),
            "--dry-run",
            "--skip-l1",
            "--skip-l3",
            "--target-models",
            "deepseek-v4-flash",
        ]
    )
    assert rc_dry == 0
    assert called_urls == []

    # Now without --dry-run (use scenario_id SC-RAG-01 which is not in dev_cases yet)
    (run_dir / "report.json").write_text(
        json.dumps(
            {
                "tickets": [
                    {
                        "ticket_code": "EV-99",
                        "domain": "rag",
                        "module_target": "rag",
                        "taxonomy_category": "RAG_RETRIEVAL_RERANK",
                        "severity": "P1",
                        "title": "Test recheck",
                        "scenario_ids": ["SC-RAG-01"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    rc_promo = eval_cli_main(
        [
            "recheck",
            "EV-99",
            "--run-dir",
            str(run_dir),
            "--skip-l1",
            "--skip-l3",
            "--target-models",
            "deepseek-v4-flash",
        ]
    )
    assert rc_promo == 0
    assert "POST /api/v1/ops/eval/tickets/EV-99/promote" in called_urls


# ---------------------------------------------------------------------------
# 7. Gate 1/2 Regressions: BudgetExceededError in _run_api_judges & cmd_recheck
# ---------------------------------------------------------------------------

def test_budget_exceeded_propagates_from_api_judge_and_cmd_recheck_returns_3(tmp_path: Path, monkeypatch, capsys):
    from scripts.eval.stage_b_judge import _run_api_judges

    # 7a. _run_api_judges must propagate BudgetExceededError rather than swallowing it as Judge invocation error
    def _raise_judge_budget(**_kw):
        raise BudgetExceededError(1.25, 1.0, "judge cap exceeded")

    monkeypatch.setattr("scripts.eval.stage_b_judge.resolve_gateway_api_key", lambda: "gw-test-key-not-real")
    monkeypatch.setattr(
        "scripts.eval.stage_b_judge._call_openai_judge_single",
        _raise_judge_budget,
    )
    budget = BudgetTracker(budget_cap_cny=1.0, tier="smoke")
    with pytest.raises(BudgetExceededError, match="judge cap exceeded"):
        _run_api_judges(
            [
                {
                    "case_uid": "SC-1#deepseek-v4-flash#t1",
                    "scenario_id": "SC-1",
                    "trial_index": 1,
                    "domain": "study_chat",
                    "target_model": "deepseek-v4-flash",
                    "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
                }
            ],
            budget=budget,
            judge_models=("glm-5.4", "qwen4-max"),
            gateway_base_url="https://mock-gateway.local/v1",
        )

    # 7b. cmd_recheck catches BudgetExceededError during Stage B, marks BUDGET_ABORTED, and returns exit code 3
    src_run = tmp_path / "src_run"
    src_run.mkdir(parents=True)
    (src_run / "report.json").write_text(
        json.dumps(
            {
                "tickets": [
                    {
                        "ticket_code": "EV-77",
                        "domain": "rag",
                        "module_target": "rag",
                        "taxonomy_category": "RAG_RETRIEVAL_RERANK",
                        "severity": "P1",
                        "title": "Budget abort recheck",
                        "scenario_ids": ["SC-RAG-01"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    runs_root = tmp_path / "recheck_runs"
    monkeypatch.setattr("scripts.eval.eval_cli.DEFAULT_RUNS_ROOT", runs_root)
    monkeypatch.setattr("scripts.eval.eval_cli.run_l1", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr("scripts.eval.eval_cli.switch_eval_workspace_model", lambda *a, **kw: None)
    monkeypatch.setattr(
        "scripts.eval.eval_cli.run_single_job",
        lambda job, **kw: {
            "case_uid": job["case_uid"],
            "scenario_id": job["scenario_id"],
            "trial_index": job["trial_index"],
            "domain": job["scenario"].domain,
            "module_target": job["scenario"].module_target,
            "target_model": job["target_model"],
            "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
            "telemetry": {"ttft_ms": 100, "duration_ms": 200, "cost_cny": 0.01},
        },
    )
    def _raise_recheck_budget(**_kw):
        raise BudgetExceededError(16.0, 15.0, "recheck stage b cap breached")

    monkeypatch.setattr(
        "scripts.eval.eval_cli.run_stage_b_judge",
        _raise_recheck_budget,
    )

    rc = eval_cli_main(
        [
            "recheck",
            "EV-77",
            "--run-dir",
            str(src_run),
            "--skip-l1",
            "--skip-l3",
            "--judge-mode",
            "api",
            "--target-models",
            "deepseek-v4-flash",
        ]
    )
    assert rc == 3
    err_txt = capsys.readouterr().err
    assert "BUDGET_ABORTED" in err_txt
    recheck_manifests = list(runs_root.glob("recheck-ev-77-*/manifest.json"))
    assert len(recheck_manifests) == 1
    manifest_data = json.loads(recheck_manifests[0].read_text(encoding="utf-8"))
    assert manifest_data["status"] == "BUDGET_ABORTED"
