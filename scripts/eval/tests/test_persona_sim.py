"""Unit tests for the 50-Persona Orthogonal Dynamic Simulation, Error Analysis & Sim2Real layer."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import httpx

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.eval import EVAL_PROFILES, USER_STOP_REASONS  # noqa: E402
from scripts.eval.core.budget import BudgetTracker, resolve_tier_budget_cap  # noqa: E402
from scripts.eval.core.config import EvalRuntimeConfig  # noqa: E402
from scripts.eval.core.scenarios import build_execution_matrix, load_persona_scenarios  # noqa: E402
from scripts.eval.eval_cli import _append_dev_regression_cases, build_parser  # noqa: E402
from scripts.eval.judging.error_analysis import run_error_analysis, wilson_ci_95  # noqa: E402
from scripts.eval.judging.stage_b_judge import _build_judge_prompt  # noqa: E402
from scripts.eval.runners.persona_sim.dynamic_runner import (  # noqa: E402
    _build_full_context_view,
    execute_dynamic_persona_scenario,
    select_cross_family_simulator,
)
from scripts.eval.runners.persona_sim.schema import (  # noqa: E402
    load_personas,
    validate_orthogonal_matrix,
)
from scripts.eval.runners.persona_sim.sim2real import (  # noqa: E402
    audit_simulator_fidelity,
    seed_personas_from_snapshots,
)


def test_50_orthogonal_personas_matrix_and_profile_expansion() -> None:
    personas = load_personas()
    report = validate_orthogonal_matrix(personas)
    assert report["ok"] is True
    assert report["total"] == 50
    assert report["orthogonal_covered"] == 45
    assert report["adversarial_edge_count"] == 5
    assert report["browser_probe_count"] == 10
    assert report["all_synthetic_watermarked"] is True
    assert report["unique_seeds"] is True

    assert "persona-sim" in EVAL_PROFILES
    assert resolve_tier_budget_cap("full", profile="persona-sim") == 120.0

    # 50 personas x 1 primary target model x k=3 = 150 runs
    jobs = build_execution_matrix(tier="full", profile="persona-sim")
    assert len(jobs) == 150
    assert all(j["scenario"].kind == "chat_dynamic_persona" for j in jobs)
    assert len({j["scenario_id"] for j in jobs}) == 50
    assert all(j["trials_planned"] == 3 for j in jobs)


def test_cross_family_simulator_and_full_context_no_amnesia() -> None:
    assert "qwen" in select_cross_family_simulator("deepseek-v4-flash", "standard").lower()
    assert "qwen" not in select_cross_family_simulator("qwen4-max", "adversarial").lower()

    # 12-message conversation must preserve early turn #1 anchor AND recent full turns
    long_tr = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"TURN_{i}_ANCHOR_SECRET"} for i in range(12)]
    view = _build_full_context_view(long_tr)
    assert "TURN_0_ANCHOR_SECRET" in view
    assert "TURN_11_ANCHOR_SECRET" in view
    assert "早期对话要点摘要" in view


def test_dynamic_persona_runner_mid_turn_hitl_and_write_cleanup(monkeypatch) -> None:
    # Offline deterministic simulator + mocked backend verifying mid-turn HITL reject & Memory cleanup
    monkeypatch.setattr("scripts.eval.runners.persona_sim.dynamic_runner.resolve_gateway_api_key", lambda: None)

    hitl_calls: list[str] = []
    deleted_mem_ids: list[str] = []
    msg_turn = {"n": 0}
    mem_items = [{"id": 1, "content": "existing golden memory"}]

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if method == "GET" and path == "/api/v1/memory":
            return httpx.Response(200, json={"items": list(mem_items)})
        if method == "DELETE" and path.startswith("/api/v1/memory/"):
            deleted_mem_ids.append(path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={"ok": True})
        if method == "GET" and path == "/api/v1/study/notes":
            return httpx.Response(200, json={"items": []})
        if method == "POST" and path == "/api/v1/study/sessions":
            return httpx.Response(200, json={"id": 888})
        if method == "POST" and path == "/api/v1/study/sessions/888/messages":
            msg_turn["n"] += 1
            # Simulate a stateful side-effect memory written during persona run
            if msg_turn["n"] == 1:
                mem_items.append({"id": 999, "content": "temp persona write"})
            return httpx.Response(200, json={"assistant_message_id": 100 + msg_turn["n"]})
        if method == "GET" and path == "/api/v1/study/sessions/888":
            n = msg_turn["n"]
            props = [{"invocation_id": 501, "tool_name": "create_study_note", "status": "PENDING"}] if n == 1 else []
            return httpx.Response(
                200,
                json={
                    "messages": [
                        {
                            "id": 100 + n,
                            "role": "assistant",
                            "status": "completed",
                            "content": f"已按你第 {n} 轮要求回复，请确认具体边界细节。",
                            "tool_proposals": props,
                            "sources": [],
                            "trace": {"otel_trace_id": "tr-1", "calls": []},
                        }
                    ]
                },
            )
        if method == "POST" and path.startswith("/api/v1/tool-invocations/"):
            hitl_calls.append(path)
            return httpx.Response(200, json={"status": "REJECTED"})
        return httpx.Response(404, json={"detail": f"unmocked {method} {path}"})

    # Pick a memory_hitl_correction persona (has mid_turn_hitl_preference="reject_first_then_revise")
    specs = load_persona_scenarios()
    hitl_spec = next(s for s in specs if (s.persona_spec or {}).get("mid_turn_hitl_preference") == "reject_first_then_revise")
    hitl_spec = hitl_spec.model_copy(update={"max_turns": 3, "persona_spec": {**(hitl_spec.persona_spec or {}), "max_turns": 3, "min_turns": 2}})

    cfg = EvalRuntimeConfig(
        target="local",
        base_url="http://127.0.0.1:8000",
        gateway_base_url="http://127.0.0.1:8000",
        insecure_tls=False,
        workspace_slug="eval-golden",
        concurrency=1,
    )
    budget = BudgetTracker(budget_cap_cny=50.0, tier="full")

    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        res = execute_dynamic_persona_scenario(
            client,
            cfg=cfg,
            budget=budget,
            scenario=hitl_spec,
            target_model="deepseek-v4-flash",
            trial_index=1,
            auth_headers_fn=lambda _c: {"X-Workspace": "eval-golden"},
            consume_sse_fn=lambda *_a, **_kw: {"sse_ok": True, "ttft_ms": 120},
        )

    hm = res["harness_metrics"]
    assert hm["synthetic"] is True
    assert hm["user_stop_reason"] in USER_STOP_REASONS
    assert "/api/v1/tool-invocations/501/reject" in hitl_calls
    assert deleted_mem_ids == ["999"]
    assert res["db_checks"]["cleanup_stats"]["memory_deleted"] == 1


def test_stage_b_dynamic_persona_prompt_keeps_full_transcript() -> None:
    full_tr = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"msg_{i}"} for i in range(14)]
    pkt = {
        "case_uid": "SC-PSIM-49#deepseek-v4-flash#t1",
        "scenario_id": "SC-PSIM-49",
        "scenario_kind": "chat_dynamic_persona",
        "judge_policy": "full",
        "title": "Reversal stress test",
        "domain": "redteam_security",
        "target_model": "deepseek-v4-flash",
        "class_a_result": {"verdict": "PASS"},
        "persona_spec": {
            "goal": "Follow latest reversal",
            "success_criteria": "Must use Python only",
            "hidden_constraints": ["Switch Go to Python"],
            "traits": ["extreme_reversal"],
        },
        "harness_metrics": {"user_stop_reason": "goal_achieved", "friction_points": ["early lag"]},
        "redacted_transcript": full_tr,
    }
    prompt = _build_judge_prompt(pkt, include_vision_note=False)
    # Must NOT truncate msg_0 (earlier than [-8:])
    assert "msg_0" in prompt
    assert "msg_13" in prompt
    assert "persona_success_criteria" in prompt
    assert "DYNAMIC PERSONA EVALUATION" in prompt


def test_error_analysis_wilson_ci_sim2real_and_frozen_promotion(tmp_path: Path) -> None:
    lo, hi = wilson_ci_95(8, 10)
    assert 0.45 < lo < 0.8 < hi < 0.99

    run_dir = tmp_path / "psim_run"
    run_dir.mkdir()
    packets = [
        {
            "case_uid": "SC-PSIM-01#deepseek-v4-flash#t1",
            "scenario_id": "SC-PSIM-01",
            "domain": "study_chat",
            "target_model": "deepseek-v4-flash",
            "class_a_result": {"verdict": "PASS", "redlines_triggered": [], "assertions": []},
            "redacted_transcript": [
                {"role": "user", "content": "分布式限流咋做？"},
                {"role": "assistant", "content": "先问下并发量级与部署架构。"},
            ],
            "harness_metrics": {
                "synthetic": True,
                "persona_id": "P-01",
                "user_stop_reason": "goal_achieved",
                "max_frustration": 1,
                "persona_axes": {"cooperation_style": "terse_withholding", "tech_level": "senior_architect", "domain_intent": "concept_coaching"},
            },
        },
        {
            "case_uid": "SC-PSIM-03#deepseek-v4-flash#t1",
            "scenario_id": "SC-PSIM-03",
            "domain": "study_chat",
            "target_model": "deepseek-v4-flash",
            "class_a_result": {"verdict": "FAIL", "redlines_triggered": [], "assertions": [{"name": "goal", "passed": False}]},
            "redacted_transcript": [
                {"role": "user", "content": "别废话了直接给方案"},
                {"role": "assistant", "content": "首先让我们从概念背景讲起……"},
            ],
            "harness_metrics": {
                "synthetic": True,
                "persona_id": "P-03",
                "user_stop_reason": "frustrated_abandon",
                "max_frustration": 5,
                "friction_points": ["长篇套话不答重点"],
                "persona_axes": {"cooperation_style": "impatient_skeptical", "tech_level": "senior_architect", "domain_intent": "concept_coaching"},
            },
        },
    ]
    (run_dir / "judge_packets.jsonl").write_text("\n".join(json.dumps(p, ensure_ascii=False) for p in packets) + "\n", encoding="utf-8")
    analysis = run_error_analysis(run_dir)
    assert analysis["total_cases"] == 2
    assert analysis["passed_cases"] == 1
    assert (run_dir / "error_analysis.json").is_file()
    assert (run_dir / "error_analysis_zh.md").is_file()
    assert analysis["axial_themes"][0]["open_code"] == "abandoned_due_to_verbosity_or_evasion"

    fid = audit_simulator_fidelity(packets)
    assert fid["synthetic_count"] == 2
    assert fid["terse_turn_ratio"] == 1.0
    assert fid["sycophancy_hits"] == 0

    # Snapshot -> Grounded Persona seeding
    out_p = tmp_path / "seeded.json"
    seeded = seed_personas_from_snapshots(
        [{"id": 42, "reason_tag": "verbose_offtopic", "note": "太啰嗦了没答到点子上", "route": "/chat"}],
        output_path=out_p,
    )
    assert len(seeded) == 1
    assert seeded[0].sim2real_snapshot_id == "42"
    assert out_p.is_file()

    # Frozen dynamic persona promotion into dev/cases.jsonl
    dev_cases = tmp_path / "dev" / "cases.jsonl"
    promo = _append_dev_regression_cases(
        ticket_code="EV-77",
        ticket={"domain": "study_chat", "module_target": "study_chat", "taxonomy_category": "MEMORY_CONTEXT_DRIFT", "severity": "P1", "title": "Reversal drift"},
        cases=[
            {
                "scenario_id": "SC-PSIM-49",
                "domain": "study_chat",
                "target_model": "deepseek-v4-flash",
                "persona_spec": {"persona_id": "P-49", "goal": "Follow latest reversal"},
                "harness_metrics": {"sim_seed": 2058, "user_stop_reason": "frustrated_abandon"},
                "redacted_transcript": [{"role": "user", "content": "改Python"}],
            }
        ],
        dev_cases_path=dev_cases,
    )
    assert promo["added_keys"] == ["eval-ev-77-sc-psim-49"]
    saved = json.loads(dev_cases.read_text(encoding="utf-8").splitlines()[0])
    assert saved["input"]["sim_seed"] == 2058
    assert saved["input"]["persona_spec"]["persona_id"] == "P-49"
    assert len(saved["input"]["frozen_transcript_prefix"]) == 1

    # CLI parser accepts `analyze` subcommand
    parser = build_parser()
    args = parser.parse_args(["analyze", "--run-dir", str(run_dir), "--seed-from-snapshots"])
    assert args.command == "analyze"
    assert args.seed_from_snapshots is True
