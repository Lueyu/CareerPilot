# Eval Sample Repository: Distributed Payment Gateway

A minimal deterministic Python service used by InterviewBuddy's Evaluation Golden Seed.

## Key Modules & Symbols
- `gateway.py`: `PaymentSagaCoordinator`, `FencingLease`, `GATEWAY_P99_TARGET_MS = 38`, `AIMD_MAX_INFLIGHT = 4096`.
- `limiter.py`: `SlidingWindowLimiter` (exact monotonic timestamp sliding window).
- `rag_retriever.py`: `HybridRetriever` and `rrf_fuse(ranked_lists, k=20)`.
