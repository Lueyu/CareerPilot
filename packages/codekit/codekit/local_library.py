"""In-place SQLite FTS5 indexer for local document collections (`library-index/<collection>.sqlite`).

Indexes file path + mtime + redacted extracted text WITHOUT copying original user files.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree

from codekit.sources import _SECRET_NAME, _SKIP_NAMES, _SKIP_PARTS, redact_source

_DOC_EXTENSIONS = frozenset({
    ".md", ".markdown", ".txt", ".rst", ".json", ".yaml", ".yml", ".toml",
    ".py", ".ts", ".tsx", ".js", ".go", ".java", ".sql", ".pdf", ".docx",
    ".pptx", ".xlsx", ".ipynb", ".parquet", ".sqlite", ".db",
})
MAX_LIBRARY_FILE_BYTES = 512 * 1024 * 1024  # 512 MB streaming cap on local host (>10MB cap lifted)


def _extract_pptx_stream(path: Path) -> str:
    slides_text: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        slide_names = sorted(
            name for name in zf.namelist() if name.startswith("ppt/slides/slide") and name.endswith(".xml")
        )[:120]
        for idx, sname in enumerate(slide_names, start=1):
            with zf.open(sname) as fh:
                root = ElementTree.parse(fh).getroot()
            tokens = [n.text.strip() for n in root.iter() if n.text and n.text.strip()]
            if tokens:
                slides_text.append(f"[Slide {idx}] " + " ".join(tokens))
    return "\n".join(slides_text)


def _extract_xlsx_stream(path: Path) -> str:
    sheets_text: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            with zf.open("xl/sharedStrings.xml") as sfh:
                sroot = ElementTree.parse(sfh).getroot()
            for si in sroot:
                vals = [t.text for t in si.iter() if t.tag.endswith("}t") and t.text]
                shared.append("".join(vals))
        sheet_names = sorted(
            name for name in zf.namelist() if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        )[:32]
        for idx, sname in enumerate(sheet_names, start=1):
            with zf.open(sname) as fh:
                root = ElementTree.parse(fh).getroot()
            rows_out: list[str] = []
            for row_el in list(root.iter()):
                if not row_el.tag.endswith("}row"):
                    continue
                cells: list[str] = []
                for c_el in row_el:
                    c_type = c_el.attrib.get("t", "")
                    v_text = ""
                    for child in c_el:
                        if child.tag.endswith(("}v", "}t")) and child.text:
                            v_text += child.text
                    if c_type == "s" and v_text.isdigit() and int(v_text) < len(shared):
                        v_text = shared[int(v_text)]
                    if v_text.strip():
                        cells.append(v_text.strip())
                if cells:
                    rows_out.append(" | ".join(cells))
                if len(rows_out) >= 200:
                    break
            if rows_out:
                sheets_text.append(f"[Sheet {idx}]\n" + "\n".join(rows_out))
    return "\n\n".join(sheets_text)


def _extract_ipynb_stream(path: Path) -> str:
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        nb = json.load(fh)
    cells = nb.get("cells") if isinstance(nb, dict) else []
    parts: list[str] = []
    for idx, cell in enumerate((cells or [])[:200], start=1):
        if not isinstance(cell, dict):
            continue
        ctype = str(cell.get("cell_type") or "code")
        src = cell.get("source") or []
        body = "".join(src) if isinstance(src, list) else str(src)
        if body.strip():
            parts.append(f"[{ctype} #{idx}]\n{body.strip()}")
    return "\n\n".join(parts)


def _extract_sqlite_stream(path: Path, *, scratch_dir: Path | None = None) -> str:
    work_path = path
    if scratch_dir is not None:
        scratch_dir.mkdir(parents=True, exist_ok=True)
        work_path = scratch_dir / f"ro_{path.name}"
        shutil.copyfile(path, work_path)
    uri = f"file:{quote(work_path.as_posix())}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name LIMIT 30"
            ).fetchall()
        ]
        blocks: list[str] = []
        for tbl in tables:
            safe_tbl = tbl.replace('"', '""')
            cols = [c[1] for c in conn.execute(f'PRAGMA table_info("{safe_tbl}")').fetchall()]
            cnt = conn.execute(f'SELECT COUNT(*) FROM "{safe_tbl}"').fetchone()[0]
            samples = conn.execute(f'SELECT * FROM "{safe_tbl}" LIMIT 5').fetchall()
            sample_lines = [" | ".join(str(v)[:120] for v in row) for row in samples]
            blocks.append(f"[Table {tbl}] cols={cols} rows={cnt}\n" + "\n".join(sample_lines))
        return "\n\n".join(blocks)
    finally:
        conn.close()


def _extract_parquet_stream(path: Path) -> str:
    try:
        import pyarrow.parquet as pq  # type: ignore[import-not-found]

        pf = pq.ParquetFile(path)
        schema_str = str(pf.schema_arrow)
        batch = next(pf.iter_batches(batch_size=10), None)
        preview = batch.to_pydict() if batch is not None else {}
        return f"[Parquet rows={pf.metadata.num_rows}]\n{schema_str}\nSample: {json.dumps(preview, default=str)[:4000]}"
    except Exception:
        pass
    with path.open("rb") as fh:
        head = fh.read(4096)
        size = path.stat().st_size
        tail = b""
        if size > 4096:
            fh.seek(max(0, size - 16384))
            tail = fh.read(16384)
    tokens = [m.decode("utf-8", errors="ignore") for m in re.findall(rb"[A-Za-z0-9_./:-]{4,80}", head + b" " + tail)]
    dedup = list(dict.fromkeys(t for t in tokens if t != "PAR1"))[:120]
    return f"[Parquet file={path.name} bytes={size}] tokens={' '.join(dedup)}"


def extract_heterogeneous_document(path: Path, *, scratch_dir: Path | None = None) -> dict[str, Any]:
    """Stream-extract redacted text & metadata from heterogeneous host files (>10MB supported)."""
    st = path.stat()
    if st.st_size > MAX_LIBRARY_FILE_BYTES:
        raise ValueError(f"File exceeds {MAX_LIBRARY_FILE_BYTES} byte host limit: {path}")
    suf = path.suffix.lower()
    text = _extract_document_text(path, scratch_dir=scratch_dir) or ""
    return {
        "name": path.name,
        "format": suf.lstrip(".") or "text",
        "size_bytes": int(st.st_size),
        "line_count": max(1, len(text.splitlines())) if text else 0,
        "text": text,
    }


def _extract_document_text(path: Path, *, scratch_dir: Path | None = None) -> str | None:
    suf = path.suffix.lower()
    try:
        st_size = path.stat().st_size
        if st_size > MAX_LIBRARY_FILE_BYTES:
            return None
    except OSError:
        return None

    try:
        if suf == ".pptx":
            text = _extract_pptx_stream(path)
            return redact_source(text) if text else ""
        if suf == ".xlsx":
            text = _extract_xlsx_stream(path)
            return redact_source(text) if text else ""
        if suf == ".ipynb":
            text = _extract_ipynb_stream(path)
            return redact_source(text) if text else ""
        if suf in (".sqlite", ".db"):
            text = _extract_sqlite_stream(path, scratch_dir=scratch_dir)
            return redact_source(text) if text else ""
        if suf == ".parquet":
            text = _extract_parquet_stream(path)
            return redact_source(text) if text else ""
        if suf == ".docx":
            with zipfile.ZipFile(path, "r") as zf:
                with zf.open("word/document.xml") as dfh:
                    root = ElementTree.parse(dfh).getroot()
            text = " ".join(n.text.strip() for n in root.iter() if n.text and n.text.strip())
            return redact_source(text) if text else None
        if suf == ".pdf":
            try:
                import pypdf  # type: ignore[import-not-found]

                with path.open("rb") as pfh:
                    reader = pypdf.PdfReader(pfh)
                    pages = [(p.extract_text() or "").strip() for p in reader.pages[:80]]
                text = "\n\n".join(t for t in pages if t)
                if text:
                    return redact_source(text)
            except Exception:
                pass
            with path.open("rb") as pfh:
                sample = pfh.read(min(st_size, 2 * 1024 * 1024))
            return redact_source(sample.decode("utf-8", errors="replace"))
    except Exception:
        return None

    try:
        with path.open("rb") as fh:
            raw = fh.read(min(st_size, 8 * 1024 * 1024))
    except OSError:
        return None
    if b"\x00" in raw:
        return None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return redact_source(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    return None


def _fts_query(raw: str) -> str:
    tokens = [tok for tok in re.findall(r"[A-Za-z0-9_\u4e00-\u9fff]+", raw or "") if tok]
    if not tokens:
        return ""
    return " OR ".join(f'"{t}"' for t in tokens[:12])


def _is_eligible_doc(root: Path, fpath: Path) -> bool:
    if fpath.is_symlink() or not fpath.is_file():
        return False
    try:
        rel = fpath.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return False
    if "\\" in rel or any(ord(c) < 32 for c in rel) or ":" in rel or rel.startswith("/"):
        return False
    parts = rel.split("/")
    if any(p in ("", ".", "..") or p.casefold() in _SKIP_PARTS for p in parts):
        return False
    name = parts[-1].casefold()
    if name.startswith(".env") or name in _SKIP_NAMES or _SECRET_NAME.search(name):
        return False
    suf = PurePosixPath(name).suffix
    return suf in _DOC_EXTENSIONS


class LocalLibraryIndex:
    """In-place SQLite FTS5 collection indexer (path + mtime + extracted text; zero file copies)."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                path TEXT PRIMARY KEY,
                mtime_ns INTEGER NOT NULL,
                size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                title TEXT NOT NULL,
                line_count INTEGER NOT NULL,
                indexed_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS document_texts (
                path TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                FOREIGN KEY (path) REFERENCES documents(path) ON DELETE CASCADE
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
                path,
                title,
                content,
                tokenize='unicode61'
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> LocalLibraryIndex:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def _delete_doc(self, path_str: str) -> None:
        self._conn.execute("DELETE FROM documents_fts WHERE path = ?", (path_str,))
        self._conn.execute("DELETE FROM document_texts WHERE path = ?", (path_str,))
        self._conn.execute("DELETE FROM documents WHERE path = ?", (path_str,))

    def sync_collection(self, collection_dir: Path | str) -> dict[str, int]:
        """Incrementally index files under `collection_dir` in-place via path + mtime."""
        root = Path(collection_dir).resolve()
        if not root.is_dir():
            raise ValueError(f"Collection directory does not exist: {collection_dir}")

        existing = {
            row["path"]: (row["mtime_ns"], row["size_bytes"])
            for row in self._conn.execute("SELECT path, mtime_ns, size_bytes FROM documents").fetchall()
        }
        seen_paths: set[str] = set()
        indexed = 0
        updated = 0
        unchanged = 0

        for fpath in sorted(root.rglob("*")):
            if not _is_eligible_doc(root, fpath):
                continue
            p_str = str(fpath.resolve())
            seen_paths.add(p_str)
            try:
                st = fpath.stat()
            except OSError:
                continue
            prev = existing.get(p_str)
            if prev == (int(st.st_mtime_ns), int(st.st_size)):
                unchanged += 1
                continue
            text = _extract_document_text(fpath)
            if text is None:
                continue
            title = next((ln.lstrip("# ").strip()[:120] for ln in text.splitlines() if ln.strip()), fpath.name)
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            line_count = len(text.splitlines())
            now_iso = datetime.now(timezone.utc).isoformat()

            self._delete_doc(p_str)
            self._conn.execute(
                "INSERT INTO documents(path, mtime_ns, size_bytes, sha256, title, line_count, indexed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (p_str, int(st.st_mtime_ns), int(st.st_size), digest, title, line_count, now_iso),
            )
            self._conn.execute("INSERT INTO document_texts(path, content) VALUES (?, ?)", (p_str, text))
            self._conn.execute("INSERT INTO documents_fts(path, title, content) VALUES (?, ?, ?)", (p_str, title, text))
            if prev is None:
                indexed += 1
            else:
                updated += 1

        deleted = 0
        for dead in sorted(set(existing) - seen_paths):
            self._delete_doc(dead)
            deleted += 1

        self._conn.commit()
        return {"indexed": indexed, "updated": updated, "deleted": deleted, "unchanged": unchanged}

    def search(self, query: str, *, limit: int = 10, allow_excerpts: bool = True) -> list[dict[str, Any]]:
        """Search indexed collection via FTS5 BM25; omits text excerpts when `allow_excerpts=False`."""
        fts_q = _fts_query(query)
        if not fts_q:
            return []
        cap = max(1, min(int(limit), 50))
        rows = self._conn.execute(
            """
            SELECT d.path, d.title, d.line_count, t.content, bm25(documents_fts) AS rank
            FROM documents_fts
            JOIN documents d ON d.path = documents_fts.path
            JOIN document_texts t ON t.path = d.path
            WHERE documents_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (fts_q, cap),
        ).fetchall()
        q_tokens = [tok.lower() for tok in re.findall(r"[A-Za-z0-9_\u4e00-\u9fff]+", query)]
        results: list[dict[str, Any]] = []
        for row in rows:
            lines = (row["content"] or "").splitlines()
            hit_line = 1
            for idx, ln in enumerate(lines, start=1):
                low = ln.lower()
                if any(tok in low for tok in q_tokens):
                    hit_line = idx
                    break
            excerpt = ""
            if allow_excerpts and lines:
                start = max(1, hit_line - 1)
                end = min(len(lines), hit_line + 2)
                excerpt = "\n".join(f"{n}: {lines[n - 1]}" for n in range(start, end + 1))[:500]
            results.append({
                "path": row["path"],
                "title": row["title"],
                "line": hit_line,
                "line_count": row["line_count"],
                "score": float(-row["rank"]),
                "excerpt": excerpt,
                "excerpt_omitted": not allow_excerpts,
            })
        return results
