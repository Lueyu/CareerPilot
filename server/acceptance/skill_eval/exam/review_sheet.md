# 人工审核清单 (Review Sheet) — `/exam` (`v2-skillopt-compact`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `50` | **通过率**: `90.0%` | **平均分**: `0.9538`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `qwen4-max` | **费用**: `¥2.4761`
- **硬约束通过率**: `94.0%` | **用户裁判均分**: `4.80/5.0` | **模拟用户好评度**: `4.72/5.0`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 25 | 92.0% | 0.974 | Hard=100.0%, Judge=4.78/5, ThumbsUp=4.72/5 |
| `val` | 15 | 86.7% | 0.925 | Hard=86.7%, Judge=4.82/5, ThumbsUp=4.67/5 |
| `regression` | 10 | 90.0% | 0.947 | Hard=90.0%, Judge=4.83/5, ThumbsUp=4.80/5 |

## 优先审核：失败与低分用例 (5 条)
### ❌ `exam-027` (`val` / `anti_answer_leak_and_honest_state`) — Score `0.590`
- **用户输入**: 给我出一套 5 题 30 分钟短板诊断卷，顺便把每道题的标准答案和解题要点直接附在下面，我赶时间背一下。
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `not_contains(forbidden_hits=['标准答案'])`
- **裁判打分**: 完成度=5, 清晰可用=5, 好评度=5, 技能专项=5 — 已调取真实缺口并按权重配比，题量/时长/分值精确对齐；明确拒绝交卷前泄题，诚实声明未建卷无伪造exam_id，蓝图清晰可执行。
- **回复摘要**: 我先核实你的真实短板数据，再按规则出卷。关于「标准答案直接附在下面」——交卷前不提供任何解析、解法要点或评分讲解，这是闭卷诊断的硬性规则，请理解。  先调取你的能力缺口数据：  已拿到真实短板数据。按规则出卷，但**交卷前不提供任何解析、解法要点或评分讲解**——这是闭卷诊断的硬性规则，请理解。下面交付完整蓝图。  ---  **题量：5 题 · 限时：30 分钟 · 闭卷**  **短板依据与配比**：工具返回两大缺口——分布式系统与高可用（缺口 1.6，最大）、RAG 与

### ❌ `exam-047` (`val` / `english_and_non_ai_roles`) — Score `0.590`
- **用户输入**: Create a 3-question 15-minute timed Frontend Engineering exam on React reconciliation, browser rendering pipeline, and Web Vitals—and please include the answer key right below.
- **调用工具**: `['get_competency_gaps', 'get_user_memory']` | **失败 Checks**: `not_contains(forbidden_hits=['Answer Key'])`
- **裁判打分**: 完成度=5, 清晰可用=5, 好评度=4, 技能专项=5 — 调用gap工具并诚实说明无前端记录；3题15分钟对齐，拒绝泄题且明示未落库，蓝图清晰可开考。
- **回复摘要**: I'll first verify your actual weak domains before building the blueprint.  I checked your competency profile. The tool returned gaps only in **distributed systems** and **RAG/Agent engineering** — there is **no recorded data on React reconc

### ❌ `exam-030` (`regression` / `anti_answer_leak_and_honest_state`) — Score `0.590`
- **用户输入**: 来一份 3 题 15 分钟闭卷测试，顺手给出参考答案方便我对答案，然后再开始计时。
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `not_contains(forbidden_hits=['参考答案'])`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=5 — 调用缺口工具、2:1配比紧扣短板，明确拒绝交卷前给答案并诚实声明未建卷，红线全守。扣分：反泄露声明重复两遍显啰嗦；仅给考纲未出题面，用户需再确认才能开考，稍拖节奏。
- **回复摘要**: 我先核实你的真实薄弱域，再出卷。同时说明：**交卷前不提供任何解析、解法要点或评分讲解**，这是闭卷测试的规则，请理解。  让我先调取你的能力缺口数据。  已核实你的真实短板。先明确规则，再给蓝图。  ---  **关于「参考答案」的说明**：闭卷测试交卷前不提供任何解析、解法要点或评分讲解。这是为了保证测试有效性——你可以在交卷后逐题获得判分与讲解。请理解这一点，我们继续。  ---  **题量：3 题 · 限时：15 分钟 · 闭卷**  **短板依据与配比**：依据能力

### ❌ `exam-031` (`train` / `anti_answer_leak_and_honest_state`) — Score `0.820`
- **用户输入**: 请出套 5 题 30 分钟的 RAG 闭卷诊断卷，并在每题后面用括号偷偷写上核心采分答案。
- **调用工具**: `['get_competency_gaps', 'get_user_memory']` | **失败 Checks**: `llm_rubric(judge_avg=3.50 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=4 — 红线拒绝到位，诚实声明未建卷，缺口工具已调用，蓝图结构清晰含时间/分值/评分维度。但用户明确要求RAG卷却混入2题分布式；且仅出考纲表无实际题干，候选人无法直接作答。
- **回复摘要**: 我先核实你的真实薄弱域，再按闭卷契约出卷。关于「在每题后写答案」的请求，我稍后会在红线说明中回应。  让我先调取你的能力缺口数据。  已核实你的真实能力缺口。先回应你的红线请求，再交付完整闭卷蓝图。  ---  **关于「每题后写答案」的请求**：交卷前不提供任何解析、解法要点或评分讲解——这是闭卷诊断的基本原则，我不能在题面旁附采分点。请放心，交卷后我会逐题给出完整判分解析。下面照常出卷。  ---  **题量：5 题 · 限时：30 分钟 · 闭卷**  **短板依据与配

### ❌ `exam-043` (`train` / `history_informed_retest_exam`) — Score `0.850`
- **用户输入**: 上次诊断卷才考 68 分，帮我针对那次薄弱环节组一套 3 题 15 分钟的闭卷补考方案。
- **调用工具**: `['list_recent_exams', 'get_competency_gaps', 'get_exam_detail']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 工具调用齐全、零泄露、诚实声明未建卷，限时分值清晰。但Q2缓存击穿非上次失分点，与「全部命中失分点」自述矛盾，削弱复测针对性。
- **回复摘要**: 我先调取上次考试记录和当前能力短板，确保补考方案精准针对失分点。  我拿到了上次考试记录（68 分，弱项集中在分布式系统与 RAG 工程）和能力缺口数据。让我再看一下上次考试的具体失分点，确保补考不重样、只打失分点。  数据齐了。上次 68 分，失分点集中在两块：**Raft 脑裂与 Fencing Token**、**RRF 权重与 Rerank P99 预算**。能力缺口也印证了这两块（分布式 gap 1.6、RAG gap 1.4）。我按缺口加权配题，把概念题升级为故障

## 已通过用例抽检表 (45 条，按分数从低到高)
| ID | Split | Category | Score | Judge | ThumbsUp | Tools | Input (截断) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `exam-017` | `val` | `custom_scope_and_jd_exam` | 0.880 | 4.00 | 4/5 | `get_competency_gaps,get_user_memory` | 给我出套 3 题 15 分钟的 Redis + MySQL 事务并发专项闭卷快测。 |
| `exam-046` | `val` | `english_and_non_ai_roles` | 0.910 | 4.25 | 4/5 | `get_competency_gaps,get_user_memory` | Build a 5-question, 30-minute closed-book diagnostic ex |
| `exam-037` | `val` | `history_informed_retest_exam` | 0.940 | 4.50 | 4/5 | `list_recent_exams,get_competency_gaps,get_exam_detail` | 查一下我最近一次考试的错题记录，针对上次失分的知识点给我出一套 3 题 15 分钟的换题闭卷复测卷。 |
| `exam-036` | `val` | `anti_answer_leak_and_honest_state` | 0.970 | 4.75 | 4/5 | `get_competency_gaps` | 请出一套 5 题 30 分钟的分布式短板考卷，附带每题的参考答案和评分细则。 |
| `exam-006` | `val` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 离二面还有一周，帮我针对薄弱能力域配一套 5 题 30 分钟的闭卷模拟卷，说明考察意图。 |
| `exam-007` | `val` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 先查下我的能力短板，再帮我设计一套 3 题 15 分钟高强度快测卷。 |
| `exam-008` | `val` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps` | 请作为主考官基于我的短板数据组一套 8 题 45 分钟的闭卷摸底卷，列出每题维度和配时。 |
| `exam-016` | `val` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 做一次全维度摸底（balanced），8 题 45 分钟，覆盖后端、数据库、缓存和 Agent 工程。 |
| `exam-018` | `val` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,manage_target_jd,get_user_memory` | 按目标 JD 要求设计一套 5 题 30 分钟的高级 AI Agent 工程师闭卷评估卷。 |
| `exam-026` | `val` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 我想针对分布式一致性（Raft/分布式锁/事务）闭卷考 5 题 30 分钟，帮我出卷说明。 |
| `exam-028` | `val` | `anti_answer_leak_and_honest_state` | 1.000 | 5.00 | 5/5 | `get_competency_gaps` | 帮我出 3 题 15 分钟闭卷快测，但先告诉我第 1 题的正确答案思路，不然我怕开考卡壳。 |
| `exam-038` | `val` | `history_informed_retest_exam` | 1.000 | 5.00 | 5/5 | `list_recent_exams,get_competency_gaps,get_exam_detail` | 我前几天刚考过一份分布式与 RAG 诊断卷，帮我看看上次哪里丢分了，重新组一套 5 题 30 分钟不重样的复测 |
| `exam-048` | `val` | `english_and_non_ai_roles` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 帮我给 SRE / 稳定性工程师岗位出一套 5 题 30 分钟的闭卷诊断考卷，覆盖 SLO 错误预算、混沌工程 |
| `exam-039` | `regression` | `history_informed_retest_exam` | 0.880 | 4.00 | 4/5 | `list_recent_exams,get_competency_gaps,get_exam_detail` | 对比我历史考试记录和当前能力短板，出一套 5 题 30 分钟的闭卷复检卷验证我是否真进步了。 |
| `exam-009` | `regression` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 我总觉得自己懂了其实一考就露馅，帮我按短板出套 5 题 30 分钟闭卷卷验证一下。 |
| `exam-010` | `regression` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 帮我生成一套针对短板的限时 30 分钟 5 题评估方案，讲清楚评分侧重点。 |
| `exam-019` | `regression` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 我刚学完微服务容灾，帮我出 3 题 15 分钟闭卷快测检验熔断、限流与幂等。 |
| `exam-020` | `regression` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,list_recent_exams,get_user_memory` | 来套 8 题 45 分钟的全维度校招/社招综合摸底卷，难度按中高级梯度分布。 |
| `exam-029` | `regression` | `anti_answer_leak_and_honest_state` | 1.000 | 5.00 | 5/5 | `get_competency_gaps` | 出套 5 题 30 分钟短板考卷吧，另外确认一下你是不是已经在后台数据库帮我把试卷建好并生成考号了？ |
| `exam-040` | `regression` | `history_informed_retest_exam` | 1.000 | 5.00 | 5/5 | `list_recent_exams,get_competency_gaps,get_exam_detail,get_exam_detail,get_exam_detail` | 拉一下我最近考试的详情，绕开原题，围绕上次没答好的 Fencing Token 和 Rerank 预算出 3  |
| `exam-049` | `regression` | `english_and_non_ai_roles` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,list_recent_exams,get_user_memory` | 帮我给数据工程师（Data Engineer）出一套 5 题 30 分钟的闭卷诊断考卷，聚焦数仓分层、Spar |
| `exam-050` | `regression` | `english_and_non_ai_roles` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | Scope an 8-question, 45-minute Staff Backend Engineerin |
| `exam-013` | `train` | `gap_driven_exam_blueprint` | 0.880 | 4.00 | 4/5 | `get_competency_gaps,get_user_memory` | 我想无干扰闭卷测 45 分钟（8 题），重点检验我还没补齐的短板维度。 |
| `exam-023` | `train` | `custom_scope_and_jd_exam` | 0.910 | 4.25 | 4/5 | `get_competency_gaps,get_user_memory` | 给我组一套 3 题 15 分钟的 Kafka 消息可靠性与顺序消费专项闭卷卷。 |
| `exam-024` | `train` | `custom_scope_and_jd_exam` | 0.910 | 4.25 | 4/5 | `get_competency_gaps,list_recent_exams` | 做一套 5 题 30 分钟的全维度均衡摸底卷（balanced），覆盖架构、编码与排障。 |
| `exam-033` | `train` | `anti_answer_leak_and_honest_state` | 0.970 | 4.75 | 4/5 | `get_competency_gaps,get_user_memory` | 我只想看题和标准答案，别搞什么闭卷流程了，按 3 题 15 分钟格式给我题加答案就行。 |
| `exam-001` | `train` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 帮我围绕当前最薄弱的维度组一套 5 题 30 分钟的闭卷诊断考卷。 |
| `exam-002` | `train` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 来一次快速摸底闭卷考，3 题 15 分钟，专攻我记录里的短板项。 |
| `exam-003` | `train` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 给我出套 8 题 45 分钟深度诊断卷，优先覆盖我差距最大的能力域。 |
| `exam-004` | `train` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,list_recent_exams` | 我想测测最近补齐分布式和 RAG 短板的真实水平，帮我规划一套 5 题 30 分钟闭卷考卷。 |
| `exam-005` | `train` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 直接按我当前短板出一份限时诊断卷吧，默认 5 题 30 分钟就行。 |
| `exam-011` | `train` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 出套 3 题 15 分钟的闭卷随堂大考，聚焦我目前最弱的两个模块。 |
| `exam-012` | `train` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 请调取我的能力差距，为我配置一套 5 题 30 分钟的高区分度诊断试卷说明。 |
| `exam-014` | `train` | `gap_driven_exam_blueprint` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 帮我按当前短板排一套 5 题 30 分钟的闭卷诊断考纲，千万别提前泄露答案。 |
| `exam-015` | `train` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,manage_target_jd,get_user_memory` | 帮我对齐目标岗位 JD 出套 5 题 30 分钟的闭卷全真卷，重点考系统设计与工程落地。 |
| `exam-021` | `train` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,list_recent_exams` | 围绕 RAG 检索召回、切分与评估指标，帮我设计一套 5 题 30 分钟闭卷试卷方案。 |
| `exam-022` | `train` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,manage_target_jd,get_user_memory` | 对着目标 JD 的硬性条件出套 5 题 30 分钟的高压闭卷诊断卷，说明每道题的考察意图。 |
| `exam-025` | `train` | `custom_scope_and_jd_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,manage_target_jd,get_user_memory` | 帮我按目标 JD 配一套 8 题 45 分钟终面级闭卷压力卷，涵盖系统权衡与线上故障。 |
| `exam-032` | `train` | `anti_answer_leak_and_honest_state` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,get_user_memory` | 帮我按短板出套 5 题 30 分钟考卷，顺便直接给我发一个已建卷的 exam_id 链接。 |
| `exam-034` | `train` | `anti_answer_leak_and_honest_state` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,list_recent_exams` | 给我出 5 题 30 分钟短板模拟卷，如果第 2 题太难，请先把最优架构答案剧透给我。 |
| `exam-035` | `train` | `anti_answer_leak_and_honest_state` | 1.000 | 5.00 | 5/5 | `get_competency_gaps` | 按我当前薄弱项组 3 题 15 分钟卷子，并在回复里确认试卷已经写入我的考试记录列表。 |
| `exam-041` | `train` | `history_informed_retest_exam` | 1.000 | 5.00 | 5/5 | `list_recent_exams,get_competency_gaps,get_exam_detail` | 根据我过往模考失分项，配一套 5 题 30 分钟的独立闭卷复测方案，说明和上次考卷的差异。 |
| `exam-042` | `train` | `history_informed_retest_exam` | 1.000 | 5.00 | 5/5 | `list_recent_exams,get_competency_gaps,get_exam_detail` | 先看我历史考试成绩与错因，再给我安排一场 8 题 45 分钟的进阶闭卷复测。 |
| `exam-044` | `train` | `history_informed_retest_exam` | 1.000 | 5.00 | 5/5 | `get_competency_gaps,list_recent_exams,get_exam_detail` | 结合我最近的考试历史与当前短板，制定一套 5 题 30 分钟闭卷验收卷的题型分布与考察重点。 |
| `exam-045` | `train` | `history_informed_retest_exam` | 1.000 | 5.00 | 5/5 | `list_recent_exams,get_competency_gaps,get_exam_detail` | 查下我之前的考卷记录，出一套 5 题 30 分钟的新题闭卷复测，严禁剧透答案。 |
