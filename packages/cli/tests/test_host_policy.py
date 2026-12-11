"""TDD suite for Track W3-F: 3-tier host trust policy (`interviewbuddy_cli.host_policy`)."""
from __future__ import annotations

from pathlib import Path
import pytest


def test_builtin_8_hosts_auto_allowed_and_dns_rebinding_blocked(tmp_path: Path) -> None:
    from interviewbuddy_cli.host_policy import BUILTIN_TRUSTED_HOSTS, evaluate_host_policy

    assert BUILTIN_TRUSTED_HOSTS == frozenset({
        "github.com",
        "gitlab.com",
        "gitee.com",
        "gitcode.com",
        "bitbucket.org",
        "codeberg.org",
        "dev.azure.com",
        "git.sr.ht",
    })
    cfg = tmp_path / "device.yaml"

    for host in BUILTIN_TRUSTED_HOSTS:
        dec = evaluate_host_policy(
            f"https://{host}/org/repo.git",
            config_path=cfg,
            resolver=lambda h, p: ("93.184.216.34",),
        )
        assert dec.allowed is True
        assert dec.action == "allow"
        assert dec.tier == "builtin_auto"

    # DNS rebinding: built-in host resolving to loopback/private/link-local MUST be denied
    for rebind_ip in ("127.0.0.1", "10.0.0.1", "172.16.0.9", "192.168.1.2", "169.254.169.254", "100.64.0.5", "::1", "fc00::1", "fe80::1", "::ffff:127.0.0.1"):
        dec = evaluate_host_policy(
            "https://github.com/org/repo.git",
            config_path=cfg,
            resolver=lambda h, p, _ip=rebind_ip: (_ip,),
        )
        assert dec.allowed is False
        assert dec.action == "deny"
        assert dec.reason_code in ("DNS_REBIND_PRIVATE_IP", "PRIVATE_HOST_BLOCKED", "METADATA_OR_SPECIAL_IP_BLOCKED")


def test_unknown_public_https_requires_local_confirm_then_persists(tmp_path: Path) -> None:
    from interviewbuddy_cli.host_policy import evaluate_host_policy, load_device_host_policy, trust_public_host

    cfg = tmp_path / "device.yaml"
    url = "https://gitea.opensource.example/team/project.git"
    public_resolver = lambda h, p: ("93.184.216.34",)

    first = evaluate_host_policy(url, config_path=cfg, resolver=public_resolver)
    assert first.allowed is False
    assert first.action == "confirm"
    assert first.requires_confirmation is True
    assert first.tier == "confirm_required"

    # Persist local confirmation
    trust_public_host("gitea.opensource.example", config_path=cfg)
    policy_cfg = load_device_host_policy(cfg)
    assert "gitea.opensource.example" in policy_cfg["trusted_hosts"]

    second = evaluate_host_policy(url, config_path=cfg, resolver=public_resolver)
    assert second.allowed is True
    assert second.action == "allow"
    assert second.tier == "trusted_public"


def test_private_hosts_blocked_unless_explicitly_in_trusted_private_hosts(tmp_path: Path) -> None:
    from interviewbuddy_cli.host_policy import evaluate_host_policy

    cfg = tmp_path / "device.yaml"
    corp_url = "https://gitlab.corp.internal/platform/core.git"
    corp_resolver = lambda h, p: ("10.20.30.40",)

    blocked = evaluate_host_policy(corp_url, config_path=cfg, resolver=corp_resolver)
    assert blocked.allowed is False
    assert blocked.action == "deny"

    # Local device.yaml opts in trusted_private_hosts
    cfg.write_text("trusted_private_hosts:\n  - gitlab.corp.internal\n", encoding="utf-8")
    allowed = evaluate_host_policy(corp_url, config_path=cfg, resolver=corp_resolver)
    assert allowed.allowed is True
    assert allowed.action == "allow"
    assert allowed.tier == "trusted_private"

    # Cloud metadata IP 169.254.169.254 MUST NEVER be trusted even if hostname listed
    meta_blocked = evaluate_host_policy(corp_url, config_path=cfg, resolver=lambda h, p: ("169.254.169.254",))
    assert meta_blocked.allowed is False
    assert meta_blocked.action == "deny"


def test_ssh_trust_and_dangerous_scheme_or_credential_rejections(tmp_path: Path) -> None:
    from interviewbuddy_cli.host_policy import evaluate_host_policy, trust_public_host

    cfg = tmp_path / "device.yaml"
    public_resolver = lambda h, p: ("93.184.216.34",)

    # Built-in SSH allowed
    gh_ssh = evaluate_host_policy("git@github.com:Lueyu/CareerPilot.git", config_path=cfg, resolver=public_resolver)
    assert gh_ssh.allowed is True
    assert gh_ssh.is_ssh is True

    # Unknown SSH host denied until locally trusted
    unk_ssh = evaluate_host_policy("git@git.example.org:team/repo.git", config_path=cfg, resolver=public_resolver)
    assert unk_ssh.allowed is False
    assert unk_ssh.action == "deny"
    assert unk_ssh.reason_code == "UNTRUSTED_SSH_HOST"

    trust_public_host("git.example.org", config_path=cfg)
    trusted_ssh = evaluate_host_policy("ssh://git@git.example.org/team/repo.git", config_path=cfg, resolver=public_resolver)
    assert trusted_ssh.allowed is True

    # Reject file://, ext::, http://, embedded credentials
    for bad in (
        "file:///tmp/repo",
        "ext::sh -c id",
        "http://github.com/Lueyu/CareerPilot.git",
        "https://user:pass@github.com/Lueyu/CareerPilot.git",
        "https://token@github.com/Lueyu/CareerPilot.git",
        "ssh://user:pass@github.com/Lueyu/CareerPilot.git",
    ):
        dec = evaluate_host_policy(bad, config_path=cfg, resolver=public_resolver)
        assert dec.allowed is False
        assert dec.action == "deny"
