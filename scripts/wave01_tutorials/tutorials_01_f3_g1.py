"""Wave 0 Illustrated HTML Tutorial Specs — Part 1: F3 & G1."""
from __future__ import annotations

SPECS_F3_G1 = [
    {
        "id": "F3",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "F3：全量 CI 门禁零豁免闭环（2,002+ 项后端隔离测试 + 前端全构建）",
        "subtitle": "把「只在本地跑顺风测试」变成 GitHub Actions 每次 PR 自动拉起真实 PostgreSQL 16 + age v1.3.2 加密备份工具链的 100% 零豁免硬门禁。",
        "domain": "工程可靠性 / CI-CD 质量门禁 / 跨平台容器化测试",
        "pr_info": "PR #50 → dev (4cbb877)",
        "test_summary": "GitHub Actions 4 任务全绿（2,002+ passed, 0 failed；契约自检 11/11 PASS）",
        "interview_weight": "★★★★☆（工程底线必问：你如何保证 Agent 高速迭代不破窗？）",
        "analogy": "就像化工厂不能只给办公室装烟雾报警器、却把反应釜车间的传感器全拔掉——CI 如果用 `--ignore` 跳过慢测试或挂 `continue-on-error` 放水，最危险的数据库并发锁、子进程沙箱和加密备份恢复演练永远在裸奔。",
        "eli5_story": [
            "在这次改造前，仓库里虽然攒了近两千条高价值的隔离集成测试（覆盖私有模型先冻结后结算、DNS 防重绑定、F6 `age` 加密备份恢复演练、多轮中断续跑），但 CI 配置却存在豁免缺口和跨平台环境漂移隐患。",
            "一旦我们在本地 Windows 上改完代码直接合入，Linux 容器环境下的虚拟内存限制（`RLIMIT_AS`）、PostgreSQL 16 客户端主版本校验、`age v1.3.2` 备份加密二进制缺失、甚至 Python 3.12 小版本升级带来的 `HTMLParser` 解析差异，都会在部署时突然暴雷。",
            "F3 的目标非常纯粹：在 `.github/workflows/ci.yml` 中建立「零 `--ignore` 豁免、零 `continue-on-error` 放水」的四路全量门禁，并把把关规则本身写成静态契约测试 `.github/workflows/tests/test_ci_gate.py`，防止任何人未来偷偷给 CI 松绑。",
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
  <text x="232" y="56" fill="#1e3a8a" font-size="13.5" font-weight="bold">Job 1 · gate-contract（11 项门禁防篡改自检）</text>
  <text x="232" y="74" fill="#475569" font-size="12">test_ci_gate.py 扫描 ci.yml：禁 --ignore、禁 continue-on-error、锁 PG16 与 age</text>

  <rect x="215" y="96" width="420" height="52" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="232" y="118" fill="#065f46" font-size="13.5" font-weight="bold">Job 2 · backend（Ubuntu 24.04 + PG16 + age v1.3.2）</text>
  <text x="232" y="137" fill="#047857" font-size="12">run_isolated_tests.py 创建独立 *_test 库 → 实跑 2,002+ 全量用例</text>

  <rect x="215" y="160" width="420" height="50" rx="10" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="232" y="182" fill="#1e3a8a" font-size="13.5" font-weight="bold">Job 3 · frontend（React 19 + TypeScript + Vite）</text>
  <text x="232" y="200" fill="#475569" font-size="12">npm test (298 用例) + npm run typecheck + npm run build</text>

  <rect x="215" y="222" width="420" height="48" rx="10" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="232" y="243" fill="#92400e" font-size="13.5" font-weight="bold">Job 4 · lint-baseline + Nightly Crash Probe</text>
  <text x="232" y="261" fill="#78350f" font-size="12">ruff / eslint / knip 静态基线 + 独立定时 SIGKILL 崩溃恢复探针</text>

  <line x1="635" y1="62" x2="682" y2="147" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="635" y1="122" x2="682" y2="147" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="635" y1="182" x2="682" y2="147" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="635" y1="242" x2="682" y2="147" stroke="#0f5c4d" stroke-width="2.2"/>

  <rect x="682" y="102" width="170" height="90" rx="12" fill="#ecfdf5" stroke="#10b981" stroke-width="2"/>
  <text x="767" y="138" text-anchor="middle" fill="#065f46" font-size="15" font-weight="bold">准予合入 dev</text>
  <text x="767" y="160" text-anchor="middle" fill="#047857" font-size="12">任一必选任务失败即阻断</text>
  <text x="767" y="178" text-anchor="middle" fill="#047857" font-size="12">保护个人数据与账本</text>
</svg>
        """,
        "diagram_caption": "图 1：F3 四路并行 CI 门禁与门禁契约自检拓扑（含跨平台沙箱与 age v1.3.2 加密备份工具链校验）",
        "thinking_process": [
            "真正把 2,002+ 条测试在 GitHub Actions Linux 容器上全量跑通时，立刻炸出了 3 个本地 Windows 永远发现不了的工业级真问题——这恰恰证明了 F3 门禁的含金量：",
            "第一坑：Linux `RLIMIT_AS` 虚拟地址空间限制误杀 ONNX Runtime。`document_worker.py` 为防解析炸弹限制了子进程内存，但 Linux 下 `RLIMIT_AS` 限制的是虚拟内存映射（mmap），而 `rapidocr-onnxruntime` 加载模型与 OpenMP 线程池需要 ~2GB 虚拟地址空间（实际物理 RSS 很小），沿用小上限会导致图片 OCR 子进程直接 `MemoryError`。我们按 `IMAGE_SUFFIXES` 对图片解析分支精确适配虚拟地址上限，兼顾防炸弹与 OCR 可用性。",
            "第二坑：Runner 镜像漂移与备份加密工具版本校验。`F6` 备份恢复演练要求严格的 `pg_dump` / `pg_restore` 16 主版本与 FiloSottile `age v1.3.2` 文件加密工具；我们显式固定 `ubuntu-24.04`、fail-closed 校验 `(PostgreSQL) 16.` 与 `age --version == v1.3.2`，并固定 `TZ: Asia/Shanghai` 对齐 UTC+8 自然日配额与重测排程。",
            "第三坑：子进程 `stdout` JSON IPC 污染。结构化日志若往 `stdout` 打一行日志，就会把 `token_lifecycle` 与 `document_worker` 基于 `stdout` 传输的 JSON 结果冲坏（`JSONDecodeError: Extra data`）。我们将根日志处理器严格绑定到 `sys.stderr`，彻底隔离诊断日志与数据面 IPC。",
        ],
        "alternatives": [
            ["只跑轻量单元测试，用 `--ignore` 跳过备份恢复与子进程测试", "CI 耗时短", "备份恢复、子进程隔离、账本并发等高危链路失去保护（后续 C7 迁移 61 个文件时的 recovery_probe 漏改正是靠全量 CI 秒抓的！）", "拒绝"],
            ["用 SQLite 内存库替代 PostgreSQL 跑测试", "无需数据库服务容器", "无法验证 `pg_advisory_xact_lock`、`FOR UPDATE SKIP LOCKED`、JSONB 原子更新与真实事务隔离语义", "拒绝"],
            ["Ubuntu 24.04 + PG16 + age v1.3.2 + 零豁免全跑 + 契约单测锁死", "100% 还原核心存储、加密备份与进程边界，每次 PR 自动抓跨模块回归", "单次 CI 约 8~9 分钟（通过并发取消与 pip/npm 缓存控制在高效区间）", "采纳（F3）"],
        ],
        "files": [
            {"path": ".github/workflows/ci.yml", "change": "配置 gate-contract / backend / frontend / lint-baseline 四路门禁，固定 ubuntu-24.04、PG16、age v1.3.2 与 TZ: Asia/Shanghai", "why": "消除环境漂移与测试豁免"},
            {"path": ".github/workflows/nightly-crash-probe.yml", "change": "独立配置定时 + 手动触发的 study_chat_crash_probe.py 进程强杀恢复探针", "why": "持续验证流式生成中途崩溃后的租约过期收敛"},
            {"path": ".github/workflows/tests/test_ci_gate.py", "change": "11 项 unittest 契约检查：禁止 --ignore / continue-on-error / pull_request_target，校验 G6 强口令长度与凭据清空", "why": "用自动化测试锁死 CI 门禁本身，防止后续退化"},
            {"path": "server/app/services/document_worker.py", "change": "Linux RLIMIT_AS 针对 IMAGE_SUFFIXES 单独适配 ONNX 虚拟地址空间需求", "why": "解决 Linux 下 ONNX mmap 虚拟内存受限失败"},
            {"path": "server/app/services/bank_review_actions.py", "change": "前置拦截畸形 `<![` SGML 声明（仅放行合法 CDATA）", "why": "修复 Python 3.12 小版本升级后 HTMLParser 安全补丁行为差异"},
            {"path": "server/app/observability.py", "change": "StreamHandler 严格输出至 sys.stderr", "why": "保护子进程 stdout JSON IPC 通道不被日志污染"},
        ],
        "code_snippets": [
            {
                "title": "门禁防退化自检（.github/workflows/tests/test_ci_gate.py 真实源码）",
                "explain": "零第三方依赖（标准库 `unittest`）直接扫描 `.github/workflows/ci.yml`，任何人试图加 `--ignore` 或 `continue-on-error` 都会在 5 秒内挂掉 `gate-contract` 任务：",
                "code": """class CIGateContract(unittest.TestCase):
    def test_backend_runs_full_suite_with_zero_exemptions_and_strict_pg16(self) -> None:
        body = self.jobs["backend"]
        self.assertIn("python run_isolated_tests.py tests", body)
        self.assertNotIn("--ignore", body)
        self.assertNotIn("continue-on-error", body)
        self.assertIn("postgresql-client-16", body)
        self.assertNotIn("|| sudo apt-get install", body)
        self.assertIn(r"\\(PostgreSQL\\) 16\\.", body)
        self.assertIn("age-v1.3.2-linux-amd64.tar.gz", body)""",
            }
        ],
        "verifications": [
            ["GitHub Actions 全量门禁实跑", "4 个 Job 全部 PASS（Backend 2,002+ passed, 0 failed；Frontend 298 passed + typecheck + build）", "Actions Run #46291540192"],
            ["门禁防篡改契约自检", "11 项 unittest 门禁契约断言全部通过", "python .github/workflows/tests/test_ci_gate.py"],
            ["实战拦截验证（C7 PR #79）", "在 C7 迁移 61 个文件时精准抓出 recovery_probe.py 调用签名漏改", "Actions Run #46301366195 → 修复后全绿"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：读懂「独立一次性测试库」防呆隔离机制",
                "body": "打开 `server/run_isolated_tests.py` 与 `.github/workflows/ci.yml`：观察它如何每次自动创建带随机后缀的 `*_test` 隔离数据库并在跑完后销毁，同时清空所有 `*_API_KEY` 环境变量，确保零真金白银外发、零污染个人 `15432` 实例。",
            },
            {
                "title": "第 2 步：亲手跑一次 0.01 秒的门禁契约自检",
                "body": "在仓库根目录运行 `python .github/workflows/tests/test_ci_gate.py`，看到 `Ran 11 tests ... OK`；理解为什么连权限 `contents: read`、禁用 `pull_request_target` 和 `TZ: Asia/Shanghai` 都要写进契约。",
            },
            {
                "title": "第 3 步：重点吃透「虚拟内存 RLIMIT_AS vs 物理内存 RSS」与「stdout IPC 隔离」两个真坑",
                "body": "打开 `server/app/services/document_worker.py` 与 `server/app/observability.py`：这两个跨平台踩坑案例在面试官问「你在项目里遇到过什么印象深刻的 Linux 容器疑难杂症」时，是极佳的一手实战素材！",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么在子进程架构里，结构化日志必须打到 stderr 而绝对不能打到 stdout？",
                "a": "因为父子进程（如 `document_worker`、`token_lifecycle`）通过 `stdout` 传输机器可读的 JSON 载荷（IPC）；一旦日志初始化往 `stdout` 混入一行文本，父进程 `json.loads` 就会报 `Extra data` 崩溃。POSIX 规范中数据流走 stdout、诊断日志走 stderr。",
            },
            {
                "q": "为什么 CI 里专门安装 `age v1.3.2` 和 `postgresql-client-16`？",
                "a": "`F6` 加密备份恢复守卫使用 FiloSottile 的现代文件加密工具 `age` 对 `pg_dump` 16 生成的备份归档做信封加密并在隔离新库实测 `pg_restore`；锁死主版本才能保证备份恢复演练在 CI 上 100% 真实跑通而非跳过。",
            },
            {
                "q": "Linux 下给运行 ONNX 推理的子进程设过小的 `RLIMIT_AS` 为什么会崩，即使图片只有 100KB？",
                "a": "`RLIMIT_AS` 限制的是虚拟地址空间总量（含动态库 `.so` 映射、ONNX Runtime 内存池和多线程栈预留），不是物理驻留内存 RSS；ONNX Runtime 启动即映射超 1GB 虚拟地址，触发 mmap ENOMEM。",
            },
        ],
        "elevator_pitch": "在推进 Agent 多轮网关重构前，我先把项目的全量 CI 门禁建成了零豁免闭环：每次 PR 自动在隔离的 PostgreSQL 16 容器与 `age v1.3.2` 备份加密工具链上跑满 2,000+ 条集成测试和前端全构建，并用 11 项静态契约测试禁止 `--ignore` 跳过或 `continue-on-error` 放水。在打通跨平台门禁的过程中，我还定位并解决了 Linux `RLIMIT_AS` 虚拟地址空间误杀 ONNX OCR 子进程、以及 `structlog` 写入 `stdout` 污染子进程 JSON IPC 通道两个隐蔽问题。后续做全仓 61 文件无状态网关净切时，这套门禁实打实拦住了恢复探针的签名漏改。",
        "interviewer_grill": [
            {
                "q": "2,000 多条集成测试每次 PR 都全跑，随着测试涨到 1 万条 CI 变慢怎么办？你会怎么分层而不牺牲安全性？",
                "intent": "考察工程效率与质量保障的平衡能力，看你是不是只会蛮干。",
                "a": "分三层演进：① 当前 8~9 分钟内坚持 PR 全跑，性价比最高；② 超过 10 分钟后用 `pytest-xdist` 按测试模块分配独立一次性 `_test` 数据库并行分片（4 shard 可压回 2~3 分钟），仍然保持 PR 零豁免全覆盖；③ 只有真正耗时长达数十分钟的循环强杀压测（如 `study_chat_crash_probe.py`）才拆到独立 `nightly-crash-probe.yml` 每日定时巡检 + 关键路径按需触发。",
            },
            {
                "q": "你提到用真实 PostgreSQL 跑测试，怎么防止开发者本地误跑测试把自己的真实个人库清空了？",
                "intent": "考察破坏性操作防呆设计（Safety by Construction）。",
                "a": "做了多重硬锁：① 统一入口 `run_isolated_tests.py` 每次自动创建一次性 `careerpilot_suite_<timestamp>_<rand>_test` 新库并在结束后销毁；② 测试夹具与恢复演练入口强制校验目标库名以 `_test` 结尾且隔离于个人实例 `15432` 生产库，不满足前置条件直接抛异常熔断退出。",
            },
            {
                "q": "如果上游大模型在 CI 里不能真调（费钱且不稳定），你们怎么测流式超时、断流和计费边界？",
                "intent": "考察确定性测试替身（Deterministic Fake Transport）设计。",
                "a": "我们在 `ci.yml` 显式清空全部 `*_API_KEY`，并在测试中通过 `httpx.MockTransport` 与受控字节流生成器构造确定性故障注入：包括按奇数字节切碎 UTF-8 中文与 SSE `tool_calls` 增量帧、模拟收到响应头后中途断流、模拟 DNS 轮询与私网重绑定返回等，既零外网开销毫秒级复现，又完整穿过真实的流解析状态机与 PostgreSQL `PrivateModelCall` 账本事务。",
            },
        ],
        "red_lines": [
            "不要宣称 CI 包含真实云端商业大模型在线拨测（CI 显式清空 API Key 跑确定性传输层桩，真实供应商连通性由本地/线上受控冒烟验证）。",
            "`lint-baseline` 任务对存量风格统计为非阻断摘要（advisory baseline），而 `gate-contract`、`backend`、`frontend` 三大功能与安全门禁为 100% 硬阻断。",
        ],
    },
    {
        "id": "G1",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "G1：结构化 JSON 日志、大小轮转与跨异步边界 `correlation_id` 全链路贯通",
        "subtitle": "消除 HTTP 请求落库变成后台异步任务就「断线失联」的黑盒：统一 `X-Request-ID` 串起网关响应头、3 类后台 Worker 日志与 `AgentMetric` 计费表。",
        "domain": "可观测性（Observability）/ 跨进程异步追踪 / 防日志伪造与轮转",
        "pr_info": "PR #52 (95bb961) + PR #50 (4cbb877)",
        "test_summary": "test_observability.py 等可观测性与三点同号端到端套件全部通过",
        "interview_weight": "★★★★★（Agent 系统必考：异步任务出问题你怎么在 1 分钟内定位全链路？）",
        "analogy": "就像医院挂号时的「就诊手环条码」：不管你从门诊（HTTP `X-Request-ID`）转去待检大厅（数据库任务表），还是稍后由独立化验科进程（后台 Worker）出结果、财务科记账（`AgentMetric.correlation_id`），所有单据印的都是同一个手环号，一搜就能拼出完整病历。",
        "eli5_story": [
            "在传统同步 Web 应用里，打日志很简单：一个请求进来绑一个 ID 放在协程局部变量 `ContextVar` 里就够了。但 Agent 系统大量重活（流式助教生成、考卷逐题判卷、项目多阶段代码深挖）都是「HTTP 先落库返回，后台任务或独立 Worker 进程稍后认领执行」。",
            "一旦跨过 PostgreSQL 任务表这道墙，内存里的 `ContextVar` 就彻底丢了！以前出问题时，你看到前端报错拿到 `request_id`，去翻独立 Worker 日志和 `agent_metrics` 模型扣费表，完全不知道哪一次大模型超时对应哪一次用户操作；而且纯文本日志没有大小轮转，长跑还会撑爆磁盘。",
            "G1 补齐了轻量硬核的可观测底座：基于 `structlog` 向 `stderr` 输出统一 JSON 日志 + `RotatingFileHandler` 自动按体积轮转 + 默认防反射伪造的统一 `X-Request-ID` 中间件 + 把 `correlation_id` 持久化进任务记录并在 Worker 认领时通过 `bind_correlation_context` 恢复，最终落进 `AgentMetric.correlation_id`。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 290" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="G1 跨异步边界 correlation_id 三点同号传播链路图">
  <rect x="10" y="10" width="860" height="270" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="25" y="55" width="180" height="95" rx="12" fill="#1e3a5f"/>
  <text x="115" y="82" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">1. RequestContextMiddleware</text>
  <text x="115" y="104" text-anchor="middle" fill="#bfdbfe" font-size="11">默认服务端自签防伪造反射</text>
  <text x="115" y="122" text-anchor="middle" fill="#93c5fd" font-size="11">trust_request_id_header 可选开启</text>
  <text x="115" y="140" text-anchor="middle" fill="#fde68a" font-size="11">回写 X-Request-ID == 错误信封 ID</text>

  <line x1="205" y1="102" x2="240" y2="102" stroke="#0f5c4d" stroke-width="2.5"/>

  <rect x="240" y="55" width="190" height="95" rx="12" fill="#eff6ff" stroke="#60a5fa"/>
  <text x="335" y="82" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="bold">2. PostgreSQL 跨进程接力</text>
  <text x="335" y="104" text-anchor="middle" fill="#334155" font-size="11.5">StudyMessage / ScoringRun</text>
  <text x="335" y="122" text-anchor="middle" fill="#334155" font-size="11.5">ProjectRun 持久化 correlation_id</text>
  <text x="335" y="140" text-anchor="middle" fill="#0f5c4d" font-size="11" font-weight="bold">跨越进程与时间边界保存</text>

  <line x1="430" y1="102" x2="465" y2="102" stroke="#0f5c4d" stroke-width="2.5"/>

  <rect x="465" y="55" width="185" height="95" rx="12" fill="#ecfdf5" stroke="#34d399"/>
  <text x="557" y="82" text-anchor="middle" fill="#065f46" font-size="13" font-weight="bold">3. Worker 认领恢复绑定</text>
  <text x="557" y="104" text-anchor="middle" fill="#047857" font-size="11.5">bind_correlation_context()</text>
  <text x="557" y="122" text-anchor="middle" fill="#047857" font-size="11.5">注入 structlog ContextVars</text>
  <text x="557" y="140" text-anchor="middle" fill="#065f46" font-size="11">退出时 finally 干净 reset</text>

  <line x1="650" y1="102" x2="685" y2="102" stroke="#0f5c4d" stroke-width="2.5"/>

  <rect x="685" y="55" width="170" height="95" rx="12" fill="#0f5c4d"/>
  <text x="770" y="82" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">4. 三点同号汇聚</text>
  <text x="770" y="104" text-anchor="middle" fill="#a7f3d0" font-size="11.5">① HTTP X-Request-ID 头</text>
  <text x="770" y="122" text-anchor="middle" fill="#a7f3d0" font-size="11.5">② Worker stderr JSON 日志</text>
  <text x="770" y="140" text-anchor="middle" fill="#fde68a" font-size="11.5">③ AgentMetric.correlation_id</text>

  <rect x="40" y="178" width="800" height="80" rx="10" fill="#fffbeb" stroke="#fbbf24"/>
  <text x="60" y="202" fill="#92400e" font-size="13" font-weight="bold">安全防伪与零泄密设计：</text>
  <text x="60" y="224" fill="#78350f" font-size="12">• 防头反射注入：默认 trust_request_id_header=False 服务端强制新签 ID；开启受信反代后亦严格校验 ^[A-Za-z0-9._:-]{1,128}$</text>
  <text x="60" y="244" fill="#78350f" font-size="12">• 源头零记录敏感面：访问日志仅打 method / path / status / duration_ms（绝不记录 Authorization/Cookie/Query/Body）+ 大小轮转</text>
</svg>
        """,
        "diagram_caption": "图 2：G1 从 `X-Request-ID` 入口防伪、PostgreSQL 任务持久化接力到 Worker ContextVar 恢复与 `AgentMetric` 落库的闭环",
        "thinking_process": [
            "做请求关联追踪最容易犯两个错误：一是默认无条件信任并回显客户端发来的 `X-Request-ID`（违背 E3/F7 安全契约，让不可信客户端能伪造日志追踪号或做头反射污染）；二是只靠进程内 `ContextVar` 传递，忘了独立进程 `project_worker` / `assessment_worker` 根本不在 API 进程内存里！",
            "因此我们在 `RequestContextMiddleware` 中采用默认防反射策略（`trust_request_id_header=False`）：直连模式下服务端一律生成全新 ID 并统一写入响应头 `X-Request-ID` 与 F7 错误信封的 `request_id`；仅当部署在受控网关后显式开启 `trust_request_id_header=True` 且入站 `X-Request-ID` / `X-Trace-ID` 匹配 `^[A-Za-z0-9._:-]{1,128}$` 时才予采纳。同时访问日志坚持「源头最小化」，只记录 `method / path / status / duration_ms`，从根源杜绝请求头 Token、Cookie 或查询参数落盘。",
            "跨越异步边界时，入队阶段把 `current_correlation_id()` 写入 `StudyMessage`、`ScoringRun`（评分任务）与 `ProjectRun`（项目分析任务）；Worker 认领步骤后通过 `with bind_correlation_context(correlation_id, trace_id):` 恢复上下文，下游 `AgentAdapter.complete` 落库 `AgentMetric` 时自动写入同一 `correlation_id`（`027_metric_correlation.sql`）。",
        ],
        "alternatives": [
            ["直接引重型 OpenTelemetry SDK + 独立 Collector 容器", "云原生标准组件齐全", "增加本地单机容器编排负担，且违背 ADR-0003 不引入重厂商/遥测 SDK 的轻量可控原则", "拒绝（第 4 波 K3 按需对齐轻量 Span Schema）"],
            ["在几十个业务函数签名里层层显式传 `correlation_id` 参数", "调用链显式", "严重污染领域函数接口，漏传一处即断链", "拒绝"],
            ["入队落库持久化 + Worker 入口 `bind_correlation_context` + `structlog` stderr JSON + `RotatingFileHandler`", "跨进程不断链、零侵入业务函数、API/Worker/DB 三点同号直接联查", "需为 `agent_metrics` 补齐迁移列并覆盖 3 条异步消费入口", "采纳（G1）"],
        ],
        "files": [
            {"path": "server/app/observability.py", "change": "实现 structlog stderr JSON 渲染、RotatingFileHandler 体积轮转、RequestContextMiddleware 统一 X-Request-ID 与 bind_correlation_context", "why": "统一日志结构、轮转防爆盘与跨异步上下文绑定"},
            {"path": "server/migrations/027_metric_correlation.sql", "change": "为 agent_metrics 表新增 correlation_id 列与查询索引", "why": "让每次付费模型调用可精准关联回触发请求"},
            {"path": "server/app/services/study_chat.py", "change": "聊天消息入库保存关联 ID，后台生成协程恢复绑定上下文", "why": "打通流式学习对话异步追踪"},
            {"path": "server/app/services/assessment_jobs.py & assessment_worker.py", "change": "ScoringRun 入队保存关联 ID，Worker 认领执行期恢复绑定", "why": "打通独立进程考试判卷追踪"},
            {"path": "server/app/services/project_jobs.py & project_worker.py", "change": "ProjectRun 入队保存关联 ID，多阶段代码分析执行期恢复绑定", "why": "打通项目深挖 Worker 追踪"},
            {"path": "server/tests/test_observability.py", "change": "覆盖 JSON 格式化、轮转、trust_request_id_header 开关及 study_chat / assessment_worker / project_worker 三点同号端到端实测", "why": "在真实隔离 PG 库上验证跨进程不断链"},
        ],
        "code_snippets": [
            {
                "title": "默认防伪签发 + 受信网关白名单采纳（server/app/observability.py 真实逻辑）",
                "explain": "默认绝不反射客户端自带的任意头；开启受信代理开关后也必须通过严格的字符集与长度正则校验：",
                "code": """if existing:
    correlation_id = existing
elif trust_header:
    headers = Headers(scope=scope)
    correlation_id = _accepted_id(headers.get(REQUEST_ID_HEADER), generate=True)
    trace_id = _accepted_id(headers.get(TRACE_ID_HEADER), generate=False)
else:
    correlation_id = new_correlation_id()
    trace_id = ""
state["request_id"] = correlation_id""",
            }
        ],
        "verifications": [
            ["三点同号端到端隔离实测", "验证 HTTP X-Request-ID == Worker stderr JSON 日志 == AgentMetric.correlation_id 在 3 条异步链路全一致", "pytest tests/test_observability.py -q"],
            ["防反射与错误信封对齐验证", "默认丢弃外部伪造 X-Request-ID，且响应头与 4xx/5xx 错误信封 request_id 严格相等", "pytest tests/test_observability.py -q"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：顺着一条请求的「一生」走读 4 个源码锚点",
                "body": "依次打开 `server/app/observability.py`（`RequestContextMiddleware`）→ `server/app/services/assessment_jobs.py`（写入 `ScoringRun`）→ `assessment_worker.py`（`bind_correlation_context`）→ `llm.py`（写入 `AgentMetric.correlation_id`），5 分钟即可贯通。",
            },
            {
                "title": "第 2 步：在浏览器 Network 面板观察 `X-Request-ID`",
                "body": "打开本地验收实例点击任意接口，查看响应头 `X-Request-ID`（出错时与响应 JSON 的 `request_id` 完全一致），再用该 ID 在日志与 `agent_metrics` 表中检索整条链路。",
            },
            {
                "title": "第 3 步：阅读 `server/tests/test_observability.py` 的跨进程断言",
                "body": "看测试如何在 HTTP 请求早已结束后，手动驱动 `assessment_worker` 与 `project_worker` 跑完一步，并同时断言 `stderr` 捕获的 JSON 行与数据库 `AgentMetric` 行的 `correlation_id` 完全相等。",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么仅靠 Python `contextvars.ContextVar` 无法解决 CareerPilot 评分与项目分析任务的追踪断链？",
                "a": "`ContextVar` 只在同一进程的父子协程创建时继承；而考试评分和项目深挖是由独立的 `app.project_worker` 进程轮询 PostgreSQL 任务表异步认领执行的，必须把 `correlation_id` 持久化进数据库任务记录再在 Worker 侧恢复。",
            },
            {
                "q": "为什么 `trust_request_id_header` 默认设为 `False`？",
                "a": "当服务未部署在已剥离外部头的受控反向代理之后时，若直接采纳并回显客户端发来的 `X-Request-ID`，攻击者可伪造任意已有请求 ID 混淆审计日志（Log Spoofing）。默认服务端新签 ID 最安全。",
            },
            {
                "q": "相比写复杂的正则去日志里替掉密码，G1 的 HTTP 访问日志是怎么防敏感凭据泄露的？",
                "a": "采用「结构化白名单最小采集」原则：`http.request.completed` 事件只记录 `method`、`path`、`status` 和 `duration_ms` 四个安全标量字段，从源头绝不采集 `Authorization`、`Cookie`、Query 参数或请求/响应正文。",
            },
        ],
        "elevator_pitch": "针对 Agent 系统大量采用『HTTP 入队 + 独立 Worker 进程异步执行』导致排障断链的痛点，我在 G1 落地了基于 `structlog` 的 `stderr` 结构化 JSON 日志、大小轮转与跨异步边界 `correlation_id` 全链路贯通。入口层默认服务端自签 `X-Request-ID` 防止外部伪造反射并对齐错误信封 `request_id`；跨进程边界将 `correlation_id` 持久化进 `StudyMessage`、`ScoringRun` 和 `ProjectRun`，Worker 抢单后通过 `bind_correlation_context` 恢复到 `ContextVar`，最终实现 HTTP 响应头、Worker JSON 日志与 PostgreSQL `AgentMetric.correlation_id` 三点同号。",
        "interviewer_grill": [
            {
                "q": "如果一个项目深挖任务失败后被用户第二天点『重试』，它的 correlation_id 应该沿用昨天的还是生成新的？",
                "intent": "考察对请求级因果追踪（Correlation ID）与业务作业实体（Run ID）语义边界的理解。",
                "a": "必须分开建模：`run_id` 标识业务作业生命周期，而第二天用户点击重试发起的新 HTTP 请求是一次全新的触发动作，应绑定当次请求的新 `correlation_id` 来追踪本次重试的模型调用与日志，通过 `run_id` 串联多次尝试，通过 `correlation_id` 隔离单次触发。",
            },
            {
                "q": "多协程在同一进程里交错执行，A 任务的 `bind_correlation_context` 会污染 B 任务吗？",
                "intent": "考察 Python `asyncio` + `contextvars` 底层机制。",
                "a": "不会。每个 `asyncio.Task` 拥有独立的 `Context` 快照，且 `bind_correlation_context` 是基于 `ContextVar.set/reset` Token 的 `contextmanager`，在 `finally` 块严格回退到进入前状态，即使任务抛异常或被 `CancelledError` 取消也绝不泄漏。",
            },
            {
                "q": "Windows 下 API 进程和独立 Worker 进程如果同时写同一个日志文件做 `RotatingFileHandler` 轮转会发生什么？",
                "intent": "考察跨平台生产运维实战经验。",
                "a": "Windows 文件系统对打开的文件句柄加共享锁，多进程写同一文件在触发 `doRollover()` 重命名时会抛 `PermissionError`！所以我们在 `deploy/start-personal.ps1` 等启动脚本中将 API 与 Worker 的日志分流到各自独立的文件句柄，再依靠 JSON 结构里的同一 `correlation_id` 做逻辑关联查询。",
            },
        ],
        "red_lines": [
            "这是遵循 ADR-0003 零重型遥测 SDK 原则构建的 `structlog` JSON + PG `AgentMetric` 三点关联底座；完整的父子层级 OpenTelemetry GenAI Span 树与前端轨迹回放将在第 4 波 `K3` 演进落地。",
        ],
    },
]
