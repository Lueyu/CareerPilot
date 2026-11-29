"""Model-aware TokenCounter for context-window fitting and billing admission ceilings (C1).

Replaces the bootstrap UTF-8 byte heuristic (ADR 0004) with two distinct, honest contracts:
1. `count_text` / `count_messages`: accurate BPE token counting (`tiktoken` `o200k_base` /
   `cl100k_base` for OpenAI, BPE + cross-vocabulary margin for DeepSeek/Qwen/Gemini/Claude,
   and offline calibrated CJK/ASCII/symbol subword fallback when `tiktoken` encodings are
   unavailable) plus chat-template framing overhead (`4` tokens/msg + `3` priming).
2. `billing_ceiling`: conservative upper bound for pre-network financial reservation (`ADR 0008`),
   taking `max(ceil(estimated_tokens * 1.15) + 64, utf8_wire_ceiling)` so neither multi-turn
   framing nor dense code/symbol BPE splits can under-reserve.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

_ASCII_RUN = re.compile(r"[A-Za-z0-9_]+")


@dataclass(frozen=True)
class TokenEstimate:
    tokens: int
    method: str
    exact: bool
    utf8_bytes: int


@lru_cache(maxsize=4)
def _load_tiktoken_encoding(encoding_name: str):
    try:
        import tiktoken

        return tiktoken.get_encoding(encoding_name)
    except Exception:
        return None


def _resolve_encoding_spec(provider: str | None, model: str | None) -> tuple[str | None, float, bool, str]:
    """Return `(encoding_name, safety_multiplier, exact, method_label)`."""
    p = (provider or "").strip().lower()
    m = (model or "").strip().lower()

    is_openai_exact = p in {"openai", "azure_openai", "azure-openai"} or (
        p not in {"fixture", "synthetic", ""}
        and (m.startswith(("gpt-", "o1-", "o3-", "o4-", "chatgpt-")) or m in {"o1", "o3", "o4"})
    )
    if is_openai_exact:
        if m.startswith(("gpt-3.5", "gpt-4-0", "gpt-4-1106", "gpt-4-turbo")) or m == "gpt-4":
            return "cl100k_base", 1.0, True, "tiktoken:cl100k_base"
        return "o200k_base", 1.0, True, "tiktoken:o200k_base"

    if p in {"deepseek", "qwen", "dashscope", "aliyun", "tongyi", "gemini", "google", "anthropic", "claude", "zhipu", "glm"} or m.startswith(
        ("deepseek-", "qwen", "qwq", "gemini-", "claude-", "glm-")
    ):
        return "o200k_base", 1.08, False, "bpe_proxy:o200k_base_x1.08_not_actual_tokens"

    return "o200k_base", 1.12, False, "bpe_proxy:o200k_base_x1.12_not_actual_tokens"


def _subword_heuristic_raw(text: str) -> int:
    """Deterministic offline fallback when tiktoken BPE ranks are unavailable.

    Unlike `len(text.encode('utf-8'))`, CJK characters are weighted ~0.85 token/char
    instead of 3 tokens/char, while every standalone punctuation/operator/symbol counts
    as 1 full token so dense code never under-counts.
    """
    if not text:
        return 0
    cjk_chars = 0
    ascii_alnum_tokens = 0
    symbol_or_other = 0
    pos = 0
    n = len(text)
    while pos < n:
        match = _ASCII_RUN.match(text, pos)
        if match:
            span = match.end() - pos
            ascii_alnum_tokens += max(1, (span + 3) // 4)
            pos = match.end()
            continue
        ch = text[pos]
        cp = ord(ch)
        if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF:
            cjk_chars += 1
        elif ch in (" ", "\t"):
            # Single spaces usually merge into adjacent BPE tokens; runs of spaces cost ~1 per 4.
            run_end = pos + 1
            while run_end < n and text[run_end] == ch:
                run_end += 1
            symbol_or_other += max(0, (run_end - pos) // 4)
            pos = run_end
            continue
        else:
            symbol_or_other += 1
        pos += 1
    return math.ceil(cjk_chars * 0.85) + ascii_alnum_tokens + symbol_or_other


class TokenCounter:
    """Unified model-aware token estimator and billing reservation ceiling calculator."""

    def count_text(
        self,
        text: str,
        *,
        provider: str | None = None,
        model: str | None = None,
    ) -> TokenEstimate:
        if not text:
            _, _, exact, method = _resolve_encoding_spec(provider, model)
            if _load_tiktoken_encoding("o200k_base") is None:
                return TokenEstimate(0, "calibrated_subword_x1.15_not_actual_tokens", False, 0)
            return TokenEstimate(0, method, exact, 0)

        utf8_bytes = len(text.encode("utf-8"))
        enc_name, multiplier, exact, method = _resolve_encoding_spec(provider, model)
        enc = _load_tiktoken_encoding(enc_name) if enc_name else None
        if enc is not None:
            raw_count = len(enc.encode(text, disallowed_special=()))
            scaled = raw_count if exact else math.ceil(raw_count * multiplier)
            return TokenEstimate(tokens=scaled, method=method, exact=exact, utf8_bytes=utf8_bytes)

        raw_heuristic = _subword_heuristic_raw(text)
        return TokenEstimate(
            tokens=math.ceil(raw_heuristic * 1.15),
            method="calibrated_subword_x1.15_not_actual_tokens",
            exact=False,
            utf8_bytes=utf8_bytes,
        )

    def count_messages(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        tools: Sequence[Mapping[str, Any]] | None = None,
        provider: str | None = None,
        model: str | None = None,
    ) -> TokenEstimate:
        """Count tokens across a multi-turn OpenAI-compatible `messages` sequence + `tools`."""
        enc_name, multiplier, exact, method = _resolve_encoding_spec(provider, model)
        enc = _load_tiktoken_encoding(enc_name) if enc_name else None
        use_tiktoken = enc is not None
        if not use_tiktoken:
            method = "calibrated_subword_x1.15_not_actual_tokens"
            exact = False
            multiplier = 1.15

        def raw_tokens(s: str) -> int:
            if not s:
                return 0
            return len(enc.encode(s, disallowed_special=())) if use_tiktoken else _subword_heuristic_raw(s)

        raw_total = 3  # Assistant reply priming (<|start|>assistant<|message|>)
        utf8_total = 0
        for msg in messages:
            raw_total += 4  # Per-message role/delimiter framing (<|start|>{role}\n...\n<|end|>)
            content = msg.get("content")
            if isinstance(content, str) and content:
                utf8_total += len(content.encode("utf-8"))
                raw_total += raw_tokens(content)
            for field_name, extra_framing in (("name", 2), ("tool_call_id", 3)):
                val = msg.get(field_name)
                if isinstance(val, str) and val:
                    utf8_total += len(val.encode("utf-8"))
                    raw_total += extra_framing + raw_tokens(val)
            tool_calls = msg.get("tool_calls")
            if tool_calls:
                serialized_calls = json.dumps(tool_calls, ensure_ascii=False, separators=(",", ":"))
                utf8_total += len(serialized_calls.encode("utf-8"))
                raw_total += 8 * len(tool_calls) + raw_tokens(serialized_calls)

        if tools:
            serialized_tools = json.dumps(list(tools), ensure_ascii=False, separators=(",", ":"))
            utf8_total += len(serialized_tools.encode("utf-8"))
            raw_total += 16 + raw_tokens(serialized_tools)

        final_tokens = raw_total if exact else math.ceil(raw_total * multiplier)
        return TokenEstimate(tokens=final_tokens, method=method, exact=exact, utf8_bytes=utf8_total)

    def billing_ceiling(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        tools: Sequence[Mapping[str, Any]] | None = None,
        provider: str | None = None,
        model: str | None = None,
    ) -> int:
        """Conservative token ceiling for pre-network billing admission (`private_model_billing`).

        Combines exact/proxy BPE token count (with 15% safety margin + 64 template reserve)
        and the legacy UTF-8 byte wire bound (`body_bytes + 384 + ...`), taking `max(...)`
        so neither high-message-count framing nor dense code/symbol tokenization can under-reserve.
        """
        body_bytes = 0
        for item in messages:
            content = item.get("content")
            if isinstance(content, str):
                body_bytes += len(content.encode("utf-8"))
            for key in ("name", "tool_call_id"):
                val = item.get(key)
                if isinstance(val, str):
                    body_bytes += len(val.encode("utf-8"))
            if item.get("tool_calls"):
                body_bytes += len(json.dumps(item["tool_calls"], ensure_ascii=False).encode("utf-8"))
        extra_framing = 16 * max(0, len(messages) - 2)
        tool_bytes = (len(json.dumps(list(tools), ensure_ascii=False).encode("utf-8")) + 128) if tools else 0
        utf8_wire_ceiling = body_bytes + 384 + extra_framing + tool_bytes

        est = self.count_messages(messages, tools=tools, provider=provider, model=model)
        bpe_safety_ceiling = math.ceil(est.tokens * 1.15) + 64
        return max(bpe_safety_ceiling, utf8_wire_ceiling)


DEFAULT_TOKEN_COUNTER = TokenCounter()
