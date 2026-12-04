# CareerPilot 后端模块化架构重构与巨石拆解 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 彻底解散 `server/app/services/` 单层 134 个文件并净空 `server/app/` 根目录杂项，按 `{api, entrypoints} -> domains -> ai -> platform -> {models, config, db}` 无环分层归位全部 153 个文件，将全部 20 个超 550 行巨石文件拆解至 `<= 550 行`，全量通过隔离测试并同步刷新 `docs/known-issues/index.html` 与 41 篇精讲教程。

**Architecture:** 采用「AI Agent 核心引擎底座（`app/ai/`）+ 七大求职业务域（`app/domains/`）+ 通用平台底座（`app/platform/`）+ 进程装配入口（`app/entrypoints/`）」四层正交架构。通过协议注入与延迟注册剪断现存 4 处底座反向依赖环路；使用基于 `ast` 的精确导入与字符串引用重写器分批迁移源码、197 个测试文件、验收脚本与部署配置，零兼容垫片残留，并由 `server/tests/test_architecture_boundaries.py` 永久锁死依赖方向、包门面契约与单文件 `<= 550 行` 红线。

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 Async, Pydantic v2, Python `ast` / `tokenize`, Ruff, pytest (`server/run_isolated_tests.py`), CareerPilot Unified Tutorials Compiler (`personal/tutorials_builder/build_all.py`).

---

## Task 1: 建立 AST 迁移工具链与架构边界防腐单测

**Files:**
- Create: `.agent-runs/20261204-backend-modular-refactor/tools/ast_migrator.py`
- Create: `server/tests/test_architecture_boundaries.py`
- Create: `server/app/ai/__init__.py`
- Create: `server/app/domains/__init__.py`
- Create: `server/app/platform/__init__.py`
- Create: `server/app/entrypoints/__init__.py`

- [ ] **Step 1: 编写 AST 导入重写与 `monkeypatch` 审计工具**

在 `.agent-runs/20261204-backend-modular-refactor/tools/ast_migrator.py` 实现两个核心命令：
1. `audit <old_mod>`：扫描 `server/`、`deploy/`、`scripts/` 中所有对 `<old_mod>` 的 `ImportFrom`、字符串字面量引用及 `monkeypatch.setattr(alias, "attr", ...)` 目标属性列表，供拆解大文件前核对命名空间契约。
2. `rewrite <mapping_json>`：按模块映射表（支持整模块搬迁 `old_mod -> new_mod` 及符号级分流 `old_mod:symbol -> new_submod`）批量精确改写全仓 Python 导入语句与模块路径字符串，并调用 `ruff check --select I --fix` 保持导入排序一致。

```python
#!/usr/bin/env python3
"""Deterministic AST import rewriter and monkeypatch target auditor."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
SCAN_DIRS = [
    ROOT / "server" / "app",
    ROOT / "server" / "tests",
    ROOT / "server" / "acceptance",
    ROOT / "deploy",
    ROOT / "scripts",
]


def iter_py_files() -> list[Path]:
    files: list[Path] = []
    for d in SCAN_DIRS:
        if d.exists():
            files.extend(p for p in d.rglob("*.py") if "__pycache__" not in p.parts and ".venv" not in p.parts)
    files.extend(p for p in (ROOT / "server").glob("*.py"))
    return sorted(set(files))


def audit_module(target_mod: str) -> dict:
    short_name = target_mod.rsplit(".", 1)[-1]
    parent_pkg = target_mod.rsplit(".", 1)[0]
    patched_attrs: dict[str, list[str]] = {}
    symbol_imports: dict[str, int] = {}
    string_hits: list[tuple[str, str]] = []

    for path in iter_py_files():
        raw = path.read_text(encoding="utf-8-sig")
        for m in re.finditer(rf"['\"]({re.escape(target_mod)}(?:\.[A-Za-z0-9_]+)*)['\"]", raw):
            string_hits.append((str(path.relative_to(ROOT)), m.group(1)))
        try:
            tree = ast.parse(raw)
        except SyntaxError:
            continue
        aliases: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == parent_pkg:
                    for a in node.names:
                        if a.name == short_name:
                            aliases.add(a.asname or a.name)
                elif node.module == target_mod:
                    for a in node.names:
                        symbol_imports[a.name] = symbol_imports.get(a.name, 0) + 1
        if aliases:
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr == "setattr" and len(node.args) >= 2:
                        first, second = node.args[0], node.args[1]
                        if isinstance(first, ast.Name) and first.id in aliases and isinstance(second, ast.Constant):
                            attr = str(second.value)
                            patched_attrs.setdefault(attr, []).append(str(path.relative_to(ROOT)))
    return {"module": target_mod, "symbol_imports": symbol_imports, "patched_attrs": patched_attrs, "string_hits": string_hits}
```

- [ ] **Step 2: 编写 `server/tests/test_architecture_boundaries.py` 架构防腐门禁测试**

```python
"""Static architecture boundary tests: DAG layering, file size <= 550L, and package facades."""
from __future__ import annotations

import ast
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent / "app"
MAX_FILE_LINES = 550

FORBIDDEN_PREFIXES: dict[str, tuple[str, ...]] = {
    "platform": ("app.ai", "app.domains", "app.api", "app.entrypoints"),
    "ai": ("app.domains", "app.api", "app.entrypoints"),
    "domains": ("app.api", "app.entrypoints"),
}

MANAGED_TOP_PACKAGES = ("platform", "ai", "domains", "entrypoints")


def _iter_managed_py_files() -> list[Path]:
    out: list[Path] = []
    for pkg in MANAGED_TOP_PACKAGES:
        base = APP_ROOT / pkg
        if base.exists():
            out.extend(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)
    return sorted(out)


def test_acyclic_layer_dependencies() -> None:
    violations: list[str] = []
    for py_file in _iter_managed_py_files():
        rel = py_file.relative_to(APP_ROOT)
        top_layer = rel.parts[0]
        banned = FORBIDDEN_PREFIXES.get(top_layer, ())
        if not banned:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                mod = node.module
                if any(mod == b or mod.startswith(f"{b}.") for b in banned):
                    violations.append(f"{rel} imports forbidden {mod}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    mod = alias.name
                    if any(mod == b or mod.startswith(f"{b}.") for b in banned):
                        violations.append(f"{rel} imports forbidden {mod}")
    assert not violations, "Layer dependency violations:\n" + "\n".join(violations)


def test_managed_files_respect_line_ceiling() -> None:
    oversized: list[str] = []
    for py_file in _iter_managed_py_files():
        line_count = len(py_file.read_text(encoding="utf-8").splitlines())
        if line_count > MAX_FILE_LINES:
            oversized.append(f"{py_file.relative_to(APP_ROOT)}: {line_count} lines > {MAX_FILE_LINES}")
    assert not oversized, "Files exceeding 550-line ceiling:\n" + "\n".join(oversized)


def test_subpackage_init_has_docstring_and_all() -> None:
    missing: list[str] = []
    for pkg in MANAGED_TOP_PACKAGES:
        base = APP_ROOT / pkg
        if not base.exists():
            continue
        for init_file in sorted(base.rglob("__init__.py")):
            sibling_pys = [p for p in init_file.parent.glob("*.py") if p.name != "__init__.py"]
            child_pkgs = [d for d in init_file.parent.iterdir() if d.is_dir() and (d / "__init__.py").exists()]
            if not sibling_pys and not child_pkgs:
                continue
            tree = ast.parse(init_file.read_text(encoding="utf-8"))
            if not ast.get_docstring(tree):
                missing.append(f"{init_file.relative_to(APP_ROOT)} missing module docstring")
            has_all = any(
                isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "__all__" for t in n.targets)
                for n in tree.body
            )
            if not has_all:
                missing.append(f"{init_file.relative_to(APP_ROOT)} missing explicit __all__")
    assert not missing, "Package facade contract violations:\n" + "\n".join(missing)
```

- [ ] **Step 3: 创建四大顶层包 `__init__.py` 并运行边界单测验证通过**

运行命令：
`d:\agent-interview\server\.venv\Scripts\python.exe run_isolated_tests.py tests/test_architecture_boundaries.py -q`
预期结果：`3 passed` 且 `ruff check app tests` 退出码为 `0`。

---

## Task 2: Wave 1A — 迁移 `app/platform/` 通用平台与安全底座（26 个原文件 + 拆解 `auth_accounts.py`）

**Files:**
- Move & Refactor into `server/app/platform/i18n/`: `i18n.py` → `core.py`, `generation_i18n.py` → `generation.py`
- Move & Refactor into `server/app/platform/runtime/`: `input_contracts.py`, `readiness.py`, `lease_execution.py`, `recovery_control.py`, `api_rate_limits.py` → `rate_limits.py`, `failure_signals.py`
- Move & Refactor into `server/app/platform/security/`: `model_outbound.py` → `outbound.py`, `feedback_delivery.py`
- Move & Refactor into `server/app/platform/documents/`: `document_policy.py` → `policy.py`, `document_runner.py` → `runner.py`（更新内部子进程入口字符串为 `"app.platform.documents.worker"`）, `document_worker.py` → `worker.py`, `text_extract.py`
- Move & Refactor into `server/app/platform/repos/`: `github_repo.py` → `github_read.py`, `github_publish.py` → `github_write.py`, `gitcode_repo.py` → `gitcode_read.py`, `repo_transport.py` → `transport.py`, `repository_credentials.py` → `credentials.py`
- Move & Refactor into `server/app/platform/workspace/`: `workspaces.py` → `setup.py`, `native_workspace_transfer.py` → `transfer.py`
- Split & Migrate `auth_accounts.py` (631L) + Auth siblings into `server/app/platform/auth/`:
  - `security.py`（原 `auth_security.py`）
  - `local_credentials.py`、`secret_storage.py`、`oauth.py`（原 `oauth_providers.py`）
  - 将 `auth_accounts.py` 按职责拆为 `registration.py`（注册、原子首任 Owner 认领、工作空间分配）、`sessions.py`（登录、会话校验、登出、设备会话列表）、`recovery.py`（恢复码生成、核验与密码重置），在 `platform/auth/__init__.py` 聚合导出。

- [ ] **Step 1: 迁移 `i18n`、`runtime`、`security`、`documents`、`repos`、`workspace` 六个子包并重写全仓引用**
- [ ] **Step 2: 审计并拆解 `auth_accounts.py`（631 行 → 3 个 `< 280 行` 模块），迁移 `platform/auth/` 全家桶**
- [ ] **Step 3: 运行 `ruff`、架构门禁与平台相关隔离测试集**

运行命令：
```powershell
Push-Location d:\agent-interview\server
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe run_isolated_tests.py tests/test_architecture_boundaries.py tests/test_auth_accounts.py tests/test_oauth_providers.py tests/test_model_outbound_policy.py tests/test_h4_bounded_document_parsing.py tests/test_api_rate_limits.py tests/test_backup_recovery.py -q
Pop-Location
```
预期结果：全部 PASS，且 `platform/` 下无任何文件超过 550 行、无任何向 `ai/` 或 `domains/` 的反向导入。

---

## Task 3: Wave 1B — 迁移 `app/entrypoints/` 进程装配层与同步部署配置（9 个原文件 + 拆解 `project_worker.py`）

**Files:**
- Split & Migrate `server/app/project_worker.py` (608L) → `server/app/entrypoints/workers/project_worker/{lifecycle.py, dispatchers.py, loop.py, __init__.py, __main__.py}`
- Move `server/app/alert_worker.py` → `server/app/entrypoints/workers/alert_worker.py`
- Move `server/app/seed.py` → `server/app/entrypoints/seed.py`
- Move `server/app/tenant_init.py` → `server/app/entrypoints/tenant_init.py`
- Move `server/app/personal_startup.py` → `server/app/entrypoints/personal_startup.py`
- Move `server/app/showcase*.py` (4 files) → `server/app/entrypoints/showcase/{__init__.py, __main__.py, runner.py, questions.py, study.py, training.py}`
- Modify CLI references in:
  - `server/Dockerfile` (`python -m app.entrypoints.seed`)
  - `docker-compose.yml` (`python -m app.entrypoints.workers.project_worker`)
  - `deploy/start-personal.ps1`、`deploy/personal-processes.ps1`、`deploy/handoff-project-worker.py`、`deploy/tenant/runtime.py`
  - `scripts/agent/candidate_delivery.py`、`server/acceptance/*`、`server/tests/test_personal_startup.py`、`server/tests/test_f4_graceful_drain.py`、`server/tests/test_autopilot_operations.py`、`server/tests/test_alert_delivery.py`

- [ ] **Step 1: 审计 `project_worker.py` 的全部测试补丁与符号导入，将其拆解为 `lifecycle.py`、`dispatchers.py`、`loop.py`、`__main__.py`**
- [ ] **Step 2: 迁移 `alert_worker`、`seed`、`tenant_init`、`personal_startup`、`showcase` 并同步更新 Docker/PS1/验收脚本**
- [ ] **Step 3: 验证 `server/app/` 根目录仅剩 `main.py`、`public_main.py`、`config.py`、`db.py`（及待下一波迁入 `ai/telemetry` 的 `observability.py`、`alert_mail.py`）并跑通启动与 Worker 测试**

运行命令：
```powershell
Push-Location d:\agent-interview\server
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe run_isolated_tests.py tests/test_architecture_boundaries.py tests/test_personal_startup.py tests/test_f4_graceful_drain.py tests/test_autopilot_operations.py -q
Pop-Location
```

---

## Task 4: Wave 2A — 重构 `app/ai/llm/`、`app/ai/rag/`、`app/ai/memory/` 并剪断反向耦合

**Files:**
- `server/app/ai/llm/`:
  - `dialect.py`、`stream.py`（将原从 `project_autopilot_sources` 导入的纯文本脱敏函数下沉至 `platform/security/` 以消除向 `domains/project` 的耦合）、`presets.py`、`endpoint_config.py`、`structured_output.py`
  - `billing/{pricing.py, ledger.py, __init__.py}`（拆解 599 行 `private_model_billing.py`）
  - `prompts/{fingerprint.py, models.py, registry.py, __init__.py}`（拆解 916 行 `prompt_registry.py`，采用注册表反转，将 18 个业务 Prompt 汇总表抽离至 `app/domains/prompt_catalog.py`）
  - `adapter/{types.py, config_store.py, messages.py, client.py, __init__.py}`（拆解 1025 行 `llm.py`）
- `server/app/ai/rag/`:
  - 将 1641 行 `hybrid_rag.py` 拆解为 `chunking.py`、`lexical.py`、`vector.py`、`rerank.py`、`pipeline.py`、`__init__.py`；将题库与伴学专属上下文查询解耦回业务层适配器。
- `server/app/ai/memory/`:
  - `short_term/{pinned_facts.py, rolling_summary.py, shrink_refit.py, __init__.py}`（拆解 619 行 `context_memory.py`）
  - `long_term/{slots.py, conflict.py, ranking.py, budget_assembler.py, __init__.py}`（拆解 641 行 `memory_context.py` + 合并 `memory_ranking.py`，将各业务域记忆查询抽至 `domains/study/memory_federation.py`）

- [ ] **Step 1: 重构 `ai/llm/` 全套网关、账本、Prompt 注册表反转与 `AgentAdapter` 拆解，验证网关/流式/账本/Prompt 测试全绿**
- [ ] **Step 2: 拆解 1641 行 `hybrid_rag.py` 为 `ai/rag/` 五子模块并剥离业务语料耦合，验证 RAG 全部单测全绿**
- [ ] **Step 3: 拆解 `context_memory.py` 与 `memory_context.py` 为 `ai/memory/{short_term,long_term}` 并剥离业务记忆表耦合，验证 C2/C5 记忆测试全绿**

运行命令：
```powershell
Push-Location d:\agent-interview\server
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe run_isolated_tests.py tests/test_architecture_boundaries.py tests/test_prompt_registry.py tests/test_llm_stream_transport.py tests/test_llm_stream_deadlines.py tests/test_private_model_billing.py tests/test_hybrid_rag_a1.py tests/test_memory_c5.py tests/test_c2_context_memory.py -q
Pop-Location
```

---

## Task 5: Wave 2B — 重构 `app/ai/harness/`、`app/ai/eval/`、`app/ai/telemetry/` 完成 AI 引擎底座闭环

**Files:**
- `server/app/ai/harness/`:
  - `context/{token_counter.py, masking.py, untrusted_envelope.py, __init__.py}`
  - `workflow/{session_mode.py, mock_graph.py, project_graph.py, __init__.py}`（拆解 519 行 `conditional_workflow.py`）
  - `routing/{spec_loader.py, rule_tier.py, vector_tier.py, flash_tier.py, router.py, __init__.py}`（拆解 733 行 `intent_router.py`）
  - `tools/{registry.py, hitl.py, __init__.py}`（从 570 行 `agent_tools.py` 与 601 行 `hitl_tools.py` 提炼纯引擎底座；领域工具迁入 `domains/study/agent_tools/` 与 `domains/learning/hitl_proposals.py`）
  - `loop/{budget.py, react.py, __init__.py}`（原 `agent_react.py`，通过 `toolset` 协议注入工具而非硬编码导入业务工具）
- `server/app/ai/eval/`:
  - `rubric_judge.py`、`shadow_runner.py`、`__init__.py`（抽离自 `llm_judge.py` 与 `shadow_judge.py`，测评专属 Rubric 对接放入 `domains/assessment/grading/`）
- `server/app/ai/telemetry/`:
  - `tracing.py`、`metrics.py`、`diagnostics.py`、`http_middleware.py`（原 `app/observability.py`）
  - `alerts/{config.py, observers.py, incidents.py, transport.py, mail.py, __init__.py}`（更新内部 `"app.alert_mail"` 为 `"app.ai.telemetry.alerts.mail"`）
  - `analytics/{collectors.py, aggregations.py, evaluators.py, reports.py, __init__.py}`（拆解 1039 行 `dev_telemetry.py`）

- [ ] **Step 1: 落地 `ai/harness/{context,workflow,routing,tools,loop}` 五大控制面子模块并完成工具注册解耦**
- [ ] **Step 2: 落地 `ai/eval/` 与 `ai/telemetry/`（含拆解 1039 行 `dev_telemetry.py` 及迁入 `observability.py`、`alert_mail.py`）**
- [ ] **Step 3: 运行架构门禁与 AI 控制面/评测/遥测测试集，确认 `app/ai/` 100% 零业务导入且全部单文件 `<= 550L`**

运行命令：
```powershell
Push-Location d:\agent-interview\server
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe run_isolated_tests.py tests/test_architecture_boundaries.py tests/test_b1_bounded_react.py tests/test_k2_hitl_tools.py tests/test_b2_intent_router.py tests/test_b3_b4_workflow.py tests/test_d5_shadow_judge.py tests/test_dev_telemetry.py tests/test_alert_delivery.py -q
Pop-Location
```

---

## Task 6: Wave 3A — 迁移业务域 `podcast`、`public`、`learning`、`bank`、`project` 并拆解域内巨石文件

**Files:**
- `server/app/domains/podcast/`: `content.py`（更新 `podcast_jobs` 中字符串引用）、`jobs.py`、`library.py`、`voice.py`
- `server/app/domains/public/`: `coach/{turns.py, session.py, __init__.py}`（拆解 521 行 `public_coach.py`）、`identity.py`、`library_extract.py`、`library_presets.py`、`model_gateway.py`、`native_runtime.py`、`asset_pipeline.py`、`content_validation.py`
- `server/app/domains/learning/`: `loop.py`、`feedback/{activity.py, submission.py, __init__.py}`（拆解 546 行 `learning_feedback.py`）、`exposure.py`、`memory.py`、`task_memory.py`、`planner.py`、`daily_plan.py`、`personal_daily_plan.py`、`sprint_curriculum.py`、`evolution.py`、`hitl_proposals.py`
- `server/app/domains/bank/`: `answer_gen/{prompts.py, validator.py, generator.py, __init__.py}`（拆解 705 行 `answer_gen.py`）、`practice.py`、`review_actions.py`、`review_memory.py`、`experienced_pack.py`、`starter_pack.py`、`question_generation.py`、`question_review.py`、`import_text.py`、`rewrite.py`、`selection.py`、`taxonomy.py`、`benchmark_jd.py`、`tenant_standard.py`
- `server/app/domains/project/`: `autopilot/{config.py, sources.py, dag.py, static_stages.py, model_stages.py, synthesis.py, runner.py, __init__.py}`（拆解 1181 行 `project_autopilot_engine.py`）、`deep_analysis.py`、`static_analyzer.py`、`jobs.py`、`stage_splits.py`、`run_compatibility.py`、`scheduler.py`、`sources.py`、`practice.py`、`candidates.py`、`claim_registry.py`、`context.py`、`assessment_freeze.py`、`memory.py`、`report_i18n.py`、`prompts.py`

- [ ] **Step 1: 迁移 `podcast`、`public`、`learning` 三个业务域并跑通对应测试**
- [ ] **Step 2: 迁移 `bank` 业务域并拆解 705 行 `answer_gen.py`，跑通题库与出题测试**
- [ ] **Step 3: 迁移 `project` 业务域并拆解 1181 行 `project_autopilot_engine.py`，跑通项目分析与阶段 DAG 测试**

---

## Task 7: Wave 3B — 迁移高复杂度业务域 `assessment` 与 `study` 并拆解最后 6 个巨石文件

**Files:**
- `server/app/domains/assessment/`:
  - `worker/{outbox.py, rule_grader.py, publisher.py, executor.py, __init__.py}`（拆解 910 行 `assessment_worker.py`）
  - `exams/{schemas.py, builder.py, live_generator.py, submission.py, __init__.py}`（拆解 1405 行 `interview_exam.py`）
  - `live_tasks/{planner.py, scanner.py, runner.py, task_center.py, __init__.py}`（拆解 2079 行 `live_exam_tasks.py`）
  - `grading/{scorer.py, cache.py, open_judge.py, shadow_service.py, __init__.py}`
  - `jobs.py`、`rubric.py`、`versions.py`、`competency.py`、`retest_targets.py`、`followup.py`
- `server/app/domains/study/`:
  - `project_evidence/{checkout_reader.py, excerpt_builder.py, matcher.py, __init__.py}`（拆解 618 行 `study_project_evidence.py`）
  - `teaching_tools/{schemas.py, diagrams.py, interactive_cards.py, registry.py, __init__.py}`（拆解 953 行 `study_teaching_tools.py`）
  - `chat/{capacity.py, channels.py, budget.py, orchestrator.py, persistence.py, service.py, __init__.py}`（拆解全库最大 2230 行 `study_chat.py`）
  - `agent_tools/`、`memory_federation.py`、`context_snapshot.py`、`evidence_search.py`、`blocks.py`、`routing_policy.py`、`teaching_strategy.py`、`seven_step_teaching.py`、`answer_guides.py`、`notes.py`、`note_store.py`、`practice.py`、`conversation_questions.py`、`mock_interview.py`、`interview_workflow.py`

- [ ] **Step 1: 迁移 `domains/assessment/`，逐个审计并拆解 `assessment_worker.py`（910L）、`interview_exam.py`（1405L）、`live_exam_tasks.py`（2079L），跑通评分与考场测试**
- [ ] **Step 2: 迁移 `domains/study/`，逐个审计并拆解 `study_project_evidence.py`（618L）、`study_teaching_tools.py`（953L）、`study_chat.py`（2230L），跑通伴学对话与教练流式测试**

---

## Task 8: Wave 4 — 删除 `app/services/`、全量隔离测试回归与看板/精讲教程全站同步

**Files:**
- Delete: `server/app/services/`（整个目录彻底清空删除）
- Modify: `server/tests/test_architecture_boundaries.py`（追加断言：`not (APP_ROOT / "services").exists()` 且全仓零 `"app.services"` 引用；校验 `app/` 根目录仅剩 `main.py`、`public_main.py`、`config.py`、`db.py`）
- Modify: `KNOWN_ISSUES.md`、`personal/tutorials_builder/source_snapshot/KNOWN_ISSUES.md`、`personal/tutorials_builder/items_parsed.json`
- Modify: `personal/tutorials_builder/part_*.py`、`personal/tutorials_builder/specs_*.py`、`personal/tutorials_builder/site_renderer.py`（确保读取最新 `KNOWN_ISSUES.md` 并对齐新模块路径、拆分后的真实源码行号区间与四层架构描述）
- Modify: `scripts/wave4_tutorials/*.py`、`scripts/build_wave4_reports.py`、`docs/known-issues/WAVE*_STUDY_GUIDE.md`、`docs/architecture.html`、`docs/dev-standards.md`、`docs/design-patterns-map.md`、`docs/agent/workflow.md`
- Regenerate: `docs/known-issues/index.html`、`docs/known-issues/timeline.html`、`docs/known-issues/tutorials/*.html`（41 篇）、`docs/known-issues/STUDY_GUIDE.md`、`docs/known-issues/reports/wave4/*.html`

- [ ] **Step 1: 删除 `server/app/services/`，加固 `test_architecture_boundaries.py` 终态门禁，执行 `ruff check app tests` 与后端全量 197 个测试文件隔离回归（`python run_isolated_tests.py tests -q --tb=short`）及前端 `npm test` + `npm run typecheck`**
- [ ] **Step 2: 编写路径与行号映射同步脚本，更新 `KNOWN_ISSUES.md`、`personal/tutorials_builder/` 全部章节规格、`wave4` 教程/报告及架构文档**
- [ ] **Step 3: 运行 `python personal/tutorials_builder/build_all.py` 重新编译全站教程与双视图 `index.html`，并运行文档路径真值校验脚本（断言 `app/services` 残留为 `0` 且引用的全部 `server/app/.../*.py` 路径 100% 存在）**
- [ ] **Step 4: 将完整重构与验证回执写入 `.agent-runs/20261204-backend-modular-refactor/delivery-report.md`**
