"""Red->Green regression tests for autopilot reasoning-token truncation & failed trace finalization (fp=17ff395c65d7c476)."""
from __future__ import annotations

import pytest

from codekit.autopilot import LLMCallResult
from codekit.autopilot import model_client
from codekit.autopilot.schemas import PlanResponse, RuntimeContext, StageError


def _make_runtime() -> RuntimeContext:
    return RuntimeContext(
        workspace_id=1,
        project_id=1,
        llm_config={
            "provider": "gateway",
            "api_key": "sk-test-autopilot",
            "base_url": "https://gateway.example.test/v1",
            "model": "deepseek-v4-pro",
        },
        credentials={},
        transport_mode="sse-v1",
        stage_timeout=600,
    )


@pytest.mark.asyncio
async def test_output_limit_expands_for_reasoning_or_truncation_retry_without_bloating_standard(monkeypatch):
    """Non-reasoning calls keep compact 4000 reserve; reasoning-capable or OUTPUT_TRUNCATED repair expands to 8192."""
    seen_limits: list[int] = []

    async def _ok(self, messages, *, cfg=None, **kwargs):
        seen_limits.append(int((cfg or {}).get("output_limit") or 0))
        return LLMCallResult(ok=True, content='{"modules":[{"name":"m","purpose":"p","paths":["a.py"]}]}')

    monkeypatch.setattr(model_client._pkg().AgentAdapter, "complete", _ok)

    standard_rt = _make_runtime()
    await model_client._ask("plan_modules", {"entries": []}, PlanResponse, standard_rt)

    reasoning_rt = _make_runtime()
    reasoning_rt.llm_config = {**reasoning_rt.llm_config, "capabilities": {"reasoning": True}}
    await model_client._ask("plan_modules", {"entries": []}, PlanResponse, reasoning_rt)

    retry_rt = _make_runtime()
    retry_rt.repair_diagnostic = "OUTPUT_TRUNCATED"
    await model_client._ask("plan_modules", {"entries": []}, PlanResponse, retry_rt)

    assert seen_limits == [8192, 16384, 16384]


@pytest.mark.asyncio
async def test_reasoning_empty_content_exhaustion_classified_as_output_truncated(monkeypatch):
    """Exact Trace 36 span 451 failure: reasoning_content consumes output limit -> OUTPUT_TRUNCATED, not INVALID_SCHEMA."""
    rt = _make_runtime()
    rt.output_reserve_tokens = 4000

    async def _reasoning_exhausted(self, *args, **kwargs):
        return LLMCallResult(
            ok=False,
            content=None,
            finish_reason="stop",
            usage={"prompt_tokens": 2338, "completion_tokens": 4000, "total_tokens": 6338},
            error={"kind": "invalid_response"},
            meta={
                "finish_reason": "stop",
                "stream_error": "empty_content",
                "reasoning_chars": 10860,
                "request_id": "req-trace36-span451",
            },
        )

    monkeypatch.setattr(model_client._pkg().AgentAdapter, "complete", _reasoning_exhausted)

    with pytest.raises(StageError) as exc:
        await model_client._ask("plan_modules", {"entries": []}, PlanResponse, rt)

    assert exc.value.category == "OUTPUT_TRUNCATED"


