"""Wave 0 Conversational Tutorials — Part 1: F3 & G1."""
from __future__ import annotations

SPECS_F3_G1 = [
    {
        "id": "F3",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "F3：零豁免全量 CI 门禁（不许偷懒跳题的「自动质检流水线」）",
        "pr_info": "PR #50 → dev (4cbb877)",
        "one_line_soul": "每次往代码库交作业时，必须让云端机器人在全新隔离的真数据库上把 2,002 道测试题一道不落地全做对，而且还专门派了个「监考官测试」盯死规则，谁也不许偷偷划掉难题！",
        "reassurance": "听到 CI/CD、RLIMIT_AS、IPC 这些词千万别怵！你就把它想成汽车出厂前的「全车碰撞质检线」。这一篇咱们不背枯燥配置，只搞懂两件事：第一，怎么防别人偷懒关掉报警器；第二，把代码从咱们自己的 Windows 电脑搬到云端 Linux 服务器上跑的时候，踩中了哪两个超经典的跨平台大坑。这两个坑你在面试时随口一讲，面试官立马觉得你是真刀真枪干过活的老手！",
        "map_position": "咱们准备大刀阔斧改造整个 Agent 系统的底层网关（后面第 1 波一次性要改 61 个文件！）。在动大手术之前，F3 就是咱们先搭好的「手术室生命监护仪」——没有它兜底，后面改一处崩三处都不知道。",
        "svg_diagram": """
<svg viewBox="0 0 880 280" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="F3 自动质检流水线大白话图解">
  <rect x="10" y="10" width="860" height="260" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="26" y="84" width="150" height="112" rx="12" fill="#0f6251"/>
  <text x="101" y="122" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="bold">你提交代码 (PR)</text>
  <text x="101" y="148" text-anchor="middle" fill="#a7f3d0" font-size="12.5">想合入 dev 主线</text>
  <text x="101" y="172" text-anchor="middle" fill="#fde68a" font-size="12">先过 4 道安检门！</text>

  <line x1="176" y1="140" x2="220" y2="58" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="176" y1="140" x2="220" y2="115" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="176" y1="140" x2="220" y2="174" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="176" y1="140" x2="220" y2="230" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="220" y="32" width="426" height="46" rx="10" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="236" y="60" fill="#1e3a8a" font-size="13.5" font-weight="bold">第 1 门 · 查作弊监考官（gate-contract）：不许写跳过参数、不许忽略报错</text>

  <rect x="220" y="90" width="426" height="50" rx="10" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="236" y="113" fill="#065f46" font-size="13.5" font-weight="bold">第 2 门 · 后端真刀真枪大考（backend）：拉起真数据库 PG16 + age 加密器</text>
  <text x="236" y="131" fill="#047857" font-size="12">建一次性临时测试库 → 2,002+ 道题全做完 → 考完销毁临时库</text>

  <rect x="220" y="152" width="426" height="46" rx="10" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="236" y="180" fill="#1e3a8a" font-size="13.5" font-weight="bold">第 3 门 · 前端页面体检（frontend）：298 道组件测试 + 类型检查 + 打包</text>

  <rect x="220" y="210" width="426" height="44" rx="10" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="236" y="237" fill="#92400e" font-size="13.5" font-weight="bold">第 4 门 · 代码整洁巡检 + 每晚拔电源演练（nightly-crash-probe）</text>

  <line x1="646" y1="58" x2="690" y2="140" stroke="#0f6251" stroke-width="2.2"/>
  <line x1="646" y1="115" x2="690" y2="140" stroke="#0f6251" stroke-width="2.2"/>
  <line x1="646" y1="174" x2="690" y2="140" stroke="#0f6251" stroke-width="2.2"/>
  <line x1="646" y1="230" x2="690" y2="140" stroke="#0f6251" stroke-width="2.2"/>

  <rect x="690" y="96" width="160" height="88" rx="12" fill="#e8f6f2" stroke="#10b981" stroke-width="2"/>
  <text x="770" y="134" text-anchor="middle" fill="#065f46" font-size="15" font-weight="bold">全部绿灯 ✅</text>
  <text x="770" y="158" text-anchor="middle" fill="#047857" font-size="12.5">才准合入主分支！</text>
</svg>
        """,
        "diagram_caption": "一眼看懂 F3：4 道安检门同时把关，而且第 1 道门专门负责检查「安检门自己有没有被人偷偷拆掉螺丝」",
        "jargon_dict": [
            ("CI 门禁（Continuous Integration Gate）", "人话就是：GitHub 上的「自动改卷机器人」。你每次交代码，它自动跑一遍全套测试，不及格就锁死不让合并。"),
            ("零豁免（Zero Exemptions）", "人话就是：不准挑肥拣瘦！严禁用 `--ignore`（跳过某些难测的文件）或 `continue-on-error`（报错了也假装没事继续走）。"),
            ("age v1.3.2", "人话就是：一个现代轻量级「文件加密锁工具」（注意：不是图数据库！），用来给咱们的数据库备份包上锁和解锁演练。"),
            ("RLIMIT_AS（虚拟地址空间上限）", "人话就是：Linux 给子进程画的「最大可用内存地图面积」，哪怕你只占了一小块真内存，只要铺开的地图太大也会被系统当场击毙。"),
            ("stdout / stderr（标准输出 / 标准错误流）", "人话就是：程序往外吐字的两根水管。`stdout` 是送正式产品数据的净水管，`stderr` 是排运行日志的污水管，两根管子绝不能接混！"),
        ],
        "core_triple": {
            "metaphor": "咱打个比方：F3 就像给汽车厂装了一条**「带防拆封条的全项目碰撞测试线」**。以前车子出厂前，工人嫌麻烦把「刹车测试」和「安全气囊测试」甩一边跳过了（这就叫测试豁免）；现在不仅每辆车必须撞满全部 2,002 项指标，我们还在电闸盒上贴了防拆封条（`test_ci_gate.py`），谁敢去拔传感器的线，警报器 5 秒钟就拉响！",
            "story": [
                "你就想啊，为什么咱们非得在第 0 波一上来就干这件事？在 F3 之前，咱们在自己的 Windows 电脑上改完代码，挑几个顺眼的测试跑通了就觉得万事大吉。",
                "结果真把全部 2,002 道测试搬到云端 Linux 容器里一跑，当场炸出三个大雷！第一，Linux 服务器系统升级了，自带的数据库备份工具版本变成 18，跟咱们 16 版本的数据库对不上号；第二，识别图片文字的 OCR 小助手在 Windows 上好好的，一到 Linux 就报内存不够死掉了；第三，新加的日志往 `stdout`（净水管）里吐了一行字，直接把父子进程传数据的 JSON 格式冲烂了！",
                "你看，要是没有 F3 硬逼着在云端 Linux 真数据库上 100% 跑通，这三个雷就会一直埋到生产上线才炸。而且就在几个小时后我们改 C7（一口气动了 61 个文件）的时候，真的是靠 F3 在云端一把抓出了一个恢复脚本漏改参数的问题！",
            ],
            "eng_summary": "记住这句话：F3 通过固定 Ubuntu 24.04 + PostgreSQL 16 + age v1.3.2 运行时环境、清空外部模型密钥并在一次性隔离测试库上零豁免跑满 2,002+ 项测试，同时用静态契约单测锁死流水线配置，彻底消除了本地与生产环境的跨平台盲区。",
        },
        "slow_dives": [
            {
                "title": "反直觉大坑 1：图片只有 100KB，为什么在 Linux 里跑图片识别会报「内存耗尽」崩溃？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！这块面试官特别爱听，因为没真正在 Linux 容器里调过底层沙箱的人绝对答不上来。",
                    "为了防止黑客传一个「压缩炸弹」恶意文档把咱们服务器内存撑爆，我们在文档解析子进程（`document_worker.py`）里用 Linux 的 `RLIMIT_AS` 给内存设了个天花板，比如几百兆。在咱们直觉里：一张截图才 100KB，几百兆内存那不是绰绰有余吗？",
                    "错！这就是最反直觉的地方：**`RLIMIT_AS` 限制的不是程序真正吃掉的物理内存（RSS，人话：实际装进肚子里的饭），而是「虚拟地址空间」（人话：程序一进门先在桌子上圈出来的餐布面积）！**",
                    "咱们做图片 OCR 文字识别用的 `onnxruntime` 引擎，它一启动就会把各种底层数学库映射进来、给多线程预先圈一大片虚拟地址空间——哪怕实际只吃了几十兆物理内存，它圈的地却接近 2GB！结果刚一启动就被旧的小上限一棍子打死了。所以我们专门针对图片后缀在 Linux 下精确放宽了虚拟地址空间上限，既防住了恶意炸弹，又救活了 OCR。",
                ],
                "golden_quote": "Linux 下的 RLIMIT_AS 卡的是 mmap 虚拟地址圈地面积而非实际物理 RSS；ONNX Runtime 启动即映射上 G 虚拟地址，沙箱限额必须按负载类型精细区分。",
            },
            {
                "title": "反直觉大坑 2：为什么打一行日志会把整个子进程搞崩溃？（净水管 vs 排污管）",
                "spoken_walkthrough": [
                    "咱再看第二个坑。在我们的系统里，主程序经常派一个小跟班子进程去干活（比如解析文档或者管理本地令牌 `token_lifecycle.py`），干完活怎么汇报结果呢？小跟班把一段标准 JSON 字符串打印到 `stdout`（标准输出，也就是净水管），主程序在管子另一头接住，用 `json.loads()` 解析。",
                    "这时候问题来了：如果我们配置日志系统的时候没注意，默认把运行日志也打到了 `stdout` 净水管里——哪怕只多吐了一行 `{\"event\": \"启动成功\"}`，主程序接到的文本就变成了「一行日志 + 一段结果 JSON」混在一起，解析器当场傻眼报错 `Extra data`！",
                    "怎么根治？严守操作系统老祖宗定下的规矩：**业务结构化数据走 `stdout`（净水管），诊断日志一律强制走 `sys.stderr`（排污管）**。两根管子物理分开，这辈子都不会再串味！",
                ],
                "golden_quote": "在存在子进程 JSON IPC 通信的架构中，根日志处理器必须严格绑定 sys.stderr，确保控制面诊断日志绝不污染数据面 stdout 管道。",
            },
        ],
        "tiny_code": {
            "real_files": [".github/workflows/ci.yml", ".github/workflows/tests/test_ci_gate.py", "server/app/services/document_worker.py"],
            "intro": "咱们只看「监考官测试」里最核心的 7 行代码，看看怎么用代码盯死配置文件不许放水：",
            "snippet": """def test_backend_runs_full_suite_with_zero_exemptions_and_strict_pg16(self) -> None:
    body = self.jobs["backend"]
    self.assertIn("python run_isolated_tests.py tests", body)
    self.assertNotIn("--ignore", body)
    self.assertNotIn("continue-on-error", body)
    self.assertIn("postgresql-client-16", body)
    self.assertIn("age-v1.3.2-linux-amd64.tar.gz", body)""",
            "line_by_line": [
                ('body = self.jobs["backend"]', "把 GitHub 自动流水线配置里「后端测试」那一整段掏出来检查。"),
                ('self.assertIn("python run_isolated_tests.py tests", body)', "必须跑全套隔离测试目录 `tests`，少一个字都不行！"),
                ('self.assertNotIn("--ignore", body)', "严禁出现 `--ignore`（跳过测试文件）这种偷懒指令！"),
                ('self.assertNotIn("continue-on-error", body)', "严禁出现「就算报错也绿灯放行」的糊弄开关！"),
                ('self.assertIn("postgresql-client-16", body) & age-v1.3.2', "必须装齐 16 版本的数据库工具和 1.3.2 版本的加密锁，保证备份恢复演练真跑而不是跳过。"),
            ],
        },
        "recite_30s": "在大规模重构 Agent 网关之前，我先把 CI 门禁做成了零豁免闭环：每次提 PR 自动在隔离的 PostgreSQL 16 容器上跑满 2,000 多条集成测试和前端构建，还专门写了个静态契约单测盯住 workflow 文件，禁止任何人加 `--ignore` 或 `continue-on-error` 放水。在打通 Linux 容器全量测试时，我还排掉了两个跨平台深坑：一个是 Linux `RLIMIT_AS` 限制虚拟地址空间误杀 ONNX OCR 子进程，另一个是日志写进 `stdout` 污染了子进程 JSON 通信管道，全部从根源做了物理隔离。",
        "followups": [
            {
                "q": "测试有 2,000 多条，以后涨到 1 万条 CI 跑太慢怎么办？难道砍掉测试吗？",
                "why_ask": "看你是只会蛮干，还是懂工程效率分级。",
                "opening_line": "绝不砍覆盖率，而是靠「库级分片并行 + 混沌长跑拆夜间」来提速：",
                "points": [
                    "**第一招（横向分片）**：目前 8~9 分钟全跑性价比最高；未来超 10 分钟就用 `pytest-xdist` 开 4 个并发进程，每个进程连各自独立的一次性 `_test` 数据库，时间直接压回 2~3 分钟，依然零豁免。",
                    "**第二招（长稳分离）**：把需要反复强杀进程跑几十分钟的混沌测试（比如我们的 `study_chat_crash_probe.py`）单独放到 `nightly-crash-probe.yml` 每晚定时跑，不拖慢日常 PR 反馈。",
                ],
            },
            {
                "q": "你们用真 PostgreSQL 跑测试，万一新手在本地敲错命令把自己的真实个人数据库清空了怎么办？",
                "why_ask": "考察防呆安全设计（Safety by Construction）。",
                "opening_line": "我们在代码入口做了双重硬熔断，想删错库都删不掉：",
                "points": [
                    "**自动建临时库**：标准入口 `run_isolated_tests.py` 每次自动生成一个带时间戳和随机数的 `interviewbuddy_suite_xxx_test` 临时库，跑完只删这个临时库。",
                    "**库名后缀死锁**：测试夹具强制校验数据库名必须以 `_test` 结尾，一旦发现连的是正式库名（比如个人实例的 `interviewbuddy`），测试还没开始就直接抛异常退出。",
                ],
            },
            {
                "q": "CI 里总不能花真金白银去调 OpenAI / DeepSeek 吧？那流式断网和扣费怎么测得准？",
                "why_ask": "考察脱离外部不稳定依赖的确定性测试能力。",
                "opening_line": "CI 里我们显式清空了所有 API Key，全部用底层字节级假传输层（MockTransport）做确定性故障注入：",
                "points": [
                    "我们模拟上游按几个字节切碎中文字符和流式工具帧、模拟吐一半突然断网、模拟 DNS 返回内网 IP 等极端场景。",
                    "网络是假的、省钱且毫秒级稳定，但穿过的流式解析器状态机和 PostgreSQL 两阶段扣费账本是 100% 真实的。",
                ],
            },
        ],
        "red_lines": [
            "记住：`age v1.3.2` 是文件备份加密工具，**千万别在面试时说成 Apache AGE 图数据库**！",
            "代码风格检查（`lint-baseline`）目前对历史存量是提示基线，而功能测试、构建与门禁契约是 100% 硬阻断，分开说更显诚实严谨。",
        ],
    },
    {
        "id": "G1",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "G1：结构化日志与跨进程 `correlation_id`（给异步任务戴上「医院就诊手环」）",
        "pr_info": "PR #52 (95bb961) + PR #50 (4cbb877)",
        "one_line_soul": "不管用户点一下按钮后任务被扔进数据库排了多久队、换了哪个后台进程去干活、调了几次大模型扣费，所有记录身上都印着同一个「就诊手环号」，一搜就能串起整条命案现场！",
        "reassurance": "别被「分布式追踪」「异步上下文传播」这种高大上的词唬住！你就想咱们去医院看病：门诊开单和半小时后化验室抽血根本不在一个房间，医院是怎么保证不把你的血样跟别人搞混的？靠手腕上那个条形码手环对不对？G1 干的就是给请求戴手环这件朴素又救命的事！",
        "map_position": "在咱们这个系统里，聊天回复、考卷打分、项目代码深挖全都是「前台先收单、后台慢慢算」的异步活儿。G1 就是贯穿前台网关、数据库任务表、后台打工人（Worker）和财务账单表的「全自动追踪红线」。",
        "svg_diagram": """
<svg viewBox="0 0 880 275" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="G1 医院就诊手环跨进程追踪图">
  <rect x="10" y="10" width="860" height="255" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="24" y="48" width="182" height="96" rx="12" fill="#1e3a5f"/>
  <text x="115" y="76" text-anchor="middle" fill="#ffffff" font-size="13.5" font-weight="bold">1. 门诊挂号（API 入口）</text>
  <text x="115" y="99" text-anchor="middle" fill="#bfdbfe" font-size="11.5">不轻信外人自带假手环</text>
  <text x="115" y="118" text-anchor="middle" fill="#fde68a" font-size="11.5">服务端新发 X-Request-ID</text>

  <line x1="206" y1="96" x2="242" y2="96" stroke="#0f6251" stroke-width="2.5"/>

  <rect x="242" y="48" width="192" height="96" rx="12" fill="#eef4ff" stroke="#60a5fa"/>
  <text x="338" y="76" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">2. 写进病历本（数据库）</text>
  <text x="338" y="99" text-anchor="middle" fill="#334155" font-size="11.5">聊天 / 判卷 / 项目任务入库时</text>
  <text x="338" y="118" text-anchor="middle" fill="#0f6251" font-size="11.5" font-weight="bold">把手环号一起存进表里！</text>

  <line x1="434" y1="96" x2="470" y2="96" stroke="#0f6251" stroke-width="2.5"/>

  <rect x="470" y="48" width="188" height="96" rx="12" fill="#e8f6f2" stroke="#34d399"/>
  <text x="564" y="76" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">3. 化验科接单（Worker）</text>
  <text x="564" y="99" text-anchor="middle" fill="#047857" font-size="11.5">独立进程从库里捞出任务</text>
  <text x="564" y="118" text-anchor="middle" fill="#047857" font-size="11.5">重新戴上手环再干活</text>

  <line x1="658" y1="96" x2="692" y2="96" stroke="#0f6251" stroke-width="2.5"/>

  <rect x="692" y="48" width="162" height="96" rx="12" fill="#0f6251"/>
  <text x="773" y="76" text-anchor="middle" fill="#ffffff" font-size="13.5" font-weight="bold">4. 三处同号闭环</text>
  <text x="773" y="98" text-anchor="middle" fill="#a7f3d0" font-size="11.5">① 网页响应头 X-Request-ID</text>
  <text x="773" y="116" text-anchor="middle" fill="#a7f3d0" font-size="11.5">② Worker JSON 日志</text>
  <text x="773" y="134" text-anchor="middle" fill="#fde68a" font-size="11.5">③ 模型扣费表 correlation_id</text>

  <rect x="28" y="168" width="824" height="76" rx="10" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="48" y="193" fill="#92400e" font-size="13" font-weight="bold">顺手解决两个运维痛点：</text>
  <text x="48" y="214" fill="#78350f" font-size="12">• 结构化 JSON 日志（structlog）：不再是一坨乱糟糟的纯文本句子，每条日志都是带字段的 JSON，机器一秒筛选。</text>
  <text x="48" y="233" fill="#78350f" font-size="12">• 自动大小轮转（RotatingFileHandler）：日志写满规定大小自动打包切新文件，跑一年也不会把你的硬盘撑爆！</text>
</svg>
        """,
        "diagram_caption": "一眼看懂 G1：靠数据库任务记录当「接力棒」，把手环号从前台 API 一路传给独立后台进程和模型账单表",
        "jargon_dict": [
            ("correlation_id / X-Request-ID（关联追踪号）", "人话就是：给每一次用户操作发的「唯一身份证号 / 就诊手环号」，用它能把分散在各处的记录拼成完整故事。"),
            ("structlog（结构化日志库）", "人话就是：把以前给人肉眼看的「流水账文字日志」，变成带键值对的「标准 JSON 表格行」，方便直接搜索过滤。"),
            ("ContextVar（协程上下文变量）", "人话就是：当前正在干活的这个小任务随身背着的「隐形小书包」，不用把身份证号写在每个函数的括号里传来传去，随用随取。"),
            ("RotatingFileHandler（轮转文件处理器）", "人话就是：「自动换纸的账本」——这本写满 10MB 就自动封存成 `.1` 旧本子，换一本新账本继续写，最多留几本，防撑爆硬盘。"),
        ],
        "core_triple": {
            "metaphor": "咱一直用**「医院就诊手环」**来想这件事：你在门诊挂号（发 HTTP 请求），护士给你手腕戴上一个印着唯一编号的手环（服务端签发 `X-Request-ID`）；你去等候区坐着等叫号（任务写进 PostgreSQL 数据库）；二十分钟后，另一栋楼里的化验科医生（独立的 `project_worker` 后台进程）拿到你的检验单，第一件事就是扫一下单子上的手环号录入机器（恢复到 `ContextVar`），最后财务科扣化验费（写 `AgentMetric` 大模型指标表）也印上同一个号！",
            "story": [
                "咱们讲个以前的翻车小故事你就全明白了：没做 G1 之前，有一天你交了一份考卷，前端转了半天圈提示判卷失败。你想查查到底是哪道题、大模型返回了啥错误。",
                "结果你打开 API 日志一看，只有冷冰冰一句 `POST /submit 200 OK`——因为交卷接口只是把任务塞进数据库就下班了！真正干判卷重活的是另一个完全独立的 Python 进程 `project_worker`。它的内存跟 API 进程八竿子打不着，内存里的 `ContextVar`（隐形小书包）根本跨不过进程这道墙！",
                "你再去翻数据库里的模型调用表 `agent_metrics`，里面躺着几十条超时记录，全都长得一模一样，根本分不清哪一条是你刚才点按钮触发的！现在有了 G1，入库时存手环号、出库干活时重新背回小书包，你在浏览器报错框里复制下 `request_id`，去日志和数据库一搜，前因后果一秒钟全出来了！",
            ],
            "eng_summary": "记住这句话：G1 通过「入口统一签发 X-Request-ID + 异步任务落库携带 correlation_id + Worker 认领期 ContextVar 上下文恢复 + AgentMetric 持久化关联列」，在不侵入中间业务函数签名的前提下，打通了跨协程、跨进程的端到端可观测闭环。",
        },
        "slow_dives": [
            {
                "title": "慢放深挖 1：客户端请求头里如果自己带了一个 `X-Request-ID`，咱们能直接信吗？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！很多初学者写中间件，第一行就写：`id = request.headers.get('X-Request-ID') or uuid4()`——意思是「客户端传了我就用它的，没传我自己造一个」。面试官一听这句，马上就能给你挖坑！",
                    "你想啊，如果坏人故意在请求头里塞一个叫 `admin-login-success` 的假 ID，或者干脆塞换行符和一万个乱码字符，又或者故意填一个别人正在用的 ID 呢？你的日志和错误账单瞬间就被人伪造污染了（这在安全上叫日志伪造 / 头反射风险）！",
                    "那咱们怎么做的？在 `observability.py` 里，开关 `trust_request_id_header` **默认是关掉的（`False`）**！只要不是部署在咱们自己完全掌控的反向代理网关后面，外人传什么 ID 我们一律无视，服务端强行重新签发干净的新 ID；就算以后开了受信网关模式，也必须过一道极其严格的正则安检（只许字母数字和有限符号，长度不超 128），半点脏东西都进不来！",
                ],
                "golden_quote": "默认不信任外部入站追踪头（trust_request_id_header=False），服务端强制自签发并对齐错误信封 request_id，从入口根除日志伪造与头反射污染。",
            },
            {
                "title": "慢放深挖 2：怎么保证日志里绝对不会不小心把用户的密码或 API Key 打印出来？",
                "spoken_walkthrough": [
                    "很多人的做法是：先把请求头、请求参数全打印出来，然后再写一堆正则表达式去把 `password`、`token` 替换成星号 `***`。但这种「先收脏水再过滤」的做法百密一疏，哪天新加个字段名没写进正则就泄密了！",
                    "我们的做法更干脆，叫**「源头最小化白名单」**：在 `RequestContextMiddleware` 记录每次 HTTP 请求完成时，我们只往日志里写死四个绝对安全的数字和路径字段：`method`（方法）、`path`（路径）、`status`（状态码）、`duration_ms`（耗时毫秒）。",
                    "至于请求头（里面有登录 `Authorization`）、Cookie、网址问号后面的查询参数、请求体正文？压根就不采集！连门都不让它们进，自然就永远不存在泄露的可能。",
                ],
                "golden_quote": "相比事后正则脱敏的百密一疏，访问日志最稳妥的安全防线是源头白名单采集——仅记录 method/path/status/duration_ms 四个安全标量，绝不触碰 Header 与 Payload。",
            },
        ],
        "tiny_code": {
            "real_files": ["server/app/observability.py", "server/app/services/assessment_worker.py", "server/migrations/027_metric_correlation.sql"],
            "intro": "咱们看后台打工人（Worker）从数据库抢到活儿之后，怎么只用 2 行代码把「手环」重新戴回手上：",
            "snippet": """with bind_correlation_context(claim.correlation_id, claim.trace_id):
    log.info("assessment.step.started", run_id=claim.run_id, step_id=claim.step_id)
    # 下面不管调多少层函数去请求大模型，都会自动带上这个 correlation_id！""",
            "line_by_line": [
                ("with bind_correlation_context(...):", "打开隐形小书包，把数据库任务单里存着的 `correlation_id` 塞进去；而且 `with` 语句保证干完活（哪怕中途报错崩了）也会在退出时自动把书包清空，绝不串给下一个任务！"),
                ('log.info("assessment.step.started", ...)', "这时候打出来的 JSON 日志，自动就会附带一列 `\"correlation_id\": \"xxx\"`，不用手动传参。"),
                ("# 下游调大模型...", "最妙的地方：底层 `llm.py` 记账写 `AgentMetric` 表时，自己去小书包里一摸就能拿到同一个号写进数据库！"),
            ],
        },
        "recite_30s": "针对 Agent 系统里大量任务是『HTTP 先落库返回、独立 Worker 进程异步执行』导致日志断链的问题，我用 `structlog` 做了统一 `stderr` JSON 日志、大小轮转和端到端 `correlation_id` 追踪。入口处默认不信任客户端伪造头，由服务端统一签发 `X-Request-ID`；跨进程边界把这个 ID 存进聊天、判卷和项目分析的任务表里，后台 Worker 抢到任务后用 `ContextVar` 上下文管理器一键恢复，最终让 HTTP 响应头、Worker 日志和数据库 `AgentMetric` 扣费表三处同号，线上排障拿一个 ID 就能一秒串起全链路。",
        "followups": [
            {
                "q": "为什么光靠 Python 自带的 `ContextVar` 解决不了你们的追踪问题？",
                "why_ask": "考你分不分得清「同进程异步协程」和「跨进程后台队列」。",
                "opening_line": "因为 `ContextVar` 只能跨协程，跨不了操作系统进程和数据库持久队列：",
                "points": [
                    "在同一个进程里 `asyncio.create_task` 时，子任务确实会自动继承父协程的 `ContextVar`。",
                    "但我们的考试判卷（`ScoringRun`）和项目分析（`ProjectRun`）是由另一个独立启动的 `app.project_worker` 进程去轮询 PostgreSQL 认领的，两个进程内存完全隔离，必须拿数据库字段当接力棒。",
                ],
            },
            {
                "q": "同一个 Worker 进程里如果有多个异步任务交替执行，A 任务的追踪号会不会串到 B 任务头上？",
                "why_ask": "考察对 `asyncio` 任务上下文隔离机制的底层理解。",
                "opening_line": "绝对不会串，这有双保险机制：",
                "points": [
                    "**第一层（语言级隔离）**：Python 每个 `asyncio.Task` 都有自己独立的 `Context` 副本，A 协程 `await` 让出 CPU 时，B 协程看到的是 B 自己的 `ContextVar`。",
                    "**第二层（生命周期回退）**：我们的 `bind_correlation_context` 在 `finally` 块里严格调用 `token.reset()`，任务一结束立刻还原现场。",
                ],
            },
            {
                "q": "在 Windows 系统上，如果让 API 进程和 Worker 进程同时往同一个 `.log` 文件里写并开启自动轮转，会发生什么事故？",
                "why_ask": "超经典的跨平台运维实战题！",
                "opening_line": "在触发轮转改名的一瞬间会直接报 `PermissionError` 崩溃！",
                "points": [
                    "Linux 允许对正在打开的文件改名，但 Windows 文件系统会锁死被其他进程打开的文件句柄；A 进程想把 `app.log` 改名成 `app.log.1` 时，因为 B 进程还攥着句柄不放，直接报错失败。",
                    "所以我们把 API 进程和 Worker 进程输出到各自独立的日志文件，再靠 JSON 里的同一个 `correlation_id` 逻辑关联。",
                ],
            },
            {
                "q": "如果用户昨天跑失败的任务，今天点了一下「重试」，应该用昨天的旧 correlation_id 还是发一个新的？",
                "why_ask": "考你对业务实体 ID（Run ID）与单次请求追踪 ID（Correlation ID）边界的理解。",
                "opening_line": "作业 ID（`run_id`）不变，但当次触发的 `correlation_id` 必须用今天新签发的：",
                "points": [
                    "`run_id` 代表「这件工作本身」，串联昨天和今天的所有历史尝试。",
                    "`correlation_id` 代表「今天用户点击重试这一下引发的调用链」，用新号才能把今天这次模型调用与昨天的失败日志干净区分开。",
                ],
            },
        ],
        "red_lines": [
            "记住：我们入口用的是统一的 `X-Request-ID`（以及可选的 `X-Trace-ID`），默认开关叫 `trust_request_id_header=False`，不要说成配了什么 IP 网段白名单或部署了重型 Jaeger 集群。",
        ],
    },
]
