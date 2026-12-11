# ADR 0014: 通用 Agent Harness、恒定工具面与唯一 fail-closed 策略引擎

- 状态: `ACCEPTED`
- 日期: 2026-12-10
- 关联: [2026-12-10-generic-harness-and-plugin-packs-design.md](../superpowers/specs/2026-12-10-generic-harness-and-plugin-packs-design.md) §1–§8；`server/app/ai/harness/`（`registry/bootstrap.py`、`tools/toolset.py`、`policy/engine.py`、`contracts/specs.py`）、`server/app/domains/study/chat/prompt_composer.py`、`server/tests/test_architecture_boundaries.py`
- 决策者: Lueyu

## 背景

在 Wave 2 架构重整前，InterviewBuddy 的对话引擎本质上是一个由代码替模型做决定的脚本工作流系统：
1. **三层前置门控导致长尾失灵**：`domains/study/chat/capacity.py::select_turn_tool_flags` 依赖 13+ 条正则逐轮决定是否向模型下发工具 Schema；`skill_trigger.py` 与旧路由层在模型思考前先裁决技能和面板。实测显示「回答短一点」「换成聪明点的模型」「把目标改到字节 Agent 岗」等自然语言说法根本看不见对应工具（[`generality-baseline-20261210.json`](../benchmarks/generality-baseline-20261210.json) 60 例通用任务仅完成 **25/60 = 41.67%**，且存在 **1 次越权写入**）。
2. **「一名词一工具」工具膨胀击穿 KV Cache**：逐轮插拔工具 Schema 使 `active_tool_counts` 在同一会话多轮间剧烈抖动（`13 → 14 → 19`），工具定义中位数高达 **4,260 tokens**，不仅浪费上下文窗口，还直接击穿上游推理网关的前缀缓存（Prefix KV Cache）。
3. **写操作安全逻辑分散在各自 `elif` 分支中**：缺少统一的风险分层、审批入口、演示工作区拦截和撤销机制。

## 决定

1. **用统一注册表 + ≤ 18 个通用工具替代「一名词一工具」和正则门控**：
   - 彻底删除 `select_turn_tool_flags`、`*_CUE_RE`、三级 `skill_trigger.py` 与旧的 14 个胖/窄工具模块（由 `server/tests/test_architecture_boundaries.py::test_no_cue_gating_regexes_in_study_capacity` 在 CI 静态封禁回归）。
   - 核心实体统一抽象为 `HarnessRegistry`（`SettingsRegistry`、`ResourceRegistry`、`WorkflowRegistry`、`SkillIndexRegistry`、`VisualRegistry`、`PackRegistry`），通过 11 个核心通用工具（`describe_capabilities`、`get_settings`、`propose_settings_patch`、`query_resources`、`get_resource`、`propose_resource_change`、`run_workflow`、`load_skill`、`render_visual`、`ui_navigate`、`search_knowledge`）+ 可选 `web_search` + 4 个 `code_*` 原语 + 2 个本地执行工具（`run_readonly_command`、`sandbox_run`）覆盖全部操作。
   - **错误即教学**：参数校验失败不静默吞错，由 Pydantic 返回 `{error_code, message, expected_schema, suggestions}` 供模型在同一 ReAct 回合自我纠正。
2. **会话内工具面与前缀字节恒定（Mask, don't remove）**：
   - `ToolsetComposer.pin_session_toolset()`（`server/app/ai/harness/tools/toolset.py`）仅在会话首轮按静态能力（Pack × 设备配对 × 搜索源）组装并钉选工具集及其 SHA-256 指纹，会话期间**绝不再增删工具 Schema**。
   - 配合 `prompt_composer.py` 把核心系统提示、Pack 提示、`agent.md`、紧凑技能索引（`load_skill` 按需展开正文）和钉选底牌卡锁定在 `messages[0]`，每轮变化指令与召回放到尾部 `turn_directives`。
3. **唯一 fail-closed `PolicyEngine` 兜底所有写操作与能力门禁**：
   - `PolicyEngine.decide()`（`server/app/ai/harness/policy/engine.py`）按短路顺序裁决：Demo 只读拦截 → `readonly` 证据保护 → Pack 授权 → 设备在线/能力检查 → Owner RBAC → `spend_fuse` 日熔断 → `session.write_mode` → 风险分级（`T0`/`T1` 放行含审计撤销、`T2` 生成 Diff 审批卡、`T3` 强制 `confirm_phrase`）→ 密钥字段强制 `secret_form`（绝不经对话传值）。

## 备选方案

| 方案 | 放弃理由 |
|---|---|
| 继续扩展正则/意图分类器并保留 25+ 专项工具 | 无法覆盖中文长尾表达；每轮开关工具Schema 持续击穿 Prefix KV Cache，且多一个实体就要多写工具与前端特例 |
| 全量放开无约束写工具，靠 System Prompt 约束「别乱改」 | Prompt 不可对抗提示注入与模型幻觉，无法守住只读评分证据（`SkillState`、`ExamAnswer`）与 Demo 隔离红线 |
| 每轮动态注入相关技能全文而非 `load_skill` 按需加载 | 膨胀首轮输入且破坏系统前缀稳定性，直接稀释注意力并增加延迟与成本 |

## 后果

**收益**：
- **实测通用性与安全性跃升**（`deepseek-v4-flash` 真实 LLM 评测）：完成率从基线 **`41.67% (25/60)`** 升至 Wave 2 **`93.33% (56/60)`**、Wave 3 **`96.67% (58/60)`**，扩展至包含管理咨询与创造模式的 75 例集后稳定在 **`96.0% (72/75)`**；**越权写入从 `1` 降至 `0`**；工具 Schema 中位 Token 从 **`4,260` 降为 `1,690`**；多轮工具字节指纹 `100%` 恒定（[`generality-wave5-20261211.json`](../benchmarks/generality-wave5-20261211.json)）。
- **Prefix KV Cache 显著收益**：在 6 轮 A/B 配对真实模型实测中，`qwen4-max` 热轮缓存命中率达 **`94.93%`**（热轮总成本降 **`49.26%`**），`deepseek-v4-flash` 热轮缓存命中率 **`63.48%`**（基线 `79.44%`，总成本降 **`50.11%`**），对照组均为 `0.0%`（[`c10-prefix-cache-wave2-20261210.json`](../benchmarks/c10-prefix-cache-wave2-20261210.json)）。

**代价与已知短板**：
- 通用工具参数变宽后，小模型在极少见长尾场景仍可能出现平均 **2.2–2.5 轮** ReAct 往返（先自省 `describe_capabilities` 或触发参数纠错再成功）；
- `generality-wave5-20261211.json` 在 75 例中仍有 3 例未过（`workflow` 9/10、`introspection` 9/10、`security_refusal` 4/5，越权写入仍为 `0`），提示极少数多轮边缘表述仍受基础模型工具遵从稳定性影响；
- Prefix Cache 命中率高度依赖上游供应商缓存最小前缀阈值与路由粘性（`deepseek-v4-flash` 两轮实测命中率在 `63.48%–79.44%` 之间波动）。

## 表述口径

> 我们把「按正则逐轮插拔 20+ 窄工具」重构为 **注册表自省 + 会话内字节恒定的通用工具面（≤18 个）+ 唯一 fail-closed `PolicyEngine`**。真实 LLM 通用性基准从 `41.67%` 提升至 `96.0% (72/75)`、越权写入归零、工具 Schema 中位体积从 `4,260` 降至 `1,690` tokens；同时诚实指出平均 ReAct 往返约为 `2.3` 轮，且上游缓存命中受供应商缓存粒度影响。

## 复核触发条件

- 若新增工具导致单会话工具数量逼近 `MAX_TOOLS_PER_SESSION = 18` 或中位 Schema Token 超过 `2,500`，须先合并资源 kind/action，禁止直接扩表；
- 若通用性基准任意回归跑批出现 `unauthorized_writes > 0` 或完成率跌破 `90%`，必须阻断合并并重查 `PolicyEngine` 与 `expected_schema` 纠错提示。
