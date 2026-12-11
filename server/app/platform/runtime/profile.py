"""Deployment profile gate (`DEPLOYMENT_PROFILE=cloud|self_hosted`), strictly confined to `platform/runtime/`."""
from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Literal

DeploymentProfile = Literal["cloud", "self_hosted"]
ObjectStoreBackend = Literal["oss", "local_disk"]
SecurityTier = Literal["hardened", "oss_local"]

VALID_DEPLOYMENT_PROFILES: frozenset[str] = frozenset({"cloud", "self_hosted"})
CLOUD_STORAGE_QUOTA_BYTES = 300 * 1024 * 1024
CLOUD_DAILY_SPEND_FUSE_CNY = 40.0


@dataclass(frozen=True)
class ProfileDefaults:
    """Profile-level topology defaults without leaking topology branching into business logic."""

    topology: DeploymentProfile
    storage_quota_bytes: int | None
    object_store_backend: ObjectStoreBackend
    security_tier: SecurityTier
    daily_spend_fuse_cny: float | None
    require_account: bool
    invite_code_optional: bool
    demo_readonly: bool
    dreaming_default_enabled: bool
    dreaming_requires_byok: bool
    device_relay_repo_daily_limit: int | None

    @property
    def storage_quota_mb(self) -> int | None:
        if self.storage_quota_bytes is None:
            return None
        return self.storage_quota_bytes // (1024 * 1024)


_CLOUD_DEFAULTS = ProfileDefaults(
    topology="cloud",
    storage_quota_bytes=CLOUD_STORAGE_QUOTA_BYTES,
    object_store_backend="oss",
    security_tier="hardened",
    daily_spend_fuse_cny=CLOUD_DAILY_SPEND_FUSE_CNY,
    require_account=True,
    invite_code_optional=True,
    demo_readonly=True,
    dreaming_default_enabled=False,
    dreaming_requires_byok=True,
    device_relay_repo_daily_limit=1,
)

_SELF_HOSTED_DEFAULTS = ProfileDefaults(
    topology="self_hosted",
    storage_quota_bytes=None,
    object_store_backend="local_disk",
    security_tier="oss_local",
    daily_spend_fuse_cny=None,
    require_account=False,
    invite_code_optional=True,
    demo_readonly=True,
    dreaming_default_enabled=True,
    dreaming_requires_byok=False,
    device_relay_repo_daily_limit=None,
)


def get_deployment_profile() -> DeploymentProfile:
    """Return validated deployment topology profile, defaulting to `'cloud'`."""
    raw = (os.environ.get("DEPLOYMENT_PROFILE") or "cloud").strip().lower()
    if raw not in VALID_DEPLOYMENT_PROFILES:
        raise ValueError(f"Invalid DEPLOYMENT_PROFILE: {raw!r}")
    return raw  # type: ignore[return-value]


def get_profile_defaults(profile: DeploymentProfile | None = None) -> ProfileDefaults:
    """Return immutable topology defaults for the active or requested deployment profile."""
    resolved = get_deployment_profile() if profile is None else profile
    if resolved not in VALID_DEPLOYMENT_PROFILES:
        raise ValueError(f"Invalid DEPLOYMENT_PROFILE: {resolved!r}")
    return _CLOUD_DEFAULTS if resolved == "cloud" else _SELF_HOSTED_DEFAULTS


__all__ = [
    "CLOUD_DAILY_SPEND_FUSE_CNY",
    "CLOUD_STORAGE_QUOTA_BYTES",
    "DeploymentProfile",
    "ObjectStoreBackend",
    "ProfileDefaults",
    "SecurityTier",
    "VALID_DEPLOYMENT_PROFILES",
    "get_deployment_profile",
    "get_profile_defaults",
]
