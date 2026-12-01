"""Wave 1 Conversational Tutorials — Part 5: C1 & B8."""
from __future__ import annotations

SPECS_C1_B8 = [
    {
        "id": "C1",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P1",
        "title": "C1：零外网模型感知 `TokenCounter`（拔掉网线也能一秒称准重量的「机场精密行李秤」）",
        "pr_info": "PR #81 → dev (333d9f7)",
        "one_line_soul": "告别「1 个汉字按 3 个字节乱算成 3 个 Token」的冤大头算法，换上先检查本地词表文件、断网也绝不卡死服务器的精密电子秤，并且遇到中转站异构模型自动垫上 8%~15% 安全气垫保证预扣费绝不穿仓！",
        "reassurance": "一提「分词器（Tokenizer）」「BPE 编码」别头大！你只需要知道：大模型不是按字数收费、也不是按文件字节大小收费，而是按它自己的「词块（Token）」收费和限重的。C1 里面藏着一个 **90% 调过 `tiktoken` 的程序员都踩过的「断网死机大坑」**，你把这个坑听懂讲给面试官听，他绝对对你的生产经验刮目相看！",
        "map_position": "在每次发消息前，`study_chat.py` 要算「历史对话有没有超重」，`private_model_billing.py` 要算「这单最多得提前冻结多少钱」。C1（`token_counter.py`）就是服务全系统的唯一一把精密电子秤（同时让老方案 `ADR-0004` 光荣退休标为 `SUPERSEDED`）！",
        "svg_diagram": """
<svg viewBox="0 0 880 285" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C1 机场精密行李秤双路工作图">
  <rect x="10" y="10" width="860" height="265" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="24" y="78" width="184" height="118" rx="12" fill="#1e3a5f"/>
  <text x="116" y="108" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">把行李放上秤</text>
  <text x="116" y="132" text-anchor="middle" fill="#bfdbfe" font-size="11.5">对话历史 + 工具菜单</text>
  <text x="116" y="152" text-anchor="middle" fill="#a7f3d0" font-size="11.5">统一拆开 ToolCallItem</text>
  <text x="116" y="174" text-anchor="middle" fill="#fde68a" font-size="11">加上每句话的包装盒重量</text>

  <line x1="208" y1="137" x2="250" y2="86" stroke="#0f6251" stroke-width="2.2"/>
  <line x1="208" y1="137" x2="250" y2="196" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="250" y="32" width="344" height="104" rx="12" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="268" y="58" fill="#065f46" font-size="12.8" font-weight="bold">通道 A：真 OpenAI 模型 + 本地硬盘已有词表文件</text>
  <text x="268" y="82" fill="#047857" font-size="11.8">· 先摸摸口袋确认词表文件在不在（≥ 100KB）</text>
  <text x="268" y="102" fill="#047857" font-size="11.8">· 在！放心用 tiktoken 精确称重（0 联网，分毫不差）</text>
  <text x="268" y="122" fill="#065f46" font-size="11.8" font-weight="bold">➜ 盖章 exact = True（精确重量）</text>

  <rect x="250" y="152" width="344" height="106" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="268" y="178" fill="#1e3a8a" font-size="12.8" font-weight="bold">通道 B：DeepSeek/千问/中转站 或 硬盘没词表</text>
  <text x="268" y="202" fill="#be123c" font-size="11.8" font-weight="bold">· 严禁 tiktoken 偷偷翻墙去微软服务器下载词表！</text>
  <text x="268" y="222" fill="#334155" font-size="11.8">· 0 毫秒切本地中英代码分段算法 + 8%~15% 安全垫</text>
  <text x="268" y="242" fill="#1e3a8a" font-size="11.8" font-weight="bold">➜ 诚实盖章 exact = False（保守安全重量）</text>

  <line x1="594" y1="86" x2="634" y2="137" stroke="#0f6251" stroke-width="2.2"/>
  <line x1="594" y1="196" x2="634" y2="147" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="634" y="54" width="220" height="180" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="744" y="82" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">两处稳稳受益</text>
  <text x="650" y="114" fill="#78350f" font-size="12">✓ <b>中文聊天窗口翻倍用：</b></text>
  <text x="650" y="134" fill="#78350f" font-size="11.5">  不再把 1 个汉字冤枉成 3 Token</text>
  <text x="650" y="168" fill="#78350f" font-size="12">✓ <b>预冻结账本绝不穿仓：</b></text>
  <text x="650" y="188" fill="#78350f" font-size="11.5">  billing_ceiling() 宁多冻一分</text>
  <text x="650" y="208" fill="#78350f" font-size="11.5">  事后按真账单多退少补！</text>
</svg>
        """,
        "diagram_caption": "一眼看懂 C1：先摸本地硬盘词表防断网死机，真 OpenAI 精确称重，异构模型诚实加安全垫",
        "jargon_dict": [
            ("UTF-8 字节数 vs Token 数", "人话就是：在电脑硬盘里，1 个中文字占 **3 个字节**；但在现代大模型眼里，1 个常用中文字只算 **大约 0.7 到 1 个 Token**！反过来，像 `{[()]}` 这种代码括号，1 个字节就是 1 个 Token！"),
            ("tiktoken（OpenAI 官方分词库）", "人话就是：把一句话切成一个个词块算数量的称重工具。但它安装包里**没自带词典文件**，第一次用的时候会自己偷偷联网下载！"),
            ("billing_ceiling（计费预留天花板）", "人话就是：就像住酒店刷预授权押金——进门前先按稍微宽裕一点的上限冻住押金，退房时按真实消费扣款、多冻的钱原路退回，保证绝对不会赖账透支。"),
        ],
        "core_triple": {
            "metaphor": "咱打个比方：以前算上下文就像在机场不用秤，而是**拿卷尺量行李箱体积**——装羽绒服（中文汉字，占 3 字节但其实很轻）的大箱子被冤枉超重扔掉一半，装铁块（密集代码符号）的小盒子却差点让飞机超载！后来换了台智能联网电子秤（`tiktoken`），结果机场一旦断网，这台秤就在那儿转圈等下载词库，把整条值机队伍全卡死了！C1 就是给秤装上了**「先看本地词库在不在 + 断网秒切机械弹簧秤 + 外航多留 10% 押金垫」**的三重保险！",
            "story": [
                "咱们讲讲为什么 `tiktoken` 这个坑这么吓人：很多教程教你算 Token 就写两行代码：`enc = tiktoken.get_encoding('o200k_base')`。你在自己连着顺畅外网的电脑上试，快得很！",
                "可一旦把代码部署到公司内网服务器，或者云容器访问微软海外存储（`openaipublic.blob.core.windows.net`）抽风连不上的时候，灾难就发生了：`tiktoken` 底层用的是最原始的**同步无超时 `requests.get`** 去下载词表！在咱们 FastAPI 的异步单线程事件循环里，这一个同步下载卡住，**整个网站所有人的所有请求全部陪着它一起假死卡住**！",
                "被独立审查官提醒后，我们直接扒开了 `tiktoken` 的源码：发现它找词表其实就是在缓存文件夹里找一个名字叫固定 SHA-1 哈希值的文件（比如 `o200k_base` 对应 `fb374d...`）。于是我们写了个守门员函数：先去硬盘看一眼这个文件在不在、够不够 100KB——不在硬盘上？我压根就不调 `tiktoken`，0 毫秒直接走我们校准好的本地中英代码分段算法！连网线拔了都跑得飞快！",
            ],
            "eng_summary": "记住这句话：C1 通过本地词表 SHA-1 缓存先验守卫消除了 `tiktoken` 冷启动同步外网下载阻塞事件循环的风险，对原生 OpenAI 模型提供精确 BPE 计数（`exact=True`），对第三方及兼容中继模型诚实标记 `exact=False` 并叠加安全裕度输出 `billing_ceiling()`，正式取代了 `ADR-0004` 的粗糙字节估算。",
        },
        "slow_dives": [
            {
                "title": "慢放深挖 1：如果用户填的 `provider` 是 `'openai'`，但底下连的是中转站转发的 `deepseek-chat`，能标 `exact=True`（精确无误）吗？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！在国内做 AI 应用，十个团队有八个会用 OneAPI、NewAPI 或者 OpenRouter 这种「OpenAI 兼容中转站」——配置里写的 `provider` 全是 `'openai'`，但模型名字写的是 `'deepseek-v3'` 或者 `'qwen-max'`！",
                    "如果你傻乎乎一看 `provider == 'openai'`，就拿 OpenAI 的词表算出了 1000 个 Token，拍胸脯说『100% 精确，一分钱缓冲押金都不用多冻！』——结果发给中转站，人家底下的 DeepSeek 分词器算出来是 1060 个 Token！",
                    "在咱们严苛的私有账本（`private_model_billing.py`）里，一旦发现真实扣费超过了提前冻结的押金（`actual > reserved`），为了防止预算失控会立刻拉闸熔断当天的额度（报 `RESERVATION_EXCEEDED`）！",
                    "所以我们专门写了 `_is_exact_openai_family(model)`：不看你招牌挂什么，只看你真实的模型名字是不是正宗的 `gpt-4o / gpt-4.1 / o1 / o3`！只要挂羊头卖狗肉填了别的模型名，一律诚实盖章 `exact=False`，乖乖乘上跨词表安全系数，押金稳稳兜住！",
                ],
                "golden_quote": "中继网关常以 provider='openai' 转发 DeepSeek/Qwen 等异构模型，不同分词器存在 5%~15% 计数偏差；必须按真实模型族前缀判定 exact 标志，异构模型强制叠加安全裕度防止预冻结穿仓。",
            },
            {
                "title": "慢放深挖 2：算输入 Token 的时候，只算 `messages` 里的聊天文字够不够？什么东西最容易被漏算？",
                "spoken_walkthrough": [
                    "很多新手算完用户说的几句话觉得才 200 个 Token，稳得很——结果发出去一看账单：3,200 个输入 Token！哪儿多出来的 3,000 个？",
                    "答案是**工具说明书（`tools` JSON Schema）和历史工具调用记录（`ToolCallItem`）**！你给 Agent 挂了 10 个工具，每个工具的名字、长篇大论的参数说明全都要拼进系统输入里计费；而且历史消息里的 `ToolCallItem` 是我们自定义的冻结对象，如果直接丢给 `json.dumps` 还会报 `TypeError` 无法序列化！",
                    "所以在 C1 里，`count_messages(messages, tools=tools)` 会先把所有 `ToolCallItem` 用 `.to_wire()` 转成标准字典，再把整份 `tools` 工具菜单和每条消息的角色边框（每条多占 3~4 个固定 Token）一分不落地全算进去！",
                ],
                "golden_quote": "多步 Agent 请求中工具 Schema 定义往往占据上千隐形输入 Token；TokenCounter 必须将 tools 定义、ToolCallItem 参数载荷与消息角色帧开销纳入统一计量。",
            },
        ],
        "tiny_code": {
            "real_files": ["server/app/services/token_counter.py", "server/app/services/private_model_billing.py", "docs/adr/0004-utf8-byte-token-budget.md"],
            "intro": "来看 `token_counter.py` 里把 `tiktoken` 偷联网后路彻底焊死的 6 行守门员代码：",
            "snippet": """def _has_local_tiktoken_cache(encoding_name: str) -> bool:
    sha1_key = _ENCODING_CACHE_SHA1.get(encoding_name)
    for directory in dirs:
        candidate = os.path.join(directory, sha1_key)
        if os.path.isfile(candidate) and os.path.getsize(candidate) >= 100_000:
            return True
    return False""",
            "line_by_line": [
                ("sha1_key = _ENCODING_CACHE_SHA1.get(encoding_name)", "查出这个词表在本地缓存文件夹里应该叫什么哈希文件名。"),
                ("if os.path.isfile(candidate) and os.path.getsize(candidate) >= 100_000:", "不仅文件得在硬盘上，而且大小必须超过 100KB（防止上次断网留下个 0 字节的坏空壳文件）！"),
                ("return False", "只要硬盘上没找着现成的完整词表，返回 `False`，外层一秒钟都不尝试联网，直接走纯本地分段估算！"),
            ],
        },
        "recite_30s": "在 C1 中，我用模型感知的 `TokenCounter` 取代了早期把 1 个汉字算成 3 个 Token 的粗糙字节预算，并将 `ADR-0004` 标为 `SUPERSEDED`。实现上我重点排掉了两个生产隐患：第一，`tiktoken` 安装包不带词表，冷启动会发同步无超时外网请求阻塞 `asyncio` 事件循环，我加了本地 SHA-1 词表文件存在性与大小校验，冷缓存 0 毫秒无网降级；第二，针对 `provider='openai'` 挂载异构中继模型的场景，严格按真实模型族判定 `exact` 标志，对异构模型叠加安全裕度输出 `billing_ceiling()`，既释放了中文上下文窗口，又保证了预冻结账本绝不穿仓。",
        "followups": [
            {
                "q": "你们怎么在自动化测试里 100% 证明冷缓存的时候真的连一次 DNS 查询都没发出去？",
                "why_ask": "考你测试写得够不够硬核。",
                "opening_line": "我们在单元测试里直接把操作系统底层的域名解析函数 `socket.getaddrinfo` 替换成了炸弹桩：",
                "points": [
                    "把 `TIKTOKEN_CACHE_DIR` 指向一个空文件夹，同时 monkeypatch `socket.getaddrinfo` 一旦被调用立刻抛 `AssertionError`。",
                    "在这种完全断网封锁下跑 `TokenCounter`，0 毫秒正常返回估算值，铁证如山。",
                ],
            },
            {
                "q": "既然异构模型事前只能估算个大概加安全垫，那用户岂不是每次都被多扣了 10% 的冤枉钱？",
                "why_ask": "考事前预冻结（Reserve）与事后结算（Settle）的两阶段闭环。",
                "opening_line": "完全不会多扣一分钱！安全垫只影响『进门押金』，不影响『出门结账』：",
                "points": [
                    "`billing_ceiling()` 算出来的是事前冻结上限（`reserved_nano_cny`），作用是防止余额不足的请求混进去超支。",
                    "等大模型返回响应后，我们会拿网关返回的真实账单级 `usage`（精确到个位数的 `prompt_tokens` 和 `completion_tokens`）做结算，多冻的押金差额当场释放退回当日可用额度！",
                ],
            },
            {
                "q": "为什么不在后端镜像里把 DeepSeek、Qwen、Llama 各家的 HuggingFace `transformers` 分词器全装上？",
                "why_ask": "考察依赖体积与工程 ROI 判断。",
                "opening_line": "投入产出比极差，而且根本覆盖不完闭源与新模型：",
                "points": [
                    "装齐重型分词依赖会让后端镜像体积暴涨并拖慢启动，且闭源商业模型或明天新发的模型依然拿不到词表。",
                    "『原生词表精确算 + 异构模型校准估算加押金垫 + 事后真实 Usage 精确结账』是最轻量且工程闭环的方案。",
                ],
            },
        ],
        "red_lines": [
            "千万别吹牛说『我的离线分词器能对全世界所有大模型做到零误差精确计数』——大大方方讲清楚 `exact=True` 与 `exact=False + 安全垫 + 事后 Usage 结算` 的配合，反而显得极度老练！",
        ],
    },
    {
        "id": "B8",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P1",
        "title": "B8：结构化受限解码 + 历史工具观察折叠（电子防呆税表 + 保编号卷宗折叠夹）",
        "pr_info": "PR #82 → dev (80b6759)",
        "one_line_soul": "上半场给大模型发「填错格子根本敲不进字」的严格电子税表（遇到不支持的老柜台自动零扣费退押金、记入黑名单并切普通模式，填错还能精准指路重修）；下半场给多轮工具结果装上「最近两轮摊开看、早期旧轮叠成一行摘要且不改轮次号」的防爆卷宗夹！",
        "reassurance": "恭喜你走到第 1 波大结局！B8 是前沿 Agent 团队最看重的两大绝活合体：**上半场管「模型吐出来的 JSON 怎么百发百中」，下半场管「工具查回来的海量资料怎么不把脑子撑爆」**。里面有四个我们在两轮严苛审查里亲手排掉的真坑，随便拎一个出来都能跟面试官聊十分钟！",
        "map_position": "B8 新增了两个王牌底座模块：`structured_output.py`（接管笔记生成、问题改写、记忆提取等所有要 JSON 的地方）和 `context_masking.py`（为第 3 波 B1 多步工具循环提供防爆窗护甲）。到这里，咱们第 1 波 Agent 网关底座就彻底大功告成了！",
        "svg_diagram": """
<svg viewBox="0 0 880 320" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="B8 电子防呆税表与卷宗折叠夹双护盾图">
  <rect x="10" y="10" width="860" height="300" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <text x="28" y="38" fill="#0f6251" font-size="14" font-weight="bold">上半场：complete_structured 三级防呆通关（再也不靠祈祷抠括号了！）</text>
  <rect x="28" y="50" width="248" height="92" rx="10" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="42" y="73" fill="#065f46" font-size="12.2" font-weight="bold">第 1 级 · 严格电子税表 (json_schema)</text>
  <text x="42" y="94" fill="#047857" font-size="11.2">· 服务端按语法锁死键盘，绝不漏逗号</text>
  <text x="42" y="112" fill="#047857" font-size="11.2">· 非空默认值保持原类型，绝不瞎包 null！</text>
  <text x="42" y="130" fill="#047857" font-size="11.2">· 自动剔除 $ref 旁边的多余说明防报错</text>

  <line x1="276" y1="96" x2="318" y2="96" stroke="#d97706" stroke-width="2.2"/>
  <text x="297" y="88" text-anchor="middle" fill="#b45309" font-size="10">老柜台拒收</text>

  <rect x="318" y="50" width="248" height="92" rx="10" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="332" y="73" fill="#1e3a8a" font-size="12.2" font-weight="bold">第 2 级 · 零扣费退押金 + 小本本拉黑</text>
  <text x="332" y="94" fill="#334155" font-size="11.2">· 认准是「不支持税表」的 400 才退押金</text>
  <text x="332" y="112" fill="#334155" font-size="11.2">· 小本本记住该柜台，下次直接走普通 JSON</text>
  <text x="332" y="130" fill="#be123c" font-size="11.2">· 超长等别的 400 绝不傻乎乎重发烧双倍钱！</text>

  <line x1="566" y1="96" x2="608" y2="96" stroke="#dc2626" stroke-width="2.2"/>
  <text x="587" y="88" text-anchor="middle" fill="#be123c" font-size="10">填错范围</text>

  <rect x="608" y="50" width="244" height="92" rx="10" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="622" y="73" fill="#92400e" font-size="12.2" font-weight="bold">第 3 级 · 红框指路重填 (Repair)</text>
  <text x="622" y="94" fill="#78350f" font-size="11.2">· 告诉它具体哪个字段不合格，重填 1 次</text>
  <text x="622" y="112" fill="#78350f" font-size="11.2">· 洗净恶意键名防注入，重填也保住税表</text>
  <text x="622" y="130" fill="#065f46" font-size="11.2" font-weight="bold">✓ 两轮花的 Token 加总记进总回执！</text>

  <line x1="28" y1="162" x2="852" y2="162" stroke="#cbd5e1" stroke-dasharray="5 4"/>

  <text x="28" y="188" fill="#1e3a8a" font-size="14" font-weight="bold">下半场：ObservationMasker 侦探卷宗折叠夹（省 70% 空间且不破缓存！）</text>
  <rect x="28" y="200" width="402" height="98" rx="10" fill="#fff1f2" stroke="#fda4af"/>
  <text x="42" y="223" fill="#be123c" font-size="12.2" font-weight="bold">早期旧轮次（两轮以前查过的厚档案）：叠成摘要条</text>
  <text x="42" y="244" fill="#881337" font-family="monospace" font-size="10.8">[observation_masked round=1 status=ok tool=read_slice</text>
  <text x="42" y="262" fill="#881337" font-family="monospace" font-size="10.8"> tool_call_id=call_r1 refs=CLAIM-1 preview="..."]</text>
  <text x="42" y="284" fill="#be123c" font-size="11.2" font-weight="bold">✓ 保住配对 ID 不报 400！固定写 round=1 不改历史保缓存！</text>

  <text x="446" y="252" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">+</text>

  <rect x="464" y="200" width="388" height="98" rx="10" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="478" y="223" fill="#065f46" font-size="12.2" font-weight="bold">最近两轮（桌上正在看的现场照片）：100% 原样摊开</text>
  <text x="478" y="245" fill="#047857" font-size="11.5">· 刚查出来的工具结果一字不漏，推理细节丝毫不损</text>
  <text x="478" y="265" fill="#047857" font-size="11.5">· 如果旧工具报错了（status=error），留头留尾不瞎催重调</text>
  <text x="478" y="285" fill="#047857" font-size="11.5">· 单次超大返回由 bound_tool_output 严卡字数上限</text>
</svg>
        """,
        "diagram_caption": "一眼看懂 B8：上半场用三级防呆保证结构化 JSON 稳如泰山，下半场用不改轮次号的折叠夹给长上下文瘦身",
        "jargon_dict": [
            ("Constrained Decoding（受限解码 / Strict json_schema）", "人话就是：在服务端直接按你的表格规定**把大模型的键盘按键抠掉一半**——比如当前该填左括号或者该填数字的时候，模型想敲中文字或漏掉逗号根本敲不出来，从物理上保证 100% 是合法 JSON！"),
            ("负向能力缓存（Negative Capability Cache）", "人话就是：「吃一堑长一智小本本」——第一次去某个中转站柜台交严格税表被拒收（400）后，拿小本本记下这个柜台名字，下回再来直接递普通表格，绝不在同一个坑里摔第二次！"),
            ("Context Rot（上下文腐化 / 撑爆失忆）", "人话就是：Agent 调了五六次工具后，聊天记录里塞满了前几轮早就看完的几万字废料，不仅贵得肉疼，还把模型晃花了眼找不到重点。"),
            ("Observation Masking（历史工具观察折叠）", "人话就是：保留最近两步刚查到的工具结果全文，把更早步骤的大段工具原文替换成一行带编号和出处摘要的小纸条，不用额外花钱请模型做总结就能省掉七八成空间！"),
        ],
        "core_triple": {
            "metaphor": "咱把 B8 的两件武器记成**「防呆电子税表」**和**「侦探办案卷宗夹」**：① 以前让模型输出 JSON 就像发一张白纸求它『求求你按格式手抄别写错』，回来还得拿放大镜数花括号；现在直接发**防呆电子税表**（`json_schema`），遇到乡下老柜台不支持电子表，当场无损退回押金、记上小本本切换普通表，万一数字填超标了就用红笔圈出具体哪一格退回重填 1 次（`repair_shots`）；② 侦探连续查案 6 轮，如果把前 6 轮几百页旧档案全摊在桌上，桌子早就塌了！**卷宗折叠夹**（`ObservationMasker`）规定：最近 2 轮刚拿到的高清照片原样摊开，第 1~4 轮的旧档案收进贴着原档案袋编号（`tool_call_id`）的薄信封里，需要重看哪页随时再去档案室调阅！",
            "story": [
                "咱们讲两个我们在写 B8 时被独立审查官当场抓出来、修完后简直拍案叫绝的真故事！",
                "**第一个故事（差点被扣双倍冤枉钱）**：一开始我们写自动降级——先发严格 `json_schema`，如果收到 HTTP 400 报错，就自动降级重发一次普通 `json_object`。看着很美对吧？审查官一看账本直接喊停：『第一，如果人家报 400 不是因为不支持 `json_schema`，而是因为你文章太长超限了（`context_length_exceeded`），你重发第二次照样 400！第二，在咱们的私有账本里，400 报错没有返回 Token 用量会被当成未知状态永久扣掉全额 8000 输出押金，你再发第二次又扣一笔，一单收人家两份钱？！』我们立刻改成了：**精准识别确实是拒绝 `response_format` 的未执行 400 才按 0 元释放押金，并且记入缓存小本本，以后这家中继永远只发 1 次请求！**",
                "**第二个故事（一个斜杠毁掉全部缓存）**：一开始我们在折叠第 1 轮旧工具结果时，顺手写成了 `[observation_masked round=1/3 ...]`（意思是总共 3 轮里的第 1 轮）。审查官一眼揪住：『等 Agent 走到第 4 轮时，第 1 轮那句话岂不是变成了 `round=1/4`？走到第 5 轮变成 `round=1/5`？你每走一步都跑去把历史第 1 轮的字改掉一个数字，第 1 轮往后的云端 Prefix KV-Cache 全部作废重算！』我们啪一下把 `/total_rounds` 删掉，固定只写 `round=1`——从第 4 轮走到第 100 轮，前面叠好的字连一个标点都不再变！",
            ],
            "eng_summary": "记住这句话：B8 通过 `complete_structured` 实现了 OpenAI Strict `json_schema` 编译、显式 schema-400 零消耗释放预留与 LRU 负向缓存降级、以及保语法的字段路径级自修复；并通过 `bound_tool_output` 与固定轮次号的 `ObservationMasker`，在不破坏 `tool_call_id` 协议配对与 Prefix KV-Cache 的前提下根治了多步工具上下文膨胀。",
        },
        "slow_dives": [
            {
                "title": "慢放深挖 1（极高频大坑！）：把 Pydantic 模型转成 OpenAI Strict JSON Schema 时，为什么「有默认值的字段」千万不能改成允许填 `null`？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！只要你真自己写过 OpenAI Strict Mode 编译器，一定踩过这个大坑！",
                    "OpenAI 的严格模式有一条霸王条款：对象里的**每一个字段名都必须写进 `required`（必填列表）里**。这时候你看到代码里有个字段写着 `confidence: float = 0.5`（意思是默认信心值 0.5，原本不在必填列表里）。",
                    "很多人的第一反应是：『既然原本不是必填的，那我把它塞进 `required` 的时候，顺手给它加个允许填 `null`（`anyOf: [number, null]`）吧！』",
                    "**大错特错！** 在 Python 的 Pydantic 里，`confidence: float = 0.5` 的意思是「如果你不传这个键，我默认用 0.5；但如果你传了这个键，**它的值必须是浮点数，绝不允许是 `null`！**」（只有写成 `float | None = None` 才允许是 `null`，而那种字段 Pydantic 自己就已经生成好 `null` 分支了！）。如果你手贱给 `float = 0.5` 包了一层 `null`，大模型在云端高高兴兴合法吐出 `\"confidence\": null`，一回到你本地校验，Pydantic 当场翻脸抛 `ValidationError`！",
                    "所以正确做法是：**进 `required` 时原封不动保留它的非空原类型**，逼着大模型老老实实填一个真数字出来！同时别忘了把 `$ref` 引用节点旁边的 `description / title` 剥干净（OpenAI 严格模式不许 `$ref` 带同级小尾巴），遇到没写类型的 `Any` 直接退回普通 JSON 模式！",
                ],
                "golden_quote": "Pydantic 中带默认值的非空字段（如 float = 0.5）不接受 None 输入；编译 OpenAI Strict Schema 将全属性提入 required 时必须保持其原非空类型，严禁误包 null 分支诱发本地反序列化崩溃。",
            },
            {
                "title": "慢放深挖 2：5 轮以前的工具结果太长了，我直接把那条 `role='tool'` 消息从数组里删掉（`pop`）不是更省地方吗？干嘛非要留个折叠壳子？",
                "spoken_walkthrough": [
                    "这又是一个新手一写就挂的协议铁律！你想啊，历史记录里是成双成对的：前一条 `assistant` 消息里写着『我要调用工具，单号是 `call_r1`』，紧跟着下一条 `role='tool'` 消息写着『单号 `call_r1` 的结果如下……』。",
                    "如果你嫌结果太长，直接把那条 `role='tool'` 消息删没了，只留下前面那条带 `call_r1` 的 `assistant` 消息——发给 OpenAI、DeepSeek 或 Claude 的那一秒，人家网关检查发现『咦？`call_r1` 有去无回，配对断了！』，直接给你弹 **HTTP 400 协议错误**，整个对话当场暴毙！",
                    "而 `ObservationMasker` 留住外壳（`role='tool'` 和 `tool_call_id='call_r1'` 一字不动），只把肚子里几万字的旧内容换成百来字带 `sha256` 和出处编号的小纸条——既省了 98% 的地方，协议配对又完美合法！而且我们还区分了 `status=ok` 和 `status=error`：要是旧工具报错了，专门把头尾报错原因留住，绝不瞎提示模型去原样重调失败的工具！",
                ],
                "golden_quote": "直接删除历史 tool 消息会破坏 assistant.tool_calls 与 tool_call_id 的强制配对契约触发 HTTP 400；原地将旧正文折叠为保留 ID、出处锚点与错误状态的定长摘要，才能兼顾协议合法性与零延迟瘦身。",
            },
        ],
        "tiny_code": {
            "real_files": [
                "server/app/services/structured_output.py",
                "server/app/services/context_masking.py",
                "server/app/services/interview_rewrite.py",
                "server/app/api/v1/memory.py",
            ],
            "intro": "来看 `context_masking.py` 里那段保住配对 ID、保住错误状态、还不破前缀缓存的折叠核心代码：",
            "snippet": """if is_err:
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
            "line_by_line": [
                ("if is_err: ... tail_preview ...", "如果那次工具调用报错了，报错栈真正的死因都在最后几行，所以必须把尾巴 `tail_preview` 一起留住，并叮嘱先改参数别瞎重试！"),
                ("else: ... re-invoke ...", "如果是正常超长文本被叠起来了，告诉模型：万一你后面真需要看具体某几行，随时缩小范围再调一次工具就行（像虚拟内存换页一样！）。"),
                ("round={round_no + 1}（绝不写 /{total_rounds}！）", "最关键的定海神针：第 1 轮永远叫 `round=1`，后面不管再聊多少轮，这行字一个字节都不会变，云端前缀缓存稳如泰山！"),
            ],
        },
        "recite_30s": "在 B8 中，我补齐了受限解码和工具上下文压缩两道护栏：上半场在 `structured_output.py` 封装了 `complete_structured`，把 Pydantic 模型编译成 OpenAI Strict `json_schema`（专门防住了非空默认值误包 `null`、`$ref` 同级属性和无类型 `Any` 的坑）；遇到中继网关明确报 `response_format` 400 拒收时，按零实际消耗释放预冻结押金并记入端点级 LRU 负向缓存自动切 `json_object`；校验不过时支持清洗过注入字符的字段路径级 `repair_shots` 并累加总 `usage`。下半场实现了 `bound_tool_output` 和 `ObservationMasker`，保留最近两轮工具原文，把早期大文本原地折叠成保留 `tool_call_id`、错误状态且固定轮次号 `round=k` 的摘要，既省下大批 Token 又完全不破 Prefix KV-Cache。",
        "followups": [
            {
                "q": "为什么多轮工具压缩你们不调一个小模型去做总结摘要（LLM Summarization），而要用确定性的 Observation Masking？",
                "why_ask": "考前沿 Context Engineering 方案选型（SWE-agent / JetBrains 实证结论）。",
                "opening_line": "确定性观察折叠在工具密集型 Agent 里有三个压倒性优势：零延迟、零摘要幻觉、不破坏前缀缓存：",
                "points": [
                    "调小模型做摘要每步要多等 1~2 秒、多花一份钱，而且小模型很容易把代码行号和精确 ID 抄错产生二阶幻觉。",
                    "工具输出绝大多数是「用完即弃」的中间查询结果，保留 `source_id/path` 锚点折叠后，95% 场景根本不需要再看，剩下 5% 真需要细节时模型带行号重调一次只读工具即可无损拿回原文。",
                ],
            },
            {
                "q": "就算开了 `strict: True` 的 `json_schema` 受限解码，还有可能校验失败需要走 `repair_shots` 重修吗？",
                "why_ask": "考你是不是真懂 CFG 语法约束的能力边界。",
                "opening_line": "完全可能！因为服务端受限解码只保『语法结构合法』，管不了『业务语义范围』和『长度截断』：",
                "points": [
                    "OpenAI Strict 模式不支持 `minLength`、`minimum/maximum` 或自定义跨字段校验器（我们编译时把这些范围约束从线网 Schema 剥离，留在本地 Pydantic 校验）。",
                    "如果模型吐了个空数组违反了本地 `min_length=1`，这时候保留 `strict_format` 走 1 次带字段路径的 `repair_shots` 就能精准修好；但如果是 `finish_reason == 'length'`（Token 耗尽被腰斩），代码直接停止不重修，避免白烧钱。",
                ],
            },
            {
                "q": "如果坏人在外部资料里埋了带换行符和 `<system>` 标签的假字段名，诱导模型输出额外字段触发 `ValidationError`，你们拼修复提示词时会被二阶注入吗？",
                "why_ask": "顶级安全追问！考察错误回显通道的注入防护。",
                "opening_line": "不会！我们在 `format_validation_diagnostics` 里对错误路径 `loc` 和消息做了严格消毒：",
                "points": [
                    "所有从 `ValidationError` 提取出来的字段名都会先用正则剥离控制字符、换行符以及 `<`、`>` 尖括号，并把单段长度截断在 48 字符以内，坏人想借报错信息夹带私货门儿都没有。",
                ],
            },
            {
                "q": "如果调用方传了流式回调 `on_content`，结果第 1 轮 JSON 校验失败触发了第 2 轮重修，前端会不会收到两份拼坏的半截 JSON？",
                "why_ask": "考流式与重试组合时的边界处理。",
                "opening_line": "我们在 `run_structured_completion` 入口处专门拦截缓冲了 `on_content` 回调：",
                "points": [
                    "内部尝试和重修期间绝不往外吐未经校验的半成品字符，只有最终通过 `schema.model_validate_json()` 拿到合法对象后，才把干净的最终文本一次性投递给回调。",
                ],
            },
        ],
        "red_lines": [
            "记住两个诚实细节：① `GuideContent` 因为用了定长元组（对应 JSON Schema 的 `prefixItems`，OpenAI strict 不支持），编译器会自动识别并干净地走 `json_object` + `model_validate_json` 通道；② `repair_shots` 硬上限锁死在最多 2 次，绝不搞死循环重试。",
        ],
    },
]
