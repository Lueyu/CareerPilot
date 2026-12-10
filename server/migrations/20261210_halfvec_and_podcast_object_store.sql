-- Wave 3 W3-A: Migrate Podcast audio out of PG BYTEA to ObjectStore metadata + upgrade pgvector columns to halfvec (idempotent).

ALTER TABLE podcast_episodes
    ADD COLUMN IF NOT EXISTS audio_object_key VARCHAR(512) NULL,
    ADD COLUMN IF NOT EXISTS audio_expires_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS tts_model VARCHAR(120) NULL,
    ADD COLUMN IF NOT EXISTS tts_voice VARCHAR(120) NULL,
    ADD COLUMN IF NOT EXISTS tts_speed DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS tts_params_json JSONB NULL,
    ADD COLUMN IF NOT EXISTS cost_cny DOUBLE PRECISION NULL,
    ADD COLUMN IF NOT EXISTS generated_at TIMESTAMPTZ NULL;

ALTER TABLE podcast_episodes
    DROP COLUMN IF EXISTS audio;

DO $halfvec$
DECLARE
    col_udt TEXT;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'halfvec') THEN
        SELECT udt_name INTO col_udt
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'search_chunks' AND column_name = 'embedding_512';

        IF col_udt = 'vector' THEN
            DROP INDEX IF EXISTS ix_search_chunks_hnsw_512;
            ALTER TABLE search_chunks
                ALTER COLUMN embedding_512 TYPE halfvec(512)
                USING embedding_512::halfvec(512);
        ELSIF col_udt IS NULL THEN
            ALTER TABLE search_chunks ADD COLUMN IF NOT EXISTS embedding_512 halfvec(512);
        END IF;
        CREATE INDEX IF NOT EXISTS ix_search_chunks_hnsw_512
            ON search_chunks USING hnsw (embedding_512 halfvec_cosine_ops)
            WITH (m = 16, ef_construction = 64);

        SELECT udt_name INTO col_udt
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'search_chunks' AND column_name = 'embedding_1024';

        IF col_udt = 'vector' THEN
            DROP INDEX IF EXISTS ix_search_chunks_hnsw_1024;
            ALTER TABLE search_chunks
                ALTER COLUMN embedding_1024 TYPE halfvec(1024)
                USING embedding_1024::halfvec(1024);
        ELSIF col_udt IS NULL THEN
            ALTER TABLE search_chunks ADD COLUMN IF NOT EXISTS embedding_1024 halfvec(1024);
        END IF;
        CREATE INDEX IF NOT EXISTS ix_search_chunks_hnsw_1024
            ON search_chunks USING hnsw (embedding_1024 halfvec_cosine_ops)
            WITH (m = 16, ef_construction = 64);

        SELECT udt_name INTO col_udt
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'memory_items' AND column_name = 'embedding_512';

        IF col_udt = 'vector' THEN
            DROP INDEX IF EXISTS ix_memory_items_hnsw_512;
            ALTER TABLE memory_items
                ALTER COLUMN embedding_512 TYPE halfvec(512)
                USING embedding_512::halfvec(512);
        ELSIF col_udt IS NULL THEN
            ALTER TABLE memory_items ADD COLUMN IF NOT EXISTS embedding_512 halfvec(512);
        END IF;
        CREATE INDEX IF NOT EXISTS ix_memory_items_hnsw_512
            ON memory_items USING hnsw (embedding_512 halfvec_cosine_ops)
            WITH (m = 16, ef_construction = 64);
    END IF;
END
$halfvec$;
