"""Unified backend error catalog, upstream LLM classifier, and F7-safe redaction."""
from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

_HTML_TAG_RE = re.compile(r"<[^>]{1,160}>")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_WHITESPACE_RE = re.compile(r"\s+")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{6,}")
_SK_KEY_RE = re.compile(r"\bsk-(?:proj-|ant-|or-v1-)?[A-Za-z0-9_-]{8,}\b")
_AIZA_KEY_RE = re.compile(r"\bAIza[A-Za-z0-9_-]{8,}\b")
_ZHIPU_KEY_RE = re.compile(r"\b[0-9a-fA-F]{24,}\.[A-Za-z0-9_-]{8,}\b")
_KV_SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|token|secret|password|authorization)\s*[:=]\s*['\"]?[A-Za-z0-9._~+/=-]{6,}['\"]?"
)
_URL_USERINFO_RE = re.compile(r"://[^/\s@]+:[^/\s@]+@")

_PUBLIC_DETAIL_KEYS = frozenset({
    "phase",
    "provider",
    "model",
    "upstream_status",
    "upstream_code",
    "upstream_type",
    "upstream_request_id",
    "quota_category",
    "fields",
    "retry_after",
})
_LOCAL_DETAIL_KEYS = _PUBLIC_DETAIL_KEYS | frozenset({
    "base_url",
    "upstream_message",
    "billing_call_id",
    "env_var",
    "stream_error",
    "daily_budget_cny",
    "active_count",
    "max_concurrent",
    "completed_count",
    "target_count",
    "timeout_seconds",
})


@dataclass(frozen=True)
class LocalizedText:
    zh: str
    en: str

    def pick(self, english: bool) -> str:
        return self.en if english else self.zh


@dataclass(frozen=True)
class ErrorActionSpec:
    type: str
    label: LocalizedText

    def render(self, english: bool) -> dict[str, str]:
        return {"type": self.type, "label": self.label.pick(english)}


@dataclass(frozen=True)
class ErrorSpec:
    code: str
    category: str
    default_status: int
    retryable: bool
    title: LocalizedText
    message: LocalizedText
    hint: LocalizedText
    public_hint: LocalizedText | None = None
    action: ErrorActionSpec | None = None
    public_action: ErrorActionSpec | None = None


_ACTION_BILLING = ErrorActionSpec(
    type="open_billing_config",
    label=LocalizedText("配置单价 / 开启仅统计 Token", "Configure pricing or token-only mode"),
)
_ACTION_MODEL_SETTINGS = ErrorActionSpec(
    type="open_model_settings",
    label=LocalizedText("前往模型设置", "Open model settings"),
)
_ACTION_RETRY = ErrorActionSpec(
    type="retry",
    label=LocalizedText("重试", "Retry"),
)
_PUBLIC_CONTACT_HINT = LocalizedText(
    "请稍后重试；若持续出现，请附带下方请求 ID 联系管理员。",
    "Please try again later. If this persists, share the request ID below with support.",
)


def _L(zh: str, en: str) -> LocalizedText:
    return LocalizedText(zh=zh, en=en)


ERROR_CATALOG: dict[str, ErrorSpec] = {
    # ---------------- Billing & Budget (ADR 0008 / E2) ----------------
    "MODEL_PRICE_REQUIRED": ErrorSpec(
        code="MODEL_PRICE_REQUIRED",
        category="billing",
        default_status=503,
        retryable=False,
        title=_L("缺少模型单价配置", "Model pricing required"),
        message=_L(
            "模型{model_label}尚未配置单价，无法启动计费调用。",
            "Model{model_label_en} has no configured price and cannot run metered calls.",
        ),
        hint=_L(
            "请在模型高级设置中填写输入/输出单价（元/百万 token），或勾选“仅统计 token，不设金额上限”后再试。",
            "Set input/output prices (CNY per 1M tokens) in Advanced model settings, or enable token-only mode.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_BILLING,
    ),
    "DAILY_BUDGET_EXHAUSTED": ErrorSpec(
        code="DAILY_BUDGET_EXHAUSTED",
        category="billing",
        default_status=429,
        retryable=True,
        title=_L("今日模型预算已用尽", "Daily model budget exhausted"),
        message=_L(
            "当前部署今日模型费用已达到预算上限，已暂停新的模型调用。",
            "Today's model budget limit has been reached; new model calls are paused.",
        ),
        hint=_L(
            "可在模型高级设置中调高每日预算上限，或等待北京时间次日 00:00 自动重置。",
            "Increase the daily budget in Advanced model settings, or wait for the UTC+8 midnight reset.",
        ),
        public_hint=_L(
            "今日额度已达上限，请等待北京时间次日 00:00 自动重置后再试。",
            "Daily usage cap reached. Please try again after the UTC+8 midnight reset.",
        ),
        action=_ACTION_BILLING,
    ),
    "DAILY_BUDGET_REQUIRED": ErrorSpec(
        code="DAILY_BUDGET_REQUIRED",
        category="billing",
        default_status=503,
        retryable=False,
        title=_L("每日预算配置无效", "Invalid daily budget"),
        message=_L(
            "每日模型预算上限未配置或小于等于 0，计费准入已拒绝。",
            "Daily model budget is unset or not positive, so metered admission is blocked.",
        ),
        hint=_L(
            "请在模型高级设置中设置大于 0 的每日预算上限（元），或检查环境变量 PRIVATE_LLM_DAILY_BUDGET_CNY。",
            "Set a positive daily budget (CNY) in Advanced model settings, or check PRIVATE_LLM_DAILY_BUDGET_CNY.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_BILLING,
    ),
    "RESERVATION_EXCEEDED": ErrorSpec(
        code="RESERVATION_EXCEEDED",
        category="billing",
        default_status=429,
        retryable=False,
        title=_L("触发账本超预留保护熔断", "Billing overrun circuit breaker active"),
        message=_L(
            "今日存在实际费用高于预留额度的调用记录，系统已自动熔断后续模型调用。",
            "An earlier call exceeded its reserved cost today, so further model calls are paused for safety.",
        ),
        hint=_L(
            "已有费用记录已完整保留。请核对今日模型单价与账本记录；熔断将于北京时间次日 00:00 自动解除。",
            "Existing billing records are preserved. Review pricing and ledger records; the circuit breaker resets at UTC+8 midnight.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "OUTPUT_LIMIT_REQUIRED": ErrorSpec(
        code="OUTPUT_LIMIT_REQUIRED",
        category="billing",
        default_status=503,
        retryable=False,
        title=_L("输出上限配置非法", "Invalid output token limit"),
        message=_L(
            "当前请求的最大输出 token 上限超出允许范围（1–32000）。",
            "The requested max_tokens output limit is outside the allowed range (1–32000).",
        ),
        hint=_L(
            "请检查 PRIVATE_LLM_MAX_OUTPUT_TOKENS 或对话输出预算配置，确保在 1 到 32000 之间。",
            "Verify PRIVATE_LLM_MAX_OUTPUT_TOKENS and study output limits are within 1–32000.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "BILLING_UNAVAILABLE": ErrorSpec(
        code="BILLING_UNAVAILABLE",
        category="billing",
        default_status=503,
        retryable=True,
        title=_L("计费账本暂不可用", "Billing ledger unavailable"),
        message=_L(
            "计费账本数据库访问失败{phase_label}，为避免漏账已中断操作；已有费用记录保留。",
            "Billing ledger database access failed{phase_label_en}; existing records are preserved.",
        ),
        hint=_L(
            "请检查 PostgreSQL 服务与连接状态后重试。",
            "Check PostgreSQL availability and connection status, then retry.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "BILLING_CALL_MISSING": ErrorSpec(
        code="BILLING_CALL_MISSING",
        category="billing",
        default_status=503,
        retryable=False,
        title=_L("结算账单记录缺失", "Billing reservation missing"),
        message=_L(
            "模型调用已发出，但结算时未找到对应的预留账单记录。",
            "The model call was admitted, but its reservation ledger row could not be found during settlement.",
        ),
        hint=_L(
            "请核对数据库 private_model_calls 表与请求 ID，避免重复重试造成二次扣费。",
            "Inspect the private_model_calls ledger table with this request ID before retrying.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "BILLING_SCOPE_REQUIRED": ErrorSpec(
        code="BILLING_SCOPE_REQUIRED",
        category="billing",
        default_status=503,
        retryable=False,
        title=_L("缺少有效计费归属", "Missing billing scope"),
        message=_L(
            "当前模型请求未绑定有效的工作空间计费归属，已被拒绝。",
            "This model request lacks a verified workspace billing scope and was refused.",
        ),
        hint=_L(
            "请刷新页面确认当前工作空间会话有效；如为后端内部调用，请检查 BillingScope 传参。",
            "Refresh the workspace session and try again.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "BILLING_CONFIGURATION": ErrorSpec(
        code="BILLING_CONFIGURATION",
        category="billing",
        default_status=503,
        retryable=False,
        title=_L("计费参数格式无效", "Invalid billing configuration"),
        message=_L(
            "模型价格格式或请求消息结构无效，无法完成计费预留。",
            "Model pricing format or message payload is invalid for billing reservation.",
        ),
        hint=_L(
            "请确认输入/输出单价为非负十进制数字字符串，并检查高级设置中的单价配置。",
            "Ensure input/output prices are valid non-negative decimal numbers in Advanced model settings.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_BILLING,
    ),
    "RECOVERY_QUARANTINED": ErrorSpec(
        code="RECOVERY_QUARANTINED",
        category="system",
        default_status=503,
        retryable=False,
        title=_L("实例处于恢复隔离状态", "Instance in recovery quarantine"),
        message=_L(
            "当前数据库实例处于恢复隔离状态，需完成离线校验后方可恢复访问。",
            "This installation is in recovery quarantine and requires offline validation before resuming.",
        ),
        hint=_L(
            "请按恢复手册完成数据库、密钥与预算账本的离线核验后再解除隔离。",
            "Complete offline database, credential, and billing reconciliation according to the recovery runbook.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    # ---------------- LLM Configuration & Upstream Errors ----------------
    "LLM_NOT_CONFIGURED": ErrorSpec(
        code="LLM_NOT_CONFIGURED",
        category="llm",
        default_status=422,
        retryable=False,
        title=_L("模型尚未配置", "Model not configured"),
        message=_L(
            "尚未完成模型连接配置或缺少 API 密钥，无法发起模型调用。",
            "Model connection or API key is not configured yet.",
        ),
        hint=_L(
            "请在设置页选择模型服务商并粘贴 API 密钥，点击“测试并连接”完成配置。",
            "Select a provider in Settings, paste your API key, and click Test & Connect.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_MODEL_SETTINGS,
    ),
    "LLM_ENDPOINT_KEY_REQUIRED": ErrorSpec(
        code="LLM_ENDPOINT_KEY_REQUIRED",
        category="llm",
        default_status=422,
        retryable=False,
        title=_L("切换端点需重新填写 API 密钥", "API key required for new endpoint"),
        message=_L(
            "更改模型服务商或接口地址时，请重新填写新端点对应的 API 密钥。",
            "Provide the API key belonging to the new provider or base URL.",
        ),
        hint=_L(
            "为防止把旧服务商的密钥误发送到新接口地址，系统要求切换端点时显式提供新密钥。",
            "To prevent leaking credentials across endpoints, switching provider or base URL requires entering the new API key.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "LLM_AUTH_INVALID": ErrorSpec(
        code="LLM_AUTH_INVALID",
        category="llm",
        default_status=401,
        retryable=False,
        title=_L("API 密钥无效或无权限", "Invalid or unauthorized API key"),
        message=_L(
            "模型服务商拒绝了当前 API 密钥（认证失败或无访问权限）。",
            "The model provider rejected this API key (invalid, expired, or unauthorized).",
        ),
        hint=_L(
            "请核对 API 密钥是否完整复制、未过期且未多出空格，并确认所选服务商卡片与密钥归属一致。",
            "Verify the API key is copied completely, active, and matches the selected provider.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_MODEL_SETTINGS,
    ),
    "LLM_INSUFFICIENT_BALANCE": ErrorSpec(
        code="LLM_INSUFFICIENT_BALANCE",
        category="llm",
        default_status=402,
        retryable=False,
        title=_L("模型账号余额不足", "Insufficient provider balance or quota"),
        message=_L(
            "模型服务商返回账号余额不足或额度已用尽。",
            "The model provider reported insufficient balance or exhausted quota.",
        ),
        hint=_L(
            "请前往对应模型服务商控制台充值、检查账单配额，或切换至其他可用服务商。",
            "Top up your provider account, check API quota limits, or switch to another provider.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_MODEL_SETTINGS,
    ),
    "LLM_MODEL_NOT_FOUND": ErrorSpec(
        code="LLM_MODEL_NOT_FOUND",
        category="llm",
        default_status=404,
        retryable=False,
        title=_L("模型名称不可用", "Model not found"),
        message=_L(
            "服务商找不到模型{model_label}，或当前密钥无权访问该模型。",
            "Provider could not find model{model_label_en}, or this key lacks access to it.",
        ),
        hint=_L(
            "请在高级设置中核对模型名称拼写，或先切换为该服务商的默认推荐模型。",
            "Verify the model name in Advanced settings, or select one of the provider's preset models.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_MODEL_SETTINGS,
    ),
    "LLM_RATE_LIMITED": ErrorSpec(
        code="LLM_RATE_LIMITED",
        category="llm",
        default_status=429,
        retryable=True,
        title=_L("触发模型服务商限流", "Provider rate limit reached"),
        message=_L(
            "模型服务商当前请求过于频繁（HTTP 429），暂时拒绝了请求。",
            "The model provider rate-limited this request (HTTP 429).",
        ),
        hint=_L(
            "请稍等片刻后重试，或在服务商控制台查看 RPM/TPM 配额。",
            "Wait briefly and retry, or check your provider RPM/TPM limits.",
        ),
        public_hint=_L(
            "当前访问较集中，请稍后重试。",
            "Service is busy right now. Please try again in a moment.",
        ),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "LLM_CONTEXT_TOO_LONG": ErrorSpec(
        code="LLM_CONTEXT_TOO_LONG",
        category="llm",
        default_status=400,
        retryable=False,
        title=_L("输入超出模型上下文上限", "Context length exceeded"),
        message=_L(
            "本次发送的内容长度超过了所选模型的上下文窗口限制。",
            "The request exceeds the selected model's maximum context window.",
        ),
        hint=_L(
            "请精简单次输入、开启新对话，或在高级设置中切换上下文更大的模型。",
            "Shorten the prompt, start a new conversation, or switch to a model with a larger context window.",
        ),
        public_hint=_L(
            "本次内容过长，请精简输入或开启新对话后重试。",
            "Input is too long for this turn. Shorten the message or start a new chat.",
        ),
    ),
    "LLM_BAD_REQUEST": ErrorSpec(
        code="LLM_BAD_REQUEST",
        category="llm",
        default_status=400,
        retryable=False,
        title=_L("模型接口拒绝了请求参数", "Provider rejected request parameters"),
        message=_L(
            "模型服务商返回参数错误（HTTP 400），请检查服务商与模型配置是否匹配。",
            "The model provider returned HTTP 400 (bad request).",
        ),
        hint=_L(
            "请点开“查看详情”确认上游报错摘要，并核对接口地址、服务商类型与模型名称是否一致。",
            "Open Details to inspect the sanitized upstream error summary and check provider/model settings.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_MODEL_SETTINGS,
    ),
    "LLM_TIMEOUT": ErrorSpec(
        code="LLM_TIMEOUT",
        category="llm",
        default_status=504,
        retryable=True,
        title=_L("模型响应超时", "Model request timed out"),
        message=_L(
            "等待模型服务商响应超时，未在限定时间内收到完整结果。",
            "The request timed out waiting for a response from the model provider.",
        ),
        hint=_L(
            "可能是上游服务拥堵或本地网络代理较慢，请稍后重试；如使用国际接口请检查网络连通性。",
            "Upstream latency or network connectivity may be slow. Retry shortly or check your network/proxy.",
        ),
        public_hint=_L("响应超时，请稍后重试。", "The request timed out. Please retry."),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "LLM_NETWORK_ERROR": ErrorSpec(
        code="LLM_NETWORK_ERROR",
        category="llm",
        default_status=502,
        retryable=True,
        title=_L("无法连接到模型接口", "Cannot reach model endpoint"),
        message=_L(
            "网络请求未能抵达模型服务商接口（连接中断、TLS 失败或网络不可达）。",
            "Could not establish a network connection to the model provider endpoint.",
        ),
        hint=_L(
            "请检查本机网络/代理配置，并核对高级设置中的接口地址是否可正常访问。",
            "Check your network/proxy settings and verify the API base URL is reachable.",
        ),
        public_hint=_L("网络连接中断，请稍后重试。", "Network connection interrupted. Please retry."),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "LLM_UPSTREAM_ERROR": ErrorSpec(
        code="LLM_UPSTREAM_ERROR",
        category="llm",
        default_status=502,
        retryable=True,
        title=_L("模型服务商暂时故障", "Model provider server error"),
        message=_L(
            "模型服务商返回服务端异常，暂时无法处理本次请求。",
            "The model provider returned an upstream server error.",
        ),
        hint=_L(
            "通常为上游服务临时抖动，请稍后重试；持续失败时可临时切换其他服务商。",
            "This is usually a temporary upstream outage. Retry shortly or switch providers.",
        ),
        public_hint=_L("上游服务暂时不可用，请稍后重试。", "Upstream service temporarily unavailable. Please retry."),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "LLM_INVALID_RESPONSE": ErrorSpec(
        code="LLM_INVALID_RESPONSE",
        category="llm",
        default_status=502,
        retryable=True,
        title=_L("模型返回了无效响应", "Invalid response from model provider"),
        message=_L(
            "接口已连通，但返回的内容为空或不符合 OpenAI 兼容聊天响应格式。",
            "The endpoint responded, but the body was empty or not a valid OpenAI-compatible chat response.",
        ),
        hint=_L(
            "请核对接口地址末尾是否需要 /v1（如 https://host/v1），并确认该端点支持 /chat/completions。",
            "Check whether the base URL needs a /v1 path and supports the OpenAI /chat/completions format.",
        ),
        public_hint=_L("响应格式异常，请稍后重试。", "Unexpected response format. Please retry."),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    # ---------------- Outbound Security Policy (H2) ----------------
    "MODEL_OUTBOUND_POLICY": ErrorSpec(
        code="MODEL_OUTBOUND_POLICY",
        category="outbound",
        default_status=422,
        retryable=False,
        title=_L("模型接口被出站安全策略拦截", "Blocked by outbound URL policy"),
        message=_L(
            "模型连接被出站安全策略拒绝，请检查接口地址及部署配置。",
            "Model connection was blocked by outbound security policy.",
        ),
        hint=_L(
            "请确认接口地址使用公开 HTTPS；若连接本地/内网推理服务，请在环境变量 MODEL_LOCAL_ORIGINS 中显式配置精确协议与端口。",
            "Use a public HTTPS endpoint, or explicitly allowlist local/private origins via MODEL_LOCAL_ORIGINS.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "OUTBOUND_INVALID_URL": ErrorSpec(
        code="OUTBOUND_INVALID_URL",
        category="outbound",
        default_status=422,
        retryable=False,
        title=_L("接口地址格式无效", "Invalid API base URL"),
        message=_L(
            "填写的模型接口地址格式不合法（包含非法字符、查询参数、凭据或非 http/https 协议）。",
            "The API base URL format is invalid (unsupported scheme, query string, credentials, or illegal characters).",
        ),
        hint=_L(
            "请填写标准地址，例如 https://api.deepseek.com 或 https://api.openai.com/v1，不要附带 ?query 或 #fragment。",
            "Enter a clean URL like https://api.deepseek.com or https://api.openai.com/v1 without query parameters.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "OUTBOUND_HTTP_NOT_ALLOWED": ErrorSpec(
        code="OUTBOUND_HTTP_NOT_ALLOWED",
        category="outbound",
        default_status=422,
        retryable=False,
        title=_L("禁止使用未放行的明文 HTTP 接口", "Plaintext HTTP endpoint blocked"),
        message=_L(
            "出于密钥安全策略，外部模型接口必须使用 HTTPS，明文 HTTP 已被拦截。",
            "Plaintext HTTP is blocked by outbound security policy unless explicitly allowlisted.",
        ),
        hint=_L(
            "请将接口地址改为 https://；若连接本机 Ollama/vLLM，请在 .env 中配置 MODEL_LOCAL_ORIGINS 允许该精确来源后重启服务。",
            "Switch the URL to https://, or allowlist this exact local origin in MODEL_LOCAL_ORIGINS and restart.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "OUTBOUND_PRIVATE_IP_BLOCKED": ErrorSpec(
        code="OUTBOUND_PRIVATE_IP_BLOCKED",
        category="outbound",
        default_status=422,
        retryable=False,
        title=_L("内网或本机模型地址未在白名单中", "Private or loopback model host blocked"),
        message=_L(
            "目标接口指向本机回环或内网保留地址，未在允许列表中已被安全策略拒绝。",
            "Target resolves to a loopback or private IP address that is not in the local allowlist.",
        ),
        hint=_L(
            "如需连接本地模型服务（如 http://127.0.0.1:11434），请在部署环境变量 MODEL_LOCAL_ORIGINS 中加入精确 origin 后重启后端。",
            "To connect to a local model server, add its exact origin to MODEL_LOCAL_ORIGINS and restart the backend.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "OUTBOUND_DNS_FAILED": ErrorSpec(
        code="OUTBOUND_DNS_FAILED",
        category="outbound",
        default_status=422,
        retryable=True,
        title=_L("模型接口域名无法解析", "DNS lookup failed for model host"),
        message=_L(
            "无法解析所填模型接口的域名，请检查域名拼写或网络连接。",
            "Failed to resolve DNS for the configured model endpoint hostname.",
        ),
        hint=_L(
            "请核对接口地址中的域名是否正确，并检查本机 DNS 或网络代理是否正常。",
            "Double-check the endpoint hostname spelling and verify local DNS / network connectivity.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_RETRY,
    ),
    "OUTBOUND_DNS_TIMEOUT": ErrorSpec(
        code="OUTBOUND_DNS_TIMEOUT",
        category="outbound",
        default_status=422,
        retryable=True,
        title=_L("模型接口域名解析超时", "DNS lookup timed out"),
        message=_L(
            "解析模型接口域名时超时，未能完成出站安全校验。",
            "DNS resolution timed out while validating the model endpoint.",
        ),
        hint=_L(
            "请检查本机 DNS 或代理状态后点击重试。",
            "Check local DNS or proxy responsiveness and retry.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_RETRY,
    ),
    # ---------------- Security, Rate Limit, Validation & Generic ----------------
    "SECRET_STORAGE_UNAVAILABLE": ErrorSpec(
        code="SECRET_STORAGE_UNAVAILABLE",
        category="security",
        default_status=503,
        retryable=False,
        title=_L("凭证加密存储不可用", "Credential storage unavailable"),
        message=_L(
            "无法加解密已保存的模型密钥或访问令牌，请检查部署加密密钥配置。",
            "Could not encrypt or decrypt stored credentials. Check the deployment encryption key.",
        ),
        hint=_L(
            "请检查环境变量 CAREERPILOT_SECRETS_KEY 是否配置为有效 Fernet 密钥，并确认离线密钥迁移已完成。",
            "Verify CAREERPILOT_SECRETS_KEY is set to a valid Fernet key and offline secret migration completed.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
    ),
    "API_RATE_LIMITED": ErrorSpec(
        code="API_RATE_LIMITED",
        category="rate_limit",
        default_status=429,
        retryable=True,
        title=_L("请求过于频繁", "Too many requests"),
        message=_L(
            "操作过于频繁，已触发速率限制{retry_label}。",
            "Too many requests; rate limit exceeded{retry_label_en}.",
        ),
        hint=_L(
            "请稍等倒计时结束后重试；如需调高本地限额，可在部署配置中调整 API_RATE_LIMITS。",
            "Wait until the retry window passes and try again.",
        ),
        public_hint=_L(
            "请求频率过高，请稍后重试。",
            "You are sending requests too quickly. Please wait a moment and try again.",
        ),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "API_QUOTA_UNAVAILABLE": ErrorSpec(
        code="API_QUOTA_UNAVAILABLE",
        category="system",
        default_status=503,
        retryable=True,
        title=_L("限流服务暂不可用", "Rate-limit service unavailable"),
        message=_L(
            "请求配额校验服务暂时不可用，请稍后重试。",
            "API quota check is temporarily unavailable. Please retry shortly.",
        ),
        hint=_L("请检查数据库连接状态后重试。", "Check database health and retry."),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "VALIDATION_ERROR": ErrorSpec(
        code="VALIDATION_ERROR",
        category="validation",
        default_status=422,
        retryable=False,
        title=_L("输入参数不符合要求", "Invalid request parameters"),
        message=_L("请求参数格式不正确。", "Invalid request."),
        hint=_L("请检查表单中标红或缺失的字段后重新提交。", "Review the invalid or missing fields and resubmit."),
    ),
    "BAD_REQUEST": ErrorSpec(
        code="BAD_REQUEST",
        category="client",
        default_status=400,
        retryable=False,
        title=_L("请求无法处理", "Bad request"),
        message=_L("请求内容无效，请检查后重试。", "The request could not be processed."),
        hint=_L("请检查输入参数是否完整合法。", "Verify your input and try again."),
    ),
    "UNAUTHORIZED": ErrorSpec(
        code="UNAUTHORIZED",
        category="auth",
        default_status=401,
        retryable=False,
        title=_L("需要登录或身份凭证无效", "Authentication required"),
        message=_L("当前会话未认证或访问令牌已失效。", "Your session is not authenticated or has expired."),
        hint=_L("请重新登录当前工作空间，或核对 API_TOKEN。", "Sign in again or verify your workspace API token."),
        public_hint=_L("登录状态已失效，请重新登录。", "Your session has expired. Please sign in again."),
    ),
    "FORBIDDEN": ErrorSpec(
        code="FORBIDDEN",
        category="auth",
        default_status=403,
        retryable=False,
        title=_L("当前账号无权执行此操作", "Permission denied"),
        message=_L("没有权限执行该操作。", "You do not have permission to perform this action."),
        hint=_L("请确认已使用本地管理员（owner）身份登录个人工作空间。", "Ensure you are signed in as the local workspace owner."),
        public_hint=_L("当前账号无权访问该资源。", "Your account does not have access to this resource."),
    ),
    "NOT_FOUND": ErrorSpec(
        code="NOT_FOUND",
        category="client",
        default_status=404,
        retryable=False,
        title=_L("请求的资源不存在", "Resource not found"),
        message=_L("未找到对应的数据或页面资源。", "The requested resource could not be found."),
        hint=_L("该记录可能已被删除或属于其他工作空间，请刷新列表。", "The item may have been deleted or belong to another workspace."),
    ),
    "METHOD_NOT_ALLOWED": ErrorSpec(
        code="METHOD_NOT_ALLOWED",
        category="client",
        default_status=405,
        retryable=False,
        title=_L("请求方法不支持", "Method not allowed"),
        message=_L("当前接口不支持该 HTTP 请求方式。", "HTTP method is not allowed for this endpoint."),
        hint=_L("请刷新页面确保前后端版本一致。", "Refresh the page to make sure frontend and backend versions match."),
    ),
    "CONFLICT": ErrorSpec(
        code="CONFLICT",
        category="client",
        default_status=409,
        retryable=True,
        title=_L("操作状态冲突", "State conflict"),
        message=_L("当前资源状态已发生变化，无法执行该操作。", "The resource state changed and conflicts with this action."),
        hint=_L("请刷新当前页面查看最新状态后再试。", "Refresh to load the latest state and try again."),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "PAYLOAD_TOO_LARGE": ErrorSpec(
        code="PAYLOAD_TOO_LARGE",
        category="validation",
        default_status=413,
        retryable=False,
        title=_L("提交内容体积过大", "Payload too large"),
        message=_L("上传或提交的数据超过了服务端允许的大小上限。", "The submitted payload exceeds the maximum allowed size."),
        hint=_L("请减小文件或文本体积后重新提交。", "Reduce the file or payload size and try again."),
    ),
    "RATE_LIMITED": ErrorSpec(
        code="RATE_LIMITED",
        category="rate_limit",
        default_status=429,
        retryable=True,
        title=_L("请求过于频繁", "Rate limited"),
        message=_L("请求过于频繁，请稍后重试。", "Too many requests. Please try again later."),
        hint=_L("请稍等片刻后重试。", "Wait a moment and retry."),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "INTERNAL_ERROR": ErrorSpec(
        code="INTERNAL_ERROR",
        category="system",
        default_status=500,
        retryable=True,
        title=_L("服务端内部错误", "Internal server error"),
        message=_L("服务暂时出错，请稍后重试。", "Internal server error. Please try again later."),
        hint=_L(
            "可点开详情复制请求 ID，并在后端日志中按该 request_id 定位完整异常来源。",
            "Copy the request ID from Details and search backend logs for that request_id.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "BAD_GATEWAY": ErrorSpec(
        code="BAD_GATEWAY",
        category="system",
        default_status=502,
        retryable=True,
        title=_L("上游网关异常", "Bad gateway"),
        message=_L("上游服务返回异常响应，请稍后重试。", "An upstream service returned an invalid response."),
        hint=_L("请检查上游服务连通性并稍后重试。", "Check upstream connectivity and retry."),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "SERVICE_UNAVAILABLE": ErrorSpec(
        code="SERVICE_UNAVAILABLE",
        category="system",
        default_status=503,
        retryable=True,
        title=_L("服务暂时不可用", "Service unavailable"),
        message=_L("相关依赖服务暂时不可用，请稍后重试。", "A required service is temporarily unavailable."),
        hint=_L("请稍后重试或检查数据库及本地服务运行状态。", "Retry shortly or verify local service health."),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "GATEWAY_TIMEOUT": ErrorSpec(
        code="GATEWAY_TIMEOUT",
        category="system",
        default_status=504,
        retryable=True,
        title=_L("上游请求超时", "Gateway timeout"),
        message=_L("等待上游响应超时，请稍后重试。", "Timed out waiting for an upstream service."),
        hint=_L("请检查网络状态后重试。", "Check network connectivity and retry."),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "HTTP_ERROR": ErrorSpec(
        code="HTTP_ERROR",
        category="system",
        default_status=500,
        retryable=False,
        title=_L("请求未能完成", "Request failed"),
        message=_L("请求未能完成。", "Request failed."),
        hint=_L("请稍后重试或查看详情中的请求 ID。", "Try again or inspect Details for the request ID."),
    ),
    "TASK_CONCURRENCY_LIMIT": ErrorSpec(
        code="TASK_CONCURRENCY_LIMIT",
        category="rate_limit",
        default_status=429,
        retryable=True,
        title=_L("后台组卷并发已达上限", "Concurrent exam generation limit reached"),
        message=_L(
            "当前工作区已有 3 个 AI 实时出卷任务正在运行，请等待任意一个完成或取消后再发起新组卷。",
            "3 AI Live Exam generation tasks are already running in this workspace. Wait for one to finish or cancel an active task first.",
        ),
        hint=_L(
            "打开右上角「消息中心」可实时查看进行中任务的思考流与进度，或取消不需要的任务释放槽位。",
            "Open the top-bar Task Center to monitor active progress streams or cancel an active task to free a slot.",
        ),
    ),
    "TASK_INTERRUPTED_BY_RESTART": ErrorSpec(
        code="TASK_INTERRUPTED_BY_RESTART",
        category="system",
        default_status=503,
        retryable=True,
        title=_L("后台任务因服务重启中断", "Background task interrupted by server restart"),
        message=_L(
            "服务重启导致该后台任务未能完成，未生成残缺试卷。",
            "The server restarted before this background task completed; no partial exam was created.",
        ),
        hint=_L(
            "你可以点击「重新生成」再次执行，或改用已审核题库立即开考。",
            "Click Retry to run the generation again, or switch to the audited question bank.",
        ),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "AI_LIVE_LLM_UNCONFIGURED": ErrorSpec(
        code="AI_LIVE_LLM_UNCONFIGURED",
        category="model_config",
        default_status=503,
        retryable=False,
        title=_L("尚未配置可用大模型", "LLM connection not configured"),
        message=_L(
            "AI 实时出卷需要先配置可用大模型连接；你可以前往设置完成连接，或直接改用已审核题库开考。",
            "AI Live Exam requires a configured LLM connection. Configure a model in Settings or switch to the audited bank.",
        ),
        hint=_L(
            "在设置页选择服务商并粘贴 API Key，点击「测试并连接」即可启用 AI 实时出卷。",
            "Select a provider in Settings, paste your API key, and click Test & Connect.",
        ),
        public_hint=_PUBLIC_CONTACT_HINT,
        action=_ACTION_MODEL_SETTINGS,
    ),
    "AI_LIVE_GENERATION_TIMEOUT": ErrorSpec(
        code="AI_LIVE_GENERATION_TIMEOUT",
        category="llm_upstream",
        default_status=504,
        retryable=True,
        title=_L("AI 实时出卷超时", "AI Live Exam generation timed out"),
        message=_L(
            "AI 实时出卷超过动态时间上限（按 1 题 1 分钟计算）仍未完成全部题目校验，已自动中止以释放并发槽位。",
            "AI Live Exam generation exceeded its adaptive time budget (1 minute per question) and was stopped.",
        ),
        hint=_L(
            "可点击「重新生成」重试、适当减少单次题量，或点击「改用已审核题库立即开考」。",
            "Click Retry, reduce the question count, or switch to the audited question bank.",
        ),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
    "AI_LIVE_GENERATION_INVALID": ErrorSpec(
        code="AI_LIVE_GENERATION_INVALID",
        category="llm_upstream",
        default_status=502,
        retryable=True,
        title=_L("AI 实时出卷未通过严格质量校验", "AI Live Exam failed strict quality checks"),
        message=_L(
            "经过多轮自动补题与重试后，仍有部分题目未通过严格 Schema 或 Rubric 校验，已拦截以保证试卷质量。",
            "Even after automatic partial-recovery rounds, some generated items failed strict schema or rubric validation.",
        ),
        hint=_L(
            "可点击「重新生成」重试、切换到更强的对话模型，或一键「改用已审核题库立即开考」。",
            "Retry generation, switch to a stronger model in Settings, or start immediately with the audited bank.",
        ),
        action=_ACTION_RETRY,
        public_action=_ACTION_RETRY,
    ),
}


class StructuredHttpError(HTTPException):
    """HTTPException carrying a catalog code and F7-safe diagnostic context."""

    def __init__(
        self,
        code: str,
        *,
        status_code: int | None = None,
        context: Mapping[str, Any] | None = None,
        retry_after: int | None = None,
        headers: Mapping[str, str] | None = None,
        message: str | None = None,
    ):
        spec = ERROR_CATALOG.get(code, ERROR_CATALOG["HTTP_ERROR"])
        resolved_status = status_code if status_code is not None else spec.default_status
        self.code = code
        self.error_context = dict(context or {})
        self.retry_after = retry_after
        merged_headers = dict(headers or {})
        if retry_after is not None and "Retry-After" not in merged_headers:
            merged_headers["Retry-After"] = str(retry_after)
        rendered = build_error_object(
            code,
            lang="zh-CN",
            context=self.error_context,
            retry_after=retry_after,
            message_override=message,
            status=resolved_status,
        )
        detail: dict[str, Any] = {"code": code, "message": rendered["message"]}
        super().__init__(resolved_status, detail=detail, headers=merged_headers or None)


def sanitize_upstream_text(raw: str | None, max_len: int = 240) -> str | None:
    """Strip secrets, HTML markup, and control chars before returning upstream snippets."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    lower = text.lower()
    if "<html" in lower or "<!doctype" in lower:
        return None
    text = _HTML_TAG_RE.sub(" ", text)
    text = _CTRL_RE.sub(" ", text)
    text = _BEARER_RE.sub("Bearer [REDACTED]", text)
    text = _SK_KEY_RE.sub("sk-[REDACTED]", text)
    text = _AIZA_KEY_RE.sub("AIza[REDACTED]", text)
    text = _ZHIPU_KEY_RE.sub("[REDACTED_KEY]", text)
    text = _KV_SECRET_RE.sub(r"\1=[REDACTED]", text)
    text = _URL_USERINFO_RE.sub("://[REDACTED]@", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if not text:
        return None
    if len(text) > max_len:
        return text[: max_len - 1].rstrip() + "…"
    return text


def parse_upstream_error_body(raw_bytes: bytes | None) -> dict[str, str]:
    """Parse bounded OpenAI/Anthropic-compatible upstream error JSON safely."""
    if not raw_bytes:
        return {}
    try:
        raw_text = bytes(raw_bytes[:4096]).decode("utf-8", errors="replace").strip()
    except Exception:
        return {}
    if not raw_text:
        return {}
    out: dict[str, str] = {}
    try:
        parsed = json.loads(raw_text)
    except Exception:
        summary = sanitize_upstream_text(raw_text, max_len=180)
        if summary:
            out["upstream_message"] = summary
        return out
    if not isinstance(parsed, dict):
        return out
    err_obj = parsed.get("error")
    if isinstance(err_obj, dict):
        code = err_obj.get("code")
        err_type = err_obj.get("type")
        msg = err_obj.get("message")
    else:
        code = parsed.get("code")
        err_type = parsed.get("type")
        msg = err_obj if isinstance(err_obj, str) else parsed.get("message") or parsed.get("detail")
    if isinstance(code, (str, int)):
        clean_code = sanitize_upstream_text(str(code), max_len=64)
        if clean_code:
            out["upstream_code"] = clean_code
    if isinstance(err_type, str):
        clean_type = sanitize_upstream_text(err_type, max_len=64)
        if clean_type:
            out["upstream_type"] = clean_type
    if isinstance(msg, str):
        clean_msg = sanitize_upstream_text(msg, max_len=240)
        if clean_msg:
            out["upstream_message"] = clean_msg
    return out


_CONTENT_FILTER_MARKERS = ()
CONTEXT_LENGTH_MARKERS: tuple[str, ...] = (
    "context_length_exceeded",
    "maximum context length",
    "context window",
    "too many tokens",
    "prompt is too long",
    "input is too long",
    "exceeds the maximum number of tokens",
    "token limit exceeded",
    "reduce the length of the messages",
)


def classify_llm_error(
    error_info: Mapping[str, Any] | None,
    *,
    cfg: Mapping[str, Any] | None = None,
    upstream_error: Mapping[str, Any] | None = None,
    stream_error: str | None = None,
) -> tuple[str, dict[str, Any], int | None]:
    """Map LLMCallResult.error (+ optional upstream_error/stream_error) into a catalog code, safe context dict, and retry_after."""
    info = error_info if isinstance(error_info, Mapping) else {}
    upstream = upstream_error if isinstance(upstream_error, Mapping) else {}
    kind = str(info.get("kind") or "invalid_response")
    ctx: dict[str, Any] = {}
    if isinstance(cfg, Mapping):
        if cfg.get("provider"):
            ctx["provider"] = str(cfg["provider"])[:64]
        if cfg.get("model"):
            ctx["model"] = str(cfg["model"])[:120]
        if cfg.get("base_url"):
            ctx["base_url"] = str(cfg["base_url"])[:256]
    retry_after = info.get("retry_after") if isinstance(info.get("retry_after"), int) else None
    if info.get("status") is not None:
        ctx["upstream_status"] = info["status"]
    for key in ("upstream_code", "upstream_type", "upstream_message"):
        val = upstream.get(key) if isinstance(upstream.get(key), str) and upstream.get(key) else info.get(key)
        if isinstance(val, str) and val:
            ctx[key] = val
    if isinstance(info.get("request_id"), str) and info["request_id"]:
        ctx["upstream_request_id"] = info["request_id"][:128]
    effective_stream_error = (
        stream_error
        if isinstance(stream_error, str) and stream_error
        else (info.get("stream_error") if isinstance(info.get("stream_error"), str) else None)
    )
    if effective_stream_error:
        ctx["stream_error"] = effective_stream_error[:64]

    if info.get("context_too_long") is True or (
        effective_stream_error and any(tok in effective_stream_error.lower() for tok in CONTEXT_LENGTH_MARKERS)
    ):
        return "LLM_CONTEXT_TOO_LONG", ctx, None
    if kind == "configuration":
        return "LLM_NOT_CONFIGURED", ctx, None
    if kind == "outbound_policy":
        return str(info.get("reason_code") or info.get("code") or "MODEL_OUTBOUND_POLICY"), ctx, None
    if kind in {"timeout", "first_content_timeout"}:
        return "LLM_TIMEOUT", ctx, retry_after
    if kind in {"network", "connection", "stream_closed", "stream_transport"}:
        return "LLM_NETWORK_ERROR", ctx, retry_after
    if kind == "http":
        status = int(info.get("status") or 0)
        blob = " ".join(
            str(ctx.get(k) or "").lower()
            for k in ("upstream_code", "upstream_type", "upstream_message")
        )
        if status == 402 or any(
            tok in blob
            for tok in (
                "insufficient_balance",
                "insufficient_quota",
                "insufficient balance",
                "credit balance",
                "quota exceeded",
                "arrearage",
                "overdue",
                "balance is not enough",
                "payment required",
                "account balance",
            )
        ):
            return "LLM_INSUFFICIENT_BALANCE", ctx, None
        if status in (401, 403) or any(
            tok in blob
            for tok in (
                "invalid_api_key",
                "authentication_error",
                "authentication fails",
                "invalid x-api-key",
                "incorrect api key",
                "unauthorized",
                "api key not valid",
            )
        ):
            return "LLM_AUTH_INVALID", ctx, None
        if status == 404 or any(
            tok in blob
            for tok in (
                "model_not_found",
                "model does not exist",
                "model not exist",
                "not_found_error",
                "unknown model",
                "is not found for api version",
            )
        ):
            return "LLM_MODEL_NOT_FOUND", ctx, None
        if status == 429 or "rate_limit" in blob or "too many requests" in blob:
            return "LLM_RATE_LIMITED", ctx, retry_after
        if status == 413 or any(tok in blob for tok in CONTEXT_LENGTH_MARKERS):
            return "LLM_CONTEXT_TOO_LONG", ctx, None
        if status >= 500:
            return "LLM_UPSTREAM_ERROR", ctx, retry_after
        if status == 400:
            return "LLM_BAD_REQUEST", ctx, None
        return "LLM_UPSTREAM_ERROR", ctx, retry_after
    return "LLM_INVALID_RESPONSE", ctx, retry_after


def summarize_validation_errors(
    items: Sequence[Mapping[str, Any]], *, english: bool
) -> tuple[str, list[dict[str, str]]]:
    """Turn FastAPI validation items into readable summary + safe field list (zero value echo)."""
    fields: list[dict[str, str]] = []
    field_names: list[str] = []
    kind_labels_zh = {
        "missing": "缺少必填字段",
        "int_parsing": "必须为有效整数",
        "float_parsing": "必须为有效数字",
        "bool_parsing": "必须为布尔值",
        "json_invalid": "JSON 格式无效",
        "string_type": "必须为字符串",
        "list_type": "必须为数组",
        "dict_type": "必须为对象",
    }
    for item in items[:20]:
        loc = item.get("loc") or ()
        clean_parts = [str(p) for p in loc if str(p) not in {"body", "query", "path"}]
        field_name = ".".join(clean_parts) if clean_parts else ".".join(str(p) for p in loc) or "request"
        kind = str(item.get("type", "validation_error"))
        msg_en = str(item.get("msg") or "Invalid value")
        msg_zh = kind_labels_zh.get(kind, "格式或取值不正确")
        fields.append({"field": field_name[:80], "type": kind[:80], "message": msg_en if english else msg_zh})
        if field_name not in field_names:
            field_names.append(field_name)
    if not fields:
        return ("Invalid request." if english else "请求参数格式不正确。"), fields
    if len(fields) == 1:
        f = fields[0]
        if english:
            return f"Invalid field '{f['field']}': {f['message']}.", fields
        return f"参数“{f['field']}”{f['message']}。", fields
    preview = ", ".join(field_names[:3]) + ("…" if len(field_names) > 3 else "")
    if english:
        return f"Invalid request ({len(fields)} fields: {preview}).", fields
    return f"请求参数校验未通过（{len(fields)} 项：{preview}）。", fields


def _filter_details(context: Mapping[str, Any] | None, *, public: bool) -> dict[str, Any]:
    if not isinstance(context, Mapping):
        return {}
    allowed = _PUBLIC_DETAIL_KEYS if public else _LOCAL_DETAIL_KEYS
    filtered: dict[str, Any] = {}
    for key, value in context.items():
        if key not in allowed or value is None or value == "":
            continue
        if isinstance(value, str):
            clean = sanitize_upstream_text(value, max_len=240) if key == "upstream_message" else value[:256]
            if clean:
                filtered[key] = clean
        elif isinstance(value, (int, float, bool)):
            filtered[key] = value
        elif key == "fields" and isinstance(value, list):
            filtered[key] = value[:20]
    return filtered


def build_error_object(
    code: str,
    *,
    lang: str = "zh-CN",
    context: Mapping[str, Any] | None = None,
    public: bool = False,
    retry_after: int | None = None,
    request_id: str | None = None,
    message_override: str | None = None,
    status: int | None = None,
) -> dict[str, Any]:
    """Render a consistent, localized, F7-safe structured error object."""
    english = str(lang or "").lower().startswith("en")
    effective_code = code
    if public and effective_code.startswith("OUTBOUND_"):
        effective_code = "MODEL_OUTBOUND_POLICY"
    spec = ERROR_CATALOG.get(effective_code)
    if spec is None:
        spec = ERROR_CATALOG["HTTP_ERROR"]

    ctx = dict(context or {})
    if retry_after is not None:
        ctx.setdefault("retry_after", retry_after)

    model_name = str(ctx.get("model") or "").strip()
    phase = str(ctx.get("phase") or "").strip()
    phase_zh = "（结算阶段，实际请求已准入）" if phase == "settlement" else ""
    phase_en = " (during settlement; request was already admitted)" if phase == "settlement" else ""
    retry_val = retry_after if isinstance(retry_after, int) and retry_after > 0 else None
    retry_zh = f"（约 {retry_val} 秒后可重试）" if retry_val else ""
    retry_en = f" (retry after ~{retry_val}s)" if retry_val else ""
    fmt_vars = {
        "model_label": f" {model_name} " if model_name else "",
        "model_label_en": f" '{model_name}'" if model_name else "",
        "phase_label": phase_zh,
        "phase_label_en": phase_en,
        "retry_label": retry_zh,
        "retry_label_en": retry_en,
    }

    title = spec.title.pick(english)
    if message_override:
        message = message_override
    else:
        message = spec.message.pick(english).format(**fmt_vars).replace("  ", " ")
    hint_spec = spec.public_hint if (public and spec.public_hint is not None) else spec.hint
    hint = hint_spec.pick(english)
    action_spec = spec.public_action if public else spec.action
    action = action_spec.render(english) if action_spec is not None else None
    details = _filter_details(ctx, public=public)

    result: dict[str, Any] = {
        "code": effective_code,
        "category": spec.category,
        "title": title,
        "message": message,
        "hint": hint,
        "action": action,
        "retryable": spec.retryable,
        "retry_after": retry_val,
        "status": status if status is not None else spec.default_status,
        "details": details,
    }
    if request_id is not None:
        result["request_id"] = request_id
    return result
