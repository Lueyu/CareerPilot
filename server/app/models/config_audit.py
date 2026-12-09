"""Unified configuration change audit trail & one-click undo ledger."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ConfigAuditLog(Base):
    """Append-only redacted ledger of NL & API configuration mutations with undo support."""

    __tablename__ = "config_audit_logs"
    __table_args__ = (
        Index("ix_config_audit_logs_ws_created", "workspace_id", "created_at"),
        Index("ix_config_audit_logs_ws_domain", "workspace_id", "domain"),
    )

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
    actor_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("auth_accounts.id", ondelete="SET NULL"), nullable=True
    )
    domain: Mapped[str] = mapped_column(String(48), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(8), nullable=False, default="T1")
    target_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    before_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    after_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    undo_supported: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
