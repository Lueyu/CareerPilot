-- 029: Persistent background tasks for resilient streaming AI Live Exam generation & global Task Center
CREATE TABLE IF NOT EXISTS background_tasks (
    id VARCHAR(40) PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    kind VARCHAR(40) NOT NULL DEFAULT 'ai_live_exam',
    status VARCHAR(24) NOT NULL DEFAULT 'queued',
    title VARCHAR(200) NOT NULL DEFAULT '',
    origin_session_id INTEGER NULL,
    result_exam_id INTEGER NULL REFERENCES exams(id) ON DELETE SET NULL,
    target_count INTEGER NOT NULL DEFAULT 5,
    completed_count INTEGER NOT NULL DEFAULT 0,
    retry_round INTEGER NOT NULL DEFAULT 0,
    max_retry_rounds INTEGER NOT NULL DEFAULT 3,
    timeout_seconds INTEGER NOT NULL DEFAULT 300,
    stage VARCHAR(32) NOT NULL DEFAULT 'preparing',
    progress_pct INTEGER NOT NULL DEFAULT 0,
    model_name VARCHAR(120) NULL,
    config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    stages_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    thinking_log JSONB NOT NULL DEFAULT '[]'::jsonb,
    error_detail JSONB NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS ix_background_tasks_ws_created
    ON background_tasks (workspace_id, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_background_tasks_ws_status
    ON background_tasks (workspace_id, status);

CREATE INDEX IF NOT EXISTS ix_background_tasks_origin_session
    ON background_tasks (workspace_id, origin_session_id)
    WHERE origin_session_id IS NOT NULL;
