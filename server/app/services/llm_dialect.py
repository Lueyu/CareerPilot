"""Provider Dialect layer for OpenAI-compatible Chat Completions gateways (B7).

Isolates vendor-specific request fields (thinking / enable_thinking / reasoning_effort /
json_schema strict decoding capabilities) so private extensions never leak to providers
that reject unknown top-level parameters with HTTP 400.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProviderDialect:
    name: str
    supports_json_schema: bool = False
    supports_stream_usage: bool = True

    def apply_request_options(
        self,
        payload: dict[str, Any],
        *,
        cfg: Mapping[str, Any],
        stream: bool,
        json_mode: bool,
        response_format: Mapping[str, Any] | None,
        tools: Sequence[Mapping[str, Any]] | None,
        tool_choice: str | Mapping[str, Any] | None,
        reasoning_effort: str | None,
    ) -> None:
        thinking = cfg.get("thinking")
        thinking_mode = thinking if thinking in ("enabled", "disabled") else None
        self._apply_thinking_and_reasoning(
            payload,
            model=str(cfg.get("model") or ""),
            thinking_mode=thinking_mode,
            reasoning_effort=reasoning_effort,
        )
        if stream and self.supports_stream_usage:
            payload["stream_options"] = {"include_usage": True}
        if response_format is not None:
            payload["response_format"] = dict(response_format)
        elif json_mode:
            payload["response_format"] = {"type": "json_object"}
        if tools:
            payload["tools"] = [dict(t) for t in tools]
            if tool_choice is not None:
                payload["tool_choice"] = dict(tool_choice) if isinstance(tool_choice, Mapping) else tool_choice
        if stream:
            payload["stream"] = True

    def _apply_thinking_and_reasoning(
        self,
        payload: dict[str, Any],
        *,
        model: str,
        thinking_mode: str | None,
        reasoning_effort: str | None,
    ) -> None:
        if thinking_mode is not None:
            payload["thinking"] = {"type": thinking_mode}
        if reasoning_effort is not None:
            payload["reasoning_effort"] = reasoning_effort


class OpenAIDialect(ProviderDialect):
    """OpenAI /chat/completions: rejects `thinking: {type}` with HTTP 400; uses `reasoning_effort`."""

    def __init__(self, *, supports_json_schema: bool = True) -> None:
        super().__init__(name="openai", supports_json_schema=supports_json_schema, supports_stream_usage=True)

    def _apply_thinking_and_reasoning(
        self,
        payload: dict[str, Any],
        *,
        model: str,
        thinking_mode: str | None,
        reasoning_effort: str | None,
    ) -> None:
        # Never send DeepSeek/Anthropic-style `thinking` object to OpenAI endpoints.
        lower = model.lower()
        is_reasoning_family = lower.startswith(("o1", "o3", "o4", "gpt-5"))
        if reasoning_effort is not None:
            payload["reasoning_effort"] = reasoning_effort
        elif is_reasoning_family and thinking_mode == "enabled":
            payload["reasoning_effort"] = "medium"
        elif is_reasoning_family and thinking_mode == "disabled" and lower.startswith("gpt-5"):
            payload["reasoning_effort"] = "minimal"


class DeepSeekDialect(ProviderDialect):
    """DeepSeek V3.2 / V4 / R1: uses `thinking: {"type": "enabled"|"disabled"}`."""

    def __init__(self) -> None:
        super().__init__(name="deepseek", supports_json_schema=False, supports_stream_usage=True)

    def _apply_thinking_and_reasoning(
        self,
        payload: dict[str, Any],
        *,
        model: str,
        thinking_mode: str | None,
        reasoning_effort: str | None,
    ) -> None:
        if thinking_mode is not None:
            payload["thinking"] = {"type": thinking_mode}
        elif reasoning_effort in ("low", "medium", "high"):
            payload["thinking"] = {"type": "enabled"}
        elif reasoning_effort in ("none", "minimal"):
            payload["thinking"] = {"type": "disabled"}


class QwenDialect(ProviderDialect):
    """Alibaba DashScope / Qwen compatible mode: uses boolean `enable_thinking`."""

    def __init__(self) -> None:
        super().__init__(name="qwen", supports_json_schema=True, supports_stream_usage=True)

    def _apply_thinking_and_reasoning(
        self,
        payload: dict[str, Any],
        *,
        model: str,
        thinking_mode: str | None,
        reasoning_effort: str | None,
    ) -> None:
        if thinking_mode is not None:
            payload["enable_thinking"] = thinking_mode == "enabled"
        if reasoning_effort is not None:
            payload["reasoning_effort"] = reasoning_effort


class GeminiCompatibleDialect(ProviderDialect):
    """Google Gemini OpenAI-compatible endpoint: maps thinking to `reasoning_effort`, supports `json_schema`."""

    def __init__(self) -> None:
        super().__init__(name="gemini", supports_json_schema=True, supports_stream_usage=True)

    def _apply_thinking_and_reasoning(
        self,
        payload: dict[str, Any],
        *,
        model: str,
        thinking_mode: str | None,
        reasoning_effort: str | None,
    ) -> None:
        if reasoning_effort is not None:
            payload["reasoning_effort"] = reasoning_effort
        elif thinking_mode == "enabled":
            payload["reasoning_effort"] = "medium"
        elif thinking_mode == "disabled":
            payload["reasoning_effort"] = "none"


class AnthropicCompatibleDialect(ProviderDialect):
    """Anthropic / Zhipu GLM OpenAI-compatible gateways accepting `thinking: {"type": ...}`."""

    def __init__(self) -> None:
        super().__init__(name="anthropic", supports_json_schema=False, supports_stream_usage=True)


OPENAI_DIALECT = OpenAIDialect(supports_json_schema=True)
OPENAI_RELAY_NO_SCHEMA_DIALECT = OpenAIDialect(supports_json_schema=False)
DEEPSEEK_DIALECT = DeepSeekDialect()
QWEN_DIALECT = QwenDialect()
GEMINI_DIALECT = GeminiCompatibleDialect()
ANTHROPIC_DIALECT = AnthropicCompatibleDialect()
GENERIC_DIALECT = ProviderDialect(name="generic", supports_json_schema=False, supports_stream_usage=True)


def _openai_model_supports_strict_schema(model: str) -> bool:
    """Only genuine strict-schema OpenAI model families default to `json_schema` under `provider='openai'`."""
    if not model:
        return True
    if model.startswith(("gpt-4o-2024-05-13", "gpt-3.5", "gpt-4-0", "gpt-4-1106", "gpt-4-turbo")):
        return False
    return model.startswith(("gpt-4o", "gpt-4.1", "gpt-4.5", "gpt-5", "o1", "o3", "o4", "chatgpt-4o"))


def resolve_dialect(provider: str | None, model: str | None = None) -> ProviderDialect:
    """Resolve the wire dialect from configured provider label and model prefix."""
    p = (provider or "").strip().lower()
    m = (model or "").strip().lower()
    if p in {"openai", "azure_openai", "azure-openai"}:
        return OPENAI_DIALECT if _openai_model_supports_strict_schema(m) else OPENAI_RELAY_NO_SCHEMA_DIALECT
    if p in {"deepseek"}:
        return DEEPSEEK_DIALECT
    if p in {"qwen", "dashscope", "aliyun", "tongyi"}:
        return QWEN_DIALECT
    if p in {"gemini", "google", "vertex"}:
        return GEMINI_DIALECT
    if p in {"anthropic", "claude", "zhipu", "glm", "bigmodel"}:
        return ANTHROPIC_DIALECT
    # Infer from model prefix only when provider is a generic aggregator/relay label
    # (never override synthetic/fixture test labels that rely on generic passthrough).
    if p not in {"fixture", "synthetic", ""}:
        if m.startswith(("gpt-", "o1-", "o3-", "o4-", "chatgpt-")) or m in {"o1", "o3", "o4"}:
            return OPENAI_DIALECT
        if m.startswith("deepseek-"):
            return DEEPSEEK_DIALECT
        if m.startswith(("qwen", "qwq")):
            return QWEN_DIALECT
        if m.startswith("gemini-"):
            return GEMINI_DIALECT
        if m.startswith(("claude-", "glm-")):
            return ANTHROPIC_DIALECT
    return GENERIC_DIALECT
