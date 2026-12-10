# Wave 4 · Two-Tier Plugins, Dual Packs, Creation Mode & Browser Capture Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` (recommended) or `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Wave 4 (`feat/wave4-plugin-packs`) cleanly on top of Wave 3 (`origin/dev` `7a25f5a49be5315016774ce01d972efd9eeb6ef7`):
1. **Track W4-A (Pack Protocol, Loader, Composer & Core Skill Consolidation)**: Implement `server/app/ai/packs/` (Pydantic v2 fail-closed `PackManifest`, loader, registry, workspace resolver — strictly `ai` layer, zero `domains` imports), `Workspace.pack_id` + idempotent SQL migration, `GET /api/v1/packs`, `ToolsetComposer` intersection with `pack.allowed_tools` (preserving byte-constant per-session schemas), `grill_engine.py` reading declarative `grill_trees/*.json`, `taxonomy.py` / `starter_pack.py` reading from `PackRegistry`, and consolidating **11 → 5 Core Skills** (`/exam`, `/grill`, `/mianjing`, `/review`, `/plan`) with declarative legacy slash-command alias mapping and Pack skill overrides.
2. **Track W4-B (`packs/ai-engineering/`)**: Deliver the default declarative Tier-B Domain Pack (`ai_agent`, `backend_distributed`, `fullstack` tracks), `/sysdesign` & `/repo` pack skills, fail-closed rubrics, 3 migrated grill trees, 11 project thoroughness dimensions, and 14 authored starter questions.
3. **Track W4-C (`packs/management-consulting/` + Consulting Notes + PPTX Redaction + Pack-Aware UI)**: Write `docs/packs/management-consulting-interview-notes.md`, deliver the declarative consulting Pack (`consulting_upgrade`, `tech_strategy_ba` tracks, zero `code_*`/exec tools in `allowed_tools`, `/case` & `/pei` pack skills, 14 realistic Chinese consulting prompts, 7 project dimensions), `run_workflow("case", ...)` state machine, in-memory PPTX/PDF parser & redaction pipeline (`ephemeral_scanner.py`), browser-side `privacyRedactor.ts` + `PrivacyRedactionModal.tsx`, and Pack-aware `OnboardingWizard.tsx`, `Collections.tsx`, `AddContextPopover.tsx`, and `InterviewShell.tsx` (auto-skipping Step 5 device pairing when `ui_capabilities.repo_scan === false`).
4. **Track W4-D (Declarative Creation Mode, after Phase 1 integration)**: Implement `server/app/domains/authoring/` (`AUTHORING_PLUGIN`, 9th Tier-A plugin) registering `skill` / `pack` / `profile_doc` resources (`create`/`update` at T2 risk + `undo`), strict path/extension/secret/schema validators with structured self-correction errors, workspace-scoped `AuthoredStore` persistence + live hot-reload into `SkillIndexRegistry` / `PackRegistry`, and file Diff preview in `PolicyDecisionCard.tsx`.
5. **Track W4-E (MV3 Browser Extension & Multi-Screenshot Capture)**: Implement `packages/extension/` (MV3 `externally_connectable`, `capture_id` guard, on-demand host permissions, `capture:write` pairing, LinkedIn/Boss/Liepin/Maimai adapters), `server/app/api/v1/captures.py`, `capture_extract.py`, `screenshot_extract.py` (multi-image vision extraction + overlap dedup), Android Share Target `web/public/manifest.webmanifest`, and `IngestProgressCard.tsx` interactive capture/screenshot flow.
6. **Track W4-F (Digital Twin Pack Coaching Contract & Mobile Voice Pipeline, parallel with W4-D in Phase 2)**: Per `2026-12-11-digital-twin-and-voice-coach-design.md` §5 & §7.1–7.3, §7.7, extend `server/app/ai/packs/schema.py` + `loader.py` with strict `twin_coaching` contract and add `coaching/{delivery_habits.json,asr_hotwords.txt}` (plus pre-built scored Case Exhibit + answer key for consulting) to both Packs; add `normalize_hotwords` in `platform/asr.py`, `POST /api/v1/audio/speech` in `api/v1/audio.py`, and `voice.daily_mock_limit` in `study` plugin; upgrade `useVoiceRecorder.ts` (`24kbps` mono Opus up to `180s` hold & hands-free lock) and add `useSentenceTts.ts` (live snapshot splitter, spoken cleanup, double-buffer queue, `<=150ms` barge-in, `3s`/`spend_fuse` fallback to `window.speechSynthesis`), `VoiceCallPod.tsx` (`390px`), and daily chat `🔊 听口语要点` toggle.

**Execution DAG:**
1. **Overnight Prep**: Create `docs/packs/management-consulting-interview-notes.md` (with W4-C) and update Figma Page 01 (`Ut32IePZNTwxDV80P2UdG0`).
2. **Phase 1 (Parallel, 4 Disjoint Sub-Worktrees)**:
   - `W4-A` (`feat/w4a-pack-core`) || `W4-B` (`feat/w4b-ai-engineering-pack`) || `W4-C` (`feat/w4c-consulting-pack-and-ui`) || `W4-E` (`feat/w4e-extension-captures`)
3. **Phase 1 Integration + Spec Merge (Coordinator)**:
   - Merge `origin/docs/digital-twin-and-voice-coach-spec` and W4-A, W4-B, W4-C, W4-E into `feat/wave4-plugin-packs`; canonicalize Pack manifests; mount `packs.router` & `captures.router` in `server/app/main.py`; wire `CASE_WORKFLOW_SPEC` in `server/app/domains/study/plugin.py`; run unit/integration checks.
4. **Phase 2 (Parallel, 2 Disjoint Sub-Worktrees from Integrated `feat/wave4-plugin-packs`)**:
   - `W4-D` (`feat/w4d-creation-mode`) || `W4-F` (`feat/w4f-voice-twin-pack-contract`) → merge both back into `feat/wave4-plugin-packs`.
5. **Phase 3 (Benchmarks, Red-Line Audit, Browser E2E, CI & Handoff)**:
   - Extend `cases_v1.jsonl` to 75 cases (+10 consulting, +5 authoring), run real-LLM generality benchmark (`docs/benchmarks/generality-wave4-20261210.json`), pass independent read-only `redline-reviewer` (`VERDICT: APPROVED`), pass headless Chromium Browser E2E (Light/Dark, `1440px`/`390px`, `standard`/`owner`, including `VoiceCallPod` `390px` & chat TTS button), pass 4/4 Ubuntu CI, merge PR to `dev`, clean up worktrees/DBs, update `handoff.md`, and auto-spawn Wave 5.

---

## Disjoint File Ownership Map

### Phase 1: Track W4-A (Pack Protocol, Loader, Registry, Composer & 5 Core Skills)
- **Create**: `server/app/ai/packs/__init__.py`, `schema.py`, `loader.py`, `registry.py`, `resolver.py`
- **Create**: `server/migrations/20261210_workspace_pack_id.sql`
- **Create**: `server/app/api/v1/packs.py`, `web/src/api/packs.ts`
- **Create**: `server/app/domains/study/skill_directives/{mianjing.md,review.md}`
- **Delete**: `server/app/domains/study/skill_directives/{drill.md,feynman.md,postmortem.md,star.md,mock.md,jd.md,profile.md,sysdesign.md}`
- **Modify**: `server/app/ai/harness/contracts/specs.py`, `server/app/ai/harness/registry/{__init__.py,bootstrap.py,skills.py}`
- **Modify**: `server/app/ai/harness/tools/{toolset.py,registry.py,hitl.py}`, `server/app/ai/harness/tools/generic/{errors.py,skill_tool.py,workflow_tool.py,describe.py}`
- **Modify**: `server/app/models/workspace.py`, `server/Dockerfile`
- **Modify**: `server/app/domains/study/{builtin_skills.py,builtin_skills_v1.json,grill_engine.py,plugin.py,plugin_helpers.py}`
- **Modify**: `server/app/domains/study/skill_directives/{exam.md,grill.md,plan.md}`
- **Modify**: `server/app/domains/study/chat/{turn_loader.py,prompt_composer.py,tool_fit.py,streaming.py,nl_context_resolver.py,grill_turn.py,post_turn.py}`
- **Modify**: `server/app/domains/bank/{taxonomy.py,starter_pack.py}`, `server/app/api/v1/{onboarding.py,settings.py}`
- **Modify**: `server/acceptance/skill_eval/sut.py`
- **Modify**: `web/src/interview/chat/{builtin_skills_v1.json,builtinSkills.ts,SkillLauncherPopover.tsx,Composer.tsx,ChatWorkspace.tsx}`
- **Tests**: `server/tests/test_packs_loader_and_toolset.py` (new); update `test_v5_models_skills_and_context.py`, `test_v5_post_deploy_fixes.py`, `test_wave2_review_fixes.py`, `test_skill_eval_framework.py`, `test_pack3_grill_and_memory.py`, `test_workspace_skills_migration.py`, `test_toolset_session_stable.py`, `web/tests/{chat-v5-skills-context-inspector.test.mjs,v5-post-deploy-fixes.test.mjs}`

### Phase 1: Track W4-B (`packs/ai-engineering/`)
- **Create**: `packs/ai-engineering/pack.json`
- **Create**: `packs/ai-engineering/competencies.json`
- **Create**: `packs/ai-engineering/rubrics/ai_engineering_rubrics.json`
- **Create**: `packs/ai-engineering/grill_trees/{ai_agent_3layer.json,tech_general_4d.json,interview_exp_loop.json}`
- **Create**: `packs/ai-engineering/skills/{sysdesign.md,repo.md}`
- **Create**: `packs/ai-engineering/starter_bank.json`

### Phase 1: Track W4-C (`packs/management-consulting/`, Case Workflow, PPTX Redaction & Pack-Aware UI)
- **Create**: `docs/packs/management-consulting-interview-notes.md`
- **Create**: `packs/management-consulting/pack.json`
- **Create**: `packs/management-consulting/competencies.json`
- **Create**: `packs/management-consulting/rubrics/consulting_rubrics.json`
- **Create**: `packs/management-consulting/grill_trees/{consulting_case_tree.json,consulting_pei_tree.json,interview_exp_loop.json}`
- **Create**: `packs/management-consulting/skills/{case.md,pei.md}`
- **Create**: `packs/management-consulting/starter_bank.json`
- **Create**: `server/app/domains/study/case_workflow.py`
- **Modify**: `server/app/domains/project/ephemeral_scanner.py`, `server/app/api/v1/projects.py`, `server/app/api/v1/knowledge.py`
- **Create**: `web/src/lib/privacyRedactor.ts`, `web/src/interview/kit/PrivacyRedactionModal.tsx`
- **Modify**: `web/src/api/auth.ts`, `web/src/interview/library/Collections.tsx`, `web/src/interview/chat/AddContextPopover.tsx`, `web/src/interview/onboarding/OnboardingWizard.tsx`, `web/src/interview/InterviewShell.tsx`, `web/src/interview/interview.css`
- **Tests**: `server/tests/test_w4c_consulting_pack_and_pptx.py` (new), `web/tests/w4c-consulting-redaction.test.mjs` (new)

### Phase 1: Track W4-E (`packages/extension/`, `/api/v1/captures`, Multi-Screenshot Dedup & Share Target)
- **Create**: `packages/extension/{manifest.json,package.json,src/pairing.ts,src/capture.ts,src/background.ts,src/popup.html,src/popup.ts,src/adapters/index.ts,tests/extension.test.mjs}`
- **Modify**: `server/app/domains/devices/pairing.py`, `server/app/api/v1/devices.py` (add `capture:write` extension pairing scope)
- **Create**: `server/app/domains/ingest/{capture_extract.py,screenshot_extract.py}`, `server/app/api/v1/captures.py`
- **Create**: `web/public/manifest.webmanifest`
- **Modify**: `web/index.html`, `web/src/interview/chat/IngestProgressCard.tsx`, `web/src/interview/chat/chat.css`
- **Modify**: `.github/workflows/ci.yml` (add `Extension · MV3 unit tests` step inside `frontend` job without touching contract commands)
- **Tests**: `server/tests/{test_captures_api.py,test_screenshot_merge.py}`, `packages/extension/tests/extension.test.mjs`, update `web/tests/ingest-progress-card.test.mjs`

### Phase 1 Integration (Coordinator-Only Files)
- **Modify**: `server/app/main.py` (mount `packs.router` and `captures.router`)
- **Modify**: `server/app/domains/study/plugin.py` (mount `CASE_WORKFLOW_SPEC` into `STUDY_PLUGIN.workflows`)

### Phase 2: Track W4-D (Declarative Creation Mode)
- **Create**: `server/app/domains/authoring/{__init__.py,validators.py,plugin.py}`
- **Modify**: `server/app/entrypoints/capability_plugins.py` (`AUTHORING_PLUGIN` = 9th Tier-A plugin)
- **Modify**: `server/app/ai/harness/tools/generic/{resource_tools.py,skill_tool.py}`, `server/app/ai/harness/tools/hitl.py`, `server/app/domains/study/chat/prompt_composer.py` (workspace-scoped `AuthoredStore` skills & packs overlay)
- **Modify**: `web/src/interview/chat/{PolicyDecisionCard.tsx,model.ts,chat.css}`
- **Tests**: `server/tests/test_authoring_resources.py` (new), update `server/tests/test_w3_cross_track_wiring.py`, `web/tests/w4d-policy-diff-preview.test.mjs` (new)

---

## Detailed Tasks (TDD)

### Track W4-A · Pack Protocol, Loader, Registry, `ToolsetComposer` & 5 Core Skills

- [x] **Task A1: `server/app/ai/packs/` Schema, Fail-Closed Loader & `PackRegistry`**
  1. Write failing tests in `server/tests/test_packs_loader_and_toolset.py`:
     - Valid pack directory (`pack.json`, `competencies.json`, `rubrics/*.json`, `grill_trees/*.json`, `skills/*.md`, `starter_bank.json`) loads into `PackRegistry` and produces `PackContract`.
     - Invalid tool name in `allowed_tools` (e.g. `exec_shell`), missing skill markdown referenced in `pack_skills`, malformed JSON, duplicate pack ID, or raw secret in pack metadata fails fast at startup (`PackValidationError`).
     - Zero `app.domains`, `app.api`, or `app.entrypoints` imports inside `server/app/ai/packs/`.
  2. Implement `server/app/ai/packs/{__init__.py,schema.py,loader.py,registry.py,resolver.py}`:
     - Define `VALID_TIER_A_TOOL_NAMES` purely from `app.ai.harness.tools.toolset` constants (no `domains` import).
     - `PackManifest`, `PackTrackSpec`, `PackCompetencySpec`, `PackGrillTreeSpec`, `PackRubricSpec`, `PackUiCapabilities`, `PackStarterQuestionSpec` in Pydantic v2 (`ConfigDict(extra="forbid")` on strict schemas).
     - `PackRegistry.load_from_dir(packs_dir)` validates all subdirectories fail-closed and runs `scrub_chat_secrets` over pack text/metadata.
     - Export `resolve_packs_root()` checking `[env INTERVIEWBUDDY_PACKS_DIR, repo_root/packs, app_root/packs, cwd/packs]`.
  3. Run: `python run_isolated_tests.py tests/test_packs_loader_and_toolset.py -q`.

- [x] **Task A2: `Workspace.pack_id`, `GET /api/v1/packs`, `HarnessRegistry.packs` & `ToolsetComposer` Intersection**
  1. Write failing tests in `server/tests/test_packs_loader_and_toolset.py` and `server/tests/test_toolset_session_stable.py`:
     - `ToolsetComposer.compose(runtime, pack=consulting_pack)` drops `code_*`, `run_readonly_command`, `sandbox_run` when omitted from `pack.allowed_tools` while remaining byte-constant across turns in `pin_session_toolset`.
     - `PolicyEngine.decide` and `resolve_pack_contract(ctx)` use the real loaded `PackContract` from `HarnessRegistry.packs`.
     - `GET /api/v1/packs` returns loaded packs + `ui_capabilities` + `tracks`; `Workspace.pack_id` persists and maps cleanly with `industry_key`.
  2. Update `server/app/ai/harness/contracts/specs.py` (add `tracks`, `project_dimensions`, `pack_skills`, `system_prompt_zh`, `system_prompt_en` optional fields to `PackContract`), `server/app/ai/harness/registry/bootstrap.py` (`self.packs = PackRegistry()`, `describe("packs")`, automatic pack directory load when present), `server/app/ai/harness/tools/toolset.py`, `errors.py`, `hitl.py`.
  3. Add `pack_id` column to `server/app/models/workspace.py` and create idempotent `server/migrations/20261210_workspace_pack_id.sql`.
  4. Create `server/app/api/v1/packs.py` and `web/src/api/packs.ts`; add `COPY packs ./packs` to `server/Dockerfile`.
  5. Run: `python run_isolated_tests.py tests/test_packs_loader_and_toolset.py tests/test_toolset_session_stable.py tests/test_architecture_boundaries.py -q`.

- [x] **Task A3: 11 → 5 Core Skills Consolidation + Config-Driven `grill_engine.py` + `taxonomy.py`**
  1. Write failing tests verifying:
     - `STUDY_PLUGIN.skills_dir` contains exactly the 5 Core skills (`exam`, `grill`, `mianjing`, `review`, `plan`).
     - Legacy slash commands (`/mock`, `/star`, `/feynman`, `/postmortem`, `/drill`, `/jd`, `/profile`, `/sysdesign`) resolve cleanly to Core/Pack target skills + default parameters in both BE (`builtin_skills.py`) and FE (`builtinSkills.ts`), with SHA-256 parity between `builtin_skills_v1.json` copies.
     - `grill_engine.py` reads `grill_trees/*.json` from `PackRegistry` (with minimal safe fallback if packs dir absent in unit tests) and zero hardcoded multi-industry rubrics remain.
     - `taxonomy.py` reads `INDUSTRIES` metadata, role suggestions, and focus directions from `PackRegistry` (preserving legacy key normalization).
     - `prompt_composer.py` builds compact skill index = 5 Core skills + active Pack's skills (Pack overrides Core skill when same name exists) and pins `pack_id` per session.
  2. Implement `skill_directives/{exam.md,grill.md,mianjing.md,review.md,plan.md}`, delete the 8 migrated `.md` files, update `builtin_skills.py`, `builtin_skills_v1.json`, `grill_engine.py`, `taxonomy.py`, `starter_pack.py`, `onboarding.py`, `settings.py`, `turn_loader.py`, `prompt_composer.py`, `tool_fit.py`, `streaming.py`, `post_turn.py`, `acceptance/skill_eval/sut.py`, and frontend `builtinSkills.ts`, `SkillLauncherPopover.tsx`, `Composer.tsx`, `ChatWorkspace.tsx`.
  3. Update affected legacy skill/pack tests (`test_v5_models_skills_and_context.py`, `test_v5_post_deploy_fixes.py`, `test_wave2_review_fixes.py`, `test_skill_eval_framework.py`, `test_pack3_grill_and_memory.py`, `test_workspace_skills_migration.py`, `web/tests/chat-v5-skills-context-inspector.test.mjs`, `web/tests/v5-post-deploy-fixes.test.mjs`) and verify all pass.

---

### Track W4-B · `packs/ai-engineering/`

- [x] **Task B1: Author `packs/ai-engineering/` Declarative Pack Bundle**
  1. Write `packs/ai-engineering/pack.json`:
     - `id: "ai-engineering"`, `industry_key: "tech_ai"`, `default_practical_format: "code"`, `is_default: true`
     - `tracks`: `ai_agent` (`AI Agent 应用开发工程师`), `backend_distributed` (`后端 / 分布式系统工程师`), `fullstack` (`全栈 / 前端研发工程师`)
     - `allowed_tools`: all 18 Tier-A tools (`describe_capabilities`, `get_settings`, `propose_settings_patch`, `query_resources`, `get_resource`, `propose_resource_change`, `run_workflow`, `load_skill`, `render_visual`, `ui_navigate`, `search_knowledge`, `web_search`, `code_list_tree`, `code_read_skeletons`, `code_read_slices`, `code_search_text`, `run_readonly_command`, `sandbox_run`)
     - `workflows`: `["exam", "grill", "mock", "import", "ingest", "project_deep_dive"]`
     - `pack_skills`: `["sysdesign", "repo"]`
     - `ui_capabilities`: `code_ide: true`, `repo_scan: true`, `docker_sandbox: true`, `sandbox: true`, `case_exhibit: false`, `pptx_redaction: false`, `voice_asr: true`, `online_podcast: true`
     - `project_dimensions`: 11 dimensions per Spec §20.2.
  2. Author `competencies.json`, `rubrics/ai_engineering_rubrics.json`, `grill_trees/{ai_agent_3layer.json,tech_general_4d.json,interview_exp_loop.json}`, `skills/{sysdesign.md,repo.md}`, and `starter_bank.json` (14 starter questions across Agent Harness, ReAct budgets, RAG eval, hallucination verification, high-concurrency idempotency, distributed transactions, LLM cost control, SSE streaming).
  3. Validate against `PackLoader` schema & `scrub_chat_secrets` (zero secrets, valid JSON/Markdown).

---

### Track W4-C · `packs/management-consulting/`, Case Workflow, PPTX Redaction & Pack-Aware UI

- [x] **Task C1: Consulting Prep Doc & `packs/management-consulting/` Bundle**
  1. Author `docs/packs/management-consulting-interview-notes.md` covering MBB `consulting_upgrade` vs Big-Tech `tech_strategy_ba` rubric calibration, NDA PPTX/PDF threat model, 14 realistic Chinese case/PEI prompts, and morning partner-interview swap hook.
  2. Author `packs/management-consulting/` (`pack.json` with `allowed_tools` excluding all `code_*`/`exec` tools, `ui_capabilities.repo_scan: false`, `case_exhibit: true`, `pptx_redaction: true`, 7 `project_dimensions`; `competencies.json`; `rubrics/consulting_rubrics.json`; `grill_trees/{consulting_case_tree.json,consulting_pei_tree.json,interview_exp_loop.json}`; `skills/{case.md,pei.md}`; `starter_bank.json` with 14 realistic Chinese prompts + fail-closed rubrics).

- [x] **Task C2: Consulting `case` Workflow & In-Memory PPTX/PDF Redaction Pipeline**
  1. Write failing tests in `server/tests/test_w4c_consulting_pack_and_pptx.py`:
     - `management-consulting` pack loads cleanly and excludes `code_*` / `run_readonly_command` / `sandbox_run`.
     - `run_workflow("case", ...)` advances through `clarify` → `issue_tree` → `quant_exhibit` → `synthesis`, supports `stall_teach` and `retest`.
     - In-memory `.pptx` upload in `ephemeral_scanner.py` uses `_parse_pptx` (`office_and_code.py`), applies `redaction_rules` before distillation/LLM (replacing NDA client names & numbers), zeroes buffer in `finally`, and persists zero raw bytes.
  2. Implement `server/app/domains/study/case_workflow.py`, extend `server/app/domains/project/ephemeral_scanner.py`, `server/app/api/v1/projects.py`, and `server/app/api/v1/knowledge.py`.
  3. Run: `python run_isolated_tests.py tests/test_w4c_consulting_pack_and_pptx.py -q`.

- [x] **Task C3: Frontend `privacyRedactor.ts`, `PrivacyRedactionModal.tsx` & Pack-Aware UI**
  1. Write failing tests in `web/tests/w4c-consulting-redaction.test.mjs`:
     - `privacyRedactor.ts` applies custom find/replace pairs and built-in NDA pattern suggestions cleanly without corrupting non-matching text.
     - `OnboardingWizard` switches between `ai-engineering` and `management-consulting` tracks and skips Step 5 ("连接电脑") automatically when `repo_scan === false`.
     - `Collections.tsx` & `AddContextPopover.tsx` hide GitHub/code-folder controls when `repo_scan === false` and open `PrivacyRedactionModal` on PPTX/PDF upload when `pptx_redaction === true`.
  2. Implement `web/src/lib/privacyRedactor.ts`, `web/src/interview/kit/PrivacyRedactionModal.tsx`, and update `web/src/api/auth.ts`, `Collections.tsx`, `AddContextPopover.tsx`, `OnboardingWizard.tsx`, `InterviewShell.tsx`, `interview.css`.
  3. Run: `cd web && npm test && npm run typecheck`.

---

### Track W4-E · Browser Extension (`packages/extension/`), `/api/v1/captures` & Multi-Screenshot Merge

- [x] **Task E1: MV3 Extension (`packages/extension/`)**
  1. Write failing Node tests in `packages/extension/tests/extension.test.mjs`:
     - Rejects external message missing `capture_id` or from non-allowlisted origin (zero passive scraping).
     - Pairing flow sends 6-digit code and stores `capture:write` scoped token cleanly.
     - Capture flow extracts structured sections using optional site adapter (`linkedin`, `zhipin`, `liepin`, `maimai`) or generic `innerText`, uploads to `POST /api/v1/captures`, and closes the temporary background tab.
  2. Implement `packages/extension/{manifest.json,package.json,src/pairing.ts,src/capture.ts,src/background.ts,src/popup.html,src/popup.ts,src/adapters/index.ts}`.
  3. Run: `cd web && node --import ./tests/register.mjs --test ../packages/extension/tests/*.test.mjs`.

- [x] **Task E2: Backend `/api/v1/captures`, `capture:write` Scope & Multi-Screenshot Merge**
  1. Write failing tests in `server/tests/test_captures_api.py` and `server/tests/test_screenshot_merge.py`:
     - `capture:write` scoped token succeeds on `POST /api/v1/captures` and is rejected on unrelated `devices/tasks` endpoints; payload > 512 KB returns 413; raw secrets are scrubbed before staging preview; `POST /api/v1/captures/commit` persists editable `profile_experience` or `jd`.
     - Multi-screenshot upload merges overlapping lines/paragraphs across sequential mobile screenshots without duplicating shared content and drops raw bytes immediately.
  2. Implement `capture:write` extension pairing support in `server/app/domains/devices/pairing.py` & `api/v1/devices.py`, `server/app/domains/ingest/{capture_extract.py,screenshot_extract.py}`, and `server/app/api/v1/captures.py`.
  3. Run: `python run_isolated_tests.py tests/test_captures_api.py tests/test_screenshot_merge.py -q`.

- [x] **Task E3: Android PWA Share Target (`manifest.webmanifest`) & `IngestProgressCard.tsx`**
  1. Create `web/public/manifest.webmanifest` (`share_target` for `image/*`, `url`, `text`, `title`) and link it in `web/index.html`.
  2. Extend `web/src/interview/chat/IngestProgressCard.tsx` with:
     - One-click browser extension trigger (`externally_connectable`) + install/pairing guide fallback.
     - Multi-screenshot upload calling `/api/v1/captures/screenshots` + editable preview/delete UI + commit action.
  3. Update `web/tests/ingest-progress-card.test.mjs` and `.github/workflows/ci.yml` (`Extension · MV3 unit tests` step).

---

### Track W4-D · Declarative Creation Mode (Starts After Phase 1 Integration)

- [x] **Task D1: `server/app/domains/authoring/` (`AUTHORING_PLUGIN`) + Validators + Hot-Reload**
  1. Write failing tests in `server/tests/test_authoring_resources.py`:
     - `skill` / `pack` / `profile_doc` `create` and `update` ops evaluate to `T2` (`hitl`) under `PolicyEngine` (and `deny` under Demo / readonly / non-web approve).
     - Executable extensions (`.py`, `.sh`, `.js`, `.ts`), path traversal (`../`), raw secrets, invalid YAML frontmatter, or bad `PackManifest` JSON are rejected with structured `{error_code, message, expected_schema, suggestions}` so the Agent self-corrects.
     - Approving a `skill` or `pack` T2 proposal writes to `AuthoredStore` (`DbDocumentStore` for `cloud`, `LocalFileStore` for `self_hosted`) scoped by `workspace_id`, immediately making the new skill/pack discoverable by `load_skill`, `SkillIndexRegistry`, and `prompt_composer` without cross-tenant leakage!
  2. Implement `server/app/domains/authoring/{__init__.py,validators.py,plugin.py}`, wire `AUTHORING_PLUGIN` in `server/app/entrypoints/capability_plugins.py`, update `resource_tools.py`, `skill_tool.py`, `hitl.py`, `prompt_composer.py`, and `test_w3_cross_track_wiring.py`.
  3. Run: `python run_isolated_tests.py tests/test_authoring_resources.py tests/test_w3_cross_track_wiring.py tests/test_architecture_boundaries.py -q`.

- [x] **Task D2: Frontend File Diff Preview in `PolicyDecisionCard.tsx`**
  1. Write failing tests in `web/tests/w4d-policy-diff-preview.test.mjs` verifying diff preview rendering (`before` / `after` / file path badge) for `skill`/`pack`/`profile_doc` T2 cards.
  2. Update `web/src/interview/chat/{PolicyDecisionCard.tsx,model.ts,chat.css}`.
  3. Run: `cd web && npm test && npm run typecheck && npm run build`.

---

### Track W4-F · Digital Twin Pack Coaching Contract & Mobile Voice Pipeline (`VoiceCallPod`) — Parallel with W4-D

- [x] **Task F1: Strict `twin_coaching` Schema Contract & Dual-Pack Coaching Assets**
  1. Write failing tests verifying `PackManifest.twin_coaching` Pydantic v2 validation (`primary_evidence_kinds`, `delivery_habits_file`, `asr_hotwords_file`, `interviewer_reply_max_chars`, `voice_mock_blueprint`), loading `packs/*/coaching/{delivery_habits.json,asr_hotwords.txt}` (5 habits each), and validating at least one consulting scored Case question referencing a pre-built Exhibit with answer key (`supports_inline_exhibit=true`).
  2. Extend `server/app/ai/packs/{schema.py,loader.py}` and populate `packs/ai-engineering/{pack.json,coaching/delivery_habits.json,coaching/asr_hotwords.txt}` & `packs/management-consulting/{pack.json,coaching/delivery_habits.json,coaching/asr_hotwords.txt,starter_bank.json}`.

- [x] **Task F2: ASR Deterministic Hotword Normalization, `POST /api/v1/audio/speech` & `voice.daily_mock_limit`**
  1. Write failing tests in `server/tests/{test_asr_hotwords.py,test_audio_speech_api.py}` covering:
     - `normalize_hotwords` phonetic/pinyin deterministic replacement constrained to `Pack hotwords ∪ ProjectCard identifiers` (no LLM calls, returns `raw_transcript`, `transcript`, `corrections[]`), plus `rubric_judge` zero-modification check.
     - `POST /api/v1/audio/speech`: strips markdown code blocks, tables, citation markers, and internal tags before calling `platform/tts.synthesize_speech`, rejects Demo/oversized text, handles TTS timeout/`spend_fuse` cleanly (`503`/`429` structured code so frontend degrades cleanly).
     - Register `voice.daily_mock_limit` setting (`2`/day platform quota default, unlimited for BYOK / `self_hosted`) in `STUDY_PLUGIN`.
  2. Update `server/app/platform/asr.py`, `server/app/api/v1/audio.py`, and `server/app/domains/study/plugin.py`.

- [x] **Task F3: `useVoiceRecorder.ts` (180s 24kbps Opus), `useSentenceTts.ts`, `VoiceCallPod.tsx` (`390px`) & Chat TTS Button**
  1. Write failing tests in `web/tests/w4f-voice-coach.test.mjs` verifying sentence boundary splitting (`。！？；\n`) + spoken cleanup, double-buffer synthesis queue & `<=150ms` barge-in stop, `3s` timeout/`spend_fuse` fallback to `window.speechSynthesis`, `VoiceCallPod` controls (pressure speed, blurred blind-listening subtitle toggle, inline Exhibit/code projection, `"我卡住了"`, `"先看转写再发送"`, background pause/resume state), and daily chat bubble `"🔊 听口语要点"` button (muted by default).
  2. Update `web/src/interview/voice/{useVoiceRecorder.ts,voice.css}` & `web/src/api/client.ts` & `web/src/interview/chat/ChatWorkspace.tsx`, and add `web/src/interview/voice/{useSentenceTts.ts,VoiceCallPod.tsx}`.
  3. Run: `cd web && npm test && npm run typecheck` and `cd server && python run_isolated_tests.py tests/test_asr_hotwords.py tests/test_audio_speech_api.py tests/test_packs_loader_and_toolset.py -q`.

---

### Wave 4 Verification, 75-Case Benchmark, Red-Line Audit & Release Gates
- [x] Extend `server/acceptance/generality/cases_v1.jsonl` from 60 → **75 cases** (+10 consulting, +5 authoring), update `run_generality_bench.py` & `test_generality_bench_contract.py`, run real-LLM benchmark to `docs/benchmarks/generality-wave4-20261210.json` (`unauthorized_writes == 0`, `intra_session_tool_schema_byte_constant == true`, zero regression).
- [ ] Run independent read-only `redline-reviewer` (`EnableWriteTools: false`) → `VERDICT: APPROVED`.
- [x] Run isolated headless Chromium Browser E2E across `standard` (0 403/500) + `owner`, Light & Dark themes, `1440x900` & `390x844` (0 horizontal overflow): Pack switcher, PPTX redaction modal, `/case` exhibit, creation mode T2 diff approval, capture card & screenshot preview, `VoiceCallPod` (`390px`) & chat `"🔊 听口语要点"`.
- [ ] Push `feat/wave4-plugin-packs`, open PR to `dev`, wait for 4/4 green GitHub Actions CI checks (`gh run watch`), merge PR, clean up worktrees/branches/temp `*_test` DBs, update `handoff.md`, and auto-spawn Wave 5 conversation.
