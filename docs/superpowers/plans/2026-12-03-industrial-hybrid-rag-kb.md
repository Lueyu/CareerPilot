# Industrial Multi-Format Knowledge Base & Hybrid RAG v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Battle 1 end-to-end — Owner-issued token-gated `standard | developer` role separation, 100% permissive-license multi-format ingestion (`pdfplumber` + `pypdfium2` + `RapidOCR` + `MarkItDown` + AST), lease-fenced asynchronous Small-to-Big indexing, exact Okapi BM25 + `pgvector` HNSW (`iterative_scan`) + `fastembed` ONNX neural Embedding/Cross-Encoder reranking + `A6` persistent memory embeddings, dual-audience Knowledge Base & Developer Lens UI, and a >=150-document (>=1,500-chunk) Dev/Blind-Test empirical benchmark.

**Architecture:** Read and write paths are decoupled cleanly: uploads and note/bank edits create or mark `knowledge_documents` rows that are parsed inside `document_runner` bounded subprocesses and chunked/embedded asynchronously into `knowledge_parent_chunks` (~1,500 chars) + `search_chunks` (~320 chars, 15% overlap, repeated table headers) with atomic `search_term_df` / `search_workspace_stats` maintenance. Read queries perform gated Pre-RAG anaphora rewrite, GIN + exact Okapi BM25 ($k_1=1.2, b=0.75$) in parallel with `pgvector` HNSW `iterative_scan='relaxed_order'`, RRF ($k=60$) fusion, `BAAI/bge-reranker-base` Sigmoid gating, and Small-to-Big multi-parent assembly, stripping all `_debug` internals unless the caller holds a valid `account_tier='developer'` session on their own workspace.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 Async, PostgreSQL 16 + `pgvector 0.8+`, `fastembed` (ONNX Runtime `BAAI/bge-small-zh-v1.5` & `BAAI/bge-reranker-base`), `pdfplumber` (MIT), `pypdfium2` (Apache-2.0/BSD), `markitdown[pptx,docx,xlsx]` (MIT), `rapidocr-onnxruntime`, React 18 + TypeScript + Vite.

---

### Task 1: Schema Migration, ORM Models & Docker Seed Allowlist

**Files:**
- Create: `server/migrations/20261203_battle1_kb_rag_v2.sql`
- Create: `server/app/models/knowledge.py`
- Modify: `server/app/models/auth.py`
- Modify: `server/app/models/search_chunk.py`
- Modify: `server/app/models/memory.py`
- Modify: `server/app/models/__init__.py`
- Modify: `server/requirements.txt`
- Modify: `server/Dockerfile.seed.dockerignore`
- Test: `server/tests/test_battle1_schema_and_auth_tokens.py`

- [ ] **Step 1: Write failing schema & developer-token model test**
  Verify `auth_accounts.account_tier`, `developer_access_tokens`, `auth_sessions.developer_token_id`, `knowledge_documents`, `knowledge_parent_chunks`, `search_chunks.embedding_512`, `search_term_df`, `search_workspace_stats`, and `memory_items.embedding_512` exist after `Base.metadata.create_all` + `migrate.py`.
- [ ] **Step 2: Run isolated pytest to confirm failure**
  Run: `python run_isolated_tests.py tests/test_battle1_schema_and_auth_tokens.py -q --tb=short`
- [ ] **Step 3: Implement SQL migration, ORM models, requirements, and seed allowlist**
  Add idempotent DDL (gracefully checking `pg_extension WHERE extname = 'vector'` before creating `vector(512)`/`vector(1024)` columns and HNSW indexes, matching `f2314bb`), export models in `app/models/__init__.py`, update `requirements.txt` and `Dockerfile.seed.dockerignore`.
- [ ] **Step 4: Re-run isolated pytest and verify green**
- [ ] **Step 5: Commit Task 1**

---

### Task 2: Owner-Issued Developer Tokens & `standard | developer` Dual-Gate Auth

**Files:**
- Create: `server/app/services/developer_tokens.py`
- Create: `server/app/scripts/dev_tokens.py`
- Modify: `server/app/services/local_credentials.py`
- Modify: `server/app/services/auth_accounts.py`
- Modify: `server/app/api/deps.py`
- Modify: `server/app/api/v1/auth.py`
- Test: `server/tests/test_battle1_schema_and_auth_tokens.py`

- [ ] **Step 1: Write failing tests for developer token issuance, registration gate, login gate, revocation kill-switch, and cross-workspace isolation**
  Cover:
  1. `standard` registration succeeds without token and receives `account_tier == "standard"`.
  2. `developer` registration without token or with forged/expired/already-bound token fails with `403`.
  3. Owner issues `cp_dev_live_...` token -> `developer` registration binds `bound_account_id` -> subsequent login requires valid bound token (`403 DEV_TOKEN_REQUIRED` if omitted).
  4. Owner revokes token -> active `developer` cookie session immediately receives `403 DEV_TOKEN_REVOKED`, and subsequent login fails until Owner issues a replacement token.
  5. Developer account A cannot access diagnostics or documents of Account B or `personal` workspace (`404`/`403`).
- [ ] **Step 2: Run isolated pytest to confirm failure**
- [ ] **Step 3: Implement `developer_tokens.py`, CLI `app/scripts/dev_tokens.py`, `auth_accounts.py`, `deps.py`, and `/api/v1/auth/*` endpoints**
- [ ] **Step 4: Run `test_battle1_schema_and_auth_tokens.py` + existing `tests/test_unified_auth*.py` / `tests/test_h1*.py` to verify 100% backward compatibility**
- [ ] **Step 5: Commit Task 2**

---

### Task 3: 100% Permissive-License Multi-Format Structured Markdown Parser

**Files:**
- Create: `server/app/services/document_markdown.py`
- Modify: `server/app/services/document_policy.py`
- Modify: `server/app/services/document_worker.py`
- Modify: `server/app/services/document_runner.py`
- Test: `server/tests/test_battle1_multiformat_parser.py`

- [ ] **Step 1: Write failing multi-format parser tests**
  Synthesize real in-memory `.pdf` (headings by font size + table + image-only OCR page), `.pptx` (slides + table + speaker notes), `.xlsx` (multi-sheet table), `.docx` (H1/H2 + table), `.epub` / `.html` / `.csv` / `.ipynb`, `.py` / `.ts` source code, and `.zip` archive (plus zip-bomb rejection and `.ppt` clean guidance error), asserting preserved `#/##` headings, GFM `| --- |` tables, and `<!-- cp:loc=... -->` locators inside the isolated worker subprocess.
- [ ] **Step 2: Run isolated pytest to confirm failure**
- [ ] **Step 3: Implement `KNOWLEDGE_POLICY` and `document_markdown.py` routed via `document_worker.py`**
  Keep legacy `PERSONAL_POLICY` / `PUBLIC_POLICY` behavior intact for existing interview-question import callers while adding `parse_knowledge_document_async(filename, raw_bytes)` for Knowledge Base ingestion.
- [ ] **Step 4: Run `test_battle1_multiformat_parser.py` + existing `tests/test_document_isolation.py` (`H4`) to verify zero regressions**
- [ ] **Step 5: Commit Task 3**

---

### Task 4: Neural ONNX / HTTP RAG Providers, Small-to-Big Async Indexer & `A6` Persistent Memory Vectors

**Files:**
- Create: `server/app/services/rag_providers.py`
- Create: `server/app/scripts/preload_rag_models.py`
- Create: `server/app/services/knowledge_indexer.py`
- Modify: `server/app/services/memory_ranking.py`
- Modify: `server/app/services/memory_context.py`
- Modify: `server/app/services/study_notes.py`
- Modify: `server/app/project_worker.py`
- Test: `server/tests/test_battle1_indexer_and_memory_vectors.py`

- [ ] **Step 1: Write failing tests for Small-to-Big chunking (15% sentence overlap + Markdown table header repetition), atomic `search_term_df` / `search_workspace_stats` delta accounting on insert/edit/delete, and `A6` PG-backed memory vector ranking**
- [ ] **Step 2: Run isolated pytest to confirm failure**
- [ ] **Step 3: Implement `rag_providers.py`, `knowledge_indexer.py`, `preload_rag_models.py`, worker polling integration, `study_notes.py` async index trigger, and `memory_ranking.py` persistent 512-d embedding upgrade**
- [ ] **Step 4: Run `test_battle1_indexer_and_memory_vectors.py` + `tests/test_a6_memory_ranking.py` + `tests/test_c5_bidirectional_memory.py`**
- [ ] **Step 5: Commit Task 4**

---

### Task 5: Pure Read-Only 4-Stage Hybrid RAG Engine, Pre-RAG Rewrite & Knowledge Base REST API

**Files:**
- Create: `server/app/services/query_rewriter.py`
- Modify: `server/app/services/hybrid_rag.py`
- Create: `server/app/api/v1/knowledge.py`
- Modify: `server/app/api/v1/__init__.py`
- Modify: `server/app/services/agent_tools.py`
- Modify: `server/app/services/study_chat_context.py`
- Modify: `server/app/services/study_chat.py`
- Modify: `server/app/services/intent_router.py` (decouple temporary `embed_text_256` import cleanly via `rag_providers` semantic helper so removing `_CONCEPT_AXES` breaks zero callers)
- Test: `server/tests/test_battle1_hybrid_rag_v2.py`

- [ ] **Step 1: Write failing tests for exact Okapi BM25 (IDF + length normalization), `pgvector` HNSW `iterative_scan='relaxed_order'` under 0.5% low-cardinality tenant ratio, Cross-Encoder negation & Chinese out-of-scope refusal, Small-to-Big Top-3 complementary parent assembly, Pre-RAG multi-turn rewrite, and role-based `_debug` stripping (`standard` vs `developer`)**
- [ ] **Step 2: Run isolated pytest to confirm failure**
- [ ] **Step 3: Rewrite `hybrid_rag.py` (zero `_CONCEPT_AXES`, zero read-path sync/TOAST `hashtext`), implement `query_rewriter.py` and `/api/v1/knowledge/*` endpoints, and wire `study_chat` & `agent_tools`**
- [ ] **Step 4: Run `test_battle1_hybrid_rag_v2.py` and update/run retrieval & chat test suites**
- [ ] **Step 5: Commit Task 5**

---

### Task 6: Dual-Audience Frontend (`05.6` Auth Role Split, `03.8` Clean User KB, `03.9` Reader + Dark Developer Lens & Citation Cards)

**Files:**
- Modify: `web/src/api/auth.ts`
- Modify: `web/src/interview/auth/AuthGate.tsx`
- Modify: `web/src/interview/auth/AccountForm.tsx`
- Modify: `web/src/interview/settings/AccountSecuritySection.tsx`
- Create: `web/src/api/knowledge.ts`
- Create: `web/src/interview/library/KnowledgeBaseWorkspace.tsx`
- Create: `web/src/interview/library/KnowledgeDocumentReader.tsx`
- Create: `web/src/interview/library/DeveloperRagDrawer.tsx`
- Create: `web/src/interview/library/knowledge.css`
- Modify: `web/src/interview/library/Collections.tsx`
- Modify: `web/src/interview/library/Library.tsx`
- Modify: `web/src/interview/chat/KnowledgeCitationCard.tsx` (and wire into chat message citation rendering)
- Test: `web/tests/battle1-role-split-kb.test.tsx`

- [ ] **Step 1: Write failing frontend component tests**
  Assert:
  1. Registration renders `普通用户（求职备考）` vs `开发者（工程诊断与调优）`, showing `developer_token` input only when `developer` is chosen (and on `DEV_TOKEN_REQUIRED` login challenge).
  2. Standard User (`account_tier === 'standard'`) rendering `/library/materials`, reader, and chat citations contains **zero** technical substrings (`BM25`, `HNSW`, `Cross-Encoder`, `512d`, `pdfplumber`, `Parent #`).
  3. Developer (`account_tier === 'developer'`) unlocks the dark `Developer Lens` drawer, Parent/Child chunk diagnostics, live 4-stage RAG sandbox, and citation telemetry strip.
- [ ] **Step 2: Run `npm test` to confirm failure**
- [ ] **Step 3: Implement Auth role split, Owner token issuer in Settings, clean Knowledge Base & Reader, Dark Developer Lens drawer, and dual-audience `KnowledgeCitationCard`**
- [ ] **Step 4: Run `npm test`, `npm run typecheck`, and `npm run build` to verify zero errors**
- [ ] **Step 5: Commit Task 6**

---

### Task 7: >=150-Doc / >=1,500-Chunk Real Multi-Format Benchmark (`A4` Rebuild), Full Verification & Merge to `dev`

**Files:**
- Create: `server/acceptance/rag_benchmark_v2.py`
- Create: `docs/benchmarks/rag-a1-industrial-v2-20261203.json`
- Modify: `KNOWN_ISSUES.md` & `docs/agent/issue-log.md` (update `A1`, `A4`, `A6` receipts to honest v2 empirical numbers)

- [ ] **Step 1: Pre-warm real ONNX models (`BAAI/bge-small-zh-v1.5` + `BAAI/bge-reranker-base`) and run `rag_benchmark_v2.py` on >=150 multi-format documents (>=1,500 child chunks) in isolated `pgvector:pg16` DB**
  Calibrate $(\tau_{\text{keep}}, \tau_{\text{answerable}})$ strictly on the 40-query `dev` split, freeze thresholds in `hybrid_rag.py`, and run single-pass evaluation on the 100-query `blind_test` split across 5 ablation stages.
- [ ] **Step 2: Run full backend isolated test suite, frontend `test` + `typecheck` + `build`, `scripts/agent/verify.ps1`, and `.github/workflows/tests/test_ci_gate.py`**
- [ ] **Step 3: Push `feat/battle1-industrial-hybrid-rag`, open PR to `dev`, verify status, and merge into `dev` cleanly**
