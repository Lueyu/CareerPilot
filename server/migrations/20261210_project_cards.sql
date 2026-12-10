-- ProjectCard v1 upward-import storage table (2026-12-10)
-- Idempotent PostgreSQL migration for project_cards table.

CREATE TABLE IF NOT EXISTS project_cards (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id INTEGER NULL REFERENCES projects(id) ON DELETE SET NULL,
    card_id VARCHAR(128) NOT NULL,
    schema_version VARCHAR(32) NOT NULL DEFAULT 'project-card.v1',
    phase VARCHAR(16) NOT NULL DEFAULT 'deep',
    commit_sha VARCHAR(64) NOT NULL,
    repo_name VARCHAR(200) NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    card_json JSONB NOT NULL,
    coverage_json JSONB NOT NULL,
    answerability_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    authorship_json JSONB NOT NULL,
    risks_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    redaction_report JSONB NOT NULL,
    source VARCHAR(32) NOT NULL DEFAULT 'card_import',
    device_id INTEGER NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_project_cards_ws_card_sha UNIQUE (workspace_id, card_id, commit_sha)
);

CREATE INDEX IF NOT EXISTS ix_project_cards_workspace_id
    ON project_cards (workspace_id);

CREATE INDEX IF NOT EXISTS ix_project_cards_project_id
    ON project_cards (project_id);
