-- M2: 100% Async Online Sampling Judge queue & evaluation storage
-- Expand-Contract compliant & 100% idempotent.

CREATE TABLE IF NOT EXISTS rsi_eval_jobs (
    id SERIAL PRIMARY KEY,
    target_kind VARCHAR(32) NOT NULL CHECK (target_kind IN ('study_chat', 'exam_generation', 'exam_scoring')),
    target_id VARCHAR(64) NOT NULL,
    workspace_id INTEGER NULL REFERENCES workspaces(id) ON DELETE SET NULL,
    release_sha VARCHAR(40) NULL,
    experiment_id INTEGER NULL,
    variant VARCHAR(16) NULL,
    payload_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(24) NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'SKIPPED_FUSE')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    lease_owner VARCHAR(128) NULL,
    lease_until TIMESTAMPTZ NULL,
    error_message TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_rsi_eval_job_target UNIQUE (target_kind, target_id)
);
CREATE INDEX IF NOT EXISTS ix_rsi_eval_jobs_status_created ON rsi_eval_jobs (status, created_at);
CREATE INDEX IF NOT EXISTS ix_rsi_eval_jobs_lease ON rsi_eval_jobs (status, lease_until);

CREATE TABLE IF NOT EXISTS rsi_online_evals (
    id SERIAL PRIMARY KEY,
    job_id INTEGER NOT NULL UNIQUE REFERENCES rsi_eval_jobs(id) ON DELETE CASCADE,
    target_kind VARCHAR(32) NOT NULL CHECK (target_kind IN ('study_chat', 'exam_generation', 'exam_scoring')),
    target_id VARCHAR(64) NOT NULL,
    workspace_id INTEGER NULL REFERENCES workspaces(id) ON DELETE SET NULL,
    release_sha VARCHAR(40) NULL,
    experiment_id INTEGER NULL,
    variant VARCHAR(16) NULL,
    judge_provider VARCHAR(48) NULL,
    judge_model VARCHAR(120) NULL,
    same_family_judge BOOLEAN NOT NULL DEFAULT FALSE,
    rubric_version VARCHAR(32) NOT NULL,
    overall_score DOUBLE PRECISION NOT NULL,
    dimension_scores JSONB NOT NULL DEFAULT '{}'::jsonb,
    failure_tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    rationale TEXT NOT NULL DEFAULT '',
    cost_cny DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rsi_online_evals_kind_created ON rsi_online_evals (target_kind, created_at);
CREATE INDEX IF NOT EXISTS ix_rsi_online_evals_release_created ON rsi_online_evals (release_sha, created_at);
CREATE INDEX IF NOT EXISTS ix_rsi_online_evals_exp_variant ON rsi_online_evals (experiment_id, variant, created_at);
CREATE INDEX IF NOT EXISTS ix_rsi_online_evals_score ON rsi_online_evals (overall_score, created_at);
