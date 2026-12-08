-- R1: Multi-step ReAct Trajectory Record & Replay + Step-K Fork tables.
-- 100% idempotent (safe for repeated runs via migrate.py).

CREATE TABLE IF NOT EXISTS agent_trajectories (
    id SERIAL PRIMARY KEY,
    short_code VARCHAR(32) UNIQUE NOT NULL,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    trace_id INTEGER NULL REFERENCES traces(id) ON DELETE SET NULL,
    session_id INTEGER NULL,
    message_id INTEGER NULL,
    kind VARCHAR(32) NOT NULL DEFAULT 'study_chat_react',
    status VARCHAR(24) NOT NULL DEFAULT 'COMPLETED',
    model VARCHAR(200) NULL,
    provider VARCHAR(64) NULL,
    prompt_bundle_version VARCHAR(80) NULL,
    prompt_sha256 VARCHAR(64) NULL,
    tool_schema_sha256 VARCHAR(64) NULL,
    parent_trajectory_id INTEGER NULL REFERENCES agent_trajectories(id) ON DELETE SET NULL,
    fork_from_step INTEGER NULL,
    replay_mode VARCHAR(24) NULL,
    total_steps INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    stop_reason VARCHAR(48) NULL,
    final_text TEXT NULL,
    decision_diff JSONB NULL,
    is_eval BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_agent_trajectories_ws_created
    ON agent_trajectories (workspace_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_agent_trajectories_parent
    ON agent_trajectories (parent_trajectory_id);
CREATE INDEX IF NOT EXISTS ix_agent_trajectories_trace
    ON agent_trajectories (trace_id);
CREATE INDEX IF NOT EXISTS ix_agent_trajectories_is_eval_created
    ON agent_trajectories (is_eval, created_at);

CREATE TABLE IF NOT EXISTS agent_trajectory_steps (
    id SERIAL PRIMARY KEY,
    trajectory_id INTEGER NOT NULL REFERENCES agent_trajectories(id) ON DELETE CASCADE,
    step_index INTEGER NOT NULL,
    round_no INTEGER NOT NULL DEFAULT 1,
    messages JSONB NOT NULL,
    tools JSONB NULL,
    tool_choice JSONB NULL,
    model VARCHAR(200) NULL,
    prompt_version VARCHAR(80) NULL,
    prompt_sha256 VARCHAR(64) NULL,
    assistant_content TEXT NULL,
    tool_calls JSONB NOT NULL DEFAULT '[]'::jsonb,
    tool_observations JSONB NOT NULL DEFAULT '[]'::jsonb,
    finish_reason VARCHAR(32) NULL,
    usage JSONB NULL,
    replayed_from_step_id INTEGER NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_agent_traj_steps_traj_idx UNIQUE (trajectory_id, step_index)
);

CREATE INDEX IF NOT EXISTS ix_agent_traj_steps_traj_idx
    ON agent_trajectory_steps (trajectory_id, step_index);
