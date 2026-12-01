# CareerPilot v4.6 · Wave 1（设计 Token、图标体系与精密拟物微组件地基）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the isolated v4.6 Ceramic Light / Smoked Obsidian Dark optical token system (`--cp-*`), unified 1.5px `lucide-react` icon + Squircle brand emblem system, and all 12 production-grade tactile micro-widgets + honest competency visualizations (`RotaryKnob`, `ExamChronometer`, `EvidenceGauge`, `HonestRadar`, `LiquidSegmented`, `TactileButton`, `Keycap`, `HardwareToggle`, `AIThinkingOrb`, `LiveWaveform`, `SkeletonCard`, `ConfirmDialog`, `ErrorBoundary`) with full TDD coverage and zero regressions in `InterviewWorkspace`.

**Architecture:** All v4.6 design foundations live under `web/src/interview/styles/tokens-v4.css` and `web/src/interview/kit/` so they stay strictly scoped to `.interview-app` without mutating or leaking into legacy `NativeWorkspace` / `web/src/styles/components.css`. Every interactive widget provides keyboard accessibility (`role="slider"`, `role="switch"`, `role="radiogroup"`, native `<dialog>`), `tabular-nums` alignment, dual-theme `--cp-*` optical surfaces, bilingual (`zh-CN`/`en`) labels, and `@media (prefers-reduced-motion: reduce)` degradation. `InterviewIcon.tsx` delegates cleanly to `kit/Icon.tsx` and `BrandEmblem.tsx`, and `InterviewWorkspace.tsx` mounts the new token sheets and top-level `ErrorBoundary`.

**Tech Stack:** React 18.3, TypeScript 5.6, Vite 5.4, `lucide-react`, CSS Custom Properties (`--cp-*`), Node built-in test runner (`node --import ./tests/register.mjs --test`) + `react-test-renderer`, ESLint 10, Knip.

**Source Spec:** [docs/superpowers/specs/2026-11-30-careerpilot-v4-ui-ux-design.md](../specs/2026-11-30-careerpilot-v4-ui-ux-design.md) · **Figma Source:** `Hs6iSCHD6qytkFfjo9aKDJ` (`00`, `01`, `01.5`)

---

## 5-Wave Master Delivery Sequence

This spec decomposes into 5 independently verifiable waves (each delivered on its own branch/worktree from `dev` with its own focused TDD plan right before execution so later waves always build against verified exports of earlier waves):

| Wave | Scope | Plan File |
| --- | --- | --- |
| **W1 (This Plan)** | `--cp-*` dual-theme optical tokens, `lucide-react`, `web/src/interview/kit/*` (12 instruments + `HonestRadar` + `ErrorBoundary`), `InterviewIcon` upgrade | `docs/superpowers/plans/2026-11-30-careerpilot-v4-w1-foundation-kit.md` |
| **W2** | Collapsible glass rail, `⌘K` palette, Mobile 390 drawer & bottom sheet, Clean Chat 80% hub + on-demand summon pills, Dynamic Split Inspector (`MemoryPanel` Approve/Edit/Reject restored), unified Composer + Mock Interview single-input mode, `studyRich.css` daylight ceramic code block, `WorkspaceLogin` & `InterviewSettings` LLM test fixes | `docs/superpowers/plans/2026-11-30-careerpilot-v4-w2-shell-chat.md` (drafted after W1 passes) |
| **W3** | Backend 6-format exam engine (`single_choice`, `multi_choice`, `fill_blank`, `spot_bug`, `open`, `code`, `question_mix`, `source="ai_live"` with B8 validation) + Frontend summoned 6-format Exam Builder, Smoked Obsidian Exam Cockpit & 3-state Exam Report | `docs/superpowers/plans/2026-11-30-careerpilot-v4-w3-exam-engine.md` (drafted after W2 passes) |
| **W4** | Backend 11-tool Agentic visual teaching registry (`study_teaching_tools.py` + `study_chat.py`, prefix-stable static defs, Pydantic validation + silent Markdown fallback) + Frontend `TeachingLayoutComposer` & unified declarative React+SVG+KaTeX renderers | `docs/superpowers/plans/2026-11-30-careerpilot-v4-w4-visual-teaching.md` (drafted after W3 passes) |
| **W5** | Competency page (`HonestRadar` + `EvidenceGauge` drill-down), Library overview & split-pane `InterviewNotes` review, persistent `LiveWaveform` podcast mini-player, inline-style / `window.confirm` cleanup, full isolated browser E2E (`1440` + `390`, Light/Dark) | `docs/superpowers/plans/2026-11-30-careerpilot-v4-w5-competency-library-e2e.md` (drafted after W4 passes) |

---

## Wave 1 File Structure

| Action | Path | Responsibility |
| --- | --- | --- |
| Modify | `web/package.json` | Add `lucide-react` dependency |
| Create | `web/src/interview/styles/tokens-v4.css` | Ceramic Light & Smoked Obsidian Dark `--cp-*` variables, ambient radial canvas glow, frosted glass layers, spring physics, reduced-motion overrides |
| Create | `web/src/interview/kit/kit.css` | Styles for all 12 tactile instruments, spotlight hover, tabular-nums, `HonestRadar`, `SkeletonCard`, `ConfirmDialog`, `ErrorBoundary` |
| Create | `web/src/interview/kit/BrandEmblem.tsx` | Continuous-corner Squircle navigation-star SVG emblem |
| Create | `web/src/interview/kit/Icon.tsx` | Unified 1.5px stroke `lucide-react` icon component with semantic token keys |
| Modify | `web/src/interview/InterviewIcon.tsx` | Delegate existing `InterviewIcon` names to `kit/Icon` & `BrandEmblem` |
| Create | `web/src/interview/kit/TactileControls.tsx` | `TactileButton`, `Keycap`, `HardwareToggle`, `LiquidSegmented` |
| Create | `web/src/interview/kit/RotaryKnob.tsx` | Machined 25-tick detent rotary knob with pointer drag, wheel & keyboard support |
| Create | `web/src/interview/kit/ExamChronometer.tsx` | 60-tick sapphire exam chronometer with centered `MM:SS` readout & `<20%` amber alert |
| Create | `web/src/interview/kit/EvidenceGauge.tsx` | Honest N-segment evidence ring (`PASS`/`PARTIAL`/`GAP`/`UNKNOWN`, `UNKNOWN ≠ 0`) |
| Create | `web/src/interview/kit/HonestRadar.tsx` | Unified honest competency radar (preserves measured polygon even when some domains are `null`/`UNKNOWN`, dashed unknown axes, hover/click domain selection) |
| Create | `web/src/interview/kit/MotionFeedback.tsx` | `AIThinkingOrb`, `LiveWaveform`, `SkeletonCard`, `ConfirmDialog`, `ErrorBoundary` |
| Create | `web/src/interview/kit/index.ts` | Barrel export for W2–W5 |
| Modify | `web/src/interview/InterviewWorkspace.tsx` | Import `tokens-v4.css` + `kit/kit.css` and wrap `<Routes>` in `<ErrorBoundary>` |
| Create | `web/tests/interview-kit-v4.test.mjs` | Comprehensive TDD unit tests for tokens & every W1 component |

---

### Task 1: Isolated Git Worktree Setup & Install `lucide-react`

**Files:**
- Modify: `web/package.json`
- Modify: `web/package-lock.json`

- [ ] **Step 1: Verify `.agent-runs` is git-ignored and create isolated W1 worktree from `dev`**

Run (from `D:\agent-interview` in PowerShell):
```powershell
git check-ignore -q .agent-runs; Write-Host "Ignored exit: $LASTEXITCODE"
git worktree add "D:\agent-interview\.agent-runs\careerpilot-v4\w1-kit" -b "feat/careerpilot-v4-w1-kit" dev
```
Expected: `Ignored exit: 0`, worktree created cleanly at `D:\agent-interview\.agent-runs\careerpilot-v4\w1-kit` on branch `feat/careerpilot-v4-w1-kit` (preserving all pre-existing dirty files in `D:\agent-interview`).

- [ ] **Step 2: Install frontend dependencies + `lucide-react` inside the isolated worktree**

Run (in `D:\agent-interview\.agent-runs\careerpilot-v4\w1-kit\web`):
```powershell
npm.cmd ci
npm.cmd install lucide-react
```
Expected: `lucide-react` added to `web/package.json` `dependencies` and `web/package-lock.json` updated cleanly with exit code 0.

- [ ] **Step 3: Verify baseline frontend test suite passes before edits**

Run (in `D:\agent-interview\.agent-runs\careerpilot-v4\w1-kit\web`):
```powershell
npm.cmd run typecheck; npm.cmd test
```
Expected: `tsc --noEmit` exits 0 and all existing tests pass.

- [ ] **Step 4: Commit `lucide-react` dependency**

```powershell
git add web/package.json web/package-lock.json
git commit -m "chore(web): add lucide-react for v4.6 unified icon system"
```

---

### Task 2: Dual-Theme Optical Design Tokens (`tokens-v4.css`) & Motion Primitives

**Files:**
- Create: `web/src/interview/styles/tokens-v4.css`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Write the failing test verifying v4.6 Light/Dark token contract & reduced-motion guard**

Create `web/tests/interview-kit-v4.test.mjs`:
```javascript
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

test("tokens-v4.css defines Ceramic Light, Smoked Obsidian Dark, daylight code stone, and reduced-motion", async () => {
  const css = await readFile(
    new URL("../src/interview/styles/tokens-v4.css", import.meta.url),
    "utf8",
  );
  // Ceramic Light foundation
  assert.match(css, /--cp-bg-canvas:\s*#F6F5F0/i);
  assert.match(css, /--cp-bg-code:\s*#F3F1EB/i);
  assert.match(css, /--cp-accent-solid:\s*#4B46C8/i);
  // Smoked Obsidian Dark with softened whisper borders
  assert.match(css, /data-interview-theme="dark"/);
  assert.match(css, /--cp-bg-canvas:\s*#101016/i);
  assert.match(css, /--cp-border-subtle:\s*rgba\(255,\s*255,\s*255,\s*0\.05\)/i);
  assert.match(css, /--cp-bg-code:\s*#0D0D12/i);
  // Physics & accessibility
  assert.match(css, /--cp-spring:\s*cubic-bezier\(0\.22,\s*1,\s*0\.36,\s*1\)/);
  assert.match(css, /@media\s*\(prefers-reduced-motion:\s*reduce\)/);
  // Zero external font CDNs
  assert.doesNotMatch(css, /fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\./i);
});
```

- [ ] **Step 2: Run test to verify it fails**

Run (in worktree `web/`):
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: FAIL with `ENOENT: no such file or directory, open '.../tokens-v4.css'`.

- [ ] **Step 3: Create `web/src/interview/styles/tokens-v4.css`**

```css
/* CareerPilot v4.6 · Optical Design Tokens (Ceramic Light × Smoked Obsidian Dark)
 * Scoped strictly to .interview-app so legacy NativeWorkspace stays unaffected.
 * Zero external font CDNs — local CJK & monospace font stacks only.
 */

.interview-app {
  /* Typography */
  --cp-font-sans: "PingFang SC", "Noto Sans SC", "Hiragino Sans GB", "Microsoft YaHei",
    -apple-system, BlinkMacSystemFont, system-ui, sans-serif;
  --cp-font-mono: "JetBrains Mono", "Cascadia Mono", "SFMono-Regular", Consolas,
    "Liberation Mono", monospace;

  /* Ceramic Light Canvas & Surfaces */
  --cp-bg-canvas: #F6F5F0;
  --cp-bg-canvas-glow: radial-gradient(780px 360px at 14% -4%, rgba(99, 102, 241, 0.12), transparent 68%),
    radial-gradient(620px 320px at 88% -2%, rgba(245, 158, 11, 0.06), transparent 64%);
  --cp-bg-rail: rgba(255, 255, 255, 0.76);
  --cp-bg-glass: rgba(255, 255, 255, 0.74);
  --cp-bg-surface: rgba(255, 255, 255, 0.92);
  --cp-bg-elevated: #FFFFFF;
  --cp-bg-subtle: #EFECE4;
  --cp-bg-well: #F3F1EB;
  --cp-bg-hover: rgba(24, 24, 27, 0.04);
  --cp-bg-code: #F3F1EB;

  /* Text Hierarchy */
  --cp-text-primary: #18181B;
  --cp-text-secondary: #52525B;
  --cp-text-muted: #71717A;
  --cp-text-on-accent: #FFFFFF;
  --cp-text-code: #27272A;

  /* Quiet Borders & Optical Highlights */
  --cp-border-subtle: rgba(24, 24, 27, 0.06);
  --cp-border-default: rgba(24, 24, 27, 0.10);
  --cp-border-strong: rgba(24, 24, 27, 0.18);
  --cp-rim-highlight: inset 0 1px 0 rgba(255, 255, 255, 0.92);
  --cp-spotlight: rgba(75, 70, 200, 0.045);

  /* Brand Indigo */
  --cp-accent-solid: #4B46C8;
  --cp-accent-hover: #3F3AB3;
  --cp-accent-gradient: linear-gradient(180deg, #625DE8 0%, #4842C4 100%);
  --cp-accent-text: #4338CA;
  --cp-accent-tint: #EEF0FF;
  --cp-accent-border: rgba(75, 70, 200, 0.22);

  /* Semantic Status (PASS / PARTIAL / GAP / UNKNOWN) */
  --cp-status-pass-fg: #15803D;
  --cp-status-pass-bg: #E8F8EE;
  --cp-status-pass-border: rgba(21, 128, 61, 0.22);

  --cp-status-partial-fg: #B45309;
  --cp-status-partial-bg: #FEF3E2;
  --cp-status-partial-border: rgba(180, 83, 9, 0.24);

  --cp-status-gap-fg: #C83232;
  --cp-status-gap-bg: #FDECEC;
  --cp-status-gap-border: rgba(200, 50, 50, 0.22);

  --cp-status-unknown-fg: #64748B;
  --cp-status-unknown-bg: #F1F5F9;
  --cp-status-unknown-border: rgba(100, 116, 139, 0.26);

  /* Source Provenance Badges */
  --cp-source-repo-fg: #0F766E;
  --cp-source-repo-bg: #E6F7F5;
  --cp-source-repo-border: rgba(15, 118, 110, 0.22);

  --cp-source-ai-fg: #6D28D9;
  --cp-source-ai-bg: #F3ECFF;
  --cp-source-ai-border: rgba(109, 40, 217, 0.22);

  /* Optical Elevation & Glass */
  --cp-glass-blur: blur(28px) saturate(180%);
  --cp-shadow-sm: 0 1px 2px rgba(24, 24, 27, 0.04), 0 1px 3px rgba(24, 24, 27, 0.03);
  --cp-shadow-ceramic: 0 2px 6px rgba(24, 24, 27, 0.035), 0 12px 32px -12px rgba(24, 24, 27, 0.07),
    inset 0 1px 0 rgba(255, 255, 255, 0.92);
  --cp-shadow-popover: 0 8px 30px -6px rgba(24, 24, 27, 0.14), 0 2px 6px rgba(24, 24, 27, 0.06);
  --cp-shadow-well: inset 0 2px 5px rgba(24, 24, 27, 0.06), inset 0 1px 1px rgba(24, 24, 27, 0.04);
  --cp-shadow-keycap: 0 1px 0 rgba(24, 24, 27, 0.14), 0 2px 4px rgba(24, 24, 27, 0.06),
    inset 0 1px 0 rgba(255, 255, 255, 0.9);
  --cp-shadow-primary-btn: 0 2px 8px -2px rgba(75, 70, 200, 0.45),
    inset 0 1px 0 rgba(255, 255, 255, 0.28),
    inset 0 -1px 0 rgba(24, 24, 27, 0.18);

  /* Scale & Radii */
  --cp-radius-xs: 6px;
  --cp-radius-sm: 10px;
  --cp-radius-md: 14px;
  --cp-radius-lg: 18px;
  --cp-radius-xl: 24px;
  --cp-radius-full: 999px;

  /* Motion Physics */
  --cp-spring: cubic-bezier(0.22, 1, 0.36, 1);
  --cp-ease-out: cubic-bezier(0.16, 1, 0.3, 1);
  --cp-dur-fast: 140ms;
  --cp-dur-base: 220ms;
  --cp-dur-slow: 380ms;

  /* Map legacy --ia-* tokens cleanly to v4.6 optical palette for seamless W1-W5 migration */
  --ia-bg: var(--cp-bg-canvas);
  --ia-surface: var(--cp-bg-elevated);
  --ia-ink: var(--cp-text-primary);
  --ia-muted: var(--cp-text-secondary);
  --ia-line: var(--cp-border-default);
  --ia-accent: var(--cp-accent-text);
  --ia-tint: var(--cp-accent-tint);
  --ia-green: var(--cp-status-pass-fg);
  --ia-mint: var(--cp-status-pass-bg);
  --ia-amber: var(--cp-status-partial-fg);
  --ia-sand: var(--cp-status-partial-bg);

  font-family: var(--cp-font-sans);
  background-color: var(--cp-bg-canvas);
  background-image: var(--cp-bg-canvas-glow);
  color: var(--cp-text-primary);
}

/* Smoked Obsidian Dark Mode (v4.6 softened glass & whisper 5% borders) */
.interview-app[data-interview-theme="dark"] {
  color-scheme: dark;

  --cp-bg-canvas: #101016;
  --cp-bg-canvas-glow: radial-gradient(840px 380px at 14% -6%, rgba(99, 102, 241, 0.16), transparent 68%),
    radial-gradient(640px 320px at 88% -2%, rgba(20, 184, 166, 0.08), transparent 66%);
  --cp-bg-rail: rgba(18, 18, 25, 0.72);
  --cp-bg-glass: rgba(22, 22, 30, 0.68);
  --cp-bg-surface: rgba(22, 22, 31, 0.72);
  --cp-bg-elevated: #1A1A25;
  --cp-bg-subtle: rgba(255, 255, 255, 0.04);
  --cp-bg-well: rgba(10, 10, 15, 0.62);
  --cp-bg-hover: rgba(255, 255, 255, 0.05);
  --cp-bg-code: #0D0D12;

  --cp-text-primary: #F4F4F7;
  --cp-text-secondary: #B4B4C2;
  --cp-text-muted: #848496;
  --cp-text-on-accent: #FFFFFF;
  --cp-text-code: #E4E4EE;

  --cp-border-subtle: rgba(255, 255, 255, 0.05);
  --cp-border-default: rgba(255, 255, 255, 0.08);
  --cp-border-strong: rgba(255, 255, 255, 0.14);
  --cp-rim-highlight: inset 0 1px 0 rgba(255, 255, 255, 0.06);
  --cp-spotlight: rgba(255, 255, 255, 0.07);

  --cp-accent-solid: #5C56DC;
  --cp-accent-hover: #6B65EB;
  --cp-accent-gradient: linear-gradient(180deg, #6B66EB 0%, #534DD4 100%);
  --cp-accent-text: #9E9AF9;
  --cp-accent-tint: rgba(92, 86, 220, 0.16);
  --cp-accent-border: rgba(139, 135, 245, 0.24);

  --cp-status-pass-fg: #4ADE80;
  --cp-status-pass-bg: rgba(74, 222, 128, 0.12);
  --cp-status-pass-border: rgba(74, 222, 128, 0.22);

  --cp-status-partial-fg: #FBBF24;
  --cp-status-partial-bg: rgba(251, 191, 36, 0.12);
  --cp-status-partial-border: rgba(251, 191, 36, 0.22);

  --cp-status-gap-fg: #F87171;
  --cp-status-gap-bg: rgba(248, 113, 113, 0.12);
  --cp-status-gap-border: rgba(248, 113, 113, 0.22);

  --cp-status-unknown-fg: #94A3B8;
  --cp-status-unknown-bg: rgba(148, 163, 184, 0.12);
  --cp-status-unknown-border: rgba(148, 163, 184, 0.22);

  --cp-source-repo-fg: #2DD4BF;
  --cp-source-repo-bg: rgba(45, 212, 191, 0.12);
  --cp-source-repo-border: rgba(45, 212, 191, 0.22);

  --cp-source-ai-fg: #C4B5FD;
  --cp-source-ai-bg: rgba(196, 181, 253, 0.12);
  --cp-source-ai-border: rgba(196, 181, 253, 0.22);

  --cp-glass-blur: blur(32px) saturate(160%);
  --cp-shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.26);
  --cp-shadow-ceramic: 0 4px 20px -4px rgba(0, 0, 0, 0.42),
    inset 0 1px 0 rgba(255, 255, 255, 0.06);
  --cp-shadow-popover: 0 16px 40px -8px rgba(0, 0, 0, 0.64),
    inset 0 1px 0 rgba(255, 255, 255, 0.07);
  --cp-shadow-well: inset 0 2px 6px rgba(0, 0, 0, 0.46),
    inset 0 1px 0 rgba(255, 255, 255, 0.03);
  --cp-shadow-keycap: 0 1px 0 rgba(0, 0, 0, 0.65), 0 2px 4px rgba(0, 0, 0, 0.35),
    inset 0 1px 0 rgba(255, 255, 255, 0.10);
  --cp-shadow-primary-btn: 0 3px 12px -2px rgba(92, 86, 220, 0.5),
    inset 0 1px 0 rgba(255, 255, 255, 0.22),
    inset 0 -1px 0 rgba(0, 0, 0, 0.35);
}

.cp-tabular {
  font-family: var(--cp-font-mono);
  font-variant-numeric: tabular-nums;
}

@media (prefers-reduced-motion: reduce) {
  .interview-app,
  .interview-app * {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```

- [ ] **Step 4: Run test to verify it passes**

Run (in worktree `web/`):
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: PASS (1 test).

- [ ] **Step 5: Commit Task 2**

```powershell
git add web/src/interview/styles/tokens-v4.css web/tests/interview-kit-v4.test.mjs
git commit -m "feat(web): add v4.6 Ceramic Light & Smoked Obsidian optical design tokens"
```

---

### Task 3: Continuous-Corner Squircle Brand Emblem & Unified 1.5px `lucide-react` Icon System

**Files:**
- Create: `web/src/interview/kit/BrandEmblem.tsx`
- Create: `web/src/interview/kit/Icon.tsx`
- Modify: `web/src/interview/InterviewIcon.tsx:1-37`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Add failing tests for `BrandEmblem`, `Icon`, and `InterviewIcon` compatibility**

Append to `web/tests/interview-kit-v4.test.mjs`:
```javascript
import React from "react";
import { act, create } from "react-test-renderer";
import { BrandEmblem } from "../src/interview/kit/BrandEmblem.tsx";
import { Icon } from "../src/interview/kit/Icon.tsx";
import { InterviewIcon } from "../src/interview/InterviewIcon.tsx";

test("BrandEmblem renders continuous squircle navigation star with requested size", () => {
  const tree = create(React.createElement(BrandEmblem, { size: 32 }));
  const svg = tree.root.findByType("svg");
  assert.equal(svg.props.width, 32);
  assert.equal(svg.props.height, 32);
  assert.equal(svg.props["data-testid"], "cp-brand-emblem");
  tree.unmount();
});

test("Icon uses uniform 1.5px strokeWidth and InterviewIcon preserves legacy name map", () => {
  const iconTree = create(React.createElement(Icon, { name: "sparkles", size: 18 }));
  const iconSvg = iconTree.root.findByType("svg");
  assert.equal(iconSvg.props.strokeWidth, 1.5);
  assert.equal(iconSvg.props.width, 18);
  iconTree.unmount();

  for (const legacyName of ["brand", "chat", "folder", "target", "settings", "moon", "sun", "memory"]) {
    const t = create(React.createElement(InterviewIcon, { name: legacyName, size: 16 }));
    assert.ok(t.root.findByType("svg"), `expected svg for ${legacyName}`);
    t.unmount();
  }
});
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: FAIL with missing module `BrandEmblem.tsx`.

- [ ] **Step 3: Implement `BrandEmblem.tsx`, `Icon.tsx`, and update `InterviewIcon.tsx`**

Create `web/src/interview/kit/BrandEmblem.tsx`:
```tsx
export function BrandEmblem({
  size = 32,
  className,
}: {
  size?: number;
  className?: string;
}) {
  return (
    <svg
      data-testid="cp-brand-emblem"
      className={className}
      width={size}
      height={size}
      viewBox="0 0 36 36"
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="cp-emblem-bg" x1="4" y1="2" x2="32" y2="34" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#6560F0" />
          <stop offset="100%" stopColor="#433DC2" />
        </linearGradient>
        <linearGradient id="cp-emblem-rim" x1="18" y1="1" x2="18" y2="35" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.45" />
          <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0.06" />
        </linearGradient>
      </defs>
      <path
        d="M18 1C29.2 1 35 6.8 35 18C35 29.2 29.2 35 18 35C6.8 35 1 29.2 1 18C1 6.8 6.8 1 18 1Z"
        fill="url(#cp-emblem-bg)"
      />
      <path
        d="M18 1.6C28.8 1.6 34.4 7.2 34.4 18C34.4 28.8 28.8 34.4 18 34.4C7.2 34.4 1.6 28.8 1.6 18C1.6 7.2 7.2 1.6 18 1.6Z"
        stroke="url(#cp-emblem-rim)"
        strokeWidth="1.2"
      />
      <path
        d="M24.6 11.4L20.1 20.1L11.4 24.6L15.9 15.9L24.6 11.4Z"
        fill="#FFFFFF"
        fillOpacity="0.96"
      />
      <circle cx="18" cy="18" r="1.9" fill="#4B46C8" />
    </svg>
  );
}
```

Create `web/src/interview/kit/Icon.tsx`:
```tsx
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  AudioLines,
  Bookmark,
  BookOpen,
  Brain,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Clock,
  Code2,
  Cpu,
  FileText,
  Filter,
  FolderOpen,
  GitBranch,
  Headphones,
  History,
  LayoutGrid,
  Menu,
  MessageSquare,
  Moon,
  PanelLeft,
  PanelRight,
  Paperclip,
  Pause,
  Play,
  Plus,
  Search,
  Send,
  Settings,
  SlidersHorizontal,
  Sparkles,
  Sun,
  Table2,
  Target,
  User,
  X,
  type LucideIcon,
} from "lucide-react";

const iconMap = {
  alert: AlertCircle,
  "arrow-left": ArrowLeft,
  "arrow-right": ArrowRight,
  "arrow-up": ArrowUp,
  audio: AudioLines,
  bookmark: Bookmark,
  book: BookOpen,
  brain: Brain,
  check: Check,
  chevron: ChevronDown,
  "chevron-left": ChevronLeft,
  "chevron-right": ChevronRight,
  clipboard: ClipboardCheck,
  clock: Clock,
  code: Code2,
  model: Cpu,
  file: FileText,
  filter: Filter,
  folder: FolderOpen,
  "git-branch": GitBranch,
  headphones: Headphones,
  history: History,
  grid: LayoutGrid,
  menu: Menu,
  chat: MessageSquare,
  moon: Moon,
  panel: PanelLeft,
  "panel-right": PanelRight,
  paperclip: Paperclip,
  pause: Pause,
  play: Play,
  plus: Plus,
  search: Search,
  send: Send,
  settings: Settings,
  sliders: SlidersHorizontal,
  sparkles: Sparkles,
  sun: Sun,
  table: Table2,
  target: Target,
  user: User,
  close: X,
  chart: AudioLines,
  memory: Brain,
} as const satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof iconMap;

export function Icon({
  name,
  size = 18,
  className,
}: {
  name: IconName;
  size?: number;
  className?: string;
}) {
  const Glyph = iconMap[name];
  return (
    <Glyph
      aria-hidden="true"
      size={size}
      strokeWidth={1.5}
      className={className}
    />
  );
}
```

Replace `web/src/interview/InterviewIcon.tsx`:
```tsx
import { BrandEmblem } from "./kit/BrandEmblem";
import { Icon, type IconName } from "./kit/Icon";

type LegacyInterviewIconName =
  | "brand"
  | "chat"
  | "folder"
  | "target"
  | "settings"
  | "plus"
  | "panel"
  | "chart"
  | "moon"
  | "sun"
  | "chevron"
  | "model"
  | "user"
  | "memory";

export function InterviewIcon({
  name,
  size = 18,
}: {
  name: LegacyInterviewIconName;
  size?: number;
}) {
  if (name === "brand") {
    return <BrandEmblem size={size} />;
  }
  return <Icon name={name as IconName} size={size} />;
}
```

- [ ] **Step 4: Run test & typecheck to verify pass**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs; npm.cmd run typecheck
```
Expected: PASS and `tsc --noEmit` exits 0.

- [ ] **Step 5: Commit Task 3**

```powershell
git add web/src/interview/kit/BrandEmblem.tsx web/src/interview/kit/Icon.tsx web/src/interview/InterviewIcon.tsx web/tests/interview-kit-v4.test.mjs
git commit -m "feat(web): introduce Squircle BrandEmblem and unified 1.5px lucide Icon system"
```

---

### Task 4: Tactile Controls (`TactileButton`, `Keycap`, `HardwareToggle`, `LiquidSegmented`)

**Files:**
- Create: `web/src/interview/kit/TactileControls.tsx`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Write failing tests for tactile button, keycap, hardware toggle, and liquid segmented keyboard nav**

Append to `web/tests/interview-kit-v4.test.mjs`:
```javascript
import {
  HardwareToggle,
  Keycap,
  LiquidSegmented,
  TactileButton,
} from "../src/interview/kit/TactileControls.tsx";

test("HardwareToggle exposes accessible switch role and toggles value", () => {
  let state = false;
  const tree = create(
    React.createElement(HardwareToggle, {
      checked: state,
      onChange: (next) => { state = next; },
      label: "允许追问打断",
    }),
  );
  const btn = tree.root.findByProps({ role: "switch" });
  assert.equal(btn.props["aria-checked"], false);
  act(() => btn.props.onClick());
  assert.equal(state, true);
  tree.unmount();
});

test("LiquidSegmented renders radiogroup and moves selection on click and ArrowRight", () => {
  let selected = "light";
  const options = [
    { value: "light", label: "浅色" },
    { value: "dark", label: "深色" },
    { value: "system", label: "跟随系统" },
  ];
  const tree = create(
    React.createElement(LiquidSegmented, {
      value: selected,
      options,
      ariaLabel: "主题模式",
      onChange: (v) => { selected = v; },
    }),
  );
  const radios = tree.root.findAllByProps({ role: "radio" });
  assert.equal(radios.length, 3);
  assert.equal(radios[0].props["aria-checked"], true);
  act(() => radios[0].props.onKeyDown({ key: "ArrowRight", preventDefault() {} }));
  assert.equal(selected, "dark");
  act(() => radios[2].props.onClick());
  assert.equal(selected, "system");
  tree.unmount();
});

test("TactileButton and Keycap render semantic elements with shortcut cap", () => {
  const tree = create(
    React.createElement(
      TactileButton,
      { variant: "primary", shortcut: "⌘K" },
      "命令面板",
    ),
  );
  const btn = tree.root.findByType("button");
  const kbd = tree.root.findByType("kbd");
  assert.match(btn.props.className, /cp-btn--primary/);
  assert.equal(kbd.children.join(""), "⌘K");
  tree.unmount();

  const k = create(React.createElement(Keycap, null, "TAB"));
  assert.equal(k.root.findByType("kbd").children.join(""), "TAB");
  k.unmount();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: FAIL with missing `TactileControls.tsx`.

- [ ] **Step 3: Implement `web/src/interview/kit/TactileControls.tsx`**

```tsx
import type { ButtonHTMLAttributes, KeyboardEvent, ReactNode } from "react";

export function Keycap({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <kbd className={`cp-keycap cp-tabular ${className}`.trim()}>{children}</kbd>;
}

export type TactileButtonVariant = "primary" | "secondary" | "ghost" | "danger";

export interface TactileButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: TactileButtonVariant;
  size?: "sm" | "md";
  shortcut?: string;
  leadingIcon?: ReactNode;
}

export function TactileButton({
  variant = "secondary",
  size = "md",
  shortcut,
  leadingIcon,
  className = "",
  type = "button",
  children,
  ...rest
}: TactileButtonProps) {
  return (
    <button
      type={type}
      className={`cp-btn cp-btn--${variant} cp-btn--${size} ${className}`.trim()}
      {...rest}
    >
      {leadingIcon && <span className="cp-btn-icon">{leadingIcon}</span>}
      <span>{children}</span>
      {shortcut && <Keycap className="cp-btn-keycap">{shortcut}</Keycap>}
    </button>
  );
}

export function HardwareToggle({
  checked,
  onChange,
  label,
  disabled = false,
  id,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
  id?: string;
}) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      className={`cp-hw-toggle ${checked ? "is-on" : ""}`.trim()}
      onClick={() => !disabled && onChange(!checked)}
    >
      <span className="cp-hw-toggle-track">
        <span className="cp-hw-toggle-led" aria-hidden="true" />
        <span className="cp-hw-toggle-thumb" aria-hidden="true" />
      </span>
    </button>
  );
}

export interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  badge?: string;
}

export function LiquidSegmented<T extends string>({
  value,
  options,
  onChange,
  ariaLabel,
  size = "md",
}: {
  value: T;
  options: ReadonlyArray<SegmentedOption<T>>;
  onChange: (next: T) => void;
  ariaLabel: string;
  size?: "sm" | "md";
}) {
  const activeIndex = Math.max(
    0,
    options.findIndex((o) => o.value === value),
  );

  function handleKeyDown(index: number, event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      const next = options[(index + 1) % options.length];
      if (next) onChange(next.value);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      const prev = options[(index - 1 + options.length) % options.length];
      if (prev) onChange(prev.value);
    } else if (event.key === "Home") {
      event.preventDefault();
      if (options[0]) onChange(options[0].value);
    } else if (event.key === "End") {
      event.preventDefault();
      const last = options[options.length - 1];
      if (last) onChange(last.value);
    }
  }

  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className={`cp-segmented cp-segmented--${size}`}
      style={{
        gridTemplateColumns: `repeat(${Math.max(1, options.length)}, minmax(0, 1fr))`,
      }}
    >
      <span
        aria-hidden="true"
        className="cp-segmented-thumb"
        style={{
          width: `calc((100% - 8px) / ${Math.max(1, options.length)})`,
          transform: `translateX(${activeIndex * 100}%)`,
        }}
      />
      {options.map((option, index) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={selected ? 0 : -1}
            className={`cp-segmented-item ${selected ? "is-active" : ""}`.trim()}
            onClick={() => onChange(option.value)}
            onKeyDown={(e) => handleKeyDown(index, e)}
          >
            <span>{option.label}</span>
            {option.badge && <span className="cp-segmented-badge cp-tabular">{option.badge}</span>}
          </button>
        );
      })}
    </div>
  );
}
```

- [ ] **Step 4: Run test to verify pass**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: PASS.

- [ ] **Step 5: Commit Task 4**

```powershell
git add web/src/interview/kit/TactileControls.tsx web/tests/interview-kit-v4.test.mjs
git commit -m "feat(web): add TactileButton, Keycap, HardwareToggle and LiquidSegmented kit controls"
```

---

### Task 5: Machined 25-Tick Rotary Knob (`RotaryKnob.tsx`)

**Files:**
- Create: `web/src/interview/kit/RotaryKnob.tsx`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Write failing tests for discrete detent snapping, clamping, and keyboard navigation**

Append to `web/tests/interview-kit-v4.test.mjs`:
```javascript
import { RotaryKnob, detentAngleForIndex } from "../src/interview/kit/RotaryKnob.tsx";

test("RotaryKnob snaps detents, clamps edges, and responds to keyboard arrows and wheel", () => {
  assert.equal(detentAngleForIndex(0, 3), -135);
  assert.equal(detentAngleForIndex(1, 3), 0);
  assert.equal(detentAngleForIndex(2, 3), 135);

  const detents = [
    { value: "gentle", label: "温和引导", shortLabel: "温和" },
    { value: "realistic", label: "真实大厂", shortLabel: "真实" },
    { value: "pressure", label: "高压追问", shortLabel: "压力" },
  ];
  let latest = "realistic";
  function Harness() {
    const [val, setVal] = React.useState("realistic");
    return React.createElement(RotaryKnob, {
      title: "面试官压力",
      value: val,
      detents,
      onChange: (next) => {
        latest = next;
        setVal(next);
      },
    });
  }
  const tree = create(React.createElement(Harness));
  const slider = () => tree.root.findByProps({ role: "slider" });
  assert.equal(slider().props["aria-valuenow"], 1);
  assert.equal(slider().props["aria-valuetext"], "真实大厂");

  act(() => slider().props.onKeyDown({ key: "ArrowRight", preventDefault() {} }));
  assert.equal(latest, "pressure");
  // Clamped at upper edge
  act(() => slider().props.onKeyDown({ key: "ArrowRight", preventDefault() {} }));
  assert.equal(latest, "pressure");
  // Wheel down steps from pressure -> realistic
  act(() => slider().props.onWheel({ deltaY: 60, preventDefault() {} }));
  assert.equal(latest, "realistic");
  // Home & End jump to bounds
  act(() => slider().props.onKeyDown({ key: "Home", preventDefault() {} }));
  assert.equal(latest, "gentle");
  act(() => slider().props.onKeyDown({ key: "End", preventDefault() {} }));
  assert.equal(latest, "pressure");
  tree.unmount();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: FAIL with missing `RotaryKnob.tsx`.

- [ ] **Step 3: Implement `web/src/interview/kit/RotaryKnob.tsx`**

```tsx
import { useRef, type KeyboardEvent, type PointerEvent, type WheelEvent } from "react";

export interface KnobDetent<T extends string | number> {
  value: T;
  label: string;
  shortLabel?: string;
}

const MIN_ANGLE = -135;
const MAX_ANGLE = 135;
const TICK_COUNT = 25;

export function detentAngleForIndex(index: number, total: number): number {
  if (total <= 1) return 0;
  const clamped = Math.max(0, Math.min(total - 1, index));
  return MIN_ANGLE + (clamped / (total - 1)) * (MAX_ANGLE - MIN_ANGLE);
}

function polarToCartesian(cx: number, cy: number, r: number, angleDeg: number) {
  const rad = ((angleDeg - 90) * Math.PI) / 180;
  return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
}

function describeArc(cx: number, cy: number, r: number, startAngle: number, endAngle: number) {
  if (Math.abs(endAngle - startAngle) < 0.5) return "";
  const start = polarToCartesian(cx, cy, r, startAngle);
  const end = polarToCartesian(cx, cy, r, endAngle);
  const largeArc = endAngle - startAngle > 180 ? 1 : 0;
  return `M ${start.x.toFixed(2)} ${start.y.toFixed(2)} A ${r} ${r} 0 ${largeArc} 1 ${end.x.toFixed(2)} ${end.y.toFixed(2)}`;
}

export function RotaryKnob<T extends string | number>({
  title,
  value,
  detents,
  onChange,
  size = 136,
  accentTone = "indigo",
}: {
  title: string;
  value: T;
  detents: ReadonlyArray<KnobDetent<T>>;
  onChange: (next: T) => void;
  size?: number;
  accentTone?: "indigo" | "teal" | "amber";
}) {
  const dragOrigin = useRef<{ y: number; index: number } | null>(null);
  const currentIndex = Math.max(
    0,
    detents.findIndex((d) => d.value === value),
  );
  const currentDetent = detents[currentIndex] ?? detents[0];
  const angle = detentAngleForIndex(currentIndex, detents.length);

  function selectIndex(raw: number) {
    const clamped = Math.max(0, Math.min(detents.length - 1, raw));
    const target = detents[clamped];
    if (target && target.value !== value) {
      onChange(target.value);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault();
      selectIndex(currentIndex + 1);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault();
      selectIndex(currentIndex - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      selectIndex(0);
    } else if (event.key === "End") {
      event.preventDefault();
      selectIndex(detents.length - 1);
    }
  }

  function onWheel(event: WheelEvent<HTMLDivElement>) {
    event.preventDefault();
    selectIndex(currentIndex + (event.deltaY < 0 ? 1 : -1));
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    event.currentTarget.setPointerCapture?.(event.pointerId);
    dragOrigin.current = { y: event.clientY, index: currentIndex };
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!dragOrigin.current) return;
    const deltaSteps = Math.round((dragOrigin.current.y - event.clientY) / 22);
    selectIndex(dragOrigin.current.index + deltaSteps);
  }

  function onPointerUp(event: PointerEvent<HTMLDivElement>) {
    if (dragOrigin.current) {
      event.currentTarget.releasePointerCapture?.(event.pointerId);
      dragOrigin.current = null;
    }
  }

  const ticks = Array.from({ length: TICK_COUNT }, (_, i) => {
    const tickAngle = MIN_ANGLE + (i / (TICK_COUNT - 1)) * (MAX_ANGLE - MIN_ANGLE);
    const active = tickAngle <= angle + 0.5;
    const major = i % 6 === 0;
    const p1 = polarToCartesian(70, 70, major ? 54 : 56, tickAngle);
    const p2 = polarToCartesian(70, 70, 62, tickAngle);
    return { i, p1, p2, active, major };
  });

  const activeArc = describeArc(70, 70, 48, MIN_ANGLE, angle);
  const trackArc = describeArc(70, 70, 48, MIN_ANGLE, MAX_ANGLE);
  const indicator = polarToCartesian(70, 70, 26, angle);

  return (
    <div className={`cp-knob cp-knob--${accentTone}`}>
      <div className="cp-knob-header">
        <span className="cp-knob-title">{title}</span>
        <strong className="cp-knob-value cp-tabular">{currentDetent?.label}</strong>
      </div>
      <div
        role="slider"
        tabIndex={0}
        aria-label={title}
        aria-valuemin={0}
        aria-valuemax={Math.max(0, detents.length - 1)}
        aria-valuenow={currentIndex}
        aria-valuetext={currentDetent?.label}
        className="cp-knob-dial"
        style={{ width: size, height: size }}
        onKeyDown={onKeyDown}
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <svg viewBox="0 0 140 140" width={size} height={size} aria-hidden="true">
          <path d={trackArc} className="cp-knob-arc-track" />
          {activeArc && <path d={activeArc} className="cp-knob-arc-active" />}
          {ticks.map((t) => (
            <line
              key={t.i}
              x1={t.p1.x}
              y1={t.p1.y}
              x2={t.p2.x}
              y2={t.p2.y}
              className={`cp-knob-tick ${t.active ? "is-active" : ""} ${t.major ? "is-major" : ""}`.trim()}
            />
          ))}
          <circle cx="70" cy="70" r="36" className="cp-knob-cap-shadow" />
          <circle cx="70" cy="70" r="34" className="cp-knob-cap" />
          <circle cx="70" cy="70" r="33" className="cp-knob-cap-rim" />
          <circle cx={indicator.x} cy={indicator.y} r="3.4" className="cp-knob-pointer" />
        </svg>
      </div>
      <div className="cp-knob-detents">
        {detents.map((d, idx) => (
          <button
            key={String(d.value)}
            type="button"
            className={`cp-knob-detent-btn ${idx === currentIndex ? "is-active" : ""}`.trim()}
            onClick={() => selectIndex(idx)}
          >
            {d.shortLabel ?? d.label}
          </button>
        ))}
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Run test to verify pass**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: PASS.

- [ ] **Step 5: Commit Task 5**

```powershell
git add web/src/interview/kit/RotaryKnob.tsx web/tests/interview-kit-v4.test.mjs
git commit -m "feat(web): add machined 25-tick RotaryKnob with detent snapping and a11y slider"
```

---

### Task 6: Sapphire 60-Tick Exam Chronometer (`ExamChronometer.tsx`)

**Files:**
- Create: `web/src/interview/kit/ExamChronometer.tsx`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Write failing tests for chronometer formatting, centered readout, and `<20%` amber alert**

Append to `web/tests/interview-kit-v4.test.mjs`:
```javascript
import { ExamChronometer, formatChronometerTime } from "../src/interview/kit/ExamChronometer.tsx";

test("ExamChronometer formats MM:SS cleanly and activates warning at <=20% remaining", () => {
  assert.equal(formatChronometerTime(1308), "21:48");
  assert.equal(formatChronometerTime(0), "00:00");
  assert.equal(formatChronometerTime(-12), "00:00");

  const normal = create(
    React.createElement(ExamChronometer, {
      remainingSeconds: 1308,
      totalSeconds: 1800,
      answeredCount: 5,
      totalQuestions: 12,
    }),
  );
  assert.match(JSON.stringify(normal.toJSON()), /21:48/);
  assert.match(JSON.stringify(normal.toJSON()), /5 \/ 12/);
  assert.equal(normal.root.findByProps({ role: "timer" }).props["data-warning"], "false");
  normal.unmount();

  const warn = create(
    React.createElement(ExamChronometer, {
      remainingSeconds: 300,
      totalSeconds: 1800,
      answeredCount: 9,
      totalQuestions: 12,
    }),
  );
  assert.equal(warn.root.findByProps({ role: "timer" }).props["data-warning"], "true");
  warn.unmount();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: FAIL with missing `ExamChronometer.tsx`.

- [ ] **Step 3: Implement `web/src/interview/kit/ExamChronometer.tsx`**

```tsx
export function formatChronometerTime(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function ExamChronometer({
  remainingSeconds,
  totalSeconds,
  answeredCount,
  totalQuestions,
  label = "REMAINING",
  size = 176,
}: {
  remainingSeconds: number;
  totalSeconds: number;
  answeredCount: number;
  totalQuestions: number;
  label?: string;
  size?: number;
}) {
  const safeTotal = Math.max(1, totalSeconds);
  const ratio = Math.max(0, Math.min(1, remainingSeconds / safeTotal));
  const isWarning = ratio <= 0.2;
  const formatted = formatChronometerTime(remainingSeconds);
  const radius = 72;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - ratio);

  const ticks = Array.from({ length: 60 }, (_, idx) => {
    const angle = (idx / 60) * 360 - 90;
    const rad = (angle * Math.PI) / 180;
    const major = idx % 5 === 0;
    const r1 = major ? 79 : 82;
    const r2 = 88;
    const active = idx / 60 <= ratio;
    return {
      idx,
      x1: 96 + r1 * Math.cos(rad),
      y1: 96 + r1 * Math.sin(rad),
      x2: 96 + r2 * Math.cos(rad),
      y2: 96 + r2 * Math.sin(rad),
      major,
      active,
    };
  });

  return (
    <div
      role="timer"
      aria-live="off"
      aria-label={`${label} ${formatted}`}
      data-warning={isWarning ? "true" : "false"}
      className={`cp-chrono ${isWarning ? "is-warning" : ""}`.trim()}
      style={{ width: size, height: size }}
    >
      <svg viewBox="0 0 192 192" width={size} height={size} aria-hidden="true">
        <defs>
          <radialGradient id="cp-chrono-sapphire" cx="50%" cy="32%" r="72%">
            <stop offset="0%" stopColor="#1E2136" />
            <stop offset="100%" stopColor="#0E101C" />
          </radialGradient>
        </defs>
        <circle cx="96" cy="96" r="93" className="cp-chrono-bezel" />
        <circle cx="96" cy="96" r="90" fill="url(#cp-chrono-sapphire)" />
        {ticks.map((t) => (
          <line
            key={t.idx}
            x1={t.x1}
            y1={t.y1}
            x2={t.x2}
            y2={t.y2}
            className={`cp-chrono-tick ${t.major ? "is-major" : ""} ${t.active ? "is-active" : ""}`.trim()}
          />
        ))}
        <circle cx="96" cy="96" r={radius} className="cp-chrono-arc-track" />
        <circle
          cx="96"
          cy="96"
          r={radius}
          className="cp-chrono-arc-progress"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          transform="rotate(-90 96 96)"
        />
      </svg>
      <div className="cp-chrono-center">
        <span className="cp-chrono-label">{label}</span>
        <strong className="cp-chrono-time cp-tabular">{formatted}</strong>
        <span className="cp-chrono-answered cp-tabular">
          {answeredCount} / {totalQuestions}
        </span>
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Run test to verify pass**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: PASS.

- [ ] **Step 5: Commit Task 6**

```powershell
git add web/src/interview/kit/ExamChronometer.tsx web/tests/interview-kit-v4.test.mjs
git commit -m "feat(web): add 60-tick sapphire ExamChronometer with centered readout and amber warning"
```

---

### Task 7: Honest Evidence Calibration Ring (`EvidenceGauge.tsx`) & Unified `HonestRadar.tsx`

**Files:**
- Create: `web/src/interview/kit/EvidenceGauge.tsx`
- Create: `web/src/interview/kit/HonestRadar.tsx`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Write failing tests enforcing `UNKNOWN ≠ 0` on both `EvidenceGauge` and `HonestRadar`**

Append to `web/tests/interview-kit-v4.test.mjs`:
```javascript
import { EvidenceGauge } from "../src/interview/kit/EvidenceGauge.tsx";
import { HonestRadar } from "../src/interview/kit/HonestRadar.tsx";

test("EvidenceGauge renders exact domain segments and never counts UNKNOWN as measured", () => {
  const domains = [
    { key: "rag", name: "RAG", status: "PASS", current: 4.2, target: 4 },
    { key: "agent", name: "Agent", status: "PARTIAL", current: 3.1, target: 4 },
    { key: "eval", name: "评测", status: "GAP", current: 2.0, target: 4 },
    { key: "mlops", name: "部署", status: "UNKNOWN", current: null, target: 4 },
  ];
  const tree = create(React.createElement(EvidenceGauge, { domains }));
  const paths = tree.root.findAllByType("path");
  assert.equal(paths.length, 4);
  const unknownPath = paths.find((p) => p.props["data-status"] === "UNKNOWN");
  assert.ok(unknownPath, "UNKNOWN arc must be explicitly tagged");
  assert.match(JSON.stringify(tree.toJSON()), /3 \/ 4/);
  tree.unmount();
});

test("HonestRadar preserves measured polygon/points when some domains are null (UNKNOWN) and supports domain selection", () => {
  let clicked = null;
  const domains = [
    { key: "rag", name: "RAG 检索", current: 4.0, target: 4.0, status: "PASS" },
    { key: "agent", name: "Agent 编排", current: 3.0, target: 4.0, status: "PARTIAL" },
    { key: "eval", name: "评估观测", current: 2.5, target: 4.0, status: "GAP" },
    { key: "serve", name: "推理部署", current: null, target: 4.0, status: "UNKNOWN" },
  ];
  const tree = create(
    React.createElement(HonestRadar, {
      domains,
      onSelectDomain: (d) => { clicked = d.key; },
    }),
  );
  // Measured subset (>=3 domains) must still render observed polygon instead of disappearing
  const measuredPoly = tree.root.findAllByProps({ "data-testid": "cp-radar-observed" });
  assert.equal(measuredPoly.length, 1);
  // Unknown domain must render dashed axis + hollow marker
  const unknownAxis = tree.root.findAllByProps({ "data-unknown": "true" });
  assert.ok(unknownAxis.length >= 1);

  const btn = tree.root.findAllByProps({ "data-domain-key": "eval" })[0];
  act(() => btn.props.onClick());
  assert.equal(clicked, "eval");
  tree.unmount();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: FAIL with missing `EvidenceGauge.tsx`.

- [ ] **Step 3: Implement `EvidenceGauge.tsx` and `HonestRadar.tsx`**

Create `web/src/interview/kit/EvidenceGauge.tsx`:
```tsx
export type EvidenceStatus = "PASS" | "PARTIAL" | "GAP" | "UNKNOWN";

export interface EvidenceDomainItem {
  key: string;
  name: string;
  current: number | null;
  target: number;
  status?: string;
}

function resolveStatus(item: EvidenceDomainItem): EvidenceStatus {
  if (item.current === null || item.status === "UNKNOWN") return "UNKNOWN";
  const normalized = (item.status ?? "").toUpperCase();
  if (normalized === "PASS" || normalized === "MET" || normalized === "STRONG") return "PASS";
  if (normalized === "PARTIAL" || normalized === "NEAR") return "PARTIAL";
  if (normalized === "GAP" || normalized === "WEAK" || normalized === "MISSING") return "GAP";
  if (item.target <= 0) return "PASS";
  const ratio = item.current / item.target;
  if (ratio >= 0.95) return "PASS";
  if (ratio >= 0.7) return "PARTIAL";
  return "GAP";
}

function arcPath(cx: number, cy: number, r: number, startDeg: number, endDeg: number): string {
  const sRad = ((startDeg - 90) * Math.PI) / 180;
  const eRad = ((endDeg - 90) * Math.PI) / 180;
  const x1 = cx + r * Math.cos(sRad);
  const y1 = cy + r * Math.sin(sRad);
  const x2 = cx + r * Math.cos(eRad);
  const y2 = cy + r * Math.sin(eRad);
  const large = endDeg - startDeg > 180 ? 1 : 0;
  return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${r} ${r} 0 ${large} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

export function EvidenceGauge({
  domains,
  size = 156,
  subtitle = "已实证能力域",
}: {
  domains: ReadonlyArray<EvidenceDomainItem>;
  size?: number;
  subtitle?: string;
}) {
  const count = domains.length;
  const statuses = domains.map((d) => ({ domain: d, status: resolveStatus(d) }));
  const measured = statuses.filter((s) => s.status !== "UNKNOWN").length;
  const gapDeg = count > 1 ? 10 : 0;
  const spanDeg = count > 0 ? 360 / count - gapDeg : 0;

  return (
    <div
      className="cp-evidence-gauge"
      style={{ width: size, height: size }}
      role="img"
      aria-label={`${subtitle} ${measured} / ${count}`}
    >
      <svg viewBox="0 0 168 168" width={size} height={size} aria-hidden="true">
        <circle cx="84" cy="84" r="64" className="cp-gauge-inner-ring" />
        {count === 0 ? (
          <circle cx="84" cy="84" r="70" className="cp-gauge-arc cp-gauge-arc--UNKNOWN" />
        ) : (
          statuses.map(({ domain, status }, index) => {
            const start = index * (360 / count) + gapDeg / 2;
            const end = start + Math.max(4, spanDeg);
            return (
              <path
                key={domain.key}
                data-status={status}
                d={arcPath(84, 84, 70, start, end)}
                className={`cp-gauge-arc cp-gauge-arc--${status}`}
              >
                <title>
                  {domain.name}: {status === "UNKNOWN" ? "UNKNOWN" : `${domain.current}/${domain.target}`}
                </title>
              </path>
            );
          })
        )}
      </svg>
      <div className="cp-gauge-center">
        <strong className="cp-gauge-ratio cp-tabular">
          {measured} / {count}
        </strong>
        <span className="cp-gauge-sub">{subtitle}</span>
      </div>
    </div>
  );
}
```

Create `web/src/interview/kit/HonestRadar.tsx`:
```tsx
import { useState } from "react";

export interface HonestRadarDomain {
  key: string;
  name: string;
  current: number | null;
  target: number;
  status?: string;
}

export function HonestRadar({
  domains,
  selectedKey,
  onSelectDomain,
  emptyLabel = "至少需要三个岗位能力域才能绘制雷达图。",
  unknownLabel = "未评估 (UNKNOWN)",
}: {
  domains: ReadonlyArray<HonestRadarDomain>;
  selectedKey?: string | null;
  onSelectDomain?: (domain: HonestRadarDomain) => void;
  emptyLabel?: string;
  unknownLabel?: string;
}) {
  const [hoveredKey, setHoveredKey] = useState<string | null>(null);
  const count = domains.length;
  if (count < 3) {
    return <p className="cp-radar-empty">{emptyLabel}</p>;
  }

  const ceiling = Math.max(
    5,
    ...domains.map((d) => Math.max(d.target, d.current ?? 0)),
  );
  const cx = 190;
  const cy = 128;
  const maxR = 84;

  const angleFor = (index: number) => (index / count) * 2 * Math.PI - Math.PI / 2;
  const pointFor = (index: number, fraction: number): [number, number] => [
    cx + Math.cos(angleFor(index)) * maxR * fraction,
    cy + Math.sin(angleFor(index)) * maxR * fraction,
  ];
  const polyPoints = (fn: (d: HonestRadarDomain) => number) =>
    domains.map((d, i) => pointFor(i, fn(d)).join(",")).join(" ");

  const measuredEntries = domains
    .map((domain, index) => ({
      domain,
      index,
      point: domain.current === null ? null : pointFor(index, domain.current / ceiling),
    }))
    .filter((entry): entry is { domain: HonestRadarDomain; index: number; point: [number, number] } =>
      entry.point !== null,
    );

  // Build contiguous measured segments so adjacent known domains connect honestly
  const measuredEdges: Array<[[number, number], [number, number], string]> = [];
  for (let i = 0; i < count; i++) {
    const next = (i + 1) % count;
    const a = domains[i];
    const b = domains[next];
    if (a.current !== null && b.current !== null) {
      measuredEdges.push([
        pointFor(i, a.current / ceiling),
        pointFor(next, b.current / ceiling),
        `${a.key}-${b.key}`,
      ]);
    }
  }

  const activeKey = selectedKey ?? hoveredKey;

  return (
    <div className="cp-radar-wrap">
      <svg
        className="cp-radar-svg"
        viewBox="0 0 380 256"
        role="img"
        aria-label="能力雷达图（实线为已评估维度，虚线空心点为未评估维度）"
      >
        {[0.25, 0.5, 0.75, 1].map((ring) => (
          <polygon key={ring} points={polyPoints(() => ring)} className="cp-radar-grid" />
        ))}

        {/* Target benchmark polygon */}
        <polygon points={polyPoints((d) => d.target / ceiling)} className="cp-radar-target" />

        {/* Observed measured polygon (>=3 measured dimensions) or honest partial edges */}
        {measuredEntries.length >= 3 && (
          <polygon
            data-testid="cp-radar-observed"
            points={measuredEntries.map((e) => e.point.join(",")).join(" ")}
            className="cp-radar-observed"
          />
        )}
        {measuredEntries.length === 2 &&
          measuredEdges.map(([p1, p2, id]) => (
            <line
              key={id}
              data-testid="cp-radar-observed"
              x1={p1[0]}
              y1={p1[1]}
              x2={p2[0]}
              y2={p2[1]}
              className="cp-radar-observed-edge"
            />
          ))}

        {/* Spokes, points, and interactive labels */}
        {domains.map((domain, index) => {
          const isUnknown = domain.current === null;
          const [edgeX, edgeY] = pointFor(index, 1);
          const [lblX, lblY] = pointFor(index, 1.2);
          const cosine = Math.cos(angleFor(index));
          const isActive = activeKey === domain.key;
          const shortName = domain.name.length > 9 ? `${domain.name.slice(0, 8)}…` : domain.name;
          const [ptX, ptY] = isUnknown
            ? pointFor(index, 0.35)
            : pointFor(index, (domain.current ?? 0) / ceiling);

          return (
            <g
              key={domain.key}
              data-domain-key={domain.key}
              data-unknown={isUnknown ? "true" : "false"}
              className={`cp-radar-node ${isActive ? "is-active" : ""}`.trim()}
              onMouseEnter={() => setHoveredKey(domain.key)}
              onMouseLeave={() => setHoveredKey(null)}
              onClick={() => onSelectDomain?.(domain)}
            >
              <title>
                {domain.name} ·{" "}
                {isUnknown ? unknownLabel : `${domain.current} / ${domain.target}`}
              </title>
              <line
                x1={cx}
                y1={cy}
                x2={edgeX}
                y2={edgeY}
                className={isUnknown ? "cp-radar-axis-unknown" : "cp-radar-axis"}
              />
              {isUnknown ? (
                <circle cx={ptX} cy={ptY} r="4.5" className="cp-radar-dot-unknown" />
              ) : (
                <circle
                  cx={ptX}
                  cy={ptY}
                  r={isActive ? 5.5 : 4.2}
                  className="cp-radar-dot"
                />
              )}
              <text
                x={lblX}
                y={lblY}
                textAnchor={cosine > 0.18 ? "start" : cosine < -0.18 ? "end" : "middle"}
                dominantBaseline="middle"
                className={`cp-radar-label ${isUnknown ? "is-unknown" : ""}`.trim()}
              >
                {shortName}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
```

- [ ] **Step 4: Run test to verify pass**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: PASS.

- [ ] **Step 5: Commit Task 7**

```powershell
git add web/src/interview/kit/EvidenceGauge.tsx web/src/interview/kit/HonestRadar.tsx web/tests/interview-kit-v4.test.mjs
git commit -m "feat(web): add honest EvidenceGauge and unified HonestRadar preserving partial UNKNOWN domains"
```

---

### Task 8: Motion Feedback, Non-Blocking `<dialog>` Confirm & Top-Level `ErrorBoundary`

**Files:**
- Create: `web/src/interview/kit/MotionFeedback.tsx`
- Create: `web/src/interview/kit/kit.css`
- Create: `web/src/interview/kit/index.ts`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Write failing tests for `AIThinkingOrb`, `LiveWaveform`, `SkeletonCard`, `ConfirmDialog`, and `ErrorBoundary`**

Append to `web/tests/interview-kit-v4.test.mjs`:
```javascript
import {
  AIThinkingOrb,
  ConfirmDialog,
  ErrorBoundary,
  LiveWaveform,
  SkeletonCard,
} from "../src/interview/kit/index.ts";

test("AIThinkingOrb, LiveWaveform, and SkeletonCard render expected states", () => {
  const orb = create(React.createElement(AIThinkingOrb, { label: "正在检索仓库证据" }));
  assert.match(JSON.stringify(orb.toJSON()), /正在检索仓库证据/);
  orb.unmount();

  const wave = create(React.createElement(LiveWaveform, { playing: true, bars: 24 }));
  const barNodes = wave.root.findAllByProps({ "data-wave-bar": "true" });
  assert.equal(barNodes.length, 24);
  wave.unmount();

  const skel = create(React.createElement(SkeletonCard, { lines: 3 }));
  assert.equal(skel.root.findAllByProps({ "data-skeleton-line": "true" }).length, 3);
  skel.unmount();
});

test("ConfirmDialog replaces window.confirm with accessible non-blocking confirmation", () => {
  let confirmed = 0;
  let cancelled = 0;
  const tree = create(
    React.createElement(ConfirmDialog, {
      open: true,
      title: "删除这条记忆候选？",
      description: "删除后将无法恢复，可重新从对话提取。",
      confirmLabel: "确认删除",
      cancelLabel: "取消",
      danger: true,
      onConfirm: () => { confirmed += 1; },
      onCancel: () => { cancelled += 1; },
    }),
  );
  const dialog = tree.root.findByProps({ role: "dialog" });
  assert.ok(dialog);
  const buttons = tree.root.findAllByType("button");
  act(() => buttons.find((b) => JSON.stringify(b.children).includes("确认删除")).props.onClick());
  act(() => buttons.find((b) => JSON.stringify(b.children).includes("取消")).props.onClick());
  assert.equal(confirmed, 1);
  assert.equal(cancelled, 1);
  tree.unmount();
});

test("ErrorBoundary catches child render crash and recovers when reset button is clicked", () => {
  const origError = console.error;
  console.error = () => {};
  let shouldThrow = true;
  function Flaky() {
    if (shouldThrow) throw new Error("boom");
    return React.createElement("p", null, "recovered-ok");
  }
  const tree = create(
    React.createElement(ErrorBoundary, { resetLabel: "重新加载视图" }, React.createElement(Flaky)),
  );
  try {
    assert.match(JSON.stringify(tree.toJSON()), /boom/);
    shouldThrow = false;
    const resetBtn = tree.root.findByType("button");
    act(() => resetBtn.props.onClick());
    assert.match(JSON.stringify(tree.toJSON()), /recovered-ok/);
  } finally {
    console.error = origError;
    tree.unmount();
  }
});
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: FAIL with missing `MotionFeedback.tsx` / `index.ts`.

- [ ] **Step 3: Implement `MotionFeedback.tsx`, `kit.css`, and `index.ts`**

Create `web/src/interview/kit/MotionFeedback.tsx`:
```tsx
import { Component, type ErrorInfo, type ReactNode } from "react";
import { Icon } from "./Icon";
import { TactileButton } from "./TactileControls";

export function AIThinkingOrb({
  label,
  size = 20,
}: {
  label?: string;
  size?: number;
}) {
  return (
    <span className="cp-ai-orb-wrap" role="status" aria-live="polite">
      <span
        className="cp-ai-orb"
        style={{ width: size, height: size }}
        aria-hidden="true"
      />
      {label && <span className="cp-ai-orb-label">{label}</span>}
    </span>
  );
}

const WAVE_PROFILE = [
  0.32, 0.55, 0.78, 0.48, 0.92, 0.64, 0.42, 0.84,
  0.96, 0.58, 0.36, 0.74, 0.88, 0.52, 0.44, 0.82,
  0.66, 0.94, 0.50, 0.38, 0.72, 0.60, 0.46, 0.30,
];

export function LiveWaveform({
  playing,
  bars = 24,
  ariaLabel = "播客实时音频波形",
}: {
  playing: boolean;
  bars?: number;
  ariaLabel?: string;
}) {
  return (
    <div
      className={`cp-waveform ${playing ? "is-playing" : ""}`.trim()}
      role="img"
      aria-label={ariaLabel}
    >
      {Array.from({ length: bars }, (_, idx) => {
        const heightPct = Math.round(WAVE_PROFILE[idx % WAVE_PROFILE.length] * 100);
        return (
          <span
            key={idx}
            data-wave-bar="true"
            className="cp-waveform-bar"
            style={{
              height: `${heightPct}%`,
              animationDelay: `${(idx % 8) * 75}ms`,
            }}
          />
        );
      })}
    </div>
  );
}

export function SkeletonCard({ lines = 3 }: { lines?: number }) {
  return (
    <div className="cp-skeleton-card" aria-busy="true" aria-label="Loading">
      <div className="cp-skeleton-title" />
      {Array.from({ length: lines }, (_, idx) => (
        <div
          key={idx}
          data-skeleton-line="true"
          className="cp-skeleton-line"
          style={{ width: idx === lines - 1 ? "64%" : "100%" }}
        />
      ))}
    </div>
  );
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "确认",
  cancelLabel = "取消",
  danger = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!open) return null;
  return (
    <div className="cp-dialog-backdrop" onClick={onCancel}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="cp-confirm-title"
        className="cp-dialog-panel"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cp-dialog-header">
          <h3 id="cp-confirm-title">{title}</h3>
          <button type="button" className="cp-dialog-close" onClick={onCancel} aria-label={cancelLabel}>
            <Icon name="close" size={16} />
          </button>
        </div>
        {description && <p className="cp-dialog-desc">{description}</p>}
        <div className="cp-dialog-actions">
          <TactileButton variant="ghost" onClick={onCancel}>
            {cancelLabel}
          </TactileButton>
          <TactileButton variant={danger ? "danger" : "primary"} onClick={onConfirm}>
            {confirmLabel}
          </TactileButton>
        </div>
      </div>
    </div>
  );
}

interface ErrorBoundaryProps {
  children: ReactNode;
  title?: string;
  resetLabel?: string;
  onReset?: () => void;
}

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Error details are captured in state and displayed cleanly to the user.
  }

  reset = () => {
    this.setState({ error: null });
    this.props.onReset?.();
  };

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <section className="cp-error-boundary" role="alert">
        <div className="cp-error-boundary-card">
          <Icon name="alert" size={22} className="cp-error-boundary-icon" />
          <h2>{this.props.title ?? "当前视图遇到意外错误"}</h2>
          <p className="cp-error-boundary-detail">{this.state.error.message}</p>
          <TactileButton variant="primary" onClick={this.reset}>
            {this.props.resetLabel ?? "重新加载视图"}
          </TactileButton>
        </div>
      </section>
    );
  }
}
```

Create `web/src/interview/kit/kit.css`:
```css
/* CareerPilot v4.6 · Tactile Instrument & Motion Kit Styles */

/* === Tactile Buttons & Mechanical Keycaps === */
.cp-keycap {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 22px;
  padding: 0 6px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  color: var(--cp-text-secondary);
  background: var(--cp-bg-elevated);
  border: 1px solid var(--cp-border-default);
  box-shadow: var(--cp-shadow-keycap);
}

.cp-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border-radius: var(--cp-radius-sm);
  font-family: var(--cp-font-sans);
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
  transition: transform var(--cp-dur-fast) var(--cp-spring),
    background-color var(--cp-dur-fast) var(--cp-ease-out),
    box-shadow var(--cp-dur-fast) var(--cp-ease-out),
    border-color var(--cp-dur-fast) var(--cp-ease-out);
}

.cp-btn--md { min-height: 36px; padding: 0 14px; font-size: 13px; }
.cp-btn--sm { min-height: 30px; padding: 0 11px; font-size: 12px; }
.cp-btn:active:not(:disabled) { transform: translateY(1px) scale(0.985); }
.cp-btn:disabled { opacity: 0.48; cursor: not-allowed; }
.cp-btn-icon { display: inline-flex; align-items: center; }

.cp-btn--primary {
  background: var(--cp-accent-gradient);
  color: var(--cp-text-on-accent);
  box-shadow: var(--cp-shadow-primary-btn);
}
.cp-btn--primary:hover:not(:disabled) { filter: brightness(1.05); }
.cp-btn--primary .cp-btn-keycap {
  background: rgba(255, 255, 255, 0.16);
  color: #FFFFFF;
  border-color: rgba(255, 255, 255, 0.24);
  box-shadow: none;
}

.cp-btn--secondary {
  background: var(--cp-bg-surface);
  color: var(--cp-text-primary);
  border-color: var(--cp-border-default);
  box-shadow: var(--cp-shadow-sm), var(--cp-rim-highlight);
}
.cp-btn--secondary:hover:not(:disabled) { background: var(--cp-bg-elevated); border-color: var(--cp-border-strong); }

.cp-btn--ghost {
  background: transparent;
  color: var(--cp-text-secondary);
}
.cp-btn--ghost:hover:not(:disabled) { background: var(--cp-bg-hover); color: var(--cp-text-primary); }

.cp-btn--danger {
  background: var(--cp-status-gap-fg);
  color: #FFFFFF;
  box-shadow: 0 2px 8px -2px rgba(200, 50, 50, 0.4);
}
.cp-btn--danger:hover:not(:disabled) { filter: brightness(1.06); }

/* === Hardware Toggle === */
.cp-hw-toggle {
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}
.cp-hw-toggle-track {
  position: relative;
  display: inline-flex;
  align-items: center;
  width: 46px;
  height: 26px;
  border-radius: var(--cp-radius-full);
  background: var(--cp-bg-well);
  border: 1px solid var(--cp-border-default);
  box-shadow: var(--cp-shadow-well);
  transition: background-color var(--cp-dur-base) var(--cp-spring), border-color var(--cp-dur-base);
}
.cp-hw-toggle.is-on .cp-hw-toggle-track {
  background: var(--cp-accent-solid);
  border-color: var(--cp-accent-solid);
}
.cp-hw-toggle-led {
  position: absolute;
  left: 8px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--cp-text-muted);
  opacity: 0.4;
  transition: opacity var(--cp-dur-fast), background-color var(--cp-dur-fast);
}
.cp-hw-toggle.is-on .cp-hw-toggle-led {
  background: #A7F3D0;
  opacity: 0.95;
}
.cp-hw-toggle-thumb {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  margin-left: 2px;
  background: #FFFFFF;
  box-shadow: 0 2px 5px rgba(0, 0, 0, 0.24), inset 0 1px 0 rgba(255, 255, 255, 0.9);
  transform: translateX(0);
  transition: transform var(--cp-dur-base) var(--cp-spring);
}
.cp-hw-toggle.is-on .cp-hw-toggle-thumb {
  transform: translateX(20px);
}

/* === Liquid Segmented Control === */
.cp-segmented {
  position: relative;
  display: grid;
  align-items: center;
  padding: 4px;
  border-radius: 12px;
  background: var(--cp-bg-well);
  border: 1px solid var(--cp-border-subtle);
  box-shadow: var(--cp-shadow-well);
}
.cp-segmented-thumb {
  position: absolute;
  top: 4px;
  left: 4px;
  bottom: 4px;
  border-radius: 9px;
  background: var(--cp-bg-elevated);
  border: 1px solid var(--cp-border-subtle);
  box-shadow: var(--cp-shadow-sm), var(--cp-rim-highlight);
  transition: transform var(--cp-dur-base) var(--cp-spring);
  pointer-events: none;
}
.cp-segmented-item {
  position: relative;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 0;
  background: transparent;
  color: var(--cp-text-muted);
  font-family: var(--cp-font-sans);
  font-weight: 500;
  cursor: pointer;
  border-radius: 9px;
  transition: color var(--cp-dur-fast);
}
.cp-segmented--md .cp-segmented-item { height: 30px; padding: 0 12px; font-size: 12.5px; }
.cp-segmented--sm .cp-segmented-item { height: 26px; padding: 0 9px; font-size: 11.5px; }
.cp-segmented-item.is-active { color: var(--cp-text-primary); font-weight: 600; }
.cp-segmented-badge {
  font-size: 10.5px;
  padding: 1px 5px;
  border-radius: 999px;
  background: var(--cp-accent-tint);
  color: var(--cp-accent-text);
}

/* === Machined Rotary Knob === */
.cp-knob {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 14px;
  border-radius: var(--cp-radius-lg);
  background: var(--cp-bg-surface);
  border: 1px solid var(--cp-border-subtle);
  box-shadow: var(--cp-shadow-ceramic);
}
.cp-knob-header {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.cp-knob-title { font-size: 12px; color: var(--cp-text-muted); font-weight: 500; }
.cp-knob-value { font-size: 12px; color: var(--cp-accent-text); font-weight: 700; }
.cp-knob-dial {
  cursor: ns-resize;
  touch-action: none;
  border-radius: 50%;
  outline: none;
}
.cp-knob-dial:focus-visible { box-shadow: 0 0 0 3px var(--cp-accent-border); }
.cp-knob-arc-track { fill: none; stroke: var(--cp-border-default); stroke-width: 3.5; stroke-linecap: round; }
.cp-knob-arc-active { fill: none; stroke: var(--cp-accent-solid); stroke-width: 3.5; stroke-linecap: round; transition: d var(--cp-dur-base) var(--cp-spring); }
.cp-knob--teal .cp-knob-arc-active { stroke: var(--cp-source-repo-fg); }
.cp-knob--amber .cp-knob-arc-active { stroke: var(--cp-status-partial-fg); }
.cp-knob-tick { stroke: var(--cp-border-strong); stroke-width: 1.2; stroke-linecap: round; }
.cp-knob-tick.is-major { stroke-width: 1.8; }
.cp-knob-tick.is-active { stroke: var(--cp-accent-solid); }
.cp-knob-cap-shadow { fill: rgba(0, 0, 0, 0.14); }
.cp-knob-cap { fill: var(--cp-bg-elevated); }
.cp-knob-cap-rim { fill: none; stroke: var(--cp-border-default); stroke-width: 1.2; }
.cp-knob-pointer { fill: var(--cp-accent-solid); }
.cp-knob-detents {
  width: 100%;
  display: flex;
  justify-content: center;
  gap: 4px;
}
.cp-knob-detent-btn {
  border: 0;
  padding: 4px 8px;
  border-radius: 8px;
  font-size: 11px;
  font-weight: 500;
  color: var(--cp-text-muted);
  background: transparent;
  cursor: pointer;
}
.cp-knob-detent-btn.is-active {
  background: var(--cp-accent-tint);
  color: var(--cp-accent-text);
  font-weight: 700;
}

/* === Sapphire 60-Tick Exam Chronometer === */
.cp-chrono {
  position: relative;
  display: inline-grid;
  place-items: center;
}
.cp-chrono-bezel { fill: #262940; stroke: rgba(255, 255, 255, 0.12); stroke-width: 1.5; }
.cp-chrono-tick { stroke: rgba(255, 255, 255, 0.16); stroke-width: 1.2; stroke-linecap: round; }
.cp-chrono-tick.is-major { stroke-width: 1.8; stroke: rgba(255, 255, 255, 0.28); }
.cp-chrono-tick.is-active { stroke: #8B87F5; }
.cp-chrono.is-warning .cp-chrono-tick.is-active { stroke: #FBBF24; }
.cp-chrono-arc-track { fill: none; stroke: rgba(255, 255, 255, 0.08); stroke-width: 5; }
.cp-chrono-arc-progress {
  fill: none;
  stroke: #7C78F4;
  stroke-width: 5;
  stroke-linecap: round;
  transition: stroke-dashoffset var(--cp-dur-slow) var(--cp-spring), stroke var(--cp-dur-base);
}
.cp-chrono.is-warning .cp-chrono-arc-progress { stroke: #FBBF24; }
.cp-chrono-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  text-align: center;
  pointer-events: none;
}
.cp-chrono-label { font-size: 9.5px; letter-spacing: 0.12em; color: rgba(244, 244, 247, 0.58); font-weight: 600; }
.cp-chrono-time { font-size: 28px; line-height: 1.1; color: #F4F4F7; font-weight: 700; }
.cp-chrono.is-warning .cp-chrono-time { color: #FDE68A; }
.cp-chrono-answered { font-size: 11px; color: rgba(244, 244, 247, 0.72); }

/* === Honest Evidence Gauge === */
.cp-evidence-gauge { position: relative; display: inline-grid; place-items: center; }
.cp-gauge-inner-ring { fill: none; stroke: var(--cp-border-subtle); stroke-width: 1; }
.cp-gauge-arc { fill: none; stroke-width: 10; stroke-linecap: round; }
.cp-gauge-arc--PASS { stroke: var(--cp-status-pass-fg); }
.cp-gauge-arc--PARTIAL { stroke: var(--cp-status-partial-fg); }
.cp-gauge-arc--GAP { stroke: var(--cp-status-gap-fg); }
.cp-gauge-arc--UNKNOWN { stroke: var(--cp-status-unknown-fg); stroke-dasharray: 4 5; opacity: 0.55; }
.cp-gauge-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  text-align: center;
}
.cp-gauge-ratio { font-size: 24px; color: var(--cp-text-primary); font-weight: 700; }
.cp-gauge-sub { font-size: 11px; color: var(--cp-text-muted); }

/* === Unified Honest Radar === */
.cp-radar-wrap { width: 100%; display: grid; place-items: center; }
.cp-radar-svg { width: 100%; max-width: 380px; height: auto; overflow: visible; }
.cp-radar-grid { fill: none; stroke: var(--cp-border-default); stroke-width: 1; }
.cp-radar-target { fill: var(--cp-accent-tint); fill-opacity: 0.42; stroke: var(--cp-accent-border); stroke-width: 1.25; stroke-dasharray: 4 3; }
.cp-radar-observed { fill: var(--cp-accent-solid); fill-opacity: 0.22; stroke: var(--cp-accent-solid); stroke-width: 2; }
.cp-radar-observed-edge { stroke: var(--cp-accent-solid); stroke-width: 2; }
.cp-radar-axis { stroke: var(--cp-border-default); stroke-width: 1; }
.cp-radar-axis-unknown { stroke: var(--cp-status-unknown-fg); stroke-width: 1.2; stroke-dasharray: 3 3; opacity: 0.65; }
.cp-radar-dot { fill: var(--cp-accent-solid); stroke: var(--cp-bg-elevated); stroke-width: 2; }
.cp-radar-dot-unknown { fill: var(--cp-bg-elevated); stroke: var(--cp-status-unknown-fg); stroke-width: 1.6; stroke-dasharray: 2 2; }
.cp-radar-node { cursor: pointer; }
.cp-radar-label { font-size: 11px; fill: var(--cp-text-secondary); font-weight: 500; }
.cp-radar-node.is-active .cp-radar-label { fill: var(--cp-accent-text); font-weight: 700; }
.cp-radar-label.is-unknown { fill: var(--cp-text-muted); }
.cp-radar-empty { margin: 0; font-size: 13px; color: var(--cp-text-muted); }

/* === AI Orb, Live Waveform, Skeleton, Dialog & ErrorBoundary === */
.cp-ai-orb-wrap { display: inline-flex; align-items: center; gap: 8px; }
.cp-ai-orb {
  border-radius: 50%;
  background: radial-gradient(circle at 32% 30%, #A5B4FC, #4B46C8 65%, #312E81);
  box-shadow: 0 0 12px rgba(99, 102, 241, 0.55);
  animation: cp-orb-breathe 2.2s ease-in-out infinite;
}
.cp-ai-orb-label { font-size: 12.5px; color: var(--cp-text-secondary); font-weight: 500; }

@keyframes cp-orb-breathe {
  0%, 100% { transform: scale(0.92); opacity: 0.85; }
  50% { transform: scale(1.08); opacity: 1; }
}

.cp-waveform {
  display: inline-flex;
  align-items: center;
  gap: 2.5px;
  height: 24px;
}
.cp-waveform-bar {
  width: 2.5px;
  border-radius: 999px;
  background: var(--cp-accent-solid);
  opacity: 0.5;
  transform-origin: center;
}
.cp-waveform.is-playing .cp-waveform-bar {
  opacity: 0.92;
  animation: cp-wave-pulse 0.9s ease-in-out infinite alternate;
}

@keyframes cp-wave-pulse {
  from { transform: scaleY(0.35); }
  to { transform: scaleY(1); }
}

.cp-skeleton-card {
  display: grid;
  gap: 10px;
  padding: 18px;
  border-radius: var(--cp-radius-lg);
  background: var(--cp-bg-surface);
  border: 1px solid var(--cp-border-subtle);
}
.cp-skeleton-title,
.cp-skeleton-line {
  height: 12px;
  border-radius: 6px;
  background: linear-gradient(90deg, var(--cp-bg-subtle) 25%, var(--cp-bg-hover) 50%, var(--cp-bg-subtle) 75%);
  background-size: 200% 100%;
  animation: cp-shimmer 1.5s linear infinite;
}
.cp-skeleton-title { height: 16px; width: 42%; }

@keyframes cp-shimmer {
  from { background-position: 200% 0; }
  to { background-position: -200% 0; }
}

.cp-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(10, 10, 16, 0.48);
  backdrop-filter: blur(8px);
}
.cp-dialog-panel {
  width: min(440px, 100%);
  padding: 20px;
  border-radius: var(--cp-radius-lg);
  background: var(--cp-bg-elevated);
  border: 1px solid var(--cp-border-default);
  box-shadow: var(--cp-shadow-popover);
  display: grid;
  gap: 14px;
}
.cp-dialog-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.cp-dialog-header h3 { margin: 0; font-size: 16px; font-weight: 700; color: var(--cp-text-primary); }
.cp-dialog-close {
  display: inline-grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--cp-text-muted);
  cursor: pointer;
}
.cp-dialog-close:hover { background: var(--cp-bg-hover); color: var(--cp-text-primary); }
.cp-dialog-desc { margin: 0; font-size: 13.5px; line-height: 1.6; color: var(--cp-text-secondary); }
.cp-dialog-actions { display: flex; justify-content: flex-end; gap: 8px; }

.cp-error-boundary {
  min-height: 50vh;
  display: grid;
  place-items: center;
  padding: 24px;
}
.cp-error-boundary-card {
  width: min(460px, 100%);
  padding: 24px;
  border-radius: var(--cp-radius-lg);
  background: var(--cp-bg-surface);
  border: 1px solid var(--cp-border-default);
  box-shadow: var(--cp-shadow-ceramic);
  display: grid;
  justify-items: start;
  gap: 12px;
}
.cp-error-boundary-icon { color: var(--cp-status-gap-fg); }
.cp-error-boundary-card h2 { margin: 0; font-size: 17px; color: var(--cp-text-primary); }
.cp-error-boundary-detail {
  margin: 0;
  font-family: var(--cp-font-mono);
  font-size: 12px;
  color: var(--cp-text-secondary);
  word-break: break-word;
}
```

Create `web/src/interview/kit/index.ts`:
```ts
export { BrandEmblem } from "./BrandEmblem";
export { Icon, type IconName } from "./Icon";
export {
  HardwareToggle,
  Keycap,
  LiquidSegmented,
  TactileButton,
  type SegmentedOption,
  type TactileButtonProps,
  type TactileButtonVariant,
} from "./TactileControls";
export { RotaryKnob, detentAngleForIndex, type KnobDetent } from "./RotaryKnob";
export { ExamChronometer, formatChronometerTime } from "./ExamChronometer";
export { EvidenceGauge, type EvidenceDomainItem, type EvidenceStatus } from "./EvidenceGauge";
export { HonestRadar, type HonestRadarDomain } from "./HonestRadar";
export {
  AIThinkingOrb,
  ConfirmDialog,
  ErrorBoundary,
  LiveWaveform,
  SkeletonCard,
} from "./MotionFeedback";
```

- [ ] **Step 4: Run test to verify pass**

Run:
```powershell
node --import ./tests/register.mjs --test tests/interview-kit-v4.test.mjs
```
Expected: PASS (all 8 test cases pass).

- [ ] **Step 5: Commit Task 8**

```powershell
git add web/src/interview/kit/MotionFeedback.tsx web/src/interview/kit/kit.css web/src/interview/kit/index.ts web/tests/interview-kit-v4.test.mjs
git commit -m "feat(web): add MotionFeedback, ConfirmDialog, ErrorBoundary, kit.css and barrel exports"
```

---

### Task 9: Wire v4.6 Foundation & `ErrorBoundary` into `InterviewWorkspace.tsx` + Full W1 Verification

**Files:**
- Modify: `web/src/interview/InterviewWorkspace.tsx:1-67`
- Test: `web/tests/interview-kit-v4.test.mjs`

- [ ] **Step 1: Update `web/src/interview/InterviewWorkspace.tsx` to load `tokens-v4.css`, `kit/kit.css`, and wrap `<Routes>` in `<ErrorBoundary>`**

Edit `web/src/interview/InterviewWorkspace.tsx`:
```tsx
import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { WorkspaceSwitcher } from "../components/Overlays";
import { getWorkspace } from "../api/client";
import { useLocale } from "../i18n";
import ChatWorkspace from "./chat/ChatWorkspace";
import ExamWorkspace, { ExamConfiguration } from "./exam/ExamWorkspace";
import InterviewSettings from "./InterviewSettings";
import InterviewShell from "./InterviewShell";
import { InterviewAppearance } from "./appearance";
import { ErrorBoundary, SkeletonCard } from "./kit";
import { interviewLocation } from "./legacyLocation";
import "./interview.css";
import "./styles/tokens-v4.css";
import "./kit/kit.css";

const Library = lazy(() => import("./library/Library"));
const Competency = lazy(() => import("./library/Competency"));

function RedirectToInterview() {
  const location = useLocation();
  const target = interviewLocation(location);
  const current = location.pathname + location.search + location.hash;
  return <Navigate replace to={target === current ? "/chat" : target} />;
}

export default function InterviewWorkspace() {
  const english = useLocale() === "en";
  return (
    <InterviewAppearance key={getWorkspace()}>
      <ErrorBoundary
        title={english ? "Something went wrong in this view" : "当前视图遇到意外错误"}
        resetLabel={english ? "Reload view" : "重新加载视图"}
      >
        <Suspense
          fallback={
            <div role="status" style={{ padding: 24, maxWidth: 640, margin: "0 auto" }}>
              <SkeletonCard lines={3} />
            </div>
          }
        >
          <Routes>
            <Route element={<InterviewShell />}>
              <Route
                path="/chat/:sessionId?"
                element={
                  <ChatWorkspace renderExamConfig={(options) => <ExamConfiguration {...options} />} />
                }
              />
              <Route path="/chat/exam" element={<ExamWorkspace />} />
              <Route path="/library/:section?" element={<Library />} />
              <Route path="/competency" element={<Competency />} />
              <Route path="/settings" element={<InterviewSettings />} />
              <Route path="/settings/account" element={<InterviewSettings />} />
            </Route>
            <Route
              path="/chat/exam/:attemptId"
              element={
                <div className="ia-focus">
                  <ExamWorkspace />
                </div>
              }
            />
            <Route
              path="/chat/exam/:attemptId/report"
              element={
                <div className="ia-focus">
                  <ExamWorkspace />
                </div>
              }
            />
            <Route path="*" element={<RedirectToInterview />} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
      <WorkspaceSwitcher />
    </InterviewAppearance>
  );
}
```

- [ ] **Step 2: Run full frontend verification gate (typecheck + lint + test + build + knip)**

Run (in worktree `web/`):
```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd test
npm.cmd run build
npm.cmd run knip
```
Expected: ALL 5 commands exit 0 with zero TypeScript errors, zero ESLint errors, zero test failures, clean Vite production bundle, and zero unused files/exports in Knip.

- [ ] **Step 3: Commit Task 9**

```powershell
git add web/src/interview/InterviewWorkspace.tsx
git commit -m "feat(web): wire v4.6 optical tokens, kit styles, skeleton fallback and ErrorBoundary into InterviewWorkspace"
```

---

## Plan Self-Review

1. **Spec Coverage (W1 Section 2 & 4)**:
   - Ceramic Light (`#F6F5F0`, daylight `#F3F1EB` code stone) & Smoked Obsidian Dark (`#101016`, `rgba(255,255,255,0.05)` quiet borders) + `prefers-reduced-motion` → Task 2.
   - Zero external font CDN & unified `lucide-react` 1.5px stroke + Squircle emblem → Tasks 1 & 3.
   - All 12 tactile/honest instruments (`TactileButton`, `Keycap`, `HardwareToggle`, `LiquidSegmented`, `RotaryKnob`, `ExamChronometer`, `EvidenceGauge`, `HonestRadar`, `AIThinkingOrb`, `LiveWaveform`, `SkeletonCard`, `ConfirmDialog`, `ErrorBoundary`) → Tasks 4–8.
   - Top-level `ErrorBoundary` + `SkeletonCard` Suspense fallback wired into `InterviewWorkspace` → Task 9.
2. **Placeholder Scan**: Zero `TBD`/`TODO`, zero omitted code blocks, every test and file path explicit.
3. **Type & Import Consistency**: All exports in `web/src/interview/kit/index.ts` match exact component/type names defined in Tasks 3–8 (`BrandEmblem`, `Icon`, `TactileButton`, `Keycap`, `HardwareToggle`, `LiquidSegmented`, `RotaryKnob`, `detentAngleForIndex`, `ExamChronometer`, `formatChronometerTime`, `EvidenceGauge`, `HonestRadar`, `AIThinkingOrb`, `LiveWaveform`, `SkeletonCard`, `ConfirmDialog`, `ErrorBoundary`).
