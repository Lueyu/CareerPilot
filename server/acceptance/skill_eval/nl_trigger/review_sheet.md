# 人工审核清单 (Review Sheet) — `/nl_trigger` (`v1-calibrated-028`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `330` | **通过率**: `91.2%` | **平均分**: `0.9121`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `None` | **费用**: `¥0.1787`
- **NL 触发指标**: Positive Recall = `87.3%`, Negative FPR = `0.9%`, Macro-F1 = `0.9221`
- **Val 集核心指标**: Positive Recall = `90.9%`, Negative FPR = `3.0%`, Macro-F1 = `0.9380`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 198 | 89.4% | 0.894 | Recall=84.1%, FPR=0.0%, MacroF1=0.902 |
| `val` | 99 | 92.9% | 0.929 | Recall=90.9%, FPR=3.0%, MacroF1=0.938 |
| `regression` | 33 | 97.0% | 0.970 | Recall=95.5%, FPR=0.0%, MacroF1=0.970 |

## 优先审核：失败与低分用例 (29 条)
### ❌ `nl-drill-014` (`val` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: Go 的 Channel 底层和内存逃逸老记混，用最直观的对比帮我彻底教明白再出一道边界检验题
- **期望 vs 实际**: expected=`drill` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.9754`, vec=`grill:0.024560566076189394`)
- **原因**: Below vector gray floor (0.025 < 0.28).

### ❌ `nl-feynman-013` (`val` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 换个角色我来教你什么是分布式锁的 Fencing Token，你专门质疑我跳步骤的地方
- **期望 vs 实际**: expected=`feynman` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.9159`, vec=`feynman:0.08412909165707028`)
- **原因**: Below vector gray floor (0.084 < 0.28).

### ❌ `nl-feynman-014` (`val` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 我先用通俗的话给你讲一遍浏览器事件循环机制，你帮我检查有没有说错前提或漏边界
- **期望 vs 实际**: expected=`feynman` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8509`, vec=`feynman:0.14907089523557313`)
- **原因**: Below vector gray floor (0.149 < 0.28).

### ❌ `nl-feynman-018` (`val` / `pos_colloquial_en`) — Score `0.000`
- **用户输入**: Flip roles so I teach you how LSM-Tree compaction works while you challenge any hand-waving
- **期望 vs 实际**: expected=`feynman` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`1.0`, vec=`mock:0.0`)
- **原因**: Below vector gray floor (0.000 < 0.28).

### ❌ `nl-mock-014` (`val` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 你来当考官，假装我现在进会议室了，先抛第一个面试题让我口述回答
- **期望 vs 实际**: expected=`mock` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.7682`, vec=`postmortem:0.23184276333531523`)
- **原因**: Below vector gray floor (0.232 < 0.28).

### ❌ `nl-mock-027` (`val` / `neg_concept_trap`) — Score `0.000`
- **用户输入**: 什么是模拟面试？模拟面试和自己刷八股文在心理学上有什么区别？
- **期望 vs 实际**: expected=`None` (`expect_trigger=False`) | predicted=`mock` (tier=`regex_rule`, conf=`1.0`, vec=`None:None`)
- **原因**: Matched high-precision Tier-1 regex rule (t1_mock_interview).

### ❌ `nl-postmortem-015` (`val` / `pos_context_zh`) — Score `0.000`
- **用户输入**: 帮我复盘刚才那场 50 分钟的前端社招面，看看哪些是量化缺失、哪些是底层原理盲区
- **期望 vs 实际**: expected=`postmortem` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.7403`, vec=`postmortem:0.2597364752123347`)
- **原因**: Below vector gray floor (0.260 < 0.28).

### ❌ `nl-star-020` (`regression` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 这段项目自述太啰嗦还有很重 AI 味，帮我重写成自然利落的面试讲稿
- **期望 vs 实际**: expected=`star` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8205`, vec=`star:0.17949230826111515`)
- **原因**: Below vector gray floor (0.179 < 0.28).

### ❌ `nl-drill-006` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 我老是搞混 RAG 里的混合检索和重排机制，用最直觉的大白话+常见踩坑给我讲明白，再出个边界小测验考我
- **期望 vs 实际**: expected=`drill` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.851`, vec=`drill:0.14901399391605397`)
- **原因**: Below vector gray floor (0.149 < 0.28).

### ❌ `nl-drill-008` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 帮我挑一个我现在最拖后腿的薄弱知识点，先一句话点透直觉再出边界题检验我真懂没有
- **期望 vs 实际**: expected=`drill` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.7948`, vec=`drill:0.20523841931078185`)
- **原因**: Below vector gray floor (0.205 < 0.28).

### ❌ `nl-drill-009` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: React Fiber 并发调度我看了三遍还是云里雾里，给我用踩坑对比讲明白然后当场出题验证
- **期望 vs 实际**: expected=`drill` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8917`, vec=`drill:0.1083316148574746`)
- **原因**: Below vector gray floor (0.108 < 0.28).

### ❌ `nl-exam-011` (`train` / `pos_context_zh`) — Score `0.000`
- **用户输入**: 明天要参加大厂机试前摸底，先给我组一份 30 分钟的正式笔试考题
- **期望 vs 实际**: expected=`exam` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8585`, vec=`star:0.14150525651540735`)
- **原因**: Below vector gray floor (0.142 < 0.28).

### ❌ `nl-feynman-006` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 别你讲了，换我把 Kafka 零拷贝和顺序写讲给你听，你听完只挑我说糊涂和经不起反问的地方
- **期望 vs 实际**: expected=`feynman` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.7899`, vec=`star:0.21008397977753632`)
- **原因**: Below vector gray floor (0.210 < 0.28).

### ❌ `nl-feynman-007` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 我感觉自己好像懂了 HTTPS 握手，现在我用自己的话复述一遍，你假装啥黑话都不认来盘问我
- **期望 vs 实际**: expected=`feynman` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.907`, vec=`star:0.09298431276200411`)
- **原因**: Below vector gray floor (0.093 < 0.28).

### ❌ `nl-feynman-009` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 我想验证下自己是不是假懂 RAG 的 Hybrid Search，我先讲我的理解，你帮我抓逻辑漏洞
- **期望 vs 实际**: expected=`feynman` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8464`, vec=`feynman:0.15364662806234128`)
- **原因**: Below vector gray floor (0.154 < 0.28).

### ❌ `nl-feynman-010` (`train` / `pos_context_zh`) — Score `0.000`
- **用户输入**: 接下来由我主讲 TCP 拥塞控制与流量控制的区别，请不要中途代讲，专挑我没说圆的边界反例
- **期望 vs 实际**: expected=`feynman` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8505`, vec=`feynman:0.14950074157347393`)
- **原因**: Below vector gray floor (0.150 < 0.28).

### ❌ `nl-feynman-011` (`train` / `pos_context_zh`) — Score `0.000`
- **用户输入**: 我准备用三分钟大白话向你解释一下布隆过滤器的误判机制，你听完给我挑刺验证
- **期望 vs 实际**: expected=`feynman` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`1.0`, vec=`mock:0.0`)
- **原因**: Below vector gray floor (0.000 < 0.28).

### ❌ `nl-grill-006` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 别给我留面子，往死里追问我这个消息队列削峰项目，把我的防守盲区全逼出来
- **期望 vs 实际**: expected=`grill` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.9222`, vec=`grill:0.077788476705416`)
- **原因**: Below vector gray floor (0.078 < 0.28).

### ❌ `nl-grill-011` (`train` / `pos_context_zh`) — Score `0.000`
- **用户输入**: 把这份电商风控系统的技术方案拿来当靶子，从异常降级到幂等补偿一路追问到底
- **期望 vs 实际**: expected=`grill` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`1.0`, vec=`mock:0.0`)
- **原因**: Below vector gray floor (0.000 < 0.28).

### ❌ `nl-mock-006` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 明天就要去腾讯一面了，咱俩现在演练一遍真实面试场景，你来提问我来答
- **期望 vs 实际**: expected=`mock` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.7699`, vec=`mock:0.23005154872998887`)
- **原因**: Below vector gray floor (0.230 < 0.28).

### ❌ `nl-plan-008` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 目标下月底拿大厂 Offer，每周能投入 10 小时，帮我把冲刺节奏和每周重点落成计划
- **期望 vs 实际**: expected=`plan` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.7822`, vec=`plan:0.21779301789710845`)
- **原因**: Below vector gray floor (0.218 < 0.28).

### ❌ `nl-plan-011` (`train` / `pos_context_zh`) — Score `0.000`
- **用户输入**: 帮我把未来两周的备战重点改成 RAG 工程 + 模拟面试，每天 1.5 小时写入学习计划
- **期望 vs 实际**: expected=`plan` (`expect_trigger=True`) | predicted=`mock` (tier=`regex_rule`, conf=`1.0`, vec=`None:None`)
- **原因**: Matched high-precision Tier-1 regex rule (t1_mock_interview).

### ❌ `nl-postmortem-007` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 刚从快手面试出来趁热回忆了五道题，帮我看看面试官问第三题其实想考察啥，我下次该怎么答
- **期望 vs 实际**: expected=`postmortem` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.7423`, vec=`mock:0.25774621498685074`)
- **原因**: Below vector gray floor (0.258 < 0.28).

### ❌ `nl-postmortem-008` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 前天面了一家 AI 创业公司二面没过，我把当时我的原话贴下面，帮我看看是概念盲区还是表达太虚
- **期望 vs 实际**: expected=`postmortem` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8933`, vec=`star:0.10665400716108923`)
- **原因**: Below vector gray floor (0.107 < 0.28).

### ❌ `nl-postmortem-009` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 面完京东后端一面了，感觉有两题答得支支吾吾，帮我逐题拆解失误并给个高分改写版
- **期望 vs 实际**: expected=`postmortem` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8648`, vec=`postmortem:0.13515167441417084`)
- **原因**: Below vector gray floor (0.135 < 0.28).

### ❌ `nl-profile-011` (`train` / `pos_context_zh`) — Score `0.000`
- **用户输入**: 我想把自己的毕业设计和实习项目都沉淀成结构化档案，方便后面模拟面试直接引用，怎么导入最快？
- **期望 vs 实际**: expected=`profile` (`expect_trigger=True`) | predicted=`mock` (tier=`regex_rule`, conf=`1.0`, vec=`None:None`)
- **原因**: Matched high-precision Tier-1 regex rule (t1_mock_interview).

### ❌ `nl-star-007` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 这段客服 Agent 落地经历太干巴了，帮我润色成 30 秒精简版和 2 分钟详细版，缺的数据先留空别瞎编
- **期望 vs 实际**: expected=`star` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.93`, vec=`star:0.07000598265936539`)
- **原因**: Below vector gray floor (0.070 < 0.28).

### ❌ `nl-star-009` (`train` / `pos_colloquial_zh`) — Score `0.000`
- **用户输入**: 把这段数据库迁移踩坑经历重新包装成有技术权衡的高分面谈脚本
- **期望 vs 实际**: expected=`star` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.7767`, vec=`star:0.2233120624173794`)
- **原因**: Below vector gray floor (0.223 < 0.28).

### ❌ `nl-sysdesign-009` (`train` / `pos_context_zh`) — Score `0.000`
- **用户输入**: 针对高可用多活演进阶段，带我推演一个全球电商库存扣减系统的架构设计
- **期望 vs 实际**: expected=`sysdesign` (`expect_trigger=True`) | predicted=`None` (tier=`vector_reject`, conf=`0.8552`, vec=`sysdesign:0.1447703532389888`)
- **原因**: Below vector gray floor (0.145 < 0.28).

## 已通过用例抽检表 (301 条，按分数从低到高)
| ID | Split | Category | Expected | Predicted | Tier | Conf | Input (截断) |
| --- | --- | --- | --- | --- | --- | ---: | --- |
| `nl-drill-013` | `val` | `pos_colloquial_zh` | `drill` | `drill` | `vector_prototype` | 0.94 | 我不确定先攻哪块，帮我拉一下我的能力短板，选最弱的一个做一次直觉讲解+微测突破 |
| `nl-drill-015` | `val` | `pos_context_zh` | `drill` | `drill` | `flash_llm` | 0.97 | 针对我一直卡壳的分布式限流令牌桶 vs 漏桶，做一次短平快弱项专项特训 |
| `nl-drill-016` | `val` | `pos_colloquial_zh` | `drill` | `drill` | `vector_prototype` | 0.82 | 帮我把 Agent Function Calling 失败重试与幻觉防护讲透，再给道容易踩坑的微测题确认我学会了 |
| `nl-drill-017` | `val` | `pos_direct_zh` | `drill` | `drill` | `regex_rule` | 1.00 | 来一次专项突破训练：攻克前端跨域与同源策略安全边界，含随堂微测与迁移验收 |
| `nl-drill-018` | `val` | `pos_colloquial_en` | `drill` | `drill` | `regex_rule` | 1.00 | Give me a quick weakness drill on PostgreSQL MVCC vacuuming  |
| `nl-drill-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Kubernetes 的 Liveness Probe 和 Readiness Probe 失败时行为有什么区别？ |
| `nl-drill-028` | `val` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 列出我资料库里目前上传的所有文档 |
| `nl-drill-029` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | What is the difference between L1 and L2 regularization in m |
| `nl-exam-013` | `val` | `pos_colloquial_zh` | `exam` | `exam` | `vector_prototype` | 0.82 | 我想测一下现在能拿多少分，给我出张正式的限时试卷独立作答 |
| `nl-exam-014` | `val` | `pos_colloquial_zh` | `exam` | `exam` | `regex_rule` | 1.00 | 按我目标岗位的考察维度组一套 5 题模考卷，做完统一评分 |
| `nl-exam-015` | `val` | `pos_context_zh` | `exam` | `exam` | `vector_prototype` | 0.84 | 帮我发起一场 45 分钟闭卷测评，全面检验 RAG、并发编程和系统设计 |
| `nl-exam-016` | `val` | `pos_colloquial_zh` | `exam` | `exam` | `regex_rule` | 1.00 | 来套真刀真枪的笔试测试卷吧，别边做边给提示，交卷再揭晓答案 |
| `nl-exam-017` | `val` | `pos_direct_zh` | `exam` | `exam` | `flash_llm` | 0.93 | 给我组一张对齐高级 Java 后端 JD 的实时考卷，限时半小时 |
| `nl-exam-018` | `val` | `pos_colloquial_en` | `exam` | `exam` | `regex_rule` | 1.00 | Create a formal 30-minute timed assessment paper to test my  |
| `nl-exam-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 在线考试系统防止切屏作弊在浏览器前端有哪些实现思路？ |
| `nl-exam-028` | `val` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 修改我的账号昵称为 Alex 并切换为英文界面 |
| `nl-exam-029` | `val` | `neg_hesitation` | `None` | `None` | `negative_guard` | 0.95 | 不知道该先组套考试卷还是先导入昨天的面经笔记 |
| `nl-feynman-015` | `val` | `pos_context_zh` | `feynman` | `feynman` | `regex_rule` | 1.00 | 我想用费曼反讲测测自己对 vLLM PagedAttention 的掌握度，先听我讲，别直接帮我补全 |
| `nl-feynman-016` | `val` | `pos_colloquial_zh` | `feynman` | `feynman` | `flash_llm` | 0.95 | 我口述一遍 B+ 树为什么比哈希索引更适合范围查询，你作为苛刻同行来挑我解释里的毛病 |
| `nl-feynman-017` | `val` | `pos_direct_zh` | `feynman` | `feynman` | `regex_rule` | 1.00 | 开启费曼检验：我主讲微服务熔断和降级的区别，你每轮挑一两处反例追问 |
| `nl-feynman-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 主动回忆（Active Recall）和间隔重复（Spaced Repetition）有什么区别？ |
| `nl-feynman-028` | `val` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 重命名当前工作区为算法面试空间 |
| `nl-feynman-029` | `val` | `neg_casual_chat` | `None` | `None` | `vector_reject` | 1.00 | 好的，我明白了，先休息一下 |
| `nl-grill-013` | `val` | `pos_colloquial_zh` | `grill` | `grill` | `flash_llm` | 0.97 | 我怕二面被面试官问穿，你现在对我这个大模型微调项目进行地狱级连续追问 |
| `nl-grill-014` | `val` | `pos_colloquial_zh` | `grill` | `grill` | `flash_llm` | 0.95 | 专挑我项目里的空话和假设漏洞往深处刨，直到我答不上来为止 |
| `nl-grill-015` | `val` | `pos_context_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 针对我负责的实时数仓 Flink 链路做一次极限深度拷打，特别盯紧 Checkpoint 和反压 |
| `nl-grill-016` | `val` | `pos_colloquial_zh` | `grill` | `grill` | `flash_llm` | 0.95 | 帮我做一次魔鬼级项目答辩预演，每轮扔一两记最尖锐的追问别提前剧透答案 |
| `nl-grill-017` | `val` | `pos_direct_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 对我的高并发库存扣减设计开启深度拷打模式，挖出并发和容错漏洞 |
| `nl-grill-018` | `val` | `pos_colloquial_en` | `grill` | `grill` | `regex_rule` | 1.00 | Grill my system design answer harshly as a devil's advocate  |
| `nl-grill-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Kafka 分区 Rebalance 为什么会导致消费停顿？CooperativeStickyAssignor 怎么缓解 |
| `nl-grill-028` | `val` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 报个 bug，刚刚聊天页面滚动条卡住了 |
| `nl-grill-029` | `val` | `neg_hesitation` | `None` | `None` | `negative_guard` | 0.95 | 纠结先魔鬼拷打项目还是先用 STAR 重写话术，帮我建议下 |
| `nl-jd-013` | `val` | `pos_colloquial_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 贴一份小红书大模型 Agent 岗招聘启事，帮我拆解核心硬条件并校准我的目标岗位权重 |
| `nl-jd-014` | `val` | `pos_colloquial_zh` | `jd` | `jd` | `regex_rule` | 1.00 | 我现在还没收集到心仪 JD，帮我按“资深 Go 分布式后端”生成一份初始对标岗位 JD 吧 |
| `nl-jd-015` | `val` | `pos_context_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 请解析下面这份资深数据分析师职位描述，列出必考能力维度并更新我的目标岗位对标基准 |
| `nl-jd-016` | `val` | `pos_colloquial_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 帮我点评下这份创业公司全栈 JD 的真实要求，看看离我当前水平差多少并覆盖为目标 JD |
| `nl-jd-017` | `val` | `pos_direct_zh` | `jd` | `jd` | `regex_rule` | 1.00 | 目标岗位校准：把这份新粘贴的云原生 SRE JD 拆解硬性要求并同步能力权重 |
| `nl-jd-018` | `val` | `pos_colloquial_en` | `jd` | `jd` | `flash_llm` | 0.95 | I don't have a specific job posting yet—synthesize an editab |
| `nl-jd-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 0.97 | 社招看招聘启事时怎么判断这个岗位是不是真实在招人还是刷 KPI？ |
| `nl-jd-028` | `val` | `neg_config_control` | `None` | `None` | `vector_reject` | 1.00 | 帮我配置一个新的 OpenAI 兼容模型提供商和 API Key |
| `nl-jd-029` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Java 里的 JDWP 和 JDB 远程调试协议有什么安全风险？ |
| `nl-mock-013` | `val` | `pos_colloquial_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 下周二终面，现在先和你真刀真枪过一遍模拟面试，压力别太轻 |
| `nl-mock-015` | `val` | `pos_context_zh` | `mock` | `mock` | `vector_prototype` | 0.89 | 我想练练抗压能力，请你扮演比较严厉的面试官对我做一轮全真面试演练 |
| `nl-mock-016` | `val` | `pos_colloquial_zh` | `mock` | `mock` | `flash_llm` | 0.95 | 咱们进入面试对话模式吧，你每轮问一个问题，等我答完再追问和复盘 |
| `nl-mock-017` | `val` | `pos_direct_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 开始一次指定项目深挖方向的模拟面试，模拟大厂二面节奏 |
| `nl-mock-018` | `val` | `pos_colloquial_en` | `mock` | `mock` | `regex_rule` | 1.00 | Interview me for a Staff ML Engineer position one question a |
| `nl-mock-028` | `val` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 把默认模型切换成 deepseek-chat 并把 thinking 思考模式关掉 |
| `nl-mock-029` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Java Mockito 里 @Mock 和 @Spy 注解的底层动态代理机制有什么不同？ |
| `nl-plan-013` | `val` | `pos_colloquial_zh` | `plan` | `plan` | `vector_prototype` | 0.90 | 离目标岗位面试还剩 3 周，每天晚上能学 1 小时，结合我现在的短板排个每周备战计划 |
| `nl-plan-014` | `val` | `pos_colloquial_zh` | `plan` | `plan` | `vector_prototype` | 0.95 | 帮我看看现有学习计划进度，把截止日期提前到下周五并重排每日攻坚任务 |
| `nl-plan-015` | `val` | `pos_context_zh` | `plan` | `plan` | `vector_prototype` | 0.95 | 还有 20 天开始春招投递，每天有两小时复习时间，请帮我做一份按短板排序的备考计划 |
| `nl-plan-016` | `val` | `pos_colloquial_zh` | `plan` | `plan` | `flash_llm` | 0.95 | 我下周三就要二面了，只有 5 天每天 2 小时，帮我排一份临阵磨枪冲刺日程 |
| `nl-plan-017` | `val` | `pos_direct_zh` | `plan` | `plan` | `flash_llm` | 0.95 | 帮我制定一份 30 天高级前端工程师面试备战计划，每天 60 分钟并同步日历 |
| `nl-plan-018` | `val` | `pos_colloquial_en` | `plan` | `plan` | `regex_rule` | 1.00 | Update my study plan: interview is in 10 days, 2 hours per d |
| `nl-plan-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 项目管理里甘特图和敏捷迭代路线图（Roadmap）有什么区别？ |
| `nl-plan-028` | `val` | `neg_config_control` | `None` | `None` | `flash_llm_none` | 0.90 | 帮我把系统设计这个能力域的考察侧重点改成更偏重多活容灾 |
| `nl-plan-029` | `val` | `neg_hesitation` | `None` | `None` | `negative_guard` | 0.95 | 拿不准先定学习计划还是先做一次目标岗位 JD 校准 |
| `nl-postmortem-013` | `val` | `pos_colloquial_zh` | `postmortem` | `postmortem` | `vector_prototype` | 0.85 | 下午刚面完华为 OD 技术面，有三个问题我答完面试官表情不太对，贴给你帮我复盘潜台词 |
| `nl-postmortem-014` | `val` | `pos_colloquial_zh` | `postmortem` | `postmortem` | `flash_llm` | 0.95 | 刚挂了百度一面，这是面试官问的问题和我当时的回答，帮我找出真正扣分的原因并记入近期重点 |
| `nl-postmortem-016` | `val` | `pos_colloquial_zh` | `postmortem` | `postmortem` | `flash_llm` | 0.95 | 今天面完大厂二面心里没底，把问答全整理出来了，帮我诊诊脉顺便挑出高价值真题 |
| `nl-postmortem-017` | `val` | `pos_direct_zh` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | 对我刚结束的这份算法岗真实面经做复盘诊脉，并把暴露出的短板写进短期工作聚焦 |
| `nl-postmortem-018` | `val` | `pos_colloquial_en` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | Debrief my real interview from this morning: tell me what th |
| `nl-postmortem-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 生产事故复盘报告里的根因分析 5 Whys 方法怎么避免流于表面？ |
| `nl-postmortem-028` | `val` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 删除我资料库里昨天导入的那期播客 |
| `nl-postmortem-029` | `val` | `neg_casual_chat` | `None` | `None` | `vector_reject` | 1.00 | 哎，刚收到感谢信心情有点低落，随便聊两句安慰下我吧 |
| `nl-profile-013` | `val` | `pos_colloquial_zh` | `profile` | `profile` | `flash_llm` | 0.95 | 我把简历里的项目模块粘给你，帮我拆成规范的项目档案并记录我的长期技术背景 |
| `nl-profile-014` | `val` | `pos_colloquial_zh` | `profile` | `profile` | `vector_prototype` | 0.95 | 帮我扫描分析这个开源仓库地址，把它的核心架构、职责和面试高频深挖点沉淀进我的档案 |
| `nl-profile-015` | `val` | `pos_context_zh` | `profile` | `profile` | `vector_prototype` | 0.91 | 我准备从全栈转 AI 工程，先帮我核对已有档案再把这份新简历扫描沉淀成项目档案 |
| `nl-profile-016` | `val` | `pos_colloquial_zh` | `profile` | `profile` | `vector_prototype` | 0.91 | 这里有我过去两年做的两个核心业务系统介绍，帮我扫描建档并提炼量化亮点与潜在追问 |
| `nl-profile-017` | `val` | `pos_direct_zh` | `profile` | `profile` | `regex_rule` | 1.00 | 启动背景与项目扫描，帮我把刚上传的简历和代码仓库整理成项目档案 |
| `nl-profile-018` | `val` | `pos_colloquial_en` | `profile` | `profile` | `flash_llm` | 0.95 | Inspect my existing project dossiers and help me import my n |
| `nl-profile-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | PyTorch Profiler 里怎么区分算子耗时和 DataLoader IO 瓶颈？ |
| `nl-profile-028` | `val` | `neg_config_control` | `None` | `None` | `vector_reject` | 0.91 | Switch to my work workspace and show current config status |
| `nl-profile-029` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Chrome DevTools 的 Performance Profile 里长任务（Long Task）怎么排查？ |
| `nl-star-013` | `val` | `pos_colloquial_zh` | `star` | `star` | `flash_llm` | 0.95 | 帮我把这段平淡的日常需求开发改写得更有个人主导感和权衡深度，做成 30 秒和 2 分钟两版 |
| `nl-star-014` | `val` | `pos_colloquial_zh` | `star` | `star` | `regex_rule` | 1.00 | 我讲完这段微服务拆分经历面试官总说没重点，你帮我按 STAR 精修并去掉官话套话 |
| `nl-star-015` | `val` | `pos_context_zh` | `star` | `star` | `regex_rule` | 1.00 | 下面是我写的一段金融风控模型上线经历，请帮我手术式精修成可直接口述的高分面试话术 |
| `nl-star-016` | `val` | `pos_colloquial_zh` | `star` | `star` | `flash_llm` | 0.93 | 帮我润色这段行为面试回答，突出我拍板的取舍而不是整段都在说“我们团队做了” |
| `nl-star-017` | `val` | `pos_direct_zh` | `star` | `star` | `regex_rule` | 1.00 | 对这段大促压测故障排查经历做 STAR 话术精修，没给数字的地方用占位符标出来 |
| `nl-star-018` | `val` | `pos_colloquial_en` | `star` | `star` | `flash_llm` | 0.95 | Polish my project narrative into a conclusion-first 30-secon |
| `nl-star-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 为什么很多简历写出来一股 AI 味？有哪些常见空话应该避免？ |
| `nl-star-028` | `val` | `neg_config_control` | `None` | `None` | `flash_llm_none` | 0.95 | 把题库里两道重复的 STAR 面试题合并掉 |
| `nl-star-029` | `val` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | 网络拓扑里的星型拓扑（Star Topology）单点故障问题怎么解决？ |
| `nl-sysdesign-013` | `val` | `pos_colloquial_zh` | `sysdesign` | `sysdesign` | `flash_llm` | 0.95 | 带我完整推演一遍高并发抢票系统的架构设计，包括峰值 QPS 估算和热点降级 |
| `nl-sysdesign-014` | `val` | `pos_colloquial_zh` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | 咱们演练一道白板系统设计题：如何设计日活五千万的站内消息通知中心 |
| `nl-sysdesign-015` | `val` | `pos_context_zh` | `sysdesign` | `sysdesign` | `vector_prototype` | 0.80 | 想练一下大厂三面的白板架构推演，围绕分布式任务调度系统走完 SLA 到多活容灾四阶段 |
| `nl-sysdesign-016` | `val` | `pos_colloquial_zh` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | 请用系统设计白板教练的方式，一步步带我设计一个实时指标监控告警平台 |
| `nl-sysdesign-017` | `val` | `pos_direct_zh` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | 开启系统设计白板推演模式，聚焦瓶颈压测与多活容灾阶段演练推荐召回网关 |
| `nl-sysdesign-018` | `val` | `pos_colloquial_en` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | Let's do a system design whiteboard practice for designing Y |
| `nl-sysdesign-027` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | CDN 的回源策略和边缘节点缓存淘汰一般是怎么配合的？ |
| `nl-sysdesign-028` | `val` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 创建一个新的工作区叫系统设计专项冲刺 |
| `nl-sysdesign-029` | `val` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Explain the difference between L4 and L7 load balancers in n |
| `nl-drill-019` | `regression` | `pos_direct_zh` | `drill` | `drill` | `regex_rule` | 1.00 | 针对我薄弱的注意力机制位置编码 RoPE 做一次弱项专项突破加边界微测 |
| `nl-drill-020` | `regression` | `pos_colloquial_zh` | `drill` | `drill` | `vector_prototype` | 0.88 | 帮我查查我的能力差距，挑最薄弱的考点给我直觉讲透并配微测验收 |
| `nl-drill-030` | `regression` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Elasticsearch 的倒排索引和 FST 结构是怎么加速关键词查找的？ |
| `nl-exam-019` | `regression` | `pos_direct_zh` | `exam` | `exam` | `flash_llm` | 0.97 | 请出套 3 题快速摸底试卷，检验一下我最近的复习成效 |
| `nl-exam-020` | `regression` | `pos_colloquial_zh` | `exam` | `exam` | `flash_llm` | 0.95 | 我要来一次限时闭卷考试，给我生成一套覆盖短板维度的考卷 |
| `nl-exam-030` | `regression` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | What is the difference between formative assessment and summ |
| `nl-feynman-019` | `regression` | `pos_direct_zh` | `feynman` | `feynman` | `regex_rule` | 1.00 | 用费曼反讲法检验我讲的 Java 垃圾回收三色标记法，最后给我清晰度诊断 |
| `nl-feynman-020` | `regression` | `pos_colloquial_zh` | `feynman` | `feynman` | `flash_llm` | 0.97 | 我来给你讲一遍什么是向量数据库的 HNSW 索引，你专门挑我讲不清楚的漏洞 |
| `nl-feynman-030` | `regression` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | 科普一下费曼学习法和康奈尔笔记法的适用场景区别 |
| `nl-grill-019` | `regression` | `pos_direct_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 来拷打一下我的前端微前端沙箱改造项目，重点追问隔离和性能退化 |
| `nl-grill-020` | `regression` | `pos_colloquial_zh` | `grill` | `grill` | `flash_llm` | 0.95 | 我想测测自己项目经不经得起连环盘问，直接上魔鬼强度拷打我 |
| `nl-grill-030` | `regression` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 帮我撤销刚才的配置修改 |
| `nl-jd-019` | `regression` | `pos_direct_zh` | `jd` | `jd` | `vector_prototype` | 0.86 | 帮我拆解这份资深算法工程师岗位 JD 并同步更新能力域对标权重 |
| `nl-jd-020` | `regression` | `pos_colloquial_zh` | `jd` | `jd` | `regex_rule` | 1.00 | 把下面这段职位描述帮我解析对齐一下，顺便生成我的岗位校准基准 |
| `nl-jd-030` | `regression` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | 介绍一下京东 JD 推荐系统里多目标精排的常见工程做法 |
| `nl-mock-019` | `regression` | `pos_direct_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 来一场 20 分钟节奏的温和模式模拟面试，考我数据分析与 SQL 实战 |
| `nl-mock-020` | `regression` | `pos_colloquial_zh` | `mock` | `mock` | `flash_llm` | 0.95 | 我想提前适应真实面试氛围，你扮演招聘团队负责人面试我几轮 |
| `nl-mock-030` | `regression` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 我要提交一个产品反馈：语音模拟按钮在 Safari 上有点卡顿 |
| `nl-plan-019` | `regression` | `pos_direct_zh` | `plan` | `plan` | `regex_rule` | 1.00 | 离面试还有 18 天每天能学 1 小时，结合短板帮我制定备战计划并落盘 |
| `nl-plan-020` | `regression` | `pos_colloquial_zh` | `plan` | `plan` | `vector_prototype` | 0.81 | 帮我按两周冲刺期和每天 90 分钟预算，排一份清晰的周复习计划 |
| `nl-plan-030` | `regression` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | SQL 执行计划走错索引通常有哪些常见原因？ |
| `nl-postmortem-019` | `regression` | `pos_direct_zh` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | 刚面完蚂蚁一面，帮我做真面复盘拆解面试官意图和失分根因 |
| `nl-postmortem-020` | `regression` | `pos_colloquial_zh` | `postmortem` | `postmortem` | `flash_llm` | 0.95 | 昨天那场社招二面答崩了两道题，我把回忆发你，帮我逐题复盘改写 |
| `nl-postmortem-030` | `regression` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | 线上故障 Postmortem 和事前 Pre-mortem 分析有什么区别？ |
| `nl-profile-019` | `regression` | `pos_direct_zh` | `profile` | `profile` | `regex_rule` | 1.00 | 帮我扫描这份简历与 GitHub 链接，提炼架构职责、量化指标和高频追问点 |
| `nl-profile-020` | `regression` | `pos_colloquial_zh` | `profile` | `profile` | `vector_prototype` | 0.95 | 把下面两段工作经历帮我扫描沉淀成结构化项目档案，顺便梳理追问点 |
| `nl-profile-030` | `regression` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 授权连接我的 GitHub 私人仓库以便后续拉取代码 |
| `nl-star-019` | `regression` | `pos_direct_zh` | `star` | `star` | `flash_llm` | 0.95 | 把这段订单幂等改造的项目讲述精修成高分 STAR 话术并预测首句追问 |
| `nl-star-030` | `regression` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | 介绍一下 STAR 原则和 CAR 法则有什么异同 |
| `nl-sysdesign-019` | `regression` | `pos_direct_zh` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | 带我按四阶段白板推演设计一个高并发分布式 ID 发号器 |
| `nl-sysdesign-020` | `regression` | `pos_colloquial_zh` | `sysdesign` | `sysdesign` | `flash_llm` | 0.98 | 我想刷一道白板系统设计实战，题目是外卖骑手实时定位追踪系统 |
| `nl-sysdesign-030` | `regression` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | 什么是系统设计里的读写分离和分库分表？简短科普一下就行 |
| `nl-drill-001` | `train` | `pos_direct_zh` | `drill` | `drill` | `regex_rule` | 1.00 | 针对我薄弱的分布式事务 TCC 和 Saga，安排一个弱项专项突破 |
| `nl-drill-002` | `train` | `pos_direct_zh` | `drill` | `drill` | `regex_rule` | 1.00 | 帮我做一次弱项专项突破，把 Redis 持久化 RDB 和 AOF 踩坑对比讲透再出微测 |
| `nl-drill-003` | `train` | `pos_direct_zh` | `drill` | `drill` | `regex_rule` | 1.00 | 我没指定具体话题，帮我查下当前最薄弱的能力短板，直接开启一场专项突破训练 |
| `nl-drill-004` | `train` | `pos_direct_zh` | `drill` | `drill` | `regex_rule` | 1.00 | 给我讲透 MySQL 间隙锁和死锁排查，配 1 道边界微测题和换题复测标准 |
| `nl-drill-005` | `train` | `pos_direct_zh` | `drill` | `drill` | `flash_llm` | 0.95 | 对 LLM 上下文长度退化与 KV Cache 优化做一次短平快弱项攻坚 |
| `nl-drill-007` | `train` | `pos_colloquial_zh` | `drill` | `drill` | `flash_llm` | 0.95 | Kafka 消费幂等和重平衡这一块我每次面试都答不透，给我来个快准狠的专项突破加一道微测 |
| `nl-drill-010` | `train` | `pos_context_zh` | `drill` | `drill` | `regex_rule` | 1.00 | 我最近评测里向量检索召回优化分数最低，请围绕这个薄弱项做核心直觉+微测+迁移验收闭环 |
| `nl-drill-011` | `train` | `pos_context_zh` | `drill` | `drill` | `flash_llm` | 0.95 | 想快速攻克 Kubernetes Service 与 Ingress 网络转发这个短板，讲清直觉和坑点后给我一道边界微测 |
| `nl-drill-012` | `train` | `pos_direct_en` | `drill` | `drill` | `regex_rule` | 1.00 | Run a targeted weakness drill on Raft split-brain: core intu |
| `nl-drill-021` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Transformer 里的 FlashAttention 为什么能减少 HBM 显存读写？简单解释一下 |
| `nl-drill-022` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Go 语言的 map 为什么不是并发安全的？sync.Map 适合什么场景？ |
| `nl-drill-023` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | PostgreSQL 的 GIN 索引和 B-Tree 索引分别适合什么查询？ |
| `nl-drill-024` | `train` | `neg_config_control` | `None` | `None` | `vector_reject` | 1.00 | 把我的语音识别 ASR 配置打开并检查一下状态 |
| `nl-drill-025` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | HTTP/2 的多路复用为什么还是存在 TCP 层队头阻塞？ |
| `nl-drill-026` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 新增一个自定义能力维度叫“大模型推理优化” |
| `nl-exam-001` | `train` | `pos_direct_zh` | `exam` | `exam` | `regex_rule` | 1.00 | 给我实时出卷，组一套 5 题 30 分钟的限时笔试测评 |
| `nl-exam-002` | `train` | `pos_direct_zh` | `exam` | `exam` | `regex_rule` | 1.00 | 围绕我当前薄弱项出一套 8 题深度考试试卷，限时 45 分钟 |
| `nl-exam-003` | `train` | `pos_direct_zh` | `exam` | `exam` | `flash_llm` | 0.95 | 帮我组一张对齐目标 JD 的正式模考试卷，我要闭卷测一下真实水平 |
| `nl-exam-004` | `train` | `pos_direct_zh` | `exam` | `exam` | `flash_llm` | 0.95 | 来一套 3 题 15 分钟的快测试卷，做一次无干扰独立测评 |
| `nl-exam-005` | `train` | `pos_direct_zh` | `exam` | `exam` | `regex_rule` | 1.00 | 开始一场全维度摸底的限时正式考试，交卷前别告诉我答案 |
| `nl-exam-006` | `train` | `pos_colloquial_zh` | `exam` | `exam` | `flash_llm` | 0.95 | 学了一周想检验下到底掌握几成，给我出套计分考卷我闭卷做完你来阅卷 |
| `nl-exam-007` | `train` | `pos_colloquial_zh` | `exam` | `exam` | `flash_llm` | 0.95 | 别聊天了，直接给我生成一套带倒计时的摸底笔试卷考考我 |
| `nl-exam-008` | `train` | `pos_colloquial_zh` | `exam` | `exam` | `vector_prototype` | 0.82 | 我想做一次严肃的闭卷诊断测试，按我的短板抽 5 道题组个卷子 |
| `nl-exam-009` | `train` | `pos_context_zh` | `exam` | `exam` | `flash_llm` | 0.95 | 准备冲刺量化研发笔试，请帮我实时组一套中等偏难的限时测评卷 |
| `nl-exam-010` | `train` | `pos_context_zh` | `exam` | `exam` | `flash_llm` | 0.95 | 针对分布式系统和数据库两个薄弱域，给我出一份独立计分的模拟考卷 |
| `nl-exam-012` | `train` | `pos_direct_en` | `exam` | `exam` | `flash_llm` | 0.95 | Generate a timed closed-book 5-question diagnostic exam targ |
| `nl-exam-021` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 大厂后端笔试一般喜欢考哪些算法题型？动态规划占比高吗？ |
| `nl-exam-022` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 软件工程里单元测试、集成测试和端到端测试的金字塔比例怎么定？ |
| `nl-exam-023` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 查看一下我的每日预算和模型 API Key 配置状态 |
| `nl-exam-024` | `train` | `neg_casual_chat` | `None` | `None` | `vector_reject` | 1.00 | 谢谢，刚才讲得很清楚 |
| `nl-exam-025` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | LLM 评测基准 MMLU 和 GSM8K 分别主要测模型什么能力？ |
| `nl-exam-026` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 把知识库里那份去年的旧 PDF 文档删除掉 |
| `nl-feynman-001` | `train` | `pos_direct_zh` | `feynman` | `feynman` | `regex_rule` | 1.00 | 咱们做一次费曼反讲检验，我先给你讲一遍 Raft 选举机制，你负责挑逻辑漏洞 |
| `nl-feynman-002` | `train` | `pos_direct_zh` | `feynman` | `feynman` | `regex_rule` | 1.00 | 开启费曼反讲模式，今天由我来给你讲解 MySQL MVCC，你当敏锐同行专门找反例 |
| `nl-feynman-003` | `train` | `pos_direct_zh` | `feynman` | `feynman` | `regex_rule` | 1.00 | 用费曼学习法检验一下我到底懂不懂 Transformer Self-Attention，我先说你别抢麦 |
| `nl-feynman-004` | `train` | `pos_direct_zh` | `feynman` | `feynman` | `flash_llm` | 0.95 | 角色反转：我来当老师用大白话讲一遍 Redis 哨兵与 Cluster 区别，你专门挑我隐含前提 |
| `nl-feynman-005` | `train` | `pos_direct_zh` | `feynman` | `feynman` | `flash_llm` | 0.95 | 我试着给你讲一遍 Kubernetes Pod 调度流程，你帮我挑刺看看哪里有逻辑跳跃 |
| `nl-feynman-008` | `train` | `pos_colloquial_zh` | `feynman` | `feynman` | `flash_llm` | 0.95 | 让我给你讲讲 Go 的 GMP 调度模型吧，讲完你给我出个费曼清晰度诊断 |
| `nl-feynman-012` | `train` | `pos_direct_en` | `feynman` | `feynman` | `regex_rule` | 1.00 | Let's do a Feynman reverse-teach audit: I will explain consi |
| `nl-feynman-021` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | 介绍一下费曼学习法是谁提出的？它的四个核心步骤是什么？ |
| `nl-feynman-022` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.97 | 量子电动力学里的费曼图（Feynman Diagram）大概表达什么物理意义？ |
| `nl-feynman-023` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 为什么教别人往往比自己默看书记得更牢？背后的认知科学原理是什么？ |
| `nl-feynman-024` | `train` | `neg_config_control` | `None` | `None` | `vector_reject` | 1.00 | 把界面音效和触感反馈关掉 |
| `nl-feynman-025` | `train` | `neg_casual_chat` | `None` | `None` | `negative_guard` | 1.00 | 继续 |
| `nl-feynman-026` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | What is the Feynman technique and why is it popular for lear |
| `nl-grill-001` | `train` | `pos_direct_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 来魔鬼拷打一下我的分布式支付网关项目，千万别客气 |
| `nl-grill-002` | `train` | `pos_direct_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 对我的 RAG 检索增强系统做一次极限追问，专门挑最难答的工程边界问 |
| `nl-grill-003` | `train` | `pos_direct_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 按 AI Agent 社招三层法深挖拷打我的多智能体编排项目 |
| `nl-grill-004` | `train` | `pos_direct_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 对我贴的这份秒杀架构设计方案做深度拷打，看看哪里经不起推敲 |
| `nl-grill-005` | `train` | `pos_direct_zh` | `grill` | `grill` | `flash_llm` | 0.95 | 开启 Grill 魔鬼模式，把我这份面经里的每道题逐层深挖一遍 |
| `nl-grill-007` | `train` | `pos_colloquial_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 我总觉得自己项目讲得太飘，你像最苛刻的架构师那样连环追问我，我卡壳了再帮我画图讲 |
| `nl-grill-008` | `train` | `pos_colloquial_zh` | `grill` | `grill` | `regex_rule` | 1.00 | 狠狠拷打一下我刚写的这段推荐系统召回回答草稿，看看面试官一追问我哪句会露馅 |
| `nl-grill-009` | `train` | `pos_colloquial_zh` | `grill` | `grill` | `flash_llm` | 0.95 | 不要给我客套鼓励，直接对我这套缓存一致性方案发起不留情面的深挖质询 |
| `nl-grill-010` | `train` | `pos_context_zh` | `grill` | `grill` | `flash_llm` | 0.95 | 我已经绑定了订单引擎仓库，请按工程层和设计层对我做一次极限拷打，最后出防守盲区卡 |
| `nl-grill-012` | `train` | `pos_direct_en` | `grill` | `grill` | `regex_rule` | 1.00 | Please relentlessly grill my multi-agent RAG project and exp |
| `nl-grill-021` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.90 | 为什么大厂面试官喜欢深挖项目里的技术选型权衡？背后考察逻辑是什么？ |
| `nl-grill-022` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Redis 分布式锁 Redlock 为什么会被 Martin Kleppmann 质疑？ |
| `nl-grill-023` | `train` | `neg_config_control` | `None` | `None` | `vector_reject` | 1.00 | 把回复输出长度调成精简模式，不要输出太长 |
| `nl-grill-024` | `train` | `neg_casual_chat` | `None` | `None` | `negative_guard` | 1.00 | 帮我看看这个 |
| `nl-grill-025` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | Explain what devil's advocate means in product design review |
| `nl-grill-026` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 查看一下我当前的工作区配置和审计记录 |
| `nl-jd-001` | `train` | `pos_direct_zh` | `jd` | `jd` | `regex_rule` | 1.00 | 帮我做一下目标岗位校准：这是字节跳动高级 AI Agent 工程师的 JD，请拆解硬性条件并同步权重 |
| `nl-jd-002` | `train` | `pos_direct_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 把下面这份阿里巴巴 P7 架构师岗位 JD 拆解点评一下，并更新我的各能力域对标基准 |
| `nl-jd-003` | `train` | `pos_direct_zh` | `jd` | `jd` | `vector_prototype` | 0.95 | 我手里还没有目标岗位 JD，请你根据“3 年经验 AI 应用后端工程师”自动生成一份可微调的初始对标 JD |
| `nl-jd-004` | `train` | `pos_direct_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 帮我解析这份金融风控数据科学家职位描述，把核心考察要求对齐到我的能力权重里 |
| `nl-jd-005` | `train` | `pos_direct_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 用这份新粘贴的腾讯高级前端 JD 覆盖我原来的目标岗位，并告诉我当前差距 |
| `nl-jd-006` | `train` | `pos_colloquial_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 这是我最想去的团队刚发出来的招聘要求，你帮我拆一下哪些是硬门槛、哪些是加分项并校准下对标标准 |
| `nl-jd-007` | `train` | `pos_colloquial_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 我还没看中具体哪个公司 JD，想投中大厂大模型推理岗，先帮我拟一份标准的目标岗位 JD 做参考 |
| `nl-jd-008` | `train` | `pos_colloquial_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 帮我对照这份产品经理职位描述看看它真正看重哪几块能力，顺便把我的岗位对标权重更新下 |
| `nl-jd-009` | `train` | `pos_colloquial_zh` | `jd` | `jd` | `vector_prototype` | 0.89 | 老板刚给我推了个社招岗位描述，帮我拆解下隐含职级要求并同步成我的新目标 JD |
| `nl-jd-010` | `train` | `pos_context_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 下面是一份外企 Senior Backend Engineer 的英文 JD，请帮我拆解核心要求、同步能力权重并对照我的 |
| `nl-jd-011` | `train` | `pos_context_zh` | `jd` | `jd` | `flash_llm` | 0.95 | 我想从业务开发转搜广推工程，先把这份拼多多推荐架构 JD 录入校准一下我的对标基准 |
| `nl-jd-012` | `train` | `pos_direct_en` | `jd` | `jd` | `regex_rule` | 1.00 | Calibrate my target JD from this Staff AI Infrastructure job |
| `nl-jd-021` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.90 | 京东 JD 的电商交易大促库存防超卖架构一般是怎么设计的？ |
| `nl-jd-022` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | 求职时常说的 JD、HC、OC、意向书分别是什么意思？ |
| `nl-jd-023` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | 京东 JD 物流的智能分单系统底层用到哪些运筹优化算法？ |
| `nl-jd-024` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 把后端工程能力维度的权重改成 35%、目标线设为 4.2 |
| `nl-jd-025` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 我想删除这个测试工作区，在哪里操作？ |
| `nl-jd-026` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | What does JD stand for in tech recruiting and HR terminology |
| `nl-mock-001` | `train` | `pos_direct_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 帮我开启一场真实压力的模拟面试，目标岗位是高级后端开发 |
| `nl-mock-002` | `train` | `pos_direct_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 你现在扮演字节跳动二面面试官，开始对我进行一轮模拟面试 |
| `nl-mock-003` | `train` | `pos_direct_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 给我来一场温和引导模式的前端模拟面试，主要问 React 和性能优化 |
| `nl-mock-004` | `train` | `pos_direct_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 开启高压追问档位的模拟面试，围绕 AI Agent 工程岗位出题 |
| `nl-mock-005` | `train` | `pos_direct_zh` | `mock` | `mock` | `flash_llm` | 0.95 | 当一下我的技术面试官吧，按真实一面流程一问一答面我 |
| `nl-mock-007` | `train` | `pos_colloquial_zh` | `mock` | `mock` | `flash_llm` | 0.95 | 我想先找找面试状态，你装成面试官从自我介绍开始一轮轮面我 |
| `nl-mock-008` | `train` | `pos_colloquial_zh` | `mock` | `mock` | `flash_llm` | 0.95 | 别直接讲答案，你像真正大厂面试官那样给我出题并按我回答继续追问 |
| `nl-mock-009` | `train` | `pos_colloquial_zh` | `mock` | `mock` | `flash_llm` | 0.95 | 能陪我走一遍完整的社招技术面模拟吗？最后帮我打个分点评下 |
| `nl-mock-010` | `train` | `pos_context_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 我投了美团算法工程岗，准备先实战演练一场模拟面试看看表达卡不卡壳 |
| `nl-mock-011` | `train` | `pos_context_zh` | `mock` | `mock` | `regex_rule` | 1.00 | 针对金融科技产品经理岗位，你扮演业务总监对我进行一轮模拟面试 |
| `nl-mock-012` | `train` | `pos_direct_en` | `mock` | `mock` | `regex_rule` | 1.00 | Please act as a senior technical interviewer and run a reali |
| `nl-mock-021` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | Python 单元测试里 unittest.mock 和 pytest-mock 的区别是什么？ |
| `nl-mock-022` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | 模拟退火算法在组合优化里是怎么决定温度衰减曲线的？ |
| `nl-mock-023` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 前端开发用 MSW 做接口 Mock 和直接写假数据相比有什么优缺点？ |
| `nl-mock-024` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 帮我把界面切换成深色主题模式 |
| `nl-mock-025` | `train` | `neg_hesitation` | `None` | `None` | `negative_guard` | 0.95 | 我有点不确定先做模拟面试还是先出一套笔试试卷，你觉得哪个好？ |
| `nl-mock-026` | `train` | `neg_casual_chat` | `None` | `None` | `vector_reject` | 0.90 | 今天连续约了三场面试，感觉好紧张有点焦虑 |
| `nl-plan-001` | `train` | `pos_direct_zh` | `plan` | `plan` | `regex_rule` | 1.00 | 离字节一面还有 14 天，每天能学 90 分钟，帮我制定一份冲刺备战计划 |
| `nl-plan-002` | `train` | `pos_direct_zh` | `plan` | `plan` | `flash_llm` | 0.95 | 帮我规划一个三周的秋招后端备战计划，工作日每天 1 小时、周末每天 3 小时，同步到备战日历 |
| `nl-plan-003` | `train` | `pos_direct_zh` | `plan` | `plan` | `vector_prototype` | 0.85 | 结合我当前短板，帮我更新一下接下来的每周复习计划，重点攻坚系统设计和项目深挖 |
| `nl-plan-004` | `train` | `pos_direct_zh` | `plan` | `plan` | `regex_rule` | 1.00 | 距离下个月 15 号终面还有 25 天，每天抽 2 小时，帮我排一个可执行备战日程 |
| `nl-plan-005` | `train` | `pos_direct_zh` | `plan` | `plan` | `vector_prototype` | 0.92 | 帮我生成一份两周 AI Agent 岗冲刺学习计划，并落盘到我的学习排期里 |
| `nl-plan-006` | `train` | `pos_colloquial_zh` | `plan` | `plan` | `flash_llm` | 0.95 | 我还有十天就要面试了，每天下班只能挤出 45 分钟，帮我看看短板把每天学什么排出来 |
| `nl-plan-007` | `train` | `pos_colloquial_zh` | `plan` | `plan` | `flash_llm` | 0.95 | 最近复习太乱了，帮我查下目前进度和薄弱域，按 3 周倒计时重新排一份每日学习安排 |
| `nl-plan-009` | `train` | `pos_colloquial_zh` | `plan` | `plan` | `regex_rule` | 1.00 | 我刚辞职全职准备面试两周，每天有 5 小时，帮我制定一份高强度备考冲刺排期 |
| `nl-plan-010` | `train` | `pos_context_zh` | `plan` | `plan` | `flash_llm` | 0.95 | 我主攻量化研发和分布式后端，离第一场笔试只剩 12 天，帮我结合薄弱项定个每日复习计划 |
| `nl-plan-012` | `train` | `pos_direct_en` | `plan` | `plan` | `regex_rule` | 1.00 | Build a 2-week prep sprint plan syncing to my calendar—I hav |
| `nl-plan-021` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | MySQL 的 EXPLAIN 执行计划里 type 列从 system 到 ALL 分别代表什么性能级别？ |
| `nl-plan-022` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | PostgreSQL 的 Query Plan 里 Hash Join、Merge Join 和 Nested Loop |
| `nl-plan-023` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 大模型 Agent 里的 Plan-and-Execute 架构和 ReAct 循环各有什么优劣？ |
| `nl-plan-024` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 我想修改登录密码，入口在哪里？ |
| `nl-plan-025` | `train` | `neg_config_control` | `None` | `None` | `vector_reject` | 1.00 | 帮我查看一下当前的模型路由配置和每日 Token 配额 |
| `nl-plan-026` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Explain how Spark Catalyst Optimizer turns a logical plan in |
| `nl-postmortem-001` | `train` | `pos_direct_zh` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | 刚面完字节二面，把刚才被问到的 4 道真题贴给你，帮我做一次真面复盘诊脉 |
| `nl-postmortem-002` | `train` | `pos_direct_zh` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | 帮我复盘一下昨天那场阿里一面，拆解一下面试官每道追问背后的潜台词 |
| `nl-postmortem-003` | `train` | `pos_direct_zh` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | 做一次面试复盘：今天面拼多多挂在缓存雪崩和项目追问上，帮我诊断失分根因并改写 |
| `nl-postmortem-004` | `train` | `pos_direct_zh` | `postmortem` | `postmortem` | `flash_llm` | 0.95 | 刚才美团终面结束，这是我回忆的问答记录，请帮我分析失分点和值得入库的高价值真题 |
| `nl-postmortem-005` | `train` | `pos_direct_zh` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | 帮我复盘诊脉这份刚出炉的腾讯社招面经，把我的短期薄弱项记下来 |
| `nl-postmortem-006` | `train` | `pos_colloquial_zh` | `postmortem` | `postmortem` | `flash_llm` | 0.95 | 今天上午面完小红书感觉凉了，面试官一直追问我线上故障怎么定位我答得很散，帮我复盘下到底丢分在哪 |
| `nl-postmortem-010` | `train` | `pos_context_zh` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | 这是一场真实大模型应用岗一面的录音转写摘要，请帮我做真面复盘、定位失分项并标记值得收藏的真题 |
| `nl-postmortem-011` | `train` | `pos_context_zh` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | 刚结束一场外企金融科技面试，Behavioral 和 System Design 两题没答到位，帮我复盘诊脉 |
| `nl-postmortem-012` | `train` | `pos_direct_en` | `postmortem` | `postmortem` | `regex_rule` | 1.00 | Help me run an interview postmortem on my Stripe onsite toda |
| `nl-postmortem-021` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | SRE 团队的线上故障 Postmortem 模板通常包含哪些核心章节？ |
| `nl-postmortem-022` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | 什么是 Google 推崇的无指责复盘文化（Blameless Postmortem）？ |
| `nl-postmortem-023` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 敏捷开发里每个 Sprint 结束时的 Retrospective 复盘会一般怎么开？ |
| `nl-postmortem-024` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 我要提交产品反馈：面经导入后列表没有自动刷新 |
| `nl-postmortem-025` | `train` | `neg_casual_chat` | `None` | `None` | `flash_llm_none` | 0.95 | 今天刚面完好累啊，先躺平歇一会儿不想看题 |
| `nl-postmortem-026` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.95 | Explain what a blameless postmortem means in site reliabilit |
| `nl-profile-001` | `train` | `pos_direct_zh` | `profile` | `profile` | `regex_rule` | 1.00 | 帮我做一下背景与项目扫描，把这份简历里的 3 段项目沉淀成结构化项目档案和追问点 |
| `nl-profile-002` | `train` | `pos_direct_zh` | `profile` | `profile` | `vector_prototype` | 0.95 | 请扫描解析我的 GitHub 仓库 https://github.com/acme/order-saga，帮我建立项目档 |
| `nl-profile-003` | `train` | `pos_direct_zh` | `profile` | `profile` | `vector_prototype` | 0.95 | 我刚导出了个人简历文本，帮我做背景扫描提炼架构职责、量化指标并沉淀长期记忆 |
| `nl-profile-004` | `train` | `pos_direct_zh` | `profile` | `profile` | `vector_prototype` | 0.88 | 先核对一下我已有的项目档案，再引导我把新的开源项目链接扫描建档 |
| `nl-profile-005` | `train` | `pos_direct_zh` | `profile` | `profile` | `vector_prototype` | 0.95 | 帮我零表单扫描这段项目经历文字，整理成包含背景、架构、指标和追问点的项目档案 |
| `nl-profile-006` | `train` | `pos_colloquial_zh` | `profile` | `profile` | `flash_llm` | 0.95 | 这是我从 Boss 直聘复制出来的三段工作经历，帮我解析建档顺便标出面试官最爱追问的点 |
| `nl-profile-007` | `train` | `pos_colloquial_zh` | `profile` | `profile` | `regex_rule` | 1.00 | 我本地有个项目代码 ZIP 和简历 PDF，想导入进来做一次背景与项目扫描建立个人档案 |
| `nl-profile-008` | `train` | `pos_colloquial_zh` | `profile` | `profile` | `vector_prototype` | 0.95 | 帮我看看我库里现在有哪些项目档案，然后把我这个新写的 Agent 仓库链接扫进去沉淀好 |
| `nl-profile-009` | `train` | `pos_colloquial_zh` | `profile` | `profile` | `flash_llm` | 0.95 | 刚换赛道准备社招，我把过往经历和开源地址发你，帮我整理成结构化项目档案留给后续拷打用 |
| `nl-profile-010` | `train` | `pos_context_zh` | `profile` | `profile` | `vector_prototype` | 0.90 | 下面是我领英主页导出的两段工程项目介绍，请帮我扫描提取技术栈、个人贡献和高频追问点并建档 |
| `nl-profile-012` | `train` | `pos_direct_en` | `profile` | `profile` | `regex_rule` | 1.00 | Scan my resume and GitHub repo https://github.com/acme/rag-r |
| `nl-profile-021` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Go 语言的 pprof CPU Profile 和 Heap Profile 怎么采样分析性能瓶颈？ |
| `nl-profile-022` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Linux 下 perf 工具和火焰图（Flame Graph）是怎么定位热点函数的？ |
| `nl-profile-023` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 连接我的 GitHub 账号并列出我的私有仓库 |
| `nl-profile-024` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 帮我解绑当前的 GitHub OAuth 授权 |
| `nl-profile-025` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | Spring Boot 里的 application-prod.yml 多环境 Profile 怎么按顺序加载覆盖？ |
| `nl-profile-026` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 帮我看看当前工作区配置里的 GitHub 连接状态 |
| `nl-star-001` | `train` | `pos_direct_zh` | `star` | `star` | `regex_rule` | 1.00 | 帮我用 STAR 法则精修一下这段项目经历，出 30 秒电梯版和 2 分钟深度版 |
| `nl-star-002` | `train` | `pos_direct_zh` | `star` | `star` | `flash_llm` | 0.95 | 对我这段风控引擎重构讲述做一次 STAR 话术手术，把 AI 腔和废话全删掉 |
| `nl-star-003` | `train` | `pos_direct_zh` | `star` | `star` | `regex_rule` | 1.00 | 把下面这段流水账式的项目介绍改写成结论前置的高分 STAR 面试话术 |
| `nl-star-004` | `train` | `pos_direct_zh` | `star` | `star` | `regex_rule` | 1.00 | 帮我精修一下简历里最核心的搜索召回项目话术，顺便预测面试官第一句追问 |
| `nl-star-005` | `train` | `pos_direct_zh` | `star` | `star` | `regex_rule` | 1.00 | 按 STAR 结构打磨我这段跨团队协作经历，把模糊的“我们”拆成我个人的决策 |
| `nl-star-006` | `train` | `pos_colloquial_zh` | `star` | `star` | `flash_llm` | 0.95 | 我每次讲项目都像念流水账，下面是我背的稿子，帮我改成那种面试官一听就眼前一亮的版本 |
| `nl-star-008` | `train` | `pos_colloquial_zh` | `star` | `star` | `flash_llm` | 0.90 | 我准备了一段两分钟项目自我介绍，听起来特别假大空，你帮我大刀阔斧精修一下话术 |
| `nl-star-010` | `train` | `pos_context_zh` | `star` | `star` | `vector_prototype` | 0.84 | 我投的是资深数据产品经理，帮我把下面这个漏斗转化优化项目改写成指标清晰的 STAR 讲述稿 |
| `nl-star-011` | `train` | `pos_context_zh` | `star` | `star` | `flash_llm` | 0.95 | 帮我把这段前端首屏提速的经历改成结论前置的面试口述稿，并给出面试官最可能追问的第一句 |
| `nl-star-012` | `train` | `pos_direct_en` | `star` | `star` | `flash_llm` | 0.97 | Rewrite my distributed cache migration project story in STAR |
| `nl-star-021` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | 什么是 STAR 原则？求职面试里 S、T、A、R 四个字母分别代表什么？ |
| `nl-star-022` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | 数据仓库建模里的 Star Schema 星型模型和雪花模型有什么区别？ |
| `nl-star-023` | `train` | `neg_concept_trap` | `None` | `None` | `flash_llm_none` | 0.97 | 图搜索里的 A*（A-Star）算法启发函数需要满足什么性质才能保证最优解？ |
| `nl-star-024` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 把默认回复改成简洁一点，设置 max_tokens 为 2048 |
| `nl-star-025` | `train` | `neg_casual_chat` | `None` | `None` | `vector_reject` | 1.00 | 你好，在吗 |
| `nl-star-026` | `train` | `neg_concept_trap` | `None` | `None` | `negative_guard` | 0.98 | What is the STAR method in behavioral interviews? |
| `nl-sysdesign-001` | `train` | `pos_direct_zh` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | 带我做一次秒杀系统的系统设计白板推演，严格按四阶段推进 |
| `nl-sysdesign-002` | `train` | `pos_direct_zh` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | 咱们来做系统设计白板演练：设计一个支持千万级用户的短链生成服务 |
| `nl-sysdesign-003` | `train` | `pos_direct_zh` | `sysdesign` | `sysdesign` | `vector_prototype` | 0.95 | 按需求 SLA、QPS 容量估算、核心架构图示和故障降级四阶段推演实时聊天系统 |
| `nl-sysdesign-004` | `train` | `pos_direct_zh` | `sysdesign` | `sysdesign` | `flash_llm` | 0.95 | 我想专项练习系统设计的容量估算阶段，题目是高并发网约车派单系统 |
| `nl-sysdesign-005` | `train` | `pos_direct_zh` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | 做一道高并发架构白板推演题：设计类似 Twitter 的 Feed 流分发系统 |
| `nl-sysdesign-006` | `train` | `pos_colloquial_zh` | `sysdesign` | `sysdesign` | `flash_llm` | 0.95 | 系统设计一直是我的软肋，带我一步步从澄清 SLA 和算 QPS 开始设计分布式限流器吧 |
| `nl-sysdesign-007` | `train` | `pos_colloquial_zh` | `sysdesign` | `sysdesign` | `flash_llm` | 0.95 | 咱们在白板上完整推演一遍支付对账平台怎么设计，包含架构图和容灾演进 |
| `nl-sysdesign-008` | `train` | `pos_colloquial_zh` | `sysdesign` | `sysdesign` | `flash_llm` | 0.98 | 假装现在是系统设计轮，出个实时弹幕系统让我按四步法跟着你一起把架构搭出来 |
| `nl-sysdesign-010` | `train` | `pos_context_zh` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | 帮我按工业级四阶段系统设计流程，演练如何设计一个大文件分片上传与 CDN 分发系统 |
| `nl-sysdesign-011` | `train` | `pos_context_zh` | `sysdesign` | `sysdesign` | `vector_prototype` | 0.91 | 想练练白板架构题，题目选在线协同文档编辑器，先从一致性 SLA 和存储估算开始 |
| `nl-sysdesign-012` | `train` | `pos_direct_en` | `sysdesign` | `sysdesign` | `regex_rule` | 1.00 | Walk me through a 4-phase system design whiteboard session f |
| `nl-sysdesign-021` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 分布式系统里的 CAP 定理和 PACELC 定理分别是什么意思？ |
| `nl-sysdesign-022` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 什么是高可用架构里的 4 个 9 和 5 个 9？一年分别允许停机多久？ |
| `nl-sysdesign-023` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 一致性哈希为什么引入虚拟节点？能彻底解决数据倾斜吗？ |
| `nl-sysdesign-024` | `train` | `neg_config_control` | `None` | `None` | `config_control_guard` | 0.98 | 把能力维度里系统设计的目标分调到 4.5、权重改成 30% |
| `nl-sysdesign-025` | `train` | `neg_concept_trap` | `None` | `None` | `vector_reject` | 1.00 | 微服务架构中熔断器三态切换（Closed/Open/Half-Open）原理是什么？ |
| `nl-sysdesign-026` | `train` | `neg_config_control` | `None` | `None` | `flash_llm_none` | 0.95 | 把知识库里的系统设计文档打上架构标签 |
