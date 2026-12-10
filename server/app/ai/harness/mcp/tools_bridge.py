"""Registry-driven MCP Toolset bridge, scope filtering, ToolAnnotations & ask_coach hook."""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
import json
from typing import Any

from fastapi import HTTPException
import mcp.types as mcp_types
from mcp.server.lowlevel import Server
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.contracts.specs import (
    EXEC_TOOL_ORDER,
    OpSpec,
    WEB_TOOL_NAME,
)
from app.ai.harness.mcp.auth import MCP_SCOPE_COACH
from app.ai.harness.mcp.elicitation import (
    ProgressCallback,
    make_progress_callback,
    maybe_present_mcp_elicitation,
)
from app.ai.harness.mcp.gateway import (
    MCP_COACH_TOOL_NAME,
    MCP_READ_TOOL_NAMES,
    authorize_harness_mcp_call,
    effective_mcp_scopes,
    required_scope_for_tool,
)
from app.ai.harness.registry import HarnessRegistry
from app.ai.harness.tools.generic.errors import (
    build_runtime_capabilities,
    resolve_harness_registry,
    resolve_pack_contract,
    teaching_error,
)
from app.ai.harness.tools.generic.resource_tools import _resolve_effective_pack
from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.ai.harness.tools.toolset import ToolsetComposer
from app.ai.harness.tools.validation import validate_tool_arguments
from app.ai.telemetry.diagnostics import redact_sensitive_payload
from app.platform.security.chat_secret_guard import scrub_chat_secrets

DESTRUCTIVE_MCP_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "propose_resource_change",
        EXEC_TOOL_ORDER[1],
    }
)

McpCoachRunner = Callable[..., Awaitable[dict[str, Any]]]
_MCP_COACH_RUNNER: McpCoachRunner | None = None


class AskCoachArgs(StrictToolArgs):
    message: str = Field(
        min_length=1,
        max_length=8000,
        description="Question, answer attempt, or coaching prompt sent to InterviewBuddy coach.",
    )
    skill: str | None = Field(
        default=None,
        max_length=64,
        description="Optional skill or /command (e.g. grill, plan, review, case, sysdesign).",
    )
    session_id: int | None = Field(
        default=None,
        gt=0,
        description="Optional existing StudySession ID within the active workspace to continue.",
    )


def register_mcp_coach_runner(runner: McpCoachRunner) -> None:
    """Register domain-layer ask_coach runner lazily while preserving the 4-layer DAG."""
    global _MCP_COACH_RUNNER
    _MCP_COACH_RUNNER = runner


def get_mcp_coach_runner() -> McpCoachRunner | None:
    """Return currently registered MCP coach runner callback, if any."""
    return _MCP_COACH_RUNNER


def annotations_for_op(op: OpSpec) -> mcp_types.ToolAnnotations:
    """Compute MCP ToolAnnotations directly from an OpSpec contract."""
    is_read = bool(op.readonly or op.risk == "T0")
    is_destructive = bool(op.risk == "T3" or op.name in ("delete", "purge", "remove", "sandbox_run"))
    return mcp_types.ToolAnnotations(
        readOnlyHint=is_read,
        destructiveHint=is_destructive and not is_read,
        idempotentHint=bool(is_read or op.idempotent),
        openWorldHint=False,
    )


def annotations_for_tool_spec(
    spec: AgentToolSpec,
    *,
    registry: HarnessRegistry | None = None,
) -> mcp_types.ToolAnnotations:
    """Compute MCP ToolAnnotations directly from an AgentToolSpec."""
    del registry
    if spec.name == MCP_COACH_TOOL_NAME:
        return mcp_types.ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        )
    if spec.name in MCP_READ_TOOL_NAMES or spec.side_effect_level == "READ_ONLY":
        is_web = spec.name == WEB_TOOL_NAME
        return mcp_types.ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=not is_web,
            openWorldHint=is_web,
        )
    is_destructive = spec.name in DESTRUCTIVE_MCP_TOOL_NAMES
    is_idem = bool(getattr(spec, "idempotent", False))
    return mcp_types.ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=is_destructive,
        idempotentHint=is_idem,
        openWorldHint=False,
    )


def compose_mcp_tool_specs(
    ctx: AgentToolContext,
    *,
    registry: HarnessRegistry | None = None,
) -> tuple[AgentToolSpec, ...]:
    """Compose workspace & pack-scoped AgentToolSpecs from ToolsetComposer (zero hand schemas)."""
    reg = registry or resolve_harness_registry()
    runtime = build_runtime_capabilities(ctx)
    pack = _resolve_effective_pack(ctx) or resolve_pack_contract(ctx)
    return ToolsetComposer().compose_specs(runtime, registry=reg, pack=pack)


def list_mcp_tools_for_context(
    ctx: AgentToolContext,
    *,
    registry: HarnessRegistry | None = None,
) -> list[mcp_types.Tool]:
    """Build MCP `Tool` descriptors strictly from ToolsetComposer specs + gated `ask_coach`."""
    reg = registry or resolve_harness_registry()
    scopes = effective_mcp_scopes(ctx)
    composed = compose_mcp_tool_specs(ctx, registry=reg)

    tools: list[mcp_types.Tool] = []
    for spec in composed:
        if required_scope_for_tool(spec.name) not in scopes:
            continue
        fn = spec.to_openai_schema()["function"]
        tools.append(
            mcp_types.Tool(
                name=fn["name"],
                description=fn["description"],
                inputSchema=fn["parameters"],
                annotations=annotations_for_tool_spec(spec, registry=reg),
            )
        )

    if MCP_SCOPE_COACH in scopes:
        tools.append(
            mcp_types.Tool(
                name=MCP_COACH_TOOL_NAME,
                description="Ask InterviewBuddy Coach within the workspace StudySession (loads Pack, Twin, and Skills; enforces channel='mcp').",
                inputSchema=AskCoachArgs.model_json_schema(),
                annotations=mcp_types.ToolAnnotations(
                    readOnlyHint=False,
                    destructiveHint=False,
                    idempotentHint=False,
                    openWorldHint=False,
                ),
            )
        )
    return tools


def sanitize_mcp_payload(value: Any) -> Any:
    """Recursively scrub secrets and credentials from any MCP payload."""
    redacted = redact_sensitive_payload(value)
    if isinstance(redacted, str):
        return scrub_chat_secrets(redacted).scrubbed_text
    if isinstance(redacted, list):
        return [sanitize_mcp_payload(item) for item in redacted]
    if isinstance(redacted, tuple):
        return [sanitize_mcp_payload(item) for item in redacted]
    if isinstance(redacted, Mapping):
        return {str(k): sanitize_mcp_payload(v) for k, v in redacted.items()}
    return redacted


def format_mcp_tool_result(payload: Mapping[str, Any], *, is_error: bool = False) -> mcp_types.CallToolResult:
    """Serialize sanitized dict output into MCP CallToolResult (text + structuredContent)."""
    safe_payload = sanitize_mcp_payload(dict(payload))
    return mcp_types.CallToolResult(
        content=[
            mcp_types.TextContent(
                type="text",
                text=json.dumps(safe_payload, ensure_ascii=False, default=str),
            )
        ],
        structuredContent=safe_payload,
        isError=bool(is_error),
    )


async def _execute_ask_coach(
    session: AsyncSession,
    ctx: AgentToolContext,
    raw_arguments: dict[str, Any],
    *,
    progress_cb: ProgressCallback | None,
) -> dict[str, Any]:
    try:
        parsed = AskCoachArgs.model_validate(raw_arguments)
    except Exception as exc:
        return teaching_error(
            "INVALID_TOOL_ARGUMENTS",
            f"ask_coach invalid arguments: {exc}",
            expected_schema=AskCoachArgs.model_json_schema(),
        )

    if ctx.is_demo:
        return teaching_error(
            "DEMO_READ_ONLY",
            "演示工作区为只读状态，ask_coach 仅对个人工作区开放。",
        )
    if ctx.spend_fuse_tripped:
        return teaching_error(
            "DAILY_BUDGET_EXHAUSTED",
            "今日平台消费熔断已触发，已暂停 ask_coach 调用，请明日重试。",
        )

    runner = get_mcp_coach_runner()
    if runner is None:
        return teaching_error(
            "COACH_RUNNER_UNAVAILABLE",
            "MCP coach runner is not registered in this runtime.",
        )

    if progress_cb is not None:
        await progress_cb(0.1, 1.0, "Starting InterviewBuddy coach turn...")
    out = await runner(
        session,
        ctx,
        message=parsed.message,
        skill=parsed.skill,
        session_id=parsed.session_id,
        progress_callback=progress_cb,
    )
    if progress_cb is not None:
        await progress_cb(1.0, 1.0, "Coach turn completed.")
    return out


async def execute_harness_mcp_tool(
    server: Server,
    session: AsyncSession,
    ctx: AgentToolContext,
    *,
    name: str,
    arguments: dict[str, Any] | None,
) -> mcp_types.CallToolResult:
    """Authorize, validate, execute, progress-notify, and elicit a harness MCP tool call."""
    args = dict(arguments or {})
    deny = authorize_harness_mcp_call(ctx, name, args)
    if deny is not None:
        return format_mcp_tool_result(
            teaching_error(deny["error_code"], deny["message"]),
            is_error=True,
        )
    if ctx.channel != "mcp":
        ctx = AgentToolContext(**{**ctx.__dict__, "channel": "mcp"})

    progress_cb = make_progress_callback(server)

    if name == MCP_COACH_TOOL_NAME:
        coach_out = await _execute_ask_coach(session, ctx, args, progress_cb=progress_cb)
        return format_mcp_tool_result(coach_out, is_error=not bool(coach_out.get("ok", True)))

    reg = resolve_harness_registry()
    composed = {spec.name: spec for spec in compose_mcp_tool_specs(ctx, registry=reg)}
    spec = composed.get(name)
    if spec is None:
        return format_mcp_tool_result(
            teaching_error(
                "TOOL_NOT_AVAILABLE",
                f"Tool `{name}` is not enabled for active workspace/pack.",
                suggestions=sorted(composed.keys()),
            ),
            is_error=True,
        )

    parsed_args, err_obs = validate_tool_arguments(spec, args)
    if err_obs is not None:
        return format_mcp_tool_result(err_obs, is_error=True)

    if name == "run_workflow" and progress_cb is not None:
        wf_name = str(getattr(parsed_args, "workflow", ""))
        wf_act = str(getattr(parsed_args, "action", ""))
        await progress_cb(0.15, 1.0, f"Executing workflow {wf_name}.{wf_act}...")

    try:
        raw_result = await spec.handler(session, ctx, parsed_args)
    except HTTPException as exc:
        detail = exc.detail
        code = str(detail.get("code") or "TOOL_HTTP_ERROR") if isinstance(detail, dict) else "TOOL_HTTP_ERROR"
        msg = str(detail.get("message") or detail) if isinstance(detail, dict) else str(detail)
        return format_mcp_tool_result(
            teaching_error(code, msg),
            is_error=True,
        )
    except ValueError as exc:
        return format_mcp_tool_result(
            teaching_error("TOOL_EXECUTION_ERROR", str(exc)),
            is_error=True,
        )

    if name == "run_workflow" and progress_cb is not None:
        await progress_cb(1.0, 1.0, "Workflow call completed.")

    final_result = await maybe_present_mcp_elicitation(
        server,
        session,
        ctx,
        tool_name=name,
        result=dict(raw_result),
    )
    return format_mcp_tool_result(final_result)
