"""Sample Payment Gateway & Saga Coordinator for InterviewBuddy Eval Golden Seed."""
from __future__ import annotations

from dataclasses import dataclass

GATEWAY_P99_TARGET_MS = 38
AIMD_MAX_INFLIGHT = 4096


@dataclass(frozen=True)
class FencingLease:
    resource_key: str
    fencing_token: int
    holder_id: str


class PaymentSagaCoordinator:
    """Coordinates idempotent payment authorization & outbox commit using fencing tokens."""

    def __init__(self, initial_token: int = 100) -> None:
        self._fencing_token = initial_token
        self._committed_keys: dict[str, int] = {}

    def acquire_fencing_token(self, resource_key: str, holder_id: str) -> FencingLease:
        self._fencing_token += 1
        return FencingLease(
            resource_key=resource_key,
            fencing_token=self._fencing_token,
            holder_id=holder_id,
        )

    def commit_with_fence(self, idempotency_key: str, fencing_token: int) -> bool:
        prev = self._committed_keys.get(idempotency_key, 0)
        if fencing_token <= prev:
            return False
        self._committed_keys[idempotency_key] = fencing_token
        return True
