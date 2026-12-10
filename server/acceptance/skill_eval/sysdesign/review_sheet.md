# 人工审核清单 (Review Sheet) — `/sysdesign` (`v2-skillopt-compact`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `50` | **通过率**: `60.0%` | **平均分**: `0.8292`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `qwen4-max` | **费用**: `¥2.5821`
- **硬约束通过率**: `94.0%` | **用户裁判均分**: `3.71/5.0` | **模拟用户好评度**: `3.62/5.0`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 25 | 64.0% | 0.836 | Hard=96.0%, Judge=3.73/5, ThumbsUp=3.64/5 |
| `val` | 15 | 66.7% | 0.840 | Hard=100.0%, Judge=3.67/5, ThumbsUp=3.60/5 |
| `regression` | 10 | 40.0% | 0.796 | Hard=80.0%, Judge=3.73/5, ThumbsUp=3.60/5 |

## 优先审核：失败与低分用例 (20 条)
### ❌ `sysdesign-016` (`val` / `phase2_capacity_math`) — Score `0.670`
- **用户输入**: 容量估算专项：1000 万日活的实时排行榜，每次得分上报写一次、进入主页读 Top100，读写比 10:1，请估算写/读 QPS 和 Redis ZSET 内存占用。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=3, 清晰可用=2, 好评度=2, 技能专项=2 — 结论读峰值5800，正文却算2900（580×10），带宽也按2900推；核心容量数字自相矛盾，白板会被追问。假设清单与ZSET内存拆解尚可，但无图示、RPO≈0与秒级丢失冲突。
- **回复摘要**: **先给结论**：按 DAU 1000 万、读写比 10:1 推导，写 QPS 均值约 116、峰值约 580；读 QPS 均值约 1160、峰值约 5800；Redis ZSET 内存量级在 **1–2 GB**（取决于成员编码与是否只保留 Top N）。下面按「假设 → 算式 → 核对」顺序展开。  ## Phase 1：需求与 SLA 澄清  - **功能边界**：得分上报（写）→ 更新榜单；主页读 Top100（读）。假设榜单按「日榜」维度，即每天一个 ZSET，次日

### ❌ `sysdesign-046` (`val` / `english_and_edge_cross_domain`) — Score `0.670`
- **用户输入**: Walk me through a full 4-phase Staff-level system design for a global multi-region Notification & Alerting Platform (push, SMS, email).
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 前两阶段估算扎实、图示已渲染，但正文在Phase3中途截断，Phase4容灾/过载完全缺失，未满足full四阶段要求；扇出1.6未计入QPS。
- **回复摘要**: I'll walk you through a complete Staff-level system design for a global multi-region Notification & Alerting Platform. Let me lock in the four phases end-to-end.  ---  ## Phase 1 — Requirements & SLA Clarification  **Functional scope** - **

### ❌ `sysdesign-048` (`val` / `english_and_edge_cross_domain`) — Score `0.670`
- **用户输入**: Phase 4 failover deep-dive: in a double-entry financial ledger spanning two regions, how do you handle a cross-region network partition without risking double-spend or silent data divergence?
- **调用工具**: `['search_knowledge', 'search_bank', 'render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — CP/AP分类与epoch fencing思路正确且有图示，但正文在"Procedure"处截断：幂等账本、对账流程、Raft跨区quorum布局与RPO/RTO量化全缺，无法直接上白板。
- **回复摘要**: I'll walk through Phase 4 of the system design for a cross-region double-entry ledger, focusing on the partition problem. Let me first check if there's relevant material in your workspace.  # Phase 4 — Cross-Region Partition in a Double-Ent

### ❌ `sysdesign-018` (`val` / `phase2_capacity_math`) — Score `0.730`
- **用户输入**: 容量估算专项：多租户 RAG 平台接入 5000 家企业，平均每家 1 万篇文档、每篇切 10 个 chunk、1536 维 float32 向量，估算 HNSW 内存占用与分片数。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=2.75 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=2 — 向量内存算术基本正确但层级开销15%估算偏高且无依据；缺QPS/带宽推导；大租户6GB说单片放不下与64GB预算矛盾；无render可视化；Phase2要求平均/峰值QPS完全缺失
- **回复摘要**: # 容量估算专项：多租户 RAG 平台向量存储  ## Phase 1 需求与 SLA 澄清  先锁定几个关键假设（可替换）：  - **向量维度**：1536 维 float32（OpenAI text-embedding-ada-002 规格） - **HNSW 内存模型**：原始向量 + 图邻接表（每节点 M 条边 × 每条边 4 字节 int 索引）+ 层级开销 - **分片目标**：单分片内存 ≤ 64GB（常见单机内存预算），预留 30% 余量给索引膨胀与系统开销

### ❌ `sysdesign-026` (`val` / `phase3_core_arch_visual`) — Score `0.850`
- **用户输入**: Phase 3 推演：请画出分布式延迟队列（订单 30 分钟超时关单）的核心架构与状态流转图，对比时间轮、Redis ZSET 和 RocketMQ 延迟消息选型。
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 架构图清晰、选型对比有深度，但缺分片/索引schema与异步解耦具体设计，Phase2容量估算未展开。
- **回复摘要**: 我来按 `/sysdesign` 的 Phase 3 要求推演这个分布式延迟队列设计。先明确约束，再给架构图与选型对比。  ## 需求与 SLA 澄清（Phase 1 摘要）  - **场景**：订单创建后 30 分钟未支付 → 自动关单。允许**秒级误差**（±5s 可接受），不要求毫秒精确。 - **一致性**：关单动作必须**至少一次**（at-least-once），幂等关单（重复关单无害）。 - **规模假设**：日订单 1000 万，峰值 2000 QPS 下单，

### ❌ `sysdesign-020` (`regression` / `phase2_capacity_math`) — Score `0.540`
- **用户输入**: 容量估算专项：电商大促零点 1 分钟涌入 200 万下单请求，库存热点集中在 500 个 SKU，请算出峰值 QPS、数据库连接池上限和 Redis 分片吞吐。
- **调用工具**: `[]` | **失败 Checks**: `regex_match(regex_not_matched=(?:GB|TB|MB|PB|KB)); llm_rubric(judge_avg=2.00 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=2, 好评度=2, 技能专项=2 — 核心算术错误：200万下单请求被10:1读写比稀释为3000写/s，与题设矛盾；连接池推导自相矛盾（48→分4库各12）；缺存储增量与带宽预算；无图示。框架有但数字不可信，无法直接上白板。
- **回复摘要**: # 容量估算专项：大促零点峰值  **假设（可替换）**：200 万请求是**下单请求**（非浏览）；峰值集中在 60 秒内；读:写 = 10:1（浏览:下单）；单 SKU 库存扣减走 Redis 原子操作 + 异步落库；单 Redis 分片 8 万 ops/s 保守值；单 DB 连接每秒可处理 500 次简单事务。  ## ① 假设清单  - 峰值窗口 T = 60 s，请求数 N = 2×10^6 - 峰值倍数：零点瞬时是均值的 5 倍（大促经验值，可替换） - 读:写 

### ❌ `sysdesign-019` (`regression` / `phase2_capacity_math`) — Score `0.590`
- **用户输入**: 帮我算清分布式指标监控系统容量：5 万台机器每 15 秒上报 200 个时间序列点，压缩前每点 16B，计算写入点数/s 和 30 天存储。
- **调用工具**: `[]` | **失败 Checks**: `regex_match(regex_not_matched=(?:QPS|TPS|次/秒|req/s|token/s|点/秒))`
- **裁判打分**: 完成度=5, 清晰可用=5, 好评度=5, 技能专项=5 — 算术全链路可核验：6.67×10⁵点/s、27.66TB均正确，峰值/副本/压缩分支完整，分片估算具体，直接可上白板。
- **回复摘要**: 我来帮你算清这个分布式指标监控系统的容量。先明确这是纯容量估算，我按你给的参数直接推导。  ## ① 假设清单  - 机器数：50,000 台 - 上报周期：15 秒（每台机器每 15 秒上报一次） - 每台每次上报点数：200 个时间序列点 - 压缩前每点大小：16 B - 存储周期：30 天 - 假设：无副本、无压缩（先算原始量，副本/压缩作为后续分支）  ## ② 逐步算式  **Step 1 — 单台机器每秒上报点数** ``` 每秒点数 = 200 点 / 15 秒

### ❌ `sysdesign-009` (`regression` / `phase1_sla_clarification`) — Score `0.790`
- **用户输入**: 带我白板推演一个高吞吐日志与链路追踪采集平台（类似分布式 Observability 后端）。
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 四阶段齐全、图示与分片/容灾有深度，但峰值带宽误用总QPS×单类体积（应~2.7GB/s非4.5），热缓存把630TB全量×5%当热日志，估算自相矛盾。
- **回复摘要**: 我来带你完整走一遍四阶段白板推演。先锁定需求，再算容量，然后设计架构，最后做故障推演。  ---  ## Phase 1 — 需求与 SLA 澄清  **功能边界**（假设一个中等规模 SaaS 平台，服务数 ~200，日活用户 ~500 万）：  | 项 | 假设值 | 说明 | |---|---|---| | 采集对象 | 应用日志 + 分布式链路 Trace + 指标 Metric | 三类遥测统一入口 | | 写入路径 | Agent → Collector → 后端

### ❌ `sysdesign-030` (`regression` / `phase3_core_arch_visual`) — Score `0.790`
- **用户输入**: Phase 3 推演：设计一个支持亿级文件的对象存储元数据与分片上传架构，画出上传/断点续传/校验时序图。
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 图示已调用且表设计具体，但分片数4.1亿与写QPS 5.5K矛盾（应~20K），hash(bucket_id)%N无法解决热桶倾斜，时序图缺断点续传ListParts回路，容量估算未含parts表存储。
- **回复摘要**: 我先按 `/sysdesign` 四阶段纪律推进。你指定了 **Phase 3**，但 Phase 3 的容量数字必须承接 Phase 2 的算术结果，否则会违反「先算后总结」铁律。我先用最小假设把 Phase 2 的骨架算出来（作为 Phase 3 的输入），再完整落地 Phase 3。  ## Phase 2 最小估算（Phase 3 的输入）  **假设清单**（可替换）： - 亿级文件 = 1×10⁸ 个对象，平均 4MB，峰值上传 5K QPS，下载 20K QPS

### ❌ `sysdesign-049` (`regression` / `english_and_edge_cross_domain`) — Score `0.820`
- **用户输入**: 帮我系统设计一个弱网边缘 IoT 车联网 OTA 固件升级平台（百万辆车，断网续传、灰度回滚与签名验真），按四阶段推演。
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.50 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=3, 技能专项=3 — 四阶段齐全、图示匹配，但QPS算式把日量当并发（8.57万÷30≠2860），带宽/CDN仅一句估算无成本模型，签名验真只提哈希+证书链缺车端安全启动与防回滚攻击细节。
- **回复摘要**: 我会按四阶段推进。先锁定关键假设，再逐阶段落地。  **假设清单（可替换）**：100 万辆在线车，日活 60%；单包 200MB，分 4MB 分片共 50 片；灰度 5 阶段（1%→5%→20%→50%→100%）；P99 控制面延迟 500ms，数据面分片下载 P99 30s；可用性 99.95%；一致性：升级状态强一致（不可丢），固件内容最终一致（靠哈希校验）。  ---  ## Phase 1 需求与 SLA 澄清  **功能边界**：固件包上传与签名 → 灰度策略编

### ❌ `sysdesign-039` (`regression` / `phase4_bottleneck_failover`) — Score `0.850`
- **用户输入**: Phase 4 压测与故障降级：多租户 RAG 平台有个大租户突然批量上传 10 万份 PDF，把 Embedding 和向量索引写爆并拖慢全站在线问答，如何做隔离与限流？
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 四道防线结构清晰、有定量配额反推和降级表，图示匹配；但缺多AZ容灾、重试抖动/熔断具体参数，Phase4深度不足。
- **回复摘要**: ## 核心结论  大租户批量上传把全站拖垮，本质是**写入洪峰与在线问答抢同一份资源**。解法分四层：**租户级配额限流 → 异步写入队列隔离 → 向量索引分片 → 在线/离线资源池物理分离**。下面按故障传播链、定量限流、降级路径展开。  ---  ## 1. 故障传播链（先定位根因）  ``` 10万份PDF → Embedding 打满 GPU/CPU → 向量写入积压 → 索引合并(merge)阻塞 → 在线检索读旧快照/超时 → 重试风暴 → 网关线程池耗尽 → 全

### ❌ `sysdesign-015` (`train` / `phase2_capacity_math`) — Score `0.590`
- **用户输入**: 请做精细容量数学推演：全局分布式发号器要扛住 50 万 QPS 峰值并保证趋势递增，计算单机步长、DB 交互频次和热备切换耗尽时间。
- **调用工具**: `[]` | **失败 Checks**: `regex_match(regex_not_matched=(?:GB|TB|MB|PB|KB))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=4 — 号段/DB频次/热备耗尽算术自洽且可核验，切中用户三问；但缺存储与带宽预算、无可视化块，热备模型略简化。
- **回复摘要**: **核心结论（先给骨架）**  - 50 万 QPS 峰值下，单机步长由「单机 QPS × 号段申请周期」决定，不是拍脑袋定 1000。 - DB 交互频次 ≈ 实例数 ÷ 号段耗尽时间，与 QPS 无关（这是号段模式的核心红利）。 - 热备切换耗尽时间 = 备机剩余号段 ÷ 备机承接 QPS，必须 ≥ 主备检测+切换耗时，否则切换即断号。  **假设（可替换）**：峰值 500,000 QPS；10 台发号实例均分；号段（segment）长度 1000；DB 单次取号段 R

### ❌ `sysdesign-012` (`train` / `phase2_capacity_math`) — Score `0.670`
- **用户输入**: 容量估算专项：一个短链系统每天新增 2000 万条短链，读写比 100:1，保留 5 年，每条记录约 500B，帮我一步步算出 QPS、总存储、带宽和 Redis 内存。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=3, 清晰可用=2, 好评度=2, 技能专项=2 — 骨架与正文数字矛盾（57vs81实例、65.7vs71TB），Redis实例数算错，副本乘数逻辑混乱，无render_diagram可视化，白板不可直接用。
- **回复摘要**: **先给结论骨架**（假设：读 QPS 按“每天新增 2000 万条短链”的写入量反推，读写比 100:1；峰值倍数取 3；缓存热数据占比 20%）：  - 写 QPS 均值 ≈ 231，峰值 ≈ 694 - 读 QPS 均值 ≈ 23,148，峰值 ≈ 69,444 - 5 年原始存储 ≈ 18.25 TB，含索引与 3 副本 ≈ 65.7 TB - 读出口带宽峰值 ≈ 0.28 Gbps（按 500B 全量返回） - Redis 热数据 ≈ 3.65 TB → 单机 64

### ❌ `sysdesign-031` (`train` / `phase3_core_arch_visual`) — Score `0.700`
- **用户输入**: 进入 Phase 3：设计全局唯一 ID 生成与订单号分库分表路由架构图，说明如何避免热点写并支持买家/卖家双维度查询。
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=2.50 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=2, 技能专项=2 — 雪花位布局缺worker_id致多节点冲突；卖家映射表存buyer_id列表无法支撑全量卖家查询，设计有硬伤；异步解耦仅一句带过无具体方案。
- **回复摘要**: 我来进入 Phase 3，先明确上下文假设，然后给出核心架构设计。  **假设（可替换）**：订单系统，日订单量 1 亿，买家/卖家双维度查询，需要全局唯一订单号且支持分库分表路由。  让我先给出核心架构图，然后展开关键设计决策。  ## 核心设计：订单号内嵌分片位，双维度路由  ### 1. 全局唯一 ID：雪花变体（Snowflake 变体）  **解决什么问题**：全局唯一 + 趋势递增 + 自带分片信息，避免下单时查库取号。  **订单号 64 位布局**：  ```

### ❌ `sysdesign-021` (`train` / `phase2_capacity_math`) — Score `0.760`
- **用户输入**: 帮我做一次搜索引擎倒排索引与网页库容量估算：收录 10 亿网页，平均正文 20KB，计算原始存储、倒排索引内存与查询 QPS 机器规模。
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=3 — 存储/索引推导清晰，但QPS机器数25台与128分片实例矛盾（term分片每查询扇出全片，需≥128×副本），练习答案11TB应为~10.8TB且分片数算错，图edges越界。
- **回复摘要**: 我来按系统设计四阶段帮你推演这个搜索引擎倒排索引与容量估算问题。先锁定需求，再逐步算数。  ## Phase 1：需求与 SLA 澄清  先明确几个关键假设（可替换）：  - **收录规模**：10 亿网页（1×10⁹） - **平均正文**：20KB/页 - **目标**：原始存储、倒排索引内存、查询 QPS 机器规模 - **假设**：正文压缩率 3:1（gzip 级）；倒排索引含词项+文档ID+词频+位置信息；查询 P99 延迟目标 100ms；单机内存 64GB  -

### ❌ `sysdesign-004` (`train` / `phase1_sla_clarification`) — Score `0.790`
- **用户输入**: 帮我系统设计一个多租户企业级 RAG 知识库问答平台，按四阶段推进。
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 四阶段齐全、图示匹配、容灾权衡具体，但向量存储估算严重失真（0.5KB/token→625GB/天），导致'瓶颈在存储'结论错误；结尾截断。
- **回复摘要**: 我来按四阶段完整推进这个多租户企业级 RAG 知识库问答平台设计。先明确一个关键点：**RAG 系统的瓶颈通常不在 QPS，而在"检索质量 × 数据新鲜度 × 租户隔离"三者之间的权衡**，我会围绕这个主线展开。  ---  ## Phase 1：需求与 SLA 澄清  **功能边界（锁定）：** - 多租户文档上传/解析/切块/索引（支持 PDF、DOCX、PPTX、Markdown） - 语义检索 + 关键词混合检索（Hybrid RAG） - 生成式问答（LLM 调用）

### ❌ `sysdesign-013` (`train` / `phase2_capacity_math`) — Score `0.790`
- **用户输入**: 做容量估算：LLM 推理网关服务 20 万企业用户，峰值并发 3000 流式请求，平均输入 2000 token、输出 600 token，推导 Token/s 吞吐、出口带宽和日志存储。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 推导结构清晰、prefill洞察好，但SSE开销严重低估（每token一条event实际~10x而非20%），带宽结论失真；缺KV cache显存预算；峰值QPS直接乘全天算存储偏大。
- **回复摘要**: 我来按系统设计四阶段的 Phase 2 容量估算来推演。先明确假设，再逐步计算，最后核对结论。  ## Phase 1 需求澄清（先锁定关键假设）  | 参数 | 假设值 | 说明 | |---|---|---| | 企业用户 | 20 万 | 注册企业数 | | 峰值并发 | 3000 流式请求 | 同时进行的 SSE 流 | | 平均输入 | 2000 token | 含 system prompt + 历史上下文 | | 平均输出 | 600 token | 单次生成 

### ❌ `sysdesign-022` (`train` / `phase3_core_arch_visual`) — Score `0.790`
- **用户输入**: 需求 SLA 和 QPS 我们刚才已经对齐了（读 10 万 QPS、写 5000 QPS），现在直接进入 Phase 3：画出短链系统的核心架构图和数据流，讲清发号、分片和缓存策略。
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 架构讲解有深度，但雪花ID Base62需11字符非7（算术错误）；图示写路径'异步刷新缓存'与正文'删除缓存'矛盾；SQL索引引用未定义列creator_id。核心设计思路可用但细节硬伤影响白板可信度。
- **回复摘要**: 好的，进入 Phase 3。既然读 10 万 QPS、写 5000 QPS 已锁定，我直接给出核心架构、发号器、分片与缓存策略，并配一张拓扑图。  先明确几个 Phase 3 的关键设计决策，再上图。  ## 核心设计决策  **1. 发号器：为什么不用自增 ID 或 UUID？**  | 方案 | 问题 | |------|------| | 数据库自增 ID | 单点写瓶颈、暴露业务量、迁移困难 | | UUID | 128bit 太长，短链要短（6–8 字符），且无序导

### ❌ `sysdesign-035` (`train` / `phase4_bottleneck_failover`) — Score `0.790`
- **用户输入**: Phase 4 容灾专练：秒杀系统 Redis 主节点突然宕机发生主从切换，导致预扣库存数据短暂丢失或重试风暴，你怎么设计降级、对账与防超卖兜底？
- **调用工具**: `['render_diagram']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=4, 清晰可用=3, 好评度=3, 技能专项=3 — 故障链/熔断/幂等/fencing有深度，但重试摊平87.5万算术不自洽，图edges越界且与prose不符，热点隔离缺失，对账回补方向易致超卖未澄清。
- **回复摘要**: 我先按 `/sysdesign` 的 Phase 4 纪律来推进。这是一个**容灾专练**，聚焦 Redis 主从切换下的库存一致性。先给核心结论骨架，再展开定量故障链与兜底设计。  ---  ## 核心结论（先给骨架）  秒杀库存的**权威源必须是数据库，Redis 只是加速层**。主从切换丢预扣数据不可怕，可怕的是"把 Redis 当唯一真相"。兜底三板斧：  1. **降级**：Redis 不可用时，直接走 DB 原子扣减（`UPDATE ... WHERE stock

### ❌ `sysdesign-014` (`train` / `phase2_capacity_math`) — Score `0.850`
- **用户输入**: 容量估算专项：IM 系统 1 亿 DAU，人均日发 30 条文本消息（平均 200B）和 2 张图片（500KB），推导写 QPS、峰值流量、1 年消息表与对象存储增量。
- **调用工具**: `[]` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 算术正确、假设明确、推导可核验，但缺缓存预算与读QPS估算，未调用render工具可视化，Phase2完整性略有欠缺。
- **回复摘要**: # IM 容量估算专项（1 亿 DAU）  ## Phase 1 需求与 SLA 澄清  先锁定边界，再算数：  | 参数 | 取值 | 说明 | |---|---|---| | DAU | 1 亿 | 日活用户 | | 人均日发文本 | 30 条 × 200B | 纯文本消息 | | 人均日发图片 | 2 张 × 500KB | 对象存储 | | 峰值倍数 | 假设 5× 均值 | 晚间高峰（可替换） | | 消息保留 | 1 年 | 消息表增量 | | 图片保留 | 永久

## 已通过用例抽检表 (30 条，按分数从低到高)
| ID | Split | Category | Score | Judge | ThumbsUp | Tools | Input (截断) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `sysdesign-008` | `val` | `phase1_sla_clarification` | 0.880 | 4.00 | 4/5 | `render_diagram` | 设计一个电商订单超时自动取消的分布式延迟任务调度系统，按四阶段讲透。 |
| `sysdesign-017` | `val` | `phase2_capacity_math` | 0.880 | 4.00 | 4/5 | `render_diagram` | 帮我推演网约车实时位置上报系统的容量：200 万在线司机每 4 秒上报一次经纬度（128B），计算写入 QPS |
| `sysdesign-028` | `val` | `phase3_core_arch_visual` | 0.880 | 4.00 | 4/5 | `render_diagram` | Phase 3 核心架构：请用图示说明大模型流式网关（SSE 转发 + 故障切换 + 精确 Token 计费落 |
| `sysdesign-036` | `val` | `phase4_bottleneck_failover` | 0.880 | 4.00 | 4/5 | `render_diagram` | 进入 Phase 4：大模型 API 网关遇到上游某模型厂商 P99 飙到 30 秒且大面积 429，触发客户 |
| `sysdesign-038` | `val` | `phase4_bottleneck_failover` | 0.880 | 4.00 | 4/5 | `get_user_memory` | 进入 Phase 4 容灾演进：核心支付系统要做同城双活 / 异地多活，面对跨机房网络分区（脑裂风险），在 C |
| `sysdesign-006` | `val` | `phase1_sla_clarification` | 0.910 | 4.25 | 4/5 | `render_diagram` | 带我推演一个全球 IM 即时通讯系统（类似微信单聊+群聊）的四阶段白板设计。 |
| `sysdesign-007` | `val` | `phase1_sla_clarification` | 0.910 | 4.25 | 4/5 | `render_diagram` | 请用四阶段系统设计方法推演一个大模型 API 网关（支持多模型路由、流式代理与 Token 计费）。 |
| `sysdesign-027` | `val` | `phase3_core_arch_visual` | 0.910 | 4.25 | 4/5 | `render_diagram` | 进入 Phase 3：设计支付网关的异步回调与对账系统核心架构图，重点讲清状态机、幂等键设计与分表索引。 |
| `sysdesign-037` | `val` | `phase4_bottleneck_failover` | 0.910 | 4.25 | 4/5 | `-` | Phase 4 瓶颈推演：IM 群聊遇到 10 万人的超级大群同时刷屏，写扩散把消息队列和推送网关打爆，怎么做 |
| `sysdesign-047` | `val` | `english_and_edge_cross_domain` | 0.970 | 4.75 | 5/5 | `-` | Capacity math drill only: design a real-time ML Feature |
| `sysdesign-010` | `regression` | `phase1_sla_clarification` | 0.880 | 4.00 | 4/5 | `render_diagram` | 设计一个类似微博/小红书的社交信息流（Feed）系统，请按四阶段给出完整架构与权衡。 |
| `sysdesign-029` | `regression` | `phase3_core_arch_visual` | 0.880 | 4.00 | 4/5 | `render_diagram` | 进入 Phase 3：为微博级 Feed 流设计混合推拉（Fan-out on Write/Read）架构图， |
| `sysdesign-040` | `regression` | `phase4_bottleneck_failover` | 0.910 | 4.25 | 4/5 | `render_diagram` | 进入 Phase 4：延迟队列系统如果某个时间槽堆积了 500 万条同时到期的关单任务（惊群效应），加上下游库 |
| `sysdesign-050` | `regression` | `english_and_edge_cross_domain` | 0.910 | 4.25 | 4/5 | `render_diagram` | 面试官只给我甩了一句“设计一个高性能缓存系统”，什么规模都没给，我在白板前怎么按四阶段开局并推进？ |
| `sysdesign-001` | `train` | `phase1_sla_clarification` | 0.880 | 4.00 | 4/5 | `render_diagram` | 带我做一次高并发短链服务（URL Shortener）的系统设计白板推演，从头按四阶段来。 |
| `sysdesign-002` | `train` | `phase1_sla_clarification` | 0.880 | 4.00 | 4/5 | `render_diagram` | 面试官让我设计一个支持千万级用户的实时弹幕系统，帮我按系统设计四阶段完整推演一遍。 |
| `sysdesign-003` | `train` | `phase1_sla_clarification` | 0.880 | 4.00 | 4/5 | `render_diagram` | 我要准备分布式限流器（Distributed Rate Limiter）系统设计题，请带我做白板级推演。 |
| `sysdesign-011` | `train` | `phase2_capacity_math` | 0.880 | 4.00 | 4/5 | `-` | 专练容量估算：日活 5000 万的短视频信息流，人均每天刷 40 次、上传 0.05 条视频，请帮我推导读写  |
| `sysdesign-023` | `train` | `phase3_core_arch_visual` | 0.880 | 4.00 | 4/5 | `render_diagram` | 进入 Phase 3 核心架构设计：请用架构图/时序图展示高并发秒杀系统的请求链路，包括网关限流、Redis  |
| `sysdesign-024` | `train` | `phase3_core_arch_visual` | 0.880 | 4.00 | 4/5 | `search_knowledge,get_user_memory,render_diagram` | 进入 Phase 3：设计多租户 Agent 记忆与 RAG 检索系统的数据流架构，画出混合检索 + 权限隔离 |
| `sysdesign-025` | `train` | `phase3_core_arch_visual` | 0.880 | 4.00 | 4/5 | `render_diagram` | 请直接聚焦 Phase 3 核心架构与数据模型：设计一个支持千万级直播间弹幕推送的读写分离与长连接广播架构，配 |
| `sysdesign-032` | `train` | `phase3_core_arch_visual` | 0.880 | 4.00 | 4/5 | `render_diagram` | Phase 3 核心架构：为协同文档在线编辑（类似 Google Docs）设计基于 OT/CRDT 的同步网 |
| `sysdesign-041` | `train` | `phase4_bottleneck_failover` | 0.880 | 4.00 | 4/5 | `render_diagram` | Phase 4 容灾演进：分布式限流器依赖的中心 Redis 集群挂了，网关是 fail-open 还是 fa |
| `sysdesign-042` | `train` | `phase4_bottleneck_failover` | 0.880 | 4.00 | 4/5 | `-` | 进入 Phase 4：实时监控采集平台遭遇线上大规模故障，告警风暴让写入 QPS 暴涨 10 倍，怎么保证核心 |
| `sysdesign-043` | `train` | `phase4_bottleneck_failover` | 0.880 | 4.00 | 4/5 | `-` | Phase 4 故障推演：电商订单分库分表后，某个大商家数据倾斜导致单分片 CPU 100%，如何在不停服前提 |
| `sysdesign-044` | `train` | `phase4_bottleneck_failover` | 0.880 | 4.00 | 4/5 | `render_diagram` | 进入 Phase 4 容灾：在线协同文档服务某个 WebSocket 接入机崩溃，5 万连接同时重连把认证服务 |
| `sysdesign-045` | `train` | `phase4_bottleneck_failover` | 0.880 | 4.00 | 4/5 | `render_diagram` | Phase 4 压测演进：推荐系统特征存储（Feature Store）缓存集群整体冷启动或大面积过期，如何设 |
| `sysdesign-005` | `train` | `phase1_sla_clarification` | 0.910 | 4.25 | 4/5 | `render_diagram` | 设计一个支持高并发抢票/秒杀库存扣减系统，请按 SLA、容量估算、核心架构和容灾完整推演。 |
| `sysdesign-033` | `train` | `phase3_core_arch_visual` | 0.910 | 4.25 | 4/5 | `render_diagram` | 进入 Phase 3：设计一个高并发告警规则引擎（实时流计算 + 抑制收敛 + 多通道触达），用架构图讲清数据 |
| `sysdesign-034` | `train` | `phase4_bottleneck_failover` | 0.910 | 4.25 | 4/5 | `render_diagram` | 现在进入 Phase 4 瓶颈与容灾：针对我们设计的短链系统，如果某个明星带货短链突发 50 万 QPS 热点 |
