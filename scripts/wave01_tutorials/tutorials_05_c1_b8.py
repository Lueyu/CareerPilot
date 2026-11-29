"""Wave 1 Illustrated HTML Tutorial Specs — Part 5: C1 & B8."""
from __future__ import annotations

SPECS_C1_B8 = [
    {
        "id": "C1",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P1",
        "title": "C1：模型感知零外网 `TokenCounter` 与两阶段计费安全上限",
        "subtitle": "正式淘汰「1 个汉字按 3 个 UTF-8 字节乱算 Token」的粗糙估算：兼顾本地离线零网络阻塞、精确 BPE 分词与预冻结安全裕度。",
        "domain": "Token 经济学 / 上下文窗口预算 / 离线确定性分词与计费护栏",
        "pr_info": "PR #81 → dev (333d9f7)",
        "test_summary": "145 项分词精度、冷缓存零外网熔断与账本预冻结测试全部通过",
        "interview_weight": "★★★★☆（工程细节试金石：tiktoken 冷启动外网大坑你踩过吗？不同厂商词表不一致怎么预冻结？）",
        "analogy": "以前算上下文预算就像机场行李称重时不用秤，而是拿尺子量箱子体积（把装满泡沫的箱子判超重扔掉，却把装铅块的箱子放上飞机超载）；更要命的是如果换个联网电子秤，没网时秤还会卡死整个值机柜台。C1 换上了「本地离线双模精密秤 + 非标航司 8%~15% 安全冗余垫」。",
        "eli5_story": [
            "在 C1 之前，系统继承了早期的字符/UTF-8 字节数粗估逻辑（曾记录于 `ADR-0004`）：一个中文字符在 UTF-8 下占 3 个字节，但在现代大模型词表（如 OpenAI `o200k_base` 或 DeepSeek/Qwen 大词表）里往往只占 0.6~1.2 个 Token；反过来一段密集的代码符号或 JSON 转义符，1 个字节就可能是一个独立 Token！",
            "这种高达 2~3 倍的偏差直接引发两个严重后果：① 上下文窗口明明还有一大半空位，助教对话却过早把关键历史消息裁掉了；② 私有模型「先冻结预估上限、调用后多退少补」的账本里，遇到高密度代码/公式输入时预冻结额度不够，触发事后透支风险。",
            "而直接引入开源库 `tiktoken` 又藏着一个连很多资深工程师都踩过的线上故障大坑：`tiktoken` 安装包里默认不打包词表文件，第一次调用 `tiktoken.get_encoding('o200k_base')` 时，它会在后台偷偷发起同步无超时的 `requests.get('https://openaipublic.blob.core.windows.net/...')` 去外网下载！在内网隔离、无外网容器或海外节点抖动时，这一行代码会直接把整个 Python `asyncio` 事件循环卡死几分钟，并且绕过了我们的 `ModelOutboundPolicy` 安全出口管控！",
            "C1 打造了工业级 `TokenCounter`：在本地词表缓存命中且确属 OpenAI 模型族时给出 `exact=True` 精确计数；在冷缓存或 DeepSeek/Qwen/自定义中继模型下，0 毫秒零外网切换至经中英代码混合语料校准的亚词估算器，并自动在 `billing_ceiling` 上叠加诚实的安全裕度系数。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 300" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C1 零外网模型感知 TokenCounter 与计费上限决策树">
  <rect x="10" y="10" width="860" height="280" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="26" y="88" width="180" height="114" rx="12" fill="#1e3a5f"/>
  <text x="116" y="118" text-anchor="middle" fill="#ffffff" font-size="13.5" font-weight="bold">输入 messages + tools</text>
  <text x="116" y="142" text-anchor="middle" fill="#bfdbfe" font-size="11.5">统一归一化 ToolCallItem</text>
  <text x="116" y="162" text-anchor="middle" fill="#bfdbfe" font-size="11.5">计入每轮角色帧开销 (+3~4)</text>
  <text x="116" y="182" text-anchor="middle" fill="#fde68a" font-size="11">拒绝非可迭代脏输入 (Fail-Closed)</text>

  <line x1="206" y1="145" x2="252" y2="92" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="206" y1="145" x2="252" y2="205" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="252" y="36" width="335" height="106" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="270" y="62" fill="#065f46" font-size="13" font-weight="bold">分支 A：OpenAI 原生模型族 + 本地 SHA-1 缓存就绪</text>
  <text x="270" y="86" fill="#047857" font-size="12">· _has_local_tiktoken_cache() 先验核对磁盘文件</text>
  <text x="270" y="106" fill="#047857" font-size="12">· GPT-4o / o1 / o3 → o200k_base；GPT-4 → cl100k_base</text>
  <text x="270" y="126" fill="#065f46" font-size="12" font-weight="bold">➜ exact = True（0 网络 IO，误差 ≈ 0）</text>

  <rect x="252" y="158" width="335" height="110" rx="12" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="270" y="184" fill="#1e3a8a" font-size="13" font-weight="bold">分支 B：DeepSeek/Qwen/中继网关 或 离线无缓存</text>
  <text x="270" y="208" fill="#334155" font-size="12">· 严禁运行期偷偷调 requests.get 下载词表！</text>
  <text x="270" y="228" fill="#334155" font-size="12">· 区分 CJK 汉字 / ASCII 标识符 / 代码符号分段计量</text>
  <text x="270" y="248" fill="#1e3a8a" font-size="12" font-weight="bold">➜ exact = False（诚实标记近似态，0ms 极速返回）</text>

  <line x1="587" y1="92" x2="630" y2="145" stroke="#0f5c4d" stroke-width="2.2"/>
  <line x1="587" y1="205" x2="630" y2="155" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="630" y="54" width="222" height="192" rx="12" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="741" y="82" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">两阶段分离职责输出</text>
  <rect x="646" y="98" width="190" height="58" rx="8" fill="#ffffff" stroke="#fde68a"/>
  <text x="656" y="119" fill="#78350f" font-size="11.5" font-weight="bold">1. count_messages() 上下文裁剪</text>
  <text x="656" y="139" fill="#78350f" font-size="11">用无偏估计值，充分利用窗口容量</text>
  <rect x="646" y="168" width="190" height="62" rx="8" fill="#ffffff" stroke="#fde68a"/>
  <text x="656" y="189" fill="#991b1b" font-size="11.5" font-weight="bold">2. billing_ceiling() 预冻结账本</text>
  <text x="656" y="209" fill="#78350f" font-size="11">exact=False 时自动 ×1.08~1.15</text>
  <text x="656" y="223" fill="#78350f" font-size="10.5">安全垫，确保冻结额 ≥ 真实账单</text>
</svg>
        """,
        "diagram_caption": "图 1：C1 零外网 `TokenCounter` 双轨分词与「裁剪用无偏值、预冻结加安全垫」的职责分离设计",
        "thinking_process": [
            "独立审查 R1 在审视 C1 时一针见血地挑出了三个极具实战价值的盲区，我们在 R2 逐一做到了极致：",
            "第一，冷缓存静默联网陷阱：我们研究了 `tiktoken_ext/openai_public.py` 源码，发现它把词表下载 URL 做 SHA-1 哈希（例如 `cl100k_base` 固定对应文件名 `9b5ad71b2ce5302211f9c61530b329a4922fc6a4`、`o200k_base` 对应 `fb374d419588a4632f3f557e76b4b70aebbca790`）存在 `TIKTOKEN_CACHE_DIR` 下。于是我们写了 `_has_local_tiktoken_cache()` 先用纯本地 `Path.is_file()` 检查该哈希文件是否存在——文件不在磁盘上就坚决不调 `tiktoken.get_encoding()`，并在单测里直接把 `socket.getaddrinfo` 焊死成抛异常来证明 100% 零网络调用！",
            "第二，第三方兼容网关的「伪精确」陷阱：很多用户配 `provider='openai'` 调 OneAPI / OpenRouter 中继，底下挂的其实是 `deepseek-chat` 或 `qwen-max`！如果看到 `provider=='openai'` 就盲目宣称 `o200k_base` 是 `exact=True` 不加计费安全裕度，因为 DeepSeek/Qwen 的分词器与 OpenAI 不同，极易少冻 5%~8% 的 Token！因此 `_is_exact_openai_family(model)` 严格核验真实模型名前缀，非原生 OpenAI 模型一律诚实标 `exact=False` 并走安全裕度上限。",
            "第三，`ToolCallItem` 序列化对齐：多轮 Agent 消息里包含冻结数据类 `ToolCallItem` 或 `tools` 函数 Schema 定义，必须先经 `.to_wire()` 归一化再统计结构开销，否则 `json.dumps` 会直接抛 `TypeError`。",
        ],
        "alternatives": [
            ["直接无保护调用 `tiktoken.encoding_for_model()`", "代码最少", "无网/内网环境首次请求直接同步阻塞挂死事件循环，且把第三方中继模型误当精确值导致预冻结不足", "拒绝"],
            ["在后端捆绑安装每个开源模型家族的 HuggingFace `transformers` AutoTokenizer", "各家都能精确算", "镜像体积暴涨数 GB，且无法覆盖闭源或动态新增模型名", "拒绝"],
            ["本地缓存受控 `tiktoken` + 分词器族映射 + 校准亚词兜底 + `billing_ceiling` 安全裕度", "轻量（毫秒级）、100% 离线安全、兼顾窗口利用率与账本零透支", "需维护清晰的模型族识别与双路径单测", "采纳（C1，取代 ADR-0004）"],
        ],
        "files": [
            {"path": "server/app/services/token_counter.py", "change": "实现零外网 `TokenCounter`、`TokenEstimate`、`messages_input_ceiling` 与 `ToolCallItem` 归一化计数", "why": "提供统一、离线安全、区分精确态与近似态的 Token 计量基础设施"},
            {"path": "server/app/services/private_model_billing.py & public_model.py", "change": "接入 `messages_input_ceiling` 替代旧字节估算，确保两阶段冻结上限诚实可靠", "why": "堵住高密度代码/符号输入的预冻结缺口"},
            {"path": "server/app/services/study_chat.py & project_autopilot_engine.py", "change": "上下文窗口裁剪 `fit_messages` 与项目深挖预算统一改用 `TokenCounter`", "why": "释放中文场景被字节估算浪费的大量有效窗口"},
            {"path": "docs/adr/0004-utf8-byte-token-budget.md & docs/adr/README.md", "change": "将早期过渡方案 ADR-0004 正式标记为 `SUPERSEDED by C1`", "why": "保持架构决策历史闭环"},
            {"path": "server/tests/test_c1_token_counter.py & .github/workflows/ci.yml", "change": "新增冷缓存断网熔断桩测试、中英代码精度对比与 CI 安装阶段词表缓存预热", "why": "锁死离线安全与分词精度不变量"},
        ],
        "code_snippets": [
            {
                "title": "冷缓存零外网守卫（彻底封杀 tiktoken 隐式同步 HTTP 下载）",
                "explain": "先验检查本地 SHA-1 词表文件是否存在，绝不允许运行期偷偷发同步网络请求阻塞 FastAPI 事件循环：",
                "code": """_TIKTOKEN_CACHE_SHA1: Final[dict[str, str]] = {
    "cl100k_base": "9b5ad71b2ce5302211f9c61530b329a4922fc6a4",
    "o200k_base": "fb374d419588a4632f3f557e76b4b70aebbca790",
}

def _has_local_tiktoken_cache(encoding_name: str) -> bool:
    expected_sha1 = _TIKTOKEN_CACHE_SHA1.get(encoding_name)
    if not expected_sha1:
        return False
    for cache_dir in _candidate_tiktoken_cache_dirs():
        target = cache_dir / expected_sha1
        if target.is_file() and target.stat().st_size > 0:
            return True
    return False""",
            }
        ],
        "verifications": [
            ["冷缓存断网强熔断单测", "Monkeypatch 禁用 socket.getaddrinfo 后冷缓存分词 0ms 成功降级无任何网络企图", "pytest tests/test_c1_token_counter.py"],
            ["计费账本与助教回归套件", "145 项关联测试一次全绿，CI 契约门禁 11/11 通过", "logs/c1-r2-verify.log"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：记住 `tiktoken` 冷启动联网这个面试王牌踩坑故事",
                "body": "面试官问「你们怎么算 Token 的？」90% 的候选人只会答一句「调 `tiktoken`」。你只要补上一句：「`tiktoken` wheel 包不带 `.tiktoken` 词表，冷启动会偷偷用同步 `requests.get` 连 Azure Blob 下载，在内网容器里会卡死 `asyncio` 事件循环，所以我们加了本地 SHA-1 缓存探测守卫与构建期预热」——面试官立刻知道你是真上过生产的人！",
            },
            {
                "title": "第 2 步：区分「窗口裁剪估计值」和「计费冻结天花板」为什么不能用同一个数字",
                "body": "打开 `server/app/services/token_counter.py` 看 `TokenEstimate.tokens` 与 `TokenEstimate.billing_ceiling` 的区别：裁剪追求逼近真实值不浪费窗口，冻结追求宁多冻一点事后退回、绝不穿仓。",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么一段 300 汉字的中文简历，按 UTF-8 字节数算会严重高估 Token 数，而一段 300 字节的正则表达式代码却可能低估？",
                "a": "UTF-8 下每个汉字占 3 字节，而 `o200k_base` / DeepSeek 词表把常用汉字和词组编码为 ~0.7~1.1 个 Token；反过来正则里的 `{[(+*?)]}` 每个单字节符号往往独立切成一个 Token，按 `bytes / 3` 就会低估近 3 倍！",
            },
            {
                "q": "当用户配置 `provider='openai'` 但 `model='deepseek-reasoner'`（通过兼容网关转发）时，`TokenCounter` 应该返回 `exact=True` 还是 `exact=False`？",
                "a": "必须返回 `exact=False`！因为实际计费端用的是 DeepSeek 的分词器而非 OpenAI 的 `o200k_base`，标记 `exact=False` 才能触发 `billing_ceiling` 乘上跨分词器安全系数，保护预冻结账本不穿仓。",
            },
        ],
        "elevator_pitch": "在 C1 中，我用模型感知的 `TokenCounter` 取代了早期粗糙的 UTF-8 字节预算（正式将 ADR-0004 演进为 SUPERSEDED）。实现时我重点解决了两个生产隐患：一是拦截了 `tiktoken` 冷缓存时同步无超时外网下载词表阻塞 `asyncio` 事件循环的暗坑，通过本地 SHA-1 缓存文件先验检查实现 0 网络开销安全降级；二是把『窗口裁剪无偏估计』与『账本预冻结安全天花板 `billing_ceiling`』解耦，对非原生词表或中继网关模型诚实标记 `exact=False` 并叠加安全裕度，兼顾了中文上下文利用率与两阶段计费零穿仓。",
        "interviewer_grill": [
            {
                "q": "如果一次请求里还挂了 15 个复杂的 Function Calling `tools` JSON Schema 定义，这部分隐藏输入 Token 你们算进去了吗？",
                "intent": "考察 Agent 系统中经常被漏算的 Tool Schema 隐形 Token 刺客。",
                "a": "完全算进去了！很多团队只统计 `messages` 忘了统计 `tools` 列表，实际上 15 个带详细参数描述的工具定义动辄消耗 2,000~4,000 输入 Token。我们的 `TokenCounter.count_messages(messages, tools=tools)` 会同时把工具定义的名称、描述、嵌套参数 Schema 以及多轮消息中的 `ToolCallItem` 调用记录一并纳入计量与预冻结上限。",
            },
            {
                "q": "既然本地估算对第三方模型总有几个百分点的误差，事后怎么校准？",
                "intent": "考察事前估算与事后真实回执的闭环。",
                "a": "靠『事前保守冻结 + 事后真实 Usage 精确结算』闭环！事前预检只负责卡住恶意超限请求并冻结带裕度的 `billing_ceiling`；调用返回后，`LLMCallResult.usage` 携带上游厂商账单级精确 `prompt_tokens` 与 `completion_tokens`，结算事务按真实消耗扣款并将多冻结的差额原路退回用户余额。",
            },
        ],
        "red_lines": [
            "不要声称 `TokenCounter` 对全世界所有闭源大模型都能做到 100% 零误差离线分词——坦诚说明「原生词表精确匹配 + 异构词表校准估算配安全垫 + 事后网关真实 `usage` 结算兜底」，这才是无懈可击的工业级回答。",
        ],
    },
    {
        "id": "B8",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P0",
        "title": "B8：结构化解码护栏（Strict `json_schema` + 降级自修复）与历史工具观察折叠（`ObservationMasker`）",
        "subtitle": "左手消灭「正则抠 JSON 祈祷模型别漏逗号」的脆弱解析，右手给长程 Agent 装上「近轮保真、远轮折叠」的上下文防爆器！",
        "domain": "Constrained Decoding（受限解码）/ Pydantic 自修复闭环 / Context Engineering（观察折叠）",
        "pr_info": "PR #82 → dev",
        "test_summary": "173 项结构化解码、400 降级、定向修复计费聚合与观察折叠测试全部通过",
        "interview_weight": "★★★★★（工业级 Agent 核心分水岭：结构化输出稳不稳？多步工具结果把上下文撑爆怎么压？）",
        "analogy": "B8 给 Agent 装了两件神装：前一件是「防呆电子税表 + 错项红框退回重填」（能用严格填空模板就锁死语法，老柜台不支持模板就自动换普通表格并在填错字段时精准指错重填）；后一件是「侦探办案卷宗折叠夹」（最近两步刚查到的现场高清照片原样摊在桌上，十步前查过的旧档案自动收进三行摘要袋并保留档案编号，桌面永远清爽不爆满）。",
        "eli5_story": [
            "到了第 1 波收官之战 B8，我们要彻底解决工业级 Agent 最常翻车的两大顽疾：",
            "顽疾一（裸文本抠 JSON 动不动报错）：学习笔记提炼、面试回答改写、记忆抽取等核心模块都需要模型返回严格符合 Pydantic 模型定义的复杂嵌套结构。过去不少地方靠在 Prompt 里喊口号「请只输出 JSON」，回来再用正则抠花括号——一旦模型多写一句寒暄、漏个字段或者上游兼容网关不支持 `response_format={'type': 'json_schema'}` 直接报 HTTP 400，整个请求就挂了！",
            "顽疾二（多步工具调用的上下文雪崩）：在多轮工具循环中，每次调工具搜一次题库或读一段代码动辄返回几千字 `role='tool'` 原始结果。连调 6 次工具后，前面早已消费完的旧工具原始大JSON还一直死占在 `messages` 里，每走下一步都要把这几万字重新发一遍，既烧光 Token 预算又冲淡模型对当前步骤的注意力！",
            "B8 一举交付两大核心武器：① `AgentAdapter.complete_structured()`：自动将 Pydantic 模型编译为满足 OpenAI Strict Mode 苛刻要求的 `json_schema`（递归注入 `additionalProperties: false` 与全量 `required`），遇到不支持严格 Schema 的第三方网关返回 HTTP 400 时自动无缝降级到 `json_object` 模式，校验失败时支持可控次数的「携带精确字段错误路径重修（Path-Targeted Repair）」并完整累加多次尝试的真实计费 Usage；② `ObservationMasker` 与 `bound_tool_output`：单次工具输出头尾智能限流 + 远期轮次 `role='tool'` 消息无损保留 `tool_call_id` 折叠为紧凑摘要占位符！",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 330" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="B8 结构化受限解码降级状态机与 ObservationMasker 折叠示意图">
  <rect x="10" y="10" width="860" height="310" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <text x="28" y="38" fill="#0f5c4d" font-size="14" font-weight="bold">上半场：complete_structured 三级降级与定向修复状态机</text>
  <rect x="28" y="50" width="245" height="92" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="44" y="74" fill="#065f46" font-size="12.5" font-weight="bold">Tier 1 · Strict json_schema</text>
  <text x="44" y="96" fill="#047857" font-size="11.5">递归编译 additionalProperties:false</text>
  <text x="44" y="114" fill="#047857" font-size="11.5">Token 采样级锁死语法（零格式错误）</text>
  <text x="44" y="131" fill="#065f46" font-size="11">不支持关键字时预检自动跳 Tier 2</text>

  <line x1="273" y1="96" x2="318" y2="96" stroke="#d97706" stroke-width="2.2"/>
  <text x="295" y="88" text-anchor="middle" fill="#b45309" font-size="10.5">HTTP 400</text>

  <rect x="318" y="50" width="245" height="92" rx="10" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="334" y="74" fill="#1e3a8a" font-size="12.5" font-weight="bold">Tier 2 · json_object 优雅降级</text>
  <text x="334" y="96" fill="#334155" font-size="11.5">兼容 DeepSeek / 老网关 JSON 模式</text>
  <text x="334" y="114" fill="#334155" font-size="11.5">extract_json_text 剥离代码块包裹</text>
  <text x="334" y="131" fill="#1e3a8a" font-size="11">schema.model_validate_json 严格校验</text>

  <line x1="563" y1="96" x2="608" y2="96" stroke="#dc2626" stroke-width="2.2"/>
  <text x="585" y="88" text-anchor="middle" fill="#991b1b" font-size="10.5">校验不合</text>

  <rect x="608" y="50" width="244" height="92" rx="10" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="624" y="74" fill="#92400e" font-size="12.5" font-weight="bold">Tier 3 · Path-Targeted Repair</text>
  <text x="624" y="96" fill="#78350f" font-size="11.5">追加错误输出 + 字段级 ValidationError</text>
  <text x="624" y="114" fill="#78350f" font-size="11.5">有界重试（repair_shots ≤ 2）</text>
  <text x="624" y="131" fill="#065f46" font-size="11" font-weight="bold">✓ 全程精确累加各轮 LLMUsage 账单</text>

  <line x1="28" y1="162" x2="852" y2="162" stroke="#cbd5e1" stroke-dasharray="5 4"/>

  <text x="28" y="188" fill="#1e3a8a" font-size="14" font-weight="bold">下半场：ObservationMasker 多步工具观察折叠（SWE-agent / JetBrains 工业范式）</text>
  <rect x="28" y="202" width="388" height="100" rx="10" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="44" y="226" fill="#991b1b" font-size="12.5" font-weight="bold">远期轮次（Turn 1 ~ N-k）：自动折叠减重</text>
  <text x="44" y="248" fill="#7f1d1d" font-family="monospace" font-size="11">role="tool", tool_call_id="call_01" (完整保留 ID!)</text>
  <text x="44" y="268" fill="#7f1d1d" font-size="11.5">正文替换为：[Observation masked · 8,420 bytes · status=ok</text>
  <text x="44" y="286" fill="#7f1d1d" font-size="11.5">preview: "检索到 5 道分布式锁高频真题…"]</text>

  <text x="438" y="256" text-anchor="middle" fill="#0f5c4d" font-size="22" font-weight="bold">+</text>

  <rect x="462" y="202" width="390" height="100" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="478" y="226" fill="#065f46" font-size="12.5" font-weight="bold">近期轮次（最近 keep_recent_turns 轮）：100% 原文保留</text>
  <text x="478" y="248" fill="#047857" font-size="11.5">· 当前推理紧邻的工具返回结果完整无损展示</text>
  <text x="478" y="268" fill="#047857" font-size="11.5">· 单次超大爆炸输出由 bound_tool_output 保头保尾截断</text>
  <text x="478" y="288" fill="#065f46" font-size="11.5" font-weight="bold">➜ 零额外摘要 LLM 调用开销，立省 60%~85% 上下文！</text>
</svg>
        """,
        "diagram_caption": "图 1：B8 上半场解决「模型输出结构确定性」，下半场解决「工具返回上下文膨胀」，共同构成 AgentLoop 前置双护栏",
        "thinking_process": [
            "在实现 `structured_output.py` 时，我们踩过并解决了一个极隐蔽的 Pydantic `strict=True` 坑（实战由 `test_study_interview_question.py` 抓获）：项目中的 `GuideContent` 使用了 `strict=True` 且包含定长元组类型 `list[tuple[Cell, Cell, Cell]]`。在 Python 里，如果你先 `data = json.loads(raw_text)` 把 JSON 解析成 Python `dict/list`，再调 `schema.model_validate(data)`，Pydantic 的 Python 严格模式会因为 JSON 数组变成了 `list` 而不是 Python `tuple` 直接报验证失败！而直接调用 `schema.model_validate_json(extract_json_text(raw_text))` 走 Rust `jiter` JSON 验证通道，则既保持严格类型检查，又原生支持 JSON Array 到定长 `tuple` 的精确映射！",
            "另一个关键工程细节是 OpenAI Strict JSON Schema 的苛刻限制与非空默认值陷阱（独立审查 R1/R2 重点加固）：OpenAI 要求开启 `strict: true` 时，每个 `object` 节点都必须带 `\"additionalProperties\": false` 且所有属性名进 `\"required\"`，同时 `$ref` 节点严禁携带 `description`/`title` 等同级字段、严禁无类型 `Any` 节点 `{}`。更隐蔽的是：Pydantic 里 `mtype: str = 'Preference'` 虽然不在原始 `required` 里，但它**不接受 `null`**——如果错误地把它包进 `anyOf: [str, null]`，模型一旦合法吐出 `null` 就会触发本地 `ValidationError`！因此我们的编译器严格保持非空默认值字段的原类型，仅保留真正 `T | None` 字段自带的 `null` 分支；并在上游中继返回明确的 `response_format` 400 拒止时按 0 实际消耗释放预冻结且写入 `(provider, base_url, model)` 负向能力缓存，避免后续请求重复踩 400！",
            "在实现 `ObservationMasker` 时，为什么我们优先采用确定性观察折叠（Observation Masking）而不是每次调一个小模型去做历史摘要（LLM Summarization）？这是参考了 JetBrains Research 与 SWE-agent 的最新实证结论：对旧 `tool` 输出做保留锚点与错误状态（`status=ok|error`）的确定性折叠，不仅**零额外模型延迟、零摘要幻觉**，而且完美保留 `tool_call_id` 配对合法性！更关键的是，占位符使用固定轮次号 `round=1` 而绝不写动态分母 `round=1/{total_rounds}`，保证第 4 轮涨到第 5 轮时，第 1 轮的历史折叠文本字节级一字不变，100% 守住多轮 Prefix KV-Cache！",
        ],
        "alternatives": [
            ["所有结构化输出只靠 Prompt 写 JSON 示例 + 正则提取", "不挑网关", "复杂嵌套 Schema 经常漏字段或类型错位，缺乏系统化的字段路径纠错与严格语法约束", "拒绝"],
            ["强制全量只用 OpenAI `json_schema` strict 模式，不写降级", "代码薄", "一旦用户切换到不支持 `json_schema` 的 DeepSeek / 本地 Ollama / 旧版兼容端，全站功能直接 HTTP 400 瘫痪", "拒绝"],
            ["多轮工具观察超长时直接整条删掉旧 `role='tool'` 消息", "省空间", "前一条 `assistant` 消息里的 `tool_calls` 失去配对的 `tool_call_id` 响应，直接触发大模型网关 HTTP 400 协议错误！", "拒绝（致命陷阱！）"],
            ["Strict `json_schema` 优先 + 400 自动降级 `json_object` + 路径级 `repair_shots` + 保 ID 的 `ObservationMasker`", "兼顾最强受限解码与最广模型兼容性，多轮折叠 100% 符合协议且零摘要幻觉", "需精细处理严格 Schema 递归编译、Pydantic JSON 模式校验与跨轮计费累加", "采纳（B8）"],
        ],
        "files": [
            {"path": "server/app/services/structured_output.py", "change": "实现 Strict JSON Schema 递归编译器、不兼容特性预检、代码块剥离、`model_validate_json` 校验与字段路径级修复提示词构造器", "why": "把脆弱的文本解析升级为多级防御的结构化解码引擎"},
            {"path": "server/app/services/context_masking.py", "change": "实现单次输出头尾限流器 `bound_tool_output` 与远期轮次观察折叠器 `ObservationMasker`（纯函数不改原列表、严保 `tool_call_id`）", "why": "防止多步工具返回撑爆上下文预算"},
            {"path": "server/app/services/llm.py", "change": "新增 `AgentAdapter.complete_structured()`，串联 HTTP 400 降级、有界 `repair_shots` 循环与全尝试 `LLMUsage` 累加", "why": "为全仓提供一行代码调用的强类型输出接口并守住计费真实性"},
            {"path": "server/app/services/study_notes.py, interview_rewrite.py & api/v1/memory.py", "change": "核心生产结构化调用点迁入 `complete_structured` 统一护栏", "why": "消除散落的手写 JSON 解析脆弱点"},
            {"path": "server/tests/test_b8_structured_and_masking.py", "change": "全方位覆盖严格 Schema 编译、400 自动降级、Pydantic 定向重修成功/耗尽、计费累加与多轮观察折叠", "why": "173 项关联用例验证零死角"},
        ],
        "code_snippets": [
            {
                "title": "保留 `tool_call_id` 协议完整性的确定性观察折叠（context_masking.py 核心）",
                "explain": "绝不能直接删掉旧 `role='tool'` 消息（会导致 `assistant.tool_calls` 配对断裂报 400），而是原地将数万字旧载荷折叠为带元信息的轻量占位符：",
                "code": """# 仅折叠早于最近 keep_recent_rounds 轮、且体积超过阈值的 role="tool" 观察消息
# 关键：固定写 round={round_no + 1}（绝不写 /{total_rounds}），确保后续轮次追加时前缀字节级不变！
msg["content"] = (
    f"[observation_masked round={round_no + 1} status={status} tool={tool_name} "
    f"tool_call_id={tc_id} refs={anchor_str} original_chars={len(content)} sha256={digest}: "
    f"{summary_snippet} — {guidance}]"
)""",
            }
        ],
        "verifications": [
            ["B8 结构化解码与观察折叠专项套件", "覆盖 Strict Schema、HTTP 400 降级、tuple 严格验证、修复重试与观察折叠全部通过", "pytest tests/test_b8_structured_and_masking.py"],
            ["全链路业务方回归（53 + 120 项）", "study_notes、study_interview_question、bank_interview_sets、计费与防注入测试 173/173 全绿", "logs/b8-verify.log + b8-verify2.log"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：搞懂「受限解码（Constrained Decoding）」底层为什么能 100% 保证合法 JSON",
                "body": "面试高频加分常识：`response_format={'type': 'json_schema', 'strict': True}` 不是只改了系统提示词，而是服务端推理引擎（如 vLLM / OpenAI）把 JSON Schema 编译成上下文无关文法状态机（CFG / FSM），在每一步采样 Logits 时直接把违反语法的 Token 概率置为 `-inf`！",
            },
            {
                "title": "第 2 步：阅读 `server/app/services/structured_output.py` 看懂「为什么还要降级与 Repair？」",
                "body": "因为两件事 CFG 管不了：① 很多开源/中继网关还没支持 `json_schema` 会报 HTTP 400；② 语法合法不等于业务语义合法（比如数值范围 `@field_validator` 不满足）——这时候 `repair_shots` 把精确的字段错误路径喂回给模型重修就派上大用场了！",
            },
            {
                "title": "第 3 步：吃透 `ObservationMasker` 相比「删消息」和「LLM 摘要」的双重优势",
                "body": "打开 `server/app/services/context_masking.py`：记住「不破协议（保 `tool_call_id`）、不增延迟（0 次额外 LLM 调用）、不丢近景（最近 K 轮 100% 原文）」。",
            },
        ],
        "self_quiz": [
            {
                "q": "在多轮工具调用历史里，为什么不能直接把 5 轮以前体积巨大的 `role='tool'` 消息从 `messages` 列表里 `pop` 删掉？",
                "a": "因为第 5 轮前的 `assistant` 消息里带有 `tool_calls=[{'id': 'call_xyz', ...}]`，大模型 API 强制校验每一个 `tool_call_id` 后面必须紧跟一条拥有相同 `tool_call_id` 的 `role='tool'` 消息；直接删掉会导致后续所有请求报 HTTP 400。",
            },
            {
                "q": "即使开启了 `strict: True` 的 `json_schema` 受限解码，什么情况下 `schema.model_validate_json()` 依然可能校验失败？",
                "a": "① 模型因输出超长触发 `finish_reason == 'length'` 导致 JSON 在半路被截断；② Schema 中包含无法表达在基础 JSON Schema 语法里的自定义业务校验器（如 `@model_validator` 跨字段约束、日期合法性或最小实质词数）。",
            },
            {
                "q": "当 `complete_structured` 触发了 1 次 HTTP 400 降级和 1 次 `repair_shots` 修复（共调了上游 2 次有效推理）时，计费指标应该怎么记？",
                "a": "每次底层 `adapter.complete()` 调用独立对自己的私有模型预冻结单据精确结算，同时外层 `StructuredCallResult.usage` 将所有真实消耗了上游算力的尝试 `LLMUsage` 累加返回，绝不隐瞒重试产生的真实 Token 成本。",
            },
        ],
        "elevator_pitch": "在 B8 中，我补齐了 Agent 运行时最关键的两道护栏：一是实现了三级防御的 `complete_structured` 结构化输出网关——优先将 Pydantic 模型递归编译为 OpenAI Strict `json_schema` 利用服务端受限解码锁死语法，遇到异构网关返回 HTTP 400 时自动无缝降级至 `json_object` 模式，并在业务校验失败时通过有界 `repair_shots` 将精确字段错误路径喂回自修复，同时严密累加跨轮真实 Token 消耗；二是实现了 `bound_tool_output` 与 `ObservationMasker`，对单次超大工具返回保头保尾截断，对远期历史轮次的 `role='tool'` 观察结果在保留 `tool_call_id` 协议完整性的前提下折叠为轻量摘要占位符，在零额外摘要延迟下防止长程工具链撑爆上下文。",
        "interviewer_grill": [
            {
                "q": "`ObservationMasker` 把第 2 轮查到的工具详细输出折叠成摘要占位符了，如果模型走到第 8 轮突然发现还需要看第 2 轮结果里的某一行具体数字怎么办？",
                "intent": "考察有损压缩与按需重取（Re-fetch / Paging）的闭环设计。",
                "a": "非常核心的设计点！我们在折叠占位符里专门保留了原始调用的元信息（工具名、参数摘要、字节/行数预览）并提示『如需完整细节可重新调用对应读取工具或指定行号切片』。这就像操作系统的虚拟内存换页（Page Out）：95% 的情况下历史工具原始大 JSON 再也不会被用到，折叠省下了海量上下文；5% 真正需要回看细节时，Agent 只需带精确过滤参数重调一次只读工具即可按需换入（Page In）。",
            },
            {
                "q": "如果把历史第 2 轮的 `tool` 消息内容在第 5 轮改成了折叠占位符，会不会导致第 2~4 轮已经建立的服务端 Prefix Cache 失效？",
                "intent": "顶级深度追问！考察 Observation Masking 与 KV Prefix Cache 的缓存失效权衡（Cache Invalidation Trade-off）！",
                "a": "这个问题太棒了！确实存在『每轮滑动折叠导致前缀变化、破坏 KV Cache』与『不折叠导致上下文膨胀』的经典权衡！工程上的最优解是**分批阶梯式折叠（Tiered / Batched Compaction）**而不是每走一步都微调前缀：在上下文占用未触及水位线（如预算的 65%）前保持历史 `tool` 原文不动以 100% 吃满 Prefix Cache；一旦触及高水位阈值，一次性将早期整批旧观察统一折叠，随后在接下来的多步里新的折叠前缀再次保持稳定命中缓存！",
            },
        ],
        "red_lines": [
            "注意参数诚实性：`repair_shots` 默认是受控有界（如 1~2 次），绝不是无限死循环重试（无限重试在模型能力不足时会造成严重的 Token 账单放大攻击）。",
        ],
    },
]
