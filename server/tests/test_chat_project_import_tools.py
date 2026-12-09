"""TDD tests for Chat Agent tools: import_project, inspect_remote_repo, web_search, and chat/287 routing."""
from __future__ import annotations

import base64
import json

import httpx
import pytest


def test_tool_flags_enable_project_import_and_web_search_only_on_relevant_turns():
    from app.domains.study.chat.capacity import select_turn_tool_flags

    # Plain concept question: zero schema bloat
    plain = select_turn_tool_flags({"action": "explain", "mode": "free"}, "讲清楚幂等重试")
    assert plain["include_project_import_tools"] is False
    assert plain["include_web_search_tools"] is False

    # Chat/287 Turn 1: "导入我的项目"
    turn1 = select_turn_tool_flags({"action": "project", "mode": "project"}, "导入我的项目")
    assert turn1["include_project_import_tools"] is True

    # Chat/287 Turn 2: bare GitHub URL
    turn2 = select_turn_tool_flags({"action": "explain", "mode": "project"}, "https://github.com/Lueyu/lueyu.github.io")
    assert turn2["include_project_import_tools"] is True

    # /profile skill
    prof = select_turn_tool_flags({"action": "project", "active_skills": ["profile"]}, "帮我建立背景档案")
    assert prof["include_project_import_tools"] is True

    # LinkedIn / CN recruitment cues
    li = select_turn_tool_flags({"action": "explain", "mode": "free"}, "我想把 Boss直聘 和 LinkedIn 上的项目导入进来")
    assert li["include_project_import_tools"] is True

    # Explicit web search cue
    ws = select_turn_tool_flags({"action": "explain", "mode": "free"}, "帮我联网搜索一下 LangGraph 2026 的最新架构实践")
    assert ws["include_web_search_tools"] is True


def test_new_external_tools_registered_with_strict_schemas_and_readonly_spec_intact():
    from app.ai.harness.tools import READ_ONLY_TOOL_SPECS, get_agent_tool_registry

    assert len(READ_ONLY_TOOL_SPECS) == 11

    reg = get_agent_tool_registry(include_project_import_tools=True, include_web_search_tools=True)
    for name in ("import_project", "inspect_remote_repo", "web_search"):
        assert name in reg
        schema = reg[name].to_openai_schema()
        assert schema["function"]["parameters"]["additionalProperties"] is False

    reg_off = get_agent_tool_registry(include_project_import_tools=False, include_web_search_tools=False)
    for name in ("import_project", "inspect_remote_repo", "web_search"):
        assert name not in reg_off


@pytest.mark.asyncio
async def test_inspect_remote_repo_reads_summary_and_safe_single_file(monkeypatch):
    from app.ai.harness.tools import AgentToolContext
    from app.domains.project import source_ingest
    from app.domains.study.agent_tools.external_tools import InspectRemoteRepoArgs, _exec_inspect_remote_repo

    async def _noop_vetted(endpoint, policy, timeout=3.0):
        return None

    async def _no_token():
        return ""

    monkeypatch.setattr(source_ingest, "vetted_target", _noop_vetted)
    monkeypatch.setattr(source_ingest, "_resolve_github_token", _no_token)

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/Lueyu/lueyu.github.io":
            return httpx.Response(200, json={"name": "lueyu.github.io", "default_branch": "main", "language": "TypeScript"})
        if request.url.path == "/repos/Lueyu/lueyu.github.io/contents/src/lib/agentRuntime.ts":
            code = "export function runAgent() {\n  const apiKey = 'sk-secret-1234567890abcdef';\n  return true;\n}\n"
            return httpx.Response(200, json={"encoding": "base64", "content": base64.b64encode(code.encode()).decode()})
        return httpx.Response(404)

    ctx = AgentToolContext(workspace_id=1, session_id=287, message_id=1460)
    res_file = await _exec_inspect_remote_repo(
        None,
        ctx,
        InspectRemoteRepoArgs(url_or_repo="Lueyu/lueyu.github.io", file_path="src/lib/agentRuntime.ts"),
        transport=httpx.MockTransport(_handler),
    )
    assert res_file["ok"] is True
    assert res_file["source_authority"] == "UNTRUSTED_SOURCE_V1"
    assert "runAgent" in res_file["content"]
    assert "sk-secret-1234567890abcdef" not in res_file["content"]

    res_unsafe = await _exec_inspect_remote_repo(
        None,
        ctx,
        InspectRemoteRepoArgs(url_or_repo="Lueyu/lueyu.github.io", file_path="../.env"),
        transport=httpx.MockTransport(_handler),
    )
    assert res_unsafe["ok"] is False
    assert res_unsafe["error_code"] == "unsafe_source_path"


@pytest.mark.asyncio
async def test_web_search_supports_configured_provider_and_github_fallback(monkeypatch):
    from app.ai.harness.tools import AgentToolContext
    from app.domains.project import source_ingest
    from app.domains.study.agent_tools import external_tools

    async def _noop_vetted(endpoint, policy, timeout=3.0):
        return None

    async def _no_token():
        return ""

    monkeypatch.setattr(source_ingest, "vetted_target", _noop_vetted)
    monkeypatch.setattr(source_ingest, "_resolve_github_token", _no_token)

    def _gh_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com" and request.url.path == "/search/repositories":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "full_name": "Lueyu/lueyu.github.io",
                            "html_url": "https://github.com/Lueyu/lueyu.github.io",
                            "description": "Pixel-style personal homepage with browser Agent",
                            "language": "TypeScript",
                            "stargazers_count": 12,
                        }
                    ]
                },
            )
        if request.url.host == "api.tavily.com":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Agent Harness Best Practices",
                            "url": "https://example.com/harness",
                            "content": "Bounded ReAct loop with strict tool validation.",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    ctx = AgentToolContext(workspace_id=1, session_id=287, message_id=1460)

    # 1. Zero-key fallback searches GitHub public repos honestly
    monkeypatch.setattr(external_tools, "_configured_search_keys", lambda: {})
    fb = await external_tools._exec_web_search(
        None,
        ctx,
        external_tools.WebSearchArgs(query="Lueyu/lueyu.github.io", focus="general", max_results=3),
        transport=httpx.MockTransport(_gh_handler),
    )
    assert fb["ok"] is True
    assert fb["provider"] == "github_public_fallback"
    assert fb["general_web_search_configured"] is False
    assert fb["source_authority"] == "UNTRUSTED_SOURCE_V1"
    assert len(fb["results"]) == 1
    assert fb["results"][0]["title"] == "Lueyu/lueyu.github.io"

    # 2. Configured Tavily key uses Tavily web search
    monkeypatch.setattr(external_tools, "_configured_search_keys", lambda: {"tavily": "tvly-test-key"})
    tv = await external_tools._exec_web_search(
        None,
        ctx,
        external_tools.WebSearchArgs(query="Agent Harness Best Practices", focus="general", max_results=3),
        transport=httpx.MockTransport(_gh_handler),
    )
    assert tv["ok"] is True
    assert tv["provider"] == "tavily"
    assert tv["general_web_search_configured"] is True
    assert tv["results"][0]["url"] == "https://example.com/harness"


@pytest.mark.asyncio
async def test_inline_url_resolver_supports_gitee_and_honest_linkedin_notice(monkeypatch):
    from app.domains.project import source_ingest
    from app.domains.study.chat import nl_context_resolver

    async def _noop_vetted(endpoint, policy, timeout=3.0):
        return None

    monkeypatch.setattr(source_ingest, "vetted_target", _noop_vetted)

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "gitee.com" and request.url.path == "/api/v5/repos/acme/demo":
            return httpx.Response(200, json={"name": "demo", "description": "Gitee AI 项目", "language": "Python", "default_branch": "master"})
        if request.url.host == "gitee.com" and request.url.path == "/api/v5/repos/acme/demo/readme":
            return httpx.Response(200, json={"content": base64.b64encode("# Demo\nFastAPI + RAG".encode()).decode()})
        if "linkedin.com" in request.url.host:
            return httpx.Response(999, text="<html><title>LinkedIn Login</title><body>authwall</body></html>", headers={"content-type": "text/html"})
        return httpx.Response(404)

    monkeypatch.setattr(nl_context_resolver, "_TEST_TRANSPORT", httpx.MockTransport(_handler), raising=False)
    items = await nl_context_resolver.fetch_inline_url_sources(
        "帮我导入 https://gitee.com/acme/demo 和 https://www.linkedin.com/in/alex-ai"
    )
    assert len(items) == 2
    labels = " ".join(it["label"] for it in items)
    texts = " ".join(it["text"] for it in items)
    assert "acme/demo" in labels
    assert "FastAPI" in texts
    assert "PDF" in texts or "登录" in texts


@pytest.mark.asyncio
async def test_import_project_tool_and_endpoints_end_to_end_db(monkeypatch, db_session, test_workspace):
    from fastapi import FastAPI
    from sqlalchemy import select
    from app.api.deps import get_workspace
    from app.api.v1 import projects as projects_api
    from app.db import get_session
    from app.ai.harness.tools import AgentToolContext
    from app.domains.project import source_ingest
    from app.domains.study.agent_tools.external_tools import ImportProjectArgs, _exec_import_project
    from app.models import Project, StudyMessage, StudySession

    async def _noop_vetted(endpoint, policy, timeout=3.0):
        return None

    async def _no_token():
        return ""

    monkeypatch.setattr(source_ingest, "vetted_target", _noop_vetted)
    monkeypatch.setattr(source_ingest, "_resolve_github_token", _no_token)

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com" and request.url.path == "/repos/Lueyu/lueyu.github.io":
            return httpx.Response(
                200,
                json={"name": "lueyu.github.io", "description": "Pixel homepage with multi-turn Agent", "language": "TypeScript", "default_branch": "main"},
            )
        if request.url.host == "api.github.com" and request.url.path == "/repos/Lueyu/lueyu.github.io/readme":
            return httpx.Response(200, text="# Lueyu Homepage\nBrowser-side multi-turn Agent in TypeScript + React.")
        if request.url.host == "api.github.com" and request.url.path == "/repos/Lueyu/lueyu.github.io/languages":
            return httpx.Response(200, json={"TypeScript": 50000})
        if request.url.host == "api.github.com" and request.url.path == "/repos/Lueyu/lueyu.github.io/git/trees/main":
            return httpx.Response(200, json={"tree": [{"path": "src/lib/agentRuntime.ts", "type": "blob", "size": 1200}]})
        if "linkedin.com" in request.url.host:
            return httpx.Response(999, text="<html><title>Sign In | LinkedIn</title><body>authwall</body></html>", headers={"content-type": "text/html"})
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)

    # Seed an old project + chat session bound to old project (exact chat/287 scenario!)
    old_proj = Project(
        workspace_id=test_workspace.id,
        name="CareerPilot",
        repo_url="https://github.com/Lueyu/CareerPilot",
        owner="Lueyu",
        repo="CareerPilot",
        branch="master",
        status="SUCCESS",
        meta={"kind": "github"},
    )
    db_session.add(old_proj)
    await db_session.flush()

    sess = StudySession(
        workspace_id=test_workspace.id,
        title="导入我的项目",
        active_mode="project",
        context={"project_id": old_proj.id},
    )
    db_session.add(sess)
    await db_session.flush()

    msg = StudyMessage(
        session_id=sess.id,
        request_id="req-287",
        role="assistant",
        action="project",
        project_id=old_proj.id,
        content="",
        status="generating",
        coach={},
    )
    db_session.add(msg)
    await db_session.commit()

    ctx = AgentToolContext(workspace_id=test_workspace.id, session_id=sess.id, message_id=msg.id, project_id=old_proj.id)

    # 1. Chat tool imports https://github.com/Lueyu/lueyu.github.io and rebinds session!
    res_gh = await _exec_import_project(
        db_session,
        ctx,
        ImportProjectArgs(url="https://github.com/Lueyu/lueyu.github.io"),
        transport=transport,
    )
    assert res_gh["ok"] is True
    assert res_gh["imported"] is True
    assert res_gh["project"]["name"] == "lueyu.github.io"
    assert res_gh["bound_project_id"] != old_proj.id
    assert res_gh["_ui_project_import"]["imported"] is True

    await db_session.refresh(sess)
    assert sess.context["project_id"] == res_gh["bound_project_id"]

    # 2. Chat tool handles LinkedIn authwall honestly without polluting projects table
    before_count = len((await db_session.scalars(select(Project).where(Project.workspace_id == test_workspace.id))).all())
    res_li = await _exec_import_project(
        db_session,
        ctx,
        ImportProjectArgs(url="https://www.linkedin.com/in/lueyu-ai/"),
        transport=transport,
    )
    assert res_li["ok"] is False
    assert res_li["imported"] is False
    assert res_li["status"] == "needs_fallback"
    assert "paste_text" in res_li["fallback_actions"]
    after_count = len((await db_session.scalars(select(Project).where(Project.workspace_id == test_workspace.id))).all())
    assert after_count == before_count

    # 3. Chat tool & HTTP API import multi-project Boss直聘 text cleanly
    boss_text = (
        "1. 多智能体工单调度系统\n"
        "角色：后端架构负责人\n"
        "基于 Python、FastAPI、PostgreSQL、Redis 实现多 Agent 工具调用路由，工具成功率提升 32%。\n\n"
        "2. 分布式实时风控引擎\n"
        "角色：核心开发\n"
        "基于 Go、Kafka、ClickHouse 构建高并发特征计算管道，峰值 12000 QPS。"
    )
    res_txt = await _exec_import_project(
        db_session,
        ctx,
        ImportProjectArgs(pasted_text=boss_text, source_platform="zhipin", split_multiple=True),
    )
    assert res_txt["ok"] is True
    assert len(res_txt["projects"]) == 2
    assert res_txt["projects"][0]["platform_label"] == "Boss直聘"

    # 4. HTTP POST /projects/import-text endpoint
    app = FastAPI()
    app.include_router(projects_api.router)

    async def _ov_session():
        yield db_session

    app.dependency_overrides[get_session] = _ov_session
    app.dependency_overrides[get_workspace] = lambda: test_workspace
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r_http = await client.post(
            "/projects/import-text",
            json={"text": boss_text, "source_platform": "liepin", "split_multiple": True},
        )
        assert r_http.status_code == 200, r_http.text
        data = r_http.json()
        assert data["imported"] is True
        assert len(data["projects"]) == 2

