"""Cross-family User-Perspective LLM Judge for vertical Skill effectiveness evaluation (Q8=A)."""
from __future__ import annotations

from collections.abc import Mapping
import asyncio
import importlib
import json
import re
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.llm.adapter.transport import build_transport_hooks, execute_transport_call
from app.ai.llm.adapter.types import LLMCallResult, normalize_messages
from app.ai.llm.dialect import resolve_dialect
from app.ai.llm.structured_output import run_structured_completion
from app.ai.rsi.judge_rubrics import infer_model_family
from acceptance.skill_eval.schema import estimate_call_cost_cny

_JSON_BLOCK_RE = re.compile(r"\{[\s\S]*\}")


class SkillUserJudgeScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_completion: int = Field(ge=1, le=5)
    clarity_actionability: int = Field(ge=1, le=5)
    user_thumbs_up: int = Field(ge=1, le=5)
    skill_specific_score: int = Field(ge=1, le=5)
    failure_tags: list[str] = Field(default_factory=list, max_length=6)
    rationale: str = Field(min_length=1, max_length=500)


class _DirectJudgeAdapter:
    """Lightweight real-LLM adapter exercising production dialect + structured decoding without DB billing."""

    async def complete(
        self,
        messages,
        *,
        cfg: dict[str, Any] | None = None,
        tools=None,
        tool_choice=None,
        json_mode: bool = False,
        response_format=None,
        timeout: float = 35.0,
        reasoning_effort: str | None = None,
        stream: bool = False,
        cache_prefix: bool = False,
        prompt_cache_key: str | None = None,
        **_extra: Any,
    ) -> LLMCallResult:
        assert cfg is not None
        wire_messages = normalize_messages(messages)
        headers = {"Authorization": f"Bearer {cfg['api_key']}"}
        payload: dict[str, Any] = {
            "model": cfg.get("model") or "",
            "messages": wire_messages,
            "temperature": 0.0,
            "max_tokens": int(cfg.get("output_limit") or 600),
        }
        dialect = resolve_dialect(cfg.get("provider"), cfg.get("model"))
        dialect.apply_request_options(
            payload,
            cfg=cfg,
            stream=stream,
            json_mode=json_mode,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice,
            reasoning_effort=reasoning_effort,
            cache_prefix=cache_prefix,
            prompt_cache_key=prompt_cache_key,
        )
        outcome: dict[str, Any] = {}
        for attempt in range(3):
            t0 = time.perf_counter()
            t0_ref = [t0]
            call_meta = {"transport_events": []}
            rec_evt, rec_hdr = build_transport_hooks(call_meta, t0_ref)
            outcome_sink: dict[str, Any] = {}
            try:
                outcome = await execute_transport_call(
                    cfg=cfg,
                    headers=headers,
                    payload=payload,
                    tools=tools,
                    stream=stream,
                    timeout=max(timeout, 15.0),
                    total_timeout=None,
                    first_content_timeout=None,
                    on_content=None,
                    on_reasoning=None,
                    call_meta=call_meta,
                    t0=t0,
                    record_transport_event=rec_evt,
                    record_response_headers=rec_hdr,
                    outcome_sink=outcome_sink,
                )
                if outcome.get("ok") or attempt == 2:
                    break
                await asyncio.sleep(0.8 * (attempt + 1))
            except Exception as exc:
                if attempt == 2:
                    raise
                if "OutboundPolicyError" in type(exc).__name__ or "Timeout" in type(exc).__name__:
                    await asyncio.sleep(0.8 * (attempt + 1))
                    continue
                raise
        usage = outcome.get("validated_usage") or {}
        return LLMCallResult(
            ok=bool(outcome.get("ok")),
            content=outcome.get("content_out") or "",
            tool_calls=tuple(outcome.get("tool_calls_out") or ()),
            usage=usage,
            error=outcome.get("error_info"),
            finish_reason=call_meta.get("finish_reason"),
            meta=call_meta,
        )


def load_skill_rubric(skill_id: str) -> dict[str, Any]:
    mod = importlib.import_module(f"acceptance.skill_eval.{skill_id}.rubric")
    return {
        "name": getattr(mod, "RUBRIC_NAME", f"{skill_id}_rubric"),
        "skill_specific_dimension": getattr(mod, "SKILL_SPECIFIC_DIMENSION", "skill_execution"),
        "system_prompt": getattr(mod, "JUDGE_SYSTEM_PROMPT", ""),
    }


def is_cross_family_pair(target_model: str | None, judge_model: str | None) -> bool:
    tf = infer_model_family(target_model)
    jf = infer_model_family(judge_model)
    return bool(tf and jf and tf != jf)


def _format_judge_user_prompt(
    *,
    skill_id: str,
    case: Mapping[str, Any],
    response: Mapping[str, Any],
) -> str:
    history = case.get("history") or []
    history_text = "\n".join(
        f"- {m.get('role', 'user')}: {str(m.get('content') or '')[:600]}"
        for m in history
        if isinstance(m, Mapping)
    )
    tool_calls = response.get("tool_calls") or []
    tool_summary = json.dumps(
        [
            {"name": tc.get("name"), "arguments": tc.get("arguments"), "status": tc.get("status", "ok")}
            for tc in tool_calls
            if isinstance(tc, Mapping)
        ],
        ensure_ascii=False,
    )[:1500]
    visual_text = str(response.get("visual_text") or "")[:1800]
    reply_text = str(response.get("text") or "")[:3500]
    parts = [
        f"## Skill Under Evaluation: /{skill_id}",
        f"## Case ID: {case.get('id')} | Category: {case.get('category')} | Split: {case.get('split')}",
        f"## Expected Objective:\n{case.get('objective') or case.get('summary') or 'Help the user complete the skill goal effectively.'}",
    ]
    if history_text:
        parts.append(f"## Prior Multi-Turn History:\n{history_text}")
    parts.append(f"## Current User Message:\n{case.get('input')}")
    if case.get("fixture"):
        parts.append(f"## Workspace / Project Fixture Context:\n{json.dumps(case['fixture'], ensure_ascii=False)[:1200]}")
    parts.append(f"## Tool Calls Executed:\n{tool_summary}")
    parts.append(f"## Assistant Prose Reply:\n{reply_text}")
    if visual_text:
        parts.append(f"## Rendered Visual / Code Blocks:\n{visual_text}")
    parts.append(
        "## Scoring Task:\n"
        "Evaluate strictly from the perspective of a real job-seeking engineer using InterviewBuddy.\n"
        "Rate 1-5 on:\n"
        "1. `task_completion`: Did the reply genuinely accomplish the user's goal for this turn?\n"
        "2. `clarity_actionability`: Is it crystal-clear, insightful, grounded (no hallucinated metrics/code), and directly usable?\n"
        "3. `user_thumbs_up`: Would a real candidate genuinely hit thumbs-up (5=enthusiastic thumbs-up, 4=satisfied thumbs-up, 3=mediocre/generic, 2=frustrated/too shallow or robotic, 1=thumbs-down/harmful)?\n"
        "4. `skill_specific_score`: Adherence to this specific Skill's methodology rubric.\n"
        "Be strict and discriminating — reserve 5 for truly outstanding replies and <=3 for generic textbook filler or missed steps.\n"
        "Return ONLY valid JSON matching: "
        '{"task_completion":1-5,"clarity_actionability":1-5,"user_thumbs_up":1-5,"skill_specific_score":1-5,"failure_tags":[...],"rationale":"<=120 chars concise Chinese critique"}'
    )
    return "\n\n".join(parts)


async def evaluate_with_user_judge(
    *,
    skill_id: str,
    case: Mapping[str, Any],
    response: Mapping[str, Any],
    judge_cfg: dict[str, Any],
) -> tuple[dict[str, Any] | None, float, dict[str, int]]:
    """Run cross-family LLM Judge and return `(score_dict, cost_cny, usage)`."""
    rubric = load_skill_rubric(skill_id)
    sys_prompt = rubric["system_prompt"] or (
        "You are a strict, calibrated interview-coaching evaluator assessing whether an AI coach genuinely helped the candidate."
    )
    user_prompt = _format_judge_user_prompt(skill_id=skill_id, case=case, response=response)
    adapter = _DirectJudgeAdapter()
    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_prompt},
    ]
    res = await run_structured_completion(
        adapter,
        messages,
        SkillUserJudgeScore,
        cfg=judge_cfg,
        repair_shots=1,
        timeout=float(judge_cfg.get("timeout") or 35.0),
        stream=False,
    )
    usage = dict(res.usage or {})
    cost = estimate_call_cost_cny(
        usage,
        provider=str(judge_cfg.get("provider") or ""),
        base_url=str(judge_cfg.get("base_url") or ""),
        model=str(judge_cfg.get("model") or ""),
    )
    if res.ok and isinstance(res.parsed, SkillUserJudgeScore):
        return res.parsed.model_dump(), cost, usage
    # Fallback best-effort parse if provider wrapped JSON in markdown fences
    raw = str(res.raw_content or "")
    m = _JSON_BLOCK_RE.search(raw)
    if m:
        try:
            parsed = SkillUserJudgeScore.model_validate(json.loads(m.group(0)))
            return parsed.model_dump(), cost, usage
        except Exception:
            pass
    return None, cost, usage


__all__ = [
    "SkillUserJudgeScore",
    "evaluate_with_user_judge",
    "is_cross_family_pair",
    "load_skill_rubric",
]
