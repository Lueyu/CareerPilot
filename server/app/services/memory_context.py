"""Unified Bidirectional Memory Governance, Budgeted Context & Conflict Evolution (C5).

Bridges confirmed workspace memories (`CareerGoal`, `Preference`, `LearningPreference`,
`LearningObservation`, `KnowledgeGapSignal`, `ProjectDecision`, `ProjectUnderstanding`,
`ProjectIssue`, `Feedback`, and scoped `BankReviewFeedback`) into `study_chat` and
Agent read tools while preserving strict provenance & eligibility boundaries:
- Unconfirmed (`CANDIDATE` / `PENDING_REVIEW`), stale (`NEEDS_REVIEW`), superseded,
  dismissed, and `TaskCompletion` items NEVER enter personalized coaching context.
- Post-turn lightweight extraction captures high-signal user statements as `CANDIDATE`
  items and links conflicting `ACTIVE` memories via `supersedes_id` for one-click
  atomic replacement upon user confirmation.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MemoryItem, Skill
from app.services.bank_review_memory import BANK_REVIEW_FEEDBACK_TYPE, load_review_feedback
from app.services.learning_memory import LEARNING_TYPES
from app.services.project_candidates import eligible
from app.services.project_memory import PROJECT_TYPES, memory_fact
from app.services.study_chat_context import excerpt
from app.services.token_counter import DEFAULT_TOKEN_COUNTER
from app.services.tracing import emit_event

CHAT_MEMORY_TYPES: tuple[str, ...] = (
    "CareerGoal",
    "Preference",
    "LearningPreference",
    "LearningObservation",
    "KnowledgeGapSignal",
    "ProjectDecision",
    "ProjectUnderstanding",
    "ProjectIssue",
    "Feedback",
)

SINGLETON_SLOTS: frozenset[str] = frozenset(
    {
        "career_target_role",
        "career_salary",
        "pref_explanation_style",
        "pref_language",
        "pref_tech_stack",
        "proj_responsibility",
        "proj_database",
        "proj_queue",
        "proj_llm_gateway",
        "proj_rag",
    }
)

_QUESTION_FORM_RE = re.compile(
    r"(?:[?？]\s*$|^(?:请问|帮我(?:讲|解释|分析|看看|列出)|什么是|为什么|为何|怎么|如何|有哪些|有什么|"
    r"what\s+is|how\s+(?:do|does|to)|why\s+(?:do|does|is)|can\s+you\s+explain)\b)",
    re.I,
)

_CORRECTION_CUE_RE = re.compile(
    r"(?:更正|纠正|其实|改成|改为|换成|调整为|不再|不是.{1,24}而是|现在目标|最新目标|"
    r"instead\s+of|switched\s+to|no\s+longer|correction\b|actually\b)",
    re.I,
)

_SELF_SIGNAL_RE = re.compile(
    r"(?:我(?:现在|目前|当前|一直|其实|想|希望|计划|准备|正在|主要|平时|喜欢|偏好|习惯|不想|希望你|"
    r"不太?(?:会|懂|熟)|没(?:学|用|接触)过|负责|主导|独立)|"
    r"我的(?:目标|求职|岗位|方向|城市|薪资|偏好|习惯|薄弱|短板|职责|分工|项目)|"
    r"更正一下|纠正一下|记住我|补充一下我的|我们项目(?:选了|用了|决定|采用|改成)|面试官(?:反馈|建议我|说我)|"
    r"\b(?:my\s+(?:target\s+role|goal|preference|responsibility|weakness)|"
    r"i\s+(?:prefer|am\s+targeting|am\s+aiming\s+for|work\s+on|am\s+responsible\s+for)|correction:))",
    re.I,
)

_CHAT_TURN_RULES: tuple[tuple[str, float, re.Pattern[str]], ...] = (
    (
        "CareerGoal",
        0.88,
        re.compile(
            r"(?:我的?(?:求职)?目标(?:岗位|方向|城市|公司)?|(?:想|希望|准备|计划|正在)(?:冲刺|应聘|求职|面|转岗|去|成为)|"
            r"目标(?:岗位|职位|方向|公司|薪资|总包)|"
            r"\b(?:my\s+(?:target\s+role|career\s+goal)|aiming\s+for|targeting\s+role)\b)",
            re.I,
        ),
    ),
    (
        "ProjectDecision",
        0.86,
        re.compile(
            r"(?:(?:项目里?|在项目中|这块)?我(?:主要)?(?:负责|主导|维护)|我的职责是|不是我(?:写的|负责)|"
            r"我们(?:项目)?(?:选了|用了|决定|采用|换成)|架构上(?:我们)?(?:选择|决定|改成)|"
            r"\b(?:my\s+responsibility|i\s+own(?:ed)?|we\s+chose|our\s+architecture\s+uses)\b)",
            re.I,
        ),
    ),
    (
        "Preference",
        0.84,
        re.compile(
            r"(?:我(?:比较)?(?:喜欢|偏好|习惯|希望你|不想让你)|回答时请|讲解时(?:请|最好)|别给我.*八股|"
            r"\b(?:i\s+prefer|please\s+always\s+explain)\b)",
            re.I,
        ),
    ),
    (
        "KnowledgeGapSignal",
        0.80,
        re.compile(
            r"(?:我对.{1,24}(?:不太?(?:懂|熟|会)|很薄弱|总是搞混|没用过)|我的薄弱(?:点|项|环节)是|"
            r"\b(?:my\s+weak(?:ness|\s+spot)\s+is|i\s+struggle\s+with)\b)",
            re.I,
        ),
    ),
    (
        "Feedback",
        0.82,
        re.compile(
            r"(?:面试官(?:反馈|评价|指出|建议我|说我)|一面的?反馈是|二面的?反馈是|"
            r"\binterviewer\s+feedback\b)",
            re.I,
        ),
    ),
)

_IMPORTANCE_BY_TYPE: dict[str, float] = {
    "CareerGoal": 1.0,
    "ProjectDecision": 0.92,
    "Preference": 0.88,
    "LearningPreference": 0.88,
    "LearningObservation": 0.85,
    "KnowledgeGapSignal": 0.84,
    "ProjectUnderstanding": 0.80,
    "ProjectIssue": 0.82,
    "Feedback": 0.78,
}

# Optional Wave 3-B (A6) pluggable ranker: (rows, query) -> ordered list[(MemoryItem, float)]
MemoryRanker = Callable[[Sequence[MemoryItem], str], list[tuple[MemoryItem, float]]]
_CUSTOM_MEMORY_RANKER: MemoryRanker | None = None


def register_memory_ranker(ranker: MemoryRanker | None) -> None:
    """Allow A6 hybrid/time-decay memory ranker to plug into C5 memory retrieval."""
    global _CUSTOM_MEMORY_RANKER
    _CUSTOM_MEMORY_RANKER = ranker


def _normalize_text(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", (text or "").casefold())


def _significant_tokens(text: str) -> set[str]:
    latin = {m.group(0).casefold() for m in re.finditer(r"[a-zA-Z][a-zA-Z0-9_+-]{1,}", text or "")}
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,}", text or "")
    grams: set[str] = set()
    stop = {"我的", "我们", "现在", "目前", "已经", "改成", "改为", "更正", "一下", "其实", "希望", "喜欢", "偏好", "目标", "岗位"}
    for run in cjk_runs:
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in stop:
                grams.add(bg)
    return latin | grams


def infer_memory_slot(mtype: str, content: str) -> str:
    """Map `(mtype, content)` to a deterministic semantic conflict slot."""
    text = (content or "").strip()
    if mtype == "CareerGoal":
        if re.search(r"(?:薪资|年包|总包|月薪|\b\d{2,3}\s*[wkWK]\b)", text) and not re.search(
            r"(?:岗位|职位|工程师|研发|架构|方向|城市|上海|北京|深圳|杭州|广州|Agent|后端|前端|算法)",
            text,
            re.I,
        ):
            return "career_salary"
        return "career_target_role"

    if mtype in ("Preference", "LearningPreference"):
        if re.search(r"(?:中文|英文|双语|english|chinese)", text, re.I):
            return "pref_language"
        if re.search(r"(?:喜欢用|偏好.*语言|习惯用|python|typescript|golang|\bgo\b|rust|java\b)", text, re.I):
            return "pref_tech_stack"
        if re.search(r"(?:白话|比喻|通俗|简洁|详细|结论|源码|代码|图解|公式|追问|风格)", text, re.I):
            return "pref_explanation_style"
        toks = sorted(_significant_tokens(text))[:3]
        return f"pref_topic:{'-'.join(toks)}" if toks else "pref_general"

    if mtype == "ProjectDecision":
        if re.search(r"(?:负责|职责|分工|主导|不是我|本人|responsibility|i\s+own)", text, re.I):
            return "proj_responsibility"
        if re.search(r"(?:数据库|postgres|mysql|redis|pgvector|mongodb|sqlite)", text, re.I):
            return "proj_database"
        if re.search(r"(?:队列|worker|outbox|kafka|rabbitmq|advisory\s*lock|租约)", text, re.I):
            return "proj_queue"
        if re.search(r"(?:网关|流式|sse|连接池|httpx|openai|deepseek|路由)", text, re.I):
            return "proj_llm_gateway"
        if re.search(r"(?:检索|切块|rag|bm25|向量|rerank|tsvector)", text, re.I):
            return "proj_rag"
        toks = sorted(_significant_tokens(text))[:3]
        return f"proj_topic:{'-'.join(toks)}" if toks else "proj_general"

    toks = sorted(_significant_tokens(text))[:3]
    prefix = mtype.casefold()
    return f"{prefix}:{'-'.join(toks)}" if toks else f"{prefix}:general"


def _compatible_conflict_types(mtype: str) -> tuple[str, ...]:
    if mtype in ("Preference", "LearningPreference"):
        return ("Preference", "LearningPreference")
    return (mtype,)


def detect_conflicting_active_memory(
    active_items: Sequence[MemoryItem],
    *,
    mtype: str,
    content: str,
    slot: str | None = None,
) -> tuple[MemoryItem | None, bool]:
    """Check `active_items` for exact duplicate or semantic slot conflict.

    Returns `(conflicting_item, is_exact_duplicate)`.
    """
    norm_new = _normalize_text(content)
    if not norm_new:
        return None, True

    resolved_slot = slot or infer_memory_slot(mtype, content)
    compatible = set(_compatible_conflict_types(mtype))
    new_tokens = _significant_tokens(content)
    has_correction_cue = bool(_CORRECTION_CUE_RE.search(content or ""))

    for existing in active_items:
        if existing.status != MemoryItem.STATUS_ACTIVE or existing.freshness != "CURRENT":
            continue
        if existing.mtype not in compatible:
            continue
        norm_old = _normalize_text(existing.content)
        if norm_old == norm_new:
            return existing, True

    for existing in active_items:
        if existing.status != MemoryItem.STATUS_ACTIVE or existing.freshness != "CURRENT":
            continue
        if existing.mtype not in compatible:
            continue
        existing_slot = (existing.meta or {}).get("slot") or infer_memory_slot(existing.mtype, existing.content)
        if resolved_slot in SINGLETON_SLOTS and existing_slot == resolved_slot:
            return existing, False

        old_tokens = _significant_tokens(existing.content)
        shared = new_tokens & old_tokens
        union = new_tokens | old_tokens
        jaccard = (len(shared) / len(union)) if union else 0.0
        if has_correction_cue and (existing_slot == resolved_slot or len(shared) >= 1 or existing.mtype == "CareerGoal"):
            return existing, False
        if jaccard >= 0.45 and len(shared) >= 2:
            return existing, False

    return None, False


def memory_provenance(row: MemoryItem) -> str:
    """Preserve strict CareerPilot source boundaries (`user_statement` vs `repository_observation` vs `learning_record`)."""
    if row.mtype in PROJECT_TYPES:
        fact = memory_fact(row)
        return "user_statement" if fact.get("user_corrected") else "repository_observation"
    if row.mtype == "LearningObservation":
        return "learning_record"
    return "user_statement"


def _default_rank_memories(rows: Sequence[MemoryItem], query: str) -> list[tuple[MemoryItem, float]]:
    if _CUSTOM_MEMORY_RANKER is not None:
        return _CUSTOM_MEMORY_RANKER(rows, query)

    q_tokens = _significant_tokens(query)
    scored: list[tuple[MemoryItem, float]] = []
    for idx, row in enumerate(rows):
        importance = _IMPORTANCE_BY_TYPE.get(row.mtype, 0.75)
        overlap = 0.0
        if q_tokens:
            m_tokens = _significant_tokens(row.content)
            if m_tokens:
                hits = len(q_tokens & m_tokens)
                overlap = min(1.0, hits / max(1, min(len(q_tokens), 4)))
        # CareerGoal & Preferences remain baseline-relevant across turns; specific facts boost on overlap
        base_rel = 0.55 if row.mtype in ("CareerGoal", "Preference", "LearningPreference") else 0.35
        recency_tiebreak = max(0.0, 0.05 - idx * 0.001)
        score = round((base_rel + 0.45 * overlap) * importance + recency_tiebreak, 6)
        scored.append((row, score))
    scored.sort(key=lambda pair: (pair[1], pair[0].id), reverse=True)
    return scored


def _format_memory_payload(row: MemoryItem, score: float) -> tuple[str, dict[str, Any], str]:
    provenance = memory_provenance(row)
    meta = row.meta or {}
    label = f"已确认记忆 · {row.mtype} ({provenance})"
    payload: dict[str, Any] = {
        "memory_id": row.id,
        "type": row.mtype,
        "content": row.content[:900],
        "provenance": provenance,
        "revision": row.revision,
        "relevance_score": round(score, 4),
    }
    if row.confirmed_at:
        payload["confirmed_at"] = row.confirmed_at.isoformat()
    if row.source_ref:
        payload["source_ref"] = row.source_ref
    if row.mtype == "LearningObservation":
        payload["boundary_note"] = "仅作教学背景参考，不等同于独立考试能力评分证据"
    if row.mtype in PROJECT_TYPES:
        payload["project_id"] = meta.get("project_id")
        payload["source_revision"] = meta.get("source_revision")
    return label, payload, provenance


async def load_eligible_active_memories(
    session: AsyncSession,
    workspace_id: int,
    *,
    mtypes: Sequence[str] | None = None,
    project_id: int | None = None,
) -> list[MemoryItem]:
    allowed_types = tuple(mtypes) if mtypes else CHAT_MEMORY_TYPES
    rows = (
        await session.scalars(
            select(MemoryItem)
            .where(
                MemoryItem.workspace_id == workspace_id,
                MemoryItem.status == MemoryItem.STATUS_ACTIVE,
                MemoryItem.freshness == "CURRENT",
                MemoryItem.mtype.in_(allowed_types),
            )
            .order_by(MemoryItem.confirmed_at.desc().nullslast(), MemoryItem.id.desc())
        )
    ).all()
    filtered: list[MemoryItem] = []
    for row in rows:
        if not eligible(row):
            continue
        if row.mtype in PROJECT_TYPES and project_id is not None:
            row_pid = (row.meta or {}).get("project_id")
            if row_pid is not None and int(row_pid) != int(project_id):
                continue
        filtered.append(row)
    return filtered


async def build_memory_context(
    session: AsyncSession,
    workspace_id: int,
    *,
    query: str = "",
    project_id: int | None = None,
    skill_ids: Sequence[int] = (),
    token_budget: int = 900,
    max_items: int = 8,
    provider: str | None = None,
    model: str | None = None,
) -> list[dict[str, Any]]:
    """Build bounded, provenance-tagged `user_memory` excerpts for `study_chat`."""
    if token_budget <= 0 or max_items <= 0:
        return []

    rows = await load_eligible_active_memories(
        session,
        workspace_id,
        project_id=project_id,
    )
    ranked = _default_rank_memories(rows, query)

    excerpts: list[dict[str, Any]] = []
    used_tokens = 0
    for row, score in ranked[: max_items * 2]:
        if len(excerpts) >= max_items:
            break
        label, payload, provenance = _format_memory_payload(row, score)
        item = excerpt("user_memory", row.id, label, payload, provenance)
        serialized = json.dumps(item, ensure_ascii=False)
        cost = DEFAULT_TOKEN_COUNTER.count_text(serialized, provider=provider, model=model).tokens
        if excerpts and used_tokens + cost > token_budget:
            continue
        if not excerpts and cost > max(token_budget, 256):
            payload["content"] = row.content[:320]
            item = excerpt("user_memory", row.id, label, payload, provenance)
            cost = DEFAULT_TOKEN_COUNTER.count_text(
                json.dumps(item, ensure_ascii=False), provider=provider, model=model
            ).tokens
        used_tokens += cost
        excerpts.append(item)

    # Include scoped bank review feedback only when user explicitly asks about question drafting / bank review
    if skill_ids and used_tokens < token_budget and re.search(
        r"(?:出题|草稿题|审题|题库生成|审核反馈|draft\s+question|question\s+generation)",
        query or "",
        re.I,
    ):
        skill_keys = list(
            (await session.scalars(select(Skill.key).where(Skill.id.in_(list(skill_ids))))).all()
        )
        if skill_keys:
            cases = await load_review_feedback(session, workspace_id, skill_keys)
            if cases:
                item = excerpt(
                    "user_memory",
                    0,
                    f"题库审核历史偏好 ({BANK_REVIEW_FEEDBACK_TYPE})",
                    {"cases": cases[:3], "boundary_note": "仅用于出题风格参考"},
                    "user_statement",
                )
                cost = DEFAULT_TOKEN_COUNTER.count_text(
                    json.dumps(item, ensure_ascii=False), provider=provider, model=model
                ).tokens
                if used_tokens + cost <= token_budget:
                    excerpts.append(item)

    return excerpts


async def get_user_memory(
    session: AsyncSession,
    workspace_id: int,
    *,
    query: str = "",
    mtypes: Sequence[str] | None = None,
    project_id: int | None = None,
    skill_keys: Sequence[str] = (),
    limit: int = 8,
) -> dict[str, Any]:
    """Read-only Agent tool handler (`get_user_memory`) for Bounded ReAct Loop (B1)."""
    bounded_limit = max(1, min(int(limit), 20))
    rows = await load_eligible_active_memories(
        session,
        workspace_id,
        mtypes=mtypes,
        project_id=project_id,
    )
    ranked = _default_rank_memories(rows, query)
    selected = ranked[:bounded_limit]
    items = []
    for row, score in selected:
        _, payload, _ = _format_memory_payload(row, score)
        items.append(payload)

    review_cases: list[dict[str, Any]] = []
    if skill_keys:
        review_cases = (await load_review_feedback(session, workspace_id, skill_keys))[:4]

    return {
        "items": items,
        "review_feedback_cases": review_cases,
        "total_active": len(ranked),
        "returned": len(items),
        "truncated": len(ranked) > len(items),
    }


def has_durable_memory_signal(user_text: str) -> bool:
    """Fast deterministic gate avoiding extraction overhead on pure technical questions."""
    text = (user_text or "").strip()
    if len(text) < 6:
        return False
    return bool(_SELF_SIGNAL_RE.search(text))


def extract_turn_candidates_deterministic(user_text: str) -> list[dict[str, Any]]:
    """Extract high-precision durable user statements from a chat message without external LLM calls."""
    text = (user_text or "").strip()
    if not has_durable_memory_signal(text):
        return []

    clauses = [c.strip() for c in re.split(r"[。！？!\n；;]+", text) if c and c.strip()]
    extracted: list[dict[str, Any]] = []
    seen_slots: set[tuple[str, str]] = set()

    for clause in clauses:
        if len(clause) < 6 or _QUESTION_FORM_RE.search(clause):
            continue
        if not _SELF_SIGNAL_RE.search(clause):
            continue
        for mtype, conf, pattern in _CHAT_TURN_RULES:
            if pattern.search(clause):
                cleaned = re.sub(r"\s+", " ", clause).strip()[:240]
                slot = infer_memory_slot(mtype, cleaned)
                key = (mtype, slot)
                if key not in seen_slots:
                    seen_slots.add(key)
                    extracted.append(
                        {
                            "mtype": mtype,
                            "content": cleaned,
                            "confidence": conf,
                            "slot": slot,
                        }
                    )
                break
        if len(extracted) >= 4:
            break

    return extracted


async def persist_extracted_candidates(
    session: AsyncSession,
    workspace_id: int,
    candidates: Sequence[dict[str, Any]],
    *,
    source: str = "CHAT_AUTO",
    source_ref: str | None = None,
) -> list[MemoryItem]:
    """Persist extracted memory candidates, linking any conflicting `ACTIVE` memory via `supersedes_id`."""
    if not candidates:
        return []

    active_items = (
        await session.scalars(
            select(MemoryItem)
            .where(
                MemoryItem.workspace_id == workspace_id,
                MemoryItem.status == MemoryItem.STATUS_ACTIVE,
                MemoryItem.freshness == "CURRENT",
            )
            .order_by(MemoryItem.confirmed_at.desc().nullslast(), MemoryItem.id.desc())
        )
    ).all()

    pending_items = (
        await session.scalars(
            select(MemoryItem).where(
                MemoryItem.workspace_id == workspace_id,
                MemoryItem.status == MemoryItem.STATUS_CANDIDATE,
            )
        )
    ).all()

    created: list[MemoryItem] = []
    for raw in candidates:
        mtype = str(raw.get("mtype") or "").strip()
        content = str(raw.get("content") or "").strip()
        if not mtype or not content or mtype == BANK_REVIEW_FEEDBACK_TYPE or mtype in LEARNING_TYPES or mtype in PROJECT_TYPES:
            continue
        confidence = float(raw.get("confidence", 0.75))
        slot = str(raw.get("slot") or infer_memory_slot(mtype, content))

        conflicting, is_exact_active = detect_conflicting_active_memory(
            active_items,
            mtype=mtype,
            content=content,
            slot=slot,
        )
        if is_exact_active:
            continue

        norm_content = _normalize_text(content)
        dup_pending = next(
            (
                p
                for p in pending_items
                if p.mtype == mtype and _normalize_text(p.content) == norm_content
            ),
            None,
        )
        if dup_pending is not None:
            if conflicting is not None and dup_pending.supersedes_id is None:
                dup_pending.supersedes_id = conflicting.id
                dup_pending.meta = {
                    **(dup_pending.meta or {}),
                    "slot": slot,
                    "supersedes_id": conflicting.id,
                    "supersedes_revision": conflicting.revision,
                    "supersedes_preview": conflicting.content[:160],
                    "change_reason": f"与现行记忆 #{conflicting.id} 冲突，确认后将自动替代原记录",
                }
            continue

        meta: dict[str, Any] = {
            "slot": slot,
            "scope": "user_statement",
        }
        supersedes_id: int | None = None
        if conflicting is not None:
            supersedes_id = conflicting.id
            meta.update(
                {
                    "supersedes_id": conflicting.id,
                    "supersedes_revision": conflicting.revision,
                    "supersedes_preview": conflicting.content[:160],
                    "change_reason": f"与现行记忆 #{conflicting.id} 冲突（原内容：{conflicting.content[:48]}），确认后将自动替代",
                }
            )
        else:
            meta["change_reason"] = "从对话中识别的长期背景候选，确认后进入个性化上下文"

        row = MemoryItem(
            workspace_id=workspace_id,
            mtype=mtype,
            content=content,
            source=source,
            source_ref=source_ref,
            extract_confidence=confidence,
            status=MemoryItem.STATUS_CANDIDATE,
            supersedes_id=supersedes_id,
            meta=meta,
            freshness="CURRENT",
            revision=1,
        )
        session.add(row)
        await session.flush()
        pending_items.append(row)
        created.append(row)

    if created:
        await emit_event(
            session,
            workspace_id,
            "memory.candidates",
            {
                "count": len(created),
                "source": source,
                "conflict_ids": [m.supersedes_id for m in created if m.supersedes_id is not None],
            },
            "study_session" if source == "CHAT_AUTO" else None,
            None,
        )
    return created


async def extract_and_persist_turn_memories(
    session: AsyncSession,
    *,
    workspace_id: int,
    session_id: int,
    user_message_id: int,
    user_text: str,
) -> list[MemoryItem]:
    """Post-turn lightweight memory extraction & conflict linking for `study_chat`."""
    candidates = extract_turn_candidates_deterministic(user_text)
    if not candidates:
        return []
    created = await persist_extracted_candidates(
        session,
        workspace_id,
        candidates,
        source="CHAT_AUTO",
        source_ref=f"study_message:{session_id}:{user_message_id}",
    )
    return created
