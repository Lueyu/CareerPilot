# Wave 3 · T1/T2 Topology, Data Split, `packages/codekit`, Device Mailbox & Link Ingest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` (recommended) or `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Wave 3 (`feat/wave3-topology-codekit-device`) cleanly on top of Wave 2 (`origin/dev` `f23f6377198d8860accf2a058edb1b3149a56692`):
1. Enforce the 2-topology model (`DEPLOYMENT_PROFILE = cloud | self_hosted` confined to `platform/runtime/`) with 300 MB user storage quota + pgvector `halfvec`, ObjectStore podcast audio (30-day TTL + segmented fast regen, zero PG `LargeBinary`), PG daily spend fuse + Plan B 1-repo/day cap, Demo read-only (`403 DEMO_READ_ONLY`), T1 mandatory account + 5-step Onboarding (`OnboardingWizard.tsx`), and server heavy-API `403 DEVICE_REQUIRED` boundaries.
2. Build `packages/codekit/` as the single implementation of source primitives, 3-tier repo index (`repo@sha` SQLite FTS5 + artifact-only vectors + 5 GB LRU cache), migrated `autopilot/` DAG with local `device.sqlite` checkpoints, thoroughness scoring (coverage matrix, 30-question adversarial answerability `>= 90%`, cross-consistency risks, git authorship), local library in-place indexing, `ProjectCard v1` contract (`docs/schemas/project-card.v1.json`), and idempotent `POST /api/v1/project-cards/import` (`<= 256 KB`, `scrub_chat_secrets` secondary scan, `repository_observation`).
3. Build host-native CLI (`packages/cli/`) + 9-kind Device Task Mailbox (`device_tasks` w/ 10m lease fencing, 24h TTL, token revocation, BYOK sync Plan C/A/B) + global offline degradation status bar (`DeviceStatusBar.tsx`).
4. Build local tiered execution (`codekit/exec_readonly.py` `git` read-only + `rg` argv whitelist, `codekit/sandbox.py` networkless `/repo` read-only Docker mount) and server `run_readonly_command` (T0) / `sandbox_run` (T2) gated by `ToolsetComposer` (`<= 18` tools, byte-constant per session) + remove server-side `app/platform/sandbox/`.
5. Build one-paste Link Ingest (`domains/ingest/`, `codekit/git_fetch.py`, `cli/host_policy.py` 3-tier host trust, `cli/auth_ladder.py` `gh`/helper -> GitHub Device Flow `awaiting_user_auth` -> local PAT, `IngestProgressCard.tsx`).

**Track W3-E Cutline Measurement (Measured Decision: SKIP):**
- Measured `server/app/domains/study/chat/service.py::message_stream` + `_StreamChannel` serialization overhead in Wave 3 baseline:
  - 3,600 chars / 90 live pushes: `0.58 ms` CPU total (`177,570 B` uncompressed snapshots vs `7,641 B` incremental deltas; >95% TLS gzip compressible).
  - 8,000 chars / 200 live pushes: `2.57 ms` CPU total (`834,600 B` uncompressed vs `17,092 B` deltas).
- Current `_StreamChannel` already uses `asyncio.Event` push + 0.5s DB reconciliation without polling loops; rewriting backend+frontend SSE wire protocol saves `< 3 ms` CPU per full reply. Per Master Plan line 178 & Handoff line 100, **skip Track W3-E** in Wave 3.

**Execution DAG:**
1. **Phase 1 (Parallel, Disjoint Worktrees)**: **Track W3-A** (`feat/w3a-platform-storage`) || **Track W3-B** (`feat/w3b-codekit-projectcard`)
2. **Phase 1 Integration**: Merge W3-A + W3-B into `feat/wave3-topology-codekit-device`, wire routers in `main.py`, run contract tests.
3. **Phase 2 (Parallel, Disjoint Worktrees)**: **Track W3-C** (`feat/w3c-cli-device-mailbox`) || **Track W3-D** (`feat/w3d-local-exec-sandbox`) || **Track W3-F** (`feat/w3f-link-ingest`)
4. **Phase 2 Integration & Gates**: Merge W3-C/D/F, wire device handlers + `INGEST_PLUGIN`, update CI (`packages/codekit` & `packages/cli`), refresh prompt manifest, run all unit/integration/benchmark/Browser E2E tests + `redline-reviewer` (`VERDICT: APPROVED`) + 4/4 Ubuntu CI → merge to `dev`.

---

## Disjoint File Ownership Map

### Phase 1: Track W3-A (Platform, Topology, Quota, Podcast ObjectStore, Onboarding)
- Modify: `server/app/platform/runtime/profile.py` (`ProfileDefaults`, `get_profile_defaults`)
- Create: `server/app/platform/runtime/capabilities.py`, `spend_fuse.py`, `storage_quota.py`
- Modify: `server/app/platform/runtime/__init__.py`
- Create: `server/app/platform/storage/__init__.py`, `object_store.py` (`ObjectStore`, `LocalDiskObjectStore`, `OssObjectStore`)
- Modify: `server/app/models/podcast.py` (drop `audio` `LargeBinary`; add `audio_object_key`, `audio_expires_at`, `tts_model`, `tts_voice`, `tts_speed`, `tts_params_json`, `cost_cny`, `generated_at`)
- Create: `server/migrations/20261210_halfvec_and_podcast_object_store.sql`
- Modify: `server/app/ai/rag/knowledge_indexer/store.py`, `server/app/ai/rag/bm25_and_hnsw.py`, `server/app/ai/rag/pipeline.py`, `server/app/ai/memory/long_term/ranking.py`, `server/app/ai/memory/long_term/nli_resolver.py`
- Modify: `server/app/domains/podcast/voice.py`, `jobs.py`, `library.py`
- Create: `server/app/api/v1/runtime.py`
- Modify: `server/app/api/v1/podcasts.py`, `auth.py`, `onboarding.py`, `knowledge.py`, `sandbox.py`
- Modify: `server/app/ai/harness/tools/generic/search_tool.py`
- Modify: `server/app/main.py`
- Modify: `server/tests/test_architecture_boundaries.py`
- Create: `web/src/api/runtime.ts`
- Modify: `web/src/api/podcasts.ts`, `web/src/api/auth.ts`
- Modify: `web/src/interview/onboarding/OnboardingWizard.tsx`, `OnboardingContext.tsx`, `onboarding.css`
- Create: `web/src/interview/settings/StorageQuotaCard.tsx`
- Modify: `web/src/interview/InterviewSettings.tsx`, `web/src/interview/auth/AuthGate.tsx`
- Modify: `web/src/interview/library/Podcasts.tsx`, `web/src/podcasts/library/EpisodeList.tsx`, `web/src/podcasts/library/model.ts`, `web/src/podcasts/usePodcastAudio.ts`
- Create: `docs/adr/0013-two-topologies-codekit-and-device-tasks.md`
- Modify: `docs/adr/0007-accepted-no-code-sandbox.md`
- Tests: `server/tests/test_w3a_topology_quota_podcast.py`, update `test_podcasts.py`, `test_r2_docker_sandbox.py`, `test_workspace_llm_and_onboarding.py`, `web/tests/w3a-onboarding-podcast.test.mjs`

### Phase 1: Track W3-B (`packages/codekit/`, `ProjectCard v1`, Thoroughness, Card Import)
- Create: `packages/codekit/pyproject.toml`, `packages/codekit/codekit/__init__.py`, `sources.py`, `indexer.py`, `semantic.py`, `cache.py`, `coverage.py`, `answerability.py`, `consistency.py`, `authorship.py`, `local_library.py`, `card_builder.py`, `autopilot/*` (migrated from `server/app/domains/project/autopilot/` w/ `device.sqlite` checkpointing)
- Create: `docs/schemas/project-card.v1.json`
- Modify: `server/Dockerfile`, `docker-compose.yml`
- Create: `server/app/models/project_card.py`, `server/migrations/20261210_project_cards.sql`
- Modify: `server/app/models/__init__.py`
- Create: `server/app/domains/project/card_schema.py`, `card_import.py`, `runtime_cfg.py`
- Modify: `server/app/domains/project/__init__.py`, `sources.py`, `ephemeral_scanner.py`, `code_bridge.py`, `plugin.py`, `jobs.py`, `scheduler.py`, `run_compatibility.py`, `stage_splits.py`, `import_persistence.py`
- Delete: `server/app/domains/project/autopilot/`
- Modify: `server/app/domains/study/authorized_folder.py` (RAM-only ephemeral TTL cache, zero disk writes)
- Create: `server/app/api/v1/project_cards.py`
- Modify: `server/app/api/v1/projects.py`, `project_autopilot.py`, `project_analysis.py`, `project_dossier.py`, `project_resume.py`, `career_assets.py`
- Modify: `server/app/domains/assessment/{jobs.py,grading/cache.py,grading/shadow_service.py,worker/__init__.py,worker/evaluator.py,worker/executor.py,worker/outbox.py}` (`runtime_cfg` import)
- Modify: `server/app/entrypoints/workers/project_worker/{__init__.py,dispatchers.py,loop.py}`
- Tests: `packages/codekit/tests/*`, `server/tests/test_project_card_import.py`, update `test_f4_graceful_drain.py`, `test_v5_post_deploy_fixes.py`, `test_project_autopilot_api.py`, `test_project_runtime_modes.py`

### Phase 2: Track W3-C (Host-Native CLI, Device Task Mailbox, BYOK Sync, Offline Degradation)
- Create: `packages/cli/pyproject.toml`, `packages/cli/interviewbuddy_cli/{__init__.py,main.py,state_db.py,keychain.py,byok_sync.py,device_agent.py,local_policy.py,profile_sync.py,selfhost.py,grill.py}`
- Create: `server/app/models/device.py`, `server/migrations/20261210_device_tasks.sql`
- Modify: `server/app/models/__init__.py`
- Create: `server/app/domains/devices/{__init__.py,task_kinds.py,service.py,byok_handoff.py,plugin.py}`
- Create: `server/app/api/v1/devices.py`
- Modify: `server/app/platform/runtime/capabilities.py` (query paired/online devices & device caps), `server/app/entrypoints/capability_plugins.py` (`DEVICES_PLUGIN`), `server/app/main.py`, `server/app/domains/study/chat/{turn_loader.py,prompt_composer.py}`, `server/app/domains/project/code_bridge.py`
- Create: `web/src/api/devices.ts`, `web/src/interview/layout/DeviceStatusBar.tsx`, `web/src/interview/settings/DevicesPanel.tsx`
- Modify: `web/src/interview/InterviewShell.tsx`, `web/src/interview/InterviewSettings.tsx`, `web/src/interview/interview.css`
- Tests: `server/tests/test_device_tasks.py`, `packages/cli/tests/{test_local_policy.py,test_keychain_and_state.py}`, `web/tests/device-status-bar.test.mjs`

### Phase 2: Track W3-D (Local Tiered Execution & Sandbox Migration)
- Create: `packages/codekit/codekit/{exec_readonly.py,sandbox.py}`
- Delete: `server/app/platform/sandbox/`
- Modify: `server/app/domains/assessment/grading/sandbox_runner.py`
- Create: `server/app/ai/harness/tools/generic/exec_tools.py`
- Modify: `server/app/ai/harness/tools/generic/__init__.py`, `server/app/ai/harness/tools/toolset.py`
- Tests: `packages/codekit/tests/{test_readonly_exec.py,test_sandbox_repo_mount.py}`, `server/tests/test_exec_tools_dispatch.py`, update `server/tests/test_toolset_session_stable.py`

### Phase 2: Track W3-F (One-Paste Link Ingest, Git Hardened Fetch, Auth Ladder)
- Create: `server/app/domains/ingest/{__init__.py,router.py,workflow.py,plugin.py}`
- Modify: `server/app/domains/project/{source_ingest.py,source_codehosts.py}`
- Create: `packages/codekit/codekit/git_fetch.py`
- Create: `packages/cli/interviewbuddy_cli/{host_policy.py,auth_ladder.py}`
- Create: `web/src/interview/chat/IngestProgressCard.tsx`
- Modify: `web/src/interview/chat/PolicyDecisionCard.tsx`, `web/src/interview/chat/chat.css`
- Tests: `server/tests/test_ingest_router.py`, `packages/codekit/tests/test_git_fetch.py`, `packages/cli/tests/{test_host_policy.py,test_auth_ladder.py}`, `web/tests/ingest-progress-card.test.mjs`

---

## Detailed Tasks (TDD)

### Track W3-A · Topology Defaults, 300 MB Quota + `halfvec`, ObjectStore Podcast, Spend Fuse & Onboarding

- [ ] **Task A1: `ProfileDefaults`, `SpendFuse`, `StorageQuota`, and `RuntimeCapabilities`**
  1. Write failing unit tests in `server/tests/test_w3a_topology_quota_podcast.py` covering `get_profile_defaults()` (`cloud` vs `self_hosted`), `spend_fuse` daily CNY + Plan B 1-repo/day cap, `storage_quota` 300 MB breakdown + session archiving preserving memories/summaries, and `test_architecture_boundaries.py` banning `APP_RUNTIME_MODE`.
  2. Implement `ProfileDefaults` & `get_profile_defaults()` inside `server/app/platform/runtime/profile.py`.
  3. Implement `server/app/platform/runtime/{capabilities.py,spend_fuse.py,storage_quota.py}` and export via `platform/runtime/__init__.py`.
  4. Enforce `spend_fuse` in `search_tool.py` (`web_search` returns `deny(QUOTA_EXHAUSTED)` via `PolicyEngine`/capabilities without removing tool schema) and RAG `pipeline.py` (BM25 fallback when tripped).
  5. Run `python run_isolated_tests.py tests/test_w3a_topology_quota_podcast.py tests/test_architecture_boundaries.py -q`.

- [ ] **Task A2: `halfvec` pgvector Upgrade & `ObjectStore` Podcast Migration (30d TTL + Segmented Streaming)**
  1. Write failing tests for `ObjectStore` (`LocalDiskObjectStore` + `OssObjectStore` signature/HTTP mock, 30d expiry) and `PodcastEpisode` without `LargeBinary` (`410 PODCAST_AUDIO_EXPIRED`, `POST /podcasts/episodes/{id}/regenerate-stream` yielding first segment immediately & saving concatenated MP3 back to `ObjectStore`).
  2. Create `server/app/platform/storage/{__init__.py,object_store.py}` using pure `httpx` HMAC-SHA1 (ADR 0003).
  3. Update `server/app/models/podcast.py` and create idempotent `server/migrations/20261210_halfvec_and_podcast_object_store.sql` (`podcast_episodes` columns + `DROP COLUMN IF EXISTS audio`; `halfvec(512)` / `halfvec(1024)` + `halfvec_cosine_ops` HNSW when `halfvec` type exists).
  4. Update `store.py`, `bm25_and_hnsw.py`, `ranking.py`, `nli_resolver.py` to support `halfvec` cast seamlessly when `udt_name == 'halfvec'`.
  5. Update `domains/podcast/{voice.py,jobs.py,library.py}` and `api/v1/podcasts.py`; update `test_podcasts.py`.
  6. Run `python run_isolated_tests.py tests/test_w3a_topology_quota_podcast.py tests/test_podcasts.py tests/test_battle1_indexer_and_memory_vectors.py -q`.

- [ ] **Task A3: Heavy Server API Boundaries (`403 DEVICE_REQUIRED`), Demo Read-Only, T1 Account Gate, 5-Step Onboarding & UI**
  1. Update `server/app/api/v1/sandbox.py`, `knowledge.py` (300 MB quota enforcement), `auth.py`, `onboarding.py`, and add `server/app/api/v1/runtime.py`; mount `runtime.router` in `main.py` and drop server warm-pool startup.
  2. Implement `web/src/api/runtime.ts`, `web/src/interview/settings/StorageQuotaCard.tsx`, 5-step `OnboardingWizard.tsx` (Account -> Track -> Model -> Import -> Optional Device Pair -> First Diagnosis), `Podcasts.tsx` / `EpisodeList.tsx` expired badge & fast regen button, and `AuthGate.tsx` T1 requirement.
  3. Update `docs/adr/0007-accepted-no-code-sandbox.md` and create `docs/adr/0013-two-topologies-codekit-and-device-tasks.md`.
  4. Run `test_r2_docker_sandbox.py`, `test_workspace_llm_and_onboarding.py`, `npm test`, `npm run typecheck`, `npm run build`.

### Track W3-B · `packages/codekit/`, Thoroughness, `ProjectCard v1` & Import

- [ ] **Task B1: `packages/codekit/` Core (`sources`, `indexer`, `semantic`, `cache`, `local_library`)**
  1. Write failing unit tests in `packages/codekit/tests/` for `CodeSourceProvider` 4 primitives (`LocalRepoSourceProvider`), SQLite FTS5 + symbol/call graph `indexer.py`, `semantic.py` (artifact-only cosine/`sqlite-vec`), `cache.py` (5 GB LRU + project delete cleanup), and `local_library.py` (in-place path + mtime index).
  2. Implement `packages/codekit/pyproject.toml` and all core modules, migrating pure `is_safe_source_path` / `redact_source` from `server/app/domains/project/sources.py` so `server` imports `codekit.sources`.
  3. Run `pytest packages/codekit/tests -q`.

- [ ] **Task B2: `codekit/autopilot/` Migration + Thoroughness + `ProjectCard v1`**
  1. Write failing tests in `packages/codekit/tests/` for `autopilot` (migrated DAG/citation/fact-boundary contracts w/ `device.sqlite` checkpoints), `coverage.py`, `answerability.py` (30-question adversarial evaluation `>= 90%`), `consistency.py` (cross-claim contradictions), `authorship.py` (`git log --author`/`git blame`), and `card_builder.py` matching `docs/schemas/project-card.v1.json`.
  2. Migrate `server/app/domains/project/autopilot/` into `packages/codekit/codekit/autopilot/` and **DELETE** `server/app/domains/project/autopilot/`; extract `server/app/domains/project/runtime_cfg.py` for shared server LLM/budget helpers.
  3. Create `docs/schemas/project-card.v1.json` and implement `coverage.py`, `answerability.py`, `consistency.py`, `authorship.py`, `card_builder.py`.
  4. Run `pytest packages/codekit/tests -q`.

- [ ] **Task B3: Server Card Import, RAM-only Authorized Folder, Heavy API Rejection & Dockerfile**
  1. Write failing tests in `server/tests/test_project_card_import.py` covering Schema validation, `> 256 KB` rejection, `scrub_chat_secrets` secondary rejection/redaction, `(card_id, commit_sha)` idempotent upsert, `source="card_import"`, `provenance="repository_observation"`, and `403 DEVICE_REQUIRED` on server-side repo deep scan APIs.
  2. Create `server/app/models/project_card.py`, `server/migrations/20261210_project_cards.sql`, `server/app/domains/project/{card_schema.py,card_import.py}`, `server/app/api/v1/project_cards.py`.
  3. Refactor `authorized_folder.py` to strictly RAM-only bounded TTL cache (zero disk writes), update `projects.py` / `project_autopilot.py` / `project_worker/` / `domains/assessment/` imports, update `server/Dockerfile` + `docker-compose.yml` for repo-root build context.
  4. Run `python run_isolated_tests.py tests/test_project_card_import.py tests/test_project_autopilot_api.py tests/test_f4_graceful_drain.py tests/test_v5_post_deploy_fixes.py -q`.

### Track W3-C · Native CLI + 9-Kind Device Task Mailbox + BYOK Sync + Offline UI

- [ ] **Task C1: Server `Device` / `DeviceTask` Models, Pairing, Mailbox API & BYOK Handoff**
  1. Write failing tests in `server/tests/test_device_tasks.py`: 6-digit pairing -> scoped token (`tasks:pull`, `tasks:report`, `cards:write`, `profile:write`, optional `byok:read`), all 9 `kind` enums, 10m lease fencing, 24h TTL expiry, token revocation, `scrub_chat_secrets` on task result, multi-device repo routing, and `DEVICES_PLUGIN` (`device_task` ResourceKind via `PolicyEngine`).
  2. Implement `server/app/models/device.py`, `server/migrations/20261210_device_tasks.sql`, `server/app/domains/devices/{task_kinds.py,service.py,byok_handoff.py,plugin.py}`, `server/app/api/v1/devices.py`.
  3. Wire `capabilities.py`, `entrypoints/capability_plugins.py`, `main.py`, `turn_loader.py` / `prompt_composer.py` (device online/offline context tail), and `code_bridge.py` (`DEVICE_OFFLINE` + queue option).

- [ ] **Task C2: `packages/cli/` Native Device Agent, `device.sqlite`, Keychain, `device.yaml` Policy & `grill`**
  1. Write failing tests in `packages/cli/tests/{test_local_policy.py,test_keychain_and_state.py}`.
  2. Implement `packages/cli/pyproject.toml` and `interviewbuddy_cli/{main,state_db,keychain,byok_sync,device_agent,local_policy,profile_sync,selfhost,grill}.py`.
  3. Run `pytest packages/cli/tests -q`.

- [ ] **Task C3: Frontend `DeviceStatusBar.tsx` & `DevicesPanel.tsx`**
  1. Implement `web/src/api/devices.ts`, `web/src/interview/layout/DeviceStatusBar.tsx`, `web/src/interview/settings/DevicesPanel.tsx`, and integrate into `InterviewShell.tsx` and `InterviewSettings.tsx`.
  2. Add unit test `web/tests/device-status-bar.test.mjs` and verify `npm test`, `npm run typecheck`, `npm run build`.

### Track W3-D · Local Tiered Execution (`exec_readonly` + Docker `/repo` Sandbox)

- [ ] **Task D1: `codekit/exec_readonly.py`, `codekit/sandbox.py` Migration & Delete `server/app/platform/sandbox/`**
  1. Write failing tests in `packages/codekit/tests/{test_readonly_exec.py,test_sandbox_repo_mount.py}` (`git` read-only subcommands + `rg` allowed; `git -c`, `--exec`, `--output`, `;`, `|`, `..`, unregistered repos rejected; networkless `/repo` read-only Docker mount).
  2. Implement `codekit/{exec_readonly.py,sandbox.py}` and **DELETE** `server/app/platform/sandbox/`, updating `server/app/domains/assessment/grading/sandbox_runner.py`.
  3. Implement `server/app/ai/harness/tools/generic/exec_tools.py` (`run_readonly_command` T0, `sandbox_run` T2 via device mailbox) and update `ToolsetComposer` (`<= 18` tools, byte-constant per session, gated on `paired_devices` & `docker` capability).
  4. Write & run `server/tests/test_exec_tools_dispatch.py` and `server/tests/test_toolset_session_stable.py`.

### Track W3-F · One-Paste Link Ingest, Git Hardened Fetch & Auth Ladder

- [ ] **Task F1: `domains/ingest/`, `codekit/git_fetch.py`, `cli/{host_policy,auth_ladder}.py` & `IngestProgressCard.tsx`**
  1. Write failing tests in `server/tests/test_ingest_router.py`, `packages/codekit/tests/test_git_fetch.py`, `packages/cli/tests/{test_host_policy.py,test_auth_ladder.py}`, and `web/tests/ingest-progress-card.test.mjs`.
  2. Implement `server/app/domains/ingest/{__init__.py,router.py,workflow.py,plugin.py}` and refactor `domains/project/{source_ingest.py,source_codehosts.py}` (remove duplicate classifier & login-wall recruitment scrapers).
  3. Implement `packages/codekit/codekit/git_fetch.py` (`--depth 1 --filter=blob:none --no-recurse-submodules`, `protocol.allow=never`, `GIT_LFS_SKIP_SMUDGE=1`, `transfer.fsckObjects=true`, zero execution).
  4. Implement `packages/cli/interviewbuddy_cli/{host_policy.py,auth_ladder.py}` (8 built-in hosts auto, unknown public confirm, private IP blocked unless `trusted_private_hosts`, DNS rebind check; `gh` -> Device Flow `awaiting_user_auth` -> local-only PAT).
  5. Implement `web/src/interview/chat/IngestProgressCard.tsx` and wire into `PolicyDecisionCard.tsx`.

### Final Integration & Verification Gates
- [ ] Run `packages/codekit/tests` + `packages/cli/tests` + full `server/run_isolated_tests.py tests -q --tb=short` (zero exemptions) + `web/` `npm test` / `typecheck` / `build`.
- [ ] Run generality benchmark (`server/acceptance/generality/run_generality_bench.py`) confirming zero regression vs Wave 2 (`>= 93%`, `unauthorized_writes == 0`, `intra_session_tool_schema_byte_constant == true`).
- [ ] Run isolated Browser E2E (5-step Onboarding, storage quota & expired podcast regen, CLI pair + card push + offline `DeviceStatusBar`, `IngestProgressCard`, `standard` 0 403 + `owner`, Light/Dark, `1440px` & `390px` 0 overflow).
- [ ] Run independent read-only `redline-reviewer` (`VERDICT: APPROVED`) across all 11 Red Lines + `scrub_chat_secrets` scan.
- [ ] Open PR to `dev`, `gh run watch --exit-status` until 4/4 CI checks green, merge PR, update `handoff.md`, cleanup worktree/DBs, and spawn Wave 4 `/teamwork` conversation (`model: "pro"`).
