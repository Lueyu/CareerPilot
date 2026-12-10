"""5 GB LRU cache manager across `repos/` & `index/` plus clean project deletion."""
from __future__ import annotations

from collections.abc import Sequence
import json
from pathlib import Path
import re
import shutil
import sqlite3
import time
from typing import Any

DEFAULT_CACHE_MAX_BYTES = 5 * 1024 * 1024 * 1024  # 5 GB


def _path_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for child in path.rglob("*"):
        if child.is_file() and not child.is_symlink():
            try:
                total += child.stat().st_size
            except OSError:
                continue
    return total


def _safe_under_root(root: Path, candidate: Path) -> bool:
    try:
        resolved_root = root.resolve()
        resolved = candidate.resolve()
        return resolved != resolved_root and resolved.is_relative_to(resolved_root)
    except OSError:
        return False


def _remove_target(root: Path, target: Path) -> int:
    if not target.exists() or not _safe_under_root(root, target):
        return 0
    freed = _path_bytes(target)
    if target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
    else:
        target.unlink(missing_ok=True)
    return freed


class CacheManager:
    """Manages local cloned repos and versioned indexes with 5 GB default LRU eviction."""

    def __init__(self, cache_root: Path | str, *, max_bytes: int = DEFAULT_CACHE_MAX_BYTES) -> None:
        self.root = Path(cache_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.repos_dir = self.root / "repos"
        self.index_dir = self.root / "index"
        self.repos_dir.mkdir(parents=True, exist_ok=True)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max(1, int(max_bytes))
        self._db_path = self.root / "cache_lru.sqlite"
        self._conn = sqlite3.connect(str(self._db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cache_entries (
                repo_key TEXT PRIMARY KEY,
                repo_dir TEXT,
                index_paths_json TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                last_accessed_at REAL NOT NULL,
                pinned INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> CacheManager:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def register_project(
        self,
        repo_key: str,
        *,
        repo_dir: Path | str | None = None,
        index_paths: Sequence[Path | str] = (),
        accessed_at: float | None = None,
        pinned: bool = False,
    ) -> dict[str, Any]:
        clean_key = repo_key.strip()
        if not clean_key:
            raise ValueError("repo_key must not be empty")
        r_str = str(Path(repo_dir).resolve()) if repo_dir else ""
        idx_list = [str(Path(p).resolve()) for p in index_paths]
        size = (_path_bytes(Path(r_str)) if r_str else 0) + sum(_path_bytes(Path(p)) for p in idx_list)
        ts = float(accessed_at if accessed_at is not None else time.time())
        self._conn.execute(
            """
            INSERT INTO cache_entries(repo_key, repo_dir, index_paths_json, size_bytes, last_accessed_at, pinned)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(repo_key) DO UPDATE SET
                repo_dir = CASE WHEN excluded.repo_dir != '' THEN excluded.repo_dir ELSE cache_entries.repo_dir END,
                index_paths_json = excluded.index_paths_json,
                size_bytes = excluded.size_bytes,
                last_accessed_at = excluded.last_accessed_at,
                pinned = excluded.pinned
            """,
            (clean_key, r_str, json.dumps(idx_list), size, ts, int(bool(pinned))),
        )
        self._conn.commit()
        return {"repo_key": clean_key, "size_bytes": size, "last_accessed_at": ts}

    def touch(self, repo_key: str, *, accessed_at: float | None = None) -> bool:
        ts = float(accessed_at if accessed_at is not None else time.time())
        cur = self._conn.execute(
            "UPDATE cache_entries SET last_accessed_at = ? WHERE repo_key = ?",
            (ts, repo_key.strip()),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def total_bytes(self) -> int:
        return _path_bytes(self.repos_dir) + _path_bytes(self.index_dir)

    def evict_lru(self, target_bytes: int | None = None) -> dict[str, Any]:
        limit = self.max_bytes if target_bytes is None else max(0, int(target_bytes))
        current = self.total_bytes()
        evicted: list[str] = []
        freed_total = 0
        if current <= limit:
            return {"evicted_keys": evicted, "freed_bytes": 0, "remaining_bytes": current}

        rows = self._conn.execute(
            "SELECT repo_key, repo_dir, index_paths_json FROM cache_entries WHERE pinned = 0 ORDER BY last_accessed_at ASC, repo_key ASC"
        ).fetchall()
        for row in rows:
            if current <= limit:
                break
            freed = 0
            if row["repo_dir"]:
                freed += _remove_target(self.repos_dir, Path(row["repo_dir"]))
            for idx_p in json.loads(row["index_paths_json"]):
                freed += _remove_target(self.index_dir, Path(idx_p))
            self._conn.execute("DELETE FROM cache_entries WHERE repo_key = ?", (row["repo_key"],))
            evicted.append(row["repo_key"])
            freed_total += freed
            current = self.total_bytes()
        self._conn.commit()
        return {"evicted_keys": evicted, "freed_bytes": freed_total, "remaining_bytes": current}

    def delete_project_artifacts(self, repo_key: str) -> dict[str, Any]:
        """Delete both cloned source under `repos/` and versioned index files under `index/`."""
        clean_key = repo_key.strip()
        if not clean_key:
            raise ValueError("repo_key must not be empty")
        deleted_repos: list[str] = []
        deleted_indexes: list[str] = []
        freed_bytes = 0

        row = self._conn.execute(
            "SELECT repo_dir, index_paths_json FROM cache_entries WHERE repo_key = ?",
            (clean_key,),
        ).fetchone()
        if row is not None:
            if row["repo_dir"]:
                p = Path(row["repo_dir"])
                b = _remove_target(self.repos_dir, p)
                if b or not p.exists():
                    deleted_repos.append(str(p))
                    freed_bytes += b
            for raw_idx in json.loads(row["index_paths_json"]):
                p = Path(raw_idx)
                b = _remove_target(self.index_dir, p)
                if b or not p.exists():
                    deleted_indexes.append(str(p))
                    freed_bytes += b
            self._conn.execute("DELETE FROM cache_entries WHERE repo_key = ?", (clean_key,))
            self._conn.commit()

        # Also clean up any matching index/<repo>@*.sqlite or repos/.../<repo>
        safe_slug = re.sub(r"[^A-Za-z0-9._-]+", "_", clean_key).strip("._-")
        if safe_slug:
            for idx_file in list(self.index_dir.glob(f"{safe_slug}@*.sqlite*")):
                b = _remove_target(self.index_dir, idx_file)
                if b:
                    deleted_indexes.append(str(idx_file))
                    freed_bytes += b
            for cand_dir in list(self.repos_dir.rglob(safe_slug)):
                if cand_dir.is_dir():
                    b = _remove_target(self.repos_dir, cand_dir)
                    if b:
                        deleted_repos.append(str(cand_dir))
                        freed_bytes += b

        return {
            "repo_key": clean_key,
            "deleted_repos": sorted(set(deleted_repos)),
            "deleted_indexes": sorted(set(deleted_indexes)),
            "freed_bytes": freed_bytes,
        }
