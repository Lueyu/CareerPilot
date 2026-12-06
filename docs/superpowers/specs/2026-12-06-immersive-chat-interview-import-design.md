# Sub-project A: Immersive In-Chat Interview Import, Guided 1-by-1 Visual Teaching & On-Demand Bank Commit Design

- **Date**: 2026-12-06
- **Branch**: `feat/autonomous-memory-and-chat-import`
- **Figma Reference**: https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=344-2 (`11.3` Guided Teaching `345:2`, `11.4` Multi-Select Commit Card & Component Matrix `345:133`)

## 1. Root-Cause Problems Solved

1. **Pure-text composer & disconnected import panel**: `Composer.tsx` lacked file upload, drag-drop, and screenshot paste; `MaterialCard` bypassed chat messages completely and polled `/bank/imports/upload` outside the conversation so the AI had zero awareness of uploaded interview logs.
2. **Forced navigation to `/library/notes`**: After slow pre-generation of answers/rubrics for all 20 items, `MaterialCard` only displayed 4 titles and forced the user to leave `/chat/:id` for `/library/notes?batch=<id>`.
3. **Multimodal & scanned-PDF gaps**: `adapter/types.py` rejected non-string message `content` (blocking Vision models), and interview upload used `PERSONAL_POLICY` (no scanned-PDF OCR fallback) instead of reusing `KNOWLEDGE_POLICY`.

## 2. Locked Product & Architecture Decisions

| Decision | Specification |
| --- | --- |
| Dual-Track Multimodal & Document Parsing | Upgrade `normalize_messages` + `TokenCounter` to support OpenAI-compatible `image_url` content parts with deterministic `1200` tokens/image budget & billing reserve. Images uploaded in chat prefer native Vision extraction when the active model supports Vision, automatically falling back to bounded subprocess RapidOCR otherwise. PDF/DOCX/MD/TXT reuse `KNOWLEDGE_POLICY` (`structured_markdown=True`, scanned-PDF OCR fallback) while keeping ADR 0010 `UNTRUSTED_SOURCE_V1` + `source_review()`. |
| Fast Extract -> Session Staging Checklist | New `POST /study/sessions/{session_id}/import-materials` (multipart `files`, `pasted_text`, `instruction`, `company`, `level`, `request_id`) parses attachments, extracts `1..N` deduplicated questions FAST (skipping slow upfront 8-way answer/rubric pre-generation), persists `ImportSession(REVIEW)` + `ImportItem(DRAFT)`, binds structured checklist state to `StudySession.context["interview_import"]`, inserts the user message with attachment metadata, and triggers the first guided coaching reply. |
| Guided 1-by-1 Visual Teaching | `prompt_composer.py` injects compact `interview_import_staging` guidance whenever the session holds an active checklist: teach ONE question at a time (`active_index`), autonomously invoking 0..3 of the 11 V4 visual teaching cards (`render_diagram`, `render_table`, `render_step_stepper`, `render_interview_playbook`, `render_analogy_card`, etc.) and Tier-0 tools, never dumping all questions at once. Users can freely ask follow-ups, jump to any question `1..N`, or advance via button / natural language ("下一题") backed by `get_session_import_checklist` & `advance_import_question` agent tools + `PATCH /study/sessions/{id}/import-staging`. |
| In-Chat Multi-Select Bank Commit | At any time (or after finishing `1..N`), users toggle/inline-edit titles & tags inside `InChatBankCommitCard` right in `/chat/:id` and submit `POST /study/sessions/{id}/import-staging/commit`. Selected items commit directly as formal `Question(USER_PRIVATE)` rows (duplicates default unchecked / merge-optional), returning an immediate receipt card (`用这 K 题立刻模考` / `查看题库`) while asynchronously filling formal answers + rubrics grounded in the chat teaching transcript. Zero forced navigation to `/library/notes`. |
| Live SSE Tool Progress | `react.py` + `streaming.py` + `service.py` emit live `tool_steps` on SSE frames so `/chat/:id` displays real-time autonomous tool invocations (`⚡ search_bank → render_diagram → render_interview_playbook`). |

## 3. API Contract (`server/app/api/v1/study_chat.py` + `domains/study/import_staging.py`)

- `POST /study/sessions/{session_id}/import-materials` (multipart/form-data) — upload up to 6 files (images/PDF/DOCX/MD/TXT) and/or pasted text + user instruction; creates staging checklist + user/assistant messages and schedules `generate_reply`.
- `GET /study/sessions/{session_id}/import-staging` — returns hydrated staging checklist (`import_id`, `parse_mode`, `source_label`, `active_index`, `show_commit_card`, `source_review`, `items[]`, `committed_summary`).
- `PATCH /study/sessions/{session_id}/import-staging` — updates `active_index`, `teach_status`, `selected_to_save`, `show_commit_card`, or inline item edits (`title`, `suggested_skill_key`).
- `POST /study/sessions/{session_id}/import-staging/commit` — commits selected `item_ids` + inline `edits` to formal `Question(USER_PRIVATE)` via existing `_approve_locked_import` advisory-locked flow, updates session staging status to `committed`, and kicks off non-blocking background answer/rubric enrichment grounded in the session's teaching messages.

## 4. Frontend Components (`web/src/interview/chat/`)

- `Composer.tsx`: Native attachment picker (`📎`), drag-and-drop overlay, clipboard image paste (`Ctrl+V`), attachment preview chips, and direct routing into `POST /study/sessions/{id}/import-materials`.
- `SessionInterviewChecklistBar.tsx`: Sticky collapsible `1..N` checklist header matching Figma `11.3` (parse mode badge, progress counter, clickable question pills, quick `勾选入库` button).
- `InChatBankCommitCard.tsx`: Interactive multi-select + inline-edit commit card & emerald post-commit receipt matching Figma `11.4`.
- `ChatWorkspace.tsx`: Renders attachment chips on user bubbles, live SSE tool execution strip, guided next-question action bar (`继续讲第 K+1 题` / `勾选本题待入库` / `我来试答` / `打开入库确认卡`), and `InChatBankCommitCard`.

## 5. Verification Plan

- Backend isolated PostgreSQL suite (`server/tests/test_immersive_chat_import.py` + existing `test_c1_token_counter.py` / `test_b1_react_agent.py` / `test_study_chat.py`):
  - Multimodal `normalize_messages` + `TokenCounter` (`1200` tokens/image) + Vision extraction & automatic RapidOCR fallback.
  - `POST /study/sessions/{id}/import-materials` fast staging (no upfront bulk answer generation) + `StudySession.context["interview_import"]` persistence + guided prompt injection.
  - `PATCH /import-staging` (advance/jump/toggle/inline-edit) + Agent tools (`get_session_import_checklist`, `advance_import_question`).
  - `POST /import-staging/commit` selective commit of subset `[1, 3]` into `Question(USER_PRIVATE)` with duplicate guard and background teaching-grounded answer/rubric fill.
- Frontend (`npm run typecheck`, `npm test`, `npm run build` + new `web/tests/immersive-chat-import.test.mjs`).
