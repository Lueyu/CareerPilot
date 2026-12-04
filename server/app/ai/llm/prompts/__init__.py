"""统一 Prompt 与工具 Schema 指纹注册表（D4）。"""
from app.ai.llm.prompts.fingerprint import (
    LOCALES,
    MANIFEST_SCHEMA_VERSION,
    canonical_sha256,
    messages_system_sha256,
    tools_schema_sha256,
)
from app.ai.llm.prompts.registry import (
    PROMPT_REGISTRY,
    PromptBundleSpec,
    PromptCallFingerprint,
    PromptRegistry,
    _cli,
    diff_manifests,
    resolve_call_fingerprint,
)

__all__ = [
    "LOCALES",
    "MANIFEST_SCHEMA_VERSION",
    "PROMPT_REGISTRY",
    "PromptBundleSpec",
    "PromptCallFingerprint",
    "PromptRegistry",
    "_cli",
    "canonical_sha256",
    "diff_manifests",
    "messages_system_sha256",
    "resolve_call_fingerprint",
    "tools_schema_sha256"
]
