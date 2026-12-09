"""Wave 0 & Wave 1 Conversational Tutorials — Part 3: I1 & D9."""
from __future__ import annotations

SPECS_I1_D9 = [
    {
        "id": "I1",
        "wave": "第 0 波 · 收口与排雷",
        "priority": "P1",
        "title": "I1：重写架构总图 + 砍掉僵尸代码与 5 个空壳按钮（迎检前拆掉假布景板）",
        "pr_info": "PR #78 → dev (7bee713)",
        "one_line_soul": "把过时的说明书（ARCHITECTURE.md）按真实代码彻底重画，把没人调的废弃判卷死函数删干净，再把聊天页上 5 个「光有名字没真本事」的空壳工作流按钮全撤掉，保证面试官随便点哪儿都是实打实的真功夫！",
        "reassurance": "很多同学觉得项目按钮越多越厉害——大错特错！高级面试官最毒辣的一招，就是盯着你界面上的一排花哨按钮随便指一个问：『来，给我讲讲这个模式背后的状态机流转！』只要有一个是空壳，前面吹的全塌房。I1 就是帮你在上考场前把所有「假把式」全清掉，只留下真金不怕火炼的王牌！",
        "map_position": "I1 是咱们第 0 波排雷的收官之战：它把项目的门面说明书（`ARCHITECTURE.md`）、聊天工作流入口（`interview_workflow.py`）和考试接口（`exams.py`）全部理顺对齐，干干净净迈入第 1 波。",
        "svg_diagram": """
<svg viewBox="0 0 880 250" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="I1 拆掉假布景保留真碉堡图解">
  <rect x="10" y="10" width="860" height="230" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="28" y="32" width="376" height="186" rx="12" fill="#fff1f2" stroke="#fda4af"/>
  <text x="48" y="58" fill="#be123c" font-size="14" font-weight="bold">❌ 清理前：三处最怕面试官深究的虚胖点</text>
  <text x="48" y="90" fill="#881337" font-size="12.5">1. ARCHITECTURE.md 还是老黄历，跟代码对不上号</text>
  <text x="48" y="120" fill="#881337" font-size="12.5">2. exams.py 留着废弃的 _score_questions 死函数</text>
  <text x="48" y="150" fill="#881337" font-size="12.5">3. 聊天页摆了 6 个工作流，其中 5 个只是换句开场白：</text>
  <text x="64" y="175" fill="#be123c" font-family="monospace" font-size="12">prep / digest / project / review / boost (全下线!)</text>

  <text x="438" y="130" text-anchor="middle" fill="#0f6251" font-size="28" font-weight="bold">✂️</text>

  <rect x="472" y="32" width="380" height="186" rx="12" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="492" y="58" fill="#065f46" font-size="14" font-weight="bold">✅ I1 瘦身后：刀刀见肉，点哪儿都是真闭环</text>
  <text x="492" y="90" fill="#047857" font-size="12.5">1. 新版 ARCHITECTURE.md 精准对应真实双入口与 Worker</text>
  <text x="492" y="120" fill="#047857" font-size="12.5">2. 彻底删净判卷死代码，全站唯一走受控评分队列</text>
  <text x="492" y="150" fill="#047857" font-size="12.5">3. 工作流只留真正带 6 阶段门禁与乐观锁的 mock 面试！</text>
  <text x="492" y="180" fill="#065f46" font-size="12.2" font-weight="bold">4. 老数据库里的旧会话自动安全降级，绝不报 500！</text>
</svg>
        """,
        "diagram_caption": "一眼看懂 I1：拆掉 5 块纸糊布景板、清走地下室废火药、重绘精准作战地图",
        "jargon_dict": [
            ("空壳工作流（Shell Workflow）", "人话就是：界面上有个高大上的模式按钮，点进去其实后台根本没有独立的步骤检查和状态流转，仅仅换了一句提示词开场白。"),
            ("阶段门禁与乐观锁（Stage Gate & expected_revision）", "人话就是：像闯关游戏，没答完第 1 关不准跳第 2 关；而且每次推进都核对版本号，防止连点两下鼠标把关卡状态搞乱。"),
            ("读取侧安全降级（Read-Side Graceful Degradation）", "人话就是：新菜单上虽然把某道旧菜撤掉了，但老顾客翻看去年的历史账单时，系统不会报错死机，而是平平稳稳当普通记录展示出来。"),
        ],
        "core_triple": {
            "metaphor": "咱打个比方：这就好比迎检前打扫军营——墙上旧地图画了 6 座碉堡，其中 5 座只是木头搭的假布景，地下室还堆着早就不用的旧式火药桶（死代码 `_score_questions`）。最聪明的指挥官绝不会糊弄检查团，而是果断拆掉 5 座假布景、清走废火药、把唯一那座钢筋混凝土真碉堡（`mock` 六步模拟面试）擦得锃亮，再画一张跟现场一模一样的新地图（`ARCHITECTURE.md`）！",
            "story": [
                "你想啊，为什么聊天页里既有 `AgentRole`（角色视角：面试官、教练、简历顾问等），以前又搞了 6 个 `Workflow`（工作流）？如果只是换个说话语气，用轻量的角色视角就够了；一旦叫『工作流』，面试官就会默认你后台有严格的状态流转图！",
                "一查代码，只有 `mock`（完整模拟面试）在 `mock_interview.py` 里有实打实的六阶段推进、准入检查和版本号防冲突保护，另外 5 个全是空架子！留着它们百害无一利。",
                "但直接删掉那 5 个名字有个隐藏陷阱：万一数据库里以前存的旧聊天记录里还写着 `{\"id\": \"prep\"}` 怎么办？如果硬删枚举，用户一点开老聊天记录直接弹 500 崩溃！所以我们在写入口收紧的同时，专门写了 `normalize_workflow` 在读取时把已退役的名字温柔地转回 `None`（普通聊天），稳稳当当！",
            ],
            "eng_summary": "记住这句话：I1 通过将 `WorkflowId` 严格收敛至具备后端阶段状态门禁的 `Literal['mock']`、提供 `normalize_workflow` 保障存量历史数据读兼容、清除 `exams.py` 废弃判卷死分支并按真实拓扑重写 `ARCHITECTURE.md`，实现了产品界面、工程文档与源码实现的 100% 诚实对齐。",
        },
        "slow_dives": [
            {
                "title": "慢放深挖 1：下线旧功能时，为什么「写入口一刀切」和「读出口留活路」必须分开写？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！不管你在哪家大厂干活，只要涉及「下线一个老枚举值」，这都是区分初级和高级工程师的标准动作。",
                    "新手下线功能，直接去数据库模型和返回结构里把那 5 个词一删了事。上线当天晚上就会接到报警电话：老用户一打开去年的历史列表，后端反序列化数据库 JSON 发现不认识 `'prep'` 这个词，当场抛 `ValidationError` 变 500 故障！",
                    "高手的做法永远是**「严进宽出」**：在接收前端新建和修改请求的模型 `WorkflowChange` 里，严格限制只许传 `'mock'`（严进，杜绝再产生一丁点新脏数据）；而在从数据库往外读老会话的 `normalize_workflow` 函数里，遇到不在现役名单里的旧词，安安静静返回 `None` 当普通会话展示（宽出，老数据永远不崩）！",
                ],
                "golden_quote": "功能下线必须遵循「写路径强收敛、读路径软降级」原则，在不跑全表破坏性数据迁移的前提下保证存量历史记录 100% 可读。",
            },
        ],
        "tiny_code": {
            "real_files": ["ARCHITECTURE.md", "server/app/services/interview_workflow.py", "server/app/api/v1/exams.py"],
            "intro": "来看 `interview_workflow.py` 里这短短几行「严进宽出」的教科书级写法：",
            "snippet": """WorkflowId = Literal["mock"]
STEPS: dict[WorkflowId, tuple[str, ...]] = {
    "mock": ("面试准备", "自我介绍", "技术问答", "系统设计", "行为问题", "复盘报告"),
}

def normalize_workflow(raw: object) -> dict | None:
    if isinstance(raw, dict) and raw.get("id") in STEPS:
        return raw
    return None""",
            "line_by_line": [
                ('WorkflowId = Literal["mock"]', "写入口铁门焊死：现在新建工作流只认 `mock` 这一块真招牌！"),
                ('STEPS = {"mock": (...)}', "明确定义模拟面试的 6 个真实闯关步骤。"),
                ('if isinstance(raw, dict) and raw.get("id") in STEPS: return raw', "读历史数据时检查：是现役的 `mock` 就正常返回。"),
                ("return None", "如果是以前下线的旧空壳名字，不报错、不炸锅，温柔返回 `None` 退回普通聊天模式！"),
            ],
        },
        "recite_30s": "在进入底层网关重构前，我先做了 I1 架构去虚胖与文档对齐：一是主动砍掉了聊天页里 5 个只有提示词差异、没有独立后端状态机的空壳工作流，只保留有真实 6 阶段准入门禁和乐观锁保护的 `mock` 模拟面试，同时在读取侧用 `normalize_workflow` 做平滑降级保护老会话不报错；二是清理了 `exams.py` 里废弃的判卷死代码；三是对照最新源码重写了 `ARCHITECTURE.md`，保证面试和代码审计点到哪一处都跟真实实现严丝合缝。",
        "followups": [
            {
                "q": "什么情况下才值得单独建一个 Workflow（工作流），什么情况下只换个 Prompt 角色就够了？",
                "why_ask": "考你对 Agent 架构抽象层级的判断力。",
                "opening_line": "核心分水岭在于「需不需要跨轮次强制守住阶段准入与状态锁」：",
                "points": [
                    "如果只是说话风格和侧重点不同（比如偏重简历 STAR 法则还是偏重概念讲解），用无状态的 `AgentRole` 视角指令最轻量。",
                    "只有像 `mock` 模拟面试这样必须按阶段推进、校验 `answer_ready`、用 `expected_revision` 防并发乱序的闭环任务，才值得上状态机。",
                ],
            },
            {
                "q": "你们现在保留的 `mock` 工作流还有什么可以继续深化的地方？",
                "why_ask": "看你知不知道下一步演进方向（对应清单 B3）。",
                "opening_line": "目前 `mock` 的 6 个阶段还是固定线性顺序推进，第 3 波我们会把它升级成条件状态图：",
                "points": [
                    "根据候选人当轮回答的确定性评估信号动态分支——答得好直接追问深水区，卡壳了给阶梯提示，而不是机械走完固定 6 步，同时继续严守『大模型不直接写数据库状态列』的安全边界。",
                ],
            },
            {
                "q": "删老代码的时候，你怎么确认真的没有任何隐藏角落还在调用它？",
                "why_ask": "考察重构安全基本功。",
                "opening_line": "四步交叉验证，绝不凭感觉删：",
                "points": [
                    "① 全仓符号与字符串搜索（含路由路径和前端类型）；② 前端 `knip` 与后端 `ruff` 未使用符号扫描；③ 考虑数据库存量 JSON 反序列化兼容；④ 跑一遍 F3 零豁免全量 2,000+ 集成测试。",
                ],
            },
        ],
        "red_lines": [
            "面试介绍项目时，千万别再去提已经删掉的那 5 个空壳名字（`prep/digest/project/review/boost`），大大方方主讲 `mock` 模拟面试和考卷评估主闭环！",
        ],
    },
    {
        "id": "D9",
        "wave": "第 1 波 · 原生多轮网关底座与评分护栏",
        "priority": "P0",
        "title": "D9：判卷原话引用护栏（既防换行标点误伤好人，又防单字 `'的'` 蒙混过关）",
        "pr_info": "PR #76 → dev (31a7bd9)",
        "one_line_soul": "大模型给考生打分时必须从考生原话里摘出「呈堂证供」：我们写了一把带坐标反查的精密标尺，既允许跨行、全半角标点和合理的 `...` 省略号，又死死拦住只引一个 `'的'` 字凑数的假证据，而且一旦证据造假立刻拒出假成绩！",
        "reassurance": "欢迎来到第 1 波核心重头戏！别怕，D9 的原理特别好玩，就像当包青天审案核对证词录音。这一篇里藏着两个面试官听到会拍大腿叫绝的设计：**第一，怎么把标点空格全扒光比对之后，还能精准找回原话在第几个字到第几个字？第二，为什么我们打死也不用「编辑距离模糊匹配」？** 把这两点听懂，评估题你稳拿高分！",
        "map_position": "在 InterviewBuddy 的灵魂模块「双轨考卷评分引擎（`assessment_rubric.py`）」里，大模型判卷官输出分数后，必须先过 D9 这道铁面无私的「证物核验关」，核验通过才准落库算分。",
        "svg_diagram": """
<svg viewBox="0 0 880 290" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="D9 证物核验四步闯关图">
  <rect x="10" y="10" width="860" height="270" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>

  <rect x="24" y="38" width="198" height="92" rx="12" fill="#1e3a5f"/>
  <text x="123" y="66" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">第 1 步 · 扒掉标点记门牌</text>
  <text x="123" y="89" text-anchor="middle" fill="#bfdbfe" font-size="11.5">全半角统一 + 转小写</text>
  <text x="123" y="108" text-anchor="middle" fill="#fde68a" font-size="11.5">只留实字，同步记原文下标！</text>

  <line x1="222" y1="84" x2="254" y2="84" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="254" y="38" width="204" height="92" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="356" y="66" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="bold">第 2 步 · 省略号拆段排队</text>
  <text x="356" y="89" text-anchor="middle" fill="#334155" font-size="11.5">遇到 ... 或 … 拆成前后几段</text>
  <text x="356" y="108" text-anchor="middle" fill="#1e3a8a" font-size="11.5">每段至少 2 个实字且按序出现</text>

  <line x1="458" y1="84" x2="490" y2="84" stroke="#1d4ed8" stroke-width="2.2"/>

  <rect x="490" y="38" width="204" height="92" rx="12" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="592" y="66" text-anchor="middle" fill="#065f46" font-size="13" font-weight="bold">第 3 步 · 拦住单字与废话</text>
  <text x="592" y="89" text-anchor="middle" fill="#047857" font-size="11.5">总实字数必须 ≥ 3</text>
  <text x="592" y="108" text-anchor="middle" fill="#047857" font-size="11.5">全虚词("的了呢")直接轰走！</text>

  <line x1="694" y1="84" x2="726" y2="84" stroke="#0f6251" stroke-width="2.2"/>

  <rect x="726" y="38" width="130" height="92" rx="12" fill="#0f6251"/>
  <text x="791" y="66" text-anchor="middle" fill="#ffffff" font-size="13" font-weight="bold">第 4 步 · 画线定位</text>
  <text x="791" y="89" text-anchor="middle" fill="#a7f3d0" font-size="11.5">反查门牌号返回</text>
  <text x="791" y="108" text-anchor="middle" fill="#fde68a" font-size="11.5">[start, end) 高亮区间</text>

  <rect x="24" y="154" width="408" height="104" rx="10" fill="#fff1f2" stroke="#fda4af"/>
  <text x="42" y="180" fill="#be123c" font-size="13" font-weight="bold">🚫 当场拍惊堂木拒收（抛 INVALID_QUOTE 拒出成绩）：</text>
  <text x="42" y="204" fill="#881337" font-size="12">• 偷懒引单字："的"、"是"（太短，毫无信息量）</text>
  <text x="42" y="225" fill="#881337" font-size="12">• 废话凑字数："的了呢"、"this is the"（命中虚词黑名单）</text>
  <text x="42" y="246" fill="#881337" font-size="12">• 碎字乱拼贴："分...布...式"（省略号每段不足 2 个实字）</text>

  <rect x="448" y="154" width="408" height="104" rx="10" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="466" y="180" fill="#065f46" font-size="13" font-weight="bold">✅ 精准放行并标出原文位置：</text>
  <text x="466" y="204" fill="#047857" font-size="12">• 标点大小写微差：原文"（KV-Cache）" ↔ 引用"(kv cache)"</text>
  <text x="466" y="225" fill="#047857" font-size="12">• 跨行摘录折叠：原文分两行写 ↔ 引用合成一行空格</text>
  <text x="466" y="246" fill="#047857" font-size="12">• 合理长句缩写："先写预留账本…再异步结算差额"</text>
</svg>
        """,
        "diagram_caption": "一眼看懂 D9：既不冤枉因标点换行产生微差的真引用，也绝不放过单字虚词凑数的假证据",
        "jargon_dict": [
            ("LLM-as-a-Judge（大模型当裁判）", "人话就是：让大模型扮演面试官给考生的主观题回答打分写评语。最大风险就是它容易「脑补」考生没说过的话。"),
            ("answer_quotes / quote_spans（原话引用与原文切片坐标）", "人话就是：大模型打分时必须抄下来的「考生原话证词」，以及这段话在考生原文里从第几个字开始到第几个字结束的「荧光笔划线坐标」。"),
            ("NFKC 归一化（Unicode 兼容等价标准形）", "人话就是：专治全角半角的「整形美容仪」——把中文全角字母数字和特殊连字符统统拉平变成标准半角格式。"),
            ("编辑距离（Levenshtein Distance）", "人话就是：算两句话差了几个字的模糊相似度算法。**注意：我们在判卷引用里故意不用它！**下面慢放室重点讲为什么！"),
        ],
        "core_triple": {
            "metaphor": "咱一直用**「法官核对庭审笔录」**来想：大模型判卷官要想给考生加分或者判重大错误，不能空口白牙瞎说，必须指着考生的答卷说『你看他这句原话是这么写的』。以前的老书记员太死板——考生写的是中文括号，判卷官抄成英文括号或者中间用了个省略号 `...`，老书记员就掀桌子说查无此话（误伤好人）；可要是判卷官耍滑头只抄了一个『的』字，老书记员一看答卷里真有『的』字，居然盖章放行了（放走坏人）！D9 就是换上了一位既通情达理（自动忽略标点换行全半角）又铁面无私（单字虚词一律轰出去）的金牌书记员。",
            "story": [
                "咱们设想一个特别真实的翻车场景：考生写了一大段 500 字的回答，大模型犯懒或者产生了幻觉，在 `answer_quotes`（原话证据）里只填了一个字：`\"的\"`。",
                "在没升级 D9 之前，代码只检查 `quote in text`——500 字的中文回答里怎么可能没有 `\"的\"` 字呢？于是检查瞬间通过！前端界面上就会出现极其滑稽的一幕：系统高亮了考生文章里的一个『的』字，说这是他掌握了分布式锁的核心证据！要是被面试官看到这一幕，咱们整个评分系统的公信力就全完了。",
                "反过来，当模型认认真真摘录了考生跨两行写的长句，并用 `...` 省略了中间二十个字的废话时，老代码因为找不到一字不差的连续子串，直接报错废掉了整份成绩单。D9 把这两头一齐治得服服帖帖！",
            ],
            "eng_summary": "记住这句话：D9 在 `assessment_rubric.match_answer_quote` 中通过构建保留原文字符偏移映射的 NFKC 实质字符流，实现了跨排版/标点的归一化匹配与有序省略号分段定位，同时以最小实质长度与中英虚词黑名单封堵了短词绕过漏洞，并严格执行 `INVALID_QUOTE` Fail-Closed 拒出假成绩。",
        },
        "slow_dives": [
            {
                "title": "慢放深挖 1（王炸考点！）：为什么我们宁死也不用「编辑距离（模糊匹配）」来核对原话引用？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！十个面试官有九个会问你：『既然怕大模型抄原话时有点小出入，你直接调个现成的编辑距离算法（比如相似度超过 85% 就算匹配成功）不就完了吗？干嘛自己写一套去标点字符流？』",
                    "听到这个问题，你心里先乐开花——因为他撞到你的枪口上了！咱打个比方你就秒懂：",
                    "假设考生在答卷上写的是：**『只靠 Redis 过期时间，不能完全保证分布式锁的安全性』**（一共 22 个字，回答得非常正确！）。",
                    "结果大模型抽风看走眼了，抄成了：**『只靠 Redis 过期时间，能完全保证分布式锁的安全性』**（漏了一个『不』字，扣了考生的分！）。",
                    "你算算看：22 个字里对了 21 个字，**编辑距离相似度高达 95.4%！** 如果你用了模糊匹配，系统会高高兴兴地盖章通过，冤枉考生说出了意思完全相反的错话！",
                    "而我们的方案呢？**只脱掉标点、空格、换行和大小写这些「外衣」，里面的每一个汉字、每一个英文字母数字（实词与否定词）必须 100% 一字不差！** 少一个『不』字，立刻当场拦截！这就是懂业务的工程师和只会调库的人的本质区别！",
                ],
                "golden_quote": "技术问答差一个否定词（如『能』与『不能』）结论完全相反，编辑距离高达 95% 的模糊匹配会放行致命语义篡改；我们只归一化排版与标点，对实质字符坚持 100% 精确对齐。",
            },
            {
                "title": "慢放深挖 2：把标点和空格全删掉之后，怎么知道这句话原来在考卷的第几个字到第几个字？",
                "spoken_walkthrough": [
                    "咱再来拆解那个巧妙的小机关：前端网页需要把考生原话用荧光笔标黄，所以后端必须返回原文的起止门牌号 `[start, end)`。",
                    "可你把原话 `\"（A B）\"` 里的括号和空格删掉变成 `\"ab\"` 之后，字数都变少了，怎么找回原来的位置呢？",
                    "办法极其聪明，叫**「双排平行小本本」**（`_substantive_stream`）：我们从头扫一遍考生原文，每挑出一个实实在在的字放进左手边的紧凑字符串 `chars` 里，就顺手在右手边的门牌号列表 `offsets` 同一个位置记下：『这个字原本住在原文的第几号房间』！",
                    "等在 `chars` 里找到匹配位置 `pos` 之后，低头看一眼右手边同样位置的门牌号 `offsets[pos]`，一秒钟就拿到了考生原文一字不差的真实起止坐标！",
                ],
                "golden_quote": "在剥离标点空白构建紧凑字符流时同步维护平行下标数组 offsets，即可在 O(1) 时间内将归一化匹配区间无损反查回原文切片坐标。",
            },
            {
                "title": "慢放深挖 3：如果考生交了白卷或者某一点完全漏答得 0 分，原文里压根没提这事，逼大模型引原话岂不是逼良为娼？",
                "spoken_walkthrough": [
                    "这个问题特别有水平！你想啊：考生漏答了「死锁预防」，得了 0 分。他答卷里本来就没写这四个字，如果你强迫大模型必须填一条 `answer_quotes`，大模型为了交差就只能瞎编一句！",
                    "所以你看我们在 `validate_judgement` 里是怎么设计的：**只有给了分数（`score > 0`）或者判定犯了预设致命错误（`critical_errors`）时，才强制要求交出原话引用（`required=True`）！** 如果是 0 分漏答，`answer_quotes` 允许留空，但因为没拿满分（`score < 4`），系统强制要求填写另一个字段 `missing_points`（缺失要点说明）！",
                    "你看：**得分必须拿原话当奖状，扣分必须拿缺失点当诊断书**，既不放纵造假，也绝不逼模型瞎编！",
                ],
                "golden_quote": "得分（score > 0）与致命错误强制锚定原话 quote_spans，失分（score < 4）强制填写 missing_points 缺口——分清『在场证据』与『遗漏缺口』，从 Schema 机制上消除逼模型造假的诱因。",
            },
        ],
        "tiny_code": {
            "real_files": ["server/app/services/assessment_rubric.py", "server/tests/test_assessment_rubric.py"],
            "intro": "来看 `assessment_rubric.py` 里建立「双排平行小本本」和拦截短词虚词的真实核心代码：",
            "snippet": """def _substantive_stream(value: str) -> tuple[str, list[int]]:
    chars, offsets = [], []
    for index, raw_ch in enumerate(value):
        for ch in unicodedata.normalize('NFKC', raw_ch).lower():
            if ch.isalnum() or ch == '_':
                chars.append(ch)
                offsets.append(index)
    return ''.join(chars), offsets""",
            "line_by_line": [
                ("chars, offsets = [], []", "准备好两本平行小账本：一本记干净的实字，一本记它在原文的门牌号。"),
                ("unicodedata.normalize('NFKC', raw_ch).lower()", "先把全角字符拉平成标准半角，再统一转成小写字母。"),
                ("if ch.isalnum() or ch == '_':", "标点符号、空格、换行统统不要，只留中英文实字、数字和下划线。"),
                ("chars.append(ch); offsets.append(index)", "每存一个实字，同步记下原文位置 `index`；后面再配合 `min_len=3` 和虚词表把 `'的'` 字彻底拦死！"),
            ],
        },
        "recite_30s": "为了防止大模型判卷时脑补考生没说过的话，我们强制要求模型在给分或报致命错误时附上考生原话引用，由 `assessment_rubric.py` 确定性核验。我在 D9 升级了这套匹配引擎：通过同步维护实质字符流与原文偏移数组，兼容了跨行空白、全半角标点以及有序 `...` 省略号分段定位，能精确反查出前端高亮区间；同时用实质长度下限和中英虚词黑名单堵死了引单个『的』字绕过的漏洞，并且故意不用编辑距离模糊匹配，防止放行漏掉『不』字这类致命语义篡改，核验失败一律 Fail-Closed 拒出假成绩。",
        "followups": [
            {
                "q": "发现某条引用核验不过时，你们是悄悄把那条评语删掉继续给分，还是怎么处理？",
                "why_ask": "考你是否真的遵守 Fail-Closed 评分严肃性。",
                "opening_line": "绝不静默拼凑假分数，而是严格执行 `ADR-0002` Fail-Closed 抛出 `INVALID_QUOTE` 拒出无效成绩：",
                "points": [
                    "一旦模型在某项得分上编造了不存在的原话，说明当次判卷推理已经失真，交给外层评分 Worker 按受控策略重试或诚实标记异常重评，绝不让脏分数污染用户的长期能力画像。",
                ],
            },
            {
                "q": "D9 证明了『这句话确实是考生写的』，但怎么证明大模型给的分数档位跟人类资深面试官是一致的？",
                "why_ask": "考察护栏校验（Grounding）与裁判元评估（Judge Meta-Eval）的完整视野。",
                "opening_line": "这正是我们划分的两道防线：D9 管『证据真不真』，第 2 波的 D1 管『给分准不准』：",
                "points": [
                    "D9 用确定性代码 100% 消灭无中生有的假引用。",
                    "紧接着在 D1 我们构建人工逐项标定 0~4 分的 Golden Set（含长篇废话对抗样本），离线测算模型与人类打分的 Weighted Cohen's κ 一致率与长度偏见。",
                ],
            },
            {
                "q": "如果模型用省略号写 `\"分...布...式\"` 把文章里隔得很远的三个单字拼起来，能混过去吗？",
                "why_ask": "抠省略号匹配的边界漏洞。",
                "opening_line": "混不过去！我们对省略号切分出来的每一小段都加了独立门槛：",
                "points": [
                    "只要包含省略号拆成多段，代码强制要求**每一段独立实质长度至少 ≥ 2 个字且不能是虚词**，同时各段必须按 `cursor` 严格先后顺序出现，单字拼贴会直接报 `INVALID_QUOTE`。",
                ],
            },
        ],
        "red_lines": [
            "记准真实代码文件名是 `server/app/services/assessment_rubric.py`（函数叫 `match_answer_quote`），千万别记错成别的名字！",
        ],
    },
]
