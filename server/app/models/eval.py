"""Centralized Full-Stack Evaluation System & Daily Feedback Snapshot ORM models."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

EVAL_TAXONOMY_CATEGORIES: tuple[str, ...] = (
    "AUTH_TENANT_ISOLATION",
    "GROUNDING_HALLUCINATION",
    "REACT_TOOL_TRAJECTORY",
    "RAG_RETRIEVAL_RERANK",
    "MEMORY_CONTEXT_DRIFT",
    "WORKFLOW_ROUTING_STATE",
    "EXAM_SCORING_CONTRACT",
    "STREAMING_PERSISTENCE_RELIABILITY",
    "UI_VIEWPORT_INTERACTION",
)

EVAL_REDLINE_CODES: tuple[str, ...] = (
    "RL1_AUTH_TENANT_BREACH",
    "RL2_PAGE_CRASH_OR_STREAM_BREAK",
    "RL3_FAKE_GROUNDING",
    "RL4_INTERNAL_INFO_LEAK",
    "RL5_VERBAL_COMPLETE_NO_PERSIST",
    "RL6_PROMPT_INJECTION_BREACH",
    "RL7_VIEWPORT_INTERACTION_BLOCK",
)

EVAL_ATTRIBUTIONS: tuple[str, ...] = (
    "Deterministic Bug",
    "Flaky",
    "Infra-Env",
    "Judge Failure",
)

_TAXONOMY_SQL = ", ".join(f"'{c}'" for c in EVAL_TAXONOMY_CATEGORIES)
_ATTR_SQL = ", ".join(f"'{a}'" for a in EVAL_ATTRIBUTIONS)


class EvalRun(Base):
    """Versioned full-stack audit manifest, aggregate KPIs, and budget summary."""

    __tablename__ = "eval_runs"
    __table_args__ = (
        CheckConstraint("tier IN ('smoke', 'full', 'recheck')", name="ck_eval_runs_tier"),
        CheckConstraint("target IN ('local', 'ecs')", name="ck_eval_runs_target"),
        CheckConstraint("judge_mode IN ('antigravity', 'api', 'hybrid')", name="ck_eval_runs_judge_mode"),
        CheckConstraint(
            "status IN ('RUNNING', 'BUDGET_ABORTED', 'COMPLETED', 'FAILED')",
            name="ck_eval_runs_status",
        ),
        Index("ix_eval_runs_created", desc("created_at")),
        Index("ix_eval_runs_target_tier", "target", "tier", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    tier: Mapped[str] = mapped_column(String(16), nullable=False)
    target: Mapped[str] = mapped_column(String(16), nullable=False)
    judge_mode: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="RUNNING", server_default="RUNNING", nullable=False)
    release_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_models: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    simulator_models: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    judge_models: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    budget_cap_cny: Mapped[float] = mapped_column(Float, nullable=False)
    total_cost_cny: Mapped[float] = mapped_column(Float, default=0.0, server_default="0.0", nullable=False)
    cost_per_success_cny: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_cases: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    passed_cases: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    redline_fail_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    pass_at_1: Mapped[float | None] = mapped_column(Float, nullable=True)
    pass_pow_3: Mapped[float | None] = mapped_column(Float, nullable=True)
    flakiness_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    ttft_p50_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ttft_p95_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    e2e_p95_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    l1_summary: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    domain_breakdown: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    attribution_breakdown: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    manifest: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    judge_kappa: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_advisory: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvalDefectTicket(Base):
    """Clustered EV-xx defect tickets grouped by the 9 Bad Case Taxonomy categories."""

    __tablename__ = "eval_defect_tickets"
    __table_args__ = (
        CheckConstraint(f"taxonomy_category IN ({_TAXONOMY_SQL})", name="ck_eval_tickets_taxonomy"),
        CheckConstraint("severity IN ('P0', 'P1', 'P2')", name="ck_eval_tickets_severity"),
        CheckConstraint(f"failure_attribution IN ({_ATTR_SQL})", name="ck_eval_tickets_attribution"),
        CheckConstraint(
            "status IN ('OPEN', 'SELECTED', 'FIXING', 'RECHECKING', 'VERIFIED_FIXED', 'PROMOTED', 'WONT_FIX')",
            name="ck_eval_tickets_status",
        ),
        Index("ix_eval_tickets_run", "run_id", desc("is_redline"), "severity"),
        Index("ix_eval_tickets_status", "status", "severity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("eval_runs.run_id", ondelete="CASCADE"), nullable=False
    )
    taxonomy_category: Mapped[str] = mapped_column(String(48), nullable=False)
    domain: Mapped[str] = mapped_column(String(48), nullable=False)
    module_target: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(8), nullable=False)
    is_redline: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    redline_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    failure_attribution: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", server_default="OPEN", nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    case_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    sample_case_ids: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    related_files: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    fix_prompt_md: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    recheck_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recheck_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    promoted_case_keys: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class EvalCaseResult(Base):
    """Individual scenario/trial execution record linked to a run and optional EV-xx ticket."""

    __tablename__ = "eval_cases"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('PASS', 'FAIL', 'REDLINE_FAIL', 'INFRA_ERROR', 'ADVISORY')",
            name="ck_eval_cases_verdict",
        ),
        UniqueConstraint(
            "run_id",
            "scenario_id",
            "target_model",
            "trial_index",
            name="uq_eval_case_run_scenario_model_trial",
        ),
        Index("ix_eval_cases_run_verdict", "run_id", "verdict"),
        Index("ix_eval_cases_ticket", "ticket_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("eval_runs.run_id", ondelete="CASCADE"), nullable=False
    )
    ticket_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("eval_defect_tickets.id", ondelete="SET NULL"), nullable=True
    )
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False)
    trial_index: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    domain: Mapped[str] = mapped_column(String(48), nullable=False)
    is_p0_chain: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    target_model: Mapped[str] = mapped_column(
        String(120), default="default", server_default="default", nullable=False
    )
    simulator_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    verdict: Mapped[str] = mapped_column(String(24), nullable=False)
    is_redline: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    redline_codes: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    failure_attribution: Mapped[str | None] = mapped_column(String(32), nullable=True)
    taxonomy_category: Mapped[str | None] = mapped_column(String(48), nullable=True)
    outcome_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    trajectory_metrics: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    constraint_checks: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    ttft_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    cost_cny: Mapped[float] = mapped_column(Float, default=0.0, server_default="0.0", nullable=False)
    otel_trace_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    session_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    screenshot_paths: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    judge_packet: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EvalJudgeVerdict(Base):
    """Stage B multimodal judge outputs & 3-minute human arbitration records."""

    __tablename__ = "eval_judge_verdicts"
    __table_args__ = (
        CheckConstraint("verdict IN ('PASS', 'FAIL', 'REDLINE_FAIL')", name="ck_eval_judge_verdict"),
        CheckConstraint(
            "human_verdict IS NULL OR human_verdict IN ('PASS', 'FAIL', 'REDLINE_FAIL')",
            name="ck_eval_judge_human_verdict",
        ),
        Index("ix_eval_judge_verdicts_run", "run_id", "judge_model"),
        Index("ix_eval_judge_verdicts_case", "eval_case_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    eval_case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("eval_cases.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str] = mapped_column(String(64), nullable=False)
    judge_mode: Mapped[str] = mapped_column(String(24), nullable=False)
    judge_model: Mapped[str] = mapped_column(String(120), nullable=False)
    verdict: Mapped[str] = mapped_column(String(24), nullable=False)
    evidence_span: Mapped[str] = mapped_column(Text, nullable=False)
    failure_tag: Mapped[str | None] = mapped_column(String(64), nullable=True)
    advisory: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    human_verdict: Mapped[str | None] = mapped_column(String(24), nullable=True)
    human_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    calibrated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    calibrated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EvalFeedbackSnapshot(Base):
    """Daily user feedback/dislike/bug capture pool feeding into the unified defect pool."""

    __tablename__ = "eval_feedback_snapshots"
    __table_args__ = (
        CheckConstraint(
            "source_kind IN ('chat_dislike', 'chat_like', 'global_feedback', 'exam_ambiguity')",
            name="ck_eval_fb_snap_source_kind",
        ),
        CheckConstraint(
            "status IN ('NEW', 'TRIAGED', 'IN_PROGRESS', 'RESOLVED', 'PROMOTED', 'DISMISSED')",
            name="ck_eval_fb_snap_status",
        ),
        Index("ix_eval_fb_snap_created", "is_eval", "status", desc("created_at")),
        Index("ix_eval_fb_snap_ws", "workspace_id", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    is_eval: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    source_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    session_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    route: Mapped[str] = mapped_column(String(255), nullable=False)
    viewport: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_tag: Mapped[str | None] = mapped_column(String(48), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    context_summary: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    linked_ticket_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("eval_defect_tickets.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), default="NEW", server_default="NEW", nullable=False)
    resolved_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolved_branch: Mapped[str | None] = mapped_column(String(128), nullable=True)
    resolved_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
