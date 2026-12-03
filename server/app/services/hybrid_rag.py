"""Industrial 4-Stage Small-to-Big Hybrid RAG Engine (A1 v2).

Architecture:
0. Pre-RAG Gated Query Rewriter (`query_rewriter.py`):
   - 0ms passthrough on Turn 1 / explicit standalone queries; structured LLM or deterministic entity
     carry-over on multi-turn anaphora/ellipsis follow-ups.
1. Dual Orthogonal Recall (100% Read-Only, Strict Tenant Isolation `workspace_id = :ws_id`):
   - Stage 1a (Exact Okapi BM25, k1=1.2, b=0.75): PostgreSQL `tsvector` GIN inverted-index candidate
     retrieval -> exact Robertson-Walker IDF & length-normalized TF saturation from `search_term_df`
     and `search_workspace_stats`.
   - Stage 1b (Neural Dense ANN): 512-d `BAAI/bge-small-zh-v1.5` ONNX (or HTTP `/v1/embeddings`) +
     PostgreSQL `pgvector` HNSW with `SET LOCAL hnsw.iterative_scan = 'relaxed_order'` to eliminate
     post-filtering recall holes under selective `workspace_id` predicates.
2. Reciprocal Rank Fusion (`RRF k=60`):
   - Scale-free rank fusion of Top-200 Okapi BM25 + Top-100 Dense HNSW -> Top-36 child candidates.
3. True Neural Cross-Encoder Reranking:
   - Joint query-passage cross-attention via `BAAI/bge-reranker-base` ONNX (or HTTP `/v1/rerank`),
     producing Sigmoid-calibrated relevance probabilities in `(0, 1)` sensitive to negation & word order.
4. Dev-Calibrated Refusal Gate & Small-to-Big Parent Expansion:
   - Rejects out-of-domain unanswerable queries when `max(ce_prob) < MIN_CE_ANSWERABLE_SCORE`.
   - Expands surviving child chunks to up to 3 complementary `knowledge_parent_chunks` per document,
     ordered by ascending `parent_index`, stripping all `_debug` telemetry for Standard Users.
"""
from __future__ import annotations

import ast
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
import contextvars
from dataclasses import dataclass
import hashlib
import json
import math
import re
import time
from typing import Any, Literal

import jieba
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.models import (
    ImportSession,
    KnowledgeDocument,
    KnowledgeParentChunk,
    Question,
    SearchChunk,
    SearchTermDf,
    SearchWorkspaceStats,
    Skill,
    StudyNote,
    StudyNoteVersion,
)
from app.services.document_markdown import strip_internal_locators
from app.services.knowledge_indexer import (
    build_small_to_big_chunks,
    delete_knowledge_document_index,
    extract_query_terms,
    scope_key_for_workspace,
    upsert_mirrored_markdown_source,
)
from app.services.query_rewriter import rewrite_conversational_query
from app.services.rag_providers import (
    cosine_similarity,
    get_embedding_provider,
    get_rerank_provider,
)

RetrievalMode = Literal["lexical", "bm25_only", "chunked_bm25", "dense_only", "hybrid_rrf", "hybrid_rrf_rerank"]
DEFAULT_RETRIEVAL_MODE: RetrievalMode = "hybrid_rrf_rerank"
_RETRIEVAL_MODE_VAR: contextvars.ContextVar[RetrievalMode] = contextvars.ContextVar(
    "careerpilot_retrieval_mode", default=DEFAULT_RETRIEVAL_MODE
)

# Okapi BM25 standard hyperparameters (Robertson & Zaragoza)
BM25_K1 = 1.2
BM25_B = 0.75

# RRF & Candidate Pool Budgets
RRF_K = 20
BM25_CANDIDATE_LIMIT = 200
DENSE_CANDIDATE_LIMIT = 100
RERANK_POOL_LIMIT = 22
MAX_CHILDREN_PER_DOC_IN_POOL = 2
MAX_PARENTS_PER_DOC = 3

# Dev-calibrated Cross-Encoder Sigmoid thresholds (calibrated on dev_split, locked before blind_test)
MIN_CE_ANSWERABLE_SCORE = 0.045
MIN_CE_KEEP_SCORE = 0.0025
RELATIVE_CE_KEEP_RATIO = 0.005

_VEC_COL_CACHE: dict[tuple[str, str], bool] = {}
_SYNC_FINGERPRINT_CACHE: OrderedDict[tuple[str, int, bool], tuple[tuple[Any, ...], int]] = OrderedDict()
_MAX_SYNC_CACHE_ENTRIES = 128

_LIBRARY_WRAPPER_NOISE_RE = re.compile(
    r"(?:帮我|请你|请|麻烦)?(?:看下|看看|查一下|找一下|综合|结合|整理|汇总|列出|说说|讲讲)?\s*"
    r"(?:我的|当前)?(?:知识库|资料库|题库|面经(?:套题)?|素材库|材料库|学习资料|复习资料)(?:和|与|、|及)?(?:面经|学习资料|题库|资料库)*"
    r"(?:里(?:面|都)?|中(?:都)?)?(?:所有|全部)?(?:都有哪些|有哪些|有什么|关于|围绕|和|与|跟)?|"
    r"(?:相关的?|有关的?)?(?:面试题|题目|套题|笔记|内容|资料)|"
    r"\b(?:what|which|list|show\s+me)\b|\b(?:interview\s+)?questions?\s+are\s+in\s+(?:my|the)\s+(?:question\s+bank|library)\b|"
    r"\bfrom\s+(?:my|the)\s+(?:question\s+bank|library)\b",
    re.IGNORECASE,
)


def _clean_library_query_focus(raw_query: str, terms: Sequence[str] = ()) -> str:
    stripped = _LIBRARY_WRAPPER_NOISE_RE.sub(" ", raw_query or "")
    stripped = re.sub(r"[?？,，。；;!！]+", " ", stripped)
    stripped = re.sub(r"\s+", " ", stripped).strip()
    if len(stripped) >= 2:
        return stripped
    if terms:
        return " ".join(terms)
    return (raw_query or "").strip()

_CODE_DEF_BOUNDARY_RE = re.compile(
    r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|class|interface|type|func|fn|struct|impl)\s+\w+",
)


def current_retrieval_mode() -> RetrievalMode:
    return _RETRIEVAL_MODE_VAR.get()


@contextmanager
def using_retrieval_mode(mode: RetrievalMode) -> Iterator[None]:
    tok = _RETRIEVAL_MODE_VAR.set(mode)
    try:
        yield
    finally:
        _RETRIEVAL_MODE_VAR.reset(tok)


def embed_text_256(text_input: str) -> list[float]:
    """Pure char/word n-gram feature-hashing shim retained ONLY for legacy B2 `intent_router.py` prototypes."""
    src = (text_input or "").strip().casefold()
    if not src:
        return [0.0] * 256
    vec = [0.0] * 256
    tokens = [t.strip() for t in jieba.cut_for_search(src) if len(t.strip()) >= 2]
    compact = re.sub(r"\s+", "", src)
    grams = [compact[i : i + 3] for i in range(max(0, len(compact) - 2))][:128]
    for feat, weight in ([*( (t, 1.4) for t in tokens ), *( (g, 0.8) for g in grams )]):
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=4).digest()
        idx = int.from_bytes(digest[:2], "little") % 256
        sign = 1.0 if (digest[2] & 1) == 0 else -1.0
        vec[idx] += sign * weight
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm > 1e-12 else vec


@dataclass(slots=True)
class LegacyChunkView:
    chunk_index: int
    contextual_header: str
    title: str
    chunk_text: str


def chunk_markdown_document(
    doc_title: str,
    markdown_body: str,
    *,
    kind_label: str = "知识库文档",
    skill_or_topic: str = "",
    max_chars: int = 450,
) -> list[LegacyChunkView]:
    """Adapter around Small-to-Big chunker preserving `LegacyChunkView` shape for unit tests."""
    _, children = build_small_to_big_chunks(
        doc_title=doc_title,
        markdown_text=markdown_body,
        child_target_chars=max(180, max_chars - 120),
        child_overlap_chars=45,
    )
    out: list[LegacyChunkView] = []
    for c in children:
        sec_match = re.search(r"章节:\s*([^\|\]]+)", c.contextual_header)
        sec_val = sec_match.group(1).strip() if sec_match else doc_title
        topic_seg = f" | 领域: {skill_or_topic}" if skill_or_topic else ""
        header = f"[来源: {kind_label} | 文档: {doc_title}{topic_seg} | 章节: {sec_val}]"
        txt = f"{header}\n{c.raw_body}"
        out.append(
            LegacyChunkView(
                chunk_index=c.chunk_index,
                contextual_header=header,
                title=c.title,
                chunk_text=txt[: max_chars + 190],
            )
        )
    return out


def _ast_python_spans(content: str, total_lines: int) -> list[tuple[int, int, str]]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []
    raw_units: list[tuple[int, int, str]] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            start = min([node.lineno, *[d.lineno for d in node.decorator_list]])
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            if methods and (end - start) > 60:
                first_m_start = min([methods[0].lineno, *[d.lineno for d in methods[0].decorator_list]])
                if first_m_start > start:
                    raw_units.append((start, first_m_start - 1, f"class {node.name}"))
                for m_node in methods:
                    m_start = min([m_node.lineno, *[d.lineno for d in m_node.decorator_list]])
                    m_end = getattr(m_node, "end_lineno", m_node.lineno) or m_node.lineno
                    raw_units.append((m_start, m_end, f"class {node.name}.{m_node.name}"))
            else:
                raw_units.append((start, end, f"class {node.name}"))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = min([node.lineno, *[d.lineno for d in node.decorator_list]])
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            raw_units.append((start, end, f"def {node.name}"))
    if not raw_units:
        return []
    raw_units.sort(key=lambda item: (item[0], item[1]))
    covered: list[tuple[int, int, str]] = []
    cursor = 1
    for start, end, sym in raw_units:
        if start > cursor:
            covered.append((cursor, start - 1, "module_header"))
        covered.append((max(cursor, start), end, sym))
        cursor = max(cursor, end + 1)
    if cursor <= total_lines:
        covered.append((cursor, total_lines, "module_tail"))
    return covered


def _brace_language_spans(lines: Sequence[str]) -> list[tuple[int, int, str]]:
    starts: list[tuple[int, str]] = []
    for idx, line in enumerate(lines, start=1):
        m = _CODE_DEF_BOUNDARY_RE.match(line)
        if m:
            starts.append((idx, m.group(0).strip()[:60]))
    if not starts:
        return []
    spans: list[tuple[int, int, str]] = []
    if starts[0][0] > 1:
        spans.append((1, starts[0][0] - 1, "module_header"))
    for i, (st, sym) in enumerate(starts):
        end = (starts[i + 1][0] - 1) if i + 1 < len(starts) else len(lines)
        if end >= st:
            spans.append((st, end, sym))
    return spans


def chunk_source_line_ranges(
    path: str,
    content: str,
    *,
    limit: int = 8000,
    on_line_too_large: Callable[[int, str], None] | None = None,
) -> list[dict[str, Any]]:
    """Split source file into AST function/class-aligned line-numbered chunks within `limit` chars."""
    lines = content.splitlines()
    if not lines:
        return []
    formatted_lines: list[str] = []
    line_costs: list[int] = []
    for n, line in enumerate(lines, start=1):
        if len(line) + 20 > limit:
            if on_line_too_large is not None:
                on_line_too_large(n, line)
            raise ValueError(f"Line {n} exceeds source chunk limit {limit}")
        entry = f"{n}: {line}"
        formatted_lines.append(entry)
        line_costs.append(len(entry) + 1)

    spans: list[tuple[int, int, str]] = []
    if (path or "").endswith(".py"):
        spans = _ast_python_spans(content, len(lines))
    elif (path or "").endswith((".ts", ".tsx", ".js", ".jsx", ".go", ".rs")):
        spans = _brace_language_spans(lines)
    if not spans:
        spans = [(1, len(lines), "module")]

    chunks: list[dict[str, Any]] = []
    cur_start: int | None = None
    cur_end = 0
    cur_size = 0
    cur_symbols: list[str] = []

    def _flush() -> None:
        nonlocal cur_start, cur_end, cur_size, cur_symbols
        if cur_start is None or cur_end < cur_start:
            return
        chunks.append(
            {
                "start_line": cur_start,
                "end_line": cur_end,
                "content": "\n".join(formatted_lines[cur_start - 1 : cur_end]),
                "symbols": list(dict.fromkeys(cur_symbols)),
            }
        )
        cur_start = None
        cur_end = 0
        cur_size = 0
        cur_symbols = []

    for sp_start, sp_end, sym in spans:
        unit_cost = sum(line_costs[sp_start - 1 : sp_end])
        if unit_cost <= limit:
            if cur_start is not None and cur_size + unit_cost > limit:
                _flush()
            if cur_start is None:
                cur_start = sp_start
            cur_end = sp_end
            cur_size += unit_cost
            cur_symbols.append(sym)
        else:
            _flush()
            sub_start = sp_start
            sub_size = 0
            for ln in range(sp_start, sp_end + 1):
                c = line_costs[ln - 1]
                if ln > sub_start and sub_size + c > limit:
                    chunks.append(
                        {
                            "start_line": sub_start,
                            "end_line": ln - 1,
                            "content": "\n".join(formatted_lines[sub_start - 1 : ln - 1]),
                            "symbols": [sym],
                        }
                    )
                    sub_start = ln
                    sub_size = 0
                sub_size += c
            if sub_start <= sp_end:
                chunks.append(
                    {
                        "start_line": sub_start,
                        "end_line": sp_end,
                        "content": "\n".join(formatted_lines[sub_start - 1 : sp_end]),
                        "symbols": [sym],
                    }
                )
    _flush()
    return chunks


def compute_okapi_bm25_idf(total_chunks: int, doc_freq: int) -> float:
    """Robertson-Walker non-negative Okapi BM25 IDF."""
    n = max(1, int(total_chunks))
    df = max(0, min(n, int(doc_freq)))
    return math.log(1.0 + (n - df + 0.5) / (df + 0.5))


def score_chunk_okapi_bm25(
    *,
    query_terms: Sequence[str],
    term_idf: Mapping[str, float],
    token_freq: Mapping[str, int],
    doc_len: int,
    avgdl: float,
    k1: float = BM25_K1,
    b: float = BM25_B,
) -> float:
    if not query_terms or not token_freq:
        return 0.0
    safe_avgdl = max(1.0, float(avgdl))
    dl = max(1, int(doc_len))
    norm_denom_part = k1 * (1.0 - b + b * (dl / safe_avgdl))
    score = 0.0
    for term in query_terms:
        tf = int(token_freq.get(term, 0))
        if tf <= 0:
            continue
        idf = float(term_idf.get(term, 0.0))
        score += idf * ((tf * (k1 + 1.0)) / (tf + norm_denom_part))
    return round(score, 6)


async def _load_bm25_stats_and_idf(
    session: AsyncSession,
    *,
    workspace_id: int,
    include_public: bool,
    query_terms: Sequence[str],
) -> tuple[int, float, dict[str, float]]:
    scopes = [scope_key_for_workspace(workspace_id)]
    if include_public:
        scopes.append("public")

    stats_rows = (
        await session.scalars(select(SearchWorkspaceStats).where(SearchWorkspaceStats.scope_key.in_(scopes)))
    ).all()
    total_chunks = sum(int(r.chunk_count or 0) for r in stats_rows)
    total_len = sum(int(r.total_doc_len or 0) for r in stats_rows)
    avgdl = (total_len / total_chunks) if total_chunks > 0 else 120.0

    df_totals: dict[str, int] = {t: 0 for t in query_terms}
    if query_terms:
        df_rows = (
            await session.scalars(
                select(SearchTermDf).where(
                    SearchTermDf.scope_key.in_(scopes),
                    SearchTermDf.term.in_(list(query_terms)),
                )
            )
        ).all()
        for r in df_rows:
            df_totals[r.term] = df_totals.get(r.term, 0) + int(r.doc_freq or 0)

    term_idf = {
        t: round(compute_okapi_bm25_idf(max(total_chunks, 1), df_totals.get(t, 0)), 6)
        for t in query_terms
    }
    return total_chunks, avgdl, term_idf


def _build_safe_or_tsquery(terms: Sequence[str]) -> str:
    cleaned = []
    for t in terms:
        tok = re.sub(r"[^0-9a-z\u4e00-\u9fff_./+=-]+", "", t.casefold())
        if tok:
            cleaned.append(f"'{tok}'")
    return " | ".join(cleaned)


async def _stage1a_okapi_bm25(
    session: AsyncSession,
    *,
    workspace_id: int,
    include_public: bool,
    query_terms: Sequence[str],
    term_idf: Mapping[str, float],
    avgdl: float,
    total_chunks: int = 0,
    document_id: int | None = None,
    source_kinds: Sequence[str] | None = None,
    limit: int = BM25_CANDIDATE_LIMIT,
) -> list[dict[str, Any]]:
    if not query_terms:
        return []
    ordered_terms = sorted(query_terms, key=lambda t: float(term_idf.get(t, 0.0)), reverse=True)
    tsq_all = _build_safe_or_tsquery(ordered_terms)
    if not tsq_all:
        return []

    ws_pred = (
        or_(SearchChunk.workspace_id == workspace_id, SearchChunk.workspace_id.is_(None))
        if include_public
        else (SearchChunk.workspace_id == workspace_id)
    )

    def _base_stmt(tsq_expr: str):
        s = (
            select(SearchChunk)
            .options(defer(SearchChunk.embedding_json), defer(SearchChunk.segmented_tokens))
            .where(ws_pred, text("tsv @@ to_tsquery('simple', :tsq)"))
        )
        if document_id is not None:
            s = s.where(SearchChunk.document_id == document_id)
        if source_kinds:
            s = s.where(SearchChunk.source_kind.in_(list(source_kinds)))
        return s.params(tsq=tsq_expr)

    rows_by_id: dict[int, SearchChunk] = {}
    if 0 < total_chunks <= limit * 3:
        all_rows = (await session.scalars(_base_stmt(tsq_all).limit(limit * 3))).all()
        for r in all_rows:
            rows_by_id[int(r.id)] = r
    else:
        zero_df_idf = round(compute_okapi_bm25_idf(max(total_chunks or 100000, 1), 0), 6)
        in_corpus_rare = [
            t for t in ordered_terms if 1.35 <= float(term_idf.get(t, 0.0)) < (zero_df_idf - 1e-4)
        ][:4]
        rare_terms = in_corpus_rare or ordered_terms[:3]
        tsq_rare = _build_safe_or_tsquery(rare_terms)
        if tsq_rare:
            rare_rows = (await session.scalars(_base_stmt(tsq_rare).limit(limit))).all()
            for r in rare_rows:
                rows_by_id[int(r.id)] = r
        if len(rows_by_id) < limit * 2 and tsq_all != tsq_rare:
            broad_stmt = (
                _base_stmt(tsq_all)
                .order_by(text("ts_rank(tsv, to_tsquery('simple', :tsq)) DESC"))
                .limit(limit * 2)
                .params(tsq=tsq_all)
            )
            broad_rows = (await session.scalars(broad_stmt, {"tsq": tsq_all})).all()
            for r in broad_rows:
                rows_by_id.setdefault(int(r.id), r)

    scored: list[dict[str, Any]] = []
    for r in rows_by_id.values():
        bm25 = score_chunk_okapi_bm25(
            query_terms=query_terms,
            term_idf=term_idf,
            token_freq=r.token_freq or {},
            doc_len=r.doc_len or 1,
            avgdl=avgdl,
        )
        if bm25 > 0.0:
            scored.append({"row": r, "bm25_score": bm25})

    scored.sort(key=lambda item: (item["bm25_score"], -int(item["row"].chunk_index)), reverse=True)
    return scored[:limit]


async def _has_search_vec_col(session: AsyncSession, col_name: str) -> bool:
    bind = session.get_bind()
    cache_key = (str(getattr(bind, "url", id(bind))), col_name)
    if cache_key in _VEC_COL_CACHE:
        return _VEC_COL_CACHE[cache_key]
    row = (
        await session.execute(
            text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'search_chunks' AND column_name = :col"
            ),
            {"col": col_name},
        )
    ).scalar_one_or_none()
    present = row is not None
    _VEC_COL_CACHE[cache_key] = present
    return present


async def _stage1b_pgvector_hnsw(
    session: AsyncSession,
    *,
    workspace_id: int,
    include_public: bool,
    query_vec: Sequence[float],
    document_id: int | None = None,
    source_kinds: Sequence[str] | None = None,
    limit: int = DENSE_CANDIDATE_LIMIT,
) -> list[dict[str, Any]]:
    dim = len(query_vec)
    col_name = "embedding_512" if dim == 512 else ("embedding_1024" if dim == 1024 else "")
    if col_name and await _has_search_vec_col(session, col_name):
        vec_lit = "[" + ",".join(f"{float(v):.6f}" for v in query_vec) + "]"
        where_parts = [
            "(workspace_id = :ws_id OR workspace_id IS NULL)" if include_public else "workspace_id = :ws_id",
            f"{col_name} IS NOT NULL",
        ]
        params: dict[str, Any] = {"ws_id": workspace_id, "qvec": vec_lit, "lim": limit}
        if document_id is not None:
            where_parts.append("document_id = :doc_id")
            params["doc_id"] = document_id
        if source_kinds:
            where_parts.append("source_kind = ANY(:skinds)")
            params["skinds"] = list(source_kinds)

        sql = (
            f"SELECT id, 1.0 - ({col_name} <=> CAST(:qvec AS vector)) AS sim "
            f"FROM search_chunks WHERE {' AND '.join(where_parts)} "
            f"ORDER BY {col_name} <=> CAST(:qvec AS vector) LIMIT :lim"
        )
        try:
            async with session.begin_nested():
                try:
                    async with session.begin_nested():
                        await session.execute(text("SET LOCAL hnsw.iterative_scan = 'relaxed_order'"))
                except Exception:
                    pass
                await session.execute(text("SET LOCAL hnsw.ef_search = 80"))
                id_sim_rows = (await session.execute(text(sql), params)).all()
            if not id_sim_rows:
                return []
            sim_by_id = {int(r[0]): float(r[1]) for r in id_sim_rows}
            chunk_rows = (
                await session.scalars(
                    select(SearchChunk)
                    .options(defer(SearchChunk.embedding_json), defer(SearchChunk.segmented_tokens))
                    .where(SearchChunk.id.in_(list(sim_by_id.keys())))
                )
            ).all()
            row_by_id = {int(c.id): c for c in chunk_rows}
            ordered = [
                {"row": row_by_id[cid], "dense_sim": round(sim_by_id[cid], 6)}
                for cid, _ in id_sim_rows
                if cid in row_by_id
            ]
            return ordered
        except Exception:
            pass

    # Graceful JSONB cosine fallback when `vector` extension is unavailable
    ws_pred = (
        or_(SearchChunk.workspace_id == workspace_id, SearchChunk.workspace_id.is_(None))
        if include_public
        else (SearchChunk.workspace_id == workspace_id)
    )
    stmt = select(SearchChunk).where(ws_pred)
    if document_id is not None:
        stmt = stmt.where(SearchChunk.document_id == document_id)
    if source_kinds:
        stmt = stmt.where(SearchChunk.source_kind.in_(list(source_kinds)))
    rows = (await session.scalars(stmt.limit(800))).all()
    scored = [
        {"row": r, "dense_sim": round(cosine_similarity(query_vec, r.embedding_json), 6)}
        for r in rows
        if isinstance(r.embedding_json, list) and len(r.embedding_json) == dim
    ]
    scored.sort(key=lambda item: item["dense_sim"], reverse=True)
    return scored[:limit]


async def retrieve_knowledge_v2(
    session: AsyncSession,
    *,
    workspace_id: int,
    query: str,
    prior_turns: Sequence[Mapping[str, Any]] | None = None,
    include_public: bool = False,
    include_debug: bool = False,
    document_id: int | None = None,
    source_kinds: Sequence[str] | None = None,
    mode: RetrievalMode | None = None,
    top_k_docs: int = 8,
    allow_llm_rewrite: bool = True,
) -> dict[str, Any]:
    """Execute 100% read-only 4-stage Small-to-Big Hybrid RAG retrieval."""
    active_mode = mode or current_retrieval_mode()
    timings: dict[str, float] = {}

    # Stage 0: Gated Pre-RAG Conversational Query Rewrite
    t0 = time.perf_counter()
    rw = await rewrite_conversational_query(
        query, prior_turns=prior_turns, allow_llm=allow_llm_rewrite
    )
    effective_q = rw.rewritten_query
    timings["rewrite_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)

    if not effective_q:
        empty_out: dict[str, Any] = {"results": []}
        if include_debug:
            empty_out["diagnostics"] = {"rewritten_query": "", "stage_timings_ms": timings}
        return empty_out

    # Stage 1a: Exact Okapi BM25
    t1a = time.perf_counter()
    q_terms = extract_query_terms(effective_q)
    total_chunks, avgdl, term_idf = await _load_bm25_stats_and_idf(
        session,
        workspace_id=workspace_id,
        include_public=include_public,
        query_terms=q_terms,
    )
    bm25_list: list[dict[str, Any]] = []
    if active_mode != "dense_only":
        bm25_list = await _stage1a_okapi_bm25(
            session,
            workspace_id=workspace_id,
            include_public=include_public,
            query_terms=q_terms,
            term_idf=term_idf,
            avgdl=avgdl,
            total_chunks=total_chunks,
            document_id=document_id,
            source_kinds=source_kinds,
        )
    timings["bm25_ms"] = round((time.perf_counter() - t1a) * 1000.0, 3)

    # Stage 1b: Neural 512d Dense + pgvector HNSW iterative_scan
    t1b = time.perf_counter()
    dense_list: list[dict[str, Any]] = []
    embedder = get_embedding_provider()
    if active_mode not in {"bm25_only", "chunked_bm25", "lexical"}:
        q_vec = await embedder.embed_query(effective_q)
        dense_list = await _stage1b_pgvector_hnsw(
            session,
            workspace_id=workspace_id,
            include_public=include_public,
            query_vec=q_vec,
            document_id=document_id,
            source_kinds=source_kinds,
        )
    timings["dense_ms"] = round((time.perf_counter() - t1b) * 1000.0, 3)

    # Stage 2: MaxP Document-Rank Reciprocal Rank Fusion (k=20)
    t2 = time.perf_counter()

    def _row_dkey(r_obj: SearchChunk) -> tuple[str, str]:
        return (str(r_obj.source_kind), str(r_obj.source_id))

    merged: dict[int, dict[str, Any]] = {}
    bm25_doc_ranks: dict[tuple[str, str], int] = {}
    bm25_doc_seen_children: dict[tuple[str, str], int] = {}
    for rank_idx, item in enumerate(bm25_list, start=1):
        r_obj = item["row"]
        cid = int(r_obj.id)
        dk = _row_dkey(r_obj)
        if dk not in bm25_doc_ranks:
            bm25_doc_ranks[dk] = len(bm25_doc_ranks) + 1
        intra_idx = bm25_doc_seen_children.get(dk, 0)
        bm25_doc_seen_children[dk] = intra_idx + 1
        d_rank = bm25_doc_ranks[dk]
        merged[cid] = {
            "row": r_obj,
            "bm25_score": float(item["bm25_score"]),
            "bm25_rank": rank_idx,
            "bm25_doc_rank": d_rank,
            "dense_sim": 0.0,
            "dense_rank": None,
            "dense_doc_rank": None,
            "rrf_score": 1.0 / (RRF_K + d_rank + 0.25 * intra_idx),
        }

    dense_doc_ranks: dict[tuple[str, str], int] = {}
    dense_doc_seen_children: dict[tuple[str, str], int] = {}
    for rank_idx, item in enumerate(dense_list, start=1):
        r_obj = item["row"]
        cid = int(r_obj.id)
        dk = _row_dkey(r_obj)
        if dk not in dense_doc_ranks:
            dense_doc_ranks[dk] = len(dense_doc_ranks) + 1
        intra_idx = dense_doc_seen_children.get(dk, 0)
        dense_doc_seen_children[dk] = intra_idx + 1
        d_rank = dense_doc_ranks[dk]
        rrf_contrib = 1.0 / (RRF_K + d_rank + 0.25 * intra_idx)
        if cid in merged:
            merged[cid]["dense_sim"] = float(item["dense_sim"])
            merged[cid]["dense_rank"] = rank_idx
            merged[cid]["dense_doc_rank"] = d_rank
            merged[cid]["rrf_score"] += rrf_contrib
        else:
            merged[cid] = {
                "row": r_obj,
                "bm25_score": 0.0,
                "bm25_rank": None,
                "bm25_doc_rank": None,
                "dense_sim": float(item["dense_sim"]),
                "dense_rank": rank_idx,
                "dense_doc_rank": d_rank,
                "rrf_score": rrf_contrib,
            }

    # Propagate document-level dual-leg RRF bonus to each document's best child so split sections complement rather than fragment
    best_doc_rrf: dict[tuple[str, str], float] = {}
    for dk in set(bm25_doc_ranks) | set(dense_doc_ranks):
        b_rk = bm25_doc_ranks.get(dk)
        d_rk = dense_doc_ranks.get(dk)
        best_doc_rrf[dk] = (1.0 / (RRF_K + b_rk) if b_rk else 0.0) + (1.0 / (RRF_K + d_rk) if d_rk else 0.0)
    for entry in merged.values():
        dk = _row_dkey(entry["row"])
        if best_doc_rrf.get(dk, 0.0) > entry["rrf_score"]:
            entry["rrf_score"] = 0.85 * best_doc_rrf[dk] + 0.15 * entry["rrf_score"]

    if active_mode in {"bm25_only", "chunked_bm25"}:
        ordered_all = sorted(merged.values(), key=lambda x: x["bm25_score"], reverse=True)
    elif active_mode == "dense_only":
        ordered_all = sorted(merged.values(), key=lambda x: x["dense_sim"], reverse=True)
    else:
        ordered_all = sorted(
            merged.values(),
            key=lambda x: (x["rrf_score"], x["bm25_score"], x["dense_sim"]),
            reverse=True,
        )

    def _dkey(entry: Mapping[str, Any]) -> tuple[str, str]:
        return _row_dkey(entry["row"])

    fused: list[dict[str, Any]] = []
    if active_mode == "hybrid_rrf_rerank":
        if document_id is not None:
            fused = ordered_all[: min(RERANK_POOL_LIMIT, 10)]
        else:
            seen_cids: set[int] = set()
            doc_counts: dict[tuple[str, str], int] = {}

            def _try_pin(cand: dict[str, Any], max_per_doc: int = 1) -> bool:
                cid_val = int(cand["row"].id)
                if cid_val in seen_cids:
                    return False
                dk = _dkey(cand)
                if doc_counts.get(dk, 0) >= max_per_doc:
                    return False
                seen_cids.add(cid_val)
                doc_counts[dk] = doc_counts.get(dk, 0) + 1
                fused.append(cand)
                return True

            # Guarantee Top-10 distinct BM25 docs & Top-8 distinct Dense docs enter Cross-Encoder pool
            bm25_pinned = 0
            for it in bm25_list:
                if _try_pin(merged[int(it["row"].id)], max_per_doc=1):
                    bm25_pinned += 1
                    if bm25_pinned >= 10:
                        break
            dense_pinned = 0
            for it in dense_list:
                if _try_pin(merged[int(it["row"].id)], max_per_doc=1):
                    dense_pinned += 1
                    if dense_pinned >= 8 or len(fused) >= RERANK_POOL_LIMIT:
                        break

            # Fill up to 18 distinct documents by RRF score
            for cand in ordered_all:
                if len(doc_counts) >= max(18, top_k_docs + 6) or len(fused) >= RERANK_POOL_LIMIT:
                    break
                _try_pin(cand, max_per_doc=1)

            # Fill remaining pool slots with complementary 2nd child chunks for multi-section docs
            for cand in ordered_all:
                if len(fused) >= RERANK_POOL_LIMIT:
                    break
                sk = str(cand["row"].source_kind)
                if sk in {"library_question", "library_interview_set"}:
                    continue
                _try_pin(cand, max_per_doc=MAX_CHILDREN_PER_DOC_IN_POOL)

            fused.sort(key=lambda x: (x["rrf_score"], x["bm25_score"], x["dense_sim"]), reverse=True)
    else:
        # Non-Cross-Encoder ablation modes (`bm25_only`, `dense_only`, `hybrid_rrf`): preserve >= 24 distinct docs
        max_docs_ablation = max(top_k_docs * 2, 24)
        doc_counts_ab: dict[tuple[str, str], int] = {}
        seen_cids_ab: set[int] = set()
        if active_mode == "hybrid_rrf" and document_id is None:
            for leg, cap_leg in ((bm25_list, 10), (dense_list, 8)):
                added = 0
                for it in leg:
                    cand = merged[int(it["row"].id)]
                    dk = _dkey(cand)
                    if int(cand["row"].id) not in seen_cids_ab and doc_counts_ab.get(dk, 0) == 0:
                        seen_cids_ab.add(int(cand["row"].id))
                        doc_counts_ab[dk] = 1
                        fused.append(cand)
                        added += 1
                        if added >= cap_leg:
                            break
        for cand in ordered_all:
            cid_val = int(cand["row"].id)
            if cid_val in seen_cids_ab:
                continue
            dk = _dkey(cand)
            if dk not in doc_counts_ab and len(doc_counts_ab) >= max_docs_ablation:
                continue
            if doc_counts_ab.get(dk, 0) >= MAX_CHILDREN_PER_DOC_IN_POOL:
                continue
            seen_cids_ab.add(cid_val)
            doc_counts_ab[dk] = doc_counts_ab.get(dk, 0) + 1
            fused.append(cand)
        if active_mode == "hybrid_rrf":
            fused.sort(key=lambda x: (x["rrf_score"], x["bm25_score"], x["dense_sim"]), reverse=True)

    for idx, entry in enumerate(fused, start=1):
        entry["rrf_rank"] = idx
    timings["rrf_ms"] = round((time.perf_counter() - t2) * 1000.0, 3)

    # Stage 3: Neural Cross-Encoder Reranking & Calibrated Refusal Gate
    t3 = time.perf_counter()
    reranker = get_rerank_provider()
    surviving_children: list[dict[str, Any]] = []
    if fused:
        if active_mode == "hybrid_rrf_rerank":
            ce_texts = [str(e["row"].chunk_text)[:390] for e in fused]
            probs = await reranker.rerank(effective_q, ce_texts)
            max_rrf = 2.0 / (RRF_K + 1)
            for entry, prob in zip(fused, probs):
                ce_p = float(prob)
                # High-IDF exact identifier/table rescue ONLY when #1 BM25 doc hits a rare identifier (`bm25 >= 5.2`)
                ce_eff = (
                    max(ce_p, min(0.18, 0.025 * float(entry["bm25_score"])))
                    if (entry.get("bm25_doc_rank") == 1 and entry["bm25_score"] >= 5.2 and ce_p >= 0.008)
                    else ce_p
                )
                rrf_norm = min(1.0, float(entry["rrf_score"]) / max_rrf)
                entry["ce_raw_prob"] = ce_p
                entry["ce_eff_prob"] = ce_eff
                entry["ce_score"] = round(ce_eff + 0.10 * rrf_norm, 6)
            fused.sort(key=lambda x: (x["ce_score"], x["rrf_score"]), reverse=True)
            best_eff_ce = max((e["ce_eff_prob"] for e in fused), default=0.0)
            # Study-library catalog items (`library_question` / `library_interview_set` / `library_note`) dual-leg rescue
            exact_catalog_hit = any(
                str(e["row"].source_kind) in {"library_question", "library_interview_set", "library_note"}
                and e["bm25_score"] >= 1.4
                and e["dense_sim"] >= 0.46
                and e["ce_raw_prob"] >= 0.006
                for e in fused[:4]
            )
            if best_eff_ce >= MIN_CE_ANSWERABLE_SCORE or exact_catalog_hit:
                cutoff = max(MIN_CE_KEEP_SCORE, best_eff_ce * RELATIVE_CE_KEEP_RATIO)
                for e in fused:
                    sk = str(e["row"].source_kind)
                    is_library_item = sk in {"library_question", "library_interview_set", "library_note"}
                    has_dual_support = e["bm25_score"] > 0.0 and e["dense_sim"] >= 0.43 and e["ce_raw_prob"] >= 0.0015
                    if (
                        e["ce_eff_prob"] >= cutoff
                        or (is_library_item and has_dual_support)
                        or (e["bm25_rank"] is not None and e["bm25_rank"] <= 8 and e["dense_sim"] >= 0.45 and e["ce_raw_prob"] >= 0.002)
                    ):
                        surviving_children.append(e)
        else:
            # Ablation stage without Cross-Encoder gating (`bm25_only`, `dense_only`, `hybrid_rrf`)
            for entry in fused:
                entry["ce_eff_prob"] = 1.0
                entry["ce_score"] = round(
                    float(
                        entry["bm25_score"]
                        if active_mode in {"bm25_only", "chunked_bm25"}
                        else (entry["dense_sim"] if active_mode == "dense_only" else entry["rrf_score"])
                    ),
                    6,
                )
            surviving_children = fused
    timings["rerank_ms"] = round((time.perf_counter() - t3) * 1000.0, 3)

    # Stage 4: Small-to-Big Parent Expansion (up to 3 complementary parents per doc in ascending parent_index)
    t4 = time.perf_counter()
    parent_ids = list({int(e["row"].parent_chunk_id) for e in surviving_children if e["row"].parent_chunk_id})
    parents_by_id: dict[int, KnowledgeParentChunk] = {}
    if parent_ids:
        p_rows = (
            await session.scalars(select(KnowledgeParentChunk).where(KnowledgeParentChunk.id.in_(parent_ids)))
        ).all()
        parents_by_id = {int(p.id): p for p in p_rows}

    doc_ids = list({int(e["row"].document_id) for e in surviving_children if e["row"].document_id})
    docs_by_id: dict[int, KnowledgeDocument] = {}
    if doc_ids:
        d_rows = (
            await session.scalars(select(KnowledgeDocument).where(KnowledgeDocument.id.in_(doc_ids)))
        ).all()
        docs_by_id = {int(d.id): d for d in d_rows}

    grouped_docs: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in surviving_children:
        r: SearchChunk = entry["row"]
        doc_key = (str(r.source_kind), str(r.source_id))
        bucket = grouped_docs.get(doc_key)
        if bucket is None:
            bucket = {
                "doc_key": doc_key,
                "document_id": r.document_id,
                "source_kind": r.source_kind,
                "source_id": r.source_id,
                "best_score": entry["ce_score"],
                "best_entry": entry,
                "parent_hits": {},  # parent_key -> {parent_index, body, locator, section, score, child_indices}
            }
            grouped_docs[doc_key] = bucket
        elif entry["ce_score"] > bucket["best_score"]:
            bucket["best_score"] = entry["ce_score"]
            bucket["best_entry"] = entry

        p_obj = parents_by_id.get(int(r.parent_chunk_id)) if r.parent_chunk_id else None
        p_key = f"p:{p_obj.id}" if p_obj is not None else f"c:{r.id}"
        p_hit = bucket["parent_hits"].get(p_key)
        if p_hit is None:
            raw_excerpt = (
                p_obj.body_markdown
                if p_obj is not None
                else re.sub(r"^\[[^\n]+\]\n?", "", str(r.chunk_text or "")).strip()
            )
            bucket["parent_hits"][p_key] = {
                "parent_index": p_obj.parent_index if p_obj is not None else r.chunk_index,
                "body": strip_internal_locators(raw_excerpt),
                "locator_label": (p_obj.locator_label if p_obj is not None else r.locator_label) or "",
                "section_path": (
                    p_obj.section_path
                    if p_obj is not None
                    else str((r.meta or {}).get("section_path") or "")
                ),
                "score": entry["ce_score"],
                "child_indices": [r.chunk_index],
            }
        else:
            p_hit["score"] = max(p_hit["score"], entry["ce_score"])
            if r.chunk_index not in p_hit["child_indices"]:
                p_hit["child_indices"].append(r.chunk_index)

    ordered_doc_buckets = sorted(
        grouped_docs.values(),
        key=lambda b: b["best_score"],
        reverse=True,
    )[:top_k_docs]

    results: list[dict[str, Any]] = []
    for bucket in ordered_doc_buckets:
        best_r: SearchChunk = bucket["best_entry"]["row"]
        kdoc = docs_by_id.get(int(bucket["document_id"])) if bucket["document_id"] else None
        meta = best_r.meta or {}

        # Pick Top-3 complementary parent chunks by relevance, then sort by ascending `parent_index`!
        top_parents = sorted(bucket["parent_hits"].values(), key=lambda ph: ph["score"], reverse=True)[
            :MAX_PARENTS_PER_DOC
        ]
        top_parents.sort(key=lambda ph: ph["parent_index"])

        combined_excerpt = "\n\n---\n\n".join(ph["body"] for ph in top_parents if ph["body"])
        locators = list(dict.fromkeys(ph["locator_label"] for ph in top_parents if ph["locator_label"]))
        sections = list(dict.fromkeys(ph["section_path"] for ph in top_parents if ph["section_path"]))

        clean_item: dict[str, Any] = {
            "document_id": bucket["document_id"],
            "source_kind": bucket["source_kind"],
            "source_id": bucket["source_id"],
            "title": (kdoc.title if kdoc is not None else None) or meta.get("doc_title") or best_r.title,
            "file_name": (kdoc.file_name if kdoc is not None else None) or meta.get("file_name") or "",
            "file_suffix": (kdoc.file_suffix if kdoc is not None else None) or meta.get("file_suffix") or ".md",
            "locator_label": " / ".join(locators[:3]),
            "section_path": " · ".join(sections[:2]),
            "excerpt": combined_excerpt,
        }
        if include_debug:
            be = bucket["best_entry"]
            clean_item["_debug"] = {
                "ce_score": round(float(be["ce_score"]), 6),
                "ce_eff_prob": round(float(be.get("ce_eff_prob", be.get("ce_raw_prob", 0.0))), 6),
                "rrf_score": round(float(be["rrf_score"]), 6),
                "rrf_rank": be["rrf_rank"],
                "bm25_score": round(float(be["bm25_score"]), 6),
                "bm25_rank": be["bm25_rank"],
                "dense_sim": round(float(be["dense_sim"]), 6),
                "dense_rank": be["dense_rank"],
                "parent_indices": [ph["parent_index"] for ph in top_parents],
                "matched_child_indices": sorted(
                    {ci for ph in top_parents for ci in ph["child_indices"]}
                ),
            }
        results.append(clean_item)

    timings["parent_assembly_ms"] = round((time.perf_counter() - t4) * 1000.0, 3)
    timings["total_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)

    response: dict[str, Any] = {"results": results}
    if include_debug:
        response["diagnostics"] = {
            "mode": active_mode,
            "original_query": query,
            "rewritten_query": effective_q,
            "rewrite_triggered": rw.triggered,
            "rewrite_method": rw.method,
            "query_terms": q_terms,
            "term_idf": term_idf,
            "corpus_stats": {"chunk_count": total_chunks, "avg_doc_len": round(avgdl, 2)},
            "stage_counts": {
                "bm25_candidates": len(bm25_list),
                "dense_candidates": len(dense_list),
                "rrf_fused": len(fused),
                "rerank_passed": len(surviving_children),
                "documents_returned": len(results),
            },
            "embedding_model": embedder.model_id,
            "rerank_model": reranker.model_id,
            "stage_timings_ms": timings,
            "top_child_candidates": [
                {
                    "chunk_id": int(e["row"].id),
                    "source_kind": e["row"].source_kind,
                    "source_id": e["row"].source_id,
                    "chunk_index": e["row"].chunk_index,
                    "locator_label": e["row"].locator_label,
                    "bm25_score": round(float(e["bm25_score"]), 4),
                    "dense_sim": round(float(e["dense_sim"]), 4),
                    "rrf_rank": e["rrf_rank"],
                    "ce_score": round(float(e.get("ce_score", 0.0)), 4),
                    "preview": strip_internal_locators(str(e["row"].chunk_text))[:180],
                }
                for e in fused[:12]
            ],
        }
    return response


async def _workspace_sync_fingerprint(
    session: AsyncSession, workspace_id: int, *, effective_public: bool
) -> tuple[Any, ...]:
    from app.services.bank_practice import bank_list_question_clause

    q_clause = bank_list_question_clause(workspace_id, mine=not effective_public)
    q_row = (
        await session.execute(
            select(
                func.count(Question.id),
                func.coalesce(func.sum(func.hashtext(func.coalesce(Question.title, "") + "|" + func.coalesce(Question.topic, ""))), 0),
            ).where(q_clause)
        )
    ).one()
    n_row = (
        await session.execute(
            select(
                func.count(StudyNote.id),
                func.coalesce(func.max(StudyNote.current_version_id), 0),
            ).where(StudyNote.workspace_id == workspace_id, StudyNote.current_version_id.is_not(None))
        )
    ).one()
    imp_row = (
        await session.execute(
            select(func.count(ImportSession.id), func.coalesce(func.max(ImportSession.id), 0)).where(
                ImportSession.workspace_id == workspace_id
            )
        )
    ).one()
    ws_chunk_pred = (
        or_(SearchChunk.workspace_id == workspace_id, SearchChunk.workspace_id.is_(None))
        if effective_public
        else (SearchChunk.workspace_id == workspace_id)
    )
    chunk_cnt = int((await session.scalar(select(func.count(SearchChunk.id)).where(ws_chunk_pred))) or 0)
    return (
        int(q_row[0] or 0),
        int(q_row[1] or 0),
        int(n_row[0] or 0),
        int(n_row[1] or 0),
        int(imp_row[0] or 0),
        int(imp_row[1] or 0),
        chunk_cnt,
    )


async def sync_workspace_library_chunks(
    session: AsyncSession,
    workspace_id: int,
    *,
    include_public: bool = False,
) -> dict[str, Any]:
    """Out-of-band incremental sync of `StudyNote`, `Question`, and `ImportSession` sets into v2 Small-to-Big index."""
    from app.services.bank_practice import is_shared_public_bank_allowed

    effective_public = bool(include_public and await is_shared_public_bank_allowed(session, workspace_id))
    bind = session.get_bind()
    cache_key = (str(getattr(bind, "url", id(bind))), int(workspace_id), effective_public)
    fp_before = await _workspace_sync_fingerprint(session, workspace_id, effective_public=effective_public)
    cached = _SYNC_FINGERPRINT_CACHE.get(cache_key)
    if cached is not None and cached[0] == fp_before:
        _SYNC_FINGERPRINT_CACHE.move_to_end(cache_key)
        return {"synced": 0, "skipped": cached[1], "deleted": 0, "removed": 0, "fast_path": True}

    synced = 0
    skipped = 0
    removed = 0
    embed_model = get_embedding_provider().model_id

    existing_docs = (
        await session.scalars(
            select(KnowledgeDocument).where(
                or_(KnowledgeDocument.workspace_id == workspace_id, KnowledgeDocument.workspace_id.is_(None))
                if effective_public
                else (KnowledgeDocument.workspace_id == workspace_id),
                KnowledgeDocument.source_kind.in_(
                    ["library_note", "library_question", "library_interview_set"]
                ),
            )
        )
    ).all()
    existing_map: dict[tuple[int | None, str, str], KnowledgeDocument] = {
        (d.workspace_id, d.source_kind, str(d.external_ref_id or "")): d for d in existing_docs
    }
    doc_ids_present = [int(d.id) for d in existing_docs if d.id is not None]
    docs_with_chunks: set[int] = set()
    if doc_ids_present:
        docs_with_chunks = {
            int(did)
            for did in (
                await session.scalars(
                    select(SearchChunk.document_id)
                    .where(SearchChunk.document_id.in_(doc_ids_present))
                    .distinct()
                )
            ).all()
            if did is not None
        }
    seen_keys: set[tuple[int | None, str, str]] = set()

    # 1. StudyNotes (`library_note`)
    note_rows = (
        await session.execute(
            select(StudyNote, StudyNoteVersion)
            .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
            .where(StudyNote.workspace_id == workspace_id)
        )
    ).all()
    for note, ver in note_rows:
        key = (workspace_id, "library_note", str(note.id))
        seen_keys.add(key)
        title = note.title or f"学习笔记 #{note.id}"
        body = (ver.body or "").strip()
        sha = hashlib.sha256(f"{title}\n{body}".encode("utf-8")).hexdigest()
        prev = existing_map.get(key)
        if (
            prev
            and prev.id in docs_with_chunks
            and prev.raw_sha256 == sha
            and prev.active_embedding_model == embed_model
            and prev.status == KnowledgeDocument.STATUS_READY
        ):
            skipped += 1
            continue
        doc = await upsert_mirrored_markdown_source(
            session,
            workspace_id=workspace_id,
            source_kind="library_note",
            external_ref_id=str(note.id),
            title=title,
            markdown_body=body,
        )
        if doc is not None:
            doc.parser_meta = {
                **(doc.parser_meta or {}),
                "id": note.id,
                "title": title,
                "updated_at": note.updated_at.isoformat() if note.updated_at else "",
            }
            synced += 1

    # 2. Questions (`library_question`)
    from app.services.bank_practice import bank_list_question_clause

    q_clause = bank_list_question_clause(workspace_id, mine=not effective_public)
    q_rows = (await session.scalars(select(Question).where(q_clause))).all()
    for q in q_rows:
        key = (q.workspace_id, "library_question", str(q.id))
        seen_keys.add(key)
        skill_name = q.skill.name if getattr(q, "skill", None) is not None else ""
        kw_list = q.keywords if isinstance(q.keywords, list) else ([q.keywords] if isinstance(q.keywords, str) else [])
        kw_txt = " ".join([*(q.tags or []), *kw_list, q.topic or "", q.company or "", skill_name])
        md_body = "\n\n".join(p for p in [f"# {q.title}", kw_txt] if p).strip()
        sha = hashlib.sha256(f"{q.title}\n{md_body}".encode("utf-8")).hexdigest()
        prev = existing_map.get(key)
        if (
            prev
            and prev.id in docs_with_chunks
            and prev.raw_sha256 == sha
            and prev.active_embedding_model == embed_model
            and prev.status == KnowledgeDocument.STATUS_READY
        ):
            skipped += 1
            continue
        doc = await upsert_mirrored_markdown_source(
            session,
            workspace_id=q.workspace_id,
            source_kind="library_question",
            external_ref_id=str(q.id),
            title=q.title,
            markdown_body=md_body,
        )
        if doc is not None:
            doc.parser_meta = {
                **(doc.parser_meta or {}),
                "id": q.id,
                "title": q.title,
                "qtype": q.qtype,
                "difficulty": q.difficulty,
                "company": q.company,
                "topic": q.topic,
                "tags": list(q.tags or []),
                "keywords": list(q.keywords or []),
                "source_type": q.source_type,
            }
            synced += 1

    # 3. Imported Interview Sets (`library_interview_set`) — project `(id, meta)` only to avoid `paste_text` & `import_items`
    imp_rows = (
        await session.execute(
            select(ImportSession.id, ImportSession.meta).where(ImportSession.workspace_id == workspace_id)
        )
    ).all()
    for imp_id, imp_meta in imp_rows:
        sets = imp_meta.get("interview_sets") if isinstance(imp_meta, dict) else None
        if not isinstance(sets, list):
            continue
        for ord_idx, entry in enumerate(sets, start=1):
            if not isinstance(entry, dict):
                continue
            ext_id = str(entry.get("id") or f"{imp_id}:{ord_idx}")
            key = (workspace_id, "library_interview_set", ext_id)
            seen_keys.add(key)
            s_title = str(entry.get("title") or f"面经套题 #{ord_idx}")
            raw_qs = entry.get("questions") if isinstance(entry.get("questions"), list) else []
            q_list = [
                str(q_item.get("title") or "")
                for q_item in raw_qs
                if isinstance(q_item, dict) and q_item.get("title")
            ]
            q_bodies = [
                f"### {q_item.get('title')}\n{q_item.get('answer') or q_item.get('notes') or ''}"
                for q_item in raw_qs
                if isinstance(q_item, dict) and q_item.get("title")
            ]
            md_body = (f"# {s_title}\n项目: {entry.get('project_name') or ''}\n\n" + "\n\n".join(q_bodies)).strip()
            sha = hashlib.sha256(f"{s_title}\n{md_body}".encode("utf-8")).hexdigest()
            prev = existing_map.get(key)
            if (
                prev
                and prev.id in docs_with_chunks
                and prev.raw_sha256 == sha
                and prev.active_embedding_model == embed_model
                and prev.status == KnowledgeDocument.STATUS_READY
            ):
                skipped += 1
                continue
            doc = await upsert_mirrored_markdown_source(
                session,
                workspace_id=workspace_id,
                source_kind="library_interview_set",
                external_ref_id=ext_id,
                title=s_title,
                markdown_body=md_body,
            )
            if doc is not None:
                doc.parser_meta = {
                    **(doc.parser_meta or {}),
                    "id": ext_id,
                    "title": s_title,
                    "project_name": entry.get("project_name"),
                    "questions": q_list,
                }
                synced += 1

    # Remove deleted mirrored items cleanly
    for key, stale_doc in existing_map.items():
        if key not in seen_keys:
            await delete_knowledge_document_index(session, stale_doc)
            removed += 1

    await session.flush()
    fp_after = await _workspace_sync_fingerprint(session, workspace_id, effective_public=effective_public)
    _SYNC_FINGERPRINT_CACHE[cache_key] = (fp_after, len(seen_keys))
    _SYNC_FINGERPRINT_CACHE.move_to_end(cache_key)
    while len(_SYNC_FINGERPRINT_CACHE) > _MAX_SYNC_CACHE_ENTRIES:
        _SYNC_FINGERPRINT_CACHE.popitem(last=False)
    return {"synced": synced, "skipped": skipped, "deleted": removed, "removed": removed}


async def _ensure_unindexed_fixtures_mirrored_if_needed(
    session: AsyncSession, workspace_id: int, *, include_public: bool = False
) -> None:
    """Fast O(1) count check so raw unit-test `db_session.add(Question/StudyNote)` fixtures mirror seamlessly."""
    from app.services.bank_practice import bank_list_question_clause, is_shared_public_bank_allowed

    effective_public = bool(include_public and await is_shared_public_bank_allowed(session, workspace_id))
    live_notes = int(
        (
            await session.scalar(
                select(func.count(StudyNote.id)).where(
                    StudyNote.workspace_id == workspace_id,
                    StudyNote.current_version_id.is_not(None),
                )
            )
        )
        or 0
    )
    live_qs = int(
        (
            await session.scalar(
                select(func.count(Question.id)).where(
                    bank_list_question_clause(workspace_id, mine=not effective_public)
                )
            )
        )
        or 0
    )
    live_imps = int(
        (
            await session.scalar(
                select(func.count(ImportSession.id)).where(ImportSession.workspace_id == workspace_id)
            )
        )
        or 0
    )
    ws_doc_pred = (
        or_(KnowledgeDocument.workspace_id == workspace_id, KnowledgeDocument.workspace_id.is_(None))
        if effective_public
        else (KnowledgeDocument.workspace_id == workspace_id)
    )
    mirrored = int(
        (
            await session.scalar(
                select(func.count(KnowledgeDocument.id)).where(
                    ws_doc_pred,
                    KnowledgeDocument.source_kind.in_(["library_note", "library_question"]),
                )
            )
        )
        or 0
    )
    mirrored_sets = int(
        (
            await session.scalar(
                select(func.count(KnowledgeDocument.id)).where(
                    KnowledgeDocument.workspace_id == workspace_id,
                    KnowledgeDocument.source_kind == "library_interview_set",
                )
            )
        )
        or 0
    )
    if mirrored != (live_notes + live_qs) or (live_imps > 0 and mirrored_sets == 0):
        await sync_workspace_library_chunks(session, workspace_id, include_public=effective_public)


async def retrieve_library_hybrid(
    session: AsyncSession,
    workspace_id: int,
    question: str,
    *,
    terms: Sequence[str] = (),
    skill_ids: set[int] | None = None,
    limit: int = 12,
    apply_per_kind_cap: bool = True,
    source_kinds: Sequence[str] | None = None,
    include_public: bool = True,
    include_debug: bool = False,
    prior_turns: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Unified chat & ReAct tool adapter over `retrieve_knowledge_v2`."""
    from app.services.bank_practice import is_shared_public_bank_allowed
    from app.services.study_chat_context import excerpt

    effective_public = bool(include_public and await is_shared_public_bank_allowed(session, workspace_id))
    await _ensure_unindexed_fixtures_mirrored_if_needed(
        session, workspace_id, include_public=effective_public
    )

    bare_subject = re.sub(r"[?？,，。；;!！\s]+", "", _LIBRARY_WRAPPER_NOISE_RE.sub(" ", question or ""))
    is_browse_only = not terms and not skill_ids and len(bare_subject) < 2
    if is_browse_only:
        ws_browse_pred = (
            or_(KnowledgeDocument.workspace_id == workspace_id, KnowledgeDocument.workspace_id.is_(None))
            if effective_public
            else (KnowledgeDocument.workspace_id == workspace_id)
        )
        b_stmt = select(KnowledgeDocument).where(
            ws_browse_pred, KnowledgeDocument.status == KnowledgeDocument.STATUS_READY
        )
        if source_kinds:
            b_stmt = b_stmt.where(KnowledgeDocument.source_kind.in_(list(source_kinds)))
        b_docs = (await session.scalars(b_stmt.order_by(KnowledgeDocument.id.desc()).limit(max(limit * 2, 24)))).all()
        hits = [
            {
                "document_id": int(d.id),
                "source_kind": d.source_kind if d.source_kind != "uploaded_file" else "knowledge_doc",
                "source_id": str(d.external_ref_id or d.id),
                "title": d.title,
                "file_name": d.file_name,
                "file_suffix": d.file_suffix,
                "locator_label": "",
                "section_path": d.title,
                "excerpt": strip_internal_locators(d.parsed_markdown or "")[:600],
            }
            for d in b_docs
        ]
    else:
        focused_q = _clean_library_query_focus(question, terms)
        rag_out = await retrieve_knowledge_v2(
            session,
            workspace_id=workspace_id,
            query=focused_q,
            prior_turns=prior_turns,
            include_public=effective_public,
            include_debug=include_debug,
            source_kinds=source_kinds,
            top_k_docs=max(limit, 24),
        )
        hits = rag_out["results"]
        # Guard SQL ILIKE `_` wildcard spoofing (`exact_token` vs glued `100XXexactXtoken`) without dropping valid paraphrases
        snake_ids = [m.casefold() for m in re.findall(r"[A-Za-z0-9]+_[A-Za-z0-9_]+", focused_q)]
        if snake_ids:
            def _not_glued_wildcard_spoof(h: Mapping[str, Any]) -> bool:
                hay = f"{h.get('title') or ''}\n{h.get('excerpt') or ''}".casefold()
                for sid in snake_ids:
                    if sid in hay:
                        return True
                    parts = [p for p in sid.split("_") if len(p) >= 2]
                    if parts and all(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", hay) for p in parts):
                        return True
                return bool(re.search(r"[\u4e00-\u9fff]{2,}", focused_q))

            if any(any(sid in f"{h.get('title') or ''}\n{h.get('excerpt') or ''}".casefold() for sid in snake_ids) for h in hits):
                hits = [h for h in hits if _not_glued_wildcard_spoof(h)]

    doc_ids = [int(h["document_id"]) for h in hits if h.get("document_id")]
    docs_map: dict[int, KnowledgeDocument] = {}
    if doc_ids:
        rows = (await session.scalars(select(KnowledgeDocument).where(KnowledgeDocument.id.in_(doc_ids)))).all()
        docs_map = {int(d.id): d for d in rows}

    sources: list[dict[str, Any]] = []
    per_kind_counts: dict[str, int] = {}
    caps = {"library_question": 12, "library_interview_set": 6, "library_note": 3, "knowledge_doc": 6}

    for hit in hits:
        kind = str(hit["source_kind"])
        if apply_per_kind_cap and per_kind_counts.get(kind, 0) >= caps.get(kind, limit):
            continue
        per_kind_counts[kind] = per_kind_counts.get(kind, 0) + 1
        kdoc = docs_map.get(int(hit["document_id"])) if hit.get("document_id") else None
        pmeta = (kdoc.parser_meta if kdoc else None) or {}

        if kind == "library_question":
            qid = pmeta.get("id") or int(hit["source_id"])
            payload: dict[str, Any] = {
                "题目": pmeta.get("title") or hit["title"],
                "题型": pmeta.get("qtype"),
                "难度": pmeta.get("difficulty"),
                "公司": pmeta.get("company"),
                "主题": pmeta.get("topic"),
                "标签": (pmeta.get("tags") or [])[:6],
                "来源": pmeta.get("source_type"),
            }
            if pmeta.get("keywords"):
                payload["关键词"] = (pmeta.get("keywords") or [])[:8]
            sources.append(excerpt("library_question", qid, "资料库题目", payload, "question_material"))
        elif kind == "library_interview_set":
            titles = list(pmeta.get("questions") or [])
            sources.append(
                excerpt(
                    "library_interview_set",
                    pmeta.get("id") or hit["source_id"],
                    f"面经套题 · {hit['title']}",
                    {
                        "套题": hit["title"],
                        "项目": pmeta.get("project_name"),
                        "题目数": len(titles),
                        "命中题目": titles[:8],
                    },
                    "imported_interview_notes",
                )
            )
        elif kind == "library_note":
            nid = pmeta.get("id") or int(hit["source_id"])
            sources.append(
                excerpt(
                    "library_note",
                    nid,
                    f"学习资料 · {hit['title']}",
                    {
                        "笔记": hit["title"],
                        "章节": hit.get("section_path") or "",
                        "摘录": hit["excerpt"][:240],
                        "更新于": pmeta.get("updated_at") or "",
                    },
                    "learning_record",
                )
            )
        else:
            # Uploaded Multi-Format Knowledge Document (`knowledge_doc`)
            doc_payload: dict[str, Any] = {
                "文档": hit["title"],
                "文件名": hit.get("file_name") or "",
                "格式": hit.get("file_suffix") or "",
                "位置": hit.get("locator_label") or "",
                "章节": hit.get("section_path") or "",
                "摘录": hit["excerpt"][:1400],
            }
            if include_debug and "_debug" in hit:
                doc_payload["_debug"] = hit["_debug"]
            label_parts = [hit["title"]]
            if hit.get("locator_label"):
                label_parts.append(hit["locator_label"])
            sources.append(
                excerpt(
                    "knowledge_doc",
                    hit["document_id"] or hit["source_id"],
                    " · ".join(label_parts),
                    doc_payload,
                    "knowledge_document",
                )
            )
        if len(sources) >= limit:
            break

    q_terms = list(terms) or extract_query_terms(question)[:6]
    summary: dict[str, Any] = {
        "检索词": q_terms,
        "题库命中": sum(1 for h in hits if h["source_kind"] == "library_question"),
        "面经套题命中": sum(1 for h in hits if h["source_kind"] == "library_interview_set"),
        "学习资料命中": sum(
            1 for h in hits if h["source_kind"] in {"library_note", "knowledge_doc"}
        ),
    }
    if not sources:
        summary["提示"] = "资料库中未找到与检索词匹配的条目。可以上传资料文档、导入面经或在题库添加相关题目后再问。"
    sources.insert(0, excerpt("library_summary", 0, "资料库检索结果", summary, "scope"))
    return {"sources": sources, "inventory": None}


async def search_bank_paginated(
    session: AsyncSession,
    workspace_id: int,
    *,
    query: str,
    source_kinds: Sequence[str] | None = None,
    limit: int = 8,
    offset: int = 0,
) -> dict[str, Any]:
    """Read-only Agent tool (`search_bank`) exposing `limit`/`offset` & `truncated` over Hybrid RAG v2."""
    bounded_limit = max(1, min(int(limit), 20))
    bounded_offset = max(0, int(offset))
    raw = await retrieve_library_hybrid(
        session,
        workspace_id,
        query,
        terms=[],
        skill_ids=set(),
        limit=bounded_offset + bounded_limit + 20,
        apply_per_kind_cap=False,
        source_kinds=source_kinds,
    )
    items = [s for s in raw["sources"] if s["kind"] != "library_summary"]
    if source_kinds:
        allowed = set(source_kinds)
        items = [s for s in items if s["kind"] in allowed]
    sliced = items[bounded_offset : bounded_offset + bounded_limit]
    return {
        "query": query,
        "offset": bounded_offset,
        "limit": bounded_limit,
        "total_matched": len(items),
        "returned": len(sliced),
        "truncated": (bounded_offset + len(sliced)) < len(items),
        "items": sliced,
    }
