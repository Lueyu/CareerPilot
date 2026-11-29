"""Wave 1 Illustrated HTML Tutorial Specs — Part 4: C7 & B7."""
from __future__ import annotations

SPECS_C7_B7 = [
    {
        "id": "C7",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P0",
        "title": "C7：无状态原生多轮 `messages` 网关底座与前缀缓存最优裁剪",
        "subtitle": "彻底铲除「把多轮历史压扁塞进单条 user 字符串」与「实例可变属性 `self.last_*` 并发串台」两大反模式，解锁一切工业级 Agent 能力。",
        "domain": "Agent Gateway 核心协议 / KV Prefix Cache 优化 / 并发无状态设计",
        "pr_info": "PR #79 → dev (e4dbe51)",
        "test_summary": "全仓 61 个文件平滑迁移，2,000+ 后端隔离测试与前端全构建一次跑通",
        "interview_weight": "★★★★★（Agent 底座核心必问：多轮上下文怎么传？Prompt Cache 怎么命中？并发安全怎么做？）",
        "analogy": "以前发多轮对话就像每次给客户寄信，都把前十封来回信件用胶水糊成一张五米长的大字报塞进一个信封（模型分不清哪句是谁说的，也没法复用印好的信头）；而且邮局柜员还把上一位客人的找零金额随手记在自己手心上（并发一来就串账）。C7 换成了标准编号卷宗夹 + 每单独立打印的防伪回执单 `LLMCallResult`。",
        "eli5_story": [
            "在第 1 波之前，CareerPilot 的模型调用层 `AgentAdapter` 存在三个阻塞后续 ReAct 工具循环演进的硬伤：",
            "硬伤一（协议降维压扁）：多轮助教对话 `study_chat` 把历史 `user/assistant` 消息用文本拼接成一大坨字符串塞进单条消息里发给大模型。这不仅丢失了底层模型微调对齐过的原生角色边界（Role Boundary）与 `tool_calls` 槽位，还破坏了云端厂商（DeepSeek / OpenAI / Anthropic）自动前缀 KV 缓存（Prefix Caching）的命中条件！",
            "硬伤二（有状态实例属性竞态）：旧版调用完成后把 `usage`、实际模型名、结束原因挂在 `adapter.last_usage`、`adapter.last_model_id` 等实例属性上；一旦同一个 `AgentAdapter` 在异步协程间并发发起两个请求，后完成的请求瞬间覆盖前一个请求的账单属性！",
            "硬伤三（多轮输出预算失控）：旧预算只粗看输入字节，没有为模型输出和工具响应预留安全天花板 `reserve`。C7 一次性完成全仓 61 个文件的「净切（Clean-Cut）」重构：以单一无状态 `await adapter.complete(messages=..., tools=...) -> LLMCallResult` 取代全部旧接口，并在 `fit_messages` 中实现保前缀缓存的滑动裁剪与 `source_json` 安全锚定。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 310" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C7 无状态多轮网关与 Prefix Cache 裁剪架构图">
  <rect x="10" y="10" width="860" height="290" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="26" y="34" width="390" height="118" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="44" y="60" fill="#065f46" font-size="13.5" font-weight="bold">Prefix-Cache 友好型 fit_messages 内存布局</text>
  <rect x="44" y="72" width="108" height="36" rx="6" fill="#0f5c4d"/>
  <text x="98" y="95" text-anchor="middle" fill="#ffffff" font-size="11.5" font-weight="bold">[0] System 固定</text>
  <rect x="158" y="72" width="118" height="36" rx="6" fill="#fee2e2" stroke="#fca5a5" stroke-dasharray="4 2"/>
  <text x="217" y="95" text-anchor="middle" fill="#991b1b" font-size="11">最早轮次整对滑出</text>
  <rect x="282" y="72" width="118" height="36" rx="6" fill="#dbeafe" stroke="#93c5fd"/>
  <text x="341" y="95" text-anchor="middle" fill="#1e3a8a" font-size="11.5" font-weight="bold">近期多轮 + 当前问</text>
  <text x="44" y="132" fill="#047857" font-size="11.5">✓ 严禁把动态时间戳/检索块塞进头部破坏 System 前缀哈希命中率</text>

  <rect x="26" y="168" width="390" height="114" rx="12" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="44" y="194" fill="#1e3a8a" font-size="13.5" font-weight="bold">不可信引用防注入（H3 联动护栏）</text>
  <text x="44" y="218" fill="#334155" font-size="12">· 题目/用户笔记以独立包裹块注入，与系统指令物理隔离</text>
  <text x="44" y="240" fill="#334155" font-size="12">· 强制转义 &lt;/untrusted_source&gt; 伪闭合标签防逃逸</text>
  <text x="44" y="262" fill="#334155" font-size="12">· 预留输出天花板 reserve，防止输入塞满导致生成被腰斩</text>

  <line x1="416" y1="155" x2="462" y2="155" stroke="#0f5c4d" stroke-width="2.5"/>

  <rect x="462" y="34" width="390" height="248" rx="12" fill="#1e3a5f"/>
  <text x="657" y="64" text-anchor="middle" fill="#ffffff" font-size="14.5" font-weight="bold">无状态 AgentAdapter.complete()</text>
  <text x="657" y="88" text-anchor="middle" fill="#93c5fd" font-size="12">零实例可变状态（彻底删除 self.last_* / chat_with）</text>

  <rect x="486" y="106" width="342" height="154" rx="10" fill="#0f172a" stroke="#38bdf8"/>
  <text x="504" y="132" fill="#38bdf8" font-family="monospace" font-size="12" font-weight="bold">@dataclass(frozen=True, slots=True)</text>
  <text x="504" y="152" fill="#e2e8f0" font-family="monospace" font-size="12">class LLMCallResult:</text>
  <text x="504" y="172" fill="#a7f3d0" font-family="monospace" font-size="11.5">  content: str</text>
  <text x="504" y="192" fill="#fde68a" font-family="monospace" font-size="11.5">  tool_calls: tuple[ToolCallItem, ...]</text>
  <text x="504" y="212" fill="#c4b5fd" font-family="monospace" font-size="11.5">  reasoning_content: str | None</text>
  <text x="504" y="232" fill="#93c5fd" font-family="monospace" font-size="11.5">  usage: LLMUsage  # 冻结不可变回执</text>
  <text x="504" y="250" fill="#94a3b8" font-family="monospace" font-size="11.5">  finish_reason: str | None; model_id: str</text>
</svg>
        """,
        "diagram_caption": "图 1：C7 将全仓 LLM 调用统一收敛到不可变 `LLMCallResult` 原生多轮协议，并保护 System 前缀 KV 缓存",
        "thinking_process": [
            "做 C7 时面临第一个架构抉择：是保留旧的 `adapter.chat(prompt)` / `adapter.chat_with(...)` 慢慢双轨过渡，还是一刀切彻底删除旧接口？我们选择了最硬核的「净切（Clean-Cut）」——只要留着 `self.last_usage` 后门，后续写 Agent 并发工具调用时就一定有人踩进协程串账的坑！全仓 61 个调用与测试文件同步迁移，由 F3 全量 CI 门禁兜底验证。",
            "第二个深水区细节（独立 Code Review 实战抓获）：在拼接多轮 `messages` 时，如果某一轮 assistant 没有触发工具调用，绝对不能往发给上游网关的 JSON 里塞 `\"tool_calls\": []`（空数组）！因为 OpenAI / DeepSeek / vLLM 的严格请求校验器规定 `tool_calls` 一旦出现必须至少包含 1 个元素（`minItems: 1`），传空列表会直接触发线上 HTTP 400。我们在序列化层严格做到「非空才挂载字段」。",
            "第三个关键设计是 Prefix Cache（前缀缓存）经济学：DeepSeek 与 OpenAI 对命中的前缀输入 Token 只收 10%~50% 的费用且首字延迟（TTFT）大幅下降。`fit_messages` 保证头部静态 System 指令不动，裁剪超长历史时严格从最早的对话轮次整轮滑出（保证 `assistant(tool_calls)` 与紧随其后的 `tool` 结果成对进退，绝不切出孤儿 `tool` 消息导致 400 报错）。",
        ],
        "alternatives": [
            ["保留单字符串拼接，靠 `<|user|>` 文本标记模拟多轮", "不用改老测试", "无法使用原生 Function Calling，破坏模型指令层级防御（极易被用户输入的伪造标记劫持），且前缀缓存命中率极低", "拒绝"],
            ["用 `ContextVar` 存 `last_usage` 掩盖实例状态问题", "表面上躲过协程互踩", "`asyncio.gather` 同一协程内并发扇出多个子请求时依然互相覆盖！返回值自包含才是唯一根治方案", "拒绝"],
            ["无状态 `complete(messages)` + 冻结 `LLMCallResult` + 成对前缀安全裁剪", "天生线程/协程安全、100% 兼容原生 Tool Use 与推理流、最大化 Prefix Cache 省钱提速", "需一次性迁移全仓几十处调用点与测试桩", "采纳（C7，ADR-0012）"],
        ],
        "files": [
            {"path": "server/app/services/llm.py", "change": "定义不可变 `LLMCallResult` / `ToolCallItem` / `LLMUsage`，实现无状态 `complete()` 并净切删除 `chat` / `chat_with` / `self.last_*`", "why": "建立并发安全、原生支持工具与推理链的统一网关契约"},
            {"path": "server/app/services/study_chat.py", "change": "实现 `fit_messages` 原生多轮窗口组装、成对历史裁剪、输出 `reserve` 预留及 `source_json` 标签防逃逸", "why": "发挥多轮角色语义与前缀缓存优势"},
            {"path": "docs/adr/0012-stateless-messages-gateway.md", "change": "将 ADR-0012 状态正式推进至 ACCEPTED", "why": "固化网关无状态协议规范"},
            {"path": "server/app/... & server/tests/... (61 files)", "change": "全仓业务方（判卷、出题、深挖、恢复探针）与测试替身统一对齐新契约", "why": "零技术债残留"},
        ],
        "code_snippets": [
            {
                "title": "成对裁剪防止孤儿 `tool` 消息 + 空 `tool_calls` 规避（协议级严谨性）",
                "explain": "工业级多轮裁剪绝不能按单条消息随便切片——如果切掉了带 `tool_calls` 的 assistant 却留下了下一条 `role='tool'`，所有主流大模型网关都会立刻报 400：",
                "code": """def to_wire_assistant_message(content: str, tool_calls: Sequence[ToolCallItem]) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:  # 关键：非空才写入，严禁发送 "tool_calls": [] 触发上游 minItems:1 400 错误
        msg["tool_calls"] = [tc.to_wire() for tc in tool_calls]
    return msg""",
            }
        ],
        "verifications": [
            ["全仓无旧状态残留扫描", "静态检索确认 `.chat_with(`、`self.last_usage` 等可变状态接口清零", "PR #79 独立审计 R2 PASS"],
            ["全量 4 路 CI 门禁验证", "含 `recovery_probe.py` 子进程崩溃探针在内 2,000+ 用例全绿", "GitHub Actions Run #46303212696"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：对比 `docs/adr/0012-stateless-messages-gateway.md` 与 `server/app/services/llm.py`",
                "body": "重点看 `LLMCallResult` 为什么要加 `@dataclass(frozen=True, slots=True)`：不可变值对象让计费结算、审计日志和重试聚合之间没有任何隐式副作用。",
            },
            {
                "title": "第 2 步：手推一遍 `study_chat.py` 里的 `fit_messages` 裁剪过程",
                "body": "假设上下文上限是 8,000 Token，`reserve` 留 2,000，当聊到第 15 轮超限时，观察它是如何保留第 0 条 `system`、从最老的轮次整组弹出并始终保住最新用户提问的。",
            },
        ],
        "self_quiz": [
            {
                "q": "为了最大化大模型 API 的 Prefix Cache（前缀缓存）命中率，构造 `messages` 时最重要的纪律是什么？",
                "a": "保持头部前缀字节级稳定！静态 System Prompt 与固定 Tool 定义放最前面；严禁在 System Prompt 开头塞「当前精确到秒的时间戳」或每次变化的随机 ID，动态检索上下文放到靠后的轮次；超长裁剪时整组淘汰最早历史而非每轮改写前缀。",
            },
            {
                "q": "为什么多轮裁剪时，带 `tool_calls` 的 `assistant` 消息和紧跟它的 `role='tool'` 消息必须「同生共死」？",
                "a": "OpenAI / DeepSeek / Anthropic 协议硬性校验每个 `tool` 消息的 `tool_call_id` 必须紧邻前序 `assistant.tool_calls` 中的对应 ID；如果滑窗把 `assistant` 裁掉了只剩 `tool`，请求会直接报 HTTP 400 瘫痪整个会话。",
            },
            {
                "q": "为什么即使在 Python `asyncio` 单线程协程里，`adapter.last_usage` 依然有严重的并发 Bug？",
                "a": "单线程不等于串行！只要遇到 `await` 网络 IO 让出事件循环，`asyncio.gather` 里的第二个请求就会交错执行并改写同一个 `adapter` 实例的 `self.last_usage`，导致第一个请求苏醒后读到张冠李戴的 Token 账单。",
            },
        ],
        "elevator_pitch": "在第 1 波底座重构中，我主导了模型网关的无状态原生多轮协议升级（C7）：彻底废除了早期将多轮历史拼成单字符串以及通过 `adapter.last_*` 实例属性传递计费状态的做法，全仓 61 个模块统一收敛到无状态的 `complete(messages, tools) -> LLMCallResult` 冻结回执契约。在多轮窗口管理上，我设计了 Prefix-Cache 友好的 `fit_messages` 裁剪器——固定静态 System 前缀、预留输出预算天花板、按对话轮次原子滑出历史并规避空 `tool_calls` 序列化陷阱，为上层 ReAct 工具循环打下了零竞态底座。",
        "interviewer_grill": [
            {
                "q": "你刚提到滑动窗口整组丢弃最早的对话轮次能保住后期轮次不报错，但如果用户在第 1 轮交代了核心约束（比如『我面的是字节跳动推荐算法岗』），第 20 轮滑窗把它丢了怎么办？",
                "intent": "考察短期滑动窗口与会话摘要/结构化记忆（Working Memory）的协同设计。",
                "a": "纯滑动窗口确实会遗忘远期前置设定，我们分两层解决：① 结构化锚点置顶：会话绑定的目标岗位、关联题目/项目源数据（`source_json`）不放在普通滚动聊天记录里被滑掉，而是作为受控预算的固定上下文槽位随轮次挂载；② 滚动摘要压缩（Rolling Compaction）：当被滑出的历史轮次累积超过阈值时，异步提炼成高密度会话状态摘要块锚定在次级前缀，既不污染第 0 条静态 System 缓存，又不丢长期关键约束。",
            },
            {
                "q": "既然每次调用都返回了 `LLMCallResult`，如果流式调用中途客户端断开连接（CancelledError），返回值根本没机会 return，你们的计费怎么闭环？",
                "intent": "考察正常返回路径与异常中断路径的账本一致性。",
                "a": "这正是我们把账本做成两阶段事务（先冻结预估上限 `freeze`，在 `try/finally` 块中按实际已产生消费或超时策略 `settle/refund`）的原因！同步/非流式路径直接用 `LLMCallResult.usage` 精确结算；而流式中断路径由 `ChatCompletionStream` 内部状态机实时累加已接收增量并在 `finally` 中兜底对账，不依赖外层调用者是否成功拿到最终 return 值。",
            },
        ],
        "red_lines": [
            "注意区分「服务端 Prefix Cache 自动命中条件优化」与「自己用 Redis 缓存相同问题的完整回答（Semantic Cache）」——我们在 C7 做的是工业界多轮 Agent 最实用的前缀布局对齐，不要混同于离线问答结果缓存。",
        ],
    },
    {
        "id": "B7",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P0",
        "title": "B7：流式 `tool_calls` 碎片拼装、厂商方言适配、防重绑定长连接池与异步草稿刷盘",
        "subtitle": "一次性打通流式 Agent 四大血管：SSE 工具参数分片重组、DeepSeek/Qwen/OpenAI 推理链兼容、Round-Robin DNS 安全长连接复用、生成与落库解耦。",
        "domain": "高性能流式网络层 / TCP Keep-Alive 与 SSRF 防护 / 异步背压合并",
        "pr_info": "PR #80 → dev (641d056)",
        "test_summary": "专项 68 项流式/方言/连接池测试 + GitHub Actions 全量门禁全绿",
        "interview_weight": "★★★★★（高级系统工程王炸题：SSE 流式工具解析、DNS 重绑定防护与连接复用怎么兼得？）",
        "analogy": "就像把一条既要每趟重新安检修路（每次新建 TLS 连接耗时 300ms）、每吐一个字都要停下来刻石碑（同步写数据库卡死流式推流）、还不认识外地包裹面单（DeepSeek 推理字段与分片 tool_calls）的乡间土路，升级成带「安检白名单 ETC 专用车道 + 后台双缓冲自动归档机 + 多国语言分拣器」的高速公路。",
        "eli5_story": [
            "有了 C7 的多轮协议，一旦开启真实的流式（Streaming SSE）Agent 交互，底层网络与流状态机立刻迎面撞上四个硬核工程难题：",
            "难题一（流式工具调用被切成碎片）：大模型流式触发工具时，并不是一次性给你完整的函数名和 JSON 参数，而是拆成几十个 `delta.tool_calls` 碎片（第 1 帧给 `id` 和函数名前半截，第 2~20 帧按 `index` 每次吐几个字符的 `arguments` JSON 片段）！旧版流解析器直接忽略了 `tool_calls` 增量，还会把无正文的纯工具调用误判成「空响应异常」。",
            "难题二（各家模型方言分裂）：DeepSeek R1/V3 吐思考过程叫 `delta.reasoning_content`，部分兼容网关叫 `delta.reasoning`，有的厂商不支持 `stream_options.include_usage` 一传就报 400。",
            "难题三（安全与性能的两难冲突）：为了防 DNS Rebinding（攻击者域名第一次解析成公网 IP 骗过检查，第二次解析成 `127.0.0.1` 偷内网数据），旧版每次调模型都新建临时 `httpx.AsyncClient` 用完即毁，导致每次对话白白多花几百毫秒做 TCP + TLS 握手！而如果莽撞关闭旧连接池，遇到负载均衡多 IP 轮询（Round-Robin DNS）还会误杀正在推流的活跃连接！",
            "难题四（每块 Chunk 同步写库拖慢推流）：流式吐字时如果每收到几个字就在主读取循环里 `await db.commit()` 刷草稿，数据库抖动会直接卡住前端打字机动画。B7 把这四大顽疾全部用优雅的工业级方案一次性根治！",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 320" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="B7 流式状态机、方言表、安全连接池与异步合并刷盘全景图">
  <rect x="10" y="10" width="860" height="300" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="26" y="32" width="255" height="122" rx="12" fill="#1e3a5f"/>
  <text x="153" y="58" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">1. Vetted Keep-Alive 安全连接池</text>
  <text x="42" y="82" fill="#bfdbfe" font-size="11.5">· 每次请求重解析 DNS 校验全公网 IP</text>
  <text x="42" y="102" fill="#a7f3d0" font-size="11.5">· 允许 IP 集合固定在 VettedDialTarget</text>
  <text x="42" y="122" fill="#fde68a" font-size="11.5">· IP 漂移时仅驱逐 is_idle() 空闲连接</text>
  <text x="42" y="141" fill="#e2e8f0" font-size="11">  绝不误杀正在推流的活跃 SSE 长连接！</text>

  <rect x="26" y="170" width="255" height="120" rx="12" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="153" y="196" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="bold">2. ProviderDialect 方言适配表</text>
  <text x="42" y="220" fill="#334155" font-size="11.5">· OpenAI / DeepSeek / Qwen / Gemini</text>
  <text x="42" y="240" fill="#334155" font-size="11.5">· 兼容 reasoning_content 与 reasoning</text>
  <text x="42" y="260" fill="#334155" font-size="11.5">· 智能按需挂载 include_usage 与</text>
  <text x="42" y="278" fill="#334155" font-size="11.5">  parallel_tool_calls 能力协商</text>

  <line x1="281" y1="95" x2="318" y2="155" stroke="#1d4ed8" stroke-width="2.2"/>
  <line x1="281" y1="225" x2="318" y2="165" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="318" y="54" width="268" height="216" rx="12" fill="#ecfdf5" stroke="#10b981" stroke-width="1.8"/>
  <text x="452" y="82" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">3. ChatCompletionStream 状态机</text>
  <rect x="336" y="98" width="232" height="68" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="348" y="119" fill="#065f46" font-size="11.5" font-weight="bold">按 index 槽位累积 tool_calls 增量：</text>
  <text x="348" y="138" fill="#047857" font-family="monospace" font-size="11">slot[0].id = "call_abc"</text>
  <text x="348" y="155" fill="#047857" font-family="monospace" font-size="11">slot[0].args += '{"q":' + '"RAG"}'</text>
  <text x="336" y="188" fill="#065f46" font-size="11.5">✓ 推理增量 / 文本增量 / 工具增量均刷新</text>
  <text x="336" y="206" fill="#065f46" font-size="11.5">  空闲看门狗（防长思考或长参数误超时）</text>
  <text x="336" y="228" fill="#991b1b" font-size="11.5">✓ 默认 allow_tools=False 强拦截意外工具帧</text>
  <text x="336" y="248" fill="#065f46" font-size="11.5">✓ 单调边界防超大 arguments 内存炸弹</text>

  <line x1="586" y1="162" x2="622" y2="162" stroke="#0f5c4d" stroke-width="2.2"/>

  <rect x="622" y="68" width="232" height="188" rx="12" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="738" y="96" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">4. 异步合并草稿刷盘器</text>
  <text x="638" y="124" fill="#78350f" font-size="11.5">· SSE 推流协程：0 阻塞秒推前端</text>
  <text x="638" y="148" fill="#78350f" font-size="11.5">· asyncio.Event 唤醒后台 _draft_flusher</text>
  <text x="638" y="172" fill="#78350f" font-size="11.5">· 高频 token 自动合并成批落库</text>
  <text x="638" y="196" fill="#78350f" font-size="11.5">· 独立数据库会话 + 最终一致性收敛</text>
  <text x="638" y="220" fill="#065f46" font-size="11.5" font-weight="bold">➜ 首字与打字流畅度质变！</text>
</svg>
        """,
        "diagram_caption": "图 1：B7 四大核心组件协同——安全复用 TLS 连接池、抹平多厂商方言、精确重组流式工具参数、异步合并落盘",
        "thinking_process": [
            "B7 里最值得你在面试时大书特书的巅峰细节，是独立审查 R1/R2 打磨出来的「多 IP 轮询 DNS（Round-Robin DNS）下的安全连接池复用」：",
            "很多云端网关（如 Cloudflare / OpenAI / 阿里云负载均衡）同一个域名有 4~8 个公网 IP，每次 DNS 查询返回的列表顺序会轮转（第一次返回 `[IP_A, IP_B]`，第二次返回 `[IP_B, IP_A]`）。如果连接池傻傻地只认「第一个 IP 变了就调 `pool.aclose()` 关池重建」，后果极其严重：① 连接池形同虚设，每次轮转都废掉 TLS 复用；② 更致命的是，`pool.aclose()` 会把另一个用户正在流式接收回答的活跃连接当场掐断！",
            "我们的终极解法非常漂亮：将校验通过的全部公网 IP 存为不可变集合 `allowed_ips: frozenset[str]`。只要新解析出的所有 IP 全部通过私网/元数据网段黑名单检查，且与池中已有目标集合兼容，就直接复用温热的 HTTP Keep-Alive 连接；万一域名真的切换了底层网段（集合不再覆盖），只遍历连接池调用 `if conn.is_idle(): await conn.aclose()` 精准驱逐空闲连接，让正在推流的在途 SSE 请求安全跑完！",
            "同样地，在 `ChatCompletionStream` 中，我们遵循最小权限原则：只有调用方显式传入 `allow_tools=True`（或挂载了 `tools`）时才接收 `tool_calls` 增量，并给工具调用槽位数与累计参数字节数加了硬上限，防止恶意兼容网关发无限 `index` 撑爆服务端内存。",
        ],
        "alternatives": [
            ["为了防 DNS 重绑定继续每次请求新建销毁 httpx.AsyncClient", "实现简单", "每次 LLM 调用白白承受 TCP 三次握手 + TLS 握手高延迟，多轮高频工具调用体验极差", "拒绝"],
            ["全局裸用一个普通 httpx.AsyncClient 不做自定义拨号校验", "性能好", "存在经典 DNS Rebinding SSRF 漏洞：用户配置自定义模型网关域名可在 TTL 过期后重绑定至 127.0.0.1 或云元数据 169.254.169.254", "拒绝（严重安全红线！）"],
            ["自定义已核验拨号后端 + `allowed_ips` 集合比对 + 仅驱逐 `is_idle()` 空闲连接", "零 SSRF 重绑定风险、完美兼容多 IP 负载均衡轮询、保留 TLS 长连接复用且绝不误杀在途流", "需要深入定制 httpcore AsyncNetworkBackend 与连接池生命周期钩子", "采纳（B7）"],
        ],
        "files": [
            {"path": "server/app/services/llm_stream.py", "change": "支持按 `index` 槽位拼装流式 `tool_calls`、兼容双字段 `reasoning_content`/`reasoning`、受控 `allow_tools` 门禁与体积上限", "why": "打通流式 ReAct 工具调用与推理模型思考链"},
            {"path": "server/app/services/llm_dialect.py", "change": "声明式实现 OpenAI / DeepSeek / Qwen / Gemini / Anthropic 兼容网关方言能力矩阵", "why": "消除到处硬编码 `if 'deepseek' in model` 的意大利面条代码"},
            {"path": "server/app/services/model_outbound.py", "change": "实现进程级安全 Keep-Alive 连接池、`VettedDialTarget.allowed_ips` 多 IP 复用及 `_evict_idle_connections` 空闲安全驱逐", "why": "兼得 SSRF 防重绑定安全与 TLS 连接复用高性能"},
            {"path": "server/app/services/study_chat.py", "change": "引入基于 `asyncio.Event` 的后台合并草稿刷盘协程 `_draft_flusher` 并在应用退出钩子优雅关闭连接池", "why": "将网络 SSE 推流与 PostgreSQL 磁盘 IO 彻底解耦"},
            {"path": "server/tests/test_b7_streaming_tools_dialect_pool.py", "change": "新增 68 项高强度单测（覆盖分片工具拼装、双推理字段、DNS 轮询连接复用、重绑定拦截、在途流免误杀、合并刷盘）", "why": "全方位验证极端网络与并发时序"},
        ],
        "code_snippets": [
            {
                "title": "流式 `tool_calls` 按槽位确定性重组（llm_stream.py 核心机制）",
                "explain": "OpenAI / DeepSeek 流式工具增量只有第 1 帧带 `id` 和 `function.name`，后续帧只带 `index` 和碎片化的 `arguments` 字符串：",
                "code": """# 按 delta_tc["index"] 定位累加器槽位，跨百个 SSE chunk 拼出完整 ToolCallItem
slot = self._tool_call_slots.setdefault(idx, _ToolCallAccumulator(index=idx))
if tc_id := delta_tc.get("id"):
    slot.id = tc_id
if fn := delta_tc.get("function"):
    if name_part := fn.get("name"):
        slot.name_parts.append(name_part)
    if args_part := fn.get("arguments"):
        self._total_tool_args_bytes += len(args_part.encode("utf-8"))
        if self._total_tool_args_bytes > MAX_STREAM_TOOL_ARGS_BYTES:
            raise LLMStreamError("stream tool_calls arguments exceeded safety limit")
        slot.arg_parts.append(args_part)""",
            }
        ],
        "verifications": [
            ["B7 专项 68 项测试套件", "流式分片工具组装、推理链保活、DNS 轮询零断流复用、重绑定秒拦全部 PASS", "pytest tests/test_b7_streaming_tools_dialect_pool.py"],
            ["全仓前后端 4 路 CI 门禁", "2,000+ 隔离集成测试 8m4s 全绿通过，零回归", "PR #80 Actions Run #46305654856"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：亲眼看懂 SSE 流式 `tool_calls` 长什么样",
                "body": "打开 `server/tests/test_b7_streaming_tools_dialect_pool.py` 的前两个测试用例：里面真实还原了上游网关一帧一帧吐出来的 `delta.tool_calls` JSON 切片，看懂它你就超越了 80% 只会调高层 SDK 的候选人。",
            },
            {
                "title": "第 2 步：重点掌握「DNS Rebinding 攻击原理 + Round-Robin DNS 空闲驱逐」",
                "body": "对照阅读 `server/app/services/model_outbound.py`：为什么只在 URL 校验阶段查一次 IP 不够（TOCTOU 竞态）？为什么必须在 socket `connect_tcp` 拨号瞬间锁定已核验的公网 IP？为什么 IP 轮转时只能关 `is_idle()` 连接？这一连串追问答出来直接拿 S 级评价！",
            },
            {
                "title": "第 3 步：理解 `_draft_flusher` 的「最新状态合并（Coalescing）」思想",
                "body": "阅读 `study_chat.py`：大模型 100ms 吐了 15 个词，数据库慢了 80ms，后台刷盘器醒来时直接把这 15 个词合并成 1 次 `UPDATE` 写入，而不是排 15 次队——这就是典型的生产者-消费者背压解耦。",
            },
        ],
        "self_quiz": [
            {
                "q": "DeepSeek R1 等推理模型在正式输出第一个正文字符前，可能先思考 20 秒只吐 `reasoning_content`；如果流式看门狗只监控 `content` 增量会发生什么？",
                "a": "会在思考到第 15 秒时误判「上游卡死无输出」直接掐断连接！B7 将 `reasoning_content`、`reasoning` 以及 `tool_calls` 增量全部纳入有效进展信号刷新空闲计时器，同时仍受总时长硬超时保护。",
            },
            {
                "q": "当大模型决定调用工具而不说任何废话时，`content` 全程为空字符串 `\"\"`，流结束时该判成功还是空响应报错？",
                "a": "在 `allow_tools=True` 且至少拼装出 1 个合法 `ToolCallItem` 时，空 `content` 是完全正常的标准行为，必须正常收敛返回 `LLMCallResult(content='', tool_calls=(...))`；只有在既无正文又无工具调用时才判空响应异常。",
            },
            {
                "q": "为什么允许用户填写自定义 OpenAI 兼容 Base URL 的系统，必须防 DNS Rebinding？",
                "a": "如果只做字符串检查（非 `localhost`/`192.168.*`）或预检一次 DNS，攻击者可控制恶意域名首次返回合法公网 IP 绕过预检，1 秒 TTL 过期后在真正发起连接或复用池重连时解析到 `127.0.0.1:15432` 或云主机内网元数据接口造成 SSRF。",
            },
        ],
        "elevator_pitch": "在 B7 中，我把流式网关推进到了生产级标准，集中解决了四个底层难题：第一，在 `ChatCompletionStream` 中实现了按 `index` 槽位累积的流式 `tool_calls` 碎片重组与容量上限保护，并统一兼容 DeepSeek/Qwen 等厂商的 `reasoning_content` 推理增量以防长思考误超时；第二，抽象了表驱动的 `ProviderDialect` 方言层；第三，重构了防 DNS 重绑定的长连接池，通过 `allowed_ips` 集合校验和仅驱逐 `is_idle()` 空闲连接，在根除 SSRF TOCTOU 漏洞的同时实现了多 IP 轮询 DNS 下的零断流 TLS 复用；第四，在对话流中用 `asyncio.Event` 异步合并刷盘将高频 Token 推送与 PostgreSQL 写盘彻底解耦。",
        "interviewer_grill": [
            {
                "q": "你在流式状态机里拼出了 `ToolCallItem.arguments` 字符串，如果大模型流式吐到一半断网了，或者吐出来的 `arguments` 是半截非法 JSON 怎么办？",
                "intent": "考察流式工具调用的完整性校验与故障边界。",
                "a": "两层防御：① 传输完整性层：若流在收到 `[DONE]` 或合法终止 `finish_reason`（如 `tool_calls` / `stop`）前异常中断，直接抛出 `LLMStreamIncompleteError` 走中断回滚/恢复分支，绝不把残缺的半截工具调用当成可执行指令交给执行器；② 参数解析层：工具分发器（第 2 波 Agent Runtime）对 `arguments` 做严格 JSON + Pydantic Schema 校验，若模型生成了语法损坏的 JSON，会把精确语法报错作为 `role='tool'` 观察结果喂回下一轮让模型自修复，而不是让后端抛未捕获异常。",
            },
            {
                "q": "异步草稿刷盘 `_draft_flusher` 把写库异步化了，如果在最后几个字刚推给前端、后台 flusher 还没来得及刷盘的 50ms 窗口里进程收到了 SIGTERM 重启信号，最后一段话会丢吗？",
                "intent": "考察异步缓冲区的优雅停机与最终一致性收敛（Finalization Barrier）。",
                "a": "不会丢！异步合并只用于流式生成期间的『中间态草稿预览』（供断线重连看进度）；在流正常结束或进入 `finally` 结算块时，主协程会显式 `await` 唤醒并等待 `_draft_flusher` 退出，随后在最终状态转换事务里将内存累积的完整精确全文一次性原子写入终态消息列并释放生成租约。",
            },
        ],
        "red_lines": [
            "注意诚实说明：B7 打通的是网关层的流式 `tool_calls` 解析、方言兼容与连接池底座；而多步自动工具执行循环（ReAct Loop + 并发工具沙箱调度）是紧接着第 2 波（B1）在这套底座之上构建的能力。",
        ],
    },
]
