"""Tests for codekit.cache (5 GB LRU eviction + clean project delete) and codekit.local_library."""
from __future__ import annotations

import os
from pathlib import Path
import time

from codekit.cache import DEFAULT_CACHE_MAX_BYTES, CacheManager
from codekit.local_library import LocalLibraryIndex


def test_cache_manager_default_5gb_lru_eviction_and_clean_project_delete(tmp_path: Path):
    assert DEFAULT_CACHE_MAX_BYTES == 5 * 1024 * 1024 * 1024

    cache = CacheManager(tmp_path, max_bytes=1000)
    repos = cache.repos_dir
    index = cache.index_dir
    repos.mkdir(parents=True, exist_ok=True)
    index.mkdir(parents=True, exist_ok=True)

    # Create 3 cached projects: p1 (oldest), p2 (middle), p3 (newest)
    for idx, key in enumerate(("p1", "p2", "p3"), start=1):
        rdir = repos / "github.com" / "org" / key
        rdir.mkdir(parents=True)
        (rdir / "blob.bin").write_bytes(b"x" * 350)
        idx_file = index / f"{key}@{'a'*40}.sqlite"
        idx_file.write_bytes(b"y" * 100)
        cache.register_project(key, repo_dir=rdir, index_paths=[idx_file], accessed_at=float(idx * 100))

    # Touch p1 so p2 becomes the LRU
    cache.touch("p1", accessed_at=400.0)
    evicted = cache.evict_lru()
    assert "p2" in evicted["evicted_keys"]
    assert not (repos / "github.com" / "org" / "p2").exists()
    assert not (index / f"p2@{'a'*40}.sqlite").exists()
    assert (repos / "github.com" / "org" / "p1").exists()
    assert (repos / "github.com" / "org" / "p3").exists()

    # Delete project p1 cleanly deletes both cloned source and index
    deleted = cache.delete_project_artifacts("p1")
    assert deleted["freed_bytes"] >= 450
    assert not (repos / "github.com" / "org" / "p1").exists()
    assert not (index / f"p1@{'a'*40}.sqlite").exists()
    cache.close()


def test_local_library_indexes_in_place_without_copying_and_respects_allow_excerpts(tmp_path: Path):
    docs_dir = tmp_path / "my-notes"
    docs_dir.mkdir()
    note1 = docs_dir / "rag_eval.md"
    note1.write_text("# RAG Evaluation\nRAGAS faithfulness and context recall metrics.\n", encoding="utf-8")
    note2 = docs_dir / "notes.txt"
    note2.write_text("OPENAI_API_KEY=sk-1234567890abcdefghijklmnop\nNotes about vector DB.\n", encoding="utf-8")
    skipped_secret = docs_dir / "secrets.txt"
    skipped_secret.write_text("SHOULD_NOT_INDEX=1\n", encoding="utf-8")

    db_path = tmp_path / "library-index" / "study.sqlite"
    lib = LocalLibraryIndex(db_path)
    stats = lib.sync_collection(docs_dir)
    assert stats["indexed"] == 2
    assert lib.search("SHOULD_NOT_INDEX", allow_excerpts=True) == []
    # In-place indexing: no copied files created under library-index/
    assert [p.name for p in db_path.parent.iterdir() if not p.name.startswith("study.sqlite")] == []

    res_excerpts = lib.search("faithfulness", allow_excerpts=True)
    assert len(res_excerpts) == 1
    assert res_excerpts[0]["path"] == str(note1)
    assert "faithfulness" in res_excerpts[0]["excerpt"]

    res_no_excerpts = lib.search("faithfulness", allow_excerpts=False)
    assert len(res_no_excerpts) == 1
    assert res_no_excerpts[0]["excerpt"] == ""
    assert res_no_excerpts[0]["path"] == str(note1)
    assert "line" in res_no_excerpts[0]

    # Secrets redacted before indexing
    sec_hits = lib.search("vector DB", allow_excerpts=True)
    assert len(sec_hits) == 1
    assert "sk-1234567890" not in sec_hits[0]["excerpt"]

    # Incremental mtime update & file deletion
    time.sleep(0.02)
    note1.write_text("# RAG Evaluation v2\nBM25 hybrid reranker ablation.\n", encoding="utf-8")
    os.utime(note1, (time.time() + 5, time.time() + 5))
    note2.unlink()
    stats2 = lib.sync_collection(docs_dir)
    assert stats2["updated"] == 1
    assert stats2["deleted"] == 1
    assert lib.search("reranker", allow_excerpts=True)[0]["path"] == str(note1)
    assert lib.search("vector DB", allow_excerpts=True) == []
    lib.close()
