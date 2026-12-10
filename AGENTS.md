# InterviewBuddy 协作指引

InterviewBuddy 帮助 AI 工程师在本地用真实作答找出差距，按失分项学习，再以独立新题验证改进。维护时优先保护个人数据、评分证据和项目归因。

## 选择工作方法

先读 [本地交付工作流](docs/agent/workflow.md)，按当前任务加载对应技能。

- [project-discovery](.agents/skills/project-discovery/SKILL.md) 用于查证项目状态和确定下一项值得验收的改进。
- [project-delivery](.agents/skills/project-delivery/SKILL.md) 用于实现已在授权范围内的改进、运行验收并提供本地预览。
- [workflow-retro](.agents/skills/workflow-retro/SKILL.md) 用于依据交付证据和用户反馈改进后续工作方法。

已明确的任务可直接进入交付，按需要补查证据。启用 poteto-mode 时沿用当前会话的 playbook 和模型路由，以上技能补充 InterviewBuddy 的项目约束、验收入口和本地交付边界。

处理睡前建议或用户回复的建议编号时，先查[晚间审批账本](docs/agent/nightly.md)。用户采纳后，按依赖和优先级实施。每项创建单独的 PR，验证和审核通过后合入对应仓库的 `dev`。两套本地应用按各自的 `dev` 提交部署，并在晨报中给出体验入口。

## 保护工作区和数据

从最新上游 `dev` 拉独立分支，功能或修复验证完成后向 `dev` 开 PR。独立审核通过后合入 `dev`。负责人 Lueyu 定期测试集成版本，确认该 SHA 全部通过后，由负责人通过同仓 `dev → master` PR 发布。按[发布流程](docs/agent/release.md)登记实际验收的提交。

先检查 Git 状态、相关差异和现有文件。共享工作区只写本次获准的路径，保留已有更改和未跟踪文件。自动验收使用独立测试库和本机回环地址，个人实例的进程、运行记录和数据由使用者管理。

默认交付范围是本地改动、验证、预览和记录。提交、推送、部署、外部消息及修改日程须有相应授权。每次运行的报告和证据归入 `.agent-runs/<run>/`。

## 云端与本地能力边界（开发前强制核对）

- **双环境拓扑事实**：云端生产为**中国大陆 2vCPU/2GB 阿里云 ECS（无稳定 GitHub/海外直连出口、公网多租户）**；本地模式运行在用户终端（自有代理、本地文件系统、个人凭据）。
- **严禁放入云端（归位 Local-Only 或端侧预处理）**：
  1. 依赖 GitHub/海外源码站拉取的仓库深度扫描与多轮全仓 LLM 代码分析（大陆出网不可靠、匿名 60/h 限速、长耗时高 Token 成本及 2C2G 资源挤占）；
  2. 要求用户在云端托管/传递私有仓库源码、个人 PAT 或读取本地目录的能力（信任边界不成立，不得用“内存置零”等局部补丁强行云端化）；
  3. 常驻重型本地模型推理（ONNX Embedding/Reranker、本地 ASR 等，优先远程 API 并保留显式禁用开关如 `RAG_DISABLE_LOCAL_ONNX`）。
- **云端允许范围**：轻量、无敏、短耗时、成本可控的能力（如用户本地/CLI/端侧提取后的脱敏摘要、文本材料与远程 API 调用）。
- **反测试错位红线**：本地代理或海外 GitHub Actions 测试通过 ≠ 大陆云端 ECS 可行；新需求触碰上述边界时，先叫停并明确建议改走本地模式或端侧预处理，严禁直接按云端实现推进。

## 架构、生产与内容红线

- **以 `origin/dev` 为事实源**：主工作区可能保留本地学习注释或未提交文件而落后远端；查证代码、清单或开 worktree 前先 `git fetch origin dev`，对照 `origin/dev` 读盘并始终从 `origin/dev` 切独立 worktree。
- **反伪智能与架构门禁**：遵守四层单向无环架构与受管模块 `<= 550` 行红线（`test_architecture_boundaries.py`）。严禁在版本化路由规约（`intent_routing_v1.json`）之外散落隐式决策正则或用关键词替代状态裁剪工具；基准与质量评测禁止以 `selftest`/合成 `sleep` 冒充真模型实测。
- **双角色隔离（`standard` vs `developer`/`owner`）**：任何涉及 UI、鉴权或诊断的新能力，不得向 `standard` 账号暴露开发者调试界面或在挂载时无条件探测特权接口（如 `/ops/*`、`/dev/telemetry`）。
- **私有与教学产物严禁入库**：`docs/known-issues/tutorials/`、`index.html`、`timeline.html`、`STUDY_GUIDE.md` 及 `personal/` 默认仅保存本地，严禁 `git add`、提交或推送到 GitHub（除非用户当次明确要求入库）。
- **夜间/无人值守边界确认**：执行前明确本次授权终点是“仅本地分支验证”还是“CI 绿后自动合 `dev`/`master`/部署 ECS”，避免因默认边界误停在半路。
