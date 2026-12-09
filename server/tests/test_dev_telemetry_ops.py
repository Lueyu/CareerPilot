"""Tests for owner-only /ops/diagnostics/* analytics, 4-layer detail, Zero-LLM insights & Agent exports."""
from __future__ import annotations

import json
from uuid import uuid4

import httpx
import pytest
from credential_fixtures import enroll_token
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import get_settings
from app.db import get_session
from app.main import app
from app.models import SystemDiagnostic, Workspace


async def _setup(db_session, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "workspace_token_hashes", {})
    monkeypatch.setattr(cfg, "api_token", "owner-" + uuid4().hex)
    await enroll_token(db_session, cfg.api_token)

    # Create a workspace-scoped non-owner token
    non_owner_ws = Workspace(slug=f"user-{uuid4().hex[:8]}", name="Regular User WS")
    db_session.add(non_owner_ws)
    await db_session.commit()

    non_owner_tok = "nonowner-" + uuid4().hex
    await enroll_token(db_session, non_owner_tok, workspace=non_owner_ws.slug)

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)

    async def request_db():
        async with factory() as conn:
            yield conn

    monkeypatch.setitem(app.dependency_overrides, get_session, request_db)
    return db_session, cfg, non_owner_tok, non_owner_ws


@pytest.mark.asyncio
async def test_dev_telemetry_diagnostics_strictly_owner_only(db_session, test_workspace, monkeypatch):
    db, cfg, non_owner_tok, non_owner_ws = await _setup(db_session, monkeypatch)
    try:
        diag = SystemDiagnostic(
            workspace_id=test_workspace.id,
            category=SystemDiagnostic.CATEGORY_EXAM_GENERATION,
            outcome=SystemDiagnostic.OUTCOME_FAILED,
            severity="error",
            error_code="AI_LIVE_GENERATION_INVALID",
            provider="deepseek",
            model="deepseek-chat",
            summary={"failing_fields": ["rubric_points:missing"]},
            repro_payload={"raw": "secret"},
        )
        db.add(diag)
        await db.commit()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture/api/v1") as client:
            endpoints = [
                "/ops/diagnostics/analytics",
                "/ops/diagnostics",
                "/ops/diagnostics/export?format=markdown",
                f"/ops/diagnostics/{diag.id}",
                f"/ops/diagnostics/{diag.id}/export?format=pytest",
            ]
            for ep in endpoints:
                # Unauthenticated -> 401
                r_anon = await client.get(ep)
                assert r_anon.status_code == 401, f"{ep} should reject anon with 401, got {r_anon.status_code}"
                # Authenticated non-owner -> 403
                r_user = await client.get(
                    ep,
                    headers={"X-Api-Token": non_owner_tok, "X-Workspace": non_owner_ws.slug},
                )
                assert r_user.status_code == 403, f"{ep} should reject non-owner with 403, got {r_user.status_code}"
                # Owner -> 200
                r_owner = await client.get(ep, headers={"X-Api-Token": cfg.api_token})
                assert r_owner.status_code == 200, f"{ep} failed for owner: {r_owner.text}"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_dev_telemetry_analytics_repro_detail_and_agent_exports(db_session, test_workspace, monkeypatch):
    db, cfg, _, _ = await _setup(db_session, monkeypatch)
    try:
        await db.execute(SystemDiagnostic.__table__.delete())
        await db.commit()

        d_pass = SystemDiagnostic(
            workspace_id=test_workspace.id,
            source_task_id="task_ok_1",
            category=SystemDiagnostic.CATEGORY_EXAM_GENERATION,
            outcome=SystemDiagnostic.OUTCOME_AI_FIRST_PASS,
            severity="info",
            provider="deepseek",
            model="deepseek-chat",
            prompt_bundle_version="live-exam-prompts-v5",
            duration_ms=4200,
            ttft_ms=650,
            summary={
                "target_count": 4,
                "ai_total_count": 4,
                "bank_filled_count": 0,
                "repairs_applied": ["strip_extra:explanation", "alias:choices->options"],
                "failing_fields": [],
                "finish_reasons": ["stop"],
            },
            repro_payload={"input": {"messages": [{"role": "user", "content": "ok"}]}},
        )
        d_bank = SystemDiagnostic(
            workspace_id=test_workspace.id,
            source_task_id="task_bank_2",
            category=SystemDiagnostic.CATEGORY_EXAM_GENERATION,
            outcome=SystemDiagnostic.OUTCOME_BANK_FALLBACK_PASS,
            severity="warning",
            error_code="AI_LIVE_GENERATION_INVALID",
            provider="deepseek",
            model="deepseek-reasoner",
            prompt_bundle_version="live-exam-prompts-v5",
            duration_ms=9800,
            ttft_ms=1400,
            user_action="cleared",
            summary={
                "target_count": 4,
                "ai_total_count": 2,
                "bank_filled_count": 2,
                "bank_fill_levels": {"L1": 1, "L2": 1, "L3": 0},
                "failing_fields": ["fill_blank:placeholder_mismatch", "fill_blank:placeholder_mismatch"],
                "repairs_applied": ["shift:fill_blank_1based"],
                "finish_reasons": ["length"],
                "topic": "RAG 工程",
            },
            repro_payload={
                "input": {
                    "model_summary": {"provider": "deepseek", "model": "deepseek-reasoner"},
                    "messages": [{"role": "user", "content": "token sk-leaked-secret-12345678901234567890"}],
                },
                "llm_rounds": [{"round": 0, "batch": 1, "finish_reason": "length", "raw_content": "{..."}],
                "validation": [
                    {
                        "round": 0,
                        "batch": 1,
                        "passed": False,
                        "error_fields": ["fill_blank:placeholder_mismatch"],
                        "error_detail": "fill_blank placeholders [] must match blanks indices [0]",
                        "raw_item": {
                            "format": "fill_blank",
                            "title": "缺少占位符的填空题干",
                            "blanks": [{"label": "空1", "accepted_keywords": ["RAG"]}],
                        },
                    }
                ],
                "bank_backfill": {"used": True, "count": 2, "levels": {"L1": 1, "L2": 1, "L3": 0}},
            },
        )
        d_overrun = SystemDiagnostic(
            workspace_id=test_workspace.id,
            category=SystemDiagnostic.CATEGORY_BILLING_OVERRUN,
            outcome=SystemDiagnostic.OUTCOME_OVERRUN,
            severity="warning",
            error_code="BILLING_RESERVATION_OVERRUN",
            provider="deepseek",
            model="deepseek-reasoner",
            summary={"overrun_cny": 0.0125, "reserved_cny": 0.02, "actual_cny": 0.0325},
            repro_payload={"call_id": "call_ovr_1"},
        )
        db.add_all([d_pass, d_bank, d_overrun])
        await db.commit()

        headers = {"X-Api-Token": cfg.api_token}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture/api/v1") as client:
            # 1. Analytics funnel, failing fields, billing overruns & Zero-LLM auto-insights
            ana = (await client.get("/ops/diagnostics/analytics?days=14", headers=headers)).raise_for_status().json()
            assert ana["total_diagnostics"] == 3
            assert ana["exam_funnel"]["total"] == 2
            assert ana["exam_funnel"]["ai_first_pass"] == 1
            assert ana["exam_funnel"]["bank_fallback_pass"] == 1
            assert ana["exam_funnel"]["bank_levels"] == {"L1": 1, "L2": 1, "L3": 0}
            assert ana["top_failing_fields"][0]["field"] == "fill_blank:placeholder_mismatch"
            assert ana["top_failing_fields"][0]["count"] == 2
            assert ana["billing_overruns"]["count"] == 1
            insight_ids = {i["id"] for i in ana["auto_insights"]}
            assert "truncation_detected" in insight_ids
            assert "billing_overrun_observed" in insight_ids

            # 2. List omits 64KB repro_payload
            listed = (await client.get("/ops/diagnostics?days=14&category=exam_generation", headers=headers)).raise_for_status().json()
            assert listed["total"] == 2
            assert all("repro_payload" not in item for item in listed["items"])
            assert any(item["user_action"] == "cleared" for item in listed["items"])

            # 3. Single detail returns 4-layer redacted payload + attribution (zero secret leak!)
            detail = (await client.get(f"/ops/diagnostics/{d_bank.id}", headers=headers)).raise_for_status().json()
            assert detail["attribution"]["rule_id"] == "output_truncated_length"
            assert "sk-leaked-secret" not in json.dumps(detail, ensure_ascii=False)
            assert detail["similar_count_14d"] >= 1

            # 4. Batch Markdown & JSON exports
            md_res = await client.get("/ops/diagnostics/export?format=markdown&days=14&template=optimize_prompt", headers=headers)
            assert md_res.status_code == 200
            assert "InterviewBuddy 开发者遥测诊断导出包" in md_res.text
            assert "fill_blank:placeholder_mismatch" in md_res.text
            assert "sk-leaked-secret" not in md_res.text

            json_res = await client.get("/ops/diagnostics/export?format=json&days=14&download=true", headers=headers)
            assert json_res.status_code == 200
            assert "attachment;" in json_res.headers.get("content-disposition", "")
            parsed = json_res.json()
            assert parsed["schema"] == "interviewbuddy.dev_telemetry_bundle.v1"
            assert parsed["redacted"] is True

            # 5. Single-incident Markdown, JSON & pytest exports
            py_res = await client.get(f"/ops/diagnostics/{d_bank.id}/export?format=pytest", headers=headers)
            assert py_res.status_code == 200
            assert f"def test_regression_diag_{d_bank.id}():" in py_res.text
            assert "validate_and_build_live_question_detailed" in py_res.text

            single_md = await client.get(f"/ops/diagnostics/{d_bank.id}/export?format=markdown&layers=validation,context", headers=headers)
            assert single_md.status_code == 200
            assert f"Diagnostic #{d_bank.id}" in single_md.text
            assert "sk-leaked-secret" not in single_md.text
    finally:
        app.dependency_overrides.clear()
