"""Prompt 与 OpenAI Tool Schema 确定性规范化 SHA-256 指纹计算（D4）。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
from typing import Any

MANIFEST_SCHEMA_VERSION = 1
LOCALES: tuple[str, ...] = ('zh-CN', 'en')

def _to_plain(obj: Any) -> Any:
    """Recursively convert mappings/sequences into plain JSON-serializable Python structures."""
    if isinstance(obj, Mapping):
        return {str(k): _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_plain(item) for item in obj]
    if isinstance(obj, (set, frozenset)):
        return sorted((_to_plain(item) for item in obj), key=lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False))
    return obj


def canonical_sha256(obj: Any) -> str:
    """Return deterministic SHA-256 hex digest of canonical JSON."""
    payload = json.dumps(_to_plain(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _extract_system_contents(messages: Sequence[Mapping[str, Any]] | None) -> list[str]:
    if not messages:
        return []
    out: list[str] = []
    for item in messages:
        if not isinstance(item, Mapping):
            continue
        if item.get("role") == "system":
            content = item.get("content")
            if isinstance(content, str):
                out.append(content)
    return out


def messages_system_sha256(messages: Sequence[Mapping[str, Any]] | None) -> str | None:
    """Hash ordered list of `content` strings for all `role == 'system'` messages (None if none)."""
    contents = _extract_system_contents(messages)
    if not contents:
        return None
    return canonical_sha256(contents)


def tools_schema_sha256(tools: Sequence[Mapping[str, Any]] | None) -> str | None:
    """Hash normalized OpenAI `tools` sequence (None if empty/None)."""
    if not tools:
        return None
    normalized = [_to_plain(t) for t in tools]
    if not normalized:
        return None
    return canonical_sha256(normalized)

