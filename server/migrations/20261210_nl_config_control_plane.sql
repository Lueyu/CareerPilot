-- Natural-Language Configuration Control Plane (2026-12-10)
-- Idempotent PostgreSQL migration for config_audit_logs table and indexes.

CREATE TABLE IF NOT EXISTS config_audit_logs (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id INTEGER NULL REFERENCES study_sessions(id) ON DELETE SET NULL,
    message_id INTEGER NULL REFERENCES study_messages(id) ON DELETE SET NULL,
    actor_account_id INTEGER NULL REFERENCES auth_accounts(id) ON DELETE SET NULL,
    domain VARCHAR(48) NOT NULL,
    action VARCHAR(64) NOT NULL,
    risk_tier VARCHAR(8) NOT NULL DEFAULT 'T1',
    target_ref VARCHAR(120) NULL,
    summary TEXT NOT NULL DEFAULT '',
    before_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    after_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    undo_supported BOOLEAN NOT NULL DEFAULT FALSE,
    undone_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_config_audit_logs_ws_created
    ON config_audit_logs (workspace_id, created_at);

CREATE INDEX IF NOT EXISTS ix_config_audit_logs_ws_domain
    ON config_audit_logs (workspace_id, domain);
