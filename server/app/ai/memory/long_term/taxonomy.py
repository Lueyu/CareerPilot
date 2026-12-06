"""跨领域长期记忆分类常量、3-Tier 分层规则、资格门控（eligibility）、来源归因与审核偏好读取。"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MemoryItem

PROJECT_TYPES: tuple[str, ...] = ('ProjectUnderstanding', 'ProjectIssue')
LEARNING_TYPES: tuple[str, ...] = ('LearningObservation', 'LearningPreference')
TASK_COMPLETION_TYPE = 'TaskCompletion'
BANK_REVIEW_FEEDBACK_TYPE = 'BankReviewFeedback'
MAX_REVIEW_CASES = 8
MAX_REVIEW_EXCERPT = 1200

DEFAULT_SHORT_TERM_TTL_DAYS = 14
SHORT_TERM_AUTO_PROMOTE_MENTIONS = 3
CORE_MEMORY_TOKEN_BUDGET = 500

VALID_MEMORY_TIERS: frozenset[str] = frozenset(
    {MemoryItem.TIER_CORE, MemoryItem.TIER_LONG_TERM, MemoryItem.TIER_SHORT_TERM}
)

CORE_DEFAULT_TYPES: frozenset[str] = frozenset({"Identity", "StandingRule"})
SHORT_TERM_DEFAULT_TYPES: frozenset[str] = frozenset({"WorkingFocus"})

CHAT_MEMORY_TYPES: tuple[str, ...] = (
    "Identity",
    "StandingRule",
    "WorkingFocus",
    "EpisodicNote",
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

# System-evidenced observation types are never autonomously created/overwritten by chat tools or consolidator.
SYSTEM_PROTECTED_TYPES: frozenset[str] = frozenset(
    {
        "LearningObservation",
        "ProjectUnderstanding",
        "ProjectIssue",
        TASK_COMPLETION_TYPE,
        BANK_REVIEW_FEEDBACK_TYPE,
    }
)

AUTONOMOUS_WRITABLE_TYPES: frozenset[str] = frozenset(
    {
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
    }
)

SINGLETON_SLOTS: frozenset[str] = frozenset(
    {
        "user_identity",
        "user_role",
        "user_background",
        "pref_communication_style",
        "pref_response_format",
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
        "working_focus",
    }
)


def default_tier_for_mtype(mtype: str) -> str:
    if mtype in CORE_DEFAULT_TYPES:
        return MemoryItem.TIER_CORE
    if mtype in SHORT_TERM_DEFAULT_TYPES:
        return MemoryItem.TIER_SHORT_TERM
    return MemoryItem.TIER_LONG_TERM


def normalize_tier(tier: str | None, mtype: str) -> str:
    cleaned = (tier or "").strip().lower()
    if cleaned in VALID_MEMORY_TIERS:
        return cleaned
    return default_tier_for_mtype(mtype)


def is_expired(row: MemoryItem, *, now: datetime | None = None) -> bool:
    exp = getattr(row, "expires_at", None)
    if exp is None:
        return False
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    return exp <= ref


def eligible(row: MemoryItem, *, now: datetime | None = None) -> bool:
    if is_expired(row, now=now):
        return False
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
