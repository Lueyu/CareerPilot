"""Device pairing, scoped device tokens, and 9-kind DeviceTask mailbox ORM models."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Device(Base):
    """Paired local CLI device with hashed token, capabilities, repos, and BYOK sync consent."""

    __tablename__ = "devices"
    __table_args__ = (
        Index("ix_devices_ws_active", "workspace_id", "revoked_at"),
        Index("ix_devices_acct_active", "account_id", "revoked_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("auth_accounts.id", ondelete="SET NULL"), nullable=True
    )
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(24), default="", server_default="", nullable=False)
    scopes_json: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    capabilities_json: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    repos_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    byok_sync_consented: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DevicePairingCode(Base):
    """Ephemeral 6-digit pairing code (10m expiry, single-use, hashed at rest)."""

    __tablename__ = "device_pairing_codes"
    __table_args__ = (
        Index("ix_device_pairing_codes_ws", "workspace_id"),
        Index("ix_device_pairing_codes_expires_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("auth_accounts.id", ondelete="CASCADE"), nullable=True
    )
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    byok_sync_consented: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    scopes_json: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DeviceTask(Base):
    """Typed cloud->device mailbox task with 10m lease fencing and 24h TTL."""

    __tablename__ = "device_tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'leased', 'awaiting_local_approval', 'awaiting_user_auth', "
            "'done', 'failed', 'rejected', 'expired')",
            name="ck_device_tasks_status",
        ),
        Index("ix_device_tasks_ws_status", "workspace_id", "status", "created_at"),
        Index("ix_device_tasks_device_status", "device_id", "status", "created_at"),
        Index("ix_device_tasks_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("auth_accounts.id", ondelete="SET NULL"), nullable=True
    )
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="queued", server_default="queued", nullable=False
    )
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    fencing_token: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    progress_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
