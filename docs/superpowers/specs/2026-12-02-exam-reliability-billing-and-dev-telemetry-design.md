# AI 实时出卷高可靠化、计费去阻断、任务中心真清空与开发者独立 Telemetry 控制台设计方案

- **日期**: 2026-12-02
- **基线版本**: `origin/dev` (`e42adbb`)
- **Figma 设计稿**: [CareerPilot v4 · 07 · Developer Telemetry Console](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=118-2)（[`07.1 总览与性能指标 + 外部 Agent 导出`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=118-21) · [`07.2 报错 4 层复现剖析 + Agent 复现包构建`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=118-22)）
- **关联 ADR**: [ADR 0008 (私有模型预留结算账本)](../../adr/0008-private-model-reserve-settle-ledger.md)（本次修订移除 `RESERVATION_EXCEEDED` 全天熔断）、[ADR 0012 (原生多轮网关)](../../adr/0012-native-multiturn-gateway-and-focused-workflow-scope.md)、F7 安全错误边界

---

## 1. 背景与根因总览

线上（`origin/dev`）集中暴露了 5 个直接破坏用户体验的问题，根因已在源码级确认：

1. **AI 实时出卷反复 Schema/Rubric 校验失败**：
   - `LIVE_EXAM_SYSTEM_PROMPT`（`server/app/services/interview_exam.py:149-158`）未声明 `LiveExamQuestionSchema` 的完整字段列表（甚至未出现 `format` 字段名），且流式出卷（`server/app/services/live_exam_tasks.py:576`）未传 `response_format` JSON Schema，DeepSeek 等方言默认 `supports_json_schema=False`，导致模型只能盲猜字段名。
   - `LiveExamQuestionSchema` 配置了 `ConfigDict(extra="forbid")`，模型多吐 `explanation`/`id` 等无害字段即被拒；单选题强依赖手写 `rubric_points` 与 `reference_answer`；补题反馈被截断到 240 字符（`interview_exam.py:305`）。
   - 流式调用未传 `output_limit`，回退至全局默认 `4096`（`config.py`），思考模型将 `reasoning_tokens` 计入输出预算后极易触发 `finish_reason="length"` 截断。
   - `live_exam_tasks.py:326,662` 与 `interview_exam.py:317` 仍调用全局 `llm_adapter._effective()`，未走双轨工作区级 `_effective_for_workspace(workspace_id)`。
2. **账本超预留熔断锁死全天（`RESERVATION_EXCEEDED`）**：
   - 思考模型或中转站常将 `reasoning_tokens` 计入 `usage.completion_tokens` 导致实报费用高于预留；`private_model_billing.py:363-372` 只要当天任意 1 笔 `actual_nano_cny > reserved_nano_cny`，就全局熔断至次日 00:00（UTC+8）。
3. **未配置单价的新模型/自定义中转直接 503（`MODEL_PRICE_REQUIRED`）**：
   - `llm_presets.py:43-46` 仅包含旧官方型号（缺少 `deepseek-v4-flash` 等）且严格锁死官方 `base_url`，其余模型默认按 `metered` 准入并 fail-closed 报 503。
4. **聊天框点击「重新生成」后旧错误卡片残留**：
   - 后端 `retry_live_exam_task` 新建 `BackgroundTask`，旧失败行仍在库中且 `origin_session_id` 不变；前端 `retryTaskById` 未移除旧绑定，且 `ChatWorkspace.tsx:251-252` 按 `origin_session_id` 全量渲染，刷新后必复活。
5. **消息中心「报错」无法真正清空 & 开发者缺乏可复现分析后台**：
   - 前端 `clearErrors()` 仅清 `localStorage` 中的 `errors`；清完后清空按钮因 `errors.length > 0` 消失，后端返回的失败任务全部变为 `unlinkedFailedTasks` 赖在列表与计数中，且「全部」Tab 会渲染空白容器。
   - 原有开发者性能监控界面 `Ops.tsx`（含 TTFT P50/P95、Latency P50/P95/P99 等指标）在 V4 切到 `InterviewWorkspace.tsx` 后未挂载路由；且缺乏跨用户删除留存的 4 层完整复现诊断底座。

---

## 2. 核心设计目标与原则

1. **AI 实时出卷高通过率 + 用户无感兜底**：先将模型一次通过率拉高至接近 100%；在非配置类硬错仍有缺口时，按三级放宽自动从已审核题库补齐，用户侧无感顺滑开考，开发者后台精确记录兜底率以便持续压低至 0%。
2. **计费只保预算上限、不误伤正常使用**：移除 `RESERVATION_EXCEEDED` 熔断（修订 ADR 0008），保留预留与按实结算账本和日预算硬上限；未知模型与中转默认平滑走 `token_only`。
3. **用户侧真删除/真清空，开发者侧永不丢现场**：用户删除/重试/清空操作可物理清理 `BackgroundTask` 并彻底清空消息中心报错；所有失败、兜底、超预留与 API 报错独立归档至只增不删的 `system_diagnostics` 表，包含 4 层完整复现快照。
4. **独立开发者 Telemetry 控制台，前后端双重硬隔离**：整合原 `ops.py` 性能指标（TTFT/Latency P50/P95/P99、Token/Cost、活跃用户与趋势）与新的出卷漏斗、失败字段排行、模型/Prompt 横评和复现包导出，独立挂载在 `/dev/telemetry`（`/ops` 重定向兼容），仅 `is_owner === true` 的开发者可见且可访问。

---

## 3. 模块一：AI 实时出卷高可靠引擎

涉及文件：
- `server/app/services/interview_exam.py`
- `server/app/services/live_exam_tasks.py`
- `server/app/services/llm_dialect.py`
- `server/app/services/prompt_registry.py`（更新 prompt 注册表版本号，支持版本维度对比）

### 3.1 显式契约 Prompt + 按题型动态 JSON 示例
- 升级 `LIVE_EXAM_SYSTEM_PROMPT`（新增版本标识，如 `live-exam-v2`）：
  - 明确给出顶层结构 `{"questions": [...]}` 以及每个题目的**完整字段契约**：
    - `format`: 必填，枚举 `"single_choice" | "multi_choice" | "fill_blank" | "spot_bug" | "open" | "code"`
    - `title`: 必填，字符串（6–2000 字符）
    - `difficulty`: 必填，整数 `1..5`
    - `options`: `single_choice`/`multi_choice`/`spot_bug` 为 4–5 个非空字符串数组，其余题型为 `null`
    - `answer_index`: `single_choice`/`spot_bug` 为 `0..len(options)-1` 整数，其余为 `null`
    - `answer_indices`: `multi_choice` 为 2–3 个升序整数数组，其余为 `null`
    - `blanks`: `fill_blank` 为 `[{"label": "...", "accepted_keywords": ["..."], "semantic_hint": "..."}]`（1–3 项，题干必须包含连续 `{{blank_0}}`, `{{blank_1}}`...），其余为 `null`
    - `code_snippet`: `spot_bug`/`code` 可选代码片段，其余为 `null`
    - `rubric_points`: 必填数组，元素形如 `{"title": "...", "detail": "...", "keywords": ["..."]}`
    - `reference_answer`: 必填字符串（>= 4 字符）
    - `advice`: 可选字符串，默认 `""`
  - 新增 `build_live_exam_system_prompt(batch_mix: Mapping[QuestionFormat, int]) -> str`：只注入本次 `batch_mix` 实际包含题型的精简合法 JSON 示例（避免无关题型噪音，节省 token 且大幅提升 DeepSeek/中转模型的格式遵从率）。
- **结构化解码协同**：
  - 在 `_stream_single_batch` 中检测 `resolve_dialect(cfg["provider"], cfg["model"]).supports_json_schema` 且 endpoint 未命中 B8 负缓存时，流式/非流式均尝试传编译后的 `response_format`（兼容 `json_schema` 400 自动降级为 `json_mode=True` 且零扣费，沿用 B8 负缓存机制）；
  - 不支持 `json_schema` 的方言（如 DeepSeek、Anthropic、通用中转）继续使用 `json_mode=True` + 显式契约 Prompt。

### 3.2 校验前无损规范化层（`normalize_live_question_item`）
在 `validate_and_build_live_question()` 调用 `LiveExamQuestionSchema.model_validate()` **之前**，执行确定性无损清洗，返回 `(normalized_dict, repairs_applied: list[str])`：
1. **字段别名归一**：
   - 缺 `format` 时依次从 `question_type` / `qtype` / `type` 映射（如 `"mcq"` → `"single_choice"`），记录 `alias:type->format`。
   - 缺 `title` 时兼容 `question` / `stem` / `prompt`，记录 `alias:question->title`。
   - `answer_index` 若为字符串数字 `"0"` 或选项字母 `"A"`/`"B"`/`"C"`/`"D"`，映射为对应 `0..3` 整数，记录 `coerce:answer_index`。
   - `answer_indices` 若为字母列表 `["A", "C"]` 或字符串 `"0,2"`，映射为去重升序整数列表，记录 `coerce:answer_indices`。
   - `rubric_points` 若误写为 `rubric` / `scoring_points` 键名，或元素为纯字符串列表 `["要点1", "要点2"]`，归一化为 `[{"title": s, "detail": s, "keywords": []}]`，记录 `coerce:rubric_points`。
   - `reference_answer` 若误写为 `explanation` / `analysis` / `answer_explanation`，映射到 `reference_answer`。
2. **安全剔除未知冗余字段**：
   - `LiveExamQuestionSchema` 本身保留 `ConfigDict(extra="forbid")`（确保 OpenAI/Qwen/Gemini strict `json_schema` 编译出的 `additionalProperties: false` 合法），由校验前置的 `normalize_live_question_item()` 将已知字段外的无害冗余键（如 `id`, `index`, `topic`, `tags`, `explanation`, `analysis`, `score` 等）剥离并记录 `strip_extra:<key>`，避免非 strict 模型因多吐字段被误杀。
3. **非核心字段确定性兜底（仅限客观选择题）**：
   - 对 `single_choice` / 带选项 `spot_bug`：当 `options` 与 `answer_index` 均已合法，但缺少 `reference_answer`（或长度 < 4）时，自动以 `"正确答案：" + options[answer_index]` 补齐；若缺少 `rubric_points`，自动补 1 条基于正确选项的解析要点，记录 `fill_default:objective_rubric`。
   - 对 `multi_choice`：当 `options` 与 `answer_indices` 合法但缺 `reference_answer`/`rubric_points` 时同理补齐。
   - 对 `fill_blank`：若题干占位符从 `{{blank_1}}` 1-based 连续编号且长度与 `blanks` 一致，自动归零移位为 `{{blank_0}}`... 并记录 `shift:fill_blank_1based`。
4. **不可妥协的判分底线（继续严格拒绝）**：
   - `single_choice`/`multi_choice` 选项少于 2 个或答案索引越界；
   - `fill_blank` 占位符数量与 `blanks` 不一致或缺少 `accepted_keywords`；
   - `open` / `code` 缺少有效 `rubric_points` 或无法通过 `question_snapshot()` 的 `compile_rubric()` 编译校验。
5. **完整错误明细**：
   - `validate_and_build_live_question()` 返回结构化 `ValidationIssue`（包含精确 Pydantic 字段路径列表如 `["format:missing", "rubric_points.0.title:string_too_short"]`、完整错误文本至 1000 字符以及 `repairs_applied`），补题轮次将完整失败字段传回模型，不再截断到 240 字。

### 3.3 输出预算、批次上限与工作区双轨对齐
- **工作区模型配置对齐**：`create_live_exam_task`、`generate_ai_live_paper`、`_run_live_exam_task` 全部从 `llm_adapter._effective()` 切换为 `llm_adapter._effective_for_workspace(workspace_id)`，支持用户 BYOK 与共享模型双轨。
- **动态输出 Token 预算**：`_stream_single_batch` 根据批次题数与模型类型显式传入 `output_limit`（传入 `cfg` 副本，不污染全局配置）：
  - 基础公式：`min(12000, max(8192, batch_total * 2000))`（覆盖思考模型的 `reasoning_tokens` + 结构化 JSON 正文，防止 4096 触顶截断）；
  - 单批最大题数 `BATCH_SIZE` 从 `6` 调优为 `4`（降低单次输出总长度与长尾截断风险，同时加快首题流式出现速度）。
- **流式截断抢救增强**：当出现 `output_truncated` 但 `_IncrementalQuestionScanner` 已扫出部分合法完整题目对象时，保留已通过校验的题目并仅补齐剩余题。

### 3.4 用户无感的已审核题库三级自动补齐
- **触发条件**：
  - 仅在 AI 实际进入生成循环且经过自动补题轮次后 `len(accepted_questions) < target_total` 时触发；
  - **配置/账务类硬错绝不触发兜底**（保持直出错误引导修复）：`AI_LIVE_LLM_UNCONFIGURED`、`LLM_AUTH_INVALID`、`LLM_INSUFFICIENT_BALANCE`、`LLM_MODEL_NOT_FOUND`、`DAILY_BUDGET_EXHAUSTED`、`MODEL_OUTBOUND_POLICY`、`OUTBOUND_*`、`RECOVERY_QUARANTINED`。
  - 其余缺口（`AI_LIVE_GENERATION_INVALID`、`AI_LIVE_GENERATION_TIMEOUT`、输出截断、上游瞬时网络/限流/5xx）均自动进入题库补齐。
- **三级放宽检索算法**（新增 `fill_missing_live_questions_from_bank(session, workspace_id, config, remaining_mix, exclude_titles)`）：
  - 公共基础约束：必须满足 `bank_list_question_clause(workspace_id)` + 非 `PRACTICE_ONLY`（当 `mode=="test"` 时）+ `skill_id IS NOT NULL` + 非 `is_study_chat_review` + 通过 `question_snapshot()` 校验；在 `mode=="test"` 下严格排除 `exposed_families(session, workspace_id)` 及历史已考题组，且排除本次已接受的题干/题族。
  - **Level 1**：匹配 `config.topic`（或解析出的 `skill_id`） + 精确匹配缺口题型 `fmt`；
  - **Level 2**：放宽 topic/skill，仅匹配缺口题型 `fmt`；
  - **Level 3**：放宽题型，匹配任意可评分已审核题（优先难度接近 `config.difficulty`）。
  - 直接复用已有已审核 `Question` 持久化行（不复制新 `Question` 行，由 `issue_exam` 直接关联到 `ExamQuestion`），若连 Level 3 都凑不足空缺题数，才回退到失败状态。
- **用户侧无感 & 开发者侧全透明**：
  - 用户界面（聊天卡片、消息中心、`thinking_log`）按正常出卷完成展示（不出现「题库补齐」「兜底」等字样）；
  - 后台 `system_diagnostics` 记录一条 `category="exam_generation"` 事件，完整写明 `ai_accepted_count`、`bank_filled_count`、`bank_fill_levels`（`{"L1": x, "L2": y, "L3": z}`）、触发原因及全部被拒题目快照。

---

## 4. 模块二：计费与预算去阻断（含 ADR 0008 修订）

涉及文件：
- `server/app/services/private_model_billing.py`
- `server/app/services/llm_presets.py`
- `server/app/services/llm.py`
- `web/src/interview/InterviewSettings.tsx`
- `docs/adr/0008-private-model-reserve-settle-ledger.md`

### 4.1 彻底移除 `RESERVATION_EXCEEDED` 全天熔断
- 删除 `private_model_billing.py:363-372` 的 `overrun` 查询与 `BudgetPolicyError("RESERVATION_EXCEEDED")` 抛出逻辑。
- 保留**联网前独立事务预留** + **返回后 `asyncio.shield` 按实结算** + **`daily_budget_cny` 日总额硬上限检查**：
  - 全站日预算上限：`spent_all + reserved <= daily_limit`；
  - 当 `cfg.get("source") == "shared"` 且存在 `cfg.get("daily_limit_cny")` 时，同步校验当前 `workspace_id` 今日消耗 `spent_ws + reserved <= ws_daily_limit`（补齐已存在但之前未接入 `reserve()` 的共享工作区单日限额）。
- **超预留诊断留底**：在 `settle()` 中，当 `mode == "metered"` 且结算出的 `call.actual_nano_cny > call.reserved_nano_cny` 时：
  - 照常按实际金额写入 `call.actual_nano_cny` 与 `call.charged_nano_cny`（绝不截断、绝不熔断后续请求）；
  - 异步/非阻塞向 `system_diagnostics` 写入一条 `category="billing_overrun"` 记录，包含 `provider`、`model`、`base_url_host`、`input_ceiling`、`prompt_tokens`、`max_tokens`、`completion_tokens`、`reserved_nano_cny`、`actual_nano_cny`、`overrun_ratio`，供开发者在 `/dev/telemetry` 持续校准估算系数。
- 同步修订 `docs/adr/0008-private-model-reserve-settle-ledger.md`：记录“取消单笔超预留全天熔断，改为按实入账 + 日预算上限保护 + 超预留遥测告警”的演进决议。

### 4.2 未配置单价的新模型/自定义中转默认退化 `token_only`
- `server/app/services/llm_presets.py`（及前端 `InterviewSettings.tsx` 默认预设）仅收录**有确切官方公开价**的官方型号，绝不编造或猜测未公开/中转模型单价（坚持诚实计费原则）。对 `deepseek-v4-flash` 等新模型或自定义中转 `base_url`，统一走下方 Layer 5 自动 `token_only` 兜底（用户如需金额统计，可随时在设置页手填自定义单价）。
- 修改 `resolve_model_billing()`（`private_model_billing.py:177-256`）：
  - Layer 1–4 优先级不变（probe draft → UI `AppSetting('llm_billing')` → `.env PRIVATE_LLM_PRICES` → 内置官方预设 `llm_presets.py`）；
  - **Layer 5 改为平滑退化**：当上述 4 层均未命中且未显式强制要求单价时，返回 `ResolvedModelBilling(billing_mode="token_only", price_source="auto_token_only", input_cny_per_million=None, output_cny_per_million=None, daily_budget_cny=daily_budget_cny)`，不再抛出 503 `MODEL_PRICE_REQUIRED`。
  - `reserve()` 对 `token_only` 照常记录 `PrivateModelCall`（`billing_mode="token_only"`, `reserved_nano_cny=0`, `charged_nano_cny=0`），`settle()` 照常落库 `prompt_tokens` 与 `completion_tokens`，便于 `/dev/telemetry` 准确统计 token 消耗与性能，同时绝不额外增加 token 数量拦截门槛。
  - 前端设置页清晰显示当前计费状态为「未配置单价 · 自动仅统计 Token（可随时补充单价开启金额预算）」。

---

## 5. 模块三：聊天框原地重试 & 消息中心真清空

涉及文件：
- `server/app/api/v1/tasks.py`
- `server/app/services/live_exam_tasks.py`
- `web/src/api/client.ts`
- `web/src/interview/tasks/TaskCenterContext.tsx`
- `web/src/interview/tasks/TaskCenterDrawer.tsx`
- `web/src/interview/tasks/InlineExamTaskCard.tsx`
- `web/src/interview/chat/ChatWorkspace.tsx`

### 5.1 后端任务重试、单条删除与一键清空 API
1. **`POST /api/v1/tasks/{task_id}/retry`**（行为升级）：
   - 读取旧 `BackgroundTask` 配置；
   - 在删除前，调用诊断归档器确保该失败/取消任务的 4 层快照已落盘至 `system_diagnostics`，并追加用户动作 `retried`；
   - **物理删除旧 `BackgroundTask` 行**，并创建返回新 `BackgroundTask`（保留原 `origin_session_id` 与配置），返回体新增 `replaced_task_id: task_id` 供前端原地替换。
2. **`DELETE /api/v1/tasks/{task_id}`**（新增）：
   - 支持两类 `task_id`：
     - 原生 `BackgroundTask`：若处于 `queued` / `running` 运行态则返回 `409 Conflict`（需先取消）；对 `failed` / `cancelled` / `completed` 非运行态，先确保归档诊断并标记 `deleted`，随后**物理删除**数据库行；
     - 聚合任务 ID（`scoring:<id>`、`project_analysis:<id>`、`podcast:<id>`）：归档诊断快照并标记 `deleted`，将该 ID 写入工作区持久化隐藏集合（存 `AppSetting` 键 `ws:{workspace_id}:task_errors_dismissed`，结构 `{cleared_before: iso|null, dismissed_ids: [...]}`），不删除原业务表记录。
3. **`POST /api/v1/tasks/errors/clear`**（新增）：
   - 归档当前工作区全部未归档的失败任务快照至 `system_diagnostics` 并标记 `cleared`；
   - **物理删除**当前工作区所有 `status == "failed"` 的 `BackgroundTask` 行；
   - 将当前 UTC 时间写入 `ws:{workspace_id}:task_errors_dismissed.cleared_before`，使历史失败的 `ScoringRun` / `ProjectAnalysis` / `PodcastEpisode` 在 `list_unified_workspace_tasks` 中不再作为报错返回；后续新产生的失败（时间晚于 `cleared_before`）正常显示。
   - 同步接收可选的 `client_errors` 摘要（如前端刚捕获且需归档的纯前端网络错误），确保清空前不会遗漏任何报错。
4. **`list_unified_workspace_tasks` 过滤规则**：
   - 加载 `ws:{workspace_id}:task_errors_dismissed`，过滤掉 `id in dismissed_ids` 或（对聚合失败记录）`timestamp <= cleared_before` 的项。

### 5.2 前端交互闭环修复
- **聊天框原地替换 & 手动关闭**：
  - `TaskCenterContext.retryTaskById(taskId)`：拿到新任务后，立即从 `tasks` 列表中移除旧 `taskId` 并插入新任务；`chatTaskBindings` 中删除旧 `taskId` 键并绑定新 `spawned.id`；`recordedTaskErrorsRef` 清理旧记录。因后端已物理删除旧行，刷新页面后旧错误卡片绝不会复活。
  - `InlineExamTaskCard`：对 `isFailed || isCancelled` 状态卡片在头部右侧增加关闭按钮（`×`），点击调用 `dismissTaskById(task.id)`（即 `DELETE /api/v1/tasks/{task.id}`），立刻从聊天框与消息中心移除。
- **消息中心真正清空**：
  - `TaskCenterContext.clearErrors()` 改为异步方法：先乐观清空前端 `errors` 并写空 `localStorage`，同时调用 `POST /api/v1/tasks/errors/clear` 并刷新 `tasks`，使后端失败任务同步消失、顶部红点与「报错」Tab 计数立刻归零、刷新不反弹。
  - `TaskCenterDrawer.tsx` 修复 3 处 UI bug：
    1. 「清空」按钮显示条件由 `errors.length > 0` 改为 `errors.length > 0 || unlinkedFailedTasks.length > 0`；
    2. 每条失败任务卡片（及前端错误卡片）提供单条删除按钮（`×`）；
    3. 修复「全部」Tab 当 `errors.length === 0 && failedTasks.length > 0` 时渲染空白 `<div className="cp-tc-cards">` 容器的逻辑错误（空态判断改为 `errors.length === 0 && (drawerTab !== "errors" || unlinkedFailedTasks.length === 0)`）。

---

## 6. 模块四：4 层完整复现诊断底座 + 开发者独立 Telemetry 控制台

涉及文件：
- 新增模型与迁移：`server/app/models/system_diagnostic.py`（及 Alembic 迁移 / `init_db` 注册）
- 新增诊断服务：`server/app/services/diagnostics.py`
- 扩展观测 API：`server/app/api/v1/ops.py`（统一挂在 `/api/v1/ops/*`，全线 `Depends(require_local_owner)`）
- 接入采集点：`live_exam_tasks.py`、`interview_exam.py`、`private_model_billing.py`、`llm.py`、FastAPI 全局异常/错误处理器（`server/app/main.py` / `error_catalog.py`）
- 新增开发者独立控制台前端：`web/src/interview/dev/DevTelemetryPage.tsx`（+ 样式）
- 路由与入口：`web/src/interview/InterviewWorkspace.tsx`、`web/src/interview/InterviewShell.tsx`

### 6.1 独立只增不删诊断表 `system_diagnostics`
与用户业务表完全解耦（不设 `ON DELETE CASCADE` 外键到 `background_tasks`，用户删任务/清报错绝不删除此表记录）。

核心字段：
- `id`: BigInteger / Integer 主键
- `created_at`: DateTime(timezone=True), indexed
- `category`: String(32), indexed — `exam_generation` | `exam_scoring` | `project_analysis` | `podcast` | `api_error` | `billing_overrun`
- `outcome`: String(32), indexed — `ai_first_pass` | `ai_repaired_pass` | `bank_fallback_pass` | `failed` | `overrun`
- `severity`: String(16) — `info` | `warning` | `error`
- `correlation_id`: String(64), indexed
- `workspace_id`: Integer, nullable, indexed（仅用于开发者定位，不对外暴露）
- `source_task_id`: String(64), nullable, indexed（关联原任务 ID，用于回填用户处置动作）
- `error_code`: String(64), nullable, indexed
- `provider`: String(64), nullable
- `model`: String(120), nullable, indexed
- `base_url_host`: String(160), nullable（仅存 host，脱敏路径参数与凭证）
- `prompt_bundle_version`: String(80), nullable, indexed
- `prompt_sha256`: String(64), nullable
- `duration_ms`: Integer, nullable
- `ttft_ms`: Integer, nullable
- `user_action`: String(32), nullable — `null` | `retried` | `fallback_bank` | `deleted` | `cleared`
- `user_action_at`: DateTime(timezone=True), nullable
- `summary`: JSONB — 轻量聚合索引字段（用于高速漏斗与排行查询）：
  - `target_count`, `ai_first_round_count`, `ai_total_count`, `bank_filled_count`, `bank_fill_levels`, `retry_rounds`, `failing_fields: list[str]`, `repairs_applied: list[str]`, `finish_reasons: list[str]`, `reserved_nano_cny`, `actual_nano_cny`, `overrun_ratio`, `http_status`, `request_path`, `http_method`
- `repro_payload`: JSONB — **4 层完整可复现快照**（写入前强制过统一密钥脱敏器 `redact_sensitive_payload()`，绝不存 API Key / Bearer Token / Cookie）：
  1. `input`: 完整 `config_json` / 请求入参、生效模型摘要（`provider`, `model`, `base_url_host`, `dialect`, `max_tokens`, `thinking`, `response_format`）、`prompt_bundle_version`、`prompt_sha256`、实际发送的脱敏 `messages` 快照；
  2. `llm_rounds`: 逐轮逐批交互数组，每条含 `round`, `batch`, `http_status`, `upstream_request_id`, `finish_reason`, `ttft_ms`, `total_ms`, `usage`, `reserved_nano_cny`, `actual_nano_cny`, `raw_content`（上限 64KB）, `raw_reasoning`（上限 64KB）, `error`；
  3. `validation`: 逐题记录数组，每条含 `raw_item`, `repairs_applied`, `passed`, `error_fields`, `error_detail`, `bank_fallback_used`, `bank_fill_level`；
  4. `thinking_log` / `stages`: 完整阶段耗时与日志快照。

**滚动保留策略**：
- 每次写入时按低频抽样（或每次定时/请求间隔 >= 10 分钟）执行轻量清理：删除 `created_at < now - 30 days` 或超出最近 `5000` 条之外的最旧记录，保证磁盘与查询性能可控。

**普通 API 报错补齐**：
- 在全局 HTTP 异常处理 / `StructuredHttpError` 响应出口，对 `status >= 400` 且排除常规探活与未登录探测（如 `/health`、`/auth/me`、普通 401/404 静态探测）的业务/LLM/计费/5xx 请求，非阻塞写入一条 `category="api_error"` 诊断记录（含 `request_path`, `method`, `http_status`, `error_code`, `correlation_id`, 脱敏请求摘要与响应错误体），彻底消除原本只存浏览器 `localStorage` 的盲区。

### 6.2 后端统一开发者 Telemetry API（全线 `require_local_owner`，同时挂载 `main.py` 与 `public_main.py`）
全部挂在既有 `/api/v1/ops` 路由下，与既有 `/ops/metrics/summary`、`/ops/metrics/recent`、`/ops/health`、`/ops/http-errors`、`/ops/alerts` 保持统一鉴权（非 Owner 一律返回 `403 Forbidden`）：

1. **`GET /api/v1/ops/diagnostics/analytics?days=14&model=&category=`**（聚合优化分析 + 零 LLM 确定性自动洞察）：
   - `exam_funnel`: `{total, ai_first_pass, ai_repaired_pass, bank_fallback_pass, failed, first_pass_rate, full_ai_rate, bank_fallback_rate, failure_rate, bank_fill_levels: {L1, L2, L3}}`
   - `top_error_codes`: `[{code, count, user_retried, user_cleared}]`
   - `top_failing_fields`: `[{field, count}]`（Schema/Rubric 失分字段排行）
   - `top_repairs_applied`: `[{repair, count}]`（规范化自动修复命中排行）
   - `by_model`: `[{model, runs, first_pass_rate, bank_fallback_rate, failure_rate, truncation_rate, avg_ms, ttft_p95_ms, overrun_count, max_overrun_ratio}]`
   - `by_prompt_version`: `[{version, runs, first_pass_rate, bank_fallback_rate, failure_rate}]`
   - `billing_overruns`: `{count, max_ratio, avg_ratio, recent_models: [...]}`
   - `auto_insights`: 确定性规则引擎计算的洞察卡列表（**零云端 LLM 开销**，自动识别最高占比失分字段、思考模型超预留偏差、Prompt 版本前后通过率跃升与涉及的源码路径提示）。
2. **`GET /api/v1/ops/diagnostics?days=14&category=&outcome=&error_code=&model=&limit=50&offset=0`**（诊断列表检索）：
   - 返回轻量列表项（不含 64KB `repro_payload` 正文，保证列表加载毫秒级）。
3. **`GET /api/v1/ops/diagnostics/{diag_id}`**（单条完整 4 层复现详情）：
   - 返回完整记录、`repro_payload`、同类错误近 14 天频次统计与关联源码提示。
4. **`GET /api/v1/ops/diagnostics/export?format=markdown|json&days=14&include=metrics,funnel,repro,overruns&template=root_cause_fix|version_diff|weekly_priorities&model=&category=`**（批量 Agent 分析包导出）：
   - **专为开发者主力电脑上的外部 Coding Agent（Antigravity / Codex / Claude Code）设计**，云服务器零 LLM 推理成本；
   - 支持按切片自由裁剪导出内容与附加 Agent 排查指令前缀；同时兼容直接粘贴（Markdown）、下载文件（JSON）及开发机终端 `curl` 拉取至本地仓库 `.agent-runs/` 目录。
5. **`GET /api/v1/ops/diagnostics/{diag_id}/export?format=markdown|json|pytest&layers=1,2,3&include_similar=true&include_prompt=true`**（单条报错复现包与回归测试脚手架导出）：
   - 按勾选的 Layer 切片组装 Agent-Ready Markdown（含关联源码定位提示、同类频次统计与脱敏 4 层快照）、结构化 JSON 或可直接放入 `server/tests/` 的 pytest 回归用例草稿。

### 6.3 独立开发者 Telemetry 前端控制台（`/dev/telemetry`，兼容 `/ops`）
> **Figma 真源**：[Page `07 · Developer Telemetry Console`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=118-2)（绑定 `Theme` Dark/Light 变量、`Scale` 变量与 `Noto Sans SC` / `JetBrains Mono` 文字样式）。

- **路由与双重权限隔离**：
  - 在 `web/src/interview/InterviewWorkspace.tsx` 独立挂载顶层路由（不嵌套在普通用户 `InterviewShell` 主导航区，独立顶栏带 `OWNER ONLY · /dev/telemetry` 标识与「返回工作台」按钮）：
    - `<Route path="/dev/telemetry" element={<OwnerOnlyRoute><DevTelemetryPage /></OwnerOnlyRoute>} />`
    - `<Route path="/ops" element={<Navigate to="/dev/telemetry" replace />} />`
  - `OwnerOnlyRoute` 读取 `useAuth().isOwner`（及后端 `/ops/health` 403 兜底）：普通用户直输 `/dev/telemetry` 或 `/ops` 立即重定向至 `/chat`，绝不展示任何控制台 DOM；普通用户侧边栏、命令面板与设置页中完全不渲染任何入口。
  - 仅当 `isOwner === true` 时，在 `InterviewShell` 左侧栏底部（账号区上方）显示一个极简「开发者监控」入口（指向 `/dev/telemetry`）。
- **页面布局（左主工作区 + 右侧常驻 420px「AI 洞察 · 外部 Agent 导出工作台」，支持 3 个顶栏视图切换）**：
  - **视图 1：总览与性能指标**（对应 Figma [`07.1`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=118-21)）
    - 系统健康状态条（PostgreSQL / LLM 网关与计费模式 / Worker 心跳 / 超预留告警数 / 独立诊断库容量）；
    - 6 张核心 KPI 卡片（TTFT P95/P50、端到端延迟 P95/P99/Avg、LLM 调用成功率与活跃 DAU、AI 出卷一次通过率、无感题库兜底率、Token 与估算费用）；
    - 中部双卡：AI 出卷质量漏斗 + 14 天调用量趋势柱图 / Top 失分字段与规范化修复命中排行（点击直达复现样本）；
    - 底部：按模型 & `prompt_bundle_version` 横评矩阵表（TTFT P95、一次通过率、兜底率、截断率、预留偏差）；
    - 右侧 **AI 洞察 · 外部 Agent 导出中心**：纯确定性自动洞察卡（零云端 LLM 消耗）+ 数据切片勾选 + 分析指令模板选择 + 一键「复制 Agent 分析包 (MD)」/「下载 JSON」+ 开发机 `curl` 直拉命令框。
  - **视图 2：报错复现与诊断**（对应 Figma [`07.2`](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=118-22)）
    - 三栏工作台：左 310px 报错与诊断流水（标明 `用户已清空 · 仅后台留存` / `用户点重新生成` 等状态，证明与用户侧删除彻底解耦）| 中 710px **4 层完整复现剖析台**（元数据条 + 复制完整复现包 JSON / 导出 pytest 回归用例 / 下载复现 JSON + 4 层子 Tab + 轮次轨迹条 + 逐题规范化修复标签与带错误路径高亮的原始 JSON 证据 + Layer 1/2 脱敏快照折叠条）| 右 420px **Agent 复现包构建器**（自动规则归因与关联源码提示 + Layer 切片与 Token 体积预览 + 实时 Markdown Prompt 预览 + 一键复制给本机 Agent / 下载 JSON / 复制 `curl` 拉取命令）。
  - **视图 3：系统健康与服务**：承接 `/ops/health`、`/ops/http-errors`、`/ops/alerts`、`/ops/metrics/recent` 原始调用流水表与业务地域/事件明细。

---

## 7. 安全、边界与测试验收策略

### 7.1 关键边界与安全底线
- **密钥零泄露**：`repro_payload` 落库前强制清洗任何匹配 `sk-*`、`Bearer ...`、`api_key`、`authorization`、`cookie` 的字段/模式；`base_url` 仅落库 `host`；绝不记录密码或会话 Token。
- **诊断写入零阻断主流程**：诊断落库全部包裹防御性异常捕获与独立短事务，即使诊断表写入异常也绝不影响正常出卷、聊天或结算主流程（仅记 `FailureCode`）。
- **无感兜底不影响能力评估严谨性**：`mode="test"` 下自动补齐的题库题目严格执行 `exposed_families` 排重与 `question_snapshot()` 冻结，保证能力画像独立作答口径不变。
- **工作区隔离**：实施时从最新 `origin/dev`（`e42adbb`）创建独立 git worktree 与特性分支，不修改 `d:\agent-interview` 当前工作树中的已有本地改动。

### 7.2 自动化测试与端到端验收清单
1. **后端隔离测试（`python run_isolated_tests.py`）**：
   - **出卷 Schema 与规范化**：验证带多余字段（`explanation`/`id`）、别名字段（`type`、`"A"`）、缺失单选题 `rubric_points`/`reference_answer`、1-based 填空槽位的模型输出可被无损规范化通过；验证非法选项/越界索引/缺失开放题评分点仍严格拒绝；验证生成 Prompt 明确包含 `format` 与所有字段契约及对应题型示例。
   - **三级无感题库补齐**：模拟模型多次失败/缺题，验证依次按 L1 → L2 → L3 补齐成功且 `test` 模式排除已曝光题族；验证 `LLM_AUTH_INVALID` / `DAILY_BUDGET_EXHAUSTED` 不触发题库兜底；验证用户侧 `thinking_log` / 响应不含题库兜底泄露文案，但 `system_diagnostics` 准确记录了 `bank_filled_count` 与 `bank_fill_levels`。
   - **计费去阻断**：验证 `actual > reserved` 不再触发 `RESERVATION_EXCEEDED`、后续调用可正常准入，同时 `system_diagnostics` 写入 `billing_overrun`；验证日预算超限时仍正确返回 `DAILY_BUDGET_EXHAUSTED`；验证未知模型（如自定义中转 `deepseek-v4-flash`）自动回退 `token_only` 正常完成调用并统计 token。
   - **重试与消息中心真清空**：验证 `POST /tasks/{id}/retry` 物理删除旧失败行并归档 `user_action="retried"`；验证 `POST /tasks/errors/clear` 物理删除失败 `BackgroundTask`、隐藏历史聚合失败任务，且刷新 `GET /tasks` 后报错列表归零、后续新失败仍正常可见；验证 `system_diagnostics` 数据毫发无损。
   - **开发者 Telemetry 权限硬隔离**：验证普通注册用户访问 `/api/v1/ops/diagnostics*`、`/api/v1/ops/metrics/summary` 全部返回 `403`；验证 Owner 用户可正常读取漏斗、排行、单条 4 层复现详情与 Markdown/JSON 导出报告。
2. **前端测试与构建（`npm.cmd test` / `typecheck` / `build`）**：
   - `InlineExamTaskCard` / `TaskCenterContext` / `TaskCenterDrawer` 单测：重试原地替换旧卡片、关闭按钮删除、清空报错按钮在 `unlinkedFailedTasks` 存在时可见且清空后列表与红点归零。
   - `DevTelemetryPage` & `OwnerOnlyRoute` 单测：非 Owner 访问 `/dev/telemetry` 重定向回 `/chat` 且侧边栏无入口；Owner 可切换 3 个 Tab 查看 TTFT/P95、出卷漏斗、失败字段排行与复制复现包。
3. **本地隔离实例端到端验收**：
   - 启动隔离测试库与前后端，使用 Owner 与普通注册账号分别实测上述完整路径，留存验收证据到 `.agent-runs/<run>/`。
