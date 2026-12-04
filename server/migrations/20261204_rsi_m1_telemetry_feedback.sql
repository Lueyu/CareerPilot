-- M1: Full-chain RSI attribution columns, message_feedback & cross-process worker_metric_rollups (G11)
-- Expand-Contract compliant & 100% idempotent.

ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS release_sha VARCHAR(40);
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS experiment_id INTEGER;
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS variant VARCHAR(16);
CREATE INDEX IF NOT EXISTS ix_agent_metrics_release_created ON agent_metrics (release_sha, created_at);
CREATE INDEX IF NOT EXISTS ix_agent_metrics_exp_variant ON agent_metrics (experiment_id, variant, created_at);

ALTER TABLE traces ADD COLUMN IF NOT EXISTS release_sha VARCHAR(40);
ALTER TABLE traces ADD COLUMN IF NOT EXISTS experiment_id INTEGER;
ALTER TABLE traces ADD COLUMN IF NOT EXISTS variant VARCHAR(16);
CREATE INDEX IF NOT EXISTS ix_traces_release_started ON traces (release_sha, started_at);
CREATE INDEX IF NOT EXISTS ix_traces_exp_variant ON traces (experiment_id, variant, started_at);

ALTER TABLE system_diagnostics ADD COLUMN IF NOT EXISTS release_sha VARCHAR(40);
ALTER TABLE system_diagnostics ADD COLUMN IF NOT EXISTS experiment_id INTEGER;
ALTER TABLE system_diagnostics ADD COLUMN IF NOT EXISTS variant VARCHAR(16);
CREATE INDEX IF NOT EXISTS ix_sys_diag_release_created ON system_diagnostics (release_sha, created_at);
CREATE INDEX IF NOT EXISTS ix_sys_diag_exp_variant ON system_diagnostics (experiment_id, variant, created_at);

CREATE TABLE IF NOT EXISTS message_feedback (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id INTEGER NOT NULL REFERENCES study_sessions(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL UNIQUE REFERENCES study_messages(id) ON DELETE CASCADE,
    rating VARCHAR(8) NOT NULL CHECK (rating IN ('up', 'down')),
    reason_tag VARCHAR(32) NULL CHECK (reason_tag IS NULL OR reason_tag IN ('inaccurate', 'off_topic', 'too_slow', 'bad_format')),
    note VARCHAR(280) NULL,
    release_sha VARCHAR(40) NULL,
    experiment_id INTEGER NULL,
    variant VARCHAR(16) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_message_feedback_ws_created ON message_feedback (workspace_id, created_at);
CREATE INDEX IF NOT EXISTS ix_message_feedback_rating_created ON message_feedback (rating, created_at);
CREATE INDEX IF NOT EXISTS ix_message_feedback_exp_variant ON message_feedback (experiment_id, variant, created_at);

CREATE TABLE IF NOT EXISTS worker_metric_rollups (
    worker_id VARCHAR(128) NOT NULL,
    metric_key VARCHAR(255) NOT NULL,
    provider VARCHAR(48) NOT NULL DEFAULT 'unknown',
    model VARCHAR(120) NOT NULL DEFAULT 'unknown',
    kind VARCHAR(48) NOT NULL DEFAULT 'llm',
    status VARCHAR(16) NOT NULL DEFAULT 'ok',
    error_kind VARCHAR(48) NULL,
    call_count BIGINT NOT NULL DEFAULT 0,
    duration_ms_sum BIGINT NOT NULL DEFAULT 0,
    ttft_ms_sum BIGINT NOT NULL DEFAULT 0,
    ttft_count BIGINT NOT NULL DEFAULT 0,
    prompt_tokens BIGINT NOT NULL DEFAULT 0,
    completion_tokens BIGINT NOT NULL DEFAULT 0,
    cached_tokens BIGINT NOT NULL DEFAULT 0,
    cache_savings_cny DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (worker_id, metric_key)
);
CREATE INDEX IF NOT EXISTS ix_worker_metric_rollups_updated ON worker_metric_rollups (updated_at);
