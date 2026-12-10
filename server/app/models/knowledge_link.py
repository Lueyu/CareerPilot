"""KnowledgeLink graph edge model connecting projects, materials, memories, questions, and skills."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

VALID_KNOWLEDGE_LINK_RELATIONS: tuple[str, ...] = (
    "evidences",
    "about_project",
    "tests_skill",
    "contradicts",
    "derived_from",
    "asked_in",
)


class KnowledgeLink(Base):
    """Unified workspace-scoped relation edge without introducing a separate graph DB."""

    __tablename__ = "knowledge_links"
    __table_args__ = (
        CheckConstraint(
            "relation IN ('evidences','about_project','tests_skill','contradicts','derived_from','asked_in')",
            name="ck_knowledge_links_relation",
        ),
        UniqueConstraint(
            "workspace_id",
            "src_kind",
            "src_id",
            "dst_kind",
            "dst_id",
            "relation",
            name="uq_knowledge_links_edge",
        ),
        Index("ix_knowledge_links_ws_src", "workspace_id", "src_kind", "src_id"),
        Index("ix_knowledge_links_ws_dst", "workspace_id", "dst_kind", "dst_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    src_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    src_id: Mapped[str] = mapped_column(String(128), nullable=False)
    dst_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    dst_id: Mapped[str] = mapped_column(String(128), nullable=False)
    relation: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance: Mapped[str] = mapped_column(String(40), default="system", server_default="system", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, server_default="1.0", nullable=False)
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
