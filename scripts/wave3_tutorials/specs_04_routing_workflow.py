"""Wave 3 Tech-Tutor Specs — Track 3-D: Hybrid Routing, Explicit Session Mode & Conditional Workflow (B2, B4, B3)."""
from __future__ import annotations

SPECS_ROUTING_WORKFLOW = [
    {
        "id": "B2",
        "group": "轨道 3-D · 三级混合意图路由与确定性条件工作流",
        "priority": "P1",
        "title": "B2：前后端同读一本字典 + 三级分诊台！混合意图路由与 PG 行锁破案记",
        "meta_note": "PR #110 (8151e41) 共享契约 + B10 真 Flash 实测 · 108 题 Macro-F1 0.9677 vs 旧 0.3206 · 缓存命中 0.05ms",
        "one_line_soul": (
            "用一份双端字节级对齐的 `intent_routing_v1.json`（全量采用引擎无关 ASCII 环视）根治前后端正则分裂，"
            "搭起「0ms 确定性规则 → 真轻量 Flash Strict Schema 分类（配 TTL/LRU 缓存，离线诚实回退 ONNX 原型）→ <0.55 低置信反问澄清」三级分诊台；"
            "旧版 256d 哈希原型报告已归档，第 7 波 B10 在 108 例跨行业盲测集（72 次真 `deepseek-v4-flash` 调用）实测准确率 `97.22% (105/108)`、Macro-F1 `0.9677`（旧基线 `0.3206`）！"
        ),
        "reassurance": (
            "这一讲藏着两个面试王炸故事！第一个是跨语言正则大坑：**同一句中文紧贴英文 `粘贴一份阿里P6岗位JD`，为什么前端 JS 正则能命中，后端 Python 正则却当场瞎掉？**"
            "第二个是数据库锁大坑：**为什么后台写一条审计日志 `DecisionRecord`，竟会被主表 `SELECT ... FOR UPDATE` 死死卡住？换成 `FOR NO KEY UPDATE` 一秒丝滑通关！** 光讲透这两个真实排障故事，面试官就知道你是真刀真枪干过生产的狠人！"
        ),
        "map_position": (
            "横跨前端输入框 `web/src/interview/chat/model.ts:parsePrompt`、后端主链路 `study_chat.py:_resolve_turn_hybrid_routing`、"
            "核心路由器 `intent_router.py` 与观测台决策账本 `DecisionRecord`（`/observatory` 页面直接展示）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 900 270" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="B2 前后端共享契约与三级混合分诊台">
  <rect x="8" y="8" width="884" height="254" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="40" width="205" height="190" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="126" y="68" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">Tier 1 · 急诊绿色通道 (0ms)</text>
  <text x="36" y="96" fill="#334155" font-size="11.5">共享 intent_routing_v1.json</text>
  <text x="36" y="120" fill="#1d4ed8" font-size="11.5" font-weight="bold">ASCII 环视 (?&lt;![A-Za-z0-9_])</text>
  <text x="36" y="144" fill="#334155" font-size="11.5">JS 与 Python 100% 同结果</text>
  <text x="36" y="168" fill="#0f6251" font-size="11.5" font-weight="bold">命中明确指令 → 0 成本直达</text>
  <text x="36" y="192" fill="#64748b" font-size="11">常规技术提问也 0ms 落 coach</text>
  <text x="245" y="135" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="262" y="40" width="235" height="190" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="379" y="68" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">Tier 2 · 专科主治分诊</text>
  <text x="276" y="96" fill="#064e3b" font-size="11.5">口语灰区才唤醒 Tier 2a Flash：</text>
  <text x="276" y="118" fill="#064e3b" font-size="11.5">≤2.8s · ≤120 tokens · Strict Schema</text>
  <text x="276" y="140" fill="#064e3b" font-size="11.5">带 BillingScope + 隔离态熔断透传</text>
  <text x="276" y="166" fill="#0f6251" font-size="11.5" font-weight="bold">LRU 缓存 0.05ms · 离线回退 ONNX 原型</text>
  <text x="276" y="190" fill="#065f46" font-size="11.5" font-weight="bold">108 题真 Flash Macro-F1: 0.9677！</text>
  <text x="513" y="135" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="530" y="40" width="180" height="190" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="620" y="68" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">Tier 3 · 低置信礼貌反问</text>
  <text x="542" y="96" fill="#78350f" font-size="11.5">• 指代不明（“弄下刚才那个”）</text>
  <text x="542" y="120" fill="#78350f" font-size="11.5">• 双工作流犹豫（考试 vs 导入）</text>
  <text x="542" y="146" fill="#b45309" font-size="11.5" font-weight="bold">给 2~3 个明确选项请用户挑</text>
  <text x="542" y="172" fill="#be123c" font-size="11" font-weight="bold">技术权衡题绝不误触反问！</text>
  <text x="724" y="135" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="740" y="40" width="136" height="190" rx="12" fill="#f5f3ff" stroke="#c4b5fd"/>
  <text x="808" y="68" text-anchor="middle" fill="#5b21b6" font-size="13" font-weight="bold">🧭 决策账本</text>
  <text x="750" y="98" fill="#4c1d95" font-size="11">DecisionRecord</text>
  <text x="750" y="122" fill="#4c1d95" font-size="11">独立短事务落表</text>
  <text x="750" y="146" fill="#4c1d95" font-size="11">FOR NO KEY UPDATE</text>
  <text x="750" y="170" fill="#5b21b6" font-size="11" font-weight="bold">观测台一键点开审计</text>
</svg>""",
        "diagram_caption": "图注：旧 40 题哈希原型报告已归档至 archive_v1_synthetic/routing-b2-hybrid-20261202.json；108 题跨行业真 Flash 实测见 docs/benchmarks/routing-b10-live-20261207.json（Macro-F1: 0.3206 → 0.9677）。",
        "jargon_dict": [
            ("Shared Contract Fixture（前后端共享意图夹具）", "前后端不再各写一堆正则互相抄错，而是共同读取同一份 `intent_routing_v1.json`，单测强制校验双端文件 SHA-256 一字不差。"),
            ("JS vs Python `\\b` Word Boundary Split（跨语言词边界分叉）", "JavaScript 正则里汉字不算单词字符（`岗位JD` 之间有 `\\b`），而 Python 3 默认把汉字也当成单词字符（`岗位JD` 之间没有 `\\b`）！改用 `(?<![A-Za-z0-9_])JD(?![A-Za-z0-9_])` 才让两边彻底统一。"),
            ("Clarification Gate（低置信度澄清门控）", "当把握不到 0.55 或用户同时纠结两个系统功能时，严禁瞎猜乱弹面板，而是礼貌给出一句二选一/三选一反问。"),
            ("PostgreSQL `FOR NO KEY UPDATE`", "比 `FOR UPDATE` 更精细的行级互斥锁：既能像互斥锁一样拦住并发修改，又不会误伤子表外键插入（`FOR KEY SHARE`）！"),
        ],
        "core_triple": {
            "metaphor": (
                "把意图路由想成三甲医院门诊大厅的分诊台：骨折流血的明确患者（比如用户直接说「帮我组一套考试试卷」）走 Tier 1 急诊通道，0 秒直奔考场，不用花挂号费找主任看；"
                "描述口语化、症状不典型的患者（比如「我写了个调度器想在二面吹出彩」）请 Tier 2 专科小模型花 1 秒钟快速归类到「简历项目打磨科」；"
                "而只丢下一句「帮我弄一下刚才那个」说不清哪疼的患者，Tier 3 护士绝不抓阄乱开药，而是微笑着问一句：「您是想做概念精讲、作答挑刺，还是进入模拟面试？」"
            ),
            "story": [
                "改造前，前端 `model.ts` 和后端 `study_chat.py` 各维护一套手写正则：用户换句大白话「刚跟快手考官聊完，把被问到的三道题收进库里沉淀下」，两边正则全漏，直接当成普通闲聊解释了（口语长尾子集旧版 F1 惨跌到 0.00）！",
                "更绝的是我们在实现 B2 审查中连破两桩奇案：第一桩是 `\\bJD\\b` 在中文紧挨英文时 JS 命中、Python 漏判；第二桩是写 `DecisionRecord` 审计表时，因为主会话刚跑过 `SELECT workspaces.id FOR UPDATE`，PG 外键检查需要拿 `workspaces` 的 `FOR KEY SHARE` 共享锁，结果被 `FOR UPDATE` 死死堵住！把 `workspace_lock` 升级成 `FOR NO KEY UPDATE` 后，测试从卡死瞬间变成 10 秒全绿！",
                "第 7 波 B10 彻底删除 `embed_text_256` 哈希向量并接入真 `deepseek-v4-flash` Strict Schema 路由与 TTL/LRU 缓存，在 108 题跨行业盲测集上准确率达 `97.22% (105/108)`、Macro-F1 从 `0.3206` 跃升至 `0.9677`、口语长尾 `100%`、缓存命中 P50 `0.05ms`，并诚实披露 3 例技术权衡负例误判（`B89/B92/B98`）！",
            ],
            "eng_summary": (
                "记住这句话：高性价比意图路由的标准范式是「高频确定性规则 0ms 兜底 + 灰区有界小模型结构化精排 + 低置信度反问防乱猜」，"
                "辅以跨语言共享契约单测与非阻塞审计落库。"
            ),
        },
        "slow_dives": [
            {
                "title": "慢放 1：为什么「写操作时不知道是先更新数据库还是先删缓存？」这种犹豫句，绝对不能触发多意图反问门控？",
                "spoken_walkthrough": [
                    "注意啊，这是意图路由器最容易犯傻的地方！如果只看句子里有没有「不知道是先 A 还是先 B」，候选人问任何架构方案对比题（先更库还是先删缓存、用 Raft 还是 Paxos）都会被路由器当成「意图模糊」，强行弹窗问你「你想组卷考试还是导入面经？」——用户体验当场灾难！",
                    "所以在 `_detect_multi_workflow_conflict` 里我们立下双条件铁律：不仅要有犹豫句式，还必须**同时命中至少 2 个不同的 InterviewBuddy 产品工作流概念线索**（比如一边提了「组卷考试」，另一边提了「导入面经」）。纯技术权衡题命中的产品工作流数为 0，稳稳直通技术教练！",
                ],
                "golden_quote": "多意图歧义检测必须锚定在「产品动作空间（Action Space）」内的多工作流竞争，绝不能仅凭自然语言连词拦截用户的领域技术比较提问。",
            },
            {
                "title": "慢放 2：细讲 PostgreSQL 里 `FOR UPDATE` 为什么会卡死子表 `INSERT`，以及 `FOR NO KEY UPDATE` 怎么破局？",
                "spoken_walkthrough": [
                    "咱慢动作回放一下数据库内核发生了什么：`decision_records` 表有一个外键 `workspace_id REFERENCES workspaces(id)`。当你往子表 `INSERT` 一行数据时，PG 必须确认父表那一行 `workspace` 此刻没被人删掉或改掉主键 `id`，所以 PG 会在父表那一行上申请一把极轻的 `FOR KEY SHARE` 锁。",
                    "偏偏旧代码里 `workspace_lock` 写的是 `SELECT id FROM workspaces WHERE id = :id FOR UPDATE`——`FOR UPDATE` 意思是「我连主键都有可能改！」，因此它会霸道地排斥一切 `FOR KEY SHARE`！只要外层事务还没提交，另一个连接一插子表立刻卡死等锁！",
                    "换成 `FOR NO KEY UPDATE` 后：两个并发请求抢 `workspace_lock` 时依然严格互斥排队（保护并发安全分毫不差），但因为声明了「我不改主键列」，子表外键检查的 `FOR KEY SHARE` 直接绿灯秒过！",
                ],
                "golden_quote": "在用父表行锁做业务级并发串行化且不修改主键列时，永远优先用 PostgreSQL `FOR NO KEY UPDATE` 替代 `FOR UPDATE`，避免阻塞所有关联子表的外键插入。",
            },
        ],
        "tiny_code": {
            "real_files": [
                "web/src/interview/chat/intent_routing_v1.json",
                "server/app/ai/harness/routing/",
                "docs/benchmarks/routing-b10-live-20261207.json",
            ],
            "intro": "看 `intent_router.py` 按需触发有界 Tier-2a Flash 结构化分类并守护安全隔离闸门的核心片段：",
            "snippet": """if effective_flash_cfg and effective_flash_cfg.get("api_key") and effective_flash_cfg.get("model"):
    effective_scope = billing_scope or BillingScope(workspace_id, f"intent_router:{uuid4().hex[:12]}")
    try:
        structured = await asyncio.wait_for(
            AgentAdapter().complete_structured(
                prompt_messages(FLASH_INTENT_ROUTER_SYSTEM, clean_q[:600]),
                FlashIntentClassification, cfg={**effective_flash_cfg, "output_limit": 120},
                repair_shots=0, timeout=2.8, stream=False,
                billing_scope=effective_scope, prompt_bundle="study_chat.intent_router",
            ), timeout=3.2,
        )
    except BudgetPolicyError as exc:
        if exc.code == "RECOVERY_QUARANTINED":
            raise""",
            "line_by_line": [
                ("output_limit: 120, repair_shots: 0, timeout: 2.8", "严格卡死 120 个输出 Token 和 2.8 秒超时，分诊台绝不喧宾夺主拖慢首字！"),
                ("billing_scope=effective_scope, prompt_bundle=...", "每一分路由 Token 花费都纳入工作区预留-结算账本与 D4 指纹审计。"),
                ("if exc.code == 'RECOVERY_QUARANTINED': raise", "遇到灾难恢复隔离态严格 fail-closed 拒止，普通网络波动则优雅降级至本地校准原型。"),
            ],
        },
        "recite_30s": (
            "为解决前后端意图正则漂移与长尾口语漏判，我落地了共享契约与三级混合路由器。首先抽离双端字节级一致的 `intent_routing_v1.json`，"
            "用 ASCII 负向环视消除 JS 与 Python 的 Unicode 词边界分叉，覆盖 0ms 确定性高频规则；其次对口语灰区调用带 TTL/LRU 缓存（命中 0.05ms）的真轻量 Flash Strict Schema 分类器（彻底删除旧哈希向量，离线诚实回退 ONNX 原型并标注）；"
            "最后对低于 0.55 的指代不明或多工作流竞争请求触发澄清反问。在 108 例跨行业真模型盲测中 Macro-F1 从 0.3206 提升至 0.9677（准确率 97.22%），每次决策落库 `DecisionRecord` 供观测台审计。"
        ),
        "followups": [
            {
                "q": "前端未手动锁角色时默认传 `agent_role='coach'`，怎么防止它把后端 Tier 2 识别出的角色盖掉？",
                "why_ask": "考察前后端默认值语义冲突处理。",
                "opening_line": "后端将未带 `/coach` 显式斜杠指令的 `'coach'` 视为「未锁定默认态（Unpinned Default）」，允许高置信度（≥0.60）Tier 2 决策接管角色。",
                "points": [
                    "一旦用户手动锁定了 `interviewer`、`resume`、`analyst` 等特定角色，则严格尊重用户选择不越俎代庖。",
                ],
            },
            {
                "q": "你怎么保证评测报告里的 0.9677 不是靠本地关键词或原句抄袭刷出来的？",
                "why_ask": "考察评测防泄漏（Data Leakage）纪律与真模型验证。",
                "opening_line": "旧版 40 题报告（Flash 调用为 0、靠 256d 哈希原型）已归档下线；当前 108 题跨行业盲测中 72 道灰区题全部由真实 `deepseek-v4-flash` 在线分类，且单测强制校验与规则/原型零重合。",
                "points": [
                    "并诚实保留了 3 例真实边界误判（`B89/B92/B98`，`coach:why` 与 `coach:explain` 细粒度混淆），完全没有为刷满分去凑规则。",
                ],
            },
            {
                "q": "为什么普通技术提问（如「什么是 Raft」）不去调 Tier 2a Flash 模型分类？",
                "why_ask": "考察延迟与成本控制意识。",
                "opening_line": "通过 0.2ms 的本地原型预筛，与产品工作流无关的纯技术提问直接走默认 `coach:explain` 通道，省去一次 300~800ms 的串行网络往返。",
                "points": [
                    "只有本地预筛发现落在产品工作流口语灰区 `[0.28, 0.78)` 时才唤醒远端 Flash 分类器，把好钢花在刀刃上。",
                ],
            },
        ],
        "red_lines": [
            "旧版 40 题哈希原型报告（`archive_v1_synthetic/routing-b2-hybrid-20261202.json`）已归档；当前生产已于 B10 删除 `embed_text_256`，真 Flash 108 题盲测结果见 `docs/benchmarks/routing-b10-live-20261207.json`（冷调用 P50 `1210.09ms`、缓存命中 `0.05ms`，诚实标注 3 例 `technical_negative` 细粒度混淆）。",
        ],
    },
    {
        "id": "B4",
        "group": "轨道 3-D · 三级混合意图路由与确定性条件工作流",
        "priority": "P2",
        "title": "B4：说句「我解释下思路」就被踢出考场？显式会话模式 `active_mode` 治理",
        "meta_note": "PR #111 (fd349f1) · StudySession.active_mode & 20261202_b4_session_active_mode.sql",
        "one_line_soul": (
            "在 `study_sessions` 表新增带检查约束的显式 `active_mode`（`free | interview | mock | project`）状态列，"
            "彻底废除靠猜「这句话里含不含『解释/暂停』二字」来维持面试态的脆弱正则粘性，"
            "让候选人在追问中正常解释方案或反问题意稳如泰山，退出模式一律走显式按钮或高精度锚定口令！"
        ),
        "reassurance": (
            "这一讲虽然代码量精悍，但特别能引起面试官共鸣——几乎所有做过多轮对话机器人的团队早期都踩过「用关键词猜测会话状态」的坑！"
            "把它和下一讲 B3 串起来讲，就是标准的「从脆弱启发式脚本进化到持久化有限状态机（FSM）」架构升级范本。"
        ),
        "map_position": (
            "持久化于 PostgreSQL `study_sessions.active_mode` 列（含幂等迁移 `20261202_b4_session_active_mode.sql`），"
            "由 `api/v1/study_chat.py`（`edit` / `edit_interview_workflow` / `send`）统一维护，并在前端顶部渲染 `ConditionalWorkflowBanner` 状态栏。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 235" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="B4 显式会话模式状态转移图">
  <rect x="8" y="8" width="864" height="219" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="30" y="72" width="175" height="90" rx="45" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="117" y="112" text-anchor="middle" fill="#1e3a8a" font-size="14" font-weight="bold">free（自由教练）</text>
  <text x="117" y="136" text-anchor="middle" fill="#64748b" font-size="11.5">默认初始态</text>
  <text x="242" y="92" text-anchor="middle" fill="#0f6251" font-size="12" font-weight="bold">发起面试 / mock ──➜</text>
  <text x="242" y="144" text-anchor="middle" fill="#be123c" font-size="12" font-weight="bold">⬅── 点[退出] / 显式退出令</text>
  <rect x="282" y="32" width="275" height="170" rx="14" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="419" y="62" text-anchor="middle" fill="#065f46" font-size="14" font-weight="bold">interview / mock / project</text>
  <text x="298" y="92" fill="#064e3b" font-size="12">✅ “我解释一下刚才的思路” → 保持不退！</text>
  <text x="298" y="118" fill="#064e3b" font-size="12">✅ “并发翻倍怎么理解题意？” → 保持不退！</text>
  <text x="298" y="144" fill="#064e3b" font-size="12">✅ “这里先暂停思考两秒” → 保持不退！</text>
  <text x="298" y="176" fill="#0f6251" font-size="11.5" font-weight="bold">DB 级 CHECK 约束 + 刷新页面不丢模式</text>
  <rect x="595" y="54" width="252" height="126" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="721" y="82" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">🛡️ 事务安全关键细节</text>
  <text x="608" y="110" fill="#78350f" font-size="11.5">active_mode 变更置于全部 404/409</text>
  <text x="608" y="132" fill="#78350f" font-size="11.5">权限校验通过之后，防止异常请求</text>
  <text x="608" y="154" fill="#b45309" font-size="11.5" font-weight="bold">弄脏 ORM 会话引发 StaleDataError！</text>
</svg>""",
        "diagram_caption": "图注：UI 右上角提供显式「退出面试态 / 退出项目态」按钮（PATCH /study/sessions/{id}），状态一目了然。",
        "jargon_dict": [
            ("Implicit Regex Stickiness（隐式正则粘性反模式）", "旧代码不存当前会话处于什么模式，每次去翻上一条消息是不是面试官，再拿 `not re.search(r'结束|暂停|解释')` 猜你退没退——一说「我解释下思路」当场误判退群！"),
            ("Explicit Session State（显式会话状态机）", "把当前会话模式堂堂正正存进 `study_sessions.active_mode` 字段，进门挂牌、出门摘牌，中间聊什么词都不会误摘牌。"),
            ("Anchored Exit Command（全句锚定退出口令）", "`EXPLICIT_MODE_EXIT_RE` 用 `^...$` 锁死整句意图（如「退出面试模式」「回到自由对话」「/coach」），杜绝句子中间擦边词误触发。"),
        ],
        "core_triple": {
            "metaphor": (
                "以前模拟面试间没有门锁：保安站在门口听屋里说话，只要听到屋里有人吐出「解释」或者「暂停」两个字，不管三七二十一冲进去把考桌一掀说「面试结束！」——"
                "候选人哭笑不得：「考官大哥，我是说『我来解释一下为什么这里不能暂停消费者线程』啊！」"
                "现在我们在门上装了正式的电子状态牌（`active_mode`）：只有按墙上的「退出面试态」开关，或者对着门禁清楚喊口令「退出面试模式」，门才会打开！"
            ),
            "story": [
                "旧版 `study_chat.py:291` 写着 `not re.search(r'结束|暂停|直接讲|解释|不练|stop|pause|explain', question, re.I)`。技术面试里候选人十句有八句会说「我解释下这个架构」「how to explain...」，结果聊到第二轮面试官突然失忆变回温柔讲师开始长篇大论讲答案！",
                "我们在落库 `active_mode` 时还顺手踩平了一个经典的 SQLAlchemy ORM 陷阱：如果在一个请求刚进 `api.send` 还没做完项目归属 404 校验时就提前改了 `row.active_mode`，一旦后面抛 404 且外层测试顺手级联删了那个工作区，`commit()` 刷盘就会报 `StaleDataError: expected to update 1 row(s); 0 were matched`。把状态赋值严格放在所有前置校验通过之后，干净利落！",
            ],
            "eng_summary": (
                "记住这句话：多轮对话的业务模式（Mode）属于一等公民状态，必须持久化为数据库显式字段并由确定性事件驱动转移，绝不能靠扫描自然语言子串猜测状态延续。"
            ),
        },
        "slow_dives": [
            {
                "title": "慢放 1：用户在 `mock` 完整模拟面试跑着的时候点了顶部横幅的「退出面试态」，底层工作流状态怎么协同？",
                "spoken_walkthrough": [
                    "如果只把 `row.active_mode` 改成 `'free'`，而 `row.context['interview_workflow']['status']` 还停留在 `'running'`，下次刷新页面岂不是一个说退出了、一个说还在跑，左右互搏？",
                    "所以在 `PATCH /study/sessions/{id}` 处理 `active_mode='free'` 时，我们在同一个行锁事务里检查 `interview_workflow`：如果它正处于 `'running'`，自动将其原子置为 `'paused'` 并自增 `revision + 1`！这样你退回自由对话问完一个知识点后，随时还能点「继续面试」无缝接上刚才的进度。",
                ],
                "golden_quote": "当外层会话模式与内层工作流状态存在耦合不变量时，必须在同一个数据库行锁事务内同步完成协同降级（暂停并递增版本号），杜绝双状态源分裂。",
            },
        ],
        "tiny_code": {
            "real_files": [
                "server/app/models/study_chat.py",
                "server/app/services/conditional_workflow.py",
                "server/app/api/v1/study_chat.py",
            ],
            "intro": "看 `conditional_workflow.py` 用显式状态替代脆弱正则粘性的转移函数：",
            "snippet": """def resolve_session_mode_on_send(current_mode, *, explicit_action, agent_role, project_id, has_running_mock_workflow, content, inferred_teaching_action):
    if has_running_mock_workflow:
        return "mock"
    if is_explicit_mode_exit(content):
        return "free"
    if explicit_action == "interview" or agent_role == "interviewer" or inferred_teaching_action == "interview":
        return "interview"
    if explicit_action in ("project", "improve") or (project_id is not None and agent_role == "resume"):
        return "project"
    return current_mode if current_mode in ("interview", "project") else "free" """,
            "line_by_line": [
                ("if has_running_mock_workflow: return 'mock'", "有正在运行的六阶段模拟面试，最高优先级锁在 `mock` 态。"),
                ("if is_explicit_mode_exit(content): return 'free'", "只有整句匹配锚定退出口令才切回自由态，普通句子里的“解释”绝不误伤！"),
                ("return current_mode if current_mode in ('interview', 'project') else 'free'", "未发退出令时稳稳保持面试态或项目深挖态！"),
            ],
        },
        "recite_30s": (
            "针对原先模拟面试靠扫描上一轮角色与排除「解释/暂停」关键词维持粘性、极易被候选人正常表述误伤退出的问题，"
            "我在 B4 为 `StudySession` 增加了带数据库 CHECK 约束的 `active_mode` 字段（涵盖 `free`、`interview`、`mock`、`project` 四态）及幂等 SQL 迁移。"
            "模式进入与退出统一由工作流生命周期、`PATCH` 接口（联动顶部横幅一键退出并自动暂停运行中工作流）或全句锚定退出口令驱动，彻底消除了多轮追问中途意外掉出考官角色的问题。"
        ),
        "followups": [
            {
                "q": "加新列 `active_mode` 时，存量老会话在数据库里的值怎么处理？双轨建表迁移怎么防漏？",
                "why_ask": "考察数据库平滑演进与 F5 双轨制纪律。",
                "opening_line": "我们在 ORM `StudySession` 和幂等 SQL 迁移 `20261202_b4_session_active_mode.sql` 中同步声明了 `NOT NULL DEFAULT 'free'` 与 `pg_constraint` 幂等检查。",
                "points": [
                    "无论是全新测试库跑 `Base.metadata.create_all` 还是已有生产库跑 `migrate.py`，存量老会话均无缝回填 `'free'`，零停机兼容。",
                ],
            },
            {
                "q": "如果用户在 `interview` 模式下突然点面板切去「组卷考试（`agent_role='exam'`）」或「能力快照（`analyst`）」呢？",
                "why_ask": "考察跨功能切换时的边界覆盖。",
                "opening_line": "`resolve_session_mode_on_send` 检测到显式非面试面板角色（`exam` / `analyst` / `collect`）时会自动切回 `'free'`，不会让考官人设卡在组卷面板里。",
                "points": [
                    "所有边界转移均为无副作用纯函数，单测可 100% 穷举验证。",
                ],
            },
            {
                "q": "为什么不让大模型每轮输出一个 JSON 字段 `next_mode` 来决定切不切模式？",
                "why_ask": "考察架构控制权边界意识。",
                "opening_line": "把会话状态机控制权交给概率性 LLM 既浪费输出 Token，又会因幻觉随机把用户踢出面试态；确定性状态转移在服务端 0ms 完成且 100% 可预测。",
                "points": [
                    "这也是我们全系统一贯的铁律：LLM 负责生成高质量教学内容，确定性代码负责掌管状态与权限边界。",
                ],
            },
        ],
        "red_lines": [
            "`active_mode` 管理的是当前对话会话的交互模式，本身不产生任何评分或能力画像变更；模拟面试中的表现依然严格作为练习记录（Formative Practice）保存。",
        ],
    },
    {
        "id": "B3",
        "group": "轨道 3-D · 三级混合意图路由与确定性条件工作流",
        "priority": "P1",
        "title": "B3：答浅了追问、卡壳了递梯子、答透了提前通关！确定性信号驱动的条件状态图",
        "meta_note": "PR #111 (fd349f1) · conditional_workflow.py & ConditionalWorkflowBanner.tsx · Figma Node 72:171",
        "one_line_soul": (
            "把死板推格子的 6 步模拟面试与项目代码深挖，双双升级为「确定性信号评估器驱动的条件状态图」："
            "模拟面试自动分流「题意澄清保持 / 降级脚手架提示(≤1次) / 缺机制定向追问(≤2轮) / 提前收敛复盘 / 达标推进」五条分支；"
            "项目深挖按源码证据量自动调度「入口符号定位 → 调用链追踪 → 短板补强 / STAR 答辩合成」，全程严守乐观锁与「LLM 绝不直写状态」红线！"
        ),
        "reassurance": (
            "这就是整个第 3 波的压轴收官之作！面试官经常问：「LangGraph 那种有环条件工作流（Conditional State Graph），自己用 Python 怎么落地才既不死循环、又不被大模型乱改状态？」"
            "你直接拿 B3 回答：**把节点跳转条件写成 100% 可单测的确定性信号函数，给追问分支设死 `≤2` 轮计数器防死循环，状态主本只认 `expected_revision` 乐观锁更新，前端顶部横幅实时亮出当前分支码（比如 `GAP -> PROBE (rev=4)`）！**"
        ),
        "map_position": (
            "后端核心在 `conditional_workflow.py`、`mock_interview.py:live_conditional_state` 与 `interview_workflow.py:change_workflow`；"
            "前端在 `ConditionalWorkflowBanner.tsx`（还原 Figma Node `72:171` 双变体 `MockAdaptive` 与 `ProjectSubagent`）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 900 285" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="B3 确定性信号驱动双条件状态图">
  <rect x="8" y="8" width="884" height="269" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="34" width="415" height="218" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="231" y="60" text-anchor="middle" fill="#1e3a8a" font-size="14" font-weight="bold">🎯 状态图 A · MockAdaptive 模拟面试五分支</text>
  <text x="38" y="88" fill="#334155" font-size="11.5">输入信号：字数 | 反问题意? | 卡壳求助? | 机制原语数 | 权衡边界</text>
  <text x="38" y="114" fill="#1d4ed8" font-size="12" font-weight="bold">├─ CLARIFY → HOLD：反问规模约束，解答前提后保持本阶段重答</text>
  <text x="38" y="138" fill="#b45309" font-size="12" font-weight="bold">├─ STUCK → HINT (≤1次)：卡壳给方向性脚手架，不直接剧透答案</text>
  <text x="38" y="162" fill="#be123c" font-size="12" font-weight="bold">├─ GAP → PROBE (≤2轮)：缺机制/权衡，留在本阶段定向深挖追问</text>
  <text x="38" y="186" fill="#5b21b6" font-size="12" font-weight="bold">├─ STRONG → REPORT：多阶段证据扎实，解锁 converge 直奔复盘</text>
  <text x="38" y="210" fill="#065f46" font-size="12" font-weight="bold">└─ PASS → ADVANCE：机制与权衡齐备，过关推进下一阶段</text>
  <text x="38" y="236" fill="#64748b" font-size="11">乐观锁 expected_revision 防多窗口并发篡改，LLM 零写状态权限！</text>
  <rect x="461" y="34" width="415" height="218" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="668" y="60" text-anchor="middle" fill="#065f46" font-size="14" font-weight="bold">🔍 状态图 B · ProjectSubagent 代码深挖四分支</text>
  <text x="475" y="88" fill="#064e3b" font-size="11.5">输入信号：project_id | project_code 切片数 | scope_gap | 调用链意图</text>
  <text x="475" y="116" fill="#065f46" font-size="12" font-weight="bold">1. NO_REPO → BIND：未绑仓库，严禁伪造源码观察结论</text>
  <text x="475" y="142" fill="#065f46" font-size="12" font-weight="bold">2. INIT → LOCATE_SYMBOLS：0 代码片，指示只读工具搜入口符号</text>
  <text x="475" y="168" fill="#065f46" font-size="12" font-weight="bold">3. SPAN → TRACE_CHAIN：顺上下游追踪调用链并核验文件行号</text>
  <text x="475" y="194" fill="#065f46" font-size="12" font-weight="bold">4. VERIFIED → STAR_DEFENSE / REMEDIATE：合成答辩或补强</text>
  <text x="475" y="228" fill="#0f6251" font-size="11.5" font-weight="bold">Figma 72:171 ConditionalWorkflowBanner 实时展示分支与 rev！</text>
</svg>""",
        "diagram_caption": "图注：同阶段追问补答通过 `live_conditional_state` 从已保存回合派生，保持 `context.interview_workflow` 乐观锁纯净性。",
        "jargon_dict": [
            ("Deterministic-Signal Conditional Graph（确定性信号条件状态图）", "节点之间不再只有一条死路「1→2→3→4→5→6」，而是加了带上限的回环（追问/提示）和捷径（提前收敛），且扳道工是 100% 确定性的代码评估器而非大模型拍脑袋。"),
            ("Bounded Loop Cap（有界回环上限）", "同阶段追问最多 `MAX_STAGE_FOLLOWUPS = 2` 轮、脚手架提示最多 `MAX_STAGE_HINTS = 1` 次，从数学上保证状态图一定有穷终止（DAG/有界图），绝不把候选人困在同一题死循环。"),
            ("Optimistic Concurrency Control（`expected_revision` 乐观锁）", "每次推进工作流都必须带上你手里看到的版本号 `expected_revision`；如果另一个浏览器窗口已经往前走了一步，版本号对不上立刻返回 `409 Conflict` 防覆盖。"),
            ("Derived Stage State（消息流派生阶段态）", "不在每次发消息时直接涂改工作流主配置，而是把当轮信号封存在消息 `workflow` 绑定里，由 `live_conditional_state(run, messages)` 实时派生，既支持同阶段多轮补答，又保证主状态快照纯净。"),
        ],
        "core_triple": {
            "metaphor": (
                "把旧版 6 步模拟面试想成商场里的自动扶梯：不管你上一层楼的题是交了白卷、反问了一句题目条件，还是只说了句「加个缓存」没讲清怎么防雪崩，扶梯都冷冰冰把你往下一层推。"
                "升级后的 B3 就像真人资深主考官：你反问题意规模，他先给你交底再让你答（`CLARIFY -> HOLD`）；你卡壳说没思路，他递给你一级台阶提示（`STUCK -> HINT`）；"
                "你只答了表面没讲锁和权衡，他盯着追问最多两轮（`GAP -> PROBE`）；等你前几关全都对答如流、机制与权衡拉满，他点头一笑：「实力很稳，直接进最终复盘（`STRONG -> REPORT`）！」"
            ),
            "story": [
                "我们在把 B3 接入原有 `mock_interview.py` 时，碰上了一个极精彩的架构契约考验：原有单测 `test_advance_requires_real_answer_and_completed_feedback` 有一条铁律断言——用户只发 `mock_answer` 聊天消息、没调 `PATCH /interview-workflow` 时，`session.context['interview_workflow']` 字典必须一字不改！",
                "为什么原测试这么严？因为这是为了捍卫「聊天接口不越权篡改工作流主进度版本」！如果我们在 `api.send` 里直接去改 `row.context['interview_workflow']`，立刻违反这条契约！",
                "我们灵机一动，采用 Event-Sourced 思想：把当轮评估出的 `conditional_state` 随消息不可变绑定落库，通过 `mock_interview.live_conditional_state(run, messages)` 按 `(run_id, step, step_revision)` 边界实时聚合派生并暴露在会话详情顶层 `conditional_workflow` 字段——结果原有 7 项严苛单测一字不改全绿通过，同阶段多轮追问补答也丝滑打通！",
            ],
            "eng_summary": (
                "记住这句话：高质量 Agent 工作流要把「结构确定性（有界回环、乐观锁版本推进、事件溯源派生状态）」握在代码手里，"
                "把「表达灵活性（围绕具体分支指令生成针对性追问或提示话术）」交给大模型。"
            ),
        },
        "slow_dives": [
            {
                "title": "慢放 1：同阶段允许追问补答两次后，最终第 6 步生成复盘报告（`mock_report`）时，怎么保证引用的原答不串台？",
                "spoken_walkthrough": [
                    "问得太犀利了！你想想，以前一个阶段只有 1 问 1 答；现在第 3 阶段候选人先反问了一句，又浅答了一版，被追问后第 3 次答出了完整的 `租约 + fencing token` 方案，这时候点「进入下一环节」，复盘报告该认哪份答案？",
                    "看 `mock_interview.progress(run, messages)` 的精妙设计：`answers[-1]` 自动锚定当前 `(run_id, step, step_revision)` 下的**最新一轮有效作答**与配对完成的 `feedback`（校验 `m.request_id == answer.request_id and m.id > answer.id`），在 `advance` 时将该组经过完整深挖后的 `(answer_message_id, feedback_message_id)` 记入 `accepted_answers`，复盘报告只取已验收证据，分毫不乱！",
                ],
                "golden_quote": "当线性阶段扩展为有界自环时，必须以 `(run_id, step, step_revision)` 作用域内的最终完成回合作为阶段提交快照，保证下游复盘证据链唯一确定。",
            },
            {
                "title": "慢放 2：项目深挖 `ProjectSubagent` 为什么要分「定位入口符号 → 追踪调用链 → 合成 STAR 答辩」这么多状态，直接把搜到的代码全塞进去不行吗？",
                "spoken_walkthrough": [
                    "回想一下用户绑定新项目刚进会话、或者问了一句「追踪从 API 到 Worker 的调用链」但首轮关键词预取只拿到 1 个文件甚至 0 个文件时的场景：",
                    "如果提示词不分状态一刀切让模型「直接总结项目 STAR 亮点」，模型手里没代码就会顺嘴胡编文件名和架构！",
                    "通过 `evaluate_project_subagent_signals` 算清手头到底有几段 `project_code`、有没有 `scope_gap`：0 段代码时切 `LOCATE_ENTRY_SYMBOLS` 强令先调只读工具找真实文件行号；单文件问链路时切 `TRACE_CALL_CHAIN` 强令补查下游被调函数；证据齐备才进 `SYNTHESIZE_STAR_DEFENSE`，且全程严禁把「仓库里存在某段代码（`repository_observation`）」等同于「这一定是候选人亲手写的个人贡献（`user_statement`）」！",
                ],
                "golden_quote": "按手头真实证据密度（Evidence Density）动态切换子代理指令状态，是消除无米之炊式代码幻觉与归因越界的最有效手段。",
            },
        ],
        "tiny_code": {
            "real_files": [
                "server/app/ai/harness/workflow/",
                "server/app/domains/study/mock_interview.py",
                "web/src/interview/chat/ConditionalWorkflowBanner.tsx",
            ],
            "intro": "看 `mock_interview.py` 在保持原有阶段门禁的同时放行有界同阶段补答的守卫代码：",
            "snippet": """cs = live_conditional_state(run, messages)
can_reanswer_same_stage = (
    state["phase"] == "ready"
    and bool(cs.get("allow_same_stage_reanswer"))
    and int(cs.get("followup_count", 0)) <= 2
)
if state["phase"] != "answer" and not can_reanswer_same_stage:
    reject("请先等待本环节提问完成，再提交回答。", "Wait for the stage question before answering.")""",
            "line_by_line": [
                ("cs = live_conditional_state(run, messages)", "从当前阶段已落库的消息绑定中派生出最新的条件分支状态。"),
                ("bool(cs.get('allow_same_stage_reanswer'))", "只有处于「澄清保持 / 脚手架提示 / 定向追问」分支时才允许同阶段继续补答。"),
                ("int(cs.get('followup_count', 0)) <= 2", "硬上限卡死最多追问两轮，杜绝无限纠缠死循环！"),
                ("if state['phase'] != 'answer' and not can_reanswer_same_stage:", "其余非法时机一律 409 拦截，完整保留原有阶段门禁刚性！"),
            ],
        },
        "recite_30s": (
            "在 B3 中，我将原本固定 6 步线性推进的模拟面试与项目代码深挖升级为确定性信号驱动的条件状态图，并在 Figma 设计落地了 `ConditionalWorkflowBanner`。"
            "模拟面试侧通过纯函数提取字数、题意反问、卡壳求助、机制原语数与权衡边界信号，自动路由至澄清保持、降级提示（≤1次）、定向追问（≤2轮）、提前收敛复盘与达标推进五条分支；"
            "项目深挖侧按源码切片与缺口信号动态调度只读符号定位、调用链追踪与 STAR 答辩合成。全链路采用事件派生状态与 `expected_revision` 乐观锁，严守大模型绝不直写工作流状态的架构红线。"
        ),
        "followups": [
            {
                "q": "为什么你们没直接引入重型的 LangGraph 框架，而是自己用 300 行纯 Python 实现这套条件状态图？",
                "why_ask": "考察技术选型判断力与对底层状态持久化的掌控力。",
                "opening_line": "因为我们的会话状态需要与现有 PostgreSQL JSONB 行锁、`expected_revision` 乐观锁以及断线可恢复 SSE 流深度咬合，300 行零黑盒纯函数状态机更轻量、零序列化兼容包袱且 100% 可单测。",
                "points": [
                    "核心思想与 LangGraph 完全相通（State Schema + Deterministic Conditional Edges + Bounded Cycles + Checkpointer），但避免了引入重型运行时依赖和跨版本状态反序列化脆弱性。",
                ],
            },
            {
                "q": "模拟面试里的机制与权衡信号目前是用规则原语提取的，如果候选人用了生僻同义表达没命中原语词表怎么办？",
                "why_ask": "考察规则信号评估器的边界意识与用户体验兜底。",
                "opening_line": "我们设计的是「软引导、不锁死用户推进权」的弹性门控！",
                "points": [
                    "即便触发了 `PROBE_DEEP_FOLLOWUP`，当前阶段的 `phase` 在点评完成后依然是 `'ready'`——候选人既可以选择顺着追问补答深化，也随时拥有自主点击「进入下一环节」的最终决定权，绝不会因为规则漏词把用户卡死在某一关过不去！",
                ],
            },
            {
                "q": "提前收敛（`converge`）操作如果被前端伪造请求在第 1 关就强行调用，后端拦得住吗？",
                "why_ask": "考察后端状态机权威校验。",
                "opening_line": "100% 拦截，`change_workflow` 会同时核验 `answer_ready` 与服务端派生的 `can_converge`（`CONVERGE_TO_REPORT`），未达标直接抛 409 拒绝。",
                "points": [
                    "前端横幅只负责展示状态与发起请求，一切转移合法性由服务端 `interview_workflow.py` 独断裁决。",
                ],
            },
        ],
        "red_lines": [
            "B3 奠定了纯确定性条件状态图与乐观锁骨架，早期规则原语已于第 6 波 B9 彻底删除，升级为全行业中立的受限结构化语义信号（`MockAnswerSemanticSignals`），在 28 例跨行业+对抗否定盲测中准确率从 46.43% 升至 96.43%（27/28，对抗否定 5/5 零误判，仅 1 例 `fin_02_mech_only` 边界失误，见 `docs/benchmarks/b9-workflow-signals-20261207.json`）。第 0 波 I1 下线的 5 个空壳流程未复活。",
        ],
    },
]
