# Implementation Plan: InterviewBuddy NL Configuration Control Plane

**Spec**: `docs/superpowers/specs/2026-12-10-nl-config-control-plane-design.md`
**Worktree**: `D:\agent-interview\.agent-runs\2026-12-10-nl-config-control-plane\worktree` (`feat/nl-config-control-plane`)

## Task Breakdown (DAG Order)

### Phase 1 — Platform Security, Secret Storage & GitHub OAuth Repo Upgrade
1. `server/app/platform/security/chat_secret_guard.py`: implement `scrub_chat_secrets()` + export in `platform/security/__init__.py`.
2. `server/app/platform/auth/secret_storage.py`: add `"github_oauth"`, `"github_ws"` to `_FAMILIES`.
3. `server/app/platform/auth/oauth.py` & `server/app/api/v1/auth.py`: add `intent="github_repo"` with `repo` scope, encrypted `AppSetting("github_oauth:{account_id}")` storage, safe return to `/chat/:id?github_connected=1`.

### Phase 2 — Data Model, Migration & Domain Control Services
4. `server/app/models/config_audit.py` + `server/app/models/__init__.py` + `server/migrations/20261210_nl_config_control_plane.sql`.
5. `server/app/domains/config_control/` (`__init__.py`, `audit.py`, `github_access.py`, `llm_runtime.py`, `benchmark_targets.py`, `feedback_service.py`).
6. Wire `server/app/domains/project/source_ingest.py` & `source_codehosts.py` to resolve workspace/account GitHub tokens when scanning/importing private repos.
7. Wire `server/app/domains/study/chat/orchestrator.py` & `turn_model_config.py` to apply `llm_runtime` (`thinking_mode` & bounded `output_budget`).

### Phase 3 — AI Harness Extensions (Principal, HITL T2/T3, Config Cards & Client Effects)
8. Split `server/app/ai/harness/tools/prompts.py` from `registry.py` (< 550 lines ceiling), add `AgentToolContext` principal fields & `CONFIG_CONTROL_TOOL_NAMES` / `include_config_tools`.
9. Upgrade `server/app/ai/harness/tools/hitl.py` & `server/app/api/v1/tool_invocations.py` with `required_role`, `risk_tier`, `confirm_phrase`, `diff_fields`, `client_effects`, and live principal check on `/approve`.
10. Upgrade `server/app/ai/harness/loop/react_helpers.py`, `react.py`, `domains/study/chat/streaming.py`, `orchestrator.py`, `capacity.py`, `api/v1/study_chat.py` to:
    - Scrub raw secrets on chat ingress & prompt agent to render secret card
    - Propagate `_principal` into `AgentToolContext`
    - Cue-gate `include_config_tools`
    - Bubble `config_cards` and `client_effects` to `StudyMessage.coach` & `message_item()`.

### Phase 4 — 7 Domain Config Tools & REST Control Endpoints
11. `server/app/domains/study/agent_tools/config_tools/` (`__init__.py`, `helpers.py`, `inspect_tool.py`, `models_tool.py`, `projects_tool.py`, `feedback_tool.py`, `library_tool.py`, `benchmark_tool.py`, `workspace_tool.py`) + register in `entrypoints/agent_tools_catalog.py`.
12. `server/app/api/v1/config_actions.py` + mount in `server/app/api/v1/__init__.py`.

### Phase 5 — Frontend Chat Control UI & State Sync
13. `web/src/interview/chat/model.ts`: add TypeScript types for `ConfigCardPayload`, `ClientEffect`, upgraded `ToolProposalBlock`.
14. `web/src/interview/chat/clientEffects.ts`: deduplicated client effect dispatcher.
15. `web/src/interview/chat/ConfigCard.tsx` + styles in `web/src/interview/chat/chat.css`.
16. Upgrade `web/src/interview/chat/ToolProposalCard.tsx` (Diff preview, T3 confirm phrase input, Undo button, client_effects).
17. Upgrade `web/src/interview/chat/ModelPickerButton.tsx` (refresh on `interview-context-changed`) & `web/src/interview/chat/ChatWorkspace.tsx` (render `ConfigCard`, execute `client_effects`, `?github_connected=1` toast/banner, intent-aware upload routing).

### Phase 6 — Tests, Verification, PR Merge & ECS Deploy
18. Write `server/tests/test_nl_config_control_plane.py` & `web/tests/nl-config-control-plane.test.mjs`.
19. Refresh prompt manifest only if default `get_study_chat_native_tools()` changed (verify via `test_prompt_registry.py`).
20. Run architecture/contract tests, full isolated backend suite, frontend tests/typecheck/build.
21. Commit cleanly, push, open PR to `dev`, merge PR into `dev`.
22. Execute `ecs-cloud-deploy` 5-step pipeline from merged `origin/dev` and run public verification.
