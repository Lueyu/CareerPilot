"""Wave 6 (B9/C8/C9) structured semantic-signal, memory NLI & pinned-facts prompt bundles."""
from __future__ import annotations

from typing import Any

from app.ai.llm.prompts import PromptBundleSpec, PromptRegistry


def _resolve_b9_mock_signal_prompts() -> dict[str, Any]:
    from app.ai.harness.workflow.semantic_signals import (
        MOCK_SEMANTIC_SIGNAL_SYSTEM,
        MockAnswerSemanticSignals,
    )

    return {
        "system": MOCK_SEMANTIC_SIGNAL_SYSTEM,
        "schema": MockAnswerSemanticSignals.model_json_schema(),
    }


def _resolve_c8_memory_extract_prompts() -> dict[str, Any]:
    from app.ai.memory.long_term.extractor import (
        MEMORY_EXTRACT_SYSTEM,
        MemoryExtractionBatch,
    )

    return {
        "system": MEMORY_EXTRACT_SYSTEM,
        "schema": MemoryExtractionBatch.model_json_schema(),
    }


def _resolve_c8_memory_nli_prompts() -> dict[str, Any]:
    from app.ai.memory.long_term.nli_resolver import (
        MEMORY_NLI_SYSTEM,
        MemoryNliVerdict,
    )

    return {
        "system": MEMORY_NLI_SYSTEM,
        "schema": MemoryNliVerdict.model_json_schema(),
    }


def _resolve_c9_pinned_facts_prompts() -> dict[str, Any]:
    from app.ai.memory.short_term.pinned_facts import (
        PINNED_FACTS_EXTRACT_SYSTEM,
        PinnedFactDeltaBatch,
    )

    return {
        "system": PINNED_FACTS_EXTRACT_SYSTEM,
        "schema": PinnedFactDeltaBatch.model_json_schema(),
    }


def register_wave6_prompt_bundles(registry: PromptRegistry) -> None:
    """Register B9/C8/C9 structured prompt bundles into the canonical PromptRegistry."""
    specs = (
        PromptBundleSpec(
            bundle_id="study_chat.mock_semantic_signal_v1",
            bundle_version="b9-v1",
            category="study_chat",
            description="B9 domain-agnostic structured semantic signal extraction for adaptive mock interviews.",
            eval_gates=("B9",),
            resolve_prompts=_resolve_b9_mock_signal_prompts,
        ),
        PromptBundleSpec(
            bundle_id="memory.extract_v2",
            bundle_version="c8-v2",
            category="memory",
            description="C8 async open-domain structured user memory fact extraction.",
            eval_gates=("C8",),
            resolve_prompts=_resolve_c8_memory_extract_prompts,
        ),
        PromptBundleSpec(
            bundle_id="memory.nli_v1",
            bundle_version="c8-nli-v1",
            category="memory",
            description="C8 semantic NLI conflict & supersede resolver over PG HNSW active memory neighbors.",
            eval_gates=("C8",),
            resolve_prompts=_resolve_c8_memory_nli_prompts,
        ),
        PromptBundleSpec(
            bundle_id="study_chat.pinned_facts_extract",
            bundle_version="c9-v2",
            category="study_chat",
            description="C9 structured long-dialogue PinnedFacts delta extraction replacing hardcoded regexes.",
            eval_gates=("C9",),
            resolve_prompts=_resolve_c9_pinned_facts_prompts,
        ),
    )
    for spec in specs:
        registry.register(spec)
