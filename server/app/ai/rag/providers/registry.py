"""RAG Embedding 与 Rerank 提供方进程级单例注册表及测试上下文覆盖器。"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
import os
import threading

from app.ai.rag.providers.local_onnx import (
    DEFAULT_LOCAL_EMBED_DIM,
    DEFAULT_LOCAL_EMBED_MODEL,
    DEFAULT_LOCAL_RERANK_MODEL,
    EmbeddingProvider,
    FastEmbedOnnxProvider,
    FastEmbedOnnxReranker,
    RerankProvider,
    _assert_local_onnx_allowed,
)
from app.ai.rag.providers.remote_http import (
    HttpRerankProvider,
    OpenAICompatibleEmbeddingProvider,
    _SILICONFLOW_DEFAULT_BASE_URL,
)

_DEFAULT_EMBEDDER: EmbeddingProvider | None = None
_DEFAULT_RERANKER: RerankProvider | None = None
_PROVIDER_LOCK = threading.Lock()

_EMBEDDER_OVERRIDE: ContextVar[EmbeddingProvider | None] = ContextVar("rag_embedder_override", default=None)
_RERANKER_OVERRIDE: ContextVar[RerankProvider | None] = ContextVar("rag_reranker_override", default=None)


def reset_default_rag_providers() -> None:
    """Reset cached singleton RAG providers (used in tests and config reloads)."""
    global _DEFAULT_EMBEDDER, _DEFAULT_RERANKER
    with _PROVIDER_LOCK:
        _DEFAULT_EMBEDDER = None
        _DEFAULT_RERANKER = None


def get_embedding_provider() -> EmbeddingProvider:
    override = _EMBEDDER_OVERRIDE.get()
    if override is not None:
        return override
    global _DEFAULT_EMBEDDER
    if _DEFAULT_EMBEDDER is None:
        with _PROVIDER_LOCK:
            if _DEFAULT_EMBEDDER is None:
                kind = os.environ.get("RAG_EMBEDDING_PROVIDER", "").strip().lower()
                sf_key = os.environ.get("SILICONFLOW_API_KEY", "").strip()
                base_url = os.environ.get("RAG_EMBEDDING_BASE_URL", "").strip()
                if not kind:
                    kind = "siliconflow" if sf_key else "onnx"
                if kind in {"http", "siliconflow"}:
                    resolved_url = base_url or (_SILICONFLOW_DEFAULT_BASE_URL if (kind == "siliconflow" or sf_key) else "")
                    if not resolved_url:
                        raise RuntimeError("RAG_EMBEDDING_BASE_URL is required when RAG_EMBEDDING_PROVIDER=http")
                    default_model = (
                        "Qwen/Qwen3-Embedding-0.6B"
                        if "siliconflow" in resolved_url.lower() or kind == "siliconflow"
                        else "BAAI/bge-m3"
                    )
                    _DEFAULT_EMBEDDER = OpenAICompatibleEmbeddingProvider(
                        base_url=resolved_url,
                        api_key=os.environ.get("RAG_EMBEDDING_API_KEY", "").strip() or sf_key,
                        model_id=os.environ.get("RAG_EMBEDDING_MODEL", default_model).strip() or default_model,
                        dim=int(os.environ.get("RAG_EMBEDDING_DIM", "512")),
                        batch_size=int(os.environ.get("RAG_EMBEDDING_BATCH_SIZE", "24")),
                    )
                else:
                    _assert_local_onnx_allowed()
                    _DEFAULT_EMBEDDER = FastEmbedOnnxProvider(
                        model_name=os.environ.get("RAG_EMBEDDING_MODEL", DEFAULT_LOCAL_EMBED_MODEL),
                        dim=DEFAULT_LOCAL_EMBED_DIM,
                    )
    return _DEFAULT_EMBEDDER


def get_rerank_provider() -> RerankProvider:
    override = _RERANKER_OVERRIDE.get()
    if override is not None:
        return override
    global _DEFAULT_RERANKER
    if _DEFAULT_RERANKER is None:
        with _PROVIDER_LOCK:
            if _DEFAULT_RERANKER is None:
                kind = os.environ.get("RAG_RERANK_PROVIDER", "").strip().lower()
                sf_key = os.environ.get("SILICONFLOW_API_KEY", "").strip()
                base_url = (
                    os.environ.get("RAG_RERANK_BASE_URL", "").strip()
                    or (os.environ.get("RAG_EMBEDDING_BASE_URL", "").strip() if kind in {"http", "siliconflow"} else "")
                )
                if not kind:
                    kind = "siliconflow" if sf_key else "onnx"
                if kind in {"http", "siliconflow"}:
                    resolved_url = base_url or (_SILICONFLOW_DEFAULT_BASE_URL if (kind == "siliconflow" or sf_key) else "")
                    if not resolved_url:
                        raise RuntimeError("RAG_RERANK_BASE_URL is required when RAG_RERANK_PROVIDER=http")
                    _DEFAULT_RERANKER = HttpRerankProvider(
                        base_url=resolved_url,
                        api_key=(
                            os.environ.get("RAG_RERANK_API_KEY", "").strip()
                            or os.environ.get("RAG_EMBEDDING_API_KEY", "").strip()
                            or sf_key
                        ),
                        model_id=os.environ.get("RAG_RERANK_MODEL", "BAAI/bge-reranker-v2-m3").strip()
                        or "BAAI/bge-reranker-v2-m3",
                        batch_size=int(os.environ.get("RAG_RERANK_BATCH_SIZE", "64")),
                    )
                else:
                    _assert_local_onnx_allowed()
                    _DEFAULT_RERANKER = FastEmbedOnnxReranker(
                        model_name=os.environ.get("RAG_RERANK_MODEL", DEFAULT_LOCAL_RERANK_MODEL),
                    )
    return _DEFAULT_RERANKER


@contextmanager
def using_rag_providers(
    *,
    embedder: EmbeddingProvider | None = None,
    reranker: RerankProvider | None = None,
) -> Iterator[None]:
    tok_e = _EMBEDDER_OVERRIDE.set(embedder) if embedder is not None else None
    tok_r = _RERANKER_OVERRIDE.set(reranker) if reranker is not None else None
    try:
        yield
    finally:
        if tok_e is not None:
            _EMBEDDER_OVERRIDE.reset(tok_e)
        if tok_r is not None:
            _RERANKER_OVERRIDE.reset(tok_r)
