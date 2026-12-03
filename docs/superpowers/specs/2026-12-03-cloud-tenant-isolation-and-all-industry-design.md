# CareerPilot 云端多租户三空间物理隔离与全行业垂直面试 Agent 设计规格

- **Figma 设计真源**：[Page 09 · Multi-Industry & Tenant Isolation](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=267-2)（画板 `09.1`–`09.6`）
- **基线分支**：`origin/dev @ 36e87bd`
- **交付拆分**：
  - **PR-1（子项目 A · P0 安全止血）**：账号与最多 3 个自有求职 Workspace 物理隔离、封堵公网首注册自动抢占 `personal`、凭 `API_TOKEN` 显式认领 Owner、新空间零外源题库混入、`demo` 全员只读、LLM/仓库密钥全链路 Fail-Closed、共享模型额度按 `account_id` 汇总防刷、判分与前缀缓存租户化、前端会话树与本地存储命名空间重置、云端存量库无损巡检归位脚本。
  - **PR-2（子项目 B · 全行业面试垂直 Agent）**：Workspace 级独立能力树（存量 8 维无损克隆迁移）、8 大行业赛道 + 通用 5 档资历 + 学习内容方向校准、**不内置静态母题包而由 LLM 按所选行业/岗位/学习方向实时锻造专属母题包**、新增 `case_proposal`（案例推演与方案写作）实战题型、通用经历/简历/JD/面经资料库、全站去 AI 岗位硬编码。

## 与并行 Hybrid RAG 会话锁定的零冲突契约

1. `auth_accounts.account_tier`: `'standard' | 'developer'`（默认 `'standard'`），与 `is_owner: bool` 正交；`developer` 仅解锁**本人所属 Workspace** 的调试透视层，**严禁跨账号读取他人或 `personal` 数据**。
2. `Question` / `SearchChunk` / `knowledge_documents` 在常规工作区下默认严格过滤 `workspace_id == current_workspace.id`，不混入 `workspace_id IS NULL` 的全局记录。
3. Figma 画板互不触碰：本线独占 `Page 09`（Nodes `267:2`, `267:3`, `269:10`, `269:136`, `277:25`, `277:93`, `277:190`）。
