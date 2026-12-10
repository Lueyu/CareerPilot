"""Model stage requester, citation line-range validation, fact normalization, and incremental reuse."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
import math
import re
import sys
from typing import Any

import httpx
from pydantic import ValidationError

from codekit.autopilot.chunking import chunk_source_line_ranges
from codekit.autopilot.i18n import Locale, generation_message, report_message, saved_language
from codekit.autopilot.prompts import system_prompt
from codekit.autopilot.schemas import (
    Candidate,
    CandidateResponse,
    Claim,
    CrossResponse,
    Explanation,
    ImpactResponse,
    Issue,
    ModulePlan,
    ModuleResponse,
    PathReason,
    PlanResponse,
    Ref,
    SectionResponse,
    StageError,
    _attach_request,
    _json,
    _matches_provenance,
    claim_registry,
    fingerprint,
)
from codekit.sources import redact_value


def _pkg():
    return sys.modules[__package__]


@dataclass(frozen=True)
class BillingScope:
    workspace_id: int
    purpose: str = ""


class BudgetPolicyError(ValueError):
    def __init__(self, code: str, message: str, *, phase: str = "preflight", retry_after=None, usage=None, request_meta=None):
        super().__init__(message)
        self.code = code
        self.phase = phase
        self.retry_after = retry_after
        self.usage = usage
        self.request_meta = request_meta


class OutboundPolicyError(ValueError):
    def __init__(self, code: str, message: str, *, request_meta=None):
        super().__init__(message)
        self.code = code
        self.request_meta = request_meta


@dataclass(frozen=True)
class LLMCallResult:
    ok: bool
    content: str | None = None
    tool_calls: tuple[Any, ...] = ()
    finish_reason: str | None = None
    usage: dict[str, int] | None = None
    error: dict[str, Any] | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    upstream_error: dict[str, str] | None = None
    reasoning_content: str | None = None


def prompt_messages(system: str, user: str) -> list[dict[str, Any]]:
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _estimate_tokens(messages: Sequence[Mapping[str, Any]]) -> tuple[int, str]:
    chars = sum(len(str(m.get("role") or "")) + len(str(m.get("content") or "")) + 8 for m in messages)
    return max(1, math.ceil(chars / 3)), "approx_chars_not_actual_tokens"


class AgentAdapter:
    """Zero-server stateless OpenAI-compatible HTTPx adapter for local device autopilot."""

    async def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        cfg: dict[str, Any] | None = None,
        json_mode: bool = False,
        billing_scope: BillingScope | None = None,
        timeout: float = 180.0,
        meta_sink: dict[str, Any] | None = None,
        stream: bool = False,
        total_timeout: float | None = None,
        **_extra: Any,
    ) -> LLMCallResult:
        _ = billing_scope
        conf = dict(cfg or {})
        base_url = str(conf.get("base_url") or "").rstrip("/")
        api_key = str(conf.get("api_key") or "")
        model = str(conf.get("model") or "")
        if not (base_url and api_key and model):
            return LLMCallResult(ok=False, error={"kind": "configuration", "message": "Missing model credentials"})

        body: dict[str, Any] = {
            "model": model,
            "messages": [dict(m) for m in messages],
            "stream": bool(stream),
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if isinstance(conf.get("output_limit"), int) and conf["output_limit"] > 0:
            body["max_tokens"] = int(conf["output_limit"])
        url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        req_timeout = httpx.Timeout(timeout)
        meta: dict[str, Any] = {"provider": conf.get("provider"), "model": model}
        try:
            async with httpx.AsyncClient(timeout=req_timeout) as client:
                if not stream:
                    resp = await client.post(url, headers=headers, json=body)
                    req_id = resp.headers.get("x-request-id")
                    if req_id:
                        meta["request_id"] = req_id
                    if resp.status_code != 200:
                        ra = resp.headers.get("retry-after")
                        retry_after = int(ra) if ra and ra.isdigit() else None
                        if meta_sink is not None:
                            meta_sink.update(meta)
                        return LLMCallResult(
                            ok=False,
                            error={"status": resp.status_code, "request_id": req_id, "retry_after": retry_after},
                            meta=meta,
                        )
                    payload = resp.json()
                    if not req_id and isinstance(payload, dict) and isinstance(payload.get("id"), str):
                        req_id = payload["id"]
                        meta["request_id"] = req_id
                    choice = (payload.get("choices") or [{}])[0]
                    msg = choice.get("message") or {}
                    finish = choice.get("finish_reason")
                    if finish:
                        meta["finish_reason"] = finish
                    usage = payload.get("usage")
                    if meta_sink is not None:
                        meta_sink.update(meta)
                    return LLMCallResult(
                        ok=True,
                        content=msg.get("content"),
                        finish_reason=finish,
                        usage=usage if isinstance(usage, dict) else None,
                        meta=meta,
                        reasoning_content=msg.get("reasoning_content"),
                    )

                content_parts: list[str] = []
                reasoning_chars = 0
                finish_reason: str | None = None
                usage_obj: dict[str, int] | None = None
                meta["stream_done"] = False
                async with client.stream("POST", url, headers=headers, json=body) as resp:
                    req_id = resp.headers.get("x-request-id")
                    if req_id:
                        meta["request_id"] = req_id
                    if resp.status_code != 200:
                        ra = resp.headers.get("retry-after")
                        retry_after = int(ra) if ra and ra.isdigit() else None
                        if meta_sink is not None:
                            meta_sink.update(meta)
                        return LLMCallResult(
                            ok=False,
                            error={"status": resp.status_code, "request_id": req_id, "retry_after": retry_after},
                            meta=meta,
                        )
                    async for raw_line in resp.aiter_lines():
                        line = raw_line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            meta["stream_done"] = True
                            break
                        try:
                            chunk = json.loads(data_str)
                        except ValueError:
                            continue
                        if isinstance(chunk.get("usage"), dict):
                            usage_obj = chunk["usage"]
                        for ch in chunk.get("choices") or []:
                            if ch.get("finish_reason"):
                                finish_reason = ch["finish_reason"]
                            delta = ch.get("delta") or {}
                            if isinstance(delta.get("content"), str):
                                content_parts.append(delta["content"])
                            if isinstance(delta.get("reasoning_content"), str):
                                reasoning_chars += len(delta["reasoning_content"])
                    else:
                        meta["stream_done"] = True
                if finish_reason:
                    meta["finish_reason"] = finish_reason
                meta["reasoning_chars"] = reasoning_chars
                text = "".join(content_parts)
                if not text and reasoning_chars > 0:
                    meta["stream_error"] = "empty_content"
                if meta_sink is not None:
                    meta_sink.update(meta)
                return LLMCallResult(
                    ok=bool(text),
                    content=text if text else None,
                    finish_reason=finish_reason,
                    usage=usage_obj,
                    meta=meta,
                )
        except httpx.TimeoutException:
            if meta_sink is not None:
                meta_sink.update(meta)
            return LLMCallResult(ok=False, error={"kind": "timeout"}, meta=meta)
        except httpx.HTTPError:
            if meta_sink is not None:
                meta_sink.update(meta)
            return LLMCallResult(ok=False, error={"kind": "network"}, meta=meta)


def _validated(model, value):
    try:
        return model.model_validate(value).model_dump()
    except ValidationError as exc:
        fields = set().union(
            *(
                set(m.model_fields)
                for m in (
                    Ref,
                    Claim,
                    Issue,
                    PathReason,
                    ModuleResponse,
                    ModulePlan,
                    PlanResponse,
                    Explanation,
                    CrossResponse,
                    SectionResponse,
                    Candidate,
                    CandidateResponse,
                    ImpactResponse,
                )
            )
        )
        locations = ", ".join(
            ".".join(str(p) if isinstance(p, int) or p in fields else "unknown_field" for p in e["loc"])
            for e in exc.errors()[:5]
        )
        raise StageError("INVALID_SCHEMA", f"模型结构校验失败：{locations}；未保存为有效阶段") from None


async def _ask(task, payload, model, runtime):
    if runtime.transport_mode not in ("json", "sse-v1"):
        raise StageError("CONFIG_CHANGED", "未知的模型传输协议；未发起请求，原检查点保留")
    stage_timeout = runtime.request_timeout
    if runtime.stage_timeout is not None:
        total, io = runtime.stage_timeout, runtime.request_timeout
        if (
            runtime.transport_mode != "sse-v1"
            or type(total) not in (int, float)
            or not 0 < total <= 1200
            or not math.isfinite(total)
            or type(io) not in (int, float)
            or not 0 < io <= total
            or not math.isfinite(io)
        ):
            raise StageError("CONFIG_CHANGED", "阶段总时限配置无效；需显式流式模式且总时限不小于网络闲置时限，未发起请求")
        stage_timeout = total
    cfg = runtime.llm_config
    route_meta = {}
    if "auto_profiles" in cfg:
        synthesis = task in {"analyze_module", "verify_cross_module", "analyze_change_impact", "explain_project_section"}
        tier = "strong" if synthesis or runtime.repair_diagnostic else "flash"
        reason = (
            "校验失败，按诊断修复结构化结果"
            if runtime.repair_diagnostic
            else "分析项目实现与证据"
            if synthesis
            else "整理清单或提取候选记录"
        )
        profiles = cfg["auto_profiles"]
        other = "flash" if tier == "strong" else "strong"
        selected = next(
            (
                name
                for name in (tier, other)
                if all((profiles.get(name) or {}).get(key) for key in ("provider", "api_key", "base_url", "model"))
            ),
            tier,
        )
        if tier != selected:
            reason += "；首选档位未配置，使用另一已配置档位"
        cfg = profiles.get(selected) or {}
        route_meta = {
            "routing_mode": "auto",
            "routing_policy": "project-stage-v2",
            "requested_tier": tier,
            "tier": selected,
            "routing_reason": reason,
        }
    if not all(cfg.get(k) for k in ("provider", "api_key", "base_url", "model")):
        raise StageError("NOT_CONFIGURED", "尚未配置可用的模型服务")
    language = saved_language(runtime.language)
    value = {"task": task, **payload, "output_schema": model.model_json_schema(), "prompt_version": _pkg().PROMPT_BUNDLE_VERSION}
    if runtime.repair_diagnostic:
        value["repair_request"] = {
            "previous_validation_error": runtime.repair_diagnostic[:600],
            "output_strategy": "smaller_response_complete_schema",
            "instructions": generation_message("project.prompt.repair", language),
        }
    system = system_prompt(task, language)
    contract = payload.get("input_contract_version")
    if contract is not None:
        if contract != claim_registry.CONTRACT_VERSION:
            raise StageError("CONFIG_CHANGED", "未知的结论输入契约")
        value["task_prompt_version"] = contract
        system += "\n" + generation_message("project.prompt.source_registry", language)
    user = _json(value)
    input_bytes = len((system + user).encode("utf-8"))
    msgs = prompt_messages(system, user)
    estimate, est_method = _estimate_tokens(msgs)
    meta = {
        **route_meta,
        "task": task,
        "input_chars": len(system) + len(user),
        "input_bytes": input_bytes,
        "input_tokens_estimate": estimate,
        "token_estimate_method": est_method,
        "prompt_version": _pkg().PROMPT_BUNDLE_VERSION,
        "model": cfg["model"],
        "provider": cfg["provider"],
        "repair_requested": bool(runtime.repair_diagnostic),
        "request_started": False,
        "transport_mode": runtime.transport_mode,
        "io_timeout_seconds": runtime.request_timeout,
        "stage_timeout_seconds": stage_timeout,
    }
    if contract is not None:
        meta.update(input_contract_version=contract, task_prompt_version=contract)
    is_reasoning_capable = bool(cfg.get("reasoning") or (cfg.get("capabilities") or {}).get("reasoning"))
    repair_after_truncation = "OUTPUT_TRUNCATED" in str(runtime.repair_diagnostic or "")
    effective_output_limit = (
        max(runtime.output_reserve_tokens, 16384)
        if (is_reasoning_capable or repair_after_truncation)
        else runtime.output_reserve_tokens
    )
    if len(system) + len(user) > runtime.input_chars or (
        runtime.context_tokens and estimate + effective_output_limit > runtime.context_tokens
    ):
        raise StageError(
            "INPUT_TOO_LARGE",
            "阶段请求超过输入预算，需要拆分；未重复发送或静默截断",
            usage={"known": False},
            request_meta=meta,
        )
    adapter = _pkg().AgentAdapter()
    call_meta: dict = {}
    meta["request_started"] = True
    try:
        transport_options = {"stream": True} if runtime.transport_mode == "sse-v1" else {}
        if runtime.stage_timeout is not None:
            transport_options["total_timeout"] = stage_timeout
        result = await asyncio.wait_for(
            adapter.complete(
                msgs,
                cfg={**cfg, "output_limit": effective_output_limit},
                json_mode=True,
                billing_scope=BillingScope(runtime.workspace_id, f"project:{runtime.project_id}:{task}"),
                timeout=runtime.request_timeout,
                meta_sink=call_meta,
                **transport_options,
            ),
            timeout=stage_timeout,
        )
    except TimeoutError:
        meta.update(call_meta)
        raise StageError(
            "REQUEST_TIMEOUT",
            "单次模型请求超时，已完成阶段仍保留",
            request_id=meta.get("request_id"),
            usage={"known": False},
            request_meta=meta,
        ) from None
    except Exception as exc:
        cls_name = type(exc).__name__
        if isinstance(exc, OutboundPolicyError) or cls_name == "OutboundPolicyError":
            meta.update(getattr(exc, "request_meta", None) or call_meta)
            meta["policy_code"] = getattr(exc, "code", "OUTBOUND_BLOCKED")
            raise StageError(meta["policy_code"], str(exc), request_meta=meta) from None
        if isinstance(exc, BudgetPolicyError) or cls_name == "BudgetPolicyError":
            meta.update(getattr(exc, "request_meta", None) or call_meta)
            phase = getattr(exc, "phase", "preflight")
            code = getattr(exc, "code", "BUDGET_EXHAUSTED")
            meta.update(request_started=(phase == "settlement"), billing_phase=phase, policy_code=code)
            raise StageError(
                code,
                str(exc),
                retry_after=getattr(exc, "retry_after", None),
                usage=getattr(exc, "usage", None),
                request_meta=meta,
            ) from None
        raise
    response_meta = dict(result.meta or call_meta)
    if result.finish_reason and "finish_reason" not in response_meta:
        response_meta["finish_reason"] = result.finish_reason
    meta.update(response_meta)
    reported_usage = result.usage or {}
    usage = (
        {
            k: reported_usage[k]
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
            if isinstance(reported_usage, dict) and type(reported_usage.get(k)) is int and reported_usage[k] >= 0
        }
        or {"known": False}
    )
    raw_text = result.content
    if isinstance(raw_text, str):
        meta.update(
            output_chars=len(raw_text),
            output_bytes=len(raw_text.encode()),
            output_sha256=hashlib.sha256(raw_text.encode()).hexdigest(),
        )
    reasoning_exhausted = response_meta.get("stream_error") == "empty_content" and (
        int(response_meta.get("reasoning_chars") or 0) > 0
        or (
            isinstance(usage.get("completion_tokens"), int)
            and effective_output_limit > 0
            and usage["completion_tokens"] >= effective_output_limit
        )
    )
    if response_meta.get("finish_reason") == "length" or reasoning_exhausted:
        raise StageError(
            "OUTPUT_TRUNCATED",
            "模型输出被服务端截断，未用不完整结果继续分析",
            request_id=response_meta.get("request_id"),
            usage=usage,
            request_meta=meta,
        )
    if not result.ok or not isinstance(raw_text, str):
        error = result.error or {}
        status, kind = error.get("status"), error.get("kind")
        category = (
            "NOT_CONFIGURED"
            if kind == "configuration"
            else "REQUEST_TIMEOUT"
            if kind == "timeout"
            else "AUTH_BLOCKED"
            if status in (401, 403)
            else "RATE_LIMITED"
            if status == 429
            else "INPUT_TOO_LARGE"
            if status == 413
            else "PROVIDER_5XX"
            if isinstance(status, int) and status >= 500
            else "PROVIDER_REJECTED"
            if isinstance(status, int) and status >= 400
            else "NETWORK_TRANSIENT"
            if kind == "network"
            else "INVALID_SCHEMA"
        )
        raise StageError(
            category,
            f"模型阶段暂未成功（{category}），已完成进度保留",
            error.get("retry_after"),
            error.get("request_id"),
            usage,
            meta,
        )
    try:
        text = raw_text.strip()
        fence = re.fullmatch(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.S)
        parsed = json.loads(fence.group(1) if fence else text)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise StageError("INVALID_SCHEMA", "模型未返回完整 JSON 对象", usage=usage, request_meta=meta, request_id=meta.get("request_id")) from None
    try:
        value = _validated(model, redact_value(parsed))
    except StageError as exc:
        raise _attach_request(exc, usage, meta) from None
    return value, usage, meta


def _validate_refs(refs, chunks):
    result = []
    for ref in refs:
        if ref["start_line"] > ref["end_line"]:
            raise StageError("INVALID_CITATION", "引用行号范围无效")
        candidates = [c for c in chunks if c["source_id"] == ref["source_id"]]
        identities = {(c["path"], c["source_version"]) for c in candidates}
        cursor = ref["start_line"]
        if len(identities) == 1:
            for chunk in sorted(candidates, key=lambda c: (c["start_line"], c["end_line"])):
                if chunk["end_line"] < cursor:
                    continue
                if chunk["start_line"] > cursor:
                    break
                cursor = chunk["end_line"] + 1
                if cursor > ref["end_line"]:
                    break
        if len(identities) != 1 or cursor <= ref["end_line"]:
            raise StageError("INVALID_CITATION", "引用不属于本阶段实际读取的版本或行号范围")
        source = candidates[0]
        result.append({**ref, "path": source["path"], "source_version": source["source_version"]})
    return result


def _normalize_fact_boundaries(artifact, source_records):
    derived = deepcopy(artifact)
    categories = {}
    for source in source_records:
        identity = (source.get("source_id"), source.get("source_revision"), source.get("path"))
        if all(isinstance(value, str) and value for value in identity):
            categories.setdefault(identity, set()).add(source.get("category"))
    adjustments = derived.setdefault("boundary_adjustments", [])
    for claim in derived.get("claims", []):
        refs = claim.get("citations") or []
        if claim.get("kind") != "CODE_OBSERVED" or not refs or not all(isinstance(ref, dict) for ref in refs):
            continue
        identities = [(ref.get("source_id"), ref.get("source_version"), ref.get("path")) for ref in refs]
        if not all(categories.get(identity) == {"documentation"} for identity in identities):
            continue
        claim["kind"] = "DOC_CLAIM"
        claim.pop("technology", None)
        adjustment = {
            "claim_id": claim["id"],
            "from": "CODE_OBSERVED",
            "to": "DOC_CLAIM",
            "reason": "all_citations_are_documentation",
            "sources": [
                {"source_id": source_id, "source_version": version, "path": path}
                for source_id, version, path in sorted(set(identities))
            ],
        }
        if adjustment not in adjustments:
            adjustments.append(adjustment)
    return derived


def _apply_claim_reviews(artifact, context, target_sha):
    claim_map = {c["id"]: c for c in artifact.get("claims", [])}
    reviews = [r for r in context.get("claim_reviews", []) if r.get("claim_id") in claim_map]
    if not reviews:
        return artifact
    sources_by_id = {s["source_id"]: s for s in artifact.get("sources", [])}
    chunks = [
        {"source_id": s["source_id"], "path": s["path"], "source_version": s["source_revision"], "start_line": 1, "end_line": s["line_count"]}
        for s in sources_by_id.values()
    ]
    seen = set()
    for review in reviews:
        if (
            review.get("action") != "QUARANTINE"
            or not review.get("review_id")
            or not review.get("reason")
            or review.get("workspace_id") != context["workspace_id"]
            or review.get("project_id") != context["project_id"]
            or review.get("target_sha") != target_sha
            or not review.get("citations")
            or review["claim_id"] in seen
        ):
            raise StageError("INVALID_CITATION", "结论复核记录缺少依据、重复或不属于当前项目版本")
        checked = _validate_refs([{k: r[k] for k in ("source_id", "start_line", "end_line")} for r in review["citations"]], chunks)
        if checked != review["citations"]:
            raise StageError("INVALID_CITATION", "结论复核引用与实际读取来源不一致")
        seen.add(review["claim_id"])
    result = deepcopy(artifact)
    result["quarantined_claims"] = [
        *result.get("quarantined_claims", []),
        *[
            {
                "original_claim": deepcopy(claim_map[r["claim_id"]]),
                "claim_snapshot_scope": "derived_before_quarantine; raw_model_stage_preserved",
                "review": deepcopy(r),
            }
            for r in reviews
        ],
    ]
    result["claims"] = [c for c in result["claims"] if c["id"] not in seen]
    result["issues"] = [i for i in result.get("issues", []) if i.get("claim_id") not in seen]
    language = saved_language(context.get("generation_language"))
    result["unknowns"] = [*result.get("unknowns", []), *[_quarantine_notice(r, language) for r in reviews]]
    result["claim_review_fingerprint"] = fingerprint(reviews)
    return result


def _quarantine_notice(review, language):
    return report_message("quarantine", language, review_id=review["review_id"], reason=review["reason"])


def _validate_claim_links(entries, claims):
    available = {c["id"] for c in claims}
    if any(not set(e["claim_ids"]) <= available or len(e["claim_ids"]) != len(set(e["claim_ids"])) for e in entries):
        raise StageError("INVALID_CITATION", "解释引用了本阶段未提供或重复的结论编号")


def _path_context(manifest, module, limit, language):
    all_paths = [e["path"] for e in manifest["entries"] if e.get("included")]
    parents = {p.rsplit("/", 1)[0] if "/" in p else "" for p in module["paths"]}
    candidates = sorted(
        all_paths,
        key=lambda p: (p not in module["paths"], (p.rsplit("/", 1)[0] if "/" in p else "") not in parents, p),
    )
    selected, size = [], 2
    for path in candidates:
        amount = len(_json(path)) + 1
        if size + amount > limit:
            break
        selected.append(path)
        size += amount
    partial = len(selected) < len(all_paths)
    note = report_message("paths.partial" if partial else "paths.complete", language)
    return {"available_paths": selected, "path_catalog_partial": partial, "path_catalog_note": note}


def _check_module_paths(value, manifest, language):
    eligible = {entry["path"] for entry in manifest["entries"] if entry.get("included")}
    for key in ("dependencies", "read_requests"):
        accepted = []
        for item in value[key]:
            path = item["path"]
            if _pkg().sources.classify_path(path)[1] == "unsafe_path" or any(ord(c) < 32 or ord(c) == 127 for c in path):
                raise StageError("INVALID_CITATION", "模块依赖或补读请求包含无效的仓库相对路径")
            if path in eligible:
                accepted.append(item)
        omitted = len(value[key]) - len(accepted)
        if omitted:
            value[key] = accepted
            value["dependency_scope_complete"] = False
            value["unknowns"].append(report_message(f"paths.omitted.{key}", language, count=omitted))


def _change_context(diff, claims, language):
    changes = diff.get("changes") or []
    paths = {c["path"] for claim in claims for c in claim["citations"]}
    related = [c for c in changes if c["path"] in paths or c.get("previous_path") in paths]
    selected, size = [], 0
    for change in related:
        if size + len(_json(change)) > 4000:
            break
        selected.append(change)
        size += len(_json(change))
    counts = {s: sum(c["status"] == s for c in changes) for s in ("added", "modified", "deleted", "renamed")}
    return {
        "complete_manifest_diff": diff.get("complete", False),
        "counts": counts,
        "related_changes": selected,
        "related_changes_truncated": len(selected) < len(related),
        "note": report_message("changes.prompt_scope", language),
    }


def _split_source(source, limit=8000, *, language: Locale = "zh-CN"):
    def _raise_too_large(_line_no: int, _line: str) -> None:
        raise StageError("INPUT_TOO_LARGE", "源码包含超过阶段预算的单行，请调整读取预算；未截断行号证据")

    chunks = chunk_source_line_ranges(
        source["path"],
        source["content"],
        limit=limit,
        on_line_too_large=_raise_too_large,
    )
    return [
        {
            "start_line": chunk["start_line"],
            "end_line": chunk["end_line"],
            "content": chunk["content"],
            "symbols": chunk.get("symbols", []),
            "source_id": source["source_id"],
            "source_version": source["source_revision"],
            "path": source["path"],
            "encoding": source.get("encoding", "utf-8"),
            "normalizations": [n for n in source.get("normalizations", []) if chunk["start_line"] <= n["line"] <= chunk["end_line"]],
            "normalization_note": report_message("paths.normalization_note", language),
        }
        for chunk in chunks
    ]


def _baseline_artifacts(context):
    baseline = context.get("baseline") or {}
    return baseline.get("artifacts") or baseline.get("artifact_mapping") or {}


def _downloaded_bytes(artifacts):
    downloads = {}
    for key, value in artifacts.items():
        if key.startswith("read:") and isinstance(value, dict) and value.get("source"):
            source = value["source"]
            count = source.get("download_bytes")
            if type(count) is not int or count < 0:
                raise StageError("BUDGET_EXHAUSTED", "旧源码检查点缺少原始读取字节计量，不能按脱敏后长度推算剩余额度")
            downloads.setdefault(source["source_id"], count)
    return sum(downloads.values())


def _impact_input(context, manifest):
    baseline = context.get("baseline") or {}
    modules = (baseline.get("snapshot") or {}).get("modules") or []
    if not modules or any(not m.get("dependency_scope_complete") for m in modules):
        return None
    value = {
        "changes": manifest["diff"]["changes"],
        "known_modules": [{"module_key": m["key"], "paths": m["paths"], "dependency_paths": m["dependencies"]} for m in modules],
    }
    budget = int((context.get("budget") or {}).get("input_chars") or 40000)
    return value if len(_json(value)) < budget // 2 else None


def _effective_manifest(artifacts, language):
    manifest = artifacts["manifest"]
    impact = artifacts.get("impact")
    if not impact:
        return manifest
    diff = dict(manifest["diff"])
    if impact.get("unknown_dependencies"):
        diff.update(requires_full=True, reason=report_message("changes.unknown_impact", language))
    return {**manifest, "diff": diff, "impact": impact}


def _reusable_module(context, manifest, module):
    if not _reuse_allowed(context, manifest):
        return None
    baseline = context.get("baseline") or {}
    modules = (baseline.get("snapshot") or {}).get("modules") or [
        v for k, v in _baseline_artifacts(context).items() if k.startswith("module:")
    ]
    original = next((m for m in modules if m.get("key") == module.get("key") and m.get("paths") == module.get("paths")), None)
    if not original or not _matches_provenance(context, original.get("provenance")) or original.get("coverage_status") != "COMPLETE":
        return None
    if any(not m.get("dependency_scope_complete") for m in modules):
        return None
    old_manifest = (baseline.get("snapshot") or {}).get("manifest") or _baseline_artifacts(context).get("manifest") or {}
    before = {e["path"]: e for e in old_manifest.get("entries", [])}
    after = {e["path"]: e for e in manifest["entries"]}
    changed = manifest["diff"]["changes"]
    impacted = set(manifest.get("impact", {}).get("affected_paths", []))
    shared = re.compile(
        r"(^|/)(?:[^/]*(?:schema|interface|config)|(?:package|requirements|pyproject|cargo|go\.mod|pnpm|yarn|uv\.lock|poetry\.lock)[^/]*|main\.[^/]+|types\.[^/]+)$",
        re.I,
    )
    if any(shared.search(c["path"]) or shared.search(c.get("previous_path", "")) for c in changed):
        return None
    if any(c["status"] in ("added", "deleted", "renamed") for c in changed):
        return None
    owners = {p: m for m in modules for p in m["paths"]}
    todo, checked = [original], set()
    while todo:
        current = todo.pop()
        if current["key"] in checked:
            continue
        checked.add(current["key"])
        for path in set(current["paths"]) | set(current.get("dependencies", [])):
            if path in impacted:
                return None
            if path not in before or path not in after or not before[path].get("blob_oid"):
                return None
            if any(before[path].get(k) != after[path].get(k) for k in ("blob_oid", "type", "mode")):
                return None
            if path in owners and owners[path]["key"] != current["key"]:
                todo.append(owners[path])
    legacy = "generation_language" not in original["provenance"]
    if original.get("fingerprint") != _pkg()._module_fingerprint(context, manifest, module, original.get("dependencies", []), legacy=legacy):
        return None
    return original


def _reuse_allowed(context, manifest):
    baseline = context.get("baseline") or {}
    stored = (baseline.get("snapshot") or {}).get("provenance") or {}
    language = saved_language(baseline.get("generation_language", stored.get("generation_language")))
    return (
        language == saved_language(context.get("generation_language"))
        and context.get("mode") == "incremental"
        and manifest.get("complete")
        and manifest.get("diff", {}).get("complete")
        and not manifest["diff"].get("requires_full")
    )


def _reusable_plan(context, manifest, paths):
    if not _reuse_allowed(context, manifest):
        return None
    return next(
        (
            v
            for k, v in _baseline_artifacts(context).items()
            if k.startswith("plan:") and v.get("paths") == paths and _matches_provenance(context, v.get("provenance"))
        ),
        None,
    )
