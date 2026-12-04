"""OpenAI-compatible / SiliconFlow 远程向量与 Cross-Encoder 重排客户端（含分批与指数退避重试）。"""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
import os
from typing import Any

import httpx

from app.ai.rag.providers.local_onnx import (
    _BGE_ZH_QUERY_INSTRUCTION,
    _CJK_CHAR_RE,
    _l2_normalize,
    sigmoid_prob,
)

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
