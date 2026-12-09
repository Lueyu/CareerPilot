-- InterviewBuddy v5: RL Interview Note Curation Decision Traces
-- Idempotent migration: safe to run repeatedly via migrate.py and isolated test harness.

CREATE TABLE IF NOT EXISTS curation_decision_traces (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    task_id VARCHAR(64),
    source_kind VARCHAR(24) NOT NULL DEFAULT 'text',
    context_digest VARCHAR(64) NOT NULL DEFAULT '',
    context_snapshot_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_question_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_action VARCHAR(16) NOT NULL DEFAULT 'ADMIT',
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.8,
    rationale TEXT NOT NULL DEFAULT '',
    admitted_question_id INTEGER REFERENCES questions(id) ON DELETE SET NULL,
    explicit_reward INTEGER NOT NULL DEFAULT 0,
    explicit_feedback_at TIMESTAMPTZ,
    implicit_signals_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_curation_decision_traces_workspace_id
    ON curation_decision_traces (workspace_id);

CREATE INDEX IF NOT EXISTS ix_curation_decision_traces_task_id
    ON curation_decision_traces (task_id);

CREATE INDEX IF NOT EXISTS ix_curation_decision_traces_admitted_question_id
    ON curation_decision_traces (admitted_question_id);

CREATE INDEX IF NOT EXISTS ix_curation_traces_ws_action_created
    ON curation_decision_traces (workspace_id, ai_action, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_curation_traces_ws_reward
    ON curation_decision_traces (workspace_id, explicit_reward);
