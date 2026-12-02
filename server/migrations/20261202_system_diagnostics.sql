-- Independent append-only developer diagnostics table (4-layer repro snapshots).
-- Decoupled from background_tasks so user deletion/clearing never loses diagnostic evidence.

CREATE TABLE IF NOT EXISTS system_diagnostics (
    id SERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    category VARCHAR(32) NOT NULL,
    outcome VARCHAR(32) NOT NULL,
    severity VARCHAR(16) NOT NULL DEFAULT 'info',
    correlation_id VARCHAR(128),
    workspace_id INTEGER,
    source_task_id VARCHAR(64),
    error_code VARCHAR(64),
    provider VARCHAR(64),
    model VARCHAR(120),
    base_url_host VARCHAR(160),
    prompt_bundle_version VARCHAR(80),
    prompt_sha256 VARCHAR(64),
    duration_ms INTEGER,
    ttft_ms INTEGER,
    user_action VARCHAR(32),
    user_action_at TIMESTAMPTZ,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    repro_payload JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS ix_sys_diag_created ON system_diagnostics (created_at);
CREATE INDEX IF NOT EXISTS ix_sys_diag_cat_created ON system_diagnostics (category, created_at);
CREATE INDEX IF NOT EXISTS ix_sys_diag_outcome_created ON system_diagnostics (outcome, created_at);
CREATE INDEX IF NOT EXISTS ix_sys_diag_model_created ON system_diagnostics (model, created_at);
CREATE INDEX IF NOT EXISTS ix_sys_diag_source_task ON system_diagnostics (source_task_id);
CREATE INDEX IF NOT EXISTS ix_sys_diag_correlation ON system_diagnostics (correlation_id);
CREATE INDEX IF NOT EXISTS ix_sys_diag_error_code ON system_diagnostics (error_code);
CREATE INDEX IF NOT EXISTS ix_sys_diag_prompt_ver ON system_diagnostics (prompt_bundle_version);
