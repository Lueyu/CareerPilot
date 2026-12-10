-- Battle 1: Role-Split Developer Tokens, Multi-Format Knowledge Base, Small-to-Big Chunks,
-- Exact Okapi BM25 DF/Stats, 512d/1024d pgvector HNSW, and Persistent Memory Embeddings (idempotent).

-- 1. Role-split auth accounts & developer access tokens
ALTER TABLE auth_accounts
    ADD COLUMN IF NOT EXISTS account_tier VARCHAR(24) NOT NULL DEFAULT 'standard';

DO $ck$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ck_auth_accounts_tier'
    ) THEN
        ALTER TABLE auth_accounts
            ADD CONSTRAINT ck_auth_accounts_tier
            CHECK (account_tier IN ('standard', 'developer'));
    END IF;
END
$ck$;

CREATE TABLE IF NOT EXISTS developer_access_tokens (
    id BIGSERIAL PRIMARY KEY,
    token_prefix VARCHAR(32) NOT NULL,
    token_hmac_sha256 VARCHAR(64) NOT NULL UNIQUE,
    issued_by_account_id INTEGER NULL REFERENCES auth_accounts(id) ON DELETE SET NULL,
    bound_account_id INTEGER NULL REFERENCES auth_accounts(id) ON DELETE SET NULL,
    note VARCHAR(200) NOT NULL DEFAULT '',
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ NULL,
    last_used_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_developer_access_tokens_bound
    ON developer_access_tokens (bound_account_id);

ALTER TABLE auth_sessions
    ADD COLUMN IF NOT EXISTS developer_token_id BIGINT NULL
    REFERENCES developer_access_tokens(id) ON DELETE SET NULL;

-- 2. Multi-format Knowledge Base documents & Small-to-Big parent chunks
CREATE TABLE IF NOT EXISTS knowledge_documents (
    id BIGSERIAL PRIMARY KEY,
    workspace_id INTEGER NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    source_kind VARCHAR(32) NOT NULL DEFAULT 'uploaded_file',
    external_ref_id VARCHAR(128) NULL,
    title VARCHAR(240) NOT NULL,
    file_name VARCHAR(240) NOT NULL DEFAULT '',
    file_suffix VARCHAR(24) NOT NULL DEFAULT '.md',
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    raw_sha256 VARCHAR(64) NOT NULL,
    parsed_markdown TEXT NOT NULL DEFAULT '',
    outline_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    parser_meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    page_count INTEGER NOT NULL DEFAULT 1,
    status VARCHAR(24) NOT NULL DEFAULT 'UPLOADED',
    progress_pct INTEGER NOT NULL DEFAULT 0,
    error_code VARCHAR(64) NULL,
    error_message TEXT NULL,
    active_embedding_model VARCHAR(96) NOT NULL DEFAULT '',
    parent_chunk_count INTEGER NOT NULL DEFAULT 0,
    child_chunk_count INTEGER NOT NULL DEFAULT 0,
    lease_owner VARCHAR(96) NULL,
    lease_until TIMESTAMPTZ NULL,
    fencing_token BIGINT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_knowledge_documents_ext_ref
    ON knowledge_documents ((coalesce(workspace_id, -1)), source_kind, external_ref_id)
    WHERE external_ref_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_knowledge_documents_ws_status
    ON knowledge_documents (workspace_id, status, updated_at DESC);

CREATE TABLE IF NOT EXISTS knowledge_parent_chunks (
    id BIGSERIAL PRIMARY KEY,
    document_id BIGINT NOT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE,
    workspace_id INTEGER NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    parent_index INTEGER NOT NULL,
    section_path TEXT NOT NULL DEFAULT '',
    locator_label VARCHAR(120) NOT NULL DEFAULT '',
    body_markdown TEXT NOT NULL,
    char_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_knowledge_parent_chunks_doc_idx UNIQUE (document_id, parent_index)
);

CREATE INDEX IF NOT EXISTS ix_knowledge_parent_chunks_ws
    ON knowledge_parent_chunks (workspace_id, document_id);

-- 3. Extend search_chunks for Small-to-Big + Exact Okapi BM25 + 512d/1024d Blue-Green Embeddings
ALTER TABLE search_chunks
    ADD COLUMN IF NOT EXISTS document_id BIGINT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE,
    ADD COLUMN IF NOT EXISTS parent_chunk_id BIGINT NULL REFERENCES knowledge_parent_chunks(id) ON DELETE CASCADE,
    ADD COLUMN IF NOT EXISTS locator_label VARCHAR(120) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS doc_len INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS token_freq JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS embedding_model VARCHAR(96) NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS ix_search_chunks_document_id
    ON search_chunks (document_id, chunk_index);

-- 4. Exact Okapi BM25 term document frequency & workspace corpus length stats
CREATE TABLE IF NOT EXISTS search_term_df (
    scope_key VARCHAR(32) NOT NULL,
    term VARCHAR(128) NOT NULL,
    doc_freq INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (scope_key, term)
);

CREATE TABLE IF NOT EXISTS search_workspace_stats (
    scope_key VARCHAR(32) PRIMARY KEY,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    total_doc_len BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 5. A6 persistent memory vector columns
ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS embedding_model VARCHAR(96) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS embedding_json JSONB NULL;

-- 6. Optional pgvector 512d & 1024d shadow columns + HNSW indexes (graceful without superuser)
DO $vec$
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
            ADD COLUMN IF NOT EXISTS embedding_512 vector(512),
            ADD COLUMN IF NOT EXISTS embedding_1024 vector(1024);
        IF (SELECT udt_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'search_chunks' AND column_name = 'embedding_512') = 'vector' THEN
            CREATE INDEX IF NOT EXISTS ix_search_chunks_hnsw_512
                ON search_chunks USING hnsw (embedding_512 vector_cosine_ops)
                WITH (m = 16, ef_construction = 64);
        END IF;

        ALTER TABLE memory_items
            ADD COLUMN IF NOT EXISTS embedding_512 vector(512);
        IF (SELECT udt_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'memory_items' AND column_name = 'embedding_512') = 'vector' THEN
            CREATE INDEX IF NOT EXISTS ix_memory_items_hnsw_512
                ON memory_items USING hnsw (embedding_512 vector_cosine_ops)
                WITH (m = 16, ef_construction = 64);
        END IF;
    END IF;
END
$vec$;
