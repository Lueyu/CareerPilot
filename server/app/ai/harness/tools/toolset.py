"""Constant per-session OpenAI toolset composition and SHA-256 fingerprint pinning (W2-B)."""
from __future__ import annotations

from collections.abc import Mapping, MutableMapping, Sequence
import hashlib
import json
from typing import TYPE_CHECKING, Any

from app.ai.harness.contracts.specs import RuntimeCapabilities
from app.ai.harness.registry import HarnessRegistry

if TYPE_CHECKING:
    from app.ai.harness.tools.registry import AgentToolSpec

CORE_TOOL_ORDER: tuple[str, ...] = (
    "describe_capabilities",
    "get_settings",
    "propose_settings_patch",
    "query_resources",
    "get_resource",
    "propose_resource_change",
    "run_workflow",
    "load_skill",
    "render_visual",
    "ui_navigate",
    "search_knowledge",
)
WEB_TOOL_NAME = "web_search"
CODE_TOOL_ORDER: tuple[str, ...] = (
    "code_list_tree",
    "code_read_skeletons",
    "code_read_slices",
    "code_search_text",
)
MAX_TOOLS_PER_SESSION = 18


def _has_code_access(runtime: RuntimeCapabilities) -> bool:
    return bool(
        runtime.has_ephemeral_code_upload
        or (runtime.bound_project_id is not None)
        or bool(runtime.paired_devices)
    )


def _generic_specs_by_name() -> dict[str, AgentToolSpec]:
    from app.ai.harness.tools.generic import GENERIC_TOOL_SPECS

    return {spec.name: spec for spec in GENERIC_TOOL_SPECS}


class ToolsetComposer:
    """Compose a constant, byte-deterministic OpenAI tool list pinned per session."""

    def compose_specs(
        self,
        runtime: RuntimeCapabilities,
        *,
        registry: HarnessRegistry | None = None,
    ) -> tuple[AgentToolSpec, ...]:
        del registry
        ordered_names: list[str] = list(CORE_TOOL_ORDER)
        if runtime.web_search_enabled:
            ordered_names.append(WEB_TOOL_NAME)
        if _has_code_access(runtime):
            ordered_names.extend(CODE_TOOL_ORDER)
        if len(ordered_names) > MAX_TOOLS_PER_SESSION:
            raise ValueError(
                f"Composed toolset length {len(ordered_names)} exceeds MAX_TOOLS_PER_SESSION={MAX_TOOLS_PER_SESSION}"
            )
        by_name = _generic_specs_by_name()
        return tuple(by_name[name] for name in ordered_names)

    def compose(
        self,
        runtime: RuntimeCapabilities,
        *,
        registry: HarnessRegistry | None = None,
    ) -> list[dict[str, Any]]:
        specs = self.compose_specs(runtime, registry=registry)
        return [spec.to_openai_schema() for spec in specs]

    @staticmethod
    def toolset_fingerprint(tools: Sequence[Mapping[str, Any]]) -> str:
        canonical = json.dumps(list(tools), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def pin_session_toolset(
        self,
        session_ctx: MutableMapping[str, Any],
        runtime: RuntimeCapabilities,
        *,
        registry: HarnessRegistry | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        """Pin tool flags + SHA-256 fingerprint once per session so intra-session schemas never mutate."""
        pinned = session_ctx.get("toolset_pinned_flags")
        if isinstance(pinned, Mapping) and "web" in pinned and "code" in pinned:
            effective_runtime = RuntimeCapabilities(
                web_search_enabled=bool(pinned["web"]),
                has_ephemeral_code_upload=bool(pinned["code"]),
                bound_project_id=1 if pinned["code"] else None,
            )
        else:
            has_web = bool(runtime.web_search_enabled)
            has_code = _has_code_access(runtime)
            session_ctx["toolset_pinned_flags"] = {"web": has_web, "code": has_code}
            effective_runtime = RuntimeCapabilities(
                web_search_enabled=has_web,
                has_ephemeral_code_upload=has_code,
                bound_project_id=1 if has_code else None,
            )
        tools = self.compose(effective_runtime, registry=registry)
        fp = self.toolset_fingerprint(tools)
        session_ctx["toolset_fingerprint"] = fp
        return tools, fp


__all__ = [
    "CODE_TOOL_ORDER",
    "CORE_TOOL_ORDER",
    "MAX_TOOLS_PER_SESSION",
    "ToolsetComposer",
    "WEB_TOOL_NAME",
]
