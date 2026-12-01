"""Persistent background tasks (resilient streaming AI Live Exam generation & Task Center)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class BackgroundTask(Base):
    __tablename__ = "background_tasks"
    __table_args__ = (
        Index("ix_background_tasks_ws_created", "workspace_id", "created_at"),
        Index("ix_background_tasks_ws_status", "workspace_id", "status"),
    )

    STATUS_QUEUED = "queued"
    STATUS_RUNNING = "running"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"
    STATUS_CANCELLED = "cancelled"

    KIND_AI_LIVE_EXAM = "ai_live_exam"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40), default=KIND_AI_LIVE_EXAM)
    status: Mapped[str] = mapped_column(String(24), default=STATUS_QUEUED)
    title: Mapped[str] = mapped_column(String(200), default="")
    origin_session_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id", ondelete="SET NULL"), nullable=True)
    target_count: Mapped[int] = mapped_column(Integer, default=5)
    completed_count: Mapped[int] = mapped_column(Integer, default=0)
    retry_round: Mapped[int] = mapped_column(Integer, default=0)
    max_retry_rounds: Mapped[int] = mapped_column(Integer, default=3)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=300)
    stage: Mapped[str] = mapped_column(String(32), default="preparing")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    config_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    stages_json: Mapped[list] = mapped_column(JSONB, default=list)
    thinking_log: Mapped[list] = mapped_column(JSONB, default=list)
    error_detail: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
