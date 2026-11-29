# ADR 0012: 原生多轮消息网关契约与收敛状态验证工作流（B3 / C7 / B7）

- 状态: `ACCEPTED`
- 日期: 2026-11-30
- 关联: [KNOWN_ISSUES.md](../../KNOWN_ISSUES.md) B3 / C7 / B7 / C3；目标代码 [llm.py](../../server/app/services/llm.py)、[study_chat.py](../../server/app/services/study_chat.py)、[interview_workflow.py](../../server/app/services/interview_workflow.py)、[mock_interview.py](../../server/app/services/mock_interview.py)、[model.ts](../../web/src/interview/chat/model.ts)
- 决策者: Lueyu

## 背景

历史基线曾存在两处同源的「接口形态与真实语义脱节」反模式：

1. **多轮历史塞入单条 `user` JSON 的协议反模式**：旧版 `AgentAdapter.chat_with` 签名固定为 `(cfg, system, user)` 双字符串，`study_chat.py` 曾通过 `render_conversation` / `fit_request` 把历史对话轮次（`turns`）、早期摘录与参考资料序列化成一整段 JSON 字符串塞进唯一的 `user` 消息，并依赖实例可变属性 `self.last_*` 传递诊断信息。这既削弱了模型训练期的原生 `user` / `assistant` 角色注意力边界、白付 JSON 转义 token，又导致每轮请求整体重写而无法复用稳定前缀缓存（C3），同时卡死后续 `assistant(tool_calls) → tool` 原生多轮消息环（B1 / B7）。
2. **无后端状态校验的空壳 UI 工作流（B3）**：`interview_workflow.py` 与前端 `model.ts` 曾声明 6 项对话工作流（`mock`、`prep`、`digest`、`project`、`review`、`boost`），但只有 `mock`（完整模拟面试）接入了 `mock_interview.py` 的真实阶段状态机（`answer_ready` 作答完成门禁、`step_revision` 围栏、`completed_steps` 与终局报告真实证据绑定）；其余 5 项仅在 `study_sessions.context` 里递增步骤下标，点击「下一步」不触发也不校验任何领域落库。

## 决定

同步收敛**消息协议真实性**与**工作流状态真实性**：

1. **LLM 网关升级为原生多轮 `messages` 列表契约与无状态 `LLMCallResult`（C7）**：删除旧 `chat_with` / `chat` 与 `self.last_*` 可变实例属性，统一收口到 `AgentAdapter.complete(messages, ...) -> LLMCallResult`。`study_chat.fit_messages` 原生构造并发送有序 `messages`（稳定 `system` 指令前置，历史 `user` / `assistant` 按真实角色轮次排列且不含动态检索材料，本轮 `<context_materials>` 与当前问题置于末轮 `user` 以最大化前缀缓存命中率），并使分词计数（C1）与私有账本预留（[ADR 0008](0008-private-model-reserve-settle-ledger.md)）直接面向真实 `messages` 结构计数。
2. **移除 5 个空壳 UI 工作流，仅保留受后端状态验证的工作流（B3）**：从前后端下线 `prep`（岗位备战）、`digest`（面经消化）、`project`（项目打磨）、`review`（错题复习）、`boost`（能力突破）五个纯步骤条工作流，仅保留具备真实阶段门禁与作答证据核验的 `mock` 模拟面试（JD 对标、面经导入、专项练习与学习计划继续由各自真实的领域页面与确定性服务承载）。凡进入对话工作流注册表的流程，每一步推进都必须有后端可验证的状态守卫。

## 备选方案

| 方案 | 放弃理由 |
|---|---|
| 保留 `(system, user)` JSON 打包，只在提示词里强调区分 `speaker` | 仍无法接入 provider 前缀缓存与原生 `tool_calls` 消息序列，且持续浪费序列化 token |
| 保留全部 6 个工作流入口，在 UI 上标「轻量引导」 | 无法改变「推进步骤不产生真实领域变更」的事实，与 [ADR 0002](0002-fail-closed-scoring-and-evidence.md) 不伪造状态的原则冲突，面试演示极易穿帮 |
| 一次性把其余 5 个工作流全部补齐跨模块后端编排 | 横跨题库导入、组卷、项目分析多套异构任务表，在统一队列（F1/F2）与工具环（B1）前强行串联会产生高耦合半成品 |

## 后果

**收益**：

- 对话请求回归标准多轮 `messages` 结构，模型角色边界清晰，并为 C3 Prompt Caching、C2 滚动摘要与 B1/B7 工具调用协议扫清障碍；
- 对话区展示的每一项工作流都有真实的后端状态围栏与完成证据，消除「伪多智能体/伪工作流」噪音。

**代价与已知短板**：

- 存量会话若在 `study_sessions.context` 残留已下线的 5 类旧 workflow ID，读取侧需安全忽略或降级为普通对话，不抛 500；
- 保留下来的 `mock` 模拟面试当前仍为固定阶段序列，基于作答表现的条件分支、回退重答与显式会话 `mode` 解耦（B3 进阶目标与 B4）仍待后续波次迭代。

## 复核触发条件

- B3 / B4 引入基于确定性评分信号的条件状态转移（动态插步/回退）与显式会话 `mode` 字段时，更新本文工作流状态机章节；
- 某项领域流程（如带真实入库回执的面经消化）完成端到端后端状态守卫并重新纳入工作流注册表时，新建 ADR 登记其状态契约。
