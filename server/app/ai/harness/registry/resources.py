"""Fail-closed registry for ResourceKind and OpSpec contracts."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from app.ai.harness.contracts.specs import (
    OpSpec,
    ResourceKind,
    VALID_REQUIRED_ROLES,
    VALID_RISK_TIERS,
)
from app.ai.harness.registry.settings import describe_type_schema


def validate_op_spec(op_key: str, op: OpSpec, *, context_label: str) -> None:
    if not isinstance(op_key, str) or not op_key.strip() or not isinstance(op.name, str) or not op.name.strip():
        raise ValueError(f"Empty operation name in {context_label}")
    if op_key != op.name:
        raise ValueError(f"Operation key {op_key!r} does not match OpSpec.name {op.name!r} in {context_label}")
    if not callable(op.risk) and op.risk not in VALID_RISK_TIERS:
        raise ValueError(f"Invalid risk tier {op.risk!r} for {context_label}.{op.name}")
    if op.required_role not in VALID_REQUIRED_ROLES:
        raise ValueError(f"Invalid required_role {op.required_role!r} for {context_label}.{op.name}")
    if not (isinstance(op.args_model, type) and issubclass(op.args_model, BaseModel)):
        raise ValueError(f"args_model for {context_label}.{op.name} must be a Pydantic BaseModel subclass")
    if op.handler is None or not callable(op.handler):
        raise ValueError(f"Operation {context_label}.{op.name} requires a callable handler")
    if op.risk == "T3" and op.confirm_phrase is None:
        raise ValueError(f"T3 op {context_label}.{op.name} requires confirm_phrase")
    if op.readonly and op.risk != "T0":
        raise ValueError(f"Readonly op {context_label}.{op.name} must have risk='T0'")


def validate_resource_kind(resource: ResourceKind) -> None:
    if not isinstance(resource.kind, str) or not resource.kind.strip():
        raise ValueError("ResourceKind.kind must be a non-empty string")
    if not (isinstance(resource.item_model, type) and issubclass(resource.item_model, BaseModel)):
        raise ValueError(f"ResourceKind {resource.kind!r} item_model must be a Pydantic BaseModel subclass")
    if not callable(resource.list_handler) or not callable(resource.get_handler):
        raise ValueError(f"ResourceKind {resource.kind!r} requires callable list_handler and get_handler")
    if resource.readonly and resource.ops:
        raise ValueError(f"Readonly resource {resource.kind!r} cannot declare write ops")
    seen_ops: set[str] = set()
    for op_key, op in resource.ops.items():
        if op.name in seen_ops:
            raise ValueError(f"Duplicate op name {op.name!r} in resource {resource.kind!r}")
        validate_op_spec(op_key, op, context_label=f"resource:{resource.kind}")
        seen_ops.add(op.name)


class ResourceRegistry:
    """In-memory fail-closed catalog of ResourceKind entries."""

    def __init__(self) -> None:
        self._items: dict[str, ResourceKind] = {}

    def register(self, resource: ResourceKind) -> None:
        validate_resource_kind(resource)
        if resource.kind in self._items:
            raise ValueError(f"Duplicate resource kind: {resource.kind!r}")
        self._items[resource.kind] = resource

    def get(self, kind: str) -> ResourceKind | None:
        return self._items.get(kind)

    def get_op(self, kind: str, op_name: str) -> OpSpec | None:
        res = self._items.get(kind)
        if res is None:
            return None
        return res.ops.get(op_name)

    def kinds(self) -> tuple[str, ...]:
        return tuple(self._items.keys())

    def all(self) -> tuple[ResourceKind, ...]:
        return tuple(self._items.values())

    def clear(self) -> None:
        self._items.clear()

    def describe(self, query: str | None = None) -> list[dict[str, Any]]:
        q = (query or "").strip().lower()
        out: list[dict[str, Any]] = []
        for res in self._items.values():
            if q and q not in res.kind.lower() and q not in res.description.lower():
                continue
            out.append(
                {
                    "kind": res.kind,
                    "description": res.description,
                    "readonly": res.readonly,
                    "item_schema": describe_type_schema(res.item_model),
                    "ops": {
                        op_name: {
                            "risk": op.risk if isinstance(op.risk, str) else "dynamic",
                            "description": op.description,
                            "undo_supported": op.undo is not None,
                            "required_role": op.required_role,
                            "args_schema": describe_type_schema(op.args_model),
                        }
                        for op_name, op in res.ops.items()
                    },
                }
            )
        return out
