"""AST function/class-aligned line-numbered source chunking (pure stdlib)."""
from __future__ import annotations

import ast
from collections.abc import Callable, Sequence
import re
from typing import Any

_CODE_DEF_BOUNDARY_RE = re.compile(
    r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|class|interface|type|func|fn|struct|impl)\s+\w+",
)


def _ast_python_spans(content: str, total_lines: int) -> list[tuple[int, int, str]]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []
    raw_units: list[tuple[int, int, str]] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            start = min([node.lineno, *[d.lineno for d in node.decorator_list]])
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            if methods and (end - start) > 60:
                first_m_start = min([methods[0].lineno, *[d.lineno for d in methods[0].decorator_list]])
                if first_m_start > start:
                    raw_units.append((start, first_m_start - 1, f"class {node.name}"))
                for m_node in methods:
                    m_start = min([m_node.lineno, *[d.lineno for d in m_node.decorator_list]])
                    m_end = getattr(m_node, "end_lineno", m_node.lineno) or m_node.lineno
                    raw_units.append((m_start, m_end, f"class {node.name}.{m_node.name}"))
            else:
                raw_units.append((start, end, f"class {node.name}"))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = min([node.lineno, *[d.lineno for d in node.decorator_list]])
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            raw_units.append((start, end, f"def {node.name}"))
    if not raw_units:
        return []
    raw_units.sort(key=lambda item: (item[0], item[1]))
    covered: list[tuple[int, int, str]] = []
    cursor = 1
    for start, end, sym in raw_units:
        if start > cursor:
            covered.append((cursor, start - 1, "module_header"))
        covered.append((max(cursor, start), end, sym))
        cursor = max(cursor, end + 1)
    if cursor <= total_lines:
        covered.append((cursor, total_lines, "module_tail"))
    return covered


def _brace_language_spans(lines: Sequence[str]) -> list[tuple[int, int, str]]:
    starts: list[tuple[int, str]] = []
    for idx, line in enumerate(lines, start=1):
        m = _CODE_DEF_BOUNDARY_RE.match(line)
        if m:
            starts.append((idx, m.group(0).strip()[:60]))
    if not starts:
        return []
    spans: list[tuple[int, int, str]] = []
    if starts[0][0] > 1:
        spans.append((1, starts[0][0] - 1, "module_header"))
    for i, (st, sym) in enumerate(starts):
        end = (starts[i + 1][0] - 1) if i + 1 < len(starts) else len(lines)
        if end >= st:
            spans.append((st, end, sym))
    return spans


def chunk_source_line_ranges(
    path: str,
    content: str,
    *,
    limit: int = 8000,
    on_line_too_large: Callable[[int, str], None] | None = None,
) -> list[dict[str, Any]]:
    """Split source file into AST function/class-aligned line-numbered chunks within `limit` chars."""
    lines = content.splitlines()
    if not lines:
        return []
    formatted_lines: list[str] = []
    line_costs: list[int] = []
    for n, line in enumerate(lines, start=1):
        if len(line) + 20 > limit:
            if on_line_too_large is not None:
                on_line_too_large(n, line)
            raise ValueError(f"Line {n} exceeds source chunk limit {limit}")
        entry = f"{n}: {line}"
        formatted_lines.append(entry)
        line_costs.append(len(entry) + 1)

    spans: list[tuple[int, int, str]] = []
    if (path or "").endswith(".py"):
        spans = _ast_python_spans(content, len(lines))
    elif (path or "").endswith((".ts", ".tsx", ".js", ".jsx", ".go", ".rs")):
        spans = _brace_language_spans(lines)
    if not spans:
        spans = [(1, len(lines), "module")]

    chunks: list[dict[str, Any]] = []
    cur_start: int | None = None
    cur_end = 0
    cur_size = 0
    cur_symbols: list[str] = []

    def _flush() -> None:
        nonlocal cur_start, cur_end, cur_size, cur_symbols
        if cur_start is None or cur_end < cur_start:
            return
        chunks.append(
            {
                "start_line": cur_start,
                "end_line": cur_end,
                "content": "\n".join(formatted_lines[cur_start - 1 : cur_end]),
                "symbols": list(dict.fromkeys(cur_symbols)),
            }
        )
        cur_start = None
        cur_end = 0
        cur_size = 0
        cur_symbols = []

    for sp_start, sp_end, sym in spans:
        unit_cost = sum(line_costs[sp_start - 1 : sp_end])
        if unit_cost <= limit:
            if cur_start is not None and cur_size + unit_cost > limit:
                _flush()
            if cur_start is None:
                cur_start = sp_start
            cur_end = sp_end
            cur_size += unit_cost
            cur_symbols.append(sym)
        else:
            _flush()
            sub_start = sp_start
            sub_size = 0
            for ln in range(sp_start, sp_end + 1):
                c = line_costs[ln - 1]
                if ln > sub_start and sub_size + c > limit:
                    chunks.append(
                        {
                            "start_line": sub_start,
                            "end_line": ln - 1,
                            "content": "\n".join(formatted_lines[sub_start - 1 : ln - 1]),
                            "symbols": [sym],
                        }
                    )
                    sub_start = ln
                    sub_size = 0
                sub_size += c
            if sub_start <= sp_end:
                chunks.append(
                    {
                        "start_line": sub_start,
                        "end_line": sp_end,
                        "content": "\n".join(formatted_lines[sub_start - 1 : sp_end]),
                        "symbols": [sym],
                    }
                )
    _flush()
    return chunks
