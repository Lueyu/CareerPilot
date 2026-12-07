"""DeepSeek DSML XML markup sanitization & incremental SSE stream filter."""
from __future__ import annotations

import re

__all__ = [
    "DsmlStreamFilter",
    "strip_dsml_markup",
]

_DSML_NAMED_BLOCK_RE = re.compile(
    r"<[｜|]+DSML[｜|]+([^\s>/]+)[^>]*>[\s\S]*?</[｜|]+DSML[｜|]+\1\s*>"
)
_DSML_PAIRED_BLOCK_RE = re.compile(
    r"<[｜|]+DSML[｜|]+[^>]*>[\s\S]*?</[｜|]+DSML[｜|]+[^>]*>"
)
_DSML_SELF_CLOSING_RE = re.compile(r"<[｜|]+DSML[｜|]+[^>]*/>")
_DSML_UNCLOSED_TAIL_RE = re.compile(r"<[｜|]+DSML[｜|]+[\s\S]*$")
_DSML_STRAY_TAG_RE = re.compile(r"</?[｜|]+DSML[｜|]+[^>]*>")
_DSML_OPEN_RE = re.compile(r"^<([｜|]+DSML[｜|]+)([^\s>/]*)([^>]*)>")
_DSML_CLOSE_RE = re.compile(r"^</([｜|]+DSML[｜|]+)([^\s>]*)\s*>")
_DSML_PARTIAL_HEADER_RE = re.compile(r"^</?[｜|]+DSML[｜|]+")
_MULTI_BLANK_LINE_RE = re.compile(r"\n{3,}")


def strip_dsml_markup(text: str) -> tuple[str, bool]:
    """Strip DeepSeek DSML XML markup (`<｜DSML｜...>`, `<||DSML||...>`, `<|DSML|...>`).

    Returns `(cleaned_text, dsml_stripped)`. Preserves non-DSML text verbatim.
    """
    if not text or "DSML" not in text:
        return text, False
    cleaned = text
    stripped = False
    for pattern in (
        _DSML_NAMED_BLOCK_RE,
        _DSML_PAIRED_BLOCK_RE,
        _DSML_SELF_CLOSING_RE,
        _DSML_UNCLOSED_TAIL_RE,
        _DSML_STRAY_TAG_RE,
    ):
        cleaned, count = pattern.subn("", cleaned)
        if count > 0:
            stripped = True
    if not stripped:
        return text, False
    cleaned = _MULTI_BLANK_LINE_RE.sub("\n\n", cleaned).strip()
    return cleaned, True


def _is_potential_dsml_prefix(buf: str) -> bool:
    if buf in ("<", "</"):
        return True
    rest = buf[2:] if buf.startswith("</") else buf[1:]
    idx = 0
    length = len(rest)
    while idx < length and rest[idx] in ("｜", "|"):
        idx += 1
    if idx == 0:
        return False
    after_pipes = rest[idx:]
    if not after_pipes:
        return True
    if "DSML".startswith(after_pipes):
        return True
    if after_pipes.startswith("DSML"):
        after_dsml = after_pipes[4:]
        if not after_dsml:
            return True
        if after_dsml[0] in ("｜", "|"):
            return ">" not in after_dsml
    return False


class DsmlStreamFilter:
    """Incremental SSE delta filter that suppresses DSML tags and buffered prefixes."""

    def __init__(self) -> None:
        self._buf = ""
        self._tag_stack: list[str] = []
        self._stripped = False

    @property
    def stripped(self) -> bool:
        return self._stripped

    def reset(self) -> None:
        self._buf = ""
        self._tag_stack.clear()

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buf += chunk
        out: list[str] = []
        while self._buf:
            if not self._tag_stack:
                lt = self._buf.find("<")
                if lt < 0:
                    out.append(self._buf)
                    self._buf = ""
                    break
                if lt > 0:
                    out.append(self._buf[:lt])
                    self._buf = self._buf[lt:]
                m_open = _DSML_OPEN_RE.match(self._buf)
                if m_open is not None:
                    self._stripped = True
                    tag_name = m_open.group(2)
                    attrs = m_open.group(3)
                    if not attrs.rstrip().endswith("/"):
                        self._tag_stack.append(tag_name)
                    self._buf = self._buf[m_open.end():]
                    continue
                m_close = _DSML_CLOSE_RE.match(self._buf)
                if m_close is not None:
                    self._stripped = True
                    self._buf = self._buf[m_close.end():]
                    continue
                if _is_potential_dsml_prefix(self._buf):
                    if len(self._buf) > 4096 and _DSML_PARTIAL_HEADER_RE.match(self._buf):
                        self._stripped = True
                        self._tag_stack.append("")
                        self._buf = ""
                    break
                out.append("<")
                self._buf = self._buf[1:]
            else:
                lt = self._buf.find("<")
                if lt < 0:
                    self._buf = ""
                    break
                if lt > 0:
                    self._buf = self._buf[lt:]
                m_close = _DSML_CLOSE_RE.match(self._buf)
                if m_close is not None:
                    tag_name = m_close.group(2)
                    if tag_name in self._tag_stack:
                        while self._tag_stack:
                            popped = self._tag_stack.pop()
                            if popped == tag_name:
                                break
                    elif not tag_name and self._tag_stack:
                        self._tag_stack.pop()
                    self._buf = self._buf[m_close.end():]
                    continue
                m_open = _DSML_OPEN_RE.match(self._buf)
                if m_open is not None:
                    tag_name = m_open.group(2)
                    attrs = m_open.group(3)
                    if not attrs.rstrip().endswith("/"):
                        self._tag_stack.append(tag_name)
                    self._buf = self._buf[m_open.end():]
                    continue
                if _is_potential_dsml_prefix(self._buf):
                    if len(self._buf) > 4096:
                        self._buf = ""
                    break
                self._buf = self._buf[1:]
        return "".join(out)

    def flush(self) -> str:
        if self._tag_stack:
            self._stripped = True
            self._tag_stack.clear()
            self._buf = ""
            return ""
        if not self._buf:
            return ""
        if _DSML_PARTIAL_HEADER_RE.match(self._buf):
            self._stripped = True
            self._buf = ""
            return ""
        tail = self._buf
        self._buf = ""
        return tail
