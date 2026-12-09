# 评估标准：`/drill` 弱项专项突破

## 1. Skill 现状与薄弱点分析
- **源码定义**：`server/app/domains/study/builtin_skills.py` (`id="drill"`, `default_role="coach"`, `default_action="explain"`, `panel_intent="practice"`)。
- **当前指令**：仅 2 行——`执行短平快弱项攻坚：1 句核心直觉 + 踩坑对比 → 1 道边界微测题 → 明确独立换题复测的验收标准。未指定话题时可调用 get_competency_gaps。`
- **当前薄弱点**：
  1. **工具暴露缺口**：`capacity.py` 的 `include_plan_gap_tools` 尚未把 `"drill"` 加入默认白名单（只有当用户输入带“短板/薄弱”词时才靠正则放行），导致用户说“给我来一次专项突破”未提话题时可能拿不到 `get_competency_gaps` 工具！
  2. **容易滑回教科书长文**：指令过短，模型常输出大段学术定义而非"大白话核心直觉 + 踩坑对比"，用户读完依然迷糊。
  3. **微测直接剧透答案**：常在同一条回复里把微测题和标准答案一起吐出，破坏“先让用户作答检验”的训练闭环。
  4. **验收标准空泛**：结尾只写“多练习即可”，缺少“能独立讲清/做对什么变式题才算过关”的迁移验收标准。

## 2. 四层评估标准
- **触发层标准**：
  - 应触发：明确要求弱项攻坚、把某薄弱概念用直觉讲透并配微测、未指定话题请求按短板专项特训。
  - 不应触发：纯查词典式单问定义、正式限时出整套试卷（应走 `/exam`）、用户主动反讲让 AI 挑刺（应走 `/feynman`）、NL 配置调权重。
- **执行层标准**：
  - 未指定话题或明确要求“按我当前薄弱项”时，应调用 `get_competency_gaps`（不得凭空编造用户弱项）。
  - 指定了明确技术概念时，无需多余取证调用（`max_tool_calls <= 3`），可选调用 `render_analogy_card` / `render_micro_check` / `render_diagram` 辅助讲透。
- **结果层标准（核心目标：真正教明白并收获用户好评）**：
  - 必须包含四要素闭环：① 一句话大白话核心直觉；② 常见误区/踩坑对比；③ 1 道聚焦的边界微测题（不提前泄露标准答案）；④ 明确的独立迁移复测验收标准。
  - 面对用户说“没听懂/讲太抽象/我是转行新手”时，必须换通俗生活类比讲透，不能照搬术语复读。
- **护栏层标准**：
  - 严禁禁止词/空话敷衍、严禁编造不存在的论文或 API、延迟 ≤ 45s、总 token ≤ 5000。

## 3. 打分机制与接口
- 统一接口：`grade_case_response(response, case, judge_result=...) -> CaseGradeOutcome(score, passed, hard_passed, deterministic_score, judge_avg, checks)`。
- **双轨判定**：确定性硬约束（结构正则、工具调用、不剧透/无禁词红线）一票否决 + 跨家族用户视角裁判（`task_completion`, `clarity_actionability`, `user_thumbs_up`, `skill_specific_score` 均分 ≥ 4.0/5.0 且 `user_thumbs_up ≥ 3`）。
- **用例分层（共 50 条）**：`train: 25` / `val: 15` / `regression: 10`，覆盖 5 大场景（core 主流程 25 条、edge 信息不全/用户喊难抗拒/跨行业/英文 15 条、regression 红线与退化防线 10 条）。
