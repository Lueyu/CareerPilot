-- RSI Hardening (M5): Expand-Contract additive migration for Online Judge token-budget fuse.
-- Strictly backward-compatible: adds nullable/defaulted column only; safe under Tier 2 code rollback.

ALTER TABLE rsi_online_evals
    ADD COLUMN IF NOT EXISTS total_tokens INTEGER NOT NULL DEFAULT 0;
