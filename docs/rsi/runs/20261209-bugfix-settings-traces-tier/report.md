# RSI 优化报告 · 20261209-bugfix-settings-traces-tier（bugfix · KEEP）

## 一、改了哪些东西
- **改动层级**：Tier 2（Bugfix Track · `tier2_bugfix`）
- **目标错误指纹**：`e8e2bdd4677a4ea7`（同根因历史指纹：`200e660bfc03a46f`、`7825a7b5b54bc084`、`39a5b4c0d13badcb`、`217da55862108666`）
- **分支 / PR**：`rsi/20261209-bugfix-settings-traces-tier` → `dev`
- **改动文件与 Diff 要点**：
  - `web/src/interview/InterviewSettings.tsx`：在 `DiagnosticsCard` 接入 `useWorkspaceSession()`，依据后端 `require_developer_workspace` / `require_local_owner` 权限边界计算 `canReadHealth` 与 `canReadTraces`；非开发者（含密码登录的云端 Owner）与演示工作区不再发起 `GET /api/v1/observatory/traces?limit=5`，非 Owner 不再发起 `GET /api/v1/ops/health`，改为安全展示 `restricted` 提示并保留 401/403 兜底。
  - `web/tests/settings-diagnostics-tier.test.mjs`：新增 3 个针对性 Red→Green 回归用例，覆盖密码登录 Owner、普通非 Owner 用户与 Developer Token 账号三类会话。

## 二、具体优化思路是什么
- **触发问题与定位证据**：
  - 线上 ECS 最新版本 `e15a687` 于 `2026-12-09T04:36:44Z`（以及此前 4 个连续版本 `ee07d28`、`03d7d97`、`e9fa5e5`、`25a7308`）反复捕获 `GET /api/v1/observatory/traces` 403 `DEVELOPER_TIER_REQUIRED`，来源页面为 `/settings`（`diag:api_error:193`、`189`、`63`、`32`、`27`、`26`、`25`）。
  - 虽被 `triage-errors` 默认归为 `LIKELY_NOISE_USER_CONFIG`，但源码复核证实这是**真实前端越权请求缺陷**：`InterviewSettings.tsx` 中 `DiagnosticsCard` 在挂载时无条件 `Promise.allSettled` 拉取 `/ops/health` 与 `/observatory/traces?limit=5`，未按后端 `server/app/api/deps.py:require_developer_workspace`（要求匿名本地 Owner 或 `account_tier == "developer"`）做前置拦截。
- **根因拆解**：
  - 密码登录的云端 Owner（`account != null, isOwner = true, accountTier = "standard"`）能通过 `/ops/health`，但在 `/observatory/traces` 上会稳定触发 403 `DEVELOPER_TIER_REQUIRED`，持续污染系统诊断与消息中心。
  - 普通非 Owner 账号同时触发 `/ops/health` 与 `/observatory/traces` 403。
- **方案取舍**：
  - 严格对齐 `require_developer_workspace`：`canReadTraces = activeWorkspace !== "demo" && (isDeveloper || accountTier === "developer" || (account === null && isOwner))`，既消除无权限账号的 403 请求，又保持本地匿名 Owner 兼容与既有单测零破坏。

## 三、为什么觉得有效
1. **因果机理**：前端在发起请求前与后端鉴权边界完全对齐，阻断所有必定 403 的探测请求；同时对 `TracesState` 新增 `restricted` 状态，在真实 401/403 兜底与无权限前置降级下均给出明确中文/英文提示，不改变任何开发者账号或本地匿名 Owner 的正常链路。
2. **确定性防伪 Bugfix 门禁实证（`careerpilot.rsi_bugfix_gate_result.v1`）**：
   - **Red（补丁前）**：`node --import ./web/tests/register.mjs --test web/tests/settings-diagnostics-tier.test.mjs` 退出码 `1`（3 个用例失败 2 个，准确复现标准密码 Owner 发出 `/api/v1/observatory/traces` 与普通用户发出 `/api/v1/ops/health` + `/api/v1/observatory/traces`）。
   - **Green（补丁后）**：同一复现命令退出码 `0`（3/3 通过）。
   - **回归与前端门禁**：
     - 相关设置回归集（`interview-w2-settings-memory.test.mjs` + `unified-prose-and-settings-v5.test.mjs`）：21/21 通过（exit `0`）。
     - `web` 全量 `npm run typecheck`（`tsc --noEmit`）：exit `0`。
     - `web` 全量 `npm test`：exit `0`。
   - **门禁裁决**：`verdict = "KEEP"`。
3. **预期线上收益与风控回滚条件**：
   - 上线后 `/settings` 页面的 `DEVELOPER_TIER_REQUIRED`（403）诊断告警归零，开发者账号与本地 Owner 的最近执行追踪展示不受影响。
   - 回滚方式：单文件前端改动，如有异常可通过 `git revert` 或 ECS Watchdog `deploy/ops/rollback-release.ps1` 秒级回滚。
