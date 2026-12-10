-- A1: Versioned Structured Search Chunks + jieba tsvector GIN + pgvector HNSW (idempotent).
CREATE TABLE IF NOT EXISTS search_chunks (
    id BIGSERIAL PRIMARY KEY,
    workspace_id INTEGER NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    source_kind VARCHAR(32) NOT NULL,
    source_id VARCHAR(128) NOT NULL,
    chunk_index INTEGER NOT NULL DEFAULT 0,
    content_sha256 VARCHAR(64) NOT NULL,
    contextual_header TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    chunk_text TEXT NOT NULL,
    segmented_tokens TEXT NOT NULL DEFAULT '',
    embedding_json JSONB NULL,
    meta JSONB NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE search_chunks
    ADD COLUMN IF NOT EXISTS tsv TSVECTOR
    GENERATED ALWAYS AS (to_tsvector('simple', coalesce(segmented_tokens, ''))) STORED;

CREATE UNIQUE INDEX IF NOT EXISTS uq_search_chunks_scope
    ON search_chunks ((coalesce(workspace_id, -1)), source_kind, source_id, chunk_index);

CREATE INDEX IF NOT EXISTS ix_search_chunks_lookup
    ON search_chunks (workspace_id, source_kind, source_id, content_sha256);

CREATE INDEX IF NOT EXISTS ix_search_chunks_public_questions
    ON search_chunks (source_kind, source_id, content_sha256)
    WHERE workspace_id IS NULL;

CREATE INDEX IF NOT EXISTS ix_search_chunks_tsv
    ON search_chunks USING gin (tsv);

DO $do$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')
       AND EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector') THEN
        BEGIN
            CREATE EXTENSION IF NOT EXISTS vector;
        EXCEPTION WHEN insufficient_privilege OR undefined_file OR feature_not_supported THEN
            NULL;
        END;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
        ALTER TABLE search_chunks
            ADD COLUMN IF NOT EXISTS embedding vector(256);
        IF (SELECT udt_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'search_chunks' AND column_name = 'embedding') = 'vector' THEN
            CREATE INDEX IF NOT EXISTS ix_search_chunks_embedding_hnsw
                ON search_chunks USING hnsw (embedding vector_cosine_ops)
                WITH (m = 16, ef_construction = 64);
        END IF;
    END IF;
END
$do$;
