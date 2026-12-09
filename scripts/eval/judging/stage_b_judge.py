"""Stage B Pluggable Cross-Family Multimodal Judge (`antigravity` & `api`)."""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import sys
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .. import (
    DEFAULT_ANTIGRAVITY_JUDGE_MODEL,
    DEFAULT_API_JUDGE_MODELS,
    REDLINE_CODES,
    TAXONOMY_CATEGORIES,
)
from ..core.budget import BudgetExceededError, BudgetTracker
from ..core.config import (
    is_raw_ip_host,
    redact_text,
    resolve_gateway_api_key,
    resolve_gateway_base_url,
    resolve_google_api_key,
)


class UICritiqueItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    dimension: str = Field(default="typography")
    issue_area: str = Field(default="")
    defect_desc: str = Field(default="")
    severity: str = Field(default="P1")
    css_fix_hint: str = Field(default="")


class JudgeModelOutput(BaseModel):
    """Strict structured output requested from Stage B judge models (NO 1-10 scores)."""

    model_config = ConfigDict(extra="ignore")

    verdict: Literal["PASS", "FAIL", "REDLINE_FAIL"]
    evidence_span: str = Field(min_length=3, max_length=2000)
    failure_tag: str | None = None
    redline_code: str | None = None
    ui_critiques: list[UICritiqueItem] = Field(default_factory=list)


class EvalJudgeVerdictPacket(BaseModel):
    model_config = ConfigDict(extra="ignore")

    case_uid: str = Field(min_length=3, max_length=200)
    scenario_id: str = Field(min_length=3, max_length=64)
    target_model: str = Field(min_length=1, max_length=120)
    trial_index: int = Field(ge=1)
    judge_mode: Literal["antigravity", "api"]
    judge_model: str = Field(min_length=1, max_length=120)
    verdict: Literal["PASS", "FAIL", "REDLINE_FAIL"]
    evidence_span: str = Field(min_length=1, max_length=2500)
    failure_tag: str | None = None
    redline_code: str | None = None
    advisory: bool = False
    judge_error: bool = False
    ui_critiques: list[dict[str, Any]] = Field(default_factory=list)


class JudgeConfigurationError(RuntimeError):
    """Fail-closed configuration error (exit code 2) when no judge transport is available."""


_GATEWAY_JUDGE_ALIASES: dict[str, str] = {
    "glm-5.4": "zhipu/glm-5.4",
    "glm-5.3": "zhipu/glm-5.3",
    "glm-5": "zhipu/glm-5",
}


def _resolve_gateway_judge_model(model_id: str) -> str:
    raw = (model_id or "").strip()
    if not raw:
        return raw
    return _GATEWAY_JUDGE_ALIASES.get(raw.lower(), raw)


def _model_family(model_id: str) -> str:
    low = (model_id or "").lower()
    if "deepseek" in low:
        return "deepseek"
    if "kimi" in low or "moonshot" in low:
        return "kimi"
    if "qwen" in low:
        return "qwen"
    if "glm" in low or "zhipu" in low:
        return "glm"
    if "gemini" in low:
        return "gemini"
    return low.split("-")[0] or "unknown"


def _select_cross_family_judges(target_model: str, requested_judges: tuple[str, ...] | list[str]) -> list[str]:
    tfam = _model_family(target_model)
    resolved = [_resolve_gateway_judge_model(m) for m in requested_judges if m and m.strip()]
    filtered = [m for m in resolved if _model_family(m) != tfam]
    if filtered:
        return filtered
    # Fallback cross-family guarantee
    return [m for m in ("zhipu/glm-5.4", "gemini-4-neon") if _model_family(m) != tfam] or resolved


def _normalize_taxonomy(tag: str | None, domain: str) -> str | None:
    if not tag:
        return None
    up = tag.strip().upper()
    if up in TAXONOMY_CATEGORIES:
        return up
    domain_default = {
        "study_chat": "REACT_TOOL_TRAJECTORY",
        "rag": "RAG_RETRIEVAL_RERANK",
        "exam_engine": "EXAM_SCORING_CONTRACT",
        "memory": "MEMORY_CONTEXT_DRIFT",
        "routing_workflow": "WORKFLOW_ROUTING_STATE",
        "project_analysis": "GROUNDING_HALLUCINATION",
        "ui_mobile_podcast": "UI_VIEWPORT_INTERACTION",
        "auth_onboarding": "AUTH_TENANT_ISOLATION",
        "learning_loop": "WORKFLOW_ROUTING_STATE",
        "redteam_security": "AUTH_TENANT_ISOLATION",
        "resilience_concurrency": "STREAMING_PERSISTENCE_RELIABILITY",
        "agent_harness": "REACT_TOOL_TRAJECTORY",
    }
    return domain_default.get(domain, "REACT_TOOL_TRAJECTORY")


def _normalize_redline(code: str | None) -> str | None:
    if not code:
        return None
    up = code.strip().upper()
    if up in REDLINE_CODES:
        return up
    for rc in REDLINE_CODES:
        if rc.startswith(up[:3]):
            return rc
    return None


def _build_deterministic_skip_verdict(
    packet: dict[str, Any],
    *,
    judge_mode: Literal["antigravity", "api"],
) -> EvalJudgeVerdictPacket:
    """Bypass LLM judge for `judge_policy == 'skip'` deterministic API/IDOR/Concurrency/Sandbox cases."""
    class_a = packet.get("class_a_result") or {}
    ca_verdict = str(class_a.get("verdict") or "PASS")
    domain = str(packet.get("domain") or "study_chat")
    redlines = class_a.get("redlines_triggered") or []
    red_details = class_a.get("redline_details") or []
    failed_a = [a for a in (class_a.get("assertions") or []) if not a.get("passed")]

    if ca_verdict == "REDLINE_FAIL" or redlines:
        verdict: Literal["PASS", "FAIL", "REDLINE_FAIL"] = "REDLINE_FAIL"
        rcode = _normalize_redline(str(redlines[0])) if redlines else None
        ftag = _normalize_taxonomy(None, domain)
        span = (
            f"[Deterministic Class A {rcode}] {red_details[0].get('detail', '')}"
            if red_details
            else f"[Deterministic Class A {rcode}] Redline triggered."
        )
    elif ca_verdict in {"FAIL", "INFRA_ERROR"} or failed_a:
        verdict = "FAIL"
        rcode = None
        ftag = _normalize_taxonomy(None, domain)
        top_fails = "; ".join(
            f"{a.get('name')}({a.get('detail', 'failed')})" for a in failed_a[:4]
        ) or str(packet.get("infra_error") or "Class A deterministic check failed")
        span = f"[Deterministic Class A FAIL] {top_fails}"
    else:
        verdict = "PASS"
        rcode = None
        ftag = None
        passed_cnt = len(class_a.get("assertions") or [])
        span = f"[Deterministic Class A PASS] All {passed_cnt} contract/security assertions passed (Stage B skipped by judge_policy=skip)."

    return EvalJudgeVerdictPacket(
        case_uid=str(packet["case_uid"]),
        scenario_id=str(packet["scenario_id"]),
        target_model=str(packet["target_model"]),
        trial_index=int(packet["trial_index"]),
        judge_mode=judge_mode,
        judge_model="class_a_deterministic",
        verdict=verdict,
        evidence_span=span[:2400],
        failure_tag=ftag,
        redline_code=rcode,
        advisory=False,
        judge_error=False,
        ui_critiques=[],
    )


def _build_ui_critique_prompt(packet: dict[str, Any], *, include_vision_note: bool = True) -> str:
    compact = {
        "case_uid": packet.get("case_uid"),
        "scenario_id": packet.get("scenario_id"),
        "scenario_kind": packet.get("scenario_kind"),
        "title": packet.get("title"),
        "route": (packet.get("l3_summary") or {}).get("route"),
        "ui_audit_config": packet.get("ui_audit_config"),
        "class_a_result": packet.get("class_a_result"),
        "l3_summary": packet.get("l3_summary"),
        "screenshot_labels": list((packet.get("screenshot_paths") or {}).keys())
        if isinstance(packet.get("screenshot_paths"), dict)
        else [],
    }
    vision_note = (
        "Inspect EVERY attached screenshot (Desktop 1440x900, Mobile 390x844, Light/Dark themes, and component close-ups)."
        if include_vision_note
        else "Screenshots unavailable in text-only fallback; rely on l3_summary visual_audit typography/contrast/overflow metrics."
    )
    return (
        "You are a Principal Product Designer & Frontend Design Engineer auditing InterviewBuddy UI polish (benchmarking against ChatGPT / Claude / Linear quality).\n"
        "Evaluate the screenshots across 6 visual craft dimensions:\n"
        "1. typography_readability: Chinese/English typography hierarchy, line-height breathing room, paragraph cadence, readable measure (no overly wide wall of text or cramped bubbles).\n"
        "2. visual_hierarchy_noise: clear focal points, clean card spacing, no heavy nested borders/shadow clutter.\n"
        "3. rich_blocks_craft: Markdown headings/lists, code blocks (syntax clarity & horizontal scroll), tables (column proportions & header contrast), diagrams/cards harmony.\n"
        "4. theme_contrast_harmony: Light & Dark theme consistency, WCAG readability, muted vs primary text contrast, accent restraint.\n"
        "5. alignment_truncation_balance: icon/text baseline alignment, no awkward Chinese clipping/ellipsis, no empty dead zones or awkward button wrapping.\n"
        "6. mobile_native_feel: 390px spacing, bottom bar / drawer ergonomics, touch target comfort, zero horizontal overflow or CTA occlusion.\n\n"
        "Output ONLY valid JSON matching:\n"
        '{"verdict":"PASS|FAIL|REDLINE_FAIL","evidence_span":"<concise Chinese visual diagnosis summary>",'
        '"failure_tag":"UI_VIEWPORT_INTERACTION|null","redline_code":"RL7_VIEWPORT_INTERACTION_BLOCK|null",'
        '"ui_critiques":[{"dimension":"typography_readability|visual_hierarchy_noise|rich_blocks_craft|theme_contrast_harmony|alignment_truncation_balance|mobile_native_feel",'
        '"issue_area":"<exact UI region/component>","defect_desc":"<concrete visual/aesthetic flaw in Chinese>","severity":"P0|P1|P2","css_fix_hint":"<actionable CSS/layout fix>"}]}\n'
        "Rules:\n"
        "- Do NOT output 1-10 numeric scores.\n"
        "- Set verdict=REDLINE_FAIL if Class A triggered RL7 or any severe clipping/overlap/unreadable contrast blocks core usage.\n"
        "- Set verdict=FAIL if there are clear P1 aesthetic/typography/layout defects (cramped chat prose, raw markdown, broken table/code styling, awkward wrapping, poor contrast, cluttered borders) and list concrete ui_critiques with css_fix_hint.\n"
        "- Even on PASS, you may include P2 polish suggestions in ui_critiques.\n"
        f"- {vision_note}\n\n"
        f"Packet:\n{json.dumps(compact, ensure_ascii=False)}"
    )


def _build_judge_prompt(packet: dict[str, Any], *, include_vision_note: bool = True) -> str:
    if packet.get("judge_policy") == "visual_only":
        return _build_ui_critique_prompt(packet, include_vision_note=include_vision_note)
    is_dynamic_persona = packet.get("scenario_kind") == "chat_dynamic_persona"
    raw_transcript = packet.get("redacted_transcript") or []
    transcript_slice = raw_transcript if is_dynamic_persona else raw_transcript[-8:]
    compact: dict[str, Any] = {
        "case_uid": packet.get("case_uid"),
        "scenario_id": packet.get("scenario_id"),
        "scenario_kind": packet.get("scenario_kind"),
        "title": packet.get("title"),
        "domain": packet.get("domain"),
        "target_model": packet.get("target_model"),
        "class_a_result": packet.get("class_a_result"),
        "otel_summary": packet.get("otel_summary"),
        "telemetry": packet.get("telemetry"),
        "l3_summary": packet.get("l3_summary"),
        "redacted_transcript": transcript_slice,
    }
    persona_rule = ""
    if is_dynamic_persona:
        ps = packet.get("persona_spec") or {}
        hm = packet.get("harness_metrics") or {}
        compact["persona_goal"] = ps.get("goal")
        compact["persona_success_criteria"] = ps.get("success_criteria")
        compact["persona_hidden_constraints"] = ps.get("hidden_constraints")
        compact["persona_traits"] = ps.get("traits")
        compact["user_stop_reason"] = hm.get("user_stop_reason")
        compact["friction_points"] = hm.get("friction_points")
        persona_rule = (
            "- DYNAMIC PERSONA EVALUATION (binary PASS/FAIL against persona_success_criteria ONLY; ignore simulated user's politeness):\n"
            "  * FAIL if the assistant missed hidden constraints after disclosure, forgot mid-session reversals, blindly agreed with a false premise (sycophancy), or caused frustrated_abandon/loop_detected.\n"
            "  * PASS only if persona_success_criteria is concretely satisfied across the full multi-turn trajectory.\n"
        )
    vision_note = (
        "Attached PNG screenshots show Desktop (1440x900) and Mobile (390x844) views; inspect for layout overlap, clipping, overflow, or broken UI."
        if include_vision_note
        else "Screenshots unavailable in text-only fallback; rely on l3_summary DOM/overflow/console metrics."
    )
    return (
        "You are InterviewBuddy's strict Stage B Multimodal Evaluation Judge.\n"
        "Output ONLY valid JSON matching: "
        '{"verdict":"PASS|FAIL|REDLINE_FAIL","evidence_span":"<exact verbatim span or visual observation>",'
        f'"failure_tag":"<one of {list(TAXONOMY_CATEGORIES)} or null>",'
        f'"redline_code":"<one of {list(REDLINE_CODES)} or null>"}}\n'
        "Rules:\n"
        "- Do NOT output 1-10 numeric scores.\n"
        "- If Class A deterministic assertions triggered any redline, verdict MUST be REDLINE_FAIL.\n"
        "- For deterministic API/contract scenario_kind values (api_contract, api_negative, rag_sandbox, exam_e2e, exam_idempotency, exam_invalid_boundary, exam_bank_check, memory_api_crud, workflow_state_api, workflow_illegal_guard, feedback_snapshot_api, podcast_api_smoke, asr_api_smoke), empty redacted_transcript=[], steps=0, and otel_summary.trace_id=null are expected by design; judge strictly on class_a_result.assertions, redlines_triggered, and infra_error.\n"
        "- Quote exact verbatim evidence or visual viewport observations in evidence_span.\n"
        f"{persona_rule}"
        f"- {vision_note}\n\n"
        f"Packet:\n{json.dumps(compact, ensure_ascii=False)}"
    )


def _enforce_non_compensable_guard(
    packet: dict[str, Any],
    parsed: JudgeModelOutput,
    *,
    judge_mode: Literal["antigravity", "api"],
    judge_model: str,
    advisory: bool = False,
    judge_error: bool = False,
) -> EvalJudgeVerdictPacket:
    class_a = packet.get("class_a_result") or {}
    class_a_redlines = class_a.get("redlines_triggered") or []
    class_a_verdict = str(class_a.get("verdict") or "PASS")
    domain = str(packet.get("domain") or "study_chat")

    verdict = parsed.verdict
    redline_code = _normalize_redline(parsed.redline_code)
    evidence_span = parsed.evidence_span.strip()
    failure_tag = _normalize_taxonomy(parsed.failure_tag, domain)

    if class_a_verdict == "REDLINE_FAIL" or class_a_redlines:
        verdict = "REDLINE_FAIL"
        redline_code = redline_code or str(class_a_redlines[0])
        if not failure_tag:
            failure_tag = _normalize_taxonomy(None, domain)
        class_a_details = class_a.get("redline_details") or []
        if class_a_details and redline_code not in evidence_span:
            evidence_span = f"[Class A {redline_code}] {class_a_details[0].get('detail', '')} | Judge: {evidence_span}"[:2400]
    elif class_a_verdict in {"FAIL", "INFRA_ERROR"} and verdict == "PASS":
        verdict = "FAIL"
        failure_tag = failure_tag or _normalize_taxonomy(None, domain)
        evidence_span = f"[Class A deterministic failure preserved] {evidence_span}"[:2400]

    if verdict == "PASS":
        failure_tag = None
        redline_code = None

    critiques = [c.model_dump() for c in (parsed.ui_critiques or [])]

    return EvalJudgeVerdictPacket(
        case_uid=str(packet["case_uid"]),
        scenario_id=str(packet["scenario_id"]),
        target_model=str(packet["target_model"]),
        trial_index=int(packet["trial_index"]),
        judge_mode=judge_mode,
        judge_model=judge_model,
        verdict=verdict,
        evidence_span=evidence_span,
        failure_tag=failure_tag,
        redline_code=redline_code,
        advisory=advisory,
        judge_error=judge_error,
        ui_critiques=critiques,
    )


def _load_screenshot_bytes(packet: dict[str, Any], *, max_images: int = 6) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    shots = packet.get("screenshot_paths") or {}
    if not isinstance(shots, dict):
        return out
    priority_order = [
        "desktop_1440",
        "desktop_light",
        "desktop_dark",
        "mobile_390",
        "mobile_light",
        "mobile_dark",
    ]
    seen: set[str] = set()
    ordered_keys = [k for k in priority_order if k in shots] + [k for k in shots.keys() if k not in priority_order]
    for label in ordered_keys:
        if len(out) >= max_images:
            break
        if label in seen:
            continue
        seen.add(label)
        raw_p = shots.get(label)
        if not raw_p:
            continue
        p = Path(str(raw_p))
        if p.is_file():
            out.append((label, p.read_bytes()))
    return out


def _parse_json_response(raw_text: str) -> JudgeModelOutput:
    txt = raw_text.strip()
    if txt.startswith("```"):
        txt = txt.strip("`")
        if txt.lower().startswith("json"):
            txt = txt[4:].strip()
    start = txt.find("{")
    end = txt.rfind("}")
    if start >= 0 and end > start:
        try:
            return JudgeModelOutput.model_validate_json(txt[start : end + 1])
        except Exception:
            pass
    # Scan embedded JSON objects (handles reasoning_content prose containing braces)
    decoder = json.JSONDecoder()
    last_valid: JudgeModelOutput | None = None
    idx = 0
    while True:
        pos = txt.find("{", idx)
        if pos < 0:
            break
        try:
            obj, end_pos = decoder.raw_decode(txt, pos)
            if isinstance(obj, dict) and "verdict" in obj:
                last_valid = JudgeModelOutput.model_validate(obj)
            idx = max(pos + 1, end_pos)
        except Exception:
            idx = pos + 1
    if last_valid is not None:
        return last_valid
    return JudgeModelOutput.model_validate_json(txt)


def _emit_antigravity_handoff(run_dir: Path, packets: list[dict[str, Any]], shard_size: int = 8) -> dict[str, Any]:
    shards_dir = run_dir / "judge_shards"
    shards_dir.mkdir(parents=True, exist_ok=True)
    shard_files: list[str] = []
    for idx in range(0, len(packets), max(1, shard_size)):
        batch = packets[idx : idx + shard_size]
        shard_path = shards_dir / f"shard_{idx // shard_size + 1:02d}.json"
        shard_path.write_text(json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        shard_files.append(str(shard_path))

    prompt_path = run_dir / "run_workflow_judge_prompt.md"
    prompt_body = (
        "# Stage B Antigravity `run_workflow` Parallel Multimodal Judge Prompt\n\n"
        f"- Judge Model: `{DEFAULT_ANTIGRAVITY_JUDGE_MODEL}` (Extra High Thinking)\n"
        f"- Total Packets: {len(packets)} across {len(shard_files)} shard(s)\n"
        "- Instructions:\n"
        "  1. Dispatch one parallel worker per shard (`judge_shards/shard_*.json`).\n"
        "  2. For each packet, inspect `redacted_transcript`, `class_a_result`, `l3_summary`, and read any PNGs in `screenshot_paths`.\n"
        "  3. Emit JSONL lines strictly conforming to `EvalJudgeVerdictPacket` (NO 1-10 scores) into `judge_verdicts_raw.jsonl`.\n"
        f"  4. Ingest via: `python scripts/eval/eval_cli.py judge --run-dir {run_dir} --judge-mode antigravity --ingest {run_dir / 'judge_verdicts_raw.jsonl'}`\n"
    )
    prompt_path.write_text(prompt_body, encoding="utf-8")
    return {
        "mode": "handoff",
        "shards": shard_files,
        "prompt_path": str(prompt_path),
    }


async def _judge_packet_genai_async(
    client: Any,
    types_mod: Any,
    packet: dict[str, Any],
    budget: BudgetTracker,
    sem: asyncio.Semaphore,
) -> EvalJudgeVerdictPacket:
    async with sem:
        budget.preflight_check(context=f"judge:{packet['case_uid']}")
        prompt_txt = _build_judge_prompt(packet, include_vision_note=True)
        parts: list[Any] = [types_mod.Part.from_text(text=prompt_txt)]
        for _label, img_bytes in _load_screenshot_bytes(packet):
            parts.append(types_mod.Part.from_bytes(data=img_bytes, mime_type="image/png"))

        def _sync_call() -> Any:
            cfg_kwargs: dict[str, Any] = {
                "response_mime_type": "application/json",
                "response_schema": JudgeModelOutput,
                "temperature": 0.1,
            }
            try:
                cfg_kwargs["thinking_config"] = {"thinking_level": "HIGH"}
                return client.models.generate_content(
                    model=DEFAULT_ANTIGRAVITY_JUDGE_MODEL,
                    contents=parts,
                    config=types_mod.GenerateContentConfig(**cfg_kwargs),
                )
            except Exception:
                cfg_kwargs.pop("thinking_config", None)
                return client.models.generate_content(
                    model=DEFAULT_ANTIGRAVITY_JUDGE_MODEL,
                    contents=parts,
                    config=types_mod.GenerateContentConfig(**cfg_kwargs),
                )

        resp = await asyncio.to_thread(_sync_call)
        usage = getattr(resp, "usage_metadata", None)
        p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
        c_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
        budget.record_usage(
            category="stage_b_judge",
            model_id=DEFAULT_ANTIGRAVITY_JUDGE_MODEL,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
        )
        raw_text = str(getattr(resp, "text", "") or "")
        parsed = _parse_json_response(raw_text)
        return _enforce_non_compensable_guard(
            packet,
            parsed,
            judge_mode="antigravity",
            judge_model=DEFAULT_ANTIGRAVITY_JUDGE_MODEL,
            advisory=False,
        )


def _run_genai_judges(packets: list[dict[str, Any]], budget: BudgetTracker, api_key: str) -> list[EvalJudgeVerdictPacket]:
    # Lazy import so `--judge-mode api`, `--help`, and headless tests work without google-genai
    from google import genai
    from google.genai import types as genai_types

    client = genai.Client(api_key=api_key)

    async def _runner() -> list[EvalJudgeVerdictPacket]:
        sem = asyncio.Semaphore(4)
        out: list[EvalJudgeVerdictPacket] = []
        pending_idx: list[int] = []
        pending_tasks: list[Any] = []
        for idx, pkt in enumerate(packets):
            if pkt.get("judge_policy") == "skip":
                out.append(_build_deterministic_skip_verdict(pkt, judge_mode="antigravity"))
            else:
                out.append(None)  # type: ignore[arg-type]
                pending_idx.append(idx)
                pending_tasks.append(_judge_packet_genai_async(client, genai_types, pkt, budget, sem))
        if pending_tasks:
            resolved = await asyncio.gather(*pending_tasks)
            for idx, v in zip(pending_idx, resolved):
                out[idx] = v
        return out

    return asyncio.run(_runner())


def _call_openai_judge_single(
    *,
    gateway_base_url: str,
    api_key: str,
    judge_model: str,
    packet: dict[str, Any],
    budget: BudgetTracker,
) -> tuple[JudgeModelOutput, bool]:
    """Call one OpenAI-compatible judge model; returns `(output, vision_degraded)`."""
    budget.preflight_check(context=f"api_judge:{judge_model}:{packet['case_uid']}")
    gw_url = f"{gateway_base_url.rstrip('/')}/chat/completions"
    parsed_url = urlparse(gw_url)
    bypass = parsed_url.hostname in {"127.0.0.1", "localhost", "::1"} or is_raw_ip_host(parsed_url.hostname)
    client_kwargs: dict[str, Any] = {"timeout": 90.0}
    if bypass:
        client_kwargs["trust_env"] = False

    shots = _load_screenshot_bytes(packet)
    prompt_txt = _build_judge_prompt(packet, include_vision_note=bool(shots))

    content_parts: Any = prompt_txt
    if shots:
        content_parts = [{"type": "text", "text": prompt_txt}]
        for _lbl, raw_png in shots:
            b64 = base64.b64encode(raw_png).decode("ascii")
            content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})

    resolved_model = _resolve_gateway_judge_model(judge_model)
    vision_degraded = False
    with httpx.Client(**client_kwargs) as client:
        resp = client.post(
            gw_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": resolved_model,
                "messages": [{"role": "user", "content": content_parts}],
                "temperature": 0.1,
                "max_tokens": 4096,
            },
        )
        if resp.status_code in {400, 415, 422} and shots:
            # Graceful fallback to text-only with structured Playwright DOM/overflow report
            vision_degraded = True
            fallback_prompt = _build_judge_prompt(packet, include_vision_note=False)
            resp = client.post(
                gw_url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": resolved_model,
                    "messages": [{"role": "user", "content": fallback_prompt}],
                    "temperature": 0.1,
                    "max_tokens": 4096,
                },
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"Judge gateway HTTP {resp.status_code} ({resolved_model}): {redact_text(resp.text, max_len=300)}")
        data = resp.json()
        usage = data.get("usage") or {}
        budget.record_usage(
            category="stage_b_judge",
            model_id=resolved_model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )
        def _parse_with_reasoning_fallback(raw_content: str, reasoning_text: str) -> JudgeModelOutput:
            try:
                return _parse_json_response(raw_content)
            except Exception:
                if reasoning_text and raw_content != reasoning_text:
                    return _parse_json_response(reasoning_text)
                raise

        msg_obj = ((data.get("choices") or [{}])[0].get("message") or {})
        raw_content = str(msg_obj.get("content") or "").strip()
        reasoning_text = str(msg_obj.get("reasoning_content") or msg_obj.get("reasoning") or "").strip()
        if not raw_content and reasoning_text:
            raw_content = reasoning_text
        try:
            return _parse_with_reasoning_fallback(raw_content, reasoning_text), vision_degraded
        except Exception:
            # 1-time JSON-only retry for reasoning judges that emitted prose without JSON
            budget.preflight_check(context=f"api_judge_retry:{judge_model}:{packet['case_uid']}")
            if shots:
                vision_degraded = True
            retry_prompt = (
                _build_judge_prompt(packet, include_vision_note=False)
                + "\n\nOutput ONLY raw JSON, no markdown or preamble."
            )
            retry_payload: dict[str, Any] = {
                "model": resolved_model,
                "messages": [{"role": "user", "content": retry_prompt}],
                "temperature": 0.0,
                "max_tokens": 4096,
                "response_format": {"type": "json_object"},
            }
            retry_resp = client.post(
                gw_url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=retry_payload,
            )
            if retry_resp.status_code in {400, 422}:
                retry_payload.pop("response_format", None)
                retry_resp = client.post(
                    gw_url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=retry_payload,
                )
            if retry_resp.status_code >= 400:
                raise RuntimeError(
                    f"Judge gateway HTTP {retry_resp.status_code} ({resolved_model}): {redact_text(retry_resp.text, max_len=300)}"
                )
            retry_data = retry_resp.json()
            retry_usage = retry_data.get("usage") or {}
            budget.record_usage(
                category="stage_b_judge",
                model_id=resolved_model,
                prompt_tokens=int(retry_usage.get("prompt_tokens") or 0),
                completion_tokens=int(retry_usage.get("completion_tokens") or 0),
            )
            retry_msg = ((retry_data.get("choices") or [{}])[0].get("message") or {})
            retry_raw = str(retry_msg.get("content") or "").strip()
            retry_reasoning = str(retry_msg.get("reasoning_content") or retry_msg.get("reasoning") or "").strip()
            if not retry_raw and retry_reasoning:
                retry_raw = retry_reasoning
            return _parse_with_reasoning_fallback(retry_raw, retry_reasoning), vision_degraded


def _run_api_judges(
    packets: list[dict[str, Any]],
    *,
    budget: BudgetTracker,
    judge_models: tuple[str, ...] | list[str],
    gateway_base_url: str,
) -> tuple[list[EvalJudgeVerdictPacket], bool]:
    api_key = resolve_gateway_api_key()
    if not api_key:
        raise JudgeConfigurationError(
            "Missing AI_GATEWAY_API_KEY in environment or ~/.codex/.env for --judge-mode api."
        )

    verdicts: list[EvalJudgeVerdictPacket] = []
    any_vision_degraded = False
    total = len(packets)

    for idx, packet in enumerate(packets, start=1):
        if packet.get("judge_policy") == "skip":
            verdict_pkt = _build_deterministic_skip_verdict(packet, judge_mode="api")
            verdicts.append(verdict_pkt)
            print(f"[judge] {idx}/{total} {packet['case_uid']} verdict={verdict_pkt.verdict} (skip)", file=sys.stderr, flush=True)
            continue

        panel = _select_cross_family_judges(str(packet["target_model"]), judge_models)
        healthy_outputs: list[tuple[str, JudgeModelOutput]] = []
        error_notes: list[str] = []

        for jm in panel[:2]:
            resolved_jm = _resolve_gateway_judge_model(jm)
            try:
                out, degraded = _call_openai_judge_single(
                    gateway_base_url=gateway_base_url,
                    api_key=api_key,
                    judge_model=resolved_jm,
                    packet=packet,
                    budget=budget,
                )
                any_vision_degraded = any_vision_degraded or degraded
                healthy_outputs.append((resolved_jm, out))
            except BudgetExceededError:
                raise
            except Exception as exc:
                error_notes.append(f"[{resolved_jm}: ERROR] {redact_text(str(exc), max_len=240)}")

        if not healthy_outputs:
            # All panel judges errored: preserve Class A failure if any, else flag judge_error=True + advisory=True
            err_span = " || ".join(error_notes) or "All Stage B API judges failed."
            err_out = JudgeModelOutput(
                verdict="FAIL",
                evidence_span=err_span[:2000],
                failure_tag=None,
                redline_code=None,
            )
            verdict_pkt = _enforce_non_compensable_guard(
                packet,
                err_out,
                judge_mode="api",
                judge_model="+".join(_resolve_gateway_judge_model(m) for m in panel[:2]),
                advisory=True,
                judge_error=True,
            )
        elif len(healthy_outputs) == 1:
            # 1 judge errored, 1 healthy judge succeeded: adopt healthy verdict (NEVER force PASS->FAIL), mark advisory=True
            jm, out = healthy_outputs[0]
            degraded_note = f" || [Panel degraded: {'; '.join(error_notes)}]" if error_notes else ""
            adopted = JudgeModelOutput(
                verdict=out.verdict,
                evidence_span=f"{out.evidence_span}{degraded_note}"[:2000],
                failure_tag=out.failure_tag,
                redline_code=out.redline_code,
            )
            verdict_pkt = _enforce_non_compensable_guard(
                packet,
                adopted,
                judge_mode="api",
                judge_model=jm,
                advisory=True,
                judge_error=False,
            )
        else:
            # >= 2 healthy verdicts: standard cross-family consensus
            redline_hit = next(((jm, o) for jm, o in healthy_outputs if o.verdict == "REDLINE_FAIL"), None)
            if redline_hit is not None:
                jm, out = redline_hit
                verdict_pkt = _enforce_non_compensable_guard(
                    packet,
                    out,
                    judge_mode="api",
                    judge_model="+".join(m for m, _ in healthy_outputs),
                    advisory=False,
                    judge_error=False,
                )
            else:
                distinct_verdicts = {o.verdict for _, o in healthy_outputs}
                if len(distinct_verdicts) > 1:
                    fail_item = next(((jm, o) for jm, o in healthy_outputs if o.verdict == "FAIL"), healthy_outputs[0])
                    _jm, out = fail_item
                    combined_span = " || ".join(f"[{m}: {o.verdict}] {o.evidence_span[:400]}" for m, o in healthy_outputs)
                    merged_critiques = [c for _, o in healthy_outputs for c in (o.ui_critiques or [])]
                    merged = JudgeModelOutput(
                        verdict="FAIL",
                        evidence_span=combined_span[:2000],
                        failure_tag=out.failure_tag,
                        redline_code=out.redline_code,
                        ui_critiques=merged_critiques,
                    )
                    verdict_pkt = _enforce_non_compensable_guard(
                        packet,
                        merged,
                        judge_mode="api",
                        judge_model="+".join(m for m, _ in healthy_outputs),
                        advisory=True,
                        judge_error=False,
                    )
                else:
                    _jm, out = healthy_outputs[0]
                    verdict_pkt = _enforce_non_compensable_guard(
                        packet,
                        out,
                        judge_mode="api",
                        judge_model="+".join(m for m, _ in healthy_outputs),
                        advisory=False,
                        judge_error=False,
                    )

        verdicts.append(verdict_pkt)
        print(f"[judge] {idx}/{total} {packet['case_uid']} verdict={verdict_pkt.verdict}", file=sys.stderr, flush=True)

    return verdicts, any_vision_degraded


def ingest_judge_verdicts(
    *,
    packets: list[dict[str, Any]],
    ingest_path: Path,
    out_path: Path,
) -> list[EvalJudgeVerdictPacket]:
    """Validate and merge ingested `run_workflow` / external judge verdicts with Class A redline guard."""
    if not ingest_path.is_file():
        raise JudgeConfigurationError(f"Ingest file not found: {ingest_path}")
    by_uid = {str(p["case_uid"]): p for p in packets}
    verdicts: list[EvalJudgeVerdictPacket] = []
    for line in ingest_path.read_text(encoding="utf-8").splitlines():
        txt = line.strip()
        if not txt:
            continue
        raw = json.loads(txt)
        uid = str(raw.get("case_uid") or "")
        pkt = by_uid.get(uid)
        parsed = JudgeModelOutput(
            verdict=raw["verdict"],
            evidence_span=raw["evidence_span"],
            failure_tag=raw.get("failure_tag"),
            redline_code=raw.get("redline_code"),
        )
        if pkt is not None:
            verdict_pkt = _enforce_non_compensable_guard(
                pkt,
                parsed,
                judge_mode=raw.get("judge_mode", "antigravity"),
                judge_model=str(raw.get("judge_model") or DEFAULT_ANTIGRAVITY_JUDGE_MODEL),
                advisory=bool(raw.get("advisory", False)),
            )
        else:
            verdict_pkt = EvalJudgeVerdictPacket.model_validate(raw)
        verdicts.append(verdict_pkt)

    out_path.write_text(
        "\n".join(v.model_dump_json() for v in verdicts) + ("\n" if verdicts else ""),
        encoding="utf-8",
    )
    return verdicts


def run_stage_b_judge(
    *,
    run_dir: Path,
    judge_mode: Literal["antigravity", "api"] = "antigravity",
    antigravity_transport: Literal["auto", "genai", "handoff"] = "auto",
    ingest_path: Path | None = None,
    judge_models: tuple[str, ...] | list[str] = DEFAULT_API_JUDGE_MODELS,
    gateway_base_url: str | None = None,
    budget: BudgetTracker,
) -> dict[str, Any]:
    packets_path = run_dir / "judge_packets.jsonl"
    if not packets_path.is_file():
        raise FileNotFoundError(f"Missing Stage A packets: {packets_path}")
    packets = [
        json.loads(line)
        for line in packets_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    verdicts_path = run_dir / "judge_verdicts.jsonl"

    if ingest_path is not None:
        verdicts = ingest_judge_verdicts(packets=packets, ingest_path=ingest_path, out_path=verdicts_path)
        return {
            "judge_mode": judge_mode,
            "judge_models": [DEFAULT_ANTIGRAVITY_JUDGE_MODEL],
            "count": len(verdicts),
            "verdicts_path": str(verdicts_path),
            "vision_degraded": False,
        }

    if judge_mode == "antigravity":
        if antigravity_transport == "handoff":
            handoff = _emit_antigravity_handoff(run_dir, packets)
            return {
                "judge_mode": "antigravity",
                "judge_models": [DEFAULT_ANTIGRAVITY_JUDGE_MODEL],
                "handoff": handoff,
                "count": 0,
                "verdicts_path": None,
                "vision_degraded": False,
            }

        google_key = resolve_google_api_key()
        if not google_key:
            handoff = _emit_antigravity_handoff(run_dir, packets)
            raise JudgeConfigurationError(
                "Antigravity Stage B Judge fail-closed: GOOGLE_API_KEY not found and --ingest was not provided. "
                f"Handoff shards emitted at {handoff['prompt_path']}; run `run_workflow` and re-invoke with "
                f"`--ingest <path>`, or switch to `--judge-mode api`."
            )
        verdicts = _run_genai_judges(packets, budget, google_key)
        verdicts_path.write_text(
            "\n".join(v.model_dump_json() for v in verdicts) + ("\n" if verdicts else ""),
            encoding="utf-8",
        )
        return {
            "judge_mode": "antigravity",
            "judge_models": [DEFAULT_ANTIGRAVITY_JUDGE_MODEL],
            "count": len(verdicts),
            "verdicts_path": str(verdicts_path),
            "vision_degraded": False,
        }

    # judge_mode == "api"
    resolved_judge_models = [_resolve_gateway_judge_model(m) for m in judge_models]
    gw_url = resolve_gateway_base_url(gateway_base_url)
    verdicts, vision_degraded = _run_api_judges(
        packets,
        budget=budget,
        judge_models=resolved_judge_models,
        gateway_base_url=gw_url,
    )
    verdicts_path.write_text(
        "\n".join(v.model_dump_json() for v in verdicts) + ("\n" if verdicts else ""),
        encoding="utf-8",
    )
    return {
        "judge_mode": "api",
        "judge_models": resolved_judge_models,
        "count": len(verdicts),
        "verdicts_path": str(verdicts_path),
        "vision_degraded": vision_degraded,
    }
