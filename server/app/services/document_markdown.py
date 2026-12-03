"""Permissive-license multi-format structured Markdown parser for CareerPilot Knowledge Base.

All third-party dependencies used here are MIT / Apache-2.0 / BSD licensed:
- PDF: pdfplumber (MIT) + pypdfium2 (Apache-2.0 / BSD-3-Clause) + RapidOCR (Apache-2.0)
- Office / HTML / EPUB / IPYNB / XLSX: MarkItDown (MIT), python-docx (MIT), python-pptx (MIT)
- Source code: Python stdlib `ast` + regex symbol boundaries
"""
from __future__ import annotations

import ast
from collections import Counter
import csv
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from app.services.document_policy import (
    CODE_SUFFIXES,
    IMAGE_SUFFIXES,
    ErrorKind,
    ParseRejected,
    ParseResult,
    ParserPolicy,
)

_LOCATOR_COMMENT_RE = re.compile(r"<!--\s*cp:loc=([^\n>]+?)\s*-->")
_HEADING_LINE_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_PAGE_NUMBER_ONLY_RE = re.compile(r"^\s*(?:-\s*)?(?:page\s+|第\s*)?\d+(?:\s*(?:/|of|页)\s*\d*\s*)?(?:-\s*)?$", re.IGNORECASE)
_ZIP_CONTAINER_SUFFIXES = frozenset({".docx", ".pptx", ".xlsx", ".epub", ".zip"})

_LANG_BY_SUFFIX: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".go": "go",
    ".java": "java",
    ".rs": "rust",
    ".sql": "sql",
    ".c": "c",
    ".cpp": "cpp",
    ".h": "c",
    ".hpp": "cpp",
    ".sh": "bash",
    ".ps1": "powershell",
}

_CODE_SYMBOL_RE = re.compile(
    r"^(?:export\s+(?:default\s+)?)?"
    r"(?:async\s+)?(?:function|class|interface|type|enum|func|struct|impl|trait|public\s+class|CREATE\s+(?:TABLE|INDEX|VIEW|FUNCTION))\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)

_OCR_ENGINE: Any = None


def _get_ocr_engine() -> Any:
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as exc:
            raise ParseRejected(ErrorKind.OCR, "服务端未安装图片 OCR 依赖。") from exc
        _OCR_ENGINE = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
    return _OCR_ENGINE


def _clean_markdown(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"([A-Za-z0-9])\\_([A-Za-z0-9])", r"\1_\2", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{4,}", "\n\n\n", text).strip()


def check_zip_archive(raw: bytes, policy: ParserPolicy) -> None:
    """Validate ZIP/OOXML archives against entry count, expansion ratio, CRC, and path traversal."""
    msg = "压缩包或 Office 文档解包体积、条目或压缩比例超过安全上限，请拆分后上传。"
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > policy.zip_entries or sum(e.file_size for e in entries) > policy.expanded_bytes:
                raise ParseRejected(ErrorKind.ARCHIVE, msg)
            seen: set[str] = set()
            for entry in entries:
                norm_name = entry.filename.replace("\\", "/")
                path = PurePosixPath(norm_name)
                if (
                    entry.flag_bits & 1
                    or entry.compress_type not in {ZIP_STORED, ZIP_DEFLATED}
                    or entry.file_size > max(1, entry.compress_size) * policy.compression_ratio
                    or path.is_absolute()
                    or ".." in path.parts
                    or ":" in norm_name
                    or norm_name in seen
                ):
                    raise ParseRejected(ErrorKind.ARCHIVE, msg)
                seen.add(norm_name)
            actual = 0
            for entry in entries:
                if entry.is_dir():
                    continue
                with archive.open(entry) as member:
                    while chunk := member.read(min(65536, policy.expanded_bytes - actual + 1)):
                        actual += len(chunk)
                        if actual > policy.expanded_bytes:
                            raise ParseRejected(ErrorKind.ARCHIVE, msg)
    except ParseRejected:
        raise
    except (BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError) as exc:
        raise ParseRejected(ErrorKind.ARCHIVE, "压缩容器损坏或已加密，请重新保存后再上传。") from exc


def _rows_to_gfm_table(rows: list[list[Any]]) -> str:
    cleaned_rows: list[list[str]] = []
    max_cols = 0
    for row in rows:
        if not row:
            continue
        cells = [re.sub(r"\s+", " ", str(cell or "")).replace("|", "\\|").strip() for cell in row]
        if any(cells):
            cleaned_rows.append(cells)
            max_cols = max(max_cols, len(cells))
    if not cleaned_rows or max_cols == 0:
        return ""
    padded = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]
    header = padded[0]
    sep = ["---"] * max_cols
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for data_row in padded[1:]:
        lines.append("| " + " | ".join(data_row) + " |")
    return "\n".join(lines)


def _char_in_any_bbox(ch: dict[str, Any], bboxes: list[tuple[float, float, float, float]]) -> bool:
    if not bboxes:
        return False
    cx = 0.5 * (float(ch.get("x0", 0.0)) + float(ch.get("x1", 0.0)))
    cy = 0.5 * (float(ch.get("top", 0.0)) + float(ch.get("bottom", 0.0)))
    for x0, top, x1, bottom in bboxes:
        if (x0 - 1.5) <= cx <= (x1 + 1.5) and (top - 1.5) <= cy <= (bottom + 1.5):
            return True
    return False


def _assemble_line_text(chars: list[dict[str, Any]]) -> tuple[str, float, float, float, bool]:
    ordered = sorted(chars, key=lambda c: float(c.get("x0", 0.0)))
    pieces: list[str] = []
    prev_x1: float | None = None
    sizes: list[float] = []
    mono_votes = 0
    for ch in ordered:
        txt = str(ch.get("text") or "")
        if not txt:
            continue
        sz = float(ch.get("size") or 10.0)
        x0 = float(ch.get("x0") or 0.0)
        x1 = float(ch.get("x1") or x0)
        if prev_x1 is not None and (x0 - prev_x1) > max(1.8, sz * 0.24):
            if pieces and not pieces[-1].endswith(" ") and not txt.startswith(" "):
                pieces.append(" ")
        pieces.append(txt)
        prev_x1 = max(prev_x1 or x1, x1)
        if txt.strip():
            sizes.append(sz)
            fname = str(ch.get("fontname") or "").lower()
            if any(k in fname for k in ("mono", "courier", "consolas", "menlo", "fira", "code")):
                mono_votes += 1
    raw_line = "".join(pieces).strip()
    avg_size = (sum(sizes) / len(sizes)) if sizes else 10.0
    min_x0 = float(ordered[0].get("x0", 0.0)) if ordered else 0.0
    max_x1 = max((float(c.get("x1", 0.0)) for c in ordered), default=min_x0)
    is_mono = bool(sizes) and (mono_votes / len(sizes) >= 0.65)
    return raw_line, avg_size, min_x0, max_x1, is_mono


def _group_pdf_chars_into_lines(chars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not chars:
        return []
    sorted_chars = sorted(chars, key=lambda c: (round(float(c.get("top", 0.0)), 1), float(c.get("x0", 0.0))))
    buckets: list[list[dict[str, Any]]] = []
    bucket_tops: list[float] = []
    for ch in sorted_chars:
        top = float(ch.get("top", 0.0))
        sz = float(ch.get("size") or 10.0)
        tol = max(2.8, sz * 0.35)
        if buckets and abs(top - bucket_tops[-1]) <= tol:
            buckets[-1].append(ch)
        else:
            buckets.append([ch])
            bucket_tops.append(top)
    lines: list[dict[str, Any]] = []
    for top, bucket in zip(bucket_tops, buckets):
        text, size, x0, x1, is_mono = _assemble_line_text(bucket)
        if text:
            lines.append({"top": top, "text": text, "size": size, "x0": x0, "x1": x1, "is_mono": is_mono})
    return lines


def _order_two_column_lines(lines: list[dict[str, Any]], page_width: float) -> list[dict[str, Any]]:
    if len(lines) < 8 or page_width < 400:
        return lines
    mid_left = page_width * 0.48
    mid_right = page_width * 0.50
    left = [ln for ln in lines if ln["x1"] <= mid_left]
    right = [ln for ln in lines if ln["x0"] >= mid_right]
    spanning = [ln for ln in lines if ln not in left and ln not in right]
    if len(left) >= 3 and len(right) >= 3 and len(spanning) <= max(2, int(0.25 * len(lines))):
        first_col_top = min(left[0]["top"], right[0]["top"])
        top_headers = [ln for ln in spanning if ln["top"] < first_col_top]
        bottom_notes = [ln for ln in spanning if ln["top"] >= first_col_top]
        return (
            sorted(top_headers, key=lambda x: x["top"])
            + sorted(left, key=lambda x: x["top"])
            + sorted(right, key=lambda x: x["top"])
            + sorted(bottom_notes, key=lambda x: x["top"])
        )
    return lines


def _parse_pdf(raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    from pypdf import PdfReader
    import pdfplumber

    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        raise ParseRejected(ErrorKind.DECODER, "PDF 已加密，请解密后重试。")
    total_pages = len(reader.pages)
    if total_pages > policy.pdf_pages:
        raise ParseRejected(ErrorKind.PAGES, f"PDF 超过 {policy.pdf_pages} 页，请拆分后再上传。")

    out_blocks: list[str] = []
    ocr_pages = 0
    table_count = 0
    pdfium_doc = None

    try:
        with pdfplumber.open(io.BytesIO(raw)) as pdf:
            size_counter: Counter[float] = Counter()
            for sample_page in pdf.pages[: min(len(pdf.pages), 25)]:
                for ch in sample_page.chars:
                    txt = str(ch.get("text") or "").strip()
                    sz = round(float(ch.get("size") or 0.0), 1)
                    if txt and sz > 1.0:
                        size_counter[sz] += len(txt)
            body_size = size_counter.most_common(1)[0][0] if size_counter else 10.5

            for idx, page in enumerate(pdf.pages, start=1):
                page_blocks: list[tuple[float, str]] = []
                bboxes: list[tuple[float, float, float, float]] = []
                try:
                    found_tables = page.find_tables() or []
                except Exception:
                    found_tables = []

                for tbl in found_tables:
                    try:
                        extracted = tbl.extract() or []
                    except Exception:
                        extracted = []
                    non_empty_rows = [r for r in extracted if r and any(str(c or "").strip() for c in r)]
                    if len(non_empty_rows) >= 2 and max((len(r) for r in non_empty_rows), default=0) >= 2:
                        md_tbl = _rows_to_gfm_table(non_empty_rows)
                        if md_tbl:
                            bbox = tuple(float(v) for v in tbl.bbox)
                            bboxes.append(bbox)  # type: ignore[arg-type]
                            page_blocks.append((bbox[1], md_tbl))
                            table_count += 1

                filtered_chars = [ch for ch in page.chars if not _char_in_any_bbox(ch, bboxes)]
                raw_lines = _group_pdf_chars_into_lines(filtered_chars)
                ordered_lines = _order_two_column_lines(raw_lines, float(page.width or 595.0))

                # Convert lines into headings, fenced code blocks, and merged prose paragraphs
                prose_items: list[tuple[float, str]] = []
                code_buf: list[str] = []
                code_top = 0.0
                para_buf = ""
                para_top = 0.0
                prev_top = 0.0

                def _flush_para() -> None:
                    nonlocal para_buf
                    if para_buf.strip():
                        prose_items.append((para_top, para_buf.strip()))
                    para_buf = ""

                def _flush_code() -> None:
                    nonlocal code_buf
                    if code_buf:
                        prose_items.append((code_top, "```\n" + "\n".join(code_buf) + "\n```"))
                    code_buf = []

                for ln in ordered_lines:
                    txt = ln["text"]
                    if _PAGE_NUMBER_ONLY_RE.match(txt) and len(ordered_lines) > 2:
                        continue
                    ratio = ln["size"] / max(body_size, 1.0)
                    is_heading = len(txt) <= 140 and ratio >= 1.11 and not txt.endswith(("。", ".", ";", "；", ","))
                    if ln["is_mono"] and not is_heading:
                        _flush_para()
                        if not code_buf:
                            code_top = ln["top"]
                        code_buf.append(txt)
                        prev_top = ln["top"]
                        continue

                    _flush_code()
                    if is_heading:
                        _flush_para()
                        if ratio >= 1.65:
                            prefix = "#"
                        elif ratio >= 1.25:
                            prefix = "##"
                        else:
                            prefix = "###"
                        clean_heading = re.sub(r"^#+\s*", "", txt).strip()
                        prose_items.append((ln["top"], f"{prefix} {clean_heading}"))
                        prev_top = ln["top"]
                        continue

                    # Bullet or numbered list item starts a new line
                    if re.match(r"^(?:[-*•▪◦]|\d+[.)、])\s+", txt):
                        _flush_para()
                        para_top = ln["top"]
                        para_buf = re.sub(r"^[•▪◦]\s+", "- ", txt)
                        _flush_para()
                        prev_top = ln["top"]
                        continue

                    if not para_buf:
                        para_top = ln["top"]
                        para_buf = txt
                    else:
                        vgap = abs(ln["top"] - prev_top)
                        if vgap > max(body_size * 1.75, 18.0):
                            _flush_para()
                            para_top = ln["top"]
                            para_buf = txt
                        elif para_buf.endswith("-") and para_buf[-2:-1].isalpha() and txt[:1].islower():
                            para_buf = para_buf[:-1] + txt
                        elif re.search(r"[\u4e00-\u9fff]$", para_buf) and re.match(r"^[\u4e00-\u9fff]", txt):
                            para_buf += txt
                        else:
                            para_buf += " " + txt
                    prev_top = ln["top"]

                _flush_code()
                _flush_para()

                merged_page = [text_part for _, text_part in sorted(page_blocks + prose_items, key=lambda x: x[0])]
                page_text = "\n\n".join(merged_page).strip()
                non_ws_chars = len(re.sub(r"\s+", "", page_text))

                # Scanned / image-only page fallback via pypdfium2 (150 DPI) + RapidOCR
                if non_ws_chars < 30:
                    try:
                        import numpy as np
                        import pypdfium2 as pdfium

                        if pdfium_doc is None:
                            pdfium_doc = pdfium.PdfDocument(raw)
                        pil_img = pdfium_doc[idx - 1].render(scale=150.0 / 72.0).to_pil()
                        ocr = _get_ocr_engine()
                        ocr_res, _ = ocr(np.array(pil_img.convert("RGB")))
                        if ocr_res:
                            ocr_lines = [str(item[1]).strip() for item in ocr_res if len(item) > 1 and str(item[1]).strip()]
                            if ocr_lines:
                                ocr_text = "\n".join(ocr_lines)
                                page_text = (page_text + "\n\n" + ocr_text).strip() if page_text else ocr_text
                                ocr_pages += 1
                    except ParseRejected:
                        if not page_text and total_pages == 1:
                            raise
                    except Exception:
                        pass

                if page_text:
                    out_blocks.append(f"<!-- cp:loc=第 {idx} 页 -->\n{page_text}")
    finally:
        if pdfium_doc is not None:
            try:
                pdfium_doc.close()
            except Exception:
                pass

    final_md = _clean_markdown("\n\n".join(out_blocks))
    if not final_md:
        raise ParseRejected(ErrorKind.EMPTY, "未能从 PDF 提取有效文字或扫描 OCR 内容。")
    return final_md, {
        "parser": "pdfplumber+pypdfium2+rapidocr",
        "page_count": total_pages,
        "ocr_pages": ocr_pages,
        "table_count": table_count,
        "body_font_pt": body_size,
    }


def _parse_docx(raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    check_zip_archive(raw, policy)
    import docx
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(io.BytesIO(raw))
    blocks: list[str] = []
    table_count = 0
    sec_idx = 0

    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            para = Paragraph(child, document)
            txt = (para.text or "").strip()
            if not txt:
                continue
            style_name = (para.style.name if para.style is not None else "").lower()
            if "title" in style_name or style_name.startswith("heading 1") or style_name == "标题 1":
                sec_idx += 1
                blocks.append(f"<!-- cp:loc=章节 {sec_idx} -->\n# {txt}")
            elif style_name.startswith("heading 2") or style_name == "标题 2":
                blocks.append(f"## {txt}")
            elif style_name.startswith("heading 3") or style_name == "标题 3":
                blocks.append(f"### {txt}")
            elif style_name.startswith("heading") or "标题" in style_name:
                blocks.append(f"#### {txt}")
            elif "list" in style_name:
                blocks.append(f"- {txt}")
            elif "code" in style_name:
                blocks.append(f"```\n{txt}\n```")
            else:
                blocks.append(txt)
        elif child.tag == qn("w:tbl"):
            tbl = Table(child, document)
            rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
            md_tbl = _rows_to_gfm_table(rows)
            if md_tbl:
                blocks.append(md_tbl)
                table_count += 1

    final_md = _clean_markdown("\n\n".join(blocks))
    if not final_md:
        raise ParseRejected(ErrorKind.EMPTY, "DOCX 文档中未提取到有效文字。")
    return final_md, {
        "parser": "python-docx-gfm",
        "page_count": max(1, sec_idx or (len(final_md) // 1800 + 1)),
        "table_count": table_count,
    }


def _parse_pptx(raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    check_zip_archive(raw, policy)
    from pptx import Presentation

    prs = Presentation(io.BytesIO(raw))
    slides_md: list[str] = []
    table_count = 0
    slide_count = len(prs.slides)

    for idx, slide in enumerate(prs.slides, start=1):
        parts: list[str] = [f"<!-- cp:loc=幻灯片 {idx} -->"]
        title_txt = ""
        if slide.shapes.title is not None and slide.shapes.title.text:
            title_txt = slide.shapes.title.text.strip()
        parts.append(f"## 幻灯片 {idx}" + (f"：{title_txt}" if title_txt else ""))

        for shape in slide.shapes:
            if shape == slide.shapes.title:
                continue
            if getattr(shape, "has_table", False):
                rows = [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
                md_tbl = _rows_to_gfm_table(rows)
                if md_tbl:
                    parts.append(md_tbl)
                    table_count += 1
            elif getattr(shape, "has_text_frame", False):
                lines = [p.text.strip() for p in shape.text_frame.paragraphs if p.text and p.text.strip()]
                if lines:
                    parts.append("\n".join(lines))

        if getattr(slide, "has_notes_slide", False):
            try:
                notes_txt = (slide.notes_slide.notes_text_frame.text or "").strip()
            except Exception:
                notes_txt = ""
            if notes_txt:
                parts.append("### 演讲者备注\n" + notes_txt)

        if len(parts) > 2 or title_txt:
            slides_md.append("\n\n".join(parts))

    final_md = _clean_markdown("\n\n".join(slides_md))
    if not final_md:
        raise ParseRejected(ErrorKind.EMPTY, "PPTX 演示文稿中未提取到文字内容。")
    return final_md, {
        "parser": "python-pptx-structured",
        "page_count": max(1, slide_count),
        "table_count": table_count,
    }


def _parse_xlsx_or_xls(suffix: str, raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    if suffix == ".xlsx":
        check_zip_archive(raw, policy)
    from markitdown import MarkItDown

    converter = MarkItDown(enable_plugins=False)
    res = converter.convert_stream(io.BytesIO(raw), file_extension=suffix)
    text = (res.text_content or "").strip()
    if not text:
        raise ParseRejected(ErrorKind.EMPTY, "电子表格中未提取到有效单元格数据。")

    sheet_count = 0
    out_lines: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            sheet_count += 1
            sname = m.group(1).strip()
            out_lines.append(f"<!-- cp:loc=工作表: {sname} -->")
        out_lines.append(line)
    final_md = _clean_markdown("\n".join(out_lines))
    return final_md, {
        "parser": "markitdown-xlsx",
        "page_count": max(1, sheet_count),
        "table_count": max(1, sheet_count),
    }


def _decode_bytes_best_effort(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_csv_or_tsv(suffix: str, raw: bytes) -> tuple[str, dict[str, Any]]:
    text = _decode_bytes_best_effort(raw)
    delim = "\t" if suffix == ".tsv" else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise ParseRejected(ErrorKind.EMPTY, "表格文件中未读取到有效数据行。")
    if len(rows) == 1:
        rows.append([""] * len(rows[0]))
    md_tbl = _rows_to_gfm_table(rows)
    return f"<!-- cp:loc=数据表 -->\n{md_tbl}", {
        "parser": "csv-gfm",
        "page_count": 1,
        "table_count": 1,
        "row_count": len(rows),
    }


def _parse_markitdown_generic(suffix: str, raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    if suffix in _ZIP_CONTAINER_SUFFIXES:
        check_zip_archive(raw, policy)
    from markitdown import MarkItDown

    converter = MarkItDown(enable_plugins=False)
    res = converter.convert_stream(io.BytesIO(raw), file_extension=suffix)
    final_md = _clean_markdown(res.text_content or "")
    if not final_md:
        raise ParseRejected(ErrorKind.EMPTY, f"未能从 {suffix} 文档提取到有效内容。")
    return final_md, {
        "parser": f"markitdown{suffix}",
        "page_count": max(1, len(final_md) // 2000 + 1),
    }


def _parse_python_source(text: str) -> str:
    lines = text.splitlines()
    if not lines:
        return ""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return f"<!-- cp:loc=第 1–{len(lines)} 行 -->\n```python\n{text.strip()}\n```"

    blocks: list[str] = []
    covered_until = 0
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            start = getattr(node, "lineno", 1)
            end = getattr(node, "end_lineno", start)
            if start - 1 > covered_until:
                preamble = "\n".join(lines[covered_until : start - 1]).strip()
                if preamble:
                    blocks.append(
                        f"<!-- cp:loc=第 {covered_until + 1}–{start - 1} 行 -->\n```python\n{preamble}\n```"
                    )
            kind = "class" if isinstance(node, ast.ClassDef) else "def"
            snippet = "\n".join(lines[start - 1 : end]).rstrip()
            doc = ast.get_docstring(node) or ""
            doc_summary = f"\n\n{doc.splitlines()[0].strip()}" if doc.strip() else ""
            blocks.append(
                f"<!-- cp:loc=第 {start}–{end} 行 -->\n## {kind} {node.name}{doc_summary}\n\n```python\n{snippet}\n```"
            )
            covered_until = max(covered_until, end)

    if covered_until < len(lines):
        tail = "\n".join(lines[covered_until:]).strip()
        if tail:
            blocks.append(f"<!-- cp:loc=第 {covered_until + 1}–{len(lines)} 行 -->\n```python\n{tail}\n```")
    return "\n\n".join(blocks)


def _parse_code(suffix: str, raw: bytes) -> tuple[str, dict[str, Any]]:
    text = _decode_bytes_best_effort(raw).replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ParseRejected(ErrorKind.EMPTY, "代码文件为空。")
    if suffix == ".py":
        md = _parse_python_source(text)
        return _clean_markdown(md), {"parser": "python-ast", "page_count": 1}

    lang = _LANG_BY_SUFFIX.get(suffix, "")
    lines = text.splitlines()
    symbol_starts: list[tuple[int, str]] = []
    for idx, ln in enumerate(lines):
        m = _CODE_SYMBOL_RE.match(ln.strip())
        if m:
            symbol_starts.append((idx, m.group(1)))

    if not symbol_starts:
        return (
            f"<!-- cp:loc=第 1–{len(lines)} 行 -->\n```{lang}\n{text.strip()}\n```",
            {"parser": f"code-{lang or 'plain'}", "page_count": 1},
        )

    blocks: list[str] = []
    if symbol_starts[0][0] > 0:
        pre = "\n".join(lines[: symbol_starts[0][0]]).strip()
        if pre:
            blocks.append(f"<!-- cp:loc=第 1–{symbol_starts[0][0]} 行 -->\n```{lang}\n{pre}\n```")

    for s_i, (line_idx, sym_name) in enumerate(symbol_starts):
        end_idx = symbol_starts[s_i + 1][0] if (s_i + 1) < len(symbol_starts) else len(lines)
        snippet = "\n".join(lines[line_idx:end_idx]).rstrip()
        blocks.append(
            f"<!-- cp:loc=第 {line_idx + 1}–{end_idx} 行 -->\n## {sym_name}\n\n```{lang}\n{snippet}\n```"
        )
    return _clean_markdown("\n\n".join(blocks)), {"parser": f"code-{lang or 'symbol'}", "page_count": 1}


def _parse_structured_data(suffix: str, raw: bytes) -> tuple[str, dict[str, Any]]:
    text = _decode_bytes_best_effort(raw).strip()
    if not text:
        raise ParseRejected(ErrorKind.EMPTY, "结构化数据文件为空。")
    if suffix == ".json":
        try:
            obj = json.loads(text)
            pretty = json.dumps(obj, ensure_ascii=False, indent=2)
            return f"<!-- cp:loc=JSON 数据 -->\n```json\n{pretty}\n```", {"parser": "json", "page_count": 1}
        except Exception:
            pass
    lang = suffix.lstrip(".")
    return f"<!-- cp:loc={lang.upper()} 数据 -->\n```{lang}\n{text}\n```", {"parser": lang, "page_count": 1}


def _parse_image(raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    import numpy as np
    from PIL import Image

    try:
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
            if width <= 0 or height <= 0 or max(width, height) > policy.image_edge or width * height > policy.image_pixels:
                raise ParseRejected(ErrorKind.PIXELS, "图片尺寸或像素超过限制，请缩小后上传。")
            ocr = _get_ocr_engine()
            result, _ = ocr(np.array(image.convert("RGB")))
    except ParseRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ParseRejected(ErrorKind.PIXELS, "图片尺寸或像素超过限制，请缩小后上传。") from exc

    if not result:
        raise ParseRejected(ErrorKind.EMPTY, "图片中未识别到文字。")
    lines = [str(item[1]).strip() for item in result if len(item) > 1 and str(item[1]).strip()]
    md = _clean_markdown("\n".join(lines))
    if not md:
        raise ParseRejected(ErrorKind.EMPTY, "图片中未识别到文字。")
    return f"<!-- cp:loc=图片 OCR -->\n{md}", {"parser": "rapidocr-image", "page_count": 1, "ocr_pages": 1}


def _parse_legacy_office(suffix: str, raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    target_ext = ".pptx" if suffix == ".ppt" else ".docx"
    if not soffice:
        raise ParseRejected(
            ErrorKind.INVALID,
            f"当前环境未安装 LibreOffice，暂无法直接转换旧版二进制 {suffix}；请先另存为 {target_ext} 或 .pdf 后上传。",
        )
    with tempfile.TemporaryDirectory(prefix="cp_office_") as tmpdir:
        src = Path(tmpdir) / f"input{suffix}"
        src.write_bytes(raw)
        proc = subprocess.run(
            [soffice, "--headless", "--convert-to", target_ext.lstrip("."), "--outdir", tmpdir, str(src)],
            capture_output=True,
            timeout=min(25, int(policy.wall_seconds)),
            check=False,
        )
        converted = Path(tmpdir) / f"input{target_ext}"
        if proc.returncode != 0 or not converted.is_file():
            raise ParseRejected(ErrorKind.DECODER, f"旧版 {suffix} 转换失败，请另存为 {target_ext} 后重试。")
        converted_bytes = converted.read_bytes()
    if target_ext == ".pptx":
        return _parse_pptx(converted_bytes, policy)
    return _parse_docx(converted_bytes, policy)


def _parse_zip_bundle(raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    check_zip_archive(raw, policy)
    sections: list[str] = []
    parsed_files = 0
    with ZipFile(io.BytesIO(raw)) as archive:
        names = sorted(e.filename for e in archive.infolist() if not e.is_dir())
        for name in names:
            norm = name.replace("\\", "/")
            base = PurePosixPath(norm).name
            if base.startswith(".") or "/__MACOSX/" in f"/{norm}" or norm.startswith("__MACOSX/"):
                continue
            ext = PurePosixPath(norm).suffix.lower()
            if ext in {".zip", ".ppt", ".doc"} or ext not in policy.suffixes:
                continue
            member_bytes = archive.read(name)
            if not member_bytes:
                continue
            try:
                sub_md, _ = _dispatch_markdown(ext, member_bytes, policy)
            except ParseRejected:
                continue
            if sub_md.strip():
                parsed_files += 1
                sections.append(f"<!-- cp:loc={norm} -->\n# {norm}\n\n{sub_md}")
    final_md = _clean_markdown("\n\n".join(sections))
    if not final_md:
        raise ParseRejected(ErrorKind.EMPTY, "ZIP 压缩包内未找到受支持且包含正文的文件。")
    return final_md, {"parser": "zip-bundle", "page_count": max(1, parsed_files), "bundled_files": parsed_files}


def _dispatch_markdown(suffix: str, raw: bytes, policy: ParserPolicy) -> tuple[str, dict[str, Any]]:
    ext = (suffix or "").lower()
    if ext == ".pdf":
        return _parse_pdf(raw, policy)
    if ext == ".docx":
        return _parse_docx(raw, policy)
    if ext == ".pptx":
        return _parse_pptx(raw, policy)
    if ext in {".xlsx", ".xls"}:
        return _parse_xlsx_or_xls(ext, raw, policy)
    if ext in {".csv", ".tsv"}:
        return _parse_csv_or_tsv(ext, raw)
    if ext in {".html", ".htm", ".epub", ".ipynb"}:
        return _parse_markitdown_generic(ext, raw, policy)
    if ext in CODE_SUFFIXES:
        return _parse_code(ext, raw)
    if ext in {".json", ".jsonl", ".xml", ".yaml", ".yml"}:
        return _parse_structured_data(ext, raw)
    if ext in IMAGE_SUFFIXES:
        return _parse_image(raw, policy)
    if ext in {".ppt", ".doc"}:
        return _parse_legacy_office(ext, raw, policy)
    if ext == ".zip":
        return _parse_zip_bundle(raw, policy)

    # Plain text / Markdown / RST / logs
    text = _clean_markdown(_decode_bytes_best_effort(raw))
    if not text:
        raise ParseRejected(ErrorKind.EMPTY, "没有提取到文字内容。")
    return text, {"parser": "markdown-native", "page_count": max(1, len(text) // 2000 + 1)}


def parse_knowledge_bytes_in_process(suffix: str, raw: bytes, policy: ParserPolicy) -> ParseResult:
    """Convert raw file bytes into structured Markdown + parser telemetry (raises ParseRejected on refusal)."""
    md_text, meta = _dispatch_markdown(suffix, raw, policy)
    if not md_text:
        raise ParseRejected(ErrorKind.EMPTY, "没有提取到文字内容。")
    if policy.reject_long_text and len(md_text) > policy.text_chars:
        raise ParseRejected(ErrorKind.LENGTH, f"正文超过 {policy.text_chars:,} 字符，请拆分后上传。")
    warning = ""
    clipped = md_text[: policy.text_chars]
    if len(md_text) > policy.text_chars:
        warning = f"文档内容较长，已截取前 {policy.text_chars:,} 字符入库。"
    return ParseResult(text=clipped, chars=len(md_text), warning=warning, meta=meta)


def strip_internal_locators(markdown_text: str) -> str:
    """Strip internal `<!-- cp:loc=... -->` markers before displaying Markdown to Standard Users."""
    without = _LOCATOR_COMMENT_RE.sub("", markdown_text or "")
    return _clean_markdown(without)


def extract_outline_from_markdown(markdown_text: str) -> list[dict[str, Any]]:
    """Build clean chapter outline (`[{id, level, title, locator_label}]`) from structured Markdown."""
    outline: list[dict[str, Any]] = []
    current_loc = ""
    in_fence = False
    for line in (markdown_text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        loc_m = _LOCATOR_COMMENT_RE.search(stripped)
        if loc_m:
            current_loc = loc_m.group(1).strip()
            continue
        h_m = _HEADING_LINE_RE.match(stripped)
        if h_m:
            level = len(h_m.group(1))
            title = h_m.group(2).strip()
            if title and len(outline) < 200:
                outline.append(
                    {
                        "id": f"sec-{len(outline) + 1}",
                        "level": level,
                        "title": title[:160],
                        "locator_label": current_loc,
                    }
                )
    return outline
