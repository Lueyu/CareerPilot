"""Regression tests covering all CareerPilot v5 post-deploy stabilization fixes."""
from __future__ import annotations

from types import SimpleNamespace
import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.ai.harness.tools import AgentToolContext, get_agent_tool_registry, get_study_chat_native_tools
from app.ai.llm.adapter import LLMCallResult
from app.config import get_settings
from app.db import get_session
from app.domains.project.autopilot import config as autopilot_config
from app.domains.study.authorized_folder import (
    delete_authorized_folder,
    list_authorized_folder_files,
    read_authorized_folder_lines,
    save_authorized_folder,
    search_authorized_folder_files,
)
from app.domains.study.builtin_skills import (
    build_multi_skill_directive,
    parse_inline_slash_skills,
    resolve_skills_primary_route,
)
from app.domains.study.chat.capacity import salvage_truncated_stream_result, select_turn_tool_flags
from app.domains.study.chat.nl_context_resolver import match_project_by_natural_language, resolve_turn_skills
from app.main import app
from app.models import AppSetting, Project, ProjectAnalysis
from app.platform import asr as asr_mod
from app.platform.errors import build_error_object, classify_llm_error


def test_default_study_context_and_output_truncated_salvage():
    cfg = get_settings()
    assert cfg.study_flash_context >= 64000
    assert cfg.study_strong_context >= 128000
    assert cfg.study_flash_output_tokens >= 8192

    # Error classification maps stream_error=output_truncated to LLM_OUTPUT_TRUNCATED (not /v1 URL hint)
    code, ctx, _ = classify_llm_error({"kind": "invalid_response"}, stream_error="output_truncated")
    assert code == "LLM_OUTPUT_TRUNCATED"
    err_obj = build_error_object(code, lang="zh-CN", context=ctx)
    assert "/v1" not in err_obj["hint"]

    # Truncated prose salvage preserves streamed answer >= 80 chars
    raw_fail = LLMCallResult(ok=False, error={"kind": "invalid_response"}, meta={"stream_error": "output_truncated"})
    long_prose = "这是模型已经流式输出的一段完整项目架构分析与深入追问内容。" * 5
    salvaged = salvage_truncated_stream_result(raw_fail, [long_prose], artifact=None)
    assert salvaged.ok is True
    assert salvaged.meta.get("salvaged_truncation") is True
    assert "继续" in (salvaged.content or "")

    # Short/empty stream stays failed
    not_salvaged = salvage_truncated_stream_result(raw_fail, ["short"], artifact=None)
    assert not_salvaged.ok is False


def test_inline_slash_multi_skill_and_tool_pruning():
    sids, cleaned = parse_inline_slash_skills("/grill /star CareerPilot 项目架构")
    assert sids == ["grill", "star"]
    assert "CareerPilot" in cleaned

    role, action, _ = resolve_skills_primary_route(["star", "grill"])
    assert role == "interviewer"

    directive = build_multi_skill_directive(["grill", "star"], locale="zh-CN")
    assert "多技能协同模式" in directive

    coach = {"active_skills": ["grill"]}
    resolved_ids, decision = resolve_turn_skills(coach, "/grill CareerPilot")
    assert resolved_ids == ["grill"]
    assert decision is not None and decision.tier_used == "explicit_skill"

    fake_turn = {
        "row": SimpleNamespace(context={}),
        "coach": {"active_skills": ["grill"]},
        "has_bound_project": True,
    }
    flags = select_turn_tool_flags(fake_turn, "/grill CareerPilot")
    assert flags["include_visual_tools"] is False
    assert flags["include_import_tools"] is False
    assert flags["include_folder_tools"] is False

    pruned_tools = get_study_chat_native_tools(**flags)
    default_tools = get_study_chat_native_tools()
    assert len(pruned_tools) < len(default_tools)


def test_authorized_folder_security_redaction_and_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_AUTHORIZED_FOLDER_DIR", str(tmp_path))
    meta = save_authorized_folder(
        99,
        123,
        "my-agent-repo",
        [
            {"path": "../escape.py", "content": "bad"},
            {"path": ".env", "content": "API_TOKEN=secret"},
            {"path": "node_modules/pkg/index.js", "content": "ignored"},
            {"path": "src/main.py", "content": "API_KEY=sk-1234567890abcdefghij\ndef handle_turn():\n    return 'ok'\n"},
            {"path": "README.md", "content": "# My Agent\nHandles multi-step orchestration."},
        ],
    )
    assert meta["file_count"] == 2
    assert "src/main.py" in meta["sample_paths"]
    assert all("escape" not in p and ".env" not in p and "node_modules" not in p for p in meta["sample_paths"])

    listed = list_authorized_folder_files(99, 123)
    assert listed["ok"] is True and listed["total_matching"] == 2

    searched = search_authorized_folder_files(99, 123, query="handle_turn")
    assert searched["ok"] is True and searched["returned"] >= 1
    assert "sk-1234567890" not in searched["items"][0]["excerpt"]

    lines = read_authorized_folder_lines(99, 123, path="src/main.py", start_line=1, end_line=10)
    assert lines["ok"] is True
    assert "[REDACTED]" in lines["content"]
    assert "sk-1234567890" not in lines["content"]

    reg = get_agent_tool_registry(include_folder_tools=True)
    assert "list_authorized_folder" in reg
    assert "search_authorized_folder" in reg
    assert "read_authorized_folder_file" in reg

    assert delete_authorized_folder(99, 123) is True
    assert list_authorized_folder_files(99, 123)["ok"] is False


@pytest.mark.asyncio
async def test_cloud_asr_contract_legacy_and_encrypted(db_session, test_workspace, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_SECRETS_KEY", Fernet.generate_key().decode())
    # Legacy plaintext row compatibility (like pre-upgrade ECS asr:1)
    ws_key = f"asr:{test_workspace.id}"
    db_session.add(
        AppSetting(
            key=ws_key,
            value={
                "provider": "siliconflow",
                "base_url": "https://api.siliconflow.cn/v1/audio/transcriptions",
                "model": "FunAudioLLM/SenseVoiceSmall",
                "api_key": "sk-legacy-siliconflow-12345678",
            },
        )
    )
    await db_session.commit()

    payload = await asr_mod.serialize_asr_settings(db_session, test_workspace.id)
    assert payload["configured"] is True
    assert payload["active"] is True
    assert payload["api_key_set"] is True
    assert payload["key_masked"].startswith("sk-l")


@pytest.mark.asyncio
async def test_nl_project_matching_and_github_scan_enqueues_deep_analysis(
    db_session, test_workspace, enrolled_default_owner, secrets_key, monkeypatch
):
    async def _override_session():
        yield db_session

    app.dependency_overrides[get_session] = _override_session
    headers = {
        "Authorization": f"Bearer {enrolled_default_owner}",
        "X-Workspace": test_workspace.slug,
    }

    async def _fake_scan_url(url: str, **kwargs):
        return {
            "name": "CareerPilot",
            "summary": "AI interview preparation copilot",
            "profile": {"background": "AI interview preparation copilot", "stack": "Python, FastAPI, React"},
            "stack": ["Python", "FastAPI", "React"],
            "key_highlights": ["Multi-stage ReAct engine"],
            "interview_probes": ["How does bounded ReAct prevent runaway tool calls?"],
            "file_tree_sample": [],
            "source_kind": "url_scan",
            "file_kind": "github",
            "fetch_mode": "live",
            "provider": "github",
            "owner": "Lueyu",
            "repo": "CareerPilot",
            "repo_url": "https://github.com/Lueyu/CareerPilot",
            "default_branch": "master",
            "memories": [],
        }

    from app.api.v1 import projects as projects_api

    monkeypatch.setattr(projects_api, "scan_external_project_url", _fake_scan_url)

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/projects/scan-url",
                json={"url": "https://github.com/Lueyu/CareerPilot"},
                headers=headers,
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["deep_scan_run_id"] is not None
            run = await db_session.scalar(
                select(ProjectAnalysis).where(ProjectAnalysis.id == data["deep_scan_run_id"])
            )
            assert run is not None
            assert (run.result_meta or {}).get("source_transfer_consent") == autopilot_config.CONSENT_VERSION

        matched_pid, _urls = await match_project_by_natural_language(
            db_session, test_workspace.id, "/grill CareerPilot"
        )
        assert matched_pid == data["project"]["id"]
    finally:
        app.dependency_overrides.pop(get_session, None)
