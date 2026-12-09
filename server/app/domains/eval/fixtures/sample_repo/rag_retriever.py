"""Deterministic hybrid retriever stub for InterviewBuddy Eval Golden Seed."""
from __future__ import annotations


def rrf_fuse(ranked_lists: list[list[str]], k: int = 20) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion across lexical and dense candidate lists."""
    scores: dict[str, float] = {}
    for candidates in ranked_lists:
        for rank, doc_id in enumerate(candidates, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


class HybridRetriever:
    """Combines BM25 lexical candidates with dense vector candidates via RRF."""

    def __init__(self, rrf_k: int = 20) -> None:
        self.rrf_k = rrf_k

    def fuse(self, bm25_ids: list[str], dense_ids: list[str]) -> list[tuple[str, float]]:
        return rrf_fuse([bm25_ids, dense_ids], k=self.rrf_k)
