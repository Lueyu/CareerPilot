"""Wave 0 & Wave 1 Illustrated HTML Tutorial Specs — Part 3: I1 & D9."""
from __future__ import annotations

SPECS_I1_D9 = [
    {
        "id": "I1",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P0",
        "title": "I1：重写 ARCHITECTURE.md、砍除僵尸死代码与 5 个空壳工作流",
        "subtitle": "宁可功能少而硬核，绝不留一处被面试官点进去发现是「空架子」或「文档代码两张皮」的穿帮陷阱！",
        "domain": "架构诚实性治理 / 死代码清理 / 文档与实现强对齐",
        "pr_info": "PR #78 → dev (7bee713)",
        "test_summary": "前后端全量门禁通过（清理死分支与空壳路由后 0 残留引用）",
        "interview_weight": "★★★★★（防翻车头号工程：面试官顺着简历和界面追问时，点哪哪都是真实现！）",
        "analogy": "就像迎检前打扫军营：墙上作战地图画了 6 座碉堡，其中 5 座只是纸糊的布景板，地下室还堆着早就废弃的旧式火药桶——最聪明的指挥官会果断拆掉 5 块假布景、清走废火药、重绘精准的新地图，让检查团随便抽查哪座真碉堡都固若金汤。",
        "eli5_story": [
            "在全面体检代码库时，我们发现了三类最容易让求职者在技术深挖面「当场社死」的隐患：",
            "第一，旧版 `ARCHITECTURE.md` 还停留在早期蓝图阶段，里面提到的模块划分与第 1 波重构后的双轨判卷、两阶段计费冻结、异步恢复租约完全对不上；面试官一旦对照仓库看文档，立刻怀疑项目是拼凑出来的。",
            "第二，`server/app/api/v1/exams.py` 里还躺着一套早已被双轨证据判卷引擎取代的 `_score_questions`（`judge-v1`）死代码，留着不仅误导阅读，还会让人误以为系统还在跑无证据裸打分。",
            "第三，`/chat` 工作台界面上摆着 `mock`、`prep`、`digest`、`project`、`review`、`boost` 六个工作流入口，但除了 `mock`（模拟面试追问）有完整状态机与后端闭环外，其余 5 个只是改了句开场白提示词的「空壳入口」！I1 果断挥刀砍掉这 5 个空壳工作流和 `judge-v1` 死代码，重写源码级实证 `ARCHITECTURE.md`，并统一了 73 项问题清单口径。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 280" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="I1 减法治理与架构文档对齐示意图">
  <rect x="10" y="10" width="860" height="260" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="28" y="36" width="255" height="208" rx="12" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="155" y="64" text-anchor="middle" fill="#991b1b" font-size="14" font-weight="bold">清理前：三大「面试穿帮雷区」</text>
  <text x="44" y="96" fill="#7f1d1d" font-size="12">1. ARCHITECTURE.md 与真实代码脱节</text>
  <text x="44" y="124" fill="#7f1d1d" font-size="12">2. exams.py 残留废弃 judge-v1 死函数</text>
  <text x="44" y="152" fill="#7f1d1d" font-size="12">3. /chat 摆设 5 个同质化空壳 Tab：</text>
  <text x="56" y="174" fill="#b91c1c" font-family="monospace" font-size="11.5">prep / digest / project / review / boost</text>
  <text x="44" y="206" fill="#7f1d1d" font-size="12">4. KNOWN_ISSUES 统计总数自相矛盾</text>

  <text x="312" y="145" text-anchor="middle" fill="#0f5c4d" font-size="26" font-weight="bold">✂️</text>

  <rect x="342" y="36" width="508" height="208" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="596" y="64" text-anchor="middle" fill="#065f46" font-size="14" font-weight="bold">I1 收口后：100% 源码实证与高密度核心链路</text>

  <rect x="362" y="80" width="468" height="44" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="378" y="107" fill="#065f46" font-size="12.5" font-weight="bold">✓ 新版 ARCHITECTURE.md：精确映射双轨判卷、两阶段计费、租约恢复与安全沙箱</text>

  <rect x="362" y="134" width="468" height="44" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="378" y="161" fill="#065f46" font-size="12.5" font-weight="bold">✓ 彻底删除 judge-v1 死代码 &amp; 5 个空壳工作流：/chat 聚焦硬核 mock 模拟面试</text>

  <rect x="362" y="188" width="468" height="42" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="378" y="214" fill="#065f46" font-size="12.5" font-weight="bold">✓ 账本核对闭环：73 项 KNOWN_ISSUES 波次归属、状态计数与看板自动生成对齐</text>
</svg>
        """,
        "diagram_caption": "图 1：I1 通过果断做减法（砍空壳、清死码、对齐架构图），消除面试深挖时的全部虚胖破绽",
        "thinking_process": [
            "做减法往往比堆新功能更考验工程魄力：删掉 5 个前端能点开的 workflow 选项时，必须要考虑「如果老用户的数据库历史会话里存着 `workflow='prep'` 怎么办？」",
            "这就是工业级变更与暴力删代码的区别：我们在前端入口与新建会话校验上彻底移除 5 个空壳模式（只允许新建有真本事的默认对话与 `mock` 模拟面试），同时对历史库表记录保持平滑读取降级，并同步清理了前后端类型定义、路由枚举与失效测试，确保 `knip`（前端死代码扫描）和 `tsc` 零报错。",
            "重写 `ARCHITECTURE.md` 时，我们坚持「只写代码里今天已经跑通的事实」，每个核心子系统都直接标明对应的源码文件路径（如 `private_model_billing.py`、`scoring_guard.py`、`model_outbound.py`），把未来的规划严格放进 ADR 和路线图，绝不混淆「现状」与「画饼」。",
        ],
        "alternatives": [
            ["保留 5 个空壳 Tab，给每个多写两句系统提示词糊弄过去", "界面按钮看起来很多", "面试官只要追问「review 模式和普通聊天在状态机、工具集、上下文裁剪上有什么区别？」立刻露馅", "拒绝"],
            ["只改文档不删 `exams._score_questions` 死代码", "改动面最小", "死代码持续产生维护噪音，且给代码审计留下「新旧两套判卷混杂」的坏印象", "拒绝"],
            ["彻底砍除空壳与死码 + 源码实证重写 ARCHITECTURE.md + 历史数据读兼容", "每一处留存功能都有纵深闭环，文档与代码 1:1 咬合", "需同步更新前后端枚举、序列化兼容与关联单测", "采纳（I1）"],
        ],
        "files": [
            {"path": "ARCHITECTURE.md", "change": "全篇重写：涵盖请求生命周期、无状态模型网关、双轨证据判卷、异步 Worker 租约、安全边界与数据流图", "why": "建立与真实源码 100% 同步的权威架构说明书"},
            {"path": "server/app/api/v1/exams.py", "change": "删除早已无调用方的 `_score_questions`（`judge-v1`）历史遗留实现", "why": "确保全系统判卷唯一走带证据护栏的主干引擎"},
            {"path": "server/app/services/study_chat.py & web/src/...", "change": "移除 `prep / digest / project / review / boost` 5 个空壳 workflow 新建入口，保留核心 `mock` 模式并兼容历史会话读取", "why": "砍掉伪特性，聚焦真实闭环能力"},
            {"path": "KNOWN_ISSUES.md & .agents/skills/issue-solver/SKILL.md", "change": "统一全仓 73 项问题统计口径、波次排程与自动化构建脚本", "why": "消除管理账本数字前后不一"},
        ],
        "code_snippets": [
            {
                "title": "新输入严格收敛 + 历史落库记录优雅降级的设计范式",
                "explain": "砍掉前端空壳选项时，绝对不能让老用户打开旧聊天记录报 500 ValidationError：",
                "code": """# 1. 新建/发送入口严格白名单（只开放真正有独立闭环的模式）
SUPPORTED_CHAT_WORKFLOWS: Final[frozenset[str]] = frozenset({"general", "mock"})

# 2. 读取历史会话反序列化时平滑兜底回 general，保护老数据不崩
def normalize_stored_workflow(raw: str | None) -> str:
    if raw in SUPPORTED_CHAT_WORKFLOWS:
        return raw
    return "general"  # 已下线的历史 prep/digest 等旧会话无缝降级查看""",
            }
        ],
        "verifications": [
            ["后端孤儿引用与回归测试", "清理 judge-v1 与 5 个空壳工作流后全量 pytest 零失败", "PR #78 Backend Job PASS"],
            ["前端类型检查与死代码扫描", "tsc --noEmit、298 项 Vitest 单测及 Vite 生产打包全部通过", "PR #78 Frontend & Lint Jobs PASS"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：把重写后的 `ARCHITECTURE.md` 当作你的面试总纲背熟",
                "body": "打开根目录 `ARCHITECTURE.md`，对着里面的模块路径逐个点开源码看一眼——这是你向面试官做 3 分钟项目全局介绍的最佳蓝本。",
            },
            {
                "title": "第 2 步：体会「砍需求也是核心架构能力」",
                "body": "思考为什么 1 个做透状态机、追问深度与证据评估的 `mock` 模拟面试，在面试官眼里的价值远超 6 个只换了 Prompt 前缀的套壳按钮。",
            },
        ],
        "self_quiz": [
            {
                "q": "下线数据库里可能已经存在枚举值的旧功能时，为什么「写路径拦截」和「读路径兼容」要分开设计？",
                "a": "如果直接在 ORM/响应 Schema 上删掉旧枚举，存量数据一查询就会触发反序列化 500 故障；写路径收紧防止产生新脏数据，读路径降级（或做数据库迁移归并）才能实现零停机平滑下线。",
            },
            {
                "q": "如果面试官问「你们的对话系统为什么只有默认助教和 mock 模拟面试两种模式，不多做十几种 Agent 角色？」你该怎么答？",
                "a": "回答：不同角色如果只是换一段 System Prompt，本质只是提示词模板，没有独立的状态转换、工具集隔离或评估闭环。我专门砍掉了早期 5 个纯提示词换皮的伪工作流，把精力集中在需要严格轮次控制、追问压力梯度与结构化复盘的 `mock` 面试与实战演练闭环上。",
            },
        ],
        "elevator_pitch": "在进入第 1 波底层网关改造前，我对项目做了一次彻底的「去虚胖与架构对齐」手术：一是删除了早期遗留的无证据判卷死代码 `judge-v1`；二是主动砍掉了 `/chat` 下 5 个只有提示词差异、缺乏独立状态机闭环的套壳工作流，在写入口收敛白名单的同时保留历史会话读降级；三是依据最新真实代码重写了 `ARCHITECTURE.md`，确保文档里的每一张链路图都能直接定位到具体模块和单测。",
        "interviewer_grill": [
            {
                "q": "未来如果真的要扩展出『简历精修 Agent』或『项目拷打 Agent』，什么标准才算不是套壳工作流、值得独立建模？",
                "intent": "考察你对 Agent Workflow 与普通 Prompt 模板本质边界的理解。",
                "a": "必须至少满足以下三个差异化工程要素中的两个：① 具备独立的有限状态机或阶段门禁（如简历解析 → JD 差距对齐 → 逐段重写 diff → 真实性核查）；② 绑定专属受控工具集与数据源权限（如只读挂载指定项目仓库切片）；③ 拥有独立的完成态结构化产物与评估指标（而非只吐一段自由聊天文本）。这也是我们在第 2 波引入显式 Agent Loop 后的演进方向。",
            },
            {
                "q": "大型重构中你怎么确保删掉的函数真的没有隐式反射或动态调用？",
                "intent": "考察重构安全性方法论。",
                "a": "四步确认：① AST 符号引用图与全仓正则检索（含字符串路由名与前端 API 常量）；② `knip` / `ruff` 未使用导出静态分析；③ 零豁免全量集成测试与构建；④ 检查数据库历史 JSON/枚举列的反序列化兼容。",
            },
        ],
        "red_lines": [
            "千万不要在简历上继续写已经被砍掉的那 5 个空壳工作流名称！只讲真正打磨扎实的模拟面试、弱项诊断、专项练习与独立重测主闭环。",
        ],
    },
    {
        "id": "D9",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P0",
        "title": "D9：判卷证据引用护栏（标点/大小写归一化、省略号跨度恢复与单字绕过封堵）",
        "subtitle": "既不让诚实引用因为全半角标点或 `...` 省略号被误杀，也绝不允许大模型靠引一个「的」字蒙混过关！",
        "domain": "LLM-as-a-Judge 可信度 / 证据锚定（Evidence Grounding）/ 评分防幻觉",
        "pr_info": "PR #76 → dev (31a7bd9)",
        "test_summary": "新增全覆盖边界测试 + 原判卷回归套件全部通过",
        "interview_weight": "★★★★★（Agent 评估核心亮点：你的 LLM 评分怎么防幻觉、防胡乱扣帽子？）",
        "analogy": "就像法庭核对证词录音：以前死板地按字节比对，证人把中文逗号写成英文逗号就判「伪证」（误杀好人），但投机取巧只摘一个「是」字居然判「录音中确实有这个字，证据确凿」（放走坏人）！D9 给法官配了智能声纹对齐仪 + 最低有效信息量门槛。",
        "eli5_story": [
            "CareerPilot 最核心的产品壁垒是「基于证据的判卷（Evidence-Backed Grading）」：大模型判卷官给候选人扣分或加分时，必须从候选人的真实作答原文里摘录出 `answer_quote`（原话证据），后端代码会校验这段引用是否真的存在于考生作答中，防止大模型凭空脑补考生没说过的话。",
            "然而旧版 `scoring_guard.py` 的校验逻辑太粗糙（朴素字符串包含检查），在真实场景下暴露了两个极端漏洞：",
            "漏洞一（误杀合法引用）：考生写了中文全角括号 `（KV Cache）` 或换行缩进，大模型引用时顺手规范化成了半角 `(kv cache)`，或者长句中间用了 `...` / `…` 省略号连接首尾关键短语，朴素 `quote in answer` 直接判定「引用造假」把整条有效点评废掉！",
            "漏洞二（极短词绕过）：如果大模型随便摘了一个单字 `\"的\"`、标点符号或者纯停用词 `\"因此\"`，因为考生几百字回答里肯定有 `\"的\"`，`\"的\" in answer` 居然返回 `True` 放行了毫无信息量的伪证据！D9 彻底重写了 `match_answer_quote` 跨度匹配引擎，同时解决了误杀与绕过。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 300" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="D9 判卷证据引用归一化与跨度匹配流水线">
  <rect x="10" y="10" width="860" height="280" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="26" y="44" width="185" height="92" rx="12" fill="#1e3a5f"/>
  <text x="118" y="74" text-anchor="middle" fill="#ffffff" font-size="13.5" font-weight="bold">1. 实质内容门槛拦截</text>
  <text x="118" y="98" text-anchor="middle" fill="#bfdbfe" font-size="11.5">剔除标点与高频虚词后</text>
  <text x="118" y="118" text-anchor="middle" fill="#fde68a" font-size="11.5">有效字符数不足 → 直接拒止</text>

  <line x1="211" y1="90" x2="246" y2="90" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="246" y="44" width="205" height="92" rx="12" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="348" y="74" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">2. 双向位置映射归一化</text>
  <text x="348" y="98" text-anchor="middle" fill="#334155" font-size="11.5">NFKC 全半角统一 + 小写折叠</text>
  <text x="348" y="118" text-anchor="middle" fill="#334155" font-size="11.5">保留 归一化索引 → 原文偏移表</text>

  <line x1="451" y1="90" x2="486" y2="90" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="486" y="44" width="205" height="92" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="588" y="74" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">3. 省略号分段有序锚定</text>
  <text x="588" y="98" text-anchor="middle" fill="#047857" font-size="11.5">支持 ... / … 拆分为有序锚点</text>
  <text x="588" y="118" text-anchor="middle" fill="#047857" font-size="11.5">校验各段实质长度 &amp; 最大跨度</text>

  <line x1="691" y1="90" x2="724" y2="90" stroke="#0f5c4d" stroke-width="2.2"/>

  <rect x="724" y="44" width="130" height="92" rx="12" fill="#0f5c4d"/>
  <text x="789" y="76" text-anchor="middle" fill="#ffffff" font-size="13.5" font-weight="bold">4. 精确回填</text>
  <text x="789" y="98" text-anchor="middle" fill="#a7f3d0" font-size="11.5">返回原文真实</text>
  <text x="789" y="118" text-anchor="middle" fill="#a7f3d0" font-size="11.5">[start, end) 高亮区间</text>

  <rect x="26" y="164" width="405" height="104" rx="10" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="44" y="190" fill="#991b1b" font-size="13" font-weight="bold">被 D9 精准拦截的伪证据（Anti-Bypass）：</text>
  <text x="44" y="214" fill="#7f1d1d" font-size="12">✗ 单字/极短碎片：quote = "的" / "API"（当答案极长且无语境时）</text>
  <text x="44" y="236" fill="#7f1d1d" font-size="12">✗ 纯停用词糊弄：quote = "因此我们可以看到"（零技术实词）</text>
  <text x="44" y="256" fill="#7f1d1d" font-size="12">✗ 滥用省略号拼贴：quote = "使...用"（锚点过短或跨度超界）</text>

  <rect x="449" y="164" width="405" height="104" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="467" y="190" fill="#065f46" font-size="13" font-weight="bold">被 D9 成功挽救的真实证据（Zero False-Reject）：</text>
  <text x="467" y="214" fill="#047857" font-size="12">✓ 全半角/大小写差异："（KV-Cache）" ↔ "(kv cache)"</text>
  <text x="467" y="236" fill="#047857" font-size="12">✓ 多行空白折叠：原文跨行缩进 ↔ 引用单行空格</text>
  <text x="467" y="256" fill="#047857" font-size="12">✓ 合理长句摘录："先通过 Redis 预扣库存…再异步落库"</text>
</svg>
        """,
        "diagram_caption": "图 1：D9 四步证据跨度核验流水线——兼顾「防短词作弊绕过」与「跨标点/省略号精确回填原文坐标」",
        "thinking_process": [
            "设计 `match_answer_quote` 时，最难的工程点不是「判断配不配得上」，而是「配上了之后还要把候选人原文里的精确起止下标 `(start, end)` 算出来给前端做原文划线高亮」！",
            "如果你直接把原文做 `re.sub(r'[\\W_]+', '', answer.lower())` 压扁成一个无标点字符串去搜，虽然能搜到，但原始字符偏移量就全乱了（比如全角 `，` 变成空，或者 `ﬁ` NFKC 展开成 `fi` 长度从 1 变成 2）。为此我们专门构建了字符级索引映射数组 `norm_to_orig: list[int]`，归一化串里的每一个字符都能 O(1) 反查回考生原文的精确坐标。",
            "对于省略号 `...` 或 `…`，最大的安全隐患是大模型写 `\"因...果\"` 把隔了十万八千里的两个单字硬凑成一句假话！因此我们给省略号恢复加了三重硬约束：① 每个非空分段自身必须满足最低实质字符数（不能是单字碎片）；② 各分段必须在原文中严格按先后顺序不重叠出现；③ 首尾总跨度不得超过合理窗口上限（防止跨整篇长文乱拼），且只有候选人极短回答（本身只有几个字，完整引用整句）时才豁免长句字数门槛。",
        ],
        "alternatives": [
            ["直接让另一个大模型裁判验证引用是否属实", "语义灵活", "双倍延迟与双倍 Token 成本，且裁判模型本身同样会幻觉或放水", "拒绝"],
            ["使用编辑距离（Levenshtein / difflib）模糊匹配", "能容忍错别字", "O(N*M) 复杂度在万字长答卷上极慢，且会放行大模型篡改关键否定词（如把「不能保证幂等」模糊匹配成「能保证幂等」）！", "拒绝（关键原则！）"],
            ["字符映射归一化（去标点空白+NFKC+小写）+ 有序省略号锚点 + 实质词门槛", "O(N) 极速确定性执行，绝不容忍篡改实词/否定词，又能还原精确原文区间", "需精细处理中英文字符宽度与停用词表", "采纳（D9）"],
        ],
        "files": [
            {"path": "server/app/services/scoring_guard.py", "change": "实现带偏移映射的归一化匹配器、省略号多段有序跨度恢复、中英停用词/极短词绕过拦截及短作答特例", "why": "筑牢判卷证据真实性的确定性算法护栏"},
            {"path": "server/tests/test_scoring_guard_d9.py", "change": "覆盖全半角标点、大小写、换行折叠、`...`/`…` 合法与恶意跨度、单字/停用词绕过等全套用例", "why": "用对抗样本验证零误杀与零绕过"},
        ],
        "code_snippets": [
            {
                "title": "带原始坐标映射的无损归一化核心算法（scoring_guard.py 精髓）",
                "explain": "无论去掉多少标点空白或做 NFKC 折叠，都能瞬间反推出考生原文里的真实切片 `answer[orig_start:orig_end]`：",
                "code": """def _normalize_with_span_map(text: str) -> tuple[str, list[int], list[int]]:
    norm_chars: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    for idx, ch in enumerate(text):
        folded = unicodedata.normalize("NFKC", ch).casefold()
        for sub in folded:
            if _is_substantive_char(sub):  # 仅保留中英文实字与数字，剥离标点/空白
                norm_chars.append(sub)
                starts.append(idx)
                ends.append(idx + 1)
    return "".join(norm_chars), starts, ends""",
            }
        ],
        "verifications": [
            ["D9 专项对抗边界测试", "全半角/换行/省略号挽救、单字与停用词拦截、超跨度拼贴拒止全部通过", "pytest tests/test_scoring_guard_d9.py"],
            ["核心判卷全链路回归", "与 exams / study 判卷流水线联调零回归", "PR #76 GitHub Actions 全绿"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：彻底想明白「为什么故意不用编辑距离 Fuzzy Match？」",
                "body": "这是面试绝杀点！如果考生写「Redis 锁不能完全保证安全性」，模型幻觉引成「Redis 锁能完全保证安全性」，编辑距离相似度高达 92%，模糊匹配会误放行语义完全相反的假证据！而剥离标点空白的精确子串匹配，100% 保住了实词与否定词一字不差。",
            },
            {
                "title": "第 2 步：对照 `server/tests/test_scoring_guard_d9.py` 走读 5 类测试样例",
                "body": "重点看 `norm_chars` 下标是如何一步步映射回 `answer[start:end]` 的，手画一个 10 字符的小例子就能完全掌握。",
            },
        ],
        "self_quiz": [
            {
                "q": "为什么判卷引用校验故意拒绝使用 Levenshtein 编辑距离做 85% 相似度匹配？",
                "a": "因为面试回答中差一个字（如「有/无」、「同步/异步」、「读已提交/可重复读」）结论就天差地别；编辑距离会把篡改核心概念的幻觉引用放行，而只归一化标点/空白/大小写能守住语义逐字保真。",
            },
            {
                "q": "如果题目是填空式简答，考生的完整回答总共就只有 `\"CAS\"` 三个字母，最低长度门槛会不会把它误杀？",
                "a": "不会！D9 专门设计了「完整回答对齐豁免」：当考生整份作答本身就很短，且引用覆盖了整个作答的实质内容时，视为完整引用放行。",
            },
            {
                "q": "支持 `...` 省略号匹配时，如果不限制每段最小长度和首尾总跨度，会发生什么漏洞？",
                "a": "模型可能生成 `\"分布式...一致性\"`，虽然这两个词在考生第 1 段和第 10 段分别出现过，但考生根本没把它们连起来讲过，不限跨度就会纵容断章取义拼贴。",
            },
        ],
        "elevator_pitch": "为了解决 LLM-as-a-Judge 判卷时的证据幻觉问题，我们强制要求模型输出考生原话引用 `answer_quote` 并由后端确定性核验。我在 D9 重构了这套引用核验引擎：一方面通过维护字符级偏移映射表做 NFKC、大小写与标点空白剥离，并支持受控跨度的 `...`/`…` 省略号有序锚定，消除了格式差异导致的误杀并能精确回填前端高亮区间；另一方面引入实质内容长度与中英停用词过滤，封堵了模型只摘单字或虚词绕过校验的漏洞，同时坚持不用模糊编辑距离，防止放行否定词篡改。",
        "interviewer_grill": [
            {
                "q": "当 `scoring_guard` 发现大模型给出的某条扣分点 `answer_quote` 校验不通过（模型真的幻觉了）时，系统接下来怎么处理？直接给用户报 500 吗？",
                "intent": "考察护栏拦截后的业务降级与恢复闭环（Guardrail Recovery Policy）。",
                "a": "绝不能直接抛 500 毁掉整张考卷体验！我们的双轨判卷引擎分两级处理：① 局部剥离与降权：将该条无合法证据支撑的幻觉点评标记为未锚定并剔除其无端扣分，或触发一次带具体失败原因的结构化重采样；② 诚实降级标记：若重采样仍无法提供有效证据，评分结果显式打上护栏介入审计标记落库，绝不把未经核实的幻觉评语当成权威结论展示给用户，也不会污染用户的长期薄弱项画像。",
            },
            {
                "q": "如果考生回答的是「缺失型扣分」——即考生压根没提『幂等性』，大模型该怎么引用原文里不存在的东西来扣分？",
                "intent": "考察你对评分数据模型设计的深度思考（在场错误 vs 遗漏错误）！",
                "a": "问到点子上了！判卷失分天然分两类：『答错了（Commission Error）』必须锚定考生说错的那句 `answer_quote`；而『漏答了（Omission Error）』考生原文里本来就没有，如果强逼模型填 `answer_quote`，模型就会被迫编造或瞎抓一个词！所以我们的评分 Schema 将依据明确区分：指正错误观点时强校验 `answer_quote` 原文跨度；指出遗漏得分点时则锚定标准评分细则（Rubric Dimension）且允许 `answer_quote` 置空走遗漏分支，从根源消除逼模型造假的诱因。",
            },
        ],
        "red_lines": [
            "不要把 `scoring_guard` 说成语义等价判断器——它的职责是确定性的「字面证据真实性核验（Span Grounding）」，语义对错由评分细则驱动，两者分工明确。",
        ],
    },
]
