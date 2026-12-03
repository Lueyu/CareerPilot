# CareerPilot v4.7 Motion Craft Polish Implementation Plan

> **For agentic workers:** Execute task-by-task with TDD, ESLint, typecheck, build, and browser verification.

**Goal:** Deliver restrained Linear/macOS-grade motion polish (Sidebar sliding hover pill + active vertical bar, Auth sliding segmented thumbs, EvidenceGauge mount stroke draw + subtle step entrance, theme crossfade + icon micro-swap + dark-only desktop cursor spotlight) with zero new dependencies.

**Architecture:** Pure CSS GPU-composited transitions (`transform`, `opacity`) paired with two lightweight React utilities (`useCursorSpotlight` in `kit/` and `SlidingNav` in `InterviewShell.tsx`).

**Tech Stack:** React 18, TypeScript, CSS Custom Properties, `node:test`, `react-test-renderer`.

---

## Tasks

1. **Task 1 — Sidebar Sliding Hover Pill & Active Bar** (`InterviewShell.tsx`, `interview.css`, `interview-w2-shell.test.mjs`):
   - Add `SlidingSidebarNav` helper inside `InterviewShell.tsx` measuring active & hovered `<NavLink>` geometry via `offsetTop`/`offsetLeft`/`offsetWidth`/`offsetHeight` (with deterministic index fallback for non-layout test renderers).
   - Render `.ia-nav-hover-pill` and `.ia-nav-active-bar` inside `.ia-nav` (expanded & collapsed rail + drawer; horizontal `.ia-mobile-nav` unchanged).
   - Add tests verifying `.ia-nav-hover-pill` & `.ia-nav-active-bar` render, track route changes & hover events, stay compatible with collapsed rail, and CSS avoids `transition: all` and honors `prefers-reduced-motion`.

2. **Task 2 — Auth Sliding Thumbs, Theme Crossfade & Dark Cursor Spotlight** (`useCursorSpotlight.ts`, `appearance.tsx`, `tokens-v4.css`, `AuthStage.tsx`, `AccountForm.tsx`, `FirstActionStarters.tsx`, `auth.css`, `onboarding.css`):
   - Create `web/src/interview/kit/useCursorSpotlight.ts` (mouse-only CSS variable updater).
   - Add `data-theme-transition` 240ms temporary crossfade in `appearance.tsx` + `tokens-v4.css` (placed ABOVE `@media (prefers-reduced-motion: reduce)`).
   - Upgrade `.cp-auth-seg` and `.cp-auth-theme-pill` with pure-CSS sliding thumbs (`.cp-auth-seg-thumb`, `.cp-auth-theme-thumb`).
   - Attach `.cp-spotlight-card` to `.cp-auth-instrument-card`, `.cp-auth-card`, and `.cp-starter-card` (strictly dark theme + `pointer: fine`, `opacity <= 0.08`).

3. **Task 3 — EvidenceGauge Stroke Draw, Step Entrance & Crisp Icon Swap** (`EvidenceGauge.tsx`, `kit.css`, `AccountForm.tsx`, `DeveloperPatView.tsx`, `PasswordResetView.tsx`, `RecoveryCeremony.tsx`, `auth.css`):
   - Compute per-arc `--cp-arc-len` and `--cp-arc-index` in `EvidenceGauge.tsx` and animate single mount draw in `kit.css`.
   - Add single mount-only subtle rise on `.cp-auth-loop-row` (`6px`, `45ms` stagger) and crisp `scale+opacity` `.cp-auth-icon-swap` on toggling eye/check icons (zero blur).

4. **Task 4 — Full Verification & Merge**:
   - Extend `interview-kit-v4.test.mjs`, `auth-and-onboarding.test.mjs`, and `interview-w2-shell.test.mjs`.
   - Run ESLint, `typecheck`, `vite build`, full `npm --prefix web test`, and live browser verification (Auth sliding thumbs + EvidenceGauge + Dark spotlight + Sidebar hover/active bar), then PR -> squash-merge into `dev`.
