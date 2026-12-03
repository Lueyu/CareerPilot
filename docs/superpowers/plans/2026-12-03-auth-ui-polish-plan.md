# CareerPilot v4.7 Auth UI Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate CLS, fix dark/light contrast & FOUC, unify icons/tokens/focus rings/hit targets, upgrade validation timing & privacy defaults, and verify with unit tests + Playwright browser geometry checks on `feat/auth-ui-polish`.

**Architecture:** Backward-compatible enhancements to shared v4 foundations (`tokens-v4.css`, `base.css`, `index.html`, `Topbar.tsx`, `appearance.tsx`, `Icon.tsx`, `EvidenceGauge.tsx`, `kit.css`) paired with layout stabilization, state-machine validation, and visual polish across `web/src/interview/auth/*`.

**Tech Stack:** React 18, TypeScript, Vite, CSS Custom Properties, `lucide-react`, Node `node:test` + `react-test-renderer`, Playwright (verification).

---

## File Map

- Modify: `web/index.html` — synchronous anti-FOUC theme bootstrap script in `<head>`
- Modify: `web/src/components/Topbar.tsx` — align `currentTheme()` system-preference fallback with `InterviewAppearance`
- Modify: `web/src/styles/base.css` — add `scrollbar-gutter: stable` on `html`
- Modify: `web/src/interview/styles/tokens-v4.css` — raise dark `--cp-text-muted`, add dual-theme semantic elevation/control/active/placeholder/focus tokens + `rem` font-size tokens
- Modify: `web/src/interview/kit/Icon.tsx` — register `eye`, `eye-off`, `shield-check`, `terminal`, `globe` from `lucide-react`
- Modify: `web/src/interview/kit/EvidenceGauge.tsx` & `web/src/interview/kit/kit.css` — add optional `showLegend` + `legendLabels` props and non-color dash pattern encoding for `PARTIAL`/`GAP`/`UNKNOWN`
- Modify: `web/src/interview/auth/OAuthIcons.tsx` — remove hand-rolled UI icons, keep only brand marks
- Modify: `web/src/interview/auth/AuthStage.tsx` — use unified `Icon`, enable `EvidenceGauge` `showLegend`, add narrow-screen `.cp-auth-mobile-tagline`
- Modify: `web/src/interview/auth/AccountForm.tsx` — default `rememberMe = false`, `touched`/`submitted` validation timing, login empty-input guard, fixed `.cp-auth-alert-slot`, `aria-busy` spinner & in-flight tab lock, `aria-pressed` eye toggle, unified `Icon`
- Modify: `web/src/interview/auth/AuthGate.tsx` — preserve cached `providers` across `signOut()` to avoid async OAuth pop-in CLS
- Modify: `web/src/interview/auth/DeveloperPatView.tsx` — fix dangling `htmlFor="cp-pat-ws"`, use unified `Icon`, `aria-pressed`, fixed alert slot, spinner
- Modify: `web/src/interview/auth/PasswordResetView.tsx` — use unified `Icon`, `aria-pressed`, `touched` password strength, login/reset empty guard, fixed alert slot, spinner
- Modify: `web/src/interview/auth/RecoveryCeremony.tsx` — unified visual checkbox over native `<input type="checkbox">`, clipboard failure fallback message, strong one-time warning badge
- Modify: `web/src/interview/auth/auth.css` — zero-CLS top-anchored layout + `min-height` + alert slot, elevated dark/light surface & active tab/pill styling, full `:focus-visible`, hit targets (≥32px desktop / ≥44px mobile), token radii & `rem` typography, explicit transitions & `:hover`/`:active`, `<= 1120px` responsive breakpoint
- Test: `web/tests/auth-and-onboarding.test.mjs` & `web/tests/interview-kit-v4.test.mjs`

---

### Task 1: Shared Foundation — Tokens, `scrollbar-gutter`, Anti-FOUC, Icon, and EvidenceGauge

**Files:**
- Modify: `web/src/interview/styles/tokens-v4.css`
- Modify: `web/src/styles/base.css`
- Modify: `web/index.html`
- Modify: `web/src/components/Topbar.tsx`
- Modify: `web/src/interview/kit/Icon.tsx`
- Modify: `web/src/interview/kit/EvidenceGauge.tsx`
- Modify: `web/src/interview/kit/kit.css`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Add failing assertions in `web/tests/interview-kit-v4.test.mjs`** covering new dual-theme control/active/focus/placeholder tokens, dark `--cp-text-muted` AA+ contrast (`#9898aa`), `Icon` registrations (`eye`, `eye-off`, `shield-check`, `terminal`, `globe`), and `EvidenceGauge` `showLegend` + localized `legendLabels` (zero Chinese when English provided) + non-color stroke dash patterns in `kit.css`.
- [ ] **Step 2: Run targeted test** (`node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs` in `web/`) and confirm new assertions fail.
- [ ] **Step 3: Implement shared foundation updates** in `tokens-v4.css`, `base.css`, `index.html`, `Topbar.tsx`, `Icon.tsx`, `EvidenceGauge.tsx`, `kit.css`.
- [ ] **Step 4: Re-run `interview-kit-v4.test.mjs`** and verify all tests pass.

---

### Task 2: Auth CSS — Zero-CLS Layout, Dark/Light Contrast, Focus Rings, Hit Targets, Tokens & Responsive

**Files:**
- Modify: `web/src/interview/auth/auth.css`

- [ ] **Step 1: Refactor `auth.css`** with:
  - Top-anchored `.cp-auth-panel` + desktop `.cp-auth-card { min-height: 36.5rem }` + `.cp-auth-form` flex layout with `.cp-auth-submit-zone { margin-top: auto }` + fixed `.cp-auth-alert-slot { min-height: 3.25rem }`
  - `scrollbar-gutter: stable` on `.cp-auth-root`, reserved `min-height` on `.cp-auth-card-head p` and `.cp-auth-strength-note`
  - Surface elevation & contrast using `--cp-surface-card`, `--cp-surface-recessed`, `--cp-surface-active`, `--cp-border-control`, `--cp-border-control-hover`, `--cp-border-active`, `--cp-rim-elevated`, `--cp-text-placeholder`
  - Unified `:focus-visible` across every interactive element + forced-colors-safe input focus
  - Desktop ≥32px / Mobile (`<=768px`) ≥44px hit targets
  - Strict `--cp-radius-*` tokens, `rem` font sizes via `--cp-font-size-*`, explicit property transitions (zero `transition: all`), complete `:hover`/`:active` states, inline spinner `.cp-auth-spinner`, `overflow-wrap: anywhere` on alerts, and `<= 1120px` responsive breakpoint with `.cp-auth-mobile-tagline`.
- [ ] **Step 2: Verify `npm --prefix web run build`** succeeds with zero CSS errors.

---

### Task 3: Auth Components — Validation State Machine, Privacy Default, Unified Icons & Edge Fixes

**Files:**
- Modify: `web/src/interview/auth/OAuthIcons.tsx`
- Modify: `web/src/interview/auth/AuthStage.tsx`
- Modify: `web/src/interview/auth/AccountForm.tsx`
- Modify: `web/src/interview/auth/AuthGate.tsx`
- Modify: `web/src/interview/auth/DeveloperPatView.tsx`
- Modify: `web/src/interview/auth/PasswordResetView.tsx`
- Modify: `web/src/interview/auth/RecoveryCeremony.tsx`
- Test: `web/tests/auth-and-onboarding.test.mjs`

- [ ] **Step 1: Add failing tests in `web/tests/auth-and-onboarding.test.mjs`** covering:
  - `rememberMe` defaults to `false` (and login payload sends `remember_me: false` unless toggled)
  - Login empty submission is blocked client-side without calling `fetch`
  - Register validation timing: short password shows neutral `.is-pending` before blur/submit, switches to `.is-weak` after blur/submit; short username does not show error before blur, shows `✓` immediately when valid; confirm mismatch appears on blur
  - `AccountForm` locks tabs while submit request is in-flight and sets `aria-busy="true"`
  - Eye toggle button exposes `aria-pressed`
  - `DeveloperPatView` has no dangling `htmlFor="cp-pat-ws"` when `preset !== 'custom'`
  - `RecoveryCeremony` shows explicit fallback message when `navigator.clipboard.writeText` rejects and preserves native `<input type="checkbox">` confirmation gate
  - `AuthStage` renders `EvidenceGauge` legend with non-color markers and mobile tagline
  - `web/index.html` includes anti-FOUC inline theme script & `auth.css` has zero `transition: all` and includes `:focus-visible` & `scrollbar-gutter: stable`
- [ ] **Step 2: Run `auth-and-onboarding.test.mjs`** and confirm new tests fail.
- [ ] **Step 3: Implement all 7 Auth component updates** cleanly and check Chinese punctuation consistency across `web/src/interview/auth/*`.
- [ ] **Step 4: Re-run `auth-and-onboarding.test.mjs`** and verify all tests pass.

---

### Task 4: Full Verification — Unit Suite, Typecheck, Build, and Playwright Browser Audit

**Files:**
- Artifact/Evidence: `.agent-runs/20261203-auth-ui-polish/` (Playwright CLS measurement JSON + Dark/Light desktop & mobile screenshots)

- [ ] **Step 1: Run `npm --prefix web run typecheck`, `npm --prefix web test`, `npm --prefix web run build`**.
- [ ] **Step 2: Launch isolated preview (`vite preview`) and run Playwright verification script** checking:
  - Login ↔ Register button `top` delta ≤ 2px (desktop 1440×900, dark & light)
  - Login error alert triggers 0px button `top` shift
  - Zero FOUC on reload in Ceramic Light theme (`document.documentElement.dataset.theme === 'light'` before app render)
  - Zero horizontal overflow (`scrollWidth <= clientWidth`) at 1440×900, 1024×768, 390×844, and 200% zoom
  - Computed WCAG contrast ratios & hit-target dimensions
  - Capture screenshots in dark/light/mobile and visually inspect with `read_file`.
- [ ] **Step 3: Fix any defects found, re-verify green, and report diff + verification evidence**.
