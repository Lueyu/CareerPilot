"""End-to-end tests for InterviewBuddy Natural-Language Configuration Control Plane."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.harness.loop import BoundedReActBudget, execute_single_agent_tool
from app.ai.harness.tools import (
    AgentToolContext,
    approve_tool_invocation,
    get_agent_tool_registry,
    get_study_chat_native_tools,
)
from app.api.v1 import config_actions as cfg_api
from app.api.v1 import study_chat as chat_api
from app.domains.config_control import (
    get_github_connection_status,
    list_github_repos_for_user,
    resolve_effective_turn_runtime,
    save_workspace_github_pat,
    undo_config_audit,
)
from app.domains.study.chat.capacity import select_turn_tool_flags
from app.domains.study.routing_policy import profile as routing_profile
from app.models import (
    AppSetting,
    ConfigAuditLog,
    EvalFeedbackSnapshot,
    KnowledgeDocument,
    MessageFeedback,
    Project,
    Question,
    Skill,
    SkillState,
    StudyMessage,
    StudySession,
    Workspace,
)
from app.models.auth import AuthAccount, UserIdentity
from app.models.workspace import User
from app.platform.auth.local_credentials import AuthenticatedPrincipal
from app.platform.auth.oauth import begin_oauth_flow, complete_oauth_callback
from app.platform.auth.secret_storage import open_setting
from app.platform.security.chat_secret_guard import scrub_chat_secrets


def test_secret_guard_and_tool_cue_gating():
    raw_openai = "sk-proj-1234567890abcdefghijklmnop"
    raw_gh = "ghp_1234567890abcdefghijklmnop1234"
    res = scrub_chat_secrets(f"帮我配一下 key {raw_openai} 和 github {raw_gh}")
    assert res.redacted is True
    assert raw_openai not in res.scrubbed_text
    assert raw_gh not in res.scrubbed_text
    assert "[REDACTED_SECRET:openai_api_key]" in res.scrubbed_text
    assert "[REDACTED_SECRET:github_pat]" in res.scrubbed_text

    clean = scrub_chat_secrets("解释一下 Raft 共识算法")
    assert clean.redacted is False

    # Pure conceptual turn should NOT inject config tools
    concept_flags = select_turn_tool_flags({"coach": {}, "action": "explain"}, "解释一下 Transformer 的自注意力机制")
    assert concept_flags["include_config_tools"] is False

    # Config cues MUST enable config tools
    for prompt in (
        "帮我连接 GitHub 导入私有仓库",
        "把输出 token 调成精简模式并关闭思考模式",
        "我要提一个产品反馈意见",
        "帮我修改能力对标权重和考察侧重点",
        "把界面切换成深色主题并改成英文",
    ):
        flags = select_turn_tool_flags({"coach": {}, "action": "explain"}, prompt)
        assert flags["include_config_tools"] is True, f"Expected config tools enabled for: {prompt}"

    # Default native tools omit config tools so prompt manifest stays stable
    default_names = {t["function"]["name"] for t in get_study_chat_native_tools()}
    assert "configure_models_and_tokens" not in default_names
    cfg_names = {t["function"]["name"] for t in get_study_chat_native_tools(include_config_tools=True)}
    assert {
        "inspect_workspace_config",
        "configure_models_and_tokens",
        "manage_projects_and_github",
        "submit_user_feedback",
        "manage_library_content",
        "manage_competency_benchmark",
        "configure_workspace_and_preferences",
    } <= cfg_names


@pytest.mark.asyncio
async def test_chat_ingress_scrubs_pasted_api_key_before_db_persistence(db_session, test_workspace):
    sess = await chat_api.create(chat_api.StartSession(topic="安全测试"), db_session, test_workspace)
    sid = sess["id"]
    raw_key = "sk-live-secret1234567890abcdefghij"
    tasks = BackgroundTasks()
    principal = AuthenticatedPrincipal(
        credential_id="test-owner",
        generation="g1",
        kind="OWNER",
        workspace_id=None,
        auth_method="pat",
    )
    res = await chat_api.send(
        sid,
        chat_api.NewMessage(
            request_id=f"sec-{uuid4().hex[:10]}",
            content=f"请帮我设置这个 key: {raw_key}",
            action="explain",
        ),
        tasks,
        db_session,
        test_workspace,
        principal=principal,
    )
    user_msg = await db_session.get(StudyMessage, res["user_message_id"])
    reply_msg = await db_session.get(StudyMessage, res["assistant_message_id"])
    assert user_msg is not None and reply_msg is not None
    assert raw_key not in user_msg.content
    assert raw_key not in json.dumps(user_msg.coach or {})
    assert "[REDACTED_SECRET:openai_api_key]" in user_msg.content
    assert (reply_msg.coach or {}).get("secret_redacted", {}).get("suggested_card_kind") == "llm_provider"
    # _principal is captured internally for ReAct, NEVER leaked by message_item()
    assert (reply_msg.coach or {}).get("_principal", {}).get("is_owner") is True
    public_view = chat_api.message_item(reply_msg)
    assert "_principal" not in public_view
    assert "secret_redacted" in public_view


@pytest.mark.asyncio
async def test_models_runtime_budget_override_and_undo_plus_rbac_t3_guard(
    db_session, test_workspace, monkeypatch
):
    sess = await chat_api.create(chat_api.StartSession(topic="模型配置测试"), db_session, test_workspace)
    sid = sess["id"]
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    reg = get_agent_tool_registry(include_config_tools=True)
    budget = BoundedReActBudget()

    std_ctx = AgentToolContext(
        workspace_id=test_workspace.id,
        session_id=sid,
        is_owner=False,
        account_id=None,
    )
    owner_ctx = AgentToolContext(
        workspace_id=test_workspace.id,
        session_id=sid,
        is_owner=True,
        account_id=None,
    )

    # 1. Masked secret card opens without accepting plaintext key
    w_card, step_card, _ = await execute_single_agent_tool(
        factory,
        std_ctx,
        tc_id="tc-card",
        tc_name="configure_models_and_tokens",
        tc_arguments={"action": "open_provider_key_card", "provider": "deepseek"},
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert step_card.status == "card_opened"
    assert step_card.config_cards[0]["kind"] == "secret_form"
    assert step_card.config_cards[0]["secret_target"] == "llm_provider"
    assert "_ui_config_card" not in w_card["content"]

    # 2. T1 set_runtime_budget takes effect in routing_policy & is reversible via Undo
    _, step_rt, _ = await execute_single_agent_tool(
        factory,
        std_ctx,
        tc_id="tc-rt",
        tc_name="configure_models_and_tokens",
        tc_arguments={
            "action": "set_runtime_budget",
            "thinking_mode": "disabled",
            "output_budget_preset": "concise",
            "scope": "workspace",
        },
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert step_rt.status == "applied"
    audit_id = step_rt.config_cards[0]["audit_id"]
    assert isinstance(audit_id, int)

    await db_session.refresh(test_workspace)
    eff = resolve_effective_turn_runtime(test_workspace.preferences, None, server_budget=8192)
    assert eff["override_active"] is True
    assert eff["thinking_mode"] == "disabled"
    assert eff["effective_max_output_tokens"] == 2048

    prof = routing_profile(
        {
            "provider": "deepseek",
            "model": "deepseek-chat",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "k",
            "override_applied": True,
            "thinking_override": "disabled",
        },
        "flash",
    )
    assert prof is not None and prof["thinking"] == "disabled"

    # Undo runtime override
    undo_res = await undo_config_audit(db_session, test_workspace, audit_id, is_owner=False)
    assert undo_res["ok"] is True
    await db_session.refresh(test_workspace)
    eff_after_undo = resolve_effective_turn_runtime(test_workspace.preferences, None, server_budget=8192)
    assert eff_after_undo["thinking_mode"] == "auto"
    assert eff_after_undo["effective_max_output_tokens"] == 4096

    # 3. Non-owner blocked on owner-only global budget update
    w_deny, step_deny, _ = await execute_single_agent_tool(
        factory,
        std_ctx,
        tc_id="tc-deny",
        tc_name="configure_models_and_tokens",
        tc_arguments={"action": "propose_budget_update", "daily_budget_cny": 50.0},
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert step_deny.error_code == "owner_required"

    # 4. Owner creates T3 reset proposal -> non-owner approve rejected 403, wrong confirm_phrase rejected 422, exact phrase executes!
    _, step_t3, prop_t3 = await execute_single_agent_tool(
        factory,
        owner_ctx,
        tc_id="tc-t3",
        tc_name="configure_models_and_tokens",
        tc_arguments={"action": "propose_reset_llm"},
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert step_t3.status == "pending_approval"
    assert prop_t3 is not None
    assert prop_t3["risk_tier"] == "T3"
    assert prop_t3["confirm_phrase"] == "RESET-LLM"
    inv_id = prop_t3["invocation_id"]

    with pytest.raises(HTTPException) as exc_403:
        await approve_tool_invocation(db_session, test_workspace.id, inv_id, is_owner=False, confirm_text="RESET-LLM")
    assert exc_403.value.status_code == 403

    with pytest.raises(HTTPException) as exc_422:
        await approve_tool_invocation(db_session, test_workspace.id, inv_id, is_owner=True, confirm_text="WRONG")
    assert exc_422.value.status_code == 422

    approved = await approve_tool_invocation(db_session, test_workspace.id, inv_id, is_owner=True, confirm_text="RESET-LLM")
    assert approved["status"] == "EXECUTED"


@pytest.mark.asyncio
async def test_github_oauth_repo_scope_and_workspace_pat_and_repo_listing(
    db_session, test_workspace, monkeypatch
):
    fkey = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("INTERVIEWBUDDY_SECRETS_KEY", fkey)

    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "github_client_id", "gh-client-id")
    monkeypatch.setattr(settings, "github_client_secret", "gh-client-secret")

    # Create an AuthAccount linked to test_workspace
    u = User(display_name="GH Tester", email=f"gh_{uuid4().hex[:6]}@example.com")
    db_session.add(u)
    await db_session.flush()
    acct = AuthAccount(
        username=f"ghuser_{uuid4().hex[:6]}",
        display_name="GH Tester",
        user_id=u.id,
        workspace_id=test_workspace.id,
        is_owner=False,
        account_tier="standard",
    )
    db_session.add(acct)
    await db_session.commit()

    setting_key = f"github:oauth:{acct.id}"
    ws_pat_key = f"github:ws:{test_workspace.id}"
    try:
        # Begin github_repo OAuth flow
        started = await begin_oauth_flow(
            db_session,
            "github",
            public_origin="https://interview-buddy.com",
            intent="github_repo",
            account_id=acct.id,
            redirect_to="/chat/349",
        )
        assert "scope=read%3Auser+user%3Aemail+repo" in started["authorize_url"]

        # Mock GitHub token exchange & user profile
        def _gh_handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "github.com" and request.url.path == "/login/oauth/access_token":
                return httpx.Response(200, json={"access_token": "gho_test_repo_oauth_token_1234567890"})
            if request.url.host == "api.github.com" and request.url.path == "/user":
                return httpx.Response(200, json={"id": 998877, "login": "octo-dev", "name": "Octo Dev", "email": "octo@example.com"})
            if request.url.host == "api.github.com" and request.url.path == "/user/repos":
                assert request.headers.get("Authorization") == "Bearer gho_test_repo_oauth_token_1234567890"
                return httpx.Response(
                    200,
                    json=[
                        {
                            "full_name": "octo-dev/private-agent",
                            "name": "private-agent",
                            "html_url": "https://github.com/octo-dev/private-agent",
                            "private": True,
                            "language": "Python",
                            "description": "Secret enterprise agent",
                            "default_branch": "main",
                            "stargazers_count": 3,
                        }
                    ],
                )
            return httpx.Response(404)

        transport = httpx.MockTransport(_gh_handler)
        async with httpx.AsyncClient(transport=transport) as mock_client:
            ret_acct, _ws, is_new, ret_intent, ret_redir = await complete_oauth_callback(
                db_session,
                "github",
                code="valid-code",
                state=started["state"],
                public_origin="https://interview-buddy.com",
                http_client=mock_client,
            )
        await db_session.commit()
        assert ret_acct.id == acct.id
        assert is_new is False
        assert ret_intent == "github_repo"
        assert ret_redir == "/chat/349"

        # Verify token stored Fernet-encrypted in AppSetting("github:oauth:{account_id}")
        row = await db_session.get(AppSetting, setting_key)
        assert row is not None
        assert "gho_test_repo_oauth_token_1234567890" not in json.dumps(row.value)
        opened = open_setting(setting_key, row.value)
        assert opened["token"] == "gho_test_repo_oauth_token_1234567890"
        assert opened["github_login"] == "octo-dev"

        # List user's GitHub repos via scoped token
        listed = await list_github_repos_for_user(
            db_session,
            workspace_id=test_workspace.id,
            account_id=acct.id,
            is_owner=False,
            transport=transport,
        )
        assert listed["connected"] is True
        assert listed["source"] == "oauth"
        assert len(listed["repos"]) == 1
        assert listed["repos"][0]["full_name"] == "octo-dev/private-agent"
        assert listed["repos"][0]["private"] is True

        # Also test workspace PAT saving & masking
        pat_res = await save_workspace_github_pat(db_session, test_workspace.id, "github_pat_1234567890abcdef")
        assert pat_res["connected"] is True
        assert "1234567890" not in pat_res["token_hint"]
    finally:
        from sqlalchemy import delete as sa_delete

        await db_session.execute(sa_delete(AppSetting).where(AppSetting.key.in_([setting_key, ws_pat_key])))
        await db_session.execute(sa_delete(AuthAccount).where(AuthAccount.id == acct.id))
        await db_session.execute(sa_delete(User).where(User.id == u.id))
        await db_session.commit()


@pytest.mark.asyncio
async def test_feedback_library_benchmark_and_workspace_nl_tools(db_session, test_workspace):
    sess = await chat_api.create(chat_api.StartSession(topic="全配置测试"), db_session, test_workspace)
    sid = sess["id"]
    # Add a completed assistant message so message_rating feedback has a target
    msg = StudyMessage(
        session_id=sid,
        role="assistant",
        action="explain",
        content="这是测试回复",
        request_id=f"msg-{uuid4().hex[:8]}",
        status="completed",
        coach={},
    )
    db_session.add(msg)

    # Seed a private question, clean workspace skills, and a measured SkillState (to assert immutability!)
    from app.models.workspace_skill import WorkspaceSkill

    skill = await db_session.scalar(select(Skill).limit(1))
    if skill is None:
        skill = Skill(key="agent", name="Agent 编排", description="Agent orchestration")
        db_session.add(skill)
        await db_session.flush()
    second_skill = await db_session.scalar(select(Skill).where(Skill.id != skill.id).limit(1))
    if second_skill is None:
        second_skill = Skill(key=f"ws-rag-{uuid4().hex[:6]}", name="RAG 检索架构", description="RAG architecture")
        db_session.add(second_skill)
        await db_session.flush()
    db_session.add_all(
        [
            WorkspaceSkill(
                workspace_id=test_workspace.id,
                skill_id=skill.id,
                key=skill.key,
                name=skill.name,
                weight_pct=50,
                target_level=3.8,
                sort_order=0,
            ),
            WorkspaceSkill(
                workspace_id=test_workspace.id,
                skill_id=second_skill.id,
                key=second_skill.key,
                name=second_skill.name,
                weight_pct=50,
                target_level=3.8,
                sort_order=1,
            ),
        ]
    )
    sk_state = SkillState(
        workspace_id=test_workspace.id,
        skill_id=skill.id,
        estimated_level=2.7,
        confidence=0.8,
        evidence_coverage=3,
        status=SkillState.STATUS_BELOW_TARGET,
    )
    db_session.add(sk_state)
    q = Question(
        workspace_id=test_workspace.id,
        short_code=f"Q-{uuid4().hex[:6].upper()}",
        title="RAG 混合检索如何调优？",
        topic="RAG",
        skill_id=skill.id,
        difficulty=3,
        tags=["rag"],
    )
    db_session.add(q)
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    reg = get_agent_tool_registry(include_config_tools=True)
    budget = BoundedReActBudget()
    ctx = AgentToolContext(workspace_id=test_workspace.id, session_id=sid, is_owner=True)

    # 1. Submit product feedback -> lands in EvalFeedbackSnapshot RSI inbox
    _, st_fb, _ = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="tc-fb",
        tc_name="submit_user_feedback",
        tc_arguments={"kind": "product", "message": "希望自然语言支持批量导入 GitHub 仓库"},
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert st_fb.status == "sent"
    snaps = (
        await db_session.scalars(
            select(EvalFeedbackSnapshot).where(EvalFeedbackSnapshot.workspace_id == test_workspace.id)
        )
    ).all()
    assert any("批量导入 GitHub" in (s.note or "") for s in snaps)

    # 2. Library tag update (T1) + Undo
    _, st_tag, _ = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="tc-tag",
        tc_name="manage_library_content",
        tc_arguments={"action": "update_question_tags", "short_code": q.short_code, "tags": ["rag", "hybrid", "rrf"]},
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert st_tag.status == "applied"
    tag_audit_id = st_tag.config_cards[0]["audit_id"]
    await db_session.refresh(q)
    assert q.tags == ["rag", "hybrid", "rrf"]
    await undo_config_audit(db_session, test_workspace, tag_audit_id, is_owner=True)
    await db_session.refresh(q)
    assert q.tags == ["rag"]

    # 3. Competency benchmark customization (T2 HITL) -> normalizes weights, saves focus_notes, NEVER alters SkillState!
    _, st_bm_insp, _ = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="tc-bmi",
        tc_name="manage_competency_benchmark",
        tc_arguments={"action": "inspect"},
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert st_bm_insp.status == "ok"

    # Use first workspace skill name/key
    ws_bm = await cfg_api.patch_benchmark_skill_targets(
        cfg_api.SkillTargetsPatchBody(
            updates=[
                cfg_api.SkillTargetPatchItem(
                    skill=skill.key,
                    target_level=4.5,
                    weight_pct=35,
                    focus_notes="重点考察生产级 ReAct 容错、幂等审批与压测指标",
                )
            ]
        ),
        db_session,
        test_workspace,
        principal=None,
    )
    assert sum(s["weight_pct"] for s in ws_bm["skills"]) == 100
    assert any("生产级 ReAct 容错" in s["focus_notes"] for s in ws_bm["skills"])
    await db_session.refresh(sk_state)
    assert sk_state.estimated_level == 2.7  # Evidence integrity strictly preserved!

    # 4. Appearance client_effects + Category C Guarded Link
    _, st_app, _ = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="tc-app",
        tc_name="configure_workspace_and_preferences",
        tc_arguments={"action": "set_appearance", "theme": "dark", "locale": "en"},
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert st_app.status == "applied"
    assert {"type": "set_theme", "value": "dark"} in st_app.client_effects
    assert {"type": "set_locale", "value": "en"} in st_app.client_effects

    _, st_guard, _ = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="tc-guard",
        tc_name="configure_workspace_and_preferences",
        tc_arguments={"action": "open_guarded_setting", "guarded_topic": "delete_workspace"},
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert st_guard.status == "guarded"
    assert st_guard.config_cards[0]["kind"] == "guarded_link"
    assert st_guard.config_cards[0]["link_to"] == "/settings?tab=account"
