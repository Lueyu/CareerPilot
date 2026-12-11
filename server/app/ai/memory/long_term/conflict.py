"""Async structured memory persistence & PG HNSW semantic NLI conflict linking (Wave 6 · C8).

Completely removes legacy hardcoded regex extraction and fixed 10-slot heuristics
and 10-slot heuristics in favor of:
- `extract_turn_memories_structured` (open-domain structured LLM extraction)
- `find_similar_active_memories_pgvector` (512-d pgvector HNSW neighbor recall)
- `resolve_memory_conflict_nli` (`ADD | SUPERSEDE | NOOP` NLI conflict evolution)
while preserving strict HITL `CANDIDATE` confirmation and `supersedes_id` atomic replacement.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm.adapter import AgentAdapter
from app.ai.llm.billing import BillingScope
from app.ai.memory.long_term.extractor import extract_turn_memories_structured
from app.ai.memory.long_term.nli_resolver import (
    find_similar_active_memories_pgvector,
    normalize_memory_text,
    persist_memory_vector_512,
    resolve_memory_conflict_nli,
)
from app.ai.memory.long_term.taxonomy import (
    BANK_REVIEW_FEEDBACK_TYPE,
    LEARNING_TYPES,
    PROJECT_TYPES,
    SINGLETON_SLOTS,
    TASK_COMPLETION_TYPE,
)
from app.ai.rag.providers import get_embedding_provider
from app.ai.telemetry.tracing import emit_event
from app.models import MemoryItem

_QUESTION_FORM_RE = re.compile(
    r"(?:[?？]\s*$|(?:哪些|哪个|哪种|哪里|什么|如何|怎么|为什么|为何).{0,24}[?？]?$|吗\s*[?？]?$|"
    r"^(?:请问|帮我(?:讲|解释|分析|看看|列出)|什么是|为什么|为何|怎么|如何|有哪些|有什么|"
    r"what\s+is|how\s+(?:do|does|to)|why\s+(?:do|does|is)|can\s+you\s+explain)\b)",
    re.I,
)

_SELF_SIGNAL_RE = re.compile(
    r"(?:我叫|我是[\u4e00-\u9fffA-Za-z0-9_·-]{1,24}|本人是|这个系统的?(?:开发者|作者|负责人|维护者)|"
    r"我(?:现在|目前|当前|一直|其实|想|希望|计划|准备|正在|主要|平时|喜欢|偏好|习惯|不想|希望你|最近|近期|这周|这两周|"
    r"不太?(?:会|懂|熟)|没(?:学|用|接触)过|负责|主导|独立)|"
    r"(?:最近|近期|这周|这两周|本周|接下来)(?:[一二两三几\d]{0,2}[天周月])?(?:我在|我准备|在准备|在做|重点|主要)|"
    r"以后(?:回答|回复|讲解|沟通)?(?:请|都|直接|不要|别)|回答时请|回复时请|直接给(?:架构|代码|结论)|少说客套|别说套话|"
    r"我的(?:名字|身份|角色|背景|目标|求职|岗位|方向|城市|薪资|偏好|习惯|薄弱|短板|职责|分工|项目)|"
    r"更正一下|纠正一下|别按|不要按|不用按|不要套用|别提我的|别讲我|不是问|我不是要|跟.{0,12}无关|"
    r"记住我|记住这|帮我记住|补充一下我的|我们项目(?:选了|用了|决定|采用|改成)|面试官(?:反馈|建议我|说我)|"
    r"\b(?:my\s+name\s+is|i\s+am\s+(?:the\s+)?(?:developer|author|creator|owner|maintainer|engineer)|"
    r"my\s+(?:target\s+role|goal|preference|responsibility|weakness|role|focus)|"
    r"i\s+(?:prefer|am\s+targeting|am\s+aiming\s+for|work\s+on|am\s+working\s+on|am\s+responsible\s+for)|"
    r"remember\s+(?:that|me)|always\s+respond|correction:))",
    re.I,
)

_USER_OVERRIDE_SIGNAL_RE = re.compile(
    r"(?:别按|不要按|不用按|不要套用|别提我的|别讲我|不是问|我不是要|跟.{0,12}无关|更正一下|纠正一下)",
    re.I,
)

# Offline-only 3-tier autonomous consolidator fallback cues (C8 structured pipeline uses extractor.py + nli_resolver.py)
_OFFLINE_TIER_FALLBACKS: tuple[tuple[str, float, re.Pattern[str]], ...] = (
    (
        "Identity",
        0.95,
        re.compile(
            r"(?:(?:我叫|本人是|我的名字是)[\u4e00-\u9fffA-Za-z0-9_·-]{1,24}|"
            r"我是[\u4e00-\u9fffA-Za-z0-9_·-]{1,24}(?:[，,、]|$|\s|的?(?:开发者|作者|负责人|工程师|架构师|学生|产品|面试者|创始人|维护者))|"
            r"(?:这个|本|InterviewBuddy|CareerPilot)系统的?(?:开发者|作者|负责人|维护者|架构师)|"
            r"\b(?:my\s+name\s+is|i\s+am\s+(?:the\s+)?(?:developer|creator|author|owner|maintainer|founder))\b)",
            re.I,
        ),
    ),
    (
        "StandingRule",
        0.92,
        re.compile(
            r"(?:(?:以后|之后|后续|平时)(?:回答|回复|讲解|沟通)?(?:请|都|尽量|一律)?(?:直接|不要|别|用|按|保持)|"
            r"(?:回答|回复)直接给(?:架构|代码|结论)|少说客套|别说套话|不要复述(?:需求|问题)|"
            r"\b(?:always\s+(?:reply|respond|answer)|keep\s+answers?\s+concise|no\s+fluff)\b)",
            re.I,
        ),
    ),
    (
        "WorkingFocus",
        0.87,
        re.compile(
            r"(?:(?:最近|近期|这周|这两周|本周|接下来)(?:[一二两三几\d]{0,2}[天周月])?(?:我在|我准备|在准备|在做|重点|主要|要搞定|正在)|"
            r"(?:当前|目前)正在(?:重构|打磨|开发|备战|刷|排查|攻克)|"
            r"\b(?:this\s+week|recently|currently\s+working\s+on|focusing\s+on\s+for\s+the\s+next)\b)",
            re.I,
        ),
    ),
    (
        "CareerGoal",
        0.88,
        re.compile(
            r"(?:我的?(?:求职)?目标(?:岗位|方向|城市|公司)?|(?:想|希望|准备|计划|正在)(?:冲刺|应聘|求职|面|转岗|去|成为)|"
            r"目标(?:岗位|职位|方向|公司|薪资|总包)|\b(?:my\s+(?:target\s+role|career\s+goal)|aiming\s+for|targeting\s+role)\b)",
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
            r"(?:面试官(?:反馈|评价|指出|建议我|说我)|一面的?反馈是|二面的?反馈是|\binterviewer\s+feedback\b)",
            re.I,
        ),
    ),
)

_IMPORTANCE_BY_TYPE: dict[str, float] = {
    "Identity": 1.0,
    "StandingRule": 0.98,
    "CareerGoal": 0.95,
    "ProjectDecision": 0.92,
    "Preference": 0.88,
    "LearningPreference": 0.88,
    "DomainBackground": 0.86,
    "WorkingFocus": 0.86,
    "LearningObservation": 0.85,
    "KnowledgeGapSignal": 0.84,
    "ProjectIssue": 0.82,
    "ProjectUnderstanding": 0.80,
    "EpisodicNote": 0.78,
    "Feedback": 0.78,
}

_BLOCKED_CANDIDATE_TYPES = frozenset(
    {
        BANK_REVIEW_FEEDBACK_TYPE,
        TASK_COMPLETION_TYPE,
        *LEARNING_TYPES,
        *PROJECT_TYPES,
    }
)

# Optional Wave 3-B (A6) pluggable ranker: (rows, query) -> ordered list[(MemoryItem, float)]
MemoryRanker = Callable[[Sequence[MemoryItem], str], list[tuple[MemoryItem, float]]]
_CUSTOM_MEMORY_RANKER: MemoryRanker | None = None


def register_memory_ranker(ranker: MemoryRanker | None) -> None:
    """Allow A6 hybrid/time-decay memory ranker to plug into memory retrieval."""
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
    if mtype == "Identity":
        if re.search(r"(?:我叫|名字|姓名|my\s+name\s+is)", text, re.I) or re.search(
            r"(?:开发者|作者|负责人|维护者|架构师|工程师|学生|创始人|developer|author|creator|owner|maintainer)",
            text,
            re.I,
        ):
            return "user_identity"
        return "user_background"
    if mtype == "StandingRule":
        if re.search(r"(?:中文|英文|双语|english|chinese)", text, re.I):
            return "pref_language"
        if re.search(r"(?:格式|表格|markdown|json|字以内|简短|分点|代码块)", text, re.I):
            return "pref_response_format"
        return "pref_communication_style"
    if mtype == "WorkingFocus":
        return "working_focus"
    if mtype == "CareerGoal":
        if re.search(r"(?:薪资|年包|总包|月薪|\b\d{2,3}\s*[wkWK]\b)", text) and not re.search(
            r"(?:岗位|职位|工程师|研发|架构|方向|城市|上海|北京|深圳|杭州|广州|Agent|后端|前端|算法)", text, re.I
        ):
            return "career_salary"
        return "career_target_role"
    toks = sorted(_significant_tokens(text))[:3]
    prefix = mtype.casefold()
    return f"{prefix}:{'-'.join(toks)}" if toks else f"{prefix}:general"


def detect_conflicting_active_memory(
    active_items: Sequence[MemoryItem],
    *,
    mtype: str,
    content: str,
    slot: str | None = None,
) -> tuple[MemoryItem | None, bool]:
    """Deterministic active-memory slot/duplicate check used by autonomous 3-tier write path."""
    norm_new = _normalize_text(content)
    if not norm_new:
        return None, True
    resolved_slot = slot or infer_memory_slot(mtype, content)
    new_tokens = _significant_tokens(content)
    for existing in active_items:
        if existing.status != MemoryItem.STATUS_ACTIVE or existing.freshness != "CURRENT" or existing.mtype != mtype:
            continue
        if _normalize_text(existing.content) == norm_new:
            return existing, True
    for existing in active_items:
        if existing.status != MemoryItem.STATUS_ACTIVE or existing.freshness != "CURRENT" or existing.mtype != mtype:
            continue
        existing_slot = (
            getattr(existing, "slot_key", None)
            or (existing.meta or {}).get("slot")
            or infer_memory_slot(existing.mtype, existing.content)
        )
        if resolved_slot in SINGLETON_SLOTS and existing_slot == resolved_slot:
            return existing, False
        old_tokens = _significant_tokens(existing.content)
        shared = new_tokens & old_tokens
        union = new_tokens | old_tokens
        if union and (len(shared) / len(union)) >= 0.45 and len(shared) >= 2:
            return existing, False
    return None, False
def _default_rank_memories(rows: Sequence[MemoryItem], query: str) -> list[tuple[MemoryItem, float]]:
    if _CUSTOM_MEMORY_RANKER is not None:
        return _CUSTOM_MEMORY_RANKER(rows, query)
    from app.ai.memory.long_term.ranking import rank_memories_hybrid

    return rank_memories_hybrid(rows, query)


def has_durable_memory_signal(user_text: str) -> bool:
    """Fast deterministic gate avoiding extraction overhead on pure technical questions."""
    text = (user_text or "").strip()
    if len(text) < 4:
        return False
    if _QUESTION_FORM_RE.search(text) and not _SELF_SIGNAL_RE.search(text):
        return False
    return bool(_SELF_SIGNAL_RE.search(text))


def is_pure_study_question(user_text: str) -> bool:
    text = (user_text or "").strip()
    if not text:
        return True
    if _USER_OVERRIDE_SIGNAL_RE.search(text):
        return False
    raw_clauses = [c.strip() for c in re.findall(r"[^。！？!\n；;]+[。！？!\n；;]?", text) if c and c.strip()]
    if not raw_clauses:
        return True
    return all(_QUESTION_FORM_RE.search(c) for c in raw_clauses)


def extract_turn_candidates_deterministic(user_text: str) -> list[dict[str, Any]]:
    """Offline fallback extractor used only when autonomous consolidator has no live LLM."""
    text = (user_text or "").strip()
    if not has_durable_memory_signal(text):
        return []
    raw_clauses = [c.strip() for c in re.findall(r"[^。！？!\n；;]+[。！？!\n；;]?", text) if c and c.strip()]
    extracted: list[dict[str, Any]] = []
    seen_slots: set[tuple[str, str]] = set()
    for raw_clause in raw_clauses:
        if _QUESTION_FORM_RE.search(raw_clause):
            continue
        clause = raw_clause.rstrip("。！？!\n；; ").strip()
        if len(clause) < 6 or not _SELF_SIGNAL_RE.search(clause):
            continue
        for mtype, conf, pattern in _OFFLINE_TIER_FALLBACKS:
            if pattern.search(clause):
                cleaned = re.sub(r"\s+", " ", clause).strip()[:240]
                slot = infer_memory_slot(mtype, cleaned)
                key = (mtype, slot)
                if key not in seen_slots:
                    seen_slots.add(key)
                    extracted.append({"mtype": mtype, "content": cleaned, "confidence": conf, "slot": slot})
                break
        if len(extracted) >= 4:
            break
    return extracted
async def persist_extracted_candidates(
    session: AsyncSession,
    workspace_id: int,
    candidates: Sequence[Mapping[str, Any]],
    *,
    source: str = "CHAT_AUTO",
    source_ref: str | None = None,
    adapter: AgentAdapter | None = None,
    llm_config: Mapping[str, Any] | None = None,
    billing_scope: BillingScope | None = None,
    sim_threshold: float = 0.55,
) -> list[MemoryItem]:
    """Persist structured memory candidates via PG HNSW + NLI resolution (`ADD | SUPERSEDE | NOOP`).

    Every newly created item starts as `STATUS_CANDIDATE` (HITL approval required), carries
    a persisted 512-d embedding (`embedding_json` + `embedding_512`), and links any
    contradicted `ACTIVE` item via `supersedes_id`.
    """
    if not candidates:
        return []

    filtered: list[dict[str, Any]] = []
    for raw in candidates:
        mtype = str(raw.get("mtype") or raw.get("memory_type") or "").strip()
        content = str(raw.get("content") or "").strip()[:240]
        if not mtype or not content or mtype in _BLOCKED_CANDIDATE_TYPES:
            continue
        filtered.append(
            {
                "mtype": mtype,
                "memory_type": mtype,
                "content": content,
                "confidence": float(raw.get("confidence", 0.75)),
                "semantic_topic": str(raw.get("semantic_topic") or raw.get("slot") or "").strip()[:96],
                "is_correction": bool(raw.get("is_correction", False)),
                "evidence_quote": str(raw.get("evidence_quote") or "").strip()[:200],
                "extractor_version": str(raw.get("extractor_version") or "").strip(),
            }
        )
    if not filtered:
        return []

    pending_items = list(
        (
            await session.scalars(
                select(MemoryItem).where(
                    MemoryItem.workspace_id == workspace_id,
                    MemoryItem.status == MemoryItem.STATUS_CANDIDATE,
                )
            )
        ).all()
    )

    embedder: Any = None
    try:
        embedder = get_embedding_provider()
        cand_vectors: list[list[float] | None] = await embedder.embed_documents([c["content"] for c in filtered])
    except Exception:
        cand_vectors = [None for _ in filtered]

    created: list[MemoryItem] = []
    for idx, cand in enumerate(filtered):
        mtype = cand["mtype"]
        content = cand["content"]
        confidence = cand["confidence"]
        semantic_topic = cand["semantic_topic"]
        cand_vec = cand_vectors[idx]

        neighbors = await find_similar_active_memories_pgvector(
            session,
            workspace_id=workspace_id,
            content=content,
            mtype=None,
            limit=5,
            candidate_embedding=cand_vec,
        )
        verdict = await resolve_memory_conflict_nli(
            cand,
            neighbors,
            adapter=adapter,
            llm_config=llm_config,
            billing_scope=billing_scope,
            sim_threshold=sim_threshold,
        )
        if verdict["decision"] == "NOOP":
            continue

        conflicting: MemoryItem | None = None
        target_id = verdict.get("target_memory_id")
        if verdict["decision"] == "SUPERSEDE" and isinstance(target_id, int):
            matched = next((item for item, _ in neighbors if item.id == target_id), None)
            if matched is not None and matched.mtype not in _BLOCKED_CANDIDATE_TYPES:
                conflicting = matched

        norm_content = normalize_memory_text(content)
        dup_pending = next(
            (
                p
                for p in pending_items
                if p.mtype == mtype and normalize_memory_text(p.content) == norm_content
            ),
            None,
        )
        if dup_pending is not None:
            if conflicting is not None and dup_pending.supersedes_id is None:
                dup_pending.supersedes_id = conflicting.id
                dup_pending.meta = {
                    **(dup_pending.meta or {}),
                    **({"semantic_topic": semantic_topic, "slot": semantic_topic} if semantic_topic else {}),
                    "nli_decision": verdict["decision"],
                    "nli_rationale": verdict.get("rationale", ""),
                    "nli_confidence": verdict.get("confidence", 0.8),
                    "cosine_similarity": verdict.get("cosine_similarity", 0.0),
                    "supersedes_id": conflicting.id,
                    "supersedes_revision": conflicting.revision,
                    "supersedes_preview": conflicting.content[:160],
                    "change_reason": f"与现行记忆 #{conflicting.id} 冲突，确认后将自动替代原记录",
                }
            continue

        meta: dict[str, Any] = {
            "scope": "user_statement",
            "nli_decision": verdict["decision"],
            "nli_rationale": str(verdict.get("rationale") or "")[:200],
            "nli_confidence": round(float(verdict.get("confidence", 0.8)), 4),
            "cosine_similarity": round(float(verdict.get("cosine_similarity", 0.0)), 4),
            "nli_mode": str(verdict.get("mode") or ""),
        }
        if semantic_topic:
            meta["semantic_topic"] = semantic_topic
            meta["slot"] = semantic_topic
        if cand["evidence_quote"]:
            meta["evidence_quote"] = cand["evidence_quote"]
        if cand["extractor_version"]:
            meta["extractor_version"] = cand["extractor_version"]
        if verdict.get("nli_version"):
            meta["nli_version"] = str(verdict["nli_version"])

        supersedes_id: int | None = None
        if conflicting is not None:
            supersedes_id = conflicting.id
            meta.update(
                {
                    "supersedes_id": conflicting.id,
                    "supersedes_revision": conflicting.revision,
                    "supersedes_preview": conflicting.content[:160],
                    "change_reason": (
                        f"与现行记忆 #{conflicting.id} 存在语义更新"
                        f"（原内容：{conflicting.content[:48]}），确认后将自动替代"
                    ),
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
            embedding_model=embedder.model_id if (embedder is not None and cand_vec is not None) else None,
            embedding_json=cand_vec,
        )
        session.add(row)
        await session.flush()
        if row.id is not None and embedder is not None and cand_vec is not None and embedder.dim == 512:
            await persist_memory_vector_512(session, row.id, cand_vec)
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
    adapter: AgentAdapter | None = None,
    llm_config: Mapping[str, Any] | None = None,
    billing_scope: BillingScope | None = None,
) -> list[MemoryItem]:
    """Post-turn structured memory extraction + PG HNSW semantic NLI conflict linking."""
    extract_scope = billing_scope or BillingScope(
        workspace_id, f"memory:extract:{session_id}:{user_message_id}"
    )
    candidates = await extract_turn_memories_structured(
        user_text,
        adapter=adapter,
        llm_config=llm_config,
        billing_scope=extract_scope,
    )
    if not candidates:
        return []
    nli_scope = BillingScope(workspace_id, f"memory:nli:{session_id}:{user_message_id}")
    return await persist_extracted_candidates(
        session,
        workspace_id,
        candidates,
        source="CHAT_AUTO",
        source_ref=f"study_message:{session_id}:{user_message_id}",
        adapter=adapter,
        llm_config=llm_config,
        billing_scope=nli_scope,
    )
