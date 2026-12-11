"""Hardened, pull-only repository and archive fetcher for `source.import_url` (Spec §19.2).

Never executes any code inside cloned repositories or extracted archives. Enforces:
- Host trust policy + DNS pre-resolution / anti-rebinding before every connection or redirect hop
- `git clone --depth 1 --filter=blob:none --no-recurse-submodules`
- `-c protocol.allow=never -c protocol.https.allow=always -c protocol.ssh.allow=user`
- `GIT_LFS_SKIP_SMUDGE=1`, `-c transfer.fsckObjects=true`, `-c core.symlinks=false`
- ZIP bomb expansion ratio, entry count, path traversal, and uncompressed byte gates
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import io
import ipaddress
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import socket
import stat
import subprocess
import tarfile
from typing import Any
from urllib.parse import urljoin, urlsplit
import zipfile

import httpx

from codekit.sources import redact_source

MAX_ZIP_ENTRIES = 200
MAX_EXPANSION_RATIO = 20.0
MAX_ARCHIVE_DOWNLOAD_BYTES = 50 * 1024 * 1024
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
DEFAULT_CLONE_MAX_BYTES = 200 * 1024 * 1024
DEFAULT_CLONE_MAX_FILES = 20_000
DEFAULT_CLONE_TIMEOUT_S = 120.0
MAX_REDIRECTS = 5

_BUILTIN_TRUSTED_HOSTS: frozenset[str] = frozenset({
    "github.com",
    "gitlab.com",
    "gitee.com",
    "gitcode.com",
    "bitbucket.org",
    "codeberg.org",
    "dev.azure.com",
    "git.sr.ht",
})
_PRIVATE_EXACT = frozenset({"localhost", "localhost.localdomain", "metadata.google.internal"})
_PRIVATE_SUFFIXES = (".local", ".internal", ".localhost", ".localdomain", ".arpa")
_CGNAT_NET = ipaddress.IPv4Network("100.64.0.0/10")
_ALIBABA_META_IP = ipaddress.IPv4Address("100.100.100.200")
_SCP_SSH_RE = re.compile(r"^([A-Za-z0-9_.-]+)@([A-Za-z0-9.-]+):([^\s]+)$")
_SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/\-]+$")

SubprocessRunner = Callable[..., tuple[int, str, str]]
ResolverFn = Callable[[str, int], tuple[str, ...]]


class GitFetchError(RuntimeError):
    """Base error for hardened repository and archive fetch failures."""


class GitFetchPolicyError(GitFetchError, ValueError):
    """Raised when URL scheme, credentials, host trust, DNS rebind, or path traversal is blocked."""


class GitFetchConfirmationRequired(GitFetchPolicyError):
    """Raised when an unknown public HTTPS host requires explicit local user trust confirmation."""

    def __init__(self, message: str, *, decision: Any = None) -> None:
        super().__init__(message)
        self.decision = decision


class GitFetchLimitError(GitFetchError):
    """Raised when repo size, file count, archive entries, or expansion ratio exceeds safety gates."""


@dataclass(frozen=True)
class GitFetchResult:
    url: str
    local_path: Path
    commit_sha: str
    branch: str
    file_count: int
    total_bytes: int
    resolved_ips: tuple[str, ...]


def _default_runner(argv: list[str], *, env: dict[str, str], cwd: str | None, timeout: float) -> tuple[int, str, str]:
    proc = subprocess.run(
        argv,
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
        check=False,
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _default_resolver(host: str, port: int) -> tuple[str, ...]:
    answers = socket.getaddrinfo(host, port, socket.AF_UNSPEC, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    return tuple(dict.fromkeys(str(item[4][0]) for item in answers if item and len(item) >= 5))


def _is_private_or_meta_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> tuple[bool, bool]:
    mapped = getattr(ip_obj, "ipv4_mapped", None)
    if mapped is not None:
        return _is_private_or_meta_ip(mapped)
    never = (
        ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or (isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj == _ALIBABA_META_IP)
    )
    in_cgnat = isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NET
    priv = never or in_cgnat or ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_reserved or not ip_obj.is_global
    return priv, never


def _standalone_host_check(
    url: str,
    *,
    trusted_hosts: Iterable[str] | None,
    trusted_private_hosts: Iterable[str] | None,
    resolver: ResolverFn | None,
) -> tuple[str, str, tuple[str, ...]]:
    raw = (url or "").strip()
    if (
        not raw
        or len(raw) > 2048
        or any(ord(c) <= 32 or ord(c) == 127 for c in raw)
        or "%00" in raw.lower()
        or "\\" in raw
        or raw.startswith("-")
    ):
        raise GitFetchPolicyError("Invalid repository or archive URL")
    low = raw.lower()
    if low.startswith("ext:") or "::" in low.split("/", 1)[0]:
        raise GitFetchPolicyError("Blocked git transport protocol (ext::)")

    scp = _SCP_SSH_RE.match(raw) if "://" not in raw else None
    if scp:
        user, host, path = scp.group(1), scp.group(2).lower(), scp.group(3)
        if ":" in user or user != "git" or ".." in path.split("/") or path.startswith("-"):
            raise GitFetchPolicyError("Invalid or credential-bearing SSH URL")
        scheme, port, is_ssh = "ssh", 22, True
    else:
        parts = urlsplit(raw)
        scheme = parts.scheme.lower()
        if scheme not in ("https", "ssh"):
            raise GitFetchPolicyError(f"Unsupported or blocked protocol scheme: {scheme or 'none'}")
        if not parts.hostname or "%" in parts.netloc:
            raise GitFetchPolicyError("Malformed URL hostname")
        if scheme == "https" and (parts.username is not None or parts.password is not None or "@" in parts.netloc):
            raise GitFetchPolicyError("Embedded credentials in URL are not allowed")
        if scheme == "ssh" and (parts.password is not None or (parts.username and (":" in parts.username or parts.username != "git"))):
            raise GitFetchPolicyError("Embedded credentials in SSH URL are not allowed")
        host = parts.hostname.lower()
        port = parts.port or (22 if scheme == "ssh" else 443)
        is_ssh = scheme == "ssh"

    try:
        ips = (str(ipaddress.ip_address(host)),)
    except ValueError:
        try:
            ips = tuple(dict.fromkeys(str(x) for x in (resolver or _default_resolver)(host, port) if x))
        except Exception as exc:
            raise GitFetchPolicyError(f"DNS resolution failed for {host}") from exc
    if not ips:
        raise GitFetchPolicyError(f"No DNS records resolved for {host}")

    priv_allow = {str(h).strip().lower() for h in (trusted_private_hosts or ()) if str(h).strip()}
    pub_allow = {str(h).strip().lower() for h in (trusted_hosts or ()) if str(h).strip()}
    any_priv = False
    for ip_s in ips:
        priv, never = _is_private_or_meta_ip(ipaddress.ip_address(ip_s))
        if never:
            raise GitFetchPolicyError(f"Blocked metadata or reserved IP for {host}")
        any_priv = any_priv or priv

    if any_priv or host in _PRIVATE_EXACT or any(host.endswith(s) for s in _PRIVATE_SUFFIXES):
        if host not in priv_allow:
            raise GitFetchPolicyError(f"Private or DNS-rebound IP blocked for {host}")
    elif host not in _BUILTIN_TRUSTED_HOSTS and host not in pub_allow:
        if is_ssh:
            raise GitFetchPolicyError(f"Untrusted SSH host: {host}")
        raise GitFetchConfirmationRequired(f"Unknown public host requires local trust confirmation: {host}")
    return scheme, host, ips


def _enforce_host_policy(
    url: str,
    *,
    trusted_hosts: Iterable[str] | None,
    trusted_private_hosts: Iterable[str] | None,
    config_path: Path | None,
    host_checker: Callable[..., Any] | None,
    resolver: ResolverFn | None,
) -> tuple[str, str, tuple[str, ...]]:
    checker = host_checker
    if checker is None:
        try:
            from interviewbuddy_cli.host_policy import evaluate_host_policy

            checker = evaluate_host_policy
        except ImportError:
            checker = None
    if checker is None:
        return _standalone_host_check(
            url,
            trusted_hosts=trusted_hosts,
            trusted_private_hosts=trusted_private_hosts,
            resolver=resolver,
        )

    decision = checker(
        url,
        config_path=config_path,
        trusted_hosts=trusted_hosts,
        trusted_private_hosts=trusted_private_hosts,
        resolver=resolver,
    )
    if getattr(decision, "allowed", False):
        return (
            str(getattr(decision, "scheme", "https")),
            str(getattr(decision, "host", "")),
            tuple(getattr(decision, "resolved_ips", ())),
        )
    if getattr(decision, "requires_confirmation", False):
        raise GitFetchConfirmationRequired(str(getattr(decision, "message", "Confirmation required")), decision=decision)
    raise GitFetchPolicyError(str(getattr(decision, "message", "Host rejected by policy")))


def _measure_tree(root: Path, *, max_files: int, max_bytes: int) -> tuple[int, int]:
    file_count = 0
    total_bytes = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        rel_dir = Path(dirpath).relative_to(root)
        in_git_dir = rel_dir.parts[:1] == (".git",)
        for fname in filenames:
            fpath = Path(dirpath) / fname
            if fpath.is_symlink():
                raise GitFetchPolicyError(f"Symlink rejected in fetched repository: {fpath.name}")
            size = fpath.stat().st_size
            total_bytes += size
            if not in_git_dir:
                file_count += 1
            if file_count > max_files or total_bytes > max_bytes:
                raise GitFetchLimitError(
                    f"Repository exceeds safety cap (files={file_count}/{max_files}, bytes={total_bytes}/{max_bytes})"
                )
    return file_count, total_bytes


def hardened_git_clone(
    url: str,
    dest_dir: str | Path,
    *,
    branch: str | None = None,
    auth_token: str | None = None,
    timeout_seconds: float = DEFAULT_CLONE_TIMEOUT_S,
    max_bytes: int = DEFAULT_CLONE_MAX_BYTES,
    max_files: int = DEFAULT_CLONE_MAX_FILES,
    trusted_hosts: Iterable[str] | None = None,
    trusted_private_hosts: Iterable[str] | None = None,
    config_path: Path | None = None,
    host_checker: Callable[..., Any] | None = None,
    runner: SubprocessRunner | None = None,
    resolver: ResolverFn | None = None,
) -> GitFetchResult:
    """Shallow-clone a git repo into local cache with hardened git flags and zero code execution."""
    clean_url = (url or "").strip()
    scheme, host, resolved_ips = _enforce_host_policy(
        clean_url,
        trusted_hosts=trusted_hosts,
        trusted_private_hosts=trusted_private_hosts,
        config_path=config_path,
        host_checker=host_checker,
        resolver=resolver,
    )
    clean_branch = (branch or "").strip()
    if clean_branch and (clean_branch.startswith("-") or not _SAFE_BRANCH_RE.match(clean_branch) or ".." in clean_branch):
        raise GitFetchPolicyError(f"Invalid branch name: {clean_branch!r}")

    dest = Path(dest_dir)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and any(dest.iterdir()):
        shutil.rmtree(dest, ignore_errors=True)

    argv = [
        "git",
        "clone",
        "-c",
        "protocol.allow=never",
        "-c",
        "protocol.https.allow=always",
        "-c",
        "protocol.ssh.allow=user",
        "-c",
        "http.followRedirects=false",
        "-c",
        "transfer.fsckObjects=true",
        "-c",
        "core.symlinks=false",
        "--depth",
        "1",
        "--filter=blob:none",
        "--no-recurse-submodules",
        "--single-branch",
    ]
    if clean_branch:
        argv.extend(["--branch", clean_branch])
    argv.extend(["--", clean_url, str(dest)])

    env = os.environ.copy()
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    if auth_token and scheme == "https":
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = f"http.https://{host}/.extraHeader"
        env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: bearer {auth_token}"

    run_fn = runner or _default_runner
    try:
        rc, _out, err = run_fn(argv, env=env, cwd=str(dest.parent), timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise GitFetchLimitError(f"git clone timed out after {timeout_seconds}s") from exc

    if rc != 0:
        shutil.rmtree(dest, ignore_errors=True)
        safe_err = redact_source(err).replace(auth_token, "[REDACTED]") if auth_token else redact_source(err)
        raise GitFetchError(f"git clone failed (rc={rc}): {safe_err[:400]}")

    try:
        file_count, total_bytes = _measure_tree(dest, max_files=max_files, max_bytes=max_bytes)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise

    sha_rc, sha_out, _ = run_fn(["git", "-C", str(dest), "rev-parse", "HEAD"], env=env, cwd=str(dest), timeout=10.0)
    commit_sha = sha_out.strip() if sha_rc == 0 else ""

    return GitFetchResult(
        url=clean_url,
        local_path=dest,
        commit_sha=commit_sha,
        branch=clean_branch,
        file_count=file_count,
        total_bytes=total_bytes,
        resolved_ips=resolved_ips,
    )


def _validate_archive_member_path(raw_name: str) -> PurePosixPath:
    norm = raw_name.replace("\\", "/").lstrip("/")
    if not norm or "\\" in raw_name or raw_name.startswith("/") or ":" in raw_name:
        raise GitFetchPolicyError(f"Unsafe archive entry path: {raw_name!r}")
    p = PurePosixPath(norm)
    if ".." in p.parts:
        raise GitFetchPolicyError(f"Archive path traversal rejected: {raw_name!r}")
    return p


def _extract_zip_safely(
    raw_bytes: bytes,
    dest: Path,
    *,
    max_entries: int,
    max_uncompressed_bytes: int,
    max_expansion_ratio: float,
) -> tuple[int, int]:
    compressed_size = max(1, len(raw_bytes))
    dest_resolved = dest.resolve()
    total_out = 0
    file_count = 0

    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        files = [info for info in zf.infolist() if not info.is_dir()]
        if len(files) > max_entries:
            raise GitFetchLimitError(f"Archive entry count {len(files)} exceeds limit {max_entries}")
        declared_total = sum(max(0, info.file_size) for info in files)
        if declared_total > max_uncompressed_bytes:
            raise GitFetchLimitError("Archive declared uncompressed size exceeds limit")
        if (declared_total / compressed_size) > max_expansion_ratio:
            raise GitFetchLimitError("Archive rejected by ZIP bomb expansion ratio gate")

        for info in files:
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise GitFetchPolicyError(f"Symlink entry rejected in ZIP archive: {info.filename}")
            rel = _validate_archive_member_path(info.filename)
            target = (dest / Path(*rel.parts)).resolve()
            if not target.is_relative_to(dest_resolved):
                raise GitFetchPolicyError(f"Archive member escapes target directory: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as out:
                while chunk := src.read(65536):
                    total_out += len(chunk)
                    if total_out > max_uncompressed_bytes:
                        raise GitFetchLimitError("Archive uncompressed bytes exceeded safety cap")
                    if (total_out / compressed_size) > max_expansion_ratio:
                        raise GitFetchLimitError("Archive rejected mid-stream by ZIP bomb expansion ratio gate")
                    out.write(chunk)
            file_count += 1
    return file_count, total_out


def _extract_targz_safely(
    raw_bytes: bytes,
    dest: Path,
    *,
    max_entries: int,
    max_uncompressed_bytes: int,
    max_expansion_ratio: float,
) -> tuple[int, int]:
    compressed_size = max(1, len(raw_bytes))
    dest_resolved = dest.resolve()
    total_out = 0
    file_count = 0

    with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:gz") as tf:
        members = tf.getmembers()
        files = [m for m in members if not m.isdir()]
        if len(files) > max_entries:
            raise GitFetchLimitError(f"Archive entry count {len(files)} exceeds limit {max_entries}")
        for m in files:
            if m.issym() or m.islnk() or not m.isreg():
                raise GitFetchPolicyError(f"Unsupported or unsafe tar member type: {m.name}")
            rel = _validate_archive_member_path(m.name)
            target = (dest / Path(*rel.parts)).resolve()
            if not target.is_relative_to(dest_resolved):
                raise GitFetchPolicyError(f"Archive member escapes target directory: {m.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            extracted = tf.extractfile(m)
            if extracted is None:
                continue
            with extracted, target.open("wb") as out:
                while chunk := extracted.read(65536):
                    total_out += len(chunk)
                    if total_out > max_uncompressed_bytes:
                        raise GitFetchLimitError("Archive uncompressed bytes exceeded safety cap")
                    if (total_out / compressed_size) > max_expansion_ratio:
                        raise GitFetchLimitError("Archive rejected by compression expansion ratio gate")
                    out.write(chunk)
            file_count += 1
    return file_count, total_out


def hardened_archive_fetch(
    url: str,
    dest_dir: str | Path,
    *,
    auth_token: str | None = None,
    timeout_seconds: float = 60.0,
    max_download_bytes: int = MAX_ARCHIVE_DOWNLOAD_BYTES,
    max_uncompressed_bytes: int = MAX_ARCHIVE_UNCOMPRESSED_BYTES,
    max_entries: int = MAX_ZIP_ENTRIES,
    max_expansion_ratio: float = MAX_EXPANSION_RATIO,
    trusted_hosts: Iterable[str] | None = None,
    trusted_private_hosts: Iterable[str] | None = None,
    config_path: Path | None = None,
    host_checker: Callable[..., Any] | None = None,
    transport: httpx.BaseTransport | None = None,
    resolver: ResolverFn | None = None,
) -> GitFetchResult:
    """Download and safely extract `.zip` / `.tar.gz` / `.tgz` source archives with SSRF and bomb gates."""
    current_url = (url or "").strip()
    if not current_url.lower().startswith("https://"):
        raise GitFetchPolicyError("Archive fetch strictly requires https:// URL")

    headers = {"User-Agent": "InterviewBuddy-Codekit/1.0"}
    client_kwargs: dict[str, Any] = {"timeout": timeout_seconds, "follow_redirects": False}
    if transport is not None:
        client_kwargs["transport"] = transport

    resolved_ips: tuple[str, ...] = ()
    raw_bytes = b""
    with httpx.Client(**client_kwargs) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _scheme, _host, resolved_ips = _enforce_host_policy(
                current_url,
                trusted_hosts=trusted_hosts,
                trusted_private_hosts=trusted_private_hosts,
                config_path=config_path,
                host_checker=host_checker,
                resolver=resolver,
            )
            req_headers = dict(headers)
            if auth_token:
                req_headers["Authorization"] = f"Bearer {auth_token}"
            resp = client.get(current_url, headers=req_headers)
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = (resp.headers.get("location") or "").strip()
                if not loc:
                    raise GitFetchPolicyError("Redirect response missing Location header")
                current_url = urljoin(current_url, loc)
                continue
            if not 200 <= resp.status_code < 300:
                raise GitFetchError(f"Archive download failed (HTTP {resp.status_code})")
            content_len = resp.headers.get("content-length")
            if content_len and content_len.isdigit() and int(content_len) > max_download_bytes:
                raise GitFetchLimitError("Archive download Content-Length exceeds safety cap")
            raw_bytes = resp.content
            if len(raw_bytes) > max_download_bytes:
                raise GitFetchLimitError("Archive download payload exceeds safety cap")
            break
        else:
            raise GitFetchPolicyError("Too many redirects during archive fetch")

    dest = Path(dest_dir)
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)

    path_low = urlsplit(current_url).path.lower()
    try:
        if path_low.endswith((".tar.gz", ".tgz")):
            file_count, total_bytes = _extract_targz_safely(
                raw_bytes,
                dest,
                max_entries=max_entries,
                max_uncompressed_bytes=max_uncompressed_bytes,
                max_expansion_ratio=max_expansion_ratio,
            )
        elif path_low.endswith(".zip"):
            file_count, total_bytes = _extract_zip_safely(
                raw_bytes,
                dest,
                max_entries=max_entries,
                max_uncompressed_bytes=max_uncompressed_bytes,
                max_expansion_ratio=max_expansion_ratio,
            )
        else:
            raise GitFetchPolicyError("Unsupported archive extension; expected .zip, .tar.gz, or .tgz")
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise

    return GitFetchResult(
        url=current_url,
        local_path=dest,
        commit_sha="",
        branch="",
        file_count=file_count,
        total_bytes=total_bytes,
        resolved_ips=resolved_ips,
    )


__all__ = [
    "DEFAULT_CLONE_MAX_BYTES",
    "DEFAULT_CLONE_MAX_FILES",
    "DEFAULT_CLONE_TIMEOUT_S",
    "GitFetchConfirmationRequired",
    "GitFetchError",
    "GitFetchLimitError",
    "GitFetchPolicyError",
    "GitFetchResult",
    "MAX_ARCHIVE_DOWNLOAD_BYTES",
    "MAX_ARCHIVE_UNCOMPRESSED_BYTES",
    "MAX_EXPANSION_RATIO",
    "MAX_ZIP_ENTRIES",
    "hardened_archive_fetch",
    "hardened_git_clone",
]
