"""HTTP API 错误目录转发层（真实定义位于 `app.platform.errors`）。"""
from app.platform.errors import (
    CONTEXT_LENGTH_MARKERS,
    ERROR_CATALOG,
    ErrorActionSpec,
    ErrorSpec,
    LocalizedText,
    StructuredHttpError,
    build_error_object,
    classify_llm_error,
    parse_upstream_error_body,
    sanitize_upstream_text,
    summarize_validation_errors,
)

__all__ = [
    "CONTEXT_LENGTH_MARKERS",
    "ERROR_CATALOG",
    "ErrorActionSpec",
    "ErrorSpec",
    "LocalizedText",
    "StructuredHttpError",
    "build_error_object",
    "classify_llm_error",
    "parse_upstream_error_body",
    "sanitize_upstream_text",
    "summarize_validation_errors",
]
