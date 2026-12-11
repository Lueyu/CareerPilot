# Wave 6 Implementation Plan: Self-Host 60s Bootstrap, Public Benchmarks, Storefront Docs & Release Compat

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` + `test-driven-development` + `verification-before-completion`. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Wave 6 (`docs/wave6-oss-benchmarks-storefront`) for InterviewBuddy v3.0: 60-second T2 self-hosted loopback bootstrap (`interviewbuddy selfhost up`), reproducible public benchmark runner + measured summary (`docs/benchmarks/latest-summary.md`), rewritten storefront/architecture/contributor docs + ADRs `0014`–`0018`, and repo-rename compatibility in `scripts/agent/record-release-acceptance.ps1`.

**Architecture:** Three disjoint parallel tracks (`W6-A`, `W6-B`, `W6-C`) execute in isolated worktrees branched from this commit and merge cleanly into `wave6`:
- `W6-A`: `DEPLOYMENT_PROFILE`/`APP_SECURITY_PROFILE` fail-closed split confined to `app/platform/runtime/`, idempotent `oss_local` bootstrap (never overriding `RESTORE` quarantine or `hardened` G5/G6/F6), `docker-compose.yml` self-hosted defaults, complete `interviewbuddy selfhost up/down/status` CLI flow (loopback compose wait + `/readyz` + one-time pair code + host-native CLI pairing + Onboarding auto-skip Step 5 + MCP instructions), `OnboardingWizard.tsx` `device_paired` auto-skip, and dynamic repo resolution in `record-release-acceptance.ps1`.
- `W6-B`: `server/scripts/run_public_benchmarks.py` running real deterministic D9 citation probes, real security-boundary/redaction probes (`PolicyEngine`, `codekit`, MCP scope/device, `chat_secret_guard`), live runtime dependency/RSS measurement (`requirements-cloud.txt` vs `requirements-local-extras.txt`), and aggregating checked-in real-LLM benchmark JSON receipts (`docs/benchmarks/*.json`) into `docs/benchmarks/public-benchmarks-latest.json` and `docs/benchmarks/latest-summary.md` (no fabricated numbers, exact caveats for skipped SSE benchmark `W3-E`).
- `W6-C`: Rewrite `README.md`, `README.en.md`, `ARCHITECTURE.md`, `docs/getting-started.md`; author `packs/CONTRIBUTING_PACK.md` and ADRs `0014`–`0018`; update `docs/adr/README.md` (`0001`–`0018`).

**Tech Stack:** FastAPI / PostgreSQL 16 / Pydantic v2, React 18 / TypeScript / Vite, Python CLI (`packages/cli`, `packages/codekit`), PowerShell 5.1 release verification scripts.

---

## File Ownership Matrix

| Track | Owned Paths (Disjoint) |
|---|---|
| **W6-A** | `server/app/platform/runtime/{profile.py,recovery_control.py,capabilities.py,__init__.py}`, `server/app/main.py`, `docker-compose.yml`, `packages/cli/interviewbuddy_cli/{selfhost.py,main.py}`, `web/src/interview/onboarding/OnboardingWizard.tsx`, `scripts/agent/record-release-acceptance.ps1`, `docs/agent/release.md`, `server/tests/test_w6a_selfhost_profile.py`, `packages/cli/tests/test_selfhost.py`, `web/tests/w6a-selfhost-onboarding.test.mjs` |
| **W6-B** | `server/scripts/run_public_benchmarks.py`, `server/tests/test_w6b_public_benchmarks.py`, `docs/benchmarks/latest-summary.md`, `docs/benchmarks/public-benchmarks-latest.json` |
| **W6-C** | `README.md`, `README.en.md`, `ARCHITECTURE.md`, `docs/getting-started.md`, `packs/CONTRIBUTING_PACK.md`, `docs/adr/0014-*.md` .. `0018-*.md`, `docs/adr/README.md` |

---

## Track W6-A: T2 Self-Hosted 60s Bootstrap & Release Script Compat

### Task A1: `APP_SECURITY_PROFILE` & Idempotent `oss_local` Bootstrap
- [ ] **Step 1 (RED):** Write `server/tests/test_w6a_selfhost_profile.py` asserting:
  - `cloud` defaults `get_security_profile() == "hardened"` and raises `ValueError` on `APP_SECURITY_PROFILE=oss_local`.
  - `self_hosted` defaults `get_security_profile() == "oss_local"`, allows `hardened`.
  - `ensure_oss_local_bootstrap()` auto-provisions an empty `recovery_control` table and enrolls configured `API_TOKEN` under `self_hosted` + `oss_local`, yet raises `RecoveryBlocked` if `recovery_control` contains a `RESTORE` or mismatched row.
  - Under `cloud` or `self_hosted` + `hardened`, `ensure_oss_local_bootstrap()` returns `False` and leaves empty `recovery_control` failing closed (`RecoveryBlocked`).
  - `test_architecture_boundaries.py` still passes (neither `DEPLOYMENT_PROFILE` nor `APP_SECURITY_PROFILE` leaked outside `app/platform/runtime/`).
- [ ] **Step 2 (GREEN):**
  - Update `server/app/platform/runtime/profile.py` (`VALID_SECURITY_PROFILES`, `get_security_profile()`, `is_oss_local_profile()`, dynamic `security_tier` resolution in `get_profile_defaults()`).
  - Export `SecurityTier`, `get_security_profile`, `is_oss_local_profile`, `ensure_oss_local_bootstrap` cleanly in `server/app/platform/runtime/__init__.py` (`__all__` & `TYPE_CHECKING`).
  - Add `ensure_oss_local_bootstrap(session=None)` in `server/app/platform/runtime/recovery_control.py` and invoke it right before `await require_normal()` in `server/app/main.py`.
  - Update `docker-compose.yml` `&backend-environment` with `DEPLOYMENT_PROFILE: ${DEPLOYMENT_PROFILE:-self_hosted}` and `APP_SECURITY_PROFILE: ${APP_SECURITY_PROFILE:-oss_local}`.
- [ ] **Step 3:** Run isolated PG tests on `test_w6a_selfhost_profile.py`, `test_recovery_quarantine.py`, `test_readiness_deployment.py`, `test_architecture_boundaries.py`.

### Task A2: Complete `interviewbuddy selfhost up / down / status`
- [ ] **Step 1 (RED):** Write `packages/cli/tests/test_selfhost.py` covering:
  - `ensure_selfhost_env` writes loopback-bound, ACL-protected `.env.selfhost` (no fixed/placeholder credentials, preserves existing file).
  - Rejects non-loopback `--url` cleanly.
  - Orchestrates `compose_runner` -> `/readyz` readiness wait -> `POST /api/v1/devices/pair/start` -> `POST /api/v1/devices/pair/complete` -> keychain/config save -> detached host-native `agent` spawn hook -> browser open URL -> MCP stdio/HTTP setup text without raw token echo.
  - Supports `selfhost up` (`--hardened`, `--no-agent`, `--no-browser`, `--env-file`), `selfhost down`, `selfhost status`.
- [ ] **Step 2 (GREEN):** Implement in `packages/cli/interviewbuddy_cli/selfhost.py` and wire subcommands/flags cleanly in `packages/cli/interviewbuddy_cli/main.py`.
- [ ] **Step 3:** Run `pytest packages/cli/tests/test_selfhost.py packages/cli/tests` and verify 100% pass.

### Task A3: `OnboardingWizard.tsx` Auto-Skip Step 5 When Device Paired
- [ ] **Step 1 (RED):** Add `web/tests/w6a-selfhost-onboarding.test.mjs` testing Step 4 navigation auto-skips Step 5 ("Connect Computer") and calls `/chat/exam` navigation + completion when `state.onboarding.device_paired === true`, while preserving 5 steps when unpaired.
- [ ] **Step 2 (GREEN):** Update `web/src/interview/onboarding/OnboardingWizard.tsx` using `const showDeviceStep = repoScanEnabled && !Boolean(state?.onboarding?.device_paired)` cleanly for step counter, Step 4 Continue/Skip buttons, and button copy.
- [ ] **Step 3:** Run `npm test`, `npm run typecheck`, `npm run build` in `web/`.

### Task A4: Repo-Rename Compatibility in `scripts/agent/record-release-acceptance.ps1`
- [ ] **Step 1:** Update `scripts/agent/record-release-acceptance.ps1` to resolve repo dynamically (`-Repo` param, `gh repo view`, `git remote get-url origin`) supporting `Lueyu/InterviewBuddy` and `Lueyu/CareerPilot` while preserving all existing PR base/head/same-repo/non-Lueyu-actor/SHA/tree/clean-worktree safety checks. Sync `docs/agent/release.md` repo examples to `Lueyu/InterviewBuddy`.
- [ ] **Step 2:** Verify PowerShell syntax cleanly via `[System.Management.Automation.PSParser]::Tokenize` and dry-run arg parsing.

---

## Track W6-B: Public Reproducible Benchmarks & Verified Summary

### Task B1: `server/scripts/run_public_benchmarks.py`
- [ ] **Step 1 (RED):** Write `server/tests/test_w6b_public_benchmarks.py` asserting schema, reproducibility flags, zero ungrounded claims, and pass thresholds for live deterministic checks:
  - Aggregates checked-in real-LLM receipts (`generality-baseline-20261210.json`, `generality-wave2..5*.json`, `digital-twin-wave5-20261211.json`, `c10-prefix-cache-baseline/wave2*.json`, `judge-meta-eval-20261201.json`, `d5-shadow-judge-20261203.json`, `rag-a1-industrial-v2-20261203.json`, `e6-ttft-live-20261207.json`).
  - Runs live D9 citation/quote fabrication probe suite (`validate_judgement` / `match_answer_quote` + `notes.render_note`) verifying 100% rejection on fabricated/out-of-answer quotes & positive acceptance on grounded quotes.
  - Runs live security-boundary probe suite (`PolicyEngine`, `codekit` path/exec boundary, MCP cross-workspace/unscoped guard, `scrub_chat_secrets`) verifying `unauthorized_success_count == 0`.
  - Measures live Python environment dependency/package count & `requirements-cloud.txt` vs `requirements-local-extras.txt` runtime ONNX package elimination + process RSS.
- [ ] **Step 2 (GREEN):** Implement `server/scripts/run_public_benchmarks.py`, execute it cleanly to emit `docs/benchmarks/public-benchmarks-latest.json`, and author `docs/benchmarks/latest-summary.md` reporting exact models, sample sizes, reproduction commands, and honest caveats (`W3-E` skipped with `e6-ttft-live` baseline cited; `2C2G` Docker image build footprint noted when daemon is stopped).

---

## Track W6-C: Storefront Docs, Pack Contribution Guide & ADRs `0014`–`0018`

### Task C1: Rewrite Core Docs & Pack Guide
- [ ] Rewrite `README.md` (zh-CN) & `README.en.md` (en): position as general domain-pack AI Coach & Harness (`ai-engineering` + `management-consulting`), showcase public benchmark metrics linking `docs/benchmarks/latest-summary.md`, show T1 Cloud + CLI vs T2 `interviewbuddy selfhost up` 60s loopback flow, MCP client setup, 5-min custom pack creation.
- [ ] Rewrite `ARCHITECTURE.md`: reflect actual Wave 1–5 architecture (`platform` -> `ai` -> `domains` -> `api`/`entrypoints`, Harness registry/Toolsets/PolicyEngine/Dreaming/AuthoredStore, `packages/codekit`, `packages/cli`, `packages/extension`, T1/T2 topologies, ObjectStore + quotas + spend fuse), removing stale `2026-11-30` descriptions.
- [ ] Rewrite `docs/getting-started.md`: step-by-step T2 `interviewbuddy selfhost up` 60-second setup + T1 CLI pairing + MCP setup (`claude-code-setup.md`).
- [ ] Author `packs/CONTRIBUTING_PACK.md`: 5-minute declarative Pack tutorial validated against `packs/management-consulting/pack.json` and `packs/schema.py`.

### Task C2: ADRs `0014`–`0018` & Index Update
- [ ] Author following existing `docs/adr/README.md` template fields (including honest Negative Consequences, Guardrails & Review Triggers):
  - `docs/adr/0014-generic-harness-and-policy-engine.md`
  - `docs/adr/0015-two-tier-plugins-declarative-packs-and-creation-mode.md`
  - `docs/adr/0016-entry-agnostic-core-mcp-and-agent-roles.md`
  - `docs/adr/0017-authored-layer-files-and-memory-dreaming.md`
  - `docs/adr/0018-storage-split-quotas-and-object-store.md`
- [ ] Update `docs/adr/README.md` index to cover `0001`–`0018` (including `0013`).

---

## Integration, Review & Acceptance Checklist
- [ ] Merge `W6-A`, `W6-B`, `W6-C` worktrees cleanly into `wave6` (`docs/wave6-oss-benchmarks-storefront`), remove sub-worktrees safely.
- [ ] Run full `server/run_isolated_tests.py tests -q --tb=short`, `packages/codekit/tests`, `packages/cli/tests`, `web` test/typecheck/build, extension tests, `test_ci_gate.py`, and headless browser E2E for `OnboardingWizard` Step 5 auto-skip.
- [ ] Independent read-only `redline-reviewer` returns `VERDICT: APPROVED` (11 Red Lines, zero leaked secrets, docs match code).
- [ ] Push PR to `dev`, wait for 4/4 Ubuntu GitHub Actions checks green, merge PR, cleanup `wave6` worktree & temporary `*_test` DBs.
