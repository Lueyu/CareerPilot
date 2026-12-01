# CareerPilot 模型一键配置与全栈统一报错系统设计文档

- **日期**: 2026-12-01
- **基线**: `origin/dev` (`7b57f38`)
- **分支**: `feat/model-setup-and-error-system`
- **关联 ADR**: [ADR 0008 (E2 私有模型预留结算账本)](../../adr/0008-private-model-reserve-settle-ledger.md)、F7 安全错误边界、H2 出站安全策略、G5 加密凭证存储

---

## 1. 问题陈述与目标

### 1.1 现状根因
1. **模型连接门槛过高且与计费门禁冲突**
   - V4 设置页 `InterviewSettings.tsx` 要求手填 4 个原始字段（服务商、接口地址、模型名称、API 密钥），无官方服务商预设，且“保存模型”与“测试连通性”割裂。
   - `private_model_billing.py` 强制要求 `.env` 中 `PRIVATE_LLM_PRICES` 精确匹配 `(provider, base_url, model)`，默认空列表导致新用户在界面填完模型和 Key 后连“测试连通性”都会触发 `MODEL_PRICE_REQUIRED` (HTTP 503)。
2. **报错信息在全链路层层失真**
   - `private_model_billing.py` 的 10 种错误码共用同一句模糊文案：“私有模型计费未完成，请检查预算、价格或账本状态；已有费用记录保留。”
   - `model_outbound.py` 的 5 类出站拒绝共用同一句通用提示。
   - `settings.py` 的 `test_llm` 丢弃了 `adapter.complete` 的真实错误，统一返回“调用失败(网络/凭证/模型名), 未返回内容”。
   - `llm.py` 未安全解析上游 OpenAI 兼容错误体的 `error.code / error.type / error.message`，无法区分密钥无效、余额不足、模型不存在与参数错误。
   - 前端 `web/src/api/client.ts` 的 `ApiError` 仅保存 `(status, message)`，彻底丢弃后端响应中的 `code` 与 `request_id`，界面只能渲染单行纯文本。

### 1.2 已确认的产品与架构决策（D1–D6）
- **D1（计费协调）**：内置主流官方模型参考价目表 + UI 支持调整日预算/单价；自定义或未收录模型允许用户显式勾选“仅统计 token，不设金额上限”（`token_only`）放行，同时保留未配置且未勾选时的 fail-closed 拦截。
- **D2（选商贴 Key 体验）**：不做 Key 前缀猜测；用户先点选 7 张服务商卡片之一（DeepSeek / OpenAI / Anthropic / 通义千问 / 智谱 GLM / Gemini / 自定义兼容），再只需粘贴 API Key 点连接，高级参数默认折叠（选“自定义兼容”时自动展开必填项）。
- **D3（连接按钮与模型切换）**：主按钮合一为“测试并连接”（验证连通性通过后在同一请求内原子保存并回显延迟与生效模型），旁置次要“仅保存”；预设自带推荐模型，高级设置提供候选模型下拉与自定义输入。
- **D4（报错系统覆盖范围）**：全栈统一错误架构，后端建立统一错误目录与结构化契约，覆盖计费 10 类、上游 LLM 错误、出站策略细分、密钥存储、限流、422 字段校验、恢复隔离、500 兜底及聊天 SSE 流式错误；前端升级 `ApiError` 并落地统一组件至 V4 设置/聊天/考试/资料库，其余旧页自动获得精确 `message`。
- **D5（前端呈现与安全边界）**：极简主提示（一句精准人话原因 + 快捷修复/重试按钮 + “查看详情”入口）+ 弹窗详情（完整错误码、分类、修复建议、HTTP 状态、`request_id`、安全上下文、一键复制诊断信息）。严守 F7 脱敏边界：永不泄露密钥、堆栈、SQL 凭证或反射输入；公开模式自动隐藏本地部署配置细节。
- **D6（上游错误解析）**：语义细分 + 脱敏上游摘要（剥离密钥/Bearer/HTML 并限长 240 字符），映射为稳定的标准错误码，并在详情弹窗展示脱敏后的上游错误码、摘要与上游 `request_id`。

---

## 2. 后端统一错误系统设计

### 2.1 结构化错误契约（向后兼容）
`server/app/api/errors.py` 保持顶层 `detail`、`code`、`message`、`request_id` 字段语义不变（保证全部既有 F7 / 业务测试与旧客户端兼容），同时增加标准 `error` 对象：

```json
{
  "detail": { "code": "MODEL_PRICE_REQUIRED", "message": "模型 deepseek-v4.1-flash 尚未配置单价，无法启动计费调用。" },
  "code": "MODEL_PRICE_REQUIRED",
  "message": "模型 deepseek-v4.1-flash 尚未配置单价，无法启动计费调用。",
  "request_id": "0123456789abcdef0123456789abcdef",
  "error": {
    "code": "MODEL_PRICE_REQUIRED",
    "category": "billing",
    "title": "缺少模型单价配置",
    "message": "模型 deepseek-v4.1-flash 尚未配置单价，无法启动计费调用。",
    "hint": "请在模型高级设置中填写输入/输出单价，或勾选“仅统计 token，不设金额上限”后再试。",
    "action": { "type": "open_billing_config", "label": "配置单价 / 开启仅统计 Token" },
    "retryable": false,
    "retry_after": null,
    "details": {
      "phase": "admission",
      "provider": "deepseek",
      "model": "deepseek-v4.1-flash",
      "base_url": "https://api.deepseek.com"
    },
    "request_id": "0123456789abcdef0123456789abcdef"
  }
}
```

### 2.2 错误目录（`server/app/api/error_catalog.py`）
集中维护 `ErrorSpec`（`code`、`category`、`default_status`、`retryable`、`title`、`message`、`hint`、`action` 中英文模板），提供：
- `build_error_object(code, *, lang, context=None, public=False, retry_after=None, request_id=None, message_override=None)`
- `sanitize_upstream_text(raw: str | None, max_len: int = 240) -> str | None`：移除 `Bearer ...`、`sk-...`、`AIza...`、`<tag>`、控制字符并限长。
- `classify_llm_error(error_info: Mapping[str, Any] | None) -> tuple[str, dict[str, Any]]`：将 `LLMCallResult.error` 映射为标准错误码与白名单上下文。
- `StructuredHttpError(HTTPException)`：携带 `code`、`context`、`retry_after`、`headers` 的统一异常基类（现有 `BudgetPolicyError`、`OutboundPolicyError`、`SecretStorageError`、`RecoveryBlocked` 均兼容接入）。

### 2.3 全量注册错误码分类
1. **计费与预算 (`category: "billing"`)**
   - `MODEL_PRICE_REQUIRED` (503)：精确指出缺失单价的模型名，推荐动作 `open_billing_config`
   - `DAILY_BUDGET_EXHAUSTED` (429)：明确提示已达今日预算上限，附 `retry_after` 与次日 UTC+8 00:00 重置说明，推荐动作 `open_billing_config`
   - `DAILY_BUDGET_REQUIRED` (503)：日预算配置无效或 ≤ 0，推荐动作 `open_billing_config`
   - `RESERVATION_EXCEEDED` (429)：当日存在实际费用超预留的熔断记录，需次日自动恢复或核对账本
   - `OUTPUT_LIMIT_REQUIRED` (503)：输出 token 上限非法
   - `BILLING_UNAVAILABLE` (503, `retryable=True`)：计费账本数据库暂不可用（区分 `admission` / `settlement` 阶段）
   - `BILLING_CALL_MISSING` (503)：结算时未找到预留记录
   - `BILLING_SCOPE_REQUIRED` (503)：缺少有效工作空间归属
   - `BILLING_CONFIGURATION` (503)：价格或消息参数格式无效
   - `RECOVERY_QUARANTINED` (503)：系统处于恢复隔离态，需离线核验
2. **上游模型调用 (`category: "llm"`)**
   - `LLM_NOT_CONFIGURED` (422)：未完成模型配置或缺少 API 密钥，推荐动作 `open_model_settings`
   - `LLM_ENDPOINT_KEY_REQUIRED` (422)：切换服务商或接口地址时需重新输入新端点 API 密钥
   - `LLM_AUTH_INVALID` (401/403)：API 密钥无效、已过期或无权限
   - `LLM_INSUFFICIENT_BALANCE` (402 / 上游 `insufficient_quota` / `insufficient_balance` / `credit balance`)：服务商账号余额不足或配额耗尽
   - `LLM_MODEL_NOT_FOUND` (404 / 上游 `model_not_found` / `model does not exist`)：模型名称不存在或当前密钥无访问权限
   - `LLM_RATE_LIMITED` (429, `retryable=True`)：触发模型服务商限流，附 `retry_after`
   - `LLM_CONTEXT_TOO_LONG` (400 + 上下文超限标记)：输入内容超过模型上下文窗口
   - `LLM_BAD_REQUEST` (400)：模型服务商拒绝了请求参数
   - `LLM_TIMEOUT` (504, `retryable=True`)：模型响应超时
   - `LLM_NETWORK_ERROR` (502, `retryable=True`)：无法连接模型接口（DNS/TLS/网络不通）
   - `LLM_UPSTREAM_ERROR` (502/503, `retryable=True`)：模型服务商服务端错误 (5xx)
   - `LLM_INVALID_RESPONSE` (502, `retryable=True`)：模型返回了无法解析或空响应
3. **出站安全策略 (`category: "outbound"`)**
   - `OUTBOUND_INVALID_URL` (422)：接口地址格式无效（含非法字符/查询串/非 http(s) 协议）
   - `OUTBOUND_HTTP_NOT_ALLOWED` (422)：非白名单地址禁止使用明文 HTTP，请改用 HTTPS 或在部署配置加入 `MODEL_LOCAL_ORIGINS`
   - `OUTBOUND_PRIVATE_IP_BLOCKED` (422)：目标地址解析到内网或保留 IP，需在部署配置 `MODEL_LOCAL_ORIGINS` 显式放行
   - `OUTBOUND_DNS_FAILED` (422)：接口域名无法解析，请检查域名拼写或本机 DNS/网络
   - `OUTBOUND_DNS_TIMEOUT` (422, `retryable=True`)：域名解析超时
   - （保留原 HTTP 422；`OutboundPolicyError` 保留 `safe_for_user = True` 且支持子码 `reason_code`）
4. **安全、限流、校验与通用错误**
   - `SECRET_STORAGE_UNAVAILABLE` (503)：凭证加密存储不可用（本地模式提示检查 `CAREERPILOT_SECRETS_KEY` 与离线迁移）
   - `API_RATE_LIMITED` (429, `retryable=True`)：触发本地请求限流，附 `retry_after` 与 `quota_category`
   - `API_QUOTA_UNAVAILABLE` (503, `retryable=True`)：限流计数服务暂不可用
   - `VALIDATION_ERROR` (422)：自动将字段级 Pydantic 错误汇总为清晰中文/英文句，并在 `details.fields` 保留脱敏字段路径与错误类型
   - `UNAUTHORIZED` / `FORBIDDEN` / `NOT_FOUND` / `CONFLICT` / `PAYLOAD_TOO_LARGE` / `INTERNAL_ERROR`

### 2.4 公开模式 vs 本地模式安全脱敏
- `main.py` 调用 `install_error_handlers(app)`（`public=False`）；`public_main.py` 调用 `install_error_handlers(app, public=True)`。
- 公开模式自动过滤 `details` 中的 `base_url`、`env_var`、`local_hint` 等部署细节，并将面向运维的修复建议切换为“请稍后重试或联系站点管理员（附请求 ID）”。
- `ErrorBoundary` 对未捕获 500 异常继续保持 F7 零堆栈/零异常消息/零反射契约。

### 2.5 上游错误解析与流式聊天错误
- `server/app/services/llm.py`：在非流式及流式 `HTTPStatusError` 路径中读取有限字节（≤ 4096 字节）错误体，解析 OpenAI 兼容 `{"error": {"code", "type", "message"}}` 或平铺 `{"code", "message"}`，写入脱敏后的 `upstream_code`、`upstream_type`、`upstream_message` 到 `error_info`，通过 `classify_llm_error` 生成标准错误码。
- `server/app/services/study_chat.py`：当 `BudgetPolicyError`、`OutboundPolicyError` 或 `LLMCallResult(ok=False)` 导致回复失败时，将精准摘要写入 `StudyMessage.error`（向后兼容），并将完整结构化对象写入 `coach["error_detail"]`；SSE 帧 `MessageStreamEvent` 同步透出 `error_detail`。

---

## 3. 后端模型预设与计费策略设计

### 3.1 服务商预设目录（`server/app/services/llm_presets.py`）
提供 7 个服务商预设，作为前后端唯一真相源：
1. `deepseek`（DeepSeek）：`https://api.deepseek.com`（计费匹配兼容 `/v1`），默认 `deepseek-chat`，候选 `deepseek-chat`、`deepseek-reasoner`
2. `openai`（OpenAI）：`https://api.openai.com/v1`，默认 `gpt-4.1-mini`，候选 `gpt-4.1-mini`、`gpt-4.1`、`gpt-4o-mini`、`gpt-4o`、`gpt-5-mini`、`gpt-5`
3. `anthropic`（Anthropic / Claude）：`https://api.anthropic.com/v1`（官方 OpenAI 兼容 `/chat/completions` + Bearer 鉴权），默认 `claude-sonnet-4-6`，候选 `claude-sonnet-4-6`、`claude-sonnet-4-5`、`claude-haiku-4-5`、`claude-opus-4-6`
4. `qwen`（通义千问 / DashScope）：`https://dashscope.aliyuncs.com/compatible-mode/v1`，默认 `qwen-plus`，候选 `qwen-plus`、`qwen-turbo`、`qwen-max`、`qwq-plus`
5. `zhipu`（智谱 GLM）：`https://open.bigmodel.cn/api/paas/v4`，默认 `glm-4.5-air`，候选 `glm-4.5-air`、`glm-4.5`、`glm-4-plus`、`glm-4-flash`
6. `gemini`（Google Gemini）：`https://generativelanguage.googleapis.com/v1beta/openai`，默认 `gemini-2.5-flash`，候选 `gemini-2.5-flash`、`gemini-2.5-pro`、`gemini-2.5-flash-lite`
7. `custom`（自定义 OpenAI 兼容）：`base_url=""`、`default_model=""`，供中转站与本地推理服务使用。

每个预设模型携带十进制字符串格式的参考单价（`input_cny_per_million`、`output_cny_per_million`），并在元数据中显式标注为参考单价（可由用户覆盖）。

### 3.2 计费配置持久化与优先级
- 存储于 `AppSetting(key="llm_billing")`（明文非密钥 JSON，不走 Fernet 密钥信封）：
  ```json
  {
    "daily_budget_cny": "10",
    "models": [
      {
        "provider": "custom",
        "base_url": "https://relay.example.com/v1",
        "model": "my-model",
        "billing_mode": "token_only"
      },
      {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-v4.1-flash",
        "billing_mode": "metered",
        "input_cny_per_million": "1",
        "output_cny_per_million": "4"
      }
    ]
  }
  ```
- **价格/模式解析优先级**（`private_model_billing.resolve_model_billing`）：
  1. 请求草稿覆写（仅限已鉴权 `require_local_owner` 的 `/settings/llm/test` 试连场景）
  2. UI 显式配置（`AppSetting("llm_billing")` 精确匹配 `(provider, normalized_base_url, model)`）
  3. 运维 `.env` 配置（`PRIVATE_LLM_PRICES` 精确匹配）
  4. 内置官方预设参考价（`llm_presets.py` 精确匹配官方 `(provider, normalized_base_url, model)`）
  5. Fail-Closed：抛出 `BudgetPolicyError("MODEL_PRICE_REQUIRED", status=503, context={"provider", "base_url", "model"})`。
- **日预算解析优先级**：请求草稿 > `AppSetting("llm_billing").daily_budget_cny` > `Settings.private_llm_daily_budget_cny`。
- **数据库迁移**（`server/migrations/028_private_model_billing_mode.sql` + `PrivateModelCall.billing_mode`）：
  - `ALTER TABLE private_model_calls ADD COLUMN IF NOT EXISTS billing_mode varchar(16) NOT NULL DEFAULT 'metered';`
  - `token_only` 模式调用仍写入 `private_model_calls`（`billing_mode='token_only'`、`input/output_price=0`、`reserved/charged=0`），结算时记录真实 `prompt_tokens`/`completion_tokens` 但保持 `actual_nano_cny = NULL`、`agent_metrics.cost_basis = 'token_only'`，避免污染已计费总额或伪装为 `¥0`。

### 3.3 设置 API 契约（`server/app/api/v1/settings.py`）
- `GET /api/v1/settings/llm`：返回原有字段 + `presets` + `billing`（`daily_budget_cny`、`spent_today_cny`、`mode`: `"metered" | "token_only"`、`price_source`: `"ui" | "env" | "preset" | "missing"`、`input_cny_per_million`、`output_cny_per_million`）。
- `PUT /api/v1/settings/llm`：新增可选 `billing` 对象（校验十进制非负单价、日预算 > 0、`billing_mode` 枚举），与 `llm` 连接配置在同一事务中提交。
- `POST /api/v1/settings/llm/test`：
  - 新增可选 `save_on_success: bool = False` 与 `billing: LlmBillingInput | None = None`。
  - 校验顺序：端点-密钥绑定 (`_endpoint_key_error`) → 出站 URL 校验 (`validate_model_url`) → 真实连通性试连 (`adapter.complete(..., billing_override=...)`) → 若 `result.ok` 且 `save_on_success=True`，原子写入 `AppSetting("llm")` + `AppSetting("llm_billing")` 并刷新缓存，返回 `{"ok": true, "saved": true, "latency_ms": ..., "model": ..., "config": ...}`。
  - 若失败（含 `BudgetPolicyError`、`OutboundPolicyError`、配置缺失或 `result.ok == False`），统一返回带结构化 `error` 对象的响应（业务校验/计费/出站异常或上游失败均带有完整 `code / message / hint / action / details / request_id`）。
- `DELETE /api/v1/settings/llm`：同时清除 `AppSetting("llm")` 与 `AppSetting("llm_billing")`，回退至 `.env` 默认值。

---

## 4. 前端设计与接入范围

### 4.1 统一错误客户端与组件
- `web/src/api/client.ts`：
  - 定义 `StructuredError`、`ErrorAction` 类型与 `normalizeError(input)` 统一归一化函数（兼容 `ApiError`、`SeedApiError`、`test_llm` 失败回执、SSE `error_detail` 及浏览器断网 `TypeError`）。
  - 升级 `ApiError`，解析后端 `error` 字段并保留向后兼容的 `status` 和 `message`。
- `web/src/seed/api.ts`：在 `SeedApiError` 中保留后端 `error` 结构体并透传至 `ApiError`。
- `web/src/interview/kit/ErrorNotice.tsx`（及配套样式 `kit.css`）：
  - `<ErrorNotice error={...} onRetry={...} onAction={...} compact={...} />`：主界面极简呈现——状态图标 + 一句精准人话 `message` + 可选主修复按钮（按 `action.type` 如 `open_billing_config` / `open_model_settings` / `retry` 触发）+ “查看详情” 按钮。
  - `<ErrorDetailModal>`（基于 `kit/MotionFeedback.tsx` 模态对话框模式）：展示 `title`、`code` 徽标、`category`、完整 `hint`、HTTP 状态码、`request_id`、安全上下文键值表，以及“复制诊断信息”按钮（复制结构化 JSON 摘要并反馈“已复制”）。

### 4.2 模型一键连接表单（`web/src/interview/InterviewSettings.tsx`）
- **7 张服务商卡片**：DeepSeek / OpenAI / Anthropic / 通义千问 / 智谱 GLM / Gemini / 自定义兼容；切换预设自动更新 `provider`、`base_url`、推荐 `model` 与内置参考单价预览，并保留“未配置时默认高亮 DeepSeek，已配置时高亮当前匹配服务商”。
- **API 密钥单输入框**：带显隐切换按钮；贴入 Key 后直接点主按钮 **“测试并连接”**（触发 `save_on_success: true`）；次按钮 **“仅保存”**；已连接状态展示绿色状态栏（生效模型、延迟 ms、今日已用/日预算）与“重新测试 / 恢复默认”。
- **可折叠“高级设置”**：包含预设模型下拉 + 自定义模型名输入、接口地址与服务商标识、每日预算上限、当前模型输入/输出单价及来源徽标、“仅统计 token，不设金额上限”勾选框。
- **报错联动闭环**：若因未知自定义模型触发 `MODEL_PRICE_REQUIRED`，主提示精准说明缺少哪个模型的单价，点击内联按钮 **“配置单价 / 开启仅统计 Token”** 直接展开高级设置并滚动聚焦到计费区。

### 4.3 V4 核心页面报错接入
- `InterviewSettings.tsx`：模型加载/保存/测试/重置、账号保存/导出全部使用 `<ErrorNotice>`。
- `ChatWorkspace.tsx` + `useConversation.ts` + `StudyConversation` 链路：消费 `MessageStreamEvent.error_detail` 与 `ApiError`，渲染 `<ErrorNotice>`（支持重试、跳往 `/settings#llm`、打开详情弹窗）。
- `ExamWorkspace.tsx` / `ExamConfiguration.tsx` / `TimedExam.tsx` / `ExamReport.tsx`：升级状态保存结构化错误对象，渲染 `<ErrorNotice>`。
- `Library.tsx` / `library/ui.tsx`：列表加载与操作错误渲染 `<ErrorNotice>`。

---

## 5. 验证与验收计划

1. **后端隔离测试**（`server/run_isolated_tests.py`）：
   - 新增 `server/tests/test_error_catalog_and_contract.py`：覆盖全部错误码双语渲染、F7 脱敏、公开/本地模式差异、上游 401/402/404/429/400/5xx/超时/断网分类、出站 5 类子码、422 字段摘要与 SSE `error_detail`。
   - 新增 `server/tests/test_llm_presets_and_billing.py`：覆盖 7 预设目录（含 Anthropic）、四层计费优先级、`token_only` 账本与 `cost_basis`、`save_on_success` 原子测通保存、H2 切端点必须带新 Key。
   - 回归既有 `test_private_model_billing.py`、`test_http_errors.py`、`test_llm_endpoint_credentials.py`、`test_model_outbound_policy.py`、`test_study_chat*`。
2. **前端检查与测试**（`web/`）：
   - `npm.cmd run typecheck`
   - `npm.cmd test`（新增 `ApiError`、`ErrorNotice` / `ErrorDetailModal`、`InterviewSettings` 7 服务商卡片与 `MODEL_PRICE_REQUIRED` 联动单测）
   - `npm.cmd run build`
3. **隔离实例浏览器端到端验收**：
   - 使用独立测试库与回环端口启动本分支后端+前端，实际验证：
     - 选 DeepSeek / Anthropic 卡片 → 仅粘贴 API Key → 测试并连接（Mock 上游与真实报错场景）；
     - 触发 `MODEL_PRICE_REQUIRED` 与 `LLM_AUTH_INVALID` → 验证主界面极简提示 → 点击“配置单价 / 开启仅统计 Token”自动展开 → 点击“查看详情”弹窗查看 `code` / `request_id` / 安全上下文并复制诊断信息。
