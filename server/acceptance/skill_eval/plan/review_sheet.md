# 人工审核清单 (Review Sheet) — `/plan` (`v2-skillopt-compact2`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `50` | **通过率**: `96.0%` | **平均分**: `0.9562`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `qwen4-max` | **费用**: `¥3.3382`
- **硬约束通过率**: `100.0%` | **用户裁判均分**: `4.63/5.0` | **模拟用户好评度**: `4.58/5.0`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 25 | 100.0% | 0.964 | Hard=100.0%, Judge=4.70/5, ThumbsUp=4.64/5 |
| `val` | 15 | 100.0% | 0.958 | Hard=100.0%, Judge=4.65/5, ThumbsUp=4.60/5 |
| `regression` | 10 | 80.0% | 0.934 | Hard=100.0%, Judge=4.45/5, ThumbsUp=4.40/5 |

## 优先审核：失败与低分用例 (2 条)
### ❌ `plan-050` (`regression` / `english_and_cross_role_plan`) — Score `0.760`
- **用户输入**: Check my current study plan status and competency gaps, then propose an editable 2-week baseline schedule for a Staff Data Engineer loop.
- **调用工具**: `['get_study_plan_status', 'get_competency_gaps', 'get_study_plan_status', 'upsert_study_plan']` | **失败 Checks**: `llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=3 — 工具链正确但回复D11截断、D12-14缺失；upsert写入未评估域无依据；无显式取舍说明，计划不完整不可直接执行。
- **回复摘要**: I'll check your current study plan status and competency gaps first.  I have the data. Let me check the study plan status more fully — the tool returned only partial info. Let me get the full plan details.  The tool returns a minimal snapsh

### ❌ `plan-040` (`regression` / `crunch_mode_realistic_triage`) — Score `0.790`
- **用户输入**: 明天晚上就要面，就剩 1 天 90 分钟，绝对别给我塞 10 个模块，帮我定最关键的止血清单并更新计划。
- **调用工具**: `['get_study_plan_status', 'get_competency_gaps', 'upsert_study_plan']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 工具链完整、取舍明确且已保存，但四块合计90分钟后再加15分钟验收+20分钟可调项，实际超预算至105-125分钟，违背极限压缩期硬约束。
- **回复摘要**: **现状快照与已保存计划** - 目标：分布式系统与高可用（当前 2.4 / 目标 4.0，缺口 1.6）、RAG 与 Agent 工程（2.8 / 4.2，缺口 1.4）。按“缺口 × 命中率”排序，只保留这两个领域。 - 时间预算：`total_minutes = 1 天 × 90 = 90`（旧：60/天 × 14 天 → 新：90 × 1 天，已保存 `deadline` / `daily_minutes=90` / `focus_domains` / `schedu

## 已通过用例抽检表 (48 条，按分数从低到高)
| ID | Split | Category | Score | Judge | ThumbsUp | Tools | Input (截断) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `plan-026` | `val` | `rebalance_existing_plan` | 0.880 | 4.00 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 把我的备战计划改成每周只学 5 天、每天 75 分钟，留两天休息复盘，总周期 14 天，帮我更新保存。 |
| `plan-027` | `val` | `rebalance_existing_plan` | 0.880 | 4.00 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 现有计划太泛了，帮我在保持 14 天、每天 60 分钟不变的前提下，重新切分成明确可检验的每日 30+30 分 |
| `plan-046` | `val` | `english_and_cross_role_plan` | 0.880 | 4.00 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | I have 14 days until my Senior Backend Engineer loop an |
| `plan-016` | `val` | `rebalance_existing_plan` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 这周公司突然加班，每天学习时间从 60 分钟压缩到 40 分钟，而且面试提前到 7 天后了，快帮我重排计划并更 |
| `plan-018` | `val` | `rebalance_existing_plan` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 原本 14 天的计划推迟了一周（现在还有 21 天），但我每天只能学 45 分钟，帮我重新拉平节奏并保存新计划 |
| `plan-038` | `val` | `crunch_mode_realistic_triage` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 完了！后天（只剩 2 天）就要大厂技术一面了，每天晚上最多 45 分钟，救命帮我排个极限止损冲刺计划并保存！ |
| `plan-006` | `val` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 下个月 15 号前要准备好系统设计和项目深挖，大约还有 18 天，每天 75 分钟，帮我生成周计划并同步到日历 |
| `plan-007` | `val` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 两周后要面大模型应用研发岗，每天只能挤出 60 分钟，请按短板轻重缓急给我排个 14 天冲刺表并保存。 |
| `plan-008` | `val` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 距离阿里后端一面剩 12 天，每天能保证 100 分钟，请结合我目前进度和短板制定计划并写入。 |
| `plan-017` | `val` | `rebalance_existing_plan` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我今天已经把分布式事务那块学完了，接下来 10 天想把每天预算提高到 90 分钟，把重心转向 RAG 与模拟面 |
| `plan-028` | `val` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 帮我制定一份备战计划吧，我现在不知道先学什么好。 |
| `plan-036` | `val` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 请根据我当前的能力短板和已有排期，帮我生成一份带验证闭环的周复习计划。 |
| `plan-037` | `val` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 帮我把备战路线理清楚：先看现状和缺口，再给个能直接照做的默认冲刺日程。 |
| `plan-047` | `val` | `english_and_cross_role_plan` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | Emergency triage: my interview got moved up to 3 days f |
| `plan-048` | `val` | `english_and_cross_role_plan` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我应聘高级前端工程师，离面试还有 10 天、每天 60 分钟，请先拉取现状和短板，帮我制定并落盘一份聚焦 Re |
| `plan-019` | `regression` | `rebalance_existing_plan` | 0.880 | 4.00 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 连续两天没打卡进度落后了，离面试还剩 8 天，每天还是 60 分钟，帮我重排剩余任务、明确哪些先砍掉并更新落盘 |
| `plan-010` | `regression` | `full_sprint_plan_persist` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 还有 10 天面试，每天晚上 80 分钟，优先解决缓存击穿、Raft 脑裂和 RAG 混合检索三个短板，请更新 |
| `plan-009` | `regression` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我有 28 天备战期，每天 45 分钟，想稳步补齐分布式系统与 Agent 工程短板，帮我规划四周路线并落盘。 |
| `plan-020` | `regression` | `rebalance_existing_plan` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我把目标岗从通用后端调整成偏 AI Agent 工程了，还有 12 天每天 80 分钟，帮我更新聚焦领域和日程 |
| `plan-029` | `regression` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 最近打算看机会换工作，你先查下我目前的进度和短板，给我排个复习路线。 |
| `plan-030` | `regression` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我想系统性提升一下面试通过率，帮我规划下这周和下周怎么学。 |
| `plan-039` | `regression` | `crunch_mode_realistic_triage` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 离面试只剩 3 天，每天只能挤出 30 分钟通勤+睡前时间，请做最高 ROI 的极简取舍排期并写入计划。 |
| `plan-049` | `regression` | `english_and_cross_role_plan` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我准备 SRE 稳定性工程师面试，还有 14 天每天 60 分钟，请结合我的短板排期并写入学习计划。 |
| `plan-024` | `train` | `rebalance_existing_plan` | 0.880 | 4.00 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我刚才闭卷考完发现 RAG 已经达标了，但分布式高可用还是很弱，还有 9 天每天 60 分钟，帮我重聚焦并更新 |
| `plan-034` | `train` | `underspecified_budget_smart_defaults` | 0.880 | 4.00 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 帮我梳理一下接下来的复习优先级顺序，最好直接落成每周可执行的时间块。 |
| `plan-041` | `train` | `crunch_mode_realistic_triage` | 0.880 | 4.00 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 只有 3 天时间、每天 40 分钟，短板一大堆肯定补不完，请明确告诉我这 3 天死磕什么、果断放弃什么，并落盘 |
| `plan-002` | `train` | `full_sprint_plan_persist` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 距离秋招社招终面还有 21 天，工作日每天 60 分钟、周末每天 150 分钟，帮我制定可执行的三周备战计划并 |
| `plan-005` | `train` | `full_sprint_plan_persist` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 离目标面试截止还有 30 天，每天稳定 60 分钟，请制定四周节奏（攻坚→模拟面→复测闭环）并落盘。 |
| `plan-014` | `train` | `full_sprint_plan_persist` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 还有 9 天一面，每天 70 分钟，重点把高并发系统设计和项目 STAR 话术练透，请同步更新计划。 |
| `plan-015` | `train` | `full_sprint_plan_persist` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 距离春招补录面试还有 16 天，每天 60 分钟，请结合我的现状和能力缺口排好可执行日历并落盘。 |
| `plan-023` | `train` | `rebalance_existing_plan` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 觉得原来每天 120 分钟排太满坚持不下来，帮我降到每天 50 分钟、期限延长到 20 天并同步更新。 |
| `plan-025` | `train` | `rebalance_existing_plan` | 0.910 | 4.25 | 4/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 面试官把时间改到下周三（只剩 6 天了），我请了两天年假可以每天学 150 分钟，请立刻重排冲刺表并落盘。 |
| `plan-001` | `train` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 离字节 AI Agent 岗一面还有 14 天，我每天能抽出 90 分钟，请结合我的短板制定冲刺计划并直接帮我 |
| `plan-003` | `train` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我准备 10 天后开始投递高级后端岗，每天能学 120 分钟，请按当前短板排好每日复习块并写入学习计划。 |
| `plan-004` | `train` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 还有 7 天就要腾讯二面了，每天晚上有 90 分钟，请主攻分布式和 RAG 弱项，帮我排好 7 天冲刺日程并保 |
| `plan-011` | `train` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 三周（21 天）冲刺备考，每天 90 分钟，请安排“弱项突破 + 限时闭卷验证 + 模拟面试”的每周闭环并保存 |
| `plan-012` | `train` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 离美团高级后端一面还有 15 天，每天 60 分钟，请根据真实短板生成分阶段计划并落盘。 |
| `plan-013` | `train` | `full_sprint_plan_persist` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我有整整 14 天脱产准备时间，每天高效学习 180 分钟，请排好不过载的两周冲刺表并写入学习计划。 |
| `plan-021` | `train` | `rebalance_existing_plan` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 刚面完一面通知 5 天后二面，二面偏系统设计和项目拷打，每天能挤出 100 分钟，马上帮我调整计划并保存。 |
| `plan-022` | `train` | `rebalance_existing_plan` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 周末临时出差学不了，接下来 10 天里只有 7 个工作日每天 60 分钟能学，帮我重新排期并写入计划。 |
| `plan-031` | `train` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 帮我看看我现在的学习计划状态和能力差距，给个更合理的周计划建议。 |
| `plan-032` | `train` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 每天时间不太固定，你先按我系统里的现状帮我出一版可执行冲刺计划，方便我微调。 |
| `plan-033` | `train` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 不知道离面试还有多久，先按两周冲刺节奏结合我的短板给我排一版学习安排吧。 |
| `plan-035` | `train` | `underspecified_budget_smart_defaults` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 我短板好像挺多的，先查下我的短板和现有计划，告诉我接下来 7 天先啃哪两块。 |
| `plan-042` | `train` | `crunch_mode_realistic_triage` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 周五（4 天后）终面，这几天加班每天只有 35 分钟，帮我排一份绝不超时的极简高命中率日程并保存。 |
| `plan-043` | `train` | `crunch_mode_realistic_triage` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 还有 2 天面试，每天 60 分钟，帮我聚焦最容易挂人的 2 个核心盲区排成两晚实操计划并落盘。 |
| `plan-044` | `train` | `crunch_mode_realistic_triage` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 3 天后一面，每天 50 分钟，请结合我记录的短板做严格减法（宁缺毋滥），同步更新学习计划。 |
| `plan-045` | `train` | `crunch_mode_realistic_triage` | 1.000 | 5.00 | 5/5 | `get_study_plan_status,get_competency_gaps,upsert_study_plan` | 最后 48 小时急救：两天各 45 分钟，帮我安排“核心项目话术+高频短板防御”极简冲刺表并保存。 |
