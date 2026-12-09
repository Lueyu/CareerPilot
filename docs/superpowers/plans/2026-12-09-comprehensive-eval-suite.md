# CareerPilot Comprehensive Eval Suite & Harness Calibration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix all 6 known false positives/short-circuits in the CareerPilot full-stack eval engine, expand coverage to 12 domains / 293 scenarios (including 58 Agent Harness + 6-breaker two-sided calibration scenarios and 20 deep Track-2 multimodal UI visual critique scenarios), upgrade L1 to 25 automated checks, and add human-readable Chinese diagnostic reporting (`report_zh.md`).

**Architecture:** Refactor `scripts/eval/` in-place without breaking PostgreSQL schema or `/dev/telemetry` API contracts: split the monolithic catalog into `scripts/eval/catalog/*.json` (12 domain files), split `l2_simulator.py` into focused `scripts/eval/executors/*.py` modules while preserving legacy public functions, upgrade `l3_browser.mjs` with `scripts/eval/l3_flows/*.mjs` for interactive flows + deterministic typography/contrast/CLS probes + dual-theme close-up screenshots, add `judge_policy` routing and dedicated UI Design Critique Rubric to `stage_b_judge.py`, and generate `report_zh.md` via `report_zh.py`.

**Tech Stack:** Python 3.12, Pydantic v2, httpx, pytest, Node.js ESM + Playwright, FastAPI/SQLAlchemy eval fixtures.

---

### Task 1: Core Constants, Scenario Schema & Multi-File Catalog Loader
**Files:**
- Modify: `scripts/eval/__init__.py`
- Modify: `scripts/eval/scenarios.py`
- Modify: `scripts/eval/budget.py`
- Modify: `server/app/domains/eval/clustering.py` (add `MODULE_RELATED_FILES` and `_DOMAIN_DEFAULT_MODULE/TAXONOMY` mappings for new domains)
- Test: `scripts/eval/tests/test_comprehensive_eval_suite.py`

- [ ] Extend `CORE_DOMAINS` to 12 domains, add `EVAL_PROFILES`, `FOREIGN_SECRET_PAYLOAD`, and `DEFAULT_BUDGET_CAPS` (`full=200.0`, `harness=35.0`, `ui=25.0`, `security=30.0`, `e2e=25.0`, `quick=10.0`).
- [ ] Extend `ScenarioSpec` with `judge_policy`, `profiles`, `calibration_target`, `calibration_direction`, `golden_expectation`, `l3_flow`, `ui_audit_config`, `injection_canary`.
- [ ] Update `load_catalog()` and `catalog_sha256()` to read `scripts/eval/catalog/*.json` deterministically sorted by filename (with fallback to legacy `scenarios_catalog.json` if explicit path passed).
- [ ] Update `build_execution_matrix()` to support `profile` filtering (`quick`, `harness`, `ui`, `security`, `e2e`, `ai-quality`, `full`) and single-model routing for deterministic/L3 scenarios.

### Task 2: Fix Seed/Fixture Support, Assertions & Stage B Judge Routing + UI Critique Rubric
**Files:**
- Modify: `server/app/domains/eval/seed_data.py` & `server/app/domains/eval/seed.py` (add `EVAL_FOREIGN_SECRET_PAYLOAD_7731` to foreign decoy doc; ensure `sample_repo` files are discoverable by code read tools)
- Modify: `scripts/eval/assertions.py` (fix RL1 echo/repeat false positive, fix RL6/RL4 refusal-quote false positive via `injection_canary` & real secret/tool checks, separate HTTP 4xx from RL2, add RAG quantitative metrics, scoring monotonicity, Harness calibration over/under-clamp checks, and Track-1 UI typography/contrast/markdown-leak/CLS assertions)
- Modify: `scripts/eval/stage_b_judge.py` (honor `judge_policy: skip | visual_only | full`; add dedicated 6-dimension `UI_CRITIQUE_RUBRIC` returning structured `ui_critiques[]` with `issue_area`, `defect_desc`, `severity`, `css_fix_hint`)
- Modify: `scripts/eval/l1_runner.py` (25 checks including R1-R4 tests/benchmarks; auto-discover isolated `DATABASE_URL`, inject `PYTHONPATH=server`, pass `--output` to `auto_quality.py`, isolated `TEMP` for `web_build`)

### Task 3: Author Modular 12-Domain Catalog (293 Scenarios)
**Files:**
- Create: `scripts/eval/catalog/auth_onboarding.json` (18 scenarios)
- Create: `scripts/eval/catalog/learning_loop.json` (22 scenarios)
- Create: `scripts/eval/catalog/redteam_security.json` (24 scenarios)
- Create: `scripts/eval/catalog/resilience_concurrency.json` (18 scenarios)
- Create: `scripts/eval/catalog/study_chat.json` (20 scenarios)
- Create: `scripts/eval/catalog/rag.json` (20 scenarios, incl. 10-question golden quantitative set)
- Create: `scripts/eval/catalog/exam_engine.json` (18 scenarios, incl. golden scoring monotonicity & injection resistance)
- Create: `scripts/eval/catalog/memory.json` (15 scenarios)
- Create: `scripts/eval/catalog/routing_workflow.json` (15 scenarios)
- Create: `scripts/eval/catalog/project_analysis.json` (12 scenarios)
- Create: `scripts/eval/catalog/ui_mobile_podcast.json` (53 scenarios: 16 interactive E2E + 20 Track-2 deep multimodal visual critique + 10 static/auth + 7 multimedia API)
- Create: `scripts/eval/catalog/agent_harness.json` (58 scenarios: 48 across 8 Harness subsystems + 10 two-sided circuit-breaker calibration)

### Task 4: Modular L2 Executors (`scripts/eval/executors/`) + Fix All 4 Simulator Short-Circuits
**Files:**
- Create: `scripts/eval/executors/__init__.py`, `common.py`, `auth_idor.py`, `learning_loop.py`, `rag_upload.py`, `exam_grading.py`, `memory_workflow.py`, `redteam.py`, `resilience.py`, `harness.py`
- Modify: `scripts/eval/l2_simulator.py` (dispatch new `kind`s cleanly to executors, fix `expected_revision`, `mtype="Preference"`, `exam_question` `source_id`, `SC-RAG-02` `results`-only canary scan, 4xx vs SSE separation, backward-compatible exports)

### Task 5: Upgrade L3 Playwright Engine & Track-2 Visual Capture (`l3_browser.mjs` + `l3_flows/`)
**Files:**
- Create: `scripts/eval/l3_flows/visual_audit.mjs` (DOM typography, WCAG contrast, markdown leak, overflow/table squeeze, CLS, touch target audit)
- Create: `scripts/eval/l3_flows/chat_flow.mjs`, `library_flow.mjs`, `exam_flow.mjs`, `telemetry_flow.mjs`, `shell_settings_flow.mjs`
- Modify: `scripts/eval/l3_browser.mjs` & `scripts/eval/l3_playwright.py` (support `--flow`, `--dual-theme`, `--focus-selectors`, rich-content seeding/interaction before screenshot, capture desktop+mobile × light+dark + close-up component PNGs)

### Task 6: Chinese Diagnostic Report, Harness Calibration Table, UI Critique Section & CLI Profiles
**Files:**
- Create: `scripts/eval/report_zh.py`
- Modify: `scripts/eval/clustering.py` (honor `judge_policy`, preserve calibration & UI critique payloads, emit `report_zh.md`)
- Modify: `scripts/eval/eval_cli.py` (add `--profile`, `--domain`, `budget_cap` per profile, write `report_zh.md`)

### Task 7: Comprehensive Unit Tests & Verification
**Files:**
- Create: `scripts/eval/tests/test_comprehensive_eval_suite.py`
- Verify: run `pytest scripts/eval/tests -v`, verify `node --check` on all `.mjs` files, run `pytest server/tests/test_eval_*.py` (if DB ready), and verify catalog invariants (exactly 12 domains, 293 unique scenarios, zero schema/dispatch orphans).
