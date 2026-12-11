# InterviewBuddy Natural-Language Configuration Control Plane Design

> [!WARNING]
> **Partially superseded (2026-12-10)** by [Generic Harness × Two-Tier Plugins design](2026-12-10-generic-harness-and-plugin-packs-design.md):
> Layer 3 (7 cue-gated config tools) and `_CONFIG_CONTROL_CUE_RE` gating are replaced by the Settings/Resource registries + constant generic tools + `PolicyEngine`.
> Still valid and reused: T0–T3 risk tiers, HITL diff/confirm-phrase approval, `ConfigAuditLog` + undo, chat secret scrubbing + masked secret form, principal RBAC, `client_effects`.

**Date**: 2026-12-10
**Branch**: `feat/nl-config-control-plane` (from `origin/dev` `e9f9eaa`)
**Scope**: Full natural-language configuration inside InterviewBuddy Chat (`/chat/:sessionId?`) covering all 5 core user-requested domains + workspace/client preferences, with unified security, HITL diff approval, audit/undo, GitHub OAuth+PAT repo connect, and real-time frontend state sync.

---

## 1. Confirmed Product Decisions (Round 1 Sign-off)

| Decision | Confirmed Spec |
| --- | --- |
| **Q1 Scope** | One unified NL Config Control Plane covering **A (5 core domains)**: Projects & GitHub/GitCode, Models/API Keys/Routing/Budgets/ASR, Feedback (product + message + defect + curation), Library (Knowledge Base, Question Bank, Study Notes, Podcasts, Memory), Competency Benchmarks (role/level/industry/JD/skill dimensions/weights/focus notes & study plans) + **B (Workspace & Client Prefs)**: workspace switch/create/rename, account display profile, theme, locale, tactile sound, session model. **C (High-risk security & Ops)**: password change, delete workspace, developer tokens, `/dev/telemetry` are strictly guarded via explanation + controlled link cards (no direct NL mutation). |
| **Q2 Secrets & GitHub** | Dual-track secret safety: (1) Chat NEVER accepts plaintext secrets into `StudyMessage` or `ToolInvocation` — Agent opens an **Inline Masked Secret Form Card** that submits directly to encrypted REST settings APIs + Test & Save; (2) Ingress Secret Scrubbing Guard strips accidentally pasted `sk-*` / `AIza*` / `ghp_*` / `github_pat_*` / `cp_dev_live_*` BEFORE DB insert and instructs the Agent to render the secret card; (3) Dual-mode GitHub connection: upgrade GitHub OAuth with `intent=github_repo` (`repo` read scope, encrypted in `AppSetting("github_oauth:{account_id}")`, returning directly to `/chat/:id?github_connected=1`) + workspace-scoped PAT (`AppSetting("github_ws:{ws_id}")`) fallback. |
| **Q3 Model & Token Controls** | Covers both **Credentials/Routing/Budgets** (Provider/Key card, default/fast routing, session model switch, capability flags, daily budget/billing mode, ASR card) AND **Lightweight Runtime Token Parameters** (`thinking_mode: auto|enabled|disabled`, `output_budget_preset: concise|standard|detailed`, bounded `max_output_tokens`) stored in `Workspace.preferences["llm_runtime"]` and `StudySession.context["llm_runtime"]`, enforced in `orchestrator.py` under server hard caps. |
| **Q4 Risk Tiers & Undo** | 4-tier model: **T0 Read-Only** (live masked status cards), **T1 Low-Risk Reversible** (autonomous write + `ConfigAuditLog` + inline 1-click Undo), **T2 Global / Side-Effecting** (HITL `ToolInvocation` with Before/After Diff preview + `ConfigAuditLog` + Undo where reversible), **T3 Destructive** (HITL + mandatory `confirm_phrase` exact match before approval executes). |
| **Q5 Competency Depth** | Strictly preserves product invariant: **measured `SkillState.estimated_level` / `evidence_coverage` are NEVER manually editable**. Enables NL customization of `target_role`, `target_level`, `industry_key`, `custom_level_label`, Target JD, 1–8 `WorkspaceSkill` dimensions, plus per-domain `target_level` (1.0–5.0), `weight_pct` (normalized to 100), and `description` / `focus_notes` (rubric emphasis). |
| **Q6 Multi-User Principal** | Propagates `AuthenticatedPrincipal` (`is_owner`, `account_id`, `account_tier`, `auth_method`) into `AgentToolContext` and re-verifies `required_role` on `/tool-invocations/{id}/approve`. Owner manages global + workspace settings; standard users manage workspace-scoped BYOK/GitHub/projects/library/benchmarks/feedback; `demo` remains read-only. |

---

## 2. System Architecture & Strict DAG Layering

All new Python modules obey `test_architecture_boundaries.py`:
- File ceiling `<= 550` lines per managed module.
- Strict acyclic dependency graph: `platform` → `ai` → `domains` → `api` / `entrypoints`.
- Every subpackage `__init__.py` declares a module docstring and explicit `__all__`.

### 2.1 Layer 0 — Platform Security & OAuth (`server/app/platform/`)
1. **`platform/security/chat_secret_guard.py`**:
   - `scrub_chat_secrets(text: str) -> SecretScrubResult(scrubbed_text, detected_kinds, redacted)`.
   - Regex detection for OpenAI/DeepSeek/Anthropic (`sk-*`), Google Gemini (`AIza*`), GitHub (`ghp_*`, `github_pat_*`, `gho_*`, `ghu_*`), InterviewBuddy dev tokens (`cp_dev_live_*`), AWS keys (`AKIA*`), Bearer tokens, PEM private keys.
   - Invoked at the top of `api/v1/study_chat.py:send()` BEFORE creating `StudyMessage(role="user")` or `user.coach["request"]`.
2. **`platform/auth/secret_storage.py`**:
   - Add `"github_oauth"` and `"github_ws"` to `_FAMILIES` so all user/workspace GitHub tokens inherit context-bound `fernet-v1` AES-GCM encryption and fail-closed startup checks.
3. **`platform/auth/oauth.py` & `api/v1/auth.py`**:
   - Extend `begin_oauth_flow()` to accept `intent="github_repo"` (only for `provider == "github"`, requires logged-in `account_id`). Requests scope `"read:user user:email repo"`.
   - Extend `OAuthUserProfile` with `access_token: str | None = None` (internal only, never returned in API responses).
   - In `complete_oauth_callback()`: when `pid == "github"` and `intent == "github_repo"` and `profile.access_token`: seal and upsert `AppSetting(key=f"github_oauth:{account.id}")` with `{token, github_login, scope, connected_at}` + link `UserIdentity`.
   - In `api/v1/auth.py:oauth_callback()`: for `intent == "github_repo"`, redirect back to `redirect_to` (validated safe path, e.g. `/chat/349`) with `?github_connected=1` appended!

### 2.2 Layer 1 — AI Harness Extensions (`server/app/ai/harness/`)
1. **`ai/harness/tools/prompts.py`** *(extracted from `registry.py` to keep both files < 350 lines)*:
   - Holds ZH/EN ReAct guidance prompt builders, including concise instructions for the 7 config control tools when `include_config_tools=True`.
2. **`ai/harness/tools/registry.py`**:
   - Extend `AgentToolContext` with backward-compatible defaults:
     `is_owner: bool = False`, `account_id: int | None = None`, `account_tier: str = "standard"`, `auth_method: str = "pat"`.
   - Add `CONFIG_CONTROL_TOOL_NAMES` (`inspect_workspace_config`, `configure_models_and_tokens`, `manage_projects_and_github`, `submit_user_feedback`, `manage_library_content`, `manage_competency_benchmark`, `configure_workspace_and_preferences`).
   - Add `include_config_tools: bool = True` in `get_agent_tool_registry()` and `include_config_tools: bool = False` (default off for zero prompt-manifest drift / zero token overhead on normal Q&A!) in `get_agent_openai_tools()` & `get_study_chat_native_tools()`.
3. **`ai/harness/tools/hitl.py` & `api/v1/tool_invocations.py`**:
   - Extend `serialize_invocation()` to surface `risk_tier`, `required_role`, `confirm_phrase`, `diff_fields`, `audit_id`, `client_effects` from `summary_json` / `result_json`.
   - Extend `approve_tool_invocation(..., is_owner: bool | None = None, confirm_text: str | None = None)`:
     - Enforce `required_role == "owner"` → HTTP 403 if `is_owner is False`.
     - Enforce T3 `confirm_phrase` → HTTP 422 if `confirm_text` doesn't match `summary_json["confirm_phrase"]`.
   - Extend `ApproveInvocationBody` with optional `confirm_text: str | None = Field(default=None, max_length=160)`. Pass live `principal.is_owner` from `api/v1/tool_invocations.py:approve_endpoint`.
4. **`ai/harness/loop/react_helpers.py` & `react.py`**:
   - Extract `_ui_config_card` (list or dict) and `_client_effects` (list) from tool outputs BEFORE stripping private `_` keys and feeding observation back to LLM.
   - Bubble `config_cards: list[dict]` and `client_effects: list[dict]` onto `ReActStepRecord` and `BoundedReActOutcome`, persisted into `StudyMessage.coach["config_cards"]` and `StudyMessage.coach["client_effects"]` in `orchestrator.py` and exposed in `message_item()`.

### 2.3 Layer 2 — Domain Control Services (`server/app/domains/config_control/`)
Dedicated domain package (`__init__.py` with docstring + `__all__`):
1. **`models/config_audit.py` + `migrations/20261210_nl_config_control_plane.sql`**:
   - `ConfigAuditLog` table storing `workspace_id`, `session_id`, `message_id`, `actor_account_id`, `domain`, `action`, `risk_tier`, `target_ref`, `summary`, `before_json`, `after_json`, `undo_supported`, `undone_at`, `created_at`.
   - All snapshots pass through `redact_sensitive_payload()` before persistence.
2. **`domains/config_control/audit.py`**:
   - `record_config_audit(...)` and `undo_config_audit(session, ws, audit_id, *, is_owner)` handling atomic reversal for every reversible domain (`llm_runtime`, `model_routing`, `session_model`, `project_profile`, `benchmark_profile`, `benchmark_skills`, `benchmark_targets`, `workspace_meta`, `account_profile`, `study_plan`, `question_meta`, `appearance`, `session_project`).
3. **`domains/config_control/github_access.py`**:
   - Unified GitHub token resolution hierarchy:
     1) `github_oauth:{account_id}` (user's OAuth repo token)
     2) `github_ws:{workspace_id}` (workspace-scoped PAT)
     3) `github` (owner-only global PAT, only when `is_owner=True`)
     4) `GITHUB_TOKEN` env fallback (only when `is_owner=True`)
   - `get_github_connection_status(session, ws_id, account_id, is_owner)`
   - `save_workspace_github_pat(session, ws_id, token)` / `delete_workspace_github_pat(session, ws_id)`
   - `list_github_repos_for_user(session, ws_id, account_id, is_owner, query="", limit=25)`
   - Wire `source_ingest.py:_resolve_github_token()` and `source_codehosts.py:_fetch_github_bundle()` to accept optional `(workspace_id, account_id, is_owner)` so private repo imports automatically use the connected OAuth/workspace PAT!
4. **`domains/config_control/llm_runtime.py`**:
   - `get_llm_runtime_config(ws, study_session=None)` & `update_llm_runtime_config(session, ws, ...)`
   - Presets: `concise` (2048), `standard` (4096), `detailed` (8192), capped by `min(settings.study_output_budget, 16000)`.
   - `thinking_mode`: `auto | enabled | disabled`.
   - Wired directly into `orchestrator.py:_generate()` so runtime changes take effect on the very next LLM call!
5. **`domains/config_control/benchmark_targets.py`**:
   - `inspect_benchmark_state(session, ws)`
   - `update_skill_targets_and_focus(session, ws, updates)` — validates `target_level` in `[1.0, 5.0]`, normalizes `weight_pct` to sum=100, persists `description` (rubric focus notes), NEVER modifies `SkillState`.
6. **`domains/config_control/feedback_service.py`**:
   - Clean domain-layer product feedback submission (dedup, 5/hr workspace rate limit, redacted `EvalFeedbackSnapshot` insertion linking into RSI feedback flywheel, optional SMTP delivery) usable by both `domains/study/agent_tools/` and REST APIs without violating DAG boundaries!

### 2.4 Layer 3 — 7 Cue-Gated Chat Config Tools (`server/app/domains/study/agent_tools/config_tools/`)
All 7 tools registered in `entrypoints/agent_tools_catalog.py` alongside their HITL committers, gated via `_CONFIG_CONTROL_CUE_RE` in `domains/study/chat/capacity.py:select_turn_tool_flags()`:
1. `inspect_workspace_config` (`READ_ONLY`, T0)
2. `configure_models_and_tokens` (T1 direct + Undo / `secret_form` / T2-T3 HITL)
3. `manage_projects_and_github` (T1 direct + Undo / `github_connect` / `secret_form` / `upload_handoff` / T2-T3 HITL)
4. `submit_user_feedback` (T1 direct -> product feedback + message rating + defect snapshot + curation RL)
5. `manage_library_content` (T0 list / T1 tags+retry+fav / `upload_handoff` / T2-T3 HITL for KB delete, question edit/merge, study note edit, podcast import/delete)
6. `manage_competency_benchmark` (T0 inspect / T2 HITL + Undo for role/level/industry, domains, skill target_level/weights/focus_notes, starter pack, learning task adjust; explicitly rejects `SkillState` tampering)
7. `configure_workspace_and_preferences` (T1 direct + Undo + `client_effects` for theme/locale/sound/account/workspace switch; T2 HITL for workspace create/rename; `guarded_link` for Category C)

### 2.5 Layer 4 — REST Control Endpoints (`server/app/api/v1/config_actions.py`)
Mounted under `/api/v1`:
- `GET /config-actions/audit` — list workspace config audit records
- `POST /config-actions/audit/{audit_id}/undo` — undo reversible config change
- `GET /settings/llm-runtime`, `PUT /settings/llm-runtime` — read/update workspace runtime token & thinking settings
- `GET /settings/workspace-github`, `PUT /settings/workspace-github`, `DELETE /settings/workspace-github` — workspace-scoped encrypted GitHub PAT
- `GET /projects/github-repos` — list authenticated user's GitHub repos (public + private) for chat picker
- `PATCH /benchmark/skills/targets` — customize per-domain `target_level`, `weight_pct`, and `focus_notes`

### 2.6 Layer 5 — Frontend Chat Control Cards & Real-Time State Sync (`web/src/interview/chat/`)
1. **`ConfigCard.tsx`**: Clean, tactile inline card renderer for all 6 card kinds (`status_card`, `secret_form`, `github_connect`, `upload_handoff`, `audit_receipt`, `guarded_link`).
   - `secret_form`: masked `<input type="password">`, preset selector, Base URL / model inputs (for LLM/ASR), "Test & Save" button calling existing encrypted REST endpoints directly. Never writes secret to chat state.
   - `github_connect`: OAuth connect button (redirects to `/api/v1/auth/oauth/github/start?intent=github_repo&redirect_to=/chat/:id`), live searchable repo picker with 1-click "Import into Workspace" calling `POST /projects/scan-url`, plus inline PAT fallback tab calling `PUT /settings/workspace-github`.
   - `upload_handoff`: inline file picker / drag-drop routing directly to `/knowledge/documents`, `/projects/scan-ephemeral-upload`, or `/tasks/import-interview-notes`.
   - `audit_receipt`: displays T1 executed config change + 1-click "撤销 / Undo" calling `POST /config-actions/audit/:id/undo` and applying returned `client_effects`.
2. **`ToolProposalCard.tsx` upgrade**:
   - Render structured `diff_fields` (`field`: `before → after`).
   - For T3 (`confirm_phrase`), render a confirmation text input; Approve button stays disabled until exact match, sending `{ expected_revision, confirm_text }`.
   - Apply `result.client_effects` immediately after Approve and render 1-click Undo when `result.audit_id` is reversible.
3. **`clientEffects.ts` & Real-Time Sync Fixes**:
   - Deduplicated effect runner keyed by `message.id` (stored in `sessionStorage` so page reloads never replay historical theme/workspace switches).
   - Wire `ModelPickerButton.tsx` to subscribe to `window` event `interview-context-changed` so model/provider/routing mutations immediately refresh the composer dropdown!
   - Wire `ChatWorkspace.tsx` to render `message.config_cards`, execute `message.client_effects`, detect `?github_connected=1` OAuth return banner, and route Composer file uploads to Knowledge Base or Ephemeral Project Scan when user instruction explicitly requests those targets!

---

## 3. Verification & Release Plan
1. **Architecture & Contract Gates**: `test_architecture_boundaries.py`, `test_r4_arch_guardrails.py`, `test_prompt_registry.py`, `test_k2_hitl_tools.py`, `test_b1_bounded_react.py`, `test_chat_project_import_tools.py`, `test_oauth_providers.py`.
2. **New Comprehensive Test Suites**:
   - Backend: `server/tests/test_nl_config_control_plane.py` covering secret scrubbing, principal RBAC (owner vs standard vs demo), T0–T3 risk gating + `confirm_phrase`, GitHub OAuth `github_repo` encrypted token storage + repo listing + workspace PAT, `llm_runtime` override execution, benchmark target/focus customization & `SkillState` immutability guard, feedback submission to RSI snapshot, library/podcast/workspace config tools, and ConfigAuditLog 1-click Undo.
   - Frontend: `web/tests/nl-config-control-plane.test.mjs` + `npm.cmd test` + `npm.cmd run typecheck` + `npm.cmd run build`.
3. **Full CI Parity**: run full backend isolated suite (`run_isolated_tests.py tests`) and full frontend checks.
4. **PR & Merge to `dev`**: push `feat/nl-config-control-plane`, open PR to `dev`, verify CI/checks, merge into `dev`.
5. **ECS Deployment (`ecs-cloud-deploy` skill)**: build clean zip from merged `origin/dev`, verify private OSS bucket ACL, upload, atomic `-Phase deploy` with full `pg_dump` backup + idempotent SQL migration, clean temporary OSS object, and complete public verification (`verify_public_endpoint.ps1` + live API verification).
