"""RL 面经自主入库决策轨迹模型（ADMIT / ADAPT / SKIP + 显式/隐式奖励闭环）。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class CurationDecisionTrace(Base):
    """Records one AI autonomous curation decision and user/implicit RL reward signals."""

    __tablename__ = "curation_decision_traces"
    __table_args__ = (
        Index("ix_curation_traces_ws_action_created", "workspace_id", "ai_action", "created_at"),
        Index("ix_curation_traces_ws_reward", "workspace_id", "explicit_reward"),
    )

    ACTION_ADMIT = "ADMIT"
    ACTION_ADAPT = "ADAPT"
    ACTION_SKIP = "SKIP"

    SOURCE_FILE = "file"
    SOURCE_URL = "url"
    SOURCE_TEXT = "text"
    SOURCE_CHAT = "chat"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source_kind: Mapped[str] = mapped_column(String(24), default=SOURCE_TEXT)
    context_digest: Mapped[str] = mapped_column(String(64), default="")
    context_snapshot_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    raw_question_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    ai_action: Mapped[str] = mapped_column(String(16), default=ACTION_ADMIT)
    confidence: Mapped[float] = mapped_column(Float, default=0.8)
    rationale: Mapped[str] = mapped_column(Text, default="")
    admitted_question_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("questions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    explicit_reward: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    explicit_feedback_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    implicit_signals_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
