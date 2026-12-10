"""Artifact-only semantic vector index (`sqlite-vec` optional with pure Python cosine fallback).

NEVER chunks or embeds raw repository source files; embeds only analysis artifacts
(module summaries, cited claims, key paths, narratives, Q&A) and auto-reindexes when
`embedding_model_id` or `dim` changes.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
import struct
from typing import Any

from codekit.sources import redact_source

ALLOWED_ARTIFACT_KINDS = frozenset({
    "module_summary",
    "cited_claim",
    "key_path",
    "narrative",
    "qa",
})

EmbedFn = Callable[[Sequence[str]], Sequence[Sequence[float]]]

try:
    import sqlite_vec  # type: ignore[import-not-found]
except ImportError:
    sqlite_vec = None


def _pack_f32(vec: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *(float(x) for x in vec))


def _unpack_f32(blob: bytes) -> list[float]:
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob))


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (na * nb)


class ArtifactSemanticIndex:
    """SQLite-backed semantic index restricted strictly to analysis artifacts."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._vec_enabled = False
        if sqlite_vec is not None:
            try:
                self._conn.enable_load_extension(True)
                sqlite_vec.load(self._conn)
                self._conn.enable_load_extension(False)
                self._vec_enabled = True
            except Exception:
                self._vec_enabled = False
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS semantic_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS semantic_artifacts (
                artifact_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                text TEXT NOT NULL,
                citations_json TEXT NOT NULL,
                meta_json TEXT NOT NULL,
                vector_blob BLOB NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> ArtifactSemanticIndex:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def metadata(self) -> dict[str, Any]:
        rows = {row["key"]: row["value"] for row in self._conn.execute("SELECT key, value FROM semantic_meta").fetchall()}
        return {
            "embedding_model_id": rows.get("embedding_model_id"),
            "dim": int(rows["dim"]) if rows.get("dim") else None,
            "sqlite_vec": self._vec_enabled,
            "artifact_count": self._conn.execute("SELECT COUNT(*) FROM semantic_artifacts").fetchone()[0],
        }

    def _set_model_meta(self, embedding_model_id: str, dim: int) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        for k, v in (
            ("embedding_model_id", embedding_model_id),
            ("dim", str(int(dim))),
            ("updated_at", now_iso),
        ):
            self._conn.execute(
                "INSERT INTO semantic_meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, v),
            )

    def ensure_model(self, *, embed_fn: EmbedFn, embedding_model_id: str, dim: int) -> bool:
        """Auto-reindex all stored artifacts if `embedding_model_id` or `dim` changed."""
        if dim <= 0 or not embedding_model_id:
            raise ValueError("embedding_model_id and positive dim are required")
        meta = self.metadata()
        if meta["embedding_model_id"] == embedding_model_id and meta["dim"] == int(dim):
            return False
        rows = self._conn.execute("SELECT artifact_id, text FROM semantic_artifacts ORDER BY artifact_id").fetchall()
        if rows:
            texts = [r["text"] for r in rows]
            vectors = embed_fn(texts)
            if len(vectors) != len(rows):
                raise ValueError("embed_fn returned unexpected vector count")
            now_iso = datetime.now(timezone.utc).isoformat()
            for row, vec in zip(rows, vectors):
                if len(vec) != dim:
                    raise ValueError(f"Expected vector dim {dim}, got {len(vec)}")
                self._conn.execute(
                    "UPDATE semantic_artifacts SET vector_blob = ?, updated_at = ? WHERE artifact_id = ?",
                    (_pack_f32(vec), now_iso, row["artifact_id"]),
                )
        self._set_model_meta(embedding_model_id, dim)
        self._conn.commit()
        return bool(rows)

    def upsert_artifacts(
        self,
        artifacts: Sequence[Mapping[str, Any]],
        *,
        embed_fn: EmbedFn,
        embedding_model_id: str,
        dim: int,
    ) -> int:
        """Validate artifact kinds, ensure model alignment, and store embedded artifacts."""
        validated: list[dict[str, Any]] = []
        for item in artifacts:
            kind = str(item.get("kind") or "")
            if kind not in ALLOWED_ARTIFACT_KINDS:
                raise ValueError(
                    f"Semantic index refuses non-artifact kind {kind!r}; "
                    f"allowed kinds: {sorted(ALLOWED_ARTIFACT_KINDS)}"
                )
            aid = str(item.get("artifact_id") or "").strip()
            text = redact_source(str(item.get("text") or "").strip())
            if not aid or not text:
                raise ValueError("Artifact requires non-empty artifact_id and text")
            validated.append({
                "artifact_id": aid,
                "kind": kind,
                "text": text,
                "citations_json": json.dumps(list(item.get("citations") or []), ensure_ascii=False),
                "meta_json": json.dumps(dict(item.get("meta") or {}), ensure_ascii=False),
            })

        self.ensure_model(embed_fn=embed_fn, embedding_model_id=embedding_model_id, dim=dim)
        if not validated:
            return 0
        vectors = embed_fn([v["text"] for v in validated])
        if len(vectors) != len(validated):
            raise ValueError("embed_fn returned unexpected vector count")
        now_iso = datetime.now(timezone.utc).isoformat()
        for entry, vec in zip(validated, vectors):
            if len(vec) != dim:
                raise ValueError(f"Expected vector dim {dim}, got {len(vec)}")
            self._conn.execute(
                """
                INSERT INTO semantic_artifacts(artifact_id, kind, text, citations_json, meta_json, vector_blob, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(artifact_id) DO UPDATE SET
                    kind = excluded.kind,
                    text = excluded.text,
                    citations_json = excluded.citations_json,
                    meta_json = excluded.meta_json,
                    vector_blob = excluded.vector_blob,
                    updated_at = excluded.updated_at
                """,
                (
                    entry["artifact_id"],
                    entry["kind"],
                    entry["text"],
                    entry["citations_json"],
                    entry["meta_json"],
                    _pack_f32(vec),
                    now_iso,
                ),
            )
        self._conn.commit()
        return len(validated)

    def search(
        self,
        query: str,
        *,
        embed_fn: EmbedFn,
        embedding_model_id: str,
        dim: int,
        top_k: int = 10,
        kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search analysis artifacts by cosine similarity, auto-reindexing on model change."""
        self.ensure_model(embed_fn=embed_fn, embedding_model_id=embedding_model_id, dim=dim)
        q_vecs = embed_fn([query])
        if not q_vecs or len(q_vecs[0]) != dim:
            raise ValueError("embed_fn failed to produce query vector of expected dim")
        q_vec = [float(x) for x in q_vecs[0]]

        if kind is not None:
            if kind not in ALLOWED_ARTIFACT_KINDS:
                raise ValueError(f"Unsupported artifact kind filter: {kind!r}")
            rows = self._conn.execute(
                "SELECT artifact_id, kind, text, citations_json, meta_json, vector_blob FROM semantic_artifacts WHERE kind = ?",
                (kind,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT artifact_id, kind, text, citations_json, meta_json, vector_blob FROM semantic_artifacts"
            ).fetchall()

        scored: list[dict[str, Any]] = []
        for row in rows:
            vec = _unpack_f32(row["vector_blob"])
            score = cosine_similarity(q_vec, vec)
            scored.append({
                "artifact_id": row["artifact_id"],
                "kind": row["kind"],
                "text": row["text"],
                "citations": json.loads(row["citations_json"]),
                "meta": json.loads(row["meta_json"]),
                "score": float(score),
            })
        scored.sort(key=lambda item: (-item["score"], item["artifact_id"]))
        return scored[: max(1, int(top_k))]
