"""跨领域长期记忆分类常量、资格门控（eligibility）、来源归因与审核偏好读取。"""
from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MemoryItem

PROJECT_TYPES: tuple[str, ...] = ('ProjectUnderstanding', 'ProjectIssue')
LEARNING_TYPES: tuple[str, ...] = ('LearningObservation', 'LearningPreference')
TASK_COMPLETION_TYPE = 'TaskCompletion'
BANK_REVIEW_FEEDBACK_TYPE = 'BankReviewFeedback'
MAX_REVIEW_CASES = 8
MAX_REVIEW_EXCERPT = 1200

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


def eligible(row: MemoryItem) -> bool:
    return (
        row.mtype not in (TASK_COMPLETION_TYPE, BANK_REVIEW_FEEDBACK_TYPE)
        and row.status == 'ACTIVE'
        and row.freshness == 'CURRENT'
        and (row.mtype not in (*PROJECT_TYPES, *LEARNING_TYPES) or row.confirmed_at is not None)
    )

def review_feedback_eligible(row: MemoryItem) -> bool:
    return (
        row.mtype == BANK_REVIEW_FEEDBACK_TYPE
        and row.status == "ACTIVE"
        and row.freshness == "CURRENT"
        and row.confirmed_at is not None
        and bool((row.meta or {}).get("skill_key"))
    )


def memory_provenance(row: MemoryItem) -> str:
    """Preserve strict CareerPilot source boundaries (`user_statement` vs `repository_observation` vs `learning_record`)."""
    if row.mtype in PROJECT_TYPES:
        return "user_statement" if row.source == "USER" else "repository_observation"
    if row.mtype == "LearningObservation":
        return "learning_record"
    return "user_statement"


async def load_review_feedback(
    session: AsyncSession,
    workspace_id: int,
    skill_keys: Sequence[str],
    *,
    query: str = "",
) -> list[dict]:
    """Return brief, relevance-and-decay-ranked cases scoped to the requested skills and workspace."""
    keys = {key for key in skill_keys if key}
    if not keys:
        return []
    rows = (
        await session.scalars(
            select(MemoryItem)
            .where(
                MemoryItem.workspace_id == workspace_id,
                MemoryItem.mtype == BANK_REVIEW_FEEDBACK_TYPE,
                MemoryItem.status == "ACTIVE",
                MemoryItem.freshness == "CURRENT",
                MemoryItem.confirmed_at.is_not(None),
                MemoryItem.meta["skill_key"].as_string().in_(keys),
            )
            .order_by(MemoryItem.id.desc())
            .limit(40 if query.strip() else MAX_REVIEW_CASES)
        )
    ).all()
    if query.strip() and len(rows) > 1:
        from app.ai.memory.long_term.ranking import rank_memories_hybrid

        rows = [row for row, _ in rank_memories_hybrid(rows, query.strip())[:MAX_REVIEW_CASES]]
    else:
        rows = rows[:MAX_REVIEW_CASES]
    return [
        {
            "memory_id": row.id,
            "skill_key": row.meta["skill_key"],
            "action": row.meta["action"],
            "feedback": row.content[:MAX_REVIEW_EXCERPT],
        }
        for row in rows
    ]
