-- InterviewBuddy v4.7 Unified Auth, OAuth 2.0 PKCE Identities & Throttles (Idempotent)

CREATE TABLE IF NOT EXISTS auth_accounts (
    id SERIAL PRIMARY KEY,
    username VARCHAR(32) NOT NULL UNIQUE,
    display_name VARCHAR(120) NOT NULL,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    workspace_id INTEGER NOT NULL UNIQUE REFERENCES workspaces(id) ON DELETE CASCADE,
    is_owner BOOLEAN NOT NULL DEFAULT FALSE,
    password_hash VARCHAR(160),
    recovery_hash VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash VARCHAR(64) PRIMARY KEY,
    account_id INTEGER REFERENCES auth_accounts(id) ON DELETE CASCADE,
    credential_id VARCHAR(32),
    workspace_slug VARCHAR(64) NOT NULL,
    workspace_id INTEGER,
    is_owner BOOLEAN NOT NULL DEFAULT FALSE,
    auth_method VARCHAR(16) NOT NULL DEFAULT 'password',
    remember_me BOOLEAN NOT NULL DEFAULT FALSE,
    user_agent VARCHAR(256),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_auth_sessions_account_id ON auth_sessions(account_id);
CREATE INDEX IF NOT EXISTS ix_auth_sessions_expires_at ON auth_sessions(expires_at);

CREATE TABLE IF NOT EXISTS user_identities (
    id SERIAL PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES auth_accounts(id) ON DELETE CASCADE,
    provider VARCHAR(24) NOT NULL,
    provider_subject VARCHAR(192) NOT NULL,
    provider_email VARCHAR(255),
    provider_name VARCHAR(120),
    avatar_url VARCHAR(512),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_user_identities_provider_subject UNIQUE (provider, provider_subject),
    CONSTRAINT uq_user_identities_account_provider UNIQUE (account_id, provider)
);

CREATE INDEX IF NOT EXISTS ix_user_identities_account_id ON user_identities(account_id);

CREATE TABLE IF NOT EXISTS oauth_states (
    state_hash VARCHAR(64) PRIMARY KEY,
    provider VARCHAR(24) NOT NULL,
    code_verifier VARCHAR(128) NOT NULL,
    intent VARCHAR(16) NOT NULL DEFAULT 'login',
    account_id INTEGER REFERENCES auth_accounts(id) ON DELETE CASCADE,
    redirect_to VARCHAR(256) NOT NULL DEFAULT '/',
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_oauth_states_expires_at ON oauth_states(expires_at);

CREATE TABLE IF NOT EXISTS auth_throttles (
    key VARCHAR(64) PRIMARY KEY,
    attempts INTEGER NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_auth_throttles_expires_at ON auth_throttles(expires_at);
