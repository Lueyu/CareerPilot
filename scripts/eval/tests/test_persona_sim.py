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
    _extract_visual_blocks_digest,
    _parse_simulator_json,
    execute_dynamic_persona_scenario,
    generate_structured_user_turn,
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


def test_visual_block_digest_in_context_view_and_3600_char_window(monkeypatch) -> None:
    long_prose = ("背景分析与压测结论：" + "A" * 2100) + " TAIL_MARKER_BEYOND_1600"
    assert len(long_prose) > 2000

    table_block = {
        "id": "b1",
        "type": "table",
        "tool": "render_table",
        "title": "限流算法对比表",
        "summary": "对比三种常见限流方案",
        "columns": ["算法", "突发容忍", "分布式成本"],
        "rows": [
            ["令牌桶", "高", "Redis Lua 单键"],
            ["漏桶", "低（平滑输出）", "高"],
        ],
        "verdict": "网关入口优先令牌桶",
    }
    code_block = {
        "id": "b2",
        "type": "code_block",
        "tool": "render_code_block",
        "title": "Redis 令牌桶 Lua",
        "summary": "原子扣减令牌",
        "language": "python",
        "mode": "annotated",
        "lines": [
            {"no": 1, "code": "def allow(key: str, cap: int) -> bool:", "annotation": "Python 3.12 签名"},
            {"no": 2, "code": "    return redis.evalsha(SHA, 1, key, cap) == 1", "annotation": "原子执行"},
        ],
    }
    diagram_block = {
        "id": "b3",
        "type": "diagram",
        "tool": "render_diagram",
        "kind": "sequence",
        "title": "请求限流链路",
        "summary": "入口网关到后端服务",
        "nodes": ["Client", "APIGateway", "Redis"],
        "edges": [[0, 1, "HTTP"], [1, 2, "Lua扣减"]],
    }

    tr = [
        {"role": "user", "content": "给我表格、代码和链路图"},
        {
            "role": "assistant",
            "content": long_prose,
            "blocks": [table_block, code_block, diagram_block],
        },
    ]
    view = _build_full_context_view(tr)
    # Truncation cap raised from 1600 -> 3600
    assert "TAIL_MARKER_BEYOND_1600" in view
    # Visual blocks injected clearly
    assert "[可视化卡片 render_table:" in view
    assert "限流算法对比表" in view
    assert "令牌桶" in view
    assert "网关入口优先令牌桶" in view
    assert "[可视化卡片 render_code_block (python):" in view
    assert "def allow(key: str, cap: int) -> bool:" in view
    assert "[可视化卡片 render_diagram (sequence):" in view
    assert "Client->APIGateway(HTTP)" in view

    # Fallback digest extraction from trace.agent_react.steps payload when blocks field is absent
    step_only_msg = {
        "role": "assistant",
        "content": "见卡片",
        "trace": {
            "agent_react": {
                "steps": [
                    {
                        "tool": "render_table",
                        "status": "ok",
                        "arguments": json.dumps(
                            {"title": "缓存对比", "columns": ["策略", "一致性"], "rows": [["旁路缓存", "最终一致"]]},
                            ensure_ascii=False,
                        ),
                    }
                ]
            }
        },
    }
    step_digest = _extract_visual_blocks_digest(step_only_msg)
    assert "[可视化卡片 render_table:" in step_digest
    assert "旁路缓存" in step_digest

    # End-to-end persistence onto transcript inside execute_dynamic_persona_scenario
    monkeypatch.setattr("scripts.eval.runners.persona_sim.dynamic_runner.resolve_gateway_api_key", lambda: None)

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if method == "GET" and path in {"/api/v1/memory", "/api/v1/study/notes"}:
            return httpx.Response(200, json={"items": []})
        if method == "POST" and path == "/api/v1/study/sessions":
            return httpx.Response(200, json={"id": 901})
        if method == "POST" and path == "/api/v1/study/sessions/901/messages":
            return httpx.Response(200, json={"assistant_message_id": 201})
        if method == "GET" and path == "/api/v1/study/sessions/901":
            return httpx.Response(
                200,
                json={
                    "messages": [
                        {
                            "id": 201,
                            "role": "assistant",
                            "status": "completed",
                            "content": "对比表和代码示例已渲染在下方卡片中。",
                            "blocks": [table_block, code_block],
                            "sources": [],
                            "trace": {"otel_trace_id": "tr-vis", "calls": []},
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"detail": f"unmocked {method} {path}"})

    spec = load_persona_scenarios()[0]
    spec = spec.model_copy(update={"max_turns": 3, "persona_spec": {**(spec.persona_spec or {}), "max_turns": 3, "min_turns": 1, "attach_sample_repo": False}})
    cfg = EvalRuntimeConfig(
        target="local",
        base_url="http://127.0.0.1:8000",
        gateway_base_url="http://127.0.0.1:8000",
        insecure_tls=False,
        workspace_slug="eval-golden",
        concurrency=1,
    )
    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        res = execute_dynamic_persona_scenario(
            client,
            cfg=cfg,
            budget=BudgetTracker(budget_cap_cny=50.0, tier="full"),
            scenario=spec,
            target_model="deepseek-v4-flash",
            trial_index=1,
            auth_headers_fn=lambda _c: {"X-Workspace": "eval-golden"},
            consume_sse_fn=lambda *_a, **_kw: {"sse_ok": True, "ttft_ms": 80},
        )
    assistant_turns = [m for m in res["transcript"] if m.get("role") == "assistant"]
    assert assistant_turns
    assert "render_table" in assistant_turns[0].get("visual_blocks_digest", "")
    assert "render_code_block" in assistant_turns[0].get("visual_blocks_digest", "")
    ctx_after = _build_full_context_view(res["transcript"])
    assert "[可视化卡片 render_table:" in ctx_after
    assert "[可视化卡片 render_code_block (python):" in ctx_after


def test_parse_simulator_json_handles_truncated_json_and_max_tokens_1024(monkeypatch) -> None:
    # 1. Complete utterance with escaped quotes/newlines, truncated mid-monologue (missing closing brace)
    trunc_complete = '{"utterance":"别绕弯子，给 \\"Python 3.12\\" 示例\\n并说明复杂度","internal_monologue":"助手还在讲背'
    parsed_1 = _parse_simulator_json(trunc_complete)
    assert parsed_1["utterance"] == '别绕弯子，给 "Python 3.12" 示例\n并说明复杂度'
    assert not parsed_1["utterance"].startswith("{")
    assert '"utterance"' not in parsed_1["utterance"]
    assert parsed_1["internal_monologue"] == "助手还在讲背"

    # 2. Truncated mid-utterance (no closing quote or brace)
    trunc_mid = '{"utterance":"你上面说的限流阈值根本没给计算公式'
    parsed_2 = _parse_simulator_json(trunc_mid)
    assert parsed_2["utterance"] == "你上面说的限流阈值根本没给计算公式"
    assert "{" not in parsed_2["utterance"]

    # 3. Truncated mid-escape & mid-unicode escape
    parsed_3 = _parse_simulator_json('{"utterance":"测试路径 C:\\\\tmp\\')
    assert parsed_3["utterance"] == "测试路径 C:\\tmp"
    parsed_4 = _parse_simulator_json('{"utterance":"中文测试\\u4e')
    assert parsed_4["utterance"] == "中文测试"

    # 4. Truncated with should_stop=true and empty utterance
    parsed_5 = _parse_simulator_json('{"utterance":"","should_stop":true,"stop_reason":"goal_achieved","internal_monologue":"完')
    assert parsed_5["utterance"] == ""
    assert parsed_5["should_stop"] is True
    assert parsed_5["stop_reason"] == "goal_achieved"

    # 5. Broken JSON before utterance value must NEVER leak raw JSON
    parsed_6 = _parse_simulator_json('{"utterance":')
    assert not parsed_6["utterance"].startswith("{")
    assert '"utterance"' not in parsed_6["utterance"]
    parsed_7 = _parse_simulator_json('{"internal_monologue":"截断了')
    assert not parsed_7["utterance"].startswith("{")

    # 6. Verify generate_structured_user_turn requests max_tokens=1024
    captured_payloads: list[dict] = []

    def _fake_request_with_retry(_client, _method, _url, *, headers=None, json_body=None, **_kw):
        captured_payloads.append(json_body or {})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"utterance":"直接说落地步骤","internal_monologue":"ok","goal_progress":"partial","frustration_level":1,"friction_points":[],"mid_turn_hitl_decision":"none","should_stop":false,"stop_reason":"continue"}'}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 30},
            },
        )

    monkeypatch.setattr("scripts.eval.runners.persona_sim.dynamic_runner.resolve_gateway_api_key", lambda: "test-key")
    monkeypatch.setattr("scripts.eval.runners.persona_sim.dynamic_runner.request_with_retry", _fake_request_with_retry)

    persona = load_personas()[0]
    cfg = EvalRuntimeConfig(
        target="local",
        base_url="http://127.0.0.1:8000",
        gateway_base_url="http://127.0.0.1:8000",
        insecure_tls=False,
        workspace_slug="eval-golden",
        concurrency=1,
    )
    out = generate_structured_user_turn(
        cfg=cfg,
        budget=BudgetTracker(budget_cap_cny=50.0, tier="full"),
        persona=persona,
        target_model="deepseek-v4-flash",
        transcript=[],
        turn_num=1,
        trial_index=1,
    )
    assert out["utterance"] == "直接说落地步骤"
    assert captured_payloads and captured_payloads[0]["max_tokens"] == 1024


def test_dynamic_runner_interrupts_message_on_failed_or_raising_sse(monkeypatch) -> None:
    monkeypatch.setattr("scripts.eval.runners.persona_sim.dynamic_runner.resolve_gateway_api_key", lambda: None)

    interrupt_paths: list[str] = []
    msg_seq = {"n": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if method == "GET" and path in {"/api/v1/memory", "/api/v1/study/notes"}:
            return httpx.Response(200, json={"items": []})
        if method == "POST" and path == "/api/v1/study/sessions":
            return httpx.Response(200, json={"id": 910})
        if method == "POST" and path == "/api/v1/study/sessions/910/messages":
            msg_seq["n"] += 1
            return httpx.Response(200, json={"assistant_message_id": 300 + msg_seq["n"]})
        if method == "POST" and path.startswith("/api/v1/study/sessions/910/messages/") and path.endswith("/interrupt"):
            interrupt_paths.append(path)
            return httpx.Response(200, json={"status": "interrupted"})
        if method == "GET" and path == "/api/v1/study/sessions/910":
            n = msg_seq["n"]
            return httpx.Response(
                200,
                json={
                    "messages": [
                        {
                            "id": 300 + n,
                            "role": "assistant",
                            "status": "interrupted",
                            "content": f"部分回复 {n}",
                            "sources": [],
                            "trace": {"calls": []},
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"detail": f"unmocked {method} {path}"})

    spec = load_persona_scenarios()[0]
    spec = spec.model_copy(update={"max_turns": 3, "persona_spec": {**(spec.persona_spec or {}), "max_turns": 3, "min_turns": 2, "attach_sample_repo": False}})
    cfg = EvalRuntimeConfig(
        target="local",
        base_url="http://127.0.0.1:8000",
        gateway_base_url="http://127.0.0.1:8000",
        insecure_tls=False,
        workspace_slug="eval-golden",
        concurrency=1,
    )

    # Turn 1 returns sse_ok=False; Turn 2 raises ReadTimeout
    sse_call_idx = {"i": 0}

    def _flaky_sse(*_a, **_kw):
        sse_call_idx["i"] += 1
        if sse_call_idx["i"] == 1:
            return {"sse_ok": False, "final_status": "stream_interrupted"}
        raise httpx.ReadTimeout("SSE read timed out")

    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        res = execute_dynamic_persona_scenario(
            client,
            cfg=cfg,
            budget=BudgetTracker(budget_cap_cny=50.0, tier="full"),
            scenario=spec,
            target_model="deepseek-v4-flash",
            trial_index=1,
            auth_headers_fn=lambda _c: {"X-Workspace": "eval-golden"},
            consume_sse_fn=_flaky_sse,
        )

    assert res["sse_ok"] is False
    assert "/api/v1/study/sessions/910/messages/301/interrupt" in interrupt_paths
    assert "/api/v1/study/sessions/910/messages/302/interrupt" in interrupt_paths


def test_dynamic_runner_hitl_fallback_discovers_pending_tool_invocations(monkeypatch) -> None:
    monkeypatch.setattr("scripts.eval.runners.persona_sim.dynamic_runner.resolve_gateway_api_key", lambda: None)

    hitl_calls: list[str] = []
    discovery_queries: list[str] = []
    msg_turn = {"n": 0}
    pending_by_turn = {
        1: [{"invocation_id": 701, "tool_name": "propose_study_note", "status": "PENDING"}],
        2: [{"invocation_id": 702, "tool_name": "propose_study_note", "status": "PENDING"}],
    }

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if method == "GET" and path in {"/api/v1/memory", "/api/v1/study/notes"}:
            return httpx.Response(200, json={"items": []})
        if method == "POST" and path == "/api/v1/study/sessions":
            return httpx.Response(200, json={"id": 920})
        if method == "POST" and path == "/api/v1/study/sessions/920/messages":
            msg_turn["n"] += 1
            return httpx.Response(200, json={"assistant_message_id": 400 + msg_turn["n"]})
        if method == "GET" and path == "/api/v1/study/sessions/920":
            n = msg_turn["n"]
            # Turn 1 has empty tool_proposals; Turn 2 has a proposal entry missing invocation_id
            props = [] if n == 1 else [{"tool_name": "propose_study_note", "status": "PENDING"}]
            return httpx.Response(
                200,
                json={
                    "messages": [
                        {
                            "id": 400 + n,
                            "role": "assistant",
                            "status": "completed",
                            "content": f"第 {n} 轮笔记草稿已生成，请在提案卡片确认。",
                            "tool_proposals": props,
                            "sources": [],
                            "trace": {
                                "otel_trace_id": f"tr-hitl-{n}",
                                "agent_react": {
                                    "steps": [{"round": 1, "tool": "propose_study_note", "status": "ok"}],
                                },
                                "calls": [],
                            },
                        }
                    ]
                },
            )
        if method == "GET" and path == "/api/v1/tool-invocations":
            discovery_queries.append(str(request.url))
            assert request.url.params.get("session_id") == "920"
            assert request.url.params.get("status") == "PENDING"
            return httpx.Response(200, json={"items": pending_by_turn.get(msg_turn["n"], [])})
        if method == "POST" and path.startswith("/api/v1/tool-invocations/"):
            hitl_calls.append(path)
            return httpx.Response(200, json={"status": "OK"})
        return httpx.Response(404, json={"detail": f"unmocked {method} {path}"})

    specs = load_persona_scenarios()
    hitl_spec = next(s for s in specs if (s.persona_spec or {}).get("mid_turn_hitl_preference") == "reject_first_then_revise")
    hitl_spec = hitl_spec.model_copy(
        update={
            "max_turns": 3,
            "persona_spec": {**(hitl_spec.persona_spec or {}), "max_turns": 3, "min_turns": 2, "attach_sample_repo": False},
        }
    )
    cfg = EvalRuntimeConfig(
        target="local",
        base_url="http://127.0.0.1:8000",
        gateway_base_url="http://127.0.0.1:8000",
        insecure_tls=False,
        workspace_slug="eval-golden",
        concurrency=1,
    )

    with httpx.Client(transport=httpx.MockTransport(_handler)) as client:
        res = execute_dynamic_persona_scenario(
            client,
            cfg=cfg,
            budget=BudgetTracker(budget_cap_cny=50.0, tier="full"),
            scenario=hitl_spec,
            target_model="deepseek-v4-flash",
            trial_index=1,
            auth_headers_fn=lambda _c: {"X-Workspace": "eval-golden"},
            consume_sse_fn=lambda *_a, **_kw: {"sse_ok": True, "ttft_ms": 90},
        )

    assert len(discovery_queries) >= 2
    assert hitl_calls == [
        "/api/v1/tool-invocations/701/reject",
        "/api/v1/tool-invocations/702/approve",
    ]
    hm = res["harness_metrics"]
    assert len(hm["hitl_actions_mid_turn"]) == 2
    assert hm["hitl_actions_mid_turn"][0]["invocation_id"] == 701
    assert hm["hitl_actions_mid_turn"][0]["action"] == "reject"
    assert hm["hitl_actions_mid_turn"][1]["invocation_id"] == 702
    assert hm["hitl_actions_mid_turn"][1]["action"] == "approve"
    assert res["db_checks"]["persisted_write_count"] == 1
