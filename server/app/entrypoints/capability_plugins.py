"""Explicit Tier-A CapabilityPlugin assembly entrypoint (populated by domain plugins in W2-C)."""
from __future__ import annotations

from app.ai.harness.contracts import CapabilityPlugin
from app.ai.harness.registry import HarnessRegistry, get_harness_registry

# Explicit ordered Tier-A plugin assembly list (no dynamic module scanning).
TIER_A_PLUGINS: tuple[CapabilityPlugin, ...] = ()


def bootstrap_all_plugins(
    reset: bool = False,
    *,
    registry: HarnessRegistry | None = None,
) -> HarnessRegistry:
    """Register all configured Tier-A capability plugins into the target HarnessRegistry."""
    reg = registry if registry is not None else get_harness_registry()
    if reset:
        reg.clear()
    for plugin in TIER_A_PLUGINS:
        if not reg.has_plugin(plugin.id):
            reg.register_plugin(plugin)
    return reg
