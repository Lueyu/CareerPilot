"""Tests for anti-misclick message feedback (POST/DELETE + diagnostic superseding) and UX-RSI bucketing."""
from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.ai.rsi.bad_cases import build_rsi_pull_bundle
from app.db import get_session
from app.main import app
from app.models import StudyMessage, StudySession, TelemetryEvent
from app.models.rsi import MessageFeedback
from app.models.system_diagnostic import SystemDiagnostic


@pytest.mark.asyncio
async def test_feedback_switch_and_revoke_supersede_diagnostics_and_feed_ux_rsi(
    db_session, test_workspace, enrolled_default_owner
):
    sess = StudySession(workspace_id=test_workspace.id, title="Review Test", context={"topic": "exam", "skill_ids": [], "sources": []})
    db_session.add(sess)
    await db_session.flush()
    req_id = f"req-{uuid4().hex[:8]}"
    u_msg = StudyMessage(session_id=sess.id, role="user", action="explain", content="复盘一下这个考试", request_id=req_id, status="completed")
    a_msg = StudyMessage(session_id=sess.id, role="assistant", action="explain", content="我不知道你指哪次考试", request_id=req_id, status="completed")
    db_session.add_all([u_msg, a_msg])
    await db_session.commit()

    async def _override_session():
        yield db_session

    app.dependency_overrides[get_session] = _override_session
    headers = {
        "Authorization": f"Bearer {enrolled_default_owner}",
        "X-Workspace": test_workspace.slug,
    }
    long_note = "考完试回到聊天说复盘一下这个考试，agent 完全不知道哪次考试；" + ("详细体验说明" * 60)
    assert len(long_note) > 300

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Submit detailed 'down' feedback with UX tag + >280 char note
            res1 = await client.post(
                f"/api/v1/study/sessions/{sess.id}/messages/{a_msg.id}/feedback",
                json={"rating": "down", "reason_tag": "context_lost", "note": long_note},
                headers=headers,
            )
            assert res1.status_code == 200
            assert res1.json()["reason_tag"] == "context_lost"
            assert res1.json()["note"] == long_note

            # Record a UX friction telemetry event and check pull bundle splits ux_feedback
            db_session.add(TelemetryEvent(client_id="client_test_01", event="ux_report_chat_bounce", page="/chat/11"))
            await db_session.commit()

            bundle = await build_rsi_pull_bundle(db_session, ops_summary_data={}, days=7, limit=50)
            assert any(u["message_id"] == a_msg.id and u["track"] == "ux_product" for u in bundle["ux_feedback"])
            assert bundle["ux_friction_counts"].get("ux_report_chat_bounce", 0) >= 1

            # Verify triage_pull_bundle emits ux_feedback_dossier
            scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts" / "rsi")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            import rsi_cli  # noqa: E402

            triaged = rsi_cli.triage_pull_bundle(bundle)
            assert triaged["ux_feedback_dossier"]["count"] >= 1
            assert triaged["ux_feedback_dossier"]["by_reason_tag"].get("context_lost", 0) >= 1

            # 2. User realizes they misclicked 'down' and switches final choice to 'up' with positive tag & note
            res2 = await client.post(
                f"/api/v1/study/sessions/{sess.id}/messages/{a_msg.id}/feedback",
                json={"rating": "up", "reason_tag": "accurate_review", "note": "看仔细了其实复盘得很准"},
                headers=headers,
            )
            assert res2.status_code == 200
            assert res2.json()["rating"] == "up"
            assert res2.json()["reason_tag"] == "accurate_review"
            assert res2.json()["note"] == "看仔细了其实复盘得很准"

            # Old down diagnostic must be marked SUPERSEDED so it never pollutes RSI
            active_diags = (
                await db_session.scalars(
                    select(SystemDiagnostic).where(
                        SystemDiagnostic.source_task_id == f"study_msg:{a_msg.id}",
                        SystemDiagnostic.outcome == SystemDiagnostic.OUTCOME_FAILED,
                    )
                )
            ).all()
            assert active_diags == []

            bundle2 = await build_rsi_pull_bundle(db_session, ops_summary_data={}, days=7, limit=50)
            assert not any(c.get("message_id") == a_msg.id for c in bundle2["bad_cases"])
            assert any(g["message_id"] == a_msg.id and g["reason_tag"] == "accurate_review" for g in bundle2["positive_goldens"])

            # 3. Switch back to down then revoke via DELETE -> cleanly removed & diagnostic superseded
            await client.post(
                f"/api/v1/study/sessions/{sess.id}/messages/{a_msg.id}/feedback",
                json={"rating": "down", "reason_tag": "ux_friction", "note": "临时测试"},
                headers=headers,
            )
            revoked = await client.delete(
                f"/api/v1/study/sessions/{sess.id}/messages/{a_msg.id}/feedback",
                headers=headers,
            )
            assert revoked.status_code == 200
            assert revoked.json()["deleted"] is True

            remaining_fb = await db_session.scalar(select(MessageFeedback).where(MessageFeedback.message_id == a_msg.id))
            assert remaining_fb is None
            active_diags_after = (
                await db_session.scalars(
                    select(SystemDiagnostic).where(
                        SystemDiagnostic.source_task_id == f"study_msg:{a_msg.id}",
                        SystemDiagnostic.outcome == SystemDiagnostic.OUTCOME_FAILED,
                    )
                )
            ).all()
            assert active_diags_after == []
    finally:
        app.dependency_overrides.pop(get_session, None)
        await db_session.execute(delete(TelemetryEvent).where(TelemetryEvent.client_id == "client_test_01"))
        await db_session.commit()
