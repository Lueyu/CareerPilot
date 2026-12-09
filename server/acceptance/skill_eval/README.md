# InterviewBuddy Vertical Skill Evaluation Suite (SkillOpt-Ready)

面向能力进化的垂直 Skill 独立评测体系，紧扣两大核心目标：
1. **自然语言触发准确率（`nl_trigger`）**：覆盖全部 11 个内置 `/skill`（每个 20 正例 + 10 专属易混淆负例 = **330 条**），校验正则 + 向量 + Flash LLM 三层触发器能否"对的语言正常触发，不相关的语言与 NL 配置控制面意图绝不误触"。
2. **垂直 Skill 任务完成度与用户好评度（首期 4 试点 × 50 条 = 200 条）**：覆盖 `/drill`（概念教明白+微测）、`/star`（高分话术精修）、`/postmortem`（真面复盘+记忆沉淀）、`/grill`（多轮极限追问+卡壳救场工具），采用 **确定性硬约束（工具/结构/红线）+ 跨家族用户视角 LLM Judge（完成度 + 讲透可用 + 模拟用户好评度 ≥ 4.0/5.0）** 双轨评分。

## 目录结构

```text
server/acceptance/skill_eval/
  schema.py        # 统一打分接口 grade_case_response(response, case) 与成本上限守卫
  sut.py           # 真实 prompt_composer + Tool Schema + 内存 Fixture 有界 ReAct 闭环 + --skill-file 注入
  judge.py         # 跨家族用户视角 LLM Judge（Task Completion / Clarity / Thumbs-Up / Skill-Specific）
  grader.py        # 统一评测执行器 + 失败置顶人工审核清单 review_sheet.md 生成器
  compare.py       # 前后版本对比与四条硬门槛 KEEP / DISCARD 判定（兼容 rsi_gate.py）
  nl_trigger/      # 全量 11 Skill 自然语言触发评测（330 条）
  drill/           # /drill 弱项专项突破（50 条）
  star/            # /star 高分话术精修（50 条）
  postmortem/      # /postmortem 真面复盘诊脉（50 条）
  grill/           # /grill 极限追问拷打 2.0 多轮节点快照（50 条）
```

## 快速运行

```powershell
# 1) 跑 11-Skill NL 触发全量实测（330 条）
$env:PYTHONPATH = "server"
python server/acceptance/skill_eval/nl_trigger/grader.py --version v1-baseline --output .agent-runs/skill_eval/nl_trigger_before.json

# 2) 跑单个垂直 Skill 基线（支持 --split val 或 --skill-file 外部 Markdown 覆盖以兼容 SkillOpt）
python server/acceptance/skill_eval/star/grader.py --version v1-baseline --output .agent-runs/skill_eval/star_before.json
python server/acceptance/skill_eval/star/grader.py --version v2-candidate --skill-file candidate_star.md --output .agent-runs/skill_eval/star_after.json

# 3) 版本对比与 KEEP / DISCARD 门控
python server/acceptance/skill_eval/compare.py --before .agent-runs/skill_eval/star_before.json --after .agent-runs/skill_eval/star_after.json
```

## SkillOpt 接入契约
- 每条用例均强制标注 `split`（`train` / `val` / `regression`），避免拿评估集直接优化导致过拟合。
- `grader.py` 与 `sut.py` 原生支持 `--skill-file <path.md>` 注入外部 Markdown 技能文档，后续编写 SkillOpt benchmark adapter 时可直接把 SkillOpt 生成的 `best_skill.md` 传入验证集门控，零改动生产运行时。
