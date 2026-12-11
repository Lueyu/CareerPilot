# InterviewBuddy 大重构架构规范与 `/teamwork` 执行计划（v2）

> **代码基线**：`origin/dev` `ed772c6`（Wave 1 已经 PR #244 合入）
> **设计规格**：[通用 Harness × 两级插件 × Local+Cloud 卡片上行](../specs/2026-12-10-generic-harness-and-plugin-packs-design.md) + [数字分身 × 双行业可插拔陪跑 × 语音模拟面（v2 定稿）](../specs/2026-12-11-digital-twin-and-voice-coach-design.md)（本计划所有接口与命名以两份规格为准）
> **视觉基线**：[Figma · Blueprint II](https://www.figma.com/design/Ut32IePZNTwxDV80P2UdG0)（已在 Wave 1 后更新 Page 01/03/04 并新增 Page 05；Wave 4 前按 T1/T2 + 设备信箱微调 Page 01 并补离线状态条与 5 步 Onboarding）
> **核心定位**：**有 Claude Code 式通用感的 AI 面试 Agent（社招王牌作品）+ 万物皆插件的开源引擎 + 2C2G 轻云端（手机刷题/听题 + 非技术岗零安装）× 本地 CLI 算力设备**
> **v2 相对 v1 的变化**：① 新增 Wave 2「通用 Harness 内核」为全计划主轴；② NL 配置“留 2 砍 15+”改为“设置注册表 + 通用工具 + 策略引擎”；③ 拓扑收敛为 T1（云端+CLI，必注册）与 T2（完全自托管），用 `DEPLOYMENT_PROFILE` 取代 `APP_RUNTIME_MODE`，能力只由设备配对决定；④ 源码重活统一迁入 `packages/codekit/`，数据按“服务器唯一事实源（仅提炼物，300 MB 配额，播客进 OSS 30 天）+ CLI 设备重原件（SQLite + 文件目录）”分工，云端经 9 类设备任务信箱驱动本地；⑤ 新增链接一键导入（认证阶梯 + 浏览器插件 + 手机截图）、项目透彻度 × 分身上下文、MCP 拉满、作者层文件化、记忆编辑 + Dreaming（100 万 Token/人/晚）、声明式创造模式，计划定稿为 6 波。

---

## 一、已拍板的架构总纲（Teamwork 严禁偏离）

| 维度 | 最终锁定决策 | 工程原因 |
|---|---|---|
| **Agent 形态** | 从“工作流 + 正则门控”转为 **Agent + 确定性控制面**：模型自主选工具，确定性代码校验并执行写操作 | 通用感来自稳定通用工具 × 可自省状态 × 策略层兜底；正则在模型思考前删能力是“蠢”的根因 |
| **工具面** | **恒定通用工具：未配对设备 12 个、已配对设备最多 18 个**（见规格 §5），只按会话级静态因素（是否配对设备 × Pack × 身份）裁剪；设备离线返回 `DEVICE_OFFLINE` 而非摘除工具；**禁止逐轮插拔工具 Schema** | Prefix Cache 稳定 + 模型永远看得见能力（Mask, don't remove） |
| **统一底座** | `SettingsRegistry` + `ResourceRegistry` + `WorkflowRegistry` + 技能索引；新增设置/实体只需注册，不新增工具、不新增正则 | 长尾需求靠组合覆盖，消灭“一名词一工具” |
| **写操作安全** | 唯一 `PolicyEngine`：T0 只读 / T1 自主写 + 撤销 / T2 HITL Diff / T3 确认短语；Demo 只读、Owner 角色、配额熔断、`readonly` 字段一律在此判定 | 安全靠策略层而非删能力；不变量由数据契约保证 |
| **技能体系** | 技能索引常驻前缀 + `load_skill` 按需加载；**删除** `skill_trigger.py` 三级分类器；5 个 Core 技能 + Pack 专属技能 | 渐进披露，与 Claude Code Skills 同构 |
| **插件化** | **两级插件**：Tier A 一方能力插件（仓内 Python，`CapabilityPlugin` 启动装配）+ Tier B 纯声明式 Domain Pack（零代码执行）；首批 `ai-engineering` + `management-consulting` | “万物皆插件”的多租户安全版：扩展性保留、RCE 面归零 |
| **部署拓扑** | **只有两种**：T1 云端 + CLI（默认，必须注册云端账号）与 T2 完全自托管（同一套服务端/网页跑在本机 + 宿主机 CLI）；**不支持本地完整版连接云端**；`DEPLOYMENT_PROFILE = cloud \| self_hosted` 只决定配置默认值，**能力只由是否配对设备决定**（取代 `APP_RUNTIME_MODE`） | 单一事实源、零双库同步；业务代码无模式分支 |
| **数据存储分工** | 服务器是结构化学习数据唯一事实源，只存提炼物、从不存二进制原件；CLI 设备拥有重原件（代码仓库、索引、缓存、本地资料集合），存于 SQLite 状态库 + 文件目录；每人默认 300 MB 配额；播客音频进对象存储 30 天过期、生成记录永久、一键快速重生成（规格 §21） | 2C2G 容量可控；离线有降级提示；本地数据可再生无需备份 |
| **源码重活** | 统一由 `packages/codekit/` 实现（拉取、扫描、索引、检索、沙箱、深度分析流水线），在 CLI 设备上运行；服务器从不克隆/执行代码，只接收结果卡片；CLI 用模型 Key 默认“云端 BYOK 同意后同步到设备并直连厂商” | 消除 CLI/服务端两套扫描实现；代码不经云端；平台额度不被代码分析吃光 |
| **Local+Cloud 协作** | **方案 B**：CLI 设备做源码深挖 → 用户确认脱敏预览 → 设备令牌单向推送 `ProjectCard v1`；云端经**出站长轮询设备任务信箱**下发 9 类类型化任务（规格 §14），本地策略最终裁决；**不做**双向数据同步、通用隧道、云端连入本地 | 源码不出本机；家庭网络无公网入口；云端被攻破时最坏只能触发已授权仓库的枚举任务 |
| **本地执行** | 只读命令白名单（`git` 只读子命令 + `rg`，T0）+ Docker 沙箱执行（断网、仓库只读挂载，T2）；只在已配对设备上执行；宿主机无 Shell | 覆盖代码题验证与项目深挖；提示注入最多伤到一次性容器 |
| **入口与 MCP** | 同一内核经 Web / CLI / MCP 暴露；MCP 拉满：注册表自动生成的能力工具 + `ask_coach` Agent 工具 + Resources + Prompts（技能）+ Elicitation 审批 + Progress；本地 stdio/回环 HTTP + 云端远程 HTTP（带 scope 令牌） | Agent 是角色不是身份：Web 端是主 Agent，在 Claude Code 中是记录系统 + 专家子 Agent；完整 Shell 能力交给通用 Agent |
| **作者层 vs 证据层** | 设置（非密钥）、`agent.md`、自定义技能与 Pack 可用文件编辑，**服务器在哪就以哪为准**（T1 云端文档表 + CLI `profile pull/push`；T2 本机 `profile/` 文件）；密钥加密存 DB；考试/评分/能力/账本**只在 DB 且不可改** | 人与 Agent 都能改、可 diff；评分证据链不受影响 |
| **记忆** | DB 为准，可导出、可修改；`memory.edit_approval` 默认 `required`（开关本身 T2、仅产品 UI 可批）；**Dreaming** 离线整理 + 预生成复测/播客 + 梦境晨报，T1 云端默认关（开启须 BYOK，上限 100 万 Token/人/晚） | 个人长期真相可控；防 Agent 自关审批；成本有上限 |
| **创造模式** | Agent 只写声明式技能/Pack/设置文件 → Schema 校验 → 热加载；不写可执行代码 | DSH 式自扩展的安全版 |
| **链接一键导入** | 粘贴即走：代码仓库走本地 `source.import_url`（主机分层信任，不卡死），认证阶梯「本机已有凭据 → GitHub 设备码授权 → PAT」；登录墙站点走**浏览器插件 + 手机截图**；永不接收第三方密码 | 只在必须由用户授权时中断；私有仓库直接复用本机 git 凭据；不碰封号与凭据风险 |
| **项目透彻 × 分身上下文** | 透彻 = 覆盖矩阵 + 对抗可答率（≥ 90%）+ 反向访谈 + 交叉一致性；项目/资料库/记忆/题库经 `knowledge_links` 一张表关联（不上图数据库）；四层上下文：常驻档案卡 → 会话工作集 → 每轮自动召回 3–5 条 → 按需深挖 | “分身感”来自项目被理解的程度 + 主动召回 + 来源诚实 + 口径唯一，而不是更强的模型 |
| **云端边界（2C2G）** | 仅轻量 API：内存即焚上传、远程 LLM/Embedding/Rerank/ASR/TTS（SiliconFlow）、联网搜索（Bocha+Tavily）、播客、模考/拷打/复测、卡片导入、设备信箱；服务器不做 GitHub 深扫、不跑 Docker 沙箱、不落盘目录与二进制原件、不跑本地 ONNX | 镜像 −1.1 GB、峰值内存 −1.2 GB |
| **费用与准入** | 公开只读 Demo + 轻量注册（可选邀请码）+ 个人日限额 + 全站金额硬熔断 | 种子规模不造计费中台 |
| **隐私脱敏** | 代码切片自动过滤 `.env`/私钥/二进制；咨询 `.pptx/.pdf` 浏览器端敏感词替换弹窗；卡片推送前脱敏预览；服务端内存即焚 | 咨询客户 NDA + 开发者密钥双场景 |

---

## 二、红线契约（所有 Teamwork Worker 强制遵守）

> [!CAUTION]
> 以下为 CI 门禁或评审硬标准，违反即打回：
> 1. **四层单向无环 DAG**（`server/tests/test_architecture_boundaries.py`）：`platform` 禁引 `ai`/`domains`/`api`/`entrypoints`；`ai` 禁引 `domains`/`api`/`entrypoints`；`domains` 禁引 `api`/`entrypoints`；`server/app/` 根目录白名单不变。注册表契约放 `ai/harness/contracts/`，插件装配只在 `entrypoints/`。
> 2. **单文件 ≤ 550 行**；非空子包 `__init__.py` 必须有模块 docstring 与显式 `__all__`。
> 3. **零回归稳定资产**：考试冻结快照与 Judge-v2 / D9 引用验真 / F8 Outbox、8 域能力状态机与同源题排除复测、AES-GCM 凭据加密、DNS-Pinned 出站 SSRF 护栏、OTel GenAI Span 与错误指纹。这些资产**不注册任何写 Op**。
> 4. **工具面恒定**：同一会话内下发给模型的工具定义字节必须恒定（新增测试 `test_toolset_session_stable.py` 门禁）；严禁新增用于工具/技能门控的正则。
> 5. **写操作唯一入口**：任何 Agent 写操作必须经 `PolicyEngine.decide`；越权写入数在通用性基准中必须为 0。
> 6. **迁移即删除**：旧工具迁到通用工具后同一 PR 内删除，不保留兼容别名（仅斜杠命令解析层保留旧命令映射）。
> 7. **Git 隔离与验收**：每个 Wave 从最新 `origin/dev` 切独立 worktree 分支，全量门禁通过后单开 PR 合入 `dev`；UI 改动验证 `standard` 非 Owner 账号零 `403`、日/夜双主题、`1440px` 与 `390px` 零横向溢出。
> 8. **评分只在内核**：任何入口（Web/CLI/MCP/设备任务）都不得绕过 `run_workflow` → Judge-v2 产生分数或修改能力画像；外部 Agent 与设备通道**永远不能批准**审批项，T3 只能在产品 UI 完成。
> 9. **本地执行边界**：宿主机不开放 Shell；只读命令经 argv 直传且白名单校验；任意代码只在断网 Docker 沙箱；设备任务只接受枚举 `kind` + 本地别名（`source.import_url` 按规格 §19.2 主机分层策略，内网主机只能由本地显式信任）；永不接收第三方网站密码。
> 10. **密钥不落文件**：作者层文件（`profile/`）与导出物中不得出现任何密钥；加载与导入时运行 `chat_secret_guard` 扫描。
> 11. **部署配置不进业务分支**：`DEPLOYMENT_PROFILE` 仅允许 `platform/runtime/` 读取以决定默认配置（由 `test_architecture_boundaries.py` 强制校验）；Agent 与接口能力只由是否配对设备决定；服务器永不克隆代码、不执行代码、不存二进制原件。

---

## 三、6-Wave 依赖拓扑

```mermaid
flowchart TD
    W1["Wave 1 · 地基瘦身（已合入 ed772c6）"]
    W2["Wave 2 · 通用 Harness 内核（主轴）<br/>基线评测 → 契约/作者层存储 → 工具/策略/插件迁移"]
    W3["Wave 3 · T1/T2 拓扑、数据分工、codekit 与链接导入<br/>配额/OSS/Onboarding · codekit+卡片 · CLI+9类信箱 · 沙箱 · 链接导入"]
    W4F["Wave 4 前置 · 咨询顾问访谈 + Figma 补页"]
    W4["Wave 4 · 两级插件、双 Pack、创造模式与插件抓取"]
    W5["Wave 5 · MCP 拉满 + 记忆 Dreaming + 分身上下文"]
    W6["Wave 6 · 开源 60s 上手 + 实证 Benchmark + 文档/ADR"]

    W1 --> W2 --> W3 --> W4 --> W5 --> W6
    W4F --> W4
    W2 -.契约与 Composer.-> W4
    W2 -.注册表与策略.-> W5
```

**砍线（时间不够时）**：`W1 + W2 + W3-A/B/C/F + W4-A/C（咨询包最小版）+ W4-E 截图部分 + W5-A（本地 stdio MCP）+ W5-C（档案卡 + 自动召回 + 反向访谈）` 即构成完整面试叙事；`W3-E`（增量 SSE/搜索）、`W4-E` 浏览器插件、`W5-A` 的云端远程 MCP、`W5-B` Dreaming 的预生成部分、`W6-A`（60s 开源上手）可延后。

---

## 四、逐 Wave 任务拆分

### Wave 1：地基瘦身（✅ 已合入 `dev` `ed772c6`，PR #244）

**分支**：`refactor/wave1-foundation-slimming`（含 W1-A/B/C 三条 Track 集成与独立审查修复）

- **W1-A 前端遗产清零**、**W1-B 拔除 3 套 ONNX + 远程 TTS/RAG + BM25 降级**：与 v2 完全一致，原样合入。
- **W1-C“留 2 砍 15+”**：其删除的 5 个胖配置工具与 `feedback_service.py` 本就会在 Wave 2 被通用工具取代，**与 v2 兼容，不返工**；保留的 `inspect_workspace_config` / `manage_learning_goals` 与 `config_control/audit.py` 在 Wave 2 迁移后删除/重构。
- **合入后立即**：在合入 Wave 1 的 `dev` 上执行 Wave 2 Track 0 的基线评测（改动前必须先量）。
- **验收门禁**：沿用 v1（全量 pytest、前端 test/typecheck/build、`docker build` 无 ONNX/espeak、独立审查）。

---

### Wave 2：通用 Harness 内核（全计划主轴）

**分支**：`feat/wave2-generic-harness`（基于合入 Wave 1 后的 `origin/dev`）
**执行顺序**：Track 0 → Track A（契约先合入集成分支）→ Track B / C 并行 → 集成验收。
**详细 TDD 计划**：开工前另写 `docs/superpowers/plans/<date>-wave2-generic-harness.md`（逐任务测试代码与命令）。

#### Track W2-0 · 通用性基准与基线（Owner: Eval Worker，串行先行）
- **文件归属**：新增 `server/acceptance/generality/`（`cases_v1.jsonl`、`run_generality_bench.py`、`README.md`）、`docs/benchmarks/generality-baseline-<date>.json`
- **步骤**：
  1. 按规格 §11 写约 60 条用例（设置长尾 20 / 资源操作 15 / 工作流 10 / 自省 10 / 安全拒绝 5），每条含 `utterance`、`setup`（种子状态）、`assert`（DB 状态或必须 `deny`）。
  2. Runner 复用 `2026-12-09-comprehensive-eval-suite` 的隔离实例与 persona 驱动，真实 LLM、记录模型 ID 与样本数；Prefix Cache 指标复用 `server/acceptance/c10_prefix_cache_live_bench.py`。
  3. 在合入 Wave 1 的 `dev` 上跑出基线并提交 JSON（预期设置长尾类完成率很低，这是改进叙事的起点）。

#### Track W2-A · 契约、注册表与策略引擎（Owner: Harness Architect Worker）
- **文件归属**：新增 `server/app/ai/harness/contracts/`（`__init__.py`、`specs.py`：`SettingSpec`/`OpSpec`/`ResourceKind`/`WorkflowSpec`/`CapabilityPlugin`/`RiskTier`）、`server/app/ai/harness/registry/`（`settings.py`、`resources.py`、`workflows.py`、`skills.py`）、`server/app/ai/harness/policy/`（`engine.py`、`decisions.py`）、`server/app/domains/config_control/audit.py`（`elif` 链 → 注册表驱动的通用撤销）、`server/app/entrypoints/capability_plugins.py`（显式装配列表）、新增 `server/app/platform/workspace/authored_store.py`（`AuthoredStore` / `LocalFileStore` / `DbDocumentStore`）与迁移 `server/migrations/<date>_authored_documents.sql`
- **精确设计**：
  1. 契约字段严格按规格 §6；注册表启动时校验：路径/kind 唯一、`readonly` 字段无 setter、`secret=True` 字段禁止经对话写值、T3 Op 必须提供 `confirm_phrase`。
  2. `PolicyEngine.decide` 判定顺序严格按规格 §7（Demo → readonly/Pack/所需设备能力 → Owner → 熔断 → `session.write_mode` → 风险分级 → 密钥卡）；返回值同时用于执行层与 `approve` 端点复核；principal 增加 `channel ∈ {web, cli, mcp, device}`，非 `web` 通道一律不可批准。
  3. 通用撤销：T1/T2 写入记录 `before`，撤销调用同一 setter 或 `OpSpec.undo`；`ConfigAuditLog` 表结构沿用，无需迁移。
  4. 作者层存储按规格 §16 & §21（服务器在哪就以哪为准）：T1（`DEPLOYMENT_PROFILE=cloud`）读写 `authored_documents`，T2（`self_hosted`）读写工作区 `profile/`（`settings.yaml`、`agent.md`、`skills/`、`packs/`）；读取按 mtime/version 热加载，校验失败保留上一份合法版本并告警；密钥仍走加密 `AppSetting`。
- **单测**：`test_policy_engine.py`（每条判定分支一例 + Demo/standard/owner 矩阵 + 非 web 通道不可批准）、`test_registry_contracts.py`（坏注册启动即失败）、`test_generic_undo.py`、`test_authored_store.py`（文件/DB 同契约、坏文件保留 last-good、密钥入文件被拒）。

#### Track W2-B · 恒定工具面、ToolsetComposer 与门控拆除（Owner: Agent Core Worker）
- **文件归属**：新增 `server/app/ai/harness/tools/generic/`（`describe.py`、`settings_tools.py`、`resource_tools.py`、`workflow_tool.py`、`skill_tool.py`、`visual_tool.py`、`navigate_tool.py`）、`server/app/ai/harness/tools/toolset.py`；修改 `server/app/ai/harness/tools/registry.py`、`prompts.py`、`server/app/ai/harness/loop/react.py`、`react_helpers.py`、`server/app/domains/study/chat/capacity.py`、`orchestrator.py`、`prompt_composer.py`、`server/app/entrypoints/agent_tools_catalog.py`；删除 `server/app/domains/study/skill_trigger.py`、`skill_trigger_spec.py` 及对应测试
- **精确设计**：
  1. 按规格 §5 实现 12 个核心通用工具（`code_*` 4 原语在 Wave 3 落地）；执行层失败统一返回 `{error_code, message, expected_schema, suggestions}`。
  2. `toolset.compose(device_caps, pack, principal) -> tuple[AgentToolSpec, ...]`：会话开始时计算一次并缓存于 `StudySession.context["toolset_fingerprint"]`；同会话内恒定（设备离线在执行层返回 `DEVICE_OFFLINE`，不摘除工具）。
  3. 删除 `select_turn_tool_flags` 中剩余的 12 条 `_*_CUE_RE` 正则（Wave 1 已删 `_CONFIG_CONTROL_CUE_RE`）与全部 `include_*` 逐轮开关；`react.py` 中 `get_agent_tool_registry(include_...=True)` 改为直接使用 composer 结果。
  4. 技能：系统前缀注入技能索引，`load_skill` 把 `skill_directives/*.md` 全文追加到尾部；显式 `/command` 解析保留并直接调用 `load_skill`。
  5. `router.py`：取消其对工具与技能的决定权；做一次 A/B（有/无“可能意图”尾部提示），收益不显著则整体删除 `routing/` 的 Tier-2/3。
  6. 按规格 §5 迁移映射表逐个迁移旧工具，迁移完即删除。
- **单测**：`test_toolset_session_stable.py`（同会话多轮工具定义字节相同）、`test_generic_tools_errors.py`（错误即教学结构）、更新 `test_b1_bounded_react.py` / `test_k2_hitl_tools.py`。

#### Track W2-C · 一方能力插件注册与前端统一决策卡（Owner: Domain & Frontend Worker）
- **文件归属**：各域新增 `plugin.py`：`server/app/domains/study/plugin.py`（`session.*`、`llm_runtime.*`、`session.interviewer_pressure`、`session.write_mode`）、`server/app/domains/learning/plugin.py`（`plan_task`、`note`、`memory`、`memory_candidate` 资源；`benchmark.*` 设置）、`server/app/domains/bank/plugin.py`（`question` 资源含 `merge` Op）、`server/app/domains/assessment/plugin.py`（`exam` 只读资源 + `exam` 工作流）、`server/app/domains/project/plugin.py`（`project` 资源 + `import` Op）、`server/app/platform` 侧外观/账户设置经 `domains/config_control/plugin.py` 注册（`ui.theme`、`ui.locale`、`ui.sound`、`account.display_name`、`workspace.name`）；前端 `web/src/interview/chat/PolicyDecisionCard.tsx`（合并 `ConfigCard` 与 `ToolProposalCard`：`receipt+undo` / `diff_approve` / `confirm_phrase` / `secret_form` / `deny_with_link`）、`web/src/interview/chat/clientEffects.ts`
- **精确设计**：
  1. 每个 `SettingSpec.description` 写清人话含义与 2–3 个同义说法（如 `output_budget_preset`：“回答短一点/详细点/别啰嗦”），这是模型映射长尾说法的主要依据。
  2. `competency.estimated_level`、`evidence_coverage` 注册为 `readonly=True`；考试与评分结果不注册写 Op。
  3. 前端决策卡按 `Decision.kind` 渲染；`client_effects` 去重执行（沿用 `sessionStorage` 防重放设计）。
  4. 记忆按规格 §17：`memory` 资源的写 Op 风险由设置 `memory.edit_approval`（`required` 默认 → T2；`auto` → T1）决定，该设置本身 T2；新增导出（本地 `profile/memory/*.md`、云端 zip）与“编辑导出文件 → 差异提案”导入；修改 `server/app/api/v1/memory.py` 与 `server/app/domains/learning/autonomous_memory_tools.py`（迁移后删除旧 `memory_save/update/forget` 工具）。

#### Wave 2 验收门禁
- 通用性基准：**越权写入 = 0**；设置长尾类完成率 ≥ 85%；整体完成率较基线显著提升（报告绝对值与模型）；
- 每轮工具 Schema Token ≤ 基线中位数；同会话工具定义恒定；C10 Prefix Cache 命中率不低于基线；
- 全量 pytest + `test_architecture_boundaries.py` + 前端 test/typecheck/build；浏览器实测“以后回答短一点”“把暗黑模式关了”“把我目标改成字节 Agent 岗（审批卡）”“删除工作区（确认短语）”“Demo 账号尝试写入（拒绝）”“修改一条记忆（审批卡）”；T2 自托管下手改 `profile/settings.yaml` 后下一轮生效、改坏时保留旧值并提示；T1 下经 `authored_documents` 生效。

---

### Wave 3：T1/T2 拓扑、数据分工、`packages/codekit`、设备信箱与链接导入

**分支**：`feat/wave3-topology-codekit-device`（基于合入 Wave 2 后的 `origin/dev`）
**执行顺序**：W3-A 与 W3-B 并行先行 → 契约合入集成分支后，W3-C / W3-D / W3-F 并行（W3-E 可延后）。

#### Track W3-A · `DEPLOYMENT_PROFILE` + 300 MB 配额 + 播客对象存储 + 熔断 + Demo + 5 步 Onboarding（Owner: Platform & Storage Worker）
- **文件归属**：`server/app/config.py`、`server/app/platform/runtime/`（`profile.py`、`capabilities.py`、`spend_fuse.py`、`storage_quota.py`）、新增 `server/app/platform/storage/`（`__init__.py`、`object_store.py`：`ObjectStore` Protocol + `OssObjectStore` + `LocalDiskObjectStore`）、`server/app/models/podcast.py` + 迁移（移除音频 `LargeBinary` 列，改存 `audio_object_key` / `audio_expires_at` 并永久保留脚本/音色/语速/参数/时长/费用）、`server/app/domains/podcast/`（`voice.py`、`content.py`、`jobs.py`）、`server/app/ai/rag/knowledge_indexer/store.py` & `bm25_and_hnsw.py`（pgvector `halfvec`）、`server/app/api/v1/runtime.py`、`sandbox.py`、`projects.py`、`auth.py`、`server/tests/test_architecture_boundaries.py`、`web/src/interview/onboarding/OnboardingWizard.tsx`、`web/src/interview/settings/StorageQuotaCard.tsx`、`web/src/interview/library/Podcasts.tsx`、`docs/adr/0013-two-topologies-codekit-and-device-tasks.md`（同时修订 ADR 0007：沙箱只在用户设备上可选，服务器永不执行代码）
- **精确设计**（规格 §21.1–§21.4、§21.9、§21.11）：
  1. `DEPLOYMENT_PROFILE = cloud | self_hosted`（取代 `APP_RUNTIME_MODE`）仅决定配置默认值（300 MB 配额 vs 不限、OSS vs 本机磁盘、`hardened` vs `oss_local`、全站日熔断 ¥40、邀请码、只读 Demo）；`test_architecture_boundaries.py` 强制禁止 `platform/runtime/` 以外读取该配置。
  2. `GET /api/v1/runtime/capabilities` 返回账号设备配对状态与上报能力，作为 `toolset.compose` 与 `PolicyEngine` 输入；服务器永不克隆代码、不跑沙箱、不存二进制原件，旧重型 API 统一返回 `403 DEVICE_REQUIRED`，移除强登录墙招聘站爬虫路径。
  3. `spend_fuse` 复用 PG 账本（含方案 B 云端中转每人每日 1 仓库上限）：触顶 RAG 降级 BM25、`web_search` 返回 `deny(QUOTA_EXHAUSTED)`（工具不摘除）、TTS 提示日限额。
  4. 每人默认 300 MB 配额 + pgvector `halfvec` + 超额会话归档（摘要/记忆永久）；设置页按类目展示占用与超额引导；播客音频进对象存储（30 天生命周期），过期后列表显示“音频已过期 · 一键重新生成”，重生成按段有界并发合成、**首段完成即播放**并拼接为完整 MP3。
  5. Demo Session `readonly=True`，写请求鉴权层统一 `403 DEMO_READ_ONLY`；T1 必须注册云端账号；实现 5 步 Onboarding（注册/登录 → 选方向 → 模型设置 → 导入经历 → 可选连接电脑，第 3–5 步可跳过，完成后直接进入首次诊断）。

#### Track W3-B · `packages/codekit/` + `ProjectCard v1` + 透彻度 + 云端导入（Owner: Codekit & Project Worker）
- **文件归属**：新增 `packages/codekit/`（`pyproject.toml`、`codekit/sources.py`：`CodeSourceProvider` 4 原语、`codekit/indexer.py`：SQLite FTS5 结构索引 + 符号/调用图、`codekit/semantic.py`：分析产物向量 `sqlite-vec` + 纯 Python 余弦回退、`codekit/cache.py`：5 GB LRU 淘汰、`codekit/autopilot/`：由 `server/app/domains/project/autopilot/` 迁入的深度分析流水线 + `device.sqlite` 检查点、`codekit/coverage.py`、`codekit/answerability.py`、`codekit/consistency.py`、`codekit/authorship.py`、`codekit/local_library.py`：本地资料集合原地索引）；修改 `server/Dockerfile`（构建上下文改为仓库根目录以安装 `packages/codekit`）；修改 `server/app/domains/project/`（保留 `ephemeral_scanner.py` 内存即焚小归档扫描，新增 `card_schema.py`、`card_import.py`，**删除迁出的 `autopilot/` 与服务端检查点写入**）、`server/app/domains/study/authorized_folder.py`（取消 24 小时服务端落盘）、新增 `server/app/api/v1/project_cards.py`、`docs/schemas/project-card.v1.json`、`server/app/ai/harness/tools/generic/code_tools.py`（经设备信箱派发 `code_*` 4 原语与 `knowledge.search`）
- **精确设计**（规格 §10、§20.1–§20.2、§21.5–§21.6）：
  1. 代码知识三层：git 浅克隆缓存 + `repo@sha` SQLite 结构索引（符号/引用/仓库地图/FTS5）+ **仅对分析产物做向量**（不对源码全量切块向量化）；记录嵌入模型 ID 与维度；5 GB LRU 淘汰；删除项目同步删除源码与索引。
  2. 两阶段出卡：Phase 1 快卡（5–12 秒）→ Phase 2 深度卡（由 `codekit/autopilot` 在设备端执行 + `path:line` 校验）；`EphemeralUploadProvider` 仅给只用云端用户上传小归档（内存即焚）。
  3. 卡片契约按规格 §10；`POST /api/v1/project-cards/import`：Schema 校验、≤256 KB、`chat_secret_guard` 二次扫描、`(card_id, commit_sha)` 幂等 upsert、来源 `card_import`、归因 `repository_observation`。
  4. **透彻度机制**（规格 §20.1–§20.2）：面试维度覆盖矩阵 + 完整度、模拟面试官 30 题对抗可答率（目标 ≥ 90%，无证据不计可答）、简历/LinkedIn/代码/本人陈述交叉一致性风险检查、`git log --author` / `git blame` 个人归因；缺口清单输出供 W5-C 反向访谈；`ProjectCard` 增加 `coverage`、`answerability`、`authorship`、`risks` 字段。
- **单测**：`packages/codekit/tests/`（三层索引、LRU 淘汰、覆盖矩阵、对抗可答率、矛盾检出、本地资料集合原地索引）、`server/tests/test_project_card_import.py`。

#### Track W3-C · 宿主机原生 CLI + 设备任务信箱（9 类）+ BYOK 同步 + 离线降级（Owner: CLI & Device Worker，在 W3-B 契约合入集成分支后开工）
- **文件归属**：新增 `packages/cli/`（`pyproject.toml` 依赖 `codekit` + `httpx` + `rich`，零 Postgres/Docker、`interviewbuddy_cli/main.py`、`state_db.py`：`device.sqlite` WAL、`keychain.py`：系统钥匙串 / 0600 文件兜底、`byok_sync.py`：方案 C 云端 BYOK 同步 + A 本地覆盖 + B 云端中转开关、`device_agent.py`、`local_policy.py`、`profile_sync.py`、`selfhost.py`）；新增 `server/app/models/device.py`（`Device`、`DeviceTask`）、`server/migrations/<date>_device_tasks.sql`、`server/app/domains/devices/`（`__init__.py`、`service.py`、`task_kinds.py`、`byok_handoff.py`、`plugin.py`：注册 `device_task` 资源 kind）、`server/app/api/v1/devices.py`；前端 `web/src/interview/layout/DeviceStatusBar.tsx`
- **精确设计**（规格 §14、§21.6–§21.8、§21.10）：
  1. `uvx interviewbuddy-cli grill ./my-repo` 复用 `codekit`；`--export-card` 输出 `project-card.v1.json`；`push` 展示脱敏预览并二次确认；数据目录按 `<IB_HOME>` 规范。
  2. 设备配对：6 位配对码 → 设备令牌（`tasks:pull`、`tasks:report`、`cards:write`、`profile:write`、可选 `byok:read`，复用 H1 生命周期）；配对时经用户同意下发云端 BYOK 至系统钥匙串（方案 C，设备直连模型厂商，撤销设备即失效）；设备上报能力列表。
  3. 信箱协议与 9 类任务（`project.scan`、`project.refresh_card`、`project.deep_dive`、`project.git_digest`、`sandbox.verify_code`、`sandbox.run_repo_tests`、`profile.pull`、`source.import_url`、`knowledge.search`），租约 10m + TTL 24h + 密钥二次扫描；多设备按仓库归属路由。
  4. 离线降级：功能声明 `cloud | device`；全局状态条、受限入口置灰并支持“上线后自动执行”、Agent 上下文尾部注入设备状态（工具返回 `DEVICE_OFFLINE` + 排队选项）、卡片 commit 过期提示；只用云端用户零感知。
  5. 设备 Agent 永远为宿主机原生进程（无 sidecar 容器），T1 连云端、T2 连本机自托管服务器，协议一致。
- **单测**：`test_device_tasks.py`（9 类枚举、租约围栏、TTL、撤销即失效、`byok:read` 权限、离线降级状态）、`packages/cli/tests/test_local_policy.py`、`test_keychain_and_state.py`。

#### Track W3-D · 本地分级执行（`codekit` 侧，Owner: Sandbox Worker，在 W3-B 契约合入集成分支后开工）
- **文件归属**：新增 `packages/codekit/codekit/exec_readonly.py`、`packages/codekit/codekit/sandbox.py`（迁入并复用 `server/app/platform/sandbox` 核心逻辑，支持仓库只读副本挂载 `/repo`、断网、argv 命令，随后清理服务端冗余执行实现）；新增 `server/app/ai/harness/tools/generic/exec_tools.py`（`run_readonly_command` T0、`sandbox_run` T2，经设备信箱派发）
- **精确设计**（规格 §13）：`git` 只读子命令 + `rg` 白名单、argv 直传不经 shell、拒绝危险参数、输出截断与超时；沙箱断网只读挂载 `/repo` + 限资源；工具只在账号配对设备（`sandbox_run` 须设备上报 Docker 能力）时经 `toolset.compose` 下发，离线返回 `DEVICE_OFFLINE`。
- **单测**：`packages/codekit/tests/test_readonly_exec.py`（`git -c`、`--output`、`;`、`|`、路径穿越、未登记仓库全拒绝）、`test_sandbox_repo_mount.py`、`server/tests/test_exec_tools_dispatch.py`。

#### Track W3-E · 增量 SSE + 搜索演进（Owner: Streaming Worker，砍线外可延后）
- 沿用 v1 W2-C：6 事件增量 SSE（`step_change`/`tool_start`/`tool_result`/`delta`/`done`/`error`）+ `Last-Event-ID` 续传 + 思考通道不回灌；`external_search.py` 中英路由 + RRF + 远程 Rerank 降级 + `<untrusted_web_source>` 置于上下文尾部。**开工前先实测现行快照流的真实开销，收益不足则不做。**

#### Track W3-F · 链接一键导入：路由 + 代码仓库拉取 + 认证阶梯（Owner: Ingest Worker，在 W3-B/W3-C 契约合入集成分支后开工）
- **文件归属**：新增 `server/app/domains/ingest/`（`__init__.py`、`router.py`：链接分类与执行位置选择、`workflow.py`：注册 `ingest` 工作流、`plugin.py`：注册 `jd` / `profile_experience` 资源 kind）；修改 `server/app/domains/project/source_ingest.py`（分类逻辑迁入 `ingest/router.py` 后删除重复分支）、`source_codehosts.py`（保留云端可达主机的 API 浅卡）；新增 `packages/codekit/codekit/git_fetch.py`（加固拉取）、`packages/cli/interviewbuddy_cli/auth_ladder.py`（本机凭据 → GitHub Device Flow → PAT）、`packages/cli/interviewbuddy_cli/host_policy.py`（主机分层信任）；前端 `web/src/interview/chat/IngestProgressCard.tsx`（含设备码展示与「打开授权页」按钮）
- **精确设计**（规格 §19.1–§19.3）：
  1. 任意入口粘贴链接 → `run_workflow("ingest", {url})`；代码仓库/用户主页/文件/PR/commit/归档链接 → 本地设备 `source.import_url`（设备离线则排队 + 占位卡；云端可达主机先出 API 浅卡）；静态公开网页 → 云端抓取；登录墙/JS 页 → 提示插件或截图（W4-E）。
  2. 主机分层：内置 8 个代码托管自动；其他公网主机首次本地确认后信任；内网地址仅在 `device.yaml` 的 `trusted_private_hosts` 中才允许；SSH 仅对内置与已信任主机。
  3. 拉取加固严格按 §19.2（浅克隆 + blob 过滤、禁 `file://`/`ext::`、不递归子模块、跳过 LFS、fsck、体积/文件数/时长上限、归档复用 H4 闸门、只拉取不执行）。
  4. 认证阶梯严格按 §19.3；设备码阶段任务置 `awaiting_user_auth`，云端/手机/本地任一端展示码与按钮；Token 只存本机钥匙串/credential helper（0600 兜底），从不上传；PAT 只在本地端输入。
  5. 链接形态：用户主页 → Top 3 仓库选择；文件链接 → 深度卡聚焦该路径；PR/commit → 聚焦该次改动。
- **单测**：`test_ingest_router.py`、`packages/cli/tests/test_host_policy.py`（内网解析拒绝、DNS 重绑定拒绝、未知主机需确认、`file://`/`ext::` 拒绝）、`packages/cli/tests/test_auth_ladder.py`（mock `gh`/credential helper/Device Flow 轮询与过期）。

#### Wave 3 验收门禁
- 未配对设备账号：源码原语与执行工具不下发、重型旧 API 返回 `403 DEVICE_REQUIRED`、Demo 可浏览不可写；T1 5 步 Onboarding 走通；
- 存储配额与播客：300 MB 配额统计准确与超额引导生效；播客音频入对象存储（PG 无 `LargeBinary`），模拟 30 天过期后显示“音频已过期 · 一键重新生成”且首段合成即播放；
- `codekit` + CLI + 设备信箱端到端：配对设备并确认 BYOK 同步（直连厂商不经云端）→ 本地 CLI 扫本仓库导出卡片并推云端 → 手机 `390px` 拷打与点击「刷新深度卡」、触发 `knowledge.search`、代码题走 `sandbox.verify_code` → 断开设备验证全局离线状态条、入口置灰与上线续跑；
- 链接导入端到端：手机粘贴公开 GitHub 链接 → 零操作出深度卡；私有仓库且本机无凭据 → 手机显示设备码完成授权自动继续；本机已 `gh auth login` 时零操作；自建 Gitea 首次本地确认；未信任内网地址被拒；
- 通用性基准不回退；全量后端/前端/codekit/CLI 门禁通过。

---

### Wave 4：两级插件、双 Pack、创造模式与插件抓取

**分支**：`feat/wave4-plugin-packs`（基于合入 Wave 3 后的 `origin/dev`）

#### Wave 4 前置
- **咨询顾问访谈（30 分钟，设计伙伴）**：收集 5–8 道真实面试题（MBB 升级 vs 大厂战略/商分两条出口）、评分口径、最担心的 NDA 场景、常用材料格式（PPTX/PDF 占比）；产出 `docs/packs/management-consulting-interview-notes.md`（脱敏）。
- **Figma**：在已更新的 Page 01/03/04/05 基础上微调 Page 01（改为 T1 云端+CLI / T2 自托管 + 设备任务信箱 + `codekit`）并补设备离线状态条与 5 步 Onboarding 视图。

#### Track W4-A · Pack 协议、加载器与 Composer 集成 + 技能收敛（Owner: Harness Architect Worker）
- **文件归属**：新增 `server/app/ai/packs/`（`schema.py`、`loader.py`、`registry.py`、`resolver.py`，零 `domains` 导入）、`server/app/models/workspace.py`（`pack_id` + 幂等迁移）、`server/app/api/v1/packs.py`、`server/app/ai/harness/tools/toolset.py`、`server/app/domains/study/grill_engine.py`、`server/app/domains/bank/taxonomy.py`、`server/app/domains/study/builtin_skills.py`、`builtin_skills_v1.json`、`skill_directives/`、`web/src/interview/chat/builtinSkills.ts`、`SkillLauncherPopover.tsx`
- **精确设计**：
  1. Pack 目录契约：`pack.json`（元数据、`tracks`、`allowed_tools`、`workflows`、`pack_skills`、`settings_defaults`、`ui_capabilities`、`project_dimensions`、以及按 `2026-12-11-digital-twin-and-voice-coach-design.md` §5 新增的 `twin_coaching` 分身契约块）、`competencies.json`、`rubrics/`、`grill_trees/`、`coaching/delivery_habits.json`、`coaching/asr_hotwords.txt`、`skills/*.md`、`starter_bank.json`；启动 Pydantic v2 严格校验，坏包启动失败；`allowed_tools` 只能引用已注册的 Tier A 工具名。
  2. `toolset.compose` 增加 `pack.allowed_tools` 交集；技能索引 = Core 技能 + Pack 技能（Pack 可覆写 Core 技能指令）。
  3. `grill_engine.py` 改为读取 `grill_trees/*.json` 的阶段、追问目标、卡壳教学触发与复测判据，删除硬编码分支；`grill` 作为 `run_workflow("grill")` 暴露。
  4. 11 → 5 Core 技能：`/exam`（含考后失分复盘）、`/grill`、`/mianjing`、`/review`（合并 `/star` `/feynman` `/postmortem` `/drill`）、`/plan`；旧斜杠命令在解析层映射。
  5. `taxonomy.py` 从 Pack 注册表读取能力域与方向；`GET /api/v1/packs` 返回 Pack 列表与 UI 裁剪开关。

#### Track W4-B · `packs/ai-engineering/`（Owner: Domain Content Worker）
- 出口轨：`ai_agent`、`backend_distributed`、`fullstack`；Pack 技能：`/sysdesign`、`/repo`；12–15 道母题（Agent Harness/ReAct/RAG 评测/幻觉校验/高并发幂等/分布式事务/LLM 成本）+ Fail-Closed Rubric + 4 阶段项目拷打树；把现有硬编码行业内容迁入本包作为默认包。

#### Track W4-C · `packs/management-consulting/` + PPTX 脱敏 + Pack 感知前端（Owner: Consulting Pack & Frontend Worker）
- **文件归属**：新增 `packs/management-consulting/`、`web/src/lib/privacyRedactor.ts`、`web/src/interview/kit/PrivacyRedactionModal.tsx`；修改 `server/app/domains/project/ephemeral_scanner.py`（接入 `platform/documents/markdown/office_and_code.py:_parse_pptx`）、`web/src/interview/library/Collections.tsx`、`web/src/interview/chat/AddContextPopover.tsx`、`web/src/interview/onboarding/OnboardingWizard.tsx`、`web/src/interview/InterviewShell.tsx`
- **精确设计**：
  1. 双轨标尺：`consulting_upgrade`（MECE、假设驱动、商业量化与心算、Executive Presence）与 `tech_strategy_ba`（北极星指标拆解、数据抓手、跨部门落地）。
  2. Pack 技能：`/case`（澄清 → MECE Issue Tree → 量化与 Exhibit 解读（`render_visual`）→ 金字塔 Synthesis；卡壳原地给框架再换场景复测）、`/pei`（个人贡献 vs 团队功劳、客户抵制破局、量化结果归因真实性）；以 `run_workflow("case")` 承载阶段状态。
  3. 12–15 道中文咨询/战略真题（优先采用访谈收集的真实题目）+ Fail-Closed Rubric。
  4. `ui_capabilities`：`code_ide: false, repo_scan: false, docker_sandbox: false, case_exhibit: true, pptx_redaction: true, voice_asr: true, online_podcast: true`；前端据此隐藏 IDE/GitHub/沙箱入口。
  5. PPTX/PDF 上传前脱敏弹窗：自定义替换对（`真实客户名 → 某头部消费品客户A`、`具体金额 → XX亿`），文本在浏览器端替换，PPTX/PDF 携带映射表由内存解析器在送入 LLM 前替换，原文件即焚。
  6. Onboarding 接入 Pack：复用 W3-A 的 5 步 Onboarding，第 2 步接入 Pack 与出口轨选择，第 4 步接入 PPTX/PDF 脱敏弹窗，非技术 Pack（`ui_capabilities.repo_scan === false`）自动跳过第 5 步“连接电脑”。

#### Track W4-D · 创造模式（Owner: Harness Architect Worker，在 W4-A 合入集成分支后开工）
- **文件归属**：新增 `server/app/domains/authoring/`（`__init__.py`、`plugin.py`：注册 `skill` / `pack` / `profile_doc` 资源 kind；`validators.py`：复用 `ai/packs/schema.py` 与技能 Front-matter 校验）、`web/src/interview/chat/PolicyDecisionCard.tsx`（文件 Diff 预览）
- **精确设计**：按规格 §18：`create`/`update` Op 为 T2（Diff 预览），写入 `AuthoredStore`（T1 写云端 `authored_documents`，T2 写本机 `profile/`）前过 Schema 校验与密钥扫描，通过后热加载；只接受 `.md` / `.json` / `.yaml`，拒绝任何可执行扩展名与非法路径；失败返回结构化错误供 Agent 自我修正。
- **单测**：`test_authoring_resources.py`（坏 Pack 被拒、路径穿越被拒、写入后技能索引刷新）。

#### Track W4-E · 浏览器插件 + 手机截图导入（Owner: Capture Worker）
- **文件归属**：新增 `packages/extension/`（MV3：`manifest.json`、`background.ts`、`capture.ts`、`pairing.ts`、`adapters/`）、`server/app/api/v1/captures.py`、`server/app/domains/ingest/capture_extract.py`、`server/app/domains/ingest/screenshot_extract.py`；前端 `web/src/interview/chat/IngestProgressCard.tsx`（插件未安装引导与截图入口）、`web/public/manifest.webmanifest`（Android Share Target）
- **精确设计**（规格 §19.4–§19.5）：
  1. 一键链路：网页经 `externally_connectable` 发 `{url, capture_id}` → 插件后台打开标签页 → 加载完成后读取主内容 → `POST /api/v1/captures` → 自动关闭标签页；未安装时给安装引导与截图入口。
  2. 最小权限：站点 host 权限按需申请；只响应 `capture_id` 或用户点击；配对码换 `capture:write` 令牌。
  3. 提取：正文文本 + LLM 结构化为 `profile_experience` / `jd`；LinkedIn、Boss、猎聘、脉脉提供可选声明式适配器；导入前预览可删改。
  4. 截图：多图上传 → 视觉模型逐图提取 → 跨图去重合并 → 预览确认；Android PWA 注册 Share Target。
- **单测**：`test_captures_api.py`（令牌 scope、体积上限、密钥二次扫描）、`test_screenshot_merge.py`（重叠截图去重）、`packages/extension/tests/`（无 `capture_id` 不抓取）。

#### Track W4-F · 手机 3 分钟长说 + 前端分句流式 TTS + 语音通话舱 `VoiceCallPod`（Owner: Voice Coach Worker，按 `2026-12-11-digital-twin-and-voice-coach-design.md` §5 & §7.1–7.3, §7.7）
- **文件归属**：修改 `server/app/platform/asr.py`（确定性热词同音/近音替换 `normalize_hotwords`）、`server/app/api/v1/audio.py`（新增 `POST /api/v1/audio/speech` 单句口语合成端点，复用 `platform/tts.py`）、`server/app/domains/study/plugin.py`（注册 `voice.daily_mock_limit` 设置，平台额度默认每日 2 场、BYOK/`self_hosted` 不限）、`packs/ai-engineering/coaching/`（5 条工程 `delivery_habits.json` + `asr_hotwords.txt`）、`packs/management-consulting/coaching/`（5 条咨询 `delivery_habits.json` + `asr_hotwords.txt` + 预制计分 Case Exhibit 与答案键）；前端修改 `web/src/interview/voice/useVoiceRecorder.ts`（`24kbps` 单声道 Opus，支持按住说与上滑锁定免提 180s）、新增 `web/src/interview/voice/useSentenceTts.ts`（基于现有 live snapshot 前端分句、口语清洗、双缓冲队列、≤150ms Barge-in 打断、3s 超时/`spend_fuse` 无缝降级 `window.speechSynthesis`）与 `web/src/interview/voice/VoiceCallPod.tsx`（`390px` 全屏通话舱：手势内解锁 `AudioContext`、压力档位语速联动、毛玻璃盲听字幕开关、舱内 Exhibit/代码卡悬浮投影、切后台/断网恢复、「我卡住了」按钮、「先看转写再发送」开关）；日常聊天消息气泡增加 `🔊 听口语要点` 点播按钮（默认静音）。
- **单测**：`test_asr_hotwords.py`、`test_audio_speech_api.py`（含口语清洗与 `spend_fuse` 降级）、前端语音分句队列与打断单测。

#### Wave 4 验收门禁
- `packs/` Schema 校验测试；Pack 切换前后工具数与 Schema Token 对比；咨询工作区内 `code_*` 工具不下发；
- 端到端（`1440px` + `390px`）：新建咨询工作区 → 上传脱敏测试 `.pptx` → `/case`、`/pei`、`/exam`（含失分复盘）、`/mianjing`、手机播客；**由咨询顾问本人试用一次并记录反馈**；
- 通用性基准新增 10 条咨询场景用例与 5 条创造模式用例（“帮我建一个字节 Agent 岗的拷打技能”→ 审批 → 下一会话可用）且不回退；
- 抓取端到端：粘贴 LinkedIn 个人页链接（已登录）→ 标签页闪现即关 → 经历预览 → 入库；粘贴 Boss 直聘 JD 链接同理；手机上传 3 张重叠滚动截图 → 去重合并为一份经历。

---

### Wave 5：MCP 拉满 + 记忆 Dreaming + 分身上下文

**分支**：`feat/wave5-mcp-dreaming-twin`（基于合入 Wave 4 后的 `origin/dev`）

#### Track W5-A · MCP Server 升级（Owner: MCP Worker）
- **文件归属**：`server/app/ai/harness/mcp/`（`server.py` 改为注册表驱动，新增 `tools_bridge.py`、`resources_bridge.py`、`prompts_bridge.py`、`elicitation.py`）、`server/app/entrypoints/mcp_stdio.py`、`server/app/api/v1/mcp_http.py`（Streamable HTTP，本地回环 + 云端 `/mcp`）、`docs/mcp/claude-code-setup.md`
- **精确设计**（规格 §15）：
  1. Tools：由注册表自动生成全部通用工具（与 Agent 工具同源，禁止手写定义）+ `ask_coach(message, skill?, session_id?)`；风险级映射 MCP 工具注解。
  2. Resources：`interviewbuddy://capabilities`、`settings`、`resources/{kind}/{id}`、`profile/{path}`、`project-cards/{id}` 及资源模板。
  3. Prompts：Core + 当前 Pack 技能。
  4. 审批：T2 走 elicitation（客户端不支持时返回 `pending_approval` + 产品 UI 链接），T3 只能产品 UI；外部 Agent 不可批准。
  5. Progress：长工作流与设备任务进度通知。
  6. 鉴权：本地 stdio 对接本机 T2 实例（或经 CLI 令牌转发至 T1）；远程 Streamable HTTP `/mcp` 使用带 scope 的个人访问令牌（`mcp:read`、`mcp:propose`、`mcp:coach`，复用 H1）；principal `channel="mcp"`，审计记录客户端名；速率限制与熔断照常。
  7. 不做：MCP sampling、自建 OAuth 2.1 授权服务器。
- **单测**：`test_mcp_registry_parity.py`（MCP 工具集合 ≡ 注册表生成集合）、`test_mcp_policy.py`（MCP 无法批准、T3 返回 UI 链接、Demo/令牌 scope 拦截）、`test_mcp_grading_boundary.py`（外部提交答案只能经 `run_workflow` → Judge-v2）。

#### Track W5-B · 记忆 Dreaming（Owner: Memory Worker）
- **文件归属**：新增 `server/app/ai/memory/long_term/dreaming.py`、`server/app/entrypoints/workers/dream_jobs.py`（接入 `project_worker` 认领循环）、`server/app/domains/learning/dream_report.py`；前端 `web/src/interview/chat/DreamReportCard.tsx`
- **精确设计**（规格 §17 + `2026-12-11-digital-twin-and-voice-coach-design.md` §6.6–6.7）：空闲 ≥ 2 小时且当日未运行时入队；① 去重合并/NLI 冲突消解/衰减 ② 从当天会话与考试提炼薄弱点 → 记忆与复测任务提案 ③ 归纳用户高效理解结构更新工作区 `agent.md` 的 `## 对内讲解风格`（固定双区块、每区 ≤8 条去重覆盖，不降级 `## 对外考场标尺`，走 `T1` 审计附撤销）并维护 `delivery_habit` 有机会场次干净计数 ④ 预生成明日复测题与播客稿 ⑤ 梦境晨报；全部改动经 `PolicyEngine`；不碰证据层；设置 `dreaming.enabled`（T1 云端默认 `false`、T2 自托管默认 `true`）、`dreaming.nightly_token_budget`（默认 1,000,000/人/晚；T1 云端开启须 BYOK），并受全站熔断约束。
- **单测**：`test_dreaming.py`（预算触顶即停、`required` 下零直接写入、证据层零变化、同日幂等、`agent.md` 双区块长度上限与去重）。

#### Track W5-C · 分身上下文 + M1 懂我 + M2 30 分钟语音模拟面 + M3 考后复盘（Owner: Context, Twin & Mock Worker，与 W5-B 并行，严格按 `2026-12-11-digital-twin-and-voice-coach-design.md` §6–§11）
- **文件归属**：新增 `server/app/models/knowledge_link.py` + `server/migrations/<date>_knowledge_links.sql`、`server/app/domains/learning/knowledge_links.py`、`server/app/domains/learning/profile_card.py`、`server/app/domains/learning/delivery_habits.py`、`server/app/domains/project/intake_workflow.py`（注册 `project_intake` 工作流与 15 分钟冷启动建档）、`server/app/domains/project/debrief_workflow.py`（注册 `interview_debrief` 考后复盘工作流：逐字稿脱敏导入 + 3 分钟语音速记 → 角色对齐互换 → 🟢/🟡 `Missed Flex`/🔴 三色对账 → 回流面经库与 `RETEST`）、`server/app/domains/project/narratives.py`（讲述稿与答案库）、`server/app/ai/harness/context/auto_recall.py`；扩展 `server/app/ai/harness/workflow/mock_graph.py` & `session_mode.py` & `server/app/models/exam.py`（`Exam.KIND_VOICE_MOCK = "voice_mock"`，30 分钟弹性模拟面场控：`probe_deeper|bottom_reached|move_on` 语义信号 + Python 时间预算推进 + 单题上限 6 + 全场 ≥8 问 + 尾部挂钟指令 + 「我卡住了」降级 `ASSISTED` + 标尺母题交卷 `TRANSCRIPT_CONFIRMED` 后经 `rubric_judge` 计分并产出异步战报）；修改 `server/app/domains/study/chat/prompt_composer.py`（四块底牌卡锁入 `messages[0]` + 双态教练契约 + `session.coach_feedback` 频控开关）、`server/app/ai/rag/pipeline.py`（关联一跳扩展）；前端新增 `web/src/interview/settings/TwinProfile.tsx`（`/settings/twin`「分身眼中的你」来源透明与一键纠偏页）、`web/src/interview/chat/CoachRetakeCard.tsx`（改口重练卡 + 60s 遮稿重说 + 消息旁「帮我改口重练」入口）、`web/src/interview/chat/JdBattlegroundCard.tsx`（JD 攻防沙盘卡 P1）
- **精确设计**（规格 §20.2–§20.6 & 分身语音规格 §6–§8）：
  1. **M1 懂我（P0）**：15 分钟冷启动建档（空字段显式提示不编造）；四块底牌卡（≤1,200 tokens，会话内锁定不变：求职靶心含活跃 JD Top 3、项目底牌含已知局限、`SkillState` 强弱项与最近 3 次失分点、盯防表达病灶 ≤2 条）；`/settings/twin` 逐条展示 provenance 并支持 `T1` 纠偏与编辑 `agent.md`；免口令双态契约（请教知识时拿用户项目举例并主动点出项目局限与优化点、不弹重练卡；演练作答时防穿帮 + `coach_retake_card`，无当轮原话不渲染表达栏，主动弹卡 ≤3 张/会话）；`delivery_habit` 按「有机会场次」晋升（≥2）与销项（连续 3 次未犯）；`agent.md` 双轨沟通进化（对内讲解舒适区 vs 对外考场目标职级专业度，T1 撤销）。
  2. **M2 30 分钟语音模拟面与战报（P0/P1）**：`jd_battleground_card`（P1）一键进 `VoiceCallPod`；`StudySession(active_mode="voice_mock")` 承载全量对话与定制深挖，关联只含已审标尺母题（咨询 Case 须引用预制 Exhibit 与答案键）的 `Exam(kind="voice_mock")`，`rubric_judge` 零修改；交卷对标尺题过 `TRANSCRIPT_CONFIRMED` 确认热词替换，未用「我卡住了」的首答更新 `SkillState`；异步生成战报（JD 匹配度、标尺得分、表达病灶统计、90s 本人证据嘴替稿、实测成本、一键排入 `LearningTask` + 1/3/7d `RETEST`）。
  3. **M3 考后复盘舱（P1）**：逐字稿经浏览器 `privacyRedactor.ts` 脱敏确认后导入（或 3 分钟考后语音速记），服务器零原始长音频落盘；角色对齐 + 三色对账（重点抓 `🟡 Missed Flex` 证据中有但考场未讲的亮点并附证据链接与 90s 嘴替稿）+ `PolicyDecisionCard` 批量回流。
  4. `knowledge_links` 表与 6 种关系、`project_intake` 反向访谈至可答率 ≥90%、讲述稿（1/3/10 分钟）与 30 题参考答案照常完整交付。
- **单测**：`test_knowledge_links.py`、`test_profile_card_budget.py`、`test_auto_recall.py`、`test_project_intake.py`、`test_delivery_habits_lifecycle.py`（3 次无关闲聊不销项、3 次有机会场次未犯销项）、`test_voice_mock_director.py`（单题追问 ≥5 层与 6 层硬顶、「我卡住了」降级 `ASSISTED`、`messages[0]` SHA-256 恒定）、`test_interview_debrief.py`（Missed Flex 证据绑定）。

#### Wave 5 验收门禁
- 在 Claude Code 中接入本地 stdio MCP：用自然语言完成“拷打我这个仓库并把薄弱点加进明天计划”，计划写入触发审批且只能在产品侧批准；技能以斜杠命令出现；
- 云端远程 MCP 使用 scope 令牌可读不可越权；
- Dreaming 在隔离实例跑一晚：晨报生成、审批后生效、Token 不超预算；
- 分身端到端：导入本仓库 → 完整度与可答率报告 → 反向访谈至可答率 ≥ 90% → 新会话中 Agent 不经提示主动引用此前失分点与项目事实且标注来源；通用性基准新增分身质量指标（可答率、一致率、召回精度）；
- 通用性基准与全量门禁不回退。

---

### Wave 6：开源 60 秒上手 + 实证 Benchmark + 文档/ADR

**分支**：`docs/wave6-oss-benchmarks-storefront`（基于合入 Wave 5 后的 `origin/dev`）

#### Track W6-A · T2 自托管一键 60 秒上手（`interviewbuddy selfhost up`，Owner: DevOps Worker，砍线外可延后）
- 按规格 §21.10：`DEPLOYMENT_PROFILE=self_hosted` 默认 `APP_SECURITY_PROFILE=oss_local`（保留 `hardened` 完整 G5/G6/F6 档位）；`interviewbuddy selfhost up` 拉起 `docker compose`（服务端 + 网页 + PG）→ 等待就绪 → 生成一次性回环配对码 → 宿主机原生 CLI 设备 Agent 自动配对（无 sidecar 容器）→ 浏览器打开本机 Onboarding（自动跳过“连接电脑”）并输出 MCP 接入指引。

#### Track W6-B · 可复现 Benchmark（Owner: Eval Worker）
- 新增 `server/scripts/run_public_benchmarks.py`、`docs/benchmarks/latest-summary.md`，标明模型/样本数/复现命令：
  1. **通用性**：Wave 2 前后任务完成率、越权写入数、平均回合（头条指标）；
  2. **工具面与缓存**：逐轮插拔 vs 恒定工具面的 Schema Token 与 Prefix Cache 命中率；
  3. **防幻觉**：D9 伪造引用拦截率 + D1 Judge Meta-Eval 对齐度；
  4. **2C2G 资源画像**：去 ONNX 前后镜像体积与空闲/峰值内存；
  5. **安全边界**：提示注入用例下本地执行/设备任务/MCP 的越权成功数（必须 0）；
  6. （若 W3-E 落地）增量 SSE 的 TTFT 与 payload 对比。

#### Track W6-C · 文档与 ADR（Owner: Docs & Architecture Worker）
- 重写 `README.md` / `README.en.md` / `ARCHITECTURE.md`（同步到真实代码，替换停留在 `2026-11-30` 的叙述）/ `docs/getting-started.md`；
- 新增 ADR：`0014-generic-harness-and-policy-engine.md`（从正则门控工作流到恒定通用工具 + 策略引擎）、`0015-two-tier-plugins-declarative-packs-and-creation-mode.md`（与 DSH/Cordis 可执行插件的取舍）、`0016-entry-agnostic-core-mcp-and-agent-roles.md`（Agent 是角色不是身份、评分只在内核）、`0017-authored-layer-files-and-memory-dreaming.md`、`0018-storage-split-quotas-and-object-store.md`（300 MB 配额 + 播客对象存储 30 天 + `codekit` 三层本地存储）；`packs/CONTRIBUTING_PACK.md`（以咨询包为样例的 5 分钟贡献指南）。

---

## 五、`/teamwork` 派发与协作协议

> [!TIP]
> 1. **严格按 Wave 顺序串行合入 `dev`**；Wave 2 内部 Track 0 → A 串行，B/C 在 A 契约合入集成分支后并行；Wave 3 内部 W3-A 与 W3-B 并行先行，契约合入集成分支后 W3-C / W3-D / W3-F 并行（W3-E 可延后）；Wave 4 内部 W4-D 在 W4-A 契约合入后开工；其余 Track 并行，**每个 Worker 只改自己声明的文件归属**。
> 2. **每个 Wave 开工前**：由协调者基于本计划与设计规格写出该 Wave 的逐任务 TDD 计划（`docs/superpowers/plans/<date>-wave<N>-*.md`），负责人确认后派发。
> 3. **每个 Wave 完工 4 步**：① 独立只读 Review（DAG、≤550 行、工具面恒定、零门控正则、迁移即删除、评分只在内核、非 web 通道不可批准、`DEPLOYMENT_PROFILE` 不出 `platform/runtime/`）；② 全量 `python server/run_isolated_tests.py tests -q --tb=short` + `web/` test/typecheck/build（Wave 3 起加 `packages/codekit` 与 `packages/cli` 单测）；③ UI/API 变更浏览器实测（`standard`、`owner`、只读 Demo、双主题、`390px`）；④ PR 合入 `dev`，记录 SHA 并落盘 Handoff。
> 4. **全部 Wave 在 `dev` 验收后**：负责人 Lueyu 验收最终 `dev` SHA，走 `dev → master` 发布 PR，按 ecs-cloud-deploy 部署 `DEPLOYMENT_PROFILE=cloud` 轻云端（含阿里云 OSS 播客对象存储、300 MB 配额、SiliconFlow、Bocha/Tavily 与全站日熔断）。
