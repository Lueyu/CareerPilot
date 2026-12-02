-- Wave 3 K2: Persistent Human-in-the-Loop (HITL) ToolInvocation Ledger
CREATE TABLE IF NOT EXISTS tool_invocations (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id INTEGER REFERENCES study_sessions(id) ON DELETE SET NULL,
    message_id INTEGER REFERENCES study_messages(id) ON DELETE SET NULL,
    tool_call_id VARCHAR(120) NOT NULL DEFAULT '',
    tool_name VARCHAR(80) NOT NULL,
    side_effect_level VARCHAR(32) NOT NULL DEFAULT 'PROPOSAL_WRITE',
    idempotency_key VARCHAR(64) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING_APPROVAL',
    arguments_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    summary_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    result_json JSONB,
    reject_reason TEXT,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    approved_at TIMESTAMPTZ,
    executed_at TIMESTAMPTZ,
    rejected_at TIMESTAMPTZ,
    CONSTRAINT uq_tool_invocations_ws_idem UNIQUE (workspace_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS ix_tool_invocations_workspace_id ON tool_invocations (workspace_id);
CREATE INDEX IF NOT EXISTS ix_tool_invocations_ws_session ON tool_invocations (workspace_id, session_id, id);
CREATE INDEX IF NOT EXISTS ix_tool_invocations_ws_message ON tool_invocations (workspace_id, message_id);
