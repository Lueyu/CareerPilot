# InterviewBuddy 数字分身 × 双行业可插拔陪跑 × 语音模拟面 设计规格（v2 定稿）

**日期**：2026-12-11
**代码基线**：`origin/dev` `7a25f5a`（Wave 3 PR #247 已合入）
**上位规格**：[2026-12-10-generic-harness-and-plugin-packs-design.md](2026-12-10-generic-harness-and-plugin-packs-design.md)（本规格深化其 §17 记忆/Dreaming、§20 分身上下文、Wave 4 Pack 契约与现有 `platform/asr.py`、`platform/tts.py` 语音链路）
**对偶目标用户**：AI Agent / 后端工程师（`packs/ai-engineering`）× 管理咨询顾问（`packs/management-consulting`），两人在同一服务器各自注册、数据完全隔离。

> [!IMPORTANT]
> 本规格按 **M1 → M2 → M3** 三个里程碑交付，每个里程碑独立可用、独立验收。实施方必须先交付 M1，M2/M3 不得反向阻塞 M1。

---

## 0. v1 → v2 审核修订摘要

| # | v1 问题 | v2 处理 |
|---|---|---|
| 1 | 7 个功能无优先级、无砍线 | §3 拆为 M1 懂我 / M2 语音模拟面 / M3 考后复盘，标 P0/P1/P2 |
| 2 | 新用户底牌卡为空，“懂我”第一天不成立 | §6.1 新增 15 分钟冷启动建档 |
| 3 | 底牌卡是黑盒，判断错了用户无法纠正 | §6.3 新增「分身眼中的你」页，逐条显示来源并可纠正 |
| 4 | 温和档“卡壳 8 秒给提示”与按住说话冲突，且提示后作答仍计分 | §7.5 改为「我卡住了」按钮，用过即降为 `ASSISTED` |
| 5 | 改 `rubric_judge` 做同音容错等于改评分内核 | §7.1 纠偏只在转写层；计分题交卷前确认转写，`rubric_judge` 不改 |
| 6 | “AI 自主无限追问”与现有确定性状态机（LLM 不写流程状态、`MAX_STAGE_FOLLOWUPS=4`）冲突 | §7.5 LLM 只给语义信号，Python 按时间预算决定是否继续，单题安全上限 6 |
| 7 | 写了不存在的 `Exam.context`；动态题无法进 `ExamQuestion`（`question_id` 必填外键） | §7.5 模拟面 = `StudySession` 承载全部对话 + 关联只含标尺母题的 `Exam(kind="voice_mock")` |
| 8 | 首句 TTS 依赖后端 `sentence_ready` 增量事件，但 W3-E 已跳过 | §7.2 前端基于现有 live snapshot 分句，后端协议不改 |
| 9 | 无产品指标 | §2 定义北极星与各里程碑指标及埋点 |
| 10 | 双态契约会误判，无频控 | §6.4 加频控、显式「帮我改口重练」入口与「本会话别点评」开关 |
| 11 | 表达病灶“连续 3 次未犯”会被无关闲聊刷掉；文字场景没有“前 30 秒” | §6.6 改为「有犯错机会的场次」计数，文字场景按前 2 句 / 前 80 字 |
| 12 | `agent.md` 自动写入会无限膨胀 | §6.7 固定区块、每区 ≤ 8 条、覆盖去重 |
| 13 | 咨询 Case 由 LLM 临场编图表，数字自相矛盾、心算无标准答案 | §7.5 计分 Case 只用 Pack 预制 Exhibit + 答案键 |
| 14 | 无成本与配额、无中断恢复 | §7.7 每人每日配额；§7.3 来电 / 切后台 / 断网可续面 |
| 15 | CLI 本地音频复盘依赖未就绪的本地 ASR | §8 降为 P2 |

---

## 1. 产品目标与非目标

### 1.1 三个必须成立的体验瞬间

1. **开口即知底细**：新会话第一句，Agent 已掌握目标岗、活跃 JD、项目硬核筹码与已知局限、真实失分点、表达坏习惯。请教概念时优先用用户自己的项目举例，并主动说明该项目在这个知识点上的局限与优化方向。
2. **作答时被精准纠偏**：口述与证据冲突时提示穿帮风险；作答演练后给出「内容 + 表达」双轨点评、基于本人证据的 90 秒嘴替稿，并支持遮稿重说。
3. **越用越顺手，能打完整语音实战**：自动学会用户偏好的讲解方式，同时嘴替稿保持目标职级专业度；手机上能完成 30 分钟语音模拟面并拿到战报。

### 1.2 非目标

- 不做全双工端到端实时语音（WebRTC / Realtime API）：成本高、国内链路不稳、难挂证据校验与策略引擎。
- 不做声音克隆或用户本人声线模拟。
- 服务器不接收、不存储真实面试原始长录音。
- 不新增前置意图分类器或门控正则；不新增数据库表（`Exam.kind` 新增枚举值除外）。

---

## 2. 成功指标与埋点

两人内测阶段在 `/dev/telemetry` 看板人工观察，不设自动告警。

| 层级 | 指标 | 目标 | 埋点事件 |
|---|---|---|---|
| 北极星 | 每周完成「练习 → 改口重练或模拟面 → 复测通过」闭环次数 | 每人每周 ≥ 3 | `learning.retest_scored` 关联 `coach.*` / `voice.mock_*` |
| M1 | 底牌条目纠正率（纠正数 / 展示条目数） | 随周下降 | `twin.card_rendered`、`twin.fact_corrected` |
| M1 | 改口重练卡完成率 | ≥ 40% | `coach.retake_shown`、`coach.retake_completed` |
| M1 | 「本会话别点评」开启率 | < 15%（过高说明说教过度） | `coach.session_muted` |
| M1 | 表达病灶销项数 | 每人每月 ≥ 1 | `twin.habit_retired` |
| M2 | 语音模拟面完播率 | ≥ 70% | `voice.mock_started`、`voice.mock_completed`、`voice.mock_abandoned` |
| M2 | 首声延迟 TTFA（含 LLM 首 token） | p50 ≤ 2.0s，p90 ≤ 3.5s | `voice.ttfa_ms` |
| M2 | TTS 降级率 | < 5% | `voice.tts_fallback` |
| M2 | 计分题转写人工改动率 | < 20% | `voice.transcript_confirmed` |
| M3 | Missed Flex 条目被用户标为「准」的比例 | ≥ 60% | `debrief.flex_feedback` |

---

## 3. 里程碑、优先级与 Wave 映射

| 里程碑 | 内容 | 优先级 | 并入 | 前置依赖 |
|---|---|---|---|---|
| **M1 懂我** | 冷启动建档、全息底牌卡、「分身眼中的你」页、双态教练契约 + 改口重练卡、表达病灶养成、双轨沟通进化 | P0 | Wave 5 `W5-C`（底牌/召回/重练卡）+ `W5-B`（Dreaming 归纳） | Wave 4 Pack 契约（表达病灶字典） |
| **M2 语音模拟面** | 3 分钟长说输入、首句分段 TTS、语音通话舱、JD 攻防沙盘、30 分钟模拟面、战报 | P0（输入/TTS/通话舱/模拟面/战报）· P1（JD 沙盘） | Wave 4 新增 `W4-F`（语音链路与通话舱）；模拟面工作流与战报并入 Wave 5 `W5-C` | W3-F JD 导入（已合入）、W4-A Pack 契约 |
| **M3 考后复盘** | 逐字稿脱敏导入、考后语音速记、三色对账、回流与复盘播客 | P1（入口 A/C、对账、回流）· P2（CLI 音频、复盘播客） | Wave 5 `W5-C` | M2 战报结构、W3-B ProjectCard、W4-C 脱敏器 |

**砍线**：时间不足时依次砍 P2（CLI 音频复盘、复盘播客）→ JD 沙盘可视化（保留文字版）→ 通话舱 Exhibit 投影（咨询 Case 退化为文字图表）。M1 全部与 M2 的输入 / TTS / 模拟面 / 战报不可砍。

**Wave 4 前置访谈**：上位计划要求的 30 分钟咨询顾问访谈即本规格第二位目标用户，访谈必须同时验证 §12 的开放问题。

---

## 4. 架构约束（对齐 v2 红线）

- **前缀字节恒定**：底牌卡与 `agent.md` 只在会话创建时锁定进 `messages[0]`；模拟面挂钟、本轮召回、当轮临时沟通指令一律放尾部 `turn_directives`。
- **零门控正则**：双态判断由主模型依据契约完成，禁止新增 `_*_CUE_RE`。
- **评分只在内核**：`SkillState` 只由标尺母题的独立作答经 `rubric_judge` 更新；改口重练、提示后作答、动态定制题、考后复盘一律不写 `SkillState`。
- **LLM 不写流程状态**：模拟面阶段推进由 Python 依据语义信号与时间预算决定。
- **单文件 ≤ 550 行、四层 DAG**；`DEPLOYMENT_PROFILE` 只在 `platform/runtime/` 读取。
- **2C2G 与合规**：服务器不处理长音频；单次语音上传沿用 `MAX_ASR_AUDIO_BYTES = 5 MB`。

---

## 5. Pack 分身契约

### 5.1 `pack.json` 新增 `twin_coaching`（Pydantic v2 严格校验，坏包启动失败）

```json
{
  "twin_coaching": {
    "primary_evidence_kinds": ["repository_observation", "benchmark_report", "user_statement"],
    "delivery_habits_file": "coaching/delivery_habits.json",
    "asr_hotwords_file": "coaching/asr_hotwords.txt",
    "interviewer_reply_max_chars": 110,
    "voice_mock_blueprint": {
      "duration_options_minutes": [15, 30, 45],
      "default_duration_minutes": 30,
      "min_questions": 8,
      "per_question_probe_safety_cap": 6,
      "safety_max_turns": 30,
      "calibration_question_count": 2,
      "supports_inline_exhibit": false,
      "agenda_blocks": [
        {"id": "project_deep_dive", "title_zh": "核心项目架构与个人归因深挖", "target_minutes": 12},
        {"id": "jd_calibration", "title_zh": "JD 核心能力域标尺题", "target_minutes": 11},
        {"id": "tradeoff_failure", "title_zh": "权衡、故障边界与反问", "target_minutes": 7}
      ]
    }
  }
}
```

咨询包：`supports_inline_exhibit: true`、`interviewer_reply_max_chars: 250`（Case 开场需要交代背景），议程为 `pei_deep_dive`（10 分钟）+ `case_with_exhibit`（20 分钟）；计分 Case 必须引用 Pack 内预制 Exhibit（含答案键）。

### 5.2 `delivery_habits.json` 条目结构

```json
{
  "id": "no_governing_thought",
  "title_zh": "结论后置",
  "detect_rule_zh": "回答前 2 句（语音约前 30 秒 / 文字前 80 字）未给出核心结论或判断",
  "applies_to": ["project_intro", "case_answer", "behavioral"],
  "fix_hint_zh": "先用一句话给结论，再按 2–3 个支点展开"
}
```

`applies_to` 决定哪些作答场景构成该病灶的「犯错机会」（§6.6）。

### 5.3 双行业对照

| 机制 | `ai-engineering` | `management-consulting` |
|---|---|---|
| 证据锚点 | 源码 `path:line`、`git log/blame` 作者统计、Benchmark JSON、反向访谈 | 脱敏 Deck 切片与测算页、反向访谈确认的个人动作 |
| 表达病灶 | 结论后置 · 满口“我们” · 不谈代价 · 有数据不报 · 一被反问就改口 | 无顶层结论 · 框架不 MECE 或套模板 · 心算不出声 · PEI 混谈团队功劳 · 读图表缺 So What |
| 模拟面形态 | 技术一面 / 架构二面；可投影指标或伪代码卡 | PEI 连追 + 完整 Case；通话舱投影 Exhibit |
| ASR 热词 | `pgvector`、`HNSW`、`PreVote`、`幂等`、`KV-Cache`、`ReAct` + 项目标识符 | `MECE`、`CAGR`、`EBITDA`、`Unit Economics`、`坪效`、`GTM` + 项目脱敏词 |
| UI 裁剪 | 显示代码 / 仓库 / 沙箱入口 | 隐藏代码 / 仓库 / 沙箱入口，突出 Deck 脱敏导入与 Exhibit 视图 |

---

## 6. M1 懂我

### 6.1 冷启动建档（P0）

触发：工作区底牌卡四块中有 ≥ 2 块为空。入口为 Onboarding 第 4 步之后与 `/chat` 首屏卡片。

1. **导入**（≤ 3 分钟）：简历 / Deck / 仓库链接 / 粘贴经历，任选其一，复用 W3-F 与 W4-C。
2. **反向访谈 5 问**（≤ 5 分钟）：复用 `project_intake`，优先问目标岗、主力项目个人贡献、一个可量化成果、最担心的面试环节、偏好的讲解方式（直接写入 `agent.md` 对内讲解区）。
3. **8 问语音或文字快测**（≤ 7 分钟）：复用 §7.5 模拟面（15 分钟档压缩为 8 问、无标尺题），产出首批表达病灶观察与失分点。
4. 生成底牌卡并跳转「分身眼中的你」页供确认。

空字段降级：底牌卡对应块写「尚未了解，可在『分身眼中的你』补充」，模型不得编造。

### 6.2 全息底牌卡（P0，`profile_card.py`，≤ 1,200 tokens）

会话创建时生成，冻结于 `StudySession.context["pinned_profile_card"]` 并拼入 `messages[0]`：

| 块 | 内容 | 数据源 |
|---|---|---|
| 求职靶心 | 目标岗位、职级 / 出口轨、活跃 JD Top 3 要求 | `benchmark.*` 设置、最近 `JdSource` |
| 项目底牌 | 每个主力项目 3 行：硬核筹码（带 provenance）、可答率、已知局限 | ProjectCard / 脱敏 Deck 档案 |
| 真实战力 | 已验证强项 Top 3、最近 3 次独立评分的失分项、到期 `RETEST` | `SkillState`、`LearningTask`（只读） |
| 盯防病灶 | 状态为 `PinnedActive` 的表达病灶，最多 2 条 | `memory(category="delivery_habit")` |

刷新规则：会话内不变；新会话重新生成。会话中途新增的失分点由尾部自动召回（W5-C `auto_recall.py`）补充，不改前缀。

### 6.3 「分身眼中的你」页（P0）

路由 `/settings/twin`（移动端可达）：
- 逐条展示底牌卡四块内容，每条附来源标签（代码显示 / 你说过 / 评分记录 / 推测）与时间。
- 每条提供「这条不对」：用户填写更正 → 写为 `user_statement` 并标记原条目失效（`T1` 直写 + 撤销）。
- 「表达病灶」区展示状态、命中原话片段与「这条不准」按钮（计入 §6.6 误报处理）。
- 展示 `agent.md` 两个沟通区块，可直接编辑。

### 6.4 双态教练契约（P0）

写入常驻系统契约，由主模型判断：

- **情境 A：请教 / 探讨 / 复盘原理**
  先用底牌卡中的真实模块或案例解释，再指出用户项目在该点的局限与优化方向，并提示面试中被追问时如何回应。不评价提问措辞，不弹改口重练卡。
- **情境 B：演练作答 / 陈述项目 / 回应 Agent 提出的问题**
  口述与 `EvidenceAnchor` 冲突时提示穿帮风险（需要核对时可调用只读工具 `search_knowledge`、`code_search_text`）；作答完整时调用 `render_visual(kind="coach_retake_card")`。

**频控与显式入口**：
- 每张卡最多点出 1 条表达病灶。
- 每会话主动弹出的改口重练卡 ≤ 3 张，之后只在用户请求时生成。
- 每条 Agent 回复旁固定「帮我改口重练」按钮：用户主动把上一条自己的发言送入情境 B。
- 会话菜单提供「本会话别点评」：写 `session.coach_feedback = off`（`T1`），仅影响当前会话。

### 6.5 改口重练卡（P0）

`coach_retake_card` 字段：
1. `content_points`：答对的要点、漏掉的关键机制或商业支点。
2. `delivery_issue`：可空；非空时必须包含 `habit_id` 与用户当轮原话片段，否则校验失败不渲染该栏。
3. `script_90s`：嘴替稿，必须引用 ≥ 1 条用户本人证据（项目模块、数据或经历），校验失败时退回为纯要点提示。
4. 「遮住重说」：折叠嘴替稿，拉起语音或文字重答；重答提交后由模型给一句结论（达标 / 仍缺某点）。记录为 `ASSISTED`，不写 `SkillState`。

### 6.6 表达病灶养成状态机（P0）

复用 `memory`（`category="delivery_habit"`，元数据 `habit_id`、`occurrence_count`、`opportunity_streak_clean`、`status`），不新建表。

```mermaid
stateDiagram-v2
    [*] --> ObservedOnce: 演练或模拟面首次命中且附原话
    ObservedOnce --> PinnedActive: 跨会话累计命中 >= 2
    PinnedActive --> PinnedActive: 有机会场次再次命中，干净计数归零
    PinnedActive --> MasteredRetired: 连续 3 个有机会场次未命中
    MasteredRetired --> PinnedActive: 再次累计命中 >= 2
    ObservedOnce --> [*]: 用户标记不准
    PinnedActive --> ObservedOnce: 用户标记不准
```

- **有机会场次**：该场次中至少一次作答属于该病灶的 `applies_to` 场景；无关闲聊不计入干净计数。
- **销项提示**：转入 `MasteredRetired` 时在下一会话首条回复附一句正向提示。

### 6.7 双轨沟通进化（P0）

工作区 `agent.md` 固定两个区块，由系统维护，用户可手改：

```markdown
## 对内讲解风格
- （每区 ≤ 8 条、总计 ≤ 600 字；同类偏好覆盖旧条目，不追加重复）

## 对外考场标尺
- 目标：上海一线大厂 P6 AI Agent 工程师（由 benchmark.target_role/level 生成，用户可补充）
```

- **对内讲解风格**：迁就用户舒适区（如“先通俗类比再落到代码行”或“先给金字塔结论再展开”）。
- **对外考场标尺**：嘴替稿与模拟面考官发问始终保持目标职级专业度；嘴替稿可在专业表述后加括号助记，不得改写为大白话。

写入时机：
- **显式要求**：当轮通过尾部指令立即照做；同时 `T1` 更新 `agent.md` 并附撤销回执卡；新前缀从下一会话生效。
- **隐式归纳**：跨话题累计 ≥ 2 次理解受阻信号（“没看懂 / 太抽象 / 说人话”等，由模型判断，不用正则），或夜间 Dreaming 对比发现某种讲解结构显著降低追问受阻率时，`T1` 写入并在下一会话顶部提示，附撤销。

---

## 7. M2 语音模拟面

### 7.1 语音输入（P0）

- `useVoiceRecorder.ts`：`audioBitsPerSecond: 24_000` 单声道 Opus；手势支持按住说与上滑锁定免提，单段上限 180 秒（约 540 KB，低于 5 MB 上限）。
- 发送方式：模拟面默认松手或点「说完」后转写即发送；通话舱右上角可切「先看转写再发送」。
- **热词纠偏（只在转写层）**：`platform/asr.py` 转写后，用 `Pack 热词表 ∪ 用户 ProjectCard 标识符` 做确定性同音 / 近音替换（词典 + 拼音相似度，仅限热词表内词条，不调用 LLM 改写），返回 `raw_transcript`、`transcript`、`corrections[]`。
- `rubric_judge` 不做任何修改。计分题转写的正确性由 §7.6 交卷确认步骤保证。

### 7.2 语音输出：前端分句 TTS（P0）

- **分句位置在前端**：通话舱订阅现有 live snapshot，对新增文本做句末标点切分（`。！？；` 及换行），每切出一句即调用 `POST /api/v1/audio/speech`。后端只新增该单句合成端点，复用 `platform/tts.py`，不改流式协议。
- **口语清洗**：剔除代码块、表格、引用角标与系统标签后再合成。
- **双缓冲队列**：播放第 N 句时合成第 N+1、N+2 句。
- **打断**：用户按下麦克风或点「打断」时，本地 ≤ 150ms 停止播放并丢弃本轮未播分句。
- **降级**：单句合成超过 3 秒、未配置 TTS 或触发 `spend_fuse` 时，切到 `window.speechSynthesis` 并自动展开字幕；模拟面不中断。

### 7.3 语音通话舱 `VoiceCallPod`（P0）

- 移动端全屏视图（`390px` 优先）。「开始语音面试」点击事件内解锁 `AudioContext`。
- 面试官默认自动发声；语速联动 `session.interviewer_pressure`（温和 1.0x / 高压 1.12x）。
- **盲听开关**：字幕默认毛玻璃，点按展开。
- **卡片投影**：考官本轮 `render_visual` 产出的 Exhibit 或代码 / 指标卡悬浮于上半屏（仅 `supports_inline_exhibit` 或技术卡可用）。
- **中断恢复**：来电、切后台、锁屏或断网时自动暂停计时，状态保存在 `StudySession.context["voice_mock"]`；回到页面显示「继续面试」，从最后一个已确认回合继续。暂停超过 24 小时自动结束并出战报。
- **底部操作**：麦克风、「我卡住了」、「结束并出战报」。

### 7.4 JD 攻防沙盘（P1）

JD 导入后渲染 `jd_battleground_card`：
- 🟢 主场：强项 × JD 核心，给出自我介绍中引导面试官的话术。
- 🟡 防守：做过但有已知局限，预判 2–3 个追问及应答思路。
- 🔴 高危：JD 硬要求 × `SkillState` 低分或 `UNKNOWN`，给出考前急救清单。
- 主按钮「开始语音模拟面」（15 / 30 / 45 分钟）。

### 7.5 30 分钟模拟面（P0）

**数据模型**：
- 全部对话、动态定制题与追问在一个 `StudySession`（`active_mode="voice_mock"`）中进行。
- 关联一个 `Exam(kind="voice_mock")`，仅包含 Pack 议程指定数量的**已审核标尺母题**（`ExamQuestion` 正常引用 `question_id`）；议程、时长与压力档位存 `Exam.interview_config`；作答写 `ExamAnswer.transcript` 与 `text_answer`。
- 咨询包的计分 Case 题必须是带预制 Exhibit 与答案键的已审核题；考官临场生成的图表仅用于练习，不计分。

**场控**（扩展现有 `mock_graph.py` / `session_mode.py`）：
1. 开场按 `agenda_blocks` 组装议程池：标尺母题 + 基于用户项目 / Deck 与 JD 缺口的定制议题。
2. 每轮由模型在回复同时输出结构化语义信号：`probe_deeper | bottom_reached | move_on` 及理由。
3. Python 决定是否继续追问：信号为 `probe_deeper`，且当前议程块剩余时间 > 90 秒，且当前题追问数 < `per_question_probe_safety_cap`（6）时继续；否则推进到下一议题。单题不再使用固定 4 次上限。
4. 全场：保底 `min_questions`（8）个有效问答回合；硬顶 `safety_max_turns`（30）或所选时长 + 10 分钟。用户可「加面 10 分钟」或提前结束。
5. 尾部挂钟（每轮注入 `turn_directives`）：
   `[场控: 已用 18.5/30 分钟 | 有效问答 7（目标 ≥ 8）| 已完成: 项目深挖 | 标尺题 1/2 | 待覆盖: 标尺题 #2、权衡与故障 | 请在 10 分钟内收束当前追问并覆盖剩余板块]`
6. 考官纪律：单次发言 ≤ `interviewer_reply_max_chars`；面试中不公布答案、不长篇讲解。

**标尺母题计分规则**：
- 只对候选人针对该题的**首次完整作答**评分；后续追问内容进入战报定性分析，不计分。
- 首答前点击「我卡住了」获得提示，或首答由用户手动大幅改写转写（§7.6），该题记为 `ASSISTED`，不更新 `SkillState`。
- 温和档不自动给提示；提示只来自「我卡住了」按钮。

### 7.6 战报（P0）

1. **交卷确认**（仅计分题，通常 2 道，约 30 秒）：展示转写与热词替换高亮，用户可逐处接受或还原替换；自由改写需填写理由并使该题转为 `ASSISTED`。复用现有 `TRANSCRIPT_CONFIRMED` 状态。
2. 异步生成战报（显示进度，目标 ≤ 60 秒）：
   - JD 匹配度与分板块表现；
   - 标尺题经 `rubric_judge` 评分并更新 `SkillState`；
   - 表达病灶统计（附原话），驱动 §6.6；
   - 失分题与卡壳追问的 90 秒嘴替稿；
   - 本场 LLM / ASR / TTS 实测成本；
   - 一键生成 `LearningTask` 并挂 1 / 3 / 7 天 `RETEST`（经 `PolicyDecisionCard` 批量确认）。

### 7.7 成本与配额（P0）

- 新增设置 `voice.daily_mock_limit`：平台额度用户默认每人每日 2 场；BYOK 用户与 `self_hosted` 默认不限。
- 所有 LLM / ASR / TTS 调用记入现有账本并受 `spend_fuse` 约束；触顶时 TTS 降级为浏览器原生语音，模拟面不中断。
- M2 验收时实测 30 分钟单场成本并写入本规格附录。

---

## 8. M3 考后复盘

| 入口 | 说明 | 优先级 |
|---|---|---|
| A. 逐字稿脱敏导入 | 粘贴或上传手机录音 App / 飞书妙记 / 通义听悟导出的文本；浏览器端 `privacyRedactor.ts` 给出姓名、公司代号、金额的替换建议，用户确认后上传脱敏文本 | P1 |
| C. 考后语音速记 | 1–3 段、每段 ≤ 3 分钟，复用 §7.1 | P1 |
| B. CLI 本地音频 | `interviewbuddy debrief ./audio.m4a`：本机切片后经用户 BYOK 直连 ASR 厂商转写，本地脱敏预览后只推送 ≤ 128 KB 结构化结果 | P2 |

**合规文案**（入口 A/B 首屏）：录音须符合当地法律与面试方要求；上传内容会发送给你配置的模型服务商处理，请先完成脱敏。脱敏器仅提供建议，最终以用户确认为准。

**复盘流程**：
1. 角色对齐（面试官 / 我），提供「互换角色」开关；抽取全部问答与追问树。
2. 三色对账：
   - 🟢 答稳；
   - 🟡 **Missed Flex**：考场原话与 ProjectCard / 脱敏 Deck 证据对比，找出“证据中有、考场没讲”的亮点，生成 90 秒嘴替稿；每条提供「准 / 不准」反馈；
   - 🔴 真盲区或穿帮点。
3. 回流（`PolicyDecisionCard` 批量勾选）：真题入个人面经库（公司 / 岗位 / 轮次标签）；🟡🔴 写 `knowledge_links(relation="asked_in")` 并排入 `RETEST`。
4. 复盘播客（P2）：8 分钟专题，复用 Wave 3 分段合成与对象存储。

---

## 9. 隐私与数据边界

- 两个账号、两个工作区完全隔离，无共享功能。
- 原始长音频与原始 Deck 不落服务器；只存脱敏文本与结构化提炼物，计入 300 MB 配额。
- 咨询 Deck 的客户信息在浏览器端脱敏后才进入任何 LLM 调用。
- 表达病灶与底牌条目均可在「分身眼中的你」查看、纠正、删除。

---

## 10. 复用与改动清单

| 需求 | 复用 / 改动位置 | 新建表 |
|---|---|---|
| Pack 分身契约 | `ai/packs/schema.py`（W4-A）+ `packs/*/coaching/` | 否 |
| 底牌卡、自动召回 | `domains/learning/profile_card.py`、`ai/harness/context/auto_recall.py`、`prompt_composer.py`（W5-C） | 否 |
| 分身档案页 | 新增 `web/src/interview/settings/TwinProfile.tsx`；读写经现有 Settings / Resource 通用工具与 API | 否 |
| 改口重练卡 | `render_visual` 新 kind `coach_retake_card` + `web/src/interview/chat/CoachRetakeCard.tsx` | 否 |
| 表达病灶 | `memory` 资源 `category="delivery_habit"` | 否 |
| 沟通进化 | `AuthoredStore` 的 `agent.md` + `ConfigAuditLog` | 否 |
| 语音输入 / 纠偏 | `useVoiceRecorder.ts`、`platform/asr.py`（新增 `normalize_hotwords`） | 否 |
| 单句 TTS | `api/v1/audio.py` 新增 `POST /audio/speech`，复用 `platform/tts.py` | 否 |
| 通话舱 | 新增 `web/src/interview/voice/VoiceCallPod.tsx`、`useSentenceTts.ts` | 否 |
| 模拟面 | `mock_graph.py` / `session_mode.py` 扩展；`Exam.KIND_VOICE_MOCK`；`interview_config` | 否 |
| 战报 | `domains/assessment` 报告生成 + `TRANSCRIPT_CONFIRMED` | 否 |
| 考后复盘 | 新增 `domains/project/debrief_workflow.py`（注册 `interview_debrief`）；`knowledge_links` | 否 |
| 配额 | 设置 `voice.daily_mock_limit` + `spend_fuse` | 否 |

上位计划需同步：Wave 4 新增 Track `W4-F`（§7.1–7.3），Wave 5 `W5-C` 文件归属追加 §6、§7.4–7.6、§8 所列文件。

---

## 11. 验收门禁

### M1
1. 新建咨询工作区走完冷启动：≤ 15 分钟生成底牌卡；空字段显示补充提示，无编造内容。
2. 「分身眼中的你」纠正一条项目事实后，下一会话底牌卡使用新事实，旧事实不再出现。
3. AI 工作区请教“并发工具调用”：回答引用用户仓库模块，并指出当前实现的局限；不弹改口重练卡。
4. 演练项目介绍：命中病灶时卡片附原话；无原话证据时不显示表达栏；同会话主动卡片不超过 3 张；「本会话别点评」生效。
5. 连续 2 次表达“太抽象”后 `agent.md` 对内讲解区更新并出现撤销卡；下一会话讲解变通俗，嘴替稿专业度不变（人工抽检 5 条）。
6. 表达病灶在 3 个「有机会场次」未命中后销项；3 次无关闲聊不触发销项。
7. `messages[0]` SHA-256 在会话内恒定；全量 pytest、前端 test / typecheck / build 通过。

### M2
1. `390px` 真机：免提连续说 150 秒，上传 < 1 MB，转写成功并返回热词替换记录。
2. TTFA p50 ≤ 2.0s、p90 ≤ 3.5s（20 次采样）；播放中按麦克风 ≤ 150ms 停止。
3. 模拟远程 TTS 超时与 `spend_fuse` 触顶：自动降级，面试不中断。
4. 30 分钟模拟面：有效问答 ≥ 8；存在单题追问 ≥ 5 层的样本；单题不超过 6 层；切后台 2 分钟后可继续。
5. 「我卡住了」后作答的标尺题标记 `ASSISTED` 且不更新 `SkillState`；未用提示的标尺题按首答评分并更新 `SkillState`。
6. 咨询模拟面：通话舱投影 Pack 预制 Exhibit；计分 Case 有答案键。
7. 每日配额第 3 场被拦截并提示 BYOK；战报含实测成本。

### M3
1. 粘贴含真实姓名与公司代号的 40 分钟逐字稿：脱敏建议弹窗先出现；服务器日志与数据库无原文姓名。
2. 复盘输出三色对账，Missed Flex 条目均附证据链接；可一键排入 `RETEST`。
3. 服务器无任何原始音频文件落盘。

---

## 12. 开放问题（Wave 4 前置访谈中验证）

1. 咨询 5 个表达病灶是否符合真实面试官关注点？是否需要替换为其他更高频的问题？
2. 30 分钟模拟面中 PEI / Case 时间配比是否合理？是否需要单独的 Market Sizing 板块？
3. Exhibit 投影在手机上是否可读？是否需要横屏模式？
4. 她偏好的讲解方式与考场标尺描述，作为 `agent.md` 两区块的首批真实样例。
5. 真实面试后她通常用什么工具留存记录（录音 App / 笔记 / 无），以确认 M3 入口 A 与 C 的优先顺序。
