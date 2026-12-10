"""Tests for Task A2: authored_documents ORM/migration and AuthoredStore dual-topology adapter."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import select

from app.models import AuthoredDocument
from app.platform.workspace.authored_store import (
    AuthoredDoc,
    AuthoredSecretRejectedError,
    AuthoredVersionConflictError,
    DbDocumentStore,
    LocalFileStore,
    get_authored_store,
)


def _parse_yaml(content: str) -> dict[str, Any]:
    parsed = yaml.safe_load(content)
    if not isinstance(parsed, dict):
        raise ValueError("Expected YAML mapping")
    return parsed


@pytest.mark.asyncio
async def test_db_document_store_versioning_listing_delete_and_validation(db_session, test_workspace) -> None:
    store = DbDocumentStore(db_session)

    doc_b = await store.put(test_workspace.id, "skills/rag.md", "# RAG\nUse hybrid retrieval.\n")
    doc_a = await store.put(test_workspace.id, "agent.md", "# Persona\nBe concise.\n")
    assert isinstance(doc_a, AuthoredDoc)
    assert doc_a.path == "agent.md"
    assert doc_a.version == 1
    assert len(doc_a.content_sha256) == 64

    fetched = await store.get(test_workspace.id, "agent.md")
    assert fetched is not None
    assert fetched.content == "# Persona\nBe concise.\n"
    assert fetched.version == 1

    v2 = await store.put(test_workspace.id, "agent.md", "# Persona\nBe thorough.\n", expected_version=1)
    assert v2.version == 2
    assert v2.content_sha256 != doc_a.content_sha256

    with pytest.raises(AuthoredVersionConflictError):
        await store.put(test_workspace.id, "agent.md", "stale write", expected_version=1)

    with pytest.raises(AuthoredVersionConflictError):
        await store.put(test_workspace.id, "missing.md", "must fail", expected_version=1)

    assert await store.list_paths(test_workspace.id) == ["agent.md", "skills/rag.md"]
    assert await store.list_paths(test_workspace.id, prefix="skills/") == ["skills/rag.md"]

    assert await store.delete(test_workspace.id, "agent.md") is True
    assert await store.delete(test_workspace.id, "agent.md") is False
    assert await store.get(test_workspace.id, "agent.md") is None
    assert doc_b.path == "skills/rag.md"

    row = await db_session.scalar(
        select(AuthoredDocument).where(
            AuthoredDocument.workspace_id == test_workspace.id,
            AuthoredDocument.path == "skills/rag.md",
        )
    )
    assert row is not None and row.version == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_path",
    [
        "../etc/passwd.md",
        "skills/../../secret.yaml",
        "/etc/passwd.txt",
        "C:\\temp\\settings.yaml",
        "agent\x00.md",
        "evil.py",
        "script.sh",
        "run.bat",
        "deploy.ps1",
        "bin.exe",
        "index.js",
        "app.ts",
        "blob.bin",
        "",
    ],
)
async def test_authored_store_rejects_unsafe_paths(db_session, test_workspace, tmp_path: Path, bad_path: str) -> None:
    db_store = DbDocumentStore(db_session)
    local_store = LocalFileStore(tmp_path)

    with pytest.raises(ValueError):
        await db_store.put(test_workspace.id, bad_path, "hello")
    with pytest.raises(ValueError):
        await local_store.put(test_workspace.id, bad_path, "hello")


@pytest.mark.asyncio
async def test_local_file_store_layout_mtime_hot_reload_and_last_good_fallback(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    warnings: list[dict[str, Any]] = []
    store = LocalFileStore(tmp_path, on_warning=warnings.append)
    ws_id = 42

    d1 = await store.put(ws_id, "settings.yaml", "theme: dark\nlocale: zh-CN\n")
    disk_file = tmp_path / f"ws-{ws_id}" / "profile" / "settings.yaml"
    assert disk_file.exists()
    assert d1.version == 1

    d2 = await store.put(ws_id, "settings.yaml", "theme: light\nlocale: zh-CN\n", expected_version=1)
    assert d2.version == 2
    with pytest.raises(AuthoredVersionConflictError):
        await store.put(ws_id, "settings.yaml", "theme: dark\n", expected_version=1)

    await store.put(ws_id, "skills/drill.md", "# Drill\n")
    assert await store.list_paths(ws_id) == ["settings.yaml", "skills/drill.md"]

    parse_calls = 0

    def counting_parser(text: str) -> dict[str, Any]:
        nonlocal parse_calls
        parse_calls += 1
        return _parse_yaml(text)

    parsed_v1 = await store.get_validated(ws_id, "settings.yaml", counting_parser)
    assert parsed_v1 == {"theme": "light", "locale": "zh-CN"}
    assert parse_calls == 1

    # Unchanged file hits mtime+size cache without invoking parser again
    parsed_cached = await store.get_validated(ws_id, "settings.yaml", counting_parser)
    assert parsed_cached == {"theme": "light", "locale": "zh-CN"}
    assert parse_calls == 1

    # Direct edit on disk with bumped mtime invalidates cache and loads new valid value
    new_text = "theme: system\nlocale: en\n"
    disk_file.write_text(new_text, encoding="utf-8")
    st = disk_file.stat()
    os.utime(disk_file, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))

    parsed_v2 = await store.get_validated(ws_id, "settings.yaml", counting_parser)
    assert parsed_v2 == {"theme": "system", "locale": "en"}
    assert parse_calls == 2

    # Corrupt YAML on disk retains last-good parsed value and emits structured warning
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="interviewbuddy.authored_store"):
        disk_file.write_text("theme: [unclosed\n", encoding="utf-8")
        st2 = disk_file.stat()
        os.utime(disk_file, ns=(st2.st_atime_ns, st2.st_mtime_ns + 10_000_000_000))
        retained = await store.get_validated(ws_id, "settings.yaml", counting_parser)

    assert retained == {"theme": "system", "locale": "en"}
    assert len(warnings) == 1
    assert warnings[0]["path"] == "settings.yaml"
    assert warnings[0]["retained_last_good"] is True
    assert any("settings.yaml" in rec.getMessage() for rec in caplog.records)

    # First-read invalid doc without prior good version returns None and emits warning
    bad_json_file = tmp_path / f"ws-{ws_id}" / "profile" / "bad.json"
    bad_json_file.write_text("{not valid json", encoding="utf-8")
    assert await store.get_validated(ws_id, "bad.json", json.loads) is None
    assert len(warnings) == 2
    assert warnings[1]["retained_last_good"] is False

    assert await store.delete(ws_id, "settings.yaml") is True
    assert await store.get_validated(ws_id, "settings.yaml", counting_parser) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "secret_payload",
    [
        "api_key: sk-proj-TestSecretKey1234567890abcd\n",
        "token: ghp_1234567890abcdefghijklmnop1234\n",
        "google_key: AIzaSyDummyKey1234567890abcdefghij\n",
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\n",
    ],
)
async def test_secret_guard_rejects_both_stores_without_writing(
    db_session, test_workspace, tmp_path: Path, secret_payload: str
) -> None:
    db_store = DbDocumentStore(db_session)
    local_store = LocalFileStore(tmp_path)

    with pytest.raises(AuthoredSecretRejectedError):
        await db_store.put(test_workspace.id, "settings.yaml", secret_payload)
    assert await db_store.get(test_workspace.id, "settings.yaml") is None

    with pytest.raises(AuthoredSecretRejectedError):
        await local_store.put(test_workspace.id, "settings.yaml", secret_payload)
    assert not (tmp_path / f"ws-{test_workspace.id}" / "profile" / "settings.yaml").exists()


def test_get_authored_store_dispatches_by_deployment_profile(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("DEPLOYMENT_PROFILE", raising=False)
    with pytest.raises(ValueError):
        get_authored_store()

    class _FakeSession:
        pass

    cloud_store = get_authored_store(session=_FakeSession())  # type: ignore[arg-type]
    assert isinstance(cloud_store, DbDocumentStore)

    monkeypatch.setenv("DEPLOYMENT_PROFILE", "self_hosted")
    local_store = get_authored_store(local_root=tmp_path)
    assert isinstance(local_store, LocalFileStore)
    assert local_store.root == tmp_path.resolve()
