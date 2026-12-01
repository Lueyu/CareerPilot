# CareerPilot v4.6 · 工业级 UI/UX 重构与交互体验设计规格

> **状态**：Figma v4.6 全部 7 页设计稿已定稿并逐屏视觉质检通过，待用户审阅本规格后进入 `writing-plans` 实施计划。  
> **Figma 主文件**：[CareerPilot v4 · Design System & Workspace](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ)  
> **适用分支策略**：遵循 `AGENTS.md`，从最新 `origin/dev` 按独立工作流拆分支提 PR 至 `dev`，自动验收使用独立测试库与本机回环地址。

---

## 1. 重构边界与产品原则

### 1.1 目标外壳与排除项
- **唯一聚焦范围**：默认主工作台 `InterviewWorkspace`（`web/src/interview/` 及其共享的对话、模拟面试、考场与报告、能力对标、资料库、播客、设置与移动端 390 响应式体验），以及配套后端扩展（6 题型实时组卷引擎 + Agentic 视觉教学工具体系）。
- **明确排除项**：弃用且不投入改造旧版深蓝侧栏外壳 `NativeWorkspace` 与 `web/src/seed/` 公测注册壳；新壳 CSS 彻底与旧版 `web/src/styles/components.css`（2,621 行）及旧 `mobile.css` 隔离，消除样式渗漏。

### 1.2 核心产品底线（不可妥协）
1. **证据诚实边界**：能力画像不折算单一虚高总分；证据不足的能力域严格保持 `UNKNOWN`（绝不渲染为 0 分），雷达图与校准环必须诚实标出未评估维度。
2. **来源透明标识**：所有评估、记忆与材料均明确标注四类语义来源徽章：`仓库观察`（`repository_observation`）、`用户自述`（`user_statement`）、`独立评分`（`independent_score`）、`AI 草稿`（`ai_draft`）。
3. **正式考与练习边界（v4.6 新确认决策）**：**支持全 AI 实时出卷**——无论正式诊断考（`mode=test`）还是自由练习（`mode=practice`），均允许面试官按所选知识点、6 种题型与难度实时出卷；正式诊断考出卷前必须通过后端严格 Schema 与 Rubric/答案合法性校验，交卷后独立计入能力画像，同时显式保留 `AI 实时出卷` 来源标识；题库/个人库/面经套题来源保留为可选。
4. **本地直连秒开与双语**：零外部字体/CDN 依赖（中国大陆自托管优先）；中英双语（`zh-CN` / `en`）全覆盖，消除 `interview/library/`、`InterviewBrief`、`MemoryPanel`、`DataCards` 的硬编码中文。

---

## 2. 视觉语言与设计系统（Apple Liquid Glass × 精密拟物工业仪器）

设计原型与变量唯一真源位于 Figma：
- [`00 · Foundations & Tokens`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=3-139)
- [`01 · Component Library`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=3-2)
- [`01.5 · Tactile Instruments & Glass Kit`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=24-290)

### 2.1 色彩与光学材质 Token（`--cp-*`）
采用双层架构（Primitives 原色 + Theme 双 Mode 语义变量），首次默认 `system`（跟随系统），顶栏一键切换：

| 语义层 | Ceramic Light（温润陶瓷浅色） | Smoked Obsidian Dark（熏黑曜石深色） | CSS 变量 |
| --- | --- | --- | --- |
| 画布底色 | `#F6F5F0` + 顶部极淡径向微光（Indigo 12% / Amber 5%） | `#101016` + 顶部极淡靛青双光晕（Indigo 16% / Teal 8%） | `--cp-bg-canvas` |
| 浮层毛玻璃 | `rgba(255,255,255,0.74)` + `blur(28px) saturate(180%)` | `rgba(22,22,30,0.68)` + `blur(32px) saturate(160%)` | `--cp-bg-glass` |
| 陶瓷卡片面 | `rgba(255,255,255,0.90)` + 柔漫反射阴影 | `rgba(22,22,31,0.72)` + 6% 顶部内高光 | `--cp-bg-surface` |
| 代码块底色 | **`#F3F1EB`（同步日间陶瓷浅底 + 日间语法高亮）** | `#0D0D12`（深空代码底 + 夜间语法高亮） | `--cp-bg-code` |
| 边框（克制降噪） | `rgba(24,24,27,0.06)` / 卡片内高光 `rgba(255,255,255,0.92)` | **`rgba(255,255,255,0.05)`（柔和熏黑丝边，杜绝刺眼白框）** | `--cp-border-subtle` |
| 主品牌色 | `#4B46C8`（按键微渐变 `#625DE8 → #4842C4`，白字） | `#5C56DC` 实底（白字对比度 ≥ 5.5:1）/ `#8B87F5` 文字 | `--cp-accent-solid` / `--cp-accent-text` |
| 达标 / 部分 / 失分 / 未知 | 翡翠绿 `#15803D` / 琥珀 `#B45309` / 失分红 `#C83232` / 虚线灰 `#64748B` | `#4ADE80` / `#FBBF24` / `#F87171` / `#94A3B8`（无厚框丝滑半透胶囊） | `--cp-status-*` |

### 2.2 排版与图标规范
- **无衬线本地栈**：`"PingFang SC", "Noto Sans SC", "Hiragino Sans GB", "Microsoft YaHei", -apple-system, system-ui, sans-serif`。
- **等宽与表格数字**：`"JetBrains Mono", "Cascadia Mono", "SFMono-Regular", Consolas, monospace`，所有分数、倒计时、题量、耗时与级别强制 `font-variant-numeric: tabular-nums`。
- **公式与图表零重依赖**：复用 `web/package.json` 已内置的 `katex` / `rehype-katex` 渲染数学公式拆解；架构图、流程图、思维导图与指标图全部基于纯 React + 确定性 SVG 声明式渲染，**不引入 Mermaid 等重型第三方图库**，保证体积轻量与 100% 双主题陶瓷/曜石质感一致。
- **统一图标**：引入 `lucide-react` 统一 `1.5px` 线性描边（16 / 18 / 20px 三档），彻底淘汰现有 5 套割裂图标（内联 path、`<img>` + filter 反色 hack、重复播客 SVG、PNG 与原生 Emoji）；品牌标志升级为连续圆角 Squircle 几何导航星徽标。

### 2.3 精密拟物微组件与高仪式动效物理
1. **精密阻尼刻度旋钮（`RotaryKnob`）**：25 刻度外环 + 发光进度弧 + 顶部斜光金属/陶瓷旋钮帽，支持鼠标拖拽、滚轮微调、键盘左右键与档位吸附反馈；应用于「面试官压力旋钮（温和 / 真实 / 压力追问）」「模考时长旋钮（15 / 30 / 45 / 60m）」「播客倍速旋钮（0.8×–2.0×）」。
2. **60 刻度蓝宝石模考倒计时表盘（`ExamChronometer`）**：居中 `REMAINING / MM:SS / 已答题数` 读数（深蓝宝石表盘始终配高亮白字，保证双主题可读），剩余 20% 时间刻度渐转琥珀警示。
3. **6 分域诚实证据校准环（`EvidenceGauge`）**：数学等分 6 段弧（达标绿 / 部分琥珀 / 失分红 / `UNKNOWN` 虚线灰），中心展示 `已实证域数 / 总域数`，严守 `UNKNOWN ≠ 0`。
4. **液态滑动分段槽（`LiquidSegmented`）**：凹槽内阴影轨道 + 磨砂浮块随弹簧曲线滑动（用于对话模式、Inspector 标签页、故障时机选择、主题切换）。
5. **实体物理按键与机械键帽（`TactileButton` / `Keycap`）**：顶边 1px 高光内阴影 + 底部微斜角 + `:active` 按压下沉 `translateY(1px) scale(0.985)`；快捷键（`⌘K`、`/`、`↵`、`TAB`、`←`、`→`、`F`）统一渲染为双斜角物理键帽。
6. **阻尼拨动开关（`HardwareToggle`）与实时音频波形（`LiveWaveform`）**：24 柱实时音频波形支持播客播放时呼吸跳动。
7. **高仪式动效物理参数**：
   - 弹簧主曲线：`cubic-bezier(0.22, 1, 0.36, 1)`（抽屉、分段块、卡片浮现 `220ms`）；
   - 光标微光追踪（Spotlight Hover）：卡片顶边与表面跟随 pointer 的 `240px` 极淡径向高光（Light 4% 靛蓝 / Dark 8% 冰白）；
   - 图表入场绘制：`HonestRadar` 与 `ExamChronometer` 首次挂载执行 `stroke-dashoffset` 逐帧描边；
   - AI 思考态：液态呼吸光球（`AIThinkingOrb`）柔和脉动；
   - 无障碍降级：`@media (prefers-reduced-motion: reduce)` 自动切换为极简瞬态透明度过渡，关闭波形跳动与光环脉动。

---

## 3. 核心交互架构与页面规格

### 3.1 外壳导航与审计回归修复（Desktop 1440 + Mobile 390）
对应 Figma：[`02.1`–`02.5`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=3-3)、[`03.6`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=11-328)、[`04.1`–`04.4`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=3-5)。

- **可折叠悬浮毛玻璃左栏**：桌面默认支持展开（`232px`：品牌 Squircle、新建对话、4 主入口、最近对话、工作区切换）与一键折叠为窄图标条（`64px`，释放超宽对话画布）。
- **恢复 `⌘K` 全局命令面板**：悬浮熏黑/陶瓷毛玻璃弹层，支持即时检索历史对话、题库题目、待审面经，及快捷命令（开始模拟面试、打开记忆审核、LLM 测试、切换主题）。
- **消除移动端（`<=780px`）导航死胡同**：顶栏左侧补齐抽屉触发键，点击滑出 `312px` 左侧抽屉，完整呈现「新建对话 + 最近历史对话列表 + Demo 标识 + Personal/Demo 工作区切换」；桌面右侧 Context Inspector 在移动端自适应为圆角底部弹层（Bottom Sheet）。
- **恢复回归能力与布局漏洞修复**：
  - `MemoryPanel` 恢复完整候选记忆审核（**批准入库 / 编辑 / 驳回**），彻底移除矛盾的 `Dreaming` 死占位；
  - `InterviewSettings` 恢复 **LLM 连通性测试（`/settings/llm/test`）**及延迟回执、恢复环境变量默认、运行诊断/OTel Trace 入口（预留 `KNOWN_ISSUES` K3 落点）；
  - 修复 `WorkspaceLogin` 在 `100dvh` 外壳上方渲染裸退出按钮顶偏视口的问题（收纳进顶栏/账号区）；
  - 统一全站断点为 3 档（`<=768px` Mobile / `<=1120px` Tablet / `>1120px` Desktop），替换旧版 19 个碎片化断点；补齐顶层与路由级 `ErrorBoundary`、无阻塞 `<dialog>`（淘汰 5 处 `window.confirm/prompt`）与骨架屏。

### 3.2 80% 聊天主战场：极净默认态 + 按需召唤 + 动态双栏 Inspector
对应 Figma：[`v4.6 标杆 1`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=25-3)、[`v4.6 标杆 2`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=26-118)、[`02.3 分屏`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=8-464)。

- **极净默认态（反卡片堆砌）**：默认对话画布仅保留极简顶栏 + 可一键收起的单行晨间聚焦条 + 干净对话流 + 底部悬浮毛玻璃输入框。**压力旋钮、面试官出卷舱、能力证据校准环、通勤播客均不常驻占屏**，统一收进输入框底栏轻触发胶囊（`◎ 压力 · 真实`、`⊞ 面试官出卷`、`♫ 播客`）与 `/` 键盘菜单，**按需召唤、用完即收**。
- **动态双栏画布（Claude / Harvey 模式）**：
  - 对话流承载高频紧凑视觉卡片（单题评分证据卡、按需召唤的组卷舱/压力舱、LLM 自主调用的教学视觉卡片）；
  - 点开「完整参考解析」「会话记忆审核（带待审计数红点）」「完整执行轨迹」时，右侧平滑滑出 `420–440px` 可收起 Context Inspector 分屏对照。
- **轻量信任层（不打断对话流）**：回复顶部默认呈现折叠态执行步进条（如 `LLM 自主调用 2 项视觉工具 · 0.92s`），点击可展开详细步骤（承接 K3 Span 时间轴）；写操作审批（记忆候选、面经草稿）统一收归记忆面板与资料库审核。
- **统一悬浮输入框 + 消除模拟面试双输入框冲突**：
  - 自适应高度多行输入框（最多 8 行平滑增高），内置 `LiquidSegmented` 模式切换与支持 `↑↓ / Enter / Esc` 的 `/` 斜杠菜单；
  - 进入 6 步模拟面试时，顶部吸顶精简 6 阶段毛玻璃进度条，**直接复用同一个底部输入框切换为「模拟面试作答态」**（附草稿本机自动保存提示与独立提交按钮），彻底消除双输入框竞争；面试官压力旋钮可按需在右侧仪表舱调节（温和 / 真实 / 压力追问 + 打断开关）。

### 3.3 面试官多题型实时出卷与多题型考场体验（前后端协同）
对应 Figma：[`v4.6 标杆 4A 出卷舱`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=44-188)、[`v4.6 标杆 4B 多题型考场`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=44-358)、[`v4.6 标杆 3 座舱`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=26-301)、[`03.2 报告`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=10-88)。

#### 后端契约扩展（`server/app/services/interview_exam.py` + `models/question.py` + `scoring`）
1. **扩展 6 种题型枚举**：
   - `single_choice`（兼容原 `mcq`，单选）
   - `multi_choice`（多选：数组答案；支持「全对满分、漏选无错选按比例部分得分、含错选 0 分」的透明规则）
   - `fill_blank`（行内填空：题干含 `{{blank_0}}` 槽位；每个槽位配置 `accepted_keywords[]` + 语义判分 Rubric，支持精确命中与语义等价双轨判分）
   - `spot_bug`（判断 / 生产排错：给出场景或代码段，定位错误/判断真伪并附简短理由）
   - `open`（自由问答：沿用严格 Rubric 逐项证据评分）
   - `code`（代码与架构设计：等宽代码作答 + Rubric 评分）
2. **扩展 `InterviewExamConfig`**：
   - 支持 `question_mix: dict[QuestionFormat, int]`（各题型题量自由配比，如单选 3 + 多选 3 + 填空 2 + 排错 2 + 问答 1）；
   - 新增 `source: Literal["ai_live", "bank", "catalog", "library", "interview_set"]` 与 `duration_minutes: int | None`；
   - 当 `source="ai_live"` 时，后端调用严格 Structured Output（复用 B8 严格 Schema 解码器）按 `topic + difficulty + question_mix` 实时生成完整试卷（每题强制包含合法选项/填空标准答案 + Rubric + `generation_meta.source = "ai_live"`），校验全部通过后落库为本次考试题目并放行开考；正式考（`mode="test"`）交卷评分后正常更新能力画像，并保留 `AI 实时出卷` 溯源标注。
3. **前端考场与报告体验**：
   - 左侧悬浮硬件操控台：居中 `60 刻度 ExamChronometer` + 12 键铝制斜角答题矩阵（绿/琥珀/紫 LED 状态点）或分题型进度列表 + 实体快捷键帽提示（`TAB` 切空、`←/→` 切题、`F` 标星、`1-4` 选答）；
   - `fill_blank` 渲染为句内/代码内行内凹槽输入框，支持 Tab 顺序跳空；`multi_choice` 渲染为清晰方框复选与实时勾选计数；`single_choice` 渲染为发光凹槽晶体单选键；
   - 交卷报告严格按 **达标绿（PASS）/ 部分覆盖琥珀（PARTIAL）/ 失分红（WRONG）** 三态分层，每条失分证据直连「带入聊天专项复盘」与「同域新题复测」。

### 3.4 Agentic 视觉化概念教学体验（11 类视觉工具 + 声明式渲染引擎 + 系统编排）
对应 Figma：[`v4.6 标杆 5A 完整课堂`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=46-283)、[`v4.6 标杆 5B 2 卡轻量自适应编排`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=55-300)、[`01.5 · 11-Tool Visual Teaching Kit 展板`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=64-326)。

#### 核心范式：工具化暴露 + LLM 自主决策 + 前端确定性编排
废弃 `study_chat.py` 中基于脆弱正则的被动生图逻辑，将 **11 类视觉教学组件**以严格 JSON Schema 注册为 LLM 可自主调用的 UI Tools（按需组合 0–N 项，核心目标是把学生讲透、教会）：

| # | Tool 名称 | 教学职责与关键 Schema | 布局宽度（Layout Hint） |
| --- | --- | --- | --- |
| 1 | `render_analogy_card` | 核心直觉一句话 + 生活/工程类比映射（`core_idea`, `analogy_title`, `mappings[]`, `takeaway`） | `compact`（可并排） |
| 2 | `render_diagram` | 统一声明式矢量图，支持 5 种 `kind`：`layered_architecture`（分层架构图，含 `layers[]`/`nodes[]`/`edges[]`）、`flow`（执行流程）、`state`（状态机）、`sequence`（时序交互）、`decision_tree`（决策树）；点击节点/层可查看详解与链路高亮 | `compact` 或 `wide`（分层架构/时序/节点 >5 自动 `wide`） |
| 3 | `render_table` | 统一结构化表格与方案权衡矩阵（替代旧权衡卡），支持语义徽章列（`badge`）、等宽数值列（`tabular-nums`）、高亮推荐行（`highlight_row`）与决策结论底注（`verdict`） | `compact`（≤3 列）或 `wide`（≥4 列） |
| 4 | `render_step_stepper` | 单步执行推演器（`steps[]`: 标题、高亮状态快照、变量/缓存变化、核心说明），通过「上一步 / 下一步」与进度胶囊分步演进 ReAct、KV Cache、Raft、Attention 等动态过程 | `wide`（独占整行） |
| 5 | `render_interactive_lab` | **通用声明式参数实验沙盒**（兼容旧 `chunk/retry/checkpoint/queue` 4 预设，同时支持 LLM 声明 `controls[]` [分段/滑块/开关/旋钮] + `scenarios[]` 映射表 + `metrics[]` 输出；零动态 JS 执行） | `wide`（独占整行） |
| 6 | `render_code_block` | 日/夜双主题同步高亮代码块，支持 `annotated`（编号行内剖析标注）与 `diff`（踩坑反例 vs 生产修复双栏/行内对比）双模式 | `compact` 或 `wide`（`diff` 默认 `wide`） |
| 7 | `render_metric_chart` | 柱状/折线性能与指标对比图，**强制显式声明 `data_origin: "observed" \| "teaching"`**（诚实区分真实观测与教学示意），悬浮展示精确 `tabular-nums` 读数 | `compact` 或 `wide` |
| 8 | `render_micro_check` | 30 秒随堂 1 题快检（`single_choice` / `fill_blank`），即时校验反馈并直连独立复测 | `wide`（常置底） |
| 9 | `render_interview_playbook` | 面试实战答题骨架与追问防线卡（`opening_pitch` 一句话破题、`answer_layers[]` 分层话术、`follow_ups[]` 高频追问与应对、`red_flags[]` 避坑红线） | `compact` 或 `wide` |
| 10 | `render_formula_breakdown` | 数学公式逐项拆解卡（复用项目已内置 `katex` 渲染主公式 `latex`，配 `terms[]` 色块映射，点击/悬浮公式项联动高亮对应符号、直觉释义与工程代价，专治 Attention/Loss/Softmax/LoRA/复杂度） | `compact` 或 `wide` |
| 11 | `render_mindmap` | 概念关系思维导图（`root` + 递归 `branches[]` 确定性水平/放射树 SVG 布局，支持分支展开折叠与节点说明查看，适合体系综述与知识全景串联） | `wide`（独占整行） |

#### 统一受控声明式渲染引擎与安全边界
- **零 Mermaid / 零动态脚本**：所有图类（`render_diagram` 5 种形态、`render_mindmap`、`render_metric_chart`）由纯 React + 确定性 SVG 布局算法驱动，公式拆解复用现有 `katex`（`^0.16.47`），绝不执行 LLM 生成的任意 HTML/JS/CSS。
- **100% 双主题陶瓷/曜石原生质感**：图元直接消费 `--cp-*` 语义色板、`1.5px` 统一描边与 `tabular-nums`，彻底根治旧 `StudyArtifacts.tsx` 在深色模式下硬编码浅色 `#e7f2f5` 刺眼色块的问题。
- **交互可探索与无障碍**：架构图/思维导图支持节点点击展开释义与相关链路高亮，公式拆解支持符号与注释双向联动高亮；所有过渡动画遵循 `prefers-reduced-motion: reduce`。

#### LLM 决策自由度、后端容错与前端视觉编排
- **LLM 自主决策（0 到 N 不设硬上限）**：是否调用、调几项、调哪几项完全由 LLM 依据「如何最有效把当前学生教会」决定——简单追问 0 卡纯文本直答，单点拆解 1–3 卡，体系精讲按需组合多卡，避免为炫技而堆砌。
- **后端容错与 KV Prefix Cache 保护**：11 个工具定义静态置顶以保持 Prompt 前缀稳定；所有 Tool Payload 经后端严格 Pydantic Schema 校验，不合法时记录观测 trace 并静默降级为清晰 Markdown 文本，绝不中断流式回复或白屏。
- **前端确定性视觉编排器（`TeachingLayoutComposer`）**：
  - `0 张卡`：纯舒适排版 Markdown；
  - `1 张卡`：正文导引 + 单张卡片全宽舒展展示；
  - `≥ 2 张卡`：顶部自动生成**动态 Section 导航条**（仅列出本轮实际调用的 Section，点击平滑定位）；编排器自动将相邻 `compact` 互补卡配对为 2 列网格并强制 **CSS Grid 等高对齐（`align-items: stretch`）**，`wide` 卡（分层架构图、推演器、交互实验舱、思维导图、随堂快检等）自动独占整行，任何组合均保持垂直与水平严丝合缝。

### 3.5 能力对标、资料库与通勤播客
对应 Figma：[`03.3 能力对标`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=10-170)、[`03.4 资料库`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=11-85)、[`03.5 面经分栏审核`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=11-245)、[`04.4 手机播客`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=12-159)。

- **统一诚实雷达图（`HonestRadar`）+ 证据校准环（`EvidenceGauge`）**：合并 `interview/library/charts.tsx` 与 `interview/chat/DataCards.tsx` 两套冲突实现；当存在 `UNKNOWN`（`null`）维度时，实线绘制已评估维度的多边形，未评估维度以虚线轴 + 空心节点诚实标注（彻底修复原逻辑遇任意 `null` 整张多边形消失的缺陷），配交互式悬浮下钻卡片（点击直达聊天攻克或查看原答证据）。
- **资料库保留「概览九宫格 → 子页 → 返回」结构**：升级 6 分区卡片的陶瓷层次、待审高亮徽章与筛选器排版；面经审核保持左右分栏对照（左原文不可信输入高亮定位，右 AI 候选题显式 `AI 草稿` 徽章 + 批准/编辑/驳回 + 一键带入聊天试答）；底部配备带 `LiveWaveform` 的持久化通勤播客迷你条。

---

## 4. 工程架构与分波落地规划（供 `writing-plans` 拆解）

为降低大改风险、保证每步可独立测试与 PR 验收，建议拆为 **5 个顺序依赖清晰的工作流（Wave）**：

| Wave | 模块范围 | 关键交付与验证门禁 |
| --- | --- | --- |
| **W1 · 设计 Token 与精密微组件地基** | `web/src/interview/styles/tokens-v4.css`（与旧 `components.css` 彻底隔离）、引入 `lucide-react`、`web/src/interview/kit/`（`RotaryKnob`, `ExamChronometer`, `EvidenceGauge`, `LiquidSegmented`, `TactileButton`, `Keycap`, `HardwareToggle`, `AIThinkingOrb`, `LiveWaveform`, `HonestRadar`, `Skeleton`, `ErrorBoundary`） | `npm run typecheck`、`npm test`、`npm run build`、浅/深双主题对比度与 `prefers-reduced-motion` 单测 |
| **W2 · 外壳重构 + 极净聊天 80% 主战场** | 可折叠悬浮毛玻璃左栏、`⌘K` 全局命令面板、移动端左滑抽屉与底部 Inspector 弹层、极净聊天主页 + 按需召唤入口、动态右侧 Inspector（含恢复批准/编辑/驳回的 `MemoryPanel`）、统一悬浮 Composer + 6 步模拟面试去双输入框、日/夜同步代码块高亮、修复 `WorkspaceLogin` 与 `InterviewSettings`（恢复 LLM 连通测试） | 隔离实例浏览器 E2E 验证（桌面 1440 + 移动 390 浅/深双主题）、全量中英双语切换核验 |
| **W3 · 后端 6 题型引擎与全 AI 实时出卷 + 考场/报告重构** | 后端 `interview_exam.py` + `models` 迁移 + 6 题型 Schema/Scoring（`single_choice`, `multi_choice`, `fill_blank`, `spot_bug`, `open`, `code`）+ `source="ai_live"` 实时出卷校验入库；前端按需召唤「6 题型出卷舱」、熏黑曜石居中表盘多题型考场、三态报告与聊天闭环联动 | `python run_isolated_tests.py` 新增 6 题型组卷/判分/画像计入测试 + 前端考场交互与深色对比度验收 |
| **W4 · Agentic 11 工具视觉教学体系与声明式渲染引擎** | 后端 `study_chat.py` + `study_teaching_tools.py`（静态置顶注册 11 类严格 Schema 教学 Tools + 通用声明式实验沙盒协议 + 容错静默降级）；前端 `TeachingLayoutComposer`（动态 Section 导航 + 智能等高 2 列/全宽编排）+ 统一声明式 React+SVG+KaTeX 渲染器（覆盖分层架构/流程/状态/时序/决策树图、结构化权衡表、单步推演器、diff 代码块、诚实来源指标图、面试骨架卡、KaTeX 公式逐项联动拆解、思维导图及兼容旧 4 预设的交互实验舱） | 后端 11 类 Tool Schema 校验与降级单测 + 前端 0/1/2/6/11 卡编排等高对齐、双主题 SVG 与 KaTeX 联动交互验收 |
| **W5 · 能力对标、资料库、播客精修与终验收** | 能力页接入 `HonestRadar` + `EvidenceGauge` + 悬浮下钻；资料库概览与面经左右分栏精修；播客波形迷你条与手机播放器；清理 467 处内联样式与旧 `window.confirm` | `scripts/agent/verify.ps1` 全量隔离验证 + 浏览器全路由截图验收与预览证据归档 |

---

## 5. 规格自审清单（Spec Self-Review）
- **占位符扫描**：无 `TBD` / `TODO` 或未定细节；6 种题型枚举、11 个视觉教学 Tool、声明式 React+SVG+KaTeX 渲染边界、双主题色值、动效曲线与 5 波拆分均明确落盘。
- **内部一致性**：Figma 全部 7 页（`00`, `01`, `01.5`, `02`, `02.5`, `03`, `04`）与本规格书一一对应；全 AI 实时出卷决策已显式记录于 1.2 与 3.3 节；LLM 自由决策 0..N 工具调用 + 11 类视觉工具清单 + 零 Mermaid 声明式引擎 + 前端自动等高编排已显式记录于 2.2 与 3.4 节。
- **范围与可实施性**：严格限定在 `InterviewWorkspace` + 配套考试/教学后端，明确排除旧深蓝侧栏壳，按 W1–W5 独立可验收波次解耦。
