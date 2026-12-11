"""Fail-closed registry for declarative WorkflowSpec state machines."""
from __future__ import annotations

from typing import Any

from app.ai.harness.contracts.specs import OpSpec, WorkflowSpec
from app.ai.harness.registry.resources import validate_op_spec
from app.ai.harness.registry.settings import describe_type_schema


def validate_workflow_spec(workflow: WorkflowSpec) -> None:
    if not isinstance(workflow.name, str) or not workflow.name.strip():
        raise ValueError("WorkflowSpec.name must be a non-empty string")
    seen: set[str] = set()
    for action_key, op in workflow.actions.items():
        if op.name in seen:
            raise ValueError(f"Duplicate workflow action {op.name!r} in workflow {workflow.name!r}")
        validate_op_spec(action_key, op, context_label=f"workflow:{workflow.name}")
        seen.add(op.name)


class WorkflowRegistry:
    """In-memory fail-closed catalog of WorkflowSpec entries."""

    def __init__(self) -> None:
        self._items: dict[str, WorkflowSpec] = {}

    def register(self, workflow: WorkflowSpec) -> None:
        validate_workflow_spec(workflow)
        if workflow.name in self._items:
            raise ValueError(f"Duplicate workflow name: {workflow.name!r}")
        self._items[workflow.name] = workflow

    def get(self, name: str) -> WorkflowSpec | None:
        return self._items.get(name)

    def get_action(self, name: str, action: str) -> OpSpec | None:
        wf = self._items.get(name)
        if wf is None:
            return None
        return wf.actions.get(action)

    def get_op(self, name: str, action: str) -> OpSpec | None:
        return self.get_action(name, action)

    def names(self) -> tuple[str, ...]:
        return tuple(self._items.keys())

    def all(self) -> tuple[WorkflowSpec, ...]:
        return tuple(self._items.values())

    def clear(self) -> None:
        self._items.clear()

    def describe(self, query: str | None = None) -> list[dict[str, Any]]:
        q = (query or "").strip().lower()
        out: list[dict[str, Any]] = []
        for wf in self._items.values():
            if q and q not in wf.name.lower() and q not in wf.description.lower():
                continue
            out.append(
                {
                    "name": wf.name,
                    "description": wf.description,
                    "actions": {
                        action_name: {
                            "risk": op.risk if isinstance(op.risk, str) else "dynamic",
                            "description": op.description,
                            "required_role": op.required_role,
                            "args_schema": describe_type_schema(op.args_model),
                        }
                        for action_name, op in wf.actions.items()
                    },
                }
            )
        return out
