"""Wave 0 & Wave 1 Illustrated HTML Tutorial Specs — Part 3: I1 & D9."""
from __future__ import annotations

SPECS_I1_D9 = [
    {
        "id": "I1",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P1",
        "title": "I1：重写 ARCHITECTURE.md、砍除遗留判卷死代码与 5 个空壳工作流",
        "subtitle": "宁可功能少而硬核，绝不留一处被面试官点进去发现是「空架子」或「文档代码两张皮」的穿帮陷阱！",
        "domain": "架构诚实性治理 / 死代码清理 / 文档与实现强对齐",
        "pr_info": "PR #78 → dev (7bee713)",
        "test_summary": "前后端全量门禁通过（清理死分支与空壳工作流后 0 残留引用）",
        "interview_weight": "★★★★★（防翻车头号工程：面试官顺着仓库和界面追问时，点哪哪都是真状态机！）",
        "analogy": "就像迎检前打扫军营：墙上作战地图画了 6 座碉堡，其中 5 座只是纸糊的布景板，地下室还堆着早就废弃的旧式火药桶——最聪明的指挥官会果断拆掉 5 块假布景、清走废火药、重绘精准的新地图，让检查团随便抽查哪座真碉堡都固若金汤。",
        "eli5_story": [
            "在全面体检代码库时，我们发现了三类最容易让求职者在技术深挖面「当场社死」的隐患：",
            "第一，旧版 `ARCHITECTURE.md` 严重滞后于第 1 波重构后的真实架构（未反映双入口应用 `main.py` / `public_main.py`、LIFO 安全中间件链、统一 `app.project_worker` + `alert_worker` 拓扑、Judge-v2 引用切片与两阶段计费账本），面试官一旦对照仓库看文档立刻出戏。",
            "第二，`server/app/api/v1/exams.py` 里还残留着早已废弃无调用的 `_score_questions` / `_failed_summary` 死代码，留着会误导审查者以为系统还有绕过持久评分队列的旁路。",
            "第三，`/chat` 界面上原本暴露了 `mock`、`prep`、`digest`、`project`、`review`、`boost` 六个工作流，但除了 `mock`（完整模拟面试）有 `mock_interview.py` 真实阶段门禁（`answer_ready`、`step_revision`、`completed_steps`）支撑外，其余 5 个只是缺后端状态机的空壳！I1 果断从前后端下线这 5 个空壳工作流、删除 `exams.py` 死代码、重写源码级实证 `ARCHITECTURE.md`，并统一了 73 项问题清单口径。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 280" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="I1 减法治理与架构文档对齐示意图">
  <rect x="10" y="10" width="860" height="260" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="28" y="36" width="255" height="208" rx="12" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="155" y="64" text-anchor="middle" fill="#991b1b" font-size="14" font-weight="bold">清理前：三大「面试穿帮雷区」</text>
  <text x="44" y="96" fill="#7f1d1d" font-size="12">1. ARCHITECTURE.md 与真实代码脱节</text>
  <text x="44" y="124" fill="#7f1d1d" font-size="12">2. exams.py 残留 _score_questions 死函数</text>
  <text x="44" y="152" fill="#7f1d1d" font-size="12">3. /chat 摆设 5 个无状态机空壳工作流：</text>
  <text x="56" y="174" fill="#b91c1c" font-family="monospace" font-size="11.5">prep / digest / project / review / boost</text>
  <text x="44" y="206" fill="#7f1d1d" font-size="12">4. KNOWN_ISSUES 波次计数口径不一</text>

  <text x="312" y="145" text-anchor="middle" fill="#0f5c4d" font-size="26" font-weight="bold">✂️</text>

  <rect x="342" y="36" width="508" height="208" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="596" y="64" text-anchor="middle" fill="#065f46" font-size="14" font-weight="bold">I1 收口后：100% 源码实证与高密度核心链路</text>

  <rect x="362" y="80" width="468" height="44" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="378" y="107" fill="#065f46" font-size="12.2" font-weight="bold">✓ 新版 ARCHITECTURE.md：精确映射双入口、LIFO 中间件、Worker 与安全账本</text>

  <rect x="362" y="134" width="468" height="44" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="378" y="161" fill="#065f46" font-size="12.2" font-weight="bold">✓ 删除 _score_questions 死代码 &amp; 收敛 WorkflowId = Literal["mock"]</text>

  <rect x="362" y="188" width="468" height="42" rx="8" fill="#ffffff" stroke="#a7f3d0"/>
  <text x="378" y="214" fill="#065f46" font-size="12.2" font-weight="bold">✓ normalize_workflow 对存量历史空壳会话安全返回 None 平滑降级</text>
</svg>
        """,
        "diagram_caption": "图 1：I1 通过果断做减法（收敛 `WorkflowId`、清死码、对齐架构图），消除面试深挖时的全部虚胖破绽",
        "thinking_process": [
            "做减法时最关键的工程细节是「存量数据向后兼容」：如果老用户的数据库 `StudySession` 上下文里还存着历史遗留的 `{\"id\": \"prep\", ...}`，直接硬校验枚举会导致打开历史会话时抛 500 异常！",
            "因此在 `server/app/services/interview_workflow.py` 中，我们将新建/变更契约 `WorkflowId` 严格收敛为 `Literal[\"mock\"]`，同时提供读取侧归一化函数 `normalize_workflow(raw)`：只有 `raw.get(\"id\") in STEPS`（即 `'mock'`）才保留工作流状态，已下线的旧空壳 ID 安全降级为 `None`（退回普通自由对话视图），兼顾写入口强收敛与读路径零崩溃。",
            "重写 `ARCHITECTURE.md` 时，我们坚持「只写仓库里今天已经落地的真实代码路径」，把双应用入口、LIFO ASGI 中间件顺序、三类持久作业与 `Judge-v2` 判卷链路全部一对一锚定到具体文件。",
        ],
        "alternatives": [
            ["保留 5 个空壳工作流按钮，靠改几句提示词硬撑场面", "界面按钮看起来多", "面试官只要追问「review 工作流和普通对话在后端状态门禁上有什么区别？」当场穿帮", "拒绝"],
            ["只改文档不删 `exams._score_questions` 死代码", "少改一个文件", "残留未受队列与新版护栏约束的废弃判卷死分支，干扰代码审计", "拒绝"],
            ["收敛 `WorkflowId = Literal['mock']` + 历史会话 `normalize_workflow` 读降级 + 重写架构文档", "留存功能 100% 具备真实状态门禁，文档与源码 1:1 咬合", "需同步更新前后端类型定义与关联组件单测", "采纳（I1）"],
        ],
        "files": [
            {"path": "ARCHITECTURE.md", "change": "全篇重写：涵盖双入口应用、LIFO 中间件链、统一 project_worker / alert_worker 拓扑、Judge-v2 与两阶段计费底座", "why": "建立与真实源码同步的权威架构说明书"},
            {"path": "server/app/services/interview_workflow.py", "change": "收敛 `WorkflowId = Literal['mock']`，新增 `normalize_workflow(raw)` 对旧空壳 ID 安全返回 `None`", "why": "砍掉无状态机的伪工作流，保护存量会话可读"},
            {"path": "web/src/interview/chat/...", "change": "前端工作流选择器与状态模型同步移除 5 个空壳入口，聚焦 `mock` 六步模拟面试", "why": "前后端契约一致，消除空壳按钮"},
            {"path": "server/app/api/v1/exams.py", "change": "删除已无调用方的 `_score_questions` 与 `_failed_summary` 遗留死代码", "why": "确保判卷唯一走受控持久评分链路"},
            {"path": "KNOWN_ISSUES.md & .agents/skills/issue-solver/SKILL.md", "change": "统一全仓 73 项问题统计口径与波次排程", "why": "消除账本统计分叉"},
        ],
        "code_snippets": [
            {
                "title": "写入口严格收敛 + 历史会话读取平滑降级（interview_workflow.py:6-27）",
                "explain": "只开放有真实后端阶段门禁验证的 `'mock'`，遇到存量旧会话中的废弃 ID 时优雅回退为 `None`：",
                "code": """WorkflowId = Literal["mock"]

STEPS: dict[WorkflowId, tuple[str, ...]] = {
    "mock": ("面试准备", "自我介绍", "技术问答", "系统设计", "行为问题", "复盘报告"),
}

def normalize_workflow(raw: object) -> dict | None:
    \"\"\"Only state-verified workflows ('mock') remain active; legacy shell IDs degrade safely to None.\"\"\"
    if isinstance(raw, dict) and raw.get("id") in STEPS:
        return raw
    return None""",
            }
        ],
        "verifications": [
            ["后端全量隔离回归测试", "清理死代码与空壳工作流后 2,000+ 用例零失败", "PR #78 Backend Job PASS"],
            ["前端单测、严格类型与死代码扫描", "298 项前端单测、tsc 与 knip 检查全部通过", "PR #78 Frontend & Lint Jobs PASS"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：把根目录 `ARCHITECTURE.md` 当作你的 3 分钟项目全局导览稿",
                "body": "对照 `ARCHITECTURE.md` 里的中间件顺序图和 Worker 拓扑图，在编辑器里点开对应文件核对一遍，建立全局掌控感。",
            },
            {
                "title": "第 2 步：对照 `interview_workflow.py` 与 `mock_interview.py` 理解什么叫「真工作流」",
                "body": "注意 `AgentRole`（6 种对话视角提示词，如 `interviewer / coach / resume`）与 `WorkflowId`（受后端 `answer_ready`、`step_revision`、`expected_revision` 乐观锁门禁管控的多阶段工作流 `mock`）的清晰界限！",
            },
        ],
        "self_quiz": [
            {
                "q": "下线数据库 JSON 列里可能已存在的旧工作流枚举时，为什么需要 `normalize_workflow` 返回 `None`？",
                "a": "写接口用 `WorkflowId = Literal['mock']` 阻止新写入脏状态；而读取老会话时若直接用严格 Literal 解析旧数据会报 500 ValidationError，`normalize_workflow` 将废弃 ID 安全降级为 `None` 实现了零迁移停机的平滑下线。",
            },
            {
                "q": "如果面试官问「为什么你们聊天里的多阶段 Workflow 只留了 `mock` 模拟面试？」该怎么回答？",
                "a": "回答：如果只是切换不同角色口吻，用轻量的 `AgentRole` 视角指令就够了；只有像 `mock` 模拟面试这样具备明确的六阶段推进规则、`answer_ready` 准入校验和 `expected_revision` 并发乐观锁的闭环流程，才配建模为有状态 Workflow，我主动砍掉了早期 5 个只有名字没有独立状态机的空壳流程（参见 ADR-0012）。",
            },
        ],
        "elevator_pitch": "在正式改造 Agent 网关前，我在 I1 对项目做了一次彻底的『去虚胖与架构对齐』：主动下线了 `/chat` 中 5 个缺乏后端状态门禁支撑的空壳工作流，将 `WorkflowId` 严格收敛到有真实阶段校验与乐观锁保护的 `mock` 模拟面试（同时通过 `normalize_workflow` 保证历史旧会话安全降级读取）；清理了 `exams.py` 中遗留的 `_score_questions` 死代码；并依据最新代码重写了 `ARCHITECTURE.md`，确保文档每一处描述都有源码实证。",
        "interviewer_grill": [
            {
                "q": "保留下来的 `mock` 模拟面试工作流目前还有什么局限？下一步打算怎么演进？",
                "intent": "考察你对现有实现边界（KNOWN_ISSUES B3）的诚实认知与状态图设计思路。",
                "a": "非常坦诚地说，当前 `mock` 虽然有严格的 6 阶段门禁（`mock_interview.py` 校验 `answer_ready`、`step_revision` 防跳步和并发冲突），但阶段顺序仍是固定 6 步线性推进。我们在第 3 波（`B3`）计划将其升级为由确定性评估信号驱动的条件状态机——比如候选人技术问答连续失分时自动触发降级提示或定向追问分支，同时严守『LLM 只产出结构化信号、绝不直接改写状态列』的安全红线。",
            },
        ],
        "red_lines": [
            "简历和口述中切勿再提已下线的 `prep / digest / project / review / boost` 五个旧工作流名称，聚焦讲透 `mock` 阶段门禁与主干评分/学习闭环。",
        ],
    },
    {
        "id": "D9",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P0",
        "title": "D9：判卷原文引用规范化匹配、跨句省略号定位与单字/虚词防绕过",
        "subtitle": "既不让合法摘录因为折行或全半角标点被误判失败，也绝不允许大模型靠引一个「的」字或虚词混过 Fail-Closed 评分护栏！",
        "domain": "LLM-as-a-Judge 可信度 / 证据跨度反查（Span Grounding）/ Fail-Closed 评分护栏",
        "pr_info": "PR #76 → dev (31a7bd9)",
        "test_summary": "111 项判卷标准与引用对抗测试（test_assessment_rubric.py）全部通过",
        "interview_weight": "★★★★★（Agent 评估核心杀手锏：你的 LLM 判卷怎么防幻觉引用、防短词绕过？）",
        "analogy": "就像法庭核对庭审笔录：以前死板按原始字符比对，换行符或全角括号一变就判「查无此话」；但投机取巧只引一个单字「的」居然因为笔录里真有「的」字就放行！D9 换上了带原文坐标映射的实质字符流对齐器 + 最低实质长度与虚词黑名单硬门槛。",
        "eli5_story": [
            "CareerPilot 评分引擎（`Judge-v2`）有一条铁律（`ADR-0002` Fail-Closed）：凡是给考生某项标准打分 `score > 0` 或报告关键错误 `critical_errors`，大模型必须交出考生作答原文的直接引用 `answer_quotes`，由 `server/app/services/assessment_rubric.py` 确定性核验；一旦引用不属实，直接抛 `AssessmentJudgeError('INVALID_QUOTE', ...)` 拒出假成绩！",
            "但在真实评测中，早期的朴素子串匹配暴露出一正一反两个痛点：",
            "痛点一（格式差异误伤合法引用）：考生作答跨行分段或用了全角标点 `（KV Cache）`，大模型摘录时折叠了换行、转了半角 `(kv cache)`，或者长句中用 `...` / `…` 省略了中间修饰语，朴素 `quote in text` 会直接报错废掉整次有效判卷。",
            "痛点二（单字与虚词绕过漏洞）：如果大模型只引了一个单字 `\"的\"`、纯语气助词 `\"了呢\"`，或者用省略号拼贴单字碎片 `\"使...用\"`，因为原文里恰好有这几个字，朴素包含检查居然放行了零信息量的伪证据！D9 在 `assessment_rubric.py` 中用 `match_answer_quote` 一次性闭环了归一化跨度反查与防绕过硬拦截。",
        ],
        "svg_diagram": """
<svg viewBox="0 0 880 300" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="D9 assessment_rubric.match_answer_quote 校验流水线">
  <rect x="10" y="10" width="860" height="280" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="24" y="42" width="200" height="94" rx="12" fill="#1e3a5f"/>
  <text x="124" y="70" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">1. _substantive_stream</text>
  <text x="124" y="94" text-anchor="middle" fill="#bfdbfe" font-size="11.5">NFKC 归一 + lower() 小写</text>
  <text x="124" y="113" text-anchor="middle" fill="#a7f3d0" font-size="11.5">仅保留 isalnum() 与 '_'</text>
  <text x="124" y="129" text-anchor="middle" fill="#fde68a" font-size="11">同步记录 offsets 原文下标表</text>

  <line x1="224" y1="89" x2="256" y2="89" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="256" y="42" width="208" height="94" rx="12" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="360" y="70" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="bold">2. 省略号分段有序扫描</text>
  <text x="360" y="94" text-anchor="middle" fill="#334155" font-size="11.5">按 ... / … 切分非空片段</text>
  <text x="360" y="113" text-anchor="middle" fill="#334155" font-size="11.5">多段时每段须 min_len ≥ 2</text>
  <text x="360" y="129" text-anchor="middle" fill="#1e3a8a" font-size="11">cursor 单调递增保先后顺序</text>

  <line x1="464" y1="89" x2="496" y2="89" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="496" y="42" width="202" height="94" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="597" y="70" text-anchor="middle" fill="#065f46" font-size="13" font-weight="bold">3. _is_trivial_substantive</text>
  <text x="597" y="94" text-anchor="middle" fill="#047857" font-size="11.5">总实质字符须 min_len ≥ 3</text>
  <text x="597" y="113" text-anchor="middle" fill="#047857" font-size="11.5">拦截全中文虚词 _CJK_PARTICLES</text>
  <text x="597" y="129" text-anchor="middle" fill="#047857" font-size="11">拦截英文填充词 _TRIVIAL_FILLER</text>

  <line x1="698" y1="89" x2="728" y2="89" stroke="#0f5c4d" stroke-width="2.2"/>

  <rect x="728" y="42" width="128" height="94" rx="12" fill="#0f5c4d"/>
  <text x="792" y="70" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">4. 坐标与模式</text>
  <text x="792" y="93" text-anchor="middle" fill="#a7f3d0" font-size="11">返回 [start, end)</text>
  <text x="792" y="111" text-anchor="middle" fill="#a7f3d0" font-size="10.5">exact / normalized</text>
  <text x="792" y="127" text-anchor="middle" fill="#fde68a" font-size="10.5">/ ellipsis 三态</text>

  <rect x="24" y="162" width="408" height="106" rx="10" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="42" y="188" fill="#991b1b" font-size="13" font-weight="bold">Fail-Closed 硬拒止（抛 INVALID_QUOTE，拒出假成绩）：</text>
  <text x="42" y="212" fill="#7f1d1d" font-size="12">✗ 单字/两字碎片：quote = "的" / "重试"（实质长度 &lt; 3）</text>
  <text x="42" y="234" fill="#7f1d1d" font-size="12">✗ 纯虚词/套话：quote = "的了呢" / "this is the"</text>
  <text x="42" y="254" fill="#7f1d1d" font-size="12">✗ 单字省略拼贴：quote = "幂...等...性"（分段长度 &lt; 2）</text>

  <rect x="448" y="162" width="408" height="106" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="466" y="188" fill="#065f46" font-size="13" font-weight="bold">精准挽救并反查原文切片 quote_spans：</text>
  <text x="466" y="212" fill="#047857" font-size="12">✓ 全半角/换行差异："（KV-Cache）" ↔ "(kv cache)"</text>
  <text x="466" y="234" fill="#047857" font-size="12">✓ 跨句有序省略摘录："先写预留记录…再异步结算差额"</text>
  <text x="466" y="254" fill="#047857" font-size="12">✓ 同时覆盖 criterion_scores 与 critical_errors 引用切片</text>
</svg>
        """,
        "diagram_caption": "图 1：D9 `match_answer_quote` 四步核验机制——带偏移映射的实质字符流对齐 + Fail-Closed 防绕过",
        "thinking_process": [
            "实现 `match_answer_quote` 时，最精妙的设计是 `_substantive_stream(value) -> tuple[str, list[int]]`：如果我们只是把标点空格删掉变成纯字母数字串去 `find`，虽然能判断存不存在，但前端展示判卷报告需要的「原文精确起止字符坐标 `[start, end)`」就丢了！通过在构建紧凑流 `chars` 时同步记录每个字符来自原文 `value` 的哪个下标 `offsets.append(index)`，哪怕经过 NFKC 全半角展开（1 个字符变多个字符）和跨行空白折叠，也能用 `text_offsets[pos]` 和 `text_offsets[pos + len(seg_compact) - 1] + 1` 在 O(1) 时间内反查出原文真实切片区间！",
            "对于 `...` 或 `…` 跨句省略引用，最大的作弊面是大模型用 `\"分...布...式\"` 这种单字碎片在长文里碰巧顺序撞上。因此我们加了两道刚性锁：① 只要含省略号（`is_ellipsis = len(segments) > 1`），每一个分段独立检查 `min_len=2` 且不得全为虚词；② 所有分段按 `cursor` 严格单调向后查找且合并后总实质长度必须 `min_len=3`、不得命中 `_CJK_PARTICLES`（中文虚词集）或 `_TRIVIAL_FILLER`（英文套话集）。",
            "更重要的一条架构原则是：我们**故意拒绝使用编辑距离（Levenshtein Fuzzy Match）**！因为面试作答里「不能保证幂等」和「能保证幂等」只差一个「不」字，编辑距离相似度高达 85%，模糊匹配会把篡改否定词的幻觉引用放行；而剥离标点空白后的实质字符精确子串匹配，100% 锁死了实词与否定词一字不差！",
        ],
        "alternatives": [
            ["使用编辑距离（difflib / Levenshtein）按相似度阈值模糊匹配", "能容忍个别错别字", "会把模型漏掉或篡改『不/未/无』等关键否定词的致命幻觉放行，且长文本 O(N*M) 开销高", "拒绝（关键原则！）"],
            ["引用不合法时静默删掉该条引用照常算分", "表面成功率高", "直接违背 ADR-0002 评分 Fail-Closed 红线，让无证据支撑的幻觉分数污染用户能力画像", "拒绝"],
            ["`_substantive_stream` 偏移映射 + 有序省略号分段校验 + 虚词/长度门槛 + Fail-Closed `INVALID_QUOTE`", "零标点换行误杀、精确还原 `[start, end)` 原文切片、100% 阻断单字绕过与伪造引用", "需精心维护中英虚词过滤集与多模态匹配回执", "采纳（D9）"],
        ],
        "files": [
            {"path": "server/app/services/assessment_rubric.py", "change": "升级 `_substantive_stream`、`_is_trivial_substantive`、`match_answer_quote` 与 `_quotes`，为得分项及 `critical_errors` 输出 `quote_spans`", "why": "堵死单字/虚词/碎片省略绕过，消除跨行标点误判"},
            {"path": "server/tests/test_assessment_rubric.py", "change": "扩充 111 项回归与对抗测试（覆盖 exact/normalized/ellipsis 三模式、单字/虚词拒止、乱序省略拒止与 critical_errors 切片）", "why": "用对抗样本锁死评分护栏边界"},
        ],
        "code_snippets": [
            {
                "title": "实质字符流与原文坐标反查核心实现（assessment_rubric.py:215-275）",
                "explain": "同步维护 `chars` 与 `offsets` 平行数组，既忽略一切排版标点噪音，又能瞬间还原原文 `[first_start, last_end)` 切片并拦截短词/虚词：",
                "code": """def _substantive_stream(value: str) -> tuple[str, list[int]]:
    chars: list[str] = []
    offsets: list[int] = []
    for index, raw_ch in enumerate(value):
        norm = unicodedata.normalize('NFKC', raw_ch).lower()
        for ch in norm:
            if ch.isalnum() or ch == '_':
                chars.append(ch)
                offsets.append(index)
    return ''.join(chars), offsets

def _is_trivial_substantive(compact: str, *, min_len: int) -> bool:
    return (
        len(compact) < min_len
        or compact in _TRIVIAL_FILLER
        or all(ch in _CJK_PARTICLES for ch in compact)
    )""",
            }
        ],
        "verifications": [
            ["评分护栏与对抗样本套件", "111 项测试全部通过（单字“的”、纯虚词、单字省略拼接 100% 抛 INVALID_QUOTE）", "pytest tests/test_assessment_rubric.py -q"],
            ["全量 CI 判卷集成门禁", "与 assessment_worker / core_scoring 全链路联调零回归", "PR #76 GitHub Actions PASS"],
        ],
        "how_to_learn": [
            {
                "title": "第 1 步：打开 `server/app/services/assessment_rubric.py` 精读第 215–335 行",
                "body": "同时看懂 `match_answer_quote` 和下方的 `validate_judgement`：注意 `score > 0` 强制 `required=True` 校验 `answer_quotes`，而 `score < 4` 强制要求非空 `missing_points`——「得分靠原话证据，扣分靠明确缺口」，设计极其严密！",
            },
            {
                "title": "第 2 步：想透「为什么不用编辑距离模糊匹配」",
                "body": "把「不能保证幂等 vs 能保证幂等」这个反例背熟，面试官一听就明白你深刻理解技术问答判卷的语义脆弱性。",
            },
        ],
        "self_quiz": [
            {
                "q": "在 `validate_judgement` 中，如果考生某道题答得一塌糊涂得了 `0` 分（没有任何值得加分的原话），模型还需要硬编一条 `answer_quotes` 吗？",
                "a": "不需要！源码第 315 行明确设计为 `required=row['score'] > 0`：`0` 分项允许 `answer_quotes` 为空，但因为 `score < 4`，第 319 行强制要求模型填写 `missing_points` 说明具体缺口；只有给了分数（`score > 0`）或判定命中 `critical_errors` 时才强制要求原文直接引用，从机制上不逼模型造假！",
            },
            {
                "q": "当 `match_answer_quote` 发现模型输出的引用不在原答里、或者只是单字 `\"的\"` 时，系统会怎么处理？",
                "a": "严格遵循 ADR-0002 Fail-Closed 原则：立即抛出 `AssessmentJudgeError('INVALID_QUOTE', ...)` 拒绝生成无效成绩（交由 Worker 重试或标定异常），绝不把编造引用的不可信评分展示给用户或写入能力画像。",
            },
            {
                "q": "为什么跨句省略引用 `'先写预留记录...再异步结算'` 被允许，而 `'预...留...结...算'` 会被拦截？",
                "a": "因为当按 `...`/`…` 拆出多个片段时，D9 强制校验每个独立片段的实质长度 `min_len >= 2` 且非虚词，单字碎片拼贴会直接触发 `INVALID_QUOTE`。",
            },
        ],
        "elevator_pitch": "在 LLM-as-a-Judge 判卷链路中，为严守 ADR-0002 的 Fail-Closed 原则，我们要求模型在给分（`score > 0`）或标记关键错误时必须附上考生原话引用，由后端确定性校验。我在 D9 升级了 `assessment_rubric.py` 的 `match_answer_quote` 引擎：通过构建保留原文偏移下标的 NFKC 实质字符流，支持跨行空白/全半角标点归一化以及有序 `...`/`…` 跨句分段定位，精确输出 `[start, end)` 原文切片；同时引入分段 `min_len=2`、总长 `min_len=3` 及中英虚词黑名单拦截单字 `"的"` 绕过漏洞，且坚持不用编辑距离模糊匹配以防放行否定词篡改。",
        "interviewer_grill": [
            {
                "q": "引用校验证明了『这句话确实是考生说的』，但怎么证明大模型没有曲解这句话的意思乱给高分或低分？",
                "intent": "考察你对确定性代码护栏（D9）与统计校准评测（D1 Meta-Eval）分工边界的认知！",
                "a": "非常精准的边界追问！D9 解决的是**第一层：字面证据真实性（Evidence Grounding）**，100% 消灭凭空捏造原话和单字敷衍；而『引用的这句话到底值 2 分还是 4 分、有没有长度偏见（偏爱长废话）』属于**第二层：评分尺度校准（Judge Calibration）**——这正是我们紧接着在第 2 波 `D1` 构建人工逐项标定 Golden Set、计算 Weighted Cohen's κ 与长度偏见回归测试要解决的问题，两层叠加才构成完整的工业级评测体系。",
            },
            {
                "q": "每次对同一份长答案校验多条引用都重新跑一遍 NFKC 归一化会不会慢？",
                "intent": "考察代码级性能意识。",
                "a": "我们在 `_quotes(values, text)` 里已经做了预计算复用：对同一份考生作答只调用一次 `stream = _substantive_stream(text)`，然后把预计算好的 `(text_compact, text_offsets)` 通过 `_stream=stream` 传给该题的所有引用核验调用，时间复杂度严格保持线性。",
            },
        ],
        "red_lines": [
            "牢记真实模块名是 `server/app/services/assessment_rubric.py`（测试为 `server/tests/test_assessment_rubric.py`），且非法引用触发的是 Fail-Closed 抛 `AssessmentJudgeError('INVALID_QUOTE')` 拒出成绩，绝不是静默抹掉引用凑合算分。",
        ],
    },
]
