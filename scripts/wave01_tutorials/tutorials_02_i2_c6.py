"""Wave 0 Conversational Tutorials — Part 2: I2 & C6."""
from __future__ import annotations

SPECS_I2_C6 = [
    {
        "id": "I2",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P1",
        "title": "I2：架构决策记录 ADR 0001–0012（把「没做」变成有理有据的「主动不做」）",
        "pr_info": "PR #53 → dev (db2051a)",
        "one_line_soul": "给项目的 12 个重大技术选型立下白纸黑字的「设计军令状（ADR）」：讲清楚当前为什么选最稳的轻量方案、主动承担了什么代价、以及未来业务涨到哪个具体数字时再升级换代！",
        "reassurance": "很多同学去面大厂最怕被问：『你为什么没用微服务？为什么没上 Kafka？为什么没用 LangChain？』一被问就心虚低头说『我一个人写没来得及做』——只要你这么答，气场立马矮半截！I2 就是老师专门给你准备的「架构护身符」：看完这篇，面试官再问『为什么不用 X』，你不仅不慌，反而能笑着给他上一课什么叫「克制而清醒的工程折衷」！",
        "map_position": "如果把代码比作盖好的大楼，I2（`docs/adr/` 目录下的 12 份文档）就是大楼的「总设计师结构计算书」。它统领全局，把我们在并发、评分、网关、安全上的底线规矩全立住了。",
        "svg_diagram": """
<svg viewBox="0 0 880 280" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="I2 架构决策三步曲图解">
  <rect x="10" y="10" width="860" height="260" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="28" y="42" width="248" height="196" rx="12" fill="#0f6251"/>
  <text x="152" y="74" text-anchor="middle" fill="#ffffff" font-size="14.5" font-weight="bold">菜鸟回答 vs 高手回答</text>
  <text x="44" y="106" fill="#fecaca" font-size="12">✗ 菜鸟："时间不够还没上消息队列…"</text>
  <text x="44" y="138" fill="#a7f3d0" font-size="12">✓ 高手（ADR 思维）：</text>
  <text x="44" y="160" fill="#ffffff" font-size="11.8">  1. 当前单租户约束下最怕双写丢账</text>
  <text x="44" y="182" fill="#ffffff" font-size="11.8">  2. 单库 PG 事务锁零运维且强一致</text>
  <text x="44" y="204" fill="#fde68a" font-size="11.8">  3. 多租户超阈值时按分片锁扩容</text>

  <line x1="276" y1="82" x2="320" y2="82" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="276" y1="142" x2="320" y2="142" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="276" y1="202" x2="320" y2="202" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="320" y="34" width="530" height="60" rx="10" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="338" y="58" fill="#1e3a8a" font-size="13.5" font-weight="bold">硬核底座组（0001 单并发锁 · 0002 评分拒造假 · 0003 零重 SDK · 0008 账本）</text>
  <text x="338" y="79" fill="#475569" font-size="12">守住不乱扣钱、不瞎给分、不被黑盒重试坑害的生命线</text>

  <rect x="320" y="108" width="530" height="60" rx="10" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="338" y="132" fill="#065f46" font-size="13.5" font-weight="bold">活的演进史（0004 旧字节预算 → 被 C1 正式取代标为 SUPERSEDED · 0012 多轮网关）</text>
  <text x="338" y="153" fill="#047857" font-size="12">不抹除历史，清晰展示系统是怎么一步步迭代变强的</text>

  <rect x="320" y="182" width="530" height="64" rx="10" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="338" y="206" fill="#92400e" font-size="13.5" font-weight="bold">主动战略放弃组（ACCEPTED：B5 / B6 / D7 不跑本地代码沙箱 / D8 / J4）</text>
  <text x="338" y="227" fill="#78350f" font-size="12">把有限精力 100% 砸在 Agent 编排、RAG、Memory 与评测主战场上！</text>
</svg>
        """,
        "diagram_caption": "一眼看懂 I2：12 份架构军令状，把每一处「为什么这么做、为什么不那么做」讲得堂堂正正",
        "jargon_dict": [
            ("ADR（Architecture Decision Record，架构决策记录）", "人话就是：写给团队和未来自己看的「设计判决书」，记清楚当时面临啥难题、为啥选 A 不选 B、以后啥条件下重审。"),
            ("Fail-Closed（故障安全闭合 / 宁停勿滥）", "人话就是：像银行金库门，一旦停电或传感器坏了，门必须**死死锁上（拒出假成绩）**，绝不能敞开大门瞎糊弄！"),
            ("pg_advisory_xact_lock（PostgreSQL 事务级咨询锁）", "人话就是：数据库提供的一把「临时会议室钥匙」，事务一提交钥匙自动归还，专门用来排队认领任务，轻巧又可靠。"),
            ("SUPERSEDED（已被取代状态）", "人话就是：老方案光荣退休！比如早期用字节数粗算 Token（0004），现在换成了精准分词器（C1），就把老文件盖个「已升级取代」的章留档。"),
            ("ACCEPTED（明确接受取舍）", "人话就是：这不是漏掉的 Bug，而是算清投入产出比之后**故意不做**，并备好了坦诚话术。"),
        ],
        "core_triple": {
            "metaphor": "咱打个比方：做系统设计就像**「装修一套单身精英公寓」**。外行装修最爱干傻事——明明就一个人住，非要在客厅里修个商场的旋转门、装十台中央空调主机（这就叫「简历驱动开发」，乱堆分布式中间件，结果电费爆炸还天天坏）；而真正懂行的设计师会拿出一份清单（ADR）告诉你：『因为是单人高频使用，咱们用一套高可靠的一体化水电系统（单库 PostgreSQL），省心零故障；同时墙里预留好管线口，等以后变成十口之家（触发重评阈值）再接分路器！』",
            "story": [
                "你想想看，如果没有这 12 份 ADR，面试现场会发生什么？面试官翻看你的代码问：『咦，我看到你调大模型居然没装官方的 `openai` Python 包，也没用 LangChain，自己拿 `httpx` 发请求，你是不会用现成框架吗？』",
                "要是没准备，你可能就懵了。但有了 `ADR-0003` 和 `ADR-0008`，你眼睛一亮——这正中下怀啊！你可以慢条斯理地告诉他：『我是特意不引厂商 SDK 的！因为官方 SDK 默认会在后台悄悄自动重试 2 次；而在我们系统里，每发一次网络请求前都要在私有账本里先冻结一笔预算。如果 SDK 背着我偷偷重试了 3 次，我的账本和超时控制就全乱套了！而且我还要在底层 TCP 拨号那一瞬间锁死公网 IP 防 DNS 重绑定攻击（`ADR-0009`），自己用薄薄一层 `httpx` 掌控力是 100%！』",
                "你听听这个回答！是不是瞬间从「疑似新手」反转成了「深思熟虑的架构老手」？这就是 I2 的威力！",
            ],
            "eng_summary": "记住这句话：架构没有绝对的好坏，只有脱离约束的过度设计；I2 通过 12 份包含背景约束、弃选理由、负面代价与量化复核条件的 ADR，将 InterviewBuddy 的技术选型锚定在「单租户强账本一致性、Fail-Closed 评分与高可控自研薄网关」的工程定位上。",
        },
        "slow_dives": [
            {
                "title": "慢放深挖 1：评分和项目 Worker 用全局单并发锁（ADR-0001），这把锁会不会在调大模型时把数据库卡死几十秒？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！这是面试官一听到「数据库锁」百分之百会追杀你的夺命连环问！",
                    "先说咱们为什么限制单并发：你自己在本地用私人的 DeepSeek 或 OpenAI 账号备战面试，个人账号的每分钟请求上限（RPM/TPM）是很低的。如果一次性交卷 10 道大题，后台瞬间并发轰出去 10 个长请求，立刻就会被上游限流踢回来一堆 429 报错！所以排队一个个认领是最稳的。",
                    "但是！**千万记住这句救命细节：这把 `pg_advisory_xact_lock` 只锁「认领盖章」那几毫秒，绝不跨网络请求持锁！**",
                    "你就想：打工人走进调度室，拿钥匙开门，看一眼黑板上有没有人正在干活，没人干就在任务单上签上自己的名字、设好 45 秒租约，**立马把门锁还回去走出调度室**（数据库事务提交，锁当场释放，耗时不到 3 毫秒）！然后他才去外面花 30 秒慢悠悠地打电话问大模型。这 30 秒里数据库半点没被锁住！",
                ],
                "golden_quote": "ADR-0001 的事务级咨询锁仅包裹毫秒级的任务认领状态跃迁，绝不跨越长耗时外部 LLM 网络窗口；执行期互斥完全交由带心跳续期的持久化租约保障。",
            },
            {
                "title": "慢放深挖 2：代码练习题为什么故意不做「本地运行用户代码沙箱」（D7 / ADR-0007）？",
                "spoken_walkthrough": [
                    "面试官可能会问：『你的项目有代码题练习，为什么不直接把用户写的代码在后台 `exec` 跑一下单元测试呢？』",
                    "咱千万别说『我不会写 subprocess』！你要告诉他：**在用户的个人电脑上直接运行未经强隔离的代码（或者模型诱导生成的代码），等同于开后门裸奔**，一句 `os.system('rm -rf ...')` 或读取本地私钥就出大事了；而如果为了跑几道练习题强迫本地用户装一套 gVisor / Firecracker 虚拟机沙箱，整个软件就重得根本没法一键启动。",
                    "所以我们做了诚实的工程取舍（`ACCEPTED`）：采用静态代码/Diff 评审，并且在返回结果里**硬编码打上 `NOT_EXECUTED`（未实际运行）标签，还专门写了拦截器，一旦发现大模型嘴瓢吹牛说『我已运行并通过全部测试』，直接判定违规重来**！坦坦荡荡绝不骗人，这叫 `ADR-0002` 的证据诚实性！",
                ],
                "golden_quote": "不做半吊子的伪沙箱比裸跑 subprocess 安全得多：桌面形态下我们坚持静态评审并强标 NOT_EXECUTED 拦截虚假通过声明；若演进至云端多租户，则必须上无网只读 rootfs + seccomp/rlimit + gVisor 一次性微隔离容器。",
            },
        ],
        "tiny_code": {
            "real_files": ["docs/adr/README.md", "docs/adr/0001-global-single-worker-concurrency.md", "docs/adr/0003-no-vendor-sdk.md"],
            "intro": "这一篇不考代码语法，咱们把最常考的 5 个 ADR 编号浓缩成「五句口诀」逐条对号入座（千万别背串号！）：",
            "snippet": """ADR-0001 -> 后台任务单并发锁（认领锁几毫秒，不跨网络请求）
ADR-0002 -> 评分证据 Fail-Closed（证据不够宁标 UNKNOWN，绝不瞎编分数）
ADR-0003 -> 不引重型厂商 SDK（防黑盒自动重试搞乱账本，自己控死超时与 IP）
ADR-0004 -> 早期字节算 Token（已退休 SUPERSEDED！被 C1 精准分词器取代）
ADR-0012 -> 原生无状态多轮网关（砍掉单字符串拼历史和 5 个空壳工作流）""",
            "line_by_line": [
                ("0001 单并发认领锁", "被问「后台队列怎么防打爆个人 API 限流、锁会不会卡死数据库」时掏出来讲。"),
                ("0002 Fail-Closed", "被问「大模型判卷出错或瞎编证据怎么办」时掏出来讲——宁可拒出成绩也不给假分！"),
                ("0003 零厂商 SDK", "被问「为什么不用 LangChain 或官方 openai 包」时的王炸挡箭牌。"),
                ("0004 -> SUPERSEDED", "主动提一嘴：证明你的架构文档是活的，老方案升级后有完整的退休记录。"),
                ("0012 原生多轮网关", "引出咱们第 1 波最核心的 Agent 底座大升级！"),
            ],
        },
        "recite_30s": "为了让每一处技术取舍都经得起推敲，我给项目建了 `0001` 到 `0012` 整套 ADR 架构决策记录。我没有盲目堆砌重型中间件或黑盒框架，比如用 `ADR-0003` 说明为什么不用官方 SDK 而用 `httpx` 直连——核心是为了防止 SDK 黑盒自动重试绕过我们的两阶段计费冻结账本，同时方便在底层拨号时钉死公网 IP 防 DNS 重绑定；再比如对不做本地代码执行沙箱等五项 `ACCEPTED` 取舍，我都写清了已知代价和未来多租户演进时的量化触发阈值。",
        "followups": [
            {
                "q": "如果明天要把你的系统改成给 1000 个学员同时用的在线训练营 SaaS，你哪条 ADR 第一个要推翻升级？怎么改？",
                "why_ask": "检验你写的「复核触发条件」是不是真懂扩容方案。",
                "opening_line": "第一个触发重评的就是 `ADR-0001` 的全局单并发认领锁，两步就能平滑拆开：",
                "points": [
                    "**第一步（锁粒度下沉）**：把全局一把锁改成按 `workspace_id` 分片锁，或者直接切换成我们播客模块已经在用的 `SELECT ... FOR UPDATE SKIP LOCKED`，让不同学员的任务由多个 Worker 容器并行消费。",
                    "**第二步（去本地文件耦合）**：配合第 4 波的 `F1`，把评分结果暂存从单机文件迁进 PostgreSQL Outbox 表，Worker 就能彻底无状态横向扩缩容了。",
                ],
            },
            {
                "q": "你们不用 LangChain 自己写适配层，以后接新模型维护起来岂不是很累？",
                "why_ask": "考察自研基础设施的维护成本控制。",
                "opening_line": "一点不累，因为行业协议已经高度收敛，我们用不到 200 行的表驱动方言层（`llm_dialect.py`）就全搞定了：",
                "points": [
                    "现在 OpenAI、DeepSeek、千问、Gemini 兼容端全是标准的 `/chat/completions` 消息格式。",
                    "真正有差异的只有思考开关字段名（比如 `reasoning_effort` 还是 `thinking`）和是否支持严格 JSON Schema，用声明式配置表集中管理，比排查重型框架几万行抽象层的 Bug 轻松太多了。",
                ],
            },
            {
                "q": "把一些问题标成 `ACCEPTED`（接受取舍），怎么防止团队拿它当借口逃避修真正的 Bug？",
                "why_ask": "考察工程治理底线。",
                "opening_line": "我们在 ADR 规范里划了严格的红线——正确性、安全性与账本一致性问题零容忍：",
                "points": [
                    "凡是涉及算错钱、丢数据、提示词注入、判卷证据绕过或界面穿帮的问题（如 H3、D9、C6、B8），严禁标 `ACCEPTED`，必须写代码配测试彻底修掉。",
                    "只有纯产品边界（如暂不做语音实时对练 D8）或超前规模基建（如单机期不拆微服务队列）才允许在写明复核阈值的前提下收口为 `ACCEPTED`。",
                ],
            },
        ],
        "red_lines": [
            "面试时态度要不卑不亢：千万别贬低开源框架说『LangChain 是垃圾』，而是说『重框架适合快速搭原型，但在需要账本级两阶段扣费和自定义安全拨号的生产场景下，薄自研网关确定性更高』。",
        ],
    },
    {
        "id": "C6",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "C6：修掉练习题干冒出 `['...']` 代码符号的穿帮事故（给厨房菜单撕掉条形码）",
        "pr_info": "PR #77 → dev (03c189a)",
        "one_line_soul": "把原本粗暴贴进用户练习题干里的 Python 原始数组符号 `['笔记1', '笔记2']`，清洗成干干净净、自动去重的项目符号列表，消灭现场演示时一眼露馅的低级穿帮！",
        "reassurance": "这一篇是 10 篇里最轻松愉快的「10 分钟排雷甜点」！代码总共才二十来行，没有任何复杂高深的数学概念，但里面藏着一个 **Python 程序员十个人有八个人会踩的 `Iterable`（可迭代对象）小陷阱**，听一遍你这辈子写 Python 都不会再踩这个坑！",
        "map_position": "当你在考卷里某道题丢了分，系统会在「学习反馈模块（`learning_feedback.py`）」帮你生成三步专项练习题，并把你之前确认过的相关学习笔记附在题干下面作背景参考。C6 修的就是这块题干组装逻辑。",
        "svg_diagram": """
<svg viewBox="0 0 880 240" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C6 练习题干穿帮修复对比图">
  <rect x="10" y="10" width="860" height="220" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="28" y="30" width="380" height="180" rx="12" fill="#fff1f2" stroke="#fda4af"/>
  <text x="48" y="58" fill="#be123c" font-size="14" font-weight="bold">❌ 修复前：把厨房后台代码框直接端上了餐桌</text>
  <rect x="46" y="72" width="344" height="66" rx="8" fill="#ffffff" stroke="#fecdd3"/>
  <text x="58" y="96" fill="#be123c" font-family="monospace" font-size="12">围绕「幂等重试」练习：用自己的话解释…</text>
  <text x="58" y="118" fill="#be123c" font-family="monospace" font-size="12">['重试要带唯一幂等键', '超时不能当失败']</text>
  <text x="48" y="164" fill="#881337" font-size="12.5">演示时面试官一眼看到方括号单引号：这系统太粗糙了！</text>
  <text x="48" y="188" fill="#881337" font-size="12.5">而且脏文本还被永久存进了数据库活动快照里！</text>

  <text x="440" y="128" text-anchor="middle" fill="#0f6251" font-size="28" font-weight="bold">➜</text>

  <rect x="472" y="30" width="380" height="180" rx="12" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="492" y="58" fill="#065f46" font-size="14" font-weight="bold">✅ 修复后：干净清爽、去重保序的提示清单</text>
  <rect x="490" y="72" width="344" height="66" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="502" y="93" fill="#065f46" font-size="11.8" font-weight="bold">相关已确认学习背景（不作为本次评分要求）：</text>
  <text x="502" y="112" fill="#047857" font-size="11.8">- 重试要带唯一幂等键</text>
  <text x="502" y="130" fill="#047857" font-size="11.8">- 超时不能当失败</text>
  <text x="492" y="164" fill="#047857" font-size="12.5">不管传进来是单句话还是列表，全自动整理干净！</text>
  <text x="492" y="188" fill="#047857" font-size="12.5">还贴心注明「不作为本次评分要求」，严守判卷边界！</text>
</svg>
        """,
        "diagram_caption": "一眼看懂 C6：消灭用户界面题干里的 `['...']` 源码泄露，连细节提示语都严守评分公平边界",
        "jargon_dict": [
            ("Python 字面量表示（repr / list literal）", "人话就是：Python 把一个列表直接转成字符串时自带的方括号和单引号，比如 `['苹果', '香蕉']`，这是给程序员调试看的，绝不能给用户看！"),
            ("JSONB 元数据列（goal.meta）", "人话就是：数据库表里留的一个「万能储物抽屉」，里面可以放各种灵活的小字典、小列表，但也最容易出现前后类型记混的乌龙。"),
            ("Iterable（可迭代对象）", "人话就是：任何能用 `for x in ...` 一个个往外掏东西的容器。注意：在 Python 里，连普通字符串 `'你好'` 和字典 `{'a':1}` 也算是可迭代对象！"),
        ],
        "core_triple": {
            "metaphor": "咱打个比方：这就好比餐厅服务员打菜单，后厨电脑里存的忌口是个数组 `['少盐', '不放葱']`，结果粗心的打印程序没做排版，直接把方括号和单引号原封不动印在了给客人的精美菜单上！C6 就是给打印机加了个「排版小秘书 `_format_context_notes`」，不管后厨传过来是一句话、一串列表还是空的，都整整齐齐印成带小圆点的温馨提示。",
            "story": [
                "这个小事故是怎么钻出来的呢？最早写代码的时候，`goal.meta['context_notes']`（目标里的背景笔记）可能只是存了一句普通字符串。后来记忆模块升级了（`learning_memory.py`），开始往这个抽屉里塞一个字符串列表 `list[str]`。",
                "要命的是，Python 这门语言特别「老好人」——当你把一个列表直接拼进字符串里的时候，它不报错也不提醒你，而是默默把 `['笔记A', '笔记B']` 连皮带骨全贴进了练习题干里，还顺手存进了数据库的冻结快照！",
                "要是明天面试官让你现场打开网页演示一遍「错题生成专项练习」，屏幕上赫然跳出一串 `['...']`，那得多尴尬！所以我们花 10 分钟写好清洗函数并补上 36 道单元测试，把这个穿帮隐患彻底焊死。",
            ],
            "eng_summary": "记住这句话：C6 在 `learning_feedback.prepare_path` 组装确定性练习题干的边界处引入类型安全的 `_format_context_notes` 归一化器，消除了 JSONB 半结构化字段演进导致的 Python 列表字面量泄漏与快照污染。",
        },
        "slow_dives": [
            {
                "title": "慢放深挖 1：在 Python 里写列表处理函数，为什么千万不能只写 `if isinstance(notes, Iterable):`？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！这是一个超经典的 Python 面试小考题。假设你要写个函数：如果传进来是个列表 `['第一条', '第二条']`，你就用 `for` 循环一行行打印出来。",
                    "如果你图省事，直接写 `if isinstance(notes, Iterable):`，然后跑 `for item in notes:`——猜猜当数据库老记录传进来一个普通字符串 `'注意幂等性'` 时，会发生什么恐怖的事？",
                    "**在 Python 里，字符串 `'注意幂等性'` 也是 `Iterable`（可迭代对象）！** `for` 循环会把它一个字一个字大卸五块，打印成：\n`- 注`\n`- 意`\n`- 幂`\n`- 等`\n`- 性`！",
                    "同理，字典 `dict` 和字节串 `bytes` 也都是 `Iterable`！如果传进来一个字典，`for` 循环会把字典的键名当成笔记打印出来！所以你看咱们代码里写的顺序：**第一步先单独判断是不是 `str`；第二步明确把字典 `Mapping` 和字节 `bytes` 拦在门外返回空串；第三步才安全地遍历列表**。这就是老手写代码的滴水不漏！",
                ],
                "golden_quote": "在 Python 中 str、bytes 与 Mapping 均实现了 Iterable 协议；编写通用序列清洗函数时，必须先特判 str 并显式拒绝 Mapping/bytes，防止单字符串被逐字符拆碎。",
            },
            {
                "title": "慢放深挖 2：为什么标题专门写「相关已确认学习背景（不作为本次评分要求）」？",
                "spoken_walkthrough": [
                    "你可能觉得这括号里的字只是随手写的客套话——其实不是！这背后藏着咱们 InterviewBuddy 全系统的设计灵魂。",
                    "咱们的系统里，「记忆」只是帮你想起以前踩过什么坑的辅助贴士；而真正决定你这道练习题得几分的，永远只能是这道题公开透明的「评分标准（Rubric）」。加上这半句声明，既让用户心里清楚评分规则没变，也在面试时体现了你对「个性化记忆辅助」与「客观评分标准」边界的清醒隔离。",
                ],
                "golden_quote": "个性化记忆只做学习脚手架背景提示，绝不篡改或替代冻结的客观 Rubric 评分标准。",
            },
        ],
        "tiny_code": {
            "real_files": ["server/app/services/learning_feedback.py", "server/tests/test_c6_practice_prompt_notes.py"],
            "intro": "来看 `learning_feedback.py` 里最核心的这几行类型守卫代码，清爽得像教科书一样：",
            "snippet": """def _format_context_notes(notes: str | Iterable[str] | None) -> str:
    if notes is None:
        return ''
    if isinstance(notes, str):
        raw_items: Iterable[object] = [notes]
    elif isinstance(notes, (Mapping, bytes, bytearray)) or not isinstance(notes, Iterable):
        return ''
    else:
        raw_items = notes""",
            "line_by_line": [
                ("if notes is None: return ''", "没笔记就直接返回空字符串，干干净净。"),
                ("if isinstance(notes, str): raw_items = [notes]", "如果是单句话字符串，先给它套个小盒子变成单元素列表，绝不让后面的循环把汉字拆碎！"),
                ("elif isinstance(notes, (Mapping, bytes, bytearray))...", "如果有人误传了字典或二进制字节流，直接礼貌拒收返回空串，绝不乱打内部键名。"),
                ("else: raw_items = notes", "剩下的才是正儿八经的字符串列表，后面再去空格、去重复、加上 `- ` 项目符号拼好。"),
            ],
        },
        "recite_30s": "在排查学习闭环体验时，我发现数据库 JSONB 字段 `goal.meta['context_notes']` 从早期单字符串演进成 `list[str]` 后，生成专项练习题干的 `prepare_path` 直接拼接了原始列表，导致用户题干和冻结快照里露出了 `['...']` 这种 Python 字面量。我写了类型安全的 `_format_context_notes` 纯函数，专门防住了 Python 里 `str` 和 `Mapping` 也是 `Iterable` 的拆字陷阱，做了保序去重，并用 36 条隔离测试把题干渲染契约锁死了。",
        "followups": [
            {
                "q": "数据库里用 JSONB 字段存扩展信息虽然省事，但很容易出现这种前后字段类型对不上的坑，工程上怎么根治？",
                "why_ask": "看你能不能从一个小 Bug 提炼出通用的数据建模规范。",
                "opening_line": "靠「存储用 JSONB 保灵活，读写边界套 Pydantic 强类型模型」来根治：",
                "points": [
                    "不让业务代码到处裸写 `meta.get('xxx')` 去猜里面装的是字符串还是列表。",
                    "统一给 `meta` 定义一个 Pydantic Schema（用 `BeforeValidator` 把历史老格式自动转成标准 `list[str]`），脏数据在出库第一秒就被规整好了。",
                ],
            },
            {
                "q": "这里的专项练习题干是每次临时调大模型现编出来的吗？",
                "why_ask": "核实你对自己业务代码的熟悉度。",
                "opening_line": "不是调大模型瞎编的，而是基于失分标准（`goal.success_criteria`）确定性组装的三步脚手架：",
                "points": [
                    "系统围绕你丢分的那个具体考点，按『解释机制 → 结合假设情境 → 设计最小验证』三步生成结构化练习。",
                    "确定性生成既零延迟、省预算，又保证练习目标 100% 紧扣你刚才考卷上真正失分的点，不会跑偏。",
                ],
            },
            {
                "q": "已经存进老数据库里的脏题干如果遇到了怎么处理？",
                "why_ask": "考察线上存量脏数据修复思路。",
                "opening_line": "新生成的活动快照已经在写入口彻底干净了；对历史遗留记录分两步走：",
                "points": [
                    "展示侧或一次性幂等数据迁移脚本扫描包含 `['` 特征的历史草稿活动做清洗转换；但已提交判过分的终态归档记录保持原貌不篡改，守住审计证据链不可变原则。",
                ],
            },
        ],
        "red_lines": [
            "记住真实细节：`prepare_path` 这段组装的是确定性练习活动题干（测试文件叫 `test_c6_practice_prompt_notes.py`），别在面试时张口编成『这儿调了某大模型接口报错』。",
        ],
    },
]
