"""Agent 上下文窗口治理：离线精确分词器、3 层渐进式上下文装配、工具输出预算折叠（Observation Masking）与不可信输入隔离信封。"""
from __future__ import annotations

__all__ = [
    "PromptAssemblyResult",
    "assemble_progressive_context",
    "masking",
    "progressive_assembler",
    "token_counter",
    "untrusted_envelope",
]


def __getattr__(name: str):
    if name in ("PromptAssemblyResult", "assemble_progressive_context"):
        from app.ai.harness.context import progressive_assembler

        return getattr(progressive_assembler, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
