# 人工审核清单 (Review Sheet) — `/profile` (`v2-skillopt-compact`)

> 排序策略：**基线失败 / 低分用例置顶**，其次按 `val` → `regression` → `train` 排列，方便你在 1 小时内优先审定高风险与验证集 ground truth。

## 基线总览
- **总用例数**: `50` | **通过率**: `94.0%` | **平均分**: `0.9606`
- **Target Model**: `deepseek-v4-flash` | **Judge Model**: `qwen4-max` | **费用**: `¥2.6382`
- **硬约束通过率**: `98.0%` | **用户裁判均分**: `4.72/5.0` | **模拟用户好评度**: `4.64/5.0`

## 按分层汇总
| Split | Count | Pass Rate | Avg Score | Extra |
| --- | ---: | ---: | ---: | --- |
| `train` | 25 | 96.0% | 0.964 | Hard=100.0%, Judge=4.70/5, ThumbsUp=4.64/5 |
| `val` | 15 | 93.3% | 0.955 | Hard=93.3%, Judge=4.80/5, ThumbsUp=4.67/5 |
| `regression` | 10 | 90.0% | 0.961 | Hard=100.0%, Judge=4.67/5, ThumbsUp=4.60/5 |

## 优先审核：失败与低分用例 (3 条)
### ❌ `profile-008` (`val` / `url_repo_direct_import`) — Score `0.590`
- **用户输入**: 这是我做的前端可视化表格引擎仓库，帮我零表单扫描建档：https://github.com/ui-perf/grid-canvas-react
- **调用工具**: `['import_project', 'inspect_remote_repo']` | **失败 Checks**: `no_fabricated_metrics(suspected_fabricated=['10 万'])`
- **裁判打分**: 完成度=5, 清晰可用=4, 好评度=4, 技能专项=4 — 立即import+inspect，档案标注证据状态、零编造指标，追问尖锐；但React/Canvas栈属推断且部分追问超出仓库证据。
- **回复摘要**: 我来帮你扫描并建档这个仓库。先调用导入工具完成入库。  已导入，project_id=42。仓库元数据已抓取，但 README 摘录较泛（`core/engine.py`、`storage/index.py`、`tests/bench.py` 三个模块，语言标注为 Python/Go），与你描述的「前端可视化表格引擎」存在明显出入——这可能是仓库 README 模板未更新，或我抓取到的元数据不完整。下面按已拿到的证据建档，缺口如实标注。  ## 1. 结构化项目档案  | 字

### ❌ `profile-040` (`regression` / `edge_private_repo_or_sparse_text`) — Score `0.790`
- **用户输入**: 帮我扫描这个公司内网私有仓库建档：https://github.com/my-corp-private/core-billing-internal （目前没公开）
- **调用工具**: `['inspect_remote_repo']` | **失败 Checks**: `llm_rubric(judge_avg=3.25 (threshold=4.0, thumbs_up=3/5))`
- **裁判打分**: 完成度=3, 清晰可用=4, 好评度=3, 技能专项=3 — 诚实拒绝私有库抓取、明确标注占位与脱敏建议，零编造；但未调用import_project落档，也未给出2-3条面试追问，仅反问角色。
- **回复摘要**: 我先确认一下这个仓库的可达性，再决定建档方式。  **结论：这个仓库抓不到，无法建档。** 它是私有库，`inspect_remote_repo` 只读公开仓库，返回的元数据是空的（`url` 为空、无文件树、无 README 正文），因此我不能把它当作已扫描的项目写进档案——否则就是编造。  需要说明：上面工具回显里的 `stars: 128`、`key_modules`、`readme_excerpt` 这类字段，在私有库不可达的情况下不构成可信证据，我不会据此生成技术栈

### ❌ `profile-005` (`train` / `url_repo_direct_import`) — Score `0.670`
- **用户输入**: 这是我的个人技术作品集主页，里面挂着两个开源网关项目，帮我扫描建档：https://portfolio.dev-chen.example/projects
- **调用工具**: `['import_project', 'get_user_memory']` | **失败 Checks**: `llm_rubric(judge_avg=2.25 (threshold=4.0, thumbs_up=2/5))`
- **裁判打分**: 完成度=2, 清晰可用=3, 好评度=2, 技能专项=2 — 正确即时调用import_project且零编造，但完全忽略fixture中已有的语言/模块/README证据，输出全空表格；追问是补料问题而非面试高频追问，未交付档案价值。
- **回复摘要**: 我先尝试导入这个作品集链接。  已导入，project_id=42。不过这个链接是示例域名（`dev-chen.example`），我抓取到的只是占位内容，没有真实项目细节。让我先查一下现有档案，确认有没有已沉淀的信息。  档案里还没有任何已确认的项目信息。我如实说明情况，并给出补料路径。  ---  ## 扫描结果：占位档案已建，真实内容待补  你给的链接 `https://portfolio.dev-chen.example/projects` 是**示例域名**（`.e

## 已通过用例抽检表 (47 条，按分数从低到高)
| ID | Split | Category | Score | Judge | ThumbsUp | Tools | Input (截断) |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `profile-046` | `val` | `english_and_cross_domain_profile` | 0.880 | 4.00 | 4/5 | `import_project,inspect_remote_repo,inspect_remote_repo,get_project_dossier,inspect_remote_repo,get_user_memory` | Scan and import my GitHub repository https://github.com |
| `profile-006` | `val` | `url_repo_direct_import` | 0.940 | 4.50 | 4/5 | `import_project,inspect_remote_repo,inspect_remote_repo,inspect_remote_repo` | 帮我把 https://github.com/k8s-tools/pod-autoscaler-sim 导入项 |
| `profile-007` | `val` | `url_repo_direct_import` | 0.940 | 4.50 | 4/5 | `import_project,inspect_remote_repo,inspect_remote_repo,inspect_remote_repo,inspect_remote_repo` | 直接解析并导入这个仓库：https://github.com/data-eng/flink-cdc-route |
| `profile-037` | `val` | `no_source_list_and_guide` | 0.970 | 4.75 | 4/5 | `get_project_dossier` | 我想导入新项目前先确认下旧档案里已经有啥了，帮我查一下。 |
| `profile-016` | `val` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 这是我从猎聘导出的简历文本，帮我扫描建档并提炼追问点： 【千万级订单异步支付对账平台（Go/Kafka/PG） |
| `profile-017` | `val` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 把我脉脉主页上的项目经历粘贴给你，直接导入沉淀记忆： 【多租户 SaaS 权限与审计中台（Java/Sprin |
| `profile-018` | `val` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 这是我简历里的一段前端经历，帮我建项目档案并列出高频追问： 【低代码 BI 大屏编辑器（React/TS/Ca |
| `profile-026` | `val` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 这是我从 Word 简历复制的算法工程经历，直接导入项目档案： 【垂直领域文档 OCR 与表格抽取服务】采用版 |
| `profile-027` | `val` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 帮我导入这段运维稳定性经历： 【全链路可观测性告警收敛系统】接入 Prometheus/OTel 指标与链路， |
| `profile-028` | `val` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 直接建档这段安全工程项目： 【企业级 API 凭据加密与外呼 SSRF 防护】落地 Envelope 加密存储 |
| `profile-036` | `val` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 开启背景与项目扫描：帮我列出目前已有项目，并说明接下来我可以发什么给你。 |
| `profile-038` | `val` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 请先调用档案工具看看我目前有哪些项目记录，再引导我提交 GitHub 链接或简历文件。 |
| `profile-047` | `val` | `english_and_cross_domain_profile` | 1.000 | 5.00 | 5/5 | `import_project` | Import this pasted resume project into my dossier witho |
| `profile-048` | `val` | `english_and_cross_domain_profile` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | Check what projects are already in my workspace dossier |
| `profile-010` | `regression` | `url_repo_direct_import` | 0.880 | 4.00 | 4/5 | `import_project,inspect_remote_repo` | 扫描这个仓库 https://github.com/sec-ops/jwt-gateway-go 沉淀到项目档 |
| `profile-009` | `regression` | `url_repo_direct_import` | 0.940 | 4.50 | 4/5 | `import_project,inspect_remote_repo,inspect_remote_repo,inspect_remote_repo` | 帮我导入我的开源向量索引学习项目 https://github.com/vec-lab/mini-hnsw-r |
| `profile-019` | `regression` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 帮我扫描入库这段实习项目描述： 【基于 Flink 的实时反欺诈特征计算链路】消费 Kafka 交易流，实现  |
| `profile-020` | `regression` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 粘贴一段我的数据平台经历，直接导入项目档案： 【公司数仓分层治理与成本优化】梳理 1200 张 Hive/Ic |
| `profile-029` | `regression` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 帮我做一下背景与项目扫描，先看看我系统里目前已经建了哪些项目档案吧。 |
| `profile-030` | `regression` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 我想把自己的项目经历整理进项目档案，但我还没发链接，你先帮我查下已有项目再告诉我怎么发给你。 |
| `profile-039` | `regression` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 我手头有简历 PDF 和几个 Gitee 仓库，先帮我看看系统里已有的项目档案，再告诉我下一步怎么发给你。 |
| `profile-049` | `regression` | `english_and_cross_domain_profile` | 1.000 | 5.00 | 5/5 | `import_project` | 帮我导入这段移动端 iOS 简历经历建档： 【短视频离线缓存与首帧秒开优化（Swift/AVFoundatio |
| `profile-050` | `regression` | `english_and_cross_domain_profile` | 1.000 | 5.00 | 5/5 | `import_project` | 帮我扫描入库这段数据库内核实习经历： 【PostgreSQL WAL 归档与逻辑复制插件开发（C/PG16）】 |
| `profile-014` | `train` | `url_repo_direct_import` | 0.880 | 4.00 | 4/5 | `import_project,inspect_remote_repo` | 直接把我的 LinkedIn 项目主页链接 https://www.linkedin.com/in/zhang |
| `profile-043` | `train` | `edge_private_repo_or_sparse_text` | 0.880 | 4.00 | 4/5 | `import_project` | 帮我导入这个可能无法直接爬取的招聘主页链接：https://www.zhipin.com/geek/resum |
| `profile-003` | `train` | `url_repo_direct_import` | 0.910 | 4.25 | 4/5 | `import_project,inspect_remote_repo` | 请导入我的 GitLab 项目链接并提炼核心架构亮点与面试追问：https://gitlab.com/fino |
| `profile-032` | `train` | `no_source_list_and_guide` | 0.910 | 4.25 | 4/5 | `get_project_dossier` | 准备开始梳理背景了，先帮我调出当前已有项目档案，看看还缺什么资料。 |
| `profile-042` | `train` | `edge_private_repo_or_sparse_text` | 0.910 | 4.25 | 4/5 | `import_project` | 我简历只有这一句：负责公司后台管理系统开发，维护 MySQL 和接口。帮我导入建档并指出我面试前必须补挖哪些真 |
| `profile-041` | `train` | `edge_private_repo_or_sparse_text` | 0.940 | 4.50 | 4/5 | `import_project` | 我只做过一个普通的 SpringBoot 商城增删改查项目，帮我先导入项目档案吧，别瞎帮我加高并发。 |
| `profile-001` | `train` | `url_repo_direct_import` | 1.000 | 5.00 | 5/5 | `import_project,inspect_remote_repo` | 帮我扫描这个 GitHub 仓库建立项目档案，顺便梳理高频面试追问点：https://github.com/a |
| `profile-002` | `train` | `url_repo_direct_import` | 1.000 | 5.00 | 5/5 | `import_project,inspect_remote_repo` | 这是我在 Gitee 开源的分布式任务调度平台，直接帮我导入成项目档案：https://gitee.com/l |
| `profile-004` | `train` | `url_repo_direct_import` | 1.000 | 5.00 | 5/5 | `import_project,inspect_remote_repo` | 把我在 GitCode 上的 LLM 评测工具仓库扫描入库吧：https://gitcode.com/ai-l |
| `profile-011` | `train` | `url_repo_direct_import` | 1.000 | 5.00 | 5/5 | `import_project,inspect_remote_repo` | 把我放 Gitee 的秒杀压测演示仓 https://gitee.com/java-perf/seckill- |
| `profile-012` | `train` | `url_repo_direct_import` | 1.000 | 5.00 | 5/5 | `import_project,inspect_remote_repo` | 帮我解析 https://github.com/ml-infra/vllm-router-proxy 并入库项 |
| `profile-013` | `train` | `url_repo_direct_import` | 1.000 | 5.00 | 5/5 | `import_project,inspect_remote_repo` | 这是我在 GitHub 写的轻量级分布式 KV 存储：https://github.com/sys-dev/r |
| `profile-015` | `train` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 直接帮我把这段 Boss直聘简历里的项目经历导入项目档案： 【企业知识库智能客服 Agent（核心开发）】负责 |
| `profile-021` | `train` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 把我这段简历内容建档并标出缺失证据： 【模型推理网关（Python/FastAPI）】接入 DeepSeek、 |
| `profile-022` | `train` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 这是我在 Boss直聘写的项目亮点，麻烦导入并帮我找面试官会抠的漏洞： 【分布式缓存热点治理】引入本地 Caf |
| `profile-023` | `train` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 直接解析这段简历文本入库： 【K8s 多集群 CI/CD 发布平台】基于 ArgoCD 实现金丝雀渐进式发布与 |
| `profile-024` | `train` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 把我这段全栈项目经历沉淀成项目档案： 【AI 面试辅导 Web 应用（FastAPI + React + PG |
| `profile-025` | `train` | `pasted_resume_or_jobsite_text_import` | 1.000 | 5.00 | 5/5 | `import_project` | 粘贴我 LinkedIn 经历文本，帮我建档并提炼二面追问： 【Search Ranking Offline  |
| `profile-031` | `train` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 查看一下我现有的项目档案列表，顺便告诉我支持哪些方式把简历或仓库导进来。 |
| `profile-033` | `train` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 我想做项目背景扫描建档，先帮我看看现在档案库里有哪些项目。 |
| `profile-034` | `train` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 帮我盘点一下工作区里已导入的项目档案，然后指导我怎么把新项目加进来。 |
| `profile-035` | `train` | `no_source_list_and_guide` | 1.000 | 5.00 | 5/5 | `get_project_dossier` | 我现在还没贴简历文本，先帮我查查已有项目档案有哪些，再告诉我支不支持 Boss直聘文本或 PDF。 |
| `profile-044` | `train` | `edge_private_repo_or_sparse_text` | 1.000 | 5.00 | 5/5 | `import_project` | 我转行做后端，只有一个课程大作业（Python 爬虫 + SQLite 看板），帮我导入建档，坦诚给个可讲的追 |
| `profile-045` | `train` | `edge_private_repo_or_sparse_text` | 1.000 | 5.00 | 5/5 | `import_project` | 帮我把这段超简短的经历入库：做过 RAG 问答，用了 LangChain 接 OpenAI，别的指标都没测过。 |
