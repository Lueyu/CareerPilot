-- Track metered vs explicit token_only mode on private model call ledger rows.
ALTER TABLE private_model_calls ADD COLUMN IF NOT EXISTS billing_mode varchar(16) NOT NULL DEFAULT 'metered';
