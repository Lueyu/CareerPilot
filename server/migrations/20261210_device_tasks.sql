-- Wave 3 Track W3-C: Devices, 6-digit Pairing Codes, and 9-kind Device Task Mailbox (2026-12-10)
-- Idempotent PostgreSQL migration.

CREATE TABLE IF NOT EXISTS devices (
    id SERIAL PRIMARY KEY,
    account_id INTEGER NULL REFERENCES auth_accounts(id) ON DELETE SET NULL,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name VARCHAR(120) NOT NULL,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    token_prefix VARCHAR(24) NOT NULL DEFAULT '',
    scopes_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    capabilities_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    repos_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    byok_sync_consented BOOLEAN NOT NULL DEFAULT FALSE,
    last_seen_at TIMESTAMPTZ NULL,
    revoked_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_devices_ws_active
    ON devices (workspace_id, revoked_at);

CREATE INDEX IF NOT EXISTS ix_devices_acct_active
    ON devices (account_id, revoked_at);

CREATE TABLE IF NOT EXISTS device_pairing_codes (
    id SERIAL PRIMARY KEY,
    account_id INTEGER NULL REFERENCES auth_accounts(id) ON DELETE CASCADE,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    code_hash VARCHAR(64) NOT NULL UNIQUE,
    byok_sync_consented BOOLEAN NOT NULL DEFAULT FALSE,
    scopes_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ NULL,
    device_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_device_pairing_codes_ws
    ON device_pairing_codes (workspace_id);

CREATE INDEX IF NOT EXISTS ix_device_pairing_codes_expires_at
    ON device_pairing_codes (expires_at);

CREATE TABLE IF NOT EXISTS device_tasks (
    id VARCHAR(64) PRIMARY KEY,
    account_id INTEGER NULL REFERENCES auth_accounts(id) ON DELETE SET NULL,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    device_id INTEGER NULL REFERENCES devices(id) ON DELETE SET NULL,
    kind VARCHAR(64) NOT NULL,
    params_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'queued',
    lease_token VARCHAR(64) NULL,
    lease_until TIMESTAMPTZ NULL,
    attempt INTEGER NOT NULL DEFAULT 0,
    fencing_token INTEGER NOT NULL DEFAULT 0,
    progress_json JSONB NULL,
    result_json JSONB NULL,
    error_message TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_device_tasks_status CHECK (
        status IN (
            'queued',
            'leased',
            'awaiting_local_approval',
            'awaiting_user_auth',
            'done',
            'failed',
            'rejected',
            'expired'
        )
    )
);

CREATE INDEX IF NOT EXISTS ix_device_tasks_ws_status
    ON device_tasks (workspace_id, status, created_at);

CREATE INDEX IF NOT EXISTS ix_device_tasks_device_status
    ON device_tasks (device_id, status, created_at);

CREATE INDEX IF NOT EXISTS ix_device_tasks_expires_at
    ON device_tasks (expires_at);
