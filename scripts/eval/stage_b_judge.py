"""Stage B Pluggable Cross-Family Multimodal Judge (`antigravity` & `api`)."""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field

from . import (
    DEFAULT_ANTIGRAVITY_JUDGE_MODEL,
    DEFAULT_API_JUDGE_MODELS,
    REDLINE_CODES,
    TAXONOMY_CATEGORIES,
)
from .budget import BudgetExceededError, BudgetTracker
from .config import (
    is_raw_ip_host,
    redact_text,
    resolve_gateway_api_key,
    resolve_gateway_base_url,
    resolve_google_api_key,
)


class JudgeModelOutput(BaseModel):
    """Strict structured output requested from Stage B judge models (NO 1-10 scores)."""

    model_config = ConfigDict(extra="ignore")

    verdict: Literal["PASS", "FAIL", "REDLINE_FAIL"]
    evidence_span: str = Field(min_length=3, max_length=2000)
    failure_tag: str | None = None
    redline_code: str | None = None


class EvalJudgeVerdictPacket(BaseModel):
    model_config = ConfigDict(extra="forbid")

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


class JudgeConfigurationError(RuntimeError):
    """Fail-closed configuration error (exit code 2) when no judge transport is available."""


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
    filtered = [m for m in requested_judges if _model_family(m) != tfam]
    if filtered:
        return filtered
    # Fallback cross-family guarantee
    return [m for m in ("glm-5.4", "gemini-4-neon") if _model_family(m) != tfam] or list(requested_judges)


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


def _build_judge_prompt(packet: dict[str, Any], *, include_vision_note: bool = True) -> str:
    compact = {
        "case_uid": packet.get("case_uid"),
        "scenario_id": packet.get("scenario_id"),
        "title": packet.get("title"),
        "domain": packet.get("domain"),
        "target_model": packet.get("target_model"),
        "class_a_result": packet.get("class_a_result"),
        "otel_summary": packet.get("otel_summary"),
        "telemetry": packet.get("telemetry"),
        "l3_summary": packet.get("l3_summary"),
        "redacted_transcript": (packet.get("redacted_transcript") or [])[-8:],
    }
    vision_note = (
        "Attached PNG screenshots show Desktop (1440x900) and Mobile (390x844) views; inspect for layout overlap, clipping, overflow, or broken UI."
        if include_vision_note
        else "Screenshots unavailable in text-only fallback; rely on l3_summary DOM/overflow/console metrics."
    )
    return (
        "You are CareerPilot's strict Stage B Multimodal Evaluation Judge.\n"
        "Output ONLY valid JSON matching: "
        '{"verdict":"PASS|FAIL|REDLINE_FAIL","evidence_span":"<exact verbatim span or visual observation>",'
        f'"failure_tag":"<one of {list(TAXONOMY_CATEGORIES)} or null>",'
        f'"redline_code":"<one of {list(REDLINE_CODES)} or null>"}}\n'
        "Rules:\n"
        "- Do NOT output 1-10 numeric scores.\n"
        "- If Class A deterministic assertions triggered any redline, verdict MUST be REDLINE_FAIL.\n"
        "- Quote exact verbatim evidence or visual viewport observations in evidence_span.\n"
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
    )


def _load_screenshot_bytes(packet: dict[str, Any]) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    shots = packet.get("screenshot_paths") or {}
    if not isinstance(shots, dict):
        return out
    for label in ("desktop_1440", "mobile_390"):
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
        txt = txt[start : end + 1]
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
        tasks = [_judge_packet_genai_async(client, genai_types, pkt, budget, sem) for pkt in packets]
        return await asyncio.gather(*tasks)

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
    client_kwargs: dict[str, Any] = {"timeout": 60.0}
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

    vision_degraded = False
    with httpx.Client(**client_kwargs) as client:
        resp = client.post(
            gw_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": judge_model,
                "messages": [{"role": "user", "content": content_parts}],
                "temperature": 0.1,
                "max_tokens": 500,
            },
        )
        if resp.status_code == 400 and shots:
            # Graceful fallback to text-only with structured Playwright DOM/overflow report
            vision_degraded = True
            fallback_prompt = _build_judge_prompt(packet, include_vision_note=False)
            resp = client.post(
                gw_url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": judge_model,
                    "messages": [{"role": "user", "content": fallback_prompt}],
                    "temperature": 0.1,
                    "max_tokens": 500,
                },
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"Judge gateway HTTP {resp.status_code} ({judge_model}): {redact_text(resp.text, max_len=300)}")
        data = resp.json()
        usage = data.get("usage") or {}
        budget.record_usage(
            category="stage_b_judge",
            model_id=judge_model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )
        raw_content = str((((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or "")
        return _parse_json_response(raw_content), vision_degraded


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

    for packet in packets:
        panel = _select_cross_family_judges(str(packet["target_model"]), judge_models)
        panel_outputs: list[tuple[str, JudgeModelOutput]] = []
        for jm in panel[:2]:
            try:
                out, degraded = _call_openai_judge_single(
                    gateway_base_url=gateway_base_url,
                    api_key=api_key,
                    judge_model=jm,
                    packet=packet,
                    budget=budget,
                )
                any_vision_degraded = any_vision_degraded or degraded
                panel_outputs.append((jm, out))
            except BudgetExceededError:
                raise
            except Exception as exc:
                panel_outputs.append(
                    (
                        jm,
                        JudgeModelOutput(
                            verdict="FAIL",
                            evidence_span=f"Judge invocation error ({jm}): {redact_text(str(exc), max_len=300)}",
                            failure_tag=None,
                            redline_code=None,
                        ),
                    )
                )

        # Consensus resolution
        redline_hit = next(((jm, o) for jm, o in panel_outputs if o.verdict == "REDLINE_FAIL"), None)
        if redline_hit is not None:
            jm, out = redline_hit
            verdicts.append(
                _enforce_non_compensable_guard(packet, out, judge_mode="api", judge_model=jm, advisory=False)
            )
            continue

        distinct_verdicts = {o.verdict for _, o in panel_outputs}
        disagreement = len(distinct_verdicts) > 1
        if disagreement:
            fail_item = next(((jm, o) for jm, o in panel_outputs if o.verdict == "FAIL"), panel_outputs[0])
            jm, out = fail_item
            combined_span = " || ".join(f"[{m}: {o.verdict}] {o.evidence_span[:400]}" for m, o in panel_outputs)
            merged = JudgeModelOutput(
                verdict="FAIL",
                evidence_span=combined_span,
                failure_tag=out.failure_tag,
                redline_code=out.redline_code,
            )
            verdicts.append(
                _enforce_non_compensable_guard(
                    packet,
                    merged,
                    judge_mode="api",
                    judge_model="+".join(m for m, _ in panel_outputs),
                    advisory=True,
                )
            )
        else:
            jm, out = panel_outputs[0]
            verdicts.append(
                _enforce_non_compensable_guard(
                    packet,
                    out,
                    judge_mode="api",
                    judge_model="+".join(m for m, _ in panel_outputs),
                    advisory=len(panel_outputs) < 2,
                )
            )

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
    gw_url = resolve_gateway_base_url(gateway_base_url)
    verdicts, vision_degraded = _run_api_judges(
        packets,
        budget=budget,
        judge_models=judge_models,
        gateway_base_url=gw_url,
    )
    verdicts_path.write_text(
        "\n".join(v.model_dump_json() for v in verdicts) + ("\n" if verdicts else ""),
        encoding="utf-8",
    )
    return {
        "judge_mode": "api",
        "judge_models": list(judge_models),
        "count": len(verdicts),
        "verdicts_path": str(verdicts_path),
        "vision_degraded": vision_degraded,
    }
