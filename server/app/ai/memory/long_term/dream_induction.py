"""Pure `ai` layer structured-LLM induction & morning synthesis helpers for Nightly Memory Dreaming.

Obeys 4-layer DAG (`platform -> ai -> domains -> api/entrypoints`) with ZERO `app.domains`/`app.api` imports.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm.adapter.types import prompt_messages
from app.ai.llm.billing import BillingScope
from app.ai.llm.workspace_resolver import extract_usage_total_tokens
from app.ai.memory.long_term.nli_resolver import normalize_memory_text
from app.models import MemoryItem, ProjectCard, StudyMessage, StudySession, Workspace
from app.platform.workspace.authored_store import get_authored_store

AGENT_MD_PATH = "agent.md"
AGENT_MD_INTERNAL_HEADER = "## 对内讲解风格"
AGENT_MD_EXTERNAL_HEADER = "## 对外考场标尺"
AGENT_MD_MAX_ENTRIES_PER_SECTION = 8
AGENT_MD_MAX_CHARS = 600

_FRICTION_RE = re.compile(
    r"(?:没听懂|没看懂|太抽象|听不懂|说人话|先给结论|先说结论|给个?类比|举例说明|详细点|精简点|don't understand|too abstract|use an analogy)",
    re.I,
)


class _AgentMdRuleSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    induced_style_rule: str = Field(min_length=6, max_length=88)
    core_style_shift: bool = True
    rationale: str = Field(default="", max_length=180)


class _DreamRetestDraftSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=4, max_length=120)
    target_skill: str = Field(min_length=2, max_length=80)
    question_stem: str = Field(min_length=12, max_length=320)
    rubric_hint: str = Field(min_length=8, max_length=220)
    evidence_ref: str = Field(default="", max_length=96)


class _DreamPodcastDraftSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=4, max_length=120)
    topic: str = Field(min_length=4, max_length=120)
    estimated_minutes: int = Field(ge=2, le=15)
    script_text: str = Field(min_length=24, max_length=1800)


class _DreamSynthesisEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dream_summary: str = Field(min_length=10, max_length=360)
    retest_drafts: list[_DreamRetestDraftSchema] = Field(min_length=1, max_length=4)
    podcast_script: _DreamPodcastDraftSchema


def parse_and_render_agent_md(raw_text: str, new_entry: str) -> str:
    internal_lines, external_lines, section = [], [], None
    for line in (raw_text or "").splitlines():
        s = line.strip()
        if s.startswith("## "):
            section = "internal" if "对内讲解风格" in s else ("external" if "对外考场标尺" in s else None)
        elif s and section == "internal":
            internal_lines.append(s[2:].strip() if s.startswith("- ") else s)
        elif s and section == "external":
            external_lines.append(line.rstrip())
    deduped, seen = [], set()
    for item in [*internal_lines, new_entry]:
        clean = re.sub(r"\s+", " ", item).strip().lstrip("- ").strip()[:90]
        if clean and (norm := normalize_memory_text(clean)) not in seen:
            seen.add(norm)
            deduped.append(clean)
    deduped = deduped[-AGENT_MD_MAX_ENTRIES_PER_SECTION:]
    ext_block = external_lines or ["- 目标：保持目标岗位与职级专业度标尺（考场表达不被降格为大白话）"]

    def _assemble(items: list[str]) -> str:
        body = "\n".join(f"- {it}" for it in items) if items else "- （暂无新增讲解偏好）"
        return f"{AGENT_MD_INTERNAL_HEADER}\n{body}\n\n{AGENT_MD_EXTERNAL_HEADER}\n" + "\n".join(ext_block) + "\n"

    rendered = _assemble(deduped)
    while len(rendered) > AGENT_MD_MAX_CHARS and len(deduped) > 1:
        deduped.pop(0)
        rendered = _assemble(deduped)
    return rendered[:AGENT_MD_MAX_CHARS]


async def induce_agent_md_default(
    session: AsyncSession,
    workspace: Workspace,
    *,
    comprehension_signals: Sequence[str] = (),
    llm_adapter: Any = None,
    llm_config: Mapping[str, Any] | None = None,
    **_kwargs: Any,
) -> dict[str, Any]:
    """Induce `agent.md` internal explanation style rule via structured LLM (or deterministic fallback when keyless)."""
    signals = [str(s).strip()[:160] for s in comprehension_signals if str(s).strip()]
    if not signals:
        rows = (
            await session.scalars(
                select(StudyMessage.content)
                .join(StudySession, StudyMessage.session_id == StudySession.id)
                .where(StudySession.workspace_id == workspace.id, StudyMessage.role == "user")
                .order_by(StudyMessage.id.desc())
                .limit(20)
            )
        ).all()
        signals = [str(c)[:160] for c in rows if _FRICTION_RE.search(str(c or ""))]
    if not signals:
        return {"updated": False, "audit_id": None, "summary": "", "tokens_used": 0, "core_style_shift": False}

    store = get_authored_store(session)
    existing = await store.get(workspace.id, AGENT_MD_PATH)
    existing_text = existing.content if existing else ""

    rule: str | None = None
    tokens_used = 0
    core_shift = True
    if llm_adapter is not None and bool(getattr(llm_adapter, "active", True)):
        sys_prompt = (
            "你是费曼伴学偏好归纳器。根据用户在学习对话中的真实理解阻力反馈（friction_signals）以及现行 agent.md，"
            "提炼一条简洁、可执行、不超过 60 字的「对内讲解风格」准则（严禁降低对外考场标尺）。只输出严格符合 Schema 的 JSON。"
        )
        u_payload = {"existing_agent_md": existing_text[:500], "friction_signals": signals[:6]}
        try:
            res = await llm_adapter.complete_structured(
                prompt_messages(sys_prompt, json.dumps(u_payload, ensure_ascii=False)),
                _AgentMdRuleSchema,
                cfg=dict(llm_config) if isinstance(llm_config, Mapping) and llm_config.get("api_key") else None,
                repair_shots=1,
                max_tokens=2048,
                billing_scope=BillingScope(workspace.id, "dreaming:induce_agent_md"),
                span_name="dreaming:induce_agent_md",
                session=session,
            )
            if getattr(res, "ok", False) and getattr(res, "parsed", None) is not None:
                rule = res.parsed.induced_style_rule.strip()
                core_shift = bool(res.parsed.core_style_shift)
                tokens_used = extract_usage_total_tokens(getattr(res, "usage", None), fallback_if_ok=1)
        except Exception as exc:
            if type(exc).__name__ == "_DreamBudgetExceeded":
                raise

    if not rule:
        rule = (
            "先给一句顶层结论，再用类比与具体案例展开"
            if any("结论" in s for s in signals)
            else "先用通俗生活类比讲清直觉，再给具体数据样例与源码模块"
        )

    new_content = parse_and_render_agent_md(existing_text, rule)
    if existing is not None and existing.content.strip() == new_content.strip():
        return {"updated": False, "audit_id": None, "summary": "", "tokens_used": tokens_used, "core_style_shift": False}

    from app.ai.harness.tools.generic.errors import write_config_audit_log
    from app.ai.harness.tools.registry import AgentToolContext

    saved = await store.put(workspace.id, AGENT_MD_PATH, new_content)
    ctx = AgentToolContext(workspace_id=workspace.id, account_id=workspace.owner_account_id)
    snap = {
        "op": "update",
        "file_path": AGENT_MD_PATH,
        "existed": existing is not None,
        **({"content": existing.content} if existing is not None else {}),
    }
    audit = await write_config_audit_log(
        session,
        ctx=ctx,
        domain="profile_doc",
        action="profile_doc.update",
        summary=f"Dreaming 夜间归纳对内讲解偏好：{rule}",
        risk_tier="T1",
        target_ref=f"profile_doc:{AGENT_MD_PATH}",
        before={"_undo_kind": "resource_op", "_resource_kind": "profile_doc", "_undo_op": "update", "op": "update", "before": snap},
        after={"file_path": AGENT_MD_PATH, "version": saved.version, "content_sha256": saved.content_sha256},
        undo_supported=True,
    )
    return {
        "updated": True,
        "audit_id": audit.id,
        "summary": f"新增对内讲解偏好：{rule}",
        "tokens_used": tokens_used,
        "core_style_shift": core_shift,
    }


def build_degraded_dream_drafts(
    weak_spots: Sequence[Mapping[str, Any]],
    date_shanghai: str,
    *,
    target_role: str = "",
    fallback_refs: Sequence[str] = (),
) -> dict[str, Any]:
    default_ref = fallback_refs[0] if fallback_refs else "dreaming_default"
    role_label = target_role or "core"
    retests = [
        {
            "title": f"明日复测：{s['title']}"[:120],
            "target_skill": str(s.get("skill_name") or s.get("skill_id") or role_label),
            "question_stem": f"[离线降级] 请结合你的真实项目，讲清楚「{s['title']}」的核心权衡与失效边界。",
            "rubric_hint": str(s.get("detail") or "")[:180],
            "evidence_ref": str(s.get("evidence_ref") or default_ref),
        }
        for s in list(weak_spots)[:3]
    ] or [
        {
            "title": "明日复测：核心项目架构归因",
            "target_skill": role_label,
            "question_stem": "[离线降级] 请用 90 秒讲清你核心项目的个人技术决策与量化收益。",
            "rubric_hint": "先给结论，再给基线→优化后对比与代价。",
            "evidence_ref": default_ref,
        }
    ]
    topics = "、".join(str(s["title"]) for s in list(weak_spots)[:2]) or "核心项目复盘与高频表达习惯"
    return {
        "dream_summary": f"[离线降级] 已完成 {date_shanghai} 记忆去重与薄弱项梳理。",
        "retest_drafts": retests,
        "podcast_script": {
            "title": f"{date_shanghai} 晨间复盘播客",
            "topic": topics[:120],
            "estimated_minutes": 5,
            "script_text": f"[离线降级] 早上好，昨晚整理了你在「{topics[:80]}」的薄弱证据，今天先用一道 90 秒复测热身。",
        },
        "tokens_used": 0,
        "used_llm": False,
    }


async def synthesize_dream_drafts_default(
    session: AsyncSession,
    workspace: Workspace,
    *,
    weak_spots: Sequence[Mapping[str, Any]] = (),
    date_shanghai: str = "",
    skill_names: Mapping[int, str] | None = None,
    llm_adapter: Any = None,
    llm_config: Mapping[str, Any] | None = None,
    **_kwargs: Any,
) -> dict[str, Any]:
    """Synthesize project-grounded morning retest questions & commute podcast draft via structured LLM."""
    cards = list(
        (await session.scalars(select(ProjectCard).where(ProjectCard.workspace_id == workspace.id).order_by(ProjectCard.id.desc()).limit(4))).all()
    )
    memories = list(
        (
            await session.scalars(
                select(MemoryItem)
                .where(MemoryItem.workspace_id == workspace.id, MemoryItem.status == MemoryItem.STATUS_ACTIVE)
                .order_by(MemoryItem.id.desc())
                .limit(16)
            )
        ).all()
    )
    allowed_refs: list[str] = []
    project_facts: list[dict[str, str]] = []
    for c in cards:
        ref = f"ProjectCard:{c.card_id}"
        allowed_refs.append(ref)
        cjson = c.card_json if isinstance(c.card_json, dict) else {}
        mods = ", ".join(str(m.get("name") or "") for m in (cjson.get("modules") or ()) if isinstance(m, Mapping))
        decs = "; ".join(str(d.get("title") or "") for d in (cjson.get("decisions") or ()) if isinstance(d, Mapping))
        project_facts.append(
            {"ref": ref, "repo": str(c.repo_name or c.card_id), "summary": f"{c.summary or ''} | 模块: {mods} | 决策: {decs}"[:360]}
        )
    for m in memories:
        txt = str(m.content or "").strip()
        if txt:
            ref = f"Memory:{m.id}"
            allowed_refs.append(ref)
            project_facts.append({"ref": ref, "repo": str(m.mtype or "Memory"), "summary": txt[:220]})

    enriched_spots: list[dict[str, Any]] = []
    for s in list(weak_spots)[:4]:
        sid = s.get("skill_id")
        sname = (skill_names or {}).get(int(sid)) if sid is not None and int(sid) in (skill_names or {}) else None
        eref = str(s.get("evidence_ref") or "").strip()
        if eref:
            allowed_refs.append(eref)
        enriched_spots.append({**dict(s), "skill_name": sname or str(sid or workspace.target_role or "core")})

    unique_refs = list(dict.fromkeys(allowed_refs))
    valid_ref_set = set(unique_refs)
    day_label = date_shanghai or "今日"

    if llm_adapter is None or not bool(getattr(llm_adapter, "active", True)):
        return build_degraded_dream_drafts(
            enriched_spots, day_label, target_role=workspace.target_role or "", fallback_refs=unique_refs
        )

    sys_prompt = (
        "你是夜间记忆睡眠整合（Nightly Dreaming）引擎。请基于工作区真实项目架构实证（project_facts）与近期薄弱点（weak_spots），"
        "生成：1) dream_summary 夜间整合洞察；2) 1~3 道高度针对候选人具体项目机制与薄弱点的明日 90 秒复测题（retest_drafts）；"
        "3) 一篇自然口语化、结合该项目真实组件与边界陷阱的晨间通勤播客口播稿（podcast_script）。\n"
        "铁律：严禁套用泛化空洞模板；evidence_ref 只能精确填写 allowed_evidence_refs 中的真实字符串！只输出符合 Schema 的 JSON。"
    )
    u_payload = {
        "target_role": workspace.target_role or "AI Engineer",
        "date_shanghai": day_label,
        "allowed_evidence_refs": unique_refs[:24],
        "project_facts": project_facts[:16],
        "weak_spots": [
            {"title": s["title"], "detail": s["detail"], "skill": s["skill_name"], "evidence_ref": s.get("evidence_ref") or ""}
            for s in enriched_spots
        ],
    }
    try:
        res = await llm_adapter.complete_structured(
            prompt_messages(sys_prompt, json.dumps(u_payload, ensure_ascii=False, indent=2)),
            _DreamSynthesisEnvelope,
            cfg=dict(llm_config) if isinstance(llm_config, Mapping) and llm_config.get("api_key") else None,
            repair_shots=1,
            max_tokens=3072,
            billing_scope=BillingScope(workspace.id, "dreaming:morning_synthesis"),
            span_name="dreaming:morning_synthesis",
            session=session,
        )
    except Exception as exc:
        if type(exc).__name__ == "_DreamBudgetExceeded":
            raise
        res = None

    if res is None or not getattr(res, "ok", False) or getattr(res, "parsed", None) is None:
        return build_degraded_dream_drafts(
            enriched_spots, day_label, target_role=workspace.target_role or "", fallback_refs=unique_refs
        )

    parsed: _DreamSynthesisEnvelope = res.parsed
    tokens = extract_usage_total_tokens(getattr(res, "usage", None), fallback_if_ok=1)
    default_valid_ref = unique_refs[0] if unique_refs else "dreaming_default"
    retests_out: list[dict[str, Any]] = []
    for d in parsed.retest_drafts[:3]:
        clean_ref = d.evidence_ref.strip()
        grounded_ref = clean_ref if clean_ref in valid_ref_set else default_valid_ref
        retests_out.append(
            {
                "title": d.title.strip(),
                "target_skill": d.target_skill.strip(),
                "question_stem": d.question_stem.strip(),
                "rubric_hint": d.rubric_hint.strip(),
                "evidence_ref": grounded_ref,
            }
        )
    return {
        "dream_summary": parsed.dream_summary.strip(),
        "retest_drafts": retests_out,
        "podcast_script": parsed.podcast_script.model_dump(),
        "tokens_used": tokens,
        "used_llm": True,
    }


__all__ = [
    "AGENT_MD_EXTERNAL_HEADER",
    "AGENT_MD_INTERNAL_HEADER",
    "AGENT_MD_MAX_CHARS",
    "AGENT_MD_MAX_ENTRIES_PER_SECTION",
    "AGENT_MD_PATH",
    "build_degraded_dream_drafts",
    "induce_agent_md_default",
    "parse_and_render_agent_md",
    "synthesize_dream_drafts_default",
]
