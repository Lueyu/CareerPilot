"""Versioned structured search chunks for Hybrid RAG (KNOWN_ISSUES A1).

Stores parent-child contextualized chunks across question bank, imported interview
sets, study notes, and project source files, bound by `content_sha256` for
deterministic cache invalidation alongside PostgreSQL `tsvector` + `pgvector` HNSW.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Computed, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class SearchChunk(Base):
    __tablename__ = "search_chunks"
    __table_args__ = (
        Index(
            "uq_search_chunks_scope",
            text("(coalesce(workspace_id, -1))"),
            "source_kind",
            "source_id",
            "chunk_index",
            unique=True,
        ),
        Index(
            "ix_search_chunks_lookup",
            "workspace_id",
            "source_kind",
            "source_id",
            "content_sha256",
        ),
        Index("ix_search_chunks_tsv", "tsv", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # NULL workspace_id represents public bank questions visible across workspaces.
    workspace_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    source_kind: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[str] = mapped_column(String(128))
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    content_sha256: Mapped[str] = mapped_column(String(64))
    contextual_header: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(Text, default="")
    chunk_text: Mapped[str] = mapped_column(Text)
    segmented_tokens: Mapped[str] = mapped_column(Text, default="")
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('simple', coalesce(segmented_tokens, ''))", persisted=True),
    )
    embedding_json: Mapped[list[float] | None] = mapped_column(JSONB, nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
