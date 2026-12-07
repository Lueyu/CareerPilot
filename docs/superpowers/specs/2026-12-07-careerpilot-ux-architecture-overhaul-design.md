# CareerPilot v5 UX & Architecture Overhaul — Validated Design Specification

- **Date**: 2026-12-07
- **Base Commit**: `origin/dev` (`c1dea98`)
- **Worktree**: `D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree`
- **Branch**: `feat/ux-architecture-overhaul`
- **Figma File**: `https://www.figma.com/design/tNtqyWj9mv9MeVCylv4Gas` (`fileKey: tNtqyWj9mv9MeVCylv4Gas`)
- **Status**: Approved (`Q1–Q14` + Baseline Fixes converged)

---

## 1. Executive Summary & Architectural Goals

CareerPilot v5 addresses 14 systemic UX, information-architecture, and agent-harness defects across Chat Workspace, Library, Competency Benchmark, Settings, and cross-surface rich-text rendering.

Core architectural shifts:
1. **Antigravity-Grade Unified Rich Media & Typography (`<UnifiedProse />`)**: One optical reading engine for chat replies, inline question references, interview-note solutions, question bank entries, and study notes — eliminating flat headings, cramped prose, stripped images, bottom-dumped diagrams, and streaming flicker.
2. **Skill vs. Tool Separation**: Top-level user workflows live as goal-oriented **Skills** in a clean scrollable `/` launcher; atomic capabilities (note import, project scan, web search, plan query, pressure control) execute as backend **Tools** invoked via natural language or Skills, with long-running tools running asynchronously in the unified `TaskCenter`.
3. **Antigravity-Style Composer (`[+ Add Context]` / `@` + `[/ 技能]` + `[Model ▾]`)**: Rich multi-source context attachment (files/images/PDF/ZIP, URLs, internal entities) with turn-scoped vs. session-pinned (`📌`) lifecycle, real-time multimodal capability awareness, and instant per-session model switching backed by a multi-provider model registry.
4. **Industrial 3-Layer Progressive Context Assembly & Transparent Inspector**: KV-cache-safe stable prefix (Layer 0), intent- and relevance-gated dynamic injection (Layer 1 — zero blind splicing of study plans into single-question explanations), and on-demand read-only pull tools (Layer 2). Exposed cleanly through a dedicated topbar `Prompt 透视` Context Inspector.
5. **Privacy-First Local Analysis & Autonomous RL Curation**: Zero manual forms in Experience & Projects (URL scanning + RAM-only ephemeral parsing of local PDF/DOCX/ZIP with zero raw file storage); asynchronous, history-free interview-note import with AI autonomous `ADMIT / ADAPT / SKIP` decisions and structured RL trajectory + feedback capture.
6. **Zero-Blank Competency Benchmark & Study Plan Closed Loop**: AI pre-synthesized editable Target JD + `/plan` Skill with interactive calendar, automatic check-off on completed evaluations/drills, and natural-language rescheduling.
7. **2-Level Settings IA**: Clean 4-tab left navigation removing third-party OAuth bindings and relocating Memory management out of Settings.

---

## 2. System-Wide Antigravity Typography & Visual Rendering (`<UnifiedProse />`, Q14)

### 2.1 Scope
Replaces legacy `.ia-chat-prose`, `.ia-chat-stream`, `.ial-prose`, and `Reference` HTML dumps across:
- `web/src/interview/chat/ChatWorkspace.tsx` (streaming & completed assistant messages, inline question reference cards)
- `web/src/interview/library/InterviewNotes.tsx` & `Questions.tsx` (reference answers & rubrics)
- `web/src/interview/library/Collections.tsx` & `KnowledgeBaseWorkspace.tsx` (study notes & parsed knowledge docs)

### 2.2 Optical Typography & Layout Specification
- **Reading Measure & Breakout**: Body prose blocks lock max width to `72ch` for comfortable scanning; code blocks, data tables, and figure canvases break out to `100%` of the reading container.
- **Four-Tier Type Scale**:
  - `H2`: `19px`, weight `600`, line-height `1.35`, `margin-top: 26px`, `margin-bottom: 10px`, subtle bottom hairline (`1px solid var(--cp-border-subtle)`), `padding-bottom: 6px`.
  - `H3`: `16.5px`, weight `600`, line-height `1.4`, `margin-top: 20px`, `margin-bottom: 8px`.
  - `H4`: `15px`, weight `600`, line-height `1.45`, `margin-top: 14px`, `margin-bottom: 6px`.
  - `Body`: `15px`, line-height `1.75`, color `var(--cp-prose-body)` (`#27272A` light / `#D4D4DC` dark).
  - `Strong`: color `var(--cp-text-primary)` (`#18181B` light / `#FAFAFA` dark), weight `600` to create crisp scannability for lead-in terms.
  - `Lists`: `padding-inline-start: 1.45em`, item gap `6px`, nested list top margin `6px`.
- **Inline Code Pills**: `` `identifier` `` styled with `font-family: var(--cp-font-mono)`, `font-size: 0.87em`, `padding: 2px 6px`, `margin: 0 2px`, `border-radius: 5px`, `background: var(--cp-bg-code)`, `border: 1px solid var(--cp-border-subtle)`.
- **IDE-Grade Code Blocks**:
  - Top header bar (`height: 34px`, subtle bottom hairline) with left language pill (e.g., `Python`, `TypeScript`, `SQL`) and right copy icon button (`复制` → `已复制 ✓`).
  - Dual-theme accessible syntax palette (WCAG AA `>= 4.5:1`), monospace `13.5px / 1.6`, horizontal scroll without line-wrap corruption.
- **Semantic Callout Cards (GFM Alerts)**:
  - Parses `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`, `> [!NOTE]` into rounded cards with `3px` left accent bar, subtle tinted fill, icon + localized label (`核心直觉`, `面试必答得分点`, `常见追问陷阱`, `补充说明`).
  - Interview-note answers default to a scannable three-part layout: One-line Core Conclusion callout → Structured Breakdown → Follow-up Defense.
- **Inline Figure Canvas & Lightbox**:
  - Restores real `<img>` rendering for validated safe URLs/data-URI figures (replacing `ImagePlaceholder`) and enables safe external citations (`allowLinks={true}` with `rel="noopener noreferrer"`).
  - Supports inline semantic anchors (`<!-- figure:block_id -->` or section-matched placement) so `study-blocks` SVG architecture diagrams, flowcharts, and charts render right between relevant prose paragraphs rather than piling up at the bottom.
  - Wraps every image and diagram in `<FigureCanvas>`: rounded frame (`12px`), subtle recessed dot-grid background (`var(--cp-bg-well)`), `1px solid var(--cp-border-subtle)`, centered caption (`图 N · 标题`), and top-right full-screen zoom/pan Lightbox trigger.
- **Modern Frameless Tables & Math**:
  - Tables wrapped in rounded horizontally scrollable cards (`1px solid var(--cp-border-subtle)`), no vertical cell borders, tinted sticky header (`var(--cp-bg-subtle)`), delicate horizontal row hairlines.
  - Display KaTeX equations centered inside subtle recessed surface with horizontal overflow protection.
- **Progressive Streaming Stabilization**:
  - `status === "generating"` renders `<UnifiedProse text={stabilizeStreamingMarkdown(text)} streaming />`, auto-closing dangling triple-backtick fences and incomplete bold/math delimiters during streaming so completed replies settle with zero layout jump.

---

## 3. Chat Workspace, Skills vs. Tools & Antigravity Composer (`Q1, Q2, Q3, Q9, Q10, Q12`)

### 3.1 Skill vs. Tool Separation (`Q1`)
- **Top-Level Skills (`/` Launcher)**: Strictly goal-oriented workflows rendered as a **single-column scrollable list of uniform horizontal bar cards** (`icon` + `title` + `1-line description` + `/command`). All legacy bottom quick-chips (`.ia-minimal-secondary-row`) are deleted.
  1. `/mock` — **模拟面试**: Multi-stage realistic interview with pressure controls, project follow-ups, and rubric scoring.
  2. `/grill` — **极限追问拷打 (Grill Me)**: Relentless decision-tree adversarial stress-testing of the candidate's project, design, or answer (`选型权衡 → 数据量级与延迟 → 故障降级 → 个人贡献`), probing 1–2 blind spots per round until every gap is defended.
  3. `/exam` — **AI 实时出卷**: Non-blocking streaming exam generation calibrated to competency gaps.
  4. `/sysdesign` — **系统设计白板推演**: 4-stage architecture interview coaching (SLA clarification → QPS/storage estimation → core architecture with inline `<FigureCanvas />` diagrams → bottleneck & failover evolution).
  5. `/star` — **高分话术精修 (STAR Surgery)**: Strips filler/AI-speak from raw project drafts into conclusion-first, metric-quantified, personal-decision 30s/2min scripts plus predicted first follow-up.
  6. `/feynman` — **费曼反讲检验**: Reverse-role check where the user explains a concept and the AI probes logical jumps and edge cases.
  7. `/postmortem` — **真面复盘诊脉**: Decodes hidden interviewer intent from real interview recaps, diagnoses missed rubrics, asynchronously curates high-value questions via `import_interview_notes`, and writes short-term `WorkingFocus`.
  8. `/drill` — **弱项专项突破**: Interactive gap remediation combining explanation, micro-check, flashcards, and independent retest.
  9. `/plan` — **制定备战计划**: Natural-language sprint scheduling, calendar adjustment, and goal alignment.
  10. `/profile` — **背景与项目扫描**: Guided URL/local resume/ZIP analysis to build Project Dossiers and update Long-Term Memory.
  11. `/jd` — **目标岗位校准**: Generate, critique, or overwrite Target JD and competency level baselines.
- **Atomic Backend Tools**: `import_interview_notes`, `scan_project_or_resume`, `web_search`, `adjust_interviewer_pressure`, `get_study_plan_status`, `upsert_study_plan`, `get_competency_gaps`, `get_project_dossier`, `manage_target_jd`, `search_knowledge`, `search_bank`, `read_note`. Invoked via natural language or Skills; long-running tools enqueue a `BackgroundTask` synced to `TaskCenter`.

### 3.2 Unified Skill Activation (`Q12`)
- Clicking any Skill closes the `/` popover and mounts a removable `[Skill 胶囊 ×]` strip directly above the textarea (no jarring modal jumps).
- Skills with high-frequency options expose compact inline parameter pills on the same strip:
  - `/exam`: `[题量: 5题 ▾]` `[限时: 30m ▾]` `[聚焦: 当前薄弱项 ▾]`
  - `/mock`: `[压力: 真实 ▾]` `[聚焦项目: 综合/指定项目 ▾]`
- Users may add optional natural-language instructions or press `Enter` immediately to run with defaults.

### 3.3 Composer Controls: `[+ Add Context]`, `[/ 技能]`, `[Model ▾]` (`Q2, Q9, Q10`)
- **Left Action Group**:
  - **`[ + ]` (Add Context — also opened via `@` trigger)**: Replaces the old overloaded `+` and redundant paperclip button. Top capability status bar dynamically reflects the currently selected model:
    - Multimodal model: `🟢 <Model Name> 支持多模态：可上传图片、PDF、文档与代码压缩包`
    - Text-only model: `🟡 <Model Name> 仅支持纯文本：PDF/DOCX/MD/ZIP 走本地文本解析；图片视觉不可用 [切换模型 →]` (blocks raw vision-only image attach with actionable switch link).
  - Three Add Context categories:
    1. **本地文件与媒体**: Images (`png/jpg/webp`), PDF/DOCX/MD, `.zip` archives (ephemeral local parsing, zero raw file storage).
    2. **在线链接 (URL)**: Job postings, GitHub/GitLab repos, articles, interview posts.
    3. **站内资产检索**: Searchable Question Bank items, Project Dossier Cards, Exam/Mistake Reports, Target JD, Study Notes.
  - **Context Chip Scope**: Chips render above the textarea (`[📄 Resume.pdf ×]`, `[🎯 项目: CareerPilot ×]`). Default scope is **turn-only**; clicking the **📌 Pin icon** on a chip promotes it to **session-persistent** context until unpinned.
  - **`[ / 技能 ]` Trigger**: Toggles the 6-Skill scrollable bar popover.
- **Right Action Group**:
  - **`[ Model ▾ ]` Selector**: Compact pill showing active model name + capability badges (`👁️` vision, `📄` native PDF, `🧠` reasoning). Dropdown switches among all enabled models across configured Providers (persisted per session; defaults to workspace Primary Chat Model). Displays inline mismatch warning if switching to a text-only model while an image chip is attached.
  - **`[ 🎤 按住说话 ]`** (`HoldToTalkButton`) + **`[ ↑ ]`** Send button.

### 3.4 Popover & Voice Toast Click-Outside Fixes (Baseline #3, #4)
- Register document-level `pointerdown` listener whenever Skill Popover, Add Context Popover, or Model Dropdown is open: any click outside the popover and its own trigger button (including clicking the textarea or message area) immediately closes the popover.
- In `HoldToTalkButton.tsx`, attach a document-level `pointerdown` listener when `recorder.error || recorder.notice` is visible (excluding clicks inside `.cp-voice-toast`) plus a `5000ms` auto-clear timer for transient notices such as `“未识别到清晰语音，请靠近麦克风重试。”`.

### 3.5 Dynamic Empty-State Hero (`Q3`)
- Replaces static `"今天想从哪场面试开始？"` with a two-tier layout:
  1. **Adaptive Stage Header + Live Prep Capsule**:
     - *Cold-start (no projects & no custom JD)*: Greeting `"先建立你的个人技术画像"` + highlighted CTA capsule linking to `/profile` (`贴入 GitHub / LinkedIn 或拖入本地简历，自动沉淀项目记忆并生成目标 JD →`).
     - *Active prep*: Personalized greeting + countdown (if plan deadline exists) + clickable **Live Prep Capsule** (`📅 今日计划：完成 1 项「...」(25m) · 本周达成 X/Y [立即开始 →]`, falling back to top competency gap when no plan exists).
  2. **2×2 Core Skill Launch Bars**: Visually identical to `/` popover bar items (`模拟面试`, `AI 实时出卷`, `弱项专项突破`, `制定备战计划`), reinforcing one consistent Skill mental model.

### 3.6 Inline Interviewer Pressure Control (Baseline #6)
- Register `pressure_control` rule & tool `adjust_interviewer_pressure(mode?: "gentle"|"realistic"|"stress", allow_interrupt?: boolean, open_widget?: boolean)` in `intent_routing_v1.json`, `spec_loader.py`, and `registry.py`.
- Open-ended utterances (`"调整面试官压力挡位"`) emit a structured `pressure_control` UI block directly inside the chat stream rendering a 3-detent tactile selector (`温和引导` / `真实面试` / `高压追问`) + `允许追问打断` switch; direct commands (`"调成高压模式"`) apply immediately and render the synced interactive card for confirmation/fine-tuning.

---

## 4. Two-Tier Memory, 3-Layer Progressive Context Engine & Context Inspector (`Q4, Q7, Q11`)

### 4.1 User-Facing Memory Architecture (`Q4`)
- **长期记忆 (Long-Term Memory — Editable Module in Library)**:
  - Lives at `/library/memory` (`资料库 -> 长期记忆`). Consolidates stable `Core` (`Identity`, `StandingRule`) and durable `Long-Term` (`CareerGoal`, `ProjectUnderstanding`, `ProjectDecision`, `Preference`, `LearningPreference`, `KnowledgeGapSignal`).
  - Full direct CRUD: category tabs, inline edit, pin/unpin to `Core`, delete, and `+ 新增记忆`. Removes legacy manual candidate-review gate and Settings link.
- **短期记忆 / 会话间记忆 (Short-Term & Cross-Session Memory)**:
  - Auto-managed `WorkingFocus` (14-day TTL), cross-session recent interview/plan milestone signals, and per-session `rolling_summary` / `pinned_facts`.
  - Never clutters the Library long-term archive; visible in Context Inspector with one-click eviction for off-track items.

### 4.2 Industrial 3-Layer Progressive Context Assembly (`Q11`)
Prompt construction in `study_chat.py` + `budget_assembler.py` strictly avoids blind concatenation:
- **Layer 0 — Stable Prefix (100% KV-Cache Safe)**:
  - System base instructions + tool schemas + pinned `Core` memory (`<= 300 tokens`), held byte-identical across turns in a session to preserve LLM prompt prefix caching.
- **Layer 1 — Intent- & Relevance-Gated Selective Push**:
  - `coach` + (`explain | why | mechanism | diagram | simplify`) with no `/plan` skill: **0 tokens of Study Plan**, **0 tokens of unrelated Project Dossiers**. Injects only explicit `@context` / active question + top-k semantically relevant (`similarity >= 0.62`, max 3) `LearningPreference` or domain-matched `KnowledgeGapSignal`.
  - `/plan` skill or `panel_intent in {"plan", "benchmark"}`: injects compact `StudyPlanSnapshot` (`~100 tokens`: deadline countdown, weekly attainment, today's pending tasks, stalled domains) + `CompetencyGapSummary`.
  - `/mock`, `/profile`, or `role in {"interviewer", "resume"}`: injects relevant `ProjectDossier` + `TargetJD` highlights + `InterviewerPressure` directive; **0 tokens of daily study calendar**.
- **Layer 2 — On-Demand Agentic Pull Tools**:
  - Read-only Tier-0 tools `get_study_plan_status`, `get_competency_gaps`, `get_project_dossier` allow the Agent to fetch plan/gap data mid-conversation whenever the user pivots (e.g., asking during a single-question explanation whether finishing it completes today's plan).
- **Per-Turn Observability Snapshot (`prompt_assembly_snapshot`)**:
  - Every assistant message persists a compact JSON breakdown: `{ total_tokens, prefix_cache_tokens, layer0_blocks, layer1_injected: [{kind, label, tokens, score, source_id}], layer2_tool_pulls, skipped_blocks: [{kind, reason, saved_tokens}] }`.

### 4.3 Context Inspector & Inline Reference Relocation (`Q4`)
- **Inspector Entry**: Removed from message `更多 ···`. Dedicated topbar button **`[Prompt 透视]`** opens the right-docked `ContextInspector` for the latest turn; clicking any assistant reply's metadata footer (`Gemini 2.5 Pro · 1.4s · 命中 2 条记忆`) opens the inspector anchored to **that specific turn's** `prompt_assembly_snapshot`.
- **Inspector Tabs**: Reduced from 4 mixed tabs to **2 pure tabs**:
  1. **`Prompt 拼装明细`**: Visual token bar + Layer 0 (with `Cache Hit` badge) + Layer 1 injected Long-Term / Short-Term / `@context` items (with one-click evict on short-term items) + muted collapsible **`按意图智能跳过项`** (showing skipped blocks and saved tokens).
  2. **`执行轨迹 (Trace)`**: Tool calls, latencies, and OTel span breakdown.
- **Inline Standard Reference Card**: Question-linked replies render a clean collapsible **`📖 参考解析与评分要点`** card directly beneath the message prose (using `<UnifiedProse />`), completely decoupled from the Context Inspector.

---

## 5. Library 6-Module Overhaul, Privacy-First Project Scan & RL Curation (`Q5, Q6, Q13`)

### 5.1 Six Orthogonal Modules (`Q13`)
`/library` grid restructures into a symmetric `2×3` layout:
1. **`长期记忆`** (`/library/memory`): Editable Long-Term & Core memory hub.
2. **`经历与项目库`** (`/library/projects`): Zero-manual-form AI link scanner + ephemeral local file/ZIP analyzer.
3. **`我的题库`** (`/library/questions`): Full admitted question bank with tags, difficulty, favorites, and `<UnifiedProse />` answer view.
4. **`面经素材库`** (`/library/notes`): Curated interview-note sets, AI admission rationale badges, RL feedback hooks, and non-blocking async `导入面经` entry.
5. **`学习资料与播客`** (`/library/materials`): Unified dual-tab view combining Study Notes and Commute Podcasts (eliminating duplicate `/library/materials` vs `/library/podcasts` cards while retaining route redirect compatibility and home mini-player resume strip).
6. **`评测历史`** (`/library/history`): Timed exams, mock interviews, and diagnostic reports.

### 5.2 Privacy-First Experience & Project Scanner (`Q5`)
- **Manual Creation Form Removed**: Users never manually type multi-field project forms.
- **Two Ingestion Paths (Technical & Non-Technical Roles)**:
  1. **Online Link Scan**: Paste GitHub/GitLab repo or profile URL, LinkedIn profile, online portfolio, or public Notion/Feishu resume link. Backend fetches repo metadata / runs `web_search` + URL extraction tool to synthesize structured Project Dossiers and update Long-Term Memory; supports one-click `同步最新链接`.
  2. **Zero-Persistence Ephemeral Local File / `.zip` Parsing**: Drag-and-drop local PDF/DOCX resumes, docs, or project/portfolio `.zip` archives. Backend reads uploaded bytes exclusively into an **in-memory buffer (`io.BytesIO`)**, extracts sanitized text/directory structure/key excerpts, calls LLM to distill structured Project Dossiers (`背景、职责/架构、量化指标、高频追问点`) + Long-Term Memory updates, and **destroys raw bytes in `finally` — zero disk writes and zero DB persistence of raw user files**.
- Users refine any generated dossier card via lightweight inline text editing or clicking `在聊天中补充细节`.

### 5.3 Async Interview Notes Import, AI Curation & RL Data Loop (`Q6`)
- **Pure Async Tool (`import_interview_notes`)**:
  - Accepts drag-and-drop files (images/PDF/DOCX/MD), pasted interview URLs, or pasted text. **Zero import batch history list** in the UI.
  - Callable from the Library top-right button OR in Chat via natural language / Skills without blocking conversation. Enqueues a unified `BackgroundTask` whose live stages stream in the topbar **任务与消息中心** (`解析原文 → 提取候选题目 → 结合你的项目与 JD 评估 → 入库完成：收编 X 题，过滤 Y 题`).
- **AI Autonomous Curation + RL Trajectory Table**:
  - For each extracted question, the curation pipeline (running on the configured `Fast Model` or default model) evaluates `(raw_question, user_project_dossiers, long_term_memory, target_jd, existing_bank_dedup)` and outputs:
    - `ADMIT`: Directly admitted into bank & interview set with project/domain tags and 1-line rationale.
    - `ADAPT`: Rewritten/anchored with follow-up probes tailored to the user's real project experience, then admitted.
    - `SKIP`: Filtered out as off-role, duplicate, or low-signal noise.
  - New DB table `curation_decision_traces`:
    - `id`, `workspace_id`, `source_type`, `context_digest`, `context_snapshot_json`, `raw_question_json`, `ai_action` (`ADMIT|ADAPT|SKIP`), `confidence`, `rationale`, `admitted_question_id` (nullable), `explicit_reward` (`-1 | 0 | +1`), `explicit_feedback_at`, `implicit_signals_json` (practice count, bookmark, exam discrimination), `created_at`.
  - **UI Feedback Hooks**:
    - Admitted questions display an AI rationale pill (`🤖 匹配你的 RAG 检索项目`) and a 1-click **`不适合我`** action (`explicit_reward = -1`, archives from active view).
    - A collapsible **`AI 已自动过滤（近 30 天 N 题）`** drawer lets users inspect skipped items and click **`捞回入库`** (`explicit_reward = +1` false-negative correction + immediate admission).

---

## 6. Competency Benchmark: AI Target JD & `/plan` Study Calendar (`Q7`)

### 6.1 Auto-Synthesized Target JD (Zero Blank State)
- When `GET /benchmark` or `GET /benchmark/jd` detects no user-saved Target JD in the workspace, backend synthesizes an initial Target JD + domain level baseline from `workspace.target_role`, Long-Term Memory, and Project Dossiers (persisted with `origin = "ai_synthesized"`).
- `Competency.tsx` renders this active JD immediately with a badge `✨ AI 基于你的记忆与项目库自动生成 · 可直接微调或粘贴真实 JD 覆盖`, enabling immediate radar & gap visibility on Day 1.

### 6.2 `/plan` Study Plan Skill, Calendar & Auto-Checkoff
- `/plan` Skill + tools `upsert_study_plan` and `get_study_plan_status` parse natural-language constraints (e.g., deadline date, weekday vs. weekend minutes, focus domains) and generate concrete daily training items (`专项小测`, `弱项精讲`, `模拟面试`, `独立复测`) anchored to CareerPilot actions.
- `Competency.tsx` adds a **备战日历与达成看板** featuring:
  - Countdown + weekly/overall attainment bar + `[用 /plan 自然语言调整]` + `[逾期一键智能顺延]`.
  - Weekly/Monthly calendar grid with clickable daily task cards that launch directly into the bound Chat Skill or Exam.
  - **Automatic Check-off**: Completing a linked timed exam, practice drill, or independent retest automatically marks the scheduled calendar item complete and records milestone observations into Short-Term Memory only on significant events (streak, milestone completion, or repeated domain deferral).

---

## 7. Settings 2-Level Navigation & Multi-Model Provider Pool (`Q8, Q10` + Baseline #1, #2)

### 7.1 Deletions
- Remove all third-party OAuth bindings (GitHub, Google, WeChat linking/unlinking UI & calls) from `AccountSecuritySection.tsx`.
- Remove the `记忆与候选审核` section from `InterviewSettings.tsx`.

### 7.2 4-Tab Left Secondary Navigation
Desktop uses a `220px` sticky left secondary navigation rail + single focused right panel (collapses to horizontal segmented bar `< 900px`):
1. **`模型与多模态` (`models`)**:
   - **Global Routing Bar**: `默认主对话模型` selector + `后台轻量模型 (Fast Model)` selector (for intent routing, memory extraction, rolling summaries, and async note curation; falls back to Primary Model if unset).
   - **Multi-Provider Connection Pool**: Configure multiple Providers (`Google Gemini`, `OpenAI`, `Anthropic`, `DeepSeek`, `SiliconFlow`, `OpenRouter`, `Custom OpenAI-Compatible`), each storing one AES-GCM encrypted API key + Base URL + connectivity check, and enabling **multiple models per provider**.
   - Each enabled model carries capability metadata (`vision: boolean`, `native_pdf: boolean`, `reasoning: boolean`, editable overrides, and pricing) directly consumed by the Chat Composer `[Model ▾]` picker and `[+ Add Context]` multimodal status banner.
   - Backward-compatible config loader: seamlessly migrates/reads legacy single `AppSetting("llm")` / `ws:{id}:llm` payloads into the new multi-provider structure without breaking existing setups.
   - **Cloud ASR (`SenseVoiceSmall`)** collapsible config card + Owner model-sharing toggle.
2. **`界面与偏好` (`appearance`)**: Light/Dark/System theme, language selector, precision tactile/micro-sound feedback toggle, onboarding wizard/tour replay.
3. **`账号与工作区` (`account`)**: Local account identity, password & recovery code management, workspace switcher, full JSON data export, workspace reset danger zone.
4. **`系统诊断与开发者` (`diagnostics`)**: Backend/DB/Worker health checks, recent error trace summary, Owner Developer PAT token management.
