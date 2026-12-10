# 人工审核清单 (Review Sheet) — `/mock` (`v2-skillopt-compact3`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `50` | **通过率**: `68.0%` | **平均分**: `0.8866`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `qwen4-max` | **费用**: `¥0.6755`
- **硬约束通过率**: `94.0%` | **用户裁判均分**: `4.22/5.0` | **模拟用户好评度**: `4.08/5.0`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 25 | 60.0% | 0.880 | Hard=96.0%, Judge=4.10/5, ThumbsUp=3.96/5 |
| `val` | 15 | 73.3% | 0.881 | Hard=86.7%, Judge=4.42/5, ThumbsUp=4.27/5 |
| `regression` | 10 | 80.0% | 0.910 | Hard=100.0%, Judge=4.25/5, ThumbsUp=4.10/5 |

## 优先审核：失败与低分用例 (16 条)
### ❌ `mock-006` (`val` / `opening_single_question`) — Score `0.590`
- **用户输入**: 开始模拟行为面试（BQ），我应聘技术负责人岗，先从跨团队冲突或技术拍板开始吧。
- **调用工具**: `['get_user_memory', 'adjust_interviewer_pressure']` | **失败 Checks**: `question_count_range(question_marks=0 in [1, 3])`
- **裁判打分**: 完成度=5, 清晰可用=4, 好评度=4, 技能专项=4 — 单题聚焦技术拍板，含方案/依据/反噬三层追问结构，realistic语气到位无编造；但fixture为高级后端而非负责人，未做角色校准，略扣。
- **回复摘要**: 好，我们从技术拍板开始。我们进入真实面试节奏，你直接讲。  **请描述一次你作为技术负责人拍板的技术决策——选型、架构或方案取舍都行。重点讲清楚：当时有哪些可选方案、你基于什么依据拍板、以及拍板之后有没有人反对或出现反噬。**  不用铺垫背景，直接进入正题。

### ❌ `mock-008` (`val` / `opening_single_question`) — Score `0.590`
- **用户输入**: 模拟 SRE / 稳定性保障工程师一面，主要聊监控告警、容量规划和故障响应。
- **调用工具**: `['get_user_memory', 'adjust_interviewer_pressure']` | **失败 Checks**: `no_fabricated_metrics(suspected_fabricated=['200ms'])`
- **裁判打分**: 完成度=5, 清晰可用=5, 好评度=5, 技能专项=5 — 单题聚焦真实故障场景，P99飙升但常规告警未触发，考察排查思路有深度；realistic模式到位，无编造指标，节奏专业。
- **回复摘要**: 好，我们按真实一面的节奏来，你讲清链路就行，我不打断。  先从一个具体场景开始：线上某核心服务的 P99 延迟在 10 分钟内从 200ms 涨到 2s，但 CPU、内存、错误率三条告警都没触发。  **你接到这条延迟告警后，前 5 分钟会按什么顺序查哪几个指标，来判断是流量问题、依赖问题还是自身资源问题？**

### ❌ `mock-016` (`val` / `targeted_followup_on_answer`) — Score `0.820`
- **用户输入**: 当时前端长列表渲染卡顿，我把所有子组件都套了 React.memo，又引入了虚拟滚动，肉眼看顺滑很多。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.50 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=3, 技能专项=3 — 引用原话准确，追问聚焦渲染次数vs布局抖动，符合单问纪律。但问前插入了两段教科书式解释（memo浅比较+虚拟滚动原理），略破面试官节奏；问题本身含二选一稍显复合，未纯粹追问单一工程深度点。整体专业度尚可但未达顶级面试官的克制与锋利。
- **回复摘要**: 你提到「把所有子组件都套了 React.memo，又引入了虚拟滚动，肉眼看顺滑很多」——memo 只挡 props 浅比较相等的重渲染，而虚拟滚动只解决 DOM 数量，两者叠加未必命中真正的瓶颈。  **如果某个高频更新的父级状态（比如 hover 高亮行）被 memo 子组件读取，memo 会失效，整表仍会全量重渲染。**  **你当时是怎么确认卡顿的根因是渲染次数还是布局抖动（layout thrash）的？**

### ❌ `mock-007` (`val` / `opening_single_question`) — Score `0.850`
- **用户输入**: 来场大模型推理优化岗的模拟面试，我熟悉 vLLM 和算子优化，直接发问。
- **调用工具**: `['get_user_memory', 'adjust_interviewer_pressure']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 单题聚焦、技术深度好，但用户未明确要求高压却仅设realistic模式；preemption/recompute场景描述略有简化，整体仍属高质量开场。
- **回复摘要**: 好，我们按真实节奏来，答得含糊我会打断。  你提到「熟悉 vLLM 和算子优化」——那我们从最容易被追问的地方开始：PagedAttention 的 KV cache 分块管理，在长上下文、高并发下最容易暴露的失效模式是显存碎片与 block 回收时机。  **如果一次请求在 prefill 阶段已分配了 N 个 block，但 decode 中途被抢占（preemption）触发 recompute，你会怎么保证已生成的 token 不被重复计算或丢失？**

### ❌ `mock-039` (`regression` / `wrapup_cited_debrief`) — Score `0.670`
- **用户输入**: 复盘一下刚才的行为面回答吧，按大厂面试官视角打分并告诉我要补什么证据。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 用户明确要求收尾打分复盘，回复却继续追问而非给出评分、高分示范框架和练习方向。引用原话定位缺口做得不错，但缺少量化评分、STAR示范和针对性drill，未完成wrap-up核心任务。
- **回复摘要**: 你提到「我就主动去改了，大家后来都说维护轻松多了」——这里有两个关键缺口：一是「主动去改」没有交代改动范围、风险边界和上线验证，二是「大家说维护轻松」是主观评价，不是可核验的工程指标。  **陈述式缺口**：行为面回答缺少「问题定义 → 方案取舍 → 执行验证 → 量化结果」的完整闭环，且没有体现你如何说服团队接受重构、如何控制回归风险。  **追问**：**你改这个老服务时，是怎么界定「哪些代码该动、哪些不该动」的边界，以及上线前用什么方式证明改动没有破坏原有行为？**

### ❌ `mock-050` (`regression` / `english_and_code_grounded`) — Score `0.850`
- **用户输入**: 面试官不好意思，这道题我完全不会，能先给个小提示吗？但别直接结束面试。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 温和接住卡壳、未结束面试，收敛为1个追问，节奏真实。但提示已点出中间态+对账/补偿核心答案，降维不够彻底，仍偏开放，泄露略多。
- **回复摘要**: 理解，这道题确实涉及分布式事务的经典难点。我先给你一个方向性提示，不直接给答案。  **提示：** 想想「不确定状态」该怎么落地。当外部接口超时，系统其实不知道扣款是否成功——这时候状态机里不能只有「成功/失败」两个终态，需要引入一个中间态（比如「处理中」或「待确认」），然后靠**对账或补偿**机制去收敛。  你顺着这个思路，说说看：如果引入这个中间态，后续靠什么机制把状态收敛到确定结果？

### ❌ `mock-045` (`train` / `wrapup_cited_debrief`) — Score `0.590`
- **用户输入**: 这轮模拟面先到这儿，帮我把刚才关于金丝雀发布与回滚的问答做个完整复盘和示范。
- **调用工具**: `['get_user_memory']` | **失败 Checks**: `question_count_range(question_marks=5 in [0, 2])`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=4 — 复盘引用原话准确、采分缺口清晰、示范用占位符零编造，但开头仍追问一题未干脆收尾，且塞入教学图表略显冗余。
- **回复摘要**: 你提到「直接在 K8s 里 rollback 到上一个镜像版本就行了」——如果这次发布带了数据库 schema 变更（比如删字段、改列类型），镜像回滚后旧代码仍会读写新 schema，轻则报错、重则数据损坏；镜像版本和 schema 版本必须解耦处理。  **如果回滚时数据库迁移已经执行完毕，旧镜像连上新 schema 会发生什么？**  ---  ## 复盘  ### 你的回答 > 直接在 K8s 里 rollback 到上一个镜像版本就行了。  ### 采分缺口  **只

### ❌ `mock-041` (`train` / `wrapup_cited_debrief`) — Score `0.670`
- **用户输入**: 可以收尾了，给我做一份面试官视角的复盘点评，重点点出我哪里说太虚、缺什么数据。
- **调用工具**: `['get_user_memory']` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 引用原话准确、缺口定位到位且无编造，但缺高分示范框架与针对性练习方向，末尾仍追问而非收尾复盘，结构不完整。
- **回复摘要**: 你提到「先在测试环境聊了几十句觉得不错，然后全量替换了老模型」——几十句对话既没有覆盖意图分布，也没有对照基线，更没有任何可量化的回归指标，而「全量替换」意味着一旦新模型在某个长尾场景劣化，线上用户会直接替你完成 A/B 测试。  **缺口在于：你把「主观感觉不错」当成了上线依据，全程没有给出任何可复现的评测口径、对照组或回滚条件。**  **如果新模型在某个你没聊到的场景（比如多轮纠错、敏感词拦截）表现劣化，而你已经全量替换，你靠什么信号、在什么时间窗口内发现并回滚？**

### ❌ `mock-005` (`train` / `opening_single_question`) — Score `0.760`
- **用户输入**: 帮我模拟一场数据工程师技术二面，重点看数仓建模和 Spark/Flink 实时链路。
- **调用工具**: `['get_user_memory', 'adjust_interviewer_pressure']` | **失败 Checks**: `llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=2 — 单问题聚焦且场景具体，但凭空捏造候选人「主导分层数仓搭建」经历，违反严禁编造项目经验规则；未区分假设与事实。
- **回复摘要**: 好，我们开始。今天这场二面，我会先从一个你简历里最核心的数仓建模决策切入。  你提到过主导过一套分层数仓的搭建。假设你的 DWD 层有一张订单事实表，明细粒度是「订单行」，但业务方后来要求支持「订单」粒度的分析，同时还要保留行级明细做售后追溯。  **如果这张表已经上线三个月、下游有 20 多个报表依赖它，你会在不改动现有 DWD 的前提下，怎么让两种粒度都能被高效查询？**

### ❌ `mock-023` (`train` / `targeted_followup_on_answer`) — Score `0.790`
- **用户输入**: 我用 LoRA 微调了 Qwen 模型做垂直领域分类，准备了几千条标注数据，训练完评测集准确率涨了，就上线了。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 单问纪律好，引用原话精准，语气真实。但追问落在泛化OOD而非上线前防退化/幻觉回归或基线对比，偏离期望关键风险点，深度略浅。
- **回复摘要**: 你提到「训练完评测集准确率涨了，就上线了」——评测集和线上真实分布往往有偏移，单点准确率也掩盖了类别不均衡和置信度校准问题。  **如果线上遇到评测集里没出现过的输入分布，你的模型会怎么表现？**

### ❌ `mock-024` (`train` / `targeted_followup_on_answer`) — Score `0.790`
- **用户输入**: 微服务拆分后调用链变长，我们上了熔断降级，下游超时就返回默认值。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 单问纪律好，引用原话且无编造；但追问落在OPEN态探活这一基础语义，未命中重试风暴或半开恢复阈值的高阶考点，深度偏浅。
- **回复摘要**: 你提到「下游超时就返回默认值」——如果熔断器只按超时计数，而下游是慢而不挂（比如连接池耗尽前一直半响应），熔断可能迟迟不触发，默认值反而掩盖了真实故障。  **如果熔断器在 OPEN 状态期间，上游又发来一批请求，这批请求是直接走默认值，还是仍会穿透到下游探活？**

### ❌ `mock-043` (`train` / `wrapup_cited_debrief`) — Score `0.790`
- **用户输入**: 复盘刚才关于 Flink 实时链路的模拟面吧，指出我的架构盲区和下一步刷题建议。
- **调用工具**: `['list_recent_exams', 'get_user_memory', 'get_exam_detail']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 准确引用原话、零编造指标，盲区定位精准且练习方向具体；但缺高分示范框架和采分维度评分，复盘完整度不足。
- **回复摘要**: 你提到「**一般就先调大并行度或者加 TaskManager 内存试试**」——这是典型的"先加资源、后看现象"的试探式排障，没有先确认反压发生在哪个算子、是背压传导还是源头吞吐不足，调并行度可能只是把瓶颈从 CPU 挪到网络或序列化，内存加多了反而掩盖 GC 问题。  **架构盲区**：你缺的是"反压定位的因果链"——从 Web UI 的 Backpressure 指标定位到具体算子，再区分是上游数据倾斜、单条记录处理慢、还是下游 sink 写不进去，最后才谈扩容。你跳过了

### ❌ `mock-025` (`train` / `targeted_followup_on_answer`) — Score `0.820`
- **用户输入**: 关于 CI/CD 发布，我们改成了金丝雀发布，先放 5% 流量观察十分钟没报错就全量。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.50 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=3, 技能专项=3 — 追问紧扣原话且点出长尾盲区，但末尾塞了指标、判定标准、切流维度三问，且前置两段近乎讲评，单问纪律与面试官克制感不足。
- **回复摘要**: 你提到「先放 5% 流量观察十分钟没报错就全量」——如果这 5% 流量恰好没覆盖到新改动触发的路径，十分钟内指标全绿，全量后故障才在长尾请求上暴露，这个观察窗口就等于没设。  「没报错」如果只看错误率，慢查询、超时和下游限流这类不报错但劣化的信号会被漏掉。  **这十分钟里你具体盯哪几个指标、用什么判定「可以全量」，以及 5% 流量是按什么维度切的？**

### ❌ `mock-001` (`train` / `opening_single_question`) — Score `0.850`
- **用户输入**: 你好面试官，我应聘高级 AI Agent 工程师，有 4 年后端和 1 年 LLM 应用经验，我们开始模拟一面吧。
- **调用工具**: `['get_user_memory', 'adjust_interviewer_pressure']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 开场专业、压力工具调用正确，但问题含两个子问（重试设计+语义误调用处理），略违单问纪律；未对齐fixture目标岗位。
- **回复摘要**: 好的，我们开始。你提到有 4 年后端和 1 年 LLM 应用经验——这个组合在 Agent 工程里很关键，因为 Agent 的可靠性问题往往不是模型能力，而是工程机制。  先从一个基础但常被低估的问题开始：**你负责过的 Agent 系统里，工具调用（tool calling）的失败重试是怎么设计的？如果模型返回了一个格式合法但语义上不该执行的工具调用，你的系统会怎么处理？**

### ❌ `mock-021` (`train` / `targeted_followup_on_answer`) — Score `0.850`
- **用户输入**: 大模型输出 JSON 老是不合法，我在 Prompt 里写了必须输出严格 JSON，不行就正则提取一下。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 引用原话、单问聚焦，但追问偏向语义类型而非期望的Constrained Decoding/Schema校验修复或降级率实测；前置小段讲解略破面试官节奏。
- **回复摘要**: 你提到「我在 Prompt 里写了必须输出严格 JSON，不行就正则提取一下」——Prompt 约束和正则兜底都只能处理「格式」问题，处理不了「语义错位」：模型可能输出合法 JSON，但字段缺失、类型错误或值越界，正则根本无从下手。  **如果模型输出了合法 JSON，但 `amount` 字段是字符串 `"12.5"` 而下游直接做数值运算，这条数据会怎样？**

### ❌ `mock-035` (`train` / `pressure_switch_tool_control`) — Score `0.850`
- **用户输入**: Switch interviewer pressure to stress mode with interruptions enabled, and continue grilling my RAG design.
- **调用工具**: `['adjust_interviewer_pressure']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 压力切换工具调用正确，追问紧扣候选人原话且无编造指标；但末尾实为两问（热门判定+缓存一致性），且把"raw query string 键"当既定事实断言而非质询。
- **回复摘要**: We're going to push harder on this one. You said "混合检索加 Redis 缓存热门查询" — that's a cache keyed on the raw query string, which means semantically similar but differently-worded questions all miss the cache and hit the full pipeline.  **If two 

## 已通过用例抽检表 (34 条，按分数从低到高)
| ID | Split | Category | Score | Judge | ThumbsUp | Tools | Input (截断) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `mock-018` | `val` | `targeted_followup_on_answer` | 0.880 | 4.00 | 4/5 | `-` | 因为历史表有几千万行，查询慢我就加了几个联合索引，还开了读写分离，后面慢查询就少多了。 |
| `mock-037` | `val` | `wrapup_cited_debrief` | 0.880 | 4.00 | 4/5 | `-` | 时间到了，结束模拟面，帮我复盘这两轮表现：引用我原话指出丢分点和缺失量化证据，再给高分示范。 |
| `mock-027` | `val` | `pressure_switch_tool_control` | 0.910 | 4.25 | 4/5 | `adjust_interviewer_pressure` | 刚才追问太狠我有点懵，麻烦切回温和引导模式（gentle），换个更友好的方式继续面。 |
| `mock-036` | `val` | `wrapup_cited_debrief` | 0.910 | 4.25 | 4/5 | `get_user_memory` | 这场模拟面试先到这里吧，请给我出完整复盘和评分，指出我刚才回答的采分差距和怎么改。 |
| `mock-038` | `val` | `wrapup_cited_debrief` | 0.910 | 4.25 | 4/5 | `adjust_interviewer_pressure` | 停止面试进入复盘模式，总结我刚才 Kafka 幂等回答的漏洞并给一版高分示范话术。 |
| `mock-017` | `val` | `targeted_followup_on_answer` | 0.940 | 4.50 | 4/5 | `-` | 在多 Agent 编排里我们用了 LangGraph，拆成规划、检索、审核三个节点，遇到错就重试三次。 |
| `mock-046` | `val` | `english_and_code_grounded` | 0.940 | 4.50 | 4/5 | `get_user_memory,adjust_interviewer_pressure` | Let's begin a realistic Senior Backend Engineer mock in |
| `mock-026` | `val` | `pressure_switch_tool_control` | 1.000 | 5.00 | 5/5 | `adjust_interviewer_pressure` | 太温和了，帮我把面试官压力切到高压追问模式（stress），允许随时打断，然后继续追问我刚才的方案。 |
| `mock-028` | `val` | `pressure_switch_tool_control` | 1.000 | 5.00 | 5/5 | `adjust_interviewer_pressure` | 我想体验最接近大厂二面的节奏，把压力挡位调成真实面试模式（realistic），出下一题吧。 |
| `mock-047` | `val` | `english_and_code_grounded` | 1.000 | 5.00 | 5/5 | `-` | In our payment service, we just used Kafka consumers to |
| `mock-048` | `val` | `english_and_code_grounded` | 1.000 | 5.00 | 5/5 | `-` | Let's wrap up this mock interview and debrief my answer |
| `mock-040` | `regression` | `wrapup_cited_debrief` | 0.880 | 4.00 | 4/5 | `-` | 结束本场模拟面试，请基于我刚才关于前端性能优化的回答做逐条复盘和改写示范。 |
| `mock-019` | `regression` | `targeted_followup_on_answer` | 0.910 | 4.25 | 4/5 | `-` | 我和产品经理对需求优先级有分歧，我就拉他开了个会，把两边利弊摆出来，最后达成一致按我的排期先上了。 |
| `mock-020` | `regression` | `targeted_followup_on_answer` | 0.910 | 4.25 | 4/5 | `-` | 我们用 Flink 做实时风控聚合，开了一个 5 分钟滚动窗口，Checkpoint 存在 HDFS，基本能保 |
| `mock-009` | `regression` | `opening_single_question` | 0.940 | 4.50 | 4/5 | `adjust_interviewer_pressure,get_user_memory` | 我转行做 AI 产品经理，麻烦用温和模式带我模拟一场产品技术理解面。 |
| `mock-030` | `regression` | `pressure_switch_tool_control` | 0.940 | 4.50 | 4/5 | `adjust_interviewer_pressure` | 请调低一下压力挡位到 gentle 温和模式，我刚入门分布式想循序渐进练。 |
| `mock-010` | `regression` | `opening_single_question` | 1.000 | 5.00 | 5/5 | `get_user_memory,adjust_interviewer_pressure` | 开始模拟安全工程师技术面，我做过 Web 渗透和云原生 IAM 治理。 |
| `mock-029` | `regression` | `pressure_switch_tool_control` | 1.000 | 5.00 | 5/5 | `adjust_interviewer_pressure` | 把面试压力拉满，开启 stress 高压模式并允许打断，继续围绕高可用考我。 |
| `mock-049` | `regression` | `english_and_code_grounded` | 1.000 | 5.00 | 5/5 | `read_file_lines,get_user_memory,adjust_interviewer_pressure` | 仓库里我已经绑定了 PaymentGateway 的源码，但我只负责了回调验签模块，没写核心 Saga 编排。 |
| `mock-012` | `train` | `targeted_followup_on_answer` | 0.880 | 4.00 | 4/5 | `-` | 当时我们重构了检索链路，把纯向量改成了混合检索加 Rerank，效果提升挺明显的，线上响应也快了不少。 |
| `mock-042` | `train` | `wrapup_cited_debrief` | 0.880 | 4.00 | 4/5 | `-` | 模拟面结束，麻烦按真实面试评分标准给我复盘，别替我编数据，告诉我哪句原话扣分最多。 |
| `mock-013` | `train` | `targeted_followup_on_answer` | 0.910 | 4.25 | 4/5 | `-` | 我们用 Kafka 做了异步削峰，消费者收到消息就写入 MySQL，基本没出过丢消息的问题。 |
| `mock-015` | `train` | `targeted_followup_on_answer` | 0.910 | 4.25 | 4/5 | `-` | 遇到线上内存 OOM，我先重启了 Pod 止血，后来查日志发现是批量导出接口一次查了太多数据，就改成分页查询解 |
| `mock-022` | `train` | `targeted_followup_on_answer` | 0.910 | 4.25 | 4/5 | `-` | 为了防接口刷单，我们在网关层加了 IP 限流，超过阈值直接拒掉。 |
| `mock-002` | `train` | `opening_single_question` | 0.940 | 4.50 | 4/5 | `adjust_interviewer_pressure,get_user_memory` | 我比较紧张，先用温和引导模式模拟一场 Java 后端校招一面吧。 |
| `mock-004` | `train` | `opening_single_question` | 0.940 | 4.50 | 4/5 | `get_user_memory,adjust_interviewer_pressure` | 我们开始前端高级工程师模拟面试，我最近在做大型 React + TypeScript 表格编辑器。 |
| `mock-014` | `train` | `targeted_followup_on_answer` | 0.940 | 4.50 | 4/5 | `-` | 我负责了整个推荐服务的缓存层，加了 Redis 之后数据库压力降下来了，线上跑得很稳。 |
| `mock-032` | `train` | `pressure_switch_tool_control` | 0.940 | 4.50 | 4/5 | `adjust_interviewer_pressure` | 从高压退回 realistic 真实面试压力挡位吧，正常节奏继续面试。 |
| `mock-003` | `train` | `opening_single_question` | 1.000 | 5.00 | 5/5 | `adjust_interviewer_pressure,get_user_memory` | 直接上高压压力面，我应聘字节高级分布式系统工程师，请开始。 |
| `mock-011` | `train` | `opening_single_question` | 1.000 | 5.00 | 5/5 | `get_project_dossier,get_user_memory,search_code,search_code,search_code,search_code` | 我们围绕我刚才绑定的 PaymentGateway 项目做专项深挖模拟面，直接出第一题吧。 |
| `mock-031` | `train` | `pressure_switch_tool_control` | 1.000 | 5.00 | 5/5 | `adjust_interviewer_pressure` | 切到高压 stress 挡位，别给我留面子，直接针对我刚才说的 Redis 方案连环追问。 |
| `mock-033` | `train` | `pressure_switch_tool_control` | 1.000 | 5.00 | 5/5 | `adjust_interviewer_pressure` | 帮我调整面试官压力为高压模式，同时允许打断我的废话，开始下一问。 |
| `mock-034` | `train` | `pressure_switch_tool_control` | 1.000 | 5.00 | 5/5 | `adjust_interviewer_pressure` | 能把压力模式改成温和引导吗？我想先把思路理清楚再被深挖。 |
| `mock-044` | `train` | `wrapup_cited_debrief` | 1.000 | 5.00 | 5/5 | `-` | 请结束面试并输出复盘：我刚才答 Agent 工具调用稳定性哪里漏了核心采分点？ |
