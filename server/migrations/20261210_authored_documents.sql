-- Authored layer document store (2026-12-10)
-- Idempotent PostgreSQL migration for authored_documents table.

CREATE TABLE IF NOT EXISTS authored_documents (
    id BIGSERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    path VARCHAR(240) NOT NULL,
    content TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    content_sha256 VARCHAR(64) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_authored_documents_ws_path UNIQUE (workspace_id, path)
);

CREATE INDEX IF NOT EXISTS ix_authored_documents_ws_id
    ON authored_documents (workspace_id);
