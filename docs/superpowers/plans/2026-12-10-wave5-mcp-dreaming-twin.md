# Wave 5 · Full MCP, Memory Dreaming & Digital Twin / Voice Coach (M1/M2/M3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` (recommended) or `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Wave 5 (`feat/wave5-mcp-dreaming-twin`) on top of `origin/dev` (`8989b8fffcd98d0b0f7db4f5722dde9a97d3c873`, Wave 4 PR #248 merged):
1. **Phase 0 (Coordinator Foundations)**: Add `KnowledgeLink` ORM + idempotent SQL migration (`knowledge_links`, `ck_study_session_active_mode` including `'voice_mock'`, `local_credentials` scoped columns for H1 MCP tokens), `Exam.KIND_VOICE_MOCK`, `ProfileDefaults.dreaming_requires_byok`, `OpSpec.idempotent`, `AgentToolContext.mcp_scopes`, and enable `project_intake` / `voice_mock` / `interview_debrief` in both Pack manifests.
2. **Track W5-A (Registry-Driven MCP Server)**: Upgrade `server/app/ai/harness/mcp/` so MCP Tools + `ToolAnnotations` are generated directly from `HarnessRegistry` + `ToolsetComposer` (zero hand-written schemas), add `ask_coach`, Resources (`capabilities`, `settings`, `resources/{kind}/{id}`, `profile/{path}`, `project-cards/{id}`), Prompts (Core + Pack skills), T2 Elicitation presentation (non-web NEVER approves T2; T3 Web-UI only), Progress notifications, stdio (`entrypoints/mcp_stdio.py`), remote Streamable HTTP `/mcp` + scoped H1 PATs (`/api/v1/mcp/tokens`), and `docs/mcp/claude-code-setup.md`.
3. **Track W5-B (Memory Dreaming & Dream Report)**: Implement `server/app/ai/memory/long_term/dreaming.py` (5-phase nightly consolidation with `>=2h` idle gate, `1,000,000` token/night cap, T1 default off + mandatory BYOK on cloud, `spend_fuse` guard, `PolicyEngine` batch T2 vs T1 auto, dual-track `agent.md` comprehension induction, `delivery_habit` opportunity-streak maintenance, pre-generated retest/podcast drafts, zero evidence mutation, daily idempotency), `dream_jobs.py` wired into `project_worker/loop.py`, `dream_report.py`, `/api/v1/memory/dream*`, and `DreamReportCard.tsx`.
4. **Track W5-C1 (Digital Twin M1 + Knowledge Links + Cold-Start + Dual-Mode Coach + JD Battleground)**: Implement `knowledge_links.py` + 1-hop expansion in `ai/rag/pipeline.py` + `card_import.py` link emission, `delivery_habits.py` opportunity-streak state machine (`ObservedOnce <-> PinnedActive <-> MasteredRetired`), `agent_md_sections.py` (`## 对内讲解风格` & `## 对外考场标尺` <=8 items/section, <=600 chars, T1 undo), `profile_card.py` (4-block <=1,200 token card pinned in `messages[0]`), `auto_recall.py` (3–5 dynamic tail items), `intake_workflow.py` (`project_intake` + 15m cold-start), `narratives.py` (1/3/10m scripts + 30-Q evidence answer bank), `coach_contract.py` (dual-mode coach contract, `coach_retake_card` verbatim-quote & evidence-anchor guards, <=3 auto-cards/session, `"本会话别点评"`, `jd_battleground_card`), `/settings/twin` (`TwinProfile.tsx`), `CoachRetakeCard.tsx`, and `JdBattlegroundCard.tsx`.
5. **Track W5-C2 (M2 30m Elastic Voice Mock + M3 Post-Interview Debrief)**: Implement `mock_graph.py` `VoiceMockDirector` (`probe_deeper|bottom_reached|move_on`, Python time budget >90s, cap 6/question, >=8 Q&As, tail clock directive), `voice_mock_workflow.py` (`StudySession(active_mode="voice_mock")` + `Exam(kind="voice_mock")`, Consulting pre-built Exhibit + `answer_key`, `"我卡住了"` -> `ASSISTED`, `TRANSCRIPT_CONFIRMED` -> untouched `rubric_judge`, async battle report w/ cost + `RETEST` batch card, `voice.daily_mock_limit` gate), `debrief_workflow.py` (`interview_debrief`: browser-redacted transcript + <=3m voice quick-notes, speaker swap, 🟢/🟡 `Missed Flex`/🔴 3-color audit, `debrief.flex_feedback`, `PolicyDecisionCard` batch bank commit + `asked_in` link + `RETEST`), and frontend `VoiceCallPod.tsx` + `DebriefPanel.tsx`.
6. **Phase 2 (Integration, Benchmarks, Redline Review, Browser E2E & CI)**: Wire all routers/plugins/UI components in `wave5`, extend `server/acceptance/generality/` with Digital Twin metrics & run real-LLM benchmark (`docs/benchmarks/generality-wave5-20261211.json`), pass independent read-only `redline-reviewer` (`VERDICT: APPROVED`), pass isolated Playwright Browser E2E (Light/Dark, `1440px`/`390px`, `standard`/`owner`), pass 4/4 GitHub Actions CI checks, merge PR into `dev`, clean up all worktrees & temp DBs, update `handoff.md`, and spawn Wave 6.

**Execution DAG:**
- **Phase 0**: Coordinator edits shared models, migration, pack workflows, contracts on `feat/wave5-mcp-dreaming-twin`.
- **Phase 1 (Parallel, 4 Disjoint Sub-Worktrees)**: `W5-A` || `W5-B` || `W5-C1` || `W5-C2`.
- **Phase 1.5 (Coordinator Integration)**: Merge `W5-A`, `W5-B`, `W5-C1`, `W5-C2` into `feat/wave5-mcp-dreaming-twin` and wire shared entrypoints (`main.py`, `capability_plugins.py`, `study/plugin.py`, `learning/plugin.py`, `project/plugin.py`, `InterviewWorkspace.tsx`, `ChatWorkspace.tsx`, `MessageFeedbackBar.tsx`).
- **Phase 2 (Verification & Release)**: Full local tests (`pytest`, `codekit`, `cli`, `web`, `extension`) → Generality + Twin Benchmark → Headless Browser E2E → `redline-reviewer` → PR & 4/4 CI → Merge → Cleanup → Handoff to Wave 6.

---

## Red-Line Guardrails (All Workers Must Enforce)
1. **4-Layer DAG**: `platform -> ai -> domains -> api/entrypoints`. Zero reverse imports (`ai` NEVER imports `domains`, `api`, `entrypoints`).
2. **Line Ceiling & Package Facades**: Every managed `.py` file under `platform/`, `ai/`, `domains/`, `entrypoints/` MUST be `<= 550` lines; every non-empty subpackage `__init__.py` MUST have a module docstring and explicit `__all__`.
3. **`DEPLOYMENT_PROFILE` Confinement**: Read ONLY inside `server/app/platform/runtime/`.
4. **Intra-Session Byte-Constant Prefix & Toolset**: `messages[0]` (System + Pack + `agent.md` + `pinned_profile_card`) and `tools` schema SHA-256 MUST stay constant across turns in a session; all per-turn state (wall clock, auto-recall, temporary feedback) goes into tail `turn_directives`. Zero `_*_CUE_RE` gating regexes.
5. **PolicyEngine & Approval Boundaries**: Every write/undo goes through `PolicyEngine.decide`; `unauthorized_writes == 0`; non-`web` channels (MCP/CLI/device) NEVER call `approve_tool_invocation`; T3 only via `confirm_phrase` in Web UI.
6. **Grading Kernel-Only**: `rubric_judge` is untouched; `SkillState` updates ONLY from unassisted calibration/official questions (`ASSISTED` questions never alter `SkillState`).

---

## Phase 0 · Shared Models, Migration & Contracts (Coordinator)

### Task 0.1: `KnowledgeLink`, `Exam.KIND_VOICE_MOCK`, `StudySession.active_mode`, `LocalCredential` Scopes & Migration
**Files:**
- Create: `server/app/models/knowledge_link.py`
- Create: `server/migrations/20261211_wave5_knowledge_links_and_voice_mock.sql`
- Modify: `server/app/models/__init__.py`
- Modify: `server/app/models/exam.py`
- Modify: `server/app/models/study_chat.py`
- Modify: `server/app/models/local_credential.py`
- Modify: `server/app/ai/harness/workflow/session_mode.py`
- Modify: `server/app/api/v1/study_chat.py`
- Modify: `server/app/platform/runtime/profile.py`
- Modify: `server/app/ai/harness/contracts/specs.py`
- Modify: `server/app/ai/harness/tools/registry.py`
- Modify: `packs/ai-engineering/pack.json`, `packs/management-consulting/pack.json`

- [ ] **Step 1: Add `KnowledgeLink` ORM (`server/app/models/knowledge_link.py`)**
  Define `KnowledgeLink` with `id`, `workspace_id`, `src_kind`, `src_id`, `dst_kind`, `dst_id`, `relation` (`evidences | about_project | tests_skill | contradicts | derived_from | asked_in`), `provenance`, `confidence`, `meta`, `created_at`, unique constraint `uq_knowledge_links_edge`, and indexes on `(workspace_id, src_kind, src_id)` and `(workspace_id, dst_kind, dst_id)`.
- [ ] **Step 2: Update `Exam`, `StudySession`, `LocalCredential`, `ProfileDefaults`, `OpSpec`, `AgentToolContext`, and Packs**
  - `Exam.KIND_VOICE_MOCK = "voice_mock"` in `models/exam.py`.
  - Add `'voice_mock'` to `ck_study_session_active_mode`, `SessionActiveMode`, `VALID_ACTIVE_MODES`, and `EditSession.active_mode`.
  - Add nullable `scopes_json`, `label`, `account_id` to `LocalCredential` (`models/local_credential.py`).
  - Add `dreaming_requires_byok: bool` (`True` on `cloud`, `False` on `self_hosted`) to `ProfileDefaults` (`platform/runtime/profile.py`).
  - Add `idempotent: bool = False` on `OpSpec` (`contracts/specs.py`) and `mcp_scopes: frozenset[str] | None = None` on `AgentToolContext` (`tools/registry.py`).
  - Add `"project_intake"`, `"voice_mock"`, `"interview_debrief"` to `workflows` in `packs/ai-engineering/pack.json` and `packs/management-consulting/pack.json`.
- [ ] **Step 3: Write idempotent SQL migration `20261211_wave5_knowledge_links_and_voice_mock.sql`**
- [ ] **Step 4: Verify baseline invariants**
  Run: `python run_isolated_tests.py tests/test_architecture_boundaries.py tests/test_packs_loader_and_toolset.py -q`
  Expected: All pass.
- [ ] **Step 5: Commit Phase 0**

---

## Phase 1 · Track W5-A · Registry-Driven Full-Featured MCP Server (`feat/w5a-mcp-full`)

### Task A1: Scoped H1 MCP Tokens (`server/app/ai/harness/mcp/auth.py`)
**Files:**
- Create: `server/app/ai/harness/mcp/auth.py`
- Test: `server/tests/test_mcp_policy.py`

- [ ] **Step 1: Write failing tests for MCP token lifecycle & scope validation**
  Verify `issue_mcp_token` mints `ib_mcp_...` (SHA-256 hashed in `LocalCredential` with `generation='mcp'`, `scopes_json` subset of `{"mcp:read", "mcp:propose", "mcp:coach"}`), `authenticate_mcp_bearer` rejects revoked/expired/invalid tokens (401/403 + `_failed_attempt` throttle), rejects Demo workspaces for writes, and regular REST `authenticate()` rejects `generation='mcp'` tokens.
- [ ] **Step 2: Run test to verify FAIL**
- [ ] **Step 3: Implement `server/app/ai/harness/mcp/auth.py`**
  Use `LocalCredential`, `LocalAuthFailure`, `Workspace`, `AuthAccount` + `platform.runtime.recovery_control.require_normal`. Zero `domains`/`api` imports.
- [ ] **Step 4: Run test to verify PASS**

### Task A2: Registry-Driven Tools, Resources, Prompts, Elicitation & Progress Bridges
**Files:**
- Create: `server/app/ai/harness/mcp/tools_bridge.py`
- Create: `server/app/ai/harness/mcp/resources_bridge.py`
- Create: `server/app/ai/harness/mcp/prompts_bridge.py`
- Create: `server/app/ai/harness/mcp/elicitation.py`
- Modify: `server/app/ai/harness/mcp/server.py`, `gateway.py`, `__init__.py`
- Test: `server/tests/test_mcp_registry_parity.py`, `server/tests/test_mcp_policy.py`, `server/tests/test_mcp_grading_boundary.py`

- [ ] **Step 1: Write failing tests**
  - `test_mcp_registry_parity.py`: Over `create_connected_server_and_client_session`, `list_tools()` equals exact schemas generated by `ToolsetComposer().compose_specs(...)` (plus `ask_coach` when `mcp:coach` scope present); verify `ToolAnnotations` (`readOnlyHint`, `destructiveHint`, `idempotentHint`); verify `list_resources()` / `list_resource_templates()` / `read_resource()` for `capabilities`, `settings`, `resources/{kind}/{id}`, `profile/{path}`, `project-cards/{id}`; verify `list_prompts()` / `get_prompt()` returns Core + active Pack skills.
  - `test_mcp_policy.py`: Verify `channel="mcp"` principal; T2 proposal presents MCP `elicit_form` when client advertises `ElicitationCapability` and STILL returns `pending_approval` + `ui_approval_url` (`can_approve=False`, never mutates DB); without elicitation capability returns `pending_approval` + `ui_approval_url`; T3 returns `confirm_phrase` + `ui_approval_url` (never elicits); `approve_tool_invocation(..., channel="mcp")` raises 403 `WEB_HITL_APPROVAL_REQUIRED`; Demo & `mcp:read` only block `propose_*`/`run_workflow`/`ask_coach`.
  - `test_mcp_grading_boundary.py`: Verify MCP cannot mutate `SkillState`, `ExamAnswer`, or `Evidence` directly (`READONLY_FIELD` / `UNKNOWN_RESOURCE_KIND` deny) and grading runs exclusively via `run_workflow("exam", ...)` -> `Exam`/Judge-v2.
- [ ] **Step 2: Run tests to verify FAIL**
- [ ] **Step 3: Implement `tools_bridge.py`, `resources_bridge.py`, `prompts_bridge.py`, `elicitation.py` & upgrade `server.py`**
  Preserve `create_mcp_evidence_server` for R3 tests (`test_r3_mcp_subagent.py`) and add `create_harness_mcp_server(...)`. Include progress notifications when `request_context.meta.progressToken` is supplied during `run_workflow` / `ask_coach`.
- [ ] **Step 4: Run tests to verify PASS**

### Task A3: `ask_coach` Domain Runner, Stdio Entrypoint, Streamable HTTP `/mcp` & Docs
**Files:**
- Create: `server/app/domains/study/mcp_coach.py`
- Create: `server/app/entrypoints/mcp_stdio.py`
- Create: `server/app/api/v1/mcp_http.py`
- Create: `docs/mcp/claude-code-setup.md`

- [ ] **Step 1: Write failing tests for `ask_coach`, stdio server init, and Streamable HTTP `/mcp` auth & `/api/v1/mcp/tokens`**
- [ ] **Step 2: Implement `mcp_coach.py` (delegating to StudySession + StudyChat + Pack + Twin), `mcp_stdio.py`, `mcp_http.py` (wrapping `StreamableHTTPSessionManager` + ASGI auth middleware + `/api/v1/mcp/tokens` CRUD), and `docs/mcp/claude-code-setup.md`**
- [ ] **Step 3: Run all W5-A tests + `test_r3_mcp_subagent.py` + `test_architecture_boundaries.py`**

---

## Phase 1 · Track W5-B · Memory Dreaming & Dream Report (`feat/w5b-memory-dreaming`)

### Task B1: Nightly Dreaming Core Engine (`server/app/ai/memory/long_term/dreaming.py`)
**Files:**
- Create: `server/app/ai/memory/long_term/dreaming.py`
- Modify: `server/app/ai/memory/long_term/__init__.py`
- Test: `server/tests/test_dreaming.py`

- [ ] **Step 1: Write failing tests in `server/tests/test_dreaming.py`**
  Cover:
  1. Token budget cap (`dreaming.nightly_token_budget = 1_000_000`, stops immediately when `tokens_used >= budget`).
  2. `memory.edit_approval == "required"` produces zero direct `MemoryItem`/`LearningTask` mutations and emits 1 batch `ToolInvocation` (`PENDING_APPROVAL`, `T2`); `"auto"` applies `T1` writes with `ConfigAuditLog`.
  3. Cloud profile (`dreaming_requires_byok=True`) skips with `BYOK_REQUIRED` when workspace has no BYOK key, and `dreaming.enabled` defaults to `False` on `cloud` / `True` on `self_hosted`.
  4. Zero writes to `exams`, `exam_questions`, `exam_answers`, `evidence`, `skill_states`, `competency_snapshots`.
  5. Same-day (`Asia/Shanghai`) idempotency (second run skips unless `force=True`) and `>= 2h` idle gate.
  6. `knowledge_links` contradiction discovery + duplicate merge + TTL decay.
  7. Dual-track `agent.md` induction callback invocation (`T1` audit + undo) & `delivery_habit` opportunity-streak maintenance callback invocation.
- [ ] **Step 2: Run test to verify FAIL**
- [ ] **Step 3: Implement `dreaming.py` (pure `ai` layer, accepting `DreamingHooks` protocol/dataclass for domain callbacks)**
- [ ] **Step 4: Run test to verify PASS**

### Task B2: Worker Integration, Domain Report API & `DreamReportCard.tsx`
**Files:**
- Create: `server/app/entrypoints/workers/dream_jobs.py`
- Create: `server/app/domains/learning/dream_report.py`
- Create: `server/app/api/v1/dreaming.py`
- Create: `web/src/interview/chat/DreamReportCard.tsx`
- Modify: `server/app/entrypoints/workers/project_worker/loop.py`
- Test: `web/tests/w5b-dream-report-card.test.mjs`, extend `server/tests/test_dreaming.py`

- [ ] **Step 1: Write failing backend & frontend tests**
- [ ] **Step 2: Implement `dream_jobs.py`, `dream_report.py`, `api/v1/dreaming.py`, `loop.py` hook, and `DreamReportCard.tsx`**
- [ ] **Step 3: Run backend (`test_dreaming.py`, `test_architecture_boundaries.py`) and frontend (`w5b-dream-report-card.test.mjs`) tests**

---

## Phase 1 · Track W5-C1 · Digital Twin M1, Knowledge Links, Cold-Start & Dual-Mode Coach (`feat/w5c1-twin-core`)

### Task C1.1: `knowledge_links.py`, 1-Hop RAG Recall & `card_import.py` Sync
**Files:**
- Create: `server/app/domains/learning/knowledge_links.py`
- Modify: `server/app/ai/rag/pipeline.py`
- Modify: `server/app/domains/project/card_import.py`
- Test: `server/tests/test_knowledge_links.py`

- [ ] **Step 1: Write failing tests** (6 relation types, idempotent upsert, 1-hop expansion inside `retrieve_library_hybrid`, `import_project_card` emitting `evidences`/`about_project` links).
- [ ] **Step 2: Implement & verify PASS**

### Task C1.2: `delivery_habits.py` Opportunity-Streak State Machine & `agent_md_sections.py`
**Files:**
- Create: `server/app/domains/learning/delivery_habits.py`
- Create: `server/app/domains/learning/agent_md_sections.py`
- Test: `server/tests/test_delivery_habits_lifecycle.py`, `server/tests/test_agent_md_dual_track.py`

- [ ] **Step 1: Write failing tests**
  - `test_delivery_habits_lifecycle.py`: First hit w/ quote -> `ObservedOnce`; 2nd cross-session hit -> `PinnedActive`; 3 casual chat turns WITHOUT `applies_to` scenario do NOT retire; 3 consecutive clean opportunity turns -> `MasteredRetired` + next-session greeting flag; `"这条不准"` downgrades `PinnedActive -> ObservedOnce` / `ObservedOnce -> DISMISSED`.
  - `test_agent_md_dual_track.py`: Fixed `## 对内讲解风格` & `## 对外考场标尺` sections, `<= 8` entries/section, `<= 600` total chars, duplicate/similar preference overwrites instead of appending, `## 对外考场标尺` protected from layman rewrite, `T1` `AuthoredStore` + `ConfigAuditLog` undo works.
- [ ] **Step 2: Implement & verify PASS**

### Task C1.3: 4-Block `profile_card.py` (`<= 1,200` tokens), `auto_recall.py`, `project_intake` + Cold-Start & `narratives.py`
**Files:**
- Create: `server/app/domains/learning/profile_card.py`
- Create: `server/app/ai/harness/context/auto_recall.py`
- Create: `server/app/domains/project/intake_workflow.py`
- Create: `server/app/domains/project/narratives.py`
- Test: `server/tests/test_profile_card_budget.py`, `server/tests/test_auto_recall.py`, `server/tests/test_project_intake.py`

- [ ] **Step 1: Write failing tests**
  - `profile_card.py`: Always `<= 1,200` tokens via `DEFAULT_TOKEN_COUNTER`; 4 blocks (`求职靶心` w/ JD Top 3, `项目底牌` w/ provenance + answerability + known limitations, `真实战力` w/ SkillState + latest 3 independent misses + due RETEST, `盯防病灶` max 2 `PinnedActive`); empty blocks show `"尚未了解，可在『分身眼中的你』补充"`; cold-start trigger when `>= 2` blocks empty.
  - `auto_recall.py`: Returns 3–5 relevant items w/ provenance + 1-hop links for tail injection (never alters `messages[0]`).
  - `intake_workflow.py` & `narratives.py`: 5-question reverse interview updates `user_statement` & coverage/answerability (`>= 90%`); generates 1/3/10m narratives + 30-Q answer bank with evidence refs.
- [ ] **Step 2: Implement & verify PASS**

### Task C1.4: Dual-Mode Coach Contract, `CoachRetakeCard.tsx`, `JdBattlegroundCard.tsx`, `/settings/twin` & `messages[0]` Pinning
**Files:**
- Create: `server/app/domains/study/coach_contract.py`
- Create: `server/app/api/v1/twin.py`
- Modify: `server/app/domains/study/chat/turn_loader.py`, `post_turn.py`, `prompt_composer.py`
- Create: `web/src/interview/settings/TwinProfile.tsx`
- Create: `web/src/interview/chat/CoachRetakeCard.tsx`
- Create: `web/src/interview/chat/JdBattlegroundCard.tsx`
- Modify: `web/src/interview/teaching/teachingTypes.ts`, `TeachingRenderers.tsx`, `TeachingLayoutComposer.tsx`
- Test: `server/tests/test_coach_retake_and_contract.py`, `web/tests/w5c1-twin-and-cards.test.mjs`

- [ ] **Step 1: Write failing tests**
  - `messages[0]` SHA-256 stays identical across multiple turns in a session while `pinned_profile_card` is pinned; fact correction on `/api/v1/twin/facts/correct` updates next session's card and excludes superseded fact.
  - `coach_retake_card` validator strips `delivery_issue` if verbatim quote is absent from turn answer, caps auto-cards at `3`/session, suppresses auto-cards when `session.coach_feedback == "off"` (unless explicit `force_retake`), downgrades `script_90s` if no user evidence anchor.
  - `jd_battleground_card` builds 🟢/🟡/🔴 sections accurately from `JdSource` + `ProjectCard` + `SkillState`.
- [ ] **Step 2: Implement & verify PASS**

---

## Phase 1 · Track W5-C2 · M2 Elastic Voice Mock & M3 Post-Interview Debrief (`feat/w5c2-voice-mock-debrief`)

### Task C2.1: Elastic Voice Mock Director (`mock_graph.py`), Workflow, Calibration Grading & Battle Report
**Files:**
- Modify: `server/app/ai/harness/workflow/mock_graph.py`
- Create: `server/app/domains/study/voice_mock_workflow.py`
- Create: `server/app/api/v1/voice_mock.py`
- Modify: `web/src/interview/voice/VoiceCallPod.tsx`
- Test: `server/tests/test_voice_mock_director.py`, `web/tests/w5c2-voice-mock-and-debrief.test.mjs`

- [ ] **Step 1: Write failing tests**
  - `VoiceMockDirector` probes `>= 5` levels when `probe_deeper` and block time >90s, strictly stops at `per_question_probe_safety_cap = 6`, enforces `>= 8` Q&As, emits tail clock directive (never in `messages[0]`).
  - Consulting `voice_mock` binds pre-built `exhibit` + `answer_key` calibration Case questions.
  - `"我卡住了"` marks question `ASSISTED` -> `TRANSCRIPT_CONFIRMED` -> `rubric_judge` runs unmodified -> `ASSISTED` question does NOT update `SkillState`, unassisted calibration question DOES update `SkillState`.
  - Daily limit (`voice.daily_mock_limit = 2`) blocks 3rd session for platform-quota workspace and prompts BYOK; 24h pause/resume works cleanly; battle report contains real cost + batch `RETEST` card.
- [ ] **Step 2: Implement & verify PASS**

### Task C2.2: Post-Interview Debrief (`interview_debrief`) & `DebriefPanel.tsx`
**Files:**
- Create: `server/app/domains/project/debrief_workflow.py`
- Create: `server/app/api/v1/debrief.py`
- Create: `web/src/interview/chat/DebriefPanel.tsx`
- Test: `server/tests/test_interview_debrief.py`, extend `web/tests/w5c2-voice-mock-and-debrief.test.mjs`

- [ ] **Step 1: Write failing tests** (redacted transcript + 3m voice quick-note, zero raw audio persisted on server, speaker swap, 🟢/🟡 `Missed Flex` w/ evidence link + 90s script + `"准/不准"` telemetry, `PolicyDecisionCard` batch bank commit + `knowledge_links(relation="asked_in")` + `RETEST`).
- [ ] **Step 2: Implement & verify PASS**

---

## Phase 1.5 & Phase 2 · Integration, Benchmarks, Browser E2E, Redline Review & CI (Coordinator)

- [ ] Merge `W5-A`, `W5-B`, `W5-C1`, `W5-C2` into `feat/wave5-mcp-dreaming-twin`.
- [ ] Wire `server/app/main.py`, `entrypoints/capability_plugins.py`, `domains/{study,learning,project}/plugin.py`, `dreaming.py` domain hooks, `InterviewWorkspace.tsx` (`/settings/twin`), `InterviewSettings.tsx`, `ChatWorkspace.tsx`, `MessageFeedbackBar.tsx`, `OnboardingWizard.tsx`.
- [ ] Run full local Python test suites (`server/run_isolated_tests.py`, `packages/codekit/tests`, `packages/cli/tests`) + frontend/extension (`npm test`, MV3 extension tests, `npm run typecheck`, `npm run build` with `VITE_API_BASE=/api/v1` and local `.tmp-build`).
- [ ] Extend `server/acceptance/generality/` with Wave 5 Digital Twin cases & metrics and run live generality benchmark -> `docs/benchmarks/generality-wave5-20261211.json`.
- [ ] Run Headless Chromium Playwright Browser E2E on isolated `*_test` DB + built preview (`standard` zero 403/500 + `owner`, `/settings/twin`, `CoachRetakeCard`, `VoiceCallPod` mock flow, `DebriefPanel` `Missed Flex` flow, `DreamReportCard`, Light/Dark, `1440px` & `390px` zero horizontal overflow).
- [ ] Run independent read-only `redline-reviewer` (`VERDICT: APPROVED`).
- [ ] Push `feat/wave5-mcp-dreaming-twin`, open PR to `dev`, `gh run watch --exit-status` until 4/4 CI checks green, merge PR, clean up all wave5 worktrees/branches/temp DBs/editable pip residuals, update `handoff.md`, and spawn Wave 6 conversation.
