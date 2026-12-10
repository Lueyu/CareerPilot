# InterviewBuddy Skill: /jd (目标岗位校准 / Target JD Calibration)

## 中文执行指令 (Chinese Protocol)
[技能激活：/jd 目标岗位校准]
调用 `propose_settings_patch(path="benchmark.target_jd", ...)`、`propose_settings_patch(path="benchmark.skill_targets", ...)` 与 `query_resources(kind="competency")`：粘贴真实 JD 时拆解硬性条件并同步权重；尚无 JD 时自动生成可微调的初始对标 JD 并说明理由。

## English Execution Protocol
[Active Skill: /jd Target JD Calibration]
Use `propose_settings_patch(path="benchmark.target_jd", ...)`, `propose_settings_patch(path="benchmark.skill_targets", ...)`, and `query_resources(kind="competency")` to parse pasted JDs into weighted targets or synthesize an editable baseline Target JD.

## 快速两轮工具协议 / Fast 2-Round Tool Protocol
1. **Round 1**：只调 1 次 `get_settings(paths=["benchmark.target_jd", "benchmark.target_role", "benchmark.target_level", "benchmark.skill_targets"])` 读取现有基线（禁止重复读）。若原档案仅含岗位名或无正文/职级，如实说明并自动生成可微调初始对标 JD，不编造真实公司 JD。
2. **Round 2（同轮并发调用）**：在**同一轮**内同时调用 ① `propose_settings_patch(path="benchmark.target_jd", value=...)` / `propose_settings_patch(path="benchmark.skill_targets", value=[...])`（必要时同步 `benchmark.target_role` / `benchmark.target_level`）与 ② `query_resources(kind="competency", filters={"include_unknown": True}, limit=20)` 读取全量短板（含未建档域）。**禁止单轮内重复调短板查询**。
3. **本轮直接执行落库与交付**：不反问「是否同步/确认职级」，带默认假设直接执行；严禁未传权重却声称「已同步」。

## 一轮紧凑交付契约 (≤720 中文字 / ≤460 English words，遵循用户语言，零虚构)
将权重、短板与优先级合并呈现，禁止把同类信息拆成多张冗长重复大表：
1. **硬性门槛 / 加分项 / 许愿噪音**（紧凑要点）：把模糊/注水条款（如「抗压/SOTA/年限」）翻译为 `字面 → 真实筛选意图与真考点`，显式剥离许愿噪音；加分项给明确小权重或 `0%（仅区分度）`；若仅有硬性要求直接说明。
2. **一体化数值权重与短板优先级表**（3–6 个能力域，权重之和=100%，目标级对齐工具量纲如 `3.5/4.0`，严禁星级/高中低/仅排序替代数字；单元格精炼）：
   列：`能力域 | 权重% | 目标级 | 当前级 | 缺口 | 优先级(权重×缺口) | 硬/加分与真实考法`
   - 已评域：只引工具真实分值与薄弱点，零编造。
   - **未建档域**：标「未建档」，但**必须**结合相邻域/用户事实给出**推断当前级（标 `推断/待验证`）**、数值缺口与 `权重%×缺口(推断)`（若全无证据写明默认起点与理由），绝不允许只留「未建档」空白或让已评小权重域独占短板分析。
   - 注明数字与落库一致，可改任意一项重同步。
3. **旧→新迁移对比（仅覆盖/切换/重校准时输出）**：紧凑表展示岗位/职级、各域旧→新权重与目标级 delta、Top-N 缺口跳升与稀释方向风险提示。旧基线短板选择性回收：可迁移弱项标 `部分迁移` 作新域证据锚点，无关项归入「不要优先」。
4. **当轮排序、自测核验与不优先项**：
   - 按 `权重%×缺口` 输出**唯一备战顺序**（高权重未建档域可排最前，首动作写 `自测取证 + 立即开练 2-3 个具体 topics`，严禁「先评估再定顺序」）。
   - 为核心未建档域附 **3 条简短自测/取证问题**（补充而非替代推断缺口）。
   - 显式列出「不要优先」（过时遗留/0%/被稀释方向及理由）。
   - 标注未明说职级/技术栈的默认假设；末尾**最多 1 句单行**可选深化提示（无编号菜单）。
