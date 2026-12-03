-- Subproject A: Cloud Multi-Tenant Isolation, 3-Workspace Ownership & Industry Key (Idempotent)

ALTER TABLE workspaces ADD COLUMN IF NOT EXISTS owner_account_id INTEGER;
ALTER TABLE workspaces ADD COLUMN IF NOT EXISTS industry_key VARCHAR(48) NOT NULL DEFAULT 'general';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_workspaces_owner_account_id'
    ) THEN
        ALTER TABLE workspaces
            ADD CONSTRAINT fk_workspaces_owner_account_id
            FOREIGN KEY (owner_account_id) REFERENCES auth_accounts(id) ON DELETE SET NULL;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_workspaces_owner_account_id ON workspaces(owner_account_id);

ALTER TABLE auth_accounts ADD COLUMN IF NOT EXISTS account_tier VARCHAR(24) NOT NULL DEFAULT 'standard';
ALTER TABLE auth_accounts DROP CONSTRAINT IF EXISTS auth_accounts_workspace_id_key;
CREATE INDEX IF NOT EXISTS ix_auth_accounts_workspace_id ON auth_accounts(workspace_id);

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'auth_accounts_workspace_id_fkey'
    ) THEN
        ALTER TABLE auth_accounts DROP CONSTRAINT auth_accounts_workspace_id_fkey;
    END IF;
    ALTER TABLE auth_accounts
        ADD CONSTRAINT auth_accounts_workspace_id_fkey
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT;
END $$;

ALTER TABLE private_model_calls ADD COLUMN IF NOT EXISTS account_id BIGINT;
CREATE INDEX IF NOT EXISTS ix_private_model_account_day ON private_model_calls(account_id, day);

ALTER TABLE assessment_judge_cache ADD COLUMN IF NOT EXISTS workspace_id INTEGER;
CREATE INDEX IF NOT EXISTS ix_assessment_judge_cache_workspace_id ON assessment_judge_cache(workspace_id);

UPDATE workspaces w
SET owner_account_id = a.id
FROM auth_accounts a
WHERE a.workspace_id = w.id
  AND w.owner_account_id IS NULL
  AND NOT w.is_demo;
