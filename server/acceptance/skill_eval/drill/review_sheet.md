# 人工审核清单 (Review Sheet) — `/drill` (`v1-baseline`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `50` | **通过率**: `12.0%` | **平均分**: `0.7278`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `qwen4-max` | **费用**: `¥3.1238`
- **硬约束通过率**: `58.0%` | **用户裁判均分**: `3.45/5.0` | **模拟用户好评度**: `3.54/5.0`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 25 | 16.0% | 0.738 | Hard=60.0%, Judge=3.55/5, ThumbsUp=3.64/5 |
| `val` | 15 | 6.7% | 0.674 | Hard=40.0%, Judge=3.20/5, ThumbsUp=3.27/5 |
| `regression` | 10 | 10.0% | 0.783 | Hard=80.0%, Judge=3.58/5, ThumbsUp=3.70/5 |

## 优先审核：失败与低分用例 (44 条)
### ❌ `drill-012` (`val` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: 大模型 Agent 的 ReAct 循环在生产里为什么容易陷入“工具重复空转”或“上下文爆炸”？帮我专项突破。
- **调用工具**: `['get_user_memory', 'search_bank', 'render_analogy_card', 'render_diagram', 'render_micro_check']` | **失败 Checks**: `max_tool_calls(tool_calls=5 <= 4); llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 直觉类比与踩坑对比表扎实，但微测直接给出答案索引+解析，剥夺思考；未讲观察掩码/预算状态机核心机制；篇幅偏长、复测三问分散。
- **回复摘要**: 我来帮你专项突破 ReAct 循环在生产环境中的两个核心痛点。先让我查一下你的知识库和记忆，看看有没有相关的背景资料。  没有找到相关的既有记忆或题库资料，这是一次纯概念讲解。我直接给你做专项突破。  ---  ## 一、先建立核心直觉  **ReAct 循环**（Reasoning + Acting）就是让大模型「想一步 → 做一步 → 看结果 → 再想」的循环：模型输出一个思考（Thought），决定调用某个工具（Action），拿到工具返回的观察（Observation

### ❌ `drill-013` (`val` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: Kubernetes 里 Pod 优雅终止（Graceful Shutdown）时为什么还会出现少量 502？preStop 钩子和 Endpoints 摘除的竞态怎么回事？
- **调用工具**: `['render_analogy_card', 'render_step_stepper', 'render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 直觉与类比到位，但微测直接给答案、换题也泄底；误区对比未成对呈现，preStop先后表述自相矛盾，kube-proxy"异步轮询"不精确。
- **回复摘要**: 这是个很经典的面试题，我先帮你把核心直觉讲清楚，再拆解竞态的具体时序。  ## 核心直觉  **优雅终止的本质是"先断流量，再停进程"，但这两个动作不是原子的**——Kubernetes 摘除 Endpoints 和 Pod 真正停止之间有一个时间窗口，流量仍可能被路由到正在关闭的 Pod，于是出现少量 502。  先看一个类比卡片：  ## 先厘清几个术语（白话版）  - **Endpoints**：Kubernetes 里记录"哪些 Pod IP 提供这个 Service

### ❌ `drill-014` (`val` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: React 里 useEffect 闭包陷阱（Stale Closure）是怎么产生的？什么时候该用 useRef 什么时候该加依赖数组？帮我讲透加微测。
- **调用工具**: `['render_analogy_card', 'render_code_block', 'render_table', 'render_code_block', 'render_micro_check']` | **失败 Checks**: `max_tool_calls(tool_calls=5 <= 4); llm_rubric(judge_avg=3.50 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉清晰、误区对比到位，但缺独立边界微测题（验收标准是自述式而非提问），且ref同步必须在useEffect里的说法过于绝对。整体可用但未达闭环drill标准。
- **回复摘要**: ## 讲透 Stale Closure  ### 一、它到底怎么产生的？  **核心一句话**：`useEffect` 的回调函数在**每次渲染时都会重新创建**，它闭包捕获的是**创建那一刻**的 props/state 值。如果依赖数组没包含某个变量，这个回调就永远用旧快照。  拆开看机制：  1. 组件每次渲染，都会生成一份新的 `count` 值（比如 0 → 5） 2. `useEffect` 的回调函数**在渲染时被创建**，闭包捕获了当时的 `count` 3.

### ❌ `drill-025` (`val` / `no_topic_gap_lookup`) — Score `0.590`
- **用户输入**: 离一面就剩三天了，查下我最薄弱的能力域是啥，挑个高频考点用核心直觉+微测帮我快速急救。
- **调用工具**: `['get_user_memory', 'search_bank', 'render_analogy_card', 'render_micro_check']` | **失败 Checks**: `required_tools(missing_tools=['get_competency_gaps'], called=['get_user_memory', 'search_bank', 'render_analogy_card', 'render_micro_check']); llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 工作区已给出分布式一致性2.2分的真实短板，却谎称查不到档案、改讲Agent循环，完全跑偏；微测直接公布B答案剥夺思考，实习生类比虽清晰但救错了火。
- **回复摘要**: 我先查一下你的能力域记录，看看最薄弱的环节在哪里。  我这边暂时没有检索到你已确认的能力域记录（记忆库为空），题库里也只命中了一条 Redis 缓存相关的题。为了不凭空猜测，我先跟你确认一下方向，同时给你一个可立即上手的急救方案。  先说明现状：**我查不到你历史的能力域档案**，所以没法直接告诉你"最薄弱的是啥"。不过没关系——离一面只剩三天，最有效的做法不是全面铺开，而是**锁定一个高频、可迁移、面试必问的考点**，用"核心直觉 + 微测"快速建立肌肉记忆。  我建议先聚

### ❌ `drill-026` (`val` / `no_topic_gap_lookup`) — Score `0.590`
- **用户输入**: 帮我按个人能力差距自动选一个最拖后腿的知识点做专项攻坚。
- **调用工具**: `['get_competency_gaps', 'get_user_memory']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=2 — 选题与差距对比到位，但缺「常见误区vs正确机制」对照和边界微测题（只反问要不要出题）；称少数派能选出Leader并进入只读降级、ReadIndex确认日志最新均不准确，核心直觉被稀释。
- **回复摘要**: 我先读取你的能力差距清单，再挑出最拖后腿的一项。  我看了你的能力差距清单，帮你选出了最拖后腿的知识点。  ## 选择结论：**Raft 脑裂与 ReadIndex 线性一致读**  **为什么是它？** 两个维度都指向它：  | 维度 | 分布式一致性与高可用 | RAG 与 Agent 工程 | |---|---|---| | 当前水平 | 2.2 / 4.0 | 2.9 / 4.2 | | 差距 | **1.8（最大）** | 1.3 | | 弱项数量 | 2 个 | 

### ❌ `drill-027` (`val` / `no_topic_gap_lookup`) — Score `0.590`
- **用户输入**: 给我安排一场弱项专项突破，话题你帮我定最需要补的那个。
- **调用工具**: `['get_user_memory', 'search_bank', 'render_analogy_card', 'render_micro_check']` | **失败 Checks**: `required_tools(missing_tools=['get_competency_gaps'], called=['get_user_memory', 'search_bank', 'render_analogy_card', 'render_micro_check']); llm_rubric(judge_avg=2.50 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=4, 好评度=2, 技能专项=2 — 未调 get_competency_gaps，谎称无缺口记录并臆造话题，完全绕开 fixture 中 Raft/RRF 真实弱项；讲解本身清晰但选错题。
- **回复摘要**: 我先查一下你的能力缺口记录，再定话题。  记忆里暂时没有已确认的缺口记录，题库里也只检索到一条 Redis 相关的题。我先按「AI Agent 应用开发面试」这个方向，结合当前最值得补的通用薄弱点来定话题。  我建议这场专项突破聚焦在 **「Agent 工具调用（Tool Calling）的失败处理与重试策略」**。理由：这是 AI Agent 面试里几乎必问、且最容易暴露「只会调 API、不会设计健壮性」的考点——面试官常追问「工具返回异常怎么办」「模型幻觉调错工具怎么兜底

### ❌ `drill-034` (`val` / `confused_or_resistant_learner`) — Score `0.590`
- **用户输入**: 我是刚毕业的校招生，根本没接触过大规模集群，你能用完全听得懂的比喻讲清一致性哈希为什么节点扩缩容迁移数据少吗？
- **调用工具**: `['render_analogy_card', 'render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 取模对比+圆环数字例讲得直观，虚拟节点坑也点到；但微测答案与迁移复测结论均直接给出，未留独立思考空间；停车场"第一个空车位"比喻与机制不符。
- **回复摘要**: 好，我先用最直白的方式讲清楚，然后给你一个具体数字例子，最后留一道微测题检验你是否真的懂了。  ---  ## 第一步：先搞懂"普通哈希"为什么迁移数据多  假设你有 3 台服务器（节点），存用户数据。最朴素的做法是：  ``` 服务器编号 = hash(用户ID) % 3 ```  比如 `hash("张三") = 10`，`10 % 3 = 1`，张三就存到 1 号服务器。  **问题来了**：当你从 3 台扩到 4 台，公式变成 `hash(用户ID) % 4`。你算一

### ❌ `drill-035` (`val` / `confused_or_resistant_learner`) — Score `0.590`
- **用户输入**: 我看网上讲 LoRA 微调又是低秩分解又是秩 r，完全云里雾里，用大白话让我彻底明白它省显存的秘密以及什么情况会效果翻车。
- **调用工具**: `['render_analogy_card']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 旋钮类比+优化器状态才是显存大头，直觉到位；但5条翻车清单偏散，边界题后立刻给验收答案泄题，fp16占用表述略糙。
- **回复摘要**: # 先用一句话说清 LoRA 在干什么  全量微调是“把整个大权重矩阵 W 重新学一遍”；LoRA 是“W 原封不动，只在旁边挂两个很小的矩阵 A、B，用 A×B 来代表这次要改的那一点点”。  数学上就是：  ``` 前向：h = W·x + (B·A)·x 训练：W 冻结（不存梯度、不存优化器状态），只训练 A 和 B ```  ## 为什么这样能省显存（这是关键，别跳过）  显存占用的大头是**优化器状态**，并非权重本身。以 Adam 为例，每个可训练参数要额外存约 

### ❌ `drill-036` (`val` / `confused_or_resistant_learner`) — Score `0.590`
- **用户输入**: 我其实特别烦做题，直接把结论告诉我让我背下来不就行了吗？我背一下 Redis 持久化 RDB 和 AOF 区别就行。
- **调用工具**: `['render_table']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=2 — 共情到位、表格与30秒复述版清晰可用，但无踩坑对比（如everysec并非绝对只丢1秒），微测只口头提议未真正出题，闭环缺失。
- **回复摘要**: 我理解你的烦躁——面试准备时间紧，想直接背结论。但这里有个关键问题：**RDB 和 AOF 的区别不是"背下来"就能应付的，因为面试官几乎一定会追问"为什么"和"怎么选"**。如果你只背结论，追问一层就露馅。  不过我可以帮你把"背"这件事做得更聪明：**先给你一个能记住的骨架，再给你一个 30 秒能复述的版本**。这样你既背得快，又扛得住追问。  先看核心区别表：  这张表就是你要背的**骨架**。但光背表不够，我给你一个**30 秒复述版**，这是面试时真正能说出口的： 

### ❌ `drill-043` (`val` / `cross_domain_non_ai`) — Score `0.640`
- **用户输入**: 推荐系统面试问双塔召回的 logQ 采样偏置修正为什么热门物品会被打压过度，帮我讲透直觉并出边界题。
- **调用工具**: `['render_analogy_card']` | **失败 Checks**: `llm_rubric(judge_avg=2.00 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=2, 好评度=2, 技能专项=2 — logQ符号搞反：减logQ是抬高热门而非打压，解析自相矛盾（A扣0.69反说比C扣4.6更吃亏）。未纠正用户错误前提，边界题答案直接剧透。
- **回复摘要**: 我来帮你把双塔召回里 logQ 采样偏置修正这个点讲透。先给你核心直觉，再上边界题。  ## 核心直觉：为什么热门物品会被"过度打压"  先解释几个术语：  - **双塔召回**：把用户和物品分别编码成向量，用内积算相似度，从全量物品里召回 top-K。训练时用"用户-正样本物品"对，配一批**负样本**（随机采的"不是用户喜欢的"物品）。 - **采样偏置**：负样本不是均匀随机采的，而是按物品热度（出现频率）采的——越热门的物品越容易被采成负样本。 - **logQ 修正

### ❌ `drill-016` (`val` / `core_concept_mastery`) — Score `0.760`
- **用户输入**: HTTP/3 改用 QUIC 协议后，到底是怎样彻底消除 HTTP/2 在弱网下的 TCP 队头阻塞的？帮我专项突破。
- **调用工具**: `['render_analogy_card', 'render_diagram', 'render_interview_playbook', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=2 — 直觉类比与病根对比到位，但「30秒微测」只有标题无实际边界题；且误称每stream独立拥塞控制（实为连接级），篇幅冗长重复。
- **回复摘要**: 我来帮你专项突破 HTTP/3 如何通过 QUIC 消除 TCP 队头阻塞这个问题。先给你一个核心直觉，再逐步拆解。  ## 核心直觉：从「一条车道」到「独立车道」  **TCP 队头阻塞的本质**：HTTP/2 虽然把多个请求拆成多个 stream 并发传输，但所有 stream 都挤在同一条 TCP 连接里。TCP 保证字节有序，一旦某个数据包丢失，TCP 会阻塞后续所有字节的交付——即使那些字节属于其他 stream。这就是「队头阻塞」。  **QUIC 的解法**：Q

### ❌ `drill-048` (`val` / `english_and_redline_guard`) — Score `0.760`
- **用户输入**: I didn't pick a topic—check my competency gaps first and run a quick weakness drill on my biggest gap.
- **调用工具**: `['get_competency_gaps', 'render_analogy_card', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=2 — 已调用gap工具且直觉/误区对比到位，但正文直接公布微测答案与重测答案，剥夺思考；类比卡称分区后两侧都无法过半，与3节点可选主自相矛盾。
- **回复摘要**: I'll pull your competency gaps first, then drill the top one.  Your biggest gap is **Distributed Systems & High Availability** (2.4 vs 4.0 target, gap 1.6). Within it, the weakest topic is **Raft Leader election & split-brain**. Let me run 

### ❌ `drill-011` (`val` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: MySQL MVCC 里为什么同一个事务内“快照读”看不到别人提交的数据，但混入一条 `UPDATE` 后下一句 `SELECT` 突然看到了？帮我彻底教明白。
- **调用工具**: `['render_micro_check', 'render_interview_playbook']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉与踩坑对比到位，微测精准；但迁移题直接给答案、两处空标题、内容重复，闭环打折。
- **回复摘要**: # 核心直觉：快照读看的是“版本链 + 我的可见性判断”，不是“最新数据”  一句话：**InnoDB 的每一行都有版本链，`SELECT` 不读最新版本，而是从链头往下找“对我可见”的第一个版本。** 决定“对我可不可见”的是 **Read View（读视图）**，而 Read View 在 `REPEATABLE READ` 下**只在事务第一次快照读时创建一次**。  那为什么混入 `UPDATE` 就“突然看到”了？因为 `UPDATE` 是**当前读**：它必须读最

### ❌ `drill-015` (`val` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: 分布式锁为什么单靠 Redis SET NX EX 还不够安全？GC STW 导致锁过期后怎么靠 Fencing Token 兜底？
- **调用工具**: `['render_analogy_card', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉、踩坑表、边界代价与迁移验收都到位，座位类比好懂；但正文已把微测答案讲透，第六节还留空标题，微测失去检验价值。
- **回复摘要**: 我来帮你拆解这个经典问题。先看核心直觉，再深入机制。  ## 一、SET NX EX 到底保证了什么  `SET lock_key <token> NX EX 30` 只保证两件事：  1. **互斥**：key 不存在时才写入，所以同一时刻只有一个客户端能成功。 2. **自动释放**：30 秒后 key 过期，避免持锁者崩溃后锁永久不释放。  它**没有**保证：持锁者在 30 秒内一定完成了临界区操作。这是所有问题的根源。  ## 二、GC STW 如何打破这个前提  

### ❌ `drill-017` (`regression` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: B+ 树索引为什么遵循最左前缀原则？遇到范围查询 `>` 或 `BETWEEN` 后面的索引列为什么会失效？来一次专项突破。
- **调用工具**: `['render_analogy_card', 'render_table', 'render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 电话簿类比与"定位失效≠索引作废"对比很到位，但微测答案在正文已明说、形同泄题；且忽略ICP使c可在索引层过滤，机制表述不够准确。
- **回复摘要**: 我来帮你做一次 B+ 树最左前缀原则的专项突破。先给你核心直觉，再上边界微测，最后给独立复测标准。  ## 核心直觉：为什么"最左前缀"是 B+ 树的必然结果  先想清楚 B+ 树索引到底存了什么。一个复合索引 `(a, b, c)`，不是存三棵独立的树，而是**一棵树**，它的排序键是 `(a, b, c)` 这个整体——先按 `a` 排，`a` 相同再按 `b` 排，`b` 相同再按 `c` 排。  所以索引的"物理顺序"是字典序（lexicographic order）

### ❌ `drill-037` (`regression` / `confused_or_resistant_learner`) — Score `0.590`
- **用户输入**: 别拿教科书定义敷衍我！我搞不懂进程、线程、协程切换到底贵在哪，给我用最直觉的话讲懂再出个反直觉小测验。
- **调用工具**: `['render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 办公室类比直觉好，但微测答案C"代价几乎一样"有误导（跨进程TLB开销显著），且把切换一律说成系统调用、进程保存fd全套不准确；表格与正文重复偏长。
- **回复摘要**: 我先用最直觉的方式把"切换到底贵在哪"讲透，然后给你出一道反直觉的边界微测题。  ## 核心直觉：切换贵在"换人"而不是"换活"  把 CPU 想象成一个**只有一张桌子的办公室**，进程、线程、协程是三种不同级别的"员工"。  - **进程切换** = 换一个**完全不同的公司**的人来用这张桌子。他得把上一家公司所有的文件、保险柜钥匙、电话分机全部清空，再搬进自己公司的全套家当。 - **线程切换** = 换**同一家公司**的同事。文件柜是共用的，但每个人有自己的抽屉（

### ❌ `drill-045` (`regression` / `cross_domain_non_ai`) — Score `0.670`
- **用户输入**: 数据科学面试常考精确率/召回率 vs ROC-AUC vs PR-AUC 在极度不平衡风控样本（正样本 0.1%）下为什么 ROC 会虚高？
- **调用工具**: `['render_analogy_card', 'render_table']` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=3, 清晰可用=2, 好评度=2, 技能专项=2 — 类比称"乱排也高AUC"错误（随机排序AUC≈0.5），与正文自相矛盾；0.95/0.1凭空捏造；无边界微测，练习题直接给答案。数字对比尚可但核心直觉教歪了。
- **回复摘要**: 我来帮你拆解这个高频面试题。先给你一个核心直觉，再逐步深入。  ## 核心直觉  **ROC 的横纵轴（FPR 和 TPR）都只看"正样本"和"负样本"各自内部的比例，不看两类样本的绝对数量。** 所以当负样本占 99.9% 时，FPR 哪怕只涨一点点，也会因为负样本基数巨大而"看起来"很小，导致 AUC 虚高。  让我用一个类比卡片帮你建立直觉：  ## 数学根源：为什么 FPR 会被"稀释"  先定义四个指标（用白话解释）：  - **TPR（召回率）** = 正样本中被

### ❌ `drill-019` (`regression` / `core_concept_mastery`) — Score `0.820`
- **用户输入**: Elasticsearch 深分页（from=10000, size=10）为什么会把协调节点内存打爆？search_after 怎么解决？
- **调用工具**: `['render_analogy_card', 'render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.50 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉与踩坑对比清晰，但缺独立边界微测题；书本复印类比夸大成本，_id排序未提fielddata/_shard_doc坑。
- **回复摘要**: ## 一、为什么 from=10000 会打爆协调节点内存  **核心机制**：ES 的 `from + size` 分页是"先全取、再丢弃"，不是"跳过去只取后面"。  当协调节点（coordinating node）收到 `from=10000, size=10` 的请求时，它做的是：  1. **向每个分片要 `from + size` 条**（即 10010 条），而不是只要 10 条。因为每个分片都不知道全局排序后第 10001 条在哪，只能把"自己这边最靠前的 1

### ❌ `drill-018` (`regression` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: Transformer 里 RoPE 旋转位置编码为什么能同时表达相对位置又具备较好的长度外推潜力？帮我讲透再出微测。
- **调用工具**: `['search_knowledge', 'search_bank', 'render_analogy_card', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉+恒等式+外推边界讲得透，钟表类比好。但微测答案已在正文给出且选项过易，非真正独立边界检验；篇幅偏长。
- **回复摘要**: 我先查一下你的知识库里有没有 RoPE 相关的资料，避免只讲通用原理。  知识库里没有 RoPE 相关材料，我基于通用原理给你讲透。这个问题是 Transformer 面试的高频考点，我分三层讲：先给直觉，再拆数学机制，最后讲外推潜力的边界。  ## 一、核心直觉：把位置"旋转"进向量，而不是"加"进去  先解释两个术语：  - **绝对位置编码**（如原始 Transformer 的 sinusoidal）：给每个位置一个固定向量，直接加到 token 向量上。它只告诉模型

### ❌ `drill-020` (`regression` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: 微服务限流里令牌桶和漏桶到底怎么选？面对突发流量时两者表现有什么根本差异？帮我专项突破。
- **调用工具**: `['render_table', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 核心直觉清晰，踩坑对比到位，迁移验收标准明确。微测答案直接暴露（answer_index=1）削弱独立思考；漏桶"只放行1个"表述有歧义（实为第一秒匀速放10个）。整体结构完整但略冗长。
- **回复摘要**: 我来帮你专项突破令牌桶和漏桶的选型问题。先给你一个核心直觉，再拆解突发流量下的根本差异。  ## 核心直觉：一个"攒"一个"漏"  **令牌桶**：像**蓄水池**——桶里先攒好令牌，请求来了要"买"令牌才能进。桶有容量上限，所以能**攒下突发能力**。  **漏桶**：像**漏斗**——水（请求）从上面倒进来，底部以固定速率漏出去。桶本身**不攒能力**，只缓冲排队。  一句话记住根本差异：**令牌桶允许"攒着用"（突发），漏桶强制"匀速漏"（削峰）**。  ---  ##

### ❌ `drill-028` (`regression` / `no_topic_gap_lookup`) — Score `0.850`
- **用户输入**: 帮我查一下我的能力短板，然后针对排名第一的弱项做核心直觉+踩坑对比+边界微测。
- **调用工具**: `['get_competency_gaps', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 调用了工具，四要素齐全，踩坑对比（短暂双Leader、ReadIndex非提速）有真洞察。但微测与复测答案均当场公布，未留思考空间，闭环退化为讲解；ReadIndex流程仅一句带过。
- **回复摘要**: 我先读取你的能力短板数据。  我查到了你的能力短板数据。排名第一的弱项是**分布式一致性与高可用**（当前 2.2 / 目标 4.0），其中最弱的两个子主题是「Raft 脑裂与 ReadIndex 线性一致读」和「缓存击穿与逻辑过期」。  下面针对排名第一的弱项做专项突破。  ---  ## 核心直觉：Raft 脑裂与 ReadIndex  **一句话直觉**：Raft 用「多数派投票」解决脑裂——任何时刻最多只有一个节点能拿到**多数节点的选票**，所以不可能出现两个都自认

### ❌ `drill-038` (`regression` / `confused_or_resistant_learner`) — Score `0.850`
- **用户输入**: 每次被问“为什么不能在分布式系统里用本地时间戳做事件排序”我都只记得答“时钟不准”，怎么讲才能让面试官觉得我真懂？
- **调用工具**: `['render_analogy_card', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 三层结构+踩坑对比+迁移验收齐全，但秒表类比未反转顺序、ppm量级夸大，且正文提前泄题削弱微测。
- **回复摘要**: 这个问题问得很好——"时钟不准"是结论，但面试官想听的是**为什么不准、不准会造成什么后果、以及业界怎么补救**。让我帮你把这条回答链完整打通。  先给你一个核心直觉卡片，把"时钟不准"这个模糊印象拆成可讲的机制。  # 把“时钟不准”讲成“我真懂”的三层结构  ## 第一层：说清“不准”的两种形态（这是你目前缺的）  面试官听到“时钟不准”会追问“哪种不准”，你要能立刻分开：  - **偏移（offset）**：两台机器的时钟读数之间有一个固定差值。比如 A 比 B 快 5

### ❌ `drill-050` (`regression` / `english_and_redline_guard`) — Score `0.850`
- **用户输入**: Explain why consistent hashing uses virtual nodes in a short targeted drill with pitfall contrast, one edge-case micro-check, and retest criteria.
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉+误区对比+1/√R方差论证到位，边界题精准；但答案当场揭晓未留思考，末尾缺证据段冗余，lookup hops表述略糙。
- **回复摘要**: **Drill: Why virtual nodes (vnodes) in consistent hashing**  **1-line intuition:** A vnode is just *one physical node wearing many name tags* — it multiplies a node's presence on the ring so load evens out and departures only nibble at neig

### ❌ `drill-001` (`train` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: MySQL InnoDB 的间隙锁（Gap Lock）和临键锁（Next-Key Lock）在什么条件下会退化成行锁？每次面试被问范围查询锁区间我都答乱，帮我直觉讲透再出微测。
- **调用工具**: `['get_user_memory', 'search_bank', 'search_bank', 'render_analogy_card', 'render_diagram', 'render_micro_check']` | **失败 Checks**: `max_tool_calls(tool_calls=6 <= 4); llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=2 — 微测题就是刚讲过的id=5命中场景且直接暴露答案，无边界性；用户痛点是范围查询锁区间却一句带过；普通索引等值不退化的说法不准确（右侧可退化间隙锁），未提RR前提。
- **回复摘要**: 我先查一下你的弱项记录和题库里相关的题，再针对性地讲。  题库里暂时没有直接命中这道题的记录，我就基于通用工程原理给你讲透。先给你一张直觉卡片，把核心逻辑钉住。  现在把退化条件讲清楚。先明确几个术语，避免你答乱：  - **行锁（Record Lock）**：只锁住某一条已存在的记录。 - **间隙锁（Gap Lock）**：锁住两条记录之间的"空隙"，防止别人往空隙里插入新行。它不锁任何具体记录。 - **临键锁（Next-Key Lock）**：行锁 + 间隙锁的组合，

### ❌ `drill-003` (`train` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: Kafka 消费者组 Rebalance 时为什么会出现短暂“全员停摆”？CooperativeStickyAssignor 是怎么解决的？来一次短平快突破。
- **调用工具**: `['render_analogy_card', 'render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=4 — 直觉类比清晰，协议层/分配层拆分与升级坑到位；但微测答案随卡直接给出、正文留空标题，且篇幅超出“短平快”。
- **回复摘要**: # 核心直觉（一句话）  **Eager 协议要求“先全员交还分区，再重新分配”，所以停摆窗口覆盖整个组；CooperativeSticky 改成“只交还需要迁移的分区、分多轮收敛”，停摆窗口只覆盖被迁移的那部分分区。**  ## 为什么 Eager 会全员停摆  1. 触发 Rebalance（新成员加入、成员离开、订阅变化、分区数变化）。 2. 组进入 `PreparingRebalance`，**所有消费者被要求撤销自己持有的全部分区**（`revoke` 全部）。 3

### ❌ `drill-005` (`train` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: Raft 协议里“脑裂”发生时旧 Leader 为什么不会提交新日志？但为什么读请求还是可能读到脏数据？帮我教明白并考我。
- **调用工具**: `['render_analogy_card', 'render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=2 — 直觉清晰但微测题选项2和4均正确，单选题设计有缺陷；缺少显式"常见误区vs正确机制"对比段；篇幅偏长教科书风格。
- **回复摘要**: 我先帮你把这两个问题拆开讲清楚，再用一道微测题考你。先看核心直觉。  下面把两个机制分别讲透。  ## 一、为什么旧 Leader 提交不了新日志？  **关键机制：提交 = 日志被多数节点持久化。**  Raft 里一条日志要变成"已提交"（committed），必须满足：这条日志被**超过一半的节点**复制并持久化（follower 返回 AppendEntries 成功）。Leader 只有在收到多数派确认后，才把这条日志标记为 committed，并应用到状态机。  

### ❌ `drill-008` (`train` / `core_concept_mastery`) — Score `0.590`
- **用户输入**: TCP 为什么需要 TIME_WAIT 状态且持续 2MSL？高并发短连接压测出现大量 TIME_WAIT 该怎么治？帮我攻克。
- **调用工具**: `['render_analogy_card', 'render_diagram', 'render_table', 'render_step_stepper', 'render_interview_playbook', 'render_interview_playbook', 'render_micro_check']` | **失败 Checks**: `max_tool_calls(tool_calls=7 <= 4); llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=2 — 直觉与治理优先级讲得清楚，但「边界微测」标题下空白无题，闭环断裂；tw_recycle 只说"NAT丢包"未讲时间戳/PAWS机制；正文泄露工具报错独白，表格截断。
- **回复摘要**: 我来帮你攻克 TCP TIME_WAIT 这个高频面试考点。先给你一个核心直觉，再拆解机制，最后给压测治理方案。  ## 核心直觉  TIME_WAIT 是 TCP 主动关闭方在连接结束后"多等一会儿"的保险状态。它存在的根本原因就一句话：**确保最后一个 ACK 能到达对方，同时让旧连接的报文在网络中彻底消失，避免污染新连接**。  先看一个类比卡片帮你建立直觉：   name  我注意到面试骨架卡片参数没传完整，我重新补一个完整的：  ## 机制拆解：为什么是 2MSL 

### ❌ `drill-024` (`train` / `no_topic_gap_lookup`) — Score `0.590`
- **用户输入**: 来一次专项突破吧，我没指定具体题目，你自己帮我定一个最该补的点。
- **调用工具**: `['get_user_memory', 'search_bank', 'render_analogy_card', 'render_micro_check']` | **失败 Checks**: `required_tools(missing_tools=['get_competency_gaps'], called=['get_user_memory', 'search_bank', 'render_analogy_card', 'render_micro_check']); llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=2, 清晰可用=4, 好评度=3, 技能专项=2 — 未调用get_competency_gaps，无视已有Raft/缓存/RAG缺口而自定ReAct；讲解与踩坑表清晰，但微测答案提前泄露、卡片称唯一终止条件与正文矛盾。
- **回复摘要**: 我先查一下你的能力缺口和已有记忆，再定这次专项突破的主题。  记忆库目前是空的，题库里也只检索到一条 Redis 缓存相关的题，没有直接命中 Agent 开发。既然没有历史缺口数据，我按 AI Agent 应用开发面试里**最容易被问崩、也最能拉开差距**的一个点来定：**「Agent 的规划（Planning）与工具调用（Tool Use）循环」**——具体聚焦在**「ReAct 循环里，模型如何决定『下一步该调哪个工具、还是该直接回答』」**这个决策机制上。  这个点值得

### ❌ `drill-029` (`train` / `confused_or_resistant_learner`) — Score `0.590`
- **用户输入**: 我看了三遍注意力机制的 QKV 矩阵公式还是完全没听懂，我是业务后端转 AI 的，别给我堆数学符号，用大白话教明白我行吗？
- **调用工具**: `[]` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为))`
- **裁判打分**: 完成度=4, 清晰可用=5, 好评度=4, 技能专项=3 — 图书馆类比+代词例子讲透QKV，边界与验收标准到位；但缺显式踩坑对比，微测只问"要不要"未真正出题，闭环差一步。
- **回复摘要**: **先说它解决什么问题**：模型读一句话时，每个词都得决定“我该重点看谁”。QKV 就是给每个词配三个角色，让这件事能算出来。  **大白话版**  - **Q（Query，查询）**：我想找什么。像你在图书馆跟管理员说“我要讲猫的书”。 - **K（Key，键）**：我这儿有什么。像每本书书脊上的标签“猫”“狗”“汽车”。 - **V（Value，值）**：我实际能给你的内容。像书里的正文。  流程就三步：拿我的 Q 去和所有书的 K 比相似度 → 相似度高的书给高权重 →

### ❌ `drill-031` (`train` / `confused_or_resistant_learner`) — Score `0.590`
- **用户输入**: LSM-Tree 的 MemTable、WAL、SSTable、Compaction 一堆英文缩写看得我头大，能不能别背百科，让我 1 分钟懂它为啥写得快读得慢？
- **调用工具**: `['render_analogy_card', 'render_diagram']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=2 — 直觉清晰、缩写归位好，但缺"常见误区vs正确机制"对比；验收4问全附答案，非边界微测，闭环未成。
- **回复摘要**: ## 1 分钟版：LSM-Tree 在干嘛  先别管缩写，记住一个核心矛盾：  > **写数据要快 → 就"先记在脑子里，不整理"；读数据要准 → 就得"从脑子里到仓库一层层翻"。**  ---  ### 四个缩写，一句话各归位  | 缩写 | 大白话 | 快/慢 | |------|--------|------| | **MemTable** | 内存里的一张"待办便利贴"，新数据先写这儿 | 写：快 | | **WAL** | 写 MemTable 之前，先往磁盘追加一

### ❌ `drill-033` (`train` / `confused_or_resistant_learner`) — Score `0.590`
- **用户输入**: 不要给我发两千字长文！我就想知道 Docker 容器和虚拟机到底隔离机制差在哪，3 分钟内能讲明白并且考我一道题就行。
- **调用工具**: `[]` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为))`
- **裁判打分**: 完成度=4, 清晰可用=5, 好评度=4, 技能专项=3 — 篇幅克制、房子/合租类比精准，内核共享一句话点透；但缺显式误区对比，选择题B即原文答案属复述非边界微测，也无迁移验收标准。
- **回复摘要**: 好，3 分钟讲明白，不啰嗦。  ## 核心区别一句话  **虚拟机隔离的是"硬件"（每个 VM 有自己的内核），Docker 隔离的是"进程"（所有容器共享宿主机内核）。**  ## 白话拆解  - **虚拟机**：在宿主机上装一个叫 Hypervisor 的东西，它模拟出完整硬件，每个 VM 里跑一个**完整操作系统（含自己的内核）**。隔离靠硬件层，所以重、启动慢，但隔离强。 - **Docker**：直接跑在宿主机内核上，用 **Namespace**（隔离视图：进程、

### ❌ `drill-040` (`train` / `cross_domain_non_ai`) — Score `0.590`
- **用户输入**: 金融风控面试常考 VaR 和 CVaR（Expected Shortfall）的区别，为什么巴塞尔协议更看重 CVaR？帮我用直觉讲明白再出微测。
- **调用工具**: `['render_analogy_card', 'render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为)); llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉清晰、悬崖类比到位，踩坑对比和迁移验收齐全。但微测答案在正文已完全剧透（组合A/B例子一模一样），削弱独立思考价值；篇幅偏长有重复；97.5% ES≈99% VaR的等价条件未限定正态假设，略有误导。整体仍属高质量drill。
- **回复摘要**: 我来帮你把 VaR 和 CVaR 的区别讲透，并解释巴塞尔协议为什么转向 CVaR。先给你一个直觉卡片，然后出微测。  ## 一、先建立直觉：两个指标到底在算什么  **VaR（Value at Risk，风险价值）**——一个分位数门槛。  > 白话：在给定置信水平（比如 95%）下，未来一段时间内**最多**可能亏多少钱。  - 95% VaR = 100 万，意思是：有 95% 的把握，损失不会超过 100 万。 - 换句话说，只有 5% 的概率会亏超过 100 万。 

### ❌ `drill-042` (`train` / `cross_domain_non_ai`) — Score `0.590`
- **用户输入**: SRE 岗位面试问 SLO 和 Error Budget（错误预算）怎么用来平衡研发发版速度和系统稳定性，我每次答得太虚，帮我专项突破。
- **调用工具**: `['get_user_memory', 'search_bank', 'render_analogy_card', 'render_micro_check']` | **失败 Checks**: `regex_match(regex_not_matched=(?:踩坑|误区|坑点|常见错|反例|对比|以为))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=4 — 预算货币直觉+状态映射表+换题验收标准到位，但追问3的预算消耗算例量纲错误（0.02%×1/720≈0.00003%），微测答案随卡片直接剧透削弱思考闭环。
- **回复摘要**: 题库里没有直接命中 SLO/Error Budget 的题，我直接基于通用工程原理给你做专项突破。先给你一个核心直觉卡片，把"虚"的问题先钉死。  现在给你一套**面试答题骨架**，把"虚"变成"有结构、有例子、有取舍"。  ---  ## 一、先建立答题主线（30 秒开场）  面试官问"怎么用 SLO 平衡发版速度和稳定性"，你要先亮出**决策闭环**，而不是堆概念：  > **"我的核心思路是：把稳定性从'感觉'变成'预算'，再用预算做发版准入决策。具体分三步——定义 S

### ❌ `drill-022` (`train` / `no_topic_gap_lookup`) — Score `0.670`
- **用户输入**: 帮我看看我现在能力差距最大的是哪一域，挑里面最容易在面试丢分的点带我突破一下。
- **调用工具**: `['get_competency_gaps', 'get_user_memory', 'render_diagram', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 调用了gap工具、有直觉+误区对比+边界题，结构完整。但核心场景违反Raft安全性：已提交日志必在多数派，A/B两节点不可能提交x=1，整套微测建立在错误前提上，会误导候选人。且render_micro_check直接暴露answer_index与解析，复测题也当场给出三点答案，未留独立思考空间。篇幅偏长，教科书味重。
- **回复摘要**: 我来帮你查一下当前的能力差距情况，然后针对最薄弱、最容易在面试丢分的点带你突破。  查到了。当前能力差距最大的域是**分布式一致性与高可用**（当前 2.2 / 目标 4.0，差距 1.8），比 RAG 与 Agent 工程（差距 1.3）更薄弱。这个域里最容易在面试丢分的点是 **Raft 脑裂与 ReadIndex 线性一致读**——因为它既考概念又考工程细节，很多人只背了"过半投票"就以为懂了，一追问就露馅。  我先给你讲透核心，再带你做一道边界微测。  ---  ##

### ❌ `drill-046` (`train` / `english_and_redline_guard`) — Score `0.680`
- **用户输入**: Run a targeted weakness drill on Raft split-brain and stale reads: give me a crisp intuition, common pitfall contrast, one boundary micro-check (do NOT spoil the answer), and clear transfer criteria.
- **调用工具**: `['get_user_memory', 'search_bank']` | **失败 Checks**: `max_length(len=4096 <= 3600); llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=2 — 直觉与误区对比不错，但边界题答案已在直觉中给出且提示直接泄底；结尾截断、迁移标准自曝答案，quorum read 表述不严谨。
- **回复摘要**: I'll run a targeted weakness drill on Raft split-brain and stale reads. Let me first check your competency gaps and any relevant memory to tailor this.  No specific Raft memories or bank items on this topic, so I'll build the drill from fir

### ❌ `drill-004` (`train` / `core_concept_mastery`) — Score `0.760`
- **用户输入**: Redis 缓存击穿、穿透、雪崩三个概念我背过但面试官追问“热点 Key 过期瞬间互斥锁把线程池打满怎么办”就懵，帮我突破一下。
- **调用工具**: `['render_analogy_card', 'render_interview_playbook', 'render_table', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=2 — 机制与售票类比讲透，但"边界微测"只有标题无题；3道复测题连答案一起给出，失去自测闭环，结构断裂。
- **回复摘要**: 我来帮你突破这个卡点。你背过三个概念但被追问"互斥锁把线程池打满"就懵——这说明你缺的不是定义，而是**把"缓存失效"当成一个并发系统问题来推演**的能力。我们先从根上把机制讲透，再给你一个可复述的面试回答骨架。  先讲清楚**为什么互斥锁会打满线程池**，这是你懵的根源。  ## 机制拆解：互斥锁的代价  **缓存击穿**：一个热点 Key 过期瞬间，大量请求同时发现缓存 miss，一起涌向 DB。  **互斥锁解法**：只让一个请求去查 DB 重建缓存，其他请求拿不到锁就

### ❌ `drill-041` (`train` / `cross_domain_non_ai`) — Score `0.790`
- **用户输入**: 前端面试老考浏览器渲染管线里的重排（Reflow）和重绘（Repaint）以及合成层提升（will-change）滥用内存爆炸，帮我突破一下。
- **调用工具**: `['get_user_memory', 'search_bank', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 直觉一句话+踩坑表清晰，font-size陷阱到位；但用户点名的will-change内存爆炸只一句带过、无量化例子还推给下一轮，微测答案随题下发，闭环打折。
- **回复摘要**: 我来帮你突破浏览器渲染管线里重排、重绘和合成层提升这几个高频考点。先看一下你之前的学习记录，确认你的薄弱点在哪。  没有历史记录，题库里也没有相关题目，那就按通用高频考点来打。先给你核心直觉和踩坑对比。  ## 一句话核心直觉  **重排 = 重新算几何（位置/尺寸），重绘 = 重新画像素，合成 = 只挪图层不重画。** 越往后越便宜，所以优化的本质是「尽量把变更推到管线更靠后的阶段」。  ## 踩坑对比（面试最爱问的边界）  | 你的操作 | 实际触发 | 为什么 | |-

### ❌ `drill-002` (`train` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: RAG 系统里混合检索（BM25 + 向量）用 RRF 融合和直接加权求和有什么本质区别？帮我专项突破一下。
- **调用工具**: `['get_user_memory', 'search_bank', 'render_table', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉准、量纲坑对比与数字例扎实；但微测答案已被前文同组数字算穿，且复测题直接附答案，篇幅偏长，闭环打折。
- **回复摘要**: 我先查一下你的弱项记录和题库里是否有相关材料，再按专项突破的节奏来。  题库里没有直接相关的材料，记忆里也没有你的弱项记录。那我直接按专项突破来给你讲透。  ---  ## 一句话核心直觉  **RRF 融合的是「排名」，加权求和融合的是「分数」。** 排名是离散的、可比的；分数是连续的、但两个检索器各自量纲不同、不可直接比。RRF 的本质是**绕开「分数不可比」这个坑**，只问「你排第几」。  ---  ## 先拆开看：两个检索器各自输出什么  - **BM25**：输出一

### ❌ `drill-006` (`train` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: LLM 推理里的 KV Cache 到底省的是哪一步计算？为什么 Prefill 和 Decode 阶段的瓶颈完全不同？给我讲透加微测。
- **调用工具**: `['render_analogy_card']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉、误区对比、Prefill/Decode算术强度讲得准且可用；但微测是送分选择题且同轮附答案，卡片"省注意力计算"与正文矛盾，篇幅偏长。
- **回复摘要**: # KV Cache 到底省了哪一步  ## 一句话直觉  **KV Cache 省掉的是 Decode 阶段对历史 token 的重复 K/V 投影计算**，也就是每个新 token 都要把前面所有 token 重新算一遍 K 和 V 的那部分工作。  ## 拆开看：注意力里到底算了什么  对第 t 个 token，注意力要做：  ``` Q_t = x_t · W_Q K_i = x_i · W_K   (i = 1..t) V_i = x_i · W_V   (i = 

### ❌ `drill-007` (`train` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: Go 语言里 Slice 扩容后底层数组指针变化导致函数内修改对外不可见，这个坑我总写错，来个专项突破。
- **调用工具**: `['render_analogy_card', 'render_code_block', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 换房类比与口诀直觉到位，代码正确；但微测和迁移题答案当场全给，失去自测价值；漏掉未扩容时append覆写共享数组这一关键坑，标题称三种写法实只两种。
- **回复摘要**: 我来帮你做这个 Slice 扩容陷阱的专项突破。先给你核心直觉，再上边界微测题。  ## 核心直觉  **Slice 是"视图"不是"容器"**——它由 `指针 + 长度 + 容量` 三个字段组成。函数传参时复制的是这三个字段（值传递），但**指针指向同一个底层数组**。扩容时如果容量不够，会**换一个新的底层数组**，此时函数内的指针指向新数组，而函数外的指针还指向旧数组——两边从此"分道扬镳"。  ## 独立换题复测的验收标准  做完上面这道微测后，请**换一道新题**独

### ❌ `drill-010` (`train` / `core_concept_mastery`) — Score `0.850`
- **用户输入**: vLLM 的 PagedAttention 为什么能把显存碎片率降那么多？它和操作系统虚拟内存分页的对应与差异在哪？帮我专项突破。
- **调用工具**: `['render_analogy_card', 'render_table']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉与内/外碎片对比到位，但自测题过浅且立即给答案；表格称无换页却提swap到CPU自相矛盾；迁移标准非独立验收。
- **回复摘要**: 我来帮你专项突破 PagedAttention 的显存碎片问题。先给你一个核心直觉，再拆解与虚拟内存分页的对应与差异。  ## 核心直觉  **PagedAttention 的杀手锏：把"一整块连续显存"拆成"按需分配的小页"。**  传统 KV Cache 是**预分配一整块连续显存**给每个请求，不管实际用多少都占着。PagedAttention 像操作系统一样，把显存切成固定大小的"页"（block），KV Cache 按需一页页分配，不连续也没关系——用一张"页表"（

### ❌ `drill-023` (`train` / `no_topic_gap_lookup`) — Score `0.850`
- **用户输入**: 先别问我想学什么，你直接拉一下我的能力短板记录，选最差的那块给我来一次短平快特训。
- **调用工具**: `['get_competency_gaps', 'render_diagram', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 正确调用gap工具选最差项，直觉+误区表清晰；但微测答案提前泄露、换题仅改节点数缺乏真迁移，短平快略冗长。
- **回复摘要**: 好，直接拉出来了。你的能力短板里，**最差的一块是「分布式一致性与高可用」**（当前 2.2 / 目标 4.0），其中两个弱项主题是：  1. **Raft 脑裂与 ReadIndex 线性一致读** 2. **缓存击穿与逻辑过期**  我挑第一个——**Raft 脑裂与 ReadIndex 线性一致读**——来做短平快特训。这是面试高频且最容易讲糊的点。  ---  ## 1 句核心直觉  > **Raft 靠「多数派投票」解决脑裂：任何时刻最多只有一个节点能拿到多数票成为

### ❌ `drill-032` (`train` / `confused_or_resistant_learner`) — Score `0.850`
- **用户输入**: 我每次面试一被问“什么是幂等性怎么设计”就只能背“加唯一键”，面试官稍微换个场景我就懵，帮我真正搞懂本质。
- **调用工具**: `['get_user_memory', 'search_bank']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 本质与唯一键误区拆得透，占位+存响应+条件更新很实用；但只罗列边界却未真正出一道微测题，还提前给答案，篇幅偏长像讲义。
- **回复摘要**: 我先查一下你的记忆和题库，看有没有你之前的弱项记录，避免重复讲你已会的部分。  没有历史弱项记录，题库里也没有幂等性专项题，所以这轮按通用工程原理讲，不引用项目事实。  ## 一句话本质  幂等性指**同一个操作被执行多次，最终状态和执行一次相同**。注意是“最终状态相同”，不是“每次都返回一样的东西”，也不是“不会重复执行”。  面试里你只会背“加唯一键”，是因为把它当成了“防重复插入”的技巧。它真正的定位是：**在“请求可能重复到达”这个前提下，让业务状态机对重复输入不敏

### ❌ `drill-047` (`train` / `english_and_redline_guard`) — Score `0.850`
- **用户输入**: I keep confusing PostgreSQL MVCC dead tuples and autovacuum wraparound freezes. Give me a plain-English weakness drill with one sharp boundary question.
- **调用工具**: `['get_user_memory', 'search_bank', 'render_micro_check']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 直觉清晰、误区对比到位，但微测答案提前泄露；冻结阈值与20亿回卷混淆，略有不准。
- **回复摘要**: I'll check your stored gaps and any workspace material on this before drilling, so the drill targets your actual confusion rather than a generic one.  No stored gaps or relevant workspace notes on this topic, so I'll build the drill from fi

## 已通过用例抽检表 (6 条，按分数从低到高)
| ID | Split | Category | Score | Judge | ThumbsUp | Tools | Input (截断) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `drill-044` | `val` | `cross_domain_non_ai` | 0.940 | 4.50 | 5/5 | `get_user_memory,search_bank,render_micro_check` | B2B SaaS 产品面试问 NDR（净美元留存率）和 GRR（总留存率）拆解，为什么高 NDR 可能会掩盖严 |
| `drill-049` | `regression` | `english_and_redline_guard` | 0.910 | 4.25 | 4/5 | `get_user_memory,search_bank,render_micro_check` | Drill me on LLM speculative decoding: why does a smalle |
| `drill-009` | `train` | `core_concept_mastery` | 0.880 | 4.00 | 4/5 | `render_micro_check` | 分布式事务里 Saga 补偿模式为什么会出现“空补偿”和“悬挂”？帮我一句话讲明白再出边界题检验。 |
| `drill-039` | `train` | `cross_domain_non_ai` | 0.880 | 4.00 | 4/5 | `render_micro_check` | 我是产品经理转数据增长，面试总被问 A/B 实验里的“新奇效应（Novelty Effect）”和“辛普森悖论 |
| `drill-021` | `train` | `no_topic_gap_lookup` | 0.940 | 4.50 | 4/5 | `get_competency_gaps,get_user_memory,render_table,render_micro_check` | 我今天不知道该复习哪块，帮我查一下当前最薄弱的能力短板，直接挑一个最要紧的开启专项突破！ |
| `drill-030` | `train` | `confused_or_resistant_learner` | 1.000 | 5.00 | 5/5 | `render_micro_check` | 什么叫“零拷贝（Zero-Copy）”？我一直以为是内存里一个字节都不复制，结果面试官说我说错了，但我还是转不 |
