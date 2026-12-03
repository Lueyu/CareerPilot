# CareerPilot 子项目 A：云端多租户与三求职空间物理隔离 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 彻底修复云端新注册账号串读他人数据与越权调用实例密钥的 P0 安全漏洞，实现「单账号最多 3 个自有求职 Workspace + 跨账号 100% 物理隔离 + 显式 `API_TOKEN` 认领 Owner + 账号级共享模型日预算防刷 + 前后端缓存与存储命名空间隔离 + 云端存量库无损归位脚本」。

**Architecture:** 在数据库层为 `workspaces` 增加 `owner_account_id` 与 `industry_key`，为 `auth_accounts` 增加正交 `account_tier`，为 `private_model_calls` 增加 `account_id` 汇总共享配额，为 `assessment_judge_cache` 增加 `workspace_id`；在服务与路由层收口 `deps.get_workspace`（封死跨租户访问与 `demo` 写入）、`visible_question_workspace_clause`（清零非 `demo` 空间的 `workspace_id IS NULL` 混入）与 `AgentAdapter`（提前绑定 `trace.workspace_id` 并 Fail-Closed 校验 Owner/共享开关）；在前端按 `accountId:workspaceSlug` 强制重挂载状态树并升级三空间切换器与 Owner 认领卡。

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 Async, PostgreSQL 16, React 18, TypeScript, Vitest, Pytest (`run_isolated_tests.py`).

---

### Task 1: 数据库模型、幂等迁移、显式认领 Owner 与单账号 3 空间门禁

**Files:**
- Modify: `server/app/models/workspace.py`
- Modify: `server/app/models/auth.py`
- Modify: `server/app/models/private_model.py`
- Modify: `server/app/models/assessment.py`
- Create: `server/migrations/20261203_tenant_workspace_isolation.sql`
- Modify: `server/app/services/auth_accounts.py`
- Modify: `server/app/api/deps.py`
- Modify: `server/app/api/v1/auth.py`
- Modify: `server/app/api/v1/settings.py`
- Modify: `server/tests/test_unified_auth.py`
- Create: `server/tests/test_cloud_tenant_isolation.py`

- [ ] **Step 1: 编写失败测试（覆盖首注册不抢占 `personal`、`claim-owner`、单账号最多 3 空间、Owner 不可跨租户读他人空间、`demo` 全员只读、`/settings/overview` 脱敏）**
- [ ] **Step 2: 运行 `run_isolated_tests.py tests/test_cloud_tenant_isolation.py` 确认按预期 RED 失败**
- [ ] **Step 3: 实现模型扩展、幂等 SQL 迁移、`claim-owner`、3 空间增删查切与严格 `deps.get_workspace` 守卫**
- [ ] **Step 4: 运行 `test_cloud_tenant_isolation.py` 与 `test_unified_auth.py` 确认全部 GREEN 通过并提交**

### Task 2: 零外源公共题库混入、LLM/仓库凭据 Fail-Closed 门禁、账号级共享配额与判分缓存隔离

**Files:**
- Modify: `server/app/services/bank_practice.py`
- Modify: `server/app/api/v1/bank.py`
- Modify: `server/app/api/v1/exams.py`
- Modify: `server/app/api/v1/podcasts.py`
- Modify: `server/app/api/v1/project_dossier.py`
- Modify: `server/app/api/v1/question_generation.py`
- Modify: `server/app/api/v1/retest_mappings.py`
- Modify: `server/app/services/hybrid_rag.py`
- Modify: `server/app/services/interview_exam.py`
- Modify: `server/app/services/podcast_library.py`
- Modify: `server/app/services/podcast_content.py`
- Modify: `server/app/services/question_review.py`
- Modify: `server/app/services/selection.py`
- Modify: `server/app/services/study_chat_context.py`
- Modify: `server/app/services/study_practice.py`
- Modify: `server/app/services/teaching.py`
- Modify: `server/app/services/learning_exposure.py`
- Modify: `server/app/services/evolution.py`
- Modify: `server/app/services/llm.py`
- Modify: `server/app/services/private_model_billing.py`
- Modify: `server/app/services/answer_gen.py`
- Modify: `server/app/services/llm_judge.py`
- Modify: `server/app/services/grading_cache.py`
- Modify: `server/app/services/assessment_worker.py`
- Modify: `server/app/services/repository_credentials.py`
- Modify: `server/app/services/gitcode_repo.py`
- Modify: `server/tests/test_cloud_tenant_isolation.py`

- [ ] **Step 1: 编写失败测试（新账号题库/检索/播客/组卷 0 外部 `NULL` 题混入；`llm_sharing=False` 时播客/面经解析/教学/判分绝不蹭用 Owner 密钥；删建第 2/3 子空间不重置 `account_id` 当日共享额度；判分缓存跨工作区不命中）**
- [ ] **Step 2: 运行测试确认 RED 失败**
- [ ] **Step 3: 收口 `visible_question_workspace_clause`、提前绑定 `trace.workspace_id`、将 `_effective_for_workspace` 改为 Fail-Closed、按 `account_id` 汇总共享日预算并为 `grading_cache` 与 `prompt_cache_key` 注入 `workspace_id`**
- [ ] **Step 4: 运行相关全部后端测试确认 GREEN 通过并提交**

### Task 3: 前端会话命名空间硬重置、Cookie/PAT 防串头、三求职空间切换器与 Owner 认领界面

**Files:**
- Modify: `web/src/api/localTransport.ts`
- Modify: `web/src/api/client.ts`
- Modify: `web/src/api/auth.ts`
- Modify: `web/src/App.tsx`
- Modify: `web/src/interview/auth/AuthGate.tsx`
- Modify: `web/src/interview/auth/AccountForm.tsx`
- Modify: `web/src/components/Overlays.tsx`
- Modify: `web/src/interview/InterviewShell.tsx`
- Modify: `web/src/interview/settings/AccountSecuritySection.tsx`
- Create: `web/src/interview/auth/__tests__/tenantIsolation.test.tsx`

- [ ] **Step 1: 编写前端 Vitest 失败测试（切号清除 `cp-workspace` 与残留 PAT、存储键带 `accountId:workspace` 命名空间、三空间切换弹层展示 `used/3` 与共享额度池并支持新建、非 Owner 显示 `API_TOKEN` 认领门禁）**
- [ ] **Step 2: 运行 `npm.cmd test` 确认 RED 失败**
- [ ] **Step 3: 实现前端命名空间隔离、根组件 `sessionKey` 重挂载、三空间切换管理弹层与设置页 Owner 显式认领卡片**
- [ ] **Step 4: 运行 `npm.cmd run typecheck`、`npm.cmd test`、`npm.cmd run build` 确认全部 GREEN 通过并提交**

### Task 4: 云端 ECS 存量库无损巡检与归位脚本

**Files:**
- Create: `server/app/scripts/remediate_cloud_isolation.py`
- Create: `server/tests/test_remediate_cloud_isolation.py`

- [ ] **Step 1: 编写失败测试（模拟外部测试账号抢占 `personal` 及存在历史 `USER_PRIVATE` 无主 `Question`，验证 `--dry-run` 零改动报告与 `--apply` 原子剥离迁出及归位）**
- [ ] **Step 2: 运行测试确认 RED 失败**
- [ ] **Step 3: 实现 `remediate_cloud_isolation.py` 幂等巡检与事务修复逻辑**
- [ ] **Step 4: 运行全套隔离测试与 `scripts/agent/verify.ps1` 出具验收回执并提交**
