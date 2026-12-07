# Pack 0 + Pack 1 Implementation Plan: ECS 秒级诊断 & CareerPilot P0 止血修复

> **For agentic workers:** Follow TDD (RED → verify RED → GREEN → verify GREEN) and `verification-before-completion`. Keep all CareerPilot changes inside the isolated worktree (`D:\agent-interview\.agent-runs\2026-12-07-pack1-chat-p0\worktree`, branch `feat/pack1-chat-p0-fixes`). Do NOT commit or push without explicit user authorization.

**Goal:** Deliver (1) Pack 0 one-command read-only ECS chat/log diagnostics inside `ecs-cloud-deploy` skill, and (2) Pack 1 P0 fixes for chat bubble alignment, structured citation cards, Prompt Inspector Owner/Developer gating, and async attachment upload + accurate `.txt` question extraction + Grill intent preservation.

**Architecture:** Pack 0 extends `C:\Users\97956\.agents\skills\ecs-cloud-deploy` with `scripts/inspect_ecs.ps1` (URL parsing, `asyncpg` + gzip/base64 pure-ASCII transport, zero-secret redaction, local decoder). Pack 1 builds on `origin/dev` (`2eb45e8`) across isolated frontend/backend units: CSS layout fix + `CitationSourceItem` component, backend+frontend developer gating for `trace`/Prompt Inspector, and non-blocking `import-materials` background staging with fast-path `.txt` decode, JSON-Object LLM extraction, fixed numbered-list fallback, noise filtering, and low-headroom tool pruning guard.

**Tech Stack:** Windows PowerShell 5.1, Python 3.12 / FastAPI / SQLAlchemy / asyncpg / pytest, TypeScript / React / Vite / Node test runner.

---

## Task 1 (Pack 0): `inspect_ecs.ps1` + `ecs-cloud-deploy` Skill & Tests

**Files:**
- Create: `C:\Users\97956\.agents\skills\ecs-cloud-deploy\scripts\inspect_ecs.ps1`
- Modify: `C:\Users\97956\.agents\skills\ecs-cloud-deploy\scripts\test_scripts.ps1`
- Modify: `C:\Users\97956\.agents\skills\ecs-cloud-deploy\SKILL.md`
- Modify: `C:\Users\97956\.agents\skills\ecs-cloud-deploy\references\troubleshooting.md`

- [ ] **Step 1 (RED):** Add unit tests in `test_scripts.ps1` for `inspect_ecs.ps1`:
  - PowerShell syntax validity (already scans all `*.ps1` in `scripts/`).
  - `-Url "https://198.51.100.42:8443/chat/17"` parses `sessionId = 17` and returns valid `aliyunCliCommand` + `describeCommandTemplate` with base64-encoded read-only script containing `gzip` + `asyncpg` + redaction guards.
  - Rejects invalid `-Url` (non-numeric chat id / shell metacharacters) and out-of-range `-SinceMinutes`.
  - `-DecodeResultFile` decodes a synthetic Cloud Assistant JSON containing gzip+base64 payload, writes UTF-8 JSON to `-OutFile`, preserves Chinese text without mojibake, and prints compact summary.
- [ ] **Step 2 (Verify RED):** Run `powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\97956\.agents\skills\ecs-cloud-deploy\scripts\test_scripts.ps1"` -> fails because `inspect_ecs.ps1` does not exist.
- [ ] **Step 3 (GREEN):** Implement `inspect_ecs.ps1` reusing `common.ps1` (`Read-EcsDeployConfig`, `ConvertTo-Utf8Base64`), supporting `-Url`, `-SessionId`, `-ImportId`, `-SinceMinutes`, `-DecodeResultFile`, `-OutFile`, `-ConfigPath`. Update `SKILL.md` & `references/troubleshooting.md` with URL fast-inspect + browser login session reuse / local isolated instance workflow.
- [ ] **Step 4 (Verify GREEN + Live Read-Only Smoke):** Re-run `test_scripts.ps1` (all pass), then execute one real read-only `inspect_ecs.ps1 -Url "https://<ecs-ip>:8443/chat/17"` round-trip via `AlibabaCloud___CallCLI` + `-DecodeResultFile` to verify zero mojibake, zero truncation, zero secret leaks.

---

## Task 2 (Pack 1 · P0-1): Chat Bubble Alignment & Structured Citation Cards

**Files:**
- Create: `web/src/interview/chat/CitationSourceItem.tsx`
- Modify: `web/src/interview/chat/chat.css` (`.ia-chat-content`, `.ia-chat-user p`, `.cp-user-bubble-body`, `.cp-user-attachments`, `.cp-citation-item`)
- Modify: `web/src/interview/chat/model.ts` (add `ParsedCitationSource` + `parseCitationSource`)
- Modify: `web/src/interview/chat/ChatWorkspace.tsx` (use `CitationSourceItem` inside `<details className="ia-chat-sources">`)
- Modify: `web/src/interview/chat/InlineReferenceCard.tsx` (exclude `user_memory` / non-question sources from triggering `isQuestionLinkedReply` on interview turns; use `CitationSourceItem`)
- Modify: `server/app/api/v1/study_chat.py` (strip internal scoring keys `_debug`/`relevance_score`/`ce_prob`/`dense_score`/`bm25_score` from serialized `sources` when `is_developer=False`)
- Create Test: `web/tests/pack1-chat-ui-and-gating.test.mjs`

- [ ] **Step 1 (RED):** Write failing frontend tests in `web/tests/pack1-chat-ui-and-gating.test.mjs`:
  - Assert `chat.css` sets `grid-template-columns: minmax(0, 1fr)` on `.ia-chat-content`, `max-width: min(82%, 610px)` + `justify-items: end` on `.cp-user-bubble-body`, `max-width: 100%` on `.ia-chat-user p`, and `justify-content: flex-end` on `.cp-user-attachments`.
  - Assert `parseCitationSource` parses `user_memory`, `skill_state` (`{"知识点 ID":"rag","证据状态":"weak","证据数":2}`), `question` (`{"title":"...","rubric":["..."]}`), and truncated provenance JSON into clean human-readable fields without leaking raw `{...}`, `_debug`, or `relevance_score`.
  - Assert `isQuestionLinkedReply` returns `false` for `action: "interview"` when `sources` contains ONLY `user_memory` / `skill_state`, and returns `true` when `question` / `rubric` / `exam_review` is present.
- [ ] **Step 2 (Verify RED):** Run `node --import ./tests/register.mjs --test tests/pack1-chat-ui-and-gating.test.mjs` in `web/` -> fails as expected.
- [ ] **Step 3 (GREEN):** Implement CSS fixes, `parseCitationSource`, `CitationSourceItem.tsx`, `InlineReferenceCard.tsx`, `ChatWorkspace.tsx` wiring, and backend `_sanitize_sources_for_audience` in `study_chat.py`.
- [ ] **Step 4 (Verify GREEN):** Re-run test file + existing `interview-w2-chat-inspector.test.mjs` + `v5-post-deploy-fixes.test.mjs`.

---

## Task 3 (Pack 1 · P0-2): Prompt Inspector Owner/Developer Gate & User Routing

**Files:**
- Modify: `server/app/api/v1/study_chat.py` (`message_item` strips `trace` for non-developers except minimal `{"stage": ...}` while `status == "generating"`; ensure every caller passes `is_developer=_is_developer_principal(principal, ws)`)
- Modify: `web/src/interview/InterviewShell.tsx` (gate `topbar-prompt-inspector-btn` behind `canInspectPrompt`; route non-developer `openMemory` to `/library/memory`)
- Modify: `web/src/interview/chat/ChatWorkspace.tsx` (gate `reply-prompt-meta-*`, cache badge, `interview-prompt-inspector-toggle`, `?memory=1`, and `MemoryWritePill.onOpenMemory` so non-developers go to `/library/memory` and never open Prompt Inspector)
- Modify: `web/src/interview/chat/ContextInspector.tsx` (return `null` when `!canInspectPrompt`)
- Modify: `web/src/interview/InterviewBrief.tsx` (route non-developers to `/library/memory`)
- Modify: `web/src/interview/library/LongTermMemorySection.tsx` (hide `"查看 Prompt 透视"` link for non-developers)
- Test: `web/tests/pack1-chat-ui-and-gating.test.mjs` & `server/tests/test_pack1_chat_p0.py`

- [ ] **Step 1 (RED):** Add failing frontend assertions (checking `ContextInspector` returns empty/null for standard user & demo, `InterviewShell` hides `topbar-prompt-inspector-btn` for standard user/demo, `ChatWorkspace` hides `reply-prompt-meta` for standard user/demo) AND failing backend pytest in `server/tests/test_pack1_chat_p0.py` (testing `message_item(..., is_developer=False)` strips `trace` & internal source debug keys, while `is_developer=True` keeps them).
- [ ] **Step 2 (Verify RED):** Run both frontend & backend tests -> fail as expected.
- [ ] **Step 3 (GREEN):** Implement backend `message_item` / route `is_developer` propagation and frontend `canInspectPrompt` gating + user memory route split.
- [ ] **Step 4 (Verify GREEN):** Re-run new + existing inspector/auth tests (`chat-v5-skills-context-inspector.test.mjs`, `interview-w2-settings-memory.test.mjs`, `test_pack1_chat_p0.py`).

---

## Task 4 (Pack 1 · P0-3): Async Attachment Upload, `.txt` Extraction & Grill Intent Preservation

**Files:**
- Modify: `server/app/domains/bank/import_text.py` (fix numbered-list parsing when `explicit == False`, relax line length to `3..400`, support `(1)`/`（1）`/`Q1:`/`问1：`, expose `split_interview_noise`)
- Modify: `server/app/domains/study/import_extract.py` (JSON Object prompt `{"questions": [...], "interview_notes": [...]}`, flexible parser, workspace/session `cfg` validity check, disable thinking + fast slot preference, warning log on fallback, chunking `>24k` chars, noise filtering)
- Modify: `server/app/domains/study/import_staging.py` (in-process fast-path decode for `.txt`/`.md` `<= 2MB`, workspace/session model resolution via `active_model_id` / `get_workspace_llm_config`, persist `interview_notes` in staging, batch DB flush)
- Modify: `server/app/api/v1/study_chat.py` (make `POST /import-materials` return `<500ms` with `202` + `import_pending: true`, release row lock immediately, accept `model_id`/`active_skill`/`active_skills`/`skill_params`, run `process_chat_import_and_reply` in `BackgroundTasks`, detect Grill intent from active skill/session mode/first turn and generate Grill prompt instead of hardcoded `explain` lecture)
- Modify: `server/app/domains/study/chat/orchestrator.py` (guard low output headroom `allow < 1024` by pruning non-essential tools)
- Modify: `web/src/interview/chat/ChatWorkspace.tsx`, `Composer.tsx`, `useConversation.ts`, `model.ts` (send `model_id`/`active_skills`/`skill_params` in FormData, immediately clear pending files on accepted 202, show Send spinner, render friendly Chinese/English stage labels for `parsing_attachments`/`extracting_questions`, refresh staging when import finishes)
- Test: `server/tests/test_pack1_chat_p0.py` & `server/tests/test_immersive_chat_import.py` & `web/tests/pack1-chat-ui-and-gating.test.mjs`

- [ ] **Step 1 (RED):** Write failing backend tests in `server/tests/test_pack1_chat_p0.py`:
  1. Exact `/chat/18` 312-char 10-line `.txt` sample -> `extract_structured_questions(..., include_numbered_answers=True)` extracts all 8 real questions (not 2!) and separates `#24h新鲜面经`, `(回答->追问...)`, `9.很多小问题忘记了`, `10.反问2min` into `interview_notes`, while preserving explicit `问：...\n答：\n1. ...\n2. ...` numbered answer sub-points!
  2. `extract_questions_from_text` sends JSON Object prompt (`{"questions": ...}`) with `thinking` disabled, parses `{"questions": [...], "interview_notes": [...]}` cleanly, and works when `cfg` has workspace `api_key` even if global `adapter.active` is `False`.
  3. `POST /study/sessions/{id}/import-materials` returns `202` immediately (`import_pending: true`), runs parsing+extraction in background without holding row lock, persists staging + `interview_notes`, and preserves Grill intent when session was opened with `"导入面试题，用grill形式帮我准备"` or `active_skill="grill"`.
  4. `orchestrator` headroom guard prunes tools when `allow < 1024`.
- [ ] **Step 2 (Verify RED):** Run `python run_isolated_tests.py tests/test_pack1_chat_p0.py -q --tb=short` -> fails as expected.
- [ ] **Step 3 (GREEN):** Implement all backend + frontend changes minimally and cleanly.
- [ ] **Step 4 (Verify GREEN):** Run `test_pack1_chat_p0.py`, `test_immersive_chat_import.py`, and related chat tests; run frontend tests, `typecheck`, and `build`.

---

## Task 5: Full Regression Suite & Isolated Local Browser Verification

- [ ] Run `ecs-cloud-deploy/scripts/test_scripts.ps1` (all pass) + live read-only ECS smoke test.
- [ ] Run backend isolated test suite on affected modules (`test_pack1_chat_p0.py`, `test_immersive_chat_import.py`, `test_v5_post_deploy_fixes.py`, `test_v5_models_skills_and_context.py`, `test_w4_teaching_tools.py`, `test_study_chat.py` / `test_bank_import*.py`).
- [ ] Run frontend full checks (`npm.cmd test`, `npm.cmd run typecheck`, `npm.cmd run build`).
- [ ] Verify cleanly in isolated browser/DOM rendering and report exact evidence with zero unverified claims.
