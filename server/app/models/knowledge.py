"""Multi-Format Knowledge Base documents, Small-to-Big parent chunks, and Okapi BM25 stats."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        Index(
            "uq_knowledge_documents_ext_ref",
            text("(coalesce(workspace_id, -1))"),
            "source_kind",
            "external_ref_id",
            unique=True,
            postgresql_where=text("external_ref_id IS NOT NULL"),
        ),
        Index("ix_knowledge_documents_ws_status", "workspace_id", "status", "updated_at"),
    )

    STATUS_UPLOADED = "UPLOADED"
    STATUS_PARSING = "PARSING"
    STATUS_INDEXING = "INDEXING"
    STATUS_READY = "READY"
    STATUS_FAILED = "FAILED"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    source_kind: Mapped[str] = mapped_column(String(32), default="uploaded_file", nullable=False)
    external_ref_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    file_name: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    file_suffix: Mapped[str] = mapped_column(String(24), default=".md", nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    raw_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    parsed_markdown: Mapped[str] = mapped_column(Text, default="", nullable=False)
    outline_json: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    parser_meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default=STATUS_UPLOADED, nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    active_embedding_model: Mapped[str] = mapped_column(String(96), default="", nullable=False)
    parent_chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    child_chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(96), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fencing_token: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class KnowledgeParentChunk(Base):
    __tablename__ = "knowledge_parent_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "parent_index", name="uq_knowledge_parent_chunks_doc_idx"),
        Index("ix_knowledge_parent_chunks_ws", "workspace_id", "document_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    parent_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_path: Mapped[str] = mapped_column(Text, default="", nullable=False)
    locator_label: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    body_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SearchTermDf(Base):
    __tablename__ = "search_term_df"

    scope_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    term: Mapped[str] = mapped_column(String(128), primary_key=True)
    doc_freq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class SearchWorkspaceStats(Base):
    __tablename__ = "search_workspace_stats"

    scope_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_doc_len: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
