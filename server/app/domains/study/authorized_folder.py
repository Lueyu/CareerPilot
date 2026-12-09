"""Session-scoped authorized local folder storage, secret redaction, and read-only inspection."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import time
from typing import Any

MAX_FOLDER_FILES = 200
MAX_FILE_CHARS = 200_000
MAX_TOTAL_CHARS = 4_000_000
MAX_READ_WINDOW = 220

_SHARED_FOLDER_FILTER: dict[str, Any] = (
    json.loads(Path(__file__).with_name("builtin_skills_v1.json").read_text(encoding="utf-8")).get("folder_filter")
    or {}
)
_IGNORED_DIRS = frozenset(str(x).lower() for x in _SHARED_FOLDER_FILTER.get("ignored_dirs", ()))
_SENSITIVE_FILENAMES = frozenset(str(x).lower() for x in _SHARED_FOLDER_FILTER.get("sensitive_filenames", ()))
_SENSITIVE_PREFIXES = tuple(str(x).lower() for x in _SHARED_FOLDER_FILTER.get("sensitive_filename_prefixes", (".env.",)))
_SENSITIVE_EXTS = frozenset(str(x).lower() for x in _SHARED_FOLDER_FILTER.get("blocked_extensions", ()))

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"-----BEGIN [A-Z0-9 ]+ PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]+ PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}"), "Bearer [REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), "sk-[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{24,}"), "AIza[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "gh_[REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AKIA[REDACTED]"),
    (re.compile(r"\bLTAI[0-9A-Za-z]{12,24}\b"), "LTAI[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9._-]{10,}\.[A-Za-z0-9._-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"(?im)^(\s*[A-Za-z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY|ACCESS_KEY|DATABASE_URL)[A-Za-z0-9_]*\s*[:=]\s*[\"']?)[^\s\"']+"), r"\1[REDACTED]"),
)


def _storage_dir() -> Path:
    override = (
        os.environ.get("INTERVIEWBUDDY_AUTHORIZED_FOLDER_DIR")
        or os.environ.get("CAREERPILOT_AUTHORIZED_FOLDER_DIR")
        or ""
    ).strip()
    if override:
        root = Path(override)
    else:
        root = Path(__file__).resolve().parents[4] / ".runtime" / "authorized_folders"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _snapshot_path(workspace_id: int, session_id: int) -> Path:
    return _storage_dir() / f"ws_{int(workspace_id)}_sess_{int(session_id)}.json"


def _normalize_rel_path(raw: str) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.replace("\\", "/").strip().lstrip("/")
    if not cleaned or "\x00" in cleaned or re.match(r"^[A-Za-z]:", cleaned):
        return None
    parts = [p for p in PurePosixPath(cleaned).parts if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    if any(p.lower() in _IGNORED_DIRS for p in parts[:-1]):
        return None
    leaf = parts[-1].lower()
    if leaf in _SENSITIVE_FILENAMES or any(leaf.startswith(p) for p in _SENSITIVE_PREFIXES):
        return None
    if Path(leaf).suffix.lower() in _SENSITIVE_EXTS:
        return None
    return "/".join(parts)[:300]


def redact_folder_text(text: str) -> str:
    out = text.replace("\x00", "")
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def save_authorized_folder(
    workspace_id: int,
    session_id: int,
    folder_name: str,
    raw_files: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate, redact, and persist a session-scoped authorized folder snapshot; return compact metadata."""
    clean_name = re.sub(r"[\x00-\x1f/\\]+", "", (folder_name or "").strip())[:120] or "local-folder"
    files_map: dict[str, str] = {}
    skipped = 0
    total_chars = 0

    for item in raw_files:
        if len(files_map) >= MAX_FOLDER_FILES:
            skipped += 1
            continue
        if not isinstance(item, Mapping):
            skipped += 1
            continue
        rel = _normalize_rel_path(str(item.get("path") or ""))
        if not rel:
            skipped += 1
            continue
        content = item.get("content")
        if not isinstance(content, str):
            skipped += 1
            continue
        if len(content) > MAX_FILE_CHARS:
            content = content[:MAX_FILE_CHARS] + "\n... [truncated]"
        safe_content = redact_folder_text(content)
        if total_chars + len(safe_content) > MAX_TOTAL_CHARS:
            skipped += 1
            continue
        files_map[rel] = safe_content
        total_chars += len(safe_content)

    if not files_map:
        raise ValueError("文件夹内没有可读取的受支持文本或代码文件（已自动跳过敏感文件、依赖目录与二进制文件）。")

    now_iso = datetime.now(timezone.utc).isoformat()
    sorted_paths = sorted(files_map.keys())
    payload = {
        "workspace_id": int(workspace_id),
        "session_id": int(session_id),
        "folder_name": clean_name,
        "authorized_at": now_iso,
        "files": files_map,
    }
    target = _snapshot_path(workspace_id, session_id)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(target)
    sweep_expired_authorized_folders()

    return {
        "folder_name": clean_name,
        "file_count": len(sorted_paths),
        "skipped_count": skipped,
        "total_bytes": total_chars,
        "sample_paths": sorted_paths[:50],
        "authorized_at": now_iso,
    }


def sweep_expired_authorized_folders(ttl_seconds: int = 86400) -> int:
    """Remove authorized folder snapshots older than `ttl_seconds` (default 24h)."""
    cutoff = time.time() - max(0, int(ttl_seconds))
    removed = 0
    try:
        root = _storage_dir()
        for entry in root.glob("ws_*_sess_*.json"):
            try:
                if entry.stat().st_mtime < cutoff:
                    entry.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                continue
    except OSError:
        return removed
    return removed


def delete_authorized_folder(workspace_id: int, session_id: int) -> bool:
    target = _snapshot_path(workspace_id, session_id)
    if target.exists():
        target.unlink(missing_ok=True)
        return True
    return False


def has_authorized_folder(workspace_id: int, session_id: int | None) -> bool:
    return _load_snapshot(workspace_id, session_id) is not None


def _load_snapshot(workspace_id: int, session_id: int | None) -> dict[str, Any] | None:
    if not session_id:
        return None
    target = _snapshot_path(workspace_id, session_id)
    if not target.exists():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("files"), dict):
            return data
    except Exception:
        return None
    return None


def list_authorized_folder_files(
    workspace_id: int,
    session_id: int | None,
    *,
    prefix: str | None = None,
    limit: int = 80,
) -> dict[str, Any]:
    snap = _load_snapshot(workspace_id, session_id)
    if snap is None:
        return {"ok": False, "status": "error", "error_code": "authorized_folder_not_mounted"}
    norm_prefix = (prefix or "").replace("\\", "/").strip().lstrip("/").lower()
    files: dict[str, str] = snap["files"]
    paths = sorted(p for p in files.keys() if not norm_prefix or p.lower().startswith(norm_prefix))
    cap = max(1, min(int(limit), 200))
    return {
        "ok": True,
        "status": "ok",
        "folder_name": snap.get("folder_name"),
        "total_matching": len(paths),
        "truncated": len(paths) > cap,
        "files": [
            {"path": p, "lines": files[p].count("\n") + 1, "chars": len(files[p])}
            for p in paths[:cap]
        ],
    }


def search_authorized_folder_files(
    workspace_id: int,
    session_id: int | None,
    *,
    query: str,
    path_prefix: str | None = None,
    max_results: int = 12,
) -> dict[str, Any]:
    snap = _load_snapshot(workspace_id, session_id)
    if snap is None:
        return {"ok": False, "status": "error", "error_code": "authorized_folder_not_mounted"}
    q = (query or "").strip()
    if not q:
        return {"ok": False, "status": "error", "error_code": "empty_query"}
    q_low = q.lower()
    tokens = [tok for tok in re.split(r"[\s,，、/]+", q_low) if len(tok) >= 2] or [q_low]
    norm_prefix = (path_prefix or "").replace("\\", "/").strip().lstrip("/").lower()
    cap = max(1, min(int(max_results), 30))
    matches: list[dict[str, Any]] = []

    for path in sorted(snap["files"].keys()):
        if norm_prefix and not path.lower().startswith(norm_prefix):
            continue
        lines = snap["files"][path].splitlines()
        path_hit = any(tok in path.lower() for tok in tokens)
        for idx, line in enumerate(lines, start=1):
            low = line.lower()
            if q_low in low or all(tok in low for tok in tokens[:3]):
                start = max(1, idx - 2)
                end = min(len(lines), idx + 3)
                excerpt = "\n".join(f"{ln}: {lines[ln - 1]}" for ln in range(start, end + 1))
                matches.append({
                    "path": path,
                    "start_line": start,
                    "end_line": end,
                    "excerpt": excerpt[:600],
                })
                if len(matches) >= cap:
                    break
        if len(matches) >= cap:
            break
        if path_hit and not any(m["path"] == path for m in matches):
            excerpt = "\n".join(f"{ln}: {lines[ln - 1]}" for ln in range(1, min(len(lines), 10) + 1))
            matches.append({"path": path, "start_line": 1, "end_line": min(len(lines), 10), "excerpt": excerpt[:600]})
            if len(matches) >= cap:
                break

    return {
        "ok": True,
        "status": "ok",
        "folder_name": snap.get("folder_name"),
        "returned": len(matches),
        "items": matches,
    }


def read_authorized_folder_lines(
    workspace_id: int,
    session_id: int | None,
    *,
    path: str,
    start_line: int = 1,
    end_line: int = 120,
) -> dict[str, Any]:
    snap = _load_snapshot(workspace_id, session_id)
    if snap is None:
        return {"ok": False, "status": "error", "error_code": "authorized_folder_not_mounted"}
    norm = _normalize_rel_path(path)
    if not norm:
        return {"ok": False, "status": "error", "error_code": "unsafe_path_blocked"}
    files: dict[str, str] = snap["files"]
    resolved = norm if norm in files else next((p for p in files if p.lower() == norm.lower()), None)
    if resolved is None:
        return {
            "ok": False,
            "status": "error",
            "error_code": "file_not_found",
            "path": norm,
            "recovery_hint": "Call list_authorized_folder first to see exact relative file paths.",
        }
    lines = files[resolved].splitlines()
    total = len(lines)
    start = max(1, int(start_line))
    end = min(total, max(start, min(int(end_line), start + MAX_READ_WINDOW - 1)))
    numbered = "\n".join(f"{ln}: {lines[ln - 1]}" for ln in range(start, end + 1)) if total > 0 else ""
    return {
        "ok": True,
        "status": "ok",
        "folder_name": snap.get("folder_name"),
        "path": resolved,
        "start_line": start,
        "end_line": end,
        "total_lines": total,
        "truncated": end < total,
        "content": numbered,
    }
