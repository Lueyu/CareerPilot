"""Agent 上下文窗口治理：离线精确分词器、工具输出预算折叠（Observation Masking）与不可信输入隔离信封。"""
from __future__ import annotations

__all__ = [
    "masking",
    "token_counter",
    "untrusted_envelope",
]
