"""Constrained decoding (`json_schema` strict) + 1-shot path-error repair helper (B8).

Provides `compile_strict_response_format(schema)` and `run_structured_completion(...)`:
1. Compiles a Pydantic v2 `BaseModel` into an OpenAI-strict-compatible JSON Schema
   (`additionalProperties: false` on every object node, all object properties listed in
   `required`, stripping FSM-unsupported numeric/length bounds from the wire grammar while
   retaining full Pydantic `model_validate` enforcement locally).
2. Dispatches `response_format={"type": "json_schema", ...}` on dialects declaring
   `supports_json_schema=True`, automatically falling back to `json_mode=True` (`json_object`)
   if an upstream relay rejects `json_schema` with HTTP 400.
3. Supports optional bounded `repair_shots` carrying only sanitized Pydantic `ValidationError`
   field paths + error types (never echoing untrusted prose as instructions), with every
   network call metered independently through `AgentAdapter.complete`.
"""
from __future__ import annotations

import copy
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from app.services.llm_dialect import resolve_dialect
from app.services.private_model_billing import BillingScope

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?```\s*$", re.DOTALL | re.IGNORECASE)
_UNSUPPORTED_STRICT_KEYWORDS = frozenset(
    {
        "default",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "pattern",
        "format",
        "examples",
    }
)


@dataclass(frozen=True)
class StructuredCallResult(Generic[T]):
    ok: bool
    parsed: T | None = None
    raw_content: str | None = None
    mode: str = "json_object"
    repair_used: bool = False
    calls: int = 0
    validation_errors: tuple[str, ...] = ()
    last_result: Any = None


def _sanitize_strict_node(node: Any) -> tuple[Any, bool]:
    """Recursively normalize a JSON Schema AST for strict CFG/FSM constrained decoding.

    Returns `(normalized_node, is_strict_compatible)`. Dynamic open `dict[str, T]` maps
    (`additionalProperties` as a dict schema) cannot use OpenAI `strict: true` and return
    `is_strict_compatible=False` so the caller cleanly selects `json_object` mode.
    """
    if isinstance(node, list):
        out_list = []
        for item in node:
            norm, ok = _sanitize_strict_node(item)
            if not ok:
                return node, False
            out_list.append(norm)
        return out_list, True
    if not isinstance(node, dict):
        return node, True

    cleaned: dict[str, Any] = {}
    for key, val in node.items():
        if key in _UNSUPPORTED_STRICT_KEYWORDS:
            continue
        if key in ("$defs", "definitions") and isinstance(val, dict):
            defs_out = {}
            for def_name, def_schema in val.items():
                norm_def, ok = _sanitize_strict_node(def_schema)
                if not ok:
                    return node, False
                defs_out[def_name] = norm_def
            cleaned[key] = defs_out
            continue
        if key == "properties" and isinstance(val, dict):
            props_out = {}
            for prop_name, prop_schema in val.items():
                norm_prop, ok = _sanitize_strict_node(prop_schema)
                if not ok:
                    return node, False
                props_out[prop_name] = norm_prop
            cleaned[key] = props_out
            continue
        norm_val, ok = _sanitize_strict_node(val)
        if not ok:
            return node, False
        cleaned[key] = norm_val

    if cleaned.get("type") == "object" or "properties" in cleaned:
        extra = cleaned.get("additionalProperties")
        if isinstance(extra, dict) or extra is True:
            # Open dictionary map (e.g. dict[str, Any]) is incompatible with strict:true
            return node, False
        props = cleaned.get("properties") or {}
        orig_required = set(cleaned.get("required") or ())
        for prop_name, prop_schema in list(props.items()):
            if prop_name not in orig_required and isinstance(prop_schema, dict):
                # Make optional fields nullable in strict schema so all keys can be in `required`.
                any_of = prop_schema.get("anyOf")
                if isinstance(any_of, list):
                    if not any(isinstance(b, dict) and b.get("type") == "null" for b in any_of):
                        prop_schema["anyOf"] = [*any_of, {"type": "null"}]
                elif prop_schema.get("type") != "null":
                    props[prop_name] = {"anyOf": [prop_schema, {"type": "null"}]}
        cleaned["properties"] = props
        cleaned["required"] = list(props.keys())
        cleaned["additionalProperties"] = False

    return cleaned, True


def compile_strict_response_format(schema: type[BaseModel]) -> dict[str, Any] | None:
    """Compile a Pydantic `BaseModel` into `{"type": "json_schema", "json_schema": ...}`."""
    raw_schema = copy.deepcopy(schema.model_json_schema())
    normalized, compatible = _sanitize_strict_node(raw_schema)
    if not compatible or not isinstance(normalized, dict):
        return None
    raw_name = re.sub(r"[^A-Za-z0-9_-]", "_", schema.__name__)[:64] or "structured_output"
    return {
        "type": "json_schema",
        "json_schema": {
            "name": raw_name,
            "strict": True,
            "schema": normalized,
        },
    }


def extract_json_text(raw_text: str) -> str:
    """Extract clean JSON text (stripping outer Markdown fences) and reject NaN/Infinity."""
    stripped = raw_text.strip()
    fence = _CODE_FENCE_RE.match(stripped)
    candidate = fence.group(1).strip() if fence else stripped
    json.loads(
        candidate,
        parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"non-finite JSON constant: {c}")),
    )
    return candidate


def extract_json_object(raw_text: str) -> Any:
    """Decode a JSON value strictly (rejecting NaN/Infinity), stripping outer Markdown fences if present."""
    return json.loads(
        extract_json_text(raw_text),
        parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"non-finite JSON constant: {c}")),
    )


def format_validation_diagnostics(exc: ValidationError, *, max_items: int = 8) -> list[str]:
    """Extract safe, deterministic field-path diagnostics from a Pydantic ValidationError."""
    diagnostics: list[str] = []
    for err in exc.errors()[:max_items]:
        loc = ".".join(str(part) for part in err.get("loc", ())) or "<root>"
        err_type = str(err.get("type") or "validation_error")[:64]
        msg = str(err.get("msg") or "invalid value")[:120]
        diagnostics.append(f"{loc} [{err_type}]: {msg}")
    return diagnostics


def _child_scope(scope: BillingScope | None, suffix: str) -> BillingScope | None:
    if scope is None:
        return None
    op = f"{scope.operation}:{suffix}"[:160]
    return BillingScope(scope.workspace_id, op)


async def run_structured_completion(
    adapter: Any,
    messages: Sequence[Mapping[str, Any]],
    schema: type[T],
    *,
    cfg: dict[str, Any] | None = None,
    repair_shots: int = 0,
    billing_scope: BillingScope | None = None,
    **kwargs: Any,
) -> StructuredCallResult[T]:
    """Execute a schema-constrained completion with automatic dialect fallback & bounded path repair."""
    if repair_shots < 0 or repair_shots > 2:
        raise ValueError("repair_shots must be between 0 and 2")

    effective_cfg = await adapter._effective() if cfg is None else cfg
    dialect = resolve_dialect(effective_cfg.get("provider"), effective_cfg.get("model"))
    strict_format = compile_strict_response_format(schema) if dialect.supports_json_schema else None

    calls = 0
    if strict_format is not None:
        mode = "json_schema"
        res = await adapter.complete(
            messages,
            cfg=effective_cfg,
            response_format=strict_format,
            billing_scope=billing_scope,
            **kwargs,
        )
        calls += 1
        if not res.ok and (res.error or {}).get("kind") == "http" and (res.error or {}).get("status") == 400:
            # Relay or older checkpoint behind a schema-capable dialect rejected json_schema -> downgrade cleanly.
            mode = "json_object_fallback"
            res = await adapter.complete(
                messages,
                cfg=effective_cfg,
                json_mode=True,
                billing_scope=_child_scope(billing_scope, "schema_fallback"),
                **kwargs,
            )
            calls += 1
    else:
        mode = "json_object"
        res = await adapter.complete(
            messages,
            cfg=effective_cfg,
            json_mode=True,
            billing_scope=billing_scope,
            **kwargs,
        )
        calls += 1

    if not res.ok or not isinstance(res.content, str) or not res.content.strip():
        return StructuredCallResult(ok=False, mode=mode, calls=calls, last_result=res)

    def _validate_text(text: str) -> tuple[T | None, list[str]]:
        try:
            clean_json = extract_json_text(text)
        except (ValueError, TypeError, RecursionError):
            return None, ["<json_decode> [json_invalid]: Output is not a valid JSON object"]
        try:
            return schema.model_validate_json(clean_json), []
        except ValidationError as verr:
            return None, format_validation_diagnostics(verr)

    parsed, diag = _validate_text(res.content)
    if parsed is not None:
        return StructuredCallResult(
            ok=True,
            parsed=parsed,
            raw_content=res.content,
            mode=mode,
            repair_used=False,
            calls=calls,
            last_result=res,
        )

    last_raw = res.content
    last_res = res
    for shot in range(1, repair_shots + 1):
        # Never spend repair budget if output was truncated at max_tokens or transport failed.
        if last_res.finish_reason == "length":
            break
        repair_instruction = (
            "Your previous JSON output failed schema validation at the following field paths:\n"
            + "\n".join(f"- {line}" for line in diag)
            + "\nReturn ONLY one corrected JSON object conforming strictly to the required schema."
        )
        repair_messages = [
            *messages,
            {"role": "assistant", "content": last_raw[:4000]},
            {"role": "user", "content": repair_instruction},
        ]
        repair_res = await adapter.complete(
            repair_messages,
            cfg=effective_cfg,
            json_mode=True,
            billing_scope=_child_scope(billing_scope, f"repair_{shot}"),
            **kwargs,
        )
        calls += 1
        last_res = repair_res
        if not repair_res.ok or not isinstance(repair_res.content, str) or not repair_res.content.strip():
            break
        last_raw = repair_res.content
        parsed, diag = _validate_text(last_raw)
        if parsed is not None:
            return StructuredCallResult(
                ok=True,
                parsed=parsed,
                raw_content=last_raw,
                mode=mode,
                repair_used=True,
                calls=calls,
                last_result=repair_res,
            )

    return StructuredCallResult(
        ok=False,
        raw_content=last_raw,
        mode=mode,
        repair_used=calls > 1,
        calls=calls,
        validation_errors=tuple(diag),
        last_result=last_res,
    )
