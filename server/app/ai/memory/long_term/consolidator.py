"""Industrial 3-Tier Autonomous Memory Consolidator & Atomic Lifecycle Engine (Sub-project B).

Implements Antigravity / Codex-grade autonomous memory curation:
1. Immediate autonomous writes (`ACTIVE`) for user-writable memory categories (`Identity`,
   `StandingRule`, `WorkingFocus`, `EpisodicNote`, `CareerGoal`, `Preference`,
   `LearningPreference`, `ProjectDecision`, `KnowledgeGapSignal`, `Feedback`).
2. Strict protection of system-evidenced types (`LearningObservation`, `ProjectUnderstanding`,
   `ProjectIssue`, `TaskCompletion`, `BankReviewFeedback`).
3. Atomic conflict superseding (`old.status='SUPERSEDED'`, `old.freshness='OUTDATED'`,
   `new.supersedes_id=old.id`) and atomic one-click rollback (`rollback_memory_item`).
4. Short-term TTL (`14d` default) + automatic promotion to `long_term` when `mention_count >= 3`.
5. Dual-engine synergy: works identically from Engine 1 (in-chat agent tools) and Engine 2
   (post-turn lightweight LLM consolidator with deterministic safety fallback).
6. Write-time embedding persistence (`ensure_memory_embeddings`) inside the committing transaction.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.context.untrusted_envelope import SOURCE_AUTHORITY_CONTRACT, source_json
from app.ai.llm.adapter import AgentAdapter, prompt_messages
from app.ai.memory.long_term.conflict import (
    _IMPORTANCE_BY_TYPE,
    _normalize_text,
    detect_conflicting_active_memory,
    extract_turn_candidates_deterministic,
    has_durable_memory_signal,
    infer_memory_slot,
    is_pure_study_question,
)
from app.ai.memory.long_term.ranking import ensure_memory_embeddings
from app.ai.memory.long_term.taxonomy import (
    AUTONOMOUS_WRITABLE_TYPES,
    DEFAULT_SHORT_TERM_TTL_DAYS,
    SHORT_TERM_AUTO_PROMOTE_MENTIONS,
    SYSTEM_PROTECTED_TYPES,
    detect_legacy_noise_memory,
    eligible,
    normalize_tier,
)
from app.ai.telemetry.tracing import emit_event
from app.models import MemoryItem

logger = logging.getLogger(__name__)


class _ConsolidationOp(BaseModel):
    action: Literal["ADD", "UPDATE", "MERGE", "FORGET", "NOOP"] = "NOOP"
    mtype: Literal[
        "Identity",
        "StandingRule",
        "WorkingFocus",
        "EpisodicNote",
        "CareerGoal",
        "Preference",
        "LearningPreference",
        "ProjectDecision",
        "KnowledgeGapSignal",
        "Feedback",
    ] = "EpisodicNote"
    tier: Literal["core", "long_term", "short_term"] = "long_term"
    content: str = Field(default="", max_length=600)
    slot_key: str | None = Field(default=None, max_length=64)
    target_memory_id: int | None = Field(default=None, gt=0)
    ttl_days: int | None = Field(default=None, ge=1, le=90)
    importance: float = Field(default=0.82, ge=0.1, le=1.0)
    reason: str = Field(default="", max_length=200)


class _ConsolidationBatch(BaseModel):
    operations: list[_ConsolidationOp] = Field(default_factory=list, max_length=5)


MEMORY_CONSOLIDATOR_SYSTEM = (
    "You are InterviewBuddy's Memory 2.0 autonomous curator (inspired by Mem0 / Letta / Graphiti).\n"
    "Save ONLY high-value, cross-session facts belonging to 4 durable classes:\n"
    "1. Capability & Blindspot Evolution (`KnowledgeGapSignal`, `Feedback`): concrete technical blindspots exposed "
    "in Q&A/Grill, OR verified mastery upgrades that SUPERSEDE (`action=UPDATE` with `target_memory_id` or shared `slot_key`) "
    "an older blindspot.\n"
    "2. Project Ownership & Trade-offs (`ProjectDecision`): what the user personally designed/decided, why option A over B, "
    "costs/sacrifices, and real metrics.\n"
    "3. Core Profile & Constraints (`Identity`, `CareerGoal` -> `tier=core` for Identity/StandingRule): target role, "
    "seniority, industry, timeline, hard constraints.\n"
    "4. Working Focus & Coaching Rules (`WorkingFocus` [short_term, ttl_days=14], `StandingRule`, `LearningPreference`, `Preference`): "
    "current prep focus and explicit coaching style rules.\n\n"
    "STRICT REJECTION (return {\"operations\": []}):\n"
    "- NEVER store activity logs ('completed an exam/drill'), README marketing summaries, empty placeholders ('无具体题目'), "
    "or one-off factual questions.\n"
    "- NEVER fabricate metrics or ownership not stated by the user.\n"
    "- Write concise third-person Chinese (or user's language) statements (<= 160 chars).\n"
    "- Return ONLY valid JSON matching {\"operations\": [...]}.\n"
    + SOURCE_AUTHORITY_CONTRACT
)


async def _safe_persist_embeddings(session: AsyncSession, rows: Sequence[MemoryItem]) -> None:
    if not rows:
        return
    try:
        await ensure_memory_embeddings(session, rows)
    except Exception as exc:
        logger.debug("write-time memory embedding skipped (%s)", type(exc).__name__)


def _build_memory_event(
    row: MemoryItem,
    *,
    action: str,
    superseded_id: int | None = None,
    superseded_preview: str | None = None,
    promoted_from: str | None = None,
    reason: str = "",
) -> dict[str, Any]:
    return {
        "memory_id": row.id,
        "action": action,  # created | updated | merged | promoted | forgotten
        "mtype": row.mtype,
        "tier": row.tier,
        "slot_key": row.slot_key,
        "content": row.content[:240],
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "mention_count": row.mention_count,
        "superseded_id": superseded_id,
        "superseded_preview": superseded_preview[:120] if superseded_preview else None,
        "promoted_from": promoted_from,
        "reason": reason[:200] if reason else "",
    }


async def apply_autonomous_memory_write(
    session: AsyncSession,
    workspace_id: int,
    *,
    mtype: str,
    content: str,
    tier: str | None = None,
    slot_key: str | None = None,
    ttl_days: int | None = None,
    importance: float | None = None,
    source: str = "AI_AUTO",
    source_ref: str | None = None,
    confidence: float = 0.9,
    reason: str = "",
    supersedes_id: int | None = None,
    merge_target_id: int | None = None,
    embed: bool = True,
) -> dict[str, Any]:
    """Autonomously create, merge, or atomically supersede a user-writable `MemoryItem` as `ACTIVE`."""
    clean_mtype = (mtype or "").strip()
    clean_content = re.sub(r"\s+", " ", (content or "").strip())[:600]
    if not clean_content or clean_mtype in SYSTEM_PROTECTED_TYPES or clean_mtype not in AUTONOMOUS_WRITABLE_TYPES:
        return {"status": "rejected", "reason": "protected_or_invalid_mtype", "event": None, "item": None}
    is_noise, noise_reason = detect_legacy_noise_memory(clean_mtype, clean_content, source=source)
    if is_noise:
        return {"status": "rejected", "reason": noise_reason or "low_value_noise", "event": None, "item": None}

    resolved_tier = normalize_tier(tier, clean_mtype)
    resolved_slot = (slot_key or "").strip()[:64] or infer_memory_slot(clean_mtype, clean_content)
    resolved_imp = float(importance) if importance is not None else float(_IMPORTANCE_BY_TYPE.get(clean_mtype, 0.82))
    resolved_imp = max(0.1, min(1.0, resolved_imp))

    now = dt.datetime.now(dt.timezone.utc)
    expires_at: dt.datetime | None = None
    if resolved_tier == MemoryItem.TIER_SHORT_TERM:
        days = int(ttl_days) if ttl_days is not None else DEFAULT_SHORT_TERM_TTL_DAYS
        days = max(1, min(90, days))
        expires_at = now + dt.timedelta(days=days)

    active_rows = (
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
    eligible_active = [r for r in active_rows if eligible(r, now=now)]
    active_by_id = {r.id: r for r in eligible_active}

    # 1. Explicit MERGE target or exact duplicate -> reinforce & auto-promote short_term if mentions >= 3
    target_merge = active_by_id.get(merge_target_id) if merge_target_id else None
    conflicting: MemoryItem | None = None
    is_exact = False
    if target_merge is None:
        if supersedes_id and supersedes_id in active_by_id:
            cand_old = active_by_id[supersedes_id]
            if cand_old.mtype not in SYSTEM_PROTECTED_TYPES:
                conflicting = cand_old
                is_exact = _normalize_text(cand_old.content) == _normalize_text(clean_content)
        if conflicting is None:
            conflicting, is_exact = detect_conflicting_active_memory(
                eligible_active,
                mtype=clean_mtype,
                content=clean_content,
                slot=resolved_slot,
            )

    if target_merge is not None and target_merge.mtype not in SYSTEM_PROTECTED_TYPES:
        promoted_from: str | None = None
        target_merge.mention_count = int(target_merge.mention_count or 1) + 1
        if clean_content and _normalize_text(clean_content) != _normalize_text(target_merge.content):
            target_merge.content = clean_content
            target_merge.embedding_model = ""
            target_merge.embedding_json = None
        target_merge.updated_at = now
        target_merge.revision += 1
        if (
            target_merge.tier == MemoryItem.TIER_SHORT_TERM
            and target_merge.mention_count >= SHORT_TERM_AUTO_PROMOTE_MENTIONS
        ):
            promoted_from = MemoryItem.TIER_SHORT_TERM
            target_merge.tier = MemoryItem.TIER_LONG_TERM
            target_merge.expires_at = None
        elif target_merge.tier == MemoryItem.TIER_SHORT_TERM and expires_at is not None:
            target_merge.expires_at = expires_at
        await session.flush()
        if embed:
            await _safe_persist_embeddings(session, [target_merge])
        ev = _build_memory_event(
            target_merge,
            action="promoted" if promoted_from else "merged",
            promoted_from=promoted_from,
            reason=reason or ("高频复现自动晋升为长期记忆" if promoted_from else "合并强化已有记忆"),
        )
        return {"status": ev["action"], "event": ev, "item": target_merge}

    if is_exact and conflicting is not None:
        promoted_from = None
        conflicting.mention_count = int(conflicting.mention_count or 1) + 1
        conflicting.updated_at = now
        if (
            conflicting.tier == MemoryItem.TIER_SHORT_TERM
            and conflicting.mention_count >= SHORT_TERM_AUTO_PROMOTE_MENTIONS
        ):
            promoted_from = MemoryItem.TIER_SHORT_TERM
            conflicting.tier = MemoryItem.TIER_LONG_TERM
            conflicting.expires_at = None
            conflicting.revision += 1
            await session.flush()
            ev = _build_memory_event(
                conflicting,
                action="promoted",
                promoted_from=promoted_from,
                reason="短期工作记忆高频复现，自动晋升为长期记忆",
            )
            return {"status": "promoted", "event": ev, "item": conflicting}
        await session.flush()
        return {"status": "noop", "event": None, "item": conflicting}

    # 2. Create new ACTIVE memory (atomically superseding conflicting memory if present)
    meta: dict[str, Any] = {
        "slot": resolved_slot,
        "scope": "user_statement",
        "origin": "autonomous_memory" if source == "AI_AUTO" else source.lower(),
    }
    if reason:
        meta["change_reason"] = reason[:200]
    superseded_id: int | None = None
    superseded_preview: str | None = None
    if conflicting is not None and conflicting.mtype not in SYSTEM_PROTECTED_TYPES:
        superseded_id = conflicting.id
        superseded_preview = conflicting.content[:160]
        meta["supersedes_id"] = conflicting.id
        meta["supersedes_revision"] = conflicting.revision
        meta["supersedes_preview"] = superseded_preview

    new_row = MemoryItem(
        workspace_id=workspace_id,
        mtype=clean_mtype,
        content=clean_content,
        tier=resolved_tier,
        slot_key=resolved_slot,
        importance=resolved_imp,
        expires_at=expires_at,
        mention_count=1,
        source=source,
        source_ref=source_ref,
        extract_confidence=float(confidence),
        status=MemoryItem.STATUS_ACTIVE,
        supersedes_id=superseded_id,
        superseded_by=None,
        meta=meta,
        confirmed_at=now,
        updated_at=now,
        freshness="CURRENT",
        revision=1,
    )
    session.add(new_row)
    await session.flush()

    if conflicting is not None and superseded_id is not None:
        conflicting.status = MemoryItem.STATUS_SUPERSEDED
        conflicting.freshness = "OUTDATED"
        conflicting.superseded_by = new_row.id
        conflicting.revision += 1
        conflicting.updated_at = now
        await session.flush()

    if embed:
        await _safe_persist_embeddings(session, [new_row])

    action = "updated" if superseded_id is not None else "created"
    ev = _build_memory_event(
        new_row,
        action=action,
        superseded_id=superseded_id,
        superseded_preview=superseded_preview,
        reason=reason,
    )
    return {"status": action, "event": ev, "item": new_row}


async def rollback_memory_item(
    session: AsyncSession,
    workspace_id: int,
    item_id: int,
) -> dict[str, Any] | None:
    """Undo an autonomous/manual write: dismiss `item_id` and atomically restore its superseded predecessor."""
    row = (
        await session.execute(
            select(MemoryItem)
            .where(MemoryItem.id == item_id, MemoryItem.workspace_id == workspace_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None:
        return None

    now = dt.datetime.now(dt.timezone.utc)
    restored_id: int | None = None
    if row.status != MemoryItem.STATUS_DISMISSED:
        row.status = MemoryItem.STATUS_DISMISSED
        row.freshness = "OUTDATED"
        row.revision += 1
        row.updated_at = now

    prev_id = row.supersedes_id or (row.meta or {}).get("supersedes_id")
    if isinstance(prev_id, int) and prev_id > 0 and prev_id != row.id:
        prev = (
            await session.execute(
                select(MemoryItem)
                .where(MemoryItem.id == prev_id, MemoryItem.workspace_id == workspace_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if prev is not None and prev.status == MemoryItem.STATUS_SUPERSEDED and prev.superseded_by == row.id:
            prev.status = MemoryItem.STATUS_ACTIVE
            prev.freshness = "CURRENT"
            prev.superseded_by = None
            prev.revision += 1
            prev.updated_at = now
            restored_id = prev.id

    await session.flush()
    return {"id": row.id, "status": row.status, "restored_id": restored_id}


async def consolidate_turn_memories(
    session: AsyncSession,
    *,
    workspace_id: int,
    session_id: int,
    user_message_id: int,
    user_text: str,
    assistant_text: str = "",
    existing_turn_events: Sequence[dict[str, Any]] = (),
    llm_adapter: AgentAdapter | None = None,
    llm_config: dict[str, Any] | None = None,
    billing_scope=None,
) -> list[dict[str, Any]]:
    """Engine 2: Post-turn autonomous memory consolidator (LLM-first with deterministic fallback)."""
    clean_text = (user_text or "").strip()
    if len(clean_text) < 4 or is_pure_study_question(clean_text):
        return []
    if not has_durable_memory_signal(clean_text):
        return []

    source_ref = f"study_message:{session_id}:{user_message_id}"
    already_written_norms = {_normalize_text(str(e.get("content") or "")) for e in existing_turn_events}
    already_written_slots = {str(e.get("slot_key") or "") for e in existing_turn_events if e.get("slot_key")}

    now = dt.datetime.now(dt.timezone.utc)
    existing_active = [
        r
        for r in (
            await session.scalars(
                select(MemoryItem)
                .where(
                    MemoryItem.workspace_id == workspace_id,
                    MemoryItem.status == MemoryItem.STATUS_ACTIVE,
                    MemoryItem.freshness == "CURRENT",
                )
                .order_by(MemoryItem.confirmed_at.desc().nullslast(), MemoryItem.id.desc())
                .limit(20)
            )
        ).all()
        if eligible(r, now=now) and r.mtype in AUTONOMOUS_WRITABLE_TYPES
    ]

    llm_ops: list[_ConsolidationOp] | None = None
    if llm_adapter is not None and llm_config is not None and llm_adapter.active:
        try:
            payload = {
                "user_turn": clean_text[:2000],
                "assistant_reply_excerpt": (assistant_text or "")[:600],
                "existing_active_memories": [
                    {
                        "id": m.id,
                        "tier": m.tier,
                        "mtype": m.mtype,
                        "slot_key": m.slot_key,
                        "content": m.content[:200],
                        "mention_count": m.mention_count,
                    }
                    for m in existing_active[:12]
                ],
            }
            out = await llm_adapter.complete_structured(
                prompt_messages(MEMORY_CONSOLIDATOR_SYSTEM, source_json(payload)),
                _ConsolidationBatch,
                cfg=llm_config,
                billing_scope=billing_scope,
                timeout=10.0,
            )
            if out.ok and out.parsed is not None:
                llm_ops = list(out.parsed.operations)
        except Exception as exc:
            logger.debug("LLM memory consolidator fallback to deterministic (%s)", type(exc).__name__)
            llm_ops = None

    events: list[dict[str, Any]] = []

    if llm_ops is not None:
        for op in llm_ops[:5]:
            if op.action == "NOOP":
                continue
            if op.action == "FORGET" and op.target_memory_id:
                target = next((m for m in existing_active if m.id == op.target_memory_id), None)
                if target is not None and target.mtype in AUTONOMOUS_WRITABLE_TYPES:
                    target.status = MemoryItem.STATUS_DISMISSED
                    target.freshness = "OUTDATED"
                    target.revision += 1
                    target.updated_at = now
                    await session.flush()
                    events.append(
                        _build_memory_event(target, action="forgotten", reason=op.reason or "用户要求遗忘")
                    )
                continue
            if not (op.content or "").strip():
                continue
            norm_c = _normalize_text(op.content)
            cand_slot = (op.slot_key or "").strip() or infer_memory_slot(op.mtype, op.content)
            if norm_c in already_written_norms or (cand_slot and cand_slot in already_written_slots):
                continue
            res = await apply_autonomous_memory_write(
                session,
                workspace_id,
                mtype=op.mtype,
                content=op.content,
                tier=op.tier,
                slot_key=cand_slot,
                ttl_days=op.ttl_days,
                importance=op.importance,
                source="AI_AUTO",
                source_ref=source_ref,
                confidence=0.92,
                reason=op.reason,
                supersedes_id=op.target_memory_id if op.action == "UPDATE" else None,
                merge_target_id=op.target_memory_id if op.action == "MERGE" else None,
            )
            if res.get("event"):
                events.append(res["event"])
                already_written_norms.add(norm_c)
                if cand_slot:
                    already_written_slots.add(cand_slot)
    else:
        # Deterministic high-precision fallback (zero extra LLM calls needed when LLM unavailable)
        candidates = extract_turn_candidates_deterministic(clean_text)
        for cand in candidates:
            norm_c = _normalize_text(cand["content"])
            cand_slot = str(cand.get("slot") or "")
            if norm_c in already_written_norms or (cand_slot and cand_slot in already_written_slots):
                continue
            res = await apply_autonomous_memory_write(
                session,
                workspace_id,
                mtype=cand["mtype"],
                content=cand["content"],
                tier=None,  # resolved from mtype default tier
                slot_key=cand_slot or None,
                source="AI_AUTO",
                source_ref=source_ref,
                confidence=float(cand.get("confidence", 0.88)),
                reason="从对话中自动沉淀的常态化记忆",
            )
            if res.get("event"):
                events.append(res["event"])
                already_written_norms.add(norm_c)
                if cand_slot:
                    already_written_slots.add(cand_slot)

    if events:
        await emit_event(
            session,
            workspace_id,
            "memory.autonomous_consolidated",
            {
                "count": len(events),
                "actions": [e["action"] for e in events],
                "tiers": [e["tier"] for e in events],
                "engine": "llm" if llm_ops is not None else "deterministic_fallback",
            },
            "study_session",
            session_id,
        )
    return events
