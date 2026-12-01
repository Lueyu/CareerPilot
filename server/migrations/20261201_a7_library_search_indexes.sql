-- A7: Trigram GIN indexes for PostgreSQL-pushed library search (questions, study_notes, study_note_versions).
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX IF NOT EXISTS ix_study_notes_title_trgm
    ON study_notes USING gin (title gin_trgm_ops);

CREATE INDEX IF NOT EXISTS ix_study_note_versions_body_trgm
    ON study_note_versions USING gin (body gin_trgm_ops);

CREATE INDEX IF NOT EXISTS ix_questions_title_trgm
    ON questions USING gin (title gin_trgm_ops);

CREATE INDEX IF NOT EXISTS ix_questions_topic_trgm
    ON questions USING gin (topic gin_trgm_ops);
