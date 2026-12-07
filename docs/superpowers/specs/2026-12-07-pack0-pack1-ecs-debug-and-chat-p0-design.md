# Pack 0 + Pack 1 Design Spec: ECS 秒级诊断工作流 & CareerPilot P0 止血修复

> 日期：2026-12-07  
> 基线：`origin/dev` (`2eb45e8`, 含 PR #169)  
> 关联路线图：本批为 4 阶段重构的 **Pack 0 + Pack 1**；Pack 2（Prompt 透视重设计，含 Figma 原型）与 Pack 3（Grill 2.0 项目/面经双模式 + 长期记忆重构，含 Figma 原型）的已确认顶层决策见文末「后续 Pack 锚点」，各自将独立建 Spec、画 Figma、开发并提 PR。

---

## 一、背景与已确认范围（Q1–Q14 结算）

本 Spec 覆盖两个紧耦合的前置交付包：

1. **Pack 0（全局运维技能扩展）**：扩展 `C:\Users\97956\.agents\skills\ecs-cloud-deploy`，新增一键只读云端诊断脚本 `scripts/inspect_ecs.ps1`，做到“收到任意线上聊天链接（如 `https://<host>:8443/chat/17`），单条命令拉齐 5 维脱敏后端现场并落盘”，并与浏览器会话/本机隔离实例联动看前端样式。
2. **Pack 1（CareerPilot P0 止血，PR 到 `dev`）**：
   - **P0-1 聊天 UI 修复（#1）**：修复 v5 引入的用户气泡第 2 轮起左对齐错乱；重构引用来源为按类型解析的结构化卡片，消灭原始 JSON 裸露，排除 `user_memory` 误触发「参考解析与评分要点」。
   - **P0-2 Prompt 透视权限门控（#2 前置）**：前后端双重门控仅对 `Owner` 与 `Developer` 开放，普通用户/Demo 彻底隐藏入口且后端不返回 `coach.trace`；普通用户点击「记忆库 / 记忆审核」分流到 `/library/memory`（完整开发者 Prompt 全文透视重设计留给 Pack 2 + Figma）。
   - **P0-3 附件异步上传、`.txt` 抽题全修复与 Grill 意图保留（#5）**：消除 `POST /import-materials` 30+ 秒卡顿与行锁阻塞，修复全局模型错配、`json_mode` 协议冲突、规则兜底吞题、`import` 硬编码覆盖 Grill 意图，并增加噪声元信息分离与低 headroom 防护。

---

## 二、Pack 0 设计：ECS 秒级诊断工作流（扩展 `ecs-cloud-deploy`）

### 2.1 文件与职责边界
- 新增：`C:\Users\97956\.agents\skills\ecs-cloud-deploy\scripts\inspect_ecs.ps1`
- 更新：`C:\Users\97956\.agents\skills\ecs-cloud-deploy\SKILL.md`、`references/troubleshooting.md`、`scripts/test_scripts.ps1`
- 复用：`scripts/common.ps1` 中的 `Read-EcsDeployConfig` 与 `ConvertTo-Utf8Base64`，零硬编码个人 IP/实例 ID/密钥。

### 2.2 `inspect_ecs.ps1` 接口与参数
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "<SKILL_DIR>/scripts/inspect_ecs.ps1" `
  [-Url "https://<host>:8443/chat/17"] `
  [-SessionId 17] `
  [-ImportId 3] `
  [-SinceMinutes 60] `
  [-OutFile "<path>"] `
  [-ConfigPath "<path>"]
```
- **URL 自动解析**：支持 `/chat/<id>`、`/sessions/<id>` 或 query 中的 `session_id=<id>`，自动提取整数 `SessionId`（严格校验正整数，防注入）。
- **两段式输出合同**（适配 `aliyun-openapi` MCP 调用模式）：
  - 默认 `-Mode render`（默认行为）：本地校验参数并生成一段只读远端 Python+PowerShell 脚本，输出 JSON：`{ sessionId, ecsRegion, ecsInstanceId, aliyunCliCommand, describeCommandTemplate }`。Agent 通过 `AlibabaCloud___CallCLI` 执行 `aliyunCliCommand`，再用 `DescribeInvocationResults --ContentEncoding PlainText` 取回结果。
  - `-DecodeResultFile <path>`（本地解包模式）：读取 Cloud Assistant 返回的 JSON/stdout，解压 `gzip+base64` 载荷，写入脱敏 UTF-8 JSON 到 `-OutFile`（默认 `.gemini/scratch/ecs-inspect-session-<id>.json`）并在控制台打印精简摘要（会话状态、各轮耗时/错误、抽题数量、慢请求列表）。

### 2.3 远端只读采集的 5 维证据与工程防坑
针对此前踩过的 Windows 远端坑，脚本内置 4 条硬约束：
1. **驱动与编码**：强制使用 `<installDir>\server\.venv\Scripts\python.exe` 的 `asyncpg` 连接 PostgreSQL（不依赖 `psycopg`）；远端脚本把 JSON **先 `gzip` 压缩再 `base64` 编码为纯 ASCII 单行输出**（彻底免疫 Windows GBK 乱码与中文 `\uXXXX` 膨胀，24KB Cloud Assistant 限制内可无损装下 ~120KB 原始 JSON）。
2. **严格脱敏（零密钥外泄）**：不回显 `.env` 内容、`DATABASE_URL`、`API_TOKEN` 或任何含 `key`/`secret`/`token`/`password`/`sk-` 的配置项。
3. **5 维采集内容**：
   - `session` + `messages`：`study_sessions`（`id/title/active_mode/context/updated_at`）及该会话所有 `study_messages`（`id/role/status/action/error/model/created_at`、内容长度+前 600 字预览、`sources` 类型与长度摘要、`coach.trace` 的 `calls/spans/events/release_sha`）。
   - `imports`：按会话关联的 `import_sessions`（或 `-ImportId` / 最近 3 条）+ 对应 `import_items`（`id/title/extract_confidence/suggested_skill_key/draft_answer` 前 300 字/`generation_meta`）。
   - `model_calls`：时间窗内或最近 15 条 `private_model_calls`（`model/provider/operation/prompt_tokens/completion_tokens/state/created_at`）。
   - `memories`：最近 15 条 `memory_items`（`id/mtype/tier/status/source/content` 前 200 字）。
   - `logs`：按会话活跃时间窗（或 `-SinceMinutes`）过滤 `logs/api.err.log` 与 `logs/worker.err.log`，提取所有 `duration_ms >= 2000`、`status >= 400`、`ERROR`/`Traceback` 及该 session 相关路径行（最多 60 行）。
4. **前端样式联动规范**（写入 `SKILL.md`）：
   - 优先使用 `inspect_ecs.ps1` 拉回完整后端/数据现场。
   - 如需检查线上实时视觉样式：调用 `browser` 子代理打开目标 URL；若触发 `WorkspaceLogin`，暂停请用户手动登录一次并保留该浏览器会话供后续复用（绝不把 `API_TOKEN` 写入任何文件或提示词）。
   - 若需迭代调样式或线上受鉴权阻塞，使用相同 commit SHA 启动本机隔离验收实例在回环地址复现验证。

---

## 三、Pack 1 设计：CareerPilot P0 止血修复

### 3.1 P0-1 聊天 UI 修复（气泡对齐 + 引用来源结构化卡片）

#### A. 用户气泡对齐修复
- **改动文件**：`web/src/interview/chat/chat.css`
- **根因修正**：
  - `.ia-chat-content`：显式补充 `grid-template-columns: minmax(0, 1fr);`，防止助手宽卡片撑爆隐式网格列宽。
  - `.cp-user-bubble-body`：改为 `display: grid; gap: 6px; min-width: 0; max-width: min(82%, 610px); justify-items: end;`。
  - `.ia-chat-user p`：将 `max-width: min(82%, 610px)` 改为 `max-width: 100%;`（保持 `width: fit-content; overflow-wrap: anywhere;`），消除双重 82% 缩窄与长消息左贴边。
  - `.cp-user-attachments`：补充 `justify-content: flex-end;` 使附件芯片同样靠右对齐头像。

#### B. 引用来源结构化卡片化
- **改动文件**：
  - `web/src/interview/chat/model.ts`
  - `web/src/interview/chat/CitationSourceItem.tsx`（新建独立纯展示组件，避免 `ChatWorkspace.tsx` 继续膨胀）
  - `web/src/interview/chat/ChatWorkspace.tsx`
  - `web/src/interview/chat/InlineReferenceCard.tsx`
  - `web/src/interview/chat/chat.css`
  - `server/app/api/v1/study_chat.py`
- **数据净化（后端）**：
  - 在 `study_chat.py` 的 `message_item(..., is_developer: bool)` 中，对非开发者请求剥离 `source` 内嵌套 JSON 或字段里的 `_debug`、`relevance_score`、`ce_prob`、`dense_score`、`bm25_score` 等内部打分键。
- **结构化解析（前端 `parseCitationSource` in `model.ts`）**：
  - 统一返回 `{ kind, categoryBadge, title, body, metaTags: Array<{ label, value }>, provenanceBadge? }`：
    - `user_memory`：解析 `type`/`content`/`provenance`，标题显示「记忆 · `<中文类型映射>`」，正文展示干净 `content`，来源徽标为「用户自述 / 系统沉淀」（不显示 `memory_id`/`revision`/`relevance_score`）。
    - `knowledge_doc` / `library_note`：直接交由已有 `KnowledgeCitationCard` 渲染（`ChatWorkspace.tsx` 与 `InlineReferenceCard.tsx` 统一复用）。
    - `skill_state`：解析 `知识点 ID`/`证据状态`/`证据数`/`掌握度` 等字段，展示为紧凑键值标签行而非原始 `{...}`。
    - `question` / `library_question` / `library_interview_set` / `project_memory` / `assessment` / `task` / `goal`：优先提取 `title`/`stem`/`summary`/`content`/`excerpt`/`rubric`/`description`，剩余非内部字段转成最多 4 个短标签；绝不把未解析的 `{...}` JSON 原文直接吐给用户（无法解析时安全提取可读文本片段或降级为简洁标签）。
- **排除误触发（`InlineReferenceCard.tsx`）**：
  - 修改 `isQuestionLinkedReply`：`action === "interview"` 或 `"critique"` 不再因“存在任意 `sources`（如 `user_memory`）”就弹出「📖 参考解析与评分要点」；仅当真正关联题目/评分参考（`question`/`bank_question`/`rubric`/`reference`/`exam_review`/`question_id`）时才渲染 `InlineReferenceCard`。
  - 消息底部的 `<details className="ia-chat-sources">` 保持默认折叠，展开后逐项渲染 `<CitationSourceItem />`，排版紧凑清晰。

---

### 3.2 P0-2 Prompt 透视权限门控与用户分流（#2 第一步）

#### A. 后端强门控（防抓包/直调泄露）
- **改动文件**：`server/app/api/v1/study_chat.py`
- **规则**：
  - 复用 `_is_developer_principal(ws)`（`can_view_developer_diagnostics(ws.id)`，仅 Owner 或 `account_tier == "developer"` 且非 demo 工作区返回 `True`）。
  - 在 `message_item(row, is_developer=...)`、`GET /study/sessions/{id}`、`GET /study/sessions/{id}/messages/{mid}` 及 SSE 完成帧序列化中：
    - 当 `is_developer == False` 时：**彻底移除 `coach["trace"]`**（含 `prompt_assembly_snapshot`、`spans`、`calls`、`hybrid_router`、`prefix_cache`、`reason_codes`、`rsi` 等全部内部遥测），仅保留普通用户需要的展示字段（如 `mode`、`attachments`、`memory_events`、`pressure_control`、`active_skill`）。
    - 当 `is_developer == True` 时：保持完整 `trace` 下发（供 Pack 2 重设计后的开发者 Prompt 透视台消费）。

#### B. 前端全入口门控与用户分流
- **改动文件**：
  - `web/src/interview/InterviewShell.tsx`
  - `web/src/interview/chat/ChatWorkspace.tsx`
  - `web/src/interview/chat/ContextInspector.tsx`
  - `web/src/interview/InterviewBrief.tsx`
  - `web/src/interview/library/LongTermMemorySection.tsx`
- **统一权限判定**：`const canInspectPrompt = Boolean(isOwner || isDeveloper || accountTier === "developer") && !isDemo;`
- **具体改动**：
  1. `InterviewShell.tsx`：顶栏 `"Prompt 透视"` 按钮（`topbar-prompt-inspector-btn`）仅当 `canInspectPrompt` 为真时渲染；非开发者禁止通过事件打开 Prompt 透视。
  2. `ChatWorkspace.tsx`：回复底部 `"查看当轮 Prompt ↗"` 及 cache-hit 工程徽章仅当 `canInspectPrompt` 为真时渲染；非开发者访问 `/chat?memory=1` 时不再打开 Prompt 透视抽屉，而是导航至 `/library/memory`（或在无 Prompt tab 的纯用户态记忆视图打开，绝不出现 `Layer / KV-Cache / Prefix SHA / tok`）。
  3. `ContextInspector.tsx`：加顶层防御门控——若 `!canInspectPrompt`，整个 Prompt 透视抽屉返回 `null`（不渲染任何工程诊断界面）。
  4. `MemoryWritePill`（「记忆库」按钮）、`InterviewBrief.tsx`（「打开记忆审核」）、`LongTermMemorySection.tsx`（原「查看 Prompt 透视」链接）：对普通用户统一改为跳转/定位到用户可读的 `/library/memory` 记忆管理页，不再误导到开发者工具。

---

### 3.3 P0-3 附件异步流、`.txt` 抽题全修复与 Grill 意图保留（#5）

#### A. 真异步流水线（消灭 33.5 秒卡死与行锁占用）
- **改动文件**：
  - `server/app/api/v1/study_chat.py`
  - `server/app/domains/study/import_staging.py`
  - `server/app/domains/study/chat/service.py`
  - `web/src/interview/chat/ChatWorkspace.tsx`
  - `web/src/interview/chat/Composer.tsx`
  - `web/src/interview/chat/useConversation.ts`
- **后端重构**：
  1. **`POST /api/v1/study/sessions/{session_id}/import-materials`** 目标响应时间 `< 500ms`：
     - 校验文件数量/大小并读入字节（或快速写入临时 staging buffer / 内存任务载荷），**不执行**子进程文档解析，**不执行** LLM 抽题。
     - 简短事务内创建 `user_msg`（带文件名/大小附件芯片、`coach.attachments`）与 `reply`（`status="generating"`, `coach.trace.stage="parsing_attachments"`），**立即释放 `StudySession` 行锁并 `commit` 返回 `202`**。
     - 响应合同：`{ ...ticket(user_msg.id, reply), session_id, import_staging: null, import_pending: true }`（保持向后兼容字段名，`import_staging` 在后台阶段 2 完成后写入 `StudySession.context["interview_import"]` 并通过 SSE `status`/`staging_ready` 事件触发前端 `GET /study/sessions/{id}/import-staging` 或会话刷新拉取）。
     - 同时传递当前 `model_id`（用户选定模型）、`active_skill` / `active_skills`、`skill_params` 到后台任务参数。
  2. **后台任务 `process_chat_import_and_reply(...)`**（在 `BackgroundTasks` 中执行，通过既有 SSE 通道向前端推送阶段状态）：
     - 阶段 1 `parsing_attachments`（解析文档/图片）：对纯文本 `.txt`/`.md`（`<= 2MB`）增加**安全内存直读快路径**（UTF-8 / UTF-8-SIG / GB18030 解码，`< 5ms`，不再拉起 Windows Python 子进程；PDF/DOCX/Office/图片仍走原安全隔离通道）。
     - 阶段 2 `extracting_questions`（抽取面试题 + 去重 + 写入 `ImportSession`/`ImportItem` + 更新 `StudySession.context["interview_import"]` + 更新 `user_msg` 附件摘要）。
     - 阶段 3 `streaming_reply`（调用 `generate_reply` 生成并流式输出首轮回复）。
     - 若阶段 1/2 失败（如图片无字、文件损坏），将 `reply` 标记为清晰的失败状态/引导提示并发送 SSE 终态事件，绝不静默挂死。
- **前端即时反馈**：
  - 点击发送后立刻清空 `pendingFiles` 与 `input`（失败时可恢复），乐观插入或立刻收到 `202` 刷新出用户消息气泡与生成中占位卡。
  - 发送按钮在 `uploadingImport || busy` 期间显示 spinner 状态。
  - 在生成中占位卡上按 SSE 阶段实时显示可读进度：`正在读取附件… → 正在识别面试题… → 正在生成首轮回复…`。

#### B. 抽题准确率全链路修复（LLM 主路径 + 规则兜底 + 噪声分离）
- **改动文件**：
  - `server/app/domains/study/import_extract.py`
  - `server/app/domains/study/import_staging.py`
  - `server/app/domains/bank/import_text.py`
- **4 处根治**：
  1. **修复模型选择与 BYOK/会话模型对齐**：
     - `parse_and_stage_chat_materials` 优先解析本次请求/会话的 `active_model_id` 及工作区私有模型配置（优先同供应商 fast/flash 模型、显式关闭 `thinking`/`reasoning_effort` 以将抽题耗时压到 2–5 秒），仅在未配置时才回退全局 `get_llm_config()`。
     - `extract_questions_from_text` 不再仅检查全局 `adapter.active`，而是检查传入的 `cfg` 是否有效（`bool(cfg and (cfg.get("api_key") or cfg.get("model"))) or adapter.active`）。
  2. **修复 `json_mode=True` 与数组 Prompt 协议冲突**：
     - 将 `TEXT_EXTRACT_SYSTEM` 与 `VISION_EXTRACT_SYSTEM` 统一改为严格输出 **JSON Object**：
       ```json
       {
         "questions": [
           {"title": "完整面试题干", "skill_key": "agent|rag|memory|tools|eval|backend|reliability|deploy", "confidence": 0.9, "notes": "可选追问要点"}
         ],
         "interview_notes": ["非考题元信息，如面试官节奏、时长、反问环节、标签等"]
       }
       ```
     - `parse_llm_extracted_questions` 兼容解析 `{"questions": [...], "interview_notes": [...]}`、任意含 list 的 dict 字段、单题 dict 以及裸 JSON 数组；同时在 LLM 失败或超时时以 `logger.warning` 明确记录 `error_kind`/`status`/`provider`，不再静默吞掉。
     - 超长文本（`> 24,000` 字）支持分段提取合并去重而非静默截断丢题。
  3. **彻底修复 `import_text.py` 规则兜底吞题 Bug**：
     - 修复 `extract_structured_questions(text, include_numbered_answers=True)` 的分题逻辑：
       - **区分显式问答块与编号题单**：当当前题来自显式 `问：`/`Q:`/`### ...？`（`explicit == True`）时，其下方答复体中的 `1.`/`2.` 仍按答案要点保留（不破坏“问答含编号要点”格式）；当当前处于非显式编号题单（`explicit == False`）且遇到编号行（`1.`/`2.`/`3.`...、`1、`、`1)`、`(1)`、`（1）`、`Q1:`/`问1：` 等）时，**每一条新的编号项都视为独立题目**（不再要求后续行必须带 `?`/`？` 或以 `什么/如何/怎么/为什么` 开头）。
       - 放宽单行长度范围至 `3 <= len <= 400`（不再丢弃短题如 `8.开放题` 或长题干如 `5.设计一个从prd需求编码-测试-上线-营销全流程的toc的app...`）。
       - 非编号的缩进/续行才归入当前题的描述或 `draft_answer`。
  4. **分离非考题噪声元信息**：
     - 无论是 LLM 抽取还是规则兜底，对明显非考题行（如 `#标签`、`反问2min`、`很多小问题忘记了`、`忘了`、括号内的面试官吐槽 `(回答->追问->打断...)`）自动归入 `staging["interview_notes"]`（展示为“面经备注 / 面试风格”），不污染正式考题清单；保留所有可练考题（对用户 `/chat/18` 样本 312 字 `.txt`，应准确识别出 7–8 道真实考题，并把第 9/10 条及括号吐槽、`#标签` 归入 `interview_notes`）。

#### C. 尊重会话 Grill 意图 & 消除硬编码覆盖
- **改动文件**：`server/app/api/v1/study_chat.py`、`web/src/interview/chat/ChatWorkspace.tsx`
- **规则**：
  - `Composer` / `ChatWorkspace` 调 `POST /import-materials` 时，一并传出当前 `model_id`、`active_skill` / `active_skills`、`skill_params`。
  - 后端判定是否处于 Grill 语境：当前请求带 `active_skill == "grill"`、或 `session.active_mode == "interview"`、或会话标题/首轮用户消息明确包含 `grill` 追问意图。
  - 若处于 Grill 语境且用户未手写额外文字指令：自动生成的用户消息与 `action` 改为 **Grill 拷打面经模式**（列出识别出的 1..N 题干清单 + 面经备注，直接从第 1 题开始“先由你作答 → 追问深挖 → 讲思想与关联概念”），而不再覆盖成 `action="explain"` 的单向灌输“逐题精讲”。

#### D. 补齐 Token Headroom 安全检查（承接 PR #169）
- 验证 `origin/dev` (`2eb45e8`) 已合入的 64k/128k 上下文与 `select_turn_tool_flags`，并在 `orchestrator.py` 补一条显式保护：当 `allow < 1024`（剩余输出空间过低）时自动降级裁掉非必需工具，杜绝再次出现 `output_limit=305` 导致截断失败。

---

## 四、测试与验收计划（Pack 0 + Pack 1）

### Pack 0 验证
- 运行 `powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\97956\.agents\skills\ecs-cloud-deploy\scripts\test_scripts.ps1"`（新增 `inspect_ecs.ps1` 的语法检查、URL 解析单测、非法参数拒绝、gzip+base64 解包单测、脱敏断言）。
- 实测一次只读跑 `inspect_ecs.ps1 -Url "https://<ecs-host>:8443/chat/17"` 经 Cloud Assistant 拉回并本地解包成功，确认无乱码、无截断、零敏感值泄露。

### Pack 1 验证
1. **后端隔离测试**（`server/run_isolated_tests.py`）：
   - `test_study_chat_permissions`：验证普通用户与 Demo 请求 `GET /study/sessions/{id}` 与消息接口时，`coach.trace` 完全不返回、引用来源不含 `_debug`/`relevance_score`；Owner/Developer 完整返回。
   - `test_immersive_chat_import` + 新增 `.txt` 真实样本回归测试（含用户 `/chat/18` 同款 10 项混合编号+吐槽+标签 `.txt`）：验证 (a) `POST /import-materials` 快速返回 `202` 且在后台完成解析抽题；(b) JSON Object 模式 LLM 抽题正确解析 `questions` 与 `interview_notes`；(c) 规则兜底不再吞掉 `2.`/`3.`/`5.~8.`，正确分离 `9.`/`10.`/`#标签` 噪声；(d) 会话带 grill 意图时不覆写为 `explain`。
   - `test_orchestrator_headroom`：验证剩余输出空间 `< 1024` 时自动裁剪工具，不会以 `305` tokens 发起调用。
2. **前端测试与类型检查**（`web/`: `npm.cmd test`、`npm.cmd run typecheck`、`npm.cmd run build`）：
   - 气泡对齐 CSS 回归与引用来源 `parseCitationSource` / `CitationSourceItem` 单测（覆盖 `user_memory`/`skill_state`/`question`/`knowledge_doc` 均不输出原始 JSON，且 `user_memory` 不触发 `InlineReferenceCard`）。
   - Prompt 透视权限单测：普通用户/Demo 不渲染顶栏按钮、回复底栏按钮和 `ContextInspector`；Owner/Developer 正常显示。
   - 附件上传异步阶段展示单测。
3. **本机隔离实例浏览器端到端验收**：在独立端口与测试库启动本次 worktree 版本，验证长短多轮用户气泡均严格右对齐、引用卡片可读无 JSON、普通用户与 Owner 权限隔离、上传 `.txt` 即时反馈且全部真题准确识别。

---

## 五、后续 Pack 锚点（已于 Round 1–2 确认，后续独立建 Spec + Figma）

- **Pack 2（Prompt 透视重设计 — 先出 Figma 原型）**：仅 Owner/Developer 采集脱敏真实装配载荷 `coach.trace.prompt_debug`（<=120KB）；展示真实调用指标、System/Memory/History/Tool Schemas 实际 Token 占比条与可折叠全文、ReAct 轨迹、一键复制脱敏 Debug JSON。
- **Pack 3A（Grill 2.0 项目 & 面经双模式 — 先出 Figma 原型）**：持久化会话状态机 + 修复前后端参数对齐 + Grill 白名单工具（项目读代码 + 视觉 `render_diagram`/`render_code_block` + `memory_save`）；正交两层「通用 Grill 引擎 + 行业/岗位策略包」，首发精雕 `tech_ai · AI Agent 社招`（功能/设计/工程三层法 + 选型/放弃/代价对比 + 卡壳源码图示拆解再回考），复用到 `target=interview_exp` 面经模式（双入口 + 进度条 + 思想/关联概念配图 + 按需入库）。
- **Pack 3B（长期记忆重构）**：借鉴 Mem0 / Letta / Zep，收紧为 4 类高价值记忆（Capability & Blindspot 演化、Project Ownership & Trade-offs、Profile & Constraints、Working Focus & Coaching Rules）；双通道写入（Grill 节点 `memory_save` + 收官提纯 `SUPERSEDE`）；召回相关性硬阈值；清理/归档存量流水账噪声。
