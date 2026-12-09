"""Wave 3 Tech-Tutor Specs — Track 3-C: Bidirectional Memory Governance (C5)."""
from __future__ import annotations

SPECS_MEMORY = [
    {
        "id": "C5",
        "group": "轨道 3-C · 双向记忆闭环与冲突演化",
        "priority": "P0",
        "title": "C5：不许在只读窗口偷改账本！双向记忆「提取→确认→顶替→撤回」全生命周期",
        "meta_note": "PR #101 (a5242e3) · server/app/services/memory_context.py · memory-c5-lifecycle-20261202.json",
        "one_line_soul": (
            "拔掉 `GET /memory` 只读接口偷偷写库的反模式毒刺，打通多类型 `ACTIVE` 记忆带预算注入 `study_chat`，"
            "并新增回合后轻量候选记忆提取与 `supersedes_id` 同槽位冲突原子顶替链，实现「说一句话→提候选→点确认→旧记忆自动退位→撤回立刻失忆」的完整闭环。"
        ),
        "reassurance": (
            "很多候选人简历上写「实现了 Agent 长期记忆」，面试官只问两句就露馅：第一句「用户上个月说想去字节，今天改口说只看外企，你库里两条都在怎么办？」；"
            "第二句「要是大模型听岔了瞎记一条假经历，怎么防止它越传越真？」。咱们 C5 把这两个灵魂拷问用最干净的数据库状态机彻底焊死了！"
        ),
        "map_position": (
            "横跨考试完成钩子（assessment_worker）、聊天前取证注入（`build_memory_context`）、Agent 只读工具（`get_user_memory`）、"
            "聊天后异步提取（`extract_and_persist_turn_memories`）与记忆审批接口（`api/v1/memory.py`）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 900 265" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C5 双向记忆生命周期与冲突替代图">
  <rect x="8" y="8" width="884" height="249" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="45" width="186" height="175" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="117" y="73" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">① 回合后轻量提取</text>
  <text x="36" y="100" fill="#334155" font-size="12">用户在聊天中主动表达：</text>
  <text x="36" y="122" fill="#1d4ed8" font-size="11.5">“更正下，目标改成上海外企”</text>
  <text x="36" y="148" fill="#334155" font-size="12">过滤疑问句，识别槽位：</text>
  <text x="36" y="170" fill="#0f6251" font-size="11.5" font-weight="bold">slot = career_target_role</text>
  <text x="36" y="194" fill="#64748b" font-size="11.5">查出同槽位旧 ACTIVE #12</text>
  <text x="226" y="132" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="244" y="45" width="200" height="175" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="344" y="73" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">② 候选待审隔离区</text>
  <text x="256" y="102" fill="#78350f" font-size="12">status = CANDIDATE</text>
  <text x="256" y="126" fill="#b45309" font-size="12" font-weight="bold">supersedes_id = #12</text>
  <text x="256" y="154" fill="#be123c" font-size="11.5" font-weight="bold">⛔ 未确认前严禁注入聊天！</text>
  <text x="256" y="178" fill="#78350f" font-size="11.5">防止模型把随口一提当圣旨</text>
  <text x="460" y="132" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="478" y="45" width="196" height="175" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="576" y="73" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">③ 一键确认 · 原子顶替</text>
  <text x="490" y="102" fill="#064e3b" font-size="12">新记忆 #19 → ACTIVE</text>
  <text x="490" y="126" fill="#064e3b" font-size="12">旧记忆 #12 → SUPERSEDED</text>
  <text x="490" y="150" fill="#064e3b" font-size="11.5">superseded_by = #19</text>
  <text x="490" y="178" fill="#0f6251" font-size="11.5" font-weight="bold">+ 级联失效依赖旧记忆的计划</text>
  <text x="690" y="132" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="706" y="45" width="170" height="175" rx="12" fill="#fff1f2" stroke="#fda4af"/>
  <text x="791" y="73" text-anchor="middle" fill="#9f1239" font-size="13.5" font-weight="bold">④ 读纯洁 + 随时撤回</text>
  <text x="718" y="102" fill="#881337" font-size="12">GET /memory 纯只读 0 写</text>
  <text x="718" y="126" fill="#881337" font-size="12">build_memory_context</text>
  <text x="718" y="148" fill="#881337" font-size="11.5">Token 预算内带出处注入</text>
  <text x="718" y="176" fill="#be123c" font-size="11.5" font-weight="bold">撤回 DISMISSED → 下一轮零引用</text>
</svg>""",
        "diagram_caption": "图注：端到端回执见 docs/benchmarks/memory-c5-lifecycle-20261202.json，覆盖提取、确认、冲突顶替、撤回失忆四步闭环。",
        "jargon_dict": [
            ("HTTP GET Idempotency & Read Purity（只读接口纯洁性）", "浏览器刷新一下页面发个 GET 请求，绝对不允许偷偷往数据库里插记录并 commit！写操作必须挂在真正的业务事件钩子上。"),
            ("CANDIDATE → ACTIVE → SUPERSEDED / DISMISSED", "记忆的四态户口本：刚听到的叫「待核实草稿（CANDIDATE）」，本人点头才转正成「现行有效（ACTIVE）」，被新说法顶掉叫「已废止旧版（SUPERSEDED）」，本人划掉叫「已撤回（DISMISSED）」。"),
            ("Singleton Slot（单例记忆槽位）", "像「当前目标岗位」「首选编程语言」这种同一时刻只能有一个现行答案的抽屉格，塞进新文件时自动挂钩准备替换旧文件。"),
            ("supersedes_id / superseded_by（双向演化指针）", "新记忆指明「我顶替的是 12 号老记忆」，老记忆也记下「我是被 19 号新记忆接班的」，来龙去脉全可审计。"),
        ],
        "core_triple": {
            "metaphor": (
                "把个人记忆库想成公司的《正式人事档案柜》：第一，员工去档案室窗口借阅复印（`GET /memory`），管理员绝不能趁机偷偷往柜子里塞新表；"
                "第二，聊天时听到员工提了一嘴新意向，秘书只能先写张便利贴贴在「待本人签字栏（`CANDIDATE`）」，员工没签字前，任何部门开会不准拿它当依据；"
                "第三，一旦员工签字确认新岗位意向，旧意向表当场盖上「已作废（`SUPERSEDED`）」红章收进历史袋！"
            ),
            "story": [
                "深度代码审计时揪出了两个会让面试官当场皱眉的破绽：① 主聊天 `study_chat.py` 居然只读了项目记忆，用户辛辛苦苦确认的 `CareerGoal` 和 `LearningObservation` 压根没接进对话；② `api/v1/memory.py` 竟在 `GET /memory` 查询接口里直接跑 `capture_exam_completion_memory` 并 `commit()`！",
                "你想想，如果前端轮询或双开标签页并发发两个 `GET /memory`，只读请求瞬间变成数据库写锁竞争，完全违背 REST 幂等规范！",
                "我们在 C5 彻底拆除了 `GET /memory` 的写副作用（迁入判卷完成事件钩子），补齐了 `build_memory_context` 有预算注入与回合后 `SINGLETON_SLOTS` 冲突检测，让记忆真正活了起来。",
            ],
            "eng_summary": (
                "记住这句话：可靠的 Agent Memory 必须守住三条铁律——只读接口零写副作用、未确认候选记忆零上下文污染、"
                "同槽位新旧记忆通过 `supersedes_id` 事务级原子更替并级联失效下游缓存。"
            ),
        },
        "slow_dives": [
            {
                "title": "慢放 1：为什么回合后提取出来的记忆不能直接标成 `ACTIVE` 立刻生效，非要多一步 `CANDIDATE`？",
                "spoken_walkthrough": [
                    "你可能觉得：自动提取直接生效不是更丝滑、「更智能」吗？但放到严肃求职辅导场景，这恰恰是灾难的开始！",
                    "假设候选人在模拟面试时举了个假设例子：「假如我现在负责日活千万的支付网关……」，如果提取器不分青红皂白直接写成 `ACTIVE` 记忆，下一轮简历顾问就会真以为你干过支付网关，开始帮你往简历上编造假履历！",
                    "因此我们一方面在提取器里用 `_QUESTION_FORM_RE` 严厉过滤疑问句和假设句，另一方面强制所有自动提取项落入 `CANDIDATE` 隔离态——只有用户在界面或 HITL 卡片点确认后才晋升为 `ACTIVE`。",
                ],
                "golden_quote": "自动提取追求高召回，上下文注入追求零幻觉；用 CANDIDATE 审批隔离墙把「机器猜测」与「用户授权事实」解耦，是防止记忆自激污染的唯一正道。",
            },
            {
                "title": "慢放 2：旧记忆变成 `SUPERSEDED` 后，之前基于旧记忆生成的每日学习计划怎么办？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！很多系统改了记忆表就拍拍屁股走人，结果记忆改成了「冲刺 Go 微服务」，首页挂着的学习任务还是上周按旧记忆排的「前端 React 专项」！",
                    "在我们的确认与替代事务里，一旦旧 `MemoryItem` 被标记为 `SUPERSEDED` 或 `DISMISSED`，会同步调用 `invalidate_memory_dependents(session, workspace_id, old_mem.id)`，把依赖该记忆 ID 的下游产物打上需重算标记，做到全链路状态自洽。",
                ],
                "golden_quote": "记忆治理不能止步于单表 CRUD；旧记忆退位时必须沿着血缘边触发下游依赖失效（Cascade Invalidation），才能消除跨模块状态撕裂。",
            },
        ],
        "tiny_code": {
            "real_files": [
                "server/app/ai/memory/long_term/",
                "server/app/api/v1/memory.py",
                "docs/benchmarks/c8-memory-nli-20261207.json",
            ],
            "intro": "看 `memory_context.py` 中处理同槽位冲突检测并构造 `CANDIDATE` 记忆的真实源码：",
            "snippet": """slot = str(raw.get("slot") or infer_memory_slot(mtype, content))
conflicting, is_exact_active = detect_conflicting_active_memory(
    active_items, mtype=mtype, content=content, slot=slot,
)
meta: dict[str, Any] = {"slot": slot, "scope": "user_statement"}
supersedes_id: int | None = None
if conflicting is not None:
    supersedes_id = conflicting.id
row = MemoryItem(
    workspace_id=workspace_id, mtype=mtype, content=content,
    status=MemoryItem.STATUS_CANDIDATE, supersedes_id=supersedes_id, meta=meta,
)""",
            "line_by_line": [
                ("slot = str(raw.get('slot') or infer_memory_slot(mtype, content))", "识别这句话属于哪个单例抽屉格（比如求职目标岗 `career_target_role`）。"),
                ("detect_conflicting_active_memory(active_items, ...)", "在当前活跃记忆里核查是否存在同槽位但表述冲突的现役老记录。"),
                ("supersedes_id = conflicting.id", "只要存在同槽位冲突老前辈，立刻把它的 ID 挂到 `supersedes_id` 演化指针上。"),
                ("status=MemoryItem.STATUS_CANDIDATE, meta=meta", "带 `scope='user_statement'` 先进候选隔离区，等用户确认后原子完成新旧更替！"),
            ],
        },
        "recite_30s": (
            "在 C5 双向记忆治理中，我解决了三个核心工程问题：第一，移除了 `GET /memory` 只读查询里的考试记忆写入副作用，将其归位到判卷完成钩子，恢复 HTTP 幂等语义；"
            "第二，实现带 Token 预算控制的 `build_memory_context`，把全类型已确认 `ACTIVE` 记忆带来源标签接入 `study_chat` 与 `get_user_memory` 工具，严格拦截未确认候选；"
            "第三，新增回合后候选记忆提取与 `SINGLETON_SLOTS` 冲突检测，自动关联存量 `ACTIVE` 记忆的 `supersedes_id`，用户确认时原子完成新旧状态切换并级联失效下游依赖。"
        ),
        "followups": [
            {
                "q": "回合后记忆提取如果放在主请求里同步跑，会拖慢流式回复的结束时间吗？",
                "why_ask": "考察主链路延迟保护与容错隔离。",
                "opening_line": "不会拖慢首字与正文流式输出，它在流式回复已落库 `completed` 之后才用独立短事务执行，且异常完全隔离。",
                "points": [
                    "`study_chat.py` 在 `publish(status='completed')` 推送完流结束帧后，才开启独立 `SessionLocal` 执行轻量提取；",
                    "外层包有非阻塞异常捕获并打结构化日志，即便提取失败也绝不影响用户已收到的完整回答。",
                ],
            },
            {
                "q": "系统自己判卷得出的失分观察（`LearningObservation`），允许聊天提取器或大模型工具直接伪造覆盖吗？",
                "why_ask": "考察 InterviewBuddy 核心归因铁律（用户自述 ≠ 独立评分证据）。",
                "opening_line": "绝对禁止！我们在 Schema 层做了严格的记忆类型白名单隔离。",
                "points": [
                    "无论是回合后对话提取还是 K2 的 `propose_memory_candidate` 工具，只允许提议 `CareerGoal`、`Preference`、`LearningPreference`、`ProjectDecision` 四类用户主权记忆；",
                    "反映能力水平的 `LearningObservation` 与 `KnowledgeGapSignal` 只能由独立判卷流水线凭真实答卷证据写入，大模型和口头对话无权篡改。",
                ],
            },
            {
                "q": "用户后来反悔把一条 `ACTIVE` 记忆点撤回（`DISMISSED`），之前聊天记录里提过它的内容怎么办？",
                "why_ask": "考察动态记忆注入与历史消息的关系。",
                "opening_line": "`build_memory_context` 每轮实时按 `status == 'ACTIVE'` 重建记忆块，撤回后下一轮系统上下文立即归零。",
                "points": [
                    "因为我们在 C7/C5 中没有把记忆硬焊死在历史消息正文里，而是作为当轮动态 `user_memory` 证据块按需装配，撤回即刻生效，端到端回归测试已验证下一轮注入数为 0。",
                ],
            },
        ],
        "red_lines": [
            "C5 先搭好了只读安全、CANDIDATE 隔离审批、`supersedes_id` 演化链与下游级联失效底座；第 6 波 C8 已删除旧固定句式正则与写死槽位，升级为异步受限结构化抽取 + 512d PG HNSW 语义召回 + 开放域 NLI 冲突判定（`ADD|SUPERSEDE|NOOP`，真模型实测提取 16/16、NLI 12/12，见 `docs/benchmarks/c8-memory-nli-20261207.json`）。",
        ],
    },
]
