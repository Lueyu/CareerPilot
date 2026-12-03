"""Pluggable Neural Embedding & Cross-Encoder Rerank Providers for Hybrid RAG v2 & A6 Memory.

Default local CPU stack (100% permissive MIT/Apache-2.0):
- Dense Bi-Encoder: `BAAI/bge-small-zh-v1.5` (512-d L2-normalized ONNX via `fastembed`)
- Cross-Encoder Reranker: `BAAI/bge-reranker-base` (joint query-passage cross-attention ONNX via `fastembed`, Sigmoid-calibrated)

Cloud / private GPU server upgrade path (zero code change, env-configured):
- `OpenAICompatibleEmbeddingProvider` (`/v1/embeddings`, e.g. `BAAI/bge-m3` or `text-embedding-3-small`, 512d MRL or 1024d shadow column)
- `HttpRerankProvider` (`/v1/rerank`, e.g. `BAAI/bge-reranker-v2-m3`)
"""
from __future__ import annotations

import asyncio
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
import math
import os
from pathlib import Path
import re
import threading
from typing import Any, Protocol

import httpx

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

DEFAULT_LOCAL_EMBED_MODEL = "BAAI/bge-small-zh-v1.5"
DEFAULT_LOCAL_EMBED_DIM = 512
DEFAULT_LOCAL_RERANK_MODEL = "BAAI/bge-reranker-base"
_BGE_ZH_QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")


def resolve_fastembed_cache_dir() -> str:
    """Resolve a stable, temp-override-immune directory for ONNX weights."""
    explicit = (
        os.environ.get("CAREERPILOT_FASTEMBED_CACHE")
        or os.environ.get("FASTEMBED_CACHE_PATH")
        or ""
    ).strip()
    if explicit:
        return explicit

    home = Path.home()
    candidates = [
        home / ".cache" / "fastembed",
        home / "AppData" / "Local" / "Temp" / "fastembed_cache",
        Path("/opt/careerpilot/models/fastembed"),
    ]
    for cand in candidates:
        try:
            if cand.is_dir() and any(cand.glob("models--*")):
                return str(cand)
        except OSError:
            continue

    target = home / ".cache" / "fastembed"
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return str(target)


def _l2_normalize(vec: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(float(v) * float(v) for v in vec))
    if norm <= 1e-12:
        return [0.0 for _ in vec]
    inv = 1.0 / norm
    return [round(float(v) * inv, 6) for v in vec]


def sigmoid_prob(logit: float) -> float:
    """Numerically stable Sigmoid mapping Cross-Encoder raw logit z -> (0, 1)."""
    z = float(logit)
    if not math.isfinite(z):
        return 0.0
    if z >= 0.0:
        ez = math.exp(-min(z, 60.0))
        return 1.0 / (1.0 + ez)
    ez = math.exp(max(z, -60.0))
    return ez / (1.0 + ez)


def cosine_similarity(vec_a: Sequence[float] | None, vec_b: Sequence[float] | None) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for a, b in zip(vec_a, vec_b):
        fa = float(a)
        fb = float(b)
        dot += fa * fb
        na += fa * fa
        nb += fb * fb
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return dot / math.sqrt(na * nb)


class EmbeddingProvider(Protocol):
    model_id: str
    dim: int

    def embed_documents_sync(self, texts: Sequence[str]) -> list[list[float]]: ...
    def embed_query_sync(self, text: str) -> list[float]: ...
    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...
    async def embed_query(self, text: str) -> list[float]: ...


class RerankProvider(Protocol):
    model_id: str

    def rerank_sync(self, query: str, documents: Sequence[str]) -> list[float]: ...
    async def rerank(self, query: str, documents: Sequence[str]) -> list[float]: ...


_DEFAULT_ONNX_THREADS = max(2, min(4, (os.cpu_count() or 4) // 2))


def _is_truthy_env(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _assert_local_onnx_allowed() -> None:
    if _is_truthy_env("RAG_DISABLE_LOCAL_ONNX"):
        raise RuntimeError(
            "Local ONNX RAG models are disabled (RAG_DISABLE_LOCAL_ONNX=1); "
            "configure remote HTTP RAG_EMBEDDING_PROVIDER / RAG_RERANK_PROVIDER."
        )


class FastEmbedOnnxProvider:
    """Thread-safe local ONNX Bi-Encoder (`BAAI/bge-small-zh-v1.5`, 512-d)."""

    def __init__(
        self,
        model_name: str = DEFAULT_LOCAL_EMBED_MODEL,
        dim: int = DEFAULT_LOCAL_EMBED_DIM,
        threads: int = _DEFAULT_ONNX_THREADS,
    ):
        self.model_id = model_name
        self.dim = dim
        self._threads = threads
        self._lock = threading.Lock()
        self._model: Any = None

    def _ensure_model(self) -> Any:
        _assert_local_onnx_allowed()
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from fastembed import TextEmbedding

                    cdir = resolve_fastembed_cache_dir()
                    try:
                        self._model = TextEmbedding(
                            model_name=self.model_id,
                            cache_dir=cdir,
                            threads=self._threads,
                            local_files_only=True,
                        )
                    except Exception:
                        self._model = TextEmbedding(
                            model_name=self.model_id,
                            cache_dir=cdir,
                            threads=self._threads,
                        )
        return self._model

    def embed_documents_sync(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        cleaned = [(t or "").strip()[:4000] or " " for t in texts]
        model = self._ensure_model()
        raw_vecs = list(model.embed(cleaned, batch_size=32))
        return [_l2_normalize(v.tolist() if hasattr(v, "tolist") else list(v)) for v in raw_vecs]

    def embed_query_sync(self, text: str) -> list[float]:
        q = (text or "").strip()[:1000]
        if not q:
            return [0.0] * self.dim
        if (
            "bge-" in self.model_id.lower()
            and "zh" in self.model_id.lower()
            and _CJK_CHAR_RE.search(q)
            and not q.startswith(_BGE_ZH_QUERY_INSTRUCTION)
        ):
            q = _BGE_ZH_QUERY_INSTRUCTION + q
        model = self._ensure_model()
        raw = next(iter(model.embed([q], batch_size=1)))
        return _l2_normalize(raw.tolist() if hasattr(raw, "tolist") else list(raw))

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        return await asyncio.to_thread(self.embed_documents_sync, list(texts))

    async def embed_query(self, text: str) -> list[float]:
        return await asyncio.to_thread(self.embed_query_sync, text)


class FastEmbedOnnxReranker:
    """Thread-safe local ONNX Cross-Encoder (`BAAI/bge-reranker-base`, Sigmoid-calibrated)."""

    def __init__(self, model_name: str = DEFAULT_LOCAL_RERANK_MODEL, threads: int = _DEFAULT_ONNX_THREADS):
        self.model_id = model_name
        self._threads = threads
        self._lock = threading.Lock()
        self._model: Any = None

    def _ensure_model(self) -> Any:
        _assert_local_onnx_allowed()
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from fastembed.rerank.cross_encoder import TextCrossEncoder

                    cdir = resolve_fastembed_cache_dir()
                    try:
                        self._model = TextCrossEncoder(
                            model_name=self.model_id,
                            cache_dir=cdir,
                            threads=self._threads,
                            local_files_only=True,
                        )
                    except Exception:
                        self._model = TextCrossEncoder(
                            model_name=self.model_id,
                            cache_dir=cdir,
                            threads=self._threads,
                        )
        return self._model

    def rerank_sync(self, query: str, documents: Sequence[str]) -> list[float]:
        q = (query or "").strip()[:280]
        if not q or not documents:
            return [0.0 for _ in documents]
        # Child chunks target ~310 chars; bounding at 340 chars + batch_size=4 avoids quadratic padding spikes
        indexed_docs = sorted(
            enumerate((d or "").strip()[:390] or " " for d in documents),
            key=lambda pair: len(pair[1]),
        )
        model = self._ensure_model()
        logits = list(model.rerank(q, [d for _, d in indexed_docs], batch_size=4))
        out = [0.0] * len(documents)
        for (orig_idx, _), z in zip(indexed_docs, logits):
            out[orig_idx] = round(sigmoid_prob(float(z)), 6)
        return out

    async def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        if not documents:
            return []
        return await asyncio.to_thread(self.rerank_sync, query, list(documents))


_QWEN3_QUERY_INSTRUCTION = (
    "Instruct: Given a technical search query, retrieve relevant passages that answer the query\nQuery: "
)
_SILICONFLOW_DEFAULT_BASE_URL = "https://api.siliconflow.cn/v1"
_RETRYABLE_HTTP_STATUS = frozenset({408, 429, 500, 502, 503, 504})


class OpenAICompatibleEmbeddingProvider:
    """Async/sync OpenAI-compatible `/v1/embeddings` provider (SiliconFlow, Bailian, OpenAI, vLLM)."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_id: str,
        dim: int = 512,
        batch_size: int = 24,
        timeout: float = 20.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_id = model_id
        self.dim = dim
        self.batch_size = max(1, min(64, int(batch_size)))
        self.timeout = timeout
        self._send_dimensions = dim in (512, 1024)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _format_query_input(self, text: str) -> str:
        q = (text or "").strip()[:1500]
        if not q:
            return ""
        low = self.model_id.lower()
        if "qwen3-embedding" in low and not q.startswith("Instruct:"):
            return _QWEN3_QUERY_INSTRUCTION + q
        if "bge-" in low and "zh" in low and _CJK_CHAR_RE.search(q) and not q.startswith(_BGE_ZH_QUERY_INSTRUCTION):
            return _BGE_ZH_QUERY_INSTRUCTION + q
        return q

    def _build_payload(self, batch: list[str], *, include_dim: bool) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model_id,
            "input": [(t or "").strip()[:6000] or " " for t in batch],
            "encoding_format": "float",
        }
        if include_dim and self.dim in (512, 1024):
            payload["dimensions"] = self.dim
        return payload

    def _parse_batch(self, body: dict[str, Any]) -> list[list[float]]:
        ordered = sorted(body.get("data") or [], key=lambda item: item.get("index", 0))
        return [_l2_normalize(item["embedding"][: self.dim]) for item in ordered]

    def _post_batch_sync(self, client: httpx.Client, batch: list[str]) -> list[list[float]]:
        import time

        url = f"{self.base_url}/embeddings"
        for attempt in range(3):
            include_dim = self._send_dimensions
            payload = self._build_payload(batch, include_dim=include_dim)
            try:
                resp = client.post(url, headers=self._headers(), json=payload)
                if resp.status_code == 400 and include_dim:
                    self._send_dimensions = False
                    resp = client.post(
                        url,
                        headers=self._headers(),
                        json=self._build_payload(batch, include_dim=False),
                    )
                if resp.status_code in _RETRYABLE_HTTP_STATUS and attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return self._parse_batch(resp.json())
            except httpx.TransportError:
                if attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Unreachable embedding retry exhaustion")

    async def _post_batch_async(self, client: httpx.AsyncClient, batch: list[str]) -> list[list[float]]:
        url = f"{self.base_url}/embeddings"
        for attempt in range(3):
            include_dim = self._send_dimensions
            payload = self._build_payload(batch, include_dim=include_dim)
            try:
                resp = await client.post(url, headers=self._headers(), json=payload)
                if resp.status_code == 400 and include_dim:
                    self._send_dimensions = False
                    resp = await client.post(
                        url,
                        headers=self._headers(),
                        json=self._build_payload(batch, include_dim=False),
                    )
                if resp.status_code in _RETRYABLE_HTTP_STATUS and attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return self._parse_batch(resp.json())
            except httpx.TransportError:
                if attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Unreachable embedding retry exhaustion")

    def embed_documents_sync(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        items = list(texts)
        out: list[list[float]] = []
        with httpx.Client(timeout=self.timeout) as client:
            for start in range(0, len(items), self.batch_size):
                out.extend(self._post_batch_sync(client, items[start : start + self.batch_size]))
        return out

    def embed_query_sync(self, text: str) -> list[float]:
        q = self._format_query_input(text)
        if not q:
            return [0.0] * self.dim
        res = self.embed_documents_sync([q])
        return res[0] if res else [0.0] * self.dim

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        items = list(texts)
        out: list[list[float]] = []
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for start in range(0, len(items), self.batch_size):
                out.extend(await self._post_batch_async(client, items[start : start + self.batch_size]))
        return out

    async def embed_query(self, text: str) -> list[float]:
        q = self._format_query_input(text)
        if not q:
            return [0.0] * self.dim
        res = await self.embed_documents([q])
        return res[0] if res else [0.0] * self.dim


class HttpRerankProvider:
    """Cohere / SiliconFlow / vLLM / Jina compatible `/v1/rerank` Cross-Encoder client."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_id: str,
        batch_size: int = 64,
        timeout: float = 18.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_id = model_id
        self.batch_size = max(1, min(128, int(batch_size)))
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @staticmethod
    def _extract_scores(body: dict[str, Any], count: int) -> list[float]:
        scores = [0.0] * count
        items = body.get("results") or body.get("data") or (body.get("output") or {}).get("results") or []
        for item in items:
            idx = int(item.get("index", -1))
            raw = float(item.get("relevance_score", item.get("score", 0.0)))
            if 0 <= idx < count:
                scores[idx] = round(raw if 0.0 <= raw <= 1.0 else sigmoid_prob(raw), 6)
        return scores

    def _rerank_batch_sync(self, client: httpx.Client, q: str, batch: list[str]) -> list[float]:
        import time

        url = f"{self.base_url}/rerank"
        payload = {"model": self.model_id, "query": q, "documents": batch}
        for attempt in range(3):
            try:
                resp = client.post(url, headers=self._headers(), json=payload)
                if resp.status_code in _RETRYABLE_HTTP_STATUS and attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return self._extract_scores(resp.json(), len(batch))
            except httpx.TransportError:
                if attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Unreachable rerank retry exhaustion")

    async def _rerank_batch_async(self, client: httpx.AsyncClient, q: str, batch: list[str]) -> list[float]:
        url = f"{self.base_url}/rerank"
        payload = {"model": self.model_id, "query": q, "documents": batch}
        for attempt in range(3):
            try:
                resp = await client.post(url, headers=self._headers(), json=payload)
                if resp.status_code in _RETRYABLE_HTTP_STATUS and attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return self._extract_scores(resp.json(), len(batch))
            except httpx.TransportError:
                if attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Unreachable rerank retry exhaustion")

    def rerank_sync(self, query: str, documents: Sequence[str]) -> list[float]:
        q = (query or "").strip()[:1000]
        if not q or not documents:
            return [0.0 for _ in documents]
        cleaned = [(d or "").strip()[:3000] or " " for d in documents]
        out: list[float] = []
        with httpx.Client(timeout=self.timeout) as client:
            for start in range(0, len(cleaned), self.batch_size):
                out.extend(self._rerank_batch_sync(client, q, cleaned[start : start + self.batch_size]))
        return out

    async def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        q = (query or "").strip()[:1000]
        if not q or not documents:
            return [0.0 for _ in documents]
        cleaned = [(d or "").strip()[:3000] or " " for d in documents]
        out: list[float] = []
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for start in range(0, len(cleaned), self.batch_size):
                out.extend(await self._rerank_batch_async(client, q, cleaned[start : start + self.batch_size]))
        return out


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
