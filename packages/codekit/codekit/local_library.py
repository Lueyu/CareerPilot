"""In-place SQLite FTS5 indexer for local document collections (`library-index/<collection>.sqlite`).

Indexes file path + mtime + redacted extracted text WITHOUT copying original user files.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import io
from pathlib import Path, PurePosixPath
import re
import sqlite3
from typing import Any
from xml.etree import ElementTree
import zipfile

from codekit.sources import _SECRET_NAME, _SKIP_NAMES, _SKIP_PARTS, redact_source

_DOC_EXTENSIONS = frozenset({
    ".md", ".markdown", ".txt", ".rst", ".json", ".yaml", ".yml", ".toml",
    ".py", ".ts", ".tsx", ".js", ".go", ".java", ".sql", ".pdf", ".docx",
})
MAX_LIBRARY_FILE_BYTES = 10 * 1024 * 1024


def _extract_document_text(path: Path) -> str | None:
    suf = path.suffix.lower()
    try:
        if path.stat().st_size > MAX_LIBRARY_FILE_BYTES:
            return None
        raw = path.read_bytes()
    except OSError:
        return None

    if suf == ".pdf":
        try:
            import pypdf  # type: ignore[import-not-found]

            pages = [p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(raw)).pages[:60]]
            text = "\n\n".join(t.strip() for t in pages if t.strip())
            if text:
                return redact_source(text)
        except Exception:
            pass
        return redact_source(raw.decode("utf-8", errors="replace"))

    if suf == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
                root = ElementTree.fromstring(zf.read("word/document.xml"))
            text = " ".join(n.text.strip() for n in root.iter() if n.text and n.text.strip())
            if text:
                return redact_source(text)
        except Exception:
            pass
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
