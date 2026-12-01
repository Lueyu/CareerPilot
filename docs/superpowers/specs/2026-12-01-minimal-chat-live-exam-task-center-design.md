# Minimal Chat Workspace, Resilient Streaming AI Live Exam & Global Task/Message Center Design

**Date**: 2026-12-01  
**Branch**: `feat/minimal-chat-live-exam-task-center`  
**Figma Reference**: https://www.figma.com/design/v7nfwfJVVxA3eEBgEg88MD (5 high-fidelity Obsidian V4 artboards: `5:6`, `5:175`, `5:329`, `6:257`, `6:446`)

---

## 1. Problem Statement & Root Cause

1. **Production Self-Deadlock in `POST /api/v1/exams`**:
   - `issue_exam()` (`server/app/api/v1/exams.py`) acquires `SELECT workspaces.id FROM workspaces WHERE workspaces.id = ws.id FOR UPDATE` and holds that row lock across `select_interview_paper()` -> `generate_ai_live_paper()` -> `llm_adapter.complete_structured()`.
   - Inside `llm_adapter.complete()`, `_record_metric()` opens a second independent `SessionLocal()` connection and inserts into `agent_metrics(workspace_id=ws.id)`. PostgreSQL's foreign-key check acquires `FOR KEY SHARE` on `workspaces(id=ws.id)`, which blocks indefinitely waiting on the first connection's `FOR UPDATE` lock while the first connection awaits `_record_metric()` in Python.
   - Result: every AI Live Exam click hangs forever until Nginx's 300s `504 Gateway Timeout`, leaving the transaction lock held and blocking all subsequent exam requests.
2. **Zero Visibility for Long-Running AI Generation**:
   - Even without the deadlock, synchronous `POST /api/v1/exams` blocks the UI with no stage progress, no streaming AI thinking/question feedback, no cancellation, and all-or-nothing rejection (if 18/20 questions pass validation and 2 fail, all 18 are discarded).
3. **Chat Workspace Chrome Bloat**:
   - `/chat` currently exposes 15+ persistent chrome controls (topbar duplicate avatar/signout, standalone memory/language controls, `InterviewBrief`, 4 starter cards, composer 3-mode segmented bar + 5 bottom pills, and 6 buttons beneath every reply).

---

## 2. Locked Product Decisions

| Decision | Specification |
| --- | --- |
| Deadlock Fix | Never hold `workspaces FOR UPDATE` (or any DB transaction lock) across LLM calls — fix both the synchronous `POST /exams` path and introduce the primary async `POST /api/v1/tasks/live-exam` (`202 Accepted`) path. |
| Concurrency Limit | Max **3** active (`queued`/`running`) AI Live Exam tasks per workspace; 4th concurrent request returns `429 TASK_CONCURRENCY_LIMIT`. |
| Dynamic Timeout | Adaptive to question count: **`max(120, target_count * 60)` seconds** (1 minute per question; e.g., 5Q = 300s, 20Q = 1200s). |
| Partial-Success Auto-Recovery | Generate in streaming batches (≤ 6 questions/batch to prevent 4096-token truncation), validate each question individually against `LiveExamQuestionSchema` + `question_snapshot()`, **retain all valid questions**, and automatically run up to **3 targeted fill-in/replacement rounds** for only the failed/missing question slots before failing closed. |
| Real-Time Thinking Transparency | Dual-layer progress: 5-step stage timeline (`preparing` -> `planning` -> `generating` -> `repairing` -> `persisting`) + live SSE stream displaying native `reasoning_content` (for reasoning models) and live parsed question/validation/repair logs (for standard models like `deepseek-chat`). |
| Chat Concurrency Boundary | Inline progress card in chat; Composer remains unlocked. If the user sends a new chat message while exam generation is running: auto-collapse the card into a 1-line background bar, display a clear system notice pill ("组卷任务已转入后台继续，完成后将在消息中心与本对话通知你"), and answer the new message normally. On completion, display an emerald "试卷已就绪 · 立即开考" card without forcibly navigating away. |
| Failure Fallback | When auto-recovery rounds are exhausted or upstream fails, surface structured `ErrorDetail` + one-click **重新生成** and **改用已审核题库立即开考** actions in both the chat card and Task Center. |
| Global Task & Message Center | Persisted `background_tasks` DB table (survives refresh; startup recovery marks crashed runs `failed` with `TASK_INTERRUPTED_BY_RESTART`), read-only aggregation of existing async jobs (exam scoring, project analysis, podcasts), and workspace-scoped structured error history (last 50 entries). Accessible via topbar pulse button opening a `420px` right slide-over drawer with list (`全部 / 进行中 / 报错`) and 2nd-level task detail drill-down. |
| Permanent Minimal Chat Mode | Permanently streamline `/chat` (no dual toolbar mode toggle): topbar keeps only `⌘K`, Task Center pulse trigger, and theme toggle; empty canvas keeps centered hero + Minimal Composer + 3 lightweight suggestion chips; Composer consolidates all tools into a single `+` / `/` trigger popover + natural-language intent; reply footer consolidates into `复制 / 存笔记 / 更多 ···`. |

---

## 3. Backend Design

### 3.1 Database Schema (`server/migrations/029_background_tasks.sql` + `server/app/models/background_task.py`)
Table `background_tasks`:
- `id VARCHAR(40) PRIMARY KEY`
- `workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE`
- `kind VARCHAR(40) NOT NULL DEFAULT 'ai_live_exam'`
- `status VARCHAR(24) NOT NULL DEFAULT 'queued'` (`queued`, `running`, `completed`, `failed`, `cancelled`)
- `title VARCHAR(200) NOT NULL`
- `origin_session_id INTEGER NULL`
- `result_exam_id INTEGER NULL`
- `target_count INTEGER NOT NULL DEFAULT 5`
- `completed_count INTEGER NOT NULL DEFAULT 0`
- `retry_round INTEGER NOT NULL DEFAULT 0`
- `max_retry_rounds INTEGER NOT NULL DEFAULT 3`
- `timeout_seconds INTEGER NOT NULL DEFAULT 300`
- `stage VARCHAR(32) NOT NULL DEFAULT 'preparing'`
- `progress_pct INTEGER NOT NULL DEFAULT 0`
- `model_name VARCHAR(120) NULL`
- `config_json JSONB NOT NULL DEFAULT '{}'::jsonb`
- `stages_json JSONB NOT NULL DEFAULT '[]'::jsonb`
- `thinking_log JSONB NOT NULL DEFAULT '[]'::jsonb`
- `error_detail JSONB NULL`
- `created_at TIMESTAMPTZ`, `started_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`, `finished_at TIMESTAMPTZ`
- Indexes on `(workspace_id, created_at DESC)` and `(workspace_id, status)`.

### 3.2 Streaming & Auto-Recovery Live Exam Engine (`server/app/services/live_exam_tasks.py`)
- In-memory registry `_ACTIVE_TASKS: dict[str, asyncio.Task]` and `_SUBSCRIBERS: dict[str, set[asyncio.Queue]]`.
- Incremental JSON object extractor scans streamed `on_content` deltas for completed question objects inside `"questions": [...]` to emit immediate per-question thinking progress events.
- `on_reasoning` callback captures throttled reasoning summaries (sanitized, bounded) for reasoning models.
- Batch planner chunks requested `target_mix` into batches of at most 6 questions each so every call stays safely below model output token limits.
- Each parsed item is validated via `LiveExamQuestionSchema` + `_build_question_from_live_item` + dry-run `question_snapshot(q)`. Valid items are retained immediately; invalid/missing slots are fed into up to `max_retry_rounds = 3` targeted repair/replacement rounds (passing already-accepted titles to prevent duplicates and sanitized failure diagnostics to fix format/rubric flaws).
- On full completion (`len(accepted) == target_count`), acquires a short-lived DB transaction (`workspaces FOR UPDATE` only during DB writes — zero LLM calls inside!) to persist `Question`, `Exam`, `ExamQuestion`, `Trace`, and marks `BackgroundTask` `completed` with `result_exam_id`.

### 3.3 Unified Task Center Endpoints (`server/app/api/v1/tasks.py`)
- `POST /api/v1/tasks/live-exam` (`202 Accepted`)
- `GET /api/v1/tasks` (workspace `BackgroundTask` rows + aggregated read-only `AssessmentRun`, `ProjectAnalysisJob`, `PodcastEpisode` items + `concurrency: { active, limit: 3 }`)
- `GET /api/v1/tasks/{task_id}`
- `GET /api/v1/tasks/{task_id}/stream` (SSE `text/event-stream`)
- `POST /api/v1/tasks/{task_id}/cancel`
- `POST /api/v1/tasks/{task_id}/retry` (`202 Accepted`)

### 3.4 Error Catalog Additions (`server/app/api/error_catalog.py`)
- `TASK_CONCURRENCY_LIMIT` (429)
- `TASK_INTERRUPTED_BY_RESTART` (503)
- `AI_LIVE_GENERATION_TIMEOUT` (504)
- `AI_LIVE_GENERATION_INVALID` (502, enriched with bilingual hint & fallback guidance)
- `AI_LIVE_LLM_UNCONFIGURED` (503, action -> `open_settings`)

---

## 4. Frontend Design

1. **`web/src/interview/tasks/TaskCenterContext.tsx`**:
   - Unified React context providing live tasks, concurrency quota (`active/3`), unread/active badge counts, SSE live stream subscriptions for running `ai_live_exam` tasks, drawer open/selected task state, and persistent workspace-scoped structured error log (`reportError`, `markAllRead`, `clearErrors`, max 50 items).
   - Wired into `web/src/api/client.ts` via an optional global error observer so API failures surface in the Message Center automatically.
2. **`web/src/interview/tasks/TaskCenterDrawer.tsx`**:
   - `420px` slide-over drawer matching Figma `6:257` & `6:446` (List + Detail drill-down + `<ErrorDetailModal>` integration + Retry + Switch-to-Audited-Bank fallback).
3. **`web/src/interview/tasks/InlineExamTaskCard.tsx`**:
   - Dual-mode component (`expanded` matching Figma `5:175` and `compact` + `ready` matching Figma `5:329`) rendered inside `ChatWorkspace` and `/exam`.
4. **Minimal Shell & Chat Refactor**:
   - `InterviewShell.tsx`: Wrap outlet with `TaskCenterProvider`, mount `TaskCenterDrawer`, streamline topbar to 3 right controls (`⌘K`, Task Center pulse trigger, theme toggle).
   - `Composer.tsx`: Permanent minimal layout — single `+` button opening the Unified Trigger Popover (plus `/` slash support) and clean send/stop button.
   - `ChatWorkspace.tsx`: Remove `InterviewBrief` & heavy starter cards; add lightweight 3-chip prompt suggestions; streamline reply footer to `复制 / 存笔记 / 更多 ···`; integrate `InlineExamTaskCard` + concurrent-message auto-collapse + system boundary notice banner.
   - `ExamConfiguration.tsx`: Submit `ai_live` via `POST /api/v1/tasks/live-exam` (`202`) and hand off immediately to the inline/global task stream (keeping `bank` / `catalog` / `library` / `interview_set` instant creation via `POST /exams`).

---

## 5. Verification Plan

1. **Backend Isolated Postgres Tests** (`server/tests/test_live_exam_tasks.py` + existing `test_exams.py`, `test_error_catalog_and_contract.py`, `test_readiness_deployment.py`):
   - Real-Postgres deadlock regression test (`POST /exams` with `source="ai_live"` + real `_record_metric`).
   - Async `POST /api/v1/tasks/live-exam` lifecycle: `202` -> streaming SSE events -> DB persistence -> `completed` with valid `Exam`.
   - Partial-success auto-recovery test: 1st round yields 4/6 valid + 2 invalid -> retains 4 valid -> round 2 regenerates only missing 2 -> completes with exact 6/6 valid mix!
   - Concurrency limit test: 3 active tasks succeed, 4th returns `429 TASK_CONCURRENCY_LIMIT`; cancelling 1 frees slot immediately.
   - Dynamic timeout calculation test (`max(120, count * 60)`).
   - Unified `GET /api/v1/tasks` aggregation & startup `recover_interrupted()` test.
2. **Frontend Verification**:
   - Update affected shell/chat/exam tests + add new `web/tests/minimal-chat-and-task-center.test.mjs` covering minimal topbar/composer, `+`/`/` trigger popover, inline live exam progress + concurrent message boundary auto-collapse + system notice, and Task Center drawer list/detail/error aggregation.
   - `npm run typecheck`, `npm test`, `npm run build` all 100% green.
3. **Live Browser E2E Verification**:
   - Isolated local server + mock streaming LLM verifying the full user flow in Chromium (minimal home, `+` menu -> AI live exam, real-time thinking stream, concurrent chat message -> background collapse + notice + reply, completion -> ready card, Task Center drawer list + detail + error entry).
