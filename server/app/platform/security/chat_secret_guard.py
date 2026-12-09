"""Chat ingress secret scrubbing guard: strip pasted API keys & PATs before DB persistence."""
from __future__ import annotations

import re
from dataclasses import dataclass

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z0-9 ]*PRIVATE KEY-----")),
    ("interviewbuddy_dev_token", re.compile(r"\bcp_dev_live_[A-Za-z0-9_-]{16,}\b")),
    ("github_pat", re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-|svcacct-|live-|test-)?[A-Za-z0-9_-]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "bearer_token",
        re.compile(r"(?i)\bBearer\s+(?:sk-|gh[pousr]_|github_pat_|AIza|cp_dev_live_)[A-Za-z0-9._-]{12,}\b"),
    ),
)

_SECRET_TO_CARD_KIND: dict[str, str] = {
    "github_pat": "github_pat",
    "google_api_key": "llm_provider",
    "anthropic_api_key": "llm_provider",
    "openai_api_key": "llm_provider",
    "bearer_token": "llm_provider",
    "interviewbuddy_dev_token": "guarded_dev_token",
}


@dataclass(frozen=True)
class SecretScrubResult:
    scrubbed_text: str
    detected_kinds: tuple[str, ...]
    redacted: bool
    suggested_card_kind: str | None = None


def scrub_chat_secrets(text: str) -> SecretScrubResult:
    """Detect and replace raw API keys/tokens in user chat text before any persistence or logging."""
    if not text:
        return SecretScrubResult(scrubbed_text=text, detected_kinds=(), redacted=False, suggested_card_kind=None)

    scrubbed = text
    detected: list[str] = []
    for kind, pattern in _SECRET_PATTERNS:
        if pattern.search(scrubbed):
            detected.append(kind)
            scrubbed = pattern.sub(f"[REDACTED_SECRET:{kind}]", scrubbed)

    if not detected:
        return SecretScrubResult(scrubbed_text=text, detected_kinds=(), redacted=False, suggested_card_kind=None)

    suggested = next((_SECRET_TO_CARD_KIND[k] for k in detected if k in _SECRET_TO_CARD_KIND), "llm_provider")
    return SecretScrubResult(
        scrubbed_text=scrubbed,
        detected_kinds=tuple(detected),
        redacted=True,
        suggested_card_kind=suggested,
    )
