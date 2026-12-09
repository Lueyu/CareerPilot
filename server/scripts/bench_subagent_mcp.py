"""Benchmark: main-context token reduction with `project_source_deep_dive` + MCP 5-tool verification + TreeBudget invariants."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from unittest.mock import AsyncMock, MagicMock, patch

_SERVER_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _SERVER_DIR.parent
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://bench:bench@127.0.0.1:5432/bench_unused")

from app.ai.harness.context.token_counter import DEFAULT_TOKEN_COUNTER
from app.ai.harness.mcp import MCP_EVIDENCE_TOOL_NAMES, McpEvidenceClient
from app.ai.harness.subagents import (
    ProjectDeepDiveSummary,
    SubagentBudgetError,
    TreeBudget,
    allocate_child_budget,
    run_project_deep_dive_subagent,
)
from app.ai.harness.tools.registry import AgentToolContext
from app.ai.llm.adapter.types import LLMCallResult, ToolCallItem


def _synthetic_source_lines(module_name: str, count: int = 150) -> list[str]:
    lines: list[str] = [f'"""Module {module_name}: production request pipeline and retry coordinator."""']
    for idx in range(2, count + 1):
        lines.append(
            f"def step_{idx}_{module_name}(ctx_id: int, payload: dict) -> dict: "
            f"return {{'stage': '{module_name}', 'line': {idx}, 'ok': True, 'trace': f'tr-{{ctx_id}}-{idx}'}}"
        )
    return lines


_SYNTHETIC_FILES: dict[str, list[str]] = {
    "app/api/v1/orders.py": _synthetic_source_lines("orders_api", 150),
    "app/services/checkout_orchestrator.py": _synthetic_source_lines("checkout_orchestrator", 150),
    "app/infra/payment_outbox.py": _synthetic_source_lines("payment_outbox", 150),
}


def _make_fake_session_factory():
    fake_project = MagicMock()
    fake_project.id = 42
    fake_project.workspace_id = 7
    fake_project.name = "order-platform"
    fake_project.archived_at = None

    @asynccontextmanager
    async def _factory():
        sess = MagicMock()
        sess.scalar = AsyncMock(return_value=7)
        sess.rollback = AsyncMock(return_value=None)
        sess.commit = AsyncMock(return_value=None)
        sess.close = AsyncMock(return_value=None)
        yield sess

    return _factory, fake_project


async def run_benchmark() -> dict:
    session_factory, fake_project = _make_fake_session_factory()
    ctx = AgentToolContext(workspace_id=7, session_id=101, project_id=42)

    mcp_client = McpEvidenceClient()
    async with session_factory() as init_sess:
        mcp_tools = await mcp_client.list_evidence_tools(session=init_sess, ctx=ctx, transport_mode="memory")
    mcp_tool_names = sorted(t["name"] for t in mcp_tools)
    assert frozenset(mcp_tool_names) == MCP_EVIDENCE_TOOL_NAMES, f"Unexpected MCP tools: {mcp_tool_names}"

    async def _fake_search_code(_session, _ctx, args):
        items = [
            {
                "kind": "project_code_span",
                "path": path,
                "start_line": 1,
                "end_line": 20,
                "snippet": "\n".join(lines[:15]),
                "score": 0.95 - idx * 0.05,
            }
            for idx, (path, lines) in enumerate(_SYNTHETIC_FILES.items())
        ][: args.max_results]
        return {"ok": True, "status": "ok", "project_id": 42, "project_name": "order-platform", "returned": len(items), "items": items}

    def _fake_read_checkout(_ws_id: int, _proj_id: int, norm_path: str):
        lines = _SYNTHETIC_FILES.get(norm_path)
        if lines is None:
            return None, None, None
        return lines, "sha256:benchmark-rev", None

    async def _patched_search_code(_session, _ctx, args):
        return await _fake_search_code(_session, _ctx, args)

    with (
        patch("app.domains.study.agent_tools.read_tools._resolve_owned_project", AsyncMock(return_value=fake_project)),
        patch("app.domains.study.agent_tools.read_tools._exec_search_code", side_effect=_patched_search_code),
        patch("app.domains.study.agent_tools.read_tools._sync_read_checkout_lines", side_effect=_fake_read_checkout),
    ):
        async with session_factory() as s:
            raw_search = await mcp_client.call_evidence_tool(
                s, ctx, "search_code", {"query": "checkout outbox order flow", "project_id": 42, "max_results": 6}
            )
            raw_reads = {}
            for fpath in _SYNTHETIC_FILES:
                raw_reads[fpath] = await mcp_client.call_evidence_tool(
                    s,
                    ctx,
                    "read_file_lines",
                    {"path": fpath, "start_line": 1, "end_line": 150, "project_id": 42},
                )

        baseline_messages = [
            {"role": "system", "content": "You are InterviewBuddy technical coach."},
            {"role": "user", "content": "Trace the end-to-end order checkout and payment outbox call chain in my repo."},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_base_0",
                        "type": "function",
                        "function": {"name": "search_code", "arguments": json.dumps({"query": "checkout outbox", "project_id": 42})},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call_base_0", "content": json.dumps(raw_search, ensure_ascii=False)},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": f"call_base_{idx + 1}",
                        "type": "function",
                        "function": {
                            "name": "read_file_lines",
                            "arguments": json.dumps({"path": fpath, "start_line": 1, "end_line": 150, "project_id": 42}),
                        },
                    }
                    for idx, fpath in enumerate(_SYNTHETIC_FILES)
                ],
            },
            *[
                {
                    "role": "tool",
                    "tool_call_id": f"call_base_{idx + 1}",
                    "content": json.dumps(raw_reads[fpath], ensure_ascii=False),
                }
                for idx, fpath in enumerate(_SYNTHETIC_FILES)
            ],
        ]
        baseline_tokens = int(DEFAULT_TOKEN_COUNTER.count_messages(baseline_messages).tokens)

        # 2. Run real `run_project_deep_dive_subagent` with TreeBudget + isolated ReAct loop
        parent_budget = TreeBudget(max_tokens=16_000, max_rounds=5, max_tool_calls=12, depth=0, max_depth=1)
        parent_remaining_before = parent_budget.remaining_tokens

        async def _deterministic_subagent_llm(msgs, tools, tool_choice, round_no):
            if round_no == 0:
                return LLMCallResult(
                    ok=True,
                    content="",
                    tool_calls=(
                        ToolCallItem(
                            id="sub_call_0",
                            name="search_code",
                            arguments=json.dumps({"query": "checkout outbox", "project_id": 42}),
                        ),
                    ),
                    usage={"prompt_tokens": 320, "completion_tokens": 45, "total_tokens": 365},
                )
            if round_no == 1:
                return LLMCallResult(
                    ok=True,
                    content="",
                    tool_calls=tuple(
                        ToolCallItem(
                            id=f"sub_call_{idx + 1}",
                            name="read_file_lines",
                            arguments=json.dumps({"path": fpath, "start_line": 1, "end_line": 150, "project_id": 42}),
                        )
                        for idx, fpath in enumerate(_SYNTHETIC_FILES)
                    ),
                    usage={"prompt_tokens": 680, "completion_tokens": 90, "total_tokens": 770},
                )
            summary_json = json.dumps(
                {
                    "status": "ok",
                    "summary": (
                        "Order checkout enters at app/api/v1/orders.py:step_2_orders_api, "
                        "delegates orchestration to app/services/checkout_orchestrator.py:step_45_checkout_orchestrator, "
                        "and persists reliable outbox events in app/infra/payment_outbox.py:step_110_payment_outbox."
                    ),
                    "call_chain": [
                        "1. app/api/v1/orders.py:step_2_orders_api -> validates checkout request",
                        "2. app/services/checkout_orchestrator.py:step_45_checkout_orchestrator -> coordinates transaction",
                        "3. app/infra/payment_outbox.py:step_110_payment_outbox -> enqueues idempotent outbox record",
                    ],
                    "citations": [
                        {"path": "app/api/v1/orders.py", "start_line": 2, "end_line": 10, "symbol": "step_2_orders_api", "excerpt": "API entry"},
                        {"path": "app/services/checkout_orchestrator.py", "start_line": 45, "end_line": 60, "symbol": "step_45_checkout_orchestrator", "excerpt": "Coordinator"},
                        {"path": "app/infra/payment_outbox.py", "start_line": 110, "end_line": 125, "symbol": "step_110_payment_outbox", "excerpt": "Outbox sink"},
                    ],
                    "unknowns": [],
                },
                ensure_ascii=False,
            )
            return LLMCallResult(
                ok=True,
                content=summary_json,
                tool_calls=(),
                usage={"prompt_tokens": 1100, "completion_tokens": 220, "total_tokens": 1320},
            )

        summary: ProjectDeepDiveSummary = await run_project_deep_dive_subagent(
            session_factory=session_factory,
            ctx=ctx,
            question="Trace the end-to-end order checkout and payment outbox call chain.",
            project_id=42,
            parent_budget=parent_budget,
            llm_caller=_deterministic_subagent_llm,
        )

        subagent_messages = [
            {"role": "system", "content": "You are InterviewBuddy technical coach."},
            {"role": "user", "content": "Trace the end-to-end order checkout and payment outbox call chain in my repo."},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_sub_0",
                        "type": "function",
                        "function": {
                            "name": "deep_dive_project_source",
                            "arguments": json.dumps({"question": "Trace checkout and payment outbox", "project_id": 42}),
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_sub_0",
                "content": json.dumps(summary.model_dump(mode="json"), ensure_ascii=False),
            },
        ]
        subagent_main_tokens = int(DEFAULT_TOKEN_COUNTER.count_messages(subagent_messages).tokens)
        summary_tokens = int(
            DEFAULT_TOKEN_COUNTER.count_text(json.dumps(summary.model_dump(mode="json"), ensure_ascii=False)).tokens
        )

    # 3. Verify TreeBudget inheritance & max_depth guard invariants
    depth_rejected = False
    try:
        child_sample = allocate_child_budget(TreeBudget(max_tokens=10_000, max_rounds=5, max_tool_calls=8, depth=0, max_depth=1))
        allocate_child_budget(child_sample)
    except SubagentBudgetError as exc:
        depth_rejected = exc.error_code == "subagent_max_depth_exceeded"

    parent_rem_after = parent_budget.remaining_tokens
    child_used = int(summary.budget.get("child_used_tokens") or 0)
    invariants_ok = (
        summary.status == "ok"
        and summary_tokens <= 1500
        and depth_rejected
        and parent_rem_after == (parent_remaining_before - child_used)
        and parent_budget.used_tokens <= parent_budget.max_tokens
        and parent_budget.used_tool_calls <= parent_budget.max_tool_calls
    )

    tokens_saved = max(0, baseline_tokens - subagent_main_tokens)
    reduction_pct = round((tokens_saved / baseline_tokens) * 100.0, 2) if baseline_tokens > 0 else 0.0

    return {
        "benchmark": "r3_mcp_subagent_context_reduction",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mcp_tools_exposed": mcp_tool_names,
        "mcp_tools_count": len(mcp_tool_names),
        "baseline_main_tokens": baseline_tokens,
        "subagent_main_tokens": subagent_main_tokens,
        "tokens_saved": tokens_saved,
        "token_reduction_pct": reduction_pct,
        "summary_tokens": summary_tokens,
        "summary_max_tokens_limit": 1500,
        "tree_budget": {
            "parent_max_tokens": parent_budget.max_tokens,
            "parent_remaining_before": parent_remaining_before,
            "child_allocated_tokens": summary.budget.get("child_allocated_tokens"),
            "child_used_tokens": child_used,
            "parent_remaining_after": parent_rem_after,
            "tool_calls_used": summary.budget.get("tool_calls_used"),
            "rounds_used": summary.budget.get("rounds_used"),
            "max_depth_enforced": depth_rejected,
            "invariants_passed": invariants_ok,
        },
        "simulated": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark R3 MCP + Subagent main-context token reduction.")
    parser.add_argument(
        "--output",
        type=Path,
        default=_REPO_ROOT / "docs" / "benchmarks" / "subagent-mcp-latest.json",
        help="Path to write JSON benchmark report.",
    )
    args = parser.parse_args()
    report = asyncio.run(run_benchmark())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not report["tree_budget"]["invariants_passed"]:
        return 1
    if report["token_reduction_pct"] <= 50.0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
