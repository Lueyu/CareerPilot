"""AI 可观测性底座：OpenTelemetry GenAI Span 追踪、Prometheus 指标、四层脱敏诊断、告警与开发遥测分析。"""

__all__ = [
    "BATTLE_SPAN_NAMES",
    "alerts",
    "analytics",
    "diagnostics",
    "http_middleware",
    "metrics",
    "push_trace_otlp_http",
    "tracing",
]


def __getattr__(name: str):
    if name in ("BATTLE_SPAN_NAMES", "push_trace_otlp_http"):
        from app.ai.telemetry import tracing

        return getattr(tracing, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
