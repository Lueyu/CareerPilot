"""Unit tests for remote HTTP / SiliconFlow RAG providers & zero-local-ONNX guard."""
from __future__ import annotations

import json
import httpx
import pytest

from app.services.rag_providers import (
    FastEmbedOnnxProvider,
    FastEmbedOnnxReranker,
    HttpRerankProvider,
    OpenAICompatibleEmbeddingProvider,
    get_embedding_provider,
    get_rerank_provider,
    reset_default_rag_providers,
)


@pytest.fixture(autouse=True)
def _clean_rag_env(monkeypatch: pytest.MonkeyPatch):
    for key in (
        "RAG_DISABLE_LOCAL_ONNX",
        "RAG_EMBEDDING_PROVIDER",
        "RAG_EMBEDDING_BASE_URL",
        "RAG_EMBEDDING_API_KEY",
        "RAG_EMBEDDING_MODEL",
        "RAG_EMBEDDING_DIM",
        "RAG_EMBEDDING_BATCH_SIZE",
        "RAG_RERANK_PROVIDER",
        "RAG_RERANK_BASE_URL",
        "RAG_RERANK_API_KEY",
        "RAG_RERANK_MODEL",
        "RAG_RERANK_BATCH_SIZE",
        "SILICONFLOW_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    reset_default_rag_providers()
    yield
    reset_default_rag_providers()


def test_disable_local_onnx_guard_blocks_local_models(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAG_DISABLE_LOCAL_ONNX", "1")
    with pytest.raises(RuntimeError, match="RAG_DISABLE_LOCAL_ONNX=1"):
        get_embedding_provider()
    with pytest.raises(RuntimeError, match="RAG_DISABLE_LOCAL_ONNX=1"):
        get_rerank_provider()
    with pytest.raises(RuntimeError, match="RAG_DISABLE_LOCAL_ONNX=1"):
        FastEmbedOnnxProvider().embed_query_sync("test")
    with pytest.raises(RuntimeError, match="RAG_DISABLE_LOCAL_ONNX=1"):
        FastEmbedOnnxReranker().rerank_sync("test", ["doc"])


def test_siliconflow_preset_resolves_remote_embed_and_rerank(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAG_DISABLE_LOCAL_ONNX", "1")
    monkeypatch.setenv("SILICONFLOW_API_KEY", "sk-test-sf")

    emb = get_embedding_provider()
    rr = get_rerank_provider()
    assert isinstance(emb, OpenAICompatibleEmbeddingProvider)
    assert emb.base_url == "https://api.siliconflow.cn/v1"
    assert emb.model_id == "Qwen/Qwen3-Embedding-0.6B"
    assert emb.dim == 512
    assert emb.batch_size == 24

    assert isinstance(rr, HttpRerankProvider)
    assert rr.base_url == "https://api.siliconflow.cn/v1"
    assert rr.model_id == "BAAI/bge-reranker-v2-m3"


@pytest.mark.asyncio
async def test_openai_compatible_embedding_batches_and_formats_qwen3_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_batches: list[dict] = []

    async def fake_post(self: httpx.AsyncClient, url: str, *, headers: dict, json: dict) -> httpx.Response:
        seen_batches.append(json)
        n = len(json["input"])
        data = [{"index": i, "embedding": [1.0] + [0.0] * 511} for i in range(n)]
        return httpx.Response(200, json={"data": data}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    provider = OpenAICompatibleEmbeddingProvider(
        base_url="https://api.siliconflow.cn/v1",
        api_key="sk-test",
        model_id="Qwen/Qwen3-Embedding-0.6B",
        dim=512,
        batch_size=24,
    )
    docs = [f"chunk-{i}" for i in range(55)]
    vecs = await provider.embed_documents(docs)
    assert len(vecs) == 55
    assert [len(b["input"]) for b in seen_batches] == [24, 24, 7]
    assert seen_batches[0]["dimensions"] == 512

    seen_batches.clear()
    qvec = await provider.embed_query("为什么低基数过滤不建议用 HNSW")
    assert len(qvec) == 512
    assert seen_batches[0]["input"][0].startswith("Instruct: ")


def test_openai_compatible_embedding_falls_back_when_dimensions_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict] = []

    def fake_post(self: httpx.Client, url: str, *, headers: dict, json: dict) -> httpx.Response:
        calls.append(json)
        req = httpx.Request("POST", url)
        if "dimensions" in json:
            return httpx.Response(400, json={"error": "dimensions not supported"}, request=req)
        data = [{"index": 0, "embedding": [0.5] * 1024}]
        return httpx.Response(200, json={"data": data}, request=req)

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    provider = OpenAICompatibleEmbeddingProvider(
        base_url="https://api.siliconflow.cn/v1",
        api_key="sk-test",
        model_id="BAAI/bge-m3",
        dim=512,
    )
    vecs = provider.embed_documents_sync(["hello world"])
    assert len(calls) == 2
    assert "dimensions" in calls[0]
    assert "dimensions" not in calls[1]
    assert len(vecs[0]) == 512


@pytest.mark.asyncio
async def test_http_rerank_batches_and_retries_429(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = 0
    batch_sizes: list[int] = []

    async def fake_sleep(_delay: float) -> None:
        return None

    async def fake_post(self: httpx.AsyncClient, url: str, *, headers: dict, json: dict) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        req = httpx.Request("POST", url)
        if attempts == 1:
            return httpx.Response(429, json={"error": "rate limit"}, request=req)
        n = len(json["documents"])
        batch_sizes.append(n)
        results = [{"index": i, "relevance_score": round(0.9 - i * 0.001, 4)} for i in range(n)]
        return httpx.Response(200, json={"results": results}, request=req)

    monkeypatch.setattr("asyncio.sleep", fake_sleep)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    rr = HttpRerankProvider(
        base_url="https://api.siliconflow.cn/v1",
        api_key="sk-test",
        model_id="BAAI/bge-reranker-v2-m3",
        batch_size=64,
    )
    scores = await rr.rerank("HNSW 过滤", [f"doc-{i}" for i in range(70)])
    assert len(scores) == 70
    assert batch_sizes == [64, 6]
    assert scores[0] == pytest.approx(0.9)
