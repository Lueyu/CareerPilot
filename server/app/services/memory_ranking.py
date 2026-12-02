"""Hybrid Relevance × Importance × Exponential Time-Decay Memory Ranking (KNOWN_ISSUES A6).

Replaces naive SQL recency-only `ORDER BY id DESC LIMIT N` memory retrieval across:
- `memory_context.build_memory_context` & `get_user_memory` (C5 chat & ReAct tool)
- `learning_memory.attach_learning_context` (learning goal memory notes)
- `bank_review_memory.load_review_feedback` (question workshop review cases)
- `study_chat_context.project_sources` (confirmed project report excerpts)

Joint Score Formula:
    Score(m, q, now) = Relevance(m, q) * Importance(m) * TimeDecay(m, now)

Where:
- `Relevance(m, q)` combines A1's 256-d semantic cosine similarity (`embed_text_256`),
  bilingual concept axis alignment (`active_concept_axes`), and `jieba` token overlap.
- `Importance(m)` weights memory durability (`CareerGoal` > `ProjectDecision` >
  `LearningObservation` / `Preference` > `Feedback`) with user-authored confirmation boost.
- `TimeDecay(m, now)` uses type-specific half-lives (`tau = 180d` with floor `0.72` for
  long-term identity such as `CareerGoal`/`Preference`/`ProjectDecision`; `tau = 45d`
  with floor `0.45` for tactical observations), ensuring a 6-month-old core goal or
  directly relevant past observation is never crowded out by recent trivial chatter.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timezone

from app.models import MemoryItem
from app.services.hybrid_rag import (
    active_concept_axes,
    cosine_similarity,
    embed_text_256,
    extract_query_tokens,
)

_TYPE_IMPORTANCE: dict[str, float] = {
    "CareerGoal": 1.12,
    "ProjectDecision": 1.04,
    "LearningObservation": 0.98,
    "Preference": 0.96,
    "LearningPreference": 0.96,
    "KnowledgeGapSignal": 0.95,
    "ProjectIssue": 0.92,
    "BankReviewFeedback": 0.90,
    "ProjectUnderstanding": 0.88,
    "Feedback": 0.85,
}

# (half_life_days, asymptotic_floor)
_DECAY_PROFILE: dict[str, tuple[float, float]] = {
    "CareerGoal": (180.0, 0.72),
    "Preference": (180.0, 0.72),
    "LearningPreference": (180.0, 0.72),
    "ProjectDecision": (150.0, 0.68),
    "ProjectUnderstanding": (90.0, 0.55),
    "ProjectIssue": (60.0, 0.50),
    "LearningObservation": (45.0, 0.45),
    "KnowledgeGapSignal": (45.0, 0.45),
    "BankReviewFeedback": (60.0, 0.50),
    "Feedback": (45.0, 0.45),
}

_IDENTITY_ANCHOR_TYPES: frozenset[str] = frozenset(
    {"CareerGoal", "Preference", "LearningPreference"}
)


def memory_importance(row: MemoryItem) -> float:
    base = _TYPE_IMPORTANCE.get(row.mtype, 0.85)
    user_boost = 1.05 if row.source == "USER" else 1.0
    raw_conf = float(row.extract_confidence) if row.extract_confidence is not None else 0.9
    conf = raw_conf if math.isfinite(raw_conf) else 0.9
    conf_factor = 0.92 + 0.08 * max(0.0, min(1.0, conf))
    return round(base * user_boost * conf_factor, 6)


def memory_time_decay(row: MemoryItem, *, now: datetime | None = None) -> float:
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    anchor_ts = row.confirmed_at or row.created_at
    if anchor_ts is None:
        return 1.0
    if anchor_ts.tzinfo is None:
        anchor_ts = anchor_ts.replace(tzinfo=timezone.utc)
    age_days = max(0.0, (ref_now - anchor_ts).total_seconds() / 86400.0)
    half_life, floor = _DECAY_PROFILE.get(row.mtype, (60.0, 0.50))
    decay = floor + (1.0 - floor) * math.pow(2.0, -age_days / half_life)
    return round(decay, 6)


def memory_relevance(
    row: MemoryItem,
    query: str,
    *,
    q_vec: Sequence[float] | None = None,
    q_tokens: Sequence[str] | None = None,
    q_axes: dict[int, float] | None = None,
) -> float:
    clean_q = (query or "").strip()
    if not clean_q:
        return 0.70 if row.mtype in _IDENTITY_ANCHOR_TYPES else 0.55

    vec_q = list(q_vec) if q_vec is not None else embed_text_256(clean_q)
    toks_q = list(q_tokens) if q_tokens is not None else extract_query_tokens(clean_q)
    axes_q = q_axes if q_axes is not None else active_concept_axes(clean_q)

    content = str(row.content or "")
    content_low = content.casefold()
    vec_m = embed_text_256(content)
    dense_sim = max(0.0, cosine_similarity(vec_q, vec_m))

    tok_cov = 0.0
    if toks_q:
        hits = sum(1 for tok in toks_q if tok in content_low)
        tok_cov = min(1.0, hits / max(1, min(len(toks_q), 4)))

    axes_m = active_concept_axes(content_low)
    shared_axes = set(axes_q) & set(axes_m)
    concept_cov = 0.0
    denom = sum(axes_q.values()) if axes_q else 0.0
    if shared_axes and denom > 1e-12:
        concept_cov = sum(min(axes_q[a], axes_m[a]) for a in shared_axes) / denom

    raw_rel = 0.45 * dense_sim + 0.35 * tok_cov + 0.40 * concept_cov
    # Preserve a mild baseline floor for core identity memories (`CareerGoal` / `Preference`)
    floor = 0.26 if row.mtype in _IDENTITY_ANCHOR_TYPES else 0.12
    if raw_rel > 0.05:
        return round(min(1.0, 0.22 + raw_rel), 6)
    return round(floor, 6)


def score_memory_item(
    row: MemoryItem,
    query: str = "",
    *,
    now: datetime | None = None,
    q_vec: Sequence[float] | None = None,
    q_tokens: Sequence[str] | None = None,
    q_axes: dict[int, float] | None = None,
) -> float:
    rel = memory_relevance(row, query, q_vec=q_vec, q_tokens=q_tokens, q_axes=q_axes)
    imp = memory_importance(row)
    dec = memory_time_decay(row, now=now)
    return round(rel * imp * dec, 6)


def rank_memories_hybrid(
    rows: Sequence[MemoryItem],
    query: str = "",
    *,
    now: datetime | None = None,
) -> list[tuple[MemoryItem, float]]:
    """Rank `MemoryItem`s by `Relevance × Importance × TimeDecay` (tie-breaking by `id DESC`)."""
    if not rows:
        return []
    clean_q = (query or "").strip()
    q_vec = embed_text_256(clean_q) if clean_q else None
    q_tokens = extract_query_tokens(clean_q) if clean_q else None
    q_axes = active_concept_axes(clean_q) if clean_q else None
    ref_now = now or datetime.now(timezone.utc)

    scored = [
        (
            row,
            score_memory_item(
                row,
                clean_q,
                now=ref_now,
                q_vec=q_vec,
                q_tokens=q_tokens,
                q_axes=q_axes,
            ),
        )
        for row in rows
    ]
    scored.sort(key=lambda pair: (pair[1], pair[0].id or 0), reverse=True)
    return scored
