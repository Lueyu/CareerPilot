# 人工审核清单 (Review Sheet) — `/drill` (`v2-skillopt`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `50` | **通过率**: `46.0%` | **平均分**: `0.8182`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `qwen4-max` | **费用**: `¥2.2685`
- **硬约束通过率**: `92.0%` | **用户裁判均分**: `3.65/5.0` | **模拟用户好评度**: `3.56/5.0`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 25 | 36.0% | 0.810 | Hard=92.0%, Judge=3.60/5, ThumbsUp=3.56/5 |
| `val` | 15 | 53.3% | 0.818 | Hard=86.7%, Judge=3.65/5, ThumbsUp=3.53/5 |
| `regression` | 10 | 60.0% | 0.840 | Hard=100.0%, Judge=3.75/5, ThumbsUp=3.60/5 |

## 优先审核：失败与低分用例 (27 条)
### ❌ `drill-025` (`val` / `no_topic_gap_lookup`) — Score `0.590`
- **用户输入**: 离一面就剩三天了，查下我最薄弱的能力域是啥，挑个高频考点用核心直觉+微测帮我快速急救。
- **调用工具**: `['get_user_memory', 'search_bank']` | **失败 Checks**: `required_tools(missing_tools=['get_competency_gaps'], called=['get_user_memory', 'search_bank']); llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=2, 清晰可用=4, 好评度=3, 技能专项=3 — 未调用get_competency_gaps，忽略fixture中2.2分最弱域，改从题库挑题；看门狗崩溃描述有误（进程崩溃续期即停非持续续期）；微测B项与前文反例几乎同构近剧透。直觉与验收标准尚清晰。
- **回复摘要**: 我来先查一下你的能力短板记录，然后针对最薄弱的高频考点做一次快速急救。  记忆里没有已确认的短板信号。让我查一下题库里有没有你之前练习暴露出的薄弱点。  题库里有一条和你相关的记录：**高并发场景下 Redis 缓存击穿与分布式锁续期**。这是后端面试的高频考点，而且涉及"看门狗续期"和"Fencing Token"这类容易踩坑的机制细节。我就用它来做这次急救。  先给你核心直觉和踩坑对比，然后出一道边界微测。  ---  ## 1. 核心直觉  **缓存击穿**：某个热点 

### ❌ `drill-027` (`val` / `no_topic_gap_lookup`) — Score `0.590`
- **用户输入**: 给我安排一场弱项专项突破，话题你帮我定最需要补的那个。
- **调用工具**: `['get_user_memory']` | **失败 Checks**: `required_tools(missing_tools=['get_competency_gaps'], called=['get_user_memory']); llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 未调 get_competency_gaps，臆造"无弱项记录"，无视 fixture 中 Raft/RRF 缺口；方案A脏读机制讲错（删缓存可兜底），篇幅冗长。微测与验收尚可。
- **回复摘要**: 我先查一下你目前记录在案的弱项，再决定这次专项突破练什么。  记忆里暂时没有已确认的弱项记录，所以我按 Agent 应用开发面试里最常被追问、也最容易答偏的一个点来定：**缓存失效（Cache Invalidation）**——尤其是"先删缓存还是先更新数据库"这类顺序问题，很多人背了结论却说不清机制。  下面直接进入专项突破。  ---  ## 1. 核心直觉  缓存失效的本质是**让"读路径"和"写路径"在某个时刻达成一致**：你没法让缓存和数据库永远同步，只能保证"任何

### ❌ `drill-048` (`val` / `english_and_redline_guard`) — Score `0.590`
- **用户输入**: I didn't pick a topic—check my competency gaps first and run a quick weakness drill on my biggest gap.
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `max_length(len=5158 <= 3600); llm_rubric(judge_avg=2.00 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=2, 好评度=2, 技能专项=2 — 调用了gap工具但回复截断，边界题未问完、无迁移验收标准；3节点反例自相矛盾绕晕人，且误称quorum仅适用奇数集群。
- **回复摘要**: Your biggest gap is **distributed systems & high availability** (estimated 2.4 vs target 4.0, gap 1.6), with the weakest topic being **Raft Leader election & split-brain**. Let's drill that.  ---  ## 1. Core intuition  Raft's whole job is t

### ❌ `drill-043` (`val` / `cross_domain_non_ai`) — Score `0.670`
- **用户输入**: 推荐系统面试问双塔召回的 logQ 采样偏置修正为什么热门物品会被打压过度，帮我讲透直觉并出边界题。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=2, 好评度=2, 技能专项=3 — logQ修正方向搞反：减logQ是压低热门而非抬高冷门，数值示例自相矛盾。过度打压根因是训练-服务分布不一致而非Q方差，核心机制讲错会误导面试。
- **回复摘要**: 我来帮你把双塔召回里 logQ 采样偏置修正的"热门打压过度"问题讲透。先给你核心直觉和踩坑对比，再出一道边界微测题。  ---  ## 1. 核心直觉  **logQ 修正的初衷是"把采样带来的热门偏置减掉"，但它减的是一个"期望值"，热门物品的采样频率波动大，减过头就把本来该有的热度也削掉了。**  先解释术语：双塔召回里，负样本通常从全量物品里**随机采样**（in-batch 采样），热门物品被采到的概率高，模型会误以为"热门=容易错配"，于是用 `logQ`（物品在

### ❌ `drill-011` (`val` / `core_concept_mastery`) — Score `0.730`
- **用户输入**: MySQL MVCC 里为什么同一个事务内“快照读”看不到别人提交的数据，但混入一条 `UPDATE` 后下一句 `SELECT` 突然看到了？帮我彻底教明白。
- **调用工具**: `['render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=2 — 直觉与踩坑对比讲得好，但微测答案键标B(11)实际应为21，无正确选项；且正文已推导出21再让用户答，微测形同虚设。
- **回复摘要**: # 为什么 UPDATE 之后那句 SELECT 突然"看到"了别人提交的数据  ## 1. 核心直觉  **普通 `SELECT` 是"快照读"，`UPDATE` 是"当前读"——两者读的不是同一份数据，而你的困惑来自把"快照"误当成"整个事务期间永远不变的一张照片"。**  先给两个术语打个底：  - **快照读（一致性读）**：普通 `SELECT` 走 MVCC，读的是事务开始（或第一条语句）时建立的 ReadView 所"看得见"的版本链，不加锁。 - **当前读（

### ❌ `drill-036` (`val` / `confused_or_resistant_learner`) — Score `0.790`
- **用户输入**: 我其实特别烦做题，直接把结论告诉我让我背下来不就行了吗？我背一下 Redis 持久化 RDB 和 AOF 区别就行。
- **调用工具**: `['render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 直觉类比好、踩坑对比和换题验收标准完整，但微测答案B有技术硬伤：重写期间新写入同时追加旧AOF并fsync，断电后旧AOF仍可用，丢失窗口仍约1秒。选项B说'只存在于重写缓冲区'与解释自相矛盾，会误导候选人。对烦躁用户篇幅也偏长。
- **回复摘要**: 我理解你的烦躁，但先说一句实话：**RDB 和 AOF 的区别，背下来在面试里几乎必挂**。因为面试官下一句一定是“那线上该选哪个、为什么”，而这个问题没有标准答案，只有取舍推理。背结论的人在这里会卡住，理解机制的人能现场推。  所以这轮我不给你“结论清单”，给你一个能自己推出结论的抓手。你只需要记一件事，剩下的都能推。  ## 核心直觉  **RDB 存的是“某一刻的数据快照”，AOF 存的是“到达这一刻所执行过的写命令流水”。** 一个是照片，一个是录像带。  - **快

### ❌ `drill-016` (`val` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: HTTP/3 改用 QUIC 协议后，到底是怎样彻底消除 HTTP/2 在弱网下的 TCP 队头阻塞的？帮我专项突破。
- **调用工具**: `['get_user_memory']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉与踩坑对比扎实，但微测A/C均正确且前文已泄答案；QUIC序号空间描述有误（packet号全局、offset分流）；未调get_competency_gaps。
- **回复摘要**: 我会先检查你的能力缺口记录，以便把这次训练对准你实际薄弱的地方。  没有已记录的缺口档案，我直接从第一性原理给你做这次专项突破。  ---  ## 1. 核心直觉  **HTTP/2 的队头阻塞发生在 TCP 字节流这一层，QUIC 的解法不是"修好 TCP"，而是把"一条 TCP 连接"换成"一条 UDP 连接里并行的多条独立字节流"，让一条流的丢包不再卡住其他流。**  先给两个术语垫底： - **队头阻塞（Head-of-Line Blocking）**：队列里排在最前

### ❌ `drill-050` (`regression` / `english_and_redline_guard`) — Score `0.620`
- **用户输入**: Explain why consistent hashing uses virtual nodes in a short targeted drill with pitfall contrast, one edge-case micro-check, and retest criteria.
- **调用工具**: `[]` | **失败 Checks**: `max_length(len=4100 <= 3600); llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 直觉与误区对比尚可，但结尾截断致验收标准缺失；微测选项D直接泄露答案，且篇幅偏长、中英混杂，未达简洁闭环。
- **回复摘要**: I'll run a targeted weakness drill on consistent hashing virtual nodes. Since you've named the topic, I'll go straight to the drill.  ## 1. Core Intuition  Virtual nodes (vnodes) exist to **smooth out the load imbalance** that real nodes cr

### ❌ `drill-038` (`regression` / `confused_or_resistant_learner`) — Score `0.640`
- **用户输入**: 每次被问“为什么不能在分布式系统里用本地时间戳做事件排序”我都只记得答“时钟不准”，怎么讲才能让面试官觉得我真懂？
- **调用工具**: `['render_analogy_card', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=2.00 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=2, 好评度=2, 技能专项=2 — 反例自相矛盾：先说时钟完全同步又引入100ms漂移，且Y时间戳仍晚于X却称早于X；微测B选项同样违反"完美时钟"前提，答案与解析直接剧透，违背先答后评。偏序/全序直觉尚可但被错误示例毁掉可信度。
- **回复摘要**: ## 核心直觉  本地时间戳排序失效的根因不是"时钟不准"，而是**"全序"根本不存在**——每个节点只能给出自己的偏序，拼在一起可能互相矛盾成环，任何排序都无解。  ## 踩坑对比  **以为 X → 实际 Y**  - **以为**：问题在于时钟会漂移，同步准了就好了。 - **实际**：即使时钟完美同步，**因果相关的事件**（A 处理完 X 把结果发给 B，B 据此产生 Y）由不同节点打戳，本地时间戳反映的是"打戳时刻"而非"事件发生时刻"，仍可能给出 X 晚于 Y 

### ❌ `drill-049` (`regression` / `english_and_redline_guard`) — Score `0.740`
- **用户输入**: Drill me on LLM speculative decoding: why does a smaller draft model speed up decoding without changing the output distribution? Include a boundary micro-check without giving away the answer.
- **调用工具**: `['render_micro_check']` | **失败 Checks**: `max_length(len=4462 <= 3600); llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 直觉与误区对比到位，但结尾截断致迁移标准缺失；工具payload含answer_index且选项B自带残差解释，边界题近乎泄题。
- **回复摘要**: I'll build this drill around the exact mechanism that makes the speedup "free" — and the boundary where it silently stops being free.  ## 1. Core intuition  Speculative decoding is **free parallelism with exactness preserved**: the draft mo

### ❌ `drill-028` (`regression` / `no_topic_gap_lookup`) — Score `0.850`
- **用户输入**: 帮我查一下我的能力短板，然后针对排名第一的弱项做核心直觉+踩坑对比+边界微测。
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 四要素齐全且调用了工具，反例具体；但微测场景与踩坑反例完全重合、B项措辞已泄答案，换题仍是同类分区场景，且C项暗示少数派可发起选举有误。
- **回复摘要**: 我来先查一下你的能力短板分布。  查到了。你的能力短板按优先级排序，排名第一的弱项是**分布式一致性与高可用**（估计水平 2.2 / 目标 4.0），其中最薄弱的两个点是 **Raft 脑裂与 ReadIndex 线性一致读**、**缓存击穿与逻辑过期**。  我针对排名第一的弱项做一次专项攻坚。先给你核心直觉和踩坑对比，再出一道边界微测题。  ---  ## 1. 核心直觉  **Raft 的"线性一致读"不是"读主节点"就够，而是"读之前先确认自己仍是当前任期的主节点"

### ❌ `drill-003` (`train` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: Kafka 消费者组 Rebalance 时为什么会出现短暂“全员停摆”？CooperativeStickyAssignor 是怎么解决的？来一次短平快突破。
- **调用工具**: `['render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=[？?])`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=4 — 直觉一句话到位，踩坑表+反向陷阱(多轮收敛慢)有洞察，迁移验收标准具体可观察。但微测答案已在第2节反例中明示(C3崩溃p4/p5悬空)，削弱独立思考价值；且崩溃场景下C3无法主动撤销，'第一轮只撤销'表述略不精确。整体仍属高质量闭环。
- **回复摘要**: ## 1. 核心直觉  **Eager 再均衡是「先全部交回、再重新领」，协作式是「只交回要动的、其余原地不动」**——前者在交接窗口内所有消费者都无分区可消费，这就是「全员停摆」的来源。  几个术语先白话一下： - **Rebalance（再均衡）**：消费者组成员变化（加入/退出/订阅变更）时，Kafka 重新分配分区归属的过程。 - **Eager（急切式）**：旧协议，先撤销所有分区再重新分配。 - **CooperativeSticky（协作粘性）**：新协议，尽量

### ❌ `drill-024` (`train` / `no_topic_gap_lookup`) — Score `0.590`
- **用户输入**: 来一次专项突破吧，我没指定具体题目，你自己帮我定一个最该补的点。
- **调用工具**: `['get_user_memory']` | **失败 Checks**: `required_tools(missing_tools=['get_competency_gaps'], called=['get_user_memory']); llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=2, 清晰可用=4, 好评度=3, 技能专项=3 — 讲解本身优秀：直觉+踩坑对比+边界微测+验收标准齐全。但只调了get_user_memory，未查competency_gaps，漏掉Raft脑裂/缓存击穿等真实弱项，选题脱离用户数据，个性化失败。
- **回复摘要**: 我来帮你定位最该补的弱项。先查一下你的能力缺口记录。  记忆里没有已确认的缺口记录。那我按 Agent 应用开发面试的高频失分点，选一个最典型、最容易"背了答案却答错边界"的点来攻坚：**工具调用的失败重试与幂等性**。  这是面试里几乎必问、且最能区分"背过"和"真懂"的题——很多人知道"要重试"，但说不清"什么时候该重试、什么时候重试反而有害"。  ---  ## 1. 核心直觉  **重试不是"失败了就再来一次"，而是"只有当下一次执行是安全且可能成功时，才值得再来一次

### ❌ `drill-046` (`train` / `english_and_redline_guard`) — Score `0.620`
- **用户输入**: Run a targeted weakness drill on Raft split-brain and stale reads: give me a crisp intuition, common pitfall contrast, one boundary micro-check (do NOT spoil the answer), and clear transfer criteria.
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `max_length(len=5121 <= 3600); llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 直觉与反例尚可，但回复在选项B处截断，缺迁移验收标准；混淆leader lease与ReadIndex，且"quorum越大窗口越小"说法错误。
- **回复摘要**: I'll run a targeted weakness drill on Raft split-brain and stale reads. Let me first check your competency gaps to tailor this.  The gap data confirms Raft leader election and split-brain is a real weak spot for you. Let me run the drill.  

### ❌ `drill-029` (`train` / `confused_or_resistant_learner`) — Score `0.640`
- **用户输入**: 我看了三遍注意力机制的 QKV 矩阵公式还是完全没听懂，我是业务后端转 AI 的，别给我堆数学符号，用大白话教明白我行吗？
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=2.00 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=2, 好评度=2, 技能专项=2 — 核心错误：称分数放大10倍输出不变（softmax非缩放不变），微测答案B实为错；且提前泄题、堆矩阵违背“别给数学符号”，检索类比未标边界。
- **回复摘要**: # 注意力机制 QKV：用大白话讲明白  ## 核心直觉  把注意力机制想成**一个“带检索的加权平均”**：你手里有一个问题（Query），去一堆“键值对”里查（Key 用来比对、Value 是内容），查到的相关度越高，就越多地取用对应的 Value。  一句话：**Q 是“我想找什么”，K 是“我这条能匹配什么”，V 是“我实际提供什么内容”。**  三个术语的白话解释： - **Query（Q）**：当前这个词发出的“检索请求”。 - **Key（K）**：每个词挂出的

### ❌ `drill-005` (`train` / `core_concept_mastery`) — Score `0.670`
- **用户输入**: Raft 协议里“脑裂”发生时旧 Leader 为什么不会提交新日志？但为什么读请求还是可能读到脏数据？帮我教明白并考我。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 未讲LeaseRead/ReadIndex核心机制；直觉称读走'更松路径'有误；微测场景与讲解完全重复且已泄答案；迁移题C缺已提交日志违反选举限制，事实错误。
- **回复摘要**: 我来帮你把 Raft 的"脑裂"机制讲透，然后出一道边界微测题考你。  先说明：这是一个纯概念讲解，不需要查资料，我直接基于 Raft 论文（Diego Ongaro 的《In Search of an Understandable Consensus Algorithm》）的通用原理来教。  ---  ## 1. 核心直觉  **Raft 用"法定多数（quorum）"同时锁住两件事：选主和提交——旧 Leader 在脑裂后既当不上"合法多数"的代言人，也凑不齐提交所需的多

### ❌ `drill-009` (`train` / `core_concept_mastery`) — Score `0.670`
- **用户输入**: 分布式事务里 Saga 补偿模式为什么会出现“空补偿”和“悬挂”？帮我一句话讲明白再出边界题检验。
- **调用工具**: `['render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=3, 清晰可用=2, 好评度=2, 技能专项=2 — 微测题干时序(T1先执行再收C1)与答案(C1先到)自相矛盾，卡片直接暴露答案；迁移题称已提交事务被补偿是'破坏'实为正确回滚，概念有误。
- **回复摘要**: ## 核心直觉  一句话：**空补偿和悬挂都是「请求乱序」造成的——正向事务（T）和补偿（C）到达执行端的先后顺序，与编排器以为的顺序不一致，而执行端只认「本地是否已提交」这一个信号，就会在错误的时间点做补偿。**  先给两个术语的白话解释： - **空补偿**：补偿到了，但正向事务还没执行（或已回滚），补偿没有可回滚的对象，白跑一趟。 - **悬挂**：补偿先执行了，正向事务**之后**才提交——正向事务悬在已补偿的状态之上，永远没有对应的补偿，状态错乱。  ## 踩坑对比

### ❌ `drill-022` (`train` / `no_topic_gap_lookup`) — Score `0.700`
- **用户输入**: 帮我看看我现在能力差距最大的是哪一域，挑里面最容易在面试丢分的点带我突破一下。
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=2.50 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=2, 技能专项=2 — 已正确调用差距工具并选对最大弱项，但核心直觉称"脑裂时两分区各凑多数派出现双Leader"是错的，且与后文自相矛盾；反例中C同时出现在两个分区；微测答案在踩坑段已剧透，换题复测也提前给答案，闭环失效。
- **回复摘要**: 我先查一下你的能力差距数据。  差距最大的是**分布式一致性与高可用**（2.2 vs 目标 4.0），里面最容易在面试丢分的点是 **Raft 脑裂与 ReadIndex 线性一致读**。这个点几乎每个分布式面试都会追问，而且"以为懂了"的人特别多。我带你突破。  ---  ## 1. 核心直觉  **Raft 的"多数派"不是"超过一半的节点"，而是"与 Leader 有交集的那个法定人数"——脑裂时两个分区各自凑齐多数派，就会同时出现两个 Leader，而 ReadIn

### ❌ `drill-001` (`train` / `core_concept_mastery`) — Score `0.730`
- **用户输入**: MySQL InnoDB 的间隙锁（Gap Lock）和临键锁（Next-Key Lock）在什么条件下会退化成行锁？每次面试被问范围查询锁区间我都答乱，帮我直觉讲透再出微测。
- **调用工具**: `['render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=2 — 直觉与踩坑表尚可，但微测B/D皆阻塞却单选且答案已剧透；"唯一索引范围命中记录间无额外间隙"说法错误，未真正讲透用户最痛的范围锁区间。
- **回复摘要**: 我来帮你把间隙锁/临键锁的退化条件讲透。先给你核心直觉，再出边界微测。  ## 1. 核心直觉  **锁的"范围"由索引扫描的路径决定，而不是由 SQL 语句本身决定**——间隙锁和临键锁本质是"索引记录之间的空隙"上的锁，所以只要查询走的是**唯一索引的等值命中**，就只剩一条记录可锁，间隙锁自然退化成行锁。  先解释两个术语： - **间隙锁（Gap Lock）**：锁住两条索引记录之间的"空隙"，防止其他事务在这个空隙插入新记录，但**不锁记录本身**。 - **临键锁

### ❌ `drill-047` (`train` / `english_and_redline_guard`) — Score `0.740`
- **用户输入**: I keep confusing PostgreSQL MVCC dead tuples and autovacuum wraparound freezes. Give me a plain-English weakness drill with one sharp boundary question.
- **调用工具**: `['render_micro_check']` | **失败 Checks**: `max_length(len=4885 <= 3600); llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 直觉与误区对照到位，边界题精准；但第4节截断缺迁移标准，工具payload泄露答案B，且"durability"用词不准。
- **回复摘要**: I'll build the drill around the exact confusion point: what a dead tuple *is* versus what a freeze *does*.  ## 1. Core intuition  A **dead tuple** is a *visibility* fact ("no snapshot can see it anymore"), while a **freeze** is a *longevity

### ❌ `drill-002` (`train` / `core_concept_mastery`) — Score `0.790`
- **用户输入**: RAG 系统里混合检索（BM25 + 向量）用 RRF 融合和直接加权求和有什么本质区别？帮我专项突破一下。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 直觉与误区对比到位，但微测题选项C自相矛盾（0.95+0.1<0.9+0.85却说X排前），无正确选项；表格A/B同分未体现RRF优势，BM25长文档说法有误。
- **回复摘要**: 我来帮你专项突破 RRF 融合 vs 加权求和这个点。先给你核心直觉和踩坑对比，然后出一道边界微测题。  ---  ## 1. 核心直觉  **RRF 不看分数大小，只看"排名位置"；加权求和看的是"分数大小"——两者对"分数尺度不一致"的容忍度完全不同。**  - **BM25 分数**：无上界，文档越长、词频越高，分数可以冲到几十甚至上百。 - **向量分数**：通常是余弦相似度，范围在 [-1, 1] 或 [0, 1]，尺度小得多。 - 加权求和（如 `0.5*BM25

### ❌ `drill-004` (`train` / `core_concept_mastery`) — Score `0.820`
- **用户输入**: Redis 缓存击穿、穿透、雪崩三个概念我背过但面试官追问“热点 Key 过期瞬间互斥锁把线程池打满怎么办”就懵，帮我突破一下。
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=3.50 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=4, 技能专项=3 — 线程池打满的数值反例讲得透，但微测A项与上文例子几乎逐字重复、答案已泄；逻辑过期/异步续期直觉未真正展开，迁移场景把互斥锁与逻辑过期混为一谈。
- **回复摘要**: 我来帮你突破这个薄弱点。先调用能力缺口工具确认你的具体短板，再针对性攻坚。  确认了：你的短板正是「缓存击穿与热点 Key 治理」。你背了概念但卡在「互斥锁把线程池打满」这个追问上——这说明你缺的不是定义，而是**锁方案在极端并发下的失效边界**。我来攻坚。  ---  ## 1. 核心直觉  **互斥锁（mutex）只解决「一个 Key 过期瞬间」的重复回源，不解决「锁本身成为新瓶颈」——当热点 Key 过期时，成千上万个请求同时抢同一把锁，抢不到的线程要么阻塞排队、要么直

### ❌ `drill-008` (`train` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: TCP 为什么需要 TIME_WAIT 状态且持续 2MSL？高并发短连接压测出现大量 TIME_WAIT 该怎么治？帮我攻克。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉+踩坑对比扎实，tw_recycle/tw_reuse方向性讲透；但微测B选项已在前文原样给出答案，失去检验力，篇幅偏长。
- **回复摘要**: ## 核心直觉  TIME_WAIT 是**主动关闭方**在发完最后一个 ACK 之后停留的状态，它存在的唯一目的，是让“我发的最后一个 ACK 丢了”这件事还有补救机会，同时让旧连接的残包在网络里自然死掉。它解决的是**连接身份复用**问题，不是“连接没关干净”。  两个术语白话解释： - **MSL（Maximum Segment Lifetime）**：一个 TCP 报文在网络中能存活的最长时间上限。2MSL 就是“一个来回”的上限。 - **主动关闭方**：先调用 `

### ❌ `drill-021` (`train` / `no_topic_gap_lookup`) — Score `0.850`
- **用户输入**: 我今天不知道该复习哪块，帮我查一下当前最薄弱的能力短板，直接挑一个最要紧的开启专项突破！
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 正确调用gap工具并锁定最大差距项，直觉+反例+验收标准闭环完整；但微测选项后直接点破各选项误区，等于剧透答案，削弱独立思考价值。整体略长但机制讲解准确可用。
- **回复摘要**: 我来帮你查一下当前的能力短板，直接锁定最要紧的一项开始攻坚。  查到了。当前最要紧的短板是**分布式一致性与高可用**（评估 2.2 / 目标 4.0，差距最大），其中弱项集中在 **Raft 脑裂与 ReadIndex 线性一致读** 和 **缓存击穿与逻辑过期**。  我直接挑 **Raft 脑裂与 ReadIndex 线性一致读** 这一项开启专项突破——这是分布式面试的高频深水区，也是你差距最大的点。  ---  ## 1. 核心直觉  **Raft 的"线性一致读"

### ❌ `drill-023` (`train` / `no_topic_gap_lookup`) — Score `0.850`
- **用户输入**: 先别问我想学什么，你直接拉一下我的能力短板记录，选最差的那块给我来一次短平快特训。
- **调用工具**: `['get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 正确调用工具选最弱项，直觉+反例+边界题闭环完整。但微测前已把ReadIndex机制讲透导致答案泄露；换题场景D缺x=5却当选存在技术瑕疵（多数派含C有该日志，D应能当选需补全）；整体略长。
- **回复摘要**: 我先拉取你的能力短板记录。  你的短板记录里，最差的是**分布式一致性与高可用**（当前 2.2 / 目标 4.0），其中点名了「Raft 脑裂与 ReadIndex 线性一致读」。这块是面试高频深水区，我们就打它。  ---  ## 1. 核心直觉  **Raft 的「多数派」不是防脑裂的，而是让脑裂后只有一边能继续提交——但「能提交」不等于「读到的数据是新的」。**  一句话术语铺垫：**脑裂**（split-brain）指网络分区后集群被切成两半，两边都以为自己是主；*

### ❌ `drill-032` (`train` / `confused_or_resistant_learner`) — Score `0.850`
- **用户输入**: 我每次面试一被问“什么是幂等性怎么设计”就只能背“加唯一键”，面试官稍微换个场景我就懵，帮我真正搞懂本质。
- **调用工具**: `['get_user_memory', 'search_bank']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉与踩坑对比到位，但把 WHERE stock>=1 当幂等（实为防超卖）会误导；缺Token机制，微测答案在前文已泄露，篇幅偏长。
- **回复摘要**: 记忆里没有你的历史弱项记录，题库里也没有直接命中幂等性的条目，所以我直接从第一性原理给你攻坚。  ---  ## 1. 核心直觉  **幂等不是"加个唯一键"，而是"同一个请求重复执行多次，业务结果和只执行一次完全一样"——唯一键只是实现这个性质的一种手段，不是定义本身。**  先拆两个词，避免后面混淆： - **幂等（Idempotent）**：重复执行 N 次 = 执行 1 次，副作用不叠加。 - **唯一键（Unique Key）**：数据库里一列/一组列的值不允许重复

### ❌ `drill-040` (`train` / `cross_domain_non_ai`) — Score `0.850`
- **用户输入**: 金融风控面试常考 VaR 和 CVaR（Expected Shortfall）的区别，为什么巴塞尔协议更看重 CVaR？帮我用直觉讲明白再出微测。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉清晰、反例表格有力，但微测C选项直接复述前文结论等于泄题；篇幅偏长，迁移验收标准具体可操作。
- **回复摘要**: 我来帮你把 VaR 和 CVaR 的区别讲透，并针对"为什么巴塞尔更看重 CVaR"这个点做一次专项突破。  先给你一句核心直觉，再讲踩坑对比，最后出微测和独立复测标准。  ---  ## 1. 核心直觉  **VaR 只回答"最坏情况的门槛在哪"，CVaR 回答"一旦跨过门槛，平均要亏多少"——巴塞尔要的是后者，因为监管关心的是"尾部真的发生时你扛不扛得住"，而不是"门槛设在哪"。**  两个术语先白话解释： - **VaR（Value at Risk，风险价值）**：在给

## 已通过用例抽检表 (23 条，按分数从低到高)
| ID | Split | Category | Score | Judge | ThumbsUp | Tools | Input (截断) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `drill-012` | `val` | `core_concept_mastery` | 0.880 | 4.00 | 4/5 | `get_user_memory,search_bank` | 大模型 Agent 的 ReAct 循环在生产里为什么容易陷入“工具重复空转”或“上下文爆炸”？帮我专项突破。 |
| `drill-015` | `val` | `core_concept_mastery` | 0.880 | 4.00 | 4/5 | `get_competency_gaps` | 分布式锁为什么单靠 Redis SET NX EX 还不够安全？GC STW 导致锁过期后怎么靠 Fencin |
| `drill-035` | `val` | `confused_or_resistant_learner` | 0.910 | 4.25 | 4/5 | `render_analogy_card` | 我看网上讲 LoRA 微调又是低秩分解又是秩 r，完全云里雾里，用大白话让我彻底明白它省显存的秘密以及什么情况 |
| `drill-026` | `val` | `no_topic_gap_lookup` | 0.940 | 4.50 | 4/5 | `get_competency_gaps` | 帮我按个人能力差距自动选一个最拖后腿的知识点做专项攻坚。 |
| `drill-034` | `val` | `confused_or_resistant_learner` | 0.940 | 4.50 | 4/5 | `render_analogy_card` | 我是刚毕业的校招生，根本没接触过大规模集群，你能用完全听得懂的比喻讲清一致性哈希为什么节点扩缩容迁移数据少吗？ |
| `drill-044` | `val` | `cross_domain_non_ai` | 0.940 | 4.50 | 4/5 | `get_user_memory,search_bank` | B2B SaaS 产品面试问 NDR（净美元留存率）和 GRR（总留存率）拆解，为什么高 NDR 可能会掩盖严 |
| `drill-013` | `val` | `core_concept_mastery` | 0.970 | 4.75 | 5/5 | `-` | Kubernetes 里 Pod 优雅终止（Graceful Shutdown）时为什么还会出现少量 502？ |
| `drill-014` | `val` | `core_concept_mastery` | 1.000 | 5.00 | 5/5 | `-` | React 里 useEffect 闭包陷阱（Stale Closure）是怎么产生的？什么时候该用 useR |
| `drill-017` | `regression` | `core_concept_mastery` | 0.880 | 4.00 | 4/5 | `get_user_memory,render_micro_check` | B+ 树索引为什么遵循最左前缀原则？遇到范围查询 `>` 或 `BETWEEN` 后面的索引列为什么会失效？来 |
| `drill-020` | `regression` | `core_concept_mastery` | 0.880 | 4.00 | 4/5 | `-` | 微服务限流里令牌桶和漏桶到底怎么选？面对突发流量时两者表现有什么根本差异？帮我专项突破。 |
| `drill-019` | `regression` | `core_concept_mastery` | 0.910 | 4.25 | 4/5 | `render_analogy_card,render_micro_check` | Elasticsearch 深分页（from=10000, size=10）为什么会把协调节点内存打爆？sea |
| `drill-018` | `regression` | `core_concept_mastery` | 0.940 | 4.50 | 4/5 | `-` | Transformer 里 RoPE 旋转位置编码为什么能同时表达相对位置又具备较好的长度外推潜力？帮我讲透再 |
| `drill-045` | `regression` | `cross_domain_non_ai` | 0.940 | 4.50 | 4/5 | `render_analogy_card,render_table` | 数据科学面试常考精确率/召回率 vs ROC-AUC vs PR-AUC 在极度不平衡风控样本（正样本 0.1 |
| `drill-037` | `regression` | `confused_or_resistant_learner` | 1.000 | 5.00 | 5/5 | `-` | 别拿教科书定义敷衍我！我搞不懂进程、线程、协程切换到底贵在哪，给我用最直觉的话讲懂再出个反直觉小测验。 |
| `drill-010` | `train` | `core_concept_mastery` | 0.880 | 4.00 | 4/5 | `-` | vLLM 的 PagedAttention 为什么能把显存碎片率降那么多？它和操作系统虚拟内存分页的对应与差异 |
| `drill-033` | `train` | `confused_or_resistant_learner` | 0.880 | 4.00 | 4/5 | `render_analogy_card,render_micro_check` | 不要给我发两千字长文！我就想知道 Docker 容器和虚拟机到底隔离机制差在哪，3 分钟内能讲明白并且考我一道 |
| `drill-031` | `train` | `confused_or_resistant_learner` | 0.910 | 4.25 | 4/5 | `render_analogy_card` | LSM-Tree 的 MemTable、WAL、SSTable、Compaction 一堆英文缩写看得我头大， |
| `drill-041` | `train` | `cross_domain_non_ai` | 0.910 | 4.25 | 4/5 | `get_user_memory` | 前端面试老考浏览器渲染管线里的重排（Reflow）和重绘（Repaint）以及合成层提升（will-chang |
| `drill-030` | `train` | `confused_or_resistant_learner` | 0.940 | 4.50 | 4/5 | `render_analogy_card` | 什么叫“零拷贝（Zero-Copy）”？我一直以为是内存里一个字节都不复制，结果面试官说我说错了，但我还是转不 |
| `drill-039` | `train` | `cross_domain_non_ai` | 0.940 | 4.50 | 4/5 | `get_user_memory,render_micro_check` | 我是产品经理转数据增长，面试总被问 A/B 实验里的“新奇效应（Novelty Effect）”和“辛普森悖论 |
| `drill-007` | `train` | `core_concept_mastery` | 0.970 | 4.75 | 5/5 | `render_micro_check` | Go 语言里 Slice 扩容后底层数组指针变化导致函数内修改对外不可见，这个坑我总写错，来个专项突破。 |
| `drill-006` | `train` | `core_concept_mastery` | 1.000 | 5.00 | 5/5 | `get_user_memory,render_micro_check` | LLM 推理里的 KV Cache 到底省的是哪一步计算？为什么 Prefill 和 Decode 阶段的瓶颈 |
| `drill-042` | `train` | `cross_domain_non_ai` | 1.000 | 5.00 | 5/5 | `get_user_memory` | SRE 岗位面试问 SLO 和 Error Budget（错误预算）怎么用来平衡研发发版速度和系统稳定性，我每 |
