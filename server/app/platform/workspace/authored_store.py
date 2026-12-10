"""Dual-topology authored document storage (`DbDocumentStore` for cloud, `LocalFileStore` for self_hosted)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
from typing import Any, Protocol, TypeVar
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthoredDocument
from app.platform.runtime.profile import get_deployment_profile
from app.platform.security.chat_secret_guard import scrub_chat_secrets

T = TypeVar("T")

_log = logging.getLogger("interviewbuddy.authored_store")

ALLOWED_AUTHORED_EXTENSIONS: frozenset[str] = frozenset({".md", ".yaml", ".yml", ".json", ".txt"})
FORBIDDEN_EXECUTABLE_EXTENSIONS: frozenset[str] = frozenset(
    {".py", ".sh", ".bat", ".ps1", ".exe", ".js", ".ts", ".mjs", ".cjs", ".cmd", ".dll", ".so"}
)
MAX_AUTHORED_PATH_LEN = 240
_PEM_HEADER_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")


class AuthoredVersionConflictError(Exception):
    """Raised when optimistic version check (`expected_version`) fails on write."""

    def __init__(self, path: str, expected_version: int, actual_version: int) -> None:
        self.path = path
        self.expected_version = expected_version
        self.actual_version = actual_version
        super().__init__(
            f"Version conflict on {path!r}: expected version {expected_version}, actual {actual_version}"
        )


class AuthoredSecretRejectedError(Exception):
    """Raised when authored content contains raw API keys, tokens, or private keys."""

    def __init__(self, kinds: tuple[str, ...]) -> None:
        self.kinds = kinds
        super().__init__(f"Authored documents cannot contain raw secrets ({', '.join(kinds)})")


@dataclass(frozen=True)
class AuthoredDoc:
    path: str
    content: str
    version: int
    content_sha256: str
    updated_at: datetime


class AuthoredStore(Protocol):
    async def get(self, workspace_id: int, path: str) -> AuthoredDoc | None: ...

    async def put(
        self, workspace_id: int, path: str, content: str, *, expected_version: int | None = None
    ) -> AuthoredDoc: ...

    async def list_paths(self, workspace_id: int, prefix: str = "") -> list[str]: ...

    async def delete(self, workspace_id: int, path: str) -> bool: ...

    async def get_validated(
        self, workspace_id: int, path: str, parser: Callable[[str], T]
    ) -> T | None: ...


def validate_authored_path(raw_path: str) -> str:
    """Validate relative authored path against traversal, absolute paths, null bytes, and executables."""
    if not isinstance(raw_path, str):
        raise ValueError("Authored document path must be a string")
    if "\x00" in raw_path or "\\" in raw_path:
        raise ValueError(f"Unsafe characters in authored path: {raw_path!r}")
    trimmed = raw_path.strip()
    if not trimmed or trimmed.startswith("/") or (len(trimmed) >= 2 and trimmed[1] == ":"):
        raise ValueError(f"Authored path must be relative: {raw_path!r}")
    parts = trimmed.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Path traversal or empty segment in authored path: {raw_path!r}")
    norm = "/".join(parts)
    if len(norm) > MAX_AUTHORED_PATH_LEN:
        raise ValueError(f"Authored path exceeds {MAX_AUTHORED_PATH_LEN} characters")
    posix = PurePosixPath(norm)
    suffix = posix.suffix.lower()
    if suffix in FORBIDDEN_EXECUTABLE_EXTENSIONS or suffix not in ALLOWED_AUTHORED_EXTENSIONS:
        raise ValueError(f"Unsupported or executable authored file extension {suffix!r} for {norm!r}")
    if posix.name == suffix:
        raise ValueError(f"Authored filename missing stem: {norm!r}")
    return norm


def _validate_prefix(prefix: str) -> str:
    if not prefix:
        return ""
    if "\x00" in prefix or "\\" in prefix or prefix.startswith("/") or (len(prefix) >= 2 and prefix[1] == ":"):
        raise ValueError(f"Invalid path prefix: {prefix!r}")
    parts = [p for p in prefix.split("/") if p != ""]
    if any(p in (".", "..") for p in parts):
        raise ValueError(f"Traversal not allowed in prefix: {prefix!r}")
    norm = "/".join(parts)
    return f"{norm}/" if prefix.endswith("/") and norm else norm


def ensure_no_authored_secrets(content: str) -> None:
    """Reject any raw secret or PEM private key header before writing."""
    if not isinstance(content, str):
        raise ValueError("Authored document content must be a string")
    scrub = scrub_chat_secrets(content)
    kinds = list(scrub.detected_kinds)
    if _PEM_HEADER_RE.search(content) and "pem_private_key" not in kinds:
        kinds.append("pem_private_key")
    if scrub.redacted or kinds:
        raise AuthoredSecretRejectedError(tuple(kinds))


def _sha256_hex(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


@dataclass
class _CacheEntry:
    fingerprint: Any
    parsed: Any


def _emit_validation_warning(
    *,
    workspace_id: int,
    path: str,
    error: Exception,
    retained_last_good: bool,
    on_warning: Callable[[dict[str, Any]], None] | None,
) -> None:
    payload = {
        "event": "authored_doc_validation_failed",
        "workspace_id": workspace_id,
        "path": path,
        "error": str(error),
        "retained_last_good": retained_last_good,
    }
    _log.warning(
        "Authored document validation failed for ws=%s path=%s (retained_last_good=%s): %s",
        workspace_id,
        path,
        retained_last_good,
        error,
    )
    if on_warning is not None:
        on_warning(payload)


class DbDocumentStore:
    """PostgreSQL `authored_documents` store for cloud topology."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        on_warning: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.session = session
        self._on_warning = on_warning
        self._cache: dict[tuple[int, str], _CacheEntry] = {}

    async def get(self, workspace_id: int, path: str) -> AuthoredDoc | None:
        norm = validate_authored_path(path)
        row = await self.session.scalar(
            select(AuthoredDocument).where(
                AuthoredDocument.workspace_id == workspace_id,
                AuthoredDocument.path == norm,
            )
        )
        if row is None:
            return None
        return AuthoredDoc(
            path=row.path,
            content=row.content,
            version=row.version,
            content_sha256=row.content_sha256,
            updated_at=row.updated_at,
        )

    async def put(
        self,
        workspace_id: int,
        path: str,
        content: str,
        *,
        expected_version: int | None = None,
    ) -> AuthoredDoc:
        norm = validate_authored_path(path)
        ensure_no_authored_secrets(content)
        digest = _sha256_hex(content)

        row = await self.session.scalar(
            select(AuthoredDocument)
            .where(
                AuthoredDocument.workspace_id == workspace_id,
                AuthoredDocument.path == norm,
            )
            .with_for_update()
        )
        if row is None:
            if expected_version is not None and expected_version != 0:
                raise AuthoredVersionConflictError(norm, expected_version, 0)
            row = AuthoredDocument(
                workspace_id=workspace_id,
                path=norm,
                content=content,
                version=1,
                content_sha256=digest,
            )
            self.session.add(row)
        else:
            if expected_version is not None and row.version != expected_version:
                raise AuthoredVersionConflictError(norm, expected_version, row.version)
            row.content = content
            row.version = int(row.version) + 1
            row.content_sha256 = digest
            row.updated_at = datetime.now(timezone.utc)

        await self.session.flush()
        await self.session.refresh(row)
        self._cache.pop((workspace_id, norm), None)
        return AuthoredDoc(
            path=row.path,
            content=row.content,
            version=row.version,
            content_sha256=row.content_sha256,
            updated_at=row.updated_at,
        )

    async def list_paths(self, workspace_id: int, prefix: str = "") -> list[str]:
        clean_prefix = _validate_prefix(prefix)
        stmt = select(AuthoredDocument.path).where(AuthoredDocument.workspace_id == workspace_id)
        if clean_prefix:
            stmt = stmt.where(AuthoredDocument.path.startswith(clean_prefix))
        rows = (await self.session.scalars(stmt.order_by(AuthoredDocument.path.asc()))).all()
        return list(rows)

    async def delete(self, workspace_id: int, path: str) -> bool:
        norm = validate_authored_path(path)
        row = await self.session.scalar(
            select(AuthoredDocument)
            .where(
                AuthoredDocument.workspace_id == workspace_id,
                AuthoredDocument.path == norm,
            )
            .with_for_update()
        )
        if row is None:
            return False
        await self.session.delete(row)
        await self.session.flush()
        self._cache.pop((workspace_id, norm), None)
        return True

    async def get_validated(
        self, workspace_id: int, path: str, parser: Callable[[str], T]
    ) -> T | None:
        norm = validate_authored_path(path)
        doc = await self.get(workspace_id, norm)
        key = (workspace_id, norm)
        if doc is None:
            self._cache.pop(key, None)
            return None
        fp = (doc.version, doc.content_sha256)
        cached = self._cache.get(key)
        if cached is not None and cached.fingerprint == fp:
            return cached.parsed
        try:
            parsed = parser(doc.content)
        except Exception as exc:
            _emit_validation_warning(
                workspace_id=workspace_id,
                path=norm,
                error=exc,
                retained_last_good=cached is not None,
                on_warning=self._on_warning,
            )
            return cached.parsed if cached is not None else None
        self._cache[key] = _CacheEntry(fingerprint=fp, parsed=parsed)
        return parsed


class LocalFileStore:
    """Filesystem-backed `root/ws-<id>/profile/<path>` store with mtime hot-reload & last-good cache."""

    def __init__(
        self,
        root: str | Path,
        *,
        on_warning: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self._on_warning = on_warning
        self._cache: dict[tuple[int, str], _CacheEntry] = {}

    def _ws_dir(self, workspace_id: int) -> Path:
        return self.root / f"ws-{int(workspace_id)}"

    def _profile_dir(self, workspace_id: int) -> Path:
        return self._ws_dir(workspace_id) / "profile"

    def _resolve_target(self, workspace_id: int, norm_path: str) -> Path:
        base = self._profile_dir(workspace_id).resolve()
        target = (base / norm_path).resolve()
        if not target.is_relative_to(base):
            raise ValueError(f"Resolved path escapes workspace profile root: {norm_path!r}")
        return target

    def _versions_path(self, workspace_id: int) -> Path:
        return self._ws_dir(workspace_id) / ".authored-versions.json"

    def _load_versions(self, workspace_id: int) -> dict[str, int]:
        vpath = self._versions_path(workspace_id)
        if not vpath.exists():
            return {}
        try:
            raw = json.loads(vpath.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k): int(v) for k, v in raw.items()}
        except (OSError, ValueError, TypeError):
            pass
        return {}

    def _atomic_write(self, target: Path, text: str) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)

    def _save_versions(self, workspace_id: int, versions: dict[str, int]) -> None:
        self._atomic_write(
            self._versions_path(workspace_id),
            json.dumps(versions, ensure_ascii=False, sort_keys=True),
        )

    async def get(self, workspace_id: int, path: str) -> AuthoredDoc | None:
        norm = validate_authored_path(path)
        target = self._resolve_target(workspace_id, norm)
        if not target.is_file():
            return None
        content = target.read_text(encoding="utf-8")
        st = target.stat()
        versions = self._load_versions(workspace_id)
        return AuthoredDoc(
            path=norm,
            content=content,
            version=versions.get(norm, 1),
            content_sha256=_sha256_hex(content),
            updated_at=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc),
        )

    async def put(
        self,
        workspace_id: int,
        path: str,
        content: str,
        *,
        expected_version: int | None = None,
    ) -> AuthoredDoc:
        norm = validate_authored_path(path)
        ensure_no_authored_secrets(content)
        target = self._resolve_target(workspace_id, norm)
        versions = self._load_versions(workspace_id)
        exists = target.is_file()
        current_version = versions.get(norm, 1 if exists else 0)
        if expected_version is not None and current_version != expected_version:
            raise AuthoredVersionConflictError(norm, expected_version, current_version)
        new_version = current_version + 1
        self._atomic_write(target, content)
        versions[norm] = new_version
        self._save_versions(workspace_id, versions)
        self._cache.pop((workspace_id, norm), None)
        st = target.stat()
        return AuthoredDoc(
            path=norm,
            content=content,
            version=new_version,
            content_sha256=_sha256_hex(content),
            updated_at=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc),
        )

    async def list_paths(self, workspace_id: int, prefix: str = "") -> list[str]:
        clean_prefix = _validate_prefix(prefix)
        base = self._profile_dir(workspace_id).resolve()
        if not base.is_dir():
            return []
        found: list[str] = []
        for item in base.rglob("*"):
            if not item.is_file():
                continue
            resolved = item.resolve()
            if not resolved.is_relative_to(base):
                continue
            rel = resolved.relative_to(base).as_posix()
            if item.suffix.lower() not in ALLOWED_AUTHORED_EXTENSIONS:
                continue
            if clean_prefix and not rel.startswith(clean_prefix):
                continue
            found.append(rel)
        return sorted(found)

    async def delete(self, workspace_id: int, path: str) -> bool:
        norm = validate_authored_path(path)
        target = self._resolve_target(workspace_id, norm)
        self._cache.pop((workspace_id, norm), None)
        if not target.is_file():
            return False
        target.unlink()
        versions = self._load_versions(workspace_id)
        if norm in versions:
            versions.pop(norm, None)
            self._save_versions(workspace_id, versions)
        return True

    async def get_validated(
        self, workspace_id: int, path: str, parser: Callable[[str], T]
    ) -> T | None:
        norm = validate_authored_path(path)
        target = self._resolve_target(workspace_id, norm)
        key = (workspace_id, norm)
        if not target.is_file():
            self._cache.pop(key, None)
            return None
        st = target.stat()
        fp = (st.st_mtime_ns, st.st_size)
        cached = self._cache.get(key)
        if cached is not None and cached.fingerprint == fp:
            return cached.parsed
        try:
            content = target.read_text(encoding="utf-8")
            parsed = parser(content)
        except Exception as exc:
            _emit_validation_warning(
                workspace_id=workspace_id,
                path=norm,
                error=exc,
                retained_last_good=cached is not None,
                on_warning=self._on_warning,
            )
            return cached.parsed if cached is not None else None
        self._cache[key] = _CacheEntry(fingerprint=fp, parsed=parsed)
        return parsed


def get_authored_store(
    session: AsyncSession | None = None,
    *,
    local_root: str | Path | None = None,
    on_warning: Callable[[dict[str, Any]], None] | None = None,
) -> DbDocumentStore | LocalFileStore:
    """Select DbDocumentStore (cloud) or LocalFileStore (self_hosted) based on deployment profile."""
    profile = get_deployment_profile()
    if profile == "self_hosted":
        root = Path(local_root) if local_root is not None else Path.cwd() / "data" / "authored"
        return LocalFileStore(root, on_warning=on_warning)
    if session is None:
        raise ValueError("AsyncSession is required when deployment profile is 'cloud'")
    return DbDocumentStore(session, on_warning=on_warning)
