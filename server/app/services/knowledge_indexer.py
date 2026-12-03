"""Small-to-Big Chunker, Exact Okapi BM25 DF Accounting & Lease-Fenced Async Knowledge Indexer."""
from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import logging
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

import jieba
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.models import (
    KnowledgeDocument,
    KnowledgeParentChunk,
    Question,
    SearchChunk,
    SearchTermDf,
    SearchWorkspaceStats,
)
from app.models.study_notes import StudyNote, StudyNoteVersion
from app.services.document_markdown import extract_outline_from_markdown
from app.services.document_policy import KNOWLEDGE_POLICY
from app.services.document_runner import parse_document_async
from app.services.rag_providers import get_embedding_provider

jieba.setLogLevel(logging.WARNING)
log = logging.getLogger(__name__)

_LOCATOR_RE = re.compile(r"<!--\s*cp:loc=([^\n>]+?)\s*-->")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")
_LATIN_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_./+=-]{1,63}|\d+(?:\.\d+)?(?:ms|s|mb|gb|kb|%)?", re.IGNORECASE)
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？.!?\n])\s+")

_STOP_TERMS = frozenset(
    {
        "的",
        "了",
        "在",
        "是",
        "我",
        "有",
        "和",
        "就",
        "不",
        "人",
        "都",
        "一",
        "一个",
        "上",
        "也",
        "很",
        "到",
        "说",
        "要",
        "去",
        "你",
        "会",
        "着",
        "没有",
        "看",
        "好",
        "自己",
        "这",
        "那",
        "与",
        "及",
        "或",
        "把",
        "被",
        "让",
        "给",
        "但",
        "而",
        "如果",
        "什么",
        "怎么",
        "如何",
        "为什么",
        "哪些",
        "请问",
        "帮我",
        "一下",
        "这个",
        "那个",
        "可以",
        "进行",
        "通过",
        "使用",
        "the",
        "and",
        "for",
        "with",
        "this",
        "that",
        "from",
        "into",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "what",
        "when",
        "where",
        "which",
        "how",
        "why",
    }
)

_ACTIVE_BG_TASKS: set[asyncio.Task[Any]] = set()
_WORKER_ID = f"kb-worker-{uuid4().hex[:8]}"
_LEASE_DURATION = timedelta(seconds=90)


def scope_key_for_workspace(workspace_id: int | None) -> str:
    return f"ws:{workspace_id}" if workspace_id is not None else "public"


def _sanitize_tsvector_token(tok: str) -> str:
    clean = re.sub(r"[\s'\\:\x00|&!()*<>]+", "", tok.casefold()).strip()
    return clean[:96]


def tokenize_for_bm25(text_input: str) -> tuple[int, dict[str, int], str]:
    """Segment Chinese + technical identifiers into `(doc_len, token_freq, segmented_tokens)`."""
    src = (text_input or "").strip()
    if not src:
        return 0, {}, ""

    counts: Counter[str] = Counter()

    # 1. Exact technical identifiers & compound sub-parts (`iterative_scan` -> `iterative_scan`, `iterative`, `scan`)
    for m in _LATIN_IDENT_RE.finditer(src):
        raw_ident = _sanitize_tsvector_token(m.group(0))
        if len(raw_ident) >= 2 and raw_ident not in _STOP_TERMS:
            counts[raw_ident] += 1
            if any(sep in raw_ident for sep in ("_", "-", "=", "/", ".")):
                for part in re.split(r"[_\-=/\.]+", raw_ident):
                    p_clean = _sanitize_tsvector_token(part)
                    if len(p_clean) >= 2 and p_clean not in _STOP_TERMS and p_clean != raw_ident:
                        counts[p_clean] += 1

    # 2. Jieba search-mode Chinese word segmentation + CJK character bigrams for OOV technical terms
    for tok in jieba.cut_for_search(src):
        t = _sanitize_tsvector_token(tok)
        if not t or t in _STOP_TERMS:
            continue
        if len(t) == 1 and not ("\u4e00" <= t <= "\u9fff"):
            continue
        if re.fullmatch(r"[a-z0-9_./+=-]+", t):
            # Already handled with higher fidelity in step 1
            continue
        if len(t) >= 2:
            counts[t] += 1

    for run_m in _CJK_RUN_RE.finditer(src):
        run = run_m.group(0)
        limit = min(len(run) - 1, 24)
        for idx in range(limit):
            bg = run[idx : idx + 2]
            if bg not in _STOP_TERMS and bg not in counts:
                counts[bg] += 1

    # Bound dictionary size for pathological inputs while preserving highest-TF terms
    if len(counts) > 512:
        counts = Counter(dict(counts.most_common(512)))

    token_freq = {k: int(v) for k, v in counts.items() if v > 0}
    doc_len = sum(token_freq.values())
    # Repeat up to 3x in segmented_tokens for TSVECTOR compatibility; exact TF lives in `token_freq`
    seg_parts: list[str] = []
    for term, tf in sorted(token_freq.items()):
        seg_parts.extend([term] * min(tf, 3))
    return doc_len, token_freq, " ".join(seg_parts)


def extract_query_terms(query: str) -> list[str]:
    """Extract deduplicated informative query terms preserving specificity order."""
    _, tf, _ = tokenize_for_bm25(query)
    if not tf:
        return []
    # Prefer compound technical identifiers and multi-char terms first
    return sorted(
        tf.keys(),
        key=lambda t: (
            1 if ("_" in t or "-" in t or "=" in t) else 0,
            min(len(t), 8),
            tf[t],
        ),
        reverse=True,
    )[:24]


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


async def _has_pgvector_column(session: AsyncSession, table_name: str, column_name: str) -> bool:
    row = (
        await session.execute(
            text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = :tbl AND column_name = :col"
            ),
            {"tbl": table_name, "col": column_name},
        )
    ).scalar_one_or_none()
    return row is not None


def _format_pgvector_literal(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(v):.6f}" for v in vec) + "]"


async def _apply_bm25_corpus_deltas(
    session: AsyncSession,
    *,
    scope_key: str,
    old_stats: Sequence[tuple[int, dict[str, int]]],
    new_stats: Sequence[tuple[int, dict[str, int]]],
) -> None:
    """Atomically update `search_term_df` and `search_workspace_stats` in deterministic lock order."""
    delta_chunks = len(new_stats) - len(old_stats)
    delta_doc_len = sum(int(dl or 0) for dl, _ in new_stats) - sum(int(dl or 0) for dl, _ in old_stats)

    term_deltas: Counter[str] = Counter()
    for _, tf_map in old_stats:
        for term in (tf_map or {}).keys():
            term_deltas[term] -= 1
    for _, tf_map in new_stats:
        for term in (tf_map or {}).keys():
            term_deltas[term] += 1

    non_zero_terms = sorted((t, int(d)) for t, d in term_deltas.items() if d != 0 and t)
    for offset in range(0, len(non_zero_terms), 400):
        batch = non_zero_terms[offset : offset + 400]
        values_sql = ", ".join(f"(:scope, :t{i}, :d{i})" for i in range(len(batch)))
        params: dict[str, Any] = {"scope": scope_key}
        for i, (term, d_val) in enumerate(batch):
            params[f"t{i}"] = term[:128]
            params[f"d{i}"] = d_val
        await session.execute(
            text(
                f"INSERT INTO search_term_df (scope_key, term, doc_freq) VALUES {values_sql} "
                "ON CONFLICT (scope_key, term) DO UPDATE "
                "SET doc_freq = GREATEST(0, search_term_df.doc_freq + EXCLUDED.doc_freq)"
            ),
            params,
        )
    if non_zero_terms:
        await session.execute(
            text("DELETE FROM search_term_df WHERE scope_key = :scope AND doc_freq <= 0"),
            {"scope": scope_key},
        )

    await session.execute(
        text(
            "INSERT INTO search_workspace_stats (scope_key, chunk_count, total_doc_len, updated_at) "
            "VALUES (:scope, GREATEST(0, :dc), GREATEST(0, :dl), now()) "
            "ON CONFLICT (scope_key) DO UPDATE SET "
            "chunk_count = GREATEST(0, search_workspace_stats.chunk_count + :dc), "
            "total_doc_len = GREATEST(0, search_workspace_stats.total_doc_len + :dl), "
            "updated_at = now()"
        ),
        {"scope": scope_key, "dc": delta_chunks, "dl": delta_doc_len},
    )


async def _replace_document_chunks(
    session: AsyncSession,
    doc: KnowledgeDocument,
    *,
    source_kind_override: str | None = None,
    source_id_override: str | None = None,
) -> tuple[int, int, str]:
    """Compute Small-to-Big chunks + embeddings and atomically replace DB rows + BM25 stats."""
    parents, children = build_small_to_big_chunks(
        doc_title=doc.title,
        markdown_text=doc.parsed_markdown,
    )
    embedder = get_embedding_provider()
    vectors = await embedder.embed_documents([c.chunk_text for c in children]) if children else []

    src_kind = source_kind_override or (
        "knowledge_doc" if doc.source_kind == "uploaded_file" else doc.source_kind
    )
    src_id = source_id_override or (doc.external_ref_id or str(doc.id))
    scope_key = scope_key_for_workspace(doc.workspace_id)

    old_rows = (
        await session.execute(
            select(SearchChunk.doc_len, SearchChunk.token_freq).where(
                SearchChunk.document_id == doc.id
            )
        )
    ).all()
    if not old_rows and doc.external_ref_id:
        old_rows = (
            await session.execute(
                select(SearchChunk.doc_len, SearchChunk.token_freq).where(
                    SearchChunk.workspace_id.is_(doc.workspace_id)
                    if doc.workspace_id is None
                    else SearchChunk.workspace_id == doc.workspace_id,
                    SearchChunk.source_kind == src_kind,
                    SearchChunk.source_id == src_id,
                )
            )
        ).all()

    old_stats = [(int(r[0] or 0), dict(r[1] or {})) for r in old_rows]
    new_stats = [(c.doc_len, c.token_freq) for c in children]

    # Clear previous child & parent chunks for this document / source
    await session.execute(delete(SearchChunk).where(SearchChunk.document_id == doc.id))
    if doc.workspace_id is None:
        await session.execute(
            delete(SearchChunk).where(
                SearchChunk.workspace_id.is_(None),
                SearchChunk.source_kind == src_kind,
                SearchChunk.source_id == src_id,
            )
        )
    else:
        await session.execute(
            delete(SearchChunk).where(
                SearchChunk.workspace_id == doc.workspace_id,
                SearchChunk.source_kind == src_kind,
                SearchChunk.source_id == src_id,
            )
        )
    await session.execute(delete(KnowledgeParentChunk).where(KnowledgeParentChunk.document_id == doc.id))
    await session.flush()

    parent_id_by_idx: dict[int, int] = {}
    for p_spec in parents:
        p_row = KnowledgeParentChunk(
            document_id=doc.id,
            workspace_id=doc.workspace_id,
            parent_index=p_spec.parent_index,
            section_path=p_spec.section_path,
            locator_label=p_spec.locator_label,
            body_markdown=p_spec.body_markdown,
            char_count=p_spec.char_count,
        )
        session.add(p_row)
        await session.flush()
        parent_id_by_idx[p_spec.parent_index] = p_row.id

    has_vec512 = await _has_pgvector_column(session, "search_chunks", "embedding_512")
    has_vec1024 = await _has_pgvector_column(session, "search_chunks", "embedding_1024")

    inserted_ids_and_vecs: list[tuple[int, list[float]]] = []
    for c_spec, vec in zip(children, vectors):
        c_row = SearchChunk(
            workspace_id=doc.workspace_id,
            document_id=doc.id,
            parent_chunk_id=parent_id_by_idx.get(c_spec.parent_index),
            source_kind=src_kind,
            source_id=src_id,
            chunk_index=c_spec.chunk_index,
            locator_label=c_spec.locator_label,
            content_sha256=c_spec.content_sha256,
            contextual_header=c_spec.contextual_header,
            title=c_spec.title,
            chunk_text=c_spec.chunk_text,
            segmented_tokens=c_spec.segmented_tokens,
            doc_len=c_spec.doc_len,
            token_freq=c_spec.token_freq,
            embedding_model=embedder.model_id,
            embedding_json=vec,
            meta={
                "doc_title": doc.title,
                "file_name": doc.file_name,
                "file_suffix": doc.file_suffix,
                "section_path": parents[c_spec.parent_index].section_path if c_spec.parent_index < len(parents) else "",
                "locator_label": c_spec.locator_label,
                "parent_index": c_spec.parent_index,
                "raw_chars": len(c_spec.raw_body),
            },
        )
        session.add(c_row)
        await session.flush()
        inserted_ids_and_vecs.append((c_row.id, vec))

    if inserted_ids_and_vecs:
        if len(inserted_ids_and_vecs[0][1]) == 512 and has_vec512:
            for cid, vec in inserted_ids_and_vecs:
                await session.execute(
                    text("UPDATE search_chunks SET embedding_512 = CAST(:v AS vector) WHERE id = :cid"),
                    {"v": _format_pgvector_literal(vec), "cid": cid},
                )
        elif len(inserted_ids_and_vecs[0][1]) == 1024 and has_vec1024:
            for cid, vec in inserted_ids_and_vecs:
                await session.execute(
                    text("UPDATE search_chunks SET embedding_1024 = CAST(:v AS vector) WHERE id = :cid"),
                    {"v": _format_pgvector_literal(vec), "cid": cid},
                )

    await _apply_bm25_corpus_deltas(
        session,
        scope_key=scope_key,
        old_stats=old_stats,
        new_stats=new_stats,
    )
    return len(parents), len(children), embedder.model_id


async def reindex_knowledge_document(session: AsyncSession, doc: KnowledgeDocument) -> KnowledgeDocument:
    """Re-chunk and re-embed an already-parsed `KnowledgeDocument` in-place."""
    doc.status = KnowledgeDocument.STATUS_INDEXING
    doc.progress_pct = 65
    doc.outline_json = extract_outline_from_markdown(doc.parsed_markdown)
    p_cnt, c_cnt, model_id = await _replace_document_chunks(session, doc)
    doc.parent_chunk_count = p_cnt
    doc.child_chunk_count = c_cnt
    doc.active_embedding_model = model_id
    doc.status = KnowledgeDocument.STATUS_READY
    doc.progress_pct = 100
    doc.error_code = None
    doc.error_message = None
    doc.lease_owner = None
    doc.lease_until = None
    await session.flush()
    return doc


async def delete_knowledge_document_index(session: AsyncSession, doc: KnowledgeDocument) -> None:
    """Decrement exact BM25 DF/workspace stats and delete `KnowledgeDocument` + cascading chunks."""
    from sqlalchemy import inspect as sa_inspect

    ident = sa_inspect(doc).identity
    doc_id = int(ident[0]) if ident else int(doc.id)
    fresh_doc = await session.get(KnowledgeDocument, doc_id)
    if fresh_doc is None:
        return
    scope_key = scope_key_for_workspace(fresh_doc.workspace_id)
    old_rows = (
        await session.execute(
            select(SearchChunk.doc_len, SearchChunk.token_freq).where(SearchChunk.document_id == doc_id)
        )
    ).all()
    old_stats = [(int(r[0] or 0), dict(r[1] or {})) for r in old_rows]
    if old_stats:
        await _apply_bm25_corpus_deltas(
            session,
            scope_key=scope_key,
            old_stats=old_stats,
            new_stats=[],
        )
    await session.delete(fresh_doc)
    await session.flush()


async def ingest_knowledge_document_bytes(
    session: AsyncSession,
    *,
    workspace_id: int | None,
    file_name: str,
    raw_bytes: bytes,
    title: str | None = None,
    source_kind: str = "uploaded_file",
    external_ref_id: str | None = None,
) -> KnowledgeDocument:
    """Parse raw bytes in bounded `KNOWLEDGE_POLICY` subprocess and index Small-to-Big chunks."""
    clean_name = Path(file_name or "document.md").name[:240]
    suffix = Path(clean_name).suffix.lower() or ".md"
    shown_title = (title or Path(clean_name).stem or clean_name).strip()[:240]
    sha = hashlib.sha256(raw_bytes).hexdigest()

    doc = KnowledgeDocument(
        workspace_id=workspace_id,
        source_kind=source_kind,
        external_ref_id=external_ref_id,
        title=shown_title,
        file_name=clean_name,
        file_suffix=suffix,
        file_size_bytes=len(raw_bytes),
        raw_sha256=sha,
        status=KnowledgeDocument.STATUS_PARSING,
        progress_pct=20,
    )
    session.add(doc)
    await session.flush()

    parse_res = await parse_document_async(suffix, raw_bytes, KNOWLEDGE_POLICY)
    if not parse_res.ok:
        doc.status = KnowledgeDocument.STATUS_FAILED
        doc.progress_pct = 0
        doc.error_code = parse_res.kind or "parse_failed"
        doc.error_message = parse_res.error or "文档解析失败。"
        await session.commit()
        return doc

    meta = dict(parse_res.meta or {})
    if parse_res.warning:
        meta["warning"] = parse_res.warning
    doc.parsed_markdown = parse_res.text
    doc.parser_meta = meta
    doc.page_count = max(1, int(meta.get("page_count") or 1))
    await reindex_knowledge_document(session, doc)
    await session.commit()
    return doc


async def create_pending_knowledge_document(
    session: AsyncSession,
    *,
    workspace_id: int,
    file_name: str,
    raw_bytes: bytes,
    title: str | None = None,
) -> KnowledgeDocument:
    """Persist `UPLOADED` row immediately and return so HTTP upload never blocks on parsing/embedding."""
    clean_name = Path(file_name or "document.md").name[:240]
    suffix = Path(clean_name).suffix.lower() or ".md"
    shown_title = (title or Path(clean_name).stem or clean_name).strip()[:240]
    sha = hashlib.sha256(raw_bytes).hexdigest()
    now = datetime.now(timezone.utc)
    doc = KnowledgeDocument(
        workspace_id=workspace_id,
        source_kind="uploaded_file",
        title=shown_title,
        file_name=clean_name,
        file_suffix=suffix,
        file_size_bytes=len(raw_bytes),
        raw_sha256=sha,
        status=KnowledgeDocument.STATUS_UPLOADED,
        progress_pct=5,
        lease_owner=_WORKER_ID,
        lease_until=now + _LEASE_DURATION,
        fencing_token=1,
    )
    session.add(doc)
    await session.flush()
    return doc


async def _run_async_ingest_job(doc_id: int, raw_bytes: bytes, fencing_token: int) -> None:
    try:
        async with SessionLocal() as session:
            doc = await session.get(KnowledgeDocument, doc_id)
            if doc is None or doc.fencing_token != fencing_token:
                return
            doc.status = KnowledgeDocument.STATUS_PARSING
            doc.progress_pct = 25
            doc.lease_until = datetime.now(timezone.utc) + _LEASE_DURATION
            await session.commit()

        parse_res = await parse_document_async(doc.file_suffix, raw_bytes, KNOWLEDGE_POLICY)

        async with SessionLocal() as session:
            doc = await session.get(KnowledgeDocument, doc_id, with_for_update=True)
            if doc is None or doc.fencing_token != fencing_token:
                return
            if not parse_res.ok:
                doc.status = KnowledgeDocument.STATUS_FAILED
                doc.progress_pct = 0
                doc.error_code = parse_res.kind or "parse_failed"
                doc.error_message = parse_res.error or "文档解析失败。"
                doc.lease_owner = None
                doc.lease_until = None
                await session.commit()
                return

            meta = dict(parse_res.meta or {})
            if parse_res.warning:
                meta["warning"] = parse_res.warning
            doc.parsed_markdown = parse_res.text
            doc.parser_meta = meta
            doc.page_count = max(1, int(meta.get("page_count") or 1))
            await reindex_knowledge_document(session, doc)
            await session.commit()
    except Exception as exc:
        log.exception("knowledge_async_ingest_failed", extra={"doc_id": doc_id})
        try:
            async with SessionLocal() as session:
                doc = await session.get(KnowledgeDocument, doc_id, with_for_update=True)
                if doc is not None and doc.fencing_token == fencing_token:
                    doc.status = KnowledgeDocument.STATUS_FAILED
                    doc.progress_pct = 0
                    doc.error_code = "index_error"
                    doc.error_message = f"异步索引失败：{type(exc).__name__}"
                    doc.lease_owner = None
                    doc.lease_until = None
                    await session.commit()
        except Exception:
            pass


def spawn_knowledge_ingest_task(doc_id: int, raw_bytes: bytes, fencing_token: int) -> asyncio.Task[Any]:
    task = asyncio.create_task(_run_async_ingest_job(doc_id, raw_bytes, fencing_token))
    _ACTIVE_BG_TASKS.add(task)
    task.add_done_callback(_ACTIVE_BG_TASKS.discard)
    return task


async def upsert_mirrored_markdown_source(
    session: AsyncSession,
    *,
    workspace_id: int | None,
    source_kind: str,
    external_ref_id: str,
    title: str,
    markdown_body: str,
) -> KnowledgeDocument | None:
    """Idempotently index a `study_note` or `question` into Small-to-Big chunks if content changed."""
    body = (markdown_body or "").strip()
    if not body:
        return None
    sha = hashlib.sha256(f"{title}\n{body}".encode("utf-8")).hexdigest()
    ws_pred = (
        KnowledgeDocument.workspace_id.is_(None)
        if workspace_id is None
        else (KnowledgeDocument.workspace_id == workspace_id)
    )
    existing = await session.scalar(
        select(KnowledgeDocument).where(
            ws_pred,
            KnowledgeDocument.source_kind == source_kind,
            KnowledgeDocument.external_ref_id == external_ref_id,
        )
    )
    embed_model = get_embedding_provider().model_id
    if (
        existing is not None
        and existing.raw_sha256 == sha
        and existing.status == KnowledgeDocument.STATUS_READY
        and existing.active_embedding_model == embed_model
    ):
        return existing

    if existing is None:
        existing = KnowledgeDocument(
            workspace_id=workspace_id,
            source_kind=source_kind,
            external_ref_id=external_ref_id,
            title=title[:240],
            file_name=f"{source_kind}-{external_ref_id}.md",
            file_suffix=".md",
            file_size_bytes=len(body.encode("utf-8")),
            raw_sha256=sha,
            parsed_markdown=body,
            parser_meta={"parser": f"mirror-{source_kind}"},
            page_count=1,
            status=KnowledgeDocument.STATUS_INDEXING,
            progress_pct=50,
        )
        session.add(existing)
        await session.flush()
    else:
        existing.title = title[:240]
        existing.raw_sha256 = sha
        existing.parsed_markdown = body
        existing.file_size_bytes = len(body.encode("utf-8"))

    await reindex_knowledge_document(session, existing)
    return existing


async def index_study_note_by_id(session: AsyncSession, workspace_id: int, note_id: int) -> KnowledgeDocument | None:
    row = (
        await session.execute(
            select(StudyNote, StudyNoteVersion)
            .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
            .where(StudyNote.workspace_id == workspace_id, StudyNote.id == note_id)
        )
    ).first()
    if row is None:
        return None
    note, version = row
    return await upsert_mirrored_markdown_source(
        session,
        workspace_id=workspace_id,
        source_kind="study_note",
        external_ref_id=str(note.id),
        title=note.title or f"学习笔记 #{note.id}",
        markdown_body=version.body or "",
    )


def schedule_study_note_index(workspace_id: int, note_id: int) -> None:
    """Fire-and-forget async re-index when a StudyNote is created or edited."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return

    async def _job() -> None:
        try:
            async with SessionLocal() as session:
                await index_study_note_by_id(session, workspace_id, note_id)
                await session.commit()
        except Exception:
            log.warning("study_note_bg_index_failed", exc_info=True)

    task = loop.create_task(_job())
    _ACTIVE_BG_TASKS.add(task)
    task.add_done_callback(_ACTIVE_BG_TASKS.discard)


async def sync_workspace_notes_and_questions(
    session: AsyncSession,
    workspace_id: int,
    *,
    include_public: bool = False,
) -> int:
    """Out-of-band batch sync for existing `StudyNote` and `Question` rows (never called on read path!)."""
    updated = 0
    note_rows = (
        await session.execute(
            select(StudyNote, StudyNoteVersion)
            .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
            .where(StudyNote.workspace_id == workspace_id)
        )
    ).all()
    for note, ver in note_rows:
        await upsert_mirrored_markdown_source(
            session,
            workspace_id=workspace_id,
            source_kind="study_note",
            external_ref_id=str(note.id),
            title=note.title or f"学习笔记 #{note.id}",
            markdown_body=ver.body or "",
        )
        updated += 1

    q_pred = (
        (Question.workspace_id == workspace_id) | Question.workspace_id.is_(None)
        if include_public
        else (Question.workspace_id == workspace_id)
    )
    questions = (
        await session.scalars(select(Question).where(Question.active.is_(True), q_pred))
    ).all()
    for q in questions:
        rubric = q.rubric_json if isinstance(q.rubric_json, dict) else {}
        criteria_lines = [
            f"- {c.get('label', c.get('id', ''))}: {c.get('desc', '')}"
            for c in (rubric.get("criteria") or [])
            if isinstance(c, dict)
        ]
        md_parts = [f"# {q.title}", q.prompt or ""]
        if criteria_lines:
            md_parts.append("## 评分要点\n" + "\n".join(criteria_lines))
        if q.reference_answer:
            md_parts.append("## 参考解析\n" + q.reference_answer)
        await upsert_mirrored_markdown_source(
            session,
            workspace_id=q.workspace_id,
            source_kind="question",
            external_ref_id=q.short_code or str(q.id),
            title=q.title or q.short_code,
            markdown_body="\n\n".join(p for p in md_parts if p),
        )
        updated += 1
    return updated


async def recover_interrupted_knowledge_jobs() -> None:
    """Recover `INDEXING` documents with expired leases on startup; mark byte-less `PARSING` uploads failed."""
    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        # Uploaded bytes are never persisted raw once parsing finishes; interrupted PARSING without markdown must be retried by user
        await session.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.status.in_([KnowledgeDocument.STATUS_UPLOADED, KnowledgeDocument.STATUS_PARSING]),
                KnowledgeDocument.parsed_markdown == "",
                (KnowledgeDocument.lease_until.is_(None)) | (KnowledgeDocument.lease_until < now),
            )
            .values(
                status=KnowledgeDocument.STATUS_FAILED,
                progress_pct=0,
                error_code="interrupted_restart",
                error_message="服务重启导致解析中断，请重新上传该文件。",
                lease_owner=None,
                lease_until=None,
            )
        )
        recoverable = (
            await session.scalars(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.status.in_([KnowledgeDocument.STATUS_PARSING, KnowledgeDocument.STATUS_INDEXING]),
                    KnowledgeDocument.parsed_markdown != "",
                    (KnowledgeDocument.lease_until.is_(None)) | (KnowledgeDocument.lease_until < now),
                )
            )
        ).all()
        for doc in recoverable:
            await reindex_knowledge_document(session, doc)
        await session.commit()


async def shutdown_knowledge_tasks() -> None:
    tasks = list(_ACTIVE_BG_TASKS)
    for t in tasks:
        t.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
