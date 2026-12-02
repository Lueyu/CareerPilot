-- Wave 4 C3: Prefix prompt caching telemetry columns & deterministic grading cache table.
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS cached_tokens INTEGER NOT NULL DEFAULT 0;
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS cache_creation_tokens INTEGER NOT NULL DEFAULT 0;
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS cache_hit_rate DOUBLE PRECISION;
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS cache_savings_cny DOUBLE PRECISION;

CREATE TABLE IF NOT EXISTS assessment_judge_cache (
    id SERIAL PRIMARY KEY,
    cache_key VARCHAR(64) NOT NULL,
    question_version VARCHAR(64) NOT NULL,
    answer_sha256 VARCHAR(64) NOT NULL,
    rubric_version VARCHAR(64) NOT NULL,
    model_fingerprint VARCHAR(64) NOT NULL,
    judge_version VARCHAR(32) NOT NULL,
    prompt_version VARCHAR(32) NOT NULL,
    language VARCHAR(16) NOT NULL DEFAULT 'default',
    result_json JSONB NOT NULL,
    raw_response TEXT,
    hit_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_hit_at TIMESTAMPTZ,
    CONSTRAINT uq_assessment_judge_cache_key UNIQUE (cache_key)
);
