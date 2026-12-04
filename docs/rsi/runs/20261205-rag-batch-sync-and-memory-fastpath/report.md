# RSI 优化报告 · 20261205-rag-batch-sync-and-memory-fastpath（rag · KEEP）

## 一、改了哪些东西
- **改动层级**：Tier 2（检索索引批量化与记忆检索热路径架构改动，单变量 `rag` 域优化）
- **分支 / PR**：`rsi/20261205-rag-batch-sync-and-memory-fastpath` → `dev`
- **改动文件与 Diff 要点**：
  - `server/app/ai/rag/knowledge_indexer/store.py`：按 `(bind_url, table, col)` 进程内缓存 `_has_pgvector_column`（将 243 题同步期间的 `information_schema` 查询从 486 次压至 2 次）；支持传入预计算向量与批量 BM25 语料统计聚合（`defer_bm25_bucket`）。
  - `server/app/ai/rag/knowledge_indexer/jobs.py` & `__init__.py`：新增 `upsert_mirrored_markdown_sources_batch()`，将所有变更题目/笔记/面经的切片合并为**单次向量化 `embed_documents` 调用**并按 `scope_key` 合并落库 BM25 统计。
  - `server/app/ai/rag/indexer.py`：`sync_workspace_library_chunks()` 改走 `upsert_mirrored_markdown_sources_batch()`，消除 243 次串行 ONNX 推理。
  - `server/app/ai/rag/knowledge_v2.py`：当 `total_chunks == 0` 时直接短路跳过 Dense Query Embedding，消除空语料库无效 CPU 开销。
  - `server/app/main.py`：在生产服务 `lifespan` 启动后 3 秒拉起非阻塞后台任务 `_warm_library_indexes()`（测试库与 pytest 自动跳过），预先将公共题库同步至 `knowledge_documents` / `search_chunks`。
  - `server/app/ai/memory/long_term/ranking.py` & `budget_assembler.py`：对仅 1 条活跃记忆增加单条快路径（1 条记录不存在重排次序变化，跳过只读会话重复嵌入及 ~1s CPU `bge-reranker-base` Cross-Encoder 推理），并将多条记忆排序通过 `asyncio.to_thread` 移出 FastAPI 主事件循环。
  - `server/tests/test_a1_hybrid_rag.py` & `server/tests/test_a6_memory_ranking.py`：新增批量单次向量化嵌入断言与单记忆跳过 Cross-Encoder 回归测试。
- **沉淀的回归用例**：复用并验证 `server/acceptance/rsi_regression/dev/cases.jsonl` 及 SHA-256 锁定盲测集。

## 二、具体优化思路是什么
- **触发问题与定位证据**：
  - 线上 ECS 14 天遥测与数据库直查显示：
    1. `tool.search_bank` **失败率 100%（2/2 全部 `tool_timeout`，均耗时 8,078 ms）**，RAG 空召回率 **75.0%**；ECS 数据库已有 **243 道内置题目**，但 `knowledge_documents = 0`、`search_chunks = 0`。
    2. `rag.memory_context` 在每次 `study_chat` 回合首字前固定消耗 **1,011–1,065 ms**（`tool.get_user_memory` 耗时 **906 ms**），但数据库仅存在 **1 条活跃记忆**。
- **根因拆解**：
  - `sync_workspace_library_chunks` 从未在生产启动阶段执行；每次调用 `search_bank` 时，热路径 `_ensure_unindexed_fixtures_mirrored_if_needed` 发现 `0 != 243` 后在 **8 秒工具超时窗口内** 串行 1 条条触发 243 次独立 ONNX 嵌入 + ~2,900 次 SQL 往返，稳定在 8.0s 被 `asyncio.timeout(8.0)` 强杀并回滚事务，陷入“永远 0 索引 → 永远 8 秒超时”死循环。
  - 记忆检索路径在仅 1 条活跃记忆时仍于只读会话同步执行 `ensure_memory_embeddings` 与 278MB `bge-reranker-base` Cross-Encoder 推理，且直接阻塞 asyncio 主事件循环，硬生生给每轮对话 TTFT 叠加 **+1.0 秒**。
- **方案取舍与历史避坑**：
  - `historical_attempts` 为空（`rag` 域首次优化，无冷却锁定）。
  - 排除“调大 `per_tool_timeout_seconds` 至 30s”（会严重恶化长尾延迟）和“砍掉多记忆 Cross-Encoder 重排”（会伤及多条记忆语义召回精度，已由 `test_a6_memory_ranking.py` 锁定）；采用“批量向量化 + 启动后台预热 + 单条记忆零重排快路径 + `to_thread` 非阻塞”组合，**零损多条检索精度**同时根治超时与首字阻塞。

## 三、为什么觉得有效
1. **因果机理**：
   - 启动预热 + 单次批量 ONNX 向量化使 243 道内置题在 6.9s 内于后台完成落库（0ms 用户阻塞），`search_bank` 热路径直接命中已建好的 BM25 + pgvector HNSW 索引，从 100% 8 秒超时降至亚秒级命中；单条记忆快路径省去无意义的 Cross-Encoder 推理与只读重复嵌入，直接削掉首字前 ~1s 检索耗时。
2. **真模型离线门禁实证（`real_llm_only=true`，243 题 PGvector 隔离库 + `deepseek-v4-flash` + 异构裁判 `qwen4-max`）**：
   - **主指标（`search_bank_success_rate`，8s 超时内成功率）**：Baseline `0.0000` (0/6 全部超时) → Candidate `1.0000` (6/6 全部成功)（**Δ `+1.0000`**）
   - **RAG 有效召回率（`rag_non_empty_rate`）**：Baseline `0.0000` → Candidate `1.0000`（**Δ `+1.0000`**）
   - **检索与记忆热路径延迟**：
     - `search_bank` P50 `8,003 ms (TIMEOUT) → 918 ms`（**-88.5%**），P95 `8,043 ms → 3,718 ms`
     - `memory_context` P50 `85.9 ms → 14.3 ms`（**-83.4%**），P95 `3,962 ms → 198 ms`（**-95.0%**）
     - 组合 P95 延迟 `12,006 ms → 3,916 ms`（`p95_latency_ratio = 0.3262x`，**-67.4%**）
   - **异构裁判事实依据分（`qwen4-max`，`judge_grounded_norm`）**：Baseline `0.3667` → Candidate `0.5667`（**Δ `+0.2000`，+54.5%**）
   - **单回合成本**：Baseline `¥0.00128/turn`（空检索错误）→ Candidate `¥0.00151/turn`（含 4 条真实召回题库上下文，绝对增量仅 `+¥0.00023/turn`）
   - **Blind 盲测集（`manifest_verified=true`）**：`pass_rate` 保持 `0.3333`、`avg_score` 保持 `3.5000`（零退化）
   - **门禁裁决与费用**：`rsi_gate.py --tier full` → **`KEEP`**；本轮实花 `¥0.0394` / 今日累计 `¥0.35 / ¥200.00`；后端定向单测 `19 + 8 passed`。
3. **预期线上收益与风控回滚条件**：
   - 上线后 3 秒内 ECS 后台自动完成 243 题索引入库，重点盯 `/dev/telemetry` 的 `tool.search_bank` 失败率（预期从 100% 降至 0%）、RAG 空召回率（预期从 75% 大幅下降）及 `rag.memory_context` 耗时（预期从 1,065ms 降至 <50ms）。
   - **回滚条件**：Tier 2 发布进入 24h `SOAK` 窗口，ECS 2 分钟 Watchdog 守护；如出现异常自动目录还原回滚。
