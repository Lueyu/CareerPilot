-- Sub-project B: Industrial 3-Tier Autonomous Memory System
-- Idempotent migration: safe to run repeatedly via migrate.py and test harness.

ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS tier VARCHAR(24) NOT NULL DEFAULT 'long_term';

ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS slot_key VARCHAR(64);

ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS importance DOUBLE PRECISION NOT NULL DEFAULT 0.8;

ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;

ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS mention_count INTEGER NOT NULL DEFAULT 1;

ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS last_accessed_at TIMESTAMPTZ;

ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Backfill slot_key from meta->>'slot' where absent
UPDATE memory_items
SET slot_key = NULLIF(LEFT(TRIM(meta->>'slot'), 64), '')
WHERE slot_key IS NULL
  AND meta IS NOT NULL
  AND meta ? 'slot';

-- Ensure Identity / StandingRule default to core tier
UPDATE memory_items
SET tier = 'core'
WHERE mtype IN ('Identity', 'StandingRule')
  AND tier = 'long_term';

-- Ensure WorkingFocus defaults to short_term tier
UPDATE memory_items
SET tier = 'short_term'
WHERE mtype = 'WorkingFocus'
  AND tier = 'long_term';

CREATE INDEX IF NOT EXISTS ix_memory_items_ws_tier_status
    ON memory_items (workspace_id, tier, status);

CREATE INDEX IF NOT EXISTS ix_memory_items_ws_slot_active
    ON memory_items (workspace_id, slot_key)
    WHERE status = 'ACTIVE' AND slot_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_memory_items_ws_expires_active
    ON memory_items (workspace_id, expires_at)
    WHERE expires_at IS NOT NULL AND status = 'ACTIVE';
