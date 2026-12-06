# Sub-project B: Industrial 3-Tier Autonomous Memory System Design

- **Date**: 2026-12-06
- **Branch**: `feat/autonomous-memory-and-chat-import`
- **Figma Reference**: https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=344-2 (`11.1` Dark `344:3`, `11.2` Light Ceramic Parity `344:185`, `11.4` Component Matrix `345:133`)

## 1. Root-Cause Problems Solved

1. **Regex-only post-turn extraction misses identity & routine context**: `conflict.py` only ran 5 interview-specific regex rules with zero LLM consolidation and no `Identity`/`StandingRule`/`WorkingFocus` taxonomy. Statements like `"我是王猎宇，我是这个系统的开发者"` produced 0 memories.
2. **Blocking HITL friction on every memory**: `propose_memory_candidate` was suppressed by prompt guidance ("only when explicitly asked") and required manual card approval for every routine preference/fact.
3. **Dead system-prompt injection & eviction vulnerability**: `channels.py`'s `<session_memory>` slot was dead code; all memories were appended to the tail of user `<context_materials>`, getting evicted first under `fit_c2_messages` context shrink.
4. **Uncommitted embedding backfill bug**: `ensure_memory_embeddings` executed `UPDATE memory_items` inside a read-only `_fetch_memory` session that never committed, recalculating and rolling back embeddings on every query.
5. **Missing tiers, TTL, manual add, and rollback**: No distinction between always-on global profile, long-term semantic memory, and decaying short-term working memory; no `POST /memory` endpoint; no atomic undo/rollback for superseded writes; inconsistent `freshness` updates on supersede.

## 2. Locked Product & Architecture Decisions

| Decision | Specification |
| --- | --- |
| 3-Tier Hierarchy | `core` (Global Core always-on, ≤ 500 tokens, injected into `system` prompt `<session_memory>` for KV-Cache stability & eviction immunity), `long_term` (semantic on-demand recall via pgvector + Cross-Encoder rerank), `short_term` (cross-session working memory with 14-day default TTL, auto-excluded upon expiry, auto-promoted to `long_term` at `mention_count >= 3`). |
| Expanded Taxonomy | Add `Identity` (default `core`), `StandingRule` (default `core`), `WorkingFocus` (default `short_term`, 14d TTL), `EpisodicNote` (default `long_term`) alongside existing `CareerGoal`, `Preference`, `LearningPreference`, `ProjectDecision`, `KnowledgeGapSignal`, `Feedback`. |
| Risk-Tiered Autonomy | User-writable types are written directly as `ACTIVE` (`source="AI_AUTO"` or `"USER"`) with atomic conflict superseding (`old.status='SUPERSEDED'`, `old.freshness='OUTDATED'`, `new.supersedes_id=old.id`). System-evidenced types (`LearningObservation`, `ProjectUnderstanding`, `ProjectIssue`, `TaskCompletion`, `BankReviewFeedback`) remain strictly protected from autonomous chat writes. |
| Dual Write Engine | **Engine 1 (In-Chat Tools)**: `memory_save`, `memory_update`, `memory_forget` (`AUTONOMOUS_MEMORY_WRITE` side-effect level) for immediate mid-turn handling of explicit statements/corrections. **Engine 2 (Post-Turn Consolidator)**: lightweight async LLM arbitrator (`ADD / UPDATE / MERGE / FORGET / NOOP` against Top-12 active memories) behind a zero-cost pure-question gate, with upgraded deterministic fallback when LLM is unavailable. |
| Transparency & Undo | Every autonomous write emits a structured `memory_event` persisted on `StudyMessage.coach["memory_events"]` and pushed over SSE. UI renders a subtle, collapsible `MemoryWritePill` beneath the reply with one-click `POST /memory/{id}/rollback` (dismisses new memory and atomically restores any superseded predecessor). |
| Embedding Write Purity | Embeddings (`embedding_json` + `embedding_512`) are persisted inside write transactions (`POST/PATCH/correct/confirm`, `memory_save`, `consolidate_turn_memories`). `GET /memory` remains 100% SQL read-only. |

## 3. Database Migration (`server/migrations/20261206_autonomous_3tier_memory.sql`)

Idempotent `ALTER TABLE memory_items`:
- `tier VARCHAR(24) NOT NULL DEFAULT 'long_term'`
- `slot_key VARCHAR(64) NULL` (backfilled from `meta->>'slot'`)
- `importance DOUBLE PRECISION NOT NULL DEFAULT 0.8`
- `expires_at TIMESTAMPTZ NULL`
- `mention_count INTEGER NOT NULL DEFAULT 1`
- `last_accessed_at TIMESTAMPTZ NULL`
- `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- Indexes: `(workspace_id, tier, status)`, partial `(workspace_id, slot_key) WHERE status='ACTIVE'`, partial `(workspace_id, expires_at) WHERE expires_at IS NOT NULL AND status='ACTIVE'`.

## 4. API Contract (`server/app/api/v1/memory.py`)

- `GET /memory` — strictly read-only; returns enriched items (`tier`, `slot_key`, `importance`, `expires_at`, `mention_count`, `updated_at`, `supersedes_id`, `superseded_by`) + `core_budget: { used_tokens, limit_tokens: 500 }`.
- `POST /memory` — manual direct creation (`mtype`, `content`, `tier`, optional `slot_key`, `ttl_days`) -> immediate `ACTIVE` + persisted embedding.
- `PATCH /memory/{item_id}` — edit content (atomic supersede if changed), switch `tier` (`core` / `long_term` / `short_term`), promote short-term to long-term (`expires_at=NULL`), or extend `ttl_days`.
- `POST /memory/{item_id}/rollback` — dismisses `item_id` and, if `supersedes_id` points to a `SUPERSEDED` row in the same workspace, restores that predecessor to `ACTIVE` + `freshness='CURRENT'`.

## 5. Frontend Components (`web/src/interview/chat/`)

- `MemoryWritePill.tsx`: Subtle pill under assistant messages displaying autonomous memory writes/updates with inline expand, rollback/undo, and drawer sync.
- `MemoryPanel.tsx`: Upgraded 3-tier drawer matching Figma `11.1`/`11.2` with tier tabs (`全部 / 全局常驻 / 短期工作 / 长期语义`), Global Core token budget bar, Short-Term TTL badge + `晋升长期`, Long-Term `置顶全局` + `回滚旧版`, and inline Quick Add form.

## 6. Verification Plan

- Backend isolated PostgreSQL suite (`server/tests/test_autonomous_3tier_memory.py` + `test_c5_bidirectional_memory.py` + `test_a6_memory_ranking.py` + `test_battle1_indexer_and_memory_vectors.py` + `test_c2_d6_context_memory.py`):
  - `"我是王猎宇，我是这个系统的开发者"` captured as `Identity` (`tier='core'`), immediately `ACTIVE`, injected into `system` prompt `<session_memory>`, never evicted on context shrink.
  - Dual-engine deduplication, conflict supersede, `POST /memory/{id}/rollback` atomic restoration, short-term TTL expiration & `mention_count >= 3` auto-promotion, write-time embedding persistence, `GET /memory` zero-write purity, and cross-workspace isolation.
- Frontend (`npm run typecheck`, `npm test`, `npm run build` + new tests for `MemoryWritePill` & 3-tier `MemoryPanel`).
