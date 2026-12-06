"""跨会话长期记忆治理引擎（C5/A6/C8）：结构化提取、PG HNSW 语义 NLI 演化、三维时间衰减排序与预算上下文装配。"""
from app.ai.memory.long_term import ranking
from app.ai.memory.long_term.budget_assembler import (
    build_memory_context,
    get_user_memory,
    load_eligible_active_memories,
)
from app.ai.memory.long_term.conflict import (
    _IMPORTANCE_BY_TYPE,
    MemoryRanker,
    extract_and_persist_turn_memories,
    persist_extracted_candidates,
    register_memory_ranker,
)
from app.ai.memory.long_term.extractor import (
    MEMORY_EXTRACT_SYSTEM,
    MEMORY_EXTRACT_VERSION,
    ExtractedMemoryFact,
    MemoryExtractionBatch,
    extract_turn_memories_structured,
)
from app.ai.memory.long_term.nli_resolver import (
    MEMORY_NLI_SYSTEM,
    MEMORY_NLI_VERSION,
    MemoryNliVerdict,
    find_similar_active_memories_pgvector,
    resolve_memory_conflict_nli,
)
from app.ai.memory.long_term.ranking import (
    ensure_memory_embeddings,
    query_workspace_memories_pgvector,
    rank_memories_hybrid,
)
from app.ai.memory.long_term.taxonomy import (
    BANK_REVIEW_FEEDBACK_TYPE,
    CHAT_MEMORY_TYPES,
    LEARNING_TYPES,
    PROJECT_TYPES,
    SINGLETON_SLOTS,
    TASK_COMPLETION_TYPE,
    eligible,
    load_review_feedback,
    memory_provenance,
    review_feedback_eligible,
)

__all__ = [
    "BANK_REVIEW_FEEDBACK_TYPE",
    "CHAT_MEMORY_TYPES",
    "ExtractedMemoryFact",
    "LEARNING_TYPES",
    "MEMORY_EXTRACT_SYSTEM",
    "MEMORY_EXTRACT_VERSION",
    "MEMORY_NLI_SYSTEM",
    "MEMORY_NLI_VERSION",
    "MemoryExtractionBatch",
    "MemoryNliVerdict",
    "MemoryRanker",
    "PROJECT_TYPES",
    "SINGLETON_SLOTS",
    "TASK_COMPLETION_TYPE",
    "_IMPORTANCE_BY_TYPE",
    "build_memory_context",
    "eligible",
    "ensure_memory_embeddings",
    "extract_and_persist_turn_memories",
    "extract_turn_memories_structured",
    "find_similar_active_memories_pgvector",
    "get_user_memory",
    "load_eligible_active_memories",
    "load_review_feedback",
    "memory_provenance",
    "persist_extracted_candidates",
    "query_workspace_memories_pgvector",
    "rank_memories_hybrid",
    "ranking",
    "register_memory_ranker",
    "resolve_memory_conflict_nli",
    "review_feedback_eligible",
]
