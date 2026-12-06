-- Expand-Contract migration: widen message_feedback.note to 1000 chars and extend reason_tag for positive & UX tags.
-- Idempotent across both SQL-migrated ECS DBs (auto-named message_feedback_reason_tag_check) and ORM-created DBs.

ALTER TABLE IF EXISTS message_feedback
    ALTER COLUMN note TYPE VARCHAR(1000);

ALTER TABLE IF EXISTS message_feedback
    DROP CONSTRAINT IF EXISTS message_feedback_reason_tag_check;

ALTER TABLE IF EXISTS message_feedback
    DROP CONSTRAINT IF EXISTS ck_message_feedback_reason_tag;

ALTER TABLE IF EXISTS message_feedback
    ADD CONSTRAINT ck_message_feedback_reason_tag
    CHECK (
        reason_tag IS NULL
        OR reason_tag IN (
            'inaccurate',
            'off_topic',
            'too_slow',
            'bad_format',
            'context_lost',
            'ux_friction',
            'clear_explanation',
            'accurate_review',
            'great_visual',
            'practical_script'
        )
    );
