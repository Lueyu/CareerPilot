"""Local `device.yaml` policy evaluator across all 9 DeviceTask kinds, repo aliases, excerpts & approvals."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path, PurePosixPath
import re
from typing import Any, Literal
from urllib.parse import urlsplit

from interviewbuddy_cli.state_db import DeviceStateDB

NINE_TASK_KINDS: frozenset[str] = frozenset(
    {
        "project.scan",
        "project.refresh_card",
        "project.deep_dive",
        "project.git_digest",
        "sandbox.verify_code",
        "sandbox.run_repo_tests",
        "profile.pull",
        "source.import_url",
        "knowledge.search",
    }
)

BUILTIN_CODE_HOSTS: frozenset[str] = frozenset(
    {
        "github.com",
        "gitlab.com",
        "gitee.com",
        "gitcode.com",
        "bitbucket.org",
        "codeberg.org",
        "dev.azure.com",
        "git.sr.ht",
    }
)

DEFAULT_APPROVAL_MODES: dict[str, str] = {
    "project.scan": "first_confirm",
    "project.refresh_card": "first_confirm",
    "project.deep_dive": "first_confirm",
    "project.git_digest": "auto",
    "sandbox.verify_code": "auto",
    "sandbox.run_repo_tests": "always_confirm",
    "profile.pull": "always_confirm",
    "source.import_url": "first_confirm",
    "knowledge.search": "auto",
}

_ALIAS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@:-]{0,119}$")
_SHELL_META_RE = re.compile(r"[;&|`$\r\n\x00]")


@dataclass(frozen=True)
class LocalPolicyDecision:
    allowed: bool
    action: Literal["execute", "prompt_confirm", "reject"]
    reason_code: str
    message: str
    scope_key: str = ""
    allow_excerpts: bool = False
    resolved_repo_path: Path | None = None
    resolved_library_path: Path | None = None
    test_command: list[str] | None = None


def _reject(code: str, msg: str, *, scope_key: str = "") -> LocalPolicyDecision:
    return LocalPolicyDecision(
        allowed=False,
        action="reject",
        reason_code=code,
        message=msg,
        scope_key=scope_key,
    )


def _is_safe_rel_path(raw: str) -> bool:
    if not isinstance(raw, str) or not raw or "\\" in raw or raw.startswith("/") or ":" in raw or "\x00" in raw:
        return False
    parts = PurePosixPath(raw).parts
    return bool(parts) and not any(p in ("", ".", "..") for p in parts)


def _resolve_registered_repo(policy: Mapping[str, Any], repo_alias: Any) -> tuple[str, Path, Mapping[str, Any]] | None:
    if not isinstance(repo_alias, str):
        return None
    clean = repo_alias.strip()
    if not clean or ".." in clean or "\\" in clean or clean.startswith("/") or "\x00" in clean:
        return None
    if not _ALIAS_RE.fullmatch(clean):
        return None
    repos = policy.get("repos") or {}
    if not isinstance(repos, Mapping) or clean not in repos:
        return None
    entry = repos[clean]
    if not isinstance(entry, Mapping) or not entry.get("path"):
        return None
    repo_path = Path(str(entry["path"])).expanduser().resolve()
    if not repo_path.is_dir():
        return None
    return clean, repo_path, entry


def _extract_host(url: str) -> tuple[str | None, str | None]:
    clean = str(url or "").strip()
    low = clean.lower()
    if not clean or _SHELL_META_RE.search(clean):
        return None, "UNSAFE_URL_CHARS"
    if low.startswith(("file://", "ext::", "javascript:", "data:")):
        return None, "FORBIDDEN_URL_SCHEME"
    if low.startswith("git@"):
        host_part = clean.split("@", 1)[1].split(":", 1)[0].strip().lower()
        return (host_part, None) if host_part else (None, "INVALID_URL")
    parsed = urlsplit(clean)
    if parsed.scheme.lower() not in ("https", "http", "ssh") or not parsed.hostname:
        return None, "UNSUPPORTED_URL_SCHEME"
    return parsed.hostname.lower(), None


def _is_private_or_local_host(host: str) -> bool:
    low = host.strip().lower()
    if low in ("localhost", "127.0.0.1", "::1") or low.endswith((".local", ".internal", ".corp", ".lan")):
        return True
    try:
        ip_obj = ip_address(low)
        return bool(
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
        )
    except ValueError:
        return False


def _resolve_approval_action(
    *,
    task_id: str,
    kind: str,
    scope_key: str,
    mode: str,
    state_db: DeviceStateDB | None,
) -> Literal["execute", "prompt_confirm"]:
    if state_db is not None and task_id and state_db.has_task_approval(task_id):
        return "execute"
    if mode == "auto":
        return "execute"
    if mode == "first_confirm":
        if state_db is not None and scope_key and state_db.has_approval(kind, scope_key):
            return "execute"
        return "prompt_confirm"
    return "prompt_confirm"


def evaluate_task_policy(
    task: Mapping[str, Any],
    *,
    policy: Mapping[str, Any],
    state_db: DeviceStateDB | None = None,
) -> LocalPolicyDecision:
    """Evaluate a cloud DeviceTask strictly against local `device.yaml` boundaries & approval records."""
    task_id = str(task.get("id") or "")
    kind = str(task.get("kind") or "").strip()
    params = task.get("params") if isinstance(task.get("params"), Mapping) else {}
    if kind not in NINE_TASK_KINDS:
        return _reject("UNKNOWN_TASK_KIND", f"Refused non-whitelisted task kind: {kind!r}")

    approvals = {**DEFAULT_APPROVAL_MODES, **(policy.get("approvals") or {})}
    mode = str(approvals.get(kind) or DEFAULT_APPROVAL_MODES.get(kind, "always_confirm")).strip().lower()
    if mode not in ("auto", "first_confirm", "always_confirm"):
        mode = "always_confirm"

    if kind in ("project.scan", "project.refresh_card", "project.deep_dive", "project.git_digest"):
        resolved = _resolve_registered_repo(policy, params.get("repo"))
        if resolved is None:
            return _reject("UNREGISTERED_REPO", f"Repo alias {params.get('repo')!r} is not registered in device.yaml")
        alias, repo_path, entry = resolved
        if params.get("path") is not None and not _is_safe_rel_path(str(params["path"])):
            return _reject("UNSAFE_PATH", "Path traversal rejected")
        if kind == "project.git_digest" and params.get("argv") is not None:
            from codekit.exec_readonly import validate_readonly_argv

            ok_argv, argv_err = validate_readonly_argv(
                repo_path,
                list(params["argv"]),
                registered_repos=[repo_path],
            )
            if not ok_argv:
                return _reject("DISALLOWED_READONLY_COMMAND", argv_err or "Disallowed readonly argv")
        allow_excerpts = bool(entry.get("allow_excerpts", False))
        scope_key = f"repo:{alias}"
        action = _resolve_approval_action(task_id=task_id, kind=kind, scope_key=scope_key, mode=mode, state_db=state_db)
        return LocalPolicyDecision(
            allowed=True,
            action=action,
            reason_code="OK" if action == "execute" else "APPROVAL_REQUIRED",
            message="Allowed" if action == "execute" else f"Confirm {kind} on {alias}",
            scope_key=scope_key,
            allow_excerpts=allow_excerpts,
            resolved_repo_path=repo_path,
        )

    if kind == "sandbox.verify_code":
        if str(params.get("language") or "python") != "python":
            return _reject("UNSUPPORTED_LANGUAGE", "Only python sandbox verification is supported")
        ro_files = params.get("read_only_files")
        if ro_files is not None:
            if not isinstance(ro_files, Mapping):
                return _reject("INVALID_PARAMS", "read_only_files must be a mapping")
            for rel in ro_files:
                if not _is_safe_rel_path(str(rel)):
                    return _reject("UNSAFE_PATH", f"Unsafe read_only_files path: {rel!r}")
        scope_key = "sandbox:verify_code"
        action = _resolve_approval_action(task_id=task_id, kind=kind, scope_key=scope_key, mode=mode, state_db=state_db)
        return LocalPolicyDecision(
            allowed=True,
            action=action,
            reason_code="OK" if action == "execute" else "APPROVAL_REQUIRED",
            message="Allowed in networkless sandbox",
            scope_key=scope_key,
        )

    if kind == "sandbox.run_repo_tests":
        if "argv" in params or "command" in params:
            return _reject("ARBITRARY_COMMAND_FORBIDDEN", "Arbitrary argv/command is permanently forbidden")
        resolved = _resolve_registered_repo(policy, params.get("repo"))
        if resolved is None:
            return _reject("UNREGISTERED_REPO", f"Repo alias {params.get('repo')!r} is not registered in device.yaml")
        alias, repo_path, entry = resolved
        cmd_key = str(params.get("command_key") or "default").strip()
        test_cmds = entry.get("test_commands") if isinstance(entry.get("test_commands"), Mapping) else {}
        if cmd_key not in test_cmds:
            return _reject("UNREGISTERED_TEST_COMMAND", f"Test command key {cmd_key!r} is not pre-registered for {alias}")
        raw_cmd = test_cmds[cmd_key]
        if not isinstance(raw_cmd, list) or not raw_cmd or not all(isinstance(x, str) and x for x in raw_cmd):
            return _reject("INVALID_TEST_COMMAND", f"Invalid pre-registered command for {cmd_key!r}")
        if any(_SHELL_META_RE.search(part) for part in raw_cmd):
            return _reject("UNSAFE_TEST_COMMAND", "Shell metacharacters forbidden in test command")
        scope_key = f"repo_test:{alias}:{cmd_key}"
        # Always require explicit confirmation unless task_id was explicitly approved
        effective_mode = "always_confirm" if mode != "auto" else "always_confirm"
        action = _resolve_approval_action(task_id=task_id, kind=kind, scope_key=scope_key, mode=effective_mode, state_db=state_db)
        return LocalPolicyDecision(
            allowed=True,
            action=action,
            reason_code="OK" if action == "execute" else "APPROVAL_REQUIRED",
            message="Confirm repo test execution",
            scope_key=scope_key,
            resolved_repo_path=repo_path,
            test_command=list(raw_cmd),
        )

    if kind == "profile.pull":
        for p in params.get("paths") or ():
            if not _is_safe_rel_path(str(p)):
                return _reject("UNSAFE_PATH", f"Unsafe profile path: {p!r}")
        scope_key = "profile:pull"
        action = _resolve_approval_action(task_id=task_id, kind=kind, scope_key=scope_key, mode="always_confirm", state_db=state_db)
        return LocalPolicyDecision(
            allowed=True,
            action=action,
            reason_code="OK" if action == "execute" else "APPROVAL_REQUIRED",
            message="Confirm local profile pull",
            scope_key=scope_key,
        )

    if kind == "source.import_url":
        url = str(params.get("url") or "").strip()
        host, err = _extract_host(url)
        if err or not host:
            return _reject(err or "INVALID_URL", f"Rejected URL: {url!r}")
        if params.get("focus_path") is not None and not _is_safe_rel_path(str(params["focus_path"])):
            return _reject("UNSAFE_PATH", "Unsafe focus_path")
        trusted_priv = {str(h).strip().lower() for h in (policy.get("trusted_private_hosts") or ()) if str(h).strip()}
        trusted_pub = {str(h).strip().lower() for h in (policy.get("trusted_public_hosts") or ()) if str(h).strip()}
        if _is_private_or_local_host(host) and host not in trusted_priv:
            return _reject("PRIVATE_HOST_BLOCKED", f"Private/local host {host!r} is not in trusted_private_hosts")
        if host in BUILTIN_CODE_HOSTS or host in trusted_pub:
            host_mode = "auto"
        else:
            host_mode = "first_confirm"
        scope_key = f"host:{host}"
        action = _resolve_approval_action(task_id=task_id, kind=kind, scope_key=scope_key, mode=host_mode, state_db=state_db)
        return LocalPolicyDecision(
            allowed=True,
            action=action,
            reason_code="OK" if action == "execute" else "HOST_TRUST_REQUIRED",
            message="Allowed host" if action == "execute" else f"Trust host {host} before importing",
            scope_key=scope_key,
        )

    # knowledge.search
    repo_alias = params.get("repo")
    collection = params.get("collection")
    repo_path: Path | None = None
    lib_path: Path | None = None
    allow_excerpts = False
    if repo_alias is not None:
        resolved = _resolve_registered_repo(policy, repo_alias)
        if resolved is None:
            return _reject("UNREGISTERED_REPO", f"Repo alias {repo_alias!r} is not registered")
        _, repo_path, entry = resolved
        allow_excerpts = bool(entry.get("allow_excerpts", False))
    elif collection is not None:
        libs = policy.get("libraries") or {}
        if not isinstance(libs, Mapping) or str(collection) not in libs:
            return _reject("UNREGISTERED_COLLECTION", f"Library collection {collection!r} is not registered")
        lib_entry = libs[str(collection)]
        raw_lib_path = lib_entry.get("path") if isinstance(lib_entry, Mapping) else lib_entry
        if not raw_lib_path or not Path(str(raw_lib_path)).expanduser().is_dir():
            return _reject("LIBRARY_NOT_FOUND", f"Library directory missing for {collection!r}")
        lib_path = Path(str(raw_lib_path)).expanduser().resolve()
    else:
        return _reject("MISSING_SEARCH_TARGET", "knowledge.search requires a registered repo or collection")

    for path_field in ("path", "path_prefix"):
        val = str(params.get(path_field) or "")
        if val and not _is_safe_rel_path(val):
            return _reject("UNSAFE_PATH", f"Unsafe {path_field}: {val!r}")
    for p in params.get("paths") or ():
        if not _is_safe_rel_path(str(p)):
            return _reject("UNSAFE_PATH", f"Unsafe path in paths: {p!r}")
    for sl in params.get("slices") or ():
        if not isinstance(sl, Mapping) or not _is_safe_rel_path(str(sl.get("path") or "")):
            return _reject("UNSAFE_PATH", "Unsafe path in slices")

    scope_key = f"knowledge:{repo_alias or collection}"
    action = _resolve_approval_action(task_id=task_id, kind=kind, scope_key=scope_key, mode=mode, state_db=state_db)
    return LocalPolicyDecision(
        allowed=True,
        action=action,
        reason_code="OK" if action == "execute" else "APPROVAL_REQUIRED",
        message="Allowed",
        scope_key=scope_key,
        allow_excerpts=allow_excerpts,
        resolved_repo_path=repo_path,
        resolved_library_path=lib_path,
    )


__all__ = [
    "BUILTIN_CODE_HOSTS",
    "DEFAULT_APPROVAL_MODES",
    "LocalPolicyDecision",
    "NINE_TASK_KINDS",
    "evaluate_task_policy",
]
