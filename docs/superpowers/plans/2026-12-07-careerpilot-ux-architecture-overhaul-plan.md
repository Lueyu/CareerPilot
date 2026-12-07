# CareerPilot v5 UX & Architecture Overhaul Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task inside worktree `D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree`. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the complete CareerPilot v5 Antigravity-grade UX & architecture overhaul across 5 independently verifiable waves: unified rich-media typography (`<UnifiedProse />`), 2-level Settings with Multi-Model Provider Pool, Antigravity-style Chat Composer (`[+ Add Context]` / `[/ 技能]` / `[Model ▾]`) + dynamic empty state + inline pressure control, industrial 3-layer progressive context engine + topbar `Prompt 透视` Inspector + editable Library Long-Term Memory, zero-persistence ephemeral project/link scanner + async RL-ready interview-note curation, and AI pre-generated Target JD + `/plan` Study Plan Skill & auto-checkoff calendar.

**Architecture:** All changes preserve CareerPilot's strict local-first privacy boundary (raw local resumes/ZIPs parsed solely in RAM and destroyed in `finally`), dual-theme Ceramic Light / Smoked Obsidian optical CSS tokens (`--cp-*`), backward compatibility with legacy single-LLM `AppSetting("llm")` payloads, and KV-cache-safe 3-layer prompt assembly (`Layer 0` stable prefix → `Layer 1` intent/relevance gated push → `Layer 2` on-demand Tier-0 pull tools).

**Tech Stack:** React 19 + TypeScript + Vite + `react-markdown` / `remark-gfm` / `remark-math` / `rehype-katex` / `rehype-highlight` (`web/`), FastAPI + SQLAlchemy Async + Alembic + PostgreSQL (`server/`), Vitest/Node test runner & isolated PG test suite (`run_isolated_tests.py`).

**Design Reference (Figma):**
- File: `https://www.figma.com/design/tNtqyWj9mv9MeVCylv4Gas` (`fileKey: tNtqyWj9mv9MeVCylv4Gas`)
- Foundations & `<UnifiedProse />` Specimen: `node-id=2:22`
- Screen 01 (Chat Empty State + Add Context & Skills Popovers): `node-id=3:2`
- Screen 02 (Chat Active Turn + `<UnifiedProse />` + Inline Cards + Prompt Assembly Inspector): `node-id=4:2`
- Screen 03 (Library 6-Grid + Long-Term Memory + Ephemeral Project Scan + RL Notes): `node-id=5:2`
- Screen 04 (Competency AI Target JD + Study Plan Calendar): `node-id=6:2`
- Screen 05 (Settings 2-Level Navigation + Multi-Model Pool): `node-id=7:2`

**Spec Source:** [2026-12-07-careerpilot-ux-architecture-overhaul-design.md](../specs/2026-12-07-careerpilot-ux-architecture-overhaul-design.md)

---

## Wave 1: `<UnifiedProse />` Typography Engine + Settings 2-Level IA & Multi-Model Provider Pool

**Figma Targets:** `node-id=2:22` (`<UnifiedProse />` Foundations) & `node-id=7:2` (Screen 05 Settings)

### Task 1.1: Backend Multi-Provider Model Pool & Multimodal Capabilities Schema

**Files:**
- Modify: `server/app/ai/llm/presets.py`
- Modify: `server/app/ai/llm/adapter/config_store.py`
- Modify: `server/app/ai/llm/endpoint_config.py`
- Modify: `server/app/api/v1/settings.py`
- Test: `server/tests/test_multi_model_registry.py`

- [ ] **Step 1: Write failing backend unit tests for multi-provider registry & legacy migration**

```python
# server/tests/test_multi_model_registry.py
import pytest
from app.ai.llm.presets import model_capabilities_for
from app.ai.llm.adapter.config_store import normalize_llm_registry_payload

def test_model_capabilities_defaults():
    assert model_capabilities_for("gemini-2.5-pro") == {"vision": True, "native_pdf": True, "reasoning": True}
    assert model_capabilities_for("deepseek-chat") == {"vision": False, "native_pdf": False, "reasoning": False}
    assert model_capabilities_for("deepseek-reasoner") == {"vision": False, "native_pdf": False, "reasoning": True}

def test_legacy_single_llm_payload_normalizes_to_registry():
    legacy = {"provider": "deepseek", "base_url": "https://api.deepseek.com", "model": "deepseek-chat", "api_key": "sk-test"}
    reg = normalize_llm_registry_payload(legacy)
    assert reg["default_model_id"] == "deepseek::deepseek-chat"
    assert reg["fast_model_id"] is None
    assert len(reg["providers"]) == 1
    assert reg["providers"][0]["models"][0]["capabilities"]["vision"] is False
```

- [ ] **Step 2: Run test to verify failure**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\server; python run_isolated_tests.py tests/test_multi_model_registry.py -q --tb=short`
Expected: FAIL (`ImportError: cannot import name 'model_capabilities_for'`).

- [ ] **Step 3: Implement `ModelCapabilities`, `normalize_llm_registry_payload`, and multi-provider endpoints**
  - In `presets.py`: add `vision: bool = False`, `native_pdf: bool = False`, `reasoning: bool = False` fields to `PresetModel` (populating Google Gemini, OpenAI GPT-4.1/4o, Anthropic Claude, DeepSeek presets) and helper `model_capabilities_for(model_id: str) -> dict[str, bool]`.
  - In `config_store.py`: implement `normalize_llm_registry_payload(raw)` supporting both legacy single-dict `{provider, base_url, model, api_key}` and v5 registry `{version: 2, default_model_id, fast_model_id, providers: [{id, provider, label, base_url, api_key, models: [{id, model, label, enabled, capabilities, input_cny, output_cny}]}]}`. Add `resolve_model_for_slot(slot: Literal["primary", "fast"], override_model_id: str | None = None)`.
  - In `settings.py`: add `GET /settings/models`, `PUT /settings/models/providers/{provider_id}`, `DELETE /settings/models/providers/{provider_id}`, `PUT /settings/models/routing` (sets `default_model_id` & `fast_model_id`), keeping `GET /settings/llm` and `PUT /settings/llm` backward compatible and never echoing plaintext API keys.

- [ ] **Step 4: Run isolated test suite to verify PASS**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\server; python run_isolated_tests.py tests/test_multi_model_registry.py -q --tb=short`
Expected: PASS.

### Task 1.2: Antigravity-Grade `<UnifiedProse />` Engine & `<FigureCanvas />`

**Files:**
- Create: `web/src/interview/kit/UnifiedProse.tsx`
- Create: `web/src/interview/kit/unifiedProse.css`
- Modify: `web/src/interview/styles/tokens-v4.css` (add `--cp-prose-body`, `--cp-prose-measure: 72ch`)
- Modify: `web/src/interview/chat/ChatWorkspace.tsx` (replace raw `<p className="ia-chat-stream">` & `<StudyMarkdown allowLinks={false} />` with `<UnifiedProse />`; support inline figure anchors)
- Modify: `web/src/interview/library/ui.tsx`, `InterviewNotes.tsx`, `Questions.tsx`, `Collections.tsx`, `KnowledgeBaseWorkspace.tsx` (route `Reference` and markdown bodies through `<UnifiedProse />`)
- Test: `web/tests/unified-prose.test.mjs`

- [ ] **Step 1: Write failing frontend tests for `<UnifiedProse />`**

```js
// web/tests/unified-prose.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { stabilizeStreamingMarkdown, parseCalloutAlert } from "../src/interview/kit/UnifiedProse.tsx";

test("stabilizeStreamingMarkdown auto-closes unclosed triple-backtick code fences", () => {
  const partial = "### 原理\n```python\ndef rrf(k):\n    return 1 / k";
  const stabilized = stabilizeStreamingMarkdown(partial);
  assert.ok(stabilized.endsWith("\n```"));
});

test("parseCalloutAlert recognizes GFM TIP/IMPORTANT/WARNING alerts", () => {
  const res = parseCalloutAlert("[!IMPORTANT]\n量化延迟预算 < 100ms");
  assert.equal(res?.kind, "important");
  assert.match(res?.body ?? "", /100ms/);
});
```

- [ ] **Step 2: Run test to verify failure**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\web; npm.cmd test -- tests/unified-prose.test.mjs`
Expected: FAIL (module not found).

- [ ] **Step 3: Implement `<UnifiedProse />`, `<FigureCanvas />` with Lightbox, and `unifiedProse.css`**
  - Implement 4-tier heading hierarchy (`H2 19px + bottom hairline`, `H3 16.5px`, `H4 15px`, `Body 15px / 1.75`, `max-width: 72ch` with breakout for code/tables/figures).
  - Render GFM alerts (`[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!NOTE]`) as semantic tinted cards with `3px` accent bar.
  - Render code blocks with language top bar + copy state (`复制代码` → `已复制 ✓`), inline `` `code` `` pills with horizontal breathing margin.
  - Restore safe `<img>` rendering inside `<FigureCanvas>` with subtle dot-grid backdrop, centered caption (`图 N · ...`), and Lightbox modal zoom; support `<!-- figure:<id> -->` inline placement for `study-blocks` SVG diagrams.
  - Replace `Reference` in `web/src/interview/library/ui.tsx` so library answers, question details, and study notes all render with identical Antigravity typography.

- [ ] **Step 4: Run frontend unit test, typecheck, and build**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\web; npm.cmd test -- tests/unified-prose.test.mjs; npm.cmd run typecheck`
Expected: PASS, 0 TS errors.

### Task 1.3: Settings 2-Level Secondary Navigation + Multi-Model Pool UI + OAuth & Memory Deletion

**Files:**
- Create: `web/src/interview/settings/ModelsRegistryPanel.tsx`
- Modify: `web/src/interview/InterviewSettings.tsx` (refactor into 4-tab left secondary menu: `models | appearance | account | diagnostics`; delete `记忆与候选审核` card)
- Modify: `web/src/interview/settings/AccountSecuritySection.tsx` (delete all GitHub/Google/WeChat OAuth linking/unlinking UI, imports, and `authApi.identities()` calls; delete duplicate BYOK block merged into `ModelsRegistryPanel`)
- Modify: `web/src/interview/interview.css` (add 2-level sidebar responsive grid)
- Test: `web/tests/settings-v5-ia.test.mjs`

- [ ] **Step 1: Write failing test verifying OAuth removal, Memory card removal, and 4-tab Settings navigation**
- [ ] **Step 2: Implement `ModelsRegistryPanel.tsx` (dual Primary/Fast routing selectors + Provider cards with multi-model checkboxes & capability override pills + Cloud ASR card) and 4-tab `InterviewSettings.tsx`**
- [ ] **Step 3: Run frontend tests + typecheck + build**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\web; npm.cmd test -- tests/settings-v5-ia.test.mjs tests/interview-w2-settings-memory.test.mjs; npm.cmd run typecheck`
Expected: PASS.

---

## Wave 2: Chat Workspace Overhaul (Add Context, 6-Skill Launcher, Model Picker, Empty State, Voice & Pressure Fixes)

**Figma Targets:** `node-id=3:2` (Screen 01) & `node-id=4:2` (Screen 02 Inline Pressure & Reference Cards)

### Task 2.1: Backend Per-Turn Model Override, Structured Context Attachments & Pressure Control Tool

**Files:**
- Modify: `server/app/ai/harness/routing/intent_routing_v1.json` & `web/src/interview/chat/intent_routing_v1.json` (add `pressure_control` rule)
- Modify: `server/app/ai/harness/routing/spec_loader.py` (add `"pressure"` to `AllowedPanelIntent`)
- Modify: `server/app/ai/harness/tools/registry.py` (register `adjust_interviewer_pressure` tool returning structured `pressure_control` card payload)
- Modify: `server/app/api/v1/study_chat.py` (accept optional `model_id`, `active_skill`, `skill_params`, and `context_attachments: list[{kind, ref_id, label, pinned, content_preview}]` on turn submission; persist pinned session contexts)
- Test: `server/tests/test_chat_v5_composer_and_pressure.py`

- [ ] **Step 1: Write failing backend tests for `"调整面试官压力挡位"` routing + `model_id` per-turn selection + `pinned` context persistence**
- [ ] **Step 2: Implement pressure tool/route and `study_chat.py` payload extensions**
- [ ] **Step 3: Verify with isolated backend tests**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\server; python run_isolated_tests.py tests/test_chat_v5_composer_and_pressure.py -q --tb=short`
Expected: PASS.

### Task 2.2: Antigravity Composer (`[+ Add Context]`, `[/ 技能]`, `[Model ▾]`) + Click-Outside Dismissals

**Files:**
- Create: `web/src/interview/chat/AddContextPopover.tsx` (multimodal capability bar, local file/image/ZIP attach, URL attach, internal asset `@` search for questions/projects/exams/JD/notes)
- Create: `web/src/interview/chat/SkillLauncherPopover.tsx` (11 uniform scrollable bar-style Skills: `/mock`, `/grill`, `/exam`, `/sysdesign`, `/star`, `/feynman`, `/postmortem`, `/drill`, `/plan`, `/profile`, `/jd`; zero bottom secondary chips)
- Create: `web/src/interview/chat/ModelPickerButton.tsx` (composer right-side model dropdown with `👁️/📄/🧠` capability badges + image mismatch warning)
- Create: `web/src/interview/chat/InlinePressureCard.tsx` (tactile 3-detent pressure control + interrupt toggle rendered inline in chat stream)
- Create: `web/src/interview/chat/InlineReferenceCard.tsx` (collapsible question reference & rubric card rendered directly below message prose using `<UnifiedProse />`)
- Modify: `web/src/interview/chat/Composer.tsx` (wire `[+]`/`@`, `[/ 技能]`, `[Model ▾]`, mounted `[Skill 胶囊 ×]` + inline quick params strip, context chips with `📌` Pin toggle, document `pointerdown` click-outside dismissal)
- Modify: `web/src/interview/voice/HoldToTalkButton.tsx` (document `pointerdown` outside `.cp-voice-toast` + 5s auto-dismiss for transient voice notices)
- Modify: `web/src/interview/chat/ChatWorkspace.tsx` & `chat.css` (dynamic empty-state hero with live prep capsule + 2×2 core skill bars; render `InlinePressureCard` & `InlineReferenceCard`; remove `完整解析` & `执行轨迹` from `更多 ···`)
- Test: `web/tests/chat-v5-composer-ux.test.mjs`

- [ ] **Step 1: Write failing frontend tests covering click-outside dismissal for Skill/AddContext/Voice toast, multimodal warning on text-only model, 6-Skill bar list with no secondary chips, and inline pressure card rendering**
- [ ] **Step 2: Implement Composer sub-components, voice dismissal fix, dynamic empty state, and inline cards**
- [ ] **Step 3: Run frontend verification**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\web; npm.cmd test -- tests/chat-v5-composer-ux.test.mjs tests/interview-chat.test.mjs; npm.cmd run typecheck`
Expected: PASS.

---

## Wave 3: 3-Layer Progressive Context Engine, Topbar `Prompt 透视` Inspector & Editable Long-Term Memory

**Figma Targets:** `node-id=4:2` (Screen 02 Right Inspector) & `node-id=5:2` (Screen 03 Library 6-Grid & Long-Term Memory)

### Task 3.1: Industrial 3-Layer Context Assembly & `prompt_assembly_snapshot` Recording

**Files:**
- Create: `server/app/ai/harness/context/progressive_assembler.py`
- Modify: `server/app/ai/memory/long_term/budget_assembler.py`
- Modify: `server/app/ai/harness/tools/registry.py` (register Tier-0 read-only pull tools `get_study_plan_status`, `get_competency_gaps`, `get_project_dossier`)
- Modify: `server/app/api/v1/study_chat.py` (wire 3-layer gating; persist `prompt_assembly_snapshot` in message trace metadata)
- Modify: `server/app/api/v1/memory.py` (add `POST /memory` direct create, `PATCH /memory/{id}` inline edit & tier `core`/`long_term` pin toggle, `DELETE /memory/{id}` for short-term eviction & long-term deletion)
- Test: `server/tests/test_progressive_context_assembly.py`

- [ ] **Step 1: Write failing backend tests proving:**
  1. Single-question `coach/explain` turn injects **0 tokens of Study Plan** and logs `study_plan` inside `prompt_assembly_snapshot.skipped_blocks` with positive `saved_tokens`.
  2. `/plan` or `panel_intent == "plan"` turn injects compact `StudyPlanSnapshot` in Layer 1.
  3. Layer 0 prefix hash stays byte-identical across consecutive turns in the same session (KV-cache safe).
  4. Direct Long-Term Memory CRUD (`POST`/`PATCH`/`DELETE`) works without candidate-approval lock.
- [ ] **Step 2: Implement `progressive_assembler.py`, read-only pull tools, and direct memory CRUD**
- [ ] **Step 3: Verify via isolated backend test run**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\server; python run_isolated_tests.py tests/test_progressive_context_assembly.py -q --tb=short`
Expected: PASS.

### Task 3.2: Topbar `Prompt 透视` Context Inspector + Library 6-Grid & `LongTermMemorySection`

**Files:**
- Modify: `web/src/interview/InterviewShell.tsx` & `ChatWorkspace.tsx` (add dedicated topbar `[Prompt 透视]` button; clicking reply trust meta opens inspector pinned to that turn)
- Modify: `web/src/interview/chat/ContextInspector.tsx` (strip `memory`, `reference`, `pressure` tabs; render 2 focused tabs: `Prompt 拼装明细` showing Layer 0 Cache Hit + Layer 1 injected items with short-term evict button + collapsed `按意图智能跳过项`, and `执行轨迹`)
- Create: `web/src/interview/library/LongTermMemorySection.tsx` (category filters, inline edit, pin to Core, delete, `+ 新增记忆`)
- Modify: `web/src/interview/library/Library.tsx` & `Collections.tsx` (restructure into 6 orthogonal modules: `长期记忆`, `经历与项目库`, `我的题库`, `面经素材库`, `学习资料与播客` [dual-tab merging Notes + Podcasts], `评测历史`; redirect `/library/podcasts` cleanly to `/library/materials?tab=podcasts`)
- Test: `web/tests/prompt-inspector-and-memory-library.test.mjs`

- [ ] **Step 1: Write failing frontend tests for 2-tab Prompt Assembly Inspector and 6-module Library with editable Long-Term Memory**
- [ ] **Step 2: Implement ContextInspector refactor, Topbar trigger, Library 6-grid, and `LongTermMemorySection.tsx`**
- [ ] **Step 3: Run frontend tests & typecheck**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\web; npm.cmd test -- tests/prompt-inspector-and-memory-library.test.mjs; npm.cmd run typecheck`
Expected: PASS.

---

## Wave 4: Privacy-First Ephemeral Project Scanner & Async Interview Notes Curation + RL Data Loop

**Figma Target:** `node-id=5:2` (Screen 03 Right Panels: Ephemeral Project Scan & RL Interview Notes)

### Task 4.1: RAM-Only Ephemeral Local File / `.zip` & URL Project Scanner (Zero Raw File Storage)

**Files:**
- Create: `server/app/domains/project/ephemeral_scanner.py` (in-memory `io.BytesIO` PDF/DOCX/MD/ZIP extraction with guaranteed `finally` buffer close/zeroing + GitHub/GitLab/LinkedIn URL & `web_search` scanner; distills structured `ProjectDossier` + Long-Term Memory entries without saving raw files to disk or DB)
- Modify: `server/app/api/v1/projects.py` (add `POST /projects/scan-url`, `POST /projects/scan-ephemeral-upload`, `POST /projects/{id}/resync`)
- Modify: `web/src/interview/library/Collections.tsx` (replace manual project creation form in `Projects` with unified URL scan bar + zero-persistence local drag-drop analyzer + inline summary refinement)
- Test: `server/tests/test_ephemeral_project_scanner.py`

- [ ] **Step 1: Write failing backend test asserting uploaded PDF/ZIP bytes produce a structured `ProjectDossier` and Long-Term Memory while writing ZERO files to upload directories or raw-blob tables**
- [ ] **Step 2: Implement `ephemeral_scanner.py`, API endpoints, and redesigned `Projects` UI**
- [ ] **Step 3: Run isolated backend & frontend tests**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\server; python run_isolated_tests.py tests/test_ephemeral_project_scanner.py -q --tb=short`
Expected: PASS.

### Task 4.2: Async `import_interview_notes` Tool, AI Autonomous Curation & RL Trajectory Loop

**Files:**
- Create: `server/app/models/curation_trace.py` (`CurationDecisionTrace` ORM model)
- Create: `server/alembic/versions/20261207_add_curation_decision_traces.py`
- Create: `server/app/domains/bank/autonomous_curation.py` (contextual `ADMIT | ADAPT | SKIP` evaluator using user projects, long-term memory, target JD, and bank dedup, powered by Fast Model slot; persists full RL tuples)
- Modify: `server/app/api/v1/tasks.py` & `server/app/api/v1/bank.py` (async `POST /tasks/import-interview-notes` accepting drag-drop files, URL, or text → streams progress in `TaskCenter`; `GET /bank/curation/filtered` for 30-day skipped pool; `POST /bank/curation/{trace_id}/feedback` recording `-1` dismiss or `+1` salvage + immediate admission)
- Modify: `server/app/ai/harness/tools/registry.py` (expose non-blocking `import_interview_notes` tool to Chat & Skills)
- Modify: `web/src/interview/library/InterviewNotes.tsx` (remove import batch history table; replace with clean async drag-drop/URL import modal synced to `TaskCenter`, admitted list with AI rationale pill + `不适合我 (RL -1)`, and collapsible 30-day `AI 自动过滤池` with `捞回入库 (RL +1)`)
- Test: `server/tests/test_rl_interview_curation.py`

- [ ] **Step 1: Write failing tests covering async `BackgroundTask` creation, AI `ADMIT/ADAPT/SKIP` trace persistence, `-1` dismiss reward, and `+1` salvage reward admission**
- [ ] **Step 2: Implement model, Alembic migration, `autonomous_curation.py`, async task & chat tool wiring, and rebuilt `InterviewNotes.tsx`**
- [ ] **Step 3: Run isolated backend & frontend verification**
Run: `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\server; python run_isolated_tests.py tests/test_rl_interview_curation.py -q --tb=short`
Expected: PASS.

---

## Wave 5: Competency AI Pre-Generated Target JD + `/plan` Study Plan Skill & Auto-Checkoff Calendar

**Figma Target:** `node-id=6:2` (Screen 04 Competency & Calendar Board)

### Task 5.1: Zero-Blank AI Target JD Synthesis + `/plan` Skill & Auto-Checkoff Hooks

**Files:**
- Modify: `server/app/api/v1/benchmark.py` (when no Target JD exists, auto-synthesize and persist an `origin="ai_synthesized"` Target JD + competency level baseline from `target_role`, Long-Term Memory, and Project Dossiers)
- Modify: `server/app/api/v1/daily_learning_plan.py` (expose calendar grid payload `GET /learning/daily-plan/calendar`, natural-language schedule upsert helper `upsert_study_plan`, and automatic completion hooks invoked when timed exams, practice drills, or retests finish)
- Modify: `server/app/ai/harness/tools/registry.py` (register `upsert_study_plan` & `manage_target_jd` tools for `/plan` and `/jd` Skills)
- Create: `web/src/interview/library/StudyPlanCalendarBoard.tsx` (weekly/monthly calendar grid, countdown + attainment progress bar, one-click overdue reschedule, clickable daily action cards launching linked Chat Skills/Exams)
- Modify: `web/src/interview/library/Competency.tsx` (display AI pre-generated editable Target JD card with zero blank state + mount `StudyPlanCalendarBoard`)
- Test: `server/tests/test_competency_ai_jd_and_plan_calendar.py` & `web/tests/competency-calendar.test.mjs`

- [ ] **Step 1: Write failing tests covering automatic initial Target JD synthesis when workspace has no JD, `/plan` schedule upsert, automatic check-off upon exam completion, and calendar rendering**
- [ ] **Step 2: Implement backend JD synthesis, `/plan` tools + completion hooks, and `StudyPlanCalendarBoard.tsx`**
- [ ] **Step 3: Run full regression verification across backend & frontend**
  - Backend full isolated suite:
    `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\server; python run_isolated_tests.py tests -q --tb=short`
  - Frontend full check:
    `Set-Location D:\agent-interview\.agent-runs\20261207-ux-overhaul\worktree\web; npm.cmd run typecheck; npm.cmd test; npm.cmd run build`
  - Expected: All backend & frontend tests pass, `tsc --noEmit` exits 0, `vite build` succeeds cleanly.
