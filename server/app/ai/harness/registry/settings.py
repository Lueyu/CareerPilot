"""Fail-closed registry for declarative SettingSpec definitions."""
from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, TypeAdapter

from app.ai.harness.contracts.specs import (
    SettingSpec,
    VALID_REQUIRED_ROLES,
    VALID_RISK_TIERS,
    VALID_SETTING_SCOPES,
)

_SETTING_PATH_RE = re.compile(r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*$")


def describe_type_schema(value_model: Any) -> dict[str, Any]:
    """Convert a Pydantic model or Python typing annotation into a JSON-serializable schema dict."""
    try:
        if isinstance(value_model, type) and issubclass(value_model, BaseModel):
            schema = value_model.model_json_schema()
        else:
            schema = TypeAdapter(value_model).json_schema()
        schema.pop("title", None)
        return schema
    except Exception:
        return {"type": getattr(value_model, "__name__", str(value_model))}


def validate_setting_spec(spec: SettingSpec) -> None:
    if not isinstance(spec.path, str) or not _SETTING_PATH_RE.fullmatch(spec.path.strip()):
        raise ValueError(f"Invalid setting path: {spec.path!r}")
    if spec.scope not in VALID_SETTING_SCOPES:
        raise ValueError(f"Invalid setting scope {spec.scope!r} for {spec.path!r}")
    if spec.required_role not in VALID_REQUIRED_ROLES:
        raise ValueError(f"Invalid required_role {spec.required_role!r} for {spec.path!r}")
    if not callable(spec.risk) and spec.risk not in VALID_RISK_TIERS:
        raise ValueError(f"Invalid risk tier {spec.risk!r} for {spec.path!r}")
    if spec.getter is None or not callable(spec.getter):
        raise ValueError(f"Setting {spec.path!r} requires a callable getter")
    if spec.readonly and spec.setter is not None:
        raise ValueError(f"Readonly setting {spec.path!r} must have setter=None")
    if spec.secret and spec.setter is not None:
        raise ValueError(f"Secret setting {spec.path!r} must have setter=None")
    if not spec.readonly and not spec.secret and spec.setter is None:
        raise ValueError(f"Writable setting {spec.path!r} requires a setter")
    if spec.risk == "T3" and spec.confirm_phrase is None:
        raise ValueError(f"T3 setting {spec.path!r} requires confirm_phrase")


class SettingsRegistry:
    """In-memory fail-closed catalog of SettingSpec entries."""

    def __init__(self) -> None:
        self._items: dict[str, SettingSpec] = {}

    def register(self, spec: SettingSpec) -> None:
        validate_setting_spec(spec)
        if spec.path in self._items:
            raise ValueError(f"Duplicate setting path: {spec.path!r}")
        self._items[spec.path] = spec

    def get(self, path: str) -> SettingSpec | None:
        return self._items.get(path)

    def require(self, path: str) -> SettingSpec:
        spec = self._items.get(path)
        if spec is None:
            raise KeyError(f"Unknown setting path: {path!r}")
        return spec

    def paths(self) -> tuple[str, ...]:
        return tuple(self._items.keys())

    def all(self) -> tuple[SettingSpec, ...]:
        return tuple(self._items.values())

    def clear(self) -> None:
        self._items.clear()

    def describe(self, query: str | None = None) -> list[dict[str, Any]]:
        q = (query or "").strip().lower()
        out: list[dict[str, Any]] = []
        for spec in self._items.values():
            if q and not (
                q in spec.path.lower()
                or q in spec.description.lower()
                or any(q in syn.lower() for syn in spec.synonyms)
            ):
                continue
            out.append(
                {
                    "path": spec.path,
                    "scope": spec.scope,
                    "description": spec.description,
                    "risk": spec.risk if isinstance(spec.risk, str) else "dynamic",
                    "readonly": spec.readonly,
                    "secret": spec.secret,
                    "required_role": spec.required_role,
                    "client_effect": spec.client_effect,
                    "ui_navigate": spec.ui_navigate,
                    "synonyms": list(spec.synonyms),
                    "value_schema": describe_type_schema(spec.value_model),
                }
            )
        return out
