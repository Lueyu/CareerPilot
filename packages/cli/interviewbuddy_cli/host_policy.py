"""3-tier local host trust policy & DNS-rebinding guard for `source.import_url` (Spec §19.2)."""
from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from interviewbuddy_cli.privacy_guard import (
    PRIVACY_BLOCKLIST_ERROR_CODE,
    PrivacyBlocklistError,
    PrivacyCheckResult,
    check_privacy_blocklist,
    enforce_privacy_blocklist,
    scan_arguments_for_blocked_paths,
    scrub_outbound_payload,
    scrub_outbound_text,
)

try:
    import yaml  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - optional fallback
    yaml = None

BUILTIN_TRUSTED_HOSTS: frozenset[str] = frozenset({
    "github.com",
    "gitlab.com",
    "gitee.com",
    "gitcode.com",
    "bitbucket.org",
    "codeberg.org",
    "dev.azure.com",
    "git.sr.ht",
})

_PRIVATE_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".localdomain", ".arpa")
_PRIVATE_EXACT_HOSTS = frozenset({"localhost", "localhost.localdomain", "metadata.google.internal"})
_CGNAT_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")
_ALIBABA_METADATA_IP = ipaddress.IPv4Address("100.100.100.200")
_SCP_SSH_RE = re.compile(r"^([A-Za-z0-9_.-]+)@([A-Za-z0-9.-]+):([^\s]+)$")
_HOSTNAME_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)

ResolverFn = Callable[[str, int], tuple[str, ...]]
DEFAULT_DEVICE_YAML_PATH = Path.home() / ".interviewbuddy" / "device.yaml"


@dataclass(frozen=True)
class HostTrustDecision:
    """Result of evaluating a repository/archive URL against local host trust tiers."""

    url: str
    scheme: str
    host: str
    port: int
    is_ssh: bool
    tier: Literal["builtin_auto", "trusted_public", "confirm_required", "trusted_private", "denied"]
    action: Literal["allow", "confirm", "deny"]
    allowed: bool
    requires_confirmation: bool
    is_private: bool
    resolved_ips: tuple[str, ...]
    reason_code: str
    message: str


def default_dns_resolver(host: str, port: int) -> tuple[str, ...]:
    """Resolve host to deduplicated IP strings via OS getaddrinfo."""
    answers = socket.getaddrinfo(host, port, socket.AF_UNSPEC, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    return tuple(dict.fromkeys(str(item[4][0]) for item in answers if item and len(item) >= 5))


def _load_yaml_dict(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return {}
    if yaml is not None:
        data = yaml.safe_load(raw)
        return dict(data) if isinstance(data, dict) else {}
    # Minimal safe fallback parser if PyYAML is absent
    result: dict[str, list[str]] = {}
    current_key: str | None = None
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith(":") and not stripped.startswith("-"):
            current_key = stripped[:-1].strip()
            result.setdefault(current_key, [])
        elif stripped.startswith("-") and current_key is not None:
            val = stripped[1:].strip().strip("\"'")
            if val:
                result[current_key].append(val)
    return result


def _save_yaml_dict(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if yaml is not None:
        content = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    else:  # pragma: no cover - fallback serializer
        lines: list[str] = []
        for k, v in data.items():
            if isinstance(v, list):
                lines.append(f"{k}:")
                lines.extend(f"  - {item}" for item in v)
            else:
                lines.append(f"{k}: {v}")
        content = "\n".join(lines) + "\n"
    path.write_text(content, encoding="utf-8")


def load_device_host_policy(config_path: Path | None = None) -> dict[str, frozenset[str]]:
    """Read local `trusted_hosts` and `trusted_private_hosts` from `device.yaml`."""
    path = config_path or DEFAULT_DEVICE_YAML_PATH
    data = _load_yaml_dict(path)
    pub = frozenset(str(h).strip().lower() for h in (data.get("trusted_hosts") or []) if str(h).strip())
    priv = frozenset(str(h).strip().lower() for h in (data.get("trusted_private_hosts") or []) if str(h).strip())
    return {"trusted_hosts": pub, "trusted_private_hosts": priv}


def trust_public_host(host: str, *, config_path: Path | None = None) -> list[str]:
    """Persist a user-confirmed public HTTPS host to local `device.yaml` (`trusted_hosts`)."""
    norm = (host or "").strip().lower()
    if not norm or _is_private_hostname(norm):
        raise ValueError(f"Refusing to persist private or invalid host to trusted_hosts: {host!r}")
    path = config_path or DEFAULT_DEVICE_YAML_PATH
    data = _load_yaml_dict(path)
    existing = [str(h).strip().lower() for h in (data.get("trusted_hosts") or []) if str(h).strip()]
    if norm not in existing:
        existing.append(norm)
    data["trusted_hosts"] = existing
    _save_yaml_dict(path, data)
    return existing


def _is_private_hostname(host: str) -> bool:
    h = host.strip().lower()
    return h in _PRIVATE_EXACT_HOSTS or any(h.endswith(suf) for suf in _PRIVATE_HOST_SUFFIXES)


def _classify_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> tuple[bool, bool]:
    """Return `(is_private_or_special, never_trustable)` for an IP address."""
    mapped = getattr(ip_obj, "ipv4_mapped", None)
    if mapped is not None:
        return _classify_ip(mapped)
    never_trustable = (
        ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or (isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj == _ALIBABA_METADATA_IP)
    )
    in_cgnat = isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NETWORK
    is_private = (
        never_trustable
        or in_cgnat
        or ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_reserved
        or not ip_obj.is_global
    )
    return is_private, never_trustable


def _deny(
    *,
    url: str,
    scheme: str = "",
    host: str = "",
    port: int = 0,
    is_ssh: bool = False,
    is_private: bool = False,
    resolved_ips: tuple[str, ...] = (),
    reason_code: str,
    message: str,
) -> HostTrustDecision:
    return HostTrustDecision(
        url=url,
        scheme=scheme,
        host=host,
        port=port,
        is_ssh=is_ssh,
        tier="denied",
        action="deny",
        allowed=False,
        requires_confirmation=False,
        is_private=is_private,
        resolved_ips=resolved_ips,
        reason_code=reason_code,
        message=message,
    )


def _parse_repo_url(raw_url: str) -> tuple[str, str, int, bool]:
    """Validate URL syntax and return `(scheme, host, port, is_ssh)` or raise ValueError."""
    raw = (raw_url or "").strip()
    if (
        not raw
        or len(raw) > 2048
        or any(ord(c) <= 32 or ord(c) == 127 for c in raw)
        or "%00" in raw.lower()
        or "\\" in raw
        or raw.startswith("-")
    ):
        raise ValueError("INVALID_URL")
    lower = raw.lower()
    if lower.startswith("ext:") or "::" in lower.split("/", 1)[0]:
        raise ValueError("BLOCKED_SCHEME")

    scp_match = _SCP_SSH_RE.match(raw) if "://" not in raw else None
    if scp_match:
        user, host, path = scp_match.group(1), scp_match.group(2).lower(), scp_match.group(3)
        if ":" in user or user != "git" or ".." in path.split("/") or path.startswith("-"):
            raise ValueError("EMBEDDED_CREDENTIALS" if ":" in user or user != "git" else "INVALID_URL")
        return "ssh", host, 22, True

    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    if scheme not in ("https", "ssh"):
        raise ValueError("BLOCKED_SCHEME")
    if not parts.hostname or "%" in parts.netloc:
        raise ValueError("INVALID_URL")
    if scheme == "https":
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            raise ValueError("EMBEDDED_CREDENTIALS")
    elif scheme == "ssh":
        if parts.password is not None or (parts.username and ":" in parts.username):
            raise ValueError("EMBEDDED_CREDENTIALS")
        if parts.username and parts.username != "git":
            raise ValueError("EMBEDDED_CREDENTIALS")

    host = parts.hostname.lower()
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        if len(host) > 253 or not _HOSTNAME_RE.match(host):
            raise ValueError("INVALID_URL")
    port = parts.port or (22 if scheme == "ssh" else 443)
    if not 1 <= port <= 65535:
        raise ValueError("INVALID_URL")
    return scheme, host, port, (scheme == "ssh")


def evaluate_host_policy(
    url: str,
    *,
    config_path: Path | None = None,
    trusted_hosts: Iterable[str] | None = None,
    trusted_private_hosts: Iterable[str] | None = None,
    resolver: ResolverFn | None = None,
    confirm_callback: Callable[[HostTrustDecision], bool] | None = None,
) -> HostTrustDecision:
    """Evaluate 3-tier host trust & DNS-rebinding rules before cloning/fetching."""
    raw = (url or "").strip()
    try:
        scheme, host, port, is_ssh = _parse_repo_url(raw)
    except ValueError as exc:
        code = str(exc)
        msg = "URL 包含非法或被禁用的协议，仅允许安全的 HTTPS 或 SSH 地址。" if code == "BLOCKED_SCHEME" else (
            "URL 严禁嵌入用户名、密码或明文凭据。" if code == "EMBEDDED_CREDENTIALS" else "仓库或归档 URL 格式无效。"
        )
        return _deny(url=raw, reason_code=code, message=msg)

    cfg = load_device_host_policy(config_path)
    effective_public = set(cfg["trusted_hosts"])
    if trusted_hosts:
        effective_public.update(str(h).strip().lower() for h in trusted_hosts if str(h).strip())
    effective_private = set(cfg["trusted_private_hosts"])
    if trusted_private_hosts:
        effective_private.update(str(h).strip().lower() for h in trusted_private_hosts if str(h).strip())

    # Resolve IP literal or DNS before any connection
    resolved_ips: tuple[str, ...]
    try:
        ip_lit = ipaddress.ip_address(host)
        resolved_ips = (str(ip_lit),)
    except ValueError:
        resolve_fn = resolver or default_dns_resolver
        try:
            resolved_ips = tuple(dict.fromkeys(str(ip) for ip in resolve_fn(host, port) if ip))
        except Exception:
            return _deny(
                url=raw,
                scheme=scheme,
                host=host,
                port=port,
                is_ssh=is_ssh,
                reason_code="DNS_RESOLUTION_FAILED",
                message=f"无法解析主机名 {host}。",
            )
    if not resolved_ips:
        return _deny(
            url=raw,
            scheme=scheme,
            host=host,
            port=port,
            is_ssh=is_ssh,
            reason_code="DNS_RESOLUTION_FAILED",
            message=f"主机名 {host} 未返回有效 IP 地址。",
        )

    any_private = False
    any_never_trustable = False
    for ip_str in resolved_ips:
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            return _deny(
                url=raw,
                scheme=scheme,
                host=host,
                port=port,
                is_ssh=is_ssh,
                resolved_ips=resolved_ips,
                reason_code="DNS_RESOLUTION_FAILED",
                message=f"DNS 返回无效 IP：{ip_str}",
            )
        priv, never = _classify_ip(ip_obj)
        any_private = any_private or priv
        any_never_trustable = any_never_trustable or never

    if any_never_trustable:
        return _deny(
            url=raw,
            scheme=scheme,
            host=host,
            port=port,
            is_ssh=is_ssh,
            is_private=True,
            resolved_ips=resolved_ips,
            reason_code="METADATA_OR_SPECIAL_IP_BLOCKED",
            message=f"安全策略已拦截云元数据或特殊保留地址（{host}）。",
        )

    host_is_private = any_private or _is_private_hostname(host)
    if host_is_private:
        if host in effective_private:
            return HostTrustDecision(
                url=raw,
                scheme=scheme,
                host=host,
                port=port,
                is_ssh=is_ssh,
                tier="trusted_private",
                action="allow",
                allowed=True,
                requires_confirmation=False,
                is_private=True,
                resolved_ips=resolved_ips,
                reason_code="TRUSTED_PRIVATE_HOST",
                message=f"主机 {host} 已在本地 device.yaml trusted_private_hosts 中显式信任。",
            )
        rebind = host in BUILTIN_TRUSTED_HOSTS or host in effective_public
        return _deny(
            url=raw,
            scheme=scheme,
            host=host,
            port=port,
            is_ssh=is_ssh,
            is_private=True,
            resolved_ips=resolved_ips,
            reason_code="DNS_REBIND_PRIVATE_IP" if rebind else "PRIVATE_HOST_BLOCKED",
            message=f"已拦截解析到内网/回环地址的主机 {host}（仅允许本地 device.yaml trusted_private_hosts 显式配置）。",
        )

    if host in BUILTIN_TRUSTED_HOSTS:
        return HostTrustDecision(
            url=raw,
            scheme=scheme,
            host=host,
            port=port,
            is_ssh=is_ssh,
            tier="builtin_auto",
            action="allow",
            allowed=True,
            requires_confirmation=False,
            is_private=False,
            resolved_ips=resolved_ips,
            reason_code="BUILTIN_TRUSTED",
            message=f"内置可信代码托管主机 {host}，自动允许拉取。",
        )

    if host in effective_public:
        return HostTrustDecision(
            url=raw,
            scheme=scheme,
            host=host,
            port=port,
            is_ssh=is_ssh,
            tier="trusted_public",
            action="allow",
            allowed=True,
            requires_confirmation=False,
            is_private=False,
            resolved_ips=resolved_ips,
            reason_code="LOCALLY_TRUSTED",
            message=f"本地已信任主机 {host}，允许拉取。",
        )

    if is_ssh:
        return _deny(
            url=raw,
            scheme=scheme,
            host=host,
            port=port,
            is_ssh=True,
            is_private=False,
            resolved_ips=resolved_ips,
            reason_code="UNTRUSTED_SSH_HOST",
            message=f"SSH 地址仅对内置或已本地信任的主机开放，未信任主机：{host}。",
        )

    decision = HostTrustDecision(
        url=raw,
        scheme=scheme,
        host=host,
        port=port,
        is_ssh=False,
        tier="confirm_required",
        action="confirm",
        allowed=False,
        requires_confirmation=True,
        is_private=False,
        resolved_ips=resolved_ips,
        reason_code="CONFIRM_PUBLIC_HOST",
        message=f"首次访问公网代码托管主机 {host}，请在本地确认是否信任。",
    )
    if confirm_callback is not None and confirm_callback(decision):
        trust_public_host(host, config_path=config_path)
        return HostTrustDecision(
            url=raw,
            scheme=scheme,
            host=host,
            port=port,
            is_ssh=False,
            tier="trusted_public",
            action="allow",
            allowed=True,
            requires_confirmation=False,
            is_private=False,
            resolved_ips=resolved_ips,
            reason_code="LOCALLY_TRUSTED",
            message=f"已确认并保存信任主机 {host}。",
        )
    return decision


__all__ = [
    "BUILTIN_TRUSTED_HOSTS",
    "DEFAULT_DEVICE_YAML_PATH",
    "HostTrustDecision",
    "PRIVACY_BLOCKLIST_ERROR_CODE",
    "PrivacyBlocklistError",
    "PrivacyCheckResult",
    "check_privacy_blocklist",
    "default_dns_resolver",
    "enforce_privacy_blocklist",
    "evaluate_host_policy",
    "load_device_host_policy",
    "scan_arguments_for_blocked_paths",
    "scrub_outbound_payload",
    "scrub_outbound_text",
    "trust_public_host",
]
