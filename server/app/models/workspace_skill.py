"""Workspace-scoped competency dimensions & target weights (Sub-project B)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class WorkspaceSkill(Base):
    """Per-workspace competency dimension linked to a backing `Skill` node.

    Allows every tenant workspace (Finance, Product, Civil Service, Healthcare, Tech, etc.)
    to maintain its own isolated competency radar, custom weights, and target levels while
    keeping 100% FK compatibility with `questions.skill_id`, `evidences.skill_id`, and
    `skill_states.skill_id`.
    """

    __tablename__ = "workspace_skills"
    __table_args__ = (
        UniqueConstraint("workspace_id", "key", name="uq_workspace_skills_ws_key"),
        Index("ix_workspace_skills_workspace_sort", "workspace_id", "sort_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
    )
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    dimensions: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    weight_pct: Mapped[int] = mapped_column(Integer, default=16)
    target_level: Mapped[float] = mapped_column(Float, default=3.8)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    skill = relationship("Skill", lazy="joined")
