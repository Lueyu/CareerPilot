"""Agent 工具注册表协议与 Tier-1 HITL 提案审批执行框架（B1 / K2）。"""
from app.ai.harness.tools.hitl import (
    _persist_proposal_idempotent,
    approve_tool_invocation,
    register_hitl_committer,
    reject_tool_invocation,
    serialize_invocation,
)
from app.ai.harness.tools.registry import (
    AGENT_TOOLS_VERSION,
    VALID_SIDE_EFFECT_LEVELS,
    AgentToolContext,
    AgentToolSpec,
    SideEffectLevel,
    StrictToolArgs,
    ToolHandler,
    agent_tools_prompt,
    ensure_default_tools_bootstrapped,
    get_agent_openai_tools,
    get_agent_tool_registry,
    get_study_chat_native_tools,
    get_visual_tools_runtime,
    register_agent_tool,
    register_read_only_tools,
    register_visual_tools_provider,
    validate_tool_arguments,
)

READ_ONLY_TOOL_SPECS: tuple[AgentToolSpec, ...] = ()
ensure_default_tools_bootstrapped()

__all__ = [
    "AGENT_TOOLS_VERSION",
    "AgentToolContext",
    "AgentToolSpec",
    "READ_ONLY_TOOL_SPECS",
    "SideEffectLevel",
    "StrictToolArgs",
    "ToolHandler",
    "VALID_SIDE_EFFECT_LEVELS",
    "_persist_proposal_idempotent",
    "agent_tools_prompt",
    "approve_tool_invocation",
    "get_agent_openai_tools",
    "get_agent_tool_registry",
    "get_study_chat_native_tools",
    "get_visual_tools_runtime",
    "register_agent_tool",
    "register_hitl_committer",
    "register_read_only_tools",
    "register_visual_tools_provider",
    "reject_tool_invocation",
    "serialize_invocation",
    "validate_tool_arguments",
]
