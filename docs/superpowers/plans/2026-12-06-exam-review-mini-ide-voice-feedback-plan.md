# Exam Mini-IDE, Split-Screen Interactive Review, Cloud ASR Voice & Anti-Misclick Feedback Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver end-to-end exam awareness for chat agents, split-screen interactive exam review with per-question/per-rubric AI tutoring & targeted micro-retest, a CodeMirror 6 exam mini-IDE (honoring ADR 0007), hold-to-talk Cloud ASR (SiliconFlow `FunAudioLLM/SenseVoiceSmall`), and anti-misclick detailed message feedback feeding dual-track UX-RSI.

**Architecture:** Three incremental waves on an isolated branch from latest `origin/dev`: Wave 1 establishes backend exam frozen-snapshot injection, two Tier-0 read-only ReAct exam tools, Expand-Contract anti-misclick feedback (`POST`/`DELETE` + diagnostic superseding), and UX-RSI triage bucketing; Wave 2 delivers the Figma Page-10 dual-theme split-screen review workbench, `skill_breakdown` + `UNKNOWN` fix, inline code diff & per-rubric Ask-AI, 4-step teaching modes, targeted micro-retest, and SiliconFlow Cloud ASR voice-to-text; Wave 3 integrates CodeMirror 6 into `TimedExam` with optional `code_language`/`starter_code` schema extensions and shared code diff rendering.

**Tech Stack:** FastAPI + SQLAlchemy Async + PostgreSQL 16 (backend); React 18 + TypeScript + Vite + CodeMirror 6 + Web Audio / MediaRecorder API (frontend); SiliconFlow OpenAI-compatible `/v1/audio/transcriptions` (`FunAudioLLM/SenseVoiceSmall`).

---

## File Map

### Wave 1 — Exam Context, ReAct Tools, Anti-Misclick Feedback & UX-RSI
- **Create:** `server/migrations/20261206_exam_review_feedback_ux.sql`
- **Create:** `server/app/domains/study/exam_context.py`
- **Create:** `server/app/domains/study/agent_tools/exam_tools.py`
- **Modify:** `server/app/models/rsi.py` (expand `MessageFeedback.note` to 1000 & extend `ck_message_feedback_reason_tag`)
- **Modify:** `server/app/domains/study/agent_tools/__init__.py` & `server/app/domains/study/agent_tools/read_tools.py` (export & register `list_recent_exams`, `get_exam_detail`)
- **Modify:** `server/app/ai/harness/tools/registry.py` (update ReAct guidance prompt to mention `list_recent_exams` & `get_exam_detail`)
- **Modify:** `server/app/api/v1/study_chat.py` (`EditSession`/`NewMessage` exam binding fields, `DELETE .../feedback`, anti-misclick diagnostic upsert/supersede, `up` tags+note)
- **Modify:** `server/app/domains/study/chat/turn_loader.py` & `server/app/domains/study/chat/prompt_composer.py` (load frozen exam snapshot & per-turn review directives without mutating static prefix)
- **Modify:** `server/app/ai/rsi/bad_cases.py` & `scripts/rsi/rsi_cli.py` (split `ux_feedback` & `positive_goldens` in bundle & triage)
- **Modify:** `web/src/interview/chat/model.ts`, `web/src/interview/chat/MessageFeedbackBar.tsx`, `web/src/interview/chat/chat.css` (anti-misclick draft state machine, switchable rating, 1000-char textarea, `DELETE` revoke)
- **Modify:** `web/src/interview/chat/ChatWorkspace.tsx` (read `?prompt=`, preserve query params, pass `exam_id`/`exam_order_no`/`review_mode`/`rubric_criterion`, emit 4 zero-PII UX friction events)
- **Test:** `server/tests/test_exam_review_context_and_tools.py`, `server/tests/test_feedback_antimisclick_and_ux_rsi.py`, `web/tests/exam-review-and-feedback.test.mjs`

### Wave 2 — Split-Screen Review Workbench, Targeted Retest & SiliconFlow Cloud ASR
- **Create:** `server/app/platform/asr.py` (workspace-scoped encrypted ASR settings + SiliconFlow `FunAudioLLM/SenseVoiceSmall` preset + SSRF-vetted multipart transcription client)
- **Create:** `server/app/api/v1/audio.py` (`POST /api/v1/audio/transcribe`)
- **Modify:** `server/app/api/v1/settings.py` (`GET /settings/asr`, `PUT /settings/asr`, `POST /settings/asr/test`)
- **Modify:** `server/app/main.py` (mount `audio.router`)
- **Create:** `web/src/interview/voice/useVoiceRecorder.ts` & `web/src/interview/voice/HoldToTalkButton.tsx` & `web/src/interview/voice/voice.css`
- **Create:** `web/src/interview/exam/CodeDiffView.tsx`
- **Create:** `web/src/interview/exam/ExamReviewPane.tsx` (split-screen/standalone diagnosis pane: 4-pack KPI fixing `UNKNOWN`, `skill_breakdown`, accordion question cards with inline diff + per-rubric Ask AI, PASS follow-up, 1-click 3Q micro-retest)
- **Modify:** `web/src/interview/exam/ExamReport.tsx`, `web/src/interview/exam/exam.css`, `web/src/interview/chat/ChatWorkspace.tsx`, `web/src/interview/chat/Composer.tsx`, `web/src/interview/InterviewSettings.tsx`, `web/src/api/client.ts`
- **Test:** `server/tests/test_cloud_asr_transcribe.py`, `web/tests/voice-and-split-review.test.mjs`

### Wave 3 — CodeMirror 6 Exam Mini-IDE & Code Question Schema Extension
- **Modify:** `server/app/domains/assessment/exams/schemas.py`, `server/app/domains/assessment/exams/normalizer.py`, `server/app/domains/assessment/versions.py`, `server/app/domains/assessment/exams/validator.py`, `server/app/api/v1/exams.py` (optional `code_language` & `starter_code` preserved into frozen snapshot and report payload)
- **Create:** `web/src/interview/exam/CodeEditor.tsx` (CodeMirror 6 wrapper with multi-language support, dual theme, Tab=4 spaces, bracket close, comment toggle, template reset, fullscreen, honest ADR-0007 status bar)
- **Modify:** `web/src/interview/exam/TimedExam.tsx`, `web/src/interview/exam/examState.ts`, `web/src/interview/exam/exam.css` (LeetCode-style left-stem + right-IDE split layout for `code`/`spot_bug` + optional hold-to-talk thinking note)
- **Test:** `server/tests/test_code_exam_schema_compat.py`, `web/tests/code-mini-ide.test.mjs`

---

## Detailed Task Checklist

### Wave 1 Tasks
- [ ] **Task 1.1: Expand-Contract migration & `MessageFeedback` model update**
  - Add `server/migrations/20261206_exam_review_feedback_ux.sql` widening `message_feedback.note` to `VARCHAR(1000)` and updating `ck_message_feedback_reason_tag`.
  - Update `MessageFeedback` in `server/app/models/rsi.py`.
- [ ] **Task 1.2: Frozen Exam Snapshot Context Builder (`exam_context.py`)**
  - Build `load_exam_review_sources(session, workspace_id, exam_id, order_no=None, rubric_criterion=None)` reading strictly workspace-owned `Exam` + `ExamQuestion.frozen_snapshot` + `ExamAnswer`, tagging `user_statement` vs `assessment` provenance cleanly.
- [ ] **Task 1.3: Two Tier-0 Read-Only ReAct Exam Tools (`list_recent_exams`, `get_exam_detail`)**
  - Implement in `server/app/domains/study/agent_tools/exam_tools.py` with `StrictToolArgs` and workspace isolation.
  - Register in `READ_ONLY_TOOL_SPECS` and update `registry.py` tool guidance.
- [ ] **Task 1.4: Wire Exam Context into Chat API, Turn Loader & Prompt Composer**
  - Extend `EditSession` and `NewMessage` in `study_chat.py` with optional `exam_id`, `exam_order_no`, `review_mode`, `rubric_criterion`; persist `active_exam_id` / `active_question_order` in `StudySession.context`.
  - Load exam frozen context in `turn_loader.py` and inject volatile review mode directives in `prompt_composer.py`'s `turn_directives` (zero system prefix mutation).
- [ ] **Task 1.5: Anti-Misclick Feedback Backend (`POST`/`DELETE` + Diagnostic Superseding) & UX-RSI Bucketing**
  - Update `submit_message_feedback` to save tags/notes for both `up` and `down`, upsert `SystemDiagnostic` by `source_task_id=f"study_msg:{reply.id}"`, and mark `outcome='SUPERSEDED'` when switched from `down` to `up` or deleted via new `DELETE .../feedback`.
  - Split `ux_feedback` and `positive_goldens` in `server/app/ai/rsi/bad_cases.py` and `scripts/rsi/rsi_cli.py`.
  - Write and pass `server/tests/test_exam_review_context_and_tools.py` and `server/tests/test_feedback_antimisclick_and_ux_rsi.py`.
- [ ] **Task 1.6: Frontend Anti-Misclick `MessageFeedbackBar` & `?prompt=` + Exam Context Wiring**
  - Refactor `MessageFeedbackBar.tsx` into local draft state -> switchable rating + 6 negative / 4 positive tags + 1000-char textarea -> explicit `确认提交` / `取消`, plus committed state with `修改/改选` and `撤销` (`DELETE`).
  - Wire `?prompt=`, `active_exam_id`, `active_question_order`, and 4 UX friction telemetry events in `ChatWorkspace.tsx`.

### Wave 2 Tasks
- [ ] **Task 2.1: Cloud ASR Service & Settings API (`SiliconFlow FunAudioLLM/SenseVoiceSmall`)**
  - Create `server/app/platform/asr.py` with encrypted `ws:{ws.id}:asr` / global `asr` storage, SiliconFlow preset, `validate_model_url` SSRF check, and async multipart forwarding to `/v1/audio/transcriptions`.
  - Create `server/app/api/v1/audio.py` (`POST /api/v1/audio/transcribe`, ≤5MB, rate-limited) and mount in `main.py`.
  - Add `GET /settings/asr`, `PUT /settings/asr`, `POST /settings/asr/test` in `server/app/api/v1/settings.py`.
  - Write and pass `server/tests/test_cloud_asr_transcribe.py`.
- [ ] **Task 2.2: Frontend Hold-to-Talk Voice Recorder (`useVoiceRecorder` + `HoldToTalkButton`) & Settings UI**
  - Implement `MediaRecorder` hold-to-talk (mouse/touch + `Alt+Space`, 60s cap, 48px slide-up cancel, live waveform via Web Audio API, Cloud ASR primary + Web Speech fallback).
  - Integrate into `Composer.tsx`, `MessageFeedbackBar.tsx`, and add ASR configuration card in `InterviewSettings.tsx`.
- [ ] **Task 2.3: Split-Screen Interactive Exam Review Workbench, `CodeDiffView` & Targeted Micro-Retest**
  - Create `CodeDiffView.tsx` (line-level LCS diff with dual-theme colors and honest `NOT_EXECUTED` badge).
  - Create `ExamReviewPane.tsx` implementing Figma `10.1A/B` & `10.4` (4-pack KPI fixing `UNKNOWN`, `skill_breakdown` clickable filter bars, accordion cards with inline diff + per-rubric `针对此点问 AI →`, `PASS` follow-up, 1-click 3Q targeted micro-retest).
  - Integrate dynamic split-screen (`ExamReviewPane` + `ChatWorkspace` with `ActiveQuestionFocusPill` + `直讲精解 / 苏格拉底 / 面试官追问` mode switcher) into both `/chat/:id?report=:examId` and `/chat/exam/:attemptId/report`.

### Wave 3 Tasks
- [ ] **Task 3.1: Optional `code_language` & `starter_code` Backend Schema Extension**
  - Extend `LiveExamQuestionSchema`, `normalizer.py`, `versions.py`, `validator.py`, and `exams.py` report/attempt projections (100% backward compatible with legacy questions).
  - Write and pass `server/tests/test_code_exam_schema_compat.py`.
- [ ] **Task 3.2: CodeMirror 6 Exam Mini-IDE (`CodeEditor.tsx`) & `TimedExam` Split Cockpit**
  - Build `CodeEditor.tsx` with CodeMirror 6 (multi-language, line numbers, Tab=4 spaces, auto-indent, bracket matching, `Ctrl+/`, fold, reset template, fullscreen, Obsidian/Ceramic dual themes, honest ADR-0007 status footer).
  - Upgrade `TimedExam.tsx` so `code` / `spot_bug` questions render in LeetCode-style left-stem + right-IDE split with optional hold-to-talk design note.
  - Write and pass `web/tests/code-mini-ide.test.mjs`, `web/tests/exam-review-and-feedback.test.mjs`, `web/tests/voice-and-split-review.test.mjs`.

### Verification, Release & ECS Deploy Tasks
- [ ] **Task 4.1: Full Automated Verification**
  - Run isolated PostgreSQL backend tests (`python run_isolated_tests.py tests -q --tb=short` or targeted + full regression).
  - Run `npm run typecheck`, `npm test`, `npm run build` in worktree `web/`.
  - Run isolated local instance E2E smoke check confirming `/chat/:id?report=:examId`, split-screen review, anti-misclick feedback, ASR endpoint, and CodeMirror 6 exam flow.
- [ ] **Task 4.2: Merge to `dev` and `master`, then 6-Step ECS Cloud Deploy**
  - Push branch, open & merge PR into `dev`.
  - Open `dev -> master` release PR, record acceptance via `scripts/agent/record-release-acceptance.ps1`, merge into `master`.
  - Run `ecs-cloud-deploy` 6-step release pipeline targeting `origin/master` and verify public endpoint with `verify_public_endpoint.ps1`.
