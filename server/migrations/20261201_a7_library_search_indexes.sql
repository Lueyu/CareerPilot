-- A7: Trigram GIN indexes for PostgreSQL-pushed library search (optional when pg_trgm is available & permitted).
DO $do$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm')
       AND EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm') THEN
        BEGIN
            CREATE EXTENSION IF NOT EXISTS pg_trgm;
        EXCEPTION WHEN insufficient_privilege OR undefined_file OR feature_not_supported THEN
            NULL;
        END;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
        CREATE INDEX IF NOT EXISTS ix_study_notes_title_trgm
            ON study_notes USING gin (title gin_trgm_ops);
        CREATE INDEX IF NOT EXISTS ix_study_note_versions_body_trgm
            ON study_note_versions USING gin (body gin_trgm_ops);
        CREATE INDEX IF NOT EXISTS ix_questions_title_trgm
            ON questions USING gin (title gin_trgm_ops);
        CREATE INDEX IF NOT EXISTS ix_questions_topic_trgm
            ON questions USING gin (topic gin_trgm_ops);
    END IF;
END
$do$;
