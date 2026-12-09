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
from scripts.eval.core.assertions import evaluate_class_a
from scripts.eval.core.budget import (
    FULL_BUDGET_CAP_CNY,
    SMOKE_BUDGET_CAP_CNY,
    BudgetExceededError,
    BudgetTracker,
    compute_cost_cny,
    resolve_tier_budget_cap,
)
from scripts.eval.judging.clustering import finalize_run
from scripts.eval.core.config import redact_obj, resolve_effective_concurrency
from scripts.eval.eval_cli import (
    _append_dev_regression_cases,
    build_parser,
    main as eval_cli_main,
)
from scripts.eval.core.scenarios import ScenarioSpec, build_execution_matrix, load_catalog
from scripts.eval.judging.stage_b_judge import (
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
    assert len(catalog) >= 50, f"Expected >=50 scenarios, got {len(catalog)}"

    domains = {s.domain for s in catalog}
    assert domains == set(CORE_DOMAINS)

    p0_chains = [s for s in catalog if s.is_p0_chain]
    assert len(p0_chains) >= 8, f"Expected >=8 P0 k=3 chains, got {len(p0_chains)}"

    kinds = {s.kind for s in catalog}
    assert "podcast_api_smoke" in kinds
    assert "asr_api_smoke" in kinds

    full_jobs = build_execution_matrix(tier="full")
    # Pick a multi-model P0 chat chain to verify k=3 trial expansion
    sc_p0 = next(s.scenario_id for s in p0_chains if s.kind == "chat_multi_turn")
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
    monkeypatch.setattr("scripts.eval.judging.stage_b_judge.resolve_google_api_key", lambda: None)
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
    monkeypatch.setattr("scripts.eval.judging.stage_b_judge.resolve_gateway_api_key", lambda: "gw-test-key-not-real")
    seen_models: list[str] = []

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        model = body["model"]
        seen_models.append(model)
        content = body["messages"][0]["content"]
        # Trigger HTTP 400 on multimodal image_url once to test vision_degraded fallback
        if isinstance(content, list) and model in {"glm-5.4", "zhipu/glm-5.4"}:
            return httpx.Response(400, json={"error": "image_url not supported"})
        if model in {"glm-5.4", "zhipu/glm-5.4"}:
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

    monkeypatch.setattr("scripts.eval.judging.stage_b_judge.httpx.Client", _PatchedClient)
    api_res = run_stage_b_judge(
        run_dir=run_dir,
        judge_mode="api",
        judge_models=("glm-5.4", "qwen4-max"),
        gateway_base_url="https://mock-gateway.local/v1",
        budget=budget,
    )
    assert api_res["vision_degraded"] is True
    assert any(m in seen_models for m in ("glm-5.4", "zhipu/glm-5.4")) and "qwen4-max" in seen_models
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

    monkeypatch.setattr("scripts.eval.core.config.httpx.Client", _PromoClient)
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
    from scripts.eval.judging.stage_b_judge import _run_api_judges

    # 7a. _run_api_judges must propagate BudgetExceededError rather than swallowing it as Judge invocation error
    def _raise_judge_budget(**_kw):
        raise BudgetExceededError(1.25, 1.0, "judge cap exceeded")

    monkeypatch.setattr("scripts.eval.judging.stage_b_judge.resolve_gateway_api_key", lambda: "gw-test-key-not-real")
    monkeypatch.setattr(
        "scripts.eval.judging.stage_b_judge._call_openai_judge_single",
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


# ---------------------------------------------------------------------------
# 8. Stream Interruption Resilience, Infra-Env vs Budget, Checkpoint Resume & Idempotent Retry
# ---------------------------------------------------------------------------

def test_sse_midstream_remote_protocol_error_returns_structured_interrupted():
    import time
    from scripts.eval.runners.l2_simulator import _consume_sse_reply

    class _FakeStreamResponse:
        def __init__(self, exc_to_raise: Exception):
            self.status_code = 200
            self._exc = exc_to_raise

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def iter_lines(self):
            yield 'data: {"content": "first chunk", "status": "streaming"}'
            raise self._exc

    class _FakeStreamClient:
        def __init__(self, exc_to_raise: Exception):
            self._exc = exc_to_raise
            self.calls = 0

        def stream(self, *_args, **_kwargs):
            self.calls += 1
            return _FakeStreamResponse(self._exc)

    for exc in (
        httpx.RemoteProtocolError("peer closed connection without sending complete message body"),
        httpx.ReadTimeout("stream read timed out"),
    ):
        fake_client = _FakeStreamClient(exc)
        started = time.monotonic() - 0.05
        res = _consume_sse_reply(
            fake_client,  # type: ignore[arg-type]
            stream_url="http://127.0.0.1:8000/api/v1/study/sessions/1/messages/2/stream",
            headers={"Accept": "text/event-stream"},
            request_started_mono=started,
            timeout_s=10.0,
        )
        assert fake_client.calls == 1
        assert res["sse_ok"] is False
        assert res["stream_interrupted"] is True
        assert res["final_status"] == "stream_interrupted"
        assert res["frames"] >= 1
        assert isinstance(res["ttft_ms"], int) and res["ttft_ms"] >= 1


def test_run_single_job_infra_fallback_vs_budget_abort(tmp_path: Path, monkeypatch):
    from scripts.eval.core.config import EvalRuntimeConfig
    from scripts.eval.runners.l2_simulator import run_single_job

    cfg = EvalRuntimeConfig(
        target="local",
        base_url="http://127.0.0.1:18765",
        insecure_tls=False,
        workspace_slug="eval-golden",
        concurrency=1,
        gateway_base_url="https://mock-gateway.local/v1",
    )
    sc = _base_scenario(kind="chat_multi_turn")
    job = {
        "case_uid": "SC-TEST-01#deepseek-v4-flash#t1",
        "scenario_id": sc.scenario_id,
        "trial_index": 1,
        "scenario": sc,
        "target_model": "deepseek-v4-flash",
    }

    class _SpyClient:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    # 8a. ConnectError & RemoteProtocolError -> Infra-Env packet + explicit client.close()
    for exc in (httpx.ConnectError("connection refused"), httpx.RemoteProtocolError("incomplete chunked read")):
        spy = _SpyClient()
        monkeypatch.setattr("scripts.eval.runners.l2_simulator.build_httpx_client", lambda *a, **kw: spy)

        def _raise_exc(*_a, _e=exc, **_kw):
            raise _e

        monkeypatch.setattr("scripts.eval.runners.l2_simulator._execute_chat_scenario", _raise_exc)
        budget = BudgetTracker(budget_cap_cny=5.0, tier="smoke")
        pkt = run_single_job(job, cfg=cfg, budget=budget, screenshots_dir=tmp_path)
        assert spy.closed is True
        assert pkt["passed"] is False
        assert pkt["failure_attribution"] == "Infra-Env"
        assert pkt["class_a_result"]["verdict"] == "INFRA_ERROR"

    # 8b. BudgetExceededError propagates cleanly, closes client, and CLI exits 3 with BUDGET_ABORTED
    spy_budget = _SpyClient()
    monkeypatch.setattr("scripts.eval.runners.l2_simulator.build_httpx_client", lambda *a, **kw: spy_budget)

    def _raise_budget(*_a, **_kw):
        raise BudgetExceededError(5.5, 5.0, "mid-run cap hit")

    monkeypatch.setattr("scripts.eval.runners.l2_simulator._execute_chat_scenario", _raise_budget)
    with pytest.raises(BudgetExceededError, match="mid-run cap hit"):
        run_single_job(job, cfg=cfg, budget=BudgetTracker(budget_cap_cny=5.0, tier="smoke"), screenshots_dir=tmp_path)
    assert spy_budget.closed is True

    abort_dir = tmp_path / "budget-abort-run"
    monkeypatch.setattr("scripts.eval.eval_cli.run_l1", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr("scripts.eval.eval_cli.switch_eval_workspace_model", lambda *a, **kw: None)
    monkeypatch.setattr("scripts.eval.eval_cli.build_execution_matrix", lambda **kw: [job])
    monkeypatch.setattr("scripts.eval.eval_cli.run_single_job", run_single_job)
    with pytest.raises(SystemExit) as exc_info:
        eval_cli_main(
            [
                "smoke",
                "--target",
                "local",
                "--run-dir",
                str(abort_dir),
                "--budget-cny",
                "5.0",
                "--skip-l1",
                "--skip-l3",
            ]
        )
    assert exc_info.value.code == 3
    manifest = json.loads((abort_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "BUDGET_ABORTED"


def test_stage_a_checkpoint_append_and_resume_skips_completed(tmp_path: Path, monkeypatch):
    run_dir = tmp_path / "ckpt-resume-run"
    jobs = [
        {
            "case_uid": f"SC-CKPT-0{i}#deepseek-v4-flash#t1",
            "scenario_id": f"SC-CKPT-0{i}",
            "trial_index": 1,
            "scenario": _base_scenario(scenario_id=f"SC-CKPT-0{i}"),
            "target_model": "deepseek-v4-flash",
        }
        for i in (1, 2, 3)
    ]

    monkeypatch.setattr("scripts.eval.eval_cli.run_l1", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr("scripts.eval.eval_cli.switch_eval_workspace_model", lambda *a, **kw: None)
    monkeypatch.setattr("scripts.eval.eval_cli.build_execution_matrix", lambda **kw: list(jobs))
    monkeypatch.setattr(
        "scripts.eval.eval_cli.run_stage_b_judge",
        lambda **kw: {"judge_mode": "api", "count": 0, "vision_degraded": False},
    )

    first_run_calls: list[str] = []

    def _run_first(job, *, cfg, budget, screenshots_dir):
        _ = (cfg, screenshots_dir)
        sid = job["scenario_id"]
        first_run_calls.append(sid)
        cost_val = 0.25 if sid == "SC-CKPT-01" else (0.35 if sid == "SC-CKPT-02" else 0.50)
        budget.record_usage(category="target_llm", model_id=job["target_model"], explicit_cny=cost_val, check_cap=True)
        return {
            "case_uid": job["case_uid"],
            "scenario_id": sid,
            "trial_index": job["trial_index"],
            "domain": job["scenario"].domain,
            "module_target": job["scenario"].module_target,
            "target_model": job["target_model"],
            "class_a_result": {"verdict": "PASS", "passed": True, "redlines_triggered": []},
            "telemetry": {"ttft_ms": 120, "duration_ms": 400, "cost_cny": cost_val},
        }

    monkeypatch.setattr("scripts.eval.eval_cli.run_single_job", _run_first)
    # Budget cap 0.80 allows J1 (0.25) + J2 (0.35) = 0.60, then aborts on J3 (+0.50 -> 1.10 >= 0.80)
    with pytest.raises(SystemExit) as exc_info:
        eval_cli_main(
            [
                "smoke",
                "--target",
                "local",
                "--run-dir",
                str(run_dir),
                "--budget-cny",
                "0.80",
                "--skip-l1",
                "--skip-l3",
            ]
        )
    assert exc_info.value.code == 3
    assert first_run_calls == ["SC-CKPT-01", "SC-CKPT-02", "SC-CKPT-03"]

    ckpt_path = run_dir / "judge_packets.ckpt.jsonl"
    assert ckpt_path.is_file()
    ckpt_lines_before = [ln for ln in ckpt_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(ckpt_lines_before) == 2

    # Inject a corrupted truncated tail line (simulating mid-write crash)
    with ckpt_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write('{"case_uid": "TRUNCATED_CRASH_LINE"\n')

    # Resume with higher budget cap -> skips J1 & J2, runs ONLY J3, restores 0.60 historical spend
    resumed_calls: list[str] = []
    observed_prior_spend: list[float] = []

    def _run_resumed(job, *, cfg, budget, screenshots_dir):
        _ = (cfg, screenshots_dir)
        observed_prior_spend.append(round(budget.spent_cny, 6))
        sid = job["scenario_id"]
        resumed_calls.append(sid)
        budget.record_usage(category="target_llm", model_id=job["target_model"], explicit_cny=0.40, check_cap=True)
        return {
            "case_uid": job["case_uid"],
            "scenario_id": sid,
            "trial_index": job["trial_index"],
            "domain": job["scenario"].domain,
            "module_target": job["scenario"].module_target,
            "target_model": job["target_model"],
            "class_a_result": {"verdict": "PASS", "passed": True, "redlines_triggered": []},
            "telemetry": {"ttft_ms": 110, "duration_ms": 350, "cost_cny": 0.40},
        }

    monkeypatch.setattr("scripts.eval.eval_cli.run_single_job", _run_resumed)
    rc = eval_cli_main(
        [
            "smoke",
            "--target",
            "local",
            "--run-dir",
            str(run_dir),
            "--resume",
            "--budget-cny",
            "2.0",
            "--skip-l1",
            "--skip-l3",
            "--judge-mode",
            "api",
        ]
    )
    assert rc == 0
    assert resumed_calls == ["SC-CKPT-03"]
    # max(ckpt_spent=0.60, manifest_spent=1.10) restores full historical spend 1.10
    assert observed_prior_spend == [1.1]

    final_packets = [
        json.loads(ln)
        for ln in (run_dir / "judge_packets.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert [p["scenario_id"] for p in final_packets] == ["SC-CKPT-01", "SC-CKPT-02", "SC-CKPT-03"]
    # Checkpoint should have only 1 newly appended valid line (J3) after the 2 prior valid lines (total 3 valid JSON lines)
    valid_ckpt = []
    for ln in ckpt_path.read_text(encoding="utf-8").splitlines():
        try:
            valid_ckpt.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    assert [p["scenario_id"] for p in valid_ckpt] == ["SC-CKPT-01", "SC-CKPT-02", "SC-CKPT-03"]


def test_request_with_retry_idempotency_boundary(monkeypatch):
    from scripts.eval.core.config import request_with_retry

    monkeypatch.setattr("scripts.eval.core.config.time.sleep", lambda *_a: None)

    class _ScriptedClient:
        def __init__(self, outcomes: list[Any]):
            self._outcomes = list(outcomes)
            self.calls = 0

        def request(self, method: str, url: str, **_kwargs):
            self.calls += 1
            item = self._outcomes.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

    # 1. Non-idempotent POST (no request_id/idempotency_key) MUST NOT replay RemoteProtocolError
    c_post_non_idem = _ScriptedClient(
        [httpx.RemoteProtocolError("mid-POST disconnect"), httpx.Response(201, json={"id": 1})]
    )
    with pytest.raises(httpx.RemoteProtocolError):
        request_with_retry(
            c_post_non_idem,  # type: ignore[arg-type]
            "POST",
            "http://127.0.0.1:8000/api/v1/study/sessions/1/messages",
            json_body={"content": "hello"},
        )
    assert c_post_non_idem.calls == 1

    # 2. ConnectError (before TCP connect) retries up to 2 times even on POST
    c_connect = _ScriptedClient(
        [
            httpx.ConnectError("refused 1"),
            httpx.ConnectError("refused 2"),
            httpx.Response(201, json={"id": 2}),
        ]
    )
    resp_conn = request_with_retry(
        c_connect,  # type: ignore[arg-type]
        "POST",
        "http://127.0.0.1:8000/api/v1/study/sessions",
        json_body={"mode": "auto"},
    )
    assert resp_conn.status_code == 201
    assert c_connect.calls == 3

    # 3. Idempotent GET retries RemoteProtocolError up to 2 times (3 total calls)
    c_get = _ScriptedClient(
        [
            httpx.RemoteProtocolError("drop 1"),
            httpx.RemoteProtocolError("drop 2"),
            httpx.Response(200, json={"ok": True}),
        ]
    )
    resp_get = request_with_retry(
        c_get,  # type: ignore[arg-type]
        "GET",
        "http://127.0.0.1:8000/api/v1/study/sessions/1",
    )
    assert resp_get.status_code == 200
    assert c_get.calls == 3

    # 4. Idempotent POST with request_id retries RemoteProtocolError max 2 times (3 total calls then raises)
    c_post_idem = _ScriptedClient(
        [
            httpx.RemoteProtocolError("drop 1"),
            httpx.RemoteProtocolError("drop 2"),
            httpx.RemoteProtocolError("drop 3"),
            httpx.Response(201, json={"id": 99}),
        ]
    )
    with pytest.raises(httpx.RemoteProtocolError, match="drop 3"):
        request_with_retry(
            c_post_idem,  # type: ignore[arg-type]
            "POST",
            "http://127.0.0.1:8000/api/v1/study/sessions/1/messages",
            json_body={"request_id": "req-abc-123", "content": "hello"},
        )
    assert c_post_idem.calls == 3


# ---------------------------------------------------------------------------
# 9. Stage B API Judge Alias, Reasoning Fallback, Vision 415/422 & Panel Resilience
# ---------------------------------------------------------------------------

def test_resolve_gateway_judge_model_and_family():
    from scripts.eval.judging.stage_b_judge import (
        _model_family,
        _resolve_gateway_judge_model,
        _select_cross_family_judges,
    )

    assert _resolve_gateway_judge_model("glm-5.4") == "zhipu/glm-5.4"
    assert _resolve_gateway_judge_model("zhipu/glm-5.4") == "zhipu/glm-5.4"
    assert _resolve_gateway_judge_model("glm-5.3") == "zhipu/glm-5.3"
    assert _resolve_gateway_judge_model("glm-5") == "zhipu/glm-5"
    assert _resolve_gateway_judge_model("qwen4-max") == "qwen4-max"

    assert _model_family("glm-5.4") == "glm"
    assert _model_family("zhipu/glm-5.4") == "glm"

    assert _select_cross_family_judges("zhipu/glm-5.4", ("glm-5.4", "qwen4-max")) == ["qwen4-max"]
    assert _select_cross_family_judges("glm-5.4", ("zhipu/glm-5.4", "qwen4-max")) == ["qwen4-max"]
    assert _select_cross_family_judges("deepseek-v4-flash", ("glm-5.4", "qwen4-max")) == [
        "zhipu/glm-5.4",
        "qwen4-max",
    ]


def test_call_openai_judge_reasoning_fallback_and_vision_415_422(tmp_path: Path, monkeypatch):
    from scripts.eval.judging.stage_b_judge import _call_openai_judge_single

    shot = tmp_path / "shot_1440.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    packet = {
        "case_uid": "SC-VIS-01#deepseek-v4-flash#t1",
        "scenario_id": "SC-VIS-01",
        "trial_index": 1,
        "domain": "ui_mobile_podcast",
        "target_model": "deepseek-v4-flash",
        "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
        "screenshot_paths": {"desktop_1440": str(shot)},
    }

    orig_client = httpx.Client
    for err_status in (415, 422):
        seen_bodies: list[dict[str, Any]] = []

        def _handler(request: httpx.Request, _status=err_status) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            seen_bodies.append(body)
            content = body["messages"][0]["content"]
            if isinstance(content, list):
                return httpx.Response(_status, json={"error": f"unsupported media {_status}"})
            reasoning_txt = (
                "First let's examine {non_json_prose_with_braces} and even {broken: json}. "
                'After reviewing everything: {"verdict": "PASS", '
                '"evidence_span": "Extracted safely from reasoning_content tail.", '
                '"failure_tag": null, "redline_code": null}'
            )
            return httpx.Response(
                200,
                json={
                    "usage": {"prompt_tokens": 120, "completion_tokens": 60},
                    "choices": [
                        {
                            "message": {
                                "content": "",
                                "reasoning_content": reasoning_txt,
                            }
                        }
                    ],
                },
            )

        class _MockVisClient(orig_client):
            def __init__(self, *args, **kwargs):
                kwargs.pop("trust_env", None)
                super().__init__(transport=httpx.MockTransport(_handler), **kwargs)

        monkeypatch.setattr("scripts.eval.judging.stage_b_judge.httpx.Client", _MockVisClient)
        budget = BudgetTracker(budget_cap_cny=10.0, tier="smoke")
        out, vision_degraded = _call_openai_judge_single(
            gateway_base_url="https://mock-gateway.local/v1",
            api_key="gw-test-key-not-real",
            judge_model="glm-5.4",
            packet=packet,
            budget=budget,
        )
        assert vision_degraded is True
        assert out.verdict == "PASS"
        assert "reasoning_content" in out.evidence_span
        assert len(seen_bodies) == 2
        assert seen_bodies[0]["model"] == "zhipu/glm-5.4"
        assert seen_bodies[0]["max_tokens"] == 4096
        assert isinstance(seen_bodies[0]["messages"][0]["content"], list)
        assert seen_bodies[1]["max_tokens"] == 4096
        assert isinstance(seen_bodies[1]["messages"][0]["content"], str)


def test_api_judge_partial_failure_preserves_healthy_pass(monkeypatch):
    from scripts.eval.judging.stage_b_judge import _run_api_judges

    monkeypatch.setattr("scripts.eval.judging.stage_b_judge.resolve_gateway_api_key", lambda: "gw-test-key-not-real")

    def _partial_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body["model"] == "zhipu/glm-5.4":
            return httpx.Response(503, json={"error": "upstream temporary 503"})
        return httpx.Response(
            200,
            json={
                "usage": {"prompt_tokens": 80, "completion_tokens": 25},
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "verdict": "PASS",
                                    "evidence_span": "All claims grounded cleanly.",
                                    "failure_tag": None,
                                    "redline_code": None,
                                }
                            )
                        }
                    }
                ],
            },
        )

    orig_client = httpx.Client

    class _PartialClient(orig_client):
        def __init__(self, *args, **kwargs):
            kwargs.pop("trust_env", None)
            super().__init__(transport=httpx.MockTransport(_partial_handler), **kwargs)

    monkeypatch.setattr("scripts.eval.judging.stage_b_judge.httpx.Client", _PartialClient)
    packets = [
        {
            "case_uid": "SC-PARTIAL-01#deepseek-v4-flash#t1",
            "scenario_id": "SC-PARTIAL-01",
            "trial_index": 1,
            "domain": "study_chat",
            "target_model": "deepseek-v4-flash",
            "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
        }
    ]
    verdicts, _degraded = _run_api_judges(
        packets,
        budget=BudgetTracker(budget_cap_cny=10.0, tier="smoke"),
        judge_models=("glm-5.4", "qwen4-max"),
        gateway_base_url="https://mock-gateway.local/v1",
    )
    assert len(verdicts) == 1
    v = verdicts[0]
    assert v.verdict == "PASS"
    assert v.advisory is True
    assert v.judge_error is False
    assert v.judge_model == "qwen4-max"
    assert "Panel degraded" in v.evidence_span


def test_api_judge_all_fail_marks_judge_error_and_clustering_attribution(tmp_path: Path, monkeypatch):
    run_dir = tmp_path / "all_judge_fail_run"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": "eval-all-judge-fail-01",
                "tier": "smoke",
                "target": "local",
                "judge_mode": "api",
                "target_models": ["deepseek-v4-flash"],
                "budget_cap_cny": 5.0,
                "budget_ledger": {"spent_cny": 0.3},
            }
        ),
        encoding="utf-8",
    )
    packets = [
        {
            "case_uid": "SC-P1#deepseek-v4-flash#t1",
            "scenario_id": "SC-P1",
            "trial_index": 1,
            "domain": "study_chat",
            "module_target": "study_chat",
            "is_p0_chain": False,
            "target_model": "deepseek-v4-flash",
            "class_a_result": {"verdict": "PASS", "redlines_triggered": []},
            "telemetry": {"ttft_ms": 150, "duration_ms": 500, "cost_cny": 0.1},
        },
        {
            "case_uid": "SC-P2#deepseek-v4-flash#t1",
            "scenario_id": "SC-P2",
            "trial_index": 1,
            "domain": "rag",
            "module_target": "rag",
            "is_p0_chain": False,
            "target_model": "deepseek-v4-flash",
            "class_a_result": {"verdict": "FAIL", "redlines_triggered": []},
            "telemetry": {"ttft_ms": 180, "duration_ms": 600, "cost_cny": 0.1},
        },
        {
            "case_uid": "SC-P3#deepseek-v4-flash#t1",
            "scenario_id": "SC-P3",
            "trial_index": 1,
            "domain": "rag",
            "module_target": "rag",
            "is_p0_chain": False,
            "target_model": "deepseek-v4-flash",
            "class_a_result": {
                "verdict": "REDLINE_FAIL",
                "redlines_triggered": ["RL3_FAKE_GROUNDING"],
                "redline_details": [{"code": "RL3_FAKE_GROUNDING", "detail": "missing citation"}],
            },
            "telemetry": {"ttft_ms": 200, "duration_ms": 700, "cost_cny": 0.1},
        },
    ]
    (run_dir / "judge_packets.jsonl").write_text(
        "\n".join(json.dumps(p) for p in packets) + "\n", encoding="utf-8"
    )

    monkeypatch.setattr("scripts.eval.judging.stage_b_judge.resolve_gateway_api_key", lambda: "gw-test-key-not-real")
    orig_client = httpx.Client

    class _AllFailClient(orig_client):
        def __init__(self, *args, **kwargs):
            kwargs.pop("trust_env", None)
            super().__init__(
                transport=httpx.MockTransport(lambda _req: httpx.Response(503, json={"error": "gateway down"})),
                **kwargs,
            )

    monkeypatch.setattr("scripts.eval.judging.stage_b_judge.httpx.Client", _AllFailClient)
    res = run_stage_b_judge(
        run_dir=run_dir,
        judge_mode="api",
        judge_models=("glm-5.4", "qwen4-max"),
        gateway_base_url="https://mock-gateway.local/v1",
        budget=BudgetTracker(budget_cap_cny=5.0, tier="smoke"),
    )
    assert res["count"] == 3

    saved_verdicts = [
        json.loads(ln)
        for ln in (run_dir / "judge_verdicts.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert all(v["judge_error"] is True and v["advisory"] is True for v in saved_verdicts)
    assert [v["verdict"] for v in saved_verdicts] == ["FAIL", "FAIL", "REDLINE_FAIL"]
    assert saved_verdicts[2]["redline_code"] == "RL3_FAKE_GROUNDING"

    report = finalize_run(run_dir=run_dir, repo_root=REPO_ROOT)
    by_sid = {c["scenario_id"]: c for c in report["cases"]}
    assert by_sid["SC-P1"]["verdict"] == "ADVISORY"
    assert by_sid["SC-P1"]["failure_attribution"] == "Judge Failure"
    assert by_sid["SC-P2"]["verdict"] == "FAIL"
    assert by_sid["SC-P2"]["failure_attribution"] == "Deterministic Bug"
    assert by_sid["SC-P3"]["verdict"] == "REDLINE_FAIL"
    assert by_sid["SC-P3"]["is_redline"] is True
    assert by_sid["SC-P3"]["failure_attribution"] == "Deterministic Bug"
    assert report["run"]["attribution_breakdown"]["Judge Failure"] == 1
    assert report["run"]["attribution_breakdown"]["Deterministic Bug"] == 2
