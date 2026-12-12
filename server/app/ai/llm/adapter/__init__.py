"""AgentAdapter 原生多轮消息网关子包（C7）。

提供无状态多供应商对话调用、流式工具增量拼装、受限解码与请求级隔离计费结算。
"""
from typing import Any

from app.ai.llm.adapter.client import _DEFAULT_ADAPTER_EFFECTIVE, AgentAdapter, adapter
from app.ai.llm.adapter.config_store import (
    LLM_SHARING_SETTING_KEY,
    get_llm_config,
    get_llm_sharing_config,
    get_workspace_llm_config,
    set_llm_config_cache,
    workspace_llm_setting_key,
)
from app.ai.llm.adapter.types import (
    LLMCallResult,
    MessageRole,
    ToolCallItem,
    _normalize_tool_call,
    _parse_response_tool_calls,
    is_context_length_result,
    model_supports_vision,
    normalize_messages,
    prompt_messages,
)
from app.ai.llm.billing import BillingScope, BudgetPolicyError, reserve, settle
from app.ai.llm.endpoint_config import resolve_llm_config
from app.ai.llm.prompts import resolve_call_fingerprint
from app.ai.llm.workspace_resolver import (
    ResolvedWorkspaceLLM,
    WorkspaceBoundAdapter,
    build_generation_provenance,
    extract_usage_total_tokens,
    resolve_workspace_llm_adapter,
)
from app.config import get_settings
from app.platform.security.outbound import ModelOutboundPolicy, model_client

_CACHE: dict[str, Any] | None = None

__all__ = [
    "AgentAdapter",
    "BillingScope",
    "BudgetPolicyError",
    "LLMCallResult",
    "LLM_SHARING_SETTING_KEY",
    "MessageRole",
    "ModelOutboundPolicy",
    "ResolvedWorkspaceLLM",
    "ToolCallItem",
    "WorkspaceBoundAdapter",
    "_CACHE",
    "_DEFAULT_ADAPTER_EFFECTIVE",
    "_normalize_tool_call",
    "_parse_response_tool_calls",
    "adapter",
    "build_generation_provenance",
    "extract_usage_total_tokens",
    "get_llm_config",
    "get_llm_sharing_config",
    "get_settings",
    "get_workspace_llm_config",
    "is_context_length_result",
    "model_client",
    "model_supports_vision",
    "normalize_messages",
    "prompt_messages",
    "reserve",
    "resolve_call_fingerprint",
    "resolve_llm_config",
    "resolve_workspace_llm_adapter",
    "set_llm_config_cache",
    "settle",
    "workspace_llm_setting_key",
]
