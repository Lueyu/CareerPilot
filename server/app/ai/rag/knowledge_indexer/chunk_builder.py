"""版面感知 Small-to-Big 父子切块构建器（标题栈面包屑、表格完整性保留、代码块切分与重叠滑窗）。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from app.ai.rag.knowledge_indexer.tokenizer import (
    _HEADING_RE,
    _LOCATOR_RE,
    _SENTENCE_SPLIT_RE,
    _TABLE_SEP_RE,
    tokenize_for_bm25,
)

@dataclass(slots=True)
class ParentChunkSpec:
    parent_index: int
    section_path: str
    locator_label: str
    body_markdown: str
    char_count: int


@dataclass(slots=True)
class ChildChunkSpec:
    chunk_index: int
    parent_index: int
    locator_label: str
    contextual_header: str
    title: str
    raw_body: str
    chunk_text: str
    content_sha256: str
    doc_len: int
    token_freq: dict[str, int]
    segmented_tokens: str


@dataclass(slots=True)
class _SemanticBlock:
    kind: str  # "prose" | "code" | "table"
    section_path: str
    locator_label: str
    text: str
    table_header: str = ""
    table_rows: list[str] | None = None


def _parse_markdown_blocks(doc_title: str, markdown_text: str) -> list[_SemanticBlock]:
    lines = (markdown_text or "").replace("\r\n", "\n").replace("\r", "\n").splitlines()
    headings: dict[int, str] = {}
    current_loc = ""
    blocks: list[_SemanticBlock] = []

    i = 0
    n = len(lines)

    def _current_section() -> str:
        parts = [headings[lv] for lv in sorted(headings) if headings.get(lv)]
        return " > ".join(parts) if parts else doc_title

    while i < n:
        line = lines[i]
        stripped = line.strip()

        loc_m = _LOCATOR_RE.search(stripped)
        if loc_m:
            current_loc = loc_m.group(1).strip()
            remainder = _LOCATOR_RE.sub("", line).strip()
            if not remainder:
                i += 1
                continue
            line = remainder
            stripped = remainder

        if not stripped:
            i += 1
            continue

        # 1. Fenced code block (` ``` ` or ` ~~~ `)
        if stripped.startswith(("```", "~~~")):
            fence_marker = stripped[:3]
            code_lines = [line]
            i += 1
            while i < n:
                code_lines.append(lines[i])
                if lines[i].strip().startswith(fence_marker):
                    i += 1
                    break
                i += 1
            blocks.append(
                _SemanticBlock(
                    kind="code",
                    section_path=_current_section(),
                    locator_label=current_loc,
                    text="\n".join(code_lines).strip(),
                )
            )
            continue

        # 2. Heading line
        h_m = _HEADING_RE.match(stripped)
        if h_m:
            lvl = len(h_m.group(1))
            h_title = _LOCATOR_RE.sub("", h_m.group(2)).strip()
            headings[lvl] = h_title
            for deeper in [k for k in list(headings) if k > lvl]:
                del headings[deeper]
            i += 1
            continue

        # 3. GFM Markdown table (`| col | col |` followed by `| --- | --- |`)
        if "|" in stripped and (i + 1) < n and _TABLE_SEP_RE.match(lines[i + 1].strip()):
            header_two_lines = f"{lines[i].strip()}\n{lines[i + 1].strip()}"
            data_rows: list[str] = []
            i += 2
            while i < n:
                row_cand = lines[i].strip()
                if not row_cand or _LOCATOR_RE.search(row_cand) or "|" not in row_cand or _HEADING_RE.match(row_cand):
                    break
                data_rows.append(row_cand)
                i += 1
            full_tbl = header_two_lines + ("\n" + "\n".join(data_rows) if data_rows else "")
            blocks.append(
                _SemanticBlock(
                    kind="table",
                    section_path=_current_section(),
                    locator_label=current_loc,
                    text=full_tbl,
                    table_header=header_two_lines,
                    table_rows=data_rows,
                )
            )
            continue

        # 4. Regular prose paragraph
        para_lines = [line]
        i += 1
        while i < n:
            nxt = lines[i]
            nxt_s = nxt.strip()
            if (
                not nxt_s
                or _LOCATOR_RE.search(nxt_s)
                or nxt_s.startswith(("```", "~~~"))
                or _HEADING_RE.match(nxt_s)
                or ("|" in nxt_s and (i + 1) < n and _TABLE_SEP_RE.match(lines[i + 1].strip()))
            ):
                break
            para_lines.append(nxt)
            i += 1
        para_txt = _LOCATOR_RE.sub("", "\n".join(para_lines)).strip()
        if para_txt:
            blocks.append(
                _SemanticBlock(
                    kind="prose",
                    section_path=_current_section(),
                    locator_label=current_loc,
                    text=para_txt,
                )
            )

    return blocks


def _split_oversized_table(header: str, rows: list[str], max_chars: int) -> list[str]:
    if not rows:
        return [header]
    slices: list[str] = []
    cur_rows: list[str] = []
    cur_len = len(header)
    for row in rows:
        projected = cur_len + 1 + len(row)
        if cur_rows and projected > max_chars:
            slices.append(header + "\n" + "\n".join(cur_rows))
            cur_rows = [row]
            cur_len = len(header) + 1 + len(row)
        else:
            cur_rows.append(row)
            cur_len = projected
    if cur_rows:
        slices.append(header + "\n" + "\n".join(cur_rows))
    return slices


def _split_prose_with_overlap(text_body: str, *, target_chars: int = 310, overlap_chars: int = 50) -> list[str]:
    clean = text_body.strip()
    if not clean:
        return []
    if len(clean) <= target_chars + 40:
        return [clean]

    raw_units = [u.strip() for u in _SENTENCE_SPLIT_RE.split(clean) if u.strip()]
    units: list[str] = []
    for u in raw_units:
        if len(u) <= target_chars:
            units.append(u)
        else:
            # Further split long run-on units on commas/semicolons or fixed step
            sub_parts = [s.strip() for s in re.split(r"(?<=[，；,;])\s*", u) if s.strip()]
            buf = ""
            for sp in sub_parts:
                if len(buf) + len(sp) <= target_chars:
                    buf = f"{buf}{sp}" if not buf else f"{buf} {sp}"
                else:
                    if buf:
                        units.append(buf)
                    if len(sp) <= target_chars:
                        buf = sp
                    else:
                        for off in range(0, len(sp), target_chars - overlap_chars):
                            units.append(sp[off : off + target_chars])
                        buf = ""
            if buf:
                units.append(buf)

    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0

    for unit in units:
        sep_len = 1 if cur else 0
        if cur and (cur_len + sep_len + len(unit)) > target_chars:
            joined = " ".join(cur).strip()
            chunks.append(joined)
            # Build ~15% sentence-boundary overlap seed for next child chunk
            carry: list[str] = []
            carry_len = 0
            for prev_u in reversed(cur):
                if carry and (carry_len + len(prev_u)) > overlap_chars * 2:
                    break
                carry.insert(0, prev_u)
                carry_len += len(prev_u)
                if carry_len >= overlap_chars:
                    break
            if not carry and joined:
                carry = [joined[-overlap_chars:]]
                carry_len = len(carry[0])
            cur = carry + [unit]
            cur_len = sum(len(x) for x in cur) + max(0, len(cur) - 1)
        else:
            cur.append(unit)
            cur_len += sep_len + len(unit)

    if cur:
        tail = " ".join(cur).strip()
        if tail and (not chunks or tail != chunks[-1]):
            chunks.append(tail)
    return chunks


def _split_code_block(code_text: str, max_chars: int) -> list[str]:
    if len(code_text) <= max_chars:
        return [code_text]
    lines = code_text.splitlines()
    first = lines[0] if lines and lines[0].strip().startswith(("```", "~~~")) else "```"
    closing = "~~~" if first.startswith("~~~") else "```"
    body_lines = lines[1:-1] if (len(lines) >= 2 and lines[-1].strip().startswith(("```", "~~~"))) else lines[1:]
    out: list[str] = []
    cur: list[str] = []
    cur_len = len(first) + len(closing) + 2
    for ln in body_lines:
        if cur and (cur_len + len(ln) + 1) > max_chars:
            out.append(first + "\n" + "\n".join(cur) + "\n" + closing)
            cur = [ln]
            cur_len = len(first) + len(closing) + len(ln) + 3
        else:
            cur.append(ln)
            cur_len += len(ln) + 1
    if cur:
        out.append(first + "\n" + "\n".join(cur) + "\n" + closing)
    return out


def build_small_to_big_chunks(
    *,
    doc_title: str,
    markdown_text: str,
    parent_target_chars: int = 1500,
    child_target_chars: int = 310,
    child_overlap_chars: int = 50,
) -> tuple[list[ParentChunkSpec], list[ChildChunkSpec]]:
    """Build Small-to-Big `(parents, children)` preserving code fences, repeating split table headers, and overlapping sentences."""
    clean_title = (doc_title or "未命名资料").strip()
    blocks = _parse_markdown_blocks(clean_title, markdown_text)
    if not blocks:
        return [], []

    # Step 1: Normalize blocks that individually exceed `parent_target_chars`
    expanded_blocks: list[_SemanticBlock] = []
    for blk in blocks:
        if blk.kind == "table" and len(blk.text) > parent_target_chars:
            for tbl_slice in _split_oversized_table(blk.table_header, blk.table_rows or [], parent_target_chars):
                slice_lines = tbl_slice.splitlines()
                expanded_blocks.append(
                    _SemanticBlock(
                        kind="table",
                        section_path=blk.section_path,
                        locator_label=blk.locator_label,
                        text=tbl_slice,
                        table_header=blk.table_header,
                        table_rows=slice_lines[2:],
                    )
                )
        elif blk.kind == "code" and len(blk.text) > parent_target_chars:
            for code_slice in _split_code_block(blk.text, parent_target_chars):
                expanded_blocks.append(
                    _SemanticBlock(
                        kind="code",
                        section_path=blk.section_path,
                        locator_label=blk.locator_label,
                        text=code_slice,
                    )
                )
        elif blk.kind == "prose" and len(blk.text) > parent_target_chars:
            for prose_slice in _split_prose_with_overlap(
                blk.text, target_chars=parent_target_chars - 120, overlap_chars=80
            ):
                expanded_blocks.append(
                    _SemanticBlock(
                        kind="prose",
                        section_path=blk.section_path,
                        locator_label=blk.locator_label,
                        text=prose_slice,
                    )
                )
        else:
            expanded_blocks.append(blk)

    # Step 2: Group contiguous blocks sharing `(section_path, locator_label)` into Parent chunks (1,200-1,800 chars)
    parent_groups: list[list[_SemanticBlock]] = []
    cur_group: list[_SemanticBlock] = []
    cur_chars = 0

    for blk in expanded_blocks:
        same_ctx = (
            not cur_group
            or (
                cur_group[-1].section_path == blk.section_path
                and (not blk.locator_label or cur_group[-1].locator_label == blk.locator_label)
            )
        )
        projected = cur_chars + (2 if cur_group else 0) + len(blk.text)
        if cur_group and (not same_ctx or projected > parent_target_chars):
            parent_groups.append(cur_group)
            cur_group = [blk]
            cur_chars = len(blk.text)
        else:
            cur_group.append(blk)
            cur_chars = projected
    if cur_group:
        parent_groups.append(cur_group)

    parents: list[ParentChunkSpec] = []
    children: list[ChildChunkSpec] = []

    for p_idx, grp in enumerate(parent_groups):
        sec_path = grp[0].section_path or clean_title
        loc_label = next((b.locator_label for b in grp if b.locator_label), "")
        sec_leaf = sec_path.split(" > ")[-1] if sec_path else clean_title
        body_parts = [b.text for b in grp]
        parent_md = f"### {sec_leaf}\n\n" + "\n\n".join(body_parts) if sec_leaf != clean_title else "\n\n".join(body_parts)
        parents.append(
            ParentChunkSpec(
                parent_index=p_idx,
                section_path=sec_path,
                locator_label=loc_label,
                body_markdown=parent_md,
                char_count=len(parent_md),
            )
        )

        ctx_bits = [f"文档: {clean_title}"]
        if loc_label:
            ctx_bits.append(f"位置: {loc_label}")
        if sec_path and sec_path != clean_title:
            ctx_bits.append(f"章节: {sec_path}")
        ctx_header = "[" + " | ".join(ctx_bits) + "]"

        # Carve fine-grained Child chunks inside this Parent
        raw_child_bodies: list[tuple[str, str]] = []  # (locator, body)
        prose_acc: list[str] = []
        prose_loc = loc_label

        def _flush_prose_acc() -> None:
            nonlocal prose_acc
            if not prose_acc:
                return
            joined_prose = "\n\n".join(prose_acc)
            for piece in _split_prose_with_overlap(
                joined_prose, target_chars=child_target_chars, overlap_chars=child_overlap_chars
            ):
                raw_child_bodies.append((prose_loc, piece))
            prose_acc = []

        for blk in grp:
            b_loc = blk.locator_label or loc_label
            if blk.kind == "table":
                _flush_prose_acc()
                for tbl_child in _split_oversized_table(
                    blk.table_header, blk.table_rows or [], max(child_target_chars + 80, len(blk.table_header) + 120)
                ):
                    raw_child_bodies.append((b_loc, tbl_child))
            elif blk.kind == "code":
                _flush_prose_acc()
                for code_child in _split_code_block(blk.text, child_target_chars + 120):
                    raw_child_bodies.append((b_loc, code_child))
            else:
                prose_loc = b_loc
                prose_acc.append(blk.text)

        _flush_prose_acc()

        for c_loc, raw_body in raw_child_bodies:
            c_idx = len(children)
            full_chunk_text = f"{ctx_header}\n{raw_body}"
            sha = hashlib.sha256(full_chunk_text.encode("utf-8")).hexdigest()
            d_len, t_freq, seg_toks = tokenize_for_bm25(f"{clean_title} {sec_path} {raw_body}")
            children.append(
                ChildChunkSpec(
                    chunk_index=c_idx,
                    parent_index=p_idx,
                    locator_label=c_loc,
                    contextual_header=ctx_header,
                    title=f"{clean_title} — {sec_leaf}" if sec_leaf != clean_title else clean_title,
                    raw_body=raw_body,
                    chunk_text=full_chunk_text,
                    content_sha256=sha,
                    doc_len=d_len,
                    token_freq=t_freq,
                    segmented_tokens=seg_toks,
                )
            )

    return parents, children
