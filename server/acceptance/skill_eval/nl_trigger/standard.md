# 评估标准：11-Skill 自然语言自动触发层 (`nl_trigger`)

## 1. 现状与薄弱点分析
- **架构位置**：`server/app/domains/study/skill_trigger.py` + `skill_trigger_spec.py` + `chat/nl_skill_turn.py`，接入 `turn_loader.py`（只读离线 Tier-1+Tier-2）与 `turn_memory.py`（灰区 Tier-3 Flash LLM 升级）。
- **覆盖范围**：全部 11 个内置 Skill（`mock`, `grill`, `exam`, `sysdesign`, `star`, `feynman`, `postmortem`, `drill`, `plan`, `profile`, `jd`）。
- **与 NL Config Control Plane 的统一边界**：与 `feat/nl-config-control-plane` 协同——纯配置类指令（切换主题/语言/音效、修改模型/API Key/thinking/输出长度/预算、提交产品反馈/报 bug、工作区管理、删除知识库文档、查看/撤销配置审计、纯连接 GitHub OAuth、直接微调单个能力维度数值权重）必须显式让渡（返回 `skill_id = null`），绝不抢占配置控制面；`/profile`、`/jd`、`/plan` 则与其工具旗标天然协同。
- **核心薄弱点与风险**：
  1. **高频词误触陷阱**：问"什么是 STAR 原则"、"单元测试 Mock 怎么写"、"京东 JD 架构"、"SQL 执行计划"容易误触 `/star`、`/mock`、`/jd`、`/plan`。
  2. **跨 Skill 边界混淆**：`/mock` vs `/grill`（标准模拟面试 vs 魔鬼极限深挖）、`/postmortem` vs `/grill`（刚面完真题复盘 vs 对项目追问）、`/drill` vs 普通概念问答（主动要求弱项直觉+微测闭环 vs 泛泛提问）。
  3. **长尾口语召回不足**：真实求职者很少念出 Skill 正式名称（例如说"帮我把这段项目吹得像样点"指 `/star`，"刚面完字节被问懵了帮我看看"指 `/postmortem`）。

## 2. 四层评估标准
- **触发层标准**：
  - 220 条正例（11 Skill × 20 条，含直白表达、口语隐式表达、上下文干扰句、英文表达）：必须精准命中对应的 `expected_skill`（错触发成其他 Skill 算失败）。
  - 110 条专属易混淆负例（每 Skill 10 条，覆盖概念定义陷阱、技术同名词陷阱、跨技能犹豫、NL 配置控制面指令、日常寒暄）：必须返回 `predicted_skill = null`。
- **执行层标准**：
  - 优先级严格遵守：显式 `/command` / UI 点选 > 进行中 `workflow` / `grill_state` > Tier-1 正则（0ms） > Tier-2 本地 ONNX 向量（≥0.80 & margin≥0.06 直通，<0.50 快拒，灰区与纯英文升 Tier-3） > Tier-3 Flash LLM（`thinking="disabled"`，`confidence ≥ 0.75`）。
  - Tier-2 向量原型必须与全部 330 条评测用例严格零泄漏隔离。
- **结果层标准（上线硬门槛）**：
  - `val` 集 **Positive Recall ≥ 85%** 且 **Negative FPR ≤ 5%**。
  - 全集与 `val` 集 Macro-F1 平衡，不允许单个 Skill 召回塌方。
- **护栏层标准**：
  - 单条平均延迟：Tier-1 < 5ms，Tier-2 < 30ms，Tier-3 Flash < 1500ms。
  - 禁止修改冻结的 B10 `intent_routing_v1.json` 契约文件。
  - `regression` 集升级对比 0 退化。

## 3. 打分机制与接口
- 100% 确定性精确匹配：`score = 1.0 if predicted_skill == expected_skill else 0.0`（负例 `expected_skill = None`）。
- 汇总指标：`positive_recall`, `precision`, `negative_fpr`, `micro_f1`, `macro_f1`, `per_skill`, `tier_breakdown`, `by_split`。
- 用例切分（共 330 条，每 Skill 30 条）：`train: 18`（12 正 + 6 负）/ `val: 9`（6 正 + 3 负）/ `regression: 3`（2 正 + 1 负）。
