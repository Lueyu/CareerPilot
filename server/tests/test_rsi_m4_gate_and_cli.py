"""Tests for RSI Milestone 4: Anti-Fake Offline Eval Gate, Blind Holdout Barrier, Local Zero-Secret CLI & Ledger."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import json
from pathlib import Path
import threading
from urllib.parse import parse_qs, urlparse

import pytest

WORKTREE_ROOT = Path(__file__).resolve().parents[2]
GATE_PATH = WORKTREE_ROOT / "server" / "acceptance" / "rsi_gate.py"
CLI_PATH = WORKTREE_ROOT / "scripts" / "rsi" / "rsi_cli.py"
SKILL_PATH = WORKTREE_ROOT / ".agents" / "skills" / "rsi-flywheel" / "SKILL.md"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rsi_gate = _load_module("rsi_gate_mod", GATE_PATH)
rsi_cli = _load_module("rsi_cli_mod", CLI_PATH)


def _good_baseline() -> dict:
    return {
        "mode": "live",
        "synthetic_transport": False,
        "llm_calls": 20,
        "total_cost_cny": 1.2,
        "p95_latency_ms": 2000,
        "cost_per_turn_cny": 0.020,
        "pytest_passed": True,
        "dev_regression": {"total": 3, "passed": 3},
        "metrics": {"rag_ndcg": 0.78, "trajectory_pass_rate": 0.90},
        "blind_summary": {"manifest_verified": True, "total": 3, "passed": 3, "pass_rate": 1.0, "avg_score": 4.2},
    }


def _good_candidate() -> dict:
    return {
        "mode": "live",
        "synthetic_transport": False,
        "llm_calls": 22,
        "total_cost_cny": 1.35,
        "p95_latency_ms": 2150,  # +7.5% <= +15%
        "cost_per_turn_cny": 0.021,  # +5% <= +15%
        "pytest_passed": True,
        "dev_regression": {"total": 3, "passed": 3},
        "metrics": {"rag_ndcg": 0.84, "trajectory_pass_rate": 0.90},  # +0.06 primary gain, 0 secondary drop
    }


def test_gate_rejects_selftest_synthetic_and_zero_llm_as_not_eligible():
    """Anti-fake rule: selftest, synthetic_transport, or zero llm_calls can NEVER return KEEP."""
    base = _good_baseline()

    for bad_patch in (
        {"mode": "selftest"},
        {"synthetic_transport": True},
        {"llm_calls": 0},
        {"suites": {"trajectory": {"mode": "selftest", "llm_calls": 10}}},
    ):
        cand = {**_good_candidate(), **bad_patch}
        verdict = rsi_gate.evaluate_pareto_gate(base, cand, primary_metric="rag_ndcg")
        assert verdict["verdict"] == "NOT_ELIGIBLE"
        assert verdict["keep"] is False


def test_blind_manifest_integrity_and_zero_case_leakage(tmp_path: Path):
    """Verify real repo blind manifest passes, tampering fails closed, and blind_summary leaks zero text."""
    # 1. Checked-in blind manifest must verify cleanly
    repo_check = rsi_gate.verify_blind_manifest(rsi_gate.DEFAULT_BLIND_DIR)
    assert repo_check["verified"] is True, repo_check

    # 2. Tampering blind cases.jsonl in an isolated directory triggers NOT_ELIGIBLE
    blind_dir = tmp_path / "blind"
    blind_dir.mkdir()
    cases_file = blind_dir / "cases.jsonl"
    cases_file.write_text('{"case_key": "b1", "secret_prompt": "TOP_SECRET_BLIND_PROMPT"}\n', encoding="utf-8")
    (blind_dir / "manifest.sha256").write_text("0" * 64 + "  cases.jsonl\n", encoding="utf-8")

    tamper_check = rsi_gate.verify_blind_manifest(blind_dir)
    assert tamper_check["verified"] is False
    assert tamper_check["reason"] == "blind_manifest_sha256_mismatch"

    tamper_summary = rsi_gate.sanitize_blind_results(
        [{"case_key": "b1", "prompt": "TOP_SECRET_BLIND_PROMPT", "passed": True, "score": 4.5, "rationale": "secret"}],
        manifest_verified=False,
    )
    # Zero leakage of prompt/case_key/rationale
    serialized = json.dumps(tamper_summary)
    assert "TOP_SECRET_BLIND_PROMPT" not in serialized
    assert "b1" not in serialized
    assert "rationale" not in serialized
    assert set(tamper_summary.keys()) == {"manifest_verified", "total", "passed", "pass_rate", "avg_score"}

    verdict = rsi_gate.evaluate_pareto_gate(
        _good_baseline(),
        _good_candidate(),
        primary_metric="rag_ndcg",
        blind_summary=tamper_summary,
    )
    assert verdict["verdict"] == "NOT_ELIGIBLE"
    assert verdict["keep"] is False


def test_pareto_gate_keep_budget_cap_latency_and_secondary_regression(tmp_path: Path):
    """Verify Pareto gate accepts genuine gain and rejects >¥5 spend, latency spike, secondary drop, or dev failure."""
    base = _good_baseline()
    good_blind = {"manifest_verified": True, "total": 3, "passed": 3, "pass_rate": 1.0, "avg_score": 4.3}

    # Genuine KEEP
    ok = rsi_gate.evaluate_pareto_gate(base, _good_candidate(), primary_metric="rag_ndcg", blind_summary=good_blind)
    assert ok["verdict"] == "KEEP" and ok["keep"] is True

    # Spend cap > ¥5.0 -> BUDGET_EXCEEDED
    over_budget = {**_good_candidate(), "total_cost_cny": 5.01}
    b_res = rsi_gate.evaluate_pareto_gate(base, over_budget, primary_metric="rag_ndcg", max_cost_cny=5.0)
    assert b_res["verdict"] == "BUDGET_EXCEEDED" and b_res["keep"] is False

    # P95 latency > +15% -> DISCARD
    slow = {**_good_candidate(), "p95_latency_ms": 2500}
    s_res = rsi_gate.evaluate_pareto_gate(base, slow, primary_metric="rag_ndcg")
    assert s_res["verdict"] == "DISCARD" and any("p95_latency_ratio_exceeded" in r for r in s_res["reasons"])

    # Secondary metric drop > 1pp -> DISCARD
    sec_drop = {**_good_candidate(), "metrics": {"rag_ndcg": 0.85, "trajectory_pass_rate": 0.85}}
    sd_res = rsi_gate.evaluate_pareto_gate(base, sec_drop, primary_metric="rag_ndcg")
    assert sd_res["verdict"] == "DISCARD" and any("secondary_metric_regressed" in r for r in sd_res["reasons"])

    # Dev regression < 100% -> DISCARD
    dev_fail = {**_good_candidate(), "dev_regression": {"total": 3, "passed": 2}}
    df_res = rsi_gate.evaluate_pareto_gate(base, dev_fail, primary_metric="rag_ndcg")
    assert df_res["verdict"] == "DISCARD" and any("dev_regression_failed" in r for r in df_res["reasons"])

    # CLI end-to-end exit code 0 on KEEP
    base_file = tmp_path / "base.json"
    cand_file = tmp_path / "cand.json"
    out_file = tmp_path / "gate_out.json"
    base_file.write_text(json.dumps(base), encoding="utf-8")
    cand_file.write_text(json.dumps(_good_candidate()), encoding="utf-8")
    rc = rsi_gate.main(
        [
            "--baseline",
            str(base_file),
            "--candidate",
            str(cand_file),
            "--primary-metric",
            "rag_ndcg",
            "--output",
            str(out_file),
        ]
    )
    assert rc == 0
    saved = json.loads(out_file.read_text(encoding="utf-8"))
    assert saved["verdict"] == "KEEP"
    assert saved["blind_manifest_verified"] is True


def test_rsi_cli_pull_cursor_triage_cooldown_promote_and_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    """End-to-end test of zero-secret rsi_cli.py: HTTP pull + cursor, cooldown-aware triage, redacted promote & ledger."""
    received_headers: list[dict[str, str]] = []
    received_queries: list[dict[str, list[str]]] = []

    sample_bundle = {
        "schema": "careerpilot.rsi_pull_bundle.v1",
        "next_cursor": "2026-12-04T09:30:00+00:00",
        "current_release_sha": "abc1234",
        "redacted": True,
        "bad_cases": [
            {
                "source": "online_judge",
                "case_key": "judge:study_chat:msg:701",
                "target_kind": "study_chat",
                "overall_score": 1.8,
                "failure_tags": ["hallucination"],
                "rationale": "Fabricated citation with Bearer sk-live-secret999999999999 and test@example.com",
                "snapshot": {"user_query": "Contact 13800138000", "api_key": "sk-proj-secret1234567890"},
            },
            {
                "source": "online_judge",
                "case_key": "judge:study_chat:msg:702",
                "target_kind": "study_chat",
                "overall_score": 2.0,
                "failure_tags": ["tool_loop"],
                "rationale": "Repeated identical search_notes call 4 times",
                "snapshot": {"user_query": "总结笔记"},
            },
            {
                "source": "system_diagnostic",
                "case_key": "diag:study_chat:88",
                "category": "study_chat",
                "outcome": "failed",
                "error_code": "PROMPT_FMT_ERR",
                "repro_excerpt": {"input": {"q": "test"}},
            },
        ],
    }

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            received_headers.append({k.lower(): v for k, v in self.headers.items()})
            received_queries.append(parse_qs(parsed.query))
            body = json.dumps(sample_bundle).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    secret_token = "cp-owner-secret-token-never-print-me"
    monkeypatch.setenv("CAREERPILOT_OWNER_TOKEN", secret_token)
    runs_dir = tmp_path / "rsi_runs"
    ledger_path = tmp_path / "ledger.jsonl"
    dev_cases_path = tmp_path / "dev_cases.jsonl"

    try:
        # 1. First pull saves bundle + cursor and NEVER echoes token
        pull_out = tmp_path / "pull1.json"
        rc1 = rsi_cli.main(
            [
                "--base-url",
                f"http://127.0.0.1:{port}",
                "--runs-dir",
                str(runs_dir),
                "pull",
                "--output",
                str(pull_out),
            ]
        )
        assert rc1 == 0
        stdout1 = capsys.readouterr().out
        assert secret_token not in stdout1
        assert received_headers[0].get("x-api-token") == secret_token
        assert (runs_dir / "cursor.json").is_file()

        # 2. Second pull automatically sends saved `since` cursor
        rc2 = rsi_cli.main(
            ["--base-url", f"http://127.0.0.1:{port}", "--runs-dir", str(runs_dir), "pull"]
        )
        assert rc2 == 0
        capsys.readouterr()
        assert received_queries[1].get("since") == ["2026-12-04T09:30:00+00:00"]

        # 3. Seed ledger: `rag` has 2 consecutive DISCARDED, `prompt` has 1 ROLLED_BACK -> both in COOLDOWN
        for idx, (dom, verdict) in enumerate(
            [("rag", "DISCARDED"), ("rag", "DISCARDED"), ("prompt", "ROLLED_BACK")], start=1
        ):
            rc_l = rsi_cli.main(
                [
                    "--ledger",
                    str(ledger_path),
                    "ledger",
                    "append",
                    "--run-id",
                    f"20261204-0{idx}",
                    "--tier",
                    "tier1_config",
                    "--domain",
                    dom,
                    "--hypothesis",
                    f"Test hypothesis {idx}",
                    "--verdict",
                    verdict,
                ]
            )
            assert rc_l == 0
        capsys.readouterr()

        # Cooldown check returns exit code 2 for cooled domains and 0 for clear domain (`react`)
        assert rsi_cli.main(["--ledger", str(ledger_path), "ledger", "check-cooldown", "--domain", "rag"]) == 2
        assert rsi_cli.main(["--ledger", str(ledger_path), "ledger", "check-cooldown", "--domain", "prompt"]) == 2
        assert rsi_cli.main(["--ledger", str(ledger_path), "ledger", "check-cooldown", "--domain", "react"]) == 0
        capsys.readouterr()

        # 4. Triage skips `rag` & `prompt` (COOLDOWN) and surfaces `react` as Top-1 candidate!
        rc_t = rsi_cli.main(
            ["--ledger", str(ledger_path), "triage", "--input", str(pull_out)]
        )
        assert rc_t == 0
        triage_out = json.loads(capsys.readouterr().out)
        assert set(triage_out["cooldown_domains"].keys()) == {"rag", "prompt"}
        assert [c["target_domain"] for c in triage_out["top_candidates"]] == ["react"]
        assert {c["target_domain"] for c in triage_out["skipped_by_cooldown"]} == {"rag", "prompt"}

        # 5. Promote bad cases: redacts all secrets/PII and deduplicates on second invocation
        rc_p1 = rsi_cli.main(
            ["promote-badcase", "--input", str(pull_out), "--dev-cases", str(dev_cases_path)]
        )
        assert rc_p1 == 0
        p1 = json.loads(capsys.readouterr().out)
        assert len(p1["added"]) == 3
        dev_raw = dev_cases_path.read_text(encoding="utf-8")
        assert "sk-live-secret999999999999" not in dev_raw
        assert "sk-proj-secret1234567890" not in dev_raw
        assert "test@example.com" not in dev_raw
        assert "13800138000" not in dev_raw

        rc_p2 = rsi_cli.main(
            ["promote-badcase", "--input", str(pull_out), "--dev-cases", str(dev_cases_path)]
        )
        assert rc_p2 == 0
        p2 = json.loads(capsys.readouterr().out)
        assert p2["added"] == [] and len(p2["skipped_duplicates"]) == 3

        # 6. Transition without --confirm must refuse cleanly
        with pytest.raises(SystemExit):
            rsi_cli.main(
                [
                    "--base-url",
                    f"http://127.0.0.1:{port}",
                    "experiment",
                    "transition",
                    "--exp-id",
                    "1",
                    "--target-status",
                    "CANARY_10",
                ]
            )

        # 7. Skill file exists with valid frontmatter
        skill_text = SKILL_PATH.read_text(encoding="utf-8")
        assert "name: rsi-flywheel" in skill_text
        assert "evolution_activation_enabled" in skill_text
    finally:
        server.shutdown()
        server.server_close()
