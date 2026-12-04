# CareerPilot Industrial Agent RSI Platform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the 4-milestone industrial Agent Recursive Self-Improvement (RSI) platform (M1 Full-Chain Telemetry + Explicit/Implicit Feedback + G11 Cross-Process Worker Metrics, M2 100% Async Online Judge, M3 Low-Intrusion Tier-1 Canary + Tier-2 Watchdog Auto-Rollback + `/dev/telemetry` RSI Lab Tab, M4 Anti-Fake Offline Eval Gate + Local Zero-Secret CLI + Antigravity RSI Skill + Dual Ledger).

**Architecture:** All new RSI backend logic lives in a modular `server/app/ai/rsi/` package with Expand-Contract idempotent SQL migrations, fail-open runtime hooks, and zero business-code dual-path branching for Tier 2 changes. Frontend changes (M1 Chat Feedback Bar & M3 RSI Lab Tab) pass Figma design review in file `Hs6iSCHD6qytkFfjo9aKDJ` before coding.

**Tech Stack:** FastAPI, SQLAlchemy Async + PostgreSQL (`pgvector:pg16`), Pydantic v2, Prometheus Client, React 18 + TypeScript + Vite, PowerShell 5.1/7 (ECS rollback), pytest + node:test.

---

## Milestone 1: Full-Chain Telemetry, User Feedback & Cross-Process Worker Metrics (`G11`)

### Task 1.1: DB Migration, ORM Models & Attribution Context (`ai/rsi/context.py`)
**Files:**
- Create: `server/migrations/20261204_rsi_m1_telemetry_feedback.sql`
- Create: `server/app/models/rsi.py`
- Create: `server/app/ai/rsi/__init__.py`, `server/app/ai/rsi/context.py`
- Modify: `server/app/models/metric.py`, `server/app/models/trace.py`, `server/app/models/system_diagnostic.py`, `server/app/models/__init__.py`
- Modify: `server/app/platform/runtime/failure_signals.py` (add `RSI_FEEDBACK`, `RSI_EVAL`, `RSI_JUDGE_FUSE`, `RSI_OVERRIDE`, `RSI_WATCHDOG`)
- Test: `server/tests/test_rsi_m1_telemetry_feedback.py`

- [ ] Add idempotent Expand-Contract migration creating nullable `release_sha`, `experiment_id`, `variant` columns & indexes on `agent_metrics`, `traces`, `system_diagnostics`, plus `message_feedback` and `worker_metric_rollups` tables.
- [ ] Add `MessageFeedback`, `WorkerMetricRollup` ORM models in `server/app/models/rsi.py` and export from `server/app/models/__init__.py`.
- [ ] Implement `get_release_sha()`, `RsiAttribution`, `current_rsi_attribution()`, and `bind_rsi_attribution()` in `server/app/ai/rsi/context.py`.
- [ ] Wire `current_rsi_attribution()` into `write_agent_metric()` (`ai/llm/adapter/telemetry_sink.py`), `start_trace()` (`ai/telemetry/tracing.py`), and `record_diagnostic()` (`ai/telemetry/diagnostics.py`).

### Task 1.2: Main Agent Diagnostics, RAG/ReAct Telemetry & Ops Aggregations
**Files:**
- Modify: `server/app/models/system_diagnostic.py` (add `CATEGORY_STUDY_CHAT`, `CATEGORY_RAG_MISS`, `CATEGORY_ROUTING_LOW_CONF`)
- Modify: `server/app/ai/rag/pipeline.py` (preserve compact `rag_diagnostics` summary on return dict without changing public API shape)
- Modify: `server/app/domains/study/chat/otel_persistence.py` & `server/app/domains/study/chat/service.py` (persist `react_stop_reason`, `react_rounds_used`, `react_tool_calls`, `rag_diagnostics`; emit 4-layer `study_chat` diagnostic on failure / budget exhaustion / tool error)
- Modify: `server/app/ai/harness/routing/router.py` (emit `routing_low_conf` diagnostic when `clarification_gate` or confidence < 0.55)
- Modify: `server/app/domains/assessment/worker/executor.py` (emit `exam_scoring` diagnostic on failure / needs_review / fallback)
- Modify: `server/app/ai/telemetry/analytics/attribution.py` (update legacy `services/` paths to `ai/` & `domains/`; add deterministic rules for `study_chat`, `exam_scoring`, `rag_miss`, `routing_low_conf`)
- Modify: `server/app/ai/telemetry/analytics/aggregations.py` & `exporters.py` (add `trajectory`, `feedback`, `by_release_sha` export slices)
- Modify: `server/app/api/v1/ops.py` (add `by_prompt_version`, `by_release_sha` in `_agent_block`, plus `_trajectory_block` and `_feedback_block` in `/ops/metrics/summary`)

### Task 1.3: Cross-Process Worker Prometheus Rollups (`G11`)
**Files:**
- Modify: `server/app/ai/telemetry/metrics.py` (add worker rollup accumulators, `flush_worker_metric_rollups(session, worker_id)`, and `refresh_worker_llm_metrics(session)` inside `render_prometheus_metrics`)
- Modify: `server/app/entrypoints/workers/project_worker/loop.py` (enable worker rollup accumulation and flush periodically + on drain)
- Test: `server/tests/test_rsi_m1_telemetry_feedback.py`

### Task 1.4: Message Feedback API, Figma Review & Frontend M1 UI
**Files:**
- Figma: `Hs6iSCHD6qytkFfjo9aKDJ` (`02 · Chat Workspace`) — create & visually verify `MessageFeedbackBar` component before editing `web/`
- Modify: `server/app/api/v1/study_chat.py` (add `POST /study/sessions/{session_id}/messages/{message_id}/feedback` + include `feedback` in `message_item`)
- Create: `web/src/interview/chat/MessageFeedbackBar.tsx`
- Modify: `web/src/interview/chat/ChatWorkspace.tsx` & `web/src/interview/chat/chat.css` (mount `<MessageFeedbackBar />` in `ia-minimal-reply-footer`; emit implicit signals `chat.regenerate`, `chat.stop_stream`, `chat.quick_reask`, `mock.abandon`)
- Modify: `web/src/api/devTelemetry.ts` & `web/src/interview/dev/DevTelemetryPage.tsx` (surface KV-Cache, Trajectory, Feedback, `by_release_sha` in Overview & export slices)
- Test: `web/tests/rsi-m1-feedback-and-telemetry.test.mjs`

- [ ] Run backend isolated pytest + frontend tests + typecheck and commit M1 cleanly.

---

## Milestone 2: 100% Async Online Sampling Judge Engine

### Task 2.1: Online Judge Migration, ORM Models & Config
**Files:**
- Create: `server/migrations/20261204_rsi_m2_online_judge.sql`
- Modify: `server/app/models/rsi.py` & `server/app/models/__init__.py` (`RsiEvalJob`, `RsiOnlineEval`)
- Modify: `server/app/config.py` (`rsi_online_judge_enabled`, `rsi_judge_provider/model/base_url/api_key`, `rsi_judge_hourly_max_calls`, `rsi_judge_daily_max_cny`)

### Task 2.2: Online Judge Service, Structured Rubrics & Runaway Fuse
**Files:**
- Create: `server/app/ai/rsi/online_judge.py`
- Modify: `server/app/domains/study/chat/service.py` (enqueue `study_chat` job on completion)
- Modify: `server/app/domains/assessment/live_tasks/persistence.py` (enqueue `exam_generation` job on completion)
- Modify: `server/app/domains/assessment/worker/executor.py` (enqueue `exam_scoring` job on publish)
- Modify: `server/app/entrypoints/workers/project_worker/loop.py` (low-priority claim & execute `process_next_rsi_eval_job`)
- Modify: `server/app/ai/telemetry/alerts/observers.py` (add `rsi_judge_fuse` monitor)
- Test: `server/tests/test_rsi_m2_online_judge.py` (covers idempotent enqueue, single-call structured rubric parsing for all 3 targets, heterogeneous config & `same_family_judge` flag, runaway hourly/daily fuse tripping to `SKIPPED_FUSE`, low-score diagnostic mirror)

- [ ] Run backend isolated pytest and commit M2 cleanly.

---

## Milestone 3: Low-Intrusion Canary Control Plane, Watchdog Auto-Rollback & RSI Lab UI

### Task 3.1: Experiment Control Plane DB & Tier 1 Zero-Business-Intrusion Overrides
**Files:**
- Create: `server/migrations/20261204_rsi_m3_experiments_watchdog.sql`
- Modify: `server/app/models/rsi.py` & `server/app/models/__init__.py` (`RsiExperiment`, `RsiExperimentEvent`)
- Create: `server/app/ai/rsi/overrides.py` (15s TTL cache, deterministic `sha256(exp_id:workspace_id) % 100` bucketing, `DEV_ONLY` developer/owner gate, `resolve_prompt_override`, `resolve_react_budget`, `resolve_rag_overrides`)
- Modify: `server/app/ai/llm/prompts/registry.py`, `server/app/domains/study/chat/streaming.py`, `server/app/ai/rag/knowledge_v2.py` (wire the 3 narrow Tier 1 hooks)

### Task 3.2: Watchdog Auto-Rollback, Attribution, Incremental Pull API & ECS Rollback Scripts
**Files:**
- Create: `server/app/ai/rsi/attribution.py` (Control vs Canary & Release SHA cohort metrics aggregator)
- Create: `server/app/ai/rsi/bad_cases.py` (redacted low-score/failed/thumbs-down bad case extractor)
- Create: `server/app/ai/rsi/watchdog.py` (sliding-window guardrail evaluator, Tier 1 millisecond DB rollback, Tier 2 `rollback-release.ps1` invocation, standalone CLI `python -m app.ai.rsi.watchdog --once`)
- Modify: `server/app/ai/telemetry/alerts/observers.py` (register `rsi_guardrail` monitor)
- Modify: `server/app/api/v1/ops.py` (add `GET /ops/rsi/overview`, `GET/POST /ops/rsi/experiments`, `POST /ops/rsi/experiments/{id}/transition`, `GET /ops/rsi/pull`)
- Create: `deploy/ops/write-release-meta.ps1`, `deploy/ops/rollback-release.ps1` (supports `-DryRun` and safe backup swap without touching DB)
- Test: `server/tests/test_rsi_m3_canary_watchdog.py` (deterministic bucketing, DEV_ONLY isolation, Tier 1 instant rollback, Tier 2 rollback script dry-run & isolated temp-dir restore test, `/ops/rsi/pull` cursor & redaction)

### Task 3.3: Figma Review & `/dev/telemetry` RSI Experiment Lab Tab UI
**Files:**
- Figma: `Hs6iSCHD6qytkFfjo9aKDJ` (`07 · Developer Telemetry Console`) — design & visually inspect `07.4 · RSI Experiment Lab & Online Judge` before coding
- Create: `web/src/interview/dev/RsiLabTab.tsx`
- Modify: `web/src/api/devTelemetry.ts`, `web/src/interview/dev/DevTelemetryPage.tsx`, `web/src/interview/dev/devTelemetry.css` (add 4th tab `rsi`, render Online Judge 4D cards, Control vs Canary experiment cards with Promote/Rollback actions, low-score Bad Case drilldown)
- Test: `web/tests/rsi-m3-lab-tab.test.mjs`

- [ ] Run backend isolated pytest + frontend tests + typecheck and commit M3 cleanly.

---

## Milestone 4: Anti-Fake Offline Eval Gate, Local CLI, Antigravity Skill & Ledger

### Task 4.1: Anti-Fake Offline Eval Gate & Dev/Blind Regression Scaffolding
**Files:**
- Create: `server/acceptance/rsi_gate.py` (`real_llm_only=true` enforcement, `NOT_ELIGIBLE` rejection of `selftest`/`synthetic_transport`/`llm_calls==0`, SHA-256 blind manifest check, blind-detail redaction, Pareto & ¥5 cost cap)
- Create: `server/acceptance/rsi_regression/dev/cases.jsonl` (seed redacted regression cases)
- Create: `server/acceptance/rsi_regression/blind/cases.jsonl` & `manifest.sha256`
- Test: `server/tests/test_rsi_m4_gate_and_cli.py`

### Task 4.2: Local Zero-Secret CLI, Antigravity RSI Skill & Git Ledger
**Files:**
- Create: `scripts/rsi/rsi_cli.py` (`pull`, `triage`, `promote-badcase`, `gate`, `experiment`, `ledger`; zero hardcoded secrets)
- Create: `.agents/skills/rsi-flywheel/SKILL.md` (6-step single-variable SOP, cooldown enforcement, PR & human-approval gate)
- Create: `docs/rsi/README.md`, `docs/rsi/ledger.jsonl`
- Test: `server/tests/test_rsi_m4_gate_and_cli.py` (end-to-end mock HTTP pull + triage cooldown filtering + promote-badcase redaction/dedup + ledger append + gate anti-fake/blind-isolation/budget-cap checks)

- [ ] Run complete backend & frontend verification suite (`pytest` + `npm test` + `typecheck` + `build` + rollback dry-run) and commit M4 cleanly.
