# CareerPilot v4.6 · Wave 2（外壳重构 + 极净聊天 80% 主战场）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task with TDD and two-stage review (spec compliance → code quality).

**Goal:** Refactor `InterviewWorkspace` shell and chat into the v4.6 Apple Liquid Glass × Precision Instrument architecture: collapsible glass left rail (`232px` ↔ `64px`), `⌘K` global command palette, Mobile `<=768px` `312px` drawer & bottom-sheet Inspector, clean 80% chat canvas with on-demand summon pills, dynamic right-side Context Inspector (restored Approve/Edit/Reject `MemoryPanel` without `Dreaming`, Reference, Trace, Pressure Pod), unified auto-resizing Composer with single-input 6-step Mock Interview, daylight/night synchronized `studyRich.css` code highlighting, `WorkspaceLogin` viewport-offset fix, and restored `InterviewSettings` LLM connectivity test + reset + diagnostics/OTel trace card.

**Architecture:** All edits live inside isolated worktree `D:\agent-interview\.agent-runs\careerpilot-v4\w2-shell-chat` on branch `feat/careerpilot-v4-w2-shell-chat` (branched from W1 `feat/careerpilot-v4-w1-kit` `eb8e1d3`). Styles strictly consume `--cp-*` tokens scoped to `.interview-app` (preserving `InterviewWorkspace.tsx` CSS import order `interview.css` → `tokens-v4.css` → `kit/kit.css` and zero `style={{}}` in `InterviewWorkspace.tsx`), and unify responsive rules to 3 breakpoints (`<=768px` Mobile, `<=1120px` Tablet, `>1120px` Desktop). All API contracts match existing backend `/api/v1/*` routes (`extra="forbid"` respected on `NewMessage`).

**Tech Stack:** React 18.3, TypeScript 5.6, React Router 6, W1 `web/src/interview/kit/*` (`BrandEmblem`, `Icon`, `RotaryKnob`, `LiquidSegmented`, `TactileButton`, `Keycap`, `HardwareToggle`, `AIThinkingOrb`, `ConfirmDialog`, `SkeletonCard`, `ErrorBoundary`), `rehype-highlight`, Node built-in test runner + `react-test-renderer`.

**Source Spec:** [docs/superpowers/specs/2026-11-30-careerpilot-v4-ui-ux-design.md](../specs/2026-11-30-careerpilot-v4-ui-ux-design.md) · **W1 Base:** `eb8e1d3`

---

## Wave 2 File Structure

| Action | Path | Responsibility |
| --- | --- | --- |
| Modify | `web/tests/interview-kit-v4.test.mjs` | Normalize `\r\n` to `\n` in `stripCssComments` for Windows CRLF checkout reliability |
| Modify | `web/src/components/WorkspaceLogin.tsx` | Add `WorkspaceSessionContext` / `useWorkspaceSession()` & `hideTopSignOut` prop so `InterviewWorkspace` avoids bare top button pushing `100dvh` shell |
| Modify | `web/src/App.tsx` | Pass `hideTopSignOut` to `<WorkspaceLogin>` |
| Modify | `web/src/components/studyRich.css` | Ceramic Light `#F3F1EB` daylight syntax highlight + Smoked Obsidian Dark `#0D0D12` night syntax highlight, scoped cleanly |
| Modify | `web/src/components/StudyMarkdown.tsx` | Import `./studyRich.css` so all Markdown surfaces share dual-theme code highlighting |
| Create | `web/src/interview/CommandPalette.tsx` | Global `⌘K`/`Ctrl+K` frosted-glass palette searching commands, recent chats (`/study/sessions`), bank questions (`/bank`), pending notes (`/bank/imports/pending`) |
| Modify | `web/src/interview/library/Questions.tsx` | Read initial `?q=` query param from URL so `⌘K` question links pre-filter cleanly |
| Modify | `web/src/interview/InterviewShell.tsx` | Collapsible desktop glass rail (`232px`/`64px` persisted), `⌘K` trigger + palette mount, Mobile `<=768px` `312px` slide-out drawer (New Chat, Recents, Nav, Demo badge, Workspace switcher, Sign Out), live pending memory badge, account sign-out |
| Modify | `web/src/interview/interview.css` | v4.6 optical `--cp-*` shell styling, rail collapse transitions, mobile drawer & backdrop, `⌘K` palette styles, unified 3-tier breakpoints (`<=768px`, `<=1120px`, `>1120px`) |
| Modify | `web/src/interview/InterviewSettings.tsx` | Restore `POST /settings/llm/test` (latency + model), `DELETE /settings/llm` reset via `ConfirmDialog`, source badge (`db`/`env`/`none`), Runtime Diagnostics & OTel Trace card (`/ops/health`, `/observatory/traces`), `LiquidSegmented` theme selector, Sign Out button, full `zh-CN`/`en` |
| Modify | `web/src/interview/chat/MemoryPanel.tsx` | Remove contradictory `Dreaming` placeholder; support `embedded` (Inspector) & dialog modes; restore full candidate Approve / Edit / Reject routing across `/memory/{id}/confirm`, `/memory-candidates/review`, `/learning/goals/{goalId}/memory-review`, `/memory/{id}/correct`, `DELETE /memory/{id}`; provenance badges; full `zh-CN`/`en` |
| Modify | `web/src/interview/InterviewBrief.tsx` | Single-line collapsible morning focus strip, 100% bilingual `zh-CN`/`en`, zero hardcoded Chinese |
| Modify | `web/src/interview/chat/model.ts` | Add `model`, `trace`, `MessageTrace`, `InterviewerPressure` (`gentle`/`realistic`/`stress`) types |
| Modify | `web/src/interview/chat/useConversation.ts` | Preserve streaming `stage`, `model`, `reasoning`, `durationMs` trace steps onto generating messages |
| Create | `web/src/interview/chat/ContextInspector.tsx` | Dynamic right-side split Inspector (`420–440px` desktop, Bottom Sheet on mobile `<=768px`) with `LiquidSegmented` tabs: `memory`, `reference`, `trace`, `pressure` (`RotaryKnob` + `HardwareToggle`) |
| Modify | `web/src/interview/chat/Composer.tsx` | Floating frosted-glass Composer: auto-resize `1..8` lines, `LiquidSegmented` quick mode switch, keyboard-navigable `/` slash menu (`↑↓/Enter/Esc`), lightweight summon pills (`压力`/`面试官出卷`/`播客`), unified Mock Interview Answer Mode with autosave hint + submit button |
| Modify | `web/src/interview/chat/MockInterviewGuide.tsx` | Sticky compact 6-stage glass progress bar; eliminate competing `<textarea>` in `answer` phase while retaining step prompt guidance & pressure badge |
| Modify | `web/src/interview/chat/ChatWorkspace.tsx` | Clean 80% default hub, on-demand summon popovers/Inspector integration, collapsible assistant execution trace bar + `AIThinkingOrb`, unified single-input `mockDraft` wired to `Composer`, split-canvas state |
| Modify | `web/src/interview/chat/chat.css` | v4.6 `--cp-*` ceramic/obsidian chat styling, split-canvas grid + mobile bottom-sheet Inspector, sticky 6-stage mock bar, summon pills & popover styling, unified 3-tier breakpoints (`<=768px`, `<=1120px`, `>1120px`), preserve `.study-code pre` |
| Create | `web/tests/interview-w2-shell-foundation.test.mjs` | TDD tests for `WorkspaceLogin` session context & `hideTopSignOut`, `studyRich.css` daylight/night syntax tokens, `StudyMarkdown` import |
| Create | `web/tests/interview-w2-shell.test.mjs` | TDD tests for collapsible rail + persistence, `⌘K` palette search/keyboard/focus restore, mobile `<=768px` drawer + workspace switch + sign out, 3-tier CSS breakpoints |
| Create | `web/tests/interview-w2-settings-memory.test.mjs` | TDD tests for `InterviewSettings` LLM test/reset/diagnostics & `MemoryPanel` Approve/Edit/Reject across all 3 backend endpoints + zero `Dreaming` + bilingual |
| Create | `web/tests/interview-w2-chat-inspector.test.mjs` | TDD tests for bilingual collapsible `InterviewBrief`, on-demand summon pills, `ContextInspector` tabs (`memory`/`reference`/`trace`/`pressure`), Composer auto-resize & `/` keyboard nav, single-input Mock Interview eliminating dual `<textarea>` |
| Modify | `web/tests/mock-interview.test.mjs` | Assert zero `<textarea>` in `MockInterviewGuide` across all phases (including `answer`) while preserving phase/prompt/i18n guards |

---

## Task 1: Baseline CRLF Fix, `WorkspaceLogin` Viewport Fix & Dual-Theme `studyRich.css`

**Files:**
- Modify: `web/tests/interview-kit-v4.test.mjs`
- Modify: `web/src/components/WorkspaceLogin.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/components/studyRich.css`
- Modify: `web/src/components/StudyMarkdown.tsx`
- Create: `web/tests/interview-w2-shell-foundation.test.mjs`

**Acceptance Criteria:**
1. `stripCssComments` in `web/tests/interview-kit-v4.test.mjs` normalizes `\r\n` → `\n` so `npm.cmd test` passes 319/319 on Windows CRLF worktrees.
2. `WorkspaceLogin` exports `useWorkspaceSession()` returning `{ canSignOut: boolean; signOut: () => void }` and accepts optional `hideTopSignOut?: boolean` (passed as `hideTopSignOut` by `App.tsx`). When `hideTopSignOut` is true and `ready` is true, NO bare `<button>` is rendered above `children`, fixing the `100dvh` vertical push. Calling `signOut()` executes `clearLocalSession()`, `invalidatePodcastDeviceSession()`, and sets `ready = false`. Default (`hideTopSignOut = false`) retains legacy behavior for any non-shell callers.
3. `StudyMarkdown.tsx` imports `./studyRich.css`.
4. `studyRich.css` defines Ceramic Light code block styling (`--cp-bg-code` fallback `#F3F1EB`, `--cp-text-code` fallback `#27272A`, daylight syntax colors for `.hljs-keyword`, `.hljs-string`, `.hljs-title`/`.hljs-number`/`.hljs-literal`, `.hljs-comment`, `.hljs-built_in`/`.hljs-type`, ceramic copy button) AND Smoked Obsidian Dark overrides under `.interview-app[data-interview-theme="dark"]` and `[data-theme="dark"]` (`--cp-bg-code` fallback `#0D0D12`, `--cp-text-code` fallback `#E4E4EE`, night syntax colors).
5. Verification: `npm.cmd run typecheck`, `npm.cmd test` (including `interview-w2-shell-foundation.test.mjs` & `interview-kit-v4.test.mjs`), commit.

---

## Task 2: Collapsible Frosted-Glass Shell, `⌘K` Command Palette, Mobile 390 Drawer & 3-Tier Breakpoints

**Files:**
- Create: `web/src/interview/CommandPalette.tsx`
- Modify: `web/src/interview/library/Questions.tsx`
- Modify: `web/src/interview/InterviewShell.tsx`
- Modify: `web/src/interview/interview.css`
- Create: `web/tests/interview-w2-shell.test.mjs`

**Acceptance Criteria:**
1. **Desktop collapsible glass rail (`.ia-rail`)**:
   - Expanded width `232px`: `BrandEmblem`, collapse toggle button (`aria-expanded`, `aria-label` bilingual), New Chat (`/chat?new=1`), 4 primary links (`/chat`, `/library`, `/competency`, `/settings`), recent chats (`GET /study/sessions?limit=6`), bottom workspace switcher + Sign Out button (when `useWorkspaceSession().canSignOut`).
   - Collapsed width `64px` (`data-rail-collapsed="true"` on `.ia-shell`): icon-only controls with tooltips/`aria-label`, hiding text labels & recent list cleanly to maximize chat width; persisted to `localStorage` under `workspaceStorageKey("cp-rail-collapsed")`.
2. **Global `⌘K` Command Palette (`CommandPalette.tsx`)**:
   - Mounted inside `InterviewShell`; triggered via `Cmd+K`/`Ctrl+K` or topbar trigger button rendering `<Keycap>⌘K</Keycap>`.
   - Frosted-glass modal (`role="dialog"`, `aria-modal="true"`), search input auto-focused, Escape restores previous focus, `ArrowUp`/`ArrowDown`/`Enter` selects across groups.
   - Live groups (debounced / AbortController-safe):
     - Quick Commands: New Chat (`/chat?new=1`), Start Mock Interview (`/chat?skill=mock`), Open Memory Review (fires `"interview-memory-open"` on `/chat` or navigates `/chat?memory=1`), LLM Connectivity Test (`/settings?testLlm=1`), Toggle Theme, Switch Language (`zh-CN` ↔ `en`).
     - Recent Chats (`GET /study/sessions?q=...&limit=6` → `/chat/:id`).
     - Bank Questions (`GET /bank?q=...&limit=6` → `/library/questions?q=...`; `Questions.tsx` initializes `query` from `?q=` via `useSearchParams`).
     - Pending Interview Notes (`GET /bank/imports/pending` filtered by query → `/library/notes?batch=:id`).
   - Full `zh-CN`/`en` copy; zero unhandled errors when endpoints fail.
3. **Mobile `<=768px` (`390px`) Slide-Out Drawer**:
   - Topbar left shows mobile menu trigger button (`aria-label` bilingual, `aria-expanded`) visible at `<=768px`.
   - Clicking opens a `312px` left glass drawer (`.ia-drawer`, backdrop `.ia-drawer-backdrop`, `Escape` / close button / route change closes) containing: Brand, New Chat, 4 nav links, Recent Chat History list, Demo badge (when `is_demo`), Personal/Demo Workspace Switcher button, and Sign Out button (when `canSignOut`).
   - Preserves `.ia-top-tools` containing `<LanguageSelector compact />` (required by `interview-language.test.mjs`), memory indicator with pending count dot/badge, theme toggle, and avatar trigger.
4. **Unified 3-tier breakpoints in `interview.css`**:
   - Only `max-width: 1120px` (Tablet) and `max-width: 768px` (Mobile) media queries (plus `prefers-reduced-motion`). No `780px` or `365px` legacy breakpoints.
5. Verification: `npm.cmd run typecheck`, `npm.cmd test` (including `interview-w2-shell.test.mjs`, `interview-language.test.mjs`, `interview-kit-v4.test.mjs`), commit.

---

## Task 3: Restore `InterviewSettings` (LLM Test, Reset, Diagnostics/Trace) & Restore `MemoryPanel` (Approve/Edit/Reject, No `Dreaming`)

**Files:**
- Modify: `web/src/interview/InterviewSettings.tsx`
- Modify: `web/src/interview/chat/MemoryPanel.tsx`
- Create: `web/tests/interview-w2-settings-memory.test.mjs`

**Acceptance Criteria:**
1. **`InterviewSettings.tsx`**:
   - Keeps `.ia-settings` wrapper, `<LanguageSelector />` (`<select>`), and `"Save model"` / `"保存模型"` button (required by `interview-language.test.mjs`).
   - Uses W1 `<LiquidSegmented>` for Light / Dark / System theme preference.
   - Model card (`ModelForm`):
     - Displays current config source badge (`DB override` / `Environment` / `Unconfigured` in `zh-CN`/`en`).
     - **LLM Connectivity Test** button calls `POST /settings/llm/test` with current form values (`provider`, `base_url`, `model`, `api_key`); renders clear pass badge with `latency_ms` + resolved `model` (`.cp-tabular`) or clear failure alert with `error`. Supports `?testLlm=1` highlight cue from `⌘K`.
     - **Reset to Environment Defaults** button (shown when `source === "db"`) opens W1 `<ConfirmDialog>` (zero `window.confirm`!), and on confirm calls `DELETE /settings/llm` and reloads config.
   - Account card includes Sign Out `<TactileButton>` when `useWorkspaceSession().canSignOut` is true.
   - **Runtime Diagnostics & OTel Trace Card** (reserving K3 landing slot): loads `GET /ops/health` and `GET /observatory/traces?limit=5` with Refresh button; displays Database / LLM / Worker health pills and recent trace rows (`short_code`, `kind`, `status`, `duration_ms`, `span_count`); degrades gracefully with non-blocking message if restricted/unavailable (e.g. demo workspace).
   - 100% bilingual `zh-CN` / `en`.
2. **`MemoryPanel.tsx`**:
   - **Zero `Dreaming` text or placeholder** anywhere in code or UI.
   - Supports `embedded?: boolean` (renders inside `ContextInspector` without nested `<dialog>`) and default `<dialog>` mode when rendered standalone.
   - Fetches `GET /memory` and `GET /memory-candidates` (best-effort merge for candidate `revision`, `freshness`, `change_reason`, `citations`) and supports `onPendingCountChange?: (count: number) => void`.
   - Renders 3 structured sections:
     1. **Pending Candidate Review** (`status === "CANDIDATE" || status === "PENDING_REVIEW"`): provenance semantic badge (`仓库观察` / `用户自述` / `独立评分` / `AI 草稿`), freshness tag, inline Edit textarea mode, and **Approve / Edit / Reject** actions:
        - `ProjectUnderstanding` / `ProjectIssue` → `POST /memory-candidates/review` with `{ items: [{ candidate_id: item.id, expected_revision: item.revision, action: "confirm" | "ignore", edited_content? }] }`
        - `LearningObservation` / `LearningPreference` (with `meta?.goal_id`) → `POST /learning/goals/${goalId}/memory-review` with same payload
        - Other `CANDIDATE` → Approve calls `POST /memory/{id}/confirm` (and if edited, chains `POST /memory/{id}/correct` with `{ content: edited }`); Reject calls `DELETE /memory/{id}`.
     2. **Confirmed Active Memories** (`status === "ACTIVE"`): provenance badge, inline Edit (`POST /memory/{id}/correct` with `{ content, expected_revision: item.revision }`), Dismiss (`DELETE /memory/{id}`).
     3. **Current Session Sources** (`sources` prop).
   - Dispatches `window.dispatchEvent(new Event("interview-context-changed"))` after any successful mutation so topbar memory counts refresh immediately.
   - 100% bilingual `zh-CN` / `en`.
3. Verification: `npm.cmd run typecheck`, `npm.cmd test` (including `interview-w2-settings-memory.test.mjs` & `interview-language.test.mjs`), commit.

---

## Task 4: Clean 80% Chat Hub, On-Demand Summon Pills, Dynamic Split Inspector, Unified Composer & Single-Input Mock Interview

**Files:**
- Modify: `web/src/interview/InterviewBrief.tsx`
- Modify: `web/src/interview/chat/model.ts`
- Modify: `web/src/interview/chat/useConversation.ts`
- Create: `web/src/interview/chat/ContextInspector.tsx`
- Modify: `web/src/interview/chat/Composer.tsx`
- Modify: `web/src/interview/chat/MockInterviewGuide.tsx`
- Modify: `web/src/interview/chat/ChatWorkspace.tsx`
- Modify: `web/src/interview/chat/chat.css`
- Modify: `web/tests/mock-interview.test.mjs`
- Create: `web/tests/interview-w2-chat-inspector.test.mjs`

**Acceptance Criteria:**
1. **Bilingual Single-Line Collapsible `InterviewBrief`**:
   - Collapsed by default to a sleek single-line focus strip (title + concise task/gap summary + expand button + dismiss-for-today button); expanding reveals action links (`查看备战计划` / `View prep plan`, `打开记忆审核` / `Open memory review`) and evidence details. Zero hardcoded Chinese.
2. **Trace Telemetry in `model.ts` & `useConversation.ts`**:
   - `Message` includes optional `model?: string | null` and `trace?: MessageTrace` (persisted backend `trace` + streaming `stage`/`model`/`reasoning`/`steps`/`durationMs`).
   - `useConversation.ts` accumulates streaming stages and elapsed duration without breaking existing SSE recovery or message merging.
3. **Dynamic Right-Side `ContextInspector.tsx`**:
   - Desktop (`>1120px`): `432px` docked split column right of chat stream (`.ia-chat-workspace[data-inspector-open="true"]`).
   - Tablet (`<=1120px`): right slide-over panel with subtle backdrop.
   - Mobile (`<=768px`): rounded Bottom Sheet (`border-radius: 22px 22px 0 0`, max-height `82dvh`) with drag handle & backdrop.
   - `LiquidSegmented` tabs: `memory` (with live pending candidate dot/count, embeds `<MemoryPanel embedded />`), `reference` (renders selected assistant message's full prose & sources cleanly), `trace` (displays `#id`, model, stage/span timeline, sources, and link to `/settings`), `pressure` (Interviewer Pressure Pod with W1 `<RotaryKnob>` 3 detents: `gentle` 温和 / `realistic` 真实 / `stress` 压力追问 + `<HardwareToggle>` for interrupt follow-ups, persisted per workspace).
   - `Escape` or close button dismisses Inspector.
4. **Clean 80% Chat Default State + On-Demand Summon Pills + Unified `Composer.tsx`**:
   - Blank `/chat` renders minimal heading + collapsible single-line `InterviewBrief` + clean starters + unified bottom Composer. Does NOT dump full `MockInterviewGuide` intro card permanently onto blank `/chat` (shows `MockInterviewGuide` only when an active `run` exists OR `?skill=mock` OR user triggers Mock Interview via pill/slash/starter/`⌘K`!).
   - `Composer.tsx`:
     - Auto-resizing `<textarea>` (`1..8` rows via scrollHeight/line computation), preserving `aria-label={t("interview.composer.input")}` and `.ia-chat-composer-box`.
     - Compact `LiquidSegmented` quick mode bar (`自由对话` / `出题演练` / `模拟面试` synced gently without breaking `selectedRole`) + keeps `/` button with `'打开角色与技能'` accessible text for existing tests.
     - `/` slash menu supports `ArrowUp` / `ArrowDown` / `Enter` / `Escape` keyboard navigation with `aria-selected` highlight.
     - Footer lightweight **Summon Pills**:
       - `◎ 压力 · {温和|真实|压力}` (opens Inspector `pressure` tab / toggles pressure pod)
       - `⊞ 面试官出卷` (toggles on-demand inline Exam Config capsule)
       - `♫ 播客` (toggles compact commute podcast quick sheet or navigates to `/library/podcasts`)
     - **Mock Interview Answer Mode**: when active (`run.id === "mock"` && `mockPhase === "answer"` && `run.status === "running"`), Composer displays a dedicated Mock Answer Mode bar (stage badge `X/6`, per-step local draft autosave indicator, `"提交回答"` / `"Submit answer"` button) bound directly to per-step `mock-draft` localStorage key!
5. **Single-Input 6-Step `MockInterviewGuide.tsx`**:
   - Sticky compact 6-stage frosted-glass progress bar at top of active mock interview.
   - **Zero `<textarea>` in `MockInterviewGuide` across ALL phases** (including `answer`): in `answer` phase shows concise stage guidance prompt (`目标岗位和希望练习的方向` / `target role and practice goals`), active pressure badge + quick pressure adjust button, and clear cue pointing to the unified bottom Composer `"提交回答"` / `"Submit answer"`.
   - When sending `mock_question` requests, respects `NewMessage` `extra="forbid"` strictly (never sends unknown JSON keys; reflects selected pressure tone safely in the system-generated `mock_question` prompt text while NEVER altering user's `mock_answer`).
6. **Lightweight Trust Bar & `AIThinkingOrb`**:
   - Assistant replies show a collapsed-by-default step summary bar (`执行步骤` / `Execution steps` + duration/model/sources count) that toggles expanded details inline and offers quick Inspector buttons (`完整解析` → `reference`, `执行轨迹` → `trace`).
   - Generating replies display W1 `<AIThinkingOrb>`.
7. **Unified `chat.css` (`--cp-*` + 3-Tier Breakpoints)**:
   - Migrate `--chat-*` to `--cp-*` tokens, preserve `.study-code pre` from generic `.ia-chat-prose pre` overrides, enforce only `<=1120px` and `<=768px` responsive breakpoints (removing `980px`, `780px`, `700px`, `600px` fragmentation), and keep `kit.css` specificity protections intact!
8. Verification: `npm.cmd run typecheck`, `npx eslint src/interview`, `npm.cmd test`, `npm.cmd run build`, `npm.cmd run knip`, commit.

---

## Final W2 Verification Gate (Before Deciding W3 vs Handoff)

1. Fresh full checks in `D:\agent-interview\.agent-runs\careerpilot-v4\w2-shell-chat\web`:
   - `npm.cmd run typecheck` (0 errors)
   - `npx eslint src/interview src/components/WorkspaceLogin.tsx src/components/StudyMarkdown.tsx` (0 errors)
   - `npm.cmd test` (100% pass)
   - `npm.cmd run build` (0 errors)
2. Final independent cross-task code review over `git diff feat/careerpilot-v4-w1-kit..HEAD`.
3. Real isolated browser E2E verification (Desktop `1440×900` + Mobile `390×844`, Ceramic Light + Smoked Obsidian Dark, `zh-CN` + `en`) via local isolated server + Vite preview / built app and `browser` subagent, verifying:
   - Collapsible rail (`232px` ↔ `64px`)
   - `⌘K` Command Palette search & navigation
   - Mobile `390px` left drawer + Bottom Sheet Inspector
   - `MemoryPanel` candidate review (no `Dreaming`)
   - `InterviewSettings` LLM connectivity test + diagnostics card
   - Clean 80% Chat + on-demand summon pills + single-input Mock Interview (no dual textarea)
   - Daylight `#F3F1EB` & Dark `#0D0D12` code blocks
   - Zero bare logout button pushing `100dvh` shell.
