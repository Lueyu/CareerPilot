"""Persistent Human-in-the-Loop (HITL) Tool Invocation Ledger (Wave 3 K2).

Tracks Tier-1 `PROPOSAL_WRITE` agent tool calls across process restarts and
concurrent approval clicks (`PENDING_APPROVAL -> APPROVED -> EXECUTED | REJECTED`),
enforcing workspace-scoped `idempotency_key` uniqueness so no duplicate notes,
memories, or practice questions can ever be committed.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ToolInvocation(Base):
    __tablename__ = "tool_invocations"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key", name="uq_tool_invocations_ws_idem"),
        Index("ix_tool_invocations_ws_session", "workspace_id", "session_id", "id"),
        Index("ix_tool_invocations_ws_message", "workspace_id", "message_id"),
    )

    STATUS_PENDING = "PENDING_APPROVAL"
    STATUS_APPROVED = "APPROVED"
    STATUS_EXECUTED = "EXECUTED"
    STATUS_REJECTED = "REJECTED"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("study_sessions.id", ondelete="SET NULL"), nullable=True
    )
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("study_messages.id", ondelete="SET NULL"), nullable=True
    )
    tool_call_id: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    tool_name: Mapped[str] = mapped_column(String(80), nullable=False)
    side_effect_level: Mapped[str] = mapped_column(String(32), nullable=False, default="PROPOSAL_WRITE")
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=STATUS_PENDING)
    arguments_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    result_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
