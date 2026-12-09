"""Stdio entrypoint for InterviewBuddy's 5-tool MCP evidence server (`python -m app.entrypoints.mcp_evidence_server`)."""
from __future__ import annotations

import asyncio

from app.ai.harness.mcp.server import run_stdio_server
import app.ai.harness.tools  # noqa: F401  # bootstrap tools catalog before domain agent_tools
import app.domains.study.agent_tools.read_tools  # noqa: F401  # registers MCP handlers & domain validators


def main() -> None:
    asyncio.run(run_stdio_server())


if __name__ == "__main__":
    main()
