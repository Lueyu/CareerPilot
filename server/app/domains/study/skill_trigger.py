"""Three-tier natural-language Skill Trigger engine (Regex + Vector + Flash LLM) for all 11 built-in skills.

Priority order (unified with Study Chat & NL Config Control Plane):
1. Explicit `/command` or UI-selected `active_skills` (handled before this module)
2. Ongoing multi-turn state (`workflow` / persisted `grill_state` / non-explain explicit action)
3. Three-tier NL auto-trigger:
   - Tier 1 (0ms): Negative guards (underspecified, multi-skill hesitation, NL Config Control Plane,
     concept-definition traps) -> high-precision regex rules for all 11 skills.
   - Tier 2 (~10ms): Local ONNX `bge-small-zh-v1.5` semantic prototype cosine similarity.
     Chinese utterances: `top1 >= 0.80` & `margin >= 0.06` direct trigger; `< 0.50` fast reject;
     gray zone `[0.50, 0.80)` or low margin escalates to Tier 3. Mostly-ASCII/English utterances
     escalate directly to Tier 3 (since `bge-small-zh` has lower English cosine baselines).
   - Tier 3 (Flash LLM, `thinking="disabled"`, bounded LRU+TTL cache): structured classification
     activating a skill ONLY when `skill_id is not None and confidence >= 0.75`.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
import logging
import os
import re
import threading
import time
from typing import Any, Literal
from uuid import uuid4

from app.ai.llm.adapter import AgentAdapter, prompt_messages
from app.ai.llm.billing import BillingScope, BudgetPolicyError
from app.ai.rag.providers import EmbeddingProvider, cosine_similarity, get_embedding_provider
from app.domains.study.skill_trigger_spec import (
    CONFIG_CONTROL_GUARD_RE,
    CONCEPT_TRAP_GUARD_RE,
    FLASH_CONFIDENCE_FLOOR,
    FLASH_SKILL_TRIGGER_SYSTEM,
    FlashSkillTriggerClassification,
    MULTI_SKILL_HESITATION_RE,
    SKILL_DOMAIN_CUE_BOOSTS,
    SKILL_TRIGGER_VERSION,
    SKILL_VECTOR_PROTOTYPES,
    TIER1_SKILL_RULES,
    UNDERSPECIFIED_GUARD_RE,
    VECTOR_DIRECT_THRESHOLD,
    VECTOR_GRAY_FLOOR,
    VECTOR_MARGIN_MIN,
)

logger = logging.getLogger(__name__)

TRIGGER_CACHE_MAX_ENTRIES = 512
TRIGGER_CACHE_TTL_SECONDS = 600.0
_WS_COLLAPSE_RE = re.compile(r"\s+")

TriggerTier = Literal[
    "negative_guard",
    "config_control_guard",
    "regex_rule",
    "vector_prototype",
    "vector_reject",
    "vector_gray_no_llm",
    "flash_llm",
    "flash_llm_cache",
    "flash_llm_none",
    "flash_llm_below_threshold",
]


@dataclass(frozen=True)
class SkillTriggerDecision:
    skill_id: str | None
    tier_used: TriggerTier
    confidence: float
    matched_rule_id: str | None = None
    rationale: str = ""
    cache_hit: bool = False
    route_mode: str = "deterministic"
    top_vector_skill: str | None = None
    top_vector_score: float | None = None
    second_vector_score: float | None = None
    elapsed_ms: float = 0.0
    usage: dict[str, int] | None = None

    def to_trace(self) -> dict[str, Any]:
        return {
            "version": SKILL_TRIGGER_VERSION,
            "skill_id": self.skill_id,
            "tier_used": self.tier_used,
            "route_mode": self.route_mode,
            "confidence": round(self.confidence, 4),
            "matched_rule_id": self.matched_rule_id,
            "cache_hit": self.cache_hit,
            "top_vector_skill": self.top_vector_skill,
            "top_vector_score": round(self.top_vector_score, 4) if self.top_vector_score is not None else None,
            "second_vector_score": round(self.second_vector_score, 4) if self.second_vector_score is not None else None,
            "elapsed_ms": round(self.elapsed_ms, 2),
            "rationale": self.rationale[:200],
        }


class _TriggerDecisionCache:
    """Bounded thread-safe TTL + LRU cache for Tier-3 Flash LLM skill trigger decisions."""

    def __init__(self, *, max_entries: int = TRIGGER_CACHE_MAX_ENTRIES, ttl_seconds: float = TRIGGER_CACHE_TTL_SECONDS) -> None:
        self._max_entries = max(1, int(max_entries))
        self._ttl_seconds = max(0.0, float(ttl_seconds))
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, tuple[float, SkillTriggerDecision]] = OrderedDict()

    def get(self, key: str) -> SkillTriggerDecision | None:
        now = time.monotonic()
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                return None
            expires_at, decision = item
            if now >= expires_at:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return decision

    def put(self, key: str, decision: SkillTriggerDecision) -> None:
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            self._entries[key] = (expires_at, decision)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_TRIGGER_CACHE = _TriggerDecisionCache()
_PROTO_LOCK = threading.Lock()
_PROTO_CACHE: dict[str, list[tuple[str, list[list[float]]]]] = {}


def clear_skill_trigger_cache() -> None:
    """Reset process-level Tier-3 LLM cache (used in unit tests and benchmarks)."""
    _TRIGGER_CACHE.clear()


def _normalize_query(text: str) -> str:
    return _WS_COLLAPSE_RE.sub(" ", (text or "").strip())


def _is_mostly_ascii(text: str) -> bool:
    non_space = [ch for ch in text if not ch.isspace()]
    if not non_space:
        return False
    ascii_letters = sum(1 for ch in non_space if ("a" <= ch.lower() <= "z"))
    cjk_chars = sum(1 for ch in non_space if "\u4e00" <= ch <= "\u9fff")
    return ascii_letters >= 6 and cjk_chars == 0


def _is_http_embedding_provider(provider: EmbeddingProvider) -> bool:
    cls_name = type(provider).__name__.lower()
    if "onnx" in cls_name or "fastembed" in cls_name:
        return False
    if any(k in cls_name for k in ("http", "openai", "siliconflow", "remote")) or bool(getattr(provider, "base_url", None)):
        return True
    return os.environ.get("RAG_EMBEDDING_PROVIDER", "").strip().lower() in {"http", "siliconflow"}


def _get_prototype_vectors(provider: EmbeddingProvider) -> list[tuple[str, list[list[float]]]]:
    key = f"{type(provider).__name__}:{getattr(provider, 'model_id', '')}:{getattr(provider, 'dimensions', 0)}"
    with _PROTO_LOCK:
        cached = _PROTO_CACHE.get(key)
        if cached is not None:
            return cached
    flat_texts: list[str] = []
    spans: list[tuple[str, int, int]] = []
    for skill_id, phrases in SKILL_VECTOR_PROTOTYPES:
        start = len(flat_texts)
        flat_texts.extend(phrases)
        spans.append((skill_id, start, len(flat_texts)))
    vecs = provider.embed_documents_sync(flat_texts)
    grouped = [(sid, vecs[s:e]) for sid, s, e in spans]
    with _PROTO_LOCK:
        _PROTO_CACHE[key] = grouped
    return grouped


def _score_vector_prototypes_sync(query: str) -> list[tuple[str, float]]:
    try:
        provider: EmbeddingProvider | None = get_embedding_provider()
    except Exception:
        provider = None
    scores: dict[str, float] = {}
    if provider is not None and not _is_http_embedding_provider(provider):
        q_vec = provider.embed_query_sync(query[:400])
        if q_vec:
            proto_groups = _get_prototype_vectors(provider)
            for skill_id, p_vecs in proto_groups:
                best_cos = max((cosine_similarity(q_vec, pv) for pv in p_vecs), default=0.0)
                # Mirror B10 `vector_tier.py` bge-small-zh-v1.5 calibration: map raw cosine
                # [0.53, 0.83] -> [0.0, 0.88] so ordinary concept/applied Q&A stays below 0.55.
                scores[skill_id] = min(0.88, max(0.0, (float(best_cos) - 0.53) / 0.30))

    for skill_id, pat, boost in SKILL_DOMAIN_CUE_BOOSTS:
        if pat.search(query):
            scores[skill_id] = min(0.95, max(scores.get(skill_id, 0.0), 0.28) + boost)

    if not scores:
        return []
    scored = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return scored


async def score_skill_vector_prototypes(query: str) -> list[tuple[str, float]]:
    """Score normalized query against all 11 canonical skill prototypes via local ONNX embeddings."""
    return await asyncio.to_thread(_score_vector_prototypes_sync, query)


def match_tier1_skill_trigger(question: str) -> SkillTriggerDecision | None:
    """Run 0ms Tier-1 negative guards and high-precision positive regex rules."""
    t0 = time.perf_counter()
    clean_q = _normalize_query(question)
    if not clean_q or len(clean_q) < 2:
        return SkillTriggerDecision(
            skill_id=None,
            tier_used="negative_guard",
            confidence=1.0,
            matched_rule_id="underspecified:empty",
            rationale="Empty or too-short utterance.",
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )
    if UNDERSPECIFIED_GUARD_RE.match(clean_q):
        return SkillTriggerDecision(
            skill_id=None,
            tier_used="negative_guard",
            confidence=1.0,
            matched_rule_id="underspecified:greeting_or_pronoun",
            rationale="Greeting or underspecified utterance yields to free chat / clarification.",
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )
    if MULTI_SKILL_HESITATION_RE.search(clean_q):
        return SkillTriggerDecision(
            skill_id=None,
            tier_used="negative_guard",
            confidence=0.95,
            matched_rule_id="underspecified:multi_skill_hesitation",
            rationale="Explicit multi-workflow hesitation yields to clarification gate.",
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )
    # Check pure NL Config Control Plane guard BEFORE positive rules so settings/theme/model/feedback
    # turns are NEVER hijacked into coaching skills.
    if CONFIG_CONTROL_GUARD_RE.search(clean_q):
        # Allow genuine /profile dossier extraction or /jd calibration if explicitly requested alongside GitHub/JD.
        has_explicit_skill_override = any(
            pat.search(clean_q) for sid, _rid, pat in TIER1_SKILL_RULES if sid in ("jd", "plan", "profile")
        )
        if not has_explicit_skill_override:
            return SkillTriggerDecision(
                skill_id=None,
                tier_used="config_control_guard",
                confidence=0.98,
                matched_rule_id="yield_to_nl_config_control_plane",
                rationale="Pure configuration control request yields to NL Config Control Plane.",
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

    # Check high-precision positive rules first before broad concept traps?
    # No: pure concept-definition questions ("什么是 STAR 原则？", "unittest.mock 怎么用？") must be blocked
    # unless an explicit actionable skill rule matches (e.g. "帮我用 STAR 法则改写这段项目").
    for skill_id, rule_id, pattern in TIER1_SKILL_RULES:
        if pattern.search(clean_q):
            return SkillTriggerDecision(
                skill_id=skill_id,
                tier_used="regex_rule",
                confidence=1.0,
                matched_rule_id=rule_id,
                rationale=f"Matched high-precision Tier-1 regex rule ({rule_id}).",
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

    if CONCEPT_TRAP_GUARD_RE.search(clean_q):
        return SkillTriggerDecision(
            skill_id=None,
            tier_used="negative_guard",
            confidence=0.98,
            matched_rule_id="concept_definition_trap",
            rationale="Pure conceptual/definition query yields to normal coaching Q&A.",
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )
    return None


async def resolve_nl_skill_trigger(
    question: str,
    *,
    workspace_id: int | None = None,
    billing_scope: BillingScope | None = None,
    flash_llm_config: dict[str, Any] | None = None,
    flash_config_loader: Callable[[], Awaitable[dict[str, Any] | None]] | None = None,
    enable_vector_tier: bool = True,
    use_cache: bool = True,
    adapter_factory: Callable[[], Any] | None = None,
) -> SkillTriggerDecision:
    """Resolve natural-language skill activation through Tier-1 Regex -> Tier-2 Vector -> Tier-3 Flash LLM."""
    t0 = time.perf_counter()
    clean_q = _normalize_query(question)

    # Tier 1: 0ms deterministic negative guards + high-precision positive regex rules
    t1 = match_tier1_skill_trigger(clean_q)
    if t1 is not None:
        return t1

    # Tier 2: ~10ms local ONNX semantic prototype scoring (Chinese utterances)
    top_skill: str | None = None
    top_score: float | None = None
    second_score: float | None = None
    escalate_to_llm = True

    if enable_vector_tier:
        try:
            ranked = await score_skill_vector_prototypes(clean_q)
            if ranked:
                top_skill, top_score = ranked[0]
                second_score = ranked[1][1] if len(ranked) > 1 else 0.0
                margin = top_score - second_score
                if top_score >= VECTOR_DIRECT_THRESHOLD and margin >= VECTOR_MARGIN_MIN:
                    return SkillTriggerDecision(
                        skill_id=top_skill,
                        tier_used="vector_prototype",
                        confidence=round(min(0.99, top_score), 4),
                        matched_rule_id=f"vector:{top_skill}",
                        rationale=f"High-confidence local vector match ({top_score:.3f}, margin {margin:.3f}).",
                        route_mode="vector_direct",
                        top_vector_skill=top_skill,
                        top_vector_score=top_score,
                        second_vector_score=second_score,
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    )
                if top_score < VECTOR_GRAY_FLOOR:
                    return SkillTriggerDecision(
                        skill_id=None,
                        tier_used="vector_reject",
                        confidence=round(1.0 - top_score, 4),
                        matched_rule_id="vector:below_gray_floor",
                        rationale=f"Below vector gray floor ({top_score:.3f} < {VECTOR_GRAY_FLOOR}).",
                        route_mode="vector_reject",
                        top_vector_skill=top_skill,
                        top_vector_score=top_score,
                        second_vector_score=second_score,
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    )
                escalate_to_llm = True
            else:
                # HTTP/disabled ONNX provider + no generic skill-family cue matched -> fast-reject
                # ordinary Q&A without an extra Flash LLM round-trip.
                return SkillTriggerDecision(
                    skill_id=None,
                    tier_used="vector_reject",
                    confidence=0.9,
                    matched_rule_id="vector:no_cue_no_onnx",
                    rationale="No skill-family cue matched while local ONNX embeddings are disabled.",
                    route_mode="vector_reject",
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                )
        except Exception as exc:
            logger.warning("skill_trigger vector tier failed (%s); escalating to Tier-3", type(exc).__name__)
            escalate_to_llm = True

    # Tier 3: Flash LLM structured classifier (thinking=disabled, LRU+TTL cache, confidence >= 0.75)
    cache_key = clean_q.casefold()
    if escalate_to_llm and use_cache:
        cached = _TRIGGER_CACHE.get(cache_key)
        if cached is not None:
            return replace(
                cached,
                tier_used="flash_llm_cache" if cached.skill_id else cached.tier_used,
                cache_hit=True,
                route_mode="live_llm_cache",
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

    effective_cfg = flash_llm_config
    if effective_cfg is None and flash_config_loader is not None:
        try:
            effective_cfg = await flash_config_loader()
        except BudgetPolicyError as exc:
            if getattr(exc, "code", "") == "RECOVERY_QUARANTINED":
                raise
            logger.warning("skill_trigger flash_config_loader budget error (%s)", exc.code)
        except Exception as exc:
            logger.warning("skill_trigger flash_config_loader failed (%s)", type(exc).__name__)

    if not (
        effective_cfg
        and effective_cfg.get("api_key")
        and effective_cfg.get("base_url")
        and effective_cfg.get("model")
    ):
        return SkillTriggerDecision(
            skill_id=None,
            tier_used="vector_gray_no_llm",
            confidence=0.0,
            matched_rule_id="no_flash_llm_config",
            rationale="Vector gray zone with no Flash LLM config; fail-closed to avoid false triggers.",
            route_mode="offline_fallback",
            top_vector_skill=top_skill,
            top_vector_score=top_score,
            second_vector_score=second_score,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )

    effective_scope = billing_scope
    if effective_scope is None and workspace_id is not None:
        effective_scope = BillingScope(workspace_id, f"skill_trigger:{uuid4().hex[:12]}")
    req_timeout = float(effective_cfg.get("timeout") or 6.0)
    call_cfg = {
        **effective_cfg,
        "output_limit": int(effective_cfg.get("output_limit") or 120),
        "thinking": "disabled",
    }
    try:
        adapter = adapter_factory() if adapter_factory is not None else AgentAdapter()
        structured = await asyncio.wait_for(
            adapter.complete_structured(
                prompt_messages(FLASH_SKILL_TRIGGER_SYSTEM, clean_q[:600]),
                FlashSkillTriggerClassification,
                cfg=call_cfg,
                repair_shots=0,
                timeout=req_timeout,
                stream=False,
                billing_scope=effective_scope,
                prompt_bundle="study_chat.nl_skill_trigger",
            ),
            timeout=req_timeout + 1.0,
        )
        usage_dict = dict(getattr(structured, "usage", None) or {}) or None
        if structured.ok and isinstance(structured.parsed, FlashSkillTriggerClassification):
            parsed: FlashSkillTriggerClassification = structured.parsed
            if parsed.skill_id is not None and parsed.confidence >= FLASH_CONFIDENCE_FLOOR:
                decision = SkillTriggerDecision(
                    skill_id=parsed.skill_id,
                    tier_used="flash_llm",
                    confidence=round(parsed.confidence, 4),
                    matched_rule_id=f"flash:{parsed.skill_id}",
                    rationale=parsed.rationale,
                    route_mode="live_llm",
                    top_vector_skill=top_skill,
                    top_vector_score=top_score,
                    second_vector_score=second_score,
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    usage=usage_dict,
                )
            elif parsed.skill_id is not None:
                decision = SkillTriggerDecision(
                    skill_id=None,
                    tier_used="flash_llm_below_threshold",
                    confidence=round(parsed.confidence, 4),
                    matched_rule_id=f"flash_below:{parsed.skill_id}",
                    rationale=f"Rejected {parsed.skill_id} ({parsed.confidence:.2f} < {FLASH_CONFIDENCE_FLOOR}): {parsed.rationale}",
                    route_mode="live_llm",
                    top_vector_skill=top_skill,
                    top_vector_score=top_score,
                    second_vector_score=second_score,
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    usage=usage_dict,
                )
            else:
                decision = SkillTriggerDecision(
                    skill_id=None,
                    tier_used="flash_llm_none",
                    confidence=round(parsed.confidence, 4),
                    matched_rule_id="flash:none",
                    rationale=parsed.rationale,
                    route_mode="live_llm",
                    top_vector_skill=top_skill,
                    top_vector_score=top_score,
                    second_vector_score=second_score,
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    usage=usage_dict,
                )
            if use_cache:
                _TRIGGER_CACHE.put(cache_key, decision)
            return decision
    except BudgetPolicyError as exc:
        if getattr(exc, "code", "") == "RECOVERY_QUARANTINED":
            raise
        logger.warning("skill_trigger flash LLM budget error (%s)", exc.code)
    except Exception as exc:
        logger.warning("skill_trigger flash LLM failed (%s)", type(exc).__name__)

    return SkillTriggerDecision(
        skill_id=None,
        tier_used="vector_gray_no_llm",
        confidence=0.0,
        matched_rule_id="flash_error_fallback",
        rationale="Flash LLM classification unavailable; fail-closed to no skill trigger.",
        route_mode="offline_fallback",
        top_vector_skill=top_skill,
        top_vector_score=top_score,
        second_vector_score=second_score,
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


__all__ = [
    "SKILL_TRIGGER_VERSION",
    "SkillTriggerDecision",
    "TriggerTier",
    "clear_skill_trigger_cache",
    "match_tier1_skill_trigger",
    "resolve_nl_skill_trigger",
    "score_skill_vector_prototypes",
]
