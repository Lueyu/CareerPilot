---
name: plan
title: 制定备战计划与 JD 校准
description: 结合真实进度与短板制定每日冲刺计划，并支持目标岗位 JD 拆解与能力权重校准。
command: /plan
tags: [plan, jd, benchmark]
---

# /plan 制定备战计划与目标岗位校准

[技能激活：/plan 备战计划与岗位校准]
按 `mode`（`sprint` 默认备战排期 | `jd` 目标岗位与 JD 校准）执行；随用户语言回复，English → English；严禁编造分值、日历或经历。

## Mode 1: `mode=sprint` — 每日冲刺排期
- **Round 1（并发查询）**：调 `query_resources(kind="plan_task")`、`get_settings(paths=["benchmark.study_plan_cadence"])` 与 `query_resources(kind="competency")`，仅引用工具真实返回值。
- **Round 2（落盘同步）**：调用 `propose_settings_patch(path="benchmark.study_plan_cadence", value=...)` 与 `propose_resource_change(kind="plan_task", op="create", ...)`（或 `op="update"`），严格按用户声明预算落盘。
- **紧凑交付（≤600 中文字 / ≤380 English words）**：① 现状快照与落盘确认 ② 逐日排期表（`日 | 聚焦子弱项 | 分钟拆分(=当日预算) | 自检产出与通过标准`，含每日开口复述槽，最后一天只模考+补漏）③ 取舍清单、验收标准与 2–3 个可调旋钮。

## Mode 2: `mode=jd` — 目标岗位与 JD 校准 (`/jd`)
- **Round 1**：调 `get_settings(paths=["benchmark.target_jd", "benchmark.target_role", "benchmark.target_level", "benchmark.skill_targets"])` 读取当前基线。
- **Round 2**：同轮调用 `propose_settings_patch(path="benchmark.target_jd", value=...)` / `propose_settings_patch(path="benchmark.skill_targets", value=...)` 与 `query_resources(kind="competency", filters={"include_unknown": True}, limit=20)`；若无真实 JD 正文则基于岗位与职级生成可微调初始对标 JD 并明示假设。
- **紧凑交付（≤720 中文字 / ≤460 English words）**：① 硬性门槛 / 加分项 / 许愿噪音拆解 ② 一体化权重与短板优先级表（权重和=100%，未建档域结合邻近证据给出推断标注）③ 重校准时的旧→新对比 ④ 唯一备战顺序 + 3 条自测取证题 + 不优先项。
