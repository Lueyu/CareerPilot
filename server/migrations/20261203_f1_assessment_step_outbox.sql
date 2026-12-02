-- Wave 4 F1: Cross-node PostgreSQL assessment_step_outbox for idempotent zero-double-pay recovery.
CREATE TABLE IF NOT EXISTS assessment_step_outbox (
    id SERIAL PRIMARY KEY,
    step_id INTEGER NOT NULL REFERENCES assessment_scoring_steps(id) ON DELETE CASCADE,
    run_id INTEGER NOT NULL REFERENCES assessment_scoring_runs(id) ON DELETE CASCADE,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    input_hash VARCHAR(64) NOT NULL,
    generation INTEGER NOT NULL,
    fencing_token INTEGER NOT NULL,
    result_sha256 VARCHAR(64) NOT NULL,
    result_json JSONB NOT NULL,
    acknowledged_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_assessment_step_outbox_step_hash UNIQUE (step_id, input_hash)
);

CREATE INDEX IF NOT EXISTS ix_assessment_step_outbox_step_id ON assessment_step_outbox (step_id);
CREATE INDEX IF NOT EXISTS ix_assessment_step_outbox_run_id ON assessment_step_outbox (run_id);
CREATE INDEX IF NOT EXISTS ix_assessment_step_outbox_workspace_id ON assessment_step_outbox (workspace_id);
CREATE INDEX IF NOT EXISTS ix_assessment_step_outbox_input_hash ON assessment_step_outbox (input_hash);
CREATE INDEX IF NOT EXISTS ix_assessment_step_outbox_ack_created ON assessment_step_outbox (acknowledged_at, created_at);
