"""已确认记忆加载、Token 预算裁剪装配与只读 `get_user_memory` 工具处理（C5）。"""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.memory.long_term import conflict as _conflict_mod
from app.ai.memory.long_term.conflict import _default_rank_memories
from app.ai.memory.long_term.taxonomy import (
    BANK_REVIEW_FEEDBACK_TYPE,
    CHAT_MEMORY_TYPES,
    PROJECT_TYPES,
    eligible,
    load_review_feedback,
    memory_provenance,
)
from app.models import MemoryItem, Skill
from app.platform.runtime.excerpts import excerpt
from app.ai.harness.context.token_counter import DEFAULT_TOKEN_COUNTER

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
    query: str = "",
) -> list[MemoryItem]:
    if not isinstance(session, AsyncSession):
        return []
    allowed_types = tuple(mtypes) if mtypes else CHAT_MEMORY_TYPES
    if (query or "").strip() and _conflict_mod._CUSTOM_MEMORY_RANKER is None:
        from app.ai.memory.long_term.ranking import query_workspace_memories_pgvector

        return await query_workspace_memories_pgvector(
            session,
            workspace_id=workspace_id,
            query=query,
            mtypes=allowed_types,
            project_id=project_id,
            limit=32,
        )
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
        if row.mtype in PROJECT_TYPES:
            if project_id is None:
                continue
            row_pid = (row.meta or {}).get("project_id")
            if row_pid is None or int(row_pid) != int(project_id):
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
    if not isinstance(session, AsyncSession) or token_budget <= 0 or max_items <= 0:
        return []

    rows = await load_eligible_active_memories(
        session,
        workspace_id,
        project_id=project_id,
        query=query,
    )
    ranked = await asyncio.to_thread(_default_rank_memories, rows, query) if rows else []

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
            cases = await load_review_feedback(session, workspace_id, skill_keys, query=query)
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
        query=query,
    )
    ranked = await asyncio.to_thread(_default_rank_memories, rows, query) if rows else []
    selected = ranked[:bounded_limit]
    items = []
    for row, score in selected:
        _, payload, _ = _format_memory_payload(row, score)
        items.append(payload)

    review_cases: list[dict[str, Any]] = []
    if skill_keys:
        review_cases = (await load_review_feedback(session, workspace_id, skill_keys, query=query))[:4]

    return {
        "items": items,
        "review_feedback_cases": review_cases,
        "total_active": len(ranked),
        "returned": len(items),
        "truncated": len(ranked) > len(items),
    }

