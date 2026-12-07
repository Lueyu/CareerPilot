# Archived v1 Synthetic / Selftest Benchmark Reports

These legacy Wave 3–4 JSON receipts were archived during **Wave 7 (Battle 3)** because they relied on offline `selftest` planners, `synthetic_transport: true` / `MockTransport`, artificial `asyncio.sleep`, regex-aligned synthetic dialogues, or legacy v1 37-dim `_CONCEPT_AXES` hash vectors.

They MUST NOT be cited as live production metrics. Each has been superseded by a non-synthetic, real-LLM + real-PostgreSQL-16 live receipt at the top level of `docs/benchmarks/`:

| Archived v1 File | Reason Archived | Superseded Live v2 Receipt |
|---|---|---|
| `rag-a1-ablation-20261202.json` | 69-doc small corpus + 37-dim self-referential `_CONCEPT_AXES` + `ts_rank_cd` | `../rag-a1-industrial-v2-20261203.json` (160 docs, 2,028 chunks, 0 leakage) |
| `routing-b2-hybrid-20261202.json` | 40 cases, `0` Tier-2 Flash LLM calls, legacy `embed_text_256` prototypes | `../routing-b10-live-20261207.json` (108 cross-industry cases, 72 real `deepseek-v4-flash` calls) |
| `agent-trajectory-k1-20261202.json` | `mode: "selftest"` deterministic planner scoring `1.0000` on itself | `../agent-trajectory-k4-live-20261207.json` (26 cross-industry tasks, real `deepseek-v4-pro` `--mode live` + honest bad-case attribution) |
| `c2-long-context-retention-20261203.json` | 24-turn synthetic script tailored to 5 hardcoded regex extractors (`7/7`) | `../c9-long-context-live-20261207.json` (4 industries × 24 natural turns, 58 real `deepseek-v4-flash` calls) |
| `e4-ttft-prefix-cache-20261203.json` | `synthetic_transport: true`, mock `cached_tokens` (`85.69%`), artificial `asyncio.sleep` (`187.38ms`) | `../c10-prefix-cache-live-20261207.json` (real `qwen4-max` & `deepseek-v4-flash` upstream cache) & `../e6-ttft-live-20261207.json` (real 2,083-chunk PG16 + live streaming TTFT, `0ms` sleep) |
