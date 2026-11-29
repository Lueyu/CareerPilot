"""Wave 0 Illustrated HTML Tutorial Specs — Part 2: I2 & C6."""
from __future__ import annotations

SPECS_I2_C6 = [
    {
        "id": "I2",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P1",
        "title": "I2：架构决策记录（ADR 0001–0012）与 ACCEPTED 取舍边界收口",
        "subtitle": "把「没来得及做」与「深思熟虑后主动取舍」彻底分清：用 12 份编号化 ADR 沉淀全局并发锁、Fail-Closed 评分、零厂商 SDK、预留结算账本与复核触发条件。",
        "domain": "系统架构治理 / Architecture Decision Records / 技术取舍表达",
        "pr_info": "PR #53 → dev (db2051a)",
        "test_summary": "ADR 0001–0012 索引与 KNOWN_ISSUES ACCEPTED 状态对账一致",
        "interview_weight": "★★★★★（架构面必考：为什么单并发锁？为什么不用厂商 SDK？什么时候推翻重来？）",
        "analogy": "就像买一辆城市通勤轿车，如果工程师被问「为什么不装越野差速锁」时支支吾吾说「以后再补」，面试官只会觉得这是个半成品；但如果拿出完整底盘设计书说明「单租户本地工作台为保上游速率配额与零双写事故，显式采用 PG 事务级 advisory lock，并在多租户并发超阈值时按分片锁演进」，这就是高级工程师的架构自信。",
        "eli5_story": [
            "很多候选人在做个人 Agent 项目时最容易掉进两个极端：要么盲目堆砌 Kafka + Redis + LangChain 全家桶，结果本地启动要拉 6 个容器、一断网就丢账；要么被问到「为什么后台队列单并发、为什么不做代码执行沙箱」时心虚道歉说「时间不够还没做」。",
            "CareerPilot 明确定位为「AI 工程师本地私有备战工作台」：核心红线是保护个人数据、评分证据真实性与私有 API 预算不透支。在这个前提下，很多克制的设计（如 `ADR-0001` 全局单并发防打爆个人 API 限流、`ADR-0002` 评分证据不足宁可标 `INSUFFICIENT_EVIDENCE` 绝不伪造分数、`ADR-0003` 不引入隐式重试的厂商重 SDK）恰恰是深思熟虑的工程亮点！",
            "I2 在 `docs/adr/` 下建立了完整的 `0001`–`0012` 编号化架构决策记录体系，并将 `KNOWN_ISSUES.md` 中的 `B5, B6, D7, D8, J4` 五项正式收口为 `ACCEPTED`：每篇都严格包含背景、决定、备选方案、正负面代价、面向面试的诚实表述口径以及量化的**复核触发条件（Revisit Triggers）**。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 295" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="I2 ADR 0001-0012 架构决策全景矩阵">
  <rect x="10" y="10" width="860" height="275" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="28" y="34" width="248" height="226" rx="12" fill="#0f5c4d"/>
  <text x="152" y="66" text-anchor="middle" fill="#ffffff" font-size="14.5" font-weight="bold">CareerPilot 四大架构铁律</text>
  <text x="152" y="96" text-anchor="middle" fill="#a7f3d0" font-size="12">1. 评分与证据 Fail-Closed (0002)</text>
  <text x="152" y="120" text-anchor="middle" fill="#a7f3d0" font-size="12">2. 预留先行防取消账本 (0008)</text>
  <text x="152" y="144" text-anchor="middle" fill="#a7f3d0" font-size="12">3. 零厂商重 SDK 直连可控 (0003)</text>
  <text x="152" y="168" text-anchor="middle" fill="#a7f3d0" font-size="12">4. 不可信输入硬隔离 (0009/0010)</text>
  <rect x="46" y="192" width="212" height="48" rx="8" fill="#064e3b" stroke="#34d399"/>
  <text x="152" y="213" text-anchor="middle" fill="#ecfdf5" font-size="12" font-weight="bold">动态演进生命周期：</text>
  <text x="152" y="231" text-anchor="middle" fill="#fde68a" font-size="11">0004 已被 C1 正式标为 SUPERSEDED</text>

  <line x1="276" y1="84" x2="320" y2="84" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="276" y1="150" x2="320" y2="150" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="276" y1="216" x2="320" y2="216" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="320" y="32" width="530" height="66" rx="10" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="338" y="56" fill="#1e3a8a" font-size="13.5" font-weight="bold">并发、账本与安全底座 ADR (0001, 0002, 0008, 0009, 0010)</text>
  <text x="338" y="77" fill="#475569" font-size="11.8">advisory lock 串行认领决策 · 评分拒造假 · 预留-结算账本 · 字面 IP 直拨 · 子进程解析池</text>

  <rect x="320" y="112" width="530" height="66" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="338" y="136" fill="#065f46" font-size="13.5" font-weight="bold">网关协议与分词演进 ADR (0003, 0004 → SUPERSEDED, 0012)</text>
  <text x="338" y="157" fill="#047857" font-size="11.8">httpx 直连可控超时与计费 · C7 原生无状态 messages 协议 · C1 取代早期 UTF-8 字节估算</text>

  <rect x="320" y="192" width="530" height="68" rx="10" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="338" y="216" fill="#92400e" font-size="13.5" font-weight="bold">显式收口 ACCEPTED 的五项战略取舍 (0005, 0006, 0007, 0011)</text>
  <text x="338" y="237" fill="#78350f" font-size="11.8">B5 策略激活熔断 · B6 确定性学习计划 · D7 静态代码评审不执行沙箱 · D8/J4 延后多模态播客评测</text>
</svg>
        """,
        "diagram_caption": "图 1：I2 架构决策体系（0001–0012）——既沉淀核心安全/账本不变量，又忠实记录如 0004→C1 的架构升级轨迹",
        "thinking_process": [
            "梳理 73 项 `KNOWN_ISSUES` 时，最重要的一步是把「真缺陷（如 C6 题干字面量污染、C7 单字符串反模式、D9 单字绕过）」与「有意架构边界（如 D7 不在用户本机直接跑不可信代码、B5 小样本下熔断在线策略自激活）」严格分开。",
            "我们在编写 ADR 时坚持两条硬标准：① 绝不粉饰太平——每篇 ADR 的「后果」小节必须如实写出负面代价与已知短板（例如 `ADR-0001` 直言 `pg_advisory_xact_lock` 全局单并发在多用户场景下会排队，但换来了单用户私有 API 绝不并发打爆上游 TPM 限流且认领事务锁不跨网络窗口）；② 必须给出可证伪的「复核触发条件」，说明未来业务形态变化时如何按 `workspace_id % N` 分片锁或 `FOR UPDATE SKIP LOCKED` 横向扩展。",
            "更棒的是，ADR 体系在今晚的实战中已经发挥了动态演进价值：第 1 波 `C7` 落地后我们将 `0012-native-multiturn-gateway-and-focused-workflow-scope.md` 推进为 `ACCEPTED`，`C1` 落地后我们将启动期的 `0004-utf8-byte-token-budget.md` 正式标为 `SUPERSEDED`，让面试官看到一条清晰、诚实的系统成长脉络。",
        ],
        "alternatives": [
            ["为了简历好看强塞重型厂商 SDK、分布式 MQ 与本地代码执行容器", "技术名词堆得多", "隐式重试破坏 E2 两阶段账本精确性，重容器破坏本地一键启动体验并引入宿主机逃逸风险", "拒绝"],
            ["在 KNOWN_ISSUES 里把不做的功能一直挂着 OPEN", "省去写文档时间", "显得项目到处是未完工半成品，缺乏产品与架构定力", "拒绝"],
            ["建立编号化 ADR 0001–0012 + 明确 ACCEPTED 表述口径与复核条件", "边界清晰、论据扎实，把『为什么不做』变成展示工程判断力的加分项", "需逐篇核对真实代码实现与历史演进事实", "采纳（I2）"],
        ],
        "files": [
            {"path": "docs/adr/README.md", "change": "建立 ADR 0001–0012 总索引表、状态机规范（PROPOSED / ACCEPTED / DEPRECATED / SUPERSEDED）及第 1 波细则归档", "why": "让评审者 1 分钟掌握全局架构取舍"},
            {"path": "docs/adr/0001-*.md ~ 0012-*.md", "change": "编写覆盖单并发锁(0001)、fail-closed 评分(0002)、零厂商 SDK(0003)、私有账本(0008)、IP 直拨(0009)、无状态多轮网关(0012)及 ACCEPTED 项的 12 篇决策记录", "why": "锚定每一处核心设计背后的工程权衡"},
            {"path": "KNOWN_ISSUES.md", "change": "将 B5、B6、D7、D8、J4 标记为 ACCEPTED 并关联对应 ADR，I2 标记为 DONE", "why": "聚焦核心 Agent 战役，冻结低 ROI 外围项"},
        ],
        "code_snippets": [
            {
                "title": "ADR 真实索引结构示范（摘自 docs/adr/README.md）",
                "explain": "熟记这几条核心 ADR 编号与核心论点，面试官问任何架构选型都能对答如流：",
                "code": """0001: 后台任务全局单并发 (ACCEPTED) — pg_advisory_xact_lock 串行化评分与项目分析认领决策，锁不跨网络执行窗口
0002: 评分与证据链 fail-closed (ACCEPTED) — 样本不足标 INSUFFICIENT_EVIDENCE，未执行验证禁止伪装成已验证
0003: 不引入 LLM 与可观测性厂商 SDK (ACCEPTED) — httpx 直连兼容接口，避免黑盒隐式重试破坏计费与流式控制
0004: 用 UTF-8 字节估算 token 预算 (SUPERSEDED) — 已由 C1 模型感知 TokenCounter 正式取代
0012: 原生多轮消息网关契约与收敛状态验证工作流 (ACCEPTED) — 升级 AgentAdapter.complete，仅保留 mock 工作流""",
            }
        ],
        "verifications": [
            ["ADR 索引与文件完整性核对", "0001–0012 及 11 篇第 1 波专项细则双向链接全部有效", "PR #53 独立审查 PASS"],
            ["第 1 波架构状态联动验证", "0012 推进为 ACCEPTED、0004 演进为 SUPERSEDED 均已合入 dev", "docs/adr/README.md"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：通读 `docs/adr/README.md` 建立 12 条决策索引卡",
                "body": "花 10 分钟把 `0001`–`0012` 的一句话摘要过一遍，尤其分清 `0001`（全局单并发锁）、`0002`（评分 fail-closed）与 `0003`（不引入厂商 SDK）各自解决的痛点。",
            },
            {
                "title": "第 2 步：精读 `0003`（零厂商 SDK）与 `0008`（预留先行账本）的联动逻辑",
                "body": "理解为什么一旦引入 `openai` 官方 SDK 默认的后台自动重试（`max_retries=2`），在网络超时场景下就会绕过我们的 `PrivateModelCall` 预留闸门偷偷发 3 次付费请求——这就是自研薄网关的硬核理由！",
            },
            {
                "title": "第 3 步：掌握五项 `ACCEPTED`（`0005/0006/0007/0011`）的诚实回答模板",
                "body": "比如被问代码沙箱（`D7 / ADR-0007`）：先坦诚说明当前桌面个人版采用静态评审并强制打 `NOT_EXECUTED` 标签防伪造，再讲清若做多租户沙箱需采用 gVisor/Firecracker 无网只读容器 + `rlimit/seccomp`。",
            },
        ],
        "self_quiz": [
            {
                "q": "根据 ADR-0003，为什么 CareerPilot 不用官方 `openai` Python SDK 或 LangChain，而用 `httpx` 直连？",
                "a": "① 阻止 SDK 内部黑盒自动重试绕过 `PrivateModelCall` 每次网络请求必须独立预留计费的红线；② 需要底层挂载 `PinnedModelTransport` 在 TCP 拨号瞬间钉死已核验公网 IP 防 DNS Rebinding；③ 精细控制流式首包/空闲超时与多厂商方言字段。",
            },
            {
                "q": "ADR-0001 中评分和项目分析 Worker 为什么用 `pg_advisory_xact_lock` 限制单并发，而不是一开始就开 16 路并发？",
                "a": "单用户本地备战场景受限于个人 API Key 严格的 RPM/TPM 速率配额与日预算，单并发串行认领（且事务锁仅在毫秒级认领决策期持有、绝不跨长耗时 LLM 网络请求持有！）能避免自相踩踏触发 429 风暴；多租户扩展时可平滑切换为 `FOR UPDATE SKIP LOCKED`（如播客队列已采用）或按 `workspace_id % N` 分片锁。",
            },
            {
                "q": "当早期架构假设被新实现推翻时（如 ADR-0004 的 UTF-8 字节估算），应该直接删掉 0004 文件吗？",
                "a": "不删！应将其状态更新为 `SUPERSEDED` 并注明由 `C1 TokenCounter` 取代，保留历史演进上下文，证明架构是在持续迭代优化的。",
            },
        ],
        "elevator_pitch": "为了让项目的每一处技术选型都经得起深挖，我建立了编号化的 ADR（0001–0012）架构决策记录体系。比如用 `ADR-0003` 与 `0009` 解释为什么不用黑盒厂商 SDK 而用 `httpx` 配合字面 IP 绑定传输层——既防止隐式重试绕过 `ADR-0008` 的两阶段计费账本，又根除 DNS Rebinding；用 `ADR-0002` 确立评分证据链的 Fail-Closed 铁律；同时对不做本地不可信代码执行沙箱（`0007`）、小样本下熔断策略在线自激活（`0005`）等五项 `ACCEPTED` 边界给出诚实代价分析与量化的复核触发条件。",
        "interviewer_grill": [
            {
                "q": "你在 ADR-0001 写了评分与项目分析 Worker 用全局 advisory lock 串行认领；如果持有锁期间调大模型卡了 60 秒，岂不是把数据库锁死 60 秒？",
                "intent": "考察数据库事务锁粒度与长耗时外部 IO 分离的底线意识！",
                "a": "绝对不会跨网络请求持锁！`ADR-0001` 特别强调了『锁不跨网络执行窗口』：`pg_advisory_xact_lock` 只包裹毫秒级的『检查无其它运行中步骤并写入租约状态提交』这一个极短数据库事务；事务 `COMMIT` 释放数据库锁之后，Worker 才去发起耗时几十秒的大模型网络请求，期间靠数据库里的确认租约（Lease + Heartbeat）维持互斥。",
            },
            {
                "q": "如果明天把 CareerPilot 演进成 500 人训练营共用的多租户服务，ADR-0001 的复核条件触发后怎么改最小代价支持横向扩容？",
                "intent": "考察从单机串行到多 Worker 并发消费的平滑演进能力。",
                "a": "分两步平滑升级：① 将认领事务从全局单个 `advisory_lock` 改为按 `workspace_id` 维度的锁或直接复用项目中播客任务已验证的 `SELECT ... FOR UPDATE SKIP LOCKED` 模式，保证单租户内部有序控速、不同租户之间多 Worker 并行吞吐；② 搭配第 4 波 `F1` 的 PG 持久化 Outbox 表替代单机本地结果回执文件，即可无状态横向拉起多个 Worker 容器。",
            },
        ],
        "red_lines": [
            "记准编号：0001 是全局单并发认领锁，0002 是评分与证据链 fail-closed，0003 是不引入厂商 SDK，0004（已 SUPERSEDED）是早期字节估算，0012 是原生多轮网关与收敛 `mock` 工作流——千万别张冠李戴。",
        ],
    },
    {
        "id": "C6",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "C6：修复专项练习题干裸拼 Python 列表字面量 `['...']` 穿帮缺陷",
        "subtitle": "把直接暴露给用户界面的 `\"相关已确认学习背景：['笔记1', '笔记2']\"` 源码级穿帮，修复为类型安全、去重干净的 Markdown 项目列表。",
        "domain": "数据展示与快照洁净度 / 动态类型防御式编程 / 学习闭环体验",
        "pr_info": "PR #77 → dev (03c189a)",
        "test_summary": "36 项隔离测试（test_c6_practice_prompt_notes.py + 学习反馈套件）全部通过",
        "interview_weight": "★★★☆☆（消灭演示现场一眼穿帮：任何面向用户的题干与持久化快照绝不泄漏 Python `repr`！）",
        "analogy": "就像餐厅端上桌的定制菜单上，备注栏居然印着厨房系统里的原始代码数组 `['少盐', '不要香菜']`——虽然字还能认出来，但顾客（面试官）一眼就知道这系统连最基本的输入类型清洗都没做过。",
        "eli5_story": [
            "在学习反馈闭环 `server/app/services/learning_feedback.py` 的 `prepare_path` 函数中，系统会根据考生刚才暴露的失分标准（`goal.success_criteria`）确定性地生成三步递进练习活动（解释机制 → 结合情境 → 设计验证），并附上已确认的关联学习记忆 `goal.meta.get('context_notes')`。",
            "问题出在什么地方呢？`learning_memory.py` 挂载进 `goal.meta['context_notes']` 的实际上是一个字符串列表 `list[str]`（例如 `['重试需绑定幂等键', '超时不等于未执行']`），而旧代码在拼接练习活动题干 `prompt` 时没做容器分支处理，直接把列表转成了 Python 默认字符串 `\"['重试需绑定幂等键', ...]\"`！",
            "更糟糕的是，这段 `prompt` 会直接写入 `LearningActivity` 的持久化题干与冻结快照展示在前端界面上！如果你现场给面试官演示专项练习，屏幕上一出现方括号加单引号的 `['...']`，专业感瞬间归零。C6 引入严格的 `_format_context_notes` 纯函数彻底根除了这个穿帮点。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 250" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C6 练习题干列表字面量修复前后对比图">
  <rect x="10" y="10" width="860" height="230" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="28" y="32" width="380" height="186" rx="12" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="48" y="60" fill="#991b1b" font-size="14" font-weight="bold">修复前：Python list 字面量直接污染用户题干</text>
  <rect x="46" y="74" width="344" height="68" rx="8" fill="#ffffff" stroke="#fecaca"/>
  <text x="58" y="98" fill="#b91c1c" font-family="monospace" font-size="11.5">围绕「幂等重试」练习：用自己的话解释…</text>
  <text x="58" y="120" fill="#b91c1c" font-family="monospace" font-size="11.5">['重试须带幂等键', '未知超时保留预留']</text>
  <text x="48" y="168" fill="#7f1d1d" font-size="12">✗ 前端题干直接露出方括号与单引号源码痕迹</text>
  <text x="48" y="190" fill="#7f1d1d" font-size="12">✗ 脏快照永久写入数据库 LearningActivity</text>

  <text x="440" y="130" text-anchor="middle" fill="#0f5c4d" font-size="26" font-weight="bold">➜</text>

  <rect x="472" y="32" width="380" height="186" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="492" y="60" fill="#065f46" font-size="14" font-weight="bold">修复后：_format_context_notes 规范化列表渲染</text>
  <rect x="490" y="74" width="344" height="68" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="502" y="95" fill="#065f46" font-size="11.5" font-weight="bold">相关已确认学习背景（不作为本次评分要求）：</text>
  <text x="502" y="114" fill="#047857" font-size="11.5">- 重试须带幂等键</text>
  <text x="502" y="131" fill="#047857" font-size="11.5">- 未知超时保留预留</text>
  <text x="492" y="168" fill="#047857" font-size="12">✓ 兼容 str / list[str] / 空列表，自动剥离空白并保序去重</text>
  <text x="492" y="190" fill="#047857" font-size="12">✓ 显式拒绝 Mapping / bytes 等异常结构，静默安全降级</text>
</svg>
        """,
        "diagram_caption": "图 1：C6 根除 `goal.meta['context_notes']` 拼入专项练习题干时的 `['...']` 字面量污染，并明确「背景不作评分要求」边界",
        "thinking_process": [
            "这个 Bug 揭示了 JSONB 元数据列（`goal.meta`）在演进中最常见的契约漂移：早期某处以为 `context_notes` 是单段字符串 `str`，后来 `learning_memory.attach_learning_context` 升级成了写入字符串数组 `list[str]`，Python 弱类型拼接既不报 TypeError 也不崩，直到人眼看题干才发现 `['...']`！",
            "在编写 `_format_context_notes` 时，我们专门注意了 Python 里一个经典陷阱：`str`、`bytes` 和 `dict`（`Mapping`）在 Python 中也都是 `Iterable`！如果你只写 `if isinstance(notes, Iterable): for x in notes:`，传入单字符串 `'ABC'` 会被拆成 `'A', 'B', 'C'` 三个单字行，传入字典则会把字典的 key 当成笔记打出来！因此我们必须优先特判 `isinstance(notes, str)`，并显式拦截 `(Mapping, bytes, bytearray)` 返回空串。",
        ],
        "alternatives": [
            ["简单写 `\"\\n\".join(notes)`", "一行代码", "当历史数据里存的是单个 `str` 时会把每个汉字拆成单独一行；遇到 `None` 或含空串元素时报错或出空行", "拒绝"],
            ["严格分派 `str | Iterable[str] | None`、拦截 `Mapping/bytes`、去重保序并加诚实标题说明", "100% 兼容新老历史数据类型，输出整洁可读，且明确告知用户已确认背景不替代本次独立评分要求", "多写 20 行纯函数与类型边界单测", "采纳（C6）"],
        ],
        "files": [
            {"path": "server/app/services/learning_feedback.py", "change": "新增 `_format_context_notes` 纯函数并在 `prepare_path` 组装三步练习活动题干时调用", "why": "消除 `['...']` 源码字面量污染用户题干与活动快照"},
            {"path": "server/tests/test_c6_practice_prompt_notes.py", "change": "覆盖 list[str]、单 str、空白/重复项去重、None/空列表、Mapping/非字符串元素防御及 prepare_path 端到端快照验证", "why": "锁死题干渲染契约防回归"},
        ],
        "code_snippets": [
            {
                "title": "防 `str`/`Mapping` 可迭代陷阱的规范化实现（learning_feedback.py:214-235）",
                "explain": "注意第 4~6 行如何先处理 `str`、再显式排除 `Mapping` 和 `bytes`，这是 Python 处理可迭代参数的标准工业级写法：",
                "code": """def _format_context_notes(notes: str | Iterable[str] | None) -> str:
    if notes is None:
        return ''
    if isinstance(notes, str):
        raw_items: Iterable[object] = [notes]
    elif isinstance(notes, (Mapping, bytes, bytearray)) or not isinstance(notes, Iterable):
        return ''
    else:
        raw_items = notes
    items: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            items.append(cleaned)
    if not items:
        return ''
    return '\\n相关已确认学习背景（不作为本次评分要求）：\\n' + '\\n'.join(f'- {item}' for item in items)""",
            }
        ],
        "verifications": [
            ["C6 专项与学习反馈集成测试", "36 项隔离测试全部通过，题干与快照零 `['` 残留", "pytest tests/test_c6_practice_prompt_notes.py -q"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：查看 `server/app/services/learning_feedback.py` 第 214–255 行",
                "body": "同时注意第 234 行的文案细节：『相关已确认学习背景（不作为本次评分要求）』——这呼应了 CareerPilot 的核心原则：历史记忆只作学习脚手架背景，不能降低或篡改本次评分标准的客观要求。",
            },
            {
                "title": "第 2 步：牢记 Python `isinstance(x, Iterable)` 的必考小坑",
                "body": "在 Python 中 `'hello'`、`b'bytes'`、`{'k': 'v'}` 全都是 `collections.abc.Iterable`！写任何接收 `str | Sequence[str]` 的工具函数时，永远要先判 `str/bytes/Mapping`。",
            },
        ],
        "self_quiz": [
            {
                "q": "在 Python 中如果只写 `if isinstance(notes, Iterable):` 而不先判断 `isinstance(notes, (str, bytes, Mapping))`，传入字符串 `'幂等性'` 会发生什么？",
                "a": "字符串本身是字符的可迭代对象，循环会把它逐字拆成 `'- 幂'`, `'- 等'`, `'- 性'` 三行！",
            },
            {
                "q": "为什么 `prepare_path` 在附加上已确认学习背景时，要特意注明「不作为本次评分要求」？",
                "a": "为了严守『评分标准冻结且独立于个人记忆』的公平性边界：用户的历史学习观察只能作为复习提示背景，最终判卷只认当前题目的冻结 `rubric` 与本次提交作答本身。",
            },
        ],
        "elevator_pitch": "在体验排查学习闭环时，我发现 JSONB 元数据演进导致 `goal.meta['context_notes']` 从字符串升级为 `list[str]` 后，专项练习生成路径直接将 Python 列表字面量 `['...']` 拼进了面向用户的题干和持久化快照。我通过类型安全的 `_format_context_notes` 纯函数修复了该问题（显式处理 `str`、拦截 `Mapping/bytes` 可迭代陷阱并做保序去重），同时用 36 项隔离测试锁死了从记忆挂载到题干快照的完整契约。",
        "interviewer_grill": [
            {
                "q": "PostgreSQL 里用 `JSONB` 存 `meta` 字段虽然灵活，但很容易出现这种上下游对字段类型理解不一致的问题，怎么从根源治理？",
                "intent": "考察半结构化 JSONB 存储的 Schema 演进治理经验。",
                "a": "核心做法是『落库用 JSONB 省频繁 DDL，读写边界套 Pydantic 强类型信封（Typed Envelope）』：不让业务代码到处裸写 `goal.meta.get('context_notes')` 猜类型，而是定义 `GoalMetaModel(BaseModel)` 在写入和读取 ORM JSONB 列时集中做版本兼容归一化（如 `BeforeValidator` 统一把历史单字符串转为 `list[str]`），把脏数据挡在领域逻辑之外。",
            },
        ],
        "red_lines": [
            "如实说明：`prepare_path` 是基于失分标准确定性组装三步练习活动题干（非此处现场调大模型瞎编要求），从而保证每次专项练习紧扣真实失分点且零幻觉。",
        ],
    },
]
