"""保持行号不变的密钥脱敏过滤器与安全上游响应头解析器。"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import re

def _redacted_lines(match: re.Match) -> str:
    return "[REDACTED]" + "\n" * match.group(0).count("\n")


def redact_source(text: str) -> str:
    """Best-effort credential filtering that preserves source line numbering."""
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----",
                  _redacted_lines, text, flags=re.S)
    text = re.sub(r"(?i)\b(?:sk-[a-z0-9_-]{16,}|gh[pousr]_[a-z0-9]{16,}|github_pat_[a-z0-9_]{16,}|AKIA[A-Z0-9]{16})\b", "[REDACTED]", text)
    text = re.sub(r"(?i)([a-z][a-z0-9+.-]*://)[^\s/'\"]+:[^\s/@'\"]+@", r"\1[REDACTED]@", text)
    # Includes common config assignments and JSON/YAML header values. Preserve
    # the key and line, but not the value. Calls to getenv remain understandable
    # elsewhere in the source; no secret value is needed for architecture review.
    text = re.sub(
        r'''(?im)(["']?(?:[\w-]*(?:api[_-]?key|access[_-]?key|client[_-]?secret|secret[_-]?key|password|passwd|token|authorization)[\w-]*)["']?\s*(?::[^=\n]{0,30})?\s*[:=]\s*)([^\n]+)''',
        lambda m: m.group(1) + '"[REDACTED]"', text,
    )
    return text


def redact_value(value):
    """Sanitize string values without running source regexes over JSON syntax."""
    if isinstance(value, str):
        return redact_source(value)
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, dict):
        return {key: "[REDACTED]" if re.search(r"(?i)(api[_-]?key|access[_-]?key|client[_-]?secret|secret[_-]?key|password|passwd|token|authorization)", str(key))
                else redact_value(item) for key, item in value.items()}
    return value



def safe_request_id(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', value) and redact_source(value) == value else None


def retry_seconds(value):
    if not value:
        return None
    try:
        return max(0, min(86400, int(value)))
    except (ValueError, TypeError):
        try:
            return max(0, min(86400, int((parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())))
        except (ValueError, TypeError, OverflowError):
            return None

