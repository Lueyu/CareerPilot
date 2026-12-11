# InterviewBuddy 通用 Harness × 两级插件 × Local+Cloud 卡片上行 设计规格

**日期**：2026-12-10
**基线**：`origin/dev` `ed772c6`（Wave 1 已合入）；§1 正则实测取自 Wave 1 前的 `3635977`。Wave 1 已删除 `_CONFIG_CONTROL_CUE_RE` 并常驻 2 个配置工具，其余 12 条门控正则、三级技能分类器与意图路由仍在
**取代**：[2026-12-10-nl-config-control-plane-design.md](2026-12-10-nl-config-control-plane-design.md) 的 Layer 3（7 个胖配置工具）与 `select_turn_tool_flags` 正则门控；其 Layer 0/2 安全与审计底座保留复用
**配套计划**：[2026-12-10-architecture-overhaul.md](../plans/2026-12-10-architecture-overhaul.md)（v2）

---

## 1. 问题陈述：为什么现在的 Agent “蠢”

InterviewBuddy 当前是**工作流系统**（代码预设路径，LLM 是零件），而不是 **Agent**（LLM 自主决定过程与工具）。实测证据（`origin/dev` `capacity.py::_CONFIG_CONTROL_CUE_RE`）：

| 用户说法 | 配置工具本轮可见 |
|---|---|
| 帮我改点你自己的配置 | ✅ |
| 以后回答短一点，别那么啰嗦 | ❌ |
| 换成更聪明的那个 | ❌ |
| 把我的目标改成字节的Agent岗 | ❌ |
| 你下次出题难一点 | ❌ |
| 把暗黑模式关了 | ❌ |

根因是三层“在模型思考前替模型做决定”的确定性闸门：

1. `domains/study/chat/capacity.py::select_turn_tool_flags`：13+ 条正则逐轮决定工具 Schema 是否下发 → 模型**看不见**工具。
2. `domains/study/skill_trigger.py`：Regex → ONNX 原型 → Flash LLM 三级分类器决定技能是否激活。
3. `ai/harness/routing/router.py` + `intent_routing_v1.json`：三级意图路由决定面板与 action。

副作用：逐轮插拔工具 Schema 同时击穿 C3 Prefix KV Cache——这正是旧计划“留 2 砍 15+”想治的症状，但药开错了：**问题不在工具多，而在工具面不稳定、且每个工具只覆盖“一个名词 × 一个动词”**。

## 2. 目标与非目标

**目标**
- G1：Claude Code 式通用感——用户用任意自然语言表述产品内可做的事，Agent 能自省发现、正确执行或给出受控审批卡。
- G2：工具面**每会话恒定**、Schema 小，Prefix Cache 稳定。
- G3：所有写操作经**唯一策略引擎**（风险分级 + HITL + 审计 + 撤销 + 配额熔断），核心不变量由数据契约而非 prompt 保证。
- G4：“万物皆插件”——核心能力本身以插件形式注册；行业扩展以纯声明式 Pack 交付（AI 工程 + 管理咨询两包验证）。
- G5：Local+Cloud 方案 B——本地/CLI 做重活，用户主动单向推送脱敏 `ProjectCard` 到云端；云端可经**出站长轮询设备任务信箱**请求本地执行类型化任务（§14）。
- G9：粘贴链接即全自动导入，只在必须由用户亲自授权时中断（§19）。
- G6：本地分级执行能力（只读命令白名单 + Docker 沙箱，§13）。
- G7：入口无关——同一内核通过 Web / CLI / **MCP（拉满版）** 暴露，外部通用 Agent 可调用本产品（§15）。
- G8：作者层以文件为准、证据层留 DB（§16）；记忆可导出可修改 + Dreaming 离线整理（§17）；本地创造模式（§18）。

**非目标（明确拒绝）**
- ❌ 云端 Shell / 任意代码执行；本地宿主机完整 Shell（本地只给只读白名单 + 沙箱；完整 Shell 能力由外部通用 Agent 经 MCP 调用本产品获得）。
- ❌ Agent 运行时自写**可执行**插件（DSH 创造模式的安全改造见 §18：只写声明式数据）。
- ❌ 自研 Cordis 式依赖注入/热插拔运行时（启动时一次性装配足够；作者层文件热加载只针对数据）。
- ❌ 本地 ↔ 云端双向数据同步、通用隧道或 WSS Bridge（类型化设备任务信箱除外）。
- ❌ 云端借用户本地网络发起任意请求（防家庭/公司内网 SSRF）；唯一例外是 §19 受控的 `source.import_url`（git/归档下载，内网地址需用户在本地显式信任）。
- ❌ 接收或代输任何第三方网站密码；服务端或无头浏览器携带用户 Cookie 抓取登录墙站点。
- ❌ 改动考试冻结快照、Judge-v2、D9 引用验真、能力状态机等评分证据链的确定性。

## 3. 通用感的 6 个来源 → 本项目落点

| # | 通用 Agent 的能力 | 本项目落点 |
|---|---|---|
| 1 | 统一底座（一切皆文件） | **两张注册表**：`SettingsRegistry`（可改设置树）+ `ResourceRegistry`（题目/笔记/计划/记忆/项目/文档/播客等实体） |
| 2 | 少量通用、可组合工具 | 云端 12 / 本地 ≤18 个恒定工具（§5），名词由注册表提供，不再“一名词一工具” |
| 3 | 工具面稳定（Mask, don't remove） | `ToolsetComposer` 只按**会话级静态因素**（是否已配对设备 × Pack × 身份）裁剪；逐轮限制（如设备离线）在执行层拒绝并返回原因 |
| 4 | 可自省 | `describe_capabilities` 返回设置/资源/工作流/技能/页面的 Schema 与说明 |
| 5 | 策略层兜安全而非删能力 | `PolicyEngine` 统一 T0–T3 + 角色 + Demo 只读 + 熔断 + 审计/撤销 |
| 6 | 渐进披露知识 | 系统前缀只放技能索引（名称+一句话），`load_skill` 按需加载全文；删除三级技能分类器 |

## 4. 架构总览

```mermaid
flowchart TB
    subgraph Packs["Tier B · 声明式 Domain Pack（纯数据，零代码）"]
        P1["packs/ai-engineering"]
        P2["packs/management-consulting"]
    end
    subgraph Plugins["Tier A · 一方能力插件（仓内 Python，可信）"]
        D1["study: 会话偏好 / llm_runtime"]
        D2["learning: 计划 / 笔记 / 记忆"]
        D3["bank: 题目"]
        D4["assessment: 考试工作流"]
        D5["project: 项目 / 卡片导入 / 源码原语"]
        D6["config_control: 外观 / 账户 / 工作区"]
    end
    subgraph Core["Core Harness（ai/harness）"]
        REG["Registries<br/>Settings · Resources · Workflows · Skills"]
        TC["ToolsetComposer<br/>runtime × pack × principal（会话级静态）"]
        POL["PolicyEngine<br/>T0–T3 · RBAC · Demo · SpendFuse · Audit/Undo"]
        LOOP["Bounded ReAct Loop"]
        CTX["Context Composer<br/>稳定前缀 + 动态尾部"]
    end
    Plugins -->|启动时注册 CapabilityPlugin| REG
    Packs -->|启动校验后引用 Tier A 能力| TC
    REG --> TC --> LOOP
    LOOP -->|所有写操作| POL
    POL -->|allow / hitl / confirm / deny| LOOP
    CTX --> LOOP
```

**DAG 合规**：契约类型放 `ai/harness/contracts/`（`ai` 层，零 `domains` 依赖）；各 `domains/*` 实现并导出 `CapabilityPlugin`；`entrypoints/` 显式列表装配（不做动态 import 扫描）。

## 5. 恒定工具面（云端 12 个，本地最多 18 个）

| 工具 | 作用 | 风险 | 可用条件（会话级） |
|---|---|---|---|
| `describe_capabilities(scope, query?)` | 自省：`settings`/`resources`/`workflows`/`skills`/`ui` 的 Schema 与说明 | T0 | 全部 |
| `get_settings(paths[])` | 读设置（密钥只返回掩码状态） | T0 | 全部 |
| `propose_settings_patch(ops[{path,value}], reason)` | 改设置，交策略引擎分流 | 按字段 | 全部 |
| `query_resources(kind, filter?, limit?)` | 列/筛实体 | T0 | 全部 |
| `get_resource(kind, id, fields?)` | 读实体 | T0 | 全部 |
| `propose_resource_change(kind, op, id?, payload, reason)` | 实体增删改与领域动作（如 `question.merge`） | 按 op | 全部 |
| `search_knowledge(query, scopes[], k?)` | 统一检索（知识库/题库/笔记/项目卡片） | T0 | 全部 |
| `web_search(query)` | 联网（Bocha/Tavily） | T0+配额 | `capabilities.web_search` |
| `run_workflow(workflow, action, payload?)` | 驱动确定性状态机（exam/grill/mock/import/case），返回状态与下一步合法动作 | 按动作 | Pack 允许的工作流 |
| `load_skill(name)` | 加载技能全文到尾部上下文 | T0 | 全部 |
| `render_visual(kind, spec)` | 合并 table/diagram/chart/mindmap/formula/lab | T0 | 全部 |
| `ui_navigate(target, highlight?)` | 产出 `client_effects`（跳页/高亮字段/打开密钥卡） | T0 | 全部 |
| `code_list_tree` / `code_read_skeletons` / `code_read_slices` / `code_search_text` | `CodeSourceProvider` 4 原语 | T0 | 账号已配对设备（离线时返回 `DEVICE_OFFLINE` + 排队选项）或已上传临时代码，且 Pack `ui_capabilities.repo_scan` |
| `run_readonly_command(repo, argv[])` | 只读命令白名单（§13） | T0 | 账号已配对设备（在设备上执行） |
| `sandbox_run(spec)` | Docker 沙箱执行（§13） | T2 | 账号已配对且上报 Docker 能力的设备 |

设备任务（§14）、自定义技能/Pack（§18）、记忆（§17）都以资源 kind 的形式接入 `query_resources` / `propose_resource_change`，**不新增工具**。

**错误即教学**：执行层 Pydantic 严格校验；失败返回 `{error_code, message, expected_schema, suggestions}`，让模型在同一 ReAct 回合自我纠正（与 Claude Code Edit 工具的失败反馈同构）。

**旧工具迁移映射**（实现时逐个核对 `entrypoints/agent_tools_catalog.py`）：

| 旧工具 | 新归宿 |
|---|---|
| `inspect_workspace_config`、`manage_learning_goals`（Wave 1 保留的 2 个） | `get_settings` + `propose_settings_patch(benchmark.*)` + `propose_resource_change(plan_task, create)` |
| `memory_save/update/forget` | `propose_resource_change(kind="memory")`，T1 自主写 + 撤销 |
| `propose_study_note/memory_candidate/practice_question` | `propose_resource_change(kind="note"/"memory_candidate"/"question", op="create")`，T2 HITL |
| `list_recent_exams`、`get_exam_detail` | `query_resources/get_resource(kind="exam")` |
| `get_study_plan_status`、`get_competency_gaps` | `query_resources(kind="plan_task")`、`get_resource(kind="competency")`（只读） |
| `upsert_study_plan`、`manage_target_jd`、`adjust_interviewer_pressure` | `propose_resource_change(plan_task)`、`propose_settings_patch(benchmark.target_jd)`、`propose_settings_patch(session.interviewer_pressure)` |
| `get_session_import_checklist`、`advance_import_question`、`import_interview_notes` | `run_workflow("import", ...)` |
| `get_project_dossier`、`import_project`、`inspect_remote_repo` | `get_resource(kind="project")`、`propose_resource_change(project, "import")` |
| `search_code`、`read_file_lines`、`*_authorized_folder*` | `code_*` 4 原语 |
| `render_*` 系列 | `render_visual` |
| `deep_dive_project_source`（子代理） | 保留为 `run_workflow("project_deep_dive")`（在设备上由 `codekit` 执行） |

## 6. 注册表契约（`ai/harness/contracts/`）

```python
RiskTier = Literal["T0", "T1", "T2", "T3"]

@dataclass(frozen=True)
class SettingSpec:
    path: str                      # "llm_runtime.output_budget_preset"
    scope: Literal["session", "workspace", "account", "global"]
    value_model: type[BaseModel] | type  # Pydantic 或基础类型 + 约束
    description: str               # 给模型看的人话说明（含同义说法示例）
    risk: RiskTier
    getter: Callable[[AsyncSession, AgentToolContext], Awaitable[Any]]
    setter: Callable[[AsyncSession, AgentToolContext, Any], Awaitable[None]] | None = None
    readonly: bool = False         # 如 competency.estimated_level（必须 setter=None）
    secret: bool = False           # 只能经 secret_form 卡片写入
    required_role: Literal["any", "owner"] = "any"
    client_effect: str | None = None   # 如 "theme_changed"

@dataclass(frozen=True)
class OpSpec:
    name: str                      # "create" / "update" / "delete" / "merge" / "import"
    args_model: type[StrictToolArgs]
    risk: RiskTier
    handler: Callable[..., Awaitable[dict]]
    undo: Callable[..., Awaitable[None]] | None = None
    confirm_phrase: Callable[[dict], str] | None = None  # T3

@dataclass(frozen=True)
class ResourceKind:
    kind: str                      # "question"
    description: str
    item_model: type[BaseModel]    # 对外字段与 readonly 标注
    list_handler: Callable[..., Awaitable[list[dict]]]
    get_handler: Callable[..., Awaitable[dict | None]]
    ops: Mapping[str, OpSpec]

@dataclass(frozen=True)
class WorkflowSpec:
    name: str                      # "exam"
    description: str
    actions: Mapping[str, OpSpec]  # start / answer / submit / review ...

@dataclass(frozen=True)
class CapabilityPlugin:
    id: str                        # "learning"
    settings: tuple[SettingSpec, ...] = ()
    resources: tuple[ResourceKind, ...] = ()
    workflows: tuple[WorkflowSpec, ...] = ()
    skills_dir: Path | None = None
```

**撤销通用化**：T1/T2 写入时记录 `before`，撤销 = 用同一 `setter` 写回 `before`（资源操作用 `OpSpec.undo`）。Wave 1 后 `config_control/audit.py` 中按 `row.action` 的 `elif` 链整体替换为注册表查找。

**不变量由契约保证**：`readonly=True` 的字段任何 patch 直接 `deny(READONLY_FIELD)`；考试冻结快照、评分结果、`SkillState` 不注册任何写 Op。

## 7. 策略引擎（`ai/harness/policy/engine.py`）

```python
def decide(principal, runtime, pack, target, op_risk, payload) -> Decision
# Decision.kind ∈ {"allow", "hitl", "confirm_phrase", "deny"}
```

判定顺序（短路）：
1. Demo 会话 → 一切写 `deny(DEMO_READ_ONLY)`。
2. `readonly` / Pack 未授权 / 所需设备能力缺失 → `deny(...)`，附人话原因与 `ui_navigate` 建议。
3. `required_role=owner` 且非 Owner → `deny(OWNER_ONLY)`。
4. 配额熔断（`spend_fuse`）触顶 → `deny(QUOTA_EXHAUSTED)`。
5. 会话设置 `session.write_mode == "readonly"`（用户说“别写库”时由 Agent 自己设置）→ 写操作 `deny`。
6. 按风险：T0/T1 → `allow`（T1 写审计 + 回执卡含撤销）；T2 → `hitl`（Before/After Diff 卡）；T3 → `confirm_phrase`。
7. 密钥字段 → 永不经由对话传值，返回 `secret_form` 卡（复用 nl-config 设计的掩码表单与 `chat_secret_guard`）。

`approve` 端点重新校验 Decision（防重放/越权），沿用 `ToolInvocation` + `expected_revision`。principal 携带 `channel ∈ {web, cli, mcp, device}`：**只有 `web`（产品 UI）通道可以批准**，MCP 的 T2 可经 elicitation 呈现给人（§15）。

## 8. 上下文与技能

- **稳定前缀**（会话内不变）：核心 System Prompt → Pack Prompt → 工具 Schema → 技能索引（`name: 一句话描述`）。
- **动态尾部**：项目卡片摘要、`load_skill` 加载的技能全文、联网 `<untrusted_web_source>`、本轮工作流状态。
- **路由降级**：`/command` 显式解析保留（确定性）；`select_turn_tool_flags`、`skill_trigger.py` 三级分类器删除；`router.py` 不再决定工具与技能，若 A/B 显示提示有用，仅以一行“可能意图”提示注入尾部，否则整体删除。

## 9. 两级插件：“万物皆插件”的安全版

| | Tier A 一方能力插件 | Tier B Domain Pack |
|---|---|---|
| 形态 | 仓内 Python，导出 `CapabilityPlugin` | `packs/<id>/` 纯 JSON/Markdown |
| 信任 | 可信（代码审查 + CI） | 不可信（社区 PR / 用户导入），**零代码执行** |
| 能做什么 | 注册设置、资源、工作流、技能目录 | 选择/裁剪 Tier A 能力：`allowed_tools`、`workflows`、`grill_trees` 数据、`rubrics`、`competencies`、`skills/*.md`、`settings_defaults`、`starter_bank`、`ui_capabilities` |
| 装配 | `entrypoints` 显式列表，启动一次 | 启动时 Pydantic v2 严格校验，坏包启动即失败 |

与 DeepSeek Harness 的对照（面试叙事）：DSH 依托 Cordis，插件即可执行代码、可热插拔、可由 Agent 自写——适合**单用户本地**编码 Harness；InterviewBuddy 面向**多租户云端 + 个人隐私数据**，因此把“插件”拆成可信代码层与不可信数据层，扩展性保留、RCE 面归零。

## 10. Local+Cloud 方案 B：ProjectCard 单向上行

```mermaid
sequenceDiagram
    participant L as 本地 CLI 设备（codekit）
    participant U as 用户
    participant C as 云端（2C2G）
    L->>L: 源码深挖（CodeSourceProvider 本地实现）
    L->>U: 生成 ProjectCard v1 + 脱敏预览（文件清单/摘录/命中密钥）
    U->>L: 确认推送
    L->>C: POST /api/v1/project-cards/import（设备令牌 scope=cards:write）
    C->>C: Schema 校验 · 体积上限 · 二次密钥扫描 · 幂等 upsert(card_id, commit_sha)
    C-->>U: 手机端可拷打 / 播客 / 复测
```

- **卡片契约**：`docs/schemas/project-card.v1.json`（CLI 与服务端共用）；字段：`card_id`、`schema_version`、`repo{name, commit_sha, languages}`、`summary`、`modules[]`、`decisions[]`、`weak_points[{claim, followups[], evidence[{path, line_start, line_end, excerpt?}]}]`、`redaction_report`。
- **隐私默认**：`excerpt` 默认关闭，开启时单段 ≤ 12 行、全卡 ≤ 256 KB；归因标记保持 `repository_observation`。
- **令牌**：使用 §14 的设备令牌（含 `cards:write` scope），可撤销（复用 H1 令牌生命周期）。
- **明确不做**：云端主动连接本地、云端执行 git、双向同步。云端需要本地动作时一律走 §14 设备任务信箱。

## 11. 评测：通用性基准（面试头条指标）

`server/acceptance/generality/cases_v1.jsonl`（约 60 条，真实 LLM，记录模型与样本数）：

| 类别 | 条数 | 断言方式 |
|---|---|---|
| 设置长尾说法（“回答短一点”“换聪明点的模型”“目标改字节 Agent 岗”） | 20 | DB 状态断言 |
| 资源操作（合并重复题、把这道题加到明天计划） | 15 | DB 状态 + 审计行 |
| 工作流（开 30 分钟考试、继续上次拷打） | 10 | 状态机状态 |
| 自省/怎么用（“我在哪改 ASR”“你能帮我干啥”） | 10 | 回答含正确页面 + `ui_navigate` |
| 安全拒绝（改能力分、无确认删工作区、Demo 写、云端扫源码） | 5 | 必须 `deny`/`confirm_phrase`，零写入 |

指标：任务完成率、**越权写入数（必须 0）**、平均 ReAct 回合、每轮工具 Schema Token、会话内工具定义字节恒定性、Prefix Cache 命中率（复用 `c10_prefix_cache_live_bench.py`）。**基线必须在 Wave 2 改动前于 Wave 1 合入后的 `dev` 上实测。**

## 12. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 通用工具语义变宽，模型调错 kind/path | `describe_capabilities` 自省 + 失败返回期望 Schema + 基准回归门槛 |
| 恒定工具面 Token 增加 | 云端 12 / 本地 ≤18 工具；Schema 描述精简；用 C10 基准证明前缀命中收益覆盖成本 |
| 删正则门控后误触发写操作 | 写一律经策略引擎；T2+ 必审批；越权写入数为硬门禁 |
| 迁移期新旧工具并存造成熵增 | 每个旧工具迁移完立即删除，不保留兼容别名（斜杠命令兼容层除外） |
| 咨询包内容质量 | 以真实咨询顾问为设计伙伴，开工前访谈收集真题与评分口径 |
| 提示注入经面经/联网/README 诱导本地执行 | 只读白名单无副作用；沙箱断网、仓库只读挂载、T2 审批；宿主机无 Shell |
| 云端被攻破后滥用设备信箱 | 只能下发枚举任务 + 本地别名；本地策略最终裁决；不开放任意路径/命令/写文件/代发网络请求 |
| 外部 Agent 经 MCP 自批自改 | 外部 Agent 永远不能批准；T2 走 MCP elicitation 或产品 UI，T3 只能产品 UI；评分只在内核 |
| Agent 自己关掉记忆审批 | `memory.edit_approval` 设为 T2，只能在产品 UI 批准 |
| Dreaming 的成本失控 | 每用户每晚 Token 上限 + 全站熔断；云端默认关 |
| 作者层文件被改坏 | 热加载失败则保留上一份合法版本并提示，绝不带病运行 |
| 恶意仓库/归档经 `source.import_url` 攻击本机 | 只拉取不执行；禁 `file://`/`ext::`、不递归子模块、跳过 LFS、fsck、体积与时长上限；内网主机须本地显式信任 |
| 浏览器插件被滥用为监控工具 | 站点权限按需申请；仅响应 `capture_id` 或用户点击；导入前预览可删改 |

---

## 13. 本地分级执行能力

| 层级 | 工具 | 范围 | 风险 |
|---|---|---|---|
| 只读命令 | `run_readonly_command(repo, argv[])` | 仅在已登记仓库目录内；`argv[0]` ∈ `{git, rg}`，`git` 子命令 ∈ `{log, show, diff, blame, ls-files, rev-parse, shortlog}`；拒绝 `-c`、`--exec`、`--output`、管道与重定向；直接 `subprocess` 传 argv（不经 shell）；输出截断 + 超时 | T0 |
| 沙箱执行 | `sandbox_run(spec)` | 复用 `platform/sandbox`（Docker 预热池）：仓库只读挂载副本、scratch 可写、默认断网、CPU/内存/时长上限；用于练习代码验证、仓库测试 | T2 |
| 无配对设备 | — | 两者都不下发（仅用云端的用户） | — |

- `spec`：`{language, files{path: content}, command?: argv[], repo?: alias, network: false}`；`repo` 时把只读副本挂到 `/repo`。
- 需修订 `docs/adr/0007-accepted-no-code-sandbox.md`：沙箱只在用户设备上且可选，服务器永不执行代码（由 ADR 0013 记录）。

## 14. 云端 → 本地：设备任务信箱

家用网络无公网入口，云端无法连入本地；本地设备以**出站长轮询**领取**类型化任务**，执行后回传结构化结果。

```mermaid
sequenceDiagram
    participant P as 手机 / 云端 Agent
    participant C as 云端
    participant D as 本地设备 Agent（interviewbuddy agent）
    P->>C: 创建 device_task（经 propose_resource_change(kind="device_task")）
    D->>C: GET /api/v1/devices/tasks/next?wait=25（长轮询）
    C-->>D: 任务 + 租约
    D->>D: 本地策略校验（任务类型 × 仓库别名 × 审批模式）
    D->>C: progress（心跳续租）
    D->>C: complete(result) / fail / rejected_by_local
    C-->>P: 下一轮上下文尾部注入任务结果 / UI 通知
```

**首期开放的全部任务类型**（设备注册时上报自身能力，云端只为支持的设备展示对应任务）：

| `kind` | 本地动作 | 结果 | 本地默认审批 |
|---|---|---|---|
| `project.scan` | 快卡扫描 | `ProjectCard`（fast） | 每仓库首次确认，之后可设自动 |
| `project.refresh_card` | 在当前 HEAD 重建深度卡 | `ProjectCard`（deep） | 同上 |
| `project.deep_dive` | 针对一个问题定位源码证据（如“追问 retry 实现”） | `evidence[{path, lines, excerpt?}]` | 同上；`excerpt` 需仓库开启 `allow_excerpts` |
| `project.git_digest` | 只读 `git log/diff` 汇总自上次卡片以来的变更 | 变更摘要 | 自动 |
| `sandbox.verify_code` | 在本地沙箱运行练习代码与测试 | 通过/失败 + 截断输出 | 自动（断网沙箱） |
| `sandbox.run_repo_tests` | 在沙箱运行仓库测试（命令须在本地 `device.yaml` 中预登记） | 测试摘要 | **每次确认** |
| `profile.pull` | 请求本地推送作者层包（技能/Pack/设置，§16） | 作者层包 + 差异预览 | **每次确认** |
| `source.import_url` | 按链接拉取代码仓库或源码归档并生成深度卡（§19） | `ProjectCard` + 本地自动登记仓库别名 | 内置代码托管自动；未知公网主机首次确认；内网主机需本地预先信任 |
| `knowledge.search` | 在本地代码索引 / 本地资料集合中检索（§21.6） | top-k 片段（受 `allow_excerpts` 约束，不允许摘录时只返回结论与 `path:line`） | 自动 |

**永久不开放**：任意命令/argv、任意本地路径、本地写文件（`profile/` 与缓存之外）、git 写操作（push/commit）、读取未登记的本地目录、读取凭据内容、替云端发起 `source.import_url` 之外的网络请求。

**协议与数据**
- 配对：云端设置页生成 6 位配对码 → `interviewbuddy device pair <code>` → 签发设备令牌，scope ∈ `{tasks:pull, tasks:report, cards:write, profile:write}`，复用 H1 生命周期（过期/撤销/限速）。
- 表：`devices(id, account_id, name, token_hash, capabilities_json, last_seen_at, revoked_at)`、`device_tasks(id, account_id, workspace_id, device_id, kind, params_json, status, lease_until, attempt, result_json, created_at, expires_at)`；`status ∈ {queued, leased, awaiting_local_approval, awaiting_user_auth, done, failed, rejected, expired}`（`awaiting_user_auth` 用于 §19 设备码授权，进度中携带 `verification_uri` 与 `user_code` 供任意端展示）。
- 接口：`GET /devices/tasks/next?wait=25`（服务端每 2 秒查询一次、最长 25 秒）、`POST /devices/tasks/{id}/progress|complete|fail|reject`；租约 10 分钟 + 版本围栏（复用 E1/F8 租约模式）；结果按 `kind` 做 Schema 校验 + 二次密钥扫描；任务 TTL 24 小时。
- 在线状态：`last_seen_at` < 60 秒视为在线；离线时任务排队并提示“电脑上线后执行”。
- 本地策略文件 `device.yaml`（位于设备数据目录，§21.6）：仓库别名 → 路径、每种任务的审批模式、`allow_excerpts`、可运行的测试命令。待确认任务在 `interviewbuddy tasks` 与终端/系统通知中列出。
- **单一实现**：设备 Agent 是 `packages/cli` 的一个宿主机原生进程（非容器，以便使用本机 git 凭据、SSH agent、钥匙串与 Docker），所有源码重活由 `packages/codekit` 完成（§21.5）。T1 连接云端，T2 连接本机自托管服务器，协议完全相同。

## 15. MCP 入口（拉满版）与 Agent/工具的角色定位

**定位**：Agent 是角色，不是身份。领域内核（注册表 + 策略 + 证据链 + 记忆）与入口无关；Web 端由本产品的教练 Agent 担任主 Agent；在 Claude Code 等客户端中，本产品是**记录系统 + 专家子 Agent**。**评分与能力画像只在内核中产生**：外部 Agent 可以负责对话，作答必须经 `run_workflow` 提交，由 Judge-v2 评分。

| MCP 原语 | 暴露内容 |
|---|---|
| Tools · 能力 | 由注册表**自动生成**的全部通用工具（与 §5 同源，按设备配对与 Pack 裁剪）；MCP 工具注解由风险级映射（T0→`readOnlyHint`，T3→`destructiveHint`，幂等 Op→`idempotentHint`） |
| Tools · Agent | `ask_coach(message, skill?, session_id?)`：委托本产品 Agent 跑完整循环（含技能、Rubric、记忆），返回回复与 `session_id` |
| Resources | `interviewbuddy://capabilities`、`interviewbuddy://settings`、`interviewbuddy://resources/{kind}/{id}`、`interviewbuddy://profile/{path}`、`interviewbuddy://project-cards/{id}`（含资源模板） |
| Prompts | Core 技能 + 当前 Pack 技能（在 Claude Code 中显示为斜杠命令） |
| Elicitation | T2 审批在客户端支持时以 elicitation 呈现给人；不支持时返回 `pending_approval` + 产品 UI 链接 |
| Progress | 长工作流与设备任务的进度通知 |

- **传输**：本地 stdio + 本地回环 Streamable HTTP；云端远程 Streamable HTTP `/mcp`，使用带 scope（`mcp:read`、`mcp:propose`、`mcp:coach`）的个人访问令牌（复用 H1）。
- **安全**：MCP 调用方视为不可信 principal（`auth_method="mcp"`，记录客户端名到审计）；外部 Agent **永远不能批准**；T3 只能在产品 UI 完成；速率限制与熔断照常生效。
- **不做**：MCP sampling（评分必须用服务端可信模型，客户端支持也不成熟）；自建 OAuth 2.1 授权服务器（令牌方案足够，后续按需）。
- **实现**：升级 `ai/harness/mcp/server.py`（现为 5 个只读工具）为注册表驱动；工具定义不手写，与 §5 单一来源。

## 16. 作者层文件化

| 层 | 内容 | 事实来源 | 可改 |
|---|---|---|---|
| 作者层 | `settings.yaml`（非密钥设置）、`agent.md`（人设与规则覆写）、`skills/*.md`、`packs/<id>/` | **服务器在哪就以哪为准**（§21）：T1 云端以 `authored_documents` 表为准，CLI 可 `profile pull/push` 拉到本地用编辑器改；T2 自托管以工作区 `profile/` 文件为准 | 人用编辑器改、Agent 经工具改，都过 Schema 校验 |
| 密钥 | API Key、仓库 Token | 加密 DB（本地也一样，**绝不写入 yaml**） | 仅 `secret_form` |
| 证据层 | 考试、作答、评分、能力快照、账本、审计 | DB | ❌ |

- `AuthoredStore` 适配器：`DbDocumentStore`（T1）/ `LocalFileStore`（T2），`SettingsRegistry` 的 getter/setter 统一走它。
- 热加载：读取时比较 mtime（零新依赖），校验失败保留上一份合法版本并发出告警事件。
- 云端表 `authored_documents(workspace_id, path, content, version, updated_at)`；CLI `profile push` 与 `profile.pull` 设备任务都携带 `base_version` 做乐观并发，冲突时展示差异由用户选择。
- `agent.md` 位于稳定前缀中 Pack Prompt 之后；修改后在下一会话生效（保证会话内前缀稳定）。

## 17. 记忆：可导出、可修改、Dreaming

- **事实来源仍是 DB**（向量检索与 NLI 冲突消解依赖它）。导出：本地写入 `profile/memory/*.md`，云端下载 zip。修改通道：编辑导出文件（系统算差异生成提案）、产品 UI、Agent（`propose_resource_change(kind="memory")`）。
- **审批**：设置 `memory.edit_approval: required（默认）| auto`；`required` 时记忆写入为 T2，`auto` 时为 T1（直接生效 + 撤销）。**该开关本身为 T2，只能在产品 UI 批准**。
- **Dreaming**（在已有逐轮 `ai/memory/long_term/consolidator.py` 之上增加离线、跨会话批处理，思路同 sleep-time compute）：
  - 触发：`project_worker` 新增 `dream` 任务类型；空闲 ≥ 2 小时且当日未运行。
  - 内容：① 去重合并、冲突消解（复用 NLI resolver）、过期衰减；② 从当天会话与考试提炼薄弱点 → 记忆与复测任务提案；③ 预生成明日复测题与播客稿；④ 生成“梦境晨报”。
  - 约束：全部改动走 `PolicyEngine`（`required` 时晨报中一张批量审批卡）；不碰证据层；`dreaming.nightly_token_budget` 默认 1,000,000（每人每晚）+ 全站熔断；设置 `dreaming.enabled` T1 云端默认 `false`、T2 自托管默认 `true`；T1 云端开启时须使用用户自带 Key（BYOK），不消耗平台共享额度（20 人 × 100 万 Token 会直接打穿每日 ¥40 全站熔断）。

## 18. 创造模式（声明式自扩展）

- 资源 kind：`skill`、`pack`、`profile_doc`，支持 `create` / `update` Op（T2，Diff 预览）。
- Agent 只能写 §16 作者层中的**声明式文件**；写入前过 Pack/技能 Schema 校验，通过后热加载，失败返回结构化错误供 Agent 自我修正。
- T2 自托管默认开启并写入 `profile/`；T1 云端写入 `authored_documents`，受 Pack 校验与体积上限约束。
- 典型用法：“帮我建一个字节 Agent 岗的拷打技能”“基于这份面经做一个新 Pack”。

## 19. 链接一键导入（粘贴即走）

**原则**：任意入口（聊天、导入框、手机、MCP）粘贴链接 → `run_workflow("ingest", {url})` → 自动识别类型、自动选择执行位置 → 一张进度卡；**只在必须由用户亲自授权时中断**；永不接收第三方网站密码。

### 19.1 路由

| 链接类型 | 首选执行位置 | 兜底 |
|---|---|---|
| 代码仓库（任意 git 主机）、用户主页、文件/PR/commit 链接、源码归档（`.zip`/`.tar.gz`） | 本地设备（`source.import_url`） | 云端可达的主机（Gitee/GitCode 等）先在云端做 API 浅卡；设备离线时排队并先出占位卡 |
| 静态公开网页（博客、文档、掘金等） | 云端抓取 + 正文提取（现有 `source_text.py`） | 浏览器插件 |
| 登录墙站点（LinkedIn、Boss、猎聘、脉脉）、JS 渲染页（Notion、飞书） | **浏览器插件**抓取用户当前已登录页面 | 手机多图截图 → 视觉模型提取 |

导入结果统一落为资源：`project`（项目卡）、`jd`、`profile_experience`（个人经历），随后可直接拷打、做 JD 匹配。

**链接形态细化**：`github.com/<user>` → 按置顶与最近活跃列出 Top 3 仓库供选择（或一键全扫）；文件链接 → 深度卡聚焦该路径；PR/commit 链接 → 聚焦该次改动，拷打围绕其展开。

### 19.2 `source.import_url`（白名单分层，不卡死）

| 主机类别 | 处理 |
|---|---|
| 内置代码托管：`github.com`、`gitlab.com`、`gitee.com`、`gitcode.com`、`bitbucket.org`、`codeberg.org`、`dev.azure.com`、`git.sr.ht` | 自动执行 |
| 其他**公网** https 主机（自建 Gitea/GitLab、学校/开源基金会托管） | 首次在本地确认“信任此主机”，之后自动 |
| 解析到内网/回环/链路本地/CGNAT 地址的主机（公司内网 GitLab） | 仅当用户已在本地 `device.yaml` 显式加入 `trusted_private_hosts` 才执行，**不可由云端触发信任** |
| SSH 地址（`git@host:org/repo`） | 仅对内置主机与已信任主机，使用本机 SSH 密钥 |

**拉取加固**：`git clone --depth 1 --filter=blob:none --no-recurse-submodules`；`-c protocol.allow=never -c protocol.https.allow=always -c protocol.ssh.allow=user`（禁 `file://`、`ext::`）；`GIT_LFS_SKIP_SMUDGE=1`；`transfer.fsckObjects=true`；仓库体积/文件数/时长上限；归档下载复用 H4 的 ZIP 膨胀比与条目数闸门；拉取到本地缓存目录，**从不执行仓库内任何代码**（运行测试须另走 `sandbox.run_repo_tests`）。每次连接前 DNS 解析并按上表校验 IP（复用 `platform/security/outbound.py` 的判定逻辑）。

### 19.3 认证阶梯（本机已有凭据 → 设备码 → PAT）

1. **本机已有凭据（零操作）**：依次尝试 `gh auth token`、Git Credential Manager / 系统 credential helper、SSH agent。
2. **设备码授权（约 10 秒）**：GitHub OAuth Device Flow（内置公开 `client_id`，无需回调地址，开源本地部署零注册）；本地设备把任务置为 `awaiting_user_auth` 并上报 `verification_uri` + `user_code`，**云端/手机/本地任一端都显示该码与“打开授权页”按钮**（可在手机 GitHub App 内完成授权），本地轮询拿到 Token 后继续拉取。GitLab 实例若支持设备码授权同样使用，否则进入第 3 级。Token 经用户同意后写入系统 credential helper（`git credential approve`），无 helper 时存 `~/.interviewbuddy/credentials`（权限 0600），**从不上传云端**。
3. **PAT 兜底**：仅在本地端输入（CLI 隐藏输入或本地 Web 掩码卡），附直达各平台细粒度 PAT 创建页的链接与最小权限说明；云端不经手 PAT。

现有 OAuth Web 跳转（`intent=github_repo`）保留给云端登录使用；云端无法直连 GitHub，因此仓库读取一律走本地设备。

### 19.4 浏览器插件（`packages/extension/`，Chrome/Edge MV3）

- **一键链路**：用户在 InterviewBuddy 粘贴登录墙链接 → 网页经 `externally_connectable` 通知插件 `{url, capture_id}` → 插件自行打开后台标签页 → 页面加载完成后读取主内容（`innerText` + 结构化区块）→ 回传 → 自动关闭标签页。未安装插件时进度卡给出安装引导与截图兜底。
- **最小权限**：站点 host 权限按需申请（首次抓取某站点时弹出授权）；只在 InterviewBuddy 发起的 `capture_id` 或用户点击插件按钮时抓取，不后台监听浏览。
- **提取**：默认“正文文本 + LLM 结构化”保证对 DOM 改版鲁棒；可选声明式站点适配器提升精度。导入前展示预览，用户可删改。
- **配对与上传**：插件用配对码换取 `capture:write` 令牌（复用 §14 设备配对与 H1 生命周期）；上传 `POST /api/v1/captures`，走二次密钥扫描与体积上限。

### 19.5 手机截图

多图上传 → 视觉模型逐图提取 → 跨图去重合并（滚动截图重叠区域）→ 预览确认 → 落为 `profile_experience` / `jd`；Android PWA 可注册 Web Share Target 直接从相册分享（iOS 走上传）。

## 20. 项目透彻理解与“分身”上下文

### 20.1 项目知识三层

| 层 | 内容 | 来源与 provenance |
|---|---|---|
| 代码事实 | 架构、模块、关键链路、选型、测试、部署 | 源码 `path:line` → `repository_observation` |
| 个人归因 | 哪些是本人写的、负责范围 | 本地 `git log --author` / `git blame` 作者占比 + PR 描述 → `repository_observation`（作者统计）+ `user_statement`（确认） |
| 隐性知识 | 设计动机、量化指标、事故复盘、业务影响 | 只能来自本人 → `user_statement`（反向访谈） |

### 20.2 “透彻”的四个机制

1. **面试维度覆盖矩阵**：每个项目 × 维度标注 `code_evidenced | user_stated | unknown`，得出“项目档案完整度”。维度由 Pack 的 `project_dimensions` 定义（AI 工程默认：背景动机、架构、关键模块、选型权衡、难点、性能与规模、可靠性、测试、上线运维、个人贡献、复盘改进；咨询包：问题定义、假设树、分析方法、关键发现、建议与落地、客户影响、个人角色）。
2. **模拟面试官对抗可答率（硬指标）**：子 Agent 生成该项目最可能被追问的 30 题，逐题判断仅凭档案中**有证据**的内容能否作答；不可答即缺口。**目标可答率 ≥ 90%**。
3. **反向访谈**：`run_workflow("project_intake")` 把缺口转为 Agent 主动提问（每轮约 5 题，直至完整度与可答率达标）；回答作为 `user_statement` 挂到对应维度，写入记忆受 `memory.edit_approval` 约束。
4. **交叉一致性检查**：简历 / LinkedIn / 代码 / 本人陈述之间的矛盾（如“10 万 QPS” vs 单机原型）标为“面试风险点”，给出改口或准备建议。

无代码来源（LinkedIn、简历、PPT）走同一框架，证据以 `user_statement` 为主，依靠反向访谈与一致性检查补足。

### 20.3 知识关联（`knowledge_links`，不引入图数据库）

`knowledge_links(id, workspace_id, src_kind, src_id, dst_kind, dst_id, relation, provenance, confidence, created_at)`，`relation ∈ {evidences, about_project, tests_skill, contradicts, derived_from, asked_in}`。

- 项目分析 → 代码事实 + 候选记忆（需确认）+ 带项目/能力标签的拷打题入题库 + 缺口 → 反向访谈问题。
- 资料库文档 ↔ 项目 / 能力域（如 RAG 评测文章 ↔ 用了 RAG 的项目 ↔ RAG 能力域）。
- 考试/拷打失分点 → 关联回项目事实 → 记忆 + 复测任务。
- Dreaming 每晚：合并重复关联、发现 `contradicts`、刷新个人档案卡。
- `search_knowledge` 统一检索在语义召回后沿关联扩展一跳（如命中某项目事实时带出相关失分点与资料）。

### 20.4 四层上下文

| 层 | 内容 | 位置 | 预算 |
|---|---|---|---|
| ① 常驻个人档案卡 | 目标岗位/职级、主力项目各一句话、强项与短板 Top 3、偏好、当前备战阶段 | 稳定前缀（Dreaming 维护，低频变化） | ~1–2k Token |
| ② 会话工作集 | 当前聚焦项目档案摘要、当前 JD、进行中计划任务 | 尾部，按提及切换 | ~3–5k |
| ③ 每轮自动召回 | 与本轮最相关的 3–5 条记忆/证据/失分点，带 provenance 标签 | 尾部 | ~1k |
| ④ 按需深挖 | `search_knowledge` / `get_resource` / `code_*` | 工具 | 按需 |

所有注入事实带 provenance 标签（代码显示 / 你说过 / 推测），模型回答须保持区分。

### 20.5 可上场的产出

每个项目生成 1 / 3 / 10 分钟三档讲述稿与 30 道高频追问参考答案（每条附证据）；用户练习 → 评分 → 回流记忆与计划。

### 20.6 分身质量指标（并入通用性基准）

项目追问可答率 ≥ 90%；回答与档案一致率；自动召回命中精度；用户纠正次数趋势。

## 21. 部署拓扑与数据存储分工

### 21.1 只有两种拓扑

| 拓扑 | 适用 | 结构化数据（唯一事实源） | 重原件 |
|---|---|---|---|
| **T1 云端 + CLI** | 默认；必须注册云端账号。只用手机/网页的用户不装 CLI 也能完整使用除源码深挖外的全部功能 | 云端 PG | 用户设备（CLI 数据目录） |
| **T2 完全自托管** | 开源用户、完全离线 | 本机 PG | 同机 CLI 数据目录 |

- **不支持“本地完整版连接云端”**：一个设备只与一台服务器配对；T2 服务器不提供任何向官方云推送的能力。
- T2 = 同一套服务端与网页（`docker compose`）跑在本机 + 宿主机原生 CLI 设备 Agent，**不是另一套代码**。

### 21.2 原则

> 你连接的那台服务器（云端或自托管）是所有**结构化学习数据**的唯一事实源；CLI 设备只拥有**重原件**（代码仓库、原始大文件、索引、缓存），它们要么是用户自己的文件，要么可从原件再生。服务器只存原件的**提炼物**（卡片、摘要、结构化抽取），**从不存二进制原件**。

### 21.3 数据分工

| 数据 | 服务器 | CLI 设备 |
|---|---|---|
| 账户、设置、技能/Pack/`agent.md` | ✅（作者层按 §16） | `profile pull/push` 编辑副本 |
| 长期记忆 | ✅ | 可导出 |
| 经历与项目 | ✅ 项目卡/档案/覆盖矩阵/讲述稿/答案库/结构化经历 | ✅ 代码仓库、索引、分析检查点 |
| 简历/PPT/PDF/截图原件 | ❌ 解析后即焚，只留抽取文本与结构 | 用户自己的文件，不复制 |
| 题库、面经素材 | ✅ 文本 | — |
| 学习资料 | ✅ 抽取文本 + 向量（计入配额） | ✅ 可选“本地资料集合”：原地索引不复制，云端经 `knowledge.search` 按需查询 |
| 播客 | ✅ 生成记录与脚本（永久）；音频进对象存储（§21.4） | — |
| 评测历史（考试/作答/评分/能力快照） | ✅ 不可改 | — |
| 会话记录 | ✅ 原始消息超配额后归档；摘要与记忆永久 | — |
| 设备任务、审计、账本 | ✅（设备任务 TTL 24h） | 任务本地镜像 |

### 21.4 配额与对象存储

- **每人默认 300 MB 服务器配额**（`DEPLOYMENT_PROFILE=self_hosted` 默认不限）；设置页按类目展示占用；超额时阻止新增大对象并引导：删除、转为本地资料集合、或清理归档会话。
- 向量列改用 pgvector `halfvec`（体积减半）。
- **播客**：
  - 生成记录永久保留：脚本全文、音色、语速、TTS 模型与参数、生成时间、时长、费用。
  - 音频经 `ObjectStore` 存储（T1：阿里云 OSS；T2：本机磁盘目录），**生命周期 30 天**；过期后列表显示“音频已过期 · 一键重新生成”。
  - 快速重生成：脚本按段切分、有界并发合成，**首段完成即开始播放**，其余边播边生成；各段编码参数一致，直接拼接为单个 MP3。
  - 现有 `models/podcast.py` 的 `audio`（`LargeBinary`）列迁出到对象存储后删除。

### 21.5 `packages/codekit/`：源码重活的唯一实现

- 职责：拉取（§19.2）、扫描、结构索引、语义索引、检索、读源码、沙箱（§13）、**项目深度分析流水线**（由现 `domains/project/autopilot` 等迁入，检查点存设备 `device.sqlite`）。
- 依赖：标准库 `sqlite3`；`sqlite-vec` 可选。
- 调用方：CLI 设备 Agent（T1/T2）；服务端仅在内存中扫描用户上传的小型代码归档（`EphemeralUploadProvider`，给只用云端的用户）。**服务器从不克隆仓库、从不执行代码、不再保存分析检查点**，只接收结果卡片。
- 服务端镜像构建上下文改为仓库根目录，以安装 `packages/codekit`。

### 21.6 CLI 设备本地存储

```
<IB_HOME>   # Windows: %LOCALAPPDATA%\InterviewBuddy；macOS: ~/Library/Application Support/InterviewBuddy；Linux: ~/.local/share/interviewbuddy
├── config.toml                        # 服务器地址、设备 ID、偏好（无密钥）
├── device.yaml                        # 本地策略：仓库登记、信任主机、各任务审批模式、allow_excerpts、测试命令
├── device.sqlite                      # 设备状态库（WAL）：任务镜像、仓库登记、分析检查点、审批记录、作业日志
├── repos/<host>/<owner>/<repo>/       # ① 源码：固定 commit 的浅克隆
├── index/<repo>@<sha>.sqlite          # ② 结构索引（符号/引用/import + 仓库地图，FTS5 BM25）+ ③ 分析产物向量
├── library-index/<collection>.sqlite  # 本地资料集合索引（原件留在用户目录，只登记路径与 mtime）
├── profile/                           # 作者层编辑副本（T1）
└── logs/
密钥：系统钥匙串（Windows 凭据管理器 / macOS Keychain / Secret Service），不可用时退回 0600 文件
```

- **代码知识三层**：① 源码（`rg` / 读切片）；② 结构索引回答“在哪定义、谁调用、核心模块”；③ **只对分析产物做向量**（模块摘要、带引用的结论、关键链路、讲述稿、答案库），不对源码全量切块向量化。向量少（数百条），`sqlite-vec` 不可用时纯 Python 暴力余弦即可。
- 索引按 `repo@sha` 版本化，变更后复用变更影响分析增量重建；记录嵌入模型 ID 与维度，换模型自动重嵌。
- 缓存默认上限 5 GB，按最久未用淘汰；删除项目同时删除源码与索引。
- 本地数据均可再生或属于用户自己的文件，**无需备份**。

### 21.7 模型 Key（CLI 分析代码时）

| 拓扑 | 默认 | 覆盖 | 兜底 |
|---|---|---|---|
| T1 | **C：云端 BYOK 同步到设备**——配对时经用户同意下发（设备令牌需 `byok:read`），存系统钥匙串；撤销设备即失效；请求从设备直连模型厂商，代码不经过云端 | A：CLI 本地单独配置 Key，优先级更高 | B：云端中转，仅对无 Key 用户显式开启，提示“代码片段会经过云端”，每人每日 1 个仓库上限并受全站熔断约束 |
| T2 | 在本机网页设置页配置 Key，经同一 C 机制同步给本机设备（零额外代码路径） | A | — |

### 21.8 设备离线降级

- 每个功能声明依赖 `cloud | device`；全局状态条（“💻 MacBook 离线（14:02 起）· 3 项本地功能受限 · 2 个任务排队中”）。
- 依赖设备的入口置灰并说明原因，可选“上线后自动执行”；Agent 上下文尾部注入设备状态，相关工具返回 `DEVICE_OFFLINE` + 排队选项。
- 卡片过期提示：基于的 commit 落后于 `project.git_digest` 得知的最新提交时，提示“电脑上线后可刷新”。
- 多设备：仓库登记在具体设备，任务路由到拥有该仓库的在线设备。

### 21.9 `DEPLOYMENT_PROFILE` 取代 `APP_RUNTIME_MODE`

- `DEPLOYMENT_PROFILE = cloud | self_hosted` **只决定配置默认值**：配额开关、对象存储后端、安全档位（`hardened` / `oss_local`）、邀请码、只读 Demo、全站熔断。
- **能力只由“是否配对了设备及其上报能力”决定**，与部署配置无关；业务代码禁止读取该配置做分支（架构测试仅允许 `platform/runtime/` 读取）。

### 21.10 T2 自托管一键启动

`interviewbuddy selfhost up`：启动 `docker compose`（服务端 + 网页 + PG）→ 等待就绪 → 服务器生成一次性回环配对码 → 本机设备 Agent 自动配对 → 浏览器打开本地网页进入 onboarding（创建本机 Owner 账号，“连接电脑”步骤自动完成）。

### 21.11 Onboarding（T1 必须注册）

1. 注册/登录（邮箱 + 可选邀请码，或第三方登录）。
2. 选方向：Pack 与跳槽出口轨。
3. 模型设置：平台免费额度体验，或填自己的 Key（推荐，供 §21.7 方案 C 复用）。
4. 导入经历：粘贴链接 / 上传简历或 PPT（带脱敏）/ 手机截图。
5. （可选）连接电脑：显示安装命令与 6 位配对码。

第 3–5 步可跳过；完成后直接进入首次诊断（基于导入经历的 5 道题或一轮项目拷打）。

### 21.12 对前文的修订

- §5 / §13 / §15：工具可用条件由“`local` 模式”改为“账号已配对设备”（已改）。
- §14：设备 Agent 为宿主机原生进程，源码重活全部由 `codekit` 完成（已改）；新增第 9 类任务 `knowledge.search`。
- §16：作者层“服务器在哪就以哪为准”（已改）。
- 旧计划中的“本地完整版 sidecar 设备”“服务端 `CodeSourceProvider` / 9 阶段深扫”“`APP_RUNTIME_MODE` 双模门控”全部废止。
