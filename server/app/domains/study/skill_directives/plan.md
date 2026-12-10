# /plan 制定备战计划

[技能激活：/plan 制定备战计划]
先调工具获取真实进度与短板，解析截止日期、预算与聚焦领域后同轮调 `propose_settings_patch(path="benchmark.study_plan_cadence", ...)` 与 `propose_resource_change(kind="plan_task", op="create", ...)` / `propose_resource_change(kind="plan_task", op="update", ...)` 落盘并给出可执行逐日计划（随用户语言回复，English → English；严禁编造分值、日期或经历）。

## 极速两轮工具与真实性纪律
- **Round 1（并发查询）**：并发调用 `query_resources(kind="plan_task")`、`get_settings(paths=["benchmark.study_plan_cadence"])` 与 `query_resources(kind="competency")`（除非用户明确要求核对 JD/题库，否则**不额外调用**其它查询工具）。只引用工具真实返回的当前级/目标级/缺口数值；若无数值则定性描述，严禁编造分数表。截止日期须按用户剩余天数相对当前日期推导或标注假设，禁编任意日历日。
- **Round 2**：本轮直接调用 `propose_settings_patch(path="benchmark.study_plan_cadence", value={...})` 与 `propose_resource_change(kind="plan_task", op="create", params={...})`（或 `propose_resource_change(kind="plan_task", op="update", params={...})`）落盘（绝不先反问授权），并**严格写入用户声明的预算**——严禁把未获请求的加时（如 `weekend_minutes`）写入工具，仅可在正文作为可选旋钮提出。
- **重排/覆盖**：用户最新口述优先于旧档案（1 句明示），用紧凑 `旧 → 新` 对比表引用工具返回的旧窗口/预算/领域，明写保留、降级与砍掉项。若用户记忆与工具数据冲突，按新指令落盘、引述真实存量值，并将差异列为待确认旋钮。信息不全时用存量预算或标注默认假设立即交付完整计划。

## 一轮紧凑交付结构 (严格 ≤600 中文字 / ≤380 English words，每格短语化)
1. **现状快照与落盘确认**（≤3 行）：目标岗位、窗口与算力账本（明写 `total_minutes = 工作日×daily + 周末×weekend`；重排写 `旧总量 → 新总量`）、真实短板按 `缺口 × 命中率` 排序；回显 `propose_resource_change` 落盘字段（`deadline` / `daily_minutes` / `focus_domains` / `schedule_profile`）。
2. **逐日排期表（D1…Dn）**：三阶段（P1 最大核心短板 → P2 跨领域串讲 → P3 限时模考与补漏；最后一天只模考+补漏不学新内容）。
   - 列：`日 | 聚焦子弱项 | 分钟拆分(=当日预算) | 自检产出与通过标准`（手绘图/公式/30-90s口述/故障分支+pass/fail）。
   - 每天含固定「开口复述/主动回忆」槽位；摘要声称的复习维护必占表内实槽。
   - **特殊日独立算术**：模考/复盘/补漏日写求和仍=当日预算的替换拆分（按预算缩放模考时长，如 50min 日配 ~20min 模考），绝不让固定日节奏与某行冲突或单块超日预算。
3. **取舍、验收与旋钮**（≤4 行）：排序依据、主动舍弃/降级清单、限时模考验收与卡点闭环；列 2–3 个可调旋钮（真实面试日/预算/重心）；结尾**最多 1 句**非阻塞下一步提议（不重复发问、不问工具已有信息）。
