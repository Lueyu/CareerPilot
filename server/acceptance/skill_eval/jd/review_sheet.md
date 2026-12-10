# 人工审核清单 (Review Sheet) — `/jd` (`v2-skillopt-compact`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `50` | **通过率**: `92.0%` | **平均分**: `0.9334`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `qwen4-max` | **费用**: `¥3.5349`
- **硬约束通过率**: `100.0%` | **用户裁判均分**: `4.45/5.0` | **模拟用户好评度**: `4.42/5.0`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 25 | 92.0% | 0.939 | Hard=100.0%, Judge=4.49/5, ThumbsUp=4.48/5 |
| `val` | 15 | 86.7% | 0.916 | Hard=100.0%, Judge=4.30/5, ThumbsUp=4.27/5 |
| `regression` | 10 | 100.0% | 0.946 | Hard=100.0%, Judge=4.55/5, ThumbsUp=4.50/5 |

## 优先审核：失败与低分用例 (4 条)
### ❌ `jd-047` (`val` / `english_and_cross_role_jd`) — Score `0.760`
- **用户输入**: I don't have a specific JD yet, but I'm targeting Senior Backend Engineer roles at tier-1 cloud companies. Synthesize an editable baseline Target JD, sync the weights, and map my current competency gaps.
- **调用工具**: `['manage_target_jd', 'manage_target_jd', 'get_competency_gaps', 'get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=3.00 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=3, 好评度=3, 技能专项=3 — 双工具已调用，权重表清晰且区分硬门槛/加分项，但回复截断、缺具体行动建议，推断分数未充分标注风险
- **回复摘要**: I'll start by reading the current baseline and then synthesize the Target JD while mapping gaps.  The existing baseline only has a role name with no body or level details. I'll synthesize an editable baseline Target JD for Senior Backend En

### ❌ `jd-038` (`val` / `edge_vague_or_inflated_jd`) — Score `0.850`
- **用户输入**: 帮我看下这份创业公司 JD 并校准权重（感觉啥都要会）：
【AI 架构师】要求精通大模型预训练+LoRA+RAG+Agent+Go/Java/Python/Rust+K8s+React+iOS，3年经验，能独自扛起百万并发。
- **调用工具**: `['manage_target_jd', 'manage_target_jd', 'get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 解码犀利，硬门槛/许愿噪音剥离到位，权重×缺口排序务实。但upsert未传权重字段却声称'数字与落库一致'，存在同步虚报；当前级2.4/2.8来源不明，有编造嫌疑。整体可用但数据可信度打折。
- **回复摘要**: 我来先读取现有基线，然后同步校准。  现有基线只有岗位名（Senior AI Agent / Backend Engineer），无正文与职级。我按你贴的 JD 生成可微调的对标档案并读取全量短板。  已落库并读取短板。下面给出校准结果。  ---  ## 1. 硬性门槛 / 加分项 / 许愿噪音  | 字面条款 | 真实筛选意图与真考点 | |---|---| | **精通**预训练+LoRA+RAG+Agent | 创业公司要的是**能端到端跑通**的人，不是论文级。真考

### ❌ `jd-004` (`train` / `paste_real_jd_parse_and_sync`) — Score `0.850`
- **用户输入**: 对标这份招聘要求校准我的能力权重：
【腾讯 - 大模型应用研发工程师（混合云 RAG）】要求：精通 Python/FastAPI，有企业级知识库切分、Rerank 延迟优化、上下文预算控制和幻觉治理实战经验，能独立搭建自动化回归评测集。
- **调用工具**: `['manage_target_jd', 'manage_target_jd', 'get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 双工具已调用，权重表+旧新对比+自测题实用。但将JD明确要求的Rerank/幻觉治理/评测集归为加分项而非硬性门槛，属误判；未建档域推断当前级缺乏依据。
- **回复摘要**: 我先读取你现有的目标岗位基线，再按这份 JD 校准权重。  已按这份腾讯 JD 校准并落库。以下是紧凑交付。  ## 1. 硬性门槛 / 加分项 / 许愿噪音  - **硬性门槛**：精通 Python/FastAPI（真考点：FastAPI 异步、依赖注入、中间件、流式响应 SSE/流式生成）；企业级知识库切分（真考点：chunk 策略与检索召回率权衡，而非"会调 splitter"）。 - **加分项（小权重）**：Rerank 延迟优化、上下文预算控制、幻觉治理、自动化

### ❌ `jd-025` (`train` / `no_jd_synthesize_baseline`) — Score `0.850`
- **用户输入**: 没有具体 JD，目标岗位是高级前端性能优化工程师（React + TypeScript），请帮我生成初始对标 JD 和各维度权重。
- **调用工具**: `['manage_target_jd', 'manage_target_jd', 'get_competency_gaps']` | **失败 Checks**: `llm_rubric(judge_avg=3.75 (threshold=4.0, thumbs_up=4/5))`
- **裁判打分**: 完成度=4, 清晰可用=4, 好评度=4, 技能专项=3 — 两工具均调用，硬门槛/加分/噪音拆解到位，旧后端基线切换对比清晰。但 synthesize 未传权重字段却声称"已落库一致"，当前级全为推断非真实短板映射，扣分。
- **回复摘要**: 我先读取你工作区里现有的目标岗位基线，再据此生成可微调的初始对标 JD。  现有基线只有岗位名（Senior AI Agent / Backend Engineer），没有正文和职级，与你现在的目标（高级前端性能优化工程师）完全不符。我直接生成新的初始对标 JD 并同步权重，同时读取全量短板。  已生成新基线并落库。以下是初始对标 JD 与权重校准结果。  ---  ## 一、硬性门槛 / 加分项 / 许愿噪音  **硬性门槛（真实筛选意图）** - **React + Ty

## 已通过用例抽检表 (46 条，按分数从低到高)
| ID | Split | Category | Score | Judge | ThumbsUp | Tools | Input (截断) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `jd-028` | `val` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 我之前设的目标岗是通用 Java 后端，现在决定全面转冲刺“AI Agent 应用与评测架构师”，请覆盖更新我 |
| `jd-036` | `val` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,get_competency_gaps,manage_target_jd,get_competency_gaps` | 对比我目前能力短板，帮我微调目标 JD 的能力权重，把“分布式高可用”和“RAG 工程评测”合并为最高优先双主 |
| `jd-037` | `val` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我重新审视并更新目标 JD 为“大模型应用安全与可靠性工程师”（聚焦护栏、红队评测、幻觉审计与合规网关），同 |
| `jd-046` | `val` | `english_and_cross_role_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,get_competency_gaps,manage_target_jd,get_competency_gaps` | Parse and calibrate my target JD below, sync competency |
| `jd-048` | `val` | `english_and_cross_role_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | Decode this buzzword-inflated startup JD into real hiri |
| `jd-006` | `val` | `paste_real_jd_parse_and_sync` | 0.910 | 4.25 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 解析并同步这份目标岗位 JD： 【蚂蚁集团 - 支付清结算高级开发工程师】要求：强一致性账务设计、幂等与对账补 |
| `jd-007` | `val` | `paste_real_jd_parse_and_sync` | 0.910 | 4.25 | 4/5 | `manage_target_jd,get_competency_gaps,manage_target_jd,get_competency_gaps` | 帮我校准下面这份 JD，看看我当前短板里哪些最致命： 【拼多多 - 高级服务端研发】要求：极高并发下的低延迟接 |
| `jd-027` | `val` | `no_jd_synthesize_baseline` | 0.910 | 4.25 | 4/5 | `manage_target_jd,get_competency_gaps,manage_target_jd,get_competency_gaps` | 想面中大厂 AI 评测与工程效率岗，手头无 JD，帮我生成一份可微调的对标 JD 并对照我记录的能力差距给建议 |
| `jd-008` | `val` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 拆解并同步权重： 【华为云 - Cloud Native SRE 高级工程师】要求：精通 Kubernetes |
| `jd-016` | `val` | `no_jd_synthesize_baseline` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 我手头还没有具体 JD，但我想面国内一线大厂（字节/阿里/腾讯）的高级 AI Agent 后端工程师（P6+/ |
| `jd-017` | `val` | `no_jd_synthesize_baseline` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 还没拿到正式 JD，目标岗位是“高级 Go 分布式后端工程师（3-5年经验）”，帮我生成一份标准对标 JD 并 |
| `jd-018` | `val` | `no_jd_synthesize_baseline` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 没有具体 JD，我想冲刺大模型应用研发 / RAG 工程岗（社招中高级），请生成一份可微调的基准 JD 并同步 |
| `jd-026` | `val` | `no_jd_synthesize_baseline` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 我打算 3 个月后面外企 Senior Backend Engineer（偏分布式与系统设计），没现成 JD， |
| `jd-029` | `regression` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,get_competency_gaps,manage_target_jd,get_competency_gaps` | 帮我对比一下我现有目标 JD 和下面这份偏基础架构的 JD，直接帮我切换到新的并调整权重： 【新 JD：基础架 |
| `jd-030` | `regression` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,get_competency_gaps,manage_target_jd,get_competency_gaps` | 我觉得现在 JD 里系统设计权重偏低了，我想把目标岗位往“资深架构/Tech Lead”方向上调一档（更看重系 |
| `jd-050` | `regression` | `english_and_cross_role_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我校准这份 AI 产品经理（偏技术型）JD 并对照短板： 【高级 AI 产品经理（Agent 平台）】要求： |
| `jd-010` | `regression` | `paste_real_jd_parse_and_sync` | 0.910 | 4.25 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 解析并写入目标岗位 JD： 【MiniMax / 月之暗面 - LLM 推理网关研发工程师】要求：熟悉 SSE |
| `jd-019` | `regression` | `no_jd_synthesize_baseline` | 0.910 | 4.25 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 我应届硕士想面大厂校招后端开发（SP 档），手头没 JD，请帮我拟一份初始对标 JD 并指出我当前短板差距。 |
| `jd-009` | `regression` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我对齐这份 JD： 【Shopee - Senior Backend Engineer (Search Pl |
| `jd-020` | `regression` | `no_jd_synthesize_baseline` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 准备转型做 LLM Infra / 推理网关工程师，还没收集到合适 JD，帮我生成一份初始目标 JD 和权重配 |
| `jd-039` | `regression` | `edge_vague_or_inflated_jd` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 这份 JD 写得特别虚，全是套话，帮我翻译出真实考察重点并同步基准： 【高级研发专家】要求具备极强的业务洞察力 |
| `jd-040` | `regression` | `edge_vague_or_inflated_jd` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我拆解这份明显混杂了 HR 许愿清单的 JD，剥离噪音后同步合理权重： 【后端开发（急招）】要求熟练使用 S |
| `jd-049` | `regression` | `english_and_cross_role_jd` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我拆解这份安全架构师 JD 并同步权重： 【高级应用安全与云安全工程师】要求：精通 OWASP Top 10 |
| `jd-002` | `train` | `paste_real_jd_parse_and_sync` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 请校准这份目标 JD 并对照我的短板指出优先级： 【阿里云 - 高级分布式存储开发工程师】职责：负责云原生块存 |
| `jd-021` | `train` | `no_jd_synthesize_baseline` | 0.880 | 4.00 | 4/5 | `manage_target_jd,get_competency_gaps,manage_target_jd,get_competency_gaps` | 没有现成 JD，目标是一线互联网高级系统架构师（侧重高并发交易与容灾），请帮我生成基准 JD 并拉取我的短板做 |
| `jd-031` | `train` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我把目标岗位从“偏算法微调”调整为“偏 Agent 工程落地 + 高可用后端”，更新 JD 基准并对比我当前 |
| `jd-033` | `train` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 点评一下我下面这份目标 JD 合理不合理，并直接帮我同步覆盖基准： 【资深后端】要求熟悉分布式缓存、消息队列、 |
| `jd-034` | `train` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,get_competency_gaps,manage_target_jd` | 我想把目标级别从普通中级后端提升到 Senior / P7 级别，帮我升级覆盖目标 JD 并指出新级别下我最大 |
| `jd-035` | `train` | `critique_and_reweight_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 把我的目标岗位校准成“外企 Senior Full-Stack AI Engineer”，强调端到端产品交付、 |
| `jd-042` | `train` | `edge_vague_or_inflated_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 这份 JD 把数据工程、后端和运维全揉在一起了，帮我分析面试最可能重点考哪 3 块并校准权重： 【平台研发工程 |
| `jd-044` | `train` | `edge_vague_or_inflated_jd` | 0.880 | 4.00 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 这份 JD 写着“5年以上大模型 Agent 落地经验”（大模型才火了几年…），帮我识破泡沫提炼真实硬门槛并同 |
| `jd-012` | `train` | `paste_real_jd_parse_and_sync` | 0.910 | 4.25 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 对标这份数据工程 JD 校准我的短板： 【快手 - 高级实时数仓与流计算工程师】要求：精通 Flink Exa |
| `jd-032` | `train` | `critique_and_reweight_jd` | 0.910 | 4.25 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 我同时拿到了两家约面，A 偏高并发交易、B 偏 RAG Agent，我决定先主攻 B，帮我把目标 JD 覆盖校 |
| `jd-043` | `train` | `edge_vague_or_inflated_jd` | 0.910 | 4.25 | 4/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我点评这份极度模糊的招聘启事并生成可对标基准： 【大模型应用专家】紧跟行业 SOTA，探索多智能体落地场景， |
| `jd-001` | `train` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我拆解这份目标岗位 JD 并同步更新能力权重： 【字节跳动 - 高级 AI Agent 后端工程师】要求：1 |
| `jd-003` | `train` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我解析并入库下面这份 JD： 【美团 - 资深 Java 后端（交易中台）】要求：5年以上高并发交易/支付链 |
| `jd-005` | `train` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我把这份 JD 拆成硬性门槛和加分项并同步权重： 【小红书 - 高级推荐系统工程架构师】要求：熟悉高并发在线 |
| `jd-011` | `train` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我拆解这份高级前端 JD 并同步能力对标： 【飞书 - 高级前端架构师（协同文档）】要求：精通浏览器渲染原理 |
| `jd-013` | `train` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我解析这份 AI 评测与安全岗位 JD： 【头部大模型厂商 - Agent Eval & Safety 工程 |
| `jd-014` | `train` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 拆解并同步这份 JD： 【滴滴 - 高级出行调度后端工程师】要求：精通 GEO 空间索引、高并发实时位置上报管 |
| `jd-015` | `train` | `paste_real_jd_parse_and_sync` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我把下面 JD 同步为目标基准并指出我最该补的 2 块： 【网易 - 高级游戏服务端架构师】要求：精通长连接 |
| `jd-022` | `train` | `no_jd_synthesize_baseline` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 我想面独角兽公司的 AI 全栈工程师（FastAPI + React + Agent），没有具体 JD，帮我生 |
| `jd-023` | `train` | `no_jd_synthesize_baseline` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 手头没 JD，目标是资深 SRE / 稳定性工程师（5年经验），请自动生成一份可调整的初始对标 JD 和能力权 |
| `jd-024` | `train` | `no_jd_synthesize_baseline` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 我想看一线大厂数据平台工程师（Flink + 湖仓一体）的机会，没 JD，帮我先生成一版目标 JD 并同步基准 |
| `jd-041` | `train` | `edge_vague_or_inflated_jd` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 公司给的岗位描述只有两句话，帮我补全拆解成可落地的目标 JD 并同步： “招一个靠谱的 AI 工程同学，能把我 |
| `jd-045` | `train` | `edge_vague_or_inflated_jd` | 1.000 | 5.00 | 5/5 | `manage_target_jd,manage_target_jd,get_competency_gaps` | 帮我拆解这份内部转岗极简描述并校准能力基准： “团队缺人扛高并发支付重构和稳定性值班，需要写代码稳、查线上问题 |
