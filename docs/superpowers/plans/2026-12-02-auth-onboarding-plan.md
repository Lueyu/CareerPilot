# CareerPilot v4.7 Unified Auth, OAuth 2.0 & Onboarding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Design and implement CareerPilot's industrial-grade unified authentication system (Username + NIST-simplified Password + Open Registration + Atomic First-Owner Claim + 32-char Recovery Code + HttpOnly Cookie + Google/WeChat/GitHub OAuth 2.0 PKCE + Developer PAT Tab), dual-track Workspace BYOK / Shared Default LLM resolution, 3-step 60-second Onboarding Wizard, 5-step Spotlight Product Tour, 3 First-Action Starters, and 4-item status-driven Getting Started Checklist — matching Figma pages `05 · Auth & Login System` and `06 · Onboarding & Product Tour`.

**Architecture:** Introduce isolated `auth_*` tables and `/api/v1/auth/*` + `/api/v1/onboarding/*` routers into `server/app/main.py` without coupling to `public_main.py`. Unify `deps.require_auth` and `ApiRateLimitMiddleware` so both HttpOnly Session Cookies (with CSRF Origin validation on unsafe methods) and legacy PAT headers (`Authorization: Bearer` / `X-Api-Token`) resolve to the same `AuthenticatedPrincipal`. Store workspace BYOK LLM credentials in `AppSetting` (`ws:{id}:llm`) via existing Fernet path-bound `secret_storage` and Onboarding/Tour progress in `Workspace.preferences["onboarding"]`. Mount the redesigned `AuthGate` inside `InterviewAppearance` so all login, onboarding, and spotlight tour surfaces consume `--cp-*` Ceramic Light / Smoked Obsidian Dark tokens natively.

**Tech Stack:** FastAPI, SQLAlchemy 2.0 Async + PostgreSQL (`asyncpg`), `hashlib.scrypt`, `httpx`, Fernet (`secret_storage`), React 18, TypeScript, React Router v6, Vitest + Testing Library, `lucide-react`, CSS `--cp-*` dual-theme optical tokens.

---

## Wave 1: Backend Unified Auth, OAuth 2.0 + PKCE, Dual-Track LLM & Onboarding API

### Task 1: Auth Database Models, Migration & Config Settings
**Files:**
- Create: `server/app/models/auth.py`
- Create: `server/migrations/20261202_unified_auth.sql`
- Modify: `server/app/models/__init__.py`
- Modify: `server/app/config.py`

- [ ] Define `AuthAccount`, `AuthSession`, `UserIdentity`, `OAuthState`, `AuthThrottle` ORM models in `server/app/models/auth.py`.
- [ ] Export all 5 models in `server/app/models/__init__.py` so `Base.metadata.create_all` registers them.
- [ ] Write idempotent DDL in `server/migrations/20261202_unified_auth.sql`.
- [ ] Add `auth_allow_registration`, `auth_public_origin`, `auth_session_secret`, `google_client_id`, `google_client_secret`, `wechat_app_id`, `wechat_app_secret`, `github_client_id`, `github_client_secret` fields to `Settings` in `server/app/config.py`.

### Task 2: Auth Security, Account Lifecycle & OAuth 2.0 PKCE Services
**Files:**
- Create: `server/app/services/auth_security.py`
- Create: `server/app/services/auth_accounts.py`
- Create: `server/app/services/oauth_providers.py`

- [ ] Implement NIST SP 800-63B simplified password validation (`8..128`, non-blank, not equal to username, common weak-password blocklist), `scrypt` hashing + constant-time dummy verification, HMAC-SHA256 digests, 32-char recovery code formatting/normalization, HttpOnly `SameSite=Lax` Cookie helpers (7d / 30d remember-me, HTTPS auto `Secure` + `__Host-`), CSRF `Origin`/`Referer` verification, and dual-key `AuthThrottle` with `Retry-After`.
- [ ] Implement `auth_accounts.py`: atomic first-owner registration (`pg_advisory_xact_lock(2026120201)` claiming `personal` via `ensure_personal_workspace`; subsequent users get isolated `u-<username>` workspace), login, PAT-to-browser-session exchange, recovery reset (rotates code & revokes all old sessions), password update (revokes other sessions), session validation & logout.
- [ ] Implement `oauth_providers.py`: pluggable OAuth 2.0 + PKCE registry for `google` (OIDC), `wechat` (Web QR Connect), and `github`; dynamic provider discovery; state creation/one-time consumption; callback token exchange + user info fetch + login/link/auto-register; unlink lockout guard.

### Task 3: Unify `require_auth`, `get_workspace`, Rate Limiting & Mount `/api/v1/auth/*`
**Files:**
- Modify: `server/app/services/local_credentials.py`
- Modify: `server/app/api/deps.py`
- Modify: `server/app/api/rate_limits.py`
- Create: `server/app/api/v1/auth.py`
- Modify: `server/app/main.py`

- [ ] Extend `AuthenticatedPrincipal` with optional `account_id`, `username`, `auth_method` while preserving 100% backward-compatible positional construction.
- [ ] Update `deps.require_auth` to accept `Request`, resolving PAT headers first and HttpOnly Session Cookie second (with CSRF check on unsafe HTTP methods).
- [ ] Update `deps.get_workspace` so `is_owner` can switch across `personal`/`demo`/own workspaces, while non-owners are strictly scoped to their `workspace_id` (plus read-only browsing on `demo`).
- [ ] Update `ApiRateLimitMiddleware._subject` to pass `request` into `require_auth`.
- [ ] Implement all `/api/v1/auth/*` routes in `server/app/api/v1/auth.py` and mount in `server/app/main.py` (including `AUTH_PUBLIC_ORIGIN` in CORS allowlist when set).

### Task 4: Dual-Track Workspace LLM (BYOK + Shared Default) & Onboarding API
**Files:**
- Modify: `server/app/services/llm.py`
- Modify: `server/app/api/v1/settings.py`
- Create: `server/app/api/v1/onboarding.py`
- Modify: `server/app/main.py`

- [ ] Add `get_llm_sharing_config()` and `get_workspace_llm_config(workspace_id, is_owner)` in `server/app/services/llm.py` (BYOK `ws:{id}:llm` Fernet -> Owner global / shared default -> unconfigured) and wire workspace-scoped resolution.
- [ ] Add `/settings/workspace-llm` (GET/PUT/DELETE), `/settings/workspace-llm/test` (POST), and `/settings/llm-sharing` (GET/PUT, owner-only) in `server/app/api/v1/settings.py`; allow any authenticated workspace member to query `/settings/llm/readiness` for their own workspace.
- [ ] Create `server/app/api/v1/onboarding.py` with `GET /api/v1/onboarding/state` and `PATCH /api/v1/onboarding/state` persisting into `Workspace.preferences["onboarding"]` and aggregating real 4-item checklist booleans; mount in `server/app/main.py`.

### Task 5: Backend Isolated Pytest Suite
**Files:**
- Create: `server/tests/test_unified_auth.py`
- Create: `server/tests/test_oauth_providers.py`
- Create: `server/tests/test_workspace_llm_and_onboarding.py`

- [ ] Write comprehensive tests for registration, atomic first-owner claim, workspace isolation, NIST password rules, Cookie flags, CSRF guard, 429 throttle + `Retry-After`, recovery reset, password change session revocation, PAT backward compatibility, OAuth Google/WeChat/GitHub PKCE flows (mocked HTTP), unlink lockout guard, BYOK/shared LLM resolution, and Onboarding/Checklist state persistence.
- [ ] Run isolated test suite (`python run_isolated_tests.py tests/test_unified_auth.py tests/test_oauth_providers.py tests/test_workspace_llm_and_onboarding.py tests/test_local_credentials.py -q --tb=short`) and confirm all pass.

---

## Wave 2: Frontend Unified Auth System (Figma `05 · Auth & Login System`)

### Task 6: Cookie Transport, Auth Client & Podcast Offline Identity
**Files:**
- Modify: `web/src/api/localTransport.ts`
- Modify: `web/src/api/client.ts`
- Modify: `web/src/podcasts/podcastOfflineIdentity.ts`
- Create: `web/src/api/auth.ts`

- [ ] Add `credentials: "include"` to `localFetch` while preserving `X-Api-Token` when PAT is present.
- [ ] Add `recordAuthenticatedDeviceSession(accountKey)` in `podcastOfflineIdentity.ts` so Cookie sessions synchronize offline podcast identity seamlessly.
- [ ] Implement typed API wrappers in `web/src/api/auth.ts` for `/auth/*`, `/onboarding/*`, `/settings/workspace-llm*`, and `/settings/llm-sharing`.

### Task 7: v4.7 Industrial Login UI Components
**Files:**
- Create: `web/src/interview/auth/auth.css`
- Create: `web/src/interview/auth/AuthStage.tsx`
- Create: `web/src/interview/auth/AccountForm.tsx`
- Create: `web/src/interview/auth/RecoveryCeremony.tsx`
- Create: `web/src/interview/auth/PasswordResetView.tsx`
- Create: `web/src/interview/auth/DeveloperPatView.tsx`
- Create: `web/src/interview/auth/WeChatQrModal.tsx`
- Create: `web/src/interview/auth/AuthGate.tsx`
- Modify: `web/src/components/WorkspaceLogin.tsx`
- Modify: `web/src/App.tsx`

- [ ] Build Ceramic Light / Smoked Obsidian Dark Split Stage (left 56% optical stage with live `EvidenceGauge` & 3-stage loop telemetry + right 44% Liquid Glass card; mobile `≤768px` collapses to single card) matching Figma `05.1`–`05.5`.
- [ ] Implement Login / Register tabs with NIST ≥8-char soft 3-tier strength meter, first-owner info badge, dynamic Google/WeChat/GitHub OAuth strip, WeChat QR modal, 32-char 4×8 recovery ceremony (copy + `.txt` download + confirm), password reset, Developer PAT tab (workspace quick pills + paste trim + CLI hint), and HTTP 429 live countdown alert.
- [ ] Mount `AuthGate` inside `InterviewAppearance` in `App.tsx`, exposing rich `WorkspaceSessionValue` (`account`, `isOwner`, `authMethod`, `canSignOut`, `signOut`, `refreshSession`).

---

## Wave 3: Frontend Onboarding Wizard, 5-Step Spotlight Tour, Checklist & Settings Security (Figma `06`)

### Task 8: Onboarding Context, 3-Step Wizard, 5-Step Spotlight Tour, Checklist & Starters
**Files:**
- Create: `web/src/interview/onboarding/onboarding.css`
- Create: `web/src/interview/onboarding/OnboardingContext.tsx`
- Create: `web/src/interview/onboarding/OnboardingWizard.tsx`
- Create: `web/src/interview/onboarding/SpotlightTour.tsx`
- Create: `web/src/interview/onboarding/GettingStartedChecklist.tsx`
- Create: `web/src/interview/onboarding/FirstActionStarters.tsx`
- Create: `web/src/interview/settings/AccountSecuritySection.tsx`
- Modify: `web/src/interview/InterviewWorkspace.tsx`
- Modify: `web/src/interview/InterviewShell.tsx`
- Modify: `web/src/interview/chat/ChatWorkspace.tsx`
- Modify: `web/src/interview/chat/Composer.tsx`
- Modify: `web/src/interview/CommandPalette.tsx`
- Modify: `web/src/interview/InterviewSettings.tsx`

- [ ] Build `OnboardingWizard` (`/onboarding`): Step 1 Honest Loop & `UNKNOWN ≠ 0`, Step 2 Role/Level/Focus Calibration (auto-prefilled for claimed `personal`), Step 3 Dual-Track Model Readiness (Shared Green-Light vs One-Paste BYOK + live test receipt).
- [ ] Build `SpotlightTour`: 5 anchored steps (`composer`, `composer-pills`, `cmdk-trigger`/`mobile-drawer-trigger`, `sidebar-nav`, `topbar-tasks-account`) using `getBoundingClientRect` + `ResizeObserver`, `←/→/Esc` keyboard control, focus trap, Mobile `≤768px` Bottom Sheet, and `prefers-reduced-motion` support.
- [ ] Integrate `GettingStartedChecklist` into `InterviewShell` rail footer and `FirstActionStarters` into `ChatWorkspace` empty hero; wire replay actions into `CommandPalette` (`⌘K`) and `AccountSecuritySection` inside `InterviewSettings` (alongside password change, Google/WeChat/GitHub linking/unlinking, Owner shared-LLM toggle, and Workspace BYOK form).

### Task 9: Frontend Unit Tests & Build Verification
**Files:**
- Create: `web/src/interview/auth/__tests__/AuthGate.test.tsx`
- Create: `web/src/interview/onboarding/__tests__/OnboardingAndTour.test.tsx`

- [ ] Write unit tests covering login/register NIST validation, recovery ceremony, Developer PAT tab, 429 countdown, 3-step onboarding wizard, 5-step spotlight tour keyboard navigation, and getting-started checklist.
- [ ] Run `npm.cmd run typecheck`, `npm.cmd test`, and `npm.cmd run build` — verify 0 errors.

---

## Wave 4: End-to-End Isolated Verification (Desktop 1440 Light/Dark + Mobile 390)

### Task 10: Isolated Loopback Full-Stack Browser Verification
- [ ] Start isolated PostgreSQL test DB + FastAPI backend + Vite/built frontend on loopback ports.
- [ ] Walk full user journey in live browser (Desktop 1440 Ceramic Light + Smoked Obsidian Dark + Mobile 390): Login Split Stage → Register First Owner → 32-char Recovery Code → 3-step Onboarding Wizard → 5-step Spotlight Tour → Post-tour 3 First-Action Starters & 4-item Checklist → Page reload verifying HttpOnly Cookie persistence → Settings Account Security & Replay Tour → Sign out & Sign back in.
- [ ] Capture evidence and confirm zero console errors, zero visual clipping, and clean git diff on `feat/unified-auth-onboarding`.
