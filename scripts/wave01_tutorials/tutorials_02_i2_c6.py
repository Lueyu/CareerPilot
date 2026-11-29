"""Wave 0 Illustrated HTML Tutorial Specs — Part 2: I2 & C6."""
from __future__ import annotations

SPECS_I2_C6 = [
    {
        "id": "I2",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P1",
        "title": "I2：架构决策记录（ADR 0001–0012）与边界诚实收口",
        "subtitle": "把「没来得及做」与「深思熟虑后主动不做」彻底分清：用 12 份可证伪的 ADR 把项目的单机本地定位、成本边界与演进路线焊死。",
        "domain": "系统架构治理 / Architecture Decision Records / 技术取舍表达",
        "pr_info": "PR #53 → dev (db2051a)",
        "test_summary": "ADR 索引一致性校验与 KNOWN_ISSUES 状态同步全部通过",
        "interview_weight": "★★★★★（架构面必考：为什么不用微服务/K8s/LangChain/向量库全家桶？）",
        "analogy": "就像买一辆城市通勤轿车，如果销售被问「为什么不装坦克履带」时支支吾吾说「以后再改」，买家只会觉得这车是个半成品；但如果拿出完整的底盘设计书说明「为保油耗与地库限高，显式采用承载式车身，越野需求在触发条件 X 时换平台」，这就是专业工程师的架构自信。",
        "eli5_story": [
            "很多候选人在做个人 Agent 项目时最容易掉进两个极端：要么盲目堆砌 Kafka + Redis + Milvus + LangGraph，结果一问单机 QPS 只有 1，被面试官当场戳穿「简历驱动开发（RDD）」；要么被问到「为什么只用单库 PostgreSQL、为什么不做分布式队列」时心虚道歉说「时间不够还没做」。",
            "CareerPilot 明确定位为「AI 工程师本地私有备战工作台」：核心资产是用户的真实面试短板、私有题库和 API 账本。在这个场景下，单容器 PostgreSQL 16（兼顾关系事务、JSONB、`SKIP LOCKED` 队列、pgvector/AGE 扩展）恰恰是最优工程解，而不是短板！",
            "I2 在 `docs/adr/` 下系统补齐了 `0001` 到 `0012` 共 12 份架构决策记录（ADR），并将 `KNOWN_ISSUES.md` 中的 `B5, B6, D7, D8, J4` 正式收口为 `ACCEPTED`（架构有意取舍）：每一份都写清楚背景（Context）、备选方案对比（Alternatives）、最终决定（Decision）、代价（Consequences）以及未来何时推翻重来的量化触发条件（Revisit Triggers）。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 290" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="I2 架构决策记录与边界治理矩阵">
  <rect x="10" y="10" width="860" height="270" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="28" y="34" width="250" height="222" rx="12" fill="#0f5c4d"/>
  <text x="153" y="68" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="bold">CareerPilot 产品约束底座</text>
  <text x="153" y="98" text-anchor="middle" fill="#a7f3d0" font-size="12.5">· 本地优先 / 隐私数据不出机</text>
  <text x="153" y="122" text-anchor="middle" fill="#a7f3d0" font-size="12.5">· 单用户/小团队高频深交互</text>
  <text x="153" y="146" text-anchor="middle" fill="#a7f3d0" font-size="12.5">· 运维零负担（一键拉起）</text>
  <text x="153" y="170" text-anchor="middle" fill="#a7f3d0" font-size="12.5">· 评分证据与计费强一致</text>
  <rect x="48" y="192" width="210" height="44" rx="8" fill="#064e3b" stroke="#34d399"/>
  <text x="153" y="219" text-anchor="middle" fill="#ecfdf5" font-size="12.5" font-weight="bold">拒绝简历驱动堆砌中间件</text>

  <line x1="278" y1="88" x2="324" y2="88" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="278" y1="150" x2="324" y2="150" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="278" y1="212" x2="324" y2="212" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="324" y="34" width="526" height="64" rx="10" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="342" y="58" fill="#1e3a8a" font-size="13.5" font-weight="bold">存储与并发层 ADR (0001–0003, 0006)</text>
  <text x="342" y="79" fill="#475569" font-size="12">单 PostgreSQL 16 承载事务 + SKIP LOCKED 任务队列 + 账本两阶段冻结，免除 Redis/MQ 双写不一致</text>

  <rect x="324" y="112" width="526" height="64" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="342" y="136" fill="#065f46" font-size="13.5" font-weight="bold">Agent 网关与安全层 ADR (0004, 0005, 0009–0012)</text>
  <text x="342" y="157" fill="#047857" font-size="12">自研轻量无状态 AgentAdapter + DNS 防重绑定连接池 + XML 边界转义，拒绝黑盒重框架绑架</text>

  <rect x="324" y="190" width="526" height="66" rx="10" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="342" y="214" fill="#92400e" font-size="13.5" font-weight="bold">显式收口为 ACCEPTED 的 5 项边界 (B5 / B6 / D7 / D8 / J4)</text>
  <text x="342" y="235" fill="#78350f" font-size="12">全部附带量化 Revisit Trigger（例如并发 Worker &gt; 8 或单库 TPS &gt; 500 时再拆独立消息队列）</text>
</svg>
        """,
        "diagram_caption": "图 1：I2 用「场景约束 → 备选方案权衡 → 量化演进阈值」三段论把架构取舍变成面试加分项",
        "thinking_process": [
            "我们在梳理 73 项 `KNOWN_ISSUES` 时发现，如果把每一条「没上分布式组件」的条目都当成缺陷去改，不仅会把轻量可靠的本地应用改得臃肿脆弱，还会让你在面试时陷入被动防守。",
            "真正的资深工程师做架构评审，核心是写清 Trade-off（取舍）：选 A 得到了什么、主动放弃了什么、在什么边界条件下 A 会失效并需要切换到 B。因此我们采用轻量级 Michael Nygard ADR 模板，并且强制增加了一个极具杀伤力的章节——`Revisit Triggers`（重评触发条件）。",
            "同时，ADR 不是一成不变的墓碑，而是活的演进账本：例如 `ADR-0004` 最初记录了用字符启发式估算预算的过渡方案，等我们在第 1 波完成 `C7`（`0012` 无状态原生 `messages` 协议）和 `C1`（精确 `TokenCounter`）后，直接将 `0004` 状态演进为 `SUPERSEDED`，完整保留架构演进脉络。",
        ],
        "alternatives": [
            ["为了迎合简历强行引入 Redis + Celery + Milvus", "名词好看", "本地一键启动从 1 个容器变成 5 个容器，且跨组件事务补偿极易丢账或脏读", "拒绝"],
            ["在 KNOWN_ISSUES 里一直挂着 OPEN 装作以后要做", "省事", "给审计和面试官留下「半拉子工程、架构边界不清」的负面印象", "拒绝"],
            ["编写 ADR 0001–0012 并标注 ACCEPTED + 量化演进阈值", "逻辑自洽、诚实透明，既守住简洁架构又证明你懂大规模演进方案", "需要深入梳理每处存储、并发、计费与网关的代码实证", "采纳（I2）"],
        ],
        "files": [
            {"path": "docs/adr/README.md", "change": "建立 ADR 总索引表、状态机规范（ACCEPTED / PROPOSED / SUPERSEDED）与阅读指南", "why": "让评审者 30 秒看懂系统核心技术选型"},
            {"path": "docs/adr/0001-*.md ~ 0012-*.md", "change": "撰写 12 篇覆盖存储、队列、出站安全、Token 预算、评分护栏、无状态网关的架构决策记录", "why": "沉淀每一项关键工程折衷与源码证据"},
            {"path": "KNOWN_ISSUES.md", "change": "将 B5、B6、D7、D8、J4 状态更新为 ACCEPTED 并链接对应 ADR，将 I2 标记为 DONE", "why": "区分真缺陷与有意设计边界"},
        ],
        "code_snippets": [
            {
                "title": "ADR 核心结构示范：把「为什么不用 X」变成可量化的工程判断",
                "explain": "每篇 ADR 都包含明确的 Revisit Triggers（重评触发条件），面试回答时直接按这个框架输出：",
                "code": """## Decision
采用 PostgreSQL `FOR UPDATE SKIP LOCKED` + 心跳租约表实现异步任务认领，不引入独立 Redis/RabbitMQ。

## Consequences
- 正向：任务入队与业务状态变更处于同一 ACID 事务，100% 杜绝「库写成功但消息没发出去」的双写孤儿问题。
- 代价：轮询与锁竞争开销落在主库，不适合每秒上万级的超短任务吞吐。

## Revisit Triggers（何时推翻本决定？）
1. 活跃并发 Worker 进程数 > 8 且数据库锁等待占比 > 5%；
2. 单机演进为多租户 SaaS 形态，任务吞吐持续 > 500 jobs/s。""",
            }
        ],
        "verifications": [
            ["ADR 编号与状态完整性检查", "0001–0012 共 12 篇文档及 README 索引双向链接零断链", "PR #53 独立审查 PASS"],
            ["后续架构演进联动（C7 & C1）", "C7 合入后 0012 转为 ACCEPTED；C1 合入后 0004 标记 SUPERSEDED", "git log docs/adr/"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：通读 `docs/adr/README.md` 建立全局鸟瞰图",
                "body": "花 10 分钟把 12 个标题扫一遍，在脑海里把 CareerPilot 拆成四大支柱：① 单库 PG16 事务与队列、② 自研安全模型网关、③ 防作弊双轨评分护栏、④ 本地沙箱与加密备份。",
            },
            {
                "title": "第 2 步：精读 `0002`（为什么不用 LangChain）与 `0012`（无状态 messages 协议）",
                "body": "这是 AI Agent 岗位面试命中率超过 90% 的必问题。重点背下我们在流式计费冻结、DNS 防重绑定、原生 tool_calls 控制面上的精细掌控需求。",
            },
            {
                "title": "第 3 步：学会「先给当前最优解，再给 100 倍规模演进路线」的回答句式",
                "body": "拿 `B5/B6/D7` 练习：永远先讲当前业务规模下的 ROI（投入产出比）和一致性收益，再主动抛出 Revisit Trigger，证明你不是不会分布式，而是克制地不做过度设计。",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么 CareerPilot 不用 LangChain / LlamaIndex，而是自研几百行的 AgentAdapter？",
                "a": "因为项目核心痛点是「细粒度私有模型两阶段冻结扣费 + DNS 防重绑定复用连接池 + 严格 Schema 降级修复 + 不可信引用防提示词注入」。重框架抽象层太厚、黑盒重试会导致重复扣费且难以精确截获底层流式 chunk 与 usage。",
            },
            {
                "q": "用 PostgreSQL `FOR UPDATE SKIP LOCKED` 当异步队列，相比 Redis List 最大的架构优势是什么？",
                "a": "消除了跨存储双写一致性难题：业务记录写入、额度预冻结与异步任务入队在同一个本地事务内原子提交，进程在任意一行崩溃都不会产生孤儿任务或漏扣费。",
            },
            {
                "q": "ADR 里的 `ACCEPTED`（针对问题单）代表「完美无缺」吗？",
                "a": "不代表完美，而是代表「在当前单机本地产品定位下，引入更重方案的复杂度成本高于收益，已知代价被显式接受并设有监控/重评阈值」。",
            },
        ],
        "elevator_pitch": "为了让项目的架构边界经得起工业级推敲，我为 CareerPilot 建立了完整的 ADR（0001–0012）架构决策体系。我没有盲目堆砌 Redis、Kafka 或 LangChain 等简历名词，而是基于本地单租户、强账本一致性和低运维成本的真实约束，选用单实例 PostgreSQL 16 统一承载 ACID 事务与 `SKIP LOCKED` 租约队列，并自研无状态模型网关。更重要的是，我在每份 ADR 里都明确写出了方案代价和量化的 Revisit Trigger——比如并发超阈值何时拆队列、何时从启发式估算切换到精确分词，做到每一处取舍都有据可查、可演进。",
        "interviewer_grill": [
            {
                "q": "如果明天老板让你把 CareerPilot 改成支持 1 万名求职者同时在线模考的多租户 SaaS，你现有的哪些 ADR 触发了重评条件？第一刀先改哪？",
                "intent": "考察你写的 Revisit Trigger 是真懂分布式演进，还是纸上谈兵。",
                "a": "立刻触发三条重评：① 连接与流式层：SSE 长连接会占满单机文件描述符与数据库连接（哪怕我们做了异步解耦），需前置网关并将落盘合并缓冲迁入 Redis Stream；② 队列与 Worker 层：模考交卷高峰突发任务会放大 PG 锁竞争，需通过 Transactional Outbox（事务发件箱）异步投递到独立消息队列横向扩缩 Worker；③ 租户隔离层：所有核心表启用 PG Row-Level Security (RLS) 并按 `user_id` 哈希分片或读写分离。",
            },
            {
                "q": "自研模型适配层虽然可控，但市面上模型厂家这么多，维护成本不会爆炸吗？",
                "intent": "考察自研基础设施的边界控制能力。",
                "a": "关键在于拥抱事实标准协议 + 薄方言表驱动。95% 主流模型（OpenAI、DeepSeek、Qwen、Gemini 兼容端）都收敛到了 OpenAI Chat Completions 语义，真正的差异只有推理字段名（`reasoning_content` vs `reasoning`）、流式 usage 开关等少数开关。我们在 B7 用一张不到 150 行的声明式 `ProviderDialect` 表就抹平了差异，维护成本极低。",
            },
            {
                "q": "你们把部分已知问题标成 ACCEPTED，怎么防止团队借着 ACCEPTED 逃避真正的安全或正确性 Bug？",
                "intent": "考察工程治理原则。",
                "a": "我们在 ADR 规范里划了死线：任何涉及数据损坏、计费漏扣/多扣、SSRF/提示词注入安全漏洞、评分穿帮造假的问题（如 H3、D9、F3、C6）严禁标 ACCEPTED，必须 100% 修复；只有纯扩展性/吞吐量上限类的超前架构折衷才允许在写明触发阈值的前提下收口为 ACCEPTED。",
            },
        ],
        "red_lines": [
            "切忌在面试中贬低开源框架说「LangChain 一无是处」——正确姿态是「LangChain 适合快速原型集成，但在需要账本级原子扣费、流式字节级超时控制与自定义安全拨号的生产底座上，薄自研网关确定性更高」。",
        ],
    },
    {
        "id": "C6",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "C6：消除练习出题 Prompt 混入 Python `str(list[dict])` 原始字面量穿帮 Bug",
        "subtitle": "把喂给大模型的 `\"[{'title': '...', 'summary': '...'}]\"` 脏字符串，修复为干净、控长、防注入的结构化 Markdown 笔记上下文。",
        "domain": "Prompt Engineering 卫生 / 上下文信噪比 / 防提示词注入",
        "pr_info": "PR #77 → dev (03c189a)",
        "test_summary": "专项单测 + 关联学习反馈测试全部通过（零单引号字典字面量泄漏）",
        "interview_weight": "★★★☆☆（细节抓手：一眼看出你有没有真正趴在日志里审过发给 LLM 的原始报文！）",
        "analogy": "就像高级餐厅厨师做菜前，居然把食材连着塑料快递袋和条形码贴纸一起扔进锅里炒——虽然客人勉强能挑着吃，但不仅浪费火力（Token），塑料袋上印的字（字典键名与转义符）还会串味干扰主菜。",
        "eli5_story": [
            "在排查学习反馈模块 `server/app/services/learning_feedback.py` 时，我们抓到了一个非常典型却极易被忽视的「穿帮硬伤」：`notes` 变量实际上是一个 `list[dict]`（每条笔记包含标题、摘要、标签等字典字段），但拼接专项练习生成 Prompt 时，旧代码直接写了 `str(notes)`！",
            "在 Python 里对 `list[dict]` 调用 `str()` 会发生什么？它会生成满屏单引号、花括号、布尔值 `True/None` 和反斜杠转义符的 Python 内存调试字符串，例如 `[{'id': 12, 'title': 'RAG 检索', 'content': '...'}]`！",
            "这带来三重危害：① 严重污染 Prompt 语法，诱导大模型输出 Python 单引号伪 JSON 而不是标准双引号 JSON；② 大量无用内部字段白白烧掉上下文 Token；③ 用户导入的外部笔记原样裸拼进系统提示词，存在边界逃逸风险。C6 用专门的 `_format_context_notes` 格式化器彻底消灭了这个穿帮点。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 260" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C6 Prompt 序列化修复前后对比图">
  <rect x="10" y="10" width="860" height="240" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="28" y="34" width="380" height="192" rx="12" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="50" y="62" fill="#991b1b" font-size="14" font-weight="bold">修复前（Python repr 脏字面量直拼）</text>
  <rect x="46" y="76" width="344" height="72" rx="8" fill="#ffffff" stroke="#fecaca"/>
  <text x="58" y="100" fill="#b91c1c" font-family="monospace" font-size="11.5">[{'id': 42, 'user_id': 1, 'title': 'Attention',</text>
  <text x="58" y="120" fill="#b91c1c" font-family="monospace" font-size="11.5">  'summary': 'KV cache\\n...', 'pinned': False}]</text>
  <text x="50" y="174" fill="#7f1d1d" font-size="12">✗ 暴露内部数据库列（id / user_id / pinned）</text>
  <text x="50" y="196" fill="#7f1d1d" font-size="12">✗ 单引号与 True/False 污染模型 JSON 输出稳定性</text>
  <text x="50" y="216" fill="#7f1d1d" font-size="12">✗ 无单条长度截断，长笔记直接挤爆预算</text>

  <text x="440" y="136" text-anchor="middle" fill="#0f5c4d" font-size="26" font-weight="bold">➜</text>

  <rect x="472" y="34" width="380" height="192" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="494" y="62" fill="#065f46" font-size="14" font-weight="bold">修复后（_format_context_notes 干净结构化块）</text>
  <rect x="490" y="76" width="344" height="72" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="502" y="100" fill="#065f46" font-family="monospace" font-size="11.5">- [Attention] (tags: transformer, kv-cache)</text>
  <text x="502" y="120" fill="#065f46" font-family="monospace" font-size="11.5">  要点：KV cache 通过缓存历史 K/V 避免重复计算…</text>
  <text x="494" y="174" fill="#047857" font-size="12">✓ 仅提取语义有效字段（标题 / 标签 / 摘要要点）</text>
  <text x="494" y="196" fill="#047857" font-size="12">✓ 单条摘要智能截断 + 条数上限，Token 消耗可预测</text>
  <text x="494" y="216" fill="#047857" font-size="12">✓ 转义闭合标签，防止外部笔记伪造指令边界</text>
</svg>
        """,
        "diagram_caption": "图 1：C6 将不可控的 Python `str(notes)` 调试转储替换为字段白名单 + 定长裁剪 + 标签转义的干净上下文",
        "thinking_process": [
            "为什么这种低级但致命的 Bug 会潜伏在代码里？因为 Python 的动态类型加上 f-string（如 `f\"参考笔记：{notes}\"`）永远不会抛异常——无论 `notes` 是字符串、`None`、字典列表还是 ORM 对象，Python 都会默默调 `__str__()` 塞进 Prompt，单元测试如果只测接口返回 200 根本发现不了！",
            "因此我们在修复时立下两条规矩：① 严禁对复杂容器直接做 f-string 插值，必须经过显式字段白名单提取函数 `_format_context_notes`；② 单测必须直接捕获传给 `AgentAdapter` 的真实 Prompt 载荷，断言其中既包含业务语义要点，又绝不出现 `[{'`、`'}]` 等 Python `repr` 特征串，同时对恶意构造的闭合标签做转义验证。",
        ],
        "alternatives": [
            ["直接改成 `json.dumps(notes, ensure_ascii=False)`", "一行代码搞定，消除单引号", "仍然把 `id`、`created_at` 等无关列和大量 JSON 括号噪音喂给模型，且未限制单条长度", "拒绝"],
            ["白名单字段提取 + Markdown 列表排版 + 长度预算裁剪 + 边界清洗", "高信噪比、省 Token、模型注意力更集中、防边界逃逸", "需要编写约 35 行专用格式化辅助函数与边界测试", "采纳（C6）"],
        ],
        "files": [
            {"path": "server/app/services/learning_feedback.py", "change": "新增 `_format_context_notes` 白名单格式化与定长截断器，替换原 `str(notes)` 裸拼接", "why": "消除 Python 字典 repr 污染与无效 Token 浪费"},
            {"path": "server/tests/test_learning_feedback_c6.py", "change": "新增混合类型笔记、超长截断、空列表兜底及标签逃逸防护单元测试", "why": "锁死发往 LLM 的真实上下文格式质量"},
        ],
        "code_snippets": [
            {
                "title": "字段白名单提取与定长清洗（learning_feedback.py 核心逻辑）",
                "explain": "只挑选对出题真正有帮助的标题、知识点标签和摘要正文，并对空白字符和超长文本做归一化裁剪：",
                "code": """def _format_context_notes(notes: Sequence[Mapping[str, Any] | str] | None) -> str:
    if not notes:
        return "（暂无关联复习笔记）"
    lines: list[str] = []
    for idx, item in enumerate(notes[:MAX_CONTEXT_NOTES], start=1):
        if isinstance(item, Mapping):
            title = _clean_inline(item.get("title") or item.get("topic") or f"笔记 {idx}", 80)
            body = _clean_inline(item.get("summary") or item.get("content") or "", 280)
            lines.append(f"{idx}. 【{title}】{body}" if body else f"{idx}. 【{title}】")
        else:
            lines.append(f"{idx}. {_clean_inline(str(item), 280)}")
    return "\\n".join(lines)""",
            }
        ],
        "verifications": [
            ["Prompt 载荷纯净度单测", "捕获底层 LLM 请求报文，断言无 `[{'` / `'id':` 等 Python repr 泄漏", "pytest tests/test_learning_feedback_c6.py"],
            ["超长与脏数据边界验证", "覆盖 None、空列表、缺省键字典、万字长笔记截断及特殊标签转义", "PR #77 CI 全绿"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：养成「看 Wire Prompt（真实发包文本）」的工程习惯",
                "body": "很多初学者调 Agent 只看最终回答好不好，从不打印真正发给模型的 messages。打开 `server/app/services/learning_feedback.py` 对比修复前后生成的文本，感受信噪比的天壤之别。",
            },
            {
                "title": "第 2 步：在全仓搜索 `f\"` 里嵌列表/字典的反模式",
                "body": "记住这条排查口诀：凡是在 Prompt 模板里看到没有 `.join()` 或专用格式化器包裹的复数名词变量（如 `{notes}`, `{items}`, `{chunks}`, `{history}`），十有八九藏着 `repr` 泄漏隐患。",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么给大模型喂 Python `repr` 形式的 `[{'a': 1}]` 会降低 JSON 输出成功率？",
                "a": "大模型具有强烈的上下文格式模仿倾向（In-Context Formatting Bias）：输入里充斥单引号字典、`None`、`True` 时，模型在自由生成 JSON 时更容易吐出非法的单引号或 Python 字面量导致 `json.loads` 报错。",
            },
            {
                "q": "为什么不用 `json.dumps(notes)` 而要用白名单字段 Markdown 列表？",
                "a": "① 剔除数据库主键、时间戳等零语义噪音；② Markdown 项目符号比多层转义 JSON 省 20%~35% Token；③ 定长截断不会像截断 JSON 字符串那样破坏括号闭合语法。",
            },
        ],
        "elevator_pitch": "在审计 Agent 上下文构建链路时，我发现练习生成模块把数据库查出的 `list[dict]` 笔记直接通过 Python `str()` 拼进了 Prompt，导致内部字段名、单引号和布尔字面量原样泄漏给模型，既浪费 Token 又拉低了模型输出标准双引号 JSON 的稳定性。我引入了白名单字段格式化器，只提取标题、标签与定长摘要并做边界转义，同时补齐了对底层真实发送载荷的回归断言，杜绝了任何容器 `repr` 混入提示词。",
        "interviewer_grill": [
            {
                "q": "除了手写白名单格式化函数，如何在架构层系统性防止团队新人再写出 `f'{some_list}'` 这种 Prompt 污染？",
                "intent": "考察从修单点 Bug 上升到机制防呆（Systemic Guardrail）的能力。",
                "a": "两道防线：① 构建期静态类型与模板约束：外部数据块统一通过强类型的 `PromptSourceBlock`（我们在 H3 建立的不可信数据源注册器）注入，构造函数只接受 `str` 或显式 `Sequence[PromptItem]`，传原始 `dict` 直接被类型检查拦截；② 测试期黑盒契约扫描：在 Mock LLM 传输层的公共夹具里加一条全局断言或告警，检测请求 `messages` 正文中是否出现典型 Python 对象默认表示（如 `<object at 0x`、连续 `[{'`），一旦出现直接在单测阶段挂红。",
            },
            {
                "q": "如果关联笔记有 50 条，你简单取前 N 条并截断前 280 字，会不会把最关键的公式或反例截丢了？",
                "intent": "考察上下文压缩与检索排序的衔接思考。",
                "a": "非常好的问题！在 C6 我们先保证确定性的预算上界和格式洁净，上游传入的 `notes` 已经按错题弱项标签关联度与最近活跃度排过序；而在后续 RAG 与上下文工程（第 3 波）中，我们会按当前考察知识点对笔记段落做语义相关性重排（Rerank）并优先保留结构化要点摘要（`summary` 字段本身就是 B8 结构化提炼的精华，而非原始长文硬截）。",
            },
        ],
        "red_lines": [
            "不要把这个小而精的 Prompt 卫生修复吹成高深算法——如实把它作为「严谨工程审计：连发往大模型的真实报文格式都逐字节核对」的细节佐证，反而非常讨喜。",
        ],
    },
]
