"""Structured LLM semantic 3-color audit engine for Post-Interview Debrief (`interview_debrief`)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm.adapter.types import prompt_messages
from app.ai.llm.workspace_resolver import (
    build_generation_provenance,
    extract_usage_total_tokens,
    resolve_workspace_llm_adapter,
)
from app.models import MemoryItem, ProjectCard

_METRIC_RE = re.compile(
    r"(?:\d+(?:\.\d+)?%|\d+\s*ms|\d+[kKmMbB]|RRF|Cross-Encoder|Small-to-Big|P99|P95|QPS|TPS|Recall|TCC|WSS|KV)",
    re.I,
)
_HARD_BLINDSPOT_HINTS = ("卡住了", "卡壳", "答不上", "不知道", "不太清楚", "答错了", "完全没答")
_SOFT_BLINDSPOT_HINTS = ("不清楚", "忘了", "记不清", "不确定")

_STATUS_BY_COLOR: dict[str, str] = {
    "green": "solid",
    "yellow": "missed_flex",
    "red": "blindspot_or_risk",
}


class _DebriefItemAuditDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    qa_id: str = Field(min_length=1, max_length=64)
    color: Literal["green", "yellow", "red"]
    reason: str = Field(min_length=4, max_length=1600)
    cited_refs: list[str] = Field(default_factory=list, max_length=16)
    script_90s: str = Field(default="", max_length=3200)


class _DebriefAuditEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[_DebriefItemAuditDraft] = Field(min_length=1, max_length=30)


def collect_evidence_snippets(cards: Sequence[ProjectCard], memories: Sequence[MemoryItem]) -> list[dict[str, Any]]:
    """Collect uniquely addressable grounded snippets from `ProjectCard` and `MemoryItem` rows."""
    snippets: list[dict[str, Any]] = []
    for c in cards:
        raw_parts: list[str] = []
        if c.summary:
            raw_parts.append(str(c.summary))
        if isinstance(c.card_json, dict):
            raw_parts.extend(str(x) for x in (c.card_json.get("highlights") or ()))
            raw_parts.extend(str(x) for x in (c.card_json.get("tradeoffs") or ()))
            for mod in c.card_json.get("modules") or ():
                if isinstance(mod, Mapping):
                    raw_parts.append(f"模块 {mod.get('name', '')}: {mod.get('purpose', '')}")
            for dec in c.card_json.get("decisions") or ():
                if isinstance(dec, Mapping):
                    raw_parts.append(
                        f"{dec.get('title', '')}: {dec.get('rationale', '')} (取舍: {dec.get('tradeoff', '')})"
                    )
            for wp in c.card_json.get("weak_points") or ():
                if isinstance(wp, Mapping) and wp.get("claim"):
                    raw_parts.append(f"已知局限: {wp['claim']}")
        for idx, p in enumerate(raw_parts, start=1):
            txt = p.strip()
            if not txt:
                continue
            ref = f"project_card:{c.card_id}" if idx == 1 else f"project_card:{c.card_id}#{idx}"
            snippets.append(
                {
                    "kind": "project_card",
                    "id": c.id,
                    "ref": ref,
                    "base_ref": f"project_card:{c.card_id}",
                    "title": c.repo_name or c.card_id,
                    "excerpt": txt,
                    "keywords": [m.group(0) for m in _METRIC_RE.finditer(txt)]
                    + ([c.repo_name] if c.repo_name else []),
                }
            )
    for m in memories:
        txt = (m.content or "").strip()
        if txt:
            snippets.append(
                {
                    "kind": "memory",
                    "id": m.id,
                    "ref": f"memory:{m.id}",
                    "base_ref": f"memory:{m.id}",
                    "title": m.mtype or "ProjectMemory",
                    "excerpt": txt,
                    "keywords": [mt.group(0) for mt in _METRIC_RE.finditer(txt)],
                }
            )
    return snippets


def _score_evidence_relevance(question: str, answer: str, snippets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    combined_q = f"{question} {answer}".lower()
    matched: list[dict[str, Any]] = []
    seen_refs: set[str] = set()
    q_tokens = re.findall(r"[A-Za-z0-9_-]{3,}|[\u4e00-\u9fff]{2,}", question)
    for sn in snippets:
        if sn["ref"] in seen_refs:
            continue
        title_hit = str(sn["title"]).lower() in combined_q
        tok_hit = any(len(tok) >= 2 and tok.lower() in sn["excerpt"].lower() for tok in q_tokens)
        if title_hit or tok_hit:
            seen_refs.add(sn["ref"])
            matched.append(sn)
    return matched or snippets[:2]


def _format_link(sn: Mapping[str, Any], *, max_chars: int = 140) -> dict[str, Any]:
    return {
        "kind": sn["kind"],
        "id": sn["id"],
        "ref": sn["ref"],
        "title": sn["title"],
        "excerpt": str(sn["excerpt"])[:max_chars],
    }


def _degraded_audit_items(qa_items: list[dict[str, Any]], snippets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    audit_items: list[dict[str, Any]] = []
    for qa in qa_items:
        q_txt, a_txt = str(qa.get("question") or ""), str(qa.get("answer") or "")
        rel = _score_evidence_relevance(q_txt, a_txt, snippets)
        omitted = [
            sn for sn in rel if sn["keywords"] and not all(kw.lower() in a_txt.lower() for kw in sn["keywords"])
        ]
        if any(h in a_txt for h in _HARD_BLINDSPOT_HINTS) or len(a_txt.strip()) < 12:
            color = "red"
            reason = "离线规则检测：作答在核心追问或边界机制处出现卡壳或内容过短。"
            ev_links = [_format_link(s, max_chars=120) for s in rel[:2]]
            anchor_txt = rel[0]["excerpt"][:80] if rel else q_txt[:40]
            script = f"[离线降级重构] 针对「{q_txt[:40]}」，建议结合项目事实（{anchor_txt}）补充机制原理与兜底方案。"
        elif omitted:
            color = "yellow"
            missed_kws = [kw for s in omitted for kw in s["keywords"]][:4]
            reason = f"离线规则检测：项目证据中已有实测事实（{', '.join(missed_kws) or omitted[0]['excerpt'][:40]}），回答未充分展开。"
            ev_links = [_format_link(s, max_chars=140) for s in omitted[:3]]
            script = f"[离线降级重构] 在 {omitted[0]['title']} 中，{omitted[0]['excerpt']}，并明确了对应延迟与复杂度边界。"
        elif any(h in a_txt for h in _SOFT_BLINDSPOT_HINTS):
            color = "red"
            reason = "离线规则检测：回答存在不确定表述，需补充确定性工程机制与实测口径。"
            ev_links = [_format_link(s, max_chars=120) for s in rel[:2]]
            script = f"[离线降级重构] 针对「{q_txt[:40]}」，需给出明确实现路径与可验证指标。"
        else:
            color = "green"
            reason = "离线规则检测：已覆盖相关机制与项目核心证据。"
            ev_links = [_format_link(s, max_chars=120) for s in rel[:1]]
            script = ""
        audit_items.append(
            {
                "id": qa["id"],
                "color": color,
                "status": _STATUS_BY_COLOR[color],
                "question": q_txt,
                "answer": a_txt,
                "reason": reason,
                "evidence_links": ev_links,
                "script_90s": script,
                "feedback": None,
            }
        )
    return audit_items


async def execute_debrief_audit(
    session: AsyncSession,
    workspace_id: int,
    *,
    qa_items: list[dict[str, Any]],
    snippets: list[dict[str, Any]],
    company: str = "",
    role: str = "",
    llm_adapter: Any = None,
    llm_config: Mapping[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run structured LLM 3-color semantic debrief audit with strict snippet-ref grounding."""
    resolved_llm = await resolve_workspace_llm_adapter(
        session, workspace_id, llm_adapter=llm_adapter, llm_config=llm_config
    )
    if not qa_items:
        prov = (
            build_generation_provenance(active=True, tokens_used=1, model_id=resolved_llm.model_id)
            if resolved_llm.active
            else build_generation_provenance(active=False, degraded_reason=resolved_llm.degraded_reason)
        )
        return [], prov

    if not resolved_llm.active or resolved_llm.adapter is None:
        prov = build_generation_provenance(
            active=False, degraded_reason=resolved_llm.degraded_reason or "NO_ACTIVE_LLM_CREDENTIALS"
        )
        return _degraded_audit_items(qa_items, snippets), prov

    snippet_by_ref: dict[str, dict[str, Any]] = {}
    base_ref_fallback: dict[str, dict[str, Any]] = {}
    for sn in snippets:
        snippet_by_ref[sn["ref"]] = sn
        base_ref_fallback.setdefault(sn["base_ref"], sn)

    prompt_payload = {
        "company": company,
        "role": role,
        "qa_turns": [
            {"qa_id": str(qa["id"]), "question": str(qa.get("question") or ""), "candidate_answer": str(qa.get("answer") or "")}
            for qa in qa_items[:20]
        ],
        "grounded_workspace_evidence": [
            {"ref": sn["ref"], "kind": sn["kind"], "title": sn["title"], "fact": sn["excerpt"][:280]}
            for sn in snippets[:36]
        ],
    }
    sys_prompt = (
        "你是严苛的技术面试复盘审计官。请将候选人在真实面试中的每轮问答（qa_turns）与工作区已核实的真实项目证据（grounded_workspace_evidence）做深度语义比对，输出三色审计结果：\n"
        "- green（solid）：候选人已清晰、准确讲出了核心机制、量化证据与边界取舍。\n"
        "- yellow（missed_flex）：工作区 grounded_workspace_evidence 中明明拥有强力实证/关键机制/实测指标（例如特定架构组件、算法、延迟/召回/吞吐数据），但候选人当场漏讲、轻描淡写或没亮出底牌！\n"
        "- red（blindspot_or_risk）：候选人当场卡壳、表示不清楚、概念答错，或暴露出缺乏防线的技术盲区。\n"
        "铁律：\n"
        "1. 必须输出与 qa_turns 一一对应的 qa_id 审计项。\n"
        "2. cited_refs 只能精确填写 grounded_workspace_evidence 中真实存在的 ref 字符串，严禁伪造不存在的 ref！\n"
        "3. 对所有 yellow 与 red 项，必须撰写一段自然口语化、第一人称、可直接脱稿背诵的 90 秒重构回答（script_90s，不少于 50 字），把该项目独有的真实模块、机制、数字与边界条件自然融入回答，严禁写“90秒补强话术：先给定义…”这类空洞套话！严禁编造证据之外的虚假数字！\n"
        "4. 只输出严格符合 Schema 的 JSON 对象。"
    )
    res = await resolved_llm.adapter.complete_structured(
        prompt_messages(sys_prompt, json.dumps(prompt_payload, ensure_ascii=False, indent=2)),
        _DebriefAuditEnvelope,
        repair_shots=1,
        max_tokens=4096,
        span_name="project:debrief_audit",
        session=session,
    )
    if not res.ok or res.parsed is None:
        prov = build_generation_provenance(
            active=False,
            model_id=resolved_llm.model_id,
            degraded_reason="LLM_UPSTREAM_UNAVAILABLE",
        )
        return _degraded_audit_items(qa_items, snippets), prov

    draft_by_id = {d.qa_id: d for d in res.parsed.items}
    ordered_drafts = list(res.parsed.items)
    audit_items: list[dict[str, Any]] = []
    for idx, qa in enumerate(qa_items):
        qid = str(qa["id"])
        q_txt, a_txt = str(qa.get("question") or ""), str(qa.get("answer") or "")
        draft = draft_by_id.get(qid) or (ordered_drafts[idx] if idx < len(ordered_drafts) else None)
        rel = _score_evidence_relevance(q_txt, a_txt, snippets)

        if draft is None:
            fb_item = _degraded_audit_items([qa], snippets)[0]
            audit_items.append(fb_item)
            continue

        matched_snippets: list[dict[str, Any]] = []
        seen_r: set[str] = set()
        for raw_ref in draft.cited_refs:
            clean_ref = str(raw_ref).strip()
            hit = snippet_by_ref.get(clean_ref) or base_ref_fallback.get(clean_ref)
            if hit is not None and hit["ref"] not in seen_r:
                seen_r.add(hit["ref"])
                matched_snippets.append(hit)
        if not matched_snippets and rel:
            matched_snippets = rel[:2]

        color = draft.color
        script = draft.script_90s.strip()
        if color in ("yellow", "red") and len(script) < 20:
            anchor = matched_snippets[0]["excerpt"][:120] if matched_snippets else q_txt[:60]
            script = f"针对这个问题，在我的实际工程实现中，核心抓手是：{anchor}；同时在边界场景下明确了降级与观测兜底。"

        audit_items.append(
            {
                "id": qid,
                "color": color,
                "status": _STATUS_BY_COLOR[color],
                "question": q_txt,
                "answer": a_txt,
                "reason": draft.reason.strip(),
                "evidence_links": [_format_link(s, max_chars=140) for s in matched_snippets[:3]],
                "script_90s": script,
                "feedback": None,
            }
        )

    tokens = extract_usage_total_tokens(res.usage, fallback_if_ok=1)
    prov = build_generation_provenance(active=True, tokens_used=tokens, model_id=resolved_llm.model_id)
    return audit_items, prov


__all__ = [
    "collect_evidence_snippets",
    "execute_debrief_audit",
]
