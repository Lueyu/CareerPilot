-- Wave 3 B4: Explicit conversational session mode (`free` | `interview` | `mock` | `project`)
ALTER TABLE study_sessions
    ADD COLUMN IF NOT EXISTS active_mode VARCHAR(24) NOT NULL DEFAULT 'free';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'ck_study_session_active_mode'
    ) THEN
        ALTER TABLE study_sessions
            ADD CONSTRAINT ck_study_session_active_mode
            CHECK (active_mode IN ('free', 'interview', 'mock', 'project'));
    END IF;
END $$;

UPDATE study_sessions
SET active_mode = 'mock'
WHERE active_mode = 'free'
  AND (context -> 'interview_workflow' ->> 'status') = 'running';
