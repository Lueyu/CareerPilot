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
    TASK_COMPLETION_TYPE,
)
from app.ai.rag.providers import get_embedding_provider
from app.ai.telemetry.tracing import emit_event
from app.models import MemoryItem

_IMPORTANCE_BY_TYPE: dict[str, float] = {
    "CareerGoal": 1.0,
    "ProjectDecision": 0.92,
    "Preference": 0.88,
    "LearningPreference": 0.88,
    "DomainBackground": 0.86,
    "LearningObservation": 0.85,
    "KnowledgeGapSignal": 0.84,
    "ProjectIssue": 0.82,
    "ProjectUnderstanding": 0.80,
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


def _default_rank_memories(rows: Sequence[MemoryItem], query: str) -> list[tuple[MemoryItem, float]]:
    if _CUSTOM_MEMORY_RANKER is not None:
        return _CUSTOM_MEMORY_RANKER(rows, query)
    from app.ai.memory.long_term.ranking import rank_memories_hybrid

    return rank_memories_hybrid(rows, query)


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

    embedder = get_embedding_provider()
    cand_vectors = await embedder.embed_documents([c["content"] for c in filtered])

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
            embedding_model=embedder.model_id,
            embedding_json=cand_vec,
        )
        session.add(row)
        await session.flush()
        if row.id is not None and embedder.dim == 512:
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
