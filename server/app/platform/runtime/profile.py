"""Deployment profile gate (`DEPLOYMENT_PROFILE=cloud|self_hosted`), strictly confined to `platform/runtime/`."""
from __future__ import annotations

import os
from typing import Literal

DeploymentProfile = Literal["cloud", "self_hosted"]
VALID_DEPLOYMENT_PROFILES: frozenset[str] = frozenset({"cloud", "self_hosted"})


def get_deployment_profile() -> DeploymentProfile:
    """Return validated deployment topology profile, defaulting to `'cloud'`."""
    raw = (os.environ.get("DEPLOYMENT_PROFILE") or "cloud").strip().lower()
    if raw not in VALID_DEPLOYMENT_PROFILES:
        raise ValueError(f"Invalid DEPLOYMENT_PROFILE: {raw!r}")
    return raw  # type: ignore[return-value]
