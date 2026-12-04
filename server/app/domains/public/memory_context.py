"""公开版工作空间已确认面经记忆查询助手。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MemoryItem

MEMORY_TYPE = "InterviewExperience"


def memory_query(workspace_id):
    return select(MemoryItem).where(
        MemoryItem.workspace_id == workspace_id,
        MemoryItem.mtype == MEMORY_TYPE,
        MemoryItem.status == MemoryItem.STATUS_ACTIVE,
        MemoryItem.confirmed_at.is_not(None),
    )


def memory_view(row):
    return {"id": row.id, "text": row.content, "confirmed_at": row.confirmed_at,
            "source": "user_statement", "revision": row.revision}


async def confirmed_context(db: AsyncSession, workspace_id: int) -> list[str]:
    query = memory_query(workspace_id).order_by(MemoryItem.confirmed_at.desc(), MemoryItem.id.desc()).limit(16)
    return [row.content for row in (await db.scalars(query)).all()]
