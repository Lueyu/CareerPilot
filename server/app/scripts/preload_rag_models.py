"""Pre-download and verify local ONNX embedding & rerank models (`python -m app.scripts.preload_rag_models`)."""
from __future__ import annotations

import json
import sys

from app.services.rag_providers import get_embedding_provider, get_rerank_provider, resolve_fastembed_cache_dir


def main() -> int:
    cache_dir = resolve_fastembed_cache_dir()
    embedder = get_embedding_provider()
    reranker = get_rerank_provider()
    vec = embedder.embed_query_sync("PostgreSQL HNSW iterative_scan 召回验证")
    probs = reranker.rerank_sync("PostgreSQL HNSW", ["HNSW 图近似最近邻检索", "无关样例"])
    print(
        json.dumps(
            {
                "ok": len(vec) == embedder.dim and len(probs) == 2 and probs[0] > probs[1],
                "cache_dir": cache_dir,
                "embedding_model": embedder.model_id,
                "embedding_dim": len(vec),
                "rerank_model": reranker.model_id,
                "sample_probs": probs,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
