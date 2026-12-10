"""End-to-end tests for streamlined workspace config & learning goals tools (Keep 2, Cut 15+)."""
from __future__ import annotations

import hashlib
import json
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.harness.loop import BoundedReActBudget, execute_single_agent_tool
from app.ai.harness.tools import (
    AgentToolContext,
    approve_tool_invocation,
    get_agent_tool_registry,
    get_study_chat_native_tools,
)
from app.ai.harness.tools.registry import CONFIG_CONTROL_TOOL_NAMES
from app.api.v1 import config_actions as cfg_api
from app.api.v1 import study_chat as chat_api
from app.domains.config_control import (
    list_github_repos_for_user,
    resolve_effective_turn_runtime,
    save_workspace_github_pat,
    undo_config_audit,
)
from app.domains.study.agent_tools.config_tools import (
    CONFIG_CONTROL_TOOL_SPECS,
    CONFIG_HITL_COMMITTERS,
)
from app.domains.study.chat.capacity import select_turn_tool_flags
from app.domains.study.routing_policy import profile as routing_profile
from app.models import (
    AppSetting,
    LearningTask,
    Skill,
    SkillState,
    StudyMessage,
)
from app.models.auth import AuthAccount
from app.models.workspace import User
from app.models.workspace_skill import WorkspaceSkill
from app.platform.auth.local_credentials import AuthenticatedPrincipal
from app.platform.auth.oauth import begin_oauth_flow, complete_oauth_callback
from app.platform.auth.secret_storage import open_setting
from app.platform.security.chat_secret_guard import scrub_chat_secrets

DELETED_OPS_TOOL_NAMES = frozenset(
    {
        "configure_models_and_tokens",
        "manage_projects_and_github",
        "submit_user_feedback",
        "manage_library_content",
        "manage_competency_benchmark",
        "configure_workspace_and_preferences",
    }
)


def test_secret_guard_and_stable_two_tool_surface():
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

    # Exactly 2 lightweight cognitive tools & 2 learning-goal HITL committers remain
    assert [spec.name for spec in CONFIG_CONTROL_TOOL_SPECS] == [
        "inspect_workspace_config",
        "manage_learning_goals",
    ]
    assert CONFIG_CONTROL_TOOL_NAMES == frozenset({"inspect_workspace_config", "manage_learning_goals"})
    assert set(CONFIG_HITL_COMMITTERS.keys()) == {
        "propose_update_learning_direction",
        "propose_create_learning_task",
    }

    # C3 Prefix KV Cache: both tools stay permanently in the stable tool list (not toggled per turn)
    for prompt in (
        "解释一下 Transformer 的自注意力机制",
        "查看当前工作区模型与能力域",
        "帮我调整学习目标方向并新建一个复测任务",
        "把界面切换成深色主题",
    ):
        flags = select_turn_tool_flags({"coach": {}, "action": "explain"}, prompt)
        assert flags["include_config_tools"] is True, f"Expected stable include_config_tools=True for: {prompt}"

    default_tools = get_study_chat_native_tools()
    default_names = {t["function"]["name"] for t in default_tools}
    assert {"inspect_workspace_config", "manage_learning_goals"} <= default_names
    assert default_names.isdisjoint(DELETED_OPS_TOOL_NAMES)

    reg = get_agent_tool_registry()
    assert {"inspect_workspace_config", "manage_learning_goals"} <= set(reg.keys())
    assert set(reg.keys()).isdisjoint(DELETED_OPS_TOOL_NAMES)

    # Deterministic ordering across calls (KV Cache prefix hash stability)
    sha1 = hashlib.sha256(json.dumps(default_tools, sort_keys=False).encode("utf-8")).hexdigest()
    sha2 = hashlib.sha256(json.dumps(get_study_chat_native_tools(), sort_keys=False).encode("utf-8")).hexdigest()
    assert sha1 == sha2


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
    assert (reply_msg.coach or {}).get("_principal", {}).get("is_owner") is True
    public_view = chat_api.message_item(reply_msg)
    assert "_principal" not in public_view
    assert "secret_redacted" in public_view


@pytest.mark.asyncio
async def test_llm_runtime_rest_api_override_and_undo(db_session, test_workspace):
    updated = await cfg_api.put_workspace_llm_runtime(
        cfg_api.LlmRuntimeUpdateBody(thinking_mode="disabled", output_budget_preset="concise"),
        db_session,
        test_workspace,
        principal=None,
    )
    audit_id = updated["audit_id"]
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

    undo_res = await undo_config_audit(db_session, test_workspace, audit_id, is_owner=False)
    assert undo_res["ok"] is True
    await db_session.refresh(test_workspace)
    eff_after_undo = resolve_effective_turn_runtime(test_workspace.preferences, None, server_budget=8192)
    assert eff_after_undo["thinking_mode"] == "auto"
    assert eff_after_undo["effective_max_output_tokens"] == 4096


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
        started = await begin_oauth_flow(
            db_session,
            "github",
            public_origin="https://interview-buddy.com",
            intent="github_repo",
            account_id=acct.id,
            redirect_to="/chat/349",
        )
        assert "scope=read%3Auser+user%3Aemail+repo" in started["authorize_url"]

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

        row = await db_session.get(AppSetting, setting_key)
        assert row is not None
        assert "gho_test_repo_oauth_token_1234567890" not in json.dumps(row.value)
        opened = open_setting(setting_key, row.value)
        assert opened["token"] == "gho_test_repo_oauth_token_1234567890"
        assert opened["github_login"] == "octo-dev"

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
async def test_inspect_workspace_config_and_manage_learning_goals_end_to_end(db_session, test_workspace):
    sess = await chat_api.create(chat_api.StartSession(topic="学习目标协作测试"), db_session, test_workspace)
    sid = sess["id"]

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
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    reg = get_agent_tool_registry()
    budget = BoundedReActBudget()
    ctx = AgentToolContext(workspace_id=test_workspace.id, session_id=sid, is_owner=True)

    # 1. inspect_workspace_config (overview / models / benchmark) — read-only, secrets masked
    for dom in ("overview", "models", "benchmark"):
        wire, step, _ = await execute_single_agent_tool(
            factory,
            ctx,
            tc_id=f"tc-insp-{dom}",
            tc_name="inspect_workspace_config",
            tc_arguments={"domain": dom},
            round_no=1,
            registry=reg,
            budget=budget,
        )
        assert step.status == "ok"
        assert step.config_cards and step.config_cards[0]["kind"] == "status_card"
        assert "_ui_config_card" not in wire["content"]
        payload = json.loads(wire["content"])
        assert payload["ok"] is True
        if dom == "overview":
            assert "workspace" in payload and "model" in payload and "competency_domains" in payload
            assert len(payload["competency_domains"]) == 2

    # 2a. manage_learning_goals -> propose_update_learning_direction (role + skill_updates + SkillState immutability + Undo)
    _, step_dir, prop_dir = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="tc-dir",
        tc_name="manage_learning_goals",
        tc_arguments={
            "action": "propose_update_learning_direction",
            "target_role": "AI Agent 架构师",
            "skill_updates": [
                {
                    "skill": skill.key,
                    "target_level": 4.4,
                    "weight_pct": 65,
                    "focus_notes": "重点演练端到端边界追问与系统评测",
                }
            ],
        },
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert step_dir.status == "pending_approval"
    assert prop_dir is not None and prop_dir["tool_name"] == "propose_update_learning_direction"

    approved_dir = await approve_tool_invocation(
        db_session,
        test_workspace.id,
        prop_dir["invocation_id"],
        is_owner=True,
    )
    assert approved_dir["status"] == "EXECUTED"
    result_dir = approved_dir["result"]
    assert result_dir["target_role"] == "AI Agent 架构师"
    assert sum(s["weight_pct"] for s in result_dir["skills"]) == 100
    assert any("端到端边界追问" in s["focus_notes"] for s in result_dir["skills"])

    # Evidence integrity strictly preserved!
    await db_session.refresh(sk_state)
    assert sk_state.estimated_level == 2.7

    # Undo reverts learning direction cleanly
    undo_dir = await undo_config_audit(db_session, test_workspace, result_dir["audit_id"], is_owner=True)
    assert undo_dir["ok"] is True
    await db_session.refresh(test_workspace)
    assert test_workspace.target_role != "AI Agent 架构师"

    # 2b. Legacy industry alias `finance_consulting` normalizes cleanly to `management_consulting`
    _, step_ind, prop_ind = await execute_single_agent_tool(
        factory,
        ctx,
        tc_id="tc-ind",
        tc_name="manage_learning_goals",
        tc_arguments={
            "action": "propose_update_learning_direction",
            "target_role": "管理咨询顾问",
            "industry_key": "finance_consulting",
            "focus_domains": ["MECE 商业案例拆解", "市场规模测算 (Sizing)"],
        },
        round_no=1,
        registry=reg,
        budget=budget,
    )
    assert step_ind.status == "pending_approval"
    assert prop_ind is not None
    approved_ind = await approve_tool_invocation(
        db_session,
        test_workspace.id,
        prop_ind["invocation_id"],
        is_owner=True,
    )
    assert approved_ind["status"] == "EXECUTED"
    assert approved_ind["result"]["industry_key"] == "management_consulting"
    assert {"MECE 商业案例拆解", "市场规模测算 (Sizing)"}.issubset(
        {s["name"] for s in approved_ind["result"]["skills"]}
    )
    await db_session.refresh(sk_state)
    assert sk_state.estimated_level == 2.7

    # 3. manage_learning_goals -> propose_create_learning_task (both PRACTICE & RETEST)
    for idx, (kind, title) in enumerate(
        (
            ("PRACTICE", "手写 Hybrid RRF 召回与评测脚本"),
            ("RETEST", "同域复测：RAG 召回质量与延迟权衡"),
        ),
        start=1,
    ):
        _, step_task, prop_task = await execute_single_agent_tool(
            factory,
            ctx,
            tc_id=f"tc-task-{idx}",
            tc_name="manage_learning_goals",
            tc_arguments={
                "action": "propose_create_learning_task",
                "task_title": title,
                "task_kind": kind,
                "task_skill_key": skill.key,
                "task_why": "针对上一轮失分点专项巩固",
                "task_est_minutes": 25,
                "task_due_in_days": 3,
            },
            round_no=1,
            registry=reg,
            budget=budget,
        )
        assert step_task.status == "pending_approval"
        assert prop_task is not None and prop_task["tool_name"] == "propose_create_learning_task"

        approved_task = await approve_tool_invocation(
            db_session,
            test_workspace.id,
            prop_task["invocation_id"],
            is_owner=True,
        )
        assert approved_task["status"] == "EXECUTED"
        task_id = approved_task["result"]["task_id"]
        task_row = await db_session.get(LearningTask, task_id)
        assert task_row is not None
        assert task_row.title == title
        assert task_row.kind == kind
        assert task_row.status == LearningTask.STATUS_PENDING
        assert task_row.retest_round == (1 if kind == "RETEST" else 0)

    # 4. REST PATCH /benchmark/skills/targets keeps working & preserves SkillState immutability
    ws_bm = await cfg_api.patch_benchmark_skill_targets(
        cfg_api.SkillTargetsPatchBody(
            updates=[
                cfg_api.SkillTargetPatchItem(
                    skill="MECE 商业案例拆解",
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
    assert sk_state.estimated_level == 2.7
