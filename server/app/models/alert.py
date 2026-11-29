"""Durable observation/incident state, independent of SMTP evidence."""
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AlertChannel(Base):
    __tablename__ = 'alert_channels'
    scope: Mapped[str] = mapped_column(String(48), primary_key=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    stale_after_seconds: Mapped[int] = mapped_column(Integer)
    readiness: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str] = mapped_column(String(48))


class AlertCondition(Base):
    __tablename__ = 'alert_conditions'
    __table_args__ = (
        CheckConstraint("observation IN ('OK','ALERT','UNKNOWN')"),
        CheckConstraint("incident_state IN ('NORMAL','ACTIVE')"),
    )
    scope: Mapped[str] = mapped_column(String(48), primary_key=True)
    monitor: Mapped[str] = mapped_column(String(24), primary_key=True)
    observation: Mapped[str] = mapped_column(String(8), default='UNKNOWN')
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    stale_after_seconds: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(48))
    facts: Mapped[dict] = mapped_column(JSONB, default=dict)
    policy_hash: Mapped[str] = mapped_column(String(64))
    incident_state: Mapped[str] = mapped_column(String(8), default='NORMAL')
    incident_no: Mapped[int] = mapped_column(Integer, default=0)


class AlertDelivery(Base):
    __tablename__ = 'alert_deliveries'
    __table_args__ = (
        UniqueConstraint('scope', 'monitor', 'incident_no', 'kind', name='uq_alert_delivery'),
        CheckConstraint("kind IN ('ALERT','RECOVERY')"),
        CheckConstraint("status IN ('PENDING','SENDING','DELIVERED','FAILED','UNCERTAIN','CANCELLED')"),
        CheckConstraint('attempts >= 0 AND attempts <= 3'),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    scope: Mapped[str] = mapped_column(String(48), index=True)
    monitor: Mapped[str] = mapped_column(String(24))
    incident_no: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(12), default='PENDING')
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
