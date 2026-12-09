"""Standard MCP Server/Client decoupling for InterviewBuddy's 5 read-only evidence tools (R3)."""
from app.ai.harness.mcp.client import McpEvidenceClient, get_default_mcp_client
from app.ai.harness.mcp.gateway import (
    MCP_EVIDENCE_TOOL_NAMES,
    TRANSPORT_ERROR_CODES,
    McpCircuitBreaker,
    McpPermissionGateway,
    is_safe_mcp_source_path,
    is_transport_failure_payload,
    register_mcp_domain_validators,
    run_with_mcp_timeout,
)
from app.ai.harness.mcp.server import (
    McpEvidenceToolBinding,
    create_mcp_evidence_server,
    register_mcp_evidence_handlers,
    run_stdio_server,
)

__all__ = [
    "MCP_EVIDENCE_TOOL_NAMES",
    "McpCircuitBreaker",
    "McpEvidenceClient",
    "McpEvidenceToolBinding",
    "McpPermissionGateway",
    "TRANSPORT_ERROR_CODES",
    "create_mcp_evidence_server",
    "get_default_mcp_client",
    "is_safe_mcp_source_path",
    "is_transport_failure_payload",
    "register_mcp_domain_validators",
    "register_mcp_evidence_handlers",
    "run_stdio_server",
    "run_with_mcp_timeout",
]
