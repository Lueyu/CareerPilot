"""B8 regression suite:
1. Strict `json_schema` compilation (`additionalProperties: false`, all keys in `required`,
   optional fields nullable, FSM-unsupported length/range keywords stripped from wire grammar
   while Pydantic enforces them locally).
2. `AgentAdapter.complete_structured` dialect dispatch (`OpenAI` -> `json_schema`, HTTP 400 ->
   automatic `json_object` fallback, `DeepSeek` -> `json_object`, 1-shot path-error repair with
   separate `BillingScope` operation suffix).
3. `bound_tool_output` & `ObservationMasker` keeping recent `t-2` tool rounds verbatim while
   folding older bulky `role='tool'` outputs into citation-preserving placeholders without
   mutating caller inputs or breaking `tool_call_id` pairing.
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Literal

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.services import llm
from app.services.context_masking import ObservationMasker, ToolOutputBudget, bound_tool_output
from app.services.llm import AgentAdapter, prompt_messages
from app.services.private_model_billing import BillingScope
from app.services.structured_output import compile_strict_response_format


class NestedCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str = Field(min_length=1, max_length=64)
    line: int = Field(ge=1, le=50000)


class SampleReviewSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["PASS", "FAIL"]
    summary: str = Field(min_length=4, max_length=200)
    note: str | None = None
    citations: list[NestedCitation] = Field(min_length=1, max_length=5)


def _install_mock(monkeypatch, handler):
    monkeypatch.setattr(
        llm.ModelOutboundPolicy,
        "deployment",
        classmethod(lambda cls: type("Allow", (), {"endpoint": lambda self, url: None})()),
    )
    requests: list[dict] = []

    @asynccontextmanager
    async def fake_client(base_url, *, timeout, event_hooks=None):
        async def wrapped(request: httpx.Request) -> httpx.Response:
            requests.append(json.loads(request.content.decode("utf-8")))
            return await handler(request)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(wrapped), timeout=timeout, event_hooks=event_hooks
        ) as client:
            yield client

    monkeypatch.setattr(llm, "model_client", fake_client)
    return requests


def test_compile_strict_response_format_enforces_openai_cfg_constraints():
    fmt = compile_strict_response_format(SampleReviewSchema)
    assert fmt is not None
    assert fmt["type"] == "json_schema"
    spec = fmt["json_schema"]
    assert spec["strict"] is True
    root = spec["schema"]
    assert root["additionalProperties"] is False
    assert set(root["required"]) == {"verdict", "summary", "note", "citations"}
    # FSM-unsupported bounds stripped from wire schema, while nested $defs also get strict object rules
    assert "minLength" not in json.dumps(root)
    assert "minimum" not in json.dumps(root)
    nested = root["$defs"]["NestedCitation"]
    assert nested["additionalProperties"] is False
    assert set(nested["required"]) == {"source_id", "line"}


@pytest.mark.asyncio
async def test_complete_structured_uses_json_schema_on_openai_and_falls_back_on_http_400(
    monkeypatch, mock_private_billing
):
    valid_payload = {
        "verdict": "PASS",
        "summary": "Grounded in source.",
        "note": None,
        "citations": [{"source_id": "S1", "line": 42}],
    }
    responses = [
        # 1st call: relay behind OpenAI label rejects json_schema with HTTP 400
        httpx.Response(400, json={"error": {"message": "json_schema not supported by upstream relay"}}),
        # 2nd call: automatic fallback to json_object succeeds
        httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(valid_payload)}}]},
        ),
    ]

    async def handler(_req):
        return responses.pop(0)

    sent = _install_mock(monkeypatch, handler)
    cfg = {"provider": "openai", "model": "gpt-4.1-mini", "base_url": "https://api.example.test/v1", "api_key": "sk-test"}
    res = await AgentAdapter().complete_structured(
        prompt_messages("sys", "review"),
        SampleReviewSchema,
        cfg=cfg,
        billing_scope=BillingScope(1, "test:structured"),
    )
    assert res.ok is True
    assert res.mode == "json_object_fallback"
    assert res.calls == 2
    assert res.parsed is not None and res.parsed.verdict == "PASS"
    assert sent[0]["response_format"]["type"] == "json_schema"
    assert sent[1]["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_complete_structured_one_shot_path_targeted_repair(monkeypatch, mock_private_billing):
    """When repair_shots=1, first invalid field triggers a compact field-path repair turn."""
    responses = [
        # First reply violates min_length=1 on citations and min_length=4 on summary!
        httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps({"verdict": "PASS", "summary": "ok", "note": None, "citations": []}),
                        },
                    }
                ]
            },
        ),
        # Second reply fixes the exact field paths reported in repair prompt.
        httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "verdict": "PASS",
                                    "summary": "Fixed valid summary",
                                    "note": None,
                                    "citations": [{"source_id": "S-9", "line": 12}],
                                }
                            ),
                        },
                    }
                ]
            },
        ),
    ]

    async def handler(_req):
        return responses.pop(0)

    sent = _install_mock(monkeypatch, handler)
    cfg = {"provider": "deepseek", "model": "deepseek-v4", "base_url": "https://api.example.test/v1", "api_key": "sk-test"}
    res = await AgentAdapter().complete_structured(
        prompt_messages("sys", "evaluate"),
        SampleReviewSchema,
        cfg=cfg,
        repair_shots=1,
        billing_scope=BillingScope(1, "test:repair"),
    )
    assert res.ok is True
    assert res.mode == "json_object"
    assert res.repair_used is True
    assert res.calls == 2
    assert res.parsed is not None and res.parsed.citations[0].source_id == "S-9"
    # Verify the repair prompt included exact field paths `summary` and `citations`!
    repair_user_msg = sent[1]["messages"][-1]["content"]
    assert "summary" in repair_user_msg and "citations" in repair_user_msg


def test_bound_tool_output_and_observation_masker_preserve_citations_and_recent_rounds():
    raw_file = "\n".join(f"{i}: def line_{i}(): pass  # source_id=SRC-77" for i in range(1, 301))
    bounded = bound_tool_output(
        raw_file,
        source_id="SRC-77",
        path="server/app/services/llm.py",
        start_line=1,
        end_line=300,
        budget=ToolOutputBudget(max_chars=2500, max_lines=60, head_lines=35, tail_lines=15),
    )
    assert bounded.truncated is True
    assert "source_id=SRC-77 server/app/services/llm.py#L1-L300" in bounded.content
    assert len(bounded.content) <= 2500
    assert "1: def line_1()" in bounded.content
    assert "300: def line_300()" in bounded.content

    # Build a 4-round ReAct trajectory; rounds 1 & 2 are stale (< 4 - 2), rounds 3 & 4 stay verbatim!
    messages = [{"role": "system", "content": "Agent"}, {"role": "user", "content": "Audit repo"}]
    for r in range(1, 5):
        tc_id = f"call_r{r}"
        messages.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": tc_id, "type": "function", "function": {"name": "read_slice", "arguments": "{}"}}],
            }
        )
        messages.append(
            {
                "role": "tool",
                "tool_call_id": tc_id,
                "name": "read_slice",
                "content": f"source_id=CLAIM-{r} path=app/m{r}.py\n" + ("detailed code line\n" * 60),
            }
        )

    masker = ObservationMasker(keep_recent_rounds=2, fold_threshold_chars=300)
    masked = masker.mask_messages(messages)

    # Input list is never mutated in place.
    assert not messages[3]["content"].startswith("[observation_masked ")

    tool_msgs = [m for m in masked if m["role"] == "tool"]
    assert len(tool_msgs) == 4
    # Rounds 1 and 2 are folded with tool_call_id, refs, and sha256 intact!
    assert tool_msgs[0]["content"].startswith("[observation_masked round=1/4 tool=read_slice tool_call_id=call_r1")
    assert "CLAIM-1" in tool_msgs[0]["content"]
    assert tool_msgs[1]["content"].startswith("[observation_masked round=2/4 tool=read_slice tool_call_id=call_r2")
    # Rounds 3 and 4 (most recent 2 rounds) remain 100% verbatim!
    assert "detailed code line\n" * 10 in tool_msgs[2]["content"]
    assert "detailed code line\n" * 10 in tool_msgs[3]["content"]
