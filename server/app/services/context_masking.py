"""Tool output budget enforcement and multi-turn Observation Masking (B8).

Prevents Context Rot in multi-step ReAct loops (Wave 3 B1):
1. `bound_tool_output`: enforces deterministic line and character limits on raw tool
   outputs while retaining head/tail context and exact `source_id` / `path:start-end`
   provenance anchors so the agent can request a narrower slice if needed.
2. `ObservationMasker`: folds stale `role="tool"` observations older than the most
   recent `keep_recent_rounds` (`t - 2`) into compact citation-preserving placeholders
   without mutating caller inputs or breaking `assistant.tool_calls` <-> `tool.tool_call_id`
   wire pairing required by OpenAI/DeepSeek/Anthropic APIs.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

_REF_HINT_RE = re.compile(
    r"(?:source_id|claim_id|question_id|path|ref)\s*[\"':=]\s*[\"'`]?([A-Za-z0-9_./:#-]+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ToolOutputBudget:
    max_chars: int = 6_000
    max_lines: int = 160
    head_lines: int = 100
    tail_lines: int = 40


DEFAULT_TOOL_BUDGET = ToolOutputBudget()


@dataclass(frozen=True)
class BoundedObservation:
    content: str
    truncated: bool
    original_chars: int
    original_lines: int
    ref: str | None = None


def format_provenance_ref(
    *,
    source_id: str | None = None,
    path: str | None = None,
    start_line: int | None = None,
    end_line: int | None = None,
) -> str | None:
    parts: list[str] = []
    if source_id:
        parts.append(f"source_id={source_id}")
    if path:
        if start_line is not None and end_line is not None:
            parts.append(f"{path}#L{start_line}-L{end_line}")
        elif start_line is not None:
            parts.append(f"{path}#L{start_line}")
        else:
            parts.append(path)
    return " ".join(parts) if parts else None


def bound_tool_output(
    raw_text: str,
    *,
    source_id: str | None = None,
    path: str | None = None,
    start_line: int | None = None,
    end_line: int | None = None,
    budget: ToolOutputBudget = DEFAULT_TOOL_BUDGET,
) -> BoundedObservation:
    """Bound a raw tool observation by line count and character count while preserving provenance."""
    text = raw_text if isinstance(raw_text, str) else str(raw_text)
    orig_chars = len(text)
    lines = text.splitlines()
    orig_lines = len(lines)
    ref = format_provenance_ref(source_id=source_id, path=path, start_line=start_line, end_line=end_line)

    truncated = False
    working = text
    omitted_lines = 0
    if orig_lines > budget.max_lines and (budget.head_lines + budget.tail_lines) < orig_lines:
        head = "\n".join(lines[: budget.head_lines])
        tail = "\n".join(lines[-budget.tail_lines :]) if budget.tail_lines > 0 else ""
        omitted_lines = orig_lines - budget.head_lines - max(0, budget.tail_lines)
        marker_ref = f"; ref={ref}" if ref else ""
        marker = (
            f"\n...[tool_output_truncated: omitted_lines={omitted_lines}{marker_ref}; "
            f"re-call tool with narrower line range to inspect]...\n"
        )
        working = f"{head}{marker}{tail}" if tail else f"{head}{marker}"
        truncated = True

    if len(working) > budget.max_chars:
        marker_ref = f"; ref={ref}" if ref else ""
        notice = (
            f"\n...[tool_output_truncated: original_chars={orig_chars}, original_lines={orig_lines}"
            f"{marker_ref}; narrow query or line range]...\n"
        )
        available = max(120, budget.max_chars - len(notice))
        head_chars = int(available * 0.7)
        tail_chars = max(0, available - head_chars)
        working = working[:head_chars] + notice + (working[-tail_chars:] if tail_chars else "")
        truncated = True

    return BoundedObservation(
        content=working,
        truncated=truncated,
        original_chars=orig_chars,
        original_lines=orig_lines,
        ref=ref,
    )


def _extract_anchor_refs(content: str, *, limit: int = 4) -> list[str]:
    seen: list[str] = []
    for match in _REF_HINT_RE.finditer(content):
        token = match.group(1).strip(".,;:")
        if token and token not in seen:
            seen.append(token[:80])
            if len(seen) >= limit:
                break
    return seen


@dataclass(frozen=True)
class ObservationMasker:
    """Folds stale `role='tool'` observations before round `total_rounds - keep_recent_rounds`."""

    keep_recent_rounds: int = 2
    fold_threshold_chars: int = 400
    preview_chars: int = 140

    def mask_messages(self, messages: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Return a new messages list with stale bulky tool outputs folded into compact placeholders."""
        copied = [dict(m) for m in messages]
        # Identify assistant(tool_calls) round boundaries.
        round_by_msg_index: dict[int, int] = {}
        tool_name_by_call_id: dict[str, str] = {}
        current_round = -1
        for idx, msg in enumerate(copied):
            role = msg.get("role")
            if role == "assistant" and msg.get("tool_calls"):
                current_round += 1
                for tc in msg.get("tool_calls") or ():
                    if isinstance(tc, Mapping):
                        tc_id = tc.get("id")
                        fn = tc.get("function")
                        fn_name = fn.get("name") if isinstance(fn, Mapping) else getattr(tc, "name", None)
                        if isinstance(tc_id, str) and isinstance(fn_name, str):
                            tool_name_by_call_id[tc_id] = fn_name
                    elif hasattr(tc, "id") and hasattr(tc, "name"):
                        tool_name_by_call_id[str(tc.id)] = str(tc.name)
            elif role == "tool":
                if current_round < 0:
                    current_round = 0
                round_by_msg_index[idx] = current_round

        total_rounds = current_round + 1
        if total_rounds <= self.keep_recent_rounds:
            return copied

        cutoff_round = total_rounds - self.keep_recent_rounds
        for idx, round_no in round_by_msg_index.items():
            if round_no >= cutoff_round:
                continue
            msg = copied[idx]
            content = msg.get("content")
            if not isinstance(content, str) or len(content) <= self.fold_threshold_chars:
                continue
            if content.startswith("[observation_masked "):
                continue
            tc_id = str(msg.get("tool_call_id") or "unknown")
            tool_name = str(msg.get("name") or tool_name_by_call_id.get(tc_id) or "tool")
            anchors = _extract_anchor_refs(content)
            anchor_str = ",".join(anchors) if anchors else "none"
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
            compact_preview = " ".join(content[: self.preview_chars].split())
            msg["content"] = (
                f"[observation_masked round={round_no + 1}/{total_rounds} tool={tool_name} "
                f"tool_call_id={tc_id} refs={anchor_str} original_chars={len(content)} sha256={digest}: "
                f'preview="{compact_preview}..." — re-invoke {tool_name} if exact lines are needed]'
            )
        return copied
