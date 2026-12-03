"""Versioned structured child search chunks for Small-to-Big Hybrid RAG v2."""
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
        Index("ix_search_chunks_document_id", "document_id", "chunk_index"),
        Index("ix_search_chunks_tsv", "tsv", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    document_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=True
    )
    parent_chunk_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("knowledge_parent_chunks.id", ondelete="CASCADE"), nullable=True
    )
    source_kind: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[str] = mapped_column(String(128))
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    locator_label: Mapped[str] = mapped_column(String(120), default="")
    content_sha256: Mapped[str] = mapped_column(String(64))
    contextual_header: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(Text, default="")
    chunk_text: Mapped[str] = mapped_column(Text)
    segmented_tokens: Mapped[str] = mapped_column(Text, default="")
    doc_len: Mapped[int] = mapped_column(Integer, default=0)
    token_freq: Mapped[dict] = mapped_column(JSONB, default=dict)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('simple', coalesce(segmented_tokens, ''))", persisted=True),
    )
    embedding_model: Mapped[str] = mapped_column(String(96), default="")
    embedding_json: Mapped[list[float] | None] = mapped_column(JSONB, nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
