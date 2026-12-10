"""Upward-imported ProjectCard v1 model for privacy-safe cloud storage."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ProjectCard(Base):
    """Privacy-safe ProjectCard v1 imported from local CLI or paired device."""

    __tablename__ = "project_cards"
    __table_args__ = (
        UniqueConstraint("workspace_id", "card_id", "commit_sha", name="uq_project_cards_ws_card_sha"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    card_id: Mapped[str] = mapped_column(String(128))
    schema_version: Mapped[str] = mapped_column(String(32), default="project-card.v1", server_default="project-card.v1")
    phase: Mapped[str] = mapped_column(String(16), default="deep", server_default="deep")
    commit_sha: Mapped[str] = mapped_column(String(64))
    repo_name: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    card_json: Mapped[dict] = mapped_column(JSONB)
    coverage_json: Mapped[dict] = mapped_column(JSONB)
    answerability_score: Mapped[float] = mapped_column(Float, default=0.0)
    authorship_json: Mapped[dict] = mapped_column(JSONB)
    risks_json: Mapped[list] = mapped_column(JSONB, default=list)
    redaction_report: Mapped[dict] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(32), default="card_import", server_default="card_import")
    device_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
