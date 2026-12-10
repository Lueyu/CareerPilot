"""One-paste Link Ingest domain: URL router, workflow, and `INGEST_PLUGIN`."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.domains.ingest.router import (
    ExecutionLocation,
    FallbackLocation,
    IngestRouteDecision,
    LOGIN_WALL_PROVIDERS,
    LinkType,
    PLATFORM_META,
    TargetResourceKind,
    classify_ingest_url,
    normalize_ingest_url,
)

if TYPE_CHECKING:
    from app.domains.ingest.plugin import INGEST_PLUGIN
    from app.domains.ingest.workflow import run_ingest_workflow


def __getattr__(name: str) -> Any:
    if name == "INGEST_PLUGIN":
        from app.domains.ingest import plugin

        return plugin.INGEST_PLUGIN
    if name == "run_ingest_workflow":
        from app.domains.ingest import workflow

        return workflow.run_ingest_workflow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ExecutionLocation",
    "FallbackLocation",
    "INGEST_PLUGIN",
    "IngestRouteDecision",
    "LOGIN_WALL_PROVIDERS",
    "LinkType",
    "PLATFORM_META",
    "TargetResourceKind",
    "classify_ingest_url",
    "normalize_ingest_url",
    "plugin",
    "router",
    "run_ingest_workflow",
    "workflow",
]
