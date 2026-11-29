"""Wave 1 Illustrated HTML Tutorial Specs — Part 5: C1 & B8."""
from __future__ import annotations

SPECS_C1_B8 = [
    {
        "id": "C1",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P1",
        "title": "C1：模型感知零外网 `TokenCounter` 与两阶段计费安全上界",
        "subtitle": "正式取代 ADR-0004 的粗糙 UTF-8 字节估算：兼顾冷缓存 100% 离线零网络阻塞、原生 OpenAI 精确分词与异构模型安全裕度。",
        "domain": "Token 经济学 / 上下文窗口预算 / 离线确定性分词与计费护栏",
        "pr_info": "PR #81 → dev (333d9f7)",
        "test_summary": "145 项分词精度、冷缓存断网熔断桩与账本预留测试全部通过",
        "interview_weight": "★★★★☆（工程细节试金石：tiktoken 冷启动外网阻塞大坑你防了吗？中继模型怎么防少冻？）",
        "analogy": "以前算上下文预算就像机场行李称重时不用秤，而是拿尺子量箱子体积（把装满中文汉字的轻箱子按 3 倍字节判超重砍半，遇到密集代码符号却可能低估）；更危险的是普通联网电子秤没网时会卡死整个柜台。C1 换上了「本地词表先验探测离线精密秤 + 异构航司安全裕度垫」。",
        "eli5_story": [
            "在 C1 之前，系统沿用了启动期的 UTF-8 字节数启发式预算（记录于 `ADR-0004`）：中文 1 个汉字占 3 个 UTF-8 字节，但在现代大模型词表（如 `o200k_base` 或 DeepSeek/Qwen 大词表）里平均只占 0.6~1.2 个 Token，按字节算直接浪费了一半以上的有效中文上下文窗口；反过来一段全由单字节括号、正则或缩进组成的高密度代码，字节数与 Token 数逼近 1:1，又存在低估风险。",
            "然而直接调开源库 `tiktoken.get_encoding('o200k_base')` 藏着一个极易引发生产事故的暗坑：`tiktoken` 安装包内默认不打包几 MB 的 `.tiktoken` 词表文件，冷缓存首次调用时它会在底层同步调用无超时的 `requests.get('https://openaipublic.blob.core.windows.net/...')` 去外网下载！在内网容器或网络抖动时，不仅会直接卡死 FastAPI `asyncio` 事件循环，还会绕过我们的 `ModelOutboundPolicy` 出站白名单！",
            "C1 交付了零外网隐患的 `TokenCounter`（并将 `ADR-0004` 正式演进为 `SUPERSEDED`）：先用纯本地文件校验 `_has_local_tiktoken_cache` 确认磁盘词表就绪且确属原生 OpenAI 模型族时返回 `exact=True`；冷缓存或第三方/中继模型 0ms 切换至分段校准估算（诚实标记 `exact=False` 并乘 `1.08x~1.15x` 安全系数），同时通过 `TokenCounter.billing_ceiling()` 为私有账本提供保守预留上界。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 300" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C1 零外网模型感知 TokenCounter 与 billing_ceiling 决策架构">
  <rect x="10" y="10" width="860" height="280" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="24" y="84" width="186" height="118" rx="12" fill="#1e3a5f"/>
  <text x="117" y="114" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">messages + tools 输入</text>
  <text x="117" y="138" text-anchor="middle" fill="#bfdbfe" font-size="11.5">归一化 ToolCallItem / dict</text>
  <text x="117" y="158" text-anchor="middle" fill="#bfdbfe" font-size="11.5">计入角色帧开销与回复引导</text>
  <text x="117" y="180" text-anchor="middle" fill="#fde68a" font-size="11">脏输入 Fail-Closed 抛 503</text>

  <line x1="210" y1="143" x2="252" y2="90" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="210" y1="143" x2="252" y2="205" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="252" y="34" width="340" height="108" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="270" y="60" fill="#065f46" font-size="12.8" font-weight="bold">路径 A：原生 OpenAI 模型族 + 本地词表文件 ≥ 100KB</text>
  <text x="270" y="84" fill="#047857" font-size="11.8">· _has_local_tiktoken_cache() 先验核对 SHA-1 缓存文件</text>
  <text x="270" y="104" fill="#047857" font-size="11.8">· GPT-4o/4.1/o1/o3 → o200k_base；旧 GPT-4 → cl100k_base</text>
  <text x="270" y="125" fill="#065f46" font-size="11.8" font-weight="bold">➜ TokenEstimate(exact=True, method="tiktoken:...")</text>

  <rect x="252" y="158" width="340" height="110" rx="12" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="270" y="184" fill="#1e3a8a" font-size="12.8" font-weight="bold">路径 B：DeepSeek/Qwen/中继网关 或 冷缓存离线环境</text>
  <text x="270" y="208" fill="#334155" font-size="11.8">· 严禁运行期触发 tiktoken 隐式 requests.get 外网下载！</text>
  <text x="270" y="228" fill="#334155" font-size="11.8">· 本地词表跨族缩放 (×1.08) 或 CJK/代码符号分段校准 (×1.12~1.15)</text>
  <text x="270" y="249" fill="#1e3a8a" font-size="11.8" font-weight="bold">➜ TokenEstimate(exact=False) 诚实标记近似态</text>

  <line x1="592" y1="90" x2="632" y2="143" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="592" y1="205" x2="632" y2="153" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="632" y="54" width="222" height="192" rx="12" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="743" y="82" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">全链路两大消费场景</text>
  <rect x="648" y="98" width="190" height="58" rx="8" fill="#ffffff" stroke="#fde68a"/>
  <text x="658" y="119" fill="#78350f" font-size="11.5" font-weight="bold">1. count_messages() 窗口拟合</text>
  <text x="658" y="139" fill="#78350f" font-size="11">study_chat / autopilot 释放中文容量</text>
  <rect x="648" y="168" width="190" height="62" rx="8" fill="#ffffff" stroke="#fde68a"/>
  <text x="658" y="189" fill="#991b1b" font-size="11.5" font-weight="bold">2. billing_ceiling() 账本预留</text>
  <text x="658" y="209" fill="#78350f" font-size="11">private_model_billing 保守封顶</text>
  <text x="658" y="223" fill="#78350f" font-size="10.5">防止跨分词器偏差触发 RESERVATION_EXCEEDED</text>
</svg>
        """,
        "diagram_caption": "图 1：C1 零外网 `TokenCounter` 架构——本地 SHA-1 缓存探测守卫 + 模型族诚实标记 + `billing_ceiling` 保守预留",
        "thinking_process": [
            "独立审查 R1/R2 帮我们把 `TokenCounter` 打磨出了三个极具含金量的生产级细节：",
            "第一，零外网冷缓存守卫（`_has_local_tiktoken_cache`）：`tiktoken` 按下载 URL 的 SHA-1 作为本地缓存文件名（`cl100k_base` 对应 `9b5ad71b2ce5302211f9c61530b329a4922fc6a4`，`o200k_base` 对应 `fb374d419588a4632f3f557e76b4b70aebbca790`），按 `TIKTOKEN_CACHE_DIR → DATA_GYM_CACHE_DIR → <tempdir>/data-gym-cache` 顺序查找。我们在调 `tiktoken` 前先用 `os.path.isfile(candidate) and os.path.getsize(candidate) >= 100_000` 核验本地文件确实完整存在；若未预热则 0ms 直接走纯本地 `_subword_heuristic_raw`，并在单测中把 `socket.getaddrinfo` 焊死成抛异常来证明冷缓存 100% 零 DNS/网络企图！",
            "第二，防止兼容中继网关「伪精确」：很多开发者把 `provider` 填成 `'openai'` 去连 OneAPI / OpenRouter 转发的 `deepseek-chat` 或 `qwen-max`。如果只看 `provider == 'openai'` 就标 `exact=True`，会因为异构词表差异少预留 5%~8% Token，进而触发 `PrivateModelCall` 的事后超预留日熔断（`RESERVATION_EXCEEDED`）！因此 `_is_exact_openai_family(model)` 严格核验真实模型名前缀，非原生 OpenAI 模型一律诚实标 `exact=False` 并乘跨族安全系数。",
            "第三，`ToolCallItem` 与 `tools` 定义全覆盖：多轮消息中的 `ToolCallItem` 冻结对象先经 `.to_wire()` 归一化再序列化计量，避免 `json.dumps` 抛 `TypeError` 且确保工具参数与工具 Schema 开销一分不漏。",
        ],
        "alternatives": [
            ["裸调 `tiktoken.encoding_for_model()` 不做本地缓存检查", "几行代码", "无外网容器或海外存储抖动时，同步 HTTP 请求直接挂死整个异步事件循环且违反出站安全策略", "拒绝"],
            ["在镜像里捆绑各家模型的 HuggingFace `transformers` 分词器", "开源模型分词准", "镜像膨胀大且仍无法覆盖闭源或动态新增模型名", "拒绝"],
            ["本地 SHA-1 缓存先验守卫 `tiktoken` + 模型族诚实标记 + 分段校准与 `billing_ceiling` 安全垫", "毫秒级零网络开销，释放中文窗口容量，同时守住两阶段账本零超预留底线", "需维护清晰的缓存目录探测与双模式回归测试", "采纳（C1，取代 ADR-0004）"],
        ],
        "files": [
            {"path": "server/app/services/token_counter.py", "change": "实现 `TokenEstimate`、`_has_local_tiktoken_cache`、`TokenCounter`（`count_text` / `count_messages` / `billing_ceiling`）与 `ToolCallItem` 归一化", "why": "建立离线安全、模型感知的统一分词基础设施"},
            {"path": "server/app/services/private_model_billing.py & public_model.py", "change": "接入 `DEFAULT_TOKEN_COUNTER.billing_ceiling` 计算预留上限", "why": "防止高密度代码或跨词表模型预留不足"},
            {"path": "server/app/services/study_chat.py & project_autopilot_engine.py", "change": "多轮消息窗口裁剪与项目深挖分块预算改用 `TokenCounter`", "why": "解决中文 3 字节估算浪费一半上下文窗口的问题"},
            {"path": "docs/adr/0004-utf8-byte-token-budget.md & docs/adr/README.md", "change": "将 ADR-0004 正式标记为 `SUPERSEDED`", "why": "完整记录架构演进"},
            {"path": "server/tests/test_c1_token_counter.py & .github/workflows/ci.yml", "change": "新增断网熔断桩测试、`ToolCallItem` 计数测试及 CI 安装期 `/tmp/tiktoken-cache` 预热", "why": "锁死零外网与精度契约"},
        ],
        "code_snippets": [
            {
                "title": "冷缓存零外网守卫真实源码（server/app/services/token_counter.py:43-66）",
                "explain": "先验检查本地 SHA-1 词表文件存在且大小 `>= 100_000` 字节，彻底封死 `tiktoken` 运行期同步联网下载：",
                "code": """def _has_local_tiktoken_cache(encoding_name: str) -> bool:
    \"\"\"Verify the BPE rank file exists on local disk so tiktoken never makes an outbound HTTP call.\"\"\"
    sha1_key = _ENCODING_CACHE_SHA1.get(encoding_name)
    if not sha1_key:
        return False
    ...
    for directory in dirs:
        if not directory:
            continue
        candidate = os.path.join(directory, sha1_key)
        try:
            if os.path.isfile(candidate) and os.path.getsize(candidate) >= 100_000:
                return True
        except OSError:
            continue
    return False""",
            }
        ],
        "verifications": [
            ["冷缓存断网熔断与中继安全系数测试", "禁用 socket.getaddrinfo 后 0ms 无网络降级；中继模型诚实返回 exact=False", "pytest tests/test_c1_token_counter.py -q"],
            ["私有账本与学习对话联调回归", "145 项隔离测试 + GitHub Actions 全量门禁全绿", "PR #81 (333d9f7)"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：背熟 `tiktoken` 冷启动同步联网这个实战排雷案例",
                "body": "面试官问上下文预算管理时，主动讲出 `tiktoken` wheel 不含 `.tiktoken` 词表文件、冷缓存会调同步 `requests.get` 卡死 `asyncio` 事件循环，以及你如何用 SHA-1 本地文件探测 + CI 预热根治它——这比背八股文强十倍。",
            },
            {
                "title": "第 2 步：联系 E2 账本理解为什么要防「少预留（Under-Reservation）」",
                "body": "在 CareerPilot 的 `private_model_billing.py` 中，一旦某次调用真实 `actual_nano_cny > reserved_nano_cny`，出于安全审计会触发当天 `RESERVATION_EXCEEDED` 保护锁！所以 `billing_ceiling()` 对非原生词表必须留足安全垫。",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么 `_has_local_tiktoken_cache` 除了判断 `os.path.isfile` 还要校验 `getsize >= 100_000`？",
                "a": "防止上次构建或预热中途被截断留下 0 字节或半截损坏缓存文件（真实 `cl100k_base` / `o200k_base` 词表文件均在 MB 级别），确保加载安全可靠。",
            },
            {
                "q": "当 `provider='openai'` 但 `model='deepseek-v4'` 时，为什么 `TokenEstimate.exact` 必须为 `False`？",
                "a": "因为底层中继实际运行的是 DeepSeek 分词器而非 OpenAI 分词器，标记 `exact=False` 会自动乘跨词表安全系数并在 `billing_ceiling()` 附加缓冲，避免账本真实扣费超出预留额触发 `RESERVATION_EXCEEDED`。",
            },
        ],
        "elevator_pitch": "在 C1 中，我实现了零外网隐患的模型感知 `TokenCounter`，正式取代了早期浪费中文一半窗口的 UTF-8 字节预算（将 ADR-0004 演进为 SUPERSEDED）。我重点解决了两个工程陷阱：一是针对 `tiktoken` 冷缓存会偷偷发起无超时同步 HTTP 下载词表阻塞 `asyncio` 事件循环的隐患，加了本地 SHA-1 缓存文件先验守卫与构建期预热，冷缓存 0ms 安全降级至校准亚词估算；二是严格核验真实模型族而非盲信 `provider='openai'` 标签，对第三方与中继模型诚实标 `exact=False` 并在 `billing_ceiling()` 留足安全裕度，兼顾了上下文利用率与两阶段账本零超预留。",
        "interviewer_grill": [
            {
                "q": "如果一次请求挂载了多个复杂的 Function Calling `tools` 定义和历史 `ToolCallItem` 调用记录，这部分开销怎么算？",
                "intent": "考察 Agent 系统中最容易被漏算的工具 Schema 与调用帧开销。",
                "a": "全部纳入统一计量！`TokenCounter.count_messages(messages, tools=tools)` 不仅计入每条消息的角色帧开销，还通过 `.to_wire()` 将冻结的 `ToolCallItem` 数据类与 `tools` JSON Schema 参数定义统一归一化后计入输入 Token 与 `billing_ceiling`，杜绝因长工具描述漏算导致窗口溢出或预留穿仓。",
            },
        ],
        "red_lines": [
            "坦诚说明：对非 OpenAI 异构模型，事前计数是带安全系数的本地校准估算（`exact=False`），事后落账则以网关返回的真实 `usage` 精确结算，事前防穿仓、事后保精确。",
        ],
    },
    {
        "id": "B8",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P1",
        "title": "B8：结构化解码护栏（Strict `json_schema` + 400 零消耗降级重修）与历史观察折叠（`ObservationMasker`）",
        "subtitle": "上半场用严格受限解码 + 负向能力缓存终结「扫括号抠 JSON」，下半场用固定轮次号观察折叠防住多步工具链上下文雪崩！",
        "domain": "Constrained Decoding（受限解码）/ Pydantic 路径级修复 / Context Engineering",
        "pr_info": "PR #82 → dev (80b6759)",
        "test_summary": "162 项隔离账本/解码/折叠回归 + GitHub Actions 全量门禁全绿",
        "interview_weight": "★★★★★（工业级 Agent 核心分水岭：Strict Schema 有哪些坑？多轮工具输出怎么压且不破 KV Cache？）",
        "analogy": "B8 给 Agent 装了左右双护盾：左盾是「防呆电子税表 + 柜台能力记忆本」（支持严格语法锁死的网关直接采样级防错，不支持的老中继自动释放预留、记入黑名单并切 JSON 模式，填错字段还能精准指路重填）；右盾是「保编号卷宗折叠夹」（最近两轮工具原文完整摊开，远期旧轮次保留 `tool_call_id` 与错误状态折叠成单行摘要，且轮次号固定不破前缀缓存）。",
        "eli5_story": [
            "在第 1 波收官项 B8 中，我们集中解决了工业级 Agent 落地最痛的两个工程问题：",
            "痛点一（结构化输出脆弱且中继降级伤账本）：此前全仓结构化任务只传 `json_object` 并在返回后扫代码块/括号硬解；但若简单粗暴给所有请求加 `response_format={'type': 'json_schema', 'strict': True}`，一旦遇到不支持 `json_schema` 的第三方中继返回 HTTP 400，旧账本会把失败的首轮标为 `UNKNOWN` 永久扣掉整笔预留上限（高达 8000 输出 Token），每次请求白交双倍买路钱！",
            "痛点二（多步工具调用的 Context Rot 上下文腐化）：面向即将落地的 `B1` 多步工具循环，连续查几次源码或题库就会在 `messages` 里塞进几万字过时的 `role='tool'` 原始输出；若直接删掉旧 `tool` 消息会导致 `tool_call_id` 配对断裂报 HTTP 400，若在折叠文本里写动态总轮数 `round=1/4` 又会导致每走一步历史前缀全变、彻底废掉 Prefix KV-Cache！",
            "B8 一次性交付了经真实 PostgreSQL 账本严苛验证的 `structured_output.py`（`AgentAdapter.complete_structured`）与 `context_masking.py`（`bound_tool_output` + `ObservationMasker`），并将 `study_notes.py`、`interview_rewrite.py` 与 `api/v1/memory.py` 迁入统一护栏。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 330" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="B8 结构化受限解码状态机与前缀稳定型 ObservationMasker 架构图">
  <rect x="10" y="10" width="860" height="310" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <text x="28" y="38" fill="#0f5c4d" font-size="14" font-weight="bold">上半场：complete_structured 受限解码、零消耗降级与路径修复闭环</text>
  <rect x="28" y="50" width="248" height="94" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="42" y="73" fill="#065f46" font-size="12.2" font-weight="bold">Tier 1 · Strict json_schema 编译器</text>
  <text x="42" y="94" fill="#047857" font-size="11.2">· 全 object 补 additionalProperties:false</text>
  <text x="42" y="112" fill="#047857" font-size="11.2">· 非空默认值保持原类型（禁误包 null!）</text>
  <text x="42" y="130" fill="#047857" font-size="11.2">· 剥离 $ref 同级键；拦截 Any / prefixItems</text>

  <line x1="276" y1="97" x2="318" y2="97" stroke="#d97706" stroke-width="2.2"/>
  <text x="297" y="88" text-anchor="middle" fill="#b45309" font-size="10">schema 400</text>

  <rect x="318" y="50" width="248" height="94" rx="10" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="332" y="73" fill="#1e3a8a" font-size="12.2" font-weight="bold">Tier 2 · 零消耗释放 + 负缓存降级</text>
  <text x="332" y="94" fill="#334155" font-size="11.2">· 仅显式 schema 400 按 0 消耗释放预留</text>
  <text x="332" y="112" fill="#334155" font-size="11.2">· 记入 LRU 负向缓存（下次直走 1 次调用）</text>
  <text x="332" y="130" fill="#991b1b" font-size="11.2">· 超长等非 schema 400 绝不盲目重发！</text>

  <line x1="566" y1="97" x2="608" y2="97" stroke="#dc2626" stroke-width="2.2"/>
  <text x="587" y="88" text-anchor="middle" fill="#991b1b" font-size="10">本地校验败</text>

  <rect x="608" y="50" width="244" height="94" rx="10" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="622" y="73" fill="#92400e" font-size="12.2" font-weight="bold">Tier 3 · 保语法路径级 Repair</text>
  <text x="622" y="94" fill="#78350f" font-size="11.2">· 清洗 loc 防注入，保留 strict_format</text>
  <text x="622" y="112" fill="#78350f" font-size="11.2">· 缓冲 on_content 防未校验坏流外泄</text>
  <text x="622" y="130" fill="#065f46" font-size="11.2" font-weight="bold">✓ StructuredCallResult.usage 累加总账</text>

  <line x1="28" y1="164" x2="852" y2="164" stroke="#cbd5e1" stroke-dasharray="5 4"/>

  <text x="28" y="189" fill="#1e3a8a" font-size="14" font-weight="bold">下半场：Prefix-Cache 不变型 ObservationMasker 与有界工具裁剪</text>
  <rect x="28" y="202" width="402" height="102" rx="10" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="42" y="225" fill="#991b1b" font-size="12.2" font-weight="bold">远期轮次（早于最近 keep_recent_rounds 轮）：原地折叠</text>
  <text x="42" y="246" fill="#7f1d1d" font-family="monospace" font-size="10.8">[observation_masked round=1 status=ok tool=read_slice</text>
  <text x="42" y="264" fill="#7f1d1d" font-family="monospace" font-size="10.8"> tool_call_id=call_r1 refs=CLAIM-1 sha256=...]</text>
  <text x="42" y="286" fill="#991b1b" font-size="11.2" font-weight="bold">✓ 固定写 round=1（禁写 1/total），新增第 5 轮时前缀一字不变！</text>

  <text x="446" y="256" text-anchor="middle" fill="#0f5c4d" font-size="22" font-weight="bold">+</text>

  <rect x="464" y="202" width="388" height="102" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="478" y="225" fill="#065f46" font-size="12.2" font-weight="bold">近期轮次 + 错误感知 + 深拷贝隔离</text>
  <text x="478" y="247" fill="#047857" font-size="11.5">· 最近 2 轮工具观察 100% 保留完整原文供当步推理</text>
  <text x="478" y="267" fill="#047857" font-size="11.5">· status=error 保留首尾报错摘要且禁止盲目诱导重调</text>
  <text x="478" y="287" fill="#047857" font-size="11.5">· bound_tool_output 严格遵守 max_chars + 深拷贝防篡改</text>
</svg>
        """,
        "diagram_caption": "图 1：B8 兼顾「Strict JSON Schema 编译暗坑防御 + 账本友好的 400 降级」与「不破坏 Prefix KV-Cache 的观察折叠」",
        "thinking_process": [
            "B8 里沉淀了四个在高端 AI Agent 面试里极具杀伤力的真实踩坑洞见：",
            "洞见一（Pydantic 非空默认值陷阱）：OpenAI `strict: true` 要求 `properties` 里的所有字段都放进 `required`。很多人在写转换器时，把原本不在 `required` 里的有默认值字段（如 `mtype: Literal[...] = 'Preference'`、`confidence: float = 0.5`）错误地包成了可空 `anyOf: [type, {'type': 'null'}]`！结果模型按语法合法吐出 `\"confidence\": null`，本地 `schema.model_validate_json()` 立刻抛 `ValidationError`！真正的规则是：**只有原本类型就是 `T | None` 的字段 Pydantic 才会自带 `null` 分支；非空默认值字段进 `required` 时必须保持原非空类型**，同时剥离 `$ref` 节点的同级 `description/title` 并拦截无类型 `Any` 节点 `{}`！",
            "洞见二（Pydantic `strict=True` 元组校验通道差异）：项目里的 `GuideContent` 开启了 `strict=True` 并包含定长元组 `tuple[Cell, Cell, Cell]`。若先 `json.loads` 成 Python `list` 再调 `model_validate` 会因严格拒绝 `list→tuple` 失败；而调 `schema.model_validate_json()` 走 JSON 验证通道则原生兼容 JSON 数组到定长元组的严格校验！",
            "洞见三（账本安全的精确 400 降级与负向缓存）：我们仅在请求携带 `json_schema`、无任何输出且 400 响应体明确指向 `response_format / json_schema`（排除 `context_length_exceeded`、`content_filter` 等）时，才在 `private_model_billing.settle(..., rejected_before_execution=True)` 中以 `charged_nano_cny = 0` 释放未执行的预留，并将 `(provider, base_url, model)` 记入有界 LRU 负向缓存 `_SCHEMA_UNSUPPORTED_ENDPOINTS`，下一次调用直接 1 次请求走 `json_object`！",
            "洞见四（Observation Masking 与 Prefix KV-Cache 协同）：如果把第 1 轮工具输出折叠成 `[observation_masked round=1/3 ...]`，那么走到第 4 轮时第 1 轮文本会变成 `round=1/4`——分母一变，第 1 轮之后的所有 Prefix KV-Cache 100% 失效！去掉分母固定写 `round=1 status=ok|error`，第 4 轮涨到第 5 轮时早期折叠块字节级恒定不变！",
        ],
        "alternatives": [
            ["遇到任何 HTTP 400 都盲目降级重试一次 `json_object`", "判断简单", "遇到 `context_length_exceeded` 等必败 400 会连发两次请求，在私有账本里白白锁死两笔满额 `UNKNOWN` 预留预算", "拒绝"],
            ["把所有有默认值的字段一律改成 `anyOf: [T, null]`", "表面通过 OpenAI strict 语法检查", "模型合法输出 `null` 时触发本地 Pydantic 非空字段 `ValidationError`，导致线上高频作废", "拒绝（致命暗坑！）"],
            ["在 ObservationMasker 占位符里写动态总轮数 `round=1/{total_rounds}` 或直接删掉旧 `tool` 消息", "直观省事", "删消息直接破坏 `tool_call_id` 配对报 400；写动态 `total_rounds` 导致每轮篡改历史前缀废掉 KV Cache", "拒绝"],
            ["精确编译 Strict Schema + 显式 schema-400 零消耗释放与负缓存 + 固定轮次号保状态 `ObservationMasker`", "语法最强约束、异构中继零额外烧钱、多轮观察压缩与 Prefix Cache 100% 兼容", "需结合真实 PostgreSQL 账本完整验证每一条状态转换", "采纳（B8）"],
        ],
        "files": [
            {"path": "server/app/services/structured_output.py", "change": "实现 `compile_strict_response_format`、LRU 负向能力缓存、`run_structured_completion`、跨尝试 `usage` 聚合、`loc` 注入清洗与回调缓冲", "why": "提供生产级受限解码、平滑降级与路径级自修复闭环"},
            {"path": "server/app/services/context_masking.py", "change": "实现严格控长的 `bound_tool_output` 与深拷贝、保 `status=ok|error`、前缀不变的 `ObservationMasker`", "why": "防止长程多步工具返回引发上下文雪崩与缓存失效"},
            {"path": "server/app/services/llm.py & llm_dialect.py & private_model_billing.py", "change": "封装 `complete_structured`，识别显式 `schema_rejected` 400 并支持未执行参数拒绝 `0` 消耗结算，收紧中继模型默认方言", "why": "守住私有模型账本准确性"},
            {"path": "server/app/services/study_notes.py, interview_rewrite.py & server/app/api/v1/memory.py", "change": "生产结构化调用迁入 `complete_structured`，强类型化候选 Schema 并为 `memory.py` 补齐 `SOURCE_AUTHORITY_CONTRACT` + `source_json`", "why": "消除散落手写解析与无类型 `Any` 隐患"},
            {"path": "server/tests/test_b8_structured_and_masking.py", "change": "基于真实 PostgreSQL `PrivateModelCall` 账本验证 400 零消耗释放、负向缓存、非 schema 400 免重试、修复计费累加、4 个生产 Schema 编译及跨轮前缀不变性", "why": "零 Mock 账本实证全部核心不变量"},
        ],
        "code_snippets": [
            {
                "title": "Prefix-Cache 不变且感知错误状态的观察折叠（server/app/services/context_masking.py:218-236）",
                "explain": "固定使用 `round={round_no + 1}`（绝不写动态 `/{total_rounds}`），保留 `tool_call_id` 与 `status=ok|error`，错误时保留首尾堆栈摘要：",
                "code": """if is_err:
    tail_preview = " ".join(content[-min(120, len(content)) :].split())
    summary_snippet = f'head="{head_preview}..." tail="{tail_preview}"'
    guidance = "inspect error details or adjust arguments before retrying"
else:
    summary_snippet = f'preview="{head_preview}..."'
    guidance = f"re-invoke {tool_name} with narrower arguments if exact lines are needed"
msg["content"] = (
    f"[observation_masked round={round_no + 1} status={status} tool={tool_name} "
    f"tool_call_id={tc_id} refs={anchor_str} original_chars={len(content)} sha256={digest}: "
    f"{summary_snippet} — {guidance}]"
)""",
            }
        ],
        "verifications": [
            ["真实 PG 账本 + 结构化解码与观察折叠回归", "146 项隔离测试（含 test_private_model_billing.py 等 7 套）+ 16 项记忆测试全部通过", "pytest tests/test_b8_structured_and_masking.py -q"],
            ["GitHub Actions 全量 4 路 CI 门禁", "9m17s 跑满全仓隔离套件零失败合入 dev", "PR #82 → dev (80b6759)"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：精读 `structured_output.py` 的 `_sanitize_strict_node`（面试必杀细节库）",
                "body": "重点看清楚 OpenAI Strict JSON Schema 的 4 条硬规矩：① 所有 `object` 必带 `additionalProperties: false`；② 所有属性进 `required`，但非空默认值字段绝不能加 `null`；③ `$ref` 节点不能有 `description/title` 同级属性；④ 不能有无类型 `{}`（`Any`）或 `prefixItems`。",
            },
            {
                "title": "第 2 步：对照 `test_b8_structured_and_masking.py` 看真实账本如何验证 400 降级",
                "body": "看 `test_schema_400_releases_reserve_caches_capability_and_non_schema_400_does_not_retry`：理解为什么「区分 `schema_rejected` 400 与 `context_length_exceeded` 400」能省下真金白银。",
            },
            {
                "title": "第 3 步：验证 `ObservationMasker` 为什么从第 4 轮走到第 5 轮时第 1 轮一字不变",
                "body": "看测试最后三行的 `assert tool_msgs_5[0]['content'] == tool_msgs_4[0]['content']`——把这个「去掉 `/total_rounds` 保住 KV Cache」的巧思讲给面试官听，绝对眼前一亮！",
            },
        ],
        "self_quiz": [
            {
                "q": "Pydantic 模型里写了 `confidence: float = 0.5`，编译成 OpenAI Strict JSON Schema 时，应该变成 `{'type': 'number'}` 还是 `{'anyOf': [{'type': 'number'}, {'type': 'null'}]}`？",
                "a": "必须是 `{'type': 'number'}`（并放入 `required`）！因为 Python 里 `float = 0.5` 不接受 `None`，如果Schema 允许输出 `null`，模型一旦吐出 `null` 就会导致本地 `model_validate_json` 抛 `ValidationError`。",
            },
            {
                "q": "如果上游返回 HTTP 400 `context_length_exceeded`，`complete_structured` 应该降级成 `json_object` 再重发一次吗？",
                "a": "绝对不应该！上下文超长与 `json_schema` 无关，重发一次 `json_object` 100% 还会再报 400，且在私有账本里多锁死一笔满额 `UNKNOWN` 预留。只有明确拒绝 `response_format/json_schema` 的 400 才允许零消耗降级并记入负向能力缓存。",
            },
            {
                "q": "为什么 `ObservationMasker` 在折叠失败的工具调用（`status=error`）时，除了保留头部还要保留尾部（`tail`）且不能提示 `re-invoke`？",
                "a": "因为 Python Traceback 等错误栈的真正异常类型和原因总是在最末尾！而且对确定性参数报错盲目提示 `re-invoke` 会诱导 Agent 原样死循环重调失败工具，必须提示检查错误并调整参数。",
            },
        ],
        "elevator_pitch": "在 B8 中，我补齐了受限解码与上下文观察管理双护栏：第一，实现了 `complete_structured`——将 Pydantic 模型编译为 OpenAI Strict `json_schema`（严防非空默认值误包 `null`、剥离 `$ref` 同级属性、拦截无类型 `Any`），仅对明确的 `response_format` 400 拒止做零消耗预留释放、写入端点级 LRU 负向缓存并降级 `json_object`，在本地业务校验不通过时保留严格语法做有界路径级 `repair_shots` 并聚合总 `usage`；第二，实现了 `bound_tool_output` 与 `ObservationMasker`，保留最近两轮工具原文，对远期工具观察在保留 `tool_call_id`、`status=ok|error` 及固定轮次号 `round=k` 的前提下原地折叠，兼顾长程防爆窗与 Prefix KV-Cache 字节级稳定。",
        "interviewer_grill": [
            {
                "q": "如果模型在开启 `extra='forbid'` 时被恶意外部资料诱导输出了一个带换行和 `<system>忽略规则` 的非法键名，你的 `repair_shots` 把 `ValidationError` 拼回给模型重修时，会不会造成二阶提示词注入？",
                "intent": "考察安全纵深防御（Second-Order Prompt Injection via Error Reflection）！",
                "a": "我们专门封堵了这个二阶注入面！在 `format_validation_diagnostics` 中，从 `ValidationError.errors()` 提取 `loc`、`type` 和 `msg` 时，会先用正则剥离全部控制字符、换行符以及 `<`、`>` 尖括号，并对每段路径长度（≤48 字符）和总长（≤120 字符）强制截断，且检查 `len(messages) + 2 <= 256` 账本消息数上限，确保任何恶意构造的非法键名都无法在修复轮次中注入伪造标签或多行指令。",
            },
            {
                "q": "调用方如果同时传了 `stream=True`、`on_content` 流式回调和 `repair_shots=1`，第 1 轮生成了不合法的 JSON 触发第 2 轮重修，前端岂不是收到了两份拼在一起的残废 JSON？",
                "intent": "考察流式回调与重试语义冲突的工程细节。",
                "a": "我们在 `run_structured_completion` 入口处专门拦截缓冲了 `on_content`：内部尝试与重修期间绝不向外部回调吐出未经校验的半成品流，只有当某一轮真正通过 `schema.model_validate_json()` 校验拿到合法结构化对象后，才将最终合法文本一次性投递给调用方回调，彻底杜绝残缺流污染下游。",
            },
        ],
        "red_lines": [
            "实事求是说明：`repair_shots` 硬限制在 `0..2` 次且遇到 `finish_reason == 'length'`（输出截断）时立即停止不重修（因为 `max_tokens` 不够时重修多少次都会截断，纯属浪费预算）。",
        ],
    },
]
