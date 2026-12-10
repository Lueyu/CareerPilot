"""PolicyDecision contract and unified UI card payload projection."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from app.ai.harness.contracts.specs import Channel, RiskTier

DecisionKind = Literal["allow", "hitl", "confirm_phrase", "secret_form", "deny"]

_CARD_KIND_MAP: dict[DecisionKind, str] = {
    "allow": "receipt",
    "hitl": "diff_approve",
    "confirm_phrase": "confirm_phrase",
    "secret_form": "secret_form",
    "deny": "deny",
}


@dataclass(frozen=True)
class PolicyDecision:
    """Deterministic policy verdict returned by PolicyEngine.decide()."""

    kind: DecisionKind
    reason_code: str
    message: str
    risk_tier: RiskTier = "T0"
    can_approve: bool = False
    approval_channel: Channel = "web"
    confirm_phrase: str | None = None
    ui_navigate: str | None = None
    secret_field: str | None = None
    undo_supported: bool = False
    extra: Mapping[str, Any] = field(default_factory=dict)

    @property
    def outcome(self) -> DecisionKind:
        return self.kind

    def to_card_payload(self) -> dict[str, Any]:
        card_kind = "deny_with_link" if (self.kind == "deny" and self.ui_navigate) else _CARD_KIND_MAP[self.kind]
        payload: dict[str, Any] = {
            "decision_kind": self.kind,
            "card_kind": card_kind,
            "reason_code": self.reason_code,
            "message": self.message,
            "risk_tier": self.risk_tier,
            "can_approve": self.can_approve,
            "approval_channel": self.approval_channel,
            "undo_supported": self.undo_supported,
        }
        if self.confirm_phrase is not None:
            payload["confirm_phrase"] = self.confirm_phrase
        if self.ui_navigate is not None:
            payload["ui_navigate"] = self.ui_navigate
            payload["link_to"] = self.ui_navigate
        if self.secret_field is not None:
            payload["secret_field"] = self.secret_field
        if self.extra:
            payload["extra"] = dict(self.extra)
        return payload
