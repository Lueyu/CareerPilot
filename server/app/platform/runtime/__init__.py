"""平台运行时底座：租约执行监管、故障恢复隔离、PG 令牌桶限流、有界故障计数、输入边界、摘录原语、部署档位与就绪探针。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.platform.runtime.profile import DeploymentProfile, get_deployment_profile


def __getattr__(name: str) -> Any:
    if name in ("DeploymentProfile", "get_deployment_profile"):
        from app.platform.runtime import profile

        return getattr(profile, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "DeploymentProfile",
    "excerpts",
    "failure_signals",
    "get_deployment_profile",
    "input_contracts",
    "lease_execution",
    "profile",
    "rate_limits",
    "readiness",
    "recovery_control",
]
