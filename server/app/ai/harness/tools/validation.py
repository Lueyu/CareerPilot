"""Strict JSON & Pydantic validation helpers for bounded Agent tool arguments."""
from __future__ import annotations

from collections.abc import Mapping
import json
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ValidationError

if TYPE_CHECKING:
    from app.ai.harness.tools.registry import AgentToolSpec


def _reject_nonfinite_json_constant(const: str) -> None:
    raise ValueError(f"Non-finite JSON constant {const!r} is not allowed")


def validate_tool_arguments(
    spec: AgentToolSpec, raw_arguments: str | Mapping[str, Any]
) -> tuple[BaseModel | None, dict[str, Any] | None]:
    """Parse & validate tool arguments with Pydantic, returning `(parsed, error_observation)`."""
    if isinstance(raw_arguments, str):
        raw_str = raw_arguments.strip() or "{}"
        try:
            payload = json.loads(raw_str, parse_constant=_reject_nonfinite_json_constant)
        except (json.JSONDecodeError, ValueError) as exc:
            return None, {
                "ok": False,
                "status": "error",
                "error_code": "malformed_json_arguments",
                "tool": spec.name,
                "errors": [str(exc)],
                "recovery_hint": f"Pass a valid JSON object matching {spec.name} parameters.",
            }
    elif isinstance(raw_arguments, Mapping):
        payload = dict(raw_arguments)
    else:
        return None, {
            "ok": False,
            "status": "error",
            "error_code": "invalid_argument_type",
            "tool": spec.name,
            "errors": ["Tool arguments must be a JSON object."],
            "recovery_hint": f"Pass a JSON object matching {spec.name} parameters.",
        }

    if not isinstance(payload, dict):
        return None, {
            "ok": False,
            "status": "error",
            "error_code": "invalid_argument_type",
            "tool": spec.name,
            "errors": ["Top-level tool arguments must be a JSON object, not array or scalar."],
            "recovery_hint": f"Pass a JSON object matching {spec.name} parameters.",
        }

    try:
        parsed = spec.args_model.model_validate(payload)
        return parsed, None
    except ValidationError as exc:
        formatted_errs = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", ())) or "<root>"
            formatted_errs.append({"field": loc, "message": err.get("msg", "invalid"), "type": err.get("type", "")})
        return None, {
            "ok": False,
            "status": "error",
            "error_code": "invalid_tool_arguments",
            "tool": spec.name,
            "errors": formatted_errs[:6],
            "recovery_hint": f"Fix the invalid fields in {spec.name} and retry only if needed.",
        }
