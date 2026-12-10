"""Profile sync (`profile pull` / `profile push`) against `/api/v1/authored` w/ base_version & secret checks."""
from __future__ import annotations

import difflib
import json
from pathlib import Path, PurePosixPath
import re
from typing import Any

import httpx

from interviewbuddy_cli.state_db import ensure_ib_layout

ALLOWED_EXTENSIONS = frozenset({".md", ".yaml", ".yml", ".json", ".txt"})
FORBIDDEN_EXTENSIONS = frozenset({".py", ".sh", ".bat", ".ps1", ".exe", ".js", ".ts", ".mjs", ".cjs", ".cmd"})

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("interviewbuddy_dev_token", re.compile(r"\bcp_dev_live_[A-Za-z0-9_-]{16,}\b")),
    ("device_token", re.compile(r"\bib_dev_[A-Za-z0-9_-]{16,}\b")),
    ("github_pat", re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-|svcacct-|live-|test-)?[A-Za-z0-9_-]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
)


class ProfileSecretError(ValueError):
    """Raised when authored profile text contains a raw secret or forbidden executable."""


class ProfileConflictError(RuntimeError):
    """Raised on 409 optimistic concurrency conflict with remote `actual_version` & diff."""

    def __init__(self, path: str, base_version: int, actual_version: int, diff: str = "") -> None:
        self.path = path
        self.base_version = base_version
        self.actual_version = actual_version
        self.diff = diff
        super().__init__(
            f"Conflict pushing {path}: local base_version={base_version}, server actual_version={actual_version}"
        )


def find_raw_secrets(text: str) -> list[str]:
    return [name for name, pat in _SECRET_PATTERNS if pat.search(text or "")]


def _versions_file(profile_dir: Path) -> Path:
    return profile_dir / ".versions.json"


def _load_versions(profile_dir: Path) -> dict[str, int]:
    vf = _versions_file(profile_dir)
    if not vf.is_file():
        return {}
    try:
        raw = json.loads(vf.read_text(encoding="utf-8"))
        return {str(k): int(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save_versions(profile_dir: Path, versions: dict[str, int]) -> None:
    _versions_file(profile_dir).write_text(json.dumps(versions, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _safe_profile_target(profile_dir: Path, rel_path: str) -> Path:
    norm = str(rel_path or "").strip().replace("\\", "/")
    if not norm or norm.startswith("/") or "\x00" in norm or ":" in norm:
        raise ValueError(f"Invalid profile path: {rel_path!r}")
    parts = norm.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"Path traversal rejected: {rel_path!r}")
    suffix = PurePosixPath(norm).suffix.lower()
    if suffix in FORBIDDEN_EXTENSIONS or suffix not in ALLOWED_EXTENSIONS:
        raise ProfileSecretError(f"Forbidden or unsupported authored file extension: {norm!r}")
    target = (profile_dir / norm).resolve()
    if not target.is_relative_to(profile_dir.resolve()):
        raise ValueError(f"Escapes profile dir: {rel_path!r}")
    return target


def list_local_profile_docs(ib_home: Path | str | None) -> list[dict[str, Any]]:
    root = ensure_ib_layout(ib_home)
    profile_dir = root / "profile"
    versions = _load_versions(profile_dir)
    docs: list[dict[str, Any]] = []
    for item in sorted(profile_dir.rglob("*")):
        if not item.is_file() or item.name == ".versions.json":
            continue
        rel = item.relative_to(profile_dir).as_posix()
        if item.suffix.lower() not in ALLOWED_EXTENSIONS:
            continue
        docs.append({"path": rel, "base_version": versions.get(rel, 0), "content": item.read_text(encoding="utf-8")})
    return docs


def pull_profile(
    client: httpx.Client,
    *,
    ib_home: Path | str | None,
    device_token: str,
    prefix: str = "",
) -> dict[str, Any]:
    root = ensure_ib_layout(ib_home)
    profile_dir = root / "profile"
    headers = {"Authorization": f"Bearer {device_token}"}
    list_resp = client.get("/api/v1/authored", params={"prefix": prefix} if prefix else None, headers=headers)
    list_resp.raise_for_status()
    items = list_resp.json().get("items") or []
    versions = _load_versions(profile_dir)
    pulled: list[str] = []
    for entry in items:
        rel = str(entry.get("path") or "").strip()
        if not rel:
            continue
        doc_resp = client.get(f"/api/v1/authored/{rel}", headers=headers)
        doc_resp.raise_for_status()
        doc = doc_resp.json()
        target = _safe_profile_target(profile_dir, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(doc.get("content") or ""), encoding="utf-8")
        versions[rel] = int(doc.get("version") or 1)
        pulled.append(rel)
    _save_versions(profile_dir, versions)
    return {"pulled": pulled, "profile_dir": str(profile_dir)}


def push_profile(
    client: httpx.Client,
    *,
    ib_home: Path | str | None,
    device_token: str,
    paths: list[str] | None = None,
) -> dict[str, Any]:
    root = ensure_ib_layout(ib_home)
    profile_dir = root / "profile"
    versions = _load_versions(profile_dir)
    headers = {"Authorization": f"Bearer {device_token}"}

    if paths:
        candidates = [(p, _safe_profile_target(profile_dir, p)) for p in paths]
    else:
        candidates = [
            (item.relative_to(profile_dir).as_posix(), item)
            for item in sorted(profile_dir.rglob("*"))
            if item.is_file() and item.name != ".versions.json"
        ]

    pushed: list[dict[str, Any]] = []
    for rel, fpath in candidates:
        _safe_profile_target(profile_dir, rel)
        content = fpath.read_text(encoding="utf-8")
        secrets_found = find_raw_secrets(content)
        if secrets_found:
            raise ProfileSecretError(f"Refused to push {rel}: detected raw secrets ({', '.join(secrets_found)})")
        base_ver = versions.get(rel, 0)
        resp = client.put(
            f"/api/v1/authored/{rel}",
            headers=headers,
            json={"content": content, "base_version": base_ver},
        )
        if resp.status_code == 409:
            detail = resp.json().get("detail") if resp.headers.get("content-type", "").startswith("application/json") else {}
            actual_ver = int((detail or {}).get("actual_version") or 0)
            remote_txt = ""
            r_get = client.get(f"/api/v1/authored/{rel}", headers=headers)
            if r_get.status_code == 200:
                remote_txt = str(r_get.json().get("content") or "")
            diff = "\n".join(
                difflib.unified_diff(
                    remote_txt.splitlines(),
                    content.splitlines(),
                    fromfile=f"server/{rel}@v{actual_ver}",
                    tofile=f"local/{rel}@base_v{base_ver}",
                    lineterm="",
                )
            )
            raise ProfileConflictError(rel, base_ver, actual_ver, diff=diff)
        resp.raise_for_status()
        payload = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code == 202 or payload.get("status") == "pending_approval":
            pushed.append(
                {
                    "path": rel,
                    "status": "pending_approval",
                    "invocation_id": payload.get("invocation_id"),
                    "pending_version": payload.get("pending_version", base_ver + 1),
                }
            )
            continue
        new_ver = int(payload.get("version") or (base_ver + 1))
        versions[rel] = new_ver
        pushed.append({"path": rel, "version": new_ver})

    _save_versions(profile_dir, versions)
    return {"pushed": pushed}


__all__ = [
    "ProfileConflictError",
    "ProfileSecretError",
    "find_raw_secrets",
    "list_local_profile_docs",
    "pull_profile",
    "push_profile",
]
