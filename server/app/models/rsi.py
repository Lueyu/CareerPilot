"""RSI (Recursive Self-Improvement) platform ORM models."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MessageFeedback(Base):
    """Explicit user thumbs-up/down feedback on assistant replies, decoupled from StudyMessage."""

    __tablename__ = "message_feedback"
    __table_args__ = (
        CheckConstraint("rating IN ('up', 'down')", name="ck_message_feedback_rating"),
        CheckConstraint(
            "reason_tag IS NULL OR reason_tag IN ('inaccurate', 'off_topic', 'too_slow', 'bad_format')",
            name="ck_message_feedback_reason_tag",
        ),
        Index("ix_message_feedback_ws_created", "workspace_id", "created_at"),
        Index("ix_message_feedback_rating_created", "rating", "created_at"),
        Index("ix_message_feedback_exp_variant", "experiment_id", "variant", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    session_id: Mapped[int] = mapped_column(ForeignKey("study_sessions.id", ondelete="CASCADE"))
    message_id: Mapped[int] = mapped_column(ForeignKey("study_messages.id", ondelete="CASCADE"), unique=True)
    rating: Mapped[str] = mapped_column(String(8))
    reason_tag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(String(280), nullable=True)
    release_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    experiment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    variant: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WorkerMetricRollup(Base):
    """Cross-process LLM metric rollup persisted by standalone background workers for Prometheus /metrics (G11)."""

    __tablename__ = "worker_metric_rollups"
    __table_args__ = (
        Index("ix_worker_metric_rollups_updated", "updated_at"),
    )

    worker_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    metric_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    provider: Mapped[str] = mapped_column(String(48), default="unknown")
    model: Mapped[str] = mapped_column(String(120), default="unknown")
    kind: Mapped[str] = mapped_column(String(48), default="llm")
    status: Mapped[str] = mapped_column(String(16), default="ok")
    error_kind: Mapped[str | None] = mapped_column(String(48), nullable=True)
    call_count: Mapped[int] = mapped_column(BigInteger, default=0)
    duration_ms_sum: Mapped[int] = mapped_column(BigInteger, default=0)
    ttft_ms_sum: Mapped[int] = mapped_column(BigInteger, default=0)
    ttft_count: Mapped[int] = mapped_column(BigInteger, default=0)
    prompt_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    completion_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cached_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_savings_cny: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
