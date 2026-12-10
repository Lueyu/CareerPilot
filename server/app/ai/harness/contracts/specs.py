"""Immutable Harness contract dataclasses & protocols (ai layer; zero domains/api/entrypoints imports)."""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

RiskTier = Literal["T0", "T1", "T2", "T3"]
VALID_RISK_TIERS: frozenset[str] = frozenset({"T0", "T1", "T2", "T3"})

Channel = Literal["web", "cli", "mcp", "device"]
VALID_CHANNELS: frozenset[str] = frozenset({"web", "cli", "mcp", "device"})

SettingScope = Literal["session", "workspace", "account", "global"]
VALID_SETTING_SCOPES: frozenset[str] = frozenset({"session", "workspace", "account", "global"})

RequiredRole = Literal["any", "owner"]
VALID_REQUIRED_ROLES: frozenset[str] = frozenset({"any", "owner"})

WriteMode = Literal["normal", "readonly"]


@dataclass(frozen=True)
class PolicyPrincipal:
    is_owner: bool = False
    is_demo: bool = False
    channel: Channel = "web"
    account_id: int | None = None
    workspace_id: int | None = None
    auth_method: str = "pat"
    account_tier: str = "standard"

    def __post_init__(self) -> None:
        if self.channel not in VALID_CHANNELS:
            raise ValueError(f"Invalid principal channel: {self.channel!r}")


@dataclass(frozen=True)
class RuntimeCapabilities:
    paired_devices: tuple[str, ...] = ()
    online_devices: tuple[str, ...] | None = None
    device_capabilities: frozenset[str] = frozenset()
    spend_fuse_tripped: bool = False
    session_write_mode: WriteMode = "normal"
    web_search_enabled: bool = False
    has_ephemeral_code_upload: bool = False
    bound_project_id: int | None = None
    settings_values: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PackContract:
    id: str
    name: str = ""
    allowed_tools: frozenset[str] | None = None
    allowed_workflows: frozenset[str] | None = None
    allowed_settings: frozenset[str] | None = None
    allowed_resources: frozenset[str] | None = None
    capabilities: frozenset[str] = frozenset()
    ui_capabilities: Mapping[str, Any] = field(default_factory=dict)
    settings_defaults: Mapping[str, Any] = field(default_factory=dict)

    def allows_capability(self, capability: str) -> bool:
        if capability in self.ui_capabilities:
            return bool(self.ui_capabilities[capability])
        return capability in self.capabilities


@dataclass(frozen=True)
class SettingSpec:
    path: str
    scope: SettingScope
    value_model: Any
    description: str
    risk: RiskTier | Callable[..., RiskTier]
    getter: Callable[[AsyncSession, Any], Awaitable[Any]]
    setter: Callable[[AsyncSession, Any, Any], Awaitable[Any]] | None = None
    readonly: bool = False
    secret: bool = False
    required_role: RequiredRole = "any"
    client_effect: str | None = None
    required_pack_capability: str | None = None
    required_device_capability: str | None = None
    quota_gated: bool = False
    ui_navigate: str | None = None
    secret_field: str | None = None
    confirm_phrase: Callable[[Mapping[str, Any]], str] | None = None
    synonyms: tuple[str, ...] = ()
    options_provider: Callable[[AsyncSession, Any], Awaitable[Sequence[str]]] | None = None


@dataclass(frozen=True)
class OpSpec:
    name: str
    args_model: type[BaseModel]
    risk: RiskTier | Callable[..., RiskTier]
    handler: Callable[..., Awaitable[dict[str, Any]]]
    undo: Callable[..., Awaitable[Any]] | None = None
    confirm_phrase: Callable[[Mapping[str, Any]], str] | None = None
    required_role: RequiredRole = "any"
    required_pack_capability: str | None = None
    required_device_capability: str | None = None
    quota_gated: bool = False
    ui_navigate: str | None = None
    secret: bool = False
    secret_field: str | None = None
    readonly: bool = False
    description: str = ""


@dataclass(frozen=True)
class ResourceKind:
    kind: str
    description: str
    item_model: type[BaseModel]
    list_handler: Callable[..., Awaitable[list[dict[str, Any]]]]
    get_handler: Callable[..., Awaitable[dict[str, Any] | None]]
    ops: Mapping[str, OpSpec] = field(default_factory=dict)
    required_pack_capability: str | None = None
    required_device_capability: str | None = None
    readonly: bool = False


@dataclass(frozen=True)
class WorkflowSpec:
    name: str
    description: str
    actions: Mapping[str, OpSpec] = field(default_factory=dict)
    required_pack_capability: str | None = None
    required_device_capability: str | None = None


@dataclass(frozen=True)
class SkillIndexEntry:
    name: str
    title: str
    description: str
    plugin_id: str
    path: Path
    command: str | None = None
    tags: tuple[str, ...] = ()
    pack_id: str | None = None


@dataclass(frozen=True)
class VisualKindSpec:
    kind: str
    description: str
    args_model: type[BaseModel]
    validator: Callable[..., tuple[dict[str, Any] | None, str | None]]
    aliases: tuple[str, ...] = ()


@runtime_checkable
class CodeSourceBridge(Protocol):
    async def list_tree(
        self,
        session: AsyncSession,
        ctx: Any,
        *,
        repo: str | None = None,
        path: str = "",
        max_depth: int = 3,
        limit: int = 200,
    ) -> dict[str, Any]: ...

    async def read_skeletons(
        self,
        session: AsyncSession,
        ctx: Any,
        *,
        repo: str | None = None,
        paths: Sequence[str] = (),
    ) -> dict[str, Any]: ...

    async def read_slices(
        self,
        session: AsyncSession,
        ctx: Any,
        *,
        repo: str | None = None,
        slices: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]: ...

    async def search_text(
        self,
        session: AsyncSession,
        ctx: Any,
        *,
        repo: str | None = None,
        query: str = "",
        path_prefix: str = "",
        limit: int = 30,
    ) -> dict[str, Any]: ...


@dataclass(frozen=True)
class CapabilityPlugin:
    id: str
    description: str = ""
    settings: tuple[SettingSpec, ...] = ()
    resources: tuple[ResourceKind, ...] = ()
    workflows: tuple[WorkflowSpec, ...] = ()
    skills_dir: Path | None = None
    visuals: tuple[VisualKindSpec, ...] = ()
    code_bridge: CodeSourceBridge | None = None
