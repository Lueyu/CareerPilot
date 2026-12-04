-- M3: Low-intrusion RSI Experiment Control Plane & Watchdog Audit Log
-- Expand-Contract compliant & 100% idempotent.

CREATE TABLE IF NOT EXISTS rsi_experiments (
    id SERIAL PRIMARY KEY,
    slug VARCHAR(96) NOT NULL UNIQUE,
    tier VARCHAR(24) NOT NULL CHECK (tier IN ('tier1_config', 'tier2_release')),
    target_domain VARCHAR(48) NOT NULL CHECK (target_domain IN ('prompt', 'react', 'rag', 'routing', 'workflow', 'scoring')),
    hypothesis TEXT NOT NULL,
    ledger_run_id VARCHAR(64) NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'DRAFT' CHECK (
        status IN ('DRAFT', 'DEV_ONLY', 'CANARY_10', 'CANARY_30', 'FULL_100', 'SOAK', 'COMPLETED', 'ROLLED_BACK')
    ),
    traffic_pct INTEGER NOT NULL DEFAULT 0 CHECK (traffic_pct BETWEEN 0 AND 100),
    override_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    release_sha VARCHAR(40) NULL,
    baseline_release_sha VARCHAR(40) NULL,
    prev_backup_dir VARCHAR(320) NULL,
    guardrails JSONB NOT NULL DEFAULT '{}'::jsonb,
    soak_until TIMESTAMPTZ NULL,
    rollback_reason TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rsi_experiments_status_tier ON rsi_experiments (status, tier);
CREATE INDEX IF NOT EXISTS ix_rsi_experiments_domain_status ON rsi_experiments (target_domain, status);

CREATE TABLE IF NOT EXISTS rsi_experiment_events (
    id SERIAL PRIMARY KEY,
    experiment_id INTEGER NOT NULL REFERENCES rsi_experiments(id) ON DELETE CASCADE,
    actor VARCHAR(64) NOT NULL,
    action VARCHAR(32) NOT NULL,
    from_status VARCHAR(24) NULL,
    to_status VARCHAR(24) NOT NULL,
    detail JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_rsi_experiment_events_exp_created ON rsi_experiment_events (experiment_id, created_at);
