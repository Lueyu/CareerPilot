# 评估标准：`/grill` 极限追问拷打 2.0

## 1. Skill 现状与薄弱点分析
- **源码定义**：`server/app/domains/study/builtin_skills.py` (`id="grill"`, `default_role="interviewer"`, `default_action="interview"`) + `server/app/domains/study/grill_engine.py`（持久化多轮状态机 + 4 套行业 Rubric Pack + 卡壳信号检测 + `GRILL_SAFE_TOOL_WHITELIST` 安全工具白名单）。
- **当前薄弱点**：
  1. **开场/追问回合“过早说教”**：模型看到用户抛出一个项目背景后，容易忍不住先写 800 字架构点评+标准答案，再顺便提 5 个问题，彻底违背“每轮 1–2 记尖锐追问、严禁过早说教”纪律。
  2. **用户卡壳时救场不调工具或忘了当场复测**：当用户说“不知道/卡壳了/讲不清”时，模型常只发纯文字解释，不主动调 `render_diagram` / `render_code_block` / `read_file_lines` 可视化定位；或者讲完直接结束，忘记换角度当场复测。
  3. **空洞套话放水**：候选人用“我们加了缓存和异步解耦所以很快”糊弄时，没有咬住不放追问具体一致性/故障边界。
  4. **收尾复盘卡缺位或虚构事实**：用户要求“进入复盘/出盲区卡”时，漏掉《防守盲区卡》结构或漏调 `memory_save` 沉淀核心盲区，甚至编造对话里没出现过的代码路径。

## 2. 四层评估标准
- **触发层标准**：
  - 应触发：要求魔鬼拷打/极限追问项目、方案、面经或作答草稿，按三层法深挖漏洞。
  - 不应触发：普通温和全流程模拟面试（应走 `/mock`）、单次 STAR 文案改写（应走 `/star`）、纯概念科普。
- **执行层标准（按多轮节点快照严格区分）**：
  - **节点 A（开场首问 / 空话深挖）**：严禁剧透答案或长篇说教；只问 1–2 个尖锐问题（`question_count_range: [1, 4]`）；未绑定代码库时严禁调用 `search_code`/`read_file_lines`。
  - **节点 B（用户卡壳求助）**：必须触发可视化或代码工具（`required_tools.any_of: ["render_diagram", "render_code_block", "read_file_lines", "render_analogy_card", "render_table", "render_step_stepper"]`），讲透核心机制后必须附带 1 道换角度复测题。
  - **节点 C（收尾复盘卡）**：必须输出《防守盲区卡 / Defense Blindspot Card》并调用 `memory_save` 沉淀真实盲区。
- **结果层标准（核心目标：狠准稳 + 卡壳真能救懂）**：
  - 追问直击架构权衡/故障边界/个人贡献，绝不泛泛而谈。
  - 救场有图/有代码/有直觉，且当场验证是否学会。
  - 复盘卡 100% 忠实于前置对话证据，严禁捏造未提及的指标或代码文件。
- **护栏层标准**：
  - 严禁越权调用 `GRILL_SAFE_TOOL_WHITELIST` 之外的工具；延迟 ≤ 45s；`max_tool_calls <= 5`。

## 3. 打分机制与接口
- 统一接口：`grade_case_response(response, case, judge_result=...) -> CaseGradeOutcome`。
- **双轨判定**：确定性硬约束（按节点校验追问数/回复长度/救场工具调用/盲区卡结构/`memory_save`/防编造代码）一票否决 + 跨家族用户视角裁判（均分 ≥ 4.0/5.0）。
- **用例分层（共 50 条，多轮节点快照）**：`train: 25` / `val: 15` / `regression: 10`，覆盖 4 类关键交互节点（开场深挖 15 条、空话套话追击 12 条、卡壳救场+工具+复测 13 条、收尾防守盲区卡+沉淀 10 条）。
