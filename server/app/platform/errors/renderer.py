"""结构化 HTTP 错误异常、上游 LLM 错误分类器与 F7 脱敏渲染器。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from typing import Any

from fastapi import HTTPException

from app.platform.errors.catalog_a import ERROR_CATALOG_A
from app.platform.errors.catalog_b import ERROR_CATALOG_B
from app.platform.errors.types import (
    _AIZA_KEY_RE,
    _BEARER_RE,
    _CTRL_RE,
    _HTML_TAG_RE,
    _KV_SECRET_RE,
    _LOCAL_DETAIL_KEYS,
    _PUBLIC_DETAIL_KEYS,
    _SK_KEY_RE,
    _URL_USERINFO_RE,
    _WHITESPACE_RE,
    _ZHIPU_KEY_RE,
    ErrorSpec,
)

ERROR_CATALOG: dict[str, ErrorSpec] = {**ERROR_CATALOG_A, **ERROR_CATALOG_B}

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
    if effective_stream_error and effective_stream_error.lower() == "output_truncated":
        return "LLM_OUTPUT_TRUNCATED", ctx, retry_after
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
