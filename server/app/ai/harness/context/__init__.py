"""Agent 上下文窗口治理：离线精确分词器、3 层渐进式上下文装配、工具输出预算折叠（Observation Masking）与不可信输入隔离信封。"""
from app.ai.harness.context.progressive_assembler import (
    PromptAssemblyResult,
    assemble_progressive_context,
)

__all__ = [
    "PromptAssemblyResult",
    "assemble_progressive_context",
    "masking",
    "progressive_assembler",
    "token_counter",
    "untrusted_envelope",
]
