"""Multi-step ReAct trajectory recording, replay, and Step-K fork ORM models (R1)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class AgentTrajectory(Base):
    __tablename__ = "agent_trajectories"
    __table_args__ = (
        Index("ix_agent_trajectories_ws_created", "workspace_id", "created_at"),
        Index("ix_agent_trajectories_parent", "parent_trajectory_id"),
        Index("ix_agent_trajectories_trace", "trace_id"),
        Index("ix_agent_trajectories_is_eval_created", "is_eval", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    short_code: Mapped[str] = mapped_column(String(32), unique=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    trace_id: Mapped[int | None] = mapped_column(ForeignKey("traces.id", ondelete="SET NULL"), nullable=True)
    session_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(32), default="study_chat_react", server_default="study_chat_react")
    status: Mapped[str] = mapped_column(String(24), default="COMPLETED", server_default="COMPLETED")
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_bundle_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    prompt_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tool_schema_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parent_trajectory_id: Mapped[int | None] = mapped_column(
        ForeignKey("agent_trajectories.id", ondelete="SET NULL"),
        nullable=True,
    )
    fork_from_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    replay_mode: Mapped[str | None] = mapped_column(String(24), nullable=True)
    total_steps: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    stop_reason: Mapped[str | None] = mapped_column(String(48), nullable=True)
    final_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_diff: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    is_eval: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    steps: Mapped[list["AgentTrajectoryStep"]] = relationship(
        back_populates="trajectory",
        lazy="selectin",
        cascade="all, delete-orphan",
        order_by="AgentTrajectoryStep.step_index",
    )


class AgentTrajectoryStep(Base):
    __tablename__ = "agent_trajectory_steps"
    __table_args__ = (
        UniqueConstraint("trajectory_id", "step_index", name="uq_agent_traj_steps_traj_idx"),
        Index("ix_agent_traj_steps_traj_idx", "trajectory_id", "step_index"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    trajectory_id: Mapped[int] = mapped_column(ForeignKey("agent_trajectories.id", ondelete="CASCADE"))
    step_index: Mapped[int] = mapped_column(Integer)
    round_no: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    messages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    tools: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    tool_choice: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    prompt_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assistant_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_calls: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    tool_observations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    finish_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    replayed_from_step_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    trajectory: Mapped[AgentTrajectory] = relationship(back_populates="steps")
