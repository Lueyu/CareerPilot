# CareerPilot 考试小模拟 IDE、分屏联动复盘、云端语音转写与防误点反馈架构设计

- **日期**：2026-12-06
- **基准基线**：`origin/dev` @ `1e0e06b`（已同步包含 `origin/master` @ `527bea7`）
- **Figma 设计稿主入口**：[Page 10 · Exam Mini-IDE, Interactive Review, Voice & Feedback](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=309-2)
  - [`10.0` 新增组件套件](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=309-3)
  - [`10.1A` 分屏考试复盘工作台（Dark）](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=310-2) · [`10.1B`（Light）](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=310-229)
  - [`10.2` 考场 CodeMirror 6 小模拟 IDE](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=311-74)
  - [`10.3` 云端 ASR 按住说话 + 防误点反馈状态机](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=312-80)
  - [`10.4` 移动端 390 分签复盘 + 拇指语音栏](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=311-330)
- **关联 ADR**：严守 [ADR 0002](../../adr/0002-fail-closed-scoring-and-evidence.md)（诚实证据边界）、[ADR 0007](../../adr/0007-accepted-no-code-sandbox.md)（代码题静态评审标注 `NOT_EXECUTED`）、[ADR 0009](../../adr/0009-vetted-ip-pinned-model-outbound.md)（出站 URL 校验与 SSRF 防护）、[ADR 0012](../../adr/0012-native-multiturn-gateway-and-focused-workflow-scope.md)（原生多轮与 Prefix KV-Cache 保护）。

---

## 1. 问题根因与设计目标

用户在 `/chat/:id?report=2` 场景下暴露出 4 类端到端体验断层，均已在源码核实：
1. **考试上下文 4 处断链**：前端 `ChatWorkspace.tsx` 读 `?report=` 只渲染静态 `<ReportCard>`，不传 `exam_id`/`order_no` 给 `POST /study/sessions/:id/messages`；后端 `NewMessage` 无对应字段、`turn_loader.py` 不加载考试冻结快照；Tier-0 ReAct 工具集缺少考试查询工具；`?prompt=` 参数从未被前端消费。
2. **报告与复盘学习割裂**：`ExamReport.tsx` 丢弃了后端已返回的 `skill_breakdown`、强中弱项与 `learning_tasks`，`UNKNOWN` 被错计入 `WRONG`；单题查看依赖 `<dialog>` 弹窗且无法针对某题或某条 Rubric 一键进入聊天教学；`PASS` 题无追问入口；「同域新题复测」仅跳回空白组卷表单。
3. **代码题无模拟 IDE**：`TimedExam.tsx` 中 `code` 题为 13 行裸 `<textarea>`（按 `Tab` 失焦、无行号/高亮/缩进/模板），且 `LiveExamQuestionSchema` 缺少可选 `code_language`/`starter_code`。
4. **缺云端按住语音输入 & 反馈易误点且无法填原因**：V4 聊天与考场未接入语音转文字；`MessageFeedbackBar.tsx` 无原因输入框，且点击即刻写库触发 `SystemDiagnostic`，手滑点错后会向 RSI 留下永久脏诊断。

---

## 2. 核心架构设计

### 2.1 双层考试上下文感知（显式绑定 + Tier-0 只读 ReAct 工具）
- **显式绑定与冻结快照注入**：
  - `StudySession.context` 持久化 `active_exam_id` 与 `active_question_order`；`EditSession` 与 `NewMessage`（`server/app/api/v1/study_chat.py`）新增向后兼容可选字段：`exam_id: PositiveId | None`、`exam_order_no: PositiveId | None`、`review_mode: Literal['direct', 'socratic', 'interviewer'] | None`、`rubric_criterion: str | None`。
  - 新增 `server/app/domains/study/exam_context.py`：严格按 `workspace_id` 隔离加载目标考试的 `Exam` + `ExamQuestion`（优先读 `frozen_snapshot`）+ `ExamAnswer`：
    - 整卷绑定：产出 1 条精简 `exam_summary` 摘录（`provenance: "assessment"`，含总分、耗时、各题题号/题型/得分/Verdict/失分要点）；
    - 聚焦单题：产出完整冻结题干（`provenance: "question_material"`）、用户提交原答（`provenance: "user_statement"`）、评分结论与逐条 Rubric（`provenance: "assessment"`）及参考答案，杜绝归因混淆。
  - `turn_loader.py` 将活跃考试快照并入当轮 `sources`；`prompt_composer.py` 把 `review_mode`（4 步直讲精解 / 苏格拉底启发 / 面试官追问）与 `rubric_criterion` 放入末轮 `turn_directives`（不污染 `messages[0]` 静态系统前缀，保护 C3 Prefix Cache）。
- **新增 2 个 Tier-0 只读 ReAct 工具**（`server/app/domains/study/agent_tools/exam_tools.py` 并注册至 `READ_ONLY_TOOL_SPECS`）：
  - `list_recent_exams(limit: int = 5, status: Literal['COMPLETED', 'ALL'] = 'COMPLETED')`：按 `workspace_id` 倒序返回最近考试列表（id、title、status、score、gained/total、弱项域、created_at）。
  - `get_exam_detail(exam_id: int, order_no: int | None = None)`：返回整卷逐题摘要，或指定 `order_no` 的完整冻结题面、用户原答（`user_statement`）、逐项 Rubric 得分/理由（`assessment`）及参考答案。

### 2.2 动态分屏考试复盘工作台与「点题即教 → 复测」闭环
- **桌面双栏 / 移动双签**：
  - 当 `/chat/:id?report=:examId` 或 `/chat/exam/:examId/report` 打开复盘时，桌面端（`>1120px`）采用左侧 `540px` `ExamReviewPane` + 右侧 `ChatWorkspace` 动态分屏（可一键折叠报告回纯聊天）；移动端（`<=768px`）切换为顶部双签（`诊断报告 | AI 精讲`）+ 置顶当前聚焦题条。
- **报告面板补全**（共享 `ExamReviewPanel` 组件供分屏与独立报告页复用）：
  - 顶部 4 格 KPI 严格拆分 `PASS` / `PARTIAL` / `WRONG` / `UNKNOWN`（修复原 `UNKNOWN` 归入 `WRONG` 的统计 Bug）；
  - 恢复 `skill_breakdown` 分域水平进度条与强/中/弱标签（点击某薄弱域可联动筛选题目）；
  - 每道题改为**手风琴原位展开**（保留完整溯源与 `ShadowJudgePanel`）：展开直接呈现原答（`code` 题内置轻量行级 Diff 对照我的代码 vs 参考实现）、参考答案、逐项 `criterion_scores` 与 `why_not_higher`，**每条 Rubric 旁均有「针对此点问 AI →」按钮**；`PASS` 题提供「深入追问 ›」；
  - 点击「教我这题」或某条 Rubric：**零跳页**，立刻更新 Composer 上方 `ActiveQuestionFocusPill`（`正在复盘 · 考试 #id · QN`）并自动发送一条带 `exam_id + exam_order_no + review_mode + rubric_criterion` 的复盘回合；顶栏提供 `直讲精解 / 苏格拉底引导 / 面试官追问` 切换。
  - **一键定向微复测**：支持从报告顶栏或单题卡直接调用既有出卷管线创建 1–3 题同失分域定向复测（优先复用关联 `LearningTask` 的 `retest_task_id`，无任务时以当前 `skill_key` + `question_count=3` 一键开考）。

### 2.3 考场 CodeMirror 6 小模拟 IDE（严守 ADR 0007）
- **前端轻量编辑器**（`web/src/interview/exam/CodeEditor.tsx` + `CodeDiffView.tsx`）：
  - 引入 `@codemirror/state`, `@codemirror/view`, `@codemirror/language`, `@codemirror/commands`, `@codemirror/autocomplete` 与多语言包（Python/JS/TS/Go/Java/SQL/JSON），零外部 CDN；
  - 特性：行号、多语言语法高亮、Tab=4 空格缩进（拦截焦点跳出）、自动缩进与括号闭合、`Ctrl+/` 行注释、代码折叠、语言切换下拉、`重置模板`、全屏专注切换、适配 Ceramic Light / Smoked Obsidian Dark 双主题；
  - `TimedExam.tsx` 遇到 `code` / `spot_bug` 题自动进入**左题干 + 右 IDE 分栏**（大屏保留可折叠计时表盘栏），编辑内容防抖同步至 `useExamDraft` 乐观锁；底栏诚实标注 `静态 Rubric 评审 · 不执行代码 (ADR 0007)`。
- **后端出题 Schema 向后兼容扩展**（`server/app/domains/assessment/exams/schemas.py` & `normalizer.py` & `versions.py`）：
  - `LiveExamQuestionSchema` 与冻结快照新增可选字段 `code_language: str | None = None`、`starter_code: str | None = None`（均为可选且默认 `None`，不破坏老题与已有测试）；前端遇旧题时按题干关键词自动推断语言，并提供「一键载入题干代码片段」。

### 2.4 云端 ASR「按住说话转文字」（SiliconFlow `FunAudioLLM/SenseVoiceSmall`）
- **后端配置与转写 API**：
  - 加密存储（沿用 G5 `seal_setting` / `open_setting`）：新增工作区级设置键 `ws:{ws.id}:asr`（回退全局 `asr` 及环境变量 `ASR_BASE_URL`、`ASR_API_KEY`、`ASR_MODEL`）；预置 `siliconflow` 档位：`https://api.siliconflow.cn/v1/audio/transcriptions` + `FunAudioLLM/SenseVoiceSmall`。
  - `server/app/api/v1/settings.py` 新增 `GET /settings/asr`、`PUT /settings/asr`、`POST /settings/asr/test`（只回显 `configured` 与脱敏掩码，绝不回显明文 Key；URL 必须通过 `validate_model_url` SSRF 校验）。
  - 新增 `server/app/api/v1/audio.py`：`POST /api/v1/audio/transcribe`（multipart 上传音频，限制 ≤5MB、校验音频 MIME/扩展名、工作区限流，经 `validate_model_url` 转发至 OpenAI 兼容 `/audio/transcriptions` 返回 `{ text, model, duration_ms, provider }`）。
- **前端按住说话交互**（`web/src/interview/voice/useVoiceRecorder.ts` + `HoldToTalkButton.tsx`）：
  - 使用标准 `MediaRecorder` 录制 WebM/Opus（兼容 Safari MP4 fallback），支持鼠标/触控长按说话、实时音量波形（Web Audio `AnalyserNode`）、60 秒自动截断、上滑/移出 48px 取消、`Alt+Space` 快捷键；
  - 松手上传 `/audio/transcribe` 后将文本插回光标处供校对编辑（不自动发送防误发）；若工作区未配置云端 ASR Key，自动降级调用现有 [speech.ts](file:///d:/agent-interview/web/src/lib/speech.ts) `Web Speech API` 并诚实提示配置 SiliconFlow。
  - 同步挂载于：聊天 `Composer`、考场主观/代码思路补充区、反馈详情输入框。

### 2.5 防误点「有帮助 / 待改进」详细反馈与 UX-RSI 数据底座
- **Expand-Contract 数据库迁移**（`server/migrations/20261206_exam_review_feedback_ux.sql` + `server/app/models/rsi.py`）：
  - `message_feedback.note` 扩至 `VARCHAR(1000)`；
  - `ck_message_feedback_reason_tag` 扩展支持 6 个负向标签（`inaccurate`, `off_topic`, `too_slow`, `bad_format`, `context_lost`, `ux_friction`）与 4 个正向标签（`clear_explanation`, `accurate_review`, `great_visual`, `practical_script`）。
- **防误点最终选择契约**：
  - 前端 [MessageFeedbackBar.tsx](file:///d:/agent-interview/web/src/interview/chat/MessageFeedbackBar.tsx) 点击「有帮助 / 待改进」**先进入本地草稿态**（不立即发请求），允许用户随时切换 `有帮助 ↔ 待改进`、勾选标签、输入 ≤1000 字原因或语音口述，点击「确认提交」才调用 `POST .../feedback`；点「取消」无任何副作用；
  - 已提交态支持「修改 / 改选」与「撤销」（新增 `DELETE /study/sessions/{session_id}/messages/{message_id}/feedback`）；
  - 后端 [study_chat.py](file:///d:/agent-interview/server/app/api/v1/study_chat.py)：`up` 同样持久化 `reason_tag` 与 `note`；`SystemDiagnostic` 按 `source_task_id=f"study_msg:{reply.id}"` 幂等覆盖，且用户将 `down` 改为 `up` 或撤销（`DELETE`）时将对应旧诊断 `outcome` 更新为 `SUPERSEDED`，杜绝误点污染 RSI。
- **UX-RSI 底座**：
  - 前端在报告↔聊天短时折返（15s 内）、点题进入复盘、未绑定上下文复盘提示、代码 IDE 编辑完成/放弃 4 处上报无 PII 事件至既有 `POST /api/v1/telemetry/events`；
  - `server/app/ai/rsi/bad_cases.py` 与 `scripts/rsi/rsi_cli.py` 新增 `ux_feedback` 与 `positive_goldens` 切片，将 `context_lost` / `ux_friction` 与带文本 `note` 的体验反馈独立聚类导出给后续 `project-discovery`。

---

## 3. 安全、边界与测试验收

- **跨租户与归因红线**：`exam_context.py` 与两个新 ReAct 工具全部强制 `Exam.workspace_id == workspace_id`；原答与评分严格区分 `user_statement` / `assessment`；代码题保留 `NOT_EXECUTED`。
- **出站与凭据红线**：ASR URL 强制经过 `validate_model_url`（防内网 SSRF），API Key 使用 `seal_setting` AES-GCM 加密且响应永不回显明文。
- **验证门禁**：
  1. 后端隔离 PG 测试：`python run_isolated_tests.py tests -q --tb=short`（含新增专项测试：`test_exam_review_context_and_tools.py`、`test_feedback_antimisclick_and_ux_rsi.py`、`test_cloud_asr_transcribe.py`、`test_code_exam_schema_compat.py`）；
  2. 前端门禁：`npm run typecheck`、`npm test`、`npm run build` 全绿；
  3. 隔离本地全栈 E2E 验证 + `dev` → `master` PR 验收登记 + `ecs-cloud-deploy` 6 步线上部署与公网核验。
