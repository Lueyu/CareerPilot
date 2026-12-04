"""平台统一错误目录、上游模型错误分类与 F7 安全脱敏渲染底座。"""
from app.platform.errors.renderer import (
    CONTEXT_LENGTH_MARKERS,
    ERROR_CATALOG,
    StructuredHttpError,
    build_error_object,
    classify_llm_error,
    parse_upstream_error_body,
    sanitize_upstream_text,
    summarize_validation_errors,
)
from app.platform.errors.types import ErrorActionSpec, ErrorSpec, LocalizedText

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
    "summarize_validation_errors"
]
