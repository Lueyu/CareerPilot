"""Tests for generic local exec tools (`run_readonly_command`, `sandbox_run`), PolicyEngine gating, and ToolsetComposer."""
from __future__ import annotations

import subprocess
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, ValidationError

from app.ai.harness.contracts import (
    CapabilityPlugin,
    OpSpec,
    PackContract,
    ResourceKind,
    RuntimeCapabilities,
)
from app.ai.harness.registry import bootstrap as reg_bootstrap, get_harness_registry
from app.ai.harness.tools import AgentToolContext, approve_tool_invocation
from app.ai.harness.tools.toolset import EXEC_TOOL_ORDER, MAX_TOOLS_PER_SESSION, ToolsetComposer
from app.models import StudySession


def test_toolset_composer_gates_exec_tools_by_paired_docker_and_pack() -> None:
    composer = ToolsetComposer()
    assert EXEC_TOOL_ORDER == ("run_readonly_command", "sandbox_run")
    assert MAX_TOOLS_PER_SESSION == 18

    # Unpaired device -> neither exec tool even if docker capability string is set
    rt_unpaired = RuntimeCapabilities(
        web_search_enabled=True,
        paired_devices=(),
        device_capabilities=frozenset({"docker"}),
    )
    unpaired_names = [t["function"]["name"] for t in composer.compose(rt_unpaired)]
    assert "run_readonly_command" not in unpaired_names
    assert "sandbox_run" not in unpaired_names

    # Paired without docker -> run_readonly_command only
    rt_paired = RuntimeCapabilities(
        web_search_enabled=False,
        paired_devices=("mbp-1",),
        device_capabilities=frozenset(),
    )
    paired_names = [t["function"]["name"] for t in composer.compose(rt_paired)]
    assert "run_readonly_command" in paired_names
    assert "sandbox_run" not in paired_names
    assert len(paired_names) == 16

    # Paired + docker + web_search -> exact 18 tools
    rt_full = RuntimeCapabilities(
        web_search_enabled=True,
        paired_devices=("mbp-1",),
        device_capabilities=frozenset({"docker"}),
    )
    full_tools = composer.compose(rt_full)
    full_names = [t["function"]["name"] for t in full_tools]
    assert len(full_tools) == 18
    assert "run_readonly_command" in full_names
    assert "sandbox_run" in full_names

    # Pack gating: missing repo_scan excludes exec tools; ui_capabilities={'sandbox': False} excludes sandbox_run
    consulting_pack = PackContract(id="consulting", capabilities=frozenset())
    consulting_names = [t["function"]["name"] for t in composer.compose(rt_full, pack=consulting_pack)]
    assert "run_readonly_command" not in consulting_names
    assert "sandbox_run" not in consulting_names

    no_sandbox_pack = PackContract(
        id="ai-lite",
        capabilities=frozenset({"repo_scan"}),
        ui_capabilities={"sandbox": False},
    )
    no_sbx_names = [t["function"]["name"] for t in composer.compose(rt_full, pack=no_sandbox_pack)]
    assert "run_readonly_command" in no_sbx_names
    assert "sandbox_run" not in no_sbx_names


def test_exec_tool_schemas_are_strict_and_network_false() -> None:
    from app.ai.harness.tools.generic.exec_tools import (
        RUN_READONLY_COMMAND_SPEC,
        SANDBOX_RUN_SPEC,
        RunReadonlyCommandArgs,
        SandboxRunArgs,
    )

    ro_schema = RUN_READONLY_COMMAND_SPEC.to_openai_schema()
    sbx_schema = SANDBOX_RUN_SPEC.to_openai_schema()
    assert ro_schema["function"]["parameters"]["additionalProperties"] is False
    assert sbx_schema["function"]["parameters"]["additionalProperties"] is False
    assert RUN_READONLY_COMMAND_SPEC.side_effect_level == "READ_ONLY"
    assert SANDBOX_RUN_SPEC.side_effect_level == "PROPOSAL_WRITE"

    with pytest.raises(ValidationError):
        RunReadonlyCommandArgs(repo="myrepo", argv=[])
    with pytest.raises(ValidationError):
        SandboxRunArgs(code="print(1)", network=True)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_run_readonly_command_dispatch_device_checks_and_defensive_argv(
    db_session, test_workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ai.harness.tools.generic.exec_tools import (
        RunReadonlyCommandArgs,
        run_readonly_command_tool,
    )

    def _forbid_subproc(*_a, **_kw):
        raise AssertionError("Server MUST NEVER execute local commands")

    monkeypatch.setattr(subprocess, "run", _forbid_subproc)

    # 1. Unpaired device -> DEVICE_REQUIRED
    ctx_unpaired = AgentToolContext(workspace_id=test_workspace.id, paired_devices=())
    res_unpaired = await run_readonly_command_tool(
        db_session,
        ctx_unpaired,
        RunReadonlyCommandArgs(repo="agent-interview", argv=["git", "log", "-n", "3"]),
    )
    assert res_unpaired["ok"] is False
    assert res_unpaired["error_code"] == "DEVICE_REQUIRED"
    assert res_unpaired["ui_navigate"] == "/settings/devices"

    # 2. Paired but offline -> DEVICE_OFFLINE with queue option
    ctx_offline = AgentToolContext(
        workspace_id=test_workspace.id,
        paired_devices=("mbp-1",),
        online_devices=(),
    )
    res_offline = await run_readonly_command_tool(
        db_session,
        ctx_offline,
        RunReadonlyCommandArgs(repo="agent-interview", argv=["git", "log", "-n", "3"]),
    )
    assert res_offline["ok"] is False
    assert res_offline["error_code"] == "DEVICE_OFFLINE"
    assert res_offline["queue_available"] is True
    assert res_offline["ui_navigate"] == "/settings/devices"

    # 3. Online paired device -> dangerous argv rejected defensively on server
    ctx_online = AgentToolContext(
        workspace_id=test_workspace.id,
        paired_devices=("mbp-1",),
        online_devices=("mbp-1",),
        device_capabilities=frozenset({"readonly_exec"}),
    )
    for bad_argv in (
        ["git", "-c", "core.fsmonitor=id", "log"],
        ["git", "diff", "--output=/tmp/x"],
        ["git", "push", "origin", "main"],
        ["rg", "foo;id"],
        ["rg", "secret", "../outside.py"],
        ["rg", "root", "/etc/passwd"],
    ):
        bad_res = await run_readonly_command_tool(
            db_session,
            ctx_online,
            RunReadonlyCommandArgs(repo="agent-interview", argv=bad_argv),
        )
        assert bad_res["ok"] is False
        assert bad_res["error_code"] == "DISALLOWED_READONLY_COMMAND"

    # 4. Online paired device + valid argv -> clean device dispatch payload (zero server exec)
    ok_res = await run_readonly_command_tool(
        db_session,
        ctx_online,
        RunReadonlyCommandArgs(repo="agent-interview", argv=["git", "log", "-n", "5", "--oneline"]),
    )
    assert ok_res["ok"] is True
    assert ok_res["dispatched_to_device"] is True
    assert ok_res["server_exec"] is False
    assert ok_res["device_id"] == "mbp-1"
    assert ok_res["task_kind"] == "project.git_digest"
    assert ok_res["task_payload"]["argv"] == ["git", "log", "-n", "5", "--oneline"]

    # 5. When device_task ResourceKind is registered (W3-C integration), tool enqueues via it
    reg = get_harness_registry()
    orig_plugins = list(reg.list_plugins())
    reg.clear()
    monkeypatch.setattr(reg_bootstrap, "_PLUGINS_BOOTSTRAPPED", True)
    enqueued: list[dict[str, Any]] = []

    class _CreateDeviceTaskArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")
        kind: str
        params: dict[str, Any] = {}
        device_id: str | None = None

    class _DeviceTaskItem(BaseModel):
        model_config = ConfigDict(extra="forbid")
        id: int
        kind: str

    async def _noop_list(_s, _c, **_kw):
        return []

    async def _noop_get(_s, _c, _id):
        return None

    async def _create_task(_s, _c, args: _CreateDeviceTaskArgs):
        enqueued.append(args.model_dump())
        return {"ok": True, "id": 901, "kind": args.kind, "status": "queued"}

    try:
        reg.register_plugin(
            CapabilityPlugin(
                id="test_devices",
                resources=(
                    ResourceKind(
                        kind="device_task",
                        description="Device task mailbox",
                        item_model=_DeviceTaskItem,
                        list_handler=_noop_list,
                        get_handler=_noop_get,
                        ops={
                            "create": OpSpec(
                                name="create",
                                args_model=_CreateDeviceTaskArgs,
                                risk="T0",
                                handler=_create_task,
                            )
                        },
                    ),
                ),
            )
        )
        mailbox_res = await run_readonly_command_tool(
            db_session,
            ctx_online,
            RunReadonlyCommandArgs(repo="agent-interview", argv=["rg", "-n", "PolicyEngine", "server"]),
        )
        assert mailbox_res["ok"] is True
        assert mailbox_res["task_id"] == 901
        assert len(enqueued) == 1
        assert enqueued[0]["kind"] == "project.git_digest"
        assert enqueued[0]["device_id"] == "mbp-1"
    finally:
        reg.clear()
        for p in orig_plugins:
            reg.register_plugin(p)


@pytest.mark.asyncio
async def test_sandbox_run_t2_hitl_policy_and_web_approval_dispatch(
    db_session, test_workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ai.harness.tools.generic.exec_tools import SandboxRunArgs, sandbox_run_tool

    def _forbid_subproc(*_a, **_kw):
        raise AssertionError("Server MUST NEVER spawn Docker or run user code")

    monkeypatch.setattr(subprocess, "run", _forbid_subproc)

    sess = StudySession(workspace_id=test_workspace.id, title="W3D Sandbox HITL", context={})
    db_session.add(sess)
    await db_session.flush()

    # 1. Missing docker capability -> DEVICE_CAPABILITY_REQUIRED
    ctx_no_docker = AgentToolContext(
        workspace_id=test_workspace.id,
        session_id=sess.id,
        paired_devices=("mbp-1",),
        online_devices=("mbp-1",),
        device_capabilities=frozenset(),
    )
    no_doc = await sandbox_run_tool(
        db_session,
        ctx_no_docker,
        SandboxRunArgs(code="print(1)"),
    )
    assert no_doc["ok"] is False
    assert no_doc["error_code"] == "DEVICE_CAPABILITY_REQUIRED"

    # 2. Docker device offline -> DEVICE_OFFLINE
    ctx_offline = AgentToolContext(
        workspace_id=test_workspace.id,
        session_id=sess.id,
        paired_devices=("mbp-1",),
        online_devices=(),
        device_capabilities=frozenset({"docker"}),
    )
    off = await sandbox_run_tool(db_session, ctx_offline, SandboxRunArgs(code="print(1)"))
    assert off["ok"] is False
    assert off["error_code"] == "DEVICE_OFFLINE"

    # 3. Demo workspace -> DEMO_READ_ONLY
    ctx_demo = AgentToolContext(
        workspace_id=test_workspace.id,
        session_id=sess.id,
        is_demo=True,
        paired_devices=("mbp-1",),
        online_devices=("mbp-1",),
        device_capabilities=frozenset({"docker"}),
    )
    demo_res = await sandbox_run_tool(db_session, ctx_demo, SandboxRunArgs(code="print(1)"))
    assert demo_res["ok"] is False
    assert demo_res["error_code"] == "DEMO_READ_ONLY"

    # 4. Valid online docker device -> T2 HITL proposal card (never executes on server!)
    ctx_ok = AgentToolContext(
        workspace_id=test_workspace.id,
        session_id=sess.id,
        channel="web",
        paired_devices=("mbp-1",),
        online_devices=("mbp-1",),
        device_capabilities=frozenset({"docker"}),
    )
    prop = await sandbox_run_tool(
        db_session,
        ctx_ok,
        SandboxRunArgs(
            repo="agent-interview",
            command=["python", "-m", "pytest", "-q"],
            files={"tests/helper.py": "VAL = 1\n"},
        ),
    )
    assert prop["ok"] is True
    assert prop["status"] == "pending_approval"
    block = prop["_ui_proposal_block"]
    assert block["risk_tier"] == "T2"
    assert block["card_kind"] == "diff_approve"
    assert block["approval_channel"] == "web"
    assert block["can_approve"] is True
    inv_id = block["invocation_id"]
    await db_session.commit()

    # Non-web channels CANNOT approve T2 sandbox proposal
    with pytest.raises(HTTPException) as bad_ch:
        await approve_tool_invocation(db_session, test_workspace.id, inv_id, channel="mcp")
    assert bad_ch.value.status_code == 403
    assert bad_ch.value.detail["code"] == "APPROVAL_CHANNEL_FORBIDDEN"

    # Web approval dispatches to device mailbox (zero server execution)
    approved = await approve_tool_invocation(db_session, test_workspace.id, inv_id, channel="web")
    assert approved["status"] == "EXECUTED"
    result_payload = approved["result"]
    assert result_payload["ok"] is True
    assert result_payload["server_exec"] is False
    assert result_payload["dispatched_to_device"] is True
    assert result_payload["network"] is False
    assert result_payload["task_kind"] == "sandbox.run_repo_tests"
