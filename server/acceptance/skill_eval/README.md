# InterviewBuddy Vertical Skill Evaluation Suite (SkillOpt-Ready)

面向能力进化的垂直 Skill 独立评测体系，紧扣两大核心目标：
1. **自然语言触发准确率（`nl_trigger`）**：覆盖全部 11 个内置 `/skill`（每个 20 正例 + 10 专属易混淆负例 = **330 条**），校验正则 + 向量 + Flash LLM 三层触发器能否"对的语言正常触发，不相关的语言与 NL 配置控制面意图绝不误触"。
2. **垂直 Skill 任务完成度与用户好评度（全量 11 个内置 Skill × 50 条 = 550 条，含 NL 触发共 880 条）**：覆盖 `/drill`、`/star`、`/postmortem`、`/grill`（Wave 1 试点 4 项）与 `/feynman`、`/mock`、`/sysdesign`、`/exam`、`/plan`、`/profile`、`/jd`（Wave 2 全量 7 项），采用 **确定性硬约束（工具/结构/红线）+ 跨家族用户视角 LLM Judge（完成度 + 讲透可用 + 模拟用户好评度 ≥ 4.0/5.0）** 双轨评分。

## 目录结构

```text
server/acceptance/skill_eval/
  schema.py        # 统一打分接口 grade_case_response(response, case) 与成本上限守卫
  sut.py           # 真实 prompt_composer + Tool Schema + 内存 Fixture 有界 ReAct 闭环 + --skill-file 注入
  judge.py         # 跨家族用户视角 LLM Judge（Task Completion / Clarity / Thumbs-Up / Skill-Specific）
  grader.py        # 统一评测执行器 + 失败置顶人工审核清单 review_sheet.md 生成器
  compare.py           # 前后版本对比与四条硬门槛 KEEP / DISCARD 判定（兼容 rsi_gate.py）
  skillopt_adapter.py  # 官方微软 SkillOpt (ReflACTTrainer) EnvAdapter / SplitDataLoader 适配器
  general_guardrail.py # 外部通用基准无退化门控（SearchQA + LiveMathematicianBench）
  nl_trigger/          # 全量 11 Skill 自然语言触发评测（330 条）
  drill/           # /drill 弱项专项突破（50 条）
  star/            # /star 高分话术精修（50 条）
  postmortem/      # /postmortem 真面复盘诊脉（50 条）
  grill/           # /grill 极限追问拷打 2.0 多轮节点快照（50 条）
  feynman/         # /feynman 费曼反讲检验（50 条）
  mock/            # /mock 真实模拟面试与压力挡位控制（50 条）
  sysdesign/       # /sysdesign 四阶段系统设计白板推演（50 条）
  exam/            # /exam AI 实时诊断卷与深度判卷复盘（50 条）
  plan/            # /plan 冲刺备战计划制定与动态重排（50 条）
  profile/         # /profile 背景与项目扫描建档（50 条）
  jd/              # /jd 目标岗位拆解与权重短板校准（50 条）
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

## SkillOpt 调优与外部基准防退化门控
- 每条用例均强制标注 `split`（`train:25` / `val:15` / `regression:10`），严格遵循「仅在 `train` 反思、`val` 门控选优、`regression` 盲测检验」。
- **运行微软 SkillOpt 调优**：
  ```powershell
  $env:PYTHONUTF8 = "1"; $env:PYTHONPATH = "server"
  python -m acceptance.skill_eval.skillopt_adapter --skill star --skillopt-repo <path-to-SkillOpt> --before-report <star_before.json> --out-root .agent-runs/skillopt/star
  ```
- **外部通用基准无退化门控（SearchQA + LiveMathematicianBench）**：
  ```powershell
  python -m acceptance.skill_eval.general_guardrail --searchqa-items <searchqa_split/test/items.json> --lmb-items <livemathematicianbench_split/test/items.json> --skill-file drill=server/app/domains/study/skill_directives/drill.md --skill-file star=server/app/domains/study/skill_directives/star.md --skill-file postmortem=server/app/domains/study/skill_directives/postmortem.md --skill-file grill=server/app/domains/study/skill_directives/grill.md --skill-file feynman=server/app/domains/study/skill_directives/feynman.md --skill-file mock=server/app/domains/study/skill_directives/mock.md --skill-file sysdesign=server/app/domains/study/skill_directives/sysdesign.md --skill-file exam=server/app/domains/study/skill_directives/exam.md --skill-file plan=server/app/domains/study/skill_directives/plan.md --skill-file profile=server/app/domains/study/skill_directives/profile.md --skill-file jd=server/app/domains/study/skill_directives/jd.md --out .agent-runs/skillopt/general_guardrail.json
  ```
- 通过全部门控的 `best_skill.md` 落盘至 `server/app/domains/study/skill_directives/<skill_id>.md`，由 `builtin_skills.py::build_skill_directive()` 自动加载生效。
