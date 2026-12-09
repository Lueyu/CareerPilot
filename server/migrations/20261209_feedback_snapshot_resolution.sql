-- Expand-Contract idempotent migration: track RSI resolution state on eval_feedback_snapshots
-- so user suggestions ("提意见") and chat feedback are processed incrementally without re-fixing.

ALTER TABLE eval_feedback_snapshots
    ADD COLUMN IF NOT EXISTS resolved_run_id VARCHAR(64) NULL,
    ADD COLUMN IF NOT EXISTS resolved_branch VARCHAR(128) NULL,
    ADD COLUMN IF NOT EXISTS resolved_note TEXT NULL,
    ADD COLUMN IF NOT EXISTS resolved_at TIMESTAMPTZ NULL;

DO $$
DECLARE
    con_name TEXT;
BEGIN
    FOR con_name IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        WHERE t.relname = 'eval_feedback_snapshots'
          AND c.contype = 'c'
          AND pg_get_constraintdef(c.oid) ILIKE '%status%'
    LOOP
        EXECUTE format('ALTER TABLE eval_feedback_snapshots DROP CONSTRAINT IF EXISTS %I', con_name);
    END LOOP;

    ALTER TABLE eval_feedback_snapshots
        ADD CONSTRAINT ck_eval_fb_snap_status
        CHECK (status IN ('NEW', 'TRIAGED', 'IN_PROGRESS', 'RESOLVED', 'PROMOTED', 'DISMISSED'));
END $$;

CREATE INDEX IF NOT EXISTS ix_eval_fb_snap_source_status
    ON eval_feedback_snapshots (is_eval, source_kind, status, created_at DESC);
