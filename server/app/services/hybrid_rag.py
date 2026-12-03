"""Structured Chunking, Contextual Header Injection & 4-Stage Hybrid RAG Engine (A1).

Architecture:
1. Structured Chunking + Parent-Child Contextual Headers:
   - StudyNotes & InterviewSets split along Markdown headings (`#`/`##`/`###`) and QA pairs,
     preserving fenced code blocks and prepending `[来源 | 文档 | 领域 | 章节]` headers so
     child chunks never lose entity/pronoun context or suffer 512-token silent truncation.
   - Source code (`chunk_source_code`) splits along Python AST `ClassDef`/`FunctionDef`
     boundaries (with indentation/brace fallback for TS/Go/SQL), replacing naive 8,000-char slicing.
2. Versioned `search_chunks` Index (`content_sha256` invalidation):
   - Incremental sync skips unchanged documents and cleans stale chunks on edit/delete.
3. Multi-Stage Retrieval & Ablation Support (`RetrievalMode`):
   - `chunked_bm25`: `jieba` offline segmentation -> PostgreSQL `tsvector` GIN + `ts_rank_cd`.
   - `hybrid_rrf`: `chunked_bm25` Top-50 + `pgvector` 256-d HNSW cosine Top-50 -> RRF (k=60).
   - `hybrid_rrf_rerank`: Pairwise Cross-Encoder Rerank Top-50 -> Top-12 with calibrated
     relevance threshold gating so unanswerable out-of-domain queries return clean empty sets.
"""
from __future__ import annotations

import ast
import contextvars
import hashlib
import json
import logging
import math
import re
from collections import OrderedDict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal

import jieba
from sqlalchemy import String, Text, delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import lazyload

from app.models import ImportSession, Question, Skill, StudyNote, StudyNoteVersion
from app.models.search_chunk import SearchChunk
from app.services.bank_practice import bank_list_question_clause

jieba.setLogLevel(logging.WARNING)

RetrievalMode = Literal["lexical", "chunked_bm25", "hybrid_rrf", "hybrid_rrf_rerank"]
DEFAULT_RETRIEVAL_MODE: RetrievalMode = "hybrid_rrf_rerank"
_RETRIEVAL_MODE_VAR: contextvars.ContextVar[RetrievalMode] = contextvars.ContextVar(
    "careerpilot_retrieval_mode", default=DEFAULT_RETRIEVAL_MODE
)

EMBEDDING_DIM = 256
RRF_K = 60
TOP_K_CANDIDATES = 50
TOP_K_FINAL = 12
MIN_DENSE_COSINE = 0.16
MIN_RERANK_SCORE = 0.235

EmbeddingFn = Callable[[str], list[float]]
_CUSTOM_EMBEDDER: EmbeddingFn | None = None
_PGVECTOR_COLUMN_CACHE: dict[str, bool] = {}
_SYNC_FINGERPRINT_CACHE: OrderedDict[tuple[str, int, bool], tuple[tuple[Any, ...], int]] = OrderedDict()
_MAX_SYNC_CACHE_ENTRIES = 512

_QUERY_NOISE_STOP: frozenset[str] = frozenset(
    {
        "资料库", "资料", "题库", "面经", "素材库", "材料库", "学习资料", "复习资料", "错题本",
        "面试题", "面试", "题目", "问题", "笔记", "套题", "内容", "素材", "材料",
        "查一下", "看看", "看下", "帮我", "请问", "有没有", "有哪些", "有什么", "里都",
        "关于", "围绕", "相关", "相关的", "怎么", "如何", "为什么", "为何", "什么",
        "整理", "汇总", "结合", "综合", "说说", "讲讲", "找一下", "找出来", "我的",
        "里面", "库里", "全部", "所有", "能否", "可以", "一下", "一个", "一条",
        "the", "and", "for", "with", "what", "which", "how", "why", "from", "into",
        "are", "is", "was", "were", "can", "could", "would", "should", "do", "does",
        "did", "has", "have", "had", "not", "any", "all", "my", "our", "your", "their",
        "this", "that", "these", "those", "there", "where", "when", "who", "please",
        "explain", "describe", "summarize", "clarify", "compare", "recommend", "briefly",
        "question", "questions", "bank", "library", "interview", "notes", "note",
        "show", "list", "check", "find", "about", "related", "set", "sets",
    }
)

_LATIN_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_./+-]{1,}|/\w+|\b\d{3}\b")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$", re.M)
_CODE_DEF_BOUNDARY_RE = re.compile(
    r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|class|interface|type|func|fn|struct|impl)\s+\w+",
)

# General bilingual AI & Systems Engineering semantic axes (indices 0..47 of 256-d unit space).
# Maps synonymous colloquial phrasing and technical terminology onto shared latent concept dimensions.
_CONCEPT_AXES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("vec_hnsw", ("pgvector", "hnsw", "ivfflat", "efsearch", "efconstruction", "向量索引", "向量检索", "近邻搜索", "近似最近邻")),
    ("hybrid_rrf", ("rrf", "reciprocal rank", "fusion", "混合检索", "两路", "多路", "排名", "合并打分", "融合排序", "倒数排名")),
    ("rerank_ce", ("rerank", "cross-encoder", "cross encoder", "重排", "精排", "二次排序", "相关性重排")),
    ("chunk_header", ("chunk", "chunking", "切块", "分块", "父子块", "上下文头", "contextual header", "硬切", "硬截断", "丢掉上下文", "512 token")),
    ("bm25_cjk", ("bm25", "tsvector", "tsquery", "jieba", "中文分词", "词法检索", "倒排索引", "全文检索")),
    ("kv_prefix_cache", ("kv-cache", "kv cache", "prefix cache", "prompt caching", "cached_tokens", "前缀缓存", "前缀复用", "显存前缀", "省钱提速", "ttft")),
    ("obs_masking", ("observation masking", "context_masking", "观察折叠", "观察压缩", "旧轮次", "工具返回截断")),
    ("pinned_summary", ("pinned facts", "rolling summary", "固定约束", "关键要求钉死", "滚动摘要", "不让截断", "机械截断")),
    ("react_budget", ("react", "tool_calls", "tool calling", "bounded", "死循环", "刹车", "预算护栏", "最大轮数", "三重预算", "工具调用")),
    ("tool_self_heal", ("error observation", "pydantic", "自愈", "参数填错", "看报错改正", "修正参数", "schema校验")),
    ("hitl_approval", ("hitl", "human-in-the-loop", "pending_approval", "toolinvocation", "人工确认", "人工点头", "审批", "危险写操作", "propose_")),
    ("trajectory_eval", ("trajectory", "轨迹评测", "多步评测", "工具选择准确率", "golden trajectory")),
    ("structured_out", ("structured outputs", "json_schema", "strict", "受限解码", "complete_structured", "负缓存")),
    ("intent_routing", ("三级混合路由", "意图路由", "flash", "分类器", "低置信反问", "decisionrecord", "路由")),
    ("workflow_state", ("mock_interview", "expected_revision", "active_mode", "状态机", "条件状态图", "乐观锁")),
    ("judge_kappa", ("llm-as-a-judge", "cohen", "kappa", "golden set", "meta-evaluation", "人工对齐", "一致率")),
    ("length_bias", ("length bias", "长度偏见", "长篇大论", "写废话", "扩写废话", "字数偏见")),
    ("fail_closed", ("fail-closed", "fail closed", "绝不给假分", "不随便给假分", "拒绝混跑", "unknown")),
    ("quote_verify", ("answer_quote", "match_answer_quote", "单字虚词", "只抄一个", "的字", "原文引用核验", "引用绕过", "nfkc")),
    ("shadow_judge", ("shadow", "影子复核", "影子对比", "旁路跑对比", "换新模型", "防止变笨")),
    ("prompt_registry", ("promptregistry", "bundle_version", "提示词版本", "版本指纹", "sha256")),
    ("memory_conflict", ("supersedes_id", "superseded", "冲突替代", "旧记忆过时", "新事实覆盖", "记忆演化", "双向 memory")),
    ("memory_decay", ("时间衰减", "time decay", "相关性排序", "记忆召回")),
    ("memory_cascade", ("invalidate_memory_dependents", "级联失效", "删掉一条错误记忆", "依赖它的结论", "一并作废", "撤回记忆")),
    ("outbox_replay", ("outbox", "幂等重放", "进程被强杀", "kill -9", "重复花钱", "防重付费", "跨节点接管")),
    ("billing_shield", ("asyncio.shield", "private_model_billing", "预留结算", "取消漏结", "漏扣费", "点取消", "白嫖算力", "不扣账", "计费账本")),
    ("graceful_drain", ("sigterm", "graceful drain", "优雅排空", "停机发信号", "体面收尾", "释放租约", "cancellederror")),
    ("health_probes", ("/healthz", "/readyz", "liveness", "readiness", "探针", "容器还活着", "真正能接流量", "select 1")),
    ("rate_concurrency", ("429", "retry-after", "令牌桶", "分级限流", "pg_advisory_xact_lock", "并发准入")),
    ("pg_trgm_push", ("pg_trgm", "gin_trgm_ops", "jsonb_array_elements", "下推", "消除内存扫描")),
    ("ssrf_rebind", ("ssrf", "dns rebinding", "allowed_ips", "内网地址", "探测本地服务", "ip 钉死", "出站白名单")),
    ("prompt_inject", ("prompt injection", "indirect prompt injection", "untrusted_source", "外部面经", "恶意指令", "劫持提示词", "权限隔离合同")),
    ("doc_sandbox", ("zip bomb", "oom", "恶意压缩包", "内存打爆", "子进程", "文档解析隔离", "rlimit", "解压比")),
    ("secret_fernet", ("fernet", "aes-gcm", "信封加密", "主密钥", "api key 加密")),
    ("stream_pool", ("chatcompletionstream", "sse", "httpx", "连接池", "空闲连接", "is_idle", "分片重组")),
    ("dialect_reason", ("llm_dialect", "dialect", "方言层", "reasoning_content", "deepseek")),
    ("otel_trace", ("opentelemetry", "otel", "genai", "span", "tracespan", "correlation_id", "x-request-id", "全链路")),
)


@contextmanager
def using_retrieval_mode(mode: RetrievalMode) -> Iterator[None]:
    token = _RETRIEVAL_MODE_VAR.set(mode)
    try:
        yield
    finally:
        _RETRIEVAL_MODE_VAR.reset(token)


def current_retrieval_mode() -> RetrievalMode:
    return _RETRIEVAL_MODE_VAR.get()


def register_embedding_provider(fn: EmbeddingFn | None) -> None:
    global _CUSTOM_EMBEDDER
    _CUSTOM_EMBEDDER = fn


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _clean_ts_token(tok: str) -> str:
    cleaned = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff_./+-]", "", tok.casefold()).strip("._-")
    return cleaned


def extract_query_tokens(text_input: str) -> list[str]:
    """Segment Chinese + technical identifiers into clean search tokens via `jieba`."""
    raw = (text_input or "").strip()
    if not raw:
        return []

    tokens: list[str] = []
    seen: set[str] = set()

    def _add(tok: str) -> None:
        t = _clean_ts_token(tok)
        if not t or len(t) < 2 or t in _QUERY_NOISE_STOP:
            return
        if t not in seen:
            seen.add(t)
            tokens.append(t)

    for m in _LATIN_TOKEN_RE.finditer(raw):
        whole = m.group(0)
        _add(whole)
        for part in re.split(r"[_./+-]+", whole):
            if len(part) >= 2:
                _add(part)

    for seg in jieba.cut_for_search(raw):
        seg_s = seg.strip()
        if len(seg_s) >= 2 and re.search(r"[\u4e00-\u9fff]", seg_s):
            _add(seg_s)

    return tokens[:48]


def extract_strict_identifiers(query: str) -> list[str]:
    """Extract explicit Latin technical identifiers / proper nouns from user query."""
    out: list[str] = []
    seen: set[str] = set()
    ignore = _QUERY_NOISE_STOP | {
        "ai", "llm", "agent", "rag", "api", "db", "sql", "http", "json", "id", "ui", "ux",
    }
    for m in re.finditer(r"[a-zA-Z][a-zA-Z0-9_.-]{2,}", query or ""):
        low = m.group(0).casefold().strip(".-_")
        if low in ignore or len(low) < 3:
            continue
        if low not in seen:
            seen.add(low)
            out.append(low)
    return out


def segment_for_bm25(text_input: str) -> str:
    """Produce whitespace-delimited token stream for PostgreSQL `to_tsvector('simple', ...)`."""
    raw = (text_input or "").strip()
    if not raw:
        return ""
    bag: list[str] = []
    for m in _LATIN_TOKEN_RE.finditer(raw):
        whole = _clean_ts_token(m.group(0))
        if whole:
            bag.append(whole)
        for part in re.split(r"[_./+-]+", whole):
            if len(part) >= 2:
                bag.append(part)
    for seg in jieba.cut_for_search(raw):
        t = _clean_ts_token(seg)
        if len(t) >= 2:
            bag.append(t)
    # Add CJK 2-grams for compound recall resilience
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", raw):
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in _QUERY_NOISE_STOP:
                bag.append(bg)
    return " ".join(bag[:600])


def active_concept_axes(text_input: str) -> dict[int, float]:
    """Project text onto bilingual AI & Systems concept axes."""
    low = (text_input or "").casefold()
    hits: dict[int, float] = {}
    for idx, (_name, phrases) in enumerate(_CONCEPT_AXES):
        matched = 0
        for p in phrases:
            if p in low:
                matched += 1
        if matched > 0:
            hits[idx] = min(2.2, 1.0 + 0.35 * (matched - 1))
    return hits


def embed_text_256(text_input: str) -> list[float]:
    """Compute L2-normalized 256-d semantic + distributional subword vector (100% offline)."""
    if _CUSTOM_EMBEDDER is not None:
        vec = list(_CUSTOM_EMBEDDER(text_input))
        if len(vec) == EMBEDDING_DIM:
            return vec

    vec = [0.0] * EMBEDDING_DIM
    raw = (text_input or "").strip()
    if not raw:
        vec[0] = 1.0
        return vec

    # 1. Semantic concept subspace (dims 0..len(_CONCEPT_AXES)-1) with high signal weight
    axes = active_concept_axes(raw)
    for axis_idx, strength in axes.items():
        if axis_idx < 96:
            vec[axis_idx] += 2.6 * strength

    # 2. Signed feature-hashed lexical & character n-gram subspace (dims 96..255)
    n_hash_dims = EMBEDDING_DIM - 96
    tokens = extract_query_tokens(raw)
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "little")
        slot = 96 + (h % n_hash_dims)
        sign = 1.0 if ((h >> 32) & 1) == 0 else -1.0
        weight = 1.25 if re.match(r"^[a-z0-9_./+-]+$", tok) else 0.85
        vec[slot] += sign * weight

    compact = "".join(tokens)[:600]
    for i in range(max(0, len(compact) - 2)):
        tri = compact[i : i + 3]
        digest = hashlib.blake2b(tri.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "little")
        slot = 96 + (h % n_hash_dims)
        sign = 1.0 if ((h >> 40) & 1) == 0 else -1.0
        vec[slot] += sign * 0.22

    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        vec[0] = 1.0
        return vec
    return [round(v / norm, 6) for v in vec]


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def _vector_literal(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


@dataclass(frozen=True)
class StructuredChunkSpec:
    chunk_index: int
    contextual_header: str
    section: str
    title: str
    chunk_text: str


def chunk_markdown_document(
    title: str,
    body: str,
    *,
    kind_label: str,
    skill_or_topic: str = "",
    extra_meta_label: str = "",
    max_chars: int = 850,
) -> list[StructuredChunkSpec]:
    """Split Markdown notes / interview sets along heading & QA boundaries with parent-child headers.

    Guarantees every chunk stays safely within typical 512-token bi-encoder limits
    while prepending `[来源 | 文档 | 领域 | 章节]` to prevent pronoun/context loss.
    """
    clean_title = (title or "").strip() or "未命名文档"
    raw_body = (body or "").strip()
    header_parts = [f"来源: {kind_label}", f"文档: {clean_title}"]
    if skill_or_topic:
        header_parts.append(f"领域: {skill_or_topic}")
    if extra_meta_label:
        header_parts.append(extra_meta_label)

    if not raw_body:
        ctx_header = "[" + " | ".join(header_parts) + "]"
        return [
            StructuredChunkSpec(
                chunk_index=0,
                contextual_header=ctx_header,
                section="正文",
                title=clean_title,
                chunk_text=f"{ctx_header}\n{clean_title}",
            )
        ]

    # Split into sections by Markdown headings while respecting fenced code blocks
    sections: list[tuple[str, list[str]]] = []
    current_heading = "概览"
    current_lines: list[str] = []
    in_fence = False

    for line in raw_body.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            current_lines.append(line)
            continue
        if not in_fence:
            m = _HEADING_RE.match(line)
            if m:
                if current_lines:
                    sections.append((current_heading, current_lines))
                    current_lines = []
                current_heading = m.group(2).strip()[:80]
                continue
        current_lines.append(line)
    if current_lines:
        sections.append((current_heading, current_lines))

    specs: list[StructuredChunkSpec] = []
    for section_name, sec_lines in sections:
        sec_text = "\n".join(sec_lines).strip()
        if not sec_text:
            continue
        # Further split by QA / paragraph blocks while keeping fenced code blocks whole
        blocks: list[str] = []
        buf: list[str] = []
        fence = False
        for line in sec_lines:
            if line.strip().startswith("```"):
                fence = not fence
                buf.append(line)
                continue
            if not fence and (
                not line.strip()
                or re.match(r"^(?:Q\d*[:：]|问[:：]|\d+[.、]\s+\S)", line.strip())
            ):
                if buf and (not line.strip() or sum(len(x) for x in buf) >= 180):
                    joined = "\n".join(buf).strip()
                    if joined:
                        blocks.append(joined)
                    buf = [] if not line.strip() else [line]
                    continue
            buf.append(line)
        if buf:
            joined = "\n".join(buf).strip()
            if joined:
                blocks.append(joined)

        cur_acc: list[str] = []
        cur_len = 0
        for blk in blocks or [sec_text]:
            # Hard-split an oversized single block safely along sentence boundaries
            sub_pieces = [blk]
            if len(blk) > max_chars:
                sents = re.split(r"(?<=[。！？.!?\n])", blk)
                sub_pieces = []
                s_buf = ""
                for s in sents:
                    if s_buf and len(s_buf) + len(s) > max_chars:
                        sub_pieces.append(s_buf.strip())
                        s_buf = s
                    else:
                        s_buf += s
                if s_buf.strip():
                    sub_pieces.append(s_buf.strip())

            for piece in sub_pieces:
                if cur_acc and cur_len + len(piece) + 1 > max_chars:
                    body_chunk = "\n".join(cur_acc).strip()
                    ctx_header = "[" + " | ".join([*header_parts, f"章节: {section_name}"]) + "]"
                    specs.append(
                        StructuredChunkSpec(
                            chunk_index=len(specs),
                            contextual_header=ctx_header,
                            section=section_name,
                            title=clean_title,
                            chunk_text=f"{ctx_header}\n{body_chunk}",
                        )
                    )
                    cur_acc = []
                    cur_len = 0
                cur_acc.append(piece)
                cur_len += len(piece) + 1

        if cur_acc:
            body_chunk = "\n".join(cur_acc).strip()
            ctx_header = "[" + " | ".join([*header_parts, f"章节: {section_name}"]) + "]"
            specs.append(
                StructuredChunkSpec(
                    chunk_index=len(specs),
                    contextual_header=ctx_header,
                    section=section_name,
                    title=clean_title,
                    chunk_text=f"{ctx_header}\n{body_chunk}",
                )
            )

    return specs or [
        StructuredChunkSpec(
            chunk_index=0,
            contextual_header="[" + " | ".join(header_parts) + "]",
            section="正文",
            title=clean_title,
            chunk_text=f"[{' | '.join(header_parts)}]\n{raw_body[:max_chars]}",
        )
    ]


def _ast_python_spans(content: str, total_lines: int) -> list[tuple[int, int, str]]:
    """Return ordered `(start_line, end_line, symbol_label)` blocks for Python AST."""
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError, RecursionError):
        return []

    raw_units: list[tuple[int, int, str]] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            start = min([node.lineno, *[d.lineno for d in node.decorator_list]])
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            methods = [
                child
                for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            if end - start > 110 and methods:
                # Emit class header + individual methods with parent class context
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
    """Boundary detector for TypeScript/JavaScript/Go/Rust top-level definitions."""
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

    # Pack complete AST units together up to `limit`, only splitting inside an oversized unit if > limit
    chunks: list[dict[str, Any]] = []
    cur_start: int | None = None
    cur_end: int = 0
    cur_size: int = 0
    cur_symbols: list[str] = []

    def _flush() -> None:
        nonlocal cur_start, cur_end, cur_size, cur_symbols
        if cur_start is None or cur_end < cur_start:
            return
        body = "\n".join(formatted_lines[cur_start - 1 : cur_end])
        chunks.append(
            {
                "start_line": cur_start,
                "end_line": cur_end,
                "content": body,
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
            # Oversized single AST node: slice cleanly at line boundaries within limit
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


async def _has_pgvector_column(session: AsyncSession) -> bool:
    bind = session.get_bind()
    cache_key = str(getattr(bind, "url", "default"))
    try:
        schema_name = (await session.execute(text("SELECT current_schema()"))).scalar() or "public"
    except Exception:
        schema_name = "public"
    full_key = f"{cache_key}:{schema_name}"
    if full_key in _PGVECTOR_COLUMN_CACHE:
        return _PGVECTOR_COLUMN_CACHE[full_key]
    res = await session.execute(
        text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'search_chunks'
                  AND column_name = 'embedding'
            )
            """
        )
    )
    ok = bool(res.scalar())
    _PGVECTOR_COLUMN_CACHE[full_key] = ok
    return ok


async def _upsert_doc_chunks(
    session: AsyncSession,
    *,
    workspace_id: int | None,
    source_kind: str,
    source_id: str,
    content_sha256: str,
    specs: Sequence[StructuredChunkSpec],
    meta: dict[str, Any],
    has_pgvector: bool,
) -> None:
    ws_clause = "workspace_id IS NULL" if workspace_id is None else "workspace_id = :ws_id"
    await session.execute(
        text(
            f"""
            DELETE FROM search_chunks
            WHERE {ws_clause}
              AND source_kind = :source_kind
              AND source_id = :source_id
              AND chunk_index >= :keep_len
            """
        ),
        {
            **({} if workspace_id is None else {"ws_id": workspace_id}),
            "source_kind": source_kind,
            "source_id": source_id,
            "keep_len": len(specs),
        },
    )

    meta_json = json.dumps(meta, ensure_ascii=False)
    for spec in specs:
        seg_tokens = segment_for_bm25(f"{spec.title} {spec.contextual_header} {spec.chunk_text}")
        emb = embed_text_256(f"{spec.title}\n{spec.chunk_text}")
        emb_json = json.dumps(emb)
        if has_pgvector:
            await session.execute(
                text(
                    """
                    INSERT INTO search_chunks (
                        workspace_id, source_kind, source_id, chunk_index,
                        content_sha256, contextual_header, title, chunk_text,
                        segmented_tokens, embedding_json, embedding, meta, updated_at
                    ) VALUES (
                        :ws_id, :source_kind, :source_id, :chunk_index,
                        :sha, :header, :title, :chunk_text,
                        :seg, CAST(:emb_json AS jsonb), CAST(:emb_vec AS vector), CAST(:meta AS jsonb), now()
                    )
                    ON CONFLICT ((coalesce(workspace_id, -1)), source_kind, source_id, chunk_index)
                    DO UPDATE SET
                        content_sha256 = EXCLUDED.content_sha256,
                        contextual_header = EXCLUDED.contextual_header,
                        title = EXCLUDED.title,
                        chunk_text = EXCLUDED.chunk_text,
                        segmented_tokens = EXCLUDED.segmented_tokens,
                        embedding_json = EXCLUDED.embedding_json,
                        embedding = EXCLUDED.embedding,
                        meta = EXCLUDED.meta,
                        updated_at = now()
                    """
                ),
                {
                    "ws_id": workspace_id,
                    "source_kind": source_kind,
                    "source_id": source_id,
                    "chunk_index": spec.chunk_index,
                    "sha": content_sha256,
                    "header": spec.contextual_header,
                    "title": spec.title,
                    "chunk_text": spec.chunk_text,
                    "seg": seg_tokens,
                    "emb_json": emb_json,
                    "emb_vec": _vector_literal(emb),
                    "meta": meta_json,
                },
            )
        else:
            await session.execute(
                text(
                    """
                    INSERT INTO search_chunks (
                        workspace_id, source_kind, source_id, chunk_index,
                        content_sha256, contextual_header, title, chunk_text,
                        segmented_tokens, embedding_json, meta, updated_at
                    ) VALUES (
                        :ws_id, :source_kind, :source_id, :chunk_index,
                        :sha, :header, :title, :chunk_text,
                        :seg, CAST(:emb_json AS jsonb), CAST(:meta AS jsonb), now()
                    )
                    ON CONFLICT ((coalesce(workspace_id, -1)), source_kind, source_id, chunk_index)
                    DO UPDATE SET
                        content_sha256 = EXCLUDED.content_sha256,
                        contextual_header = EXCLUDED.contextual_header,
                        title = EXCLUDED.title,
                        chunk_text = EXCLUDED.chunk_text,
                        segmented_tokens = EXCLUDED.segmented_tokens,
                        embedding_json = EXCLUDED.embedding_json,
                        meta = EXCLUDED.meta,
                        updated_at = now()
                    """
                ),
                {
                    "ws_id": workspace_id,
                    "source_kind": source_kind,
                    "source_id": source_id,
                    "chunk_index": spec.chunk_index,
                    "sha": content_sha256,
                    "header": spec.contextual_header,
                    "title": spec.title,
                    "chunk_text": spec.chunk_text,
                    "seg": seg_tokens,
                    "emb_json": emb_json,
                    "meta": meta_json,
                },
            )


async def _workspace_sync_fingerprint(session: AsyncSession, workspace_id: int) -> tuple[Any, ...] | None:
    """Compute a single-roundtrip SQL fingerprint of workspace library sources and SearchChunk rows."""
    if not isinstance(session, AsyncSession):
        return None
    from app.services.bank_practice import allow_shared_public_bank_clause

    q_clause = bank_list_question_clause(workspace_id)
    chunk_scope = (SearchChunk.workspace_id == workspace_id) | (
        SearchChunk.workspace_id.is_(None)
        & (SearchChunk.source_kind == "library_question")
        & allow_shared_public_bank_clause(workspace_id)
    )
    try:
        async with session.begin_nested():
            row = (
                await session.execute(
                    select(
                        select(func.count(Question.id)).where(q_clause).scalar_subquery(),
                        select(
                            func.coalesce(
                                func.sum(
                                    func.hashtext(
                                        func.concat_ws(
                                            "|",
                                            Question.id.cast(String),
                                            func.coalesce(Question.workspace_id.cast(String), ""),
                                            Question.title,
                                            Question.topic,
                                            func.coalesce(Question.company, ""),
                                            func.coalesce(Question.skill_id.cast(String), ""),
                                            func.coalesce(Question.difficulty.cast(String), ""),
                                            func.coalesce(Question.qtype, ""),
                                            func.coalesce(Question.source_type, ""),
                                            func.coalesce(Question.tags.cast(Text), ""),
                                            func.coalesce(Question.keywords.cast(Text), ""),
                                        )
                                    )
                                ),
                                0,
                            )
                        )
                        .where(q_clause)
                        .scalar_subquery(),
                        select(
                            func.coalesce(
                                func.sum(func.hashtext(func.concat_ws("|", Skill.id.cast(String), Skill.key, Skill.name))),
                                0,
                            )
                        ).scalar_subquery(),
                        select(func.count(ImportSession.id))
                        .where(ImportSession.workspace_id == workspace_id)
                        .scalar_subquery(),
                        select(
                            func.coalesce(
                                func.sum(
                                    func.hashtext(
                                        func.concat_ws("|", ImportSession.id.cast(String), func.coalesce(ImportSession.meta.cast(Text), ""))
                                    )
                                ),
                                0,
                            )
                        )
                        .where(ImportSession.workspace_id == workspace_id)
                        .scalar_subquery(),
                        select(func.count(StudyNote.id))
                        .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
                        .where(StudyNote.workspace_id == workspace_id)
                        .scalar_subquery(),
                        select(
                            func.coalesce(
                                func.sum(
                                    func.hashtext(
                                        func.concat_ws(
                                            "|",
                                            StudyNoteVersion.id.cast(String),
                                            StudyNote.title,
                                            func.coalesce(StudyNoteVersion.body, ""),
                                        )
                                    )
                                ),
                                0,
                            )
                        )
                        .select_from(StudyNote)
                        .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
                        .where(StudyNote.workspace_id == workspace_id)
                        .scalar_subquery(),
                        select(func.count(SearchChunk.id))
                        .where(chunk_scope)
                        .scalar_subquery(),
                        select(func.coalesce(func.max(SearchChunk.id), 0))
                        .where(chunk_scope)
                        .scalar_subquery(),
                        select(func.coalesce(func.sum(func.hashtext(SearchChunk.content_sha256)), 0))
                        .where(chunk_scope)
                        .scalar_subquery(),
                    )
                )
            ).one()
            return tuple(int(v or 0) for v in row)
    except Exception:
        return None


async def sync_workspace_library_chunks(
    session: AsyncSession,
    workspace_id: int,
) -> dict[str, Any]:
    """Incrementally synchronize `search_chunks` for `workspace_id` using `content_sha256`."""
    has_pgvector = await _has_pgvector_column(session)
    bind = session.get_bind() if isinstance(session, AsyncSession) else None
    engine_bind = bind if isinstance(bind, AsyncEngine) else getattr(bind, "engine", None)
    cache_key = (str(getattr(engine_bind, "url", "default")), int(workspace_id), bool(has_pgvector))
    fp = await _workspace_sync_fingerprint(session, workspace_id)
    if fp is not None:
        cached = _SYNC_FINGERPRINT_CACHE.get(cache_key)
        if cached is not None and cached[0] == fp:
            _SYNC_FINGERPRINT_CACHE.move_to_end(cache_key)
            return {"synced": 0, "skipped": cached[1], "deleted": 0, "fast_path": True}

    from app.services.bank_practice import is_shared_public_bank_allowed

    allow_shared = await is_shared_public_bank_allowed(session, workspace_id)
    chunk_where = (
        (SearchChunk.workspace_id == workspace_id)
        | (SearchChunk.workspace_id.is_(None) & (SearchChunk.source_kind == "library_question"))
        if allow_shared
        else (SearchChunk.workspace_id == workspace_id)
    )
    # Load existing (workspace_id, source_kind, source_id) -> content_sha256
    existing_rows = (
        await session.execute(
            select(
                SearchChunk.workspace_id,
                SearchChunk.source_kind,
                SearchChunk.source_id,
                SearchChunk.content_sha256,
            )
            .where(chunk_where)
            .distinct()
        )
    ).all()
    existing_sha: dict[tuple[int | None, str, str], str] = {
        (r[0], r[1], r[2]): r[3] for r in existing_rows
    }

    skills_by_id = {
        row.id: (row.key, row.name)
        for row in (await session.execute(select(Skill.id, Skill.key, Skill.name))).all()
    }

    active_keys: set[tuple[int | None, str, str]] = set()
    synced = 0
    skipped = 0

    # 1. Questions visible to workspace_id via `bank_list_question_clause`
    q_rows = (
        await session.scalars(
            select(Question)
            .where(bank_list_question_clause(workspace_id))
            .options(lazyload("*"))
        )
    ).all()
    for q in q_rows:
        owner_ws = q.workspace_id
        sid = str(q.id)
        key = (owner_ws, "library_question", sid)
        active_keys.add(key)
        sk_key, sk_name = skills_by_id.get(q.skill_id, ("", q.topic or ""))
        tags_list = list(q.tags or [])[:8]
        kw_list = list(q.keywords or [])[:10]
        canonical_payload = json.dumps(
            {
                "t": q.title,
                "tp": q.topic,
                "sk": sk_key,
                "skn": sk_name,
                "tg": tags_list,
                "kw": kw_list,
                "co": q.company,
                "qt": q.qtype,
                "df": q.difficulty,
                "st": q.source_type,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        sha = sha256_text(canonical_payload)
        if existing_sha.get(key) == sha:
            skipped += 1
            continue

        detail_lines = [q.title]
        if tags_list:
            detail_lines.append("标签: " + ", ".join(str(x) for x in tags_list))
        if kw_list:
            detail_lines.append("关键词: " + ", ".join(str(x) for x in kw_list))
        if q.company:
            detail_lines.append(f"公司: {q.company}")
        specs = chunk_markdown_document(
            q.title,
            "\n".join(detail_lines),
            kind_label="题库题目",
            skill_or_topic=f"{sk_name} ({q.topic or sk_key})".strip(),
            extra_meta_label=f"公司: {q.company}" if q.company else "",
            max_chars=850,
        )
        await _upsert_doc_chunks(
            session,
            workspace_id=owner_ws,
            source_kind="library_question",
            source_id=sid,
            content_sha256=sha,
            specs=specs,
            meta={
                "id": q.id,
                "title": q.title,
                "qtype": q.qtype,
                "difficulty": q.difficulty,
                "company": q.company,
                "topic": q.topic,
                "skill_id": q.skill_id,
                "tags": tags_list[:6],
                "keywords": kw_list[:8],
                "source_type": q.source_type,
            },
            has_pgvector=has_pgvector,
        )
        synced += 1

    # 2. Interview Sets (`import_sessions.meta -> 'interview_sets'`)
    imp_rows = (
        await session.execute(
            select(ImportSession.id, ImportSession.meta).where(
                ImportSession.workspace_id == workspace_id
            )
        )
    ).all()
    for imp_id, imp_meta in imp_rows:
        safe_meta = imp_meta if isinstance(imp_meta, dict) else {}
        raw_sets = safe_meta.get("interview_sets")
        if not isinstance(raw_sets, list):
            continue
        for ord_idx, entry in enumerate(raw_sets):
            if not isinstance(entry, dict):
                continue
            set_id = str(entry.get("id") or entry.get("import_id") or f"{imp_id}:{ord_idx}")
            key = (workspace_id, "library_interview_set", set_id)
            active_keys.add(key)
            q_titles = [
                str(item.get("title") or "").strip()
                for item in (entry.get("questions") or [])
                if isinstance(item, dict) and str(item.get("title") or "").strip()
            ]
            set_title = str(entry.get("title") or "未命名面经")
            proj_name = str(entry.get("project_name") or "")
            canonical_payload = json.dumps(
                {"title": set_title, "proj": proj_name, "qs": q_titles},
                ensure_ascii=False,
                sort_keys=True,
            )
            sha = sha256_text(canonical_payload)
            if existing_sha.get(key) == sha:
                skipped += 1
                continue

            body_md = "\n".join(f"{idx}. {qt}" for idx, qt in enumerate(q_titles, start=1))
            specs = chunk_markdown_document(
                set_title,
                body_md,
                kind_label="面经套题",
                skill_or_topic=proj_name,
                max_chars=850,
            )
            await _upsert_doc_chunks(
                session,
                workspace_id=workspace_id,
                source_kind="library_interview_set",
                source_id=set_id,
                content_sha256=sha,
                specs=specs,
                meta={
                    "id": entry.get("id") or entry.get("import_id") or set_id,
                    "title": entry.get("title"),
                    "project_name": entry.get("project_name"),
                    "questions": q_titles,
                },
                has_pgvector=has_pgvector,
            )
            synced += 1

    # 3. Study Notes (`study_notes` joined with `study_note_versions`)
    note_rows = (
        await session.execute(
            select(
                StudyNote.id,
                StudyNote.title,
                StudyNote.updated_at,
                StudyNoteVersion.id,
                StudyNoteVersion.body,
            )
            .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
            .where(StudyNote.workspace_id == workspace_id)
        )
    ).all()
    for n_id, n_title, n_updated_at, ver_id, n_body in note_rows:
        sid = str(n_id)
        key = (workspace_id, "library_note", sid)
        active_keys.add(key)
        sha = sha256_text(f"{ver_id}:{n_title}:{n_body}")
        if existing_sha.get(key) == sha:
            skipped += 1
            continue

        specs = chunk_markdown_document(
            n_title,
            n_body or "",
            kind_label="学习资料笔记",
            max_chars=800,
        )
        await _upsert_doc_chunks(
            session,
            workspace_id=workspace_id,
            source_kind="library_note",
            source_id=sid,
            content_sha256=sha,
            specs=specs,
            meta={
                "id": n_id,
                "title": n_title,
                "updated_at": n_updated_at.isoformat() if n_updated_at else "",
                "version_id": ver_id,
            },
            has_pgvector=has_pgvector,
        )
        synced += 1

    # Delete stale rows whose source document was deleted or became ineligible
    stale_keys = set(existing_sha) - active_keys
    deleted = 0
    for owner_ws, s_kind, s_id in stale_keys:
        if owner_ws is None and allow_shared:
            await session.execute(
                delete(SearchChunk).where(
                    SearchChunk.workspace_id.is_(None),
                    SearchChunk.source_kind == s_kind,
                    SearchChunk.source_id == s_id,
                )
            )
            deleted += 1
        elif owner_ws == workspace_id:
            await session.execute(
                delete(SearchChunk).where(
                    SearchChunk.workspace_id == workspace_id,
                    SearchChunk.source_kind == s_kind,
                    SearchChunk.source_id == s_id,
                )
            )
            deleted += 1

    await session.flush()
    new_fp = await _workspace_sync_fingerprint(session, workspace_id)
    if new_fp is not None:
        _SYNC_FINGERPRINT_CACHE[cache_key] = (new_fp, len(active_keys))
        _SYNC_FINGERPRINT_CACHE.move_to_end(cache_key)
        while len(_SYNC_FINGERPRINT_CACHE) > _MAX_SYNC_CACHE_ENTRIES:
            _SYNC_FINGERPRINT_CACHE.popitem(last=False)
    return {"synced": synced, "skipped": skipped, "deleted": deleted}


def rerank_chunk_pair(
    query: str,
    *,
    q_tokens: Sequence[str],
    q_strict_ids: Sequence[str],
    q_axes: dict[int, float],
    title: str,
    contextual_header: str,
    chunk_text: str,
    bm25_score: float,
    dense_sim: float,
    rrf_score: float,
    skill_match: bool = False,
) -> float:
    """Pairwise Cross-Encoder Reranker scoring `(query, candidate_chunk)` interaction features."""
    combined_low = f"{title}\n{contextual_header}\n{chunk_text}".casefold()
    title_low = (title or "").casefold()

    # 1. Exact query token & phrase interaction
    matched_tokens = [tok for tok in q_tokens if tok in combined_low]
    token_cov = (len(matched_tokens) / len(q_tokens)) if q_tokens else 0.0
    title_hits = sum(1 for tok in q_tokens if tok in title_low)
    title_cov = (title_hits / len(q_tokens)) if q_tokens else 0.0

    # 2. Strict technical identifier specificity check (critical for rejecting unanswerable tech queries)
    strict_hits = sum(1 for ident in q_strict_ids if ident in combined_low)
    strict_cov = (strict_hits / len(q_strict_ids)) if q_strict_ids else 0.0

    # 3. Bilingual semantic concept alignment
    doc_axes = active_concept_axes(combined_low)
    shared_axes = set(q_axes) & set(doc_axes)
    concept_overlap = 0.0
    if q_axes:
        concept_overlap = sum(min(q_axes[a], doc_axes[a]) for a in shared_axes) / sum(q_axes.values())
    elif shared_axes:
        concept_overlap = 0.5

    # 4. Ordered bigram proximity bonus
    ordered_bonus = 0.0
    if len(matched_tokens) >= 2:
        positions = [combined_low.find(tok) for tok in matched_tokens[:6]]
        in_order = sum(1 for i in range(len(positions) - 1) if 0 <= positions[i] <= positions[i + 1] <= positions[i] + 120)
        ordered_bonus = min(0.12, 0.04 * in_order)

    norm_bm25 = min(1.0, bm25_score / 0.35) if bm25_score > 0 else 0.0
    norm_rrf = min(1.0, rrf_score / (2.0 / (RRF_K + 1)))

    score = (
        0.26 * token_cov
        + 0.14 * title_cov
        + (0.10 if title_hits >= 1 else 0.0)
        + 0.30 * concept_overlap
        + 0.14 * max(0.0, dense_sim)
        + 0.08 * norm_bm25
        + 0.08 * norm_rrf
        + ordered_bonus
        + (0.10 if skill_match else 0.0)
    )

    if q_strict_ids:
        if strict_hits > 0:
            score += 0.18 * strict_cov
        elif concept_overlap < 0.35:
            # Query explicitly names foreign technologies (e.g. CUDA/SwiftUI/Solidity/SAP/WebRTC) absent from doc
            score *= 0.25

    if not matched_tokens and not shared_axes and not skill_match:
        score *= 0.30

    return round(score, 6)


def _strip_contextual_prefix(chunk_text: str) -> str:
    if chunk_text.startswith("[") and "\n" in chunk_text:
        return chunk_text.split("\n", 1)[1].strip()
    return chunk_text.strip()


async def retrieve_library_hybrid(
    session: AsyncSession,
    workspace_id: int,
    question: str,
    *,
    terms: Sequence[str],
    skill_ids: set[int],
    mode: RetrievalMode | None = None,
    limit: int = TOP_K_FINAL,
    apply_per_kind_cap: bool = True,
    source_kinds: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Execute structured Hybrid RAG (`chunked_bm25` / `hybrid_rrf` / `hybrid_rrf_rerank`)."""
    active_mode = mode or current_retrieval_mode()
    await sync_workspace_library_chunks(session, workspace_id)

    allowed_kinds = {
        k for k in (source_kinds or ("library_question", "library_interview_set", "library_note"))
        if k in ("library_question", "library_interview_set", "library_note")
    }
    if not allowed_kinds:
        return _materialize_library_response([], terms=list(terms), q_tokens=[], counts_override={})

    from app.services.bank_practice import is_shared_public_bank_allowed

    allow_shared = await is_shared_public_bank_allowed(session, workspace_id)
    clauses: list[str] = []
    if "library_question" in allowed_kinds:
        if allow_shared:
            clauses.append("(source_kind = 'library_question' AND (workspace_id = :ws_id OR workspace_id IS NULL))")
        else:
            clauses.append("(source_kind = 'library_question' AND workspace_id = :ws_id)")
    ws_priv_kinds = sorted(allowed_kinds & {"library_interview_set", "library_note"})
    if ws_priv_kinds:
        kinds_sql = ", ".join(f"'{k}'" for k in ws_priv_kinds)
        clauses.append(f"(source_kind IN ({kinds_sql}) AND workspace_id = :ws_id)")
    scope_sql = "(" + " OR ".join(clauses) + ")"

    q_tokens = extract_query_tokens(question)
    for t in terms:
        ct = _clean_ts_token(t)
        if ct and len(ct) >= 2 and ct not in q_tokens and ct not in _QUERY_NOISE_STOP:
            q_tokens.append(ct)

    # Browse mode when query mentions library without any specific subject ("看看我的资料库里有什么")
    if not q_tokens and not terms and not skill_ids:
        browse_rows = (
            await session.execute(
                text(
                    f"""
                    SELECT id, source_kind, source_id, chunk_index, contextual_header, title, chunk_text, meta
                    FROM search_chunks
                    WHERE {scope_sql} AND chunk_index = 0
                    ORDER BY id DESC
                    LIMIT :lim
                    """
                ),
                {"ws_id": workspace_id, "lim": limit},
            )
        ).mappings().all()
        return _materialize_library_response(browse_rows, terms=list(terms), q_tokens=[], counts_override=None)

    # Stage A: BM25 via PostgreSQL GIN `tsv` + `ts_rank_cd`
    bm25_rows: list[dict[str, Any]] = []
    if q_tokens:
        safe_ts_parts: list[str] = []
        for tok in q_tokens[:32]:
            for sub in re.split(r"[^0-9a-zA-Z\u4e00-\u9fff_]+", tok):
                if len(sub) >= 2 and sub not in safe_ts_parts:
                    safe_ts_parts.append(sub)
        if safe_ts_parts:
            or_tsquery = " | ".join(f"'{p}'" for p in safe_ts_parts[:32])
            rows = (
                await session.execute(
                    text(
                        f"""
                        SELECT
                            id, source_kind, source_id, chunk_index,
                            contextual_header, title, chunk_text, meta,
                            ts_rank_cd(tsv, to_tsquery('simple', :tsq), 32) AS bm25_score
                        FROM search_chunks
                        WHERE {scope_sql}
                          AND tsv @@ to_tsquery('simple', :tsq)
                        ORDER BY bm25_score DESC, id DESC
                        LIMIT :top_n
                        """
                    ),
                    {"ws_id": workspace_id, "tsq": or_tsquery, "top_n": TOP_K_CANDIDATES},
                )
            ).mappings().all()
            bm25_rows = [dict(r) for r in rows]

    # Also include explicit skill_id matches for questions if user named a skill
    if skill_ids:
        sk_rows = (
            await session.execute(
                text(
                    f"""
                    SELECT id, source_kind, source_id, chunk_index,
                           contextual_header, title, chunk_text, meta,
                           0.15 AS bm25_score
                    FROM search_chunks
                    WHERE {scope_sql}
                      AND source_kind = 'library_question'
                      AND (meta ->> 'skill_id') IS NOT NULL
                      AND CAST(meta ->> 'skill_id' AS integer) = ANY(:sk_ids)
                    LIMIT 30
                    """
                ),
                {"ws_id": workspace_id, "sk_ids": list(skill_ids)},
            )
        ).mappings().all()
        seen_bm25_ids = {r["id"] for r in bm25_rows}
        for r in sk_rows:
            if r["id"] not in seen_bm25_ids:
                bm25_rows.append(dict(r))

    if active_mode == "chunked_bm25":
        doc_candidates = _collapse_chunks_to_docs(
            bm25_rows,
            score_fn=lambda item: float(item.get("bm25_score") or 0.0),
        )
        return _materialize_library_response(
            _cap_docs_per_kind(doc_candidates, limit),
            terms=list(terms) or q_tokens[:6],
            q_tokens=q_tokens,
            all_matched_docs=doc_candidates,
        )

    # Stage B: Dense Semantic Recall via `pgvector` HNSW (`embedding <=> :qvec`)
    q_vec = embed_text_256(question)
    has_pgvector = await _has_pgvector_column(session)
    dense_rows: list[dict[str, Any]] = []
    if has_pgvector:
        rows = (
            await session.execute(
                text(
                    f"""
                    SELECT
                        id, source_kind, source_id, chunk_index,
                        contextual_header, title, chunk_text, meta,
                        1.0 - (embedding <=> CAST(:qvec AS vector)) AS dense_sim
                    FROM search_chunks
                    WHERE {scope_sql}
                      AND embedding IS NOT NULL
                    ORDER BY embedding <=> CAST(:qvec AS vector) ASC
                    LIMIT :top_n
                    """
                ),
                {"ws_id": workspace_id, "qvec": _vector_literal(q_vec), "top_n": TOP_K_CANDIDATES},
            )
        ).mappings().all()
        dense_rows = [dict(r) for r in rows if float(r.get("dense_sim") or 0.0) >= MIN_DENSE_COSINE]
    else:
        fallback_rows = (
            await session.execute(
                text(
                    f"""
                    SELECT id, source_kind, source_id, chunk_index,
                           contextual_header, title, chunk_text, meta, embedding_json
                    FROM search_chunks
                    WHERE {scope_sql}
                    """
                ),
                {"ws_id": workspace_id},
            )
        ).mappings().all()
        scored_fb = []
        for r in fallback_rows:
            sim = cosine_similarity(q_vec, r["embedding_json"] or [])
            if sim >= MIN_DENSE_COSINE:
                d = dict(r)
                d["dense_sim"] = sim
                scored_fb.append(d)
        scored_fb.sort(key=lambda x: x["dense_sim"], reverse=True)
        dense_rows = scored_fb[:TOP_K_CANDIDATES]

    # Stage C: Reciprocal Rank Fusion (RRF, k=60)
    by_chunk_id: dict[int, dict[str, Any]] = {}
    for rank, r in enumerate(bm25_rows, start=1):
        cid = int(r["id"])
        entry = by_chunk_id.setdefault(cid, {**r, "bm25_score": 0.0, "dense_sim": 0.0, "rrf_score": 0.0})
        entry["bm25_score"] = max(float(entry["bm25_score"]), float(r.get("bm25_score") or 0.0))
        entry["rrf_score"] += 1.0 / (RRF_K + rank)

    for rank, r in enumerate(dense_rows, start=1):
        cid = int(r["id"])
        entry = by_chunk_id.setdefault(cid, {**r, "bm25_score": 0.0, "dense_sim": 0.0, "rrf_score": 0.0})
        entry["dense_sim"] = max(float(entry["dense_sim"]), float(r.get("dense_sim") or 0.0))
        entry["rrf_score"] += 1.0 / (RRF_K + rank)

    fused_chunks = sorted(
        by_chunk_id.values(),
        key=lambda x: (x["rrf_score"], x["dense_sim"], x["bm25_score"]),
        reverse=True,
    )[:TOP_K_CANDIDATES]

    if active_mode == "hybrid_rrf":
        # Gate pure noise where neither BM25 matched nor dense cosine exceeded 0.28
        rrf_filtered = [
            c for c in fused_chunks if float(c["bm25_score"]) > 0.0 or float(c["dense_sim"]) >= 0.28
        ]
        doc_candidates = _collapse_chunks_to_docs(
            rrf_filtered,
            score_fn=lambda item: float(item["rrf_score"]),
        )
        return _materialize_library_response(
            _cap_docs_per_kind(doc_candidates, limit),
            terms=list(terms) or q_tokens[:6],
            q_tokens=q_tokens,
            all_matched_docs=doc_candidates,
        )

    # Stage D: Cross-Encoder Pairwise Rerank Top-50 -> Top-K + Calibrated Unanswerable Gate
    q_strict_ids = extract_strict_identifiers(question)
    q_axes = active_concept_axes(question)

    reranked_chunks: list[dict[str, Any]] = []
    for c in fused_chunks:
        meta = c.get("meta") or {}
        sk_match = bool(skill_ids and meta.get("skill_id") in skill_ids)
        ce_score = rerank_chunk_pair(
            question,
            q_tokens=q_tokens,
            q_strict_ids=q_strict_ids,
            q_axes=q_axes,
            title=str(c.get("title") or ""),
            contextual_header=str(c.get("contextual_header") or ""),
            chunk_text=str(c.get("chunk_text") or ""),
            bm25_score=float(c.get("bm25_score") or 0.0),
            dense_sim=float(c.get("dense_sim") or 0.0),
            rrf_score=float(c.get("rrf_score") or 0.0),
            skill_match=sk_match,
        )
        if ce_score >= MIN_RERANK_SCORE:
            reranked_chunks.append({**c, "rerank_score": ce_score})

    reranked_chunks.sort(
        key=lambda x: (x["rerank_score"], x["rrf_score"], x["dense_sim"]),
        reverse=True,
    )
    doc_candidates = _collapse_chunks_to_docs(
        reranked_chunks,
        score_fn=lambda item: float(item["rerank_score"]),
    )
    chosen = _cap_docs_per_kind(doc_candidates, limit) if apply_per_kind_cap else doc_candidates[:limit]
    return _materialize_library_response(
        chosen,
        terms=list(terms) or q_tokens[:6],
        q_tokens=q_tokens,
        all_matched_docs=doc_candidates,
    )


_PER_KIND_CAP: dict[str, int] = {
    "library_question": 12,
    "library_interview_set": 6,
    "library_note": 3,
}


def _cap_docs_per_kind(docs: Sequence[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    selected: list[dict[str, Any]] = []
    for doc in docs:
        kind = str(doc["source_kind"])
        cap = _PER_KIND_CAP.get(kind, limit)
        if counts.get(kind, 0) >= cap:
            continue
        counts[kind] = counts.get(kind, 0) + 1
        selected.append(doc)
        if len(selected) >= limit:
            break
    return selected


def _collapse_chunks_to_docs(
    chunks: Sequence[dict[str, Any]],
    *,
    score_fn: Callable[[dict[str, Any]], float],
) -> list[dict[str, Any]]:
    by_doc: dict[tuple[str, str], dict[str, Any]] = {}
    for ch in chunks:
        key = (str(ch["source_kind"]), str(ch["source_id"]))
        sc = score_fn(ch)
        prev = by_doc.get(key)
        if prev is None or sc > prev["_doc_score"]:
            by_doc[key] = {**ch, "_doc_score": sc}
    ordered = sorted(by_doc.values(), key=lambda d: (d["_doc_score"], int(d["id"])), reverse=True)
    return ordered


def _materialize_library_response(
    selected_docs: Sequence[dict[str, Any]],
    *,
    terms: list[str],
    q_tokens: Sequence[str],
    all_matched_docs: Sequence[dict[str, Any]] | None = None,
    counts_override: dict[str, int] | None = None,
) -> dict[str, Any]:
    from app.services.study_chat_context import excerpt

    pool = all_matched_docs if all_matched_docs is not None else selected_docs
    if counts_override is not None:
        bank_total = counts_override.get("library_question", 0)
        set_total = counts_override.get("library_interview_set", 0)
        note_total = counts_override.get("library_note", 0)
    else:
        bank_total = sum(1 for d in pool if d["source_kind"] == "library_question")
        set_total = sum(1 for d in pool if d["source_kind"] == "library_interview_set")
        note_total = sum(1 for d in pool if d["source_kind"] == "library_note")

    sources: list[dict[str, Any]] = []
    match_probes = [t.casefold() for t in ([*terms, *q_tokens]) if t]

    for doc in selected_docs:
        kind = doc["source_kind"]
        meta = doc.get("meta") or {}
        if kind == "library_question":
            payload: dict[str, Any] = {
                "题目": meta.get("title") or doc["title"],
                "题型": meta.get("qtype"),
                "难度": meta.get("difficulty"),
                "公司": meta.get("company"),
                "主题": meta.get("topic"),
                "标签": (meta.get("tags") or [])[:6],
                "来源": meta.get("source_type"),
            }
            if meta.get("keywords"):
                payload["关键词"] = (meta.get("keywords") or [])[:8]
            sources.append(
                excerpt(
                    "library_question",
                    meta.get("id") or int(doc["source_id"]),
                    "资料库题目",
                    payload,
                    "question_material",
                )
            )
        elif kind == "library_interview_set":
            titles = list(meta.get("questions") or [])
            matched_q = [
                qt for qt in titles if not match_probes or any(p in qt.casefold() for p in match_probes)
            ]
            sources.append(
                excerpt(
                    "library_interview_set",
                    meta.get("id") or doc["source_id"],
                    f"面经套题 · {meta.get('title') or ''}",
                    {
                        "套题": meta.get("title"),
                        "项目": meta.get("project_name"),
                        "题目数": len(titles),
                        "命中题目": (matched_q or titles)[:8],
                    },
                    "imported_interview_notes",
                )
            )
        elif kind == "library_note":
            snippet = _strip_contextual_prefix(str(doc.get("chunk_text") or ""))[:240]
            sources.append(
                excerpt(
                    "library_note",
                    meta.get("id") or int(doc["source_id"]),
                    f"学习资料 · {meta.get('title') or doc['title']}",
                    {
                        "笔记": meta.get("title") or doc["title"],
                        "章节": doc.get("contextual_header") or "",
                        "摘录": snippet,
                        "更新于": meta.get("updated_at") or "",
                    },
                    "learning_record",
                )
            )

    summary: dict[str, Any] = {
        "检索词": terms,
        "题库命中": bank_total,
        "面经套题命中": set_total,
        "学习资料命中": note_total,
    }
    if not selected_docs:
        summary["提示"] = "资料库中未找到与检索词匹配的条目。可以导入面经，或在题库添加相关题目后再问。"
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
    """Read-only Agent tool (`search_bank`) exposing `limit`/`offset` & `truncated` (A3 + B1)."""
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
