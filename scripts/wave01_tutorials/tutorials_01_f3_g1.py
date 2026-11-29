"""Wave 0 Illustrated HTML Tutorial Specs — Part 1: F3 & G1."""
from __future__ import annotations

SPECS_F3_G1 = [
    {
        "id": "F3",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "F3：全量 CI 门禁零豁免闭环（2,002 项后端测试 + 前端全构建）",
        "subtitle": "把「只在本地跑顺风测试」变成 GitHub Actions 每次 PR 自动拉起真实 PostgreSQL 16 + Apache AGE 图扩展的 100% 零豁免硬门禁。",
        "domain": "工程可靠性 / CI-CD 质量门禁 / 跨平台容器化测试",
        "pr_info": "PR #50 → dev (4cbb877)",
        "test_summary": "GitHub Actions 4 任务全绿（2,002 passed, 0 failed）",
        "interview_weight": "★★★★☆（工程底线必问：你如何保证 Agent 迭代不破窗？）",
        "analogy": "就像化工厂不能只给办公室装烟雾报警器、却把反应釜车间的传感器全拔掉——CI 如果挑着几个轻量测试跑，最危险的数据库并发锁、子进程沙箱和账本崩溃恢复永远在裸奔。",
        "eli5_story": [
            "在这次改造前，仓库里虽然攒了近两千条高价值的隔离集成测试（覆盖私有模型先冻结后结算、DNS 防重绑定、备份加密恢复演练、多轮中断续跑），但 CI 配置却存在豁免缺口和跨平台隐患。",
            "一旦我们在本地 Windows 上改完代码直接合入，Linux 容器环境下的虚拟内存限制（RLIMIT_AS）、PostgreSQL 16 客户端版本校验、Apache AGE 图数据库扩展、甚至 Python 小版本升级带来的 HTMLParser 解析差异，都会在生产部署时突然暴雷。",
            "F3 的目标非常纯粹：在 `.github/workflows/ci.yml` 中建立「零 `-k` 过滤、零目录跳过、零 `continue-on-error` 放水」的四路全量门禁，并把把关规则本身写成静态契约测试 `test_ci_gate.py`，防止任何人未来偷偷给 CI 松绑。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 300" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="F3 全量零豁免 CI 门禁架构图">
  <rect x="10" y="10" width="860" height="280" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="28" y="88" width="145" height="118" rx="12" fill="#0f5c4d"/>
  <text x="100" y="128" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="bold">Git Push / PR</text>
  <text x="100" y="154" text-anchor="middle" fill="#a7f3d0" font-size="12.5">目标分支: dev / master</text>
  <text x="100" y="178" text-anchor="middle" fill="#d1fae5" font-size="12">触发 4 路并行门禁</text>

  <line x1="173" y1="147" x2="215" y2="62" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="173" y1="147" x2="215" y2="122" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="173" y1="147" x2="215" y2="182" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="173" y1="147" x2="215" y2="242" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="215" y="34" width="420" height="50" rx="10" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="232" y="56" fill="#1e3a8a" font-size="13.5" font-weight="bold">Job 1 · gate-contract（门禁防篡改自检）</text>
  <text x="232" y="74" fill="#475569" font-size="12">test_ci_gate.py 扫描 ci.yml：禁止 -k 豁免、禁止 --ignore、禁止 continue-on-error</text>

  <rect x="215" y="96" width="420" height="52" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="232" y="118" fill="#065f46" font-size="13.5" font-weight="bold">Job 2 · backend（Ubuntu 24.04 + PG16 + Apache AGE）</text>
  <text x="232" y="137" fill="#047857" font-size="12">run_isolated_tests.py 创建独立 *_test 库 → 实跑 2,002+ 全量用例</text>

  <rect x="215" y="160" width="420" height="50" rx="10" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="232" y="182" fill="#1e3a8a" font-size="13.5" font-weight="bold">Job 3 · frontend（React 19 + TypeScript + Vite）</text>
  <text x="232" y="200" fill="#475569" font-size="12">npm test (298 用例) + tsc --noEmit 严格类型检查 + vite build 产物校验</text>

  <rect x="215" y="222" width="420" height="48" rx="10" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="232" y="243" fill="#92400e" font-size="13.5" font-weight="bold">Job 4 · lint-baseline + Nightly Crash Probe</text>
  <text x="232" y="261" fill="#78350f" font-size="12">ruff / eslint / knip 静态扫描 + 每日 SIGKILL 流式崩溃恢复探针</text>

  <line x1="635" y1="62" x2="682" y2="147" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="635" y1="122" x2="682" y2="147" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="635" y1="182" x2="682" y2="147" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="635" y1="242" x2="682" y2="147" stroke="#0f5c4d" stroke-width="2.2"/>

  <rect x="682" y="102" width="170" height="90" rx="12" fill="#ecfdf5" stroke="#10b981" stroke-width="2"/>
  <text x="767" y="138" text-anchor="middle" fill="#065f46" font-size="15" font-weight="bold">准予合入 dev</text>
  <text x="767" y="160" text-anchor="middle" fill="#047857" font-size="12">任一单测失败即阻断</text>
  <text x="767" y="178" text-anchor="middle" fill="#047857" font-size="12">保护个人数据与账本</text>
</svg>
        """,
        "diagram_caption": "图 1：F3 四路并行 CI 门禁与门禁契约自检拓扑（含真实踩坑修复的跨平台沙箱与备份工具链）",
        "thinking_process": [
            "真正把 2,002 条测试在 GitHub Actions Linux 容器上全量跑通时，立刻炸出了 3 个本地 Windows 永远发现不了的工业级真问题——这恰恰证明了 F3 门禁的含金量：",
            "第一坑：Linux `RLIMIT_AS` 虚拟地址空间限制误杀 ONNX Runtime。`document_worker.py` 为防解析炸弹限制了子进程内存，但 Linux 下 `RLIMIT_AS` 限制的是虚拟内存映射（mmap），而 `rapidocr-onnxruntime` 加载模型与 OpenMP 线程池需要 ~2GB 虚拟地址空间（实际物理 RSS 很小），沿用 512MB 上限会导致图片 OCR 子进程直接 `MemoryError`。我们按文件后缀对图片解析分支精确上调虚拟地址上限，兼顾防炸弹与 OCR 可用性。",
            "第二坑：Ubuntu 镜像升级导致 `pg_dump` 16 与 `age` 加密工具缺失。`ubuntu-latest` 漂移到 26.04 后默认带 PostgreSQL 18 客户端，导致备份恢复演练版本失配；我们显式固定 `ubuntu-24.04`、校验 `pg_dump 16.*` 并安装 `age v1.3.2`。",
            "第三坑：子进程 `stdout` JSON IPC 污染。`G1` 日志若往 `stdout` 打一行日志，就会把 `token_lifecycle` 与 `document_worker` 基于 `stdout` 传输的 JSON 结果冲坏（`JSONDecodeError: Extra data`）。我们将根日志处理器严格绑定到 `sys.stderr`，彻底隔离控制面日志与数据面 IPC。",
        ],
        "alternatives": [
            ["只跑核心单元测试，跳过备份/子进程慢测试", "CI 耗时缩短到 1 分钟", "备份恢复、进程崩溃、AGE 图查询等高危链路失去保护（事实证明 C7 的 recovery_probe 漏改就是靠全量 CI 秒抓的！）", "拒绝"],
            ["用 SQLite 内存库替代 PostgreSQL 跑测试", "无需容器服务", "无法验证 advisory lock、FOR UPDATE SKIP LOCKED、JSONB 原子更新与真实事务隔离级别", "拒绝"],
            ["Ubuntu 24.04 + PG16 + AGE 容器 + 零豁免全跑 + 契约锁死", "100% 还原生产存储与进程边界，每次 PR 自动抓跨模块回归", "单次 CI 约 7~9 分钟（通过并发分组与 pip 缓存控制在可接受范围）", "采纳（F3）"],
        ],
        "files": [
            {"path": ".github/workflows/ci.yml", "change": "配置 gate-contract / backend / frontend / lint-baseline 四路门禁，固定 ubuntu-24.04、PG16 与 age v1.3.2", "why": "消除环境漂移与测试豁免"},
            {"path": ".github/workflows/nightly-crash-probe.yml", "change": "独立配置每日定时 + 手动触发的 study_chat SIGKILL 崩溃恢复探针", "why": "持续验证流式生成中途强杀后的租约过期收敛"},
            {"path": "server/tests/test_ci_gate.py", "change": "静态解析 ci.yml 断言无 -k 过滤、无 --ignore、无 continue-on-error", "why": "用测试锁死门禁本身，防止后续退化"},
            {"path": "server/app/services/document_worker.py", "change": "Linux RLIMIT_AS 针对 IMAGE_SUFFIXES 单独适配 ONNX 虚拟地址空间需求", "why": "解决 Linux 下 ONNX mmap 虚拟内存受限失败"},
            {"path": "server/app/services/bank_review_actions.py", "change": "前置拦截畸形 `<![` SGML 声明（仅放行 CDATA）", "why": "修复 Python 3.12.11+ HTMLParser 安全补丁行为差异"},
            {"path": "server/app/observability.py", "change": "StreamHandler 严格输出至 sys.stderr，未初始化时返回纯净兼容包装", "why": "保护子进程 stdout JSON IPC 通道不被日志污染"},
        ],
        "code_snippets": [
            {
                "title": "门禁防退化自检（server/tests/test_ci_gate.py 核心思想）",
                "explain": "不仅配好 CI，还写测试盯住 `.github/workflows/ci.yml`，任何人试图加 `-k` 跳过难跑的测试都会直接挂掉门禁契约任务：",
                "code": """def test_backend_job_runs_full_isolated_suite_without_exemptions():
    workflow = yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))
    backend = workflow["jobs"]["backend"]
    assert not backend.get("continue-on-error")
    run_scripts = "\\n".join(step.get("run", "") for step in backend["steps"])
    assert "python run_isolated_tests.py" in run_scripts
    for forbidden in (" -k ", "--ignore", "--deselect", "|| true"):
        assert forbidden not in run_scripts""",
            }
        ],
        "verifications": [
            ["GitHub Actions 全量门禁实跑", "4 个 Job 全部 PASS（Backend 2,002 passed, 0 failed；Frontend 298 passed + build）", "Actions Run #46291540192"],
            ["门禁反作弊契约检查", "9 项门禁结构断言全部通过", "pytest tests/test_ci_gate.py"],
            ["实战拦截验证（C7 PR #79）", "在 C7 迁移 61 个文件时精准抓出 recovery_probe.py 子进程参数漏改", "Actions Run #46301366195 → 修复后全绿"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：读懂「独立测试库」隔离机制",
                "body": "打开 `server/run_isolated_tests.py` 与 `.github/workflows/ci.yml`：观察它如何拒绝非 `_test` 结尾的 `DATABASE_URL`、每次自动创建一次性测试库并在结束后销毁，从而保证绝不污染你的个人 `15432` 数据库。",
            },
            {
                "title": "第 2 步：亲手跑一次门禁自检",
                "body": "在本地运行 `pytest tests/test_ci_gate.py -q`，然后试着在 `.github/workflows/ci.yml` 的命令后临时加一个 `-k test_ops` 再跑一次，亲眼看看契约测试如何立刻报警拦截（测完记得 `git checkout -- .github/workflows/ci.yml`）。",
            },
            {
                "title": "第 3 步：重点吃透「虚拟内存 RLIMIT_AS vs 物理内存 RSS」与「stdout IPC 隔离」两个真坑",
                "body": "打开 `server/app/services/document_worker.py` 与 `server/app/observability.py`：这两个跨平台踩坑案例在面试官问「你在项目里遇到过什么印象深刻的线上/CI 疑难杂症」时，是极佳的一手实战素材！",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么在子进程架构里，结构化日志必须打到 stderr 而绝对不能打到 stdout？",
                "a": "因为父子进程常通过 stdout 传输机器可读的 JSON 载荷（IPC）；一旦第三方库或日志初始化往 stdout 混入哪怕一行日志，父进程 `json.loads(proc.stdout)` 就会报 `Extra data` 崩溃。POSIX 标准中数据流走 stdout、诊断日志走 stderr。",
            },
            {
                "q": "为什么不能用 SQLite 内存库替代 PostgreSQL 跑 CareerPilot 的后端门禁？",
                "a": "CareerPilot 核心依赖 PostgreSQL 的事务级 `pg_advisory_xact_lock`、`FOR UPDATE SKIP LOCKED` 队列抢占、JSONB 原地更新以及 Apache AGE 图扩展，SQLite 语法和并发锁语义完全不同，测过了也是假象。",
            },
            {
                "q": "Linux 下给运行 ONNX 推理的子进程设 `RLIMIT_AS=512MB` 为什么会崩，即使图片只有 100KB？",
                "a": "`RLIMIT_AS` 限制的是虚拟地址空间总量（含动态库 `.so` 映射、ONNX Runtime 内存池和多线程栈预留），不是物理驻留内存 RSS；ONNX Runtime 启动即映射超 1GB 虚拟地址，触发 mmap ENOMEM。",
            },
        ],
        "elevator_pitch": "在推进 Agent 多轮网关重构前，我先把项目的全量 CI 门禁建成了零豁免闭环：每次 PR 自动在隔离的 PostgreSQL 16 + Apache AGE 容器上跑满 2,000+ 条集成测试和前端全构建，并用静态契约测试禁止 `-k` 过滤或 `continue-on-error`。在打通跨平台门禁的过程中，我还定位并解决了 Linux `RLIMIT_AS` 虚拟地址空间误杀 ONNX OCR 子进程、以及 `structlog` 写入 `stdout` 污染子进程 JSON IPC 通道两个隐蔽问题。后续我们做大规模无状态网关切换时，这套门禁实打实拦住了备份恢复子进程探针的签名漏改。",
        "interviewer_grill": [
            {
                "q": "2,000 多条集成测试每次 PR 都全跑，随着测试涨到 1 万条 CI 变慢怎么办？你会怎么分层而不牺牲安全性？",
                "intent": "考察工程效率与质量保障的平衡能力，看你是不是只会蛮干。",
                "a": "分三层演进：① 当前 ~7 分钟内坚持 PR 全跑，性价比最高；② 超过 10 分钟后用 `pytest-xdist` 按测试文件级独立 schema/库并行分片（4 shard 可压回 2~3 分钟），仍然保持 PR 零豁免全覆盖；③ 只有真正耗时长达数十分钟的混沌注入/长稳压测（如我们的 `study_chat_crash_probe.py` SIGKILL 循环探针）才拆到独立 `nightly-crash-probe.yml` 每日定时巡检 + 关键路径标签触发。",
            },
            {
                "q": "你提到用 PostgreSQL 跑测试，怎么防止开发者本地误跑 `pytest` 把自己的真实业务库清空了？",
                "intent": "考察破坏性操作防呆设计（Safety by Construction）。",
                "a": "做了双重硬锁：① 默认跑 `run_isolated_tests.py`，自动连测试容器动态建 `careerpilot_suite_<timestamp>_<rand>_test` 新库并在跑完后 `DROP DATABASE`；② 在 `conftest.py` 和恢复演练入口里硬编码校验 `make_url(DATABASE_URL).database.endswith('_test')`，并且禁止连个人实例默认端口 `15432` 的生产库名，一旦不满足直接在收集阶段 `RuntimeError` 熔断退出。",
            },
            {
                "q": "如果上游大模型在 CI 里不能真调（费钱且不稳定），你们怎么测流式超时、断流和计费边界？",
                "intent": "考察确定性测试替身（Deterministic Fake Transport）设计。",
                "a": "我们在 `httpx.MockTransport` 和本地回环 `asyncio.start_server` 两个层级构造确定性字节流故障注入器：比如按 1~3 字节切碎 UTF-8 多字节汉字和 SSE 帧、注入无限心跳不吐正文、模拟收到响应头后中途断网、模拟 DNS 返回公网+内网混合记录等，既零外部网络依赖、毫秒级稳定复现，又完整穿过了真实的 HTTP 解析器、流状态机和 PostgreSQL 账本事务。",
            },
        ],
        "red_lines": [
            "不要宣称 CI 已经包含真实云端大模型在线回归或端到端浏览器 Playwright 视觉回归（当前 CI 跑的是全量隔离后端 pytest + 前端单测/类型/构建，真实模型连通性属于部署冒烟范畴）。",
            "Lint 任务中历史存量风格项是基线管控（advisory baseline），而测试、构建与门禁契约是 100% 硬阻断，回答时区分清楚更显严谨。",
        ],
    },
    {
        "id": "G1",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P1",
        "title": "G1：结构化 JSON 日志、大小轮转与跨异步边界 correlation_id 全链路贯通",
        "subtitle": "消除 HTTP 请求落库变成后台异步任务就「断线失联」的黑盒：一条 correlation_id 串起网关入口、3 类后台 Worker 与模型计费指标表。",
        "domain": "可观测性（Observability）/ 分布式异步追踪 / 日志脱敏与轮转",
        "pr_info": "PR #52 (95bb961) + PR #50 (4cbb877)",
        "test_summary": "140 项可观测性与关联追踪测试全部通过",
        "interview_weight": "★★★★★（Agent 系统必考：异步任务出问题你怎么在 1 分钟内定位全链路？）",
        "analogy": "就像医院挂号时的「就诊手环条码」：不管你从门诊（HTTP 请求）转去抽血窗口（数据库任务表），还是半小时后由化验科机器（后台 Worker）出结果、财务科扣费（AgentMetric），所有单据上都印着同一个手环号，一搜就能拼出完整病历，而不会各看各的流水号。",
        "eli5_story": [
            "在传统同步 Web 应用里，打日志很简单：一个请求进来绑一个 `request_id` 放在协程局部变量 `ContextVar` 里就够了。但 Agent 系统大量重活（流式对话生成、长考卷逐题评分、项目多阶段代码深挖）都是「HTTP 先落库返回 202，后台协程或独立 Worker 进程稍后认领执行」。",
            "一旦跨过 PostgreSQL 任务表这道墙，内存里的 `ContextVar` 就彻底丢了！以前出问题时，你看到前端报错，去查 API 日志只有一行 `POST /submit 200`，再去翻 Worker 纯文本日志和 `agent_metrics` 扣费表，完全不知道哪一次模型超时对应哪一次用户点击；而且日志文件没有大小轮转，长跑还会撑爆本地磁盘。",
            "G1 一次性补齐了工业级可观测底座：基于 `structlog` 输出统一 JSON 日志 + `RotatingFileHandler` 自动按体积切片轮转 + 敏感凭据自动脱敏 + 把 `correlation_id` 真正写进任务表载荷并在 Worker 认领时恢复到 `ContextVar`，最终落进 `agent_metrics` 表。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 290" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="G1 跨异步边界 correlation_id 传播链路图">
  <rect x="10" y="10" width="860" height="270" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="25" y="55" width="175" height="95" rx="12" fill="#1e3a5f"/>
  <text x="112" y="84" text-anchor="middle" fill="#ffffff" font-size="13.5" font-weight="bold">1. HTTP 入口中间件</text>
  <text x="112" y="106" text-anchor="middle" fill="#bfdbfe" font-size="11.5">受信代理才采纳入站头</text>
  <text x="112" y="124" text-anchor="middle" fill="#93c5fd" font-size="11.5">否则服务端新签 UUID</text>
  <text x="112" y="141" text-anchor="middle" fill="#fde68a" font-size="11">回写 X-Correlation-ID</text>

  <line x1="200" y1="102" x2="238" y2="102" stroke="#0f5c4d" stroke-width="2.5"/>

  <rect x="238" y="55" width="188" height="95" rx="12" fill="#eff6ff" stroke="#60a5fa"/>
  <text x="332" y="84" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">2. PostgreSQL 持久化载荷</text>
  <text x="332" y="106" text-anchor="middle" fill="#334155" font-size="11.5">study_messages.coach.trace</text>
  <text x="332" y="124" text-anchor="middle" fill="#334155" font-size="11.5">assessment_runs / project_runs</text>
  <text x="332" y="141" text-anchor="middle" fill="#0f5c4d" font-size="11" font-weight="bold">跨越进程与时间边界保存</text>

  <line x1="426" y1="102" x2="464" y2="102" stroke="#0f5c4d" stroke-width="2.5"/>

  <rect x="464" y="55" width="188" height="95" rx="12" fill="#ecfdf5" stroke="#34d399"/>
  <text x="558" y="84" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">3. Worker 认领恢复上下文</text>
  <text x="558" y="106" text-anchor="middle" fill="#047857" font-size="11.5">bind_correlation_context()</text>
  <text x="558" y="124" text-anchor="middle" fill="#047857" font-size="11.5">注入 structlog ContextVars</text>
  <text x="558" y="141" text-anchor="middle" fill="#065f46" font-size="11">退出时 finally 干净重置</text>

  <line x1="652" y1="102" x2="690" y2="102" stroke="#0f5c4d" stroke-width="2.5"/>

  <rect x="690" y="55" width="165" height="95" rx="12" fill="#0f5c4d"/>
  <text x="772" y="84" text-anchor="middle" fill="#ffffff" font-size="13.5" font-weight="bold">4. 三点同号汇聚</text>
  <text x="772" y="106" text-anchor="middle" fill="#a7f3d0" font-size="11.5">① API 访问 JSON 日志</text>
  <text x="772" y="124" text-anchor="middle" fill="#a7f3d0" font-size="11.5">② Worker 阶段 JSON 日志</text>
  <text x="772" y="141" text-anchor="middle" fill="#fde68a" font-size="11.5">③ agent_metrics 表列</text>

  <rect x="45" y="182" width="790" height="76" rx="10" fill="#fffbeb" stroke="#fbbf24"/>
  <text x="65" y="206" fill="#92400e" font-size="13" font-weight="bold">安全防伪与轮转护栏：</text>
  <text x="65" y="227" fill="#78350f" font-size="12">• 零信任入站头：仅当客户端 IP 命中 TRUSTED_PROXY_CIDRS 且格式合法时才信任外部 X-Correlation-ID / traceparent，防日志伪造注入</text>
  <text x="65" y="246" fill="#78350f" font-size="12">• 敏感键自动递归脱敏（api_key / authorization / cookie / token → [REDACTED]）+ RotatingFileHandler(10MB × 5) 防磁盘打满</text>
</svg>
        """,
        "diagram_caption": "图 2：G1 从受信代理校验、数据库持久化接力到 Worker ContextVar 恢复与 AgentMetric 落库的完整闭环",
        "thinking_process": [
            "做 `correlation_id` 最容易犯两个新手错误：一是无脑信任客户端传来的 `X-Request-ID`（攻击者可以传换行符、超长字符串甚至伪造别人的追踪号污染审计日志）；二是只在内存 `asyncio.create_task` 里靠父协程继承 `ContextVar`，忘了独立进程 Worker（`assessment_worker`、`project_worker`）根本不在同一个进程内存里！",
            "因此我们在入口中间件 `RequestContextMiddleware` 复用了受信代理边界：只有来自配置白名单代理且匹配严格正则 `[A-Za-z0-9._-]{8,128}` 的外部 ID 才予采纳，直连不可信客户端一律由服务端生成全新 32 位十六进制 ID，并通过响应头 `X-Correlation-ID` 回传前端。",
            "跨越异步边界时，我们在入队阶段显式读取 `current_correlation_id()` 写入 `study_messages`、`assessment_runs` 与 `project_runs` 的 JSON 元数据列；Worker 进程从数据库 `claim_step` 捞出任务后，第一时间用 `with bind_correlation_context(claim.correlation_id, ...):` 包住整个执行期，这样下游 `AgentAdapter.complete` 写 `agent_metrics` 表时无需层层改业务函数签名就能自动拿到完全一致的 `correlation_id`！",
        ],
        "alternatives": [
            ["直接引全套 OpenTelemetry SDK + Jaeger/Collector 容器", "符合云原生大厂标准分布式追踪", "单机/个人部署多出重型 Collector 运维负担，且违反 ADR 0003 零厂商重 SDK 原则", "拒绝（保留 W3C traceparent 解析兼容）"],
            ["只在所有业务函数参数里层层手传 correlation_id", "数据流显式", "侵入几十个中间函数签名，极易漏传且把领域逻辑搞乱", "拒绝"],
            ["入队落库持久化 + Worker 入口 ContextVar 恢复 + structlog JSON + 大小轮转", "跨进程不断链、零重型外部依赖、业务代码零侵入、SQL 与 jq 直接联查", "需要在 3 个队列认领入口各写 3 行恢复绑定代码", "采纳（G1）"],
        ],
        "files": [
            {"path": "server/app/observability.py", "change": "实现 structlog JSON 管线、敏感字段递归脱敏、RotatingFileHandler 轮转、W3C traceparent 解析与 RequestContextMiddleware", "why": "统一全进程日志格式、脱敏与追踪上下文管理"},
            {"path": "server/migrations/027_metric_correlation.sql", "change": "为 agent_metrics 表新增 correlation_id 与 trace_id 列及索引", "why": "让每次大模型调用耗时/Token/成本能反查到触发它的用户请求"},
            {"path": "server/app/services/study_chat.py", "change": "发消息入库保存 correlation_id，generate_reply 恢复绑定上下文并打结构化完成事件", "why": "打通流式学习对话异步追踪"},
            {"path": "server/app/services/assessment_jobs.py & assessment_worker.py", "change": "交卷入队写入 correlation_id，Worker claim_step 取出并在 execute_claim 绑定", "why": "打通独立进程考试评分追踪"},
            {"path": "server/app/services/project_jobs.py & project_worker.py", "change": "项目深挖入队写入 result_meta.correlation_id，Worker 阶段执行期恢复绑定", "why": "打通多阶段代码分析 Worker 追踪"},
            {"path": "server/tests/test_observability.py", "change": "验证日志轮转、凭据脱敏、非受信代理头拦截及 HTTP→DB→Worker→AgentMetric 三点同号端到端测试", "why": "用真实隔离库证明跨进程追踪不断链"},
        ],
        "code_snippets": [
            {
                "title": "跨进程 Worker 恢复绑定（以 assessment_worker.py 为例）",
                "explain": "HTTP 请求早已结束返回，独立 Worker 进程从 PostgreSQL 抢到任务后，用上下文管理器把保存的追踪号重新挂回当前协程：",
                "code": """async def execute_claim(claim: StepClaim, worker_id: str, session_factory=SessionLocal):
    with bind_correlation_context(claim.correlation_id, claim.trace_id):
        log.info("assessment.step.started", run_id=claim.run_id, step_id=claim.step_id)
        # 下游内部调用 AgentAdapter.complete() 时，_record_metric 自动读取 current_correlation_id()
        ...""",
            }
        ],
        "verifications": [
            ["三点同号端到端测试（study_chat + assessment_worker + project_worker）", "HTTP 响应头、Worker stderr JSON 日志、PostgreSQL agent_metrics.correlation_id 100% 一致", "pytest tests/test_observability.py -q"],
            ["非受信客户端伪造 X-Correlation-ID 防护", "伪造头被丢弃并重新签发安全 UUID；受信代理合法头正常透传", "test_untrusted_client_cannot_spoof_correlation_id"],
            ["日志大小轮转与脱敏验证", "超限自动切出 .1/.2 备份且 api_key/Authorization 全部变为 [REDACTED]", "test_rotating_file_handler_and_secret_redaction"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：顺着一条请求的「一生」看 4 个锚点",
                "body": "依次打开 `observability.py`（中间件签发）→ `assessment_jobs.py`（写入 DB）→ `assessment_worker.py`（认领并 `bind_correlation_context`）→ `llm.py` 的 `_record_metric`（落入 `AgentMetric`），5 分钟就能彻底看懂跨进程追踪的本质。",
            },
            {
                "title": "第 2 步：在浏览器开发者工具里亲眼看响应头",
                "body": "明天早上打开本地实例做一次对话或点任意接口，在 Chrome Network 面板点开请求，看 Response Headers 里的 `x-correlation-id`，再去 `logs/careerpilot.log` 里用这个 ID 搜索，体验秒级串起整条调用链。",
            },
            {
                "title": "第 3 步：跑一遍可观测性专项测试",
                "body": "运行 `pytest tests/test_observability.py -q`，重点阅读 `test_e2e_out_of_request_worker_correlation` 是如何断言「HTTP 退出后 ContextVar 已清空，但 Worker 执行时重新恢复原 ID」的。",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么仅靠 Python `contextvars.ContextVar` 无法解决 CareerPilot 评分任务的追踪断链？",
                "a": "`ContextVar` 只在同一进程的父子异步任务创建时自动浅拷贝；而考试评分和项目分析是由独立的 `project_worker` 进程通过轮询 PostgreSQL 任务表异步认领执行的，必须以数据库载荷作为跨进程传递媒介。",
            },
            {
                "q": "为什么不能直接把用户请求头里的 `X-Correlation-ID` 原样打进日志？",
                "a": "不可信客户端可能注入超长垃圾串、控制字符，或故意传入他人/系统的已知 ID 制造审计混淆（Log Spoofing）。只有经过 `TRUSTED_PROXY_CIDRS` 校验且满足严格字符集长度约束的代理头才可采纳。",
            },
            {
                "q": "如果日志处理器在每次模型流式 delta 里把原始响应体打进日志会有什么后果？",
                "a": "① 严重泄露用户隐私回答与题库内容；② 高频流式帧瞬间放大百倍磁盘 I/O 并冲刷掉有价值的错误日志。因此我们只记录事件元数据、耗时、Token 与错误分类码，并对敏感键名做递归脱敏。",
            },
        ],
        "elevator_pitch": "针对 Agent 系统里大量任务采用『HTTP 202 入队 + 独立 Worker 进程异步执行』导致日志断链的痛点，我用 `structlog` 落地了统一 JSON 日志、体积轮转与端到端 `correlation_id` 追踪。入口处结合受信代理 CIDR 白名单防止外部伪造追踪号；跨进程边界把 `correlation_id` 持久化进 PostgreSQL 任务载荷，Worker 抢单后通过 `ContextVar` 上下文管理器无侵入恢复，最终让网关响应头、Worker 阶段日志和 `agent_metrics` 计费表三点同号，线上排障直接按一个 ID 就能还原每次大模型调用的来龙去脉。",
        "interviewer_grill": [
            {
                "q": "如果一个项目深挖任务失败后被用户第二天点『重试』，它的 correlation_id 应该沿用昨天的还是生成新的？",
                "intent": "考察对请求级追踪（Correlation ID）与业务实体生命周期（Run/Job ID）语义边界的理解。",
                "a": "必须区分两个维度：`run_id` / `message_id` 标识业务作业实体，而每一次新的用户触发（包括第二天手动点击重试发起的新 HTTP 请求）代表一次新的因果调用链，应当绑定当次重试请求的新 `correlation_id`（并在作业事件历史里保留历次 `attempt` 的追踪号），这样查当次重试为什么超时不会和昨天的旧日志混成一团。",
            },
            {
                "q": "多协程并发跑在一个 Worker 进程里，A 任务的 ContextVar 会不会串到 B 任务里去？",
                "intent": "考察 Python `asyncio` + `contextvars` 底层机制掌握程度。",
                "a": "不会。Python 每个 `asyncio.Task` 在创建时拥有独立的 `contextvars.Context` 拷贝，且我们在 `execute_claim` 外层使用 `try ... finally` 严格调用 `token` `reset()` 还原上下文，即使任务抛异常或被 `CancelledError` 取消，也不会污染事件循环或复用的协程池。",
            },
            {
                "q": "Windows 和 Linux 下多进程同时用 `RotatingFileHandler` 写同一个日志文件有什么坑？你们怎么规避的？",
                "intent": "考察实战运维经验（Windows 文件句柄独占锁导致 `PermissionError` 轮转失败）。",
                "a": "非常经典的坑！Windows 下两个进程同时打开同一个 `.log` 文件时，`RotatingFileHandler.doRollover()` 执行 `os.rename` 会直接因另一个进程持有文件句柄抛 `PermissionError`。因此在我们的架构里，API 进程默认写 `logs/careerpilot.log`，而独立 `project_worker` 进程在启动入口显式分流到独立的 `logs/careerpilot-worker.log`，两边各自独立轮转、互不抢锁，再靠 JSON 里的 `correlation_id` 逻辑聚合！",
            },
        ],
        "red_lines": [
            "这是基于 `structlog` + PostgreSQL 载荷接力的轻量级结构化关联日志体系，不要夸大成部署了全套 OpenTelemetry Collector + Tempo/Jaeger 火焰图集群。",
        ],
    },
]
