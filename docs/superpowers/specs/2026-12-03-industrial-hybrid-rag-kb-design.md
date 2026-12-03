# Industrial Multi-Format Knowledge Base, Role-Split Developer Lens & Hybrid RAG v2 Design Spec

- **Date**: 2026-12-03
- **Status**: Approved for Implementation (Battle 1: `A1` + `A4` + `A6` + `H4` Multi-Format Extension + Role-Split Auth & Knowledge Base UI)
- **Figma Design Deliverable**: File `Hs6iSCHD6qytkFfjo9aKDJ` — Components `257:205` (`Library / KnowledgeDocRow`), `257:234` (`Chat / SourceCitationCard`), `236:183` (`DevOnly / ChunkDiagnosticCard`); Screens `258:48` (`05.6` Auth Role Split), `260:461` (`03.8` Standard User Clean KB), `260:603` (`03.9` Clean Reader + Developer Diagnostics Drawer).
- **Cross-Session Alignment**: Synchronized with Multi-Industry & Tenant Isolation contract (`auth_accounts.account_tier`, strict `workspace_id == current_workspace.id` default scope with `include_public=False`, zero cross-account data access).

---

## 1. Objectives & Problems Eliminated

This design replaces CareerPilot's v1 heuristic RAG (`hybrid_rag.py`) and plain-text material list with a production-grade, multi-format, role-separated knowledge base and neural hybrid retrieval engine:

1. **Zero Benchmark Leakage or Hand-Crafted Toy Embeddings**: Completely removes the 37 hardcoded `KNOWN_ISSUES` `_CONCEPT_AXES`, `blake2b` feature-hashed 256-d vectors, Latin-only `q_strict_ids * 0.25` hacks, and 9-weight linear `rerank_chunk_pair`.
2. **True Neural Embeddings & Cross-Encoder Reranking**: Introduces asynchronous `EmbeddingProvider` and `RerankProvider` abstractions backed by local ONNX Runtime (`fastembed`: `BAAI/bge-small-zh-v1.5` 512-d embeddings + `BAAI/bge-reranker-base` Cross-Encoder) as the self-contained default, plus pluggable OpenAI/SiliconFlow/DashScope HTTP providers and shadow-column support (`embedding_512` + `embedding_1024`).
3. **True Okapi BM25 + Iterative-Scan Multi-Tenant HNSW**: Replaces `ts_rank_cd` (which lacks IDF and length normalization) with `jieba` + PostgreSQL `tsvector` GIN candidate filtering scored by exact Okapi BM25 ($k_1 = 1.2, b = 0.75$) over incrementally maintained `search_term_df` and `search_workspace_stats` tables; enables `SET LOCAL hnsw.iterative_scan = 'relaxed_order'` on `pgvector 0.8+` to eliminate low-cardinality tenant post-filtering holes.
4. **100% Permissive-License (MIT/Apache-2.0/BSD) Multi-Format Ingestion & Small-to-Big Async Indexing**: Supports `.pdf` (`pdfplumber` heading/column/table layout recovery + `pypdfium2` rasterization into local `RapidOCR` for scanned/diagram pages), `.pptx`, `.docx`, `.xlsx`, `.xls`, `.csv`, `.epub`, `.html`, `.htm`, `.ipynb`, `.json`, `.xml`, `.zip` (`markitdown`), images (`RapidOCR`), and source code (`.py/.ts/.tsx/.js/.go/.java/.rs/.sql` AST/symbol chunking) inside the resource-bounded `document_runner` subprocess (`50 MB / 300 pages / 500,000 chars`), followed by asynchronous lease-fenced Small-to-Big indexing (`knowledge_parent_chunks` ~1,500 chars + `search_chunks` ~320 chars with 15% sentence overlap and automatic Markdown table-header repetition). The query read path performs **zero** synchronous chunking or TOAST full-table `hashtext` scans.
5. **Account Creation Role Classification (`standard` vs `developer`) & Owner-Issued Token Gate**:
   - Classifies accounts at registration into `standard` (job-seeking users: 100% clean, zero-jargon learning UI; backend strips `_debug` payloads) and `developer` (engineering diagnostics: unlocks the dark `Developer Lens` drawer with parser telemetry, parent/child chunk inspector, and live 4-stage RAG sandbox strictly scoped to the developer's own `workspace_id`).
   - Creating or signing into a `developer` account requires a valid, unrevoked, unexpired token (`cp_dev_...`) issued exclusively by the instance Owner (`developer_access_tokens`, stored as `HMAC-SHA256`).

---

## 2. Database Schema & Migrations (`20261203_battle1_kb_rag_v2.sql`)

All DDL is idempotent (`IF NOT EXISTS`) and mirrored in SQLAlchemy ORM models (`server/app/models/auth.py`, `server/app/models/knowledge.py`, `server/app/models/search_chunk.py`, `server/app/models/memory.py`) and `Dockerfile.seed.dockerignore`.

### 2.1 Role-Split Auth & Developer Tokens
- `auth_accounts`:
  - Add `account_tier VARCHAR(24) NOT NULL DEFAULT 'standard'` with CHECK constraint `ck_auth_accounts_tier CHECK (account_tier IN ('standard', 'developer'))`.
- `developer_access_tokens`:
  - `id BIGSERIAL PRIMARY KEY`
  - `token_prefix VARCHAR(24) NOT NULL` (e.g., `cp_dev_live_8X4K`)
  - `token_hmac_sha256 VARCHAR(64) NOT NULL UNIQUE`
  - `issued_by_account_id INTEGER NULL REFERENCES auth_accounts(id) ON DELETE SET NULL`
  - `bound_account_id INTEGER NULL REFERENCES auth_accounts(id) ON DELETE SET NULL`
  - `note VARCHAR(200) NOT NULL DEFAULT ''`
  - `expires_at TIMESTAMPTZ NOT NULL`
  - `revoked_at TIMESTAMPTZ NULL`
  - `last_used_at TIMESTAMPTZ NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `auth_sessions`:
  - Add `developer_token_id BIGINT NULL REFERENCES developer_access_tokens(id) ON DELETE SET NULL` so revoking a developer token immediately invalidates active developer sessions on the next authenticated request (`403 DEV_TOKEN_REVOKED`).

### 2.2 Multi-Format Knowledge Documents & Small-to-Big Chunks
- `knowledge_documents`:
  - `id BIGSERIAL PRIMARY KEY`
  - `workspace_id INTEGER NULL REFERENCES workspaces(id) ON DELETE CASCADE`
  - `source_kind VARCHAR(32) NOT NULL` (`uploaded_file | study_note | library_question | interview_set`)
  - `external_ref_id VARCHAR(128) NULL` (unique per `(coalesce(workspace_id, -1), source_kind, external_ref_id)` when non-null)
  - `title VARCHAR(240) NOT NULL`
  - `file_name VARCHAR(240) NOT NULL DEFAULT ''`
  - `file_suffix VARCHAR(24) NOT NULL DEFAULT '.md'`
  - `file_size_bytes INTEGER NOT NULL DEFAULT 0`
  - `raw_sha256 VARCHAR(64) NOT NULL`
  - `parsed_markdown TEXT NOT NULL DEFAULT ''`
  - `outline_json JSONB NOT NULL DEFAULT '[]'::jsonb` (structured TOC `[{level, title, locator, parent_index}]`)
  - `parser_meta JSONB NOT NULL DEFAULT '{}'::jsonb` (`{engine, ocr_pages, parse_ms, table_count}`)
  - `page_count INTEGER NOT NULL DEFAULT 1`
  - `status VARCHAR(24) NOT NULL DEFAULT 'UPLOADED'` (`UPLOADED | PARSING | INDEXING | READY | FAILED`)
  - `progress_pct INTEGER NOT NULL DEFAULT 0`
  - `error_code VARCHAR(64) NULL`
  - `error_message TEXT NULL`
  - `active_embedding_model VARCHAR(96) NOT NULL DEFAULT ''`
  - `parent_chunk_count INTEGER NOT NULL DEFAULT 0`
  - `child_chunk_count INTEGER NOT NULL DEFAULT 0`
  - `lease_owner VARCHAR(96) NULL`, `lease_until TIMESTAMPTZ NULL`, `fencing_token BIGINT NOT NULL DEFAULT 0`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `knowledge_parent_chunks`:
  - `id BIGSERIAL PRIMARY KEY`
  - `document_id BIGINT NOT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE`
  - `workspace_id INTEGER NULL REFERENCES workspaces(id) ON DELETE CASCADE`
  - `parent_index INTEGER NOT NULL`
  - `section_path TEXT NOT NULL DEFAULT ''`
  - `locator_label VARCHAR(120) NOT NULL DEFAULT ''` (human-clean label: `第 42 页`, `幻灯片 12`, `工作表: 测算`, `第 45–118 行`)
  - `body_markdown TEXT NOT NULL` (target 1,200–1,800 chars; full section, QA pair, or table group)
  - `char_count INTEGER NOT NULL`
  - Unique `(document_id, parent_index)`
- `search_chunks` (extended idempotently):
  - `document_id BIGINT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE`
  - `parent_chunk_id BIGINT NULL REFERENCES knowledge_parent_chunks(id) ON DELETE CASCADE`
  - `locator_label VARCHAR(120) NOT NULL DEFAULT ''`
  - `doc_len INTEGER NOT NULL DEFAULT 0`
  - `token_freq JSONB NOT NULL DEFAULT '{}'::jsonb` (term -> integer tf within chunk)
  - `embedding_model VARCHAR(96) NOT NULL DEFAULT ''`
  - `embedding_512 vector(512) NULL` + HNSW index `ix_search_chunks_hnsw_512 USING hnsw (embedding_512 vector_cosine_ops)` (when `vector` extension is available; JSONB `embedding_json` retained solely for degraded environments lacking superuser `vector` extension)
  - `embedding_1024 vector(1024) NULL` (shadow column for zero-downtime cloud model migration)
- `search_term_df` & `search_workspace_stats`:
  - `search_term_df(scope_key VARCHAR(32), term VARCHAR(128), doc_freq INTEGER NOT NULL, PRIMARY KEY (scope_key, term))` where `scope_key` is `'ws:{id}'` or `'public'`.
  - `search_workspace_stats(scope_key VARCHAR(32) PRIMARY KEY, chunk_count INTEGER NOT NULL DEFAULT 0, total_doc_len BIGINT NOT NULL DEFAULT 0, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())`.
- `memory_items` (`A6` upgrade):
  - Add `embedding_model VARCHAR(96) NOT NULL DEFAULT ''`, `embedding_json JSONB NULL`, and `embedding_512 vector(512) NULL` + HNSW index `ix_memory_items_hnsw_512`.

---

## 3. Component & API Contracts

### 3.1 Auth & Developer Token Service (`server/app/services/developer_tokens.py`, `auth_accounts.py`, `api/v1/auth.py`)
- Token format: `cp_dev_live_<24-char-base32>` (high entropy, prefix-identifiable). Digested via `auth_digest("dev_token", normalized_token)`.
- Owner Management Endpoints (`Depends(require_local_owner)`):
  - `POST /api/v1/auth/developer-tokens` `{note?: str, days?: int = 90, for_username?: str}` -> `{id, token, token_prefix, expires_at, note}` (plaintext returned once).
  - `GET /api/v1/auth/developer-tokens` -> lists metadata (`id, token_prefix, bound_username, note, created_at, expires_at, last_used_at, revoked_at, status`).
  - `POST /api/v1/auth/developer-tokens/{id}/revoke` -> sets `revoked_at = now()`, immediately invalidating bound sessions.
  - CLI entrypoint: `python -m app.scripts.dev_tokens issue|list|revoke` for terminal administration.
- Registration & Login Rules:
  - `POST /api/v1/auth/register` accepts `account_tier: Literal["standard", "developer"] = "standard"` and `developer_token: str | None = None`.
    - When `account_tier == "standard"`: ignores `developer_token`, creates standard account immediately.
    - When `account_tier == "developer"`: validates `developer_token` (must exist, `revoked_at IS NULL`, `expires_at > now()`, and `bound_account_id IS NULL`); atomically sets `bound_account_id = account.id` and binds `AuthSession.developer_token_id`. Rejects invalid/used/expired tokens with `403` (`DEV_TOKEN_INVALID` / `DEV_TOKEN_EXPIRED` / `DEV_TOKEN_ALREADY_BOUND`).
  - `POST /api/v1/auth/login` accepts optional `developer_token: str | None = None`:
    - If `account.account_tier == "developer"` (and not `is_owner` bypass when using local owner PAT): requires `developer_token` matching an active, unrevoked token bound to `account.id` (or binds a fresh unbound token if rotating after revocation). Missing token returns `403` (`code="DEV_TOKEN_REQUIRED"`), revoked returns `403` (`code="DEV_TOKEN_REVOKED"`).
  - `authenticate_cookie_session` checks `AuthSession.developer_token_id` on every request; if the referenced `DeveloperAccessToken` has `revoked_at IS NOT NULL` or `expires_at <= now()`, session authentication fails closed (`403 DEV_TOKEN_REVOKED`).
  - `AuthenticatedPrincipal` carries `account_tier: Literal["standard", "developer"] = "standard"`, with helper `principal.can_view_developer_diagnostics(workspace_id)`: returns `True` iff `(principal.is_owner or principal.account_tier == "developer") and workspace_belongs_to_principal`.

### 3.2 Multi-Format Structured Markdown Parser (`server/app/services/document_markdown.py` & `document_worker.py`)
- Executed inside `document_runner.py` bounded subprocess under `KNOWLEDGE_POLICY` (`input_bytes=50MB`, `pdf_pages=300`, `text_chars=500_000`, `wall_seconds=45`, `memory_bytes=1.5GB`).
- Format routers:
  1. `.pdf`: `pdfplumber` extracts per-page characters (`size`, `top`, `x0`, `text`) and tables (`extract_tables()`). Infers `# / ## / ###` from body-median font-size ratios (`>= 1.45x` -> `#`, `>= 1.25x` -> `##`, `>= 1.12x` -> `###`), orders two-column layouts cleanly when bimodal `x0` clusters are detected, renders tables as GFM Markdown, and when a page yields `< 30` non-whitespace chars, rasterizes that page at 150 DPI via `pypdfium2` into `RapidOCR`. Emits internal marker `<!-- cp:loc=第 {p} 页 -->` per page (stripped in Standard User reader, parsed into `locator_label` during chunking).
  2. `.pptx`, `.docx`, `.xlsx`, `.xls`, `.csv`, `.epub`, `.html`, `.htm`, `.ipynb`, `.json`, `.xml`: converted via `MarkItDown` (`enable_plugins=False`), normalizing `# Slide N` -> `<!-- cp:loc=幻灯片 {N} -->` and sheet headers -> `<!-- cp:loc=工作表 {name} -->`.
  3. `.zip`: reuses zip-bomb guards (entry count, expansion ratio, path traversal), extracts supported files in deterministic path order into structured sections.
  4. `.png`, `.jpg`, `.jpeg`, `.webp`: `RapidOCR` text extraction.
  5. `.py`, `.ts`, `.tsx`, `.js`, `.go`, `.java`, `.rs`, `.sql`: AST/symbol boundary parser emitting fenced code sections with `<!-- cp:loc=第 {start}–{end} 行 -->`.
  6. `.ppt`, `.doc`: probes `shutil.which("soffice")`; converts in an isolated temp dir if present, otherwise returns `ErrorKind.INVALID` with actionable guidance to save as `.pptx` / `.docx`.

### 3.3 Small-to-Big Chunker, Providers & Async Indexer (`server/app/services/rag_providers.py`, `knowledge_indexer.py`, `hybrid_rag.py`)
- **Providers (`rag_providers.py`)**:
  - `EmbeddingProvider` protocol (`model_id: str`, `dim: int`, `async embed_documents(texts) -> list[list[float]]`, `async embed_query(text) -> list[float]`):
    - `FastEmbedOnnxProvider`: singleton lazy-loaded `TextEmbedding("BAAI/bge-small-zh-v1.5", threads=2)` run via `anyio.to_thread.run_sync`, L2-normalized 512-d vectors.
    - `OpenAICompatibleEmbeddingProvider`: async batched HTTP client over `model_outbound` vetted transport (supports `dimensions=512` MRL or 1024-d shadow column).
  - `RerankProvider` protocol (`model_id: str`, `async rerank(query: str, documents: Sequence[str]) -> list[float]`):
    - `FastEmbedOnnxReranker`: singleton lazy-loaded `TextCrossEncoder("BAAI/bge-reranker-base", threads=2)`, converting raw logits $z$ via calibrated Sigmoid $\sigma(z) = \frac{1}{1 + e^{-z}} \in (0, 1)$.
    - `HttpRerankProvider`: `/v1/rerank` compatible client (`bge-reranker-v2-m3`, etc.).
  - Explicit test injection (`use_rag_providers(embedder, reranker)` contextvar/setter) for fast deterministic unit tests of pipeline mechanics — strictly separated from benchmark evaluation.
- **Small-to-Big Chunker & Atomic DF Accounting (`knowledge_indexer.py`)**:
  - Splits normalized Markdown along `#/##/###` headings, QA boundaries, and `<!-- cp:loc=... -->` markers into `ParentSpec`s (1,200–1,800 chars, never splitting inside code fences or small tables).
  - Splits each `ParentSpec` into `ChildSpec`s (280–350 chars, 15% sentence-boundary overlap ~50 chars). When an oversized Markdown table spans multiple `ChildSpec`s, automatically prepends the table's header row + `| --- |` separator row to every continuation child chunk!
  - Incremental DF delta update: within one DB transaction on document re-index or deletion, computes old chunk term occurrences vs new chunk term occurrences and applies exact `INSERT INTO search_term_df ... ON CONFLICT (scope_key, term) DO UPDATE SET doc_freq = GREATEST(0, search_term_df.doc_freq + EXCLUDED.doc_freq)` and updates `search_workspace_stats(chunk_count, total_doc_len)`.
  - Lease-fenced background execution: triggered via `asyncio.create_task` in API process + polled by `project_worker.py` loop so crashed/restarted jobs recover automatically via `lease_until < now()`.
  - Hooks into `study_notes.py` (create/update/delete note) and `question_review.py` / `bank` so notes and questions stay indexed asynchronously without any read-path sync!

### 3.4 Pure Read-Only 4-Stage Retrieval & Pre-RAG Query Rewrite (`hybrid_rag.py`, `query_rewriter.py`)
1. **Scope Isolation**: Queries `workspace_id = :ws_id` by default (`include_public: bool = False`; only includes `workspace_id IS NULL` when explicitly requested).
2. **Pre-RAG Gated Query Rewrite (`query_rewriter.py`)**:
   - Zero-latency pass-through on turn 1 or self-contained technical queries.
   - Triggers ONLY when `len(prior_turns) >= 1` AND query matches anaphora/ellipsis cues (`它/这个/这题/上面/第二个/刚才/its/that/those` or `< 2` content tokens); uses `complete_structured` (`timeout=1.8s`, `max_tokens=96`) when LLM is configured, with deterministic entity carry-over from the immediate prior turn when offline.
3. **Stage 1a (GIN Candidate Filter + Exact Okapi BM25)**:
   - Fetches up to 200 candidate child chunks matching `tsv @@ to_tsquery('simple', :or_tsquery)` within scope, loads `search_workspace_stats` $(N, \text{avgdl})$ and `search_term_df` $\text{df}(t)$ for query terms in 1 SQL round-trip, and computes exact Okapi BM25 ($k_1 = 1.2, b = 0.75$).
4. **Stage 1b (`pgvector` HNSW Iterative Scan)**:
   - Executes `SET LOCAL hnsw.iterative_scan = 'relaxed_order'` and `SET LOCAL hnsw.ef_search = 80` inside a savepoint/local transaction, retrieving Top-100 child chunks ordered by `embedding_512 <=> :qvec`.
5. **Stage 2 (`RRF k=60`) & Stage 3 (True Neural Cross-Encoder Rerank)**:
   - Fuses Top-200 BM25 + Top-100 Dense via $\sum \frac{1}{60 + \text{rank}}$ -> Top-36 unique child chunks -> batched `RerankProvider.rerank(rewritten_query, [c.chunk_text ...])`.
6. **Stage 4 (Dev-Calibrated Refusal Gate + Small-to-Big Parent Assembly)**:
   - Filters child chunks requiring $s_i \ge \tau_{\text{keep}}$ and $\max_j s_j \ge \tau_{\text{answerable}}$ (calibrated purely on `dev_split` of `rag_benchmark_v2` and frozen before running `blind_test_split`).
   - Maps surviving child chunks to `knowledge_parent_chunks`, retaining up to **3 complementary parent chunks per document** ordered by `parent_index` for coherent reading, returning clean user fields (`document_id`, `title`, `file_suffix`, `locator_label`, `section_path`, `excerpt`) and attaching `_debug` (`rewritten_query`, `stage_timings_ms`, `bm25_score`, `dense_sim`, `rrf_rank`, `ce_score`, `parent_index`, `child_indices`) **only** when `can_view_developer_diagnostics` is `True`.

### 3.5 Knowledge Base API & Dual-Audience Frontend (`server/app/api/v1/knowledge.py`, `web/src/interview/library/`)
- **REST Endpoints (`/api/v1/knowledge/*`)**:
  - `POST /api/v1/knowledge/documents` (`multipart/form-data`, multiple files up to 50MB each) -> stores metadata, triggers async parse + index, returns document list.
  - `GET /api/v1/knowledge/documents` (`q`, `kind`, `status`) -> returns workspace documents (`_debug` `parser_meta`, `active_embedding_model`, `parent_chunk_count`, `child_chunk_count` omitted for `standard` users!).
  - `GET /api/v1/knowledge/documents/{id}` -> returns clean reader payload (`title`, `file_suffix`, `page_count`, `status`, `outline`, `sections` with internal `<!-- cp:loc=... -->` stripped).
  - `POST /api/v1/knowledge/documents/{id}/retry` & `DELETE /api/v1/knowledge/documents/{id}`.
  - **Developer-Only Endpoints** (enforced on server via `require_developer_workspace_access`, returning `403` to `standard` accounts):
    - `GET /api/v1/knowledge/documents/{id}/diagnostics` -> returns `parser_meta`, `parent_chunks`, `child_chunks` with overlap/token stats.
    - `POST /api/v1/knowledge/sandbox-query` `{query, history?, document_id?, top_k?}` -> executes live 4-stage retrieval and returns full per-stage candidates, timings, Okapi BM25 term IDF breakdown, and Cross-Encoder probabilities.
- **Frontend UI (Matching Figma `05.6`, `03.8`, `03.9`)**:
  - `AccountForm.tsx` & `AuthGate.tsx`: Role cards (`普通用户（求职备考）` vs `开发者（工程诊断与调优）`) + conditional `developer_token` input on registration & developer login + Owner token management panel in Settings (`AccountSecuritySection.tsx`).
  - `Materials` (`/library/materials` -> `KnowledgeBaseWorkspace.tsx` + `DocumentReaderView.tsx`):
    - **Standard User (`!isDeveloper`)**: Zero-jargon upload dropzone, friendly progress bar, clean document rows, clean formatted reader with chapter outline, and clean chat citation cards (`📄 文件名 · 第 X 页 · 章节` + `查看原文 →`).
    - **Developer (`isDeveloper`)**: Unlocks `🛠️ 开发者工程透视台 (Developer Lens)` toggle & Smoked Obsidian right-hand drawer with parser/index telemetry, Parent/Child chunk inspector, live 4-stage RAG sandbox, and developer citation score strips.

---

## 4. Verification & Real-Corpus Benchmark Gate (`A4` Rebuild)

1. **Multi-Format Real Corpus & Blind Test (`server/acceptance/rag_benchmark_v2.py`)**:
   - Generates and ingests a real multi-format technical & multi-industry corpus (**>= 150 documents, >= 1,500 child chunks**, including generated real `.pdf` files with tables, `.pptx` slide decks with speaker notes, `.xlsx` sheets, `.docx` specs, `.py` modules, and `.md` notes across PostgreSQL, Redis, Kafka, Raft, Kubernetes, Python Asyncio, Transformer/vLLM, Product PRD, and Financial SaaS metrics — **0 CareerPilot self-referential `KNOWN_ISSUES` word lists**).
   - Evaluates **real `fastembed` ONNX (`BAAI/bge-small-zh-v1.5` + `BAAI/bge-reranker-base`)** + **real PostgreSQL 16 `pgvector 0.8.7` HNSW (`iterative_scan`) + exact Okapi BM25**:
     - Calibrates $(\tau_{\text{keep}}, \tau_{\text{answerable}})$ exclusively on the 40-query `dev` split;
     - Evaluates once on the SHA-256 locked 100-query `blind_test` split (exact terms, colloquial/bilingual, negation/condition contrast, multi-page tables, multi-turn anaphora, and Chinese/foreign unanswerables) across 5 ablation stages, writing honest empirical numbers to `docs/benchmarks/rag-a1-industrial-v2-20261203.json`.
2. **Full CI Gate Parity**:
   - Backend isolated pytest suite (`run_isolated_tests.py` covering new auth role/token tests, multi-format parser tests, Okapi BM25/HNSW/Small-to-Big tests, `A6` PG vector memory tests, and existing regression suites),
   - Frontend `npm test`, `npm run typecheck`, `npm run build`,
   - CI gate contract (`python .github/workflows/tests/test_ci_gate.py`).
