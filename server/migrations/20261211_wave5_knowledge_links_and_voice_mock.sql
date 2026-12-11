-- Wave 5: knowledge_links graph table, voice_mock StudySession mode, and scoped MCP credential columns.
CREATE TABLE IF NOT EXISTS knowledge_links (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    src_kind VARCHAR(40) NOT NULL,
    src_id VARCHAR(128) NOT NULL,
    dst_kind VARCHAR(40) NOT NULL,
    dst_id VARCHAR(128) NOT NULL,
    relation VARCHAR(32) NOT NULL,
    provenance VARCHAR(40) NOT NULL DEFAULT 'system',
    confidence DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    meta JSONB NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_knowledge_links_relation
        CHECK (relation IN ('evidences','about_project','tests_skill','contradicts','derived_from','asked_in')),
    CONSTRAINT uq_knowledge_links_edge
        UNIQUE (workspace_id, src_kind, src_id, dst_kind, dst_id, relation)
);

CREATE INDEX IF NOT EXISTS ix_knowledge_links_ws_src
    ON knowledge_links (workspace_id, src_kind, src_id);

CREATE INDEX IF NOT EXISTS ix_knowledge_links_ws_dst
    ON knowledge_links (workspace_id, dst_kind, dst_id);

ALTER TABLE study_sessions
    DROP CONSTRAINT IF EXISTS ck_study_session_active_mode;

ALTER TABLE study_sessions
    ADD CONSTRAINT ck_study_session_active_mode
    CHECK (active_mode IN ('free', 'interview', 'mock', 'project', 'voice_mock'));

ALTER TABLE local_credentials
    ADD COLUMN IF NOT EXISTS scopes_json JSONB NULL,
    ADD COLUMN IF NOT EXISTS label VARCHAR(120) NULL,
    ADD COLUMN IF NOT EXISTS account_id INTEGER NULL;
