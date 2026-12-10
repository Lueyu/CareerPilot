"""默认 Agent 工具与通用 CapabilityPlugin / 视觉回退校验装配器（供 `app.ai.harness.tools` 惰性加载）。"""
from __future__ import annotations

from app.ai.harness.registry import ensure_plugins_bootstrapped
from app.ai.harness.tools.registry import register_visual_tools_provider
from app.domains.study.teaching_tools import (
    MAX_VISUAL_BLOCKS,
    TEACHING_VISUAL_TOOLS,
    validate_visual_tool_call,
)
from app.entrypoints.mcp_evidence_server import register_default_mcp_evidence_tools


def register_default_agent_tools() -> None:
    """Bootstrap fallback visual validator, MCP evidence bindings, and CapabilityPlugins."""
    register_visual_tools_provider(
        TEACHING_VISUAL_TOOLS,
        validate_visual_tool_call,
        max_blocks=MAX_VISUAL_BLOCKS,
    )
    register_default_mcp_evidence_tools()
    try:
        ensure_plugins_bootstrapped()
    except Exception:
        # Standalone unit tests may clear or mock HarnessRegistry plugins cleanly.
        pass


__all__ = ["register_default_agent_tools"]
