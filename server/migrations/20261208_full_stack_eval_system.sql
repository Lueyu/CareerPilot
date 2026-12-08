-- Full-Stack Centralized Evaluation System & is_eval Traffic Isolation
-- 100% idempotent (safe for repeated runs via migrate.py).

-- 1. is_eval isolation columns & indexes across existing production/RSI/billing tables
ALTER TABLE workspaces ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_workspaces_is_eval ON workspaces (is_eval);

ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_agent_metrics_is_eval_created ON agent_metrics (is_eval, created_at);

ALTER TABLE traces ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_traces_is_eval_started ON traces (is_eval, started_at);

ALTER TABLE system_diagnostics ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_sys_diag_is_eval_created ON system_diagnostics (is_eval, created_at);

ALTER TABLE message_feedback ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_message_feedback_is_eval_created ON message_feedback (is_eval, created_at);

ALTER TABLE rsi_eval_jobs ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_rsi_eval_jobs_is_eval_created ON rsi_eval_jobs (is_eval, created_at);

ALTER TABLE rsi_online_evals ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_rsi_online_evals_is_eval_created ON rsi_online_evals (is_eval, created_at);

ALTER TABLE private_model_calls ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_private_model_calls_is_eval_day ON private_model_calls (is_eval, day);

ALTER TABLE telemetry_events ADD COLUMN IF NOT EXISTS is_eval BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_telemetry_events_is_eval_created ON telemetry_events (is_eval, created_at);

-- 2. Eval Runs
CREATE TABLE IF NOT EXISTS eval_runs (
    id SERIAL PRIMARY KEY,
    run_id VARCHAR(64) UNIQUE NOT NULL,
    tier VARCHAR(16) NOT NULL CHECK (tier IN ('smoke', 'full', 'recheck')),
    target VARCHAR(16) NOT NULL CHECK (target IN ('local', 'ecs')),
    judge_mode VARCHAR(24) NOT NULL CHECK (judge_mode IN ('antigravity', 'api', 'hybrid')),
    status VARCHAR(24) NOT NULL DEFAULT 'RUNNING' CHECK (status IN ('RUNNING', 'BUDGET_ABORTED', 'COMPLETED', 'FAILED')),
    release_sha VARCHAR(40) NULL,
    target_models JSONB NOT NULL DEFAULT '[]'::jsonb,
    simulator_models JSONB NOT NULL DEFAULT '[]'::jsonb,
    judge_models JSONB NOT NULL DEFAULT '[]'::jsonb,
    budget_cap_cny DOUBLE PRECISION NOT NULL,
    total_cost_cny DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    cost_per_success_cny DOUBLE PRECISION NULL,
    total_cases INTEGER NOT NULL DEFAULT 0,
    passed_cases INTEGER NOT NULL DEFAULT 0,
    redline_fail_count INTEGER NOT NULL DEFAULT 0,
    pass_at_1 DOUBLE PRECISION NULL,
    pass_pow_3 DOUBLE PRECISION NULL,
    flakiness_rate DOUBLE PRECISION NULL,
    ttft_p50_ms INTEGER NULL,
    ttft_p95_ms INTEGER NULL,
    e2e_p95_ms INTEGER NULL,
    l1_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    domain_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    attribution_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    manifest JSONB NOT NULL DEFAULT '{}'::jsonb,
    judge_kappa DOUBLE PRECISION NULL,
    judge_advisory BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS ix_eval_runs_created ON eval_runs (created_at DESC);
CREATE INDEX IF NOT EXISTS ix_eval_runs_target_tier ON eval_runs (target, tier, created_at DESC);

-- 3. Clustered Defect Tickets (EV-xx)
CREATE TABLE IF NOT EXISTS eval_defect_tickets (
    id SERIAL PRIMARY KEY,
    ticket_code VARCHAR(24) UNIQUE NOT NULL,
    run_id VARCHAR(64) NOT NULL REFERENCES eval_runs(run_id) ON DELETE CASCADE,
    taxonomy_category VARCHAR(48) NOT NULL CHECK (taxonomy_category IN (
        'AUTH_TENANT_ISOLATION',
        'GROUNDING_HALLUCINATION',
        'REACT_TOOL_TRAJECTORY',
        'RAG_RETRIEVAL_RERANK',
        'MEMORY_CONTEXT_DRIFT',
        'WORKFLOW_ROUTING_STATE',
        'EXAM_SCORING_CONTRACT',
        'STREAMING_PERSISTENCE_RELIABILITY',
        'UI_VIEWPORT_INTERACTION'
    )),
    domain VARCHAR(48) NOT NULL,
    module_target VARCHAR(64) NOT NULL,
    severity VARCHAR(8) NOT NULL CHECK (severity IN ('P0', 'P1', 'P2')),
    is_redline BOOLEAN NOT NULL DEFAULT FALSE,
    redline_code VARCHAR(48) NULL,
    failure_attribution VARCHAR(32) NOT NULL CHECK (failure_attribution IN (
        'Deterministic Bug', 'Flaky', 'Infra-Env', 'Judge Failure'
    )),
    status VARCHAR(24) NOT NULL DEFAULT 'OPEN' CHECK (status IN (
        'OPEN', 'SELECTED', 'FIXING', 'RECHECKING', 'VERIFIED_FIXED', 'PROMOTED', 'WONT_FIX'
    )),
    title VARCHAR(240) NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    case_count INTEGER NOT NULL DEFAULT 1,
    sample_case_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    related_files JSONB NOT NULL DEFAULT '[]'::jsonb,
    fix_prompt_md TEXT NOT NULL DEFAULT '',
    recheck_run_id VARCHAR(64) NULL,
    recheck_passed BOOLEAN NULL,
    promoted_case_keys JSONB NOT NULL DEFAULT '[]'::jsonb,
    promoted_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_eval_tickets_run ON eval_defect_tickets (run_id, is_redline DESC, severity);
CREATE INDEX IF NOT EXISTS ix_eval_tickets_status ON eval_defect_tickets (status, severity);

-- 4. Individual Scenario/Trial Execution Results
CREATE TABLE IF NOT EXISTS eval_cases (
    id SERIAL PRIMARY KEY,
    run_id VARCHAR(64) NOT NULL REFERENCES eval_runs(run_id) ON DELETE CASCADE,
    ticket_id INTEGER NULL REFERENCES eval_defect_tickets(id) ON DELETE SET NULL,
    scenario_id VARCHAR(64) NOT NULL,
    trial_index INTEGER NOT NULL DEFAULT 1,
    domain VARCHAR(48) NOT NULL,
    is_p0_chain BOOLEAN NOT NULL DEFAULT FALSE,
    target_model VARCHAR(120) NOT NULL DEFAULT 'default',
    simulator_model VARCHAR(120) NULL,
    verdict VARCHAR(24) NOT NULL CHECK (verdict IN ('PASS', 'FAIL', 'REDLINE_FAIL', 'INFRA_ERROR', 'ADVISORY')),
    is_redline BOOLEAN NOT NULL DEFAULT FALSE,
    redline_codes JSONB NOT NULL DEFAULT '[]'::jsonb,
    failure_attribution VARCHAR(32) NULL,
    taxonomy_category VARCHAR(48) NULL,
    outcome_score DOUBLE PRECISION NULL,
    trajectory_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    constraint_checks JSONB NOT NULL DEFAULT '{}'::jsonb,
    ttft_ms INTEGER NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    cost_cny DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    otel_trace_id VARCHAR(32) NULL,
    session_id INTEGER NULL,
    screenshot_paths JSONB NOT NULL DEFAULT '[]'::jsonb,
    judge_packet JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_eval_case_run_scenario_model_trial UNIQUE (run_id, scenario_id, target_model, trial_index)
);
CREATE INDEX IF NOT EXISTS ix_eval_cases_run_verdict ON eval_cases (run_id, verdict);
CREATE INDEX IF NOT EXISTS ix_eval_cases_ticket ON eval_cases (ticket_id);

-- 5. Stage B Multimodal Judge Verdicts & Human Calibration
CREATE TABLE IF NOT EXISTS eval_judge_verdicts (
    id SERIAL PRIMARY KEY,
    eval_case_id INTEGER NOT NULL REFERENCES eval_cases(id) ON DELETE CASCADE,
    run_id VARCHAR(64) NOT NULL,
    judge_mode VARCHAR(24) NOT NULL,
    judge_model VARCHAR(120) NOT NULL,
    verdict VARCHAR(24) NOT NULL CHECK (verdict IN ('PASS', 'FAIL', 'REDLINE_FAIL')),
    evidence_span TEXT NOT NULL,
    failure_tag VARCHAR(64) NULL,
    advisory BOOLEAN NOT NULL DEFAULT FALSE,
    human_verdict VARCHAR(24) NULL CHECK (human_verdict IS NULL OR human_verdict IN ('PASS', 'FAIL', 'REDLINE_FAIL')),
    human_note VARCHAR(500) NULL,
    calibrated_by VARCHAR(64) NULL,
    calibrated_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_eval_judge_verdicts_run ON eval_judge_verdicts (run_id, judge_model);
CREATE INDEX IF NOT EXISTS ix_eval_judge_verdicts_case ON eval_judge_verdicts (eval_case_id);

-- 6. Daily User Feedback Snapshots
CREATE TABLE IF NOT EXISTS eval_feedback_snapshots (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    is_eval BOOLEAN NOT NULL DEFAULT FALSE,
    source_kind VARCHAR(32) NOT NULL CHECK (source_kind IN ('chat_dislike', 'chat_like', 'global_feedback', 'exam_ambiguity')),
    session_id INTEGER NULL,
    message_id INTEGER NULL,
    trace_id VARCHAR(128) NULL,
    route VARCHAR(255) NOT NULL,
    viewport VARCHAR(32) NOT NULL,
    reason_tag VARCHAR(48) NULL,
    note TEXT NULL,
    context_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    linked_ticket_id INTEGER NULL REFERENCES eval_defect_tickets(id) ON DELETE SET NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'NEW' CHECK (status IN ('NEW', 'TRIAGED', 'PROMOTED', 'DISMISSED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_eval_fb_snap_created ON eval_feedback_snapshots (is_eval, status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_eval_fb_snap_ws ON eval_feedback_snapshots (workspace_id, created_at DESC);
