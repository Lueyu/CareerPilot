"""Unified Prompt & Tool Schema Registry (D4).

Provides:
- Deterministic canonical SHA-256 hashing for prompts, system messages, and OpenAI tool schemas.
- Single-source-of-truth registration for all 17 production prompt & tool schema bundles,
  with lazy resolution to avoid circular imports at startup.
- Fast cached runtime fingerprint resolution (`resolve_call_fingerprint`) attached to every
  LLM call (`call_meta`, `TraceSpan.detail`, and `AgentMetric`).
- CLI (`python -m app.services.prompt_registry snapshot|diff`) for frozen benchmark manifests
  and eval-gate impact detection (`D1`, `A4`, `auto_quality`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MANIFEST_SCHEMA_VERSION = 1
LOCALES: tuple[str, ...] = ("zh-CN", "en")

_AUTOPILOT_TASKS: tuple[str, ...] = (
    "plan_modules",
    "analyze_module",
    "verify_cross_module",
    "explain_project_section",
    "extract_memory_candidates",
    "analyze_change_impact",
)

_STUDY_CHAT_ACTIONS: tuple[str, ...] = (
    "explain",
    "mechanism",
    "why",
    "example",
    "simplify",
    "critique",
    "project",
    "improve",
    "jd",
    "diagram",
    "demo",
    "interview",
    "interview_question",
)


def _to_plain(obj: Any) -> Any:
    """Recursively convert mappings/sequences into plain JSON-serializable Python structures."""
    if isinstance(obj, Mapping):
        return {str(k): _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_plain(item) for item in obj]
    if isinstance(obj, (set, frozenset)):
        return sorted((_to_plain(item) for item in obj), key=lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False))
    return obj


def canonical_sha256(obj: Any) -> str:
    """Return deterministic SHA-256 hex digest of canonical JSON."""
    payload = json.dumps(_to_plain(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _extract_system_contents(messages: Sequence[Mapping[str, Any]] | None) -> list[str]:
    if not messages:
        return []
    out: list[str] = []
    for item in messages:
        if not isinstance(item, Mapping):
            continue
        if item.get("role") == "system":
            content = item.get("content")
            if isinstance(content, str):
                out.append(content)
    return out


def messages_system_sha256(messages: Sequence[Mapping[str, Any]] | None) -> str | None:
    """Hash ordered list of `content` strings for all `role == 'system'` messages (None if none)."""
    contents = _extract_system_contents(messages)
    if not contents:
        return None
    return canonical_sha256(contents)


def tools_schema_sha256(tools: Sequence[Mapping[str, Any]] | None) -> str | None:
    """Hash normalized OpenAI `tools` sequence (None if empty/None)."""
    if not tools:
        return None
    normalized = [_to_plain(t) for t in tools]
    if not normalized:
        return None
    return canonical_sha256(normalized)


@dataclass(frozen=True)
class PromptBundleSpec:
    bundle_id: str
    bundle_version: str
    category: str
    description: str
    eval_gates: tuple[str, ...]
    resolve_prompts: Callable[[], dict[str, Any]]
    resolve_tools: Callable[[], Sequence[Mapping[str, Any]] | None] | None = None
    match_prefixes: Callable[[], Sequence[str]] | None = None
    match_markers: Callable[[], Sequence[str]] | None = None


@dataclass(frozen=True)
class PromptCallFingerprint:
    bundle_id: str
    bundle_version: str
    prompt_sha256: str | None
    tool_schema_sha256: str | None


@dataclass(frozen=True)
class _RuntimeIndex:
    by_prompt_sha256: dict[str, tuple[str, str]]
    by_tool_sha256: dict[str, tuple[str, str]]
    prefixes: tuple[tuple[str, str, str], ...]
    markers: tuple[tuple[str, str, str], ...]


class PromptRegistry:
    """Registry of production prompt & tool schema bundles with cached fingerprint index."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._specs: dict[str, PromptBundleSpec] = {}
        self._by_version: dict[str, PromptBundleSpec] = {}
        self._index: _RuntimeIndex | None = None

    def register(self, spec: PromptBundleSpec) -> PromptBundleSpec:
        with self._lock:
            if spec.bundle_id in self._specs:
                raise ValueError(f"Duplicate bundle_id: {spec.bundle_id}")
            if spec.bundle_version in self._by_version:
                raise ValueError(f"Duplicate bundle_version: {spec.bundle_version}")
            self._specs[spec.bundle_id] = spec
            self._by_version[spec.bundle_version] = spec
            self._index = None
            return spec

    def get(self, key: str) -> PromptBundleSpec | None:
        with self._lock:
            return self._specs.get(key) or self._by_version.get(key)

    def list_specs(self) -> list[PromptBundleSpec]:
        with self._lock:
            return [self._specs[k] for k in sorted(self._specs)]

    def invalidate_cache(self) -> None:
        with self._lock:
            self._index = None

    def _build_index(self) -> _RuntimeIndex:
        with self._lock:
            if self._index is not None:
                return self._index

            by_prompt_sha256: dict[str, tuple[str, str]] = {}
            by_tool_sha256: dict[str, tuple[str, str]] = {}
            prefixes: list[tuple[str, str, str]] = []
            markers: list[tuple[str, str, str]] = []

            for spec in self.list_specs():
                identity = (spec.bundle_id, spec.bundle_version)
                prompts = spec.resolve_prompts()
                for val in prompts.values():
                    if isinstance(val, str) and val:
                        h = canonical_sha256([val])
                        by_prompt_sha256.setdefault(h, identity)
                if spec.resolve_tools is not None:
                    tools = spec.resolve_tools()
                    t_hash = tools_schema_sha256(tools)
                    if t_hash is not None:
                        by_tool_sha256.setdefault(t_hash, identity)
                if spec.match_prefixes is not None:
                    for pfx in spec.match_prefixes():
                        if isinstance(pfx, str) and pfx:
                            prefixes.append((pfx, spec.bundle_id, spec.bundle_version))
                if spec.match_markers is not None:
                    for mrk in spec.match_markers():
                        if isinstance(mrk, str) and mrk:
                            markers.append((mrk, spec.bundle_id, spec.bundle_version))

            # Longest prefix / marker wins for deterministic disambiguation.
            prefixes.sort(key=lambda item: (-len(item[0]), item[1]))
            markers.sort(key=lambda item: (-len(item[0]), item[1]))

            self._index = _RuntimeIndex(
                by_prompt_sha256=by_prompt_sha256,
                by_tool_sha256=by_tool_sha256,
                prefixes=tuple(prefixes),
                markers=tuple(markers),
            )
            return self._index

    def resolve_bundle_snapshot(self, spec: PromptBundleSpec) -> dict[str, Any]:
        prompts = spec.resolve_prompts()
        prompt_hashes = {key: canonical_sha256(prompts[key]) for key in sorted(prompts)}
        tools = spec.resolve_tools() if spec.resolve_tools is not None else None
        tool_hash = tools_schema_sha256(tools)
        bundle_sha256 = canonical_sha256(
            {
                "prompt_hashes": prompt_hashes,
                "tool_schema_sha256": tool_hash,
            }
        )
        return {
            "bundle_id": spec.bundle_id,
            "bundle_version": spec.bundle_version,
            "category": spec.category,
            "description": spec.description,
            "eval_gates": list(spec.eval_gates),
            "bundle_sha256": bundle_sha256,
            "prompt_hashes": prompt_hashes,
            "tool_schema_sha256": tool_hash,
        }

    def snapshot(self) -> dict[str, Any]:
        bundles = [self.resolve_bundle_snapshot(spec) for spec in self.list_specs()]
        return {
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "bundle_count": len(bundles),
            "manifest_sha256": canonical_sha256(bundles),
            "bundles": bundles,
        }

    def resolve_call_fingerprint(
        self,
        messages: Sequence[Mapping[str, Any]] | None,
        tools: Sequence[Mapping[str, Any]] | None = None,
        *,
        explicit_bundle: str | None = None,
        span_name: str | None = None,
    ) -> PromptCallFingerprint:
        del span_name  # Reserved for future span-level diagnostics without guessing bundle identity.
        prompt_sha256 = messages_system_sha256(messages)
        tool_sha256 = tools_schema_sha256(tools)

        # 1. Explicit caller bundle override (by bundle_id or bundle_version).
        if isinstance(explicit_bundle, str) and explicit_bundle.strip():
            clean = explicit_bundle.strip()
            spec = self.get(clean)
            if spec is not None:
                return PromptCallFingerprint(spec.bundle_id, spec.bundle_version, prompt_sha256, tool_sha256)
            return PromptCallFingerprint(clean, clean, prompt_sha256, tool_sha256)

        idx = self._build_index()

        # 2. Exact system prompt SHA-256 match (whole list or individual system messages).
        if prompt_sha256 is not None:
            matched = idx.by_prompt_sha256.get(prompt_sha256)
            if matched is not None:
                return PromptCallFingerprint(matched[0], matched[1], prompt_sha256, tool_sha256)
            system_texts = _extract_system_contents(messages)
            if len(system_texts) > 1:
                for text in system_texts:
                    matched = idx.by_prompt_sha256.get(canonical_sha256([text]))
                    if matched is not None:
                        return PromptCallFingerprint(matched[0], matched[1], prompt_sha256, tool_sha256)

            # 2b. Prefix & marker matching for dynamic composite system prompts.
            joined = "\n".join(system_texts)
            for pfx, bid, bver in idx.prefixes:
                if joined.startswith(pfx) or any(text.startswith(pfx) for text in system_texts):
                    return PromptCallFingerprint(bid, bver, prompt_sha256, tool_sha256)
            for mrk, bid, bver in idx.markers:
                if mrk in joined:
                    return PromptCallFingerprint(bid, bver, prompt_sha256, tool_sha256)

        # 3. Registered tool schema SHA-256 match.
        if tool_sha256 is not None:
            matched_tool = idx.by_tool_sha256.get(tool_sha256)
            if matched_tool is not None:
                return PromptCallFingerprint(matched_tool[0], matched_tool[1], prompt_sha256, tool_sha256)

        # 4. Fallback for unregistered / ad-hoc prompts.
        return PromptCallFingerprint("unregistered", "unregistered", prompt_sha256, tool_sha256)


# --------------------------------------------------------------------------- #
# Lazy resolvers for all 17 production prompt & tool schema bundles           #
# --------------------------------------------------------------------------- #


def _generation_catalog(locale: str) -> dict[str, str]:
    from app.generation_i18n import _catalog

    return _catalog(locale)  # type: ignore[arg-type]


def _with_lang_variants(raw_prompt: str, *, key_prefix: str = "") -> dict[str, str]:
    from app.generation_i18n import with_output_language

    prefix = f"{key_prefix}:" if key_prefix else ""
    out: dict[str, str] = {f"{prefix}raw": raw_prompt}
    for lang in LOCALES:
        out[f"{prefix}{lang}"] = with_output_language(raw_prompt, lang)  # type: ignore[arg-type]
    return out


# 1. study_chat.system
def _resolve_study_chat_prompts() -> dict[str, Any]:
    from app.i18n import message
    from app.services.study_teaching import teaching_prompt

    out: dict[str, Any] = {}
    for lang in LOCALES:
        cat = _generation_catalog(lang)
        for key, value in sorted(cat.items()):
            if key.startswith("study_chat."):
                out[f"{lang}:{key}"] = value
        for key in ("blocks.instructions", "blocks.proactive", "blocks.text_only"):
            out[f"{lang}:{key}"] = message(key, lang)  # type: ignore[arg-type]
        for action in _STUDY_CHAT_ACTIONS:
            out[f"{lang}:teaching.{action}"] = teaching_prompt(action, lang)  # type: ignore[arg-type]
    return out


def _study_chat_prefixes() -> list[str]:
    from app.services.study_teaching import teaching_prompt

    prefixes: list[str] = []
    for lang in LOCALES:
        for action in _STUDY_CHAT_ACTIONS:
            prefixes.append(teaching_prompt(action, lang))  # type: ignore[arg-type]
    return prefixes


def _study_chat_markers() -> list[str]:
    from app.generation_i18n import generation_message

    return [generation_message("study_chat.context_contract", lang) for lang in LOCALES]  # type: ignore[arg-type]


# 2. study_chat.visual_tools
def _resolve_visual_tools_prompts() -> dict[str, Any]:
    from app.services.study_teaching_tools import visual_tools_prompt

    return {lang: visual_tools_prompt(lang) for lang in LOCALES}  # type: ignore[arg-type]


def _resolve_visual_tools() -> Sequence[Mapping[str, Any]]:
    from app.services.study_teaching_tools import TEACHING_VISUAL_TOOLS

    return TEACHING_VISUAL_TOOLS


# 2b. study_chat.agent_tools
def _resolve_agent_tools_prompts() -> dict[str, Any]:
    from app.services.agent_tools import agent_tools_prompt

    return {lang: agent_tools_prompt(lang) for lang in LOCALES}  # type: ignore[arg-type]


def _resolve_agent_tools() -> Sequence[Mapping[str, Any]]:
    from app.services.agent_tools import get_study_chat_native_tools

    return get_study_chat_native_tools()


# 2c. study_chat.intent_router
def _resolve_intent_router_prompts() -> dict[str, Any]:
    from app.services.intent_router import (
        FLASH_INTENT_ROUTER_SYSTEM,
        FlashIntentClassification,
        load_shared_intent_spec,
    )

    spec, _ = load_shared_intent_spec()
    return {
        "flash_system": FLASH_INTENT_ROUTER_SYSTEM,
        "output_schema": FlashIntentClassification.model_json_schema(),
        "shared_rules": spec,
    }


# 3. judge.strict
def _resolve_judge_strict_prompts() -> dict[str, Any]:
    from app.services.assessment_rubric import Judgement
    from app.services.llm_judge import STRICT_JUDGE_SYSTEM

    out: dict[str, Any] = _with_lang_variants(STRICT_JUDGE_SYSTEM)
    out["output_schema"] = Judgement.model_json_schema()
    return out


# 4. judge.open_legacy
def _resolve_judge_open_legacy_prompts() -> dict[str, Any]:
    from app.services.llm_judge import JUDGE_SYSTEM

    return _with_lang_variants(JUDGE_SYSTEM)


# 5. judge.fill_blank_semantic
def _resolve_fill_blank_semantic_prompts() -> dict[str, Any]:
    from app.services.assessment_worker import FILL_BLANK_SEMANTIC_SYSTEM

    return _with_lang_variants(FILL_BLANK_SEMANTIC_SYSTEM)


# 6. project.autopilot
def _resolve_project_autopilot_prompts() -> dict[str, Any]:
    from app.services.project_prompts import system_prompt

    out: dict[str, Any] = {}
    for lang in LOCALES:
        cat = _generation_catalog(lang)
        for key, value in sorted(cat.items()):
            if key.startswith("project.prompt."):
                out[f"{lang}:{key}"] = value
        for task in _AUTOPILOT_TASKS:
            out[f"{lang}:task:{task}"] = system_prompt(task, lang)  # type: ignore[arg-type]
    return out


def _project_autopilot_prefixes() -> list[str]:
    from app.generation_i18n import generation_message

    return [generation_message("project.prompt.system", lang) for lang in LOCALES]  # type: ignore[arg-type]


# 7. project.deep_analysis
def _resolve_project_deep_prompts() -> dict[str, Any]:
    from app.generation_i18n import generation_message, with_output_language
    from app.services.project_deep_analysis import MAX_FOLLOWUP_FILES, MAX_INITIAL_FILES

    out: dict[str, Any] = {}
    for lang in LOCALES:
        cat = _generation_catalog(lang)
        for key, value in sorted(cat.items()):
            if key.startswith("project.deep."):
                out[f"{lang}:{key}"] = value
        base = generation_message("project.deep.system", lang)  # type: ignore[arg-type]
        stages = {
            "select_files": generation_message("project.deep.select_files", lang).format(limit=MAX_INITIAL_FILES),  # type: ignore[arg-type]
            "followup_files": generation_message("project.deep.followup_files", lang).format(limit=MAX_FOLLOWUP_FILES),  # type: ignore[arg-type]
            "review_modules": generation_message("project.deep.review_modules", lang),  # type: ignore[arg-type]
            "final_report": generation_message("project.deep.final_report", lang),  # type: ignore[arg-type]
        }
        for stage, instr in stages.items():
            out[f"{lang}:stage:{stage}"] = with_output_language(f"{base}\n{instr}", lang)  # type: ignore[arg-type]
    return out


def _project_deep_prefixes() -> list[str]:
    from app.generation_i18n import generation_message

    return [generation_message("project.deep.system", lang) for lang in LOCALES]  # type: ignore[arg-type]


# 8. exam.live_generation
def _resolve_exam_live_prompts() -> dict[str, Any]:
    from app.services.interview_exam import LIVE_EXAM_SYSTEM_PROMPT

    return _with_lang_variants(LIVE_EXAM_SYSTEM_PROMPT)


def _exam_live_prefixes() -> list[str]:
    from app.services.interview_exam import LIVE_EXAM_SYSTEM_PROMPT

    return [LIVE_EXAM_SYSTEM_PROMPT]


# 9. exam.deep_diagnosis
def _resolve_exam_deep_diag_prompts() -> dict[str, Any]:
    from app.api.v1.exams import DEEP_DIAG_FIX, DEEP_DIAG_SYSTEM

    out: dict[str, Any] = {}
    out.update(_with_lang_variants(DEEP_DIAG_SYSTEM, key_prefix="system"))
    out.update(_with_lang_variants(DEEP_DIAG_FIX, key_prefix="fix"))
    return out


# 10. question.draft_generation
def _resolve_question_draft_prompts() -> dict[str, Any]:
    from app.services.question_generation import QUESTION_DRAFT_SYSTEM

    out: dict[str, Any] = _with_lang_variants(QUESTION_DRAFT_SYSTEM, key_prefix="system")
    for lang in LOCALES:
        cat = _generation_catalog(lang)
        for key, value in sorted(cat.items()):
            if key.startswith("draft."):
                out[f"{lang}:{key}"] = value
    return out


# 11. answer.reference_gen
def _resolve_answer_reference_prompts() -> dict[str, Any]:
    from app.services.answer_gen import LLM_SYSTEM
    from app.services.untrusted_source import SOURCE_AUTHORITY_CONTRACT

    base = LLM_SYSTEM + "\n" + SOURCE_AUTHORITY_CONTRACT
    out: dict[str, Any] = {"raw": LLM_SYSTEM}
    out.update(_with_lang_variants(base, key_prefix="contract"))
    return out


def _answer_reference_prefixes() -> list[str]:
    from app.services.answer_gen import LLM_SYSTEM
    from app.services.untrusted_source import SOURCE_AUTHORITY_CONTRACT

    return [LLM_SYSTEM + "\n" + SOURCE_AUTHORITY_CONTRACT]


# 12. podcast.episode
def _resolve_podcast_prompts() -> dict[str, Any]:
    from app.services.podcast_content import _LANGUAGE_INSTRUCTIONS, _PROMPT

    out: dict[str, Any] = {"base": _PROMPT}
    for lang, instr in sorted(_LANGUAGE_INSTRUCTIONS.items()):
        out[f"lang:{lang}"] = instr
        out[f"full:{lang}"] = _PROMPT + "\n\n" + instr
    return out


def _podcast_prefixes() -> list[str]:
    from app.services.podcast_content import _PROMPT

    return [_PROMPT]


# 13. teaching.coach
def _resolve_teaching_coach_prompts() -> dict[str, Any]:
    from app.services.teaching import HELP_SYSTEM, TEACH_SYSTEM

    out: dict[str, Any] = {}
    out.update(_with_lang_variants(TEACH_SYSTEM, key_prefix="teach"))
    out.update(_with_lang_variants(HELP_SYSTEM, key_prefix="help"))
    return out


# 14. study_notes.summarize
def _resolve_study_notes_prompts() -> dict[str, Any]:
    from app.i18n import message
    from app.services.study_notes import CardBatch, NoteOutput
    from app.services.study_teaching import teaching_prompt

    out: dict[str, Any] = {}
    for lang in LOCALES:
        out[f"note:{lang}"] = (
            teaching_prompt("notes", lang) + "\n" + message("note.schema", lang)  # type: ignore[arg-type]
        )
        out[f"cards:{lang}"] = (
            message("note.cards", lang) + "\n" + message("language", lang)  # type: ignore[arg-type]
        )
    out["note_schema"] = NoteOutput.model_json_schema()
    out["card_schema"] = CardBatch.model_json_schema()
    return out


# 15. interview.rewrite
def _resolve_interview_rewrite_prompts() -> dict[str, Any]:
    from app.services.interview_rewrite import INTERVIEW_REWRITE_SYSTEM

    return _with_lang_variants(INTERVIEW_REWRITE_SYSTEM)


# 16. memory.extract
def _resolve_memory_extract_prompts() -> dict[str, Any]:
    from app.api.v1.memory import MEMORY_EXTRACT_SYSTEM

    return _with_lang_variants(MEMORY_EXTRACT_SYSTEM)


# 17. bank.import_extract
def _resolve_bank_import_extract_prompts() -> dict[str, Any]:
    from app.api.v1.bank import BANK_IMPORT_EXTRACT_SYSTEM

    return _with_lang_variants(BANK_IMPORT_EXTRACT_SYSTEM)


# 18. study_chat.rolling_summary
def _resolve_rolling_summary_prompts() -> dict[str, Any]:
    from app.services.context_memory import ROLLING_SUMMARY_SYSTEM, RollingSummary

    return {
        "system": ROLLING_SUMMARY_SYSTEM,
        "schema": RollingSummary.model_json_schema(),
    }


def _create_default_registry() -> PromptRegistry:
    registry = PromptRegistry()
    specs = (
        PromptBundleSpec(
            bundle_id="study_chat.system",
            bundle_version="study-chat-prompts-v4",
            category="study_chat",
            description="Study chat system instructions, teaching strategies, and context contract.",
            eval_gates=("A4", "auto_quality"),
            resolve_prompts=_resolve_study_chat_prompts,
            match_prefixes=_study_chat_prefixes,
            match_markers=_study_chat_markers,
        ),
        PromptBundleSpec(
            bundle_id="study_chat.visual_tools",
            bundle_version="careerpilot-visual-tools-v4",
            category="tool_schema",
            description="11 declarative visual teaching tool OpenAI function schemas and guidance.",
            eval_gates=("auto_quality",),
            resolve_prompts=_resolve_visual_tools_prompts,
            resolve_tools=_resolve_visual_tools,
        ),
        PromptBundleSpec(
            bundle_id="study_chat.agent_tools",
            bundle_version="careerpilot-agent-tools-v3",
            category="tool_schema",
            description="Study chat native tool suite combining visual cards and bounded ReAct workspace evidence tools.",
            eval_gates=("auto_quality",),
            resolve_prompts=_resolve_agent_tools_prompts,
            resolve_tools=_resolve_agent_tools,
        ),
        PromptBundleSpec(
            bundle_id="study_chat.intent_router",
            bundle_version="careerpilot-intent-router-v1.1",
            category="router",
            description="Three-tier hybrid intent router prompt, output schema, and shared frontend/backend rules.",
            eval_gates=("routing_b2_eval", "auto_quality"),
            resolve_prompts=_resolve_intent_router_prompts,
        ),
        PromptBundleSpec(
            bundle_id="judge.strict",
            bundle_version="judge-prompt-v4",
            category="judge",
            description="Strict rubric-grounded assessment judge prompt (v3 raw & v4 localized) and Judgement schema.",
            eval_gates=("D1",),
            resolve_prompts=_resolve_judge_strict_prompts,
        ),
        PromptBundleSpec(
            bundle_id="judge.open_legacy",
            bundle_version="judge-open-v1",
            category="judge",
            description="Legacy open-ended question LLM judge prompt.",
            eval_gates=("D1",),
            resolve_prompts=_resolve_judge_open_legacy_prompts,
        ),
        PromptBundleSpec(
            bundle_id="judge.fill_blank_semantic",
            bundle_version="judge-fill-blank-v2",
            category="judge",
            description="Fill-in-the-blank semantic equivalence checker prompt.",
            eval_gates=("D1",),
            resolve_prompts=_resolve_fill_blank_semantic_prompts,
        ),
        PromptBundleSpec(
            bundle_id="project.autopilot",
            bundle_version="project-autopilot-prompts-v3",
            category="project",
            description="Recoverable project autopilot multi-stage prompts across locales.",
            eval_gates=("auto_quality",),
            resolve_prompts=_resolve_project_autopilot_prompts,
            match_prefixes=_project_autopilot_prefixes,
        ),
        PromptBundleSpec(
            bundle_id="project.deep_analysis",
            bundle_version="project-deep-prompts-v2",
            category="project",
            description="Project deep source analysis prompts across stages and locales.",
            eval_gates=("auto_quality",),
            resolve_prompts=_resolve_project_deep_prompts,
            match_prefixes=_project_deep_prefixes,
        ),
        PromptBundleSpec(
            bundle_id="exam.live_generation",
            bundle_version="live-exam-prompts-v5",
            category="exam",
            description="Live multi-format AI interview exam paper generation prompt.",
            eval_gates=("D1",),
            resolve_prompts=_resolve_exam_live_prompts,
            match_prefixes=_exam_live_prefixes,
        ),
        PromptBundleSpec(
            bundle_id="exam.deep_diagnosis",
            bundle_version="exam-deep-diag-v1",
            category="exam",
            description="Exam deep diagnosis report and per-question fix prompts.",
            eval_gates=("D1",),
            resolve_prompts=_resolve_exam_deep_diag_prompts,
        ),
        PromptBundleSpec(
            bundle_id="question.draft_generation",
            bundle_version="question-draft-prompts-v2",
            category="question",
            description="Question workshop draft generation system prompt and draft.* locale templates.",
            eval_gates=("A4",),
            resolve_prompts=_resolve_question_draft_prompts,
        ),
        PromptBundleSpec(
            bundle_id="answer.reference_gen",
            bundle_version="answer-gen-prompts-v2",
            category="answer",
            description="Deep interview reference answer generation prompt with source authority contract.",
            eval_gates=("D1",),
            resolve_prompts=_resolve_answer_reference_prompts,
            match_prefixes=_answer_reference_prefixes,
        ),
        PromptBundleSpec(
            bundle_id="podcast.episode",
            bundle_version="podcast-prompts-v2",
            category="podcast",
            description="Commute podcast script generation prompt and language instructions.",
            eval_gates=(),
            resolve_prompts=_resolve_podcast_prompts,
            match_prefixes=_podcast_prefixes,
        ),
        PromptBundleSpec(
            bundle_id="teaching.coach",
            bundle_version="teaching-prompts-v2",
            category="teaching",
            description="Learning task coach teaching and step-help prompts.",
            eval_gates=(),
            resolve_prompts=_resolve_teaching_coach_prompts,
        ),
        PromptBundleSpec(
            bundle_id="study_notes.summarize",
            bundle_version="study-notes-prompts-v2",
            category="study_notes",
            description="Study session note summarization and review card generation prompts.",
            eval_gates=(),
            resolve_prompts=_resolve_study_notes_prompts,
        ),
        PromptBundleSpec(
            bundle_id="interview.rewrite",
            bundle_version="interview-rewrite-prompts-v2",
            category="interview",
            description="Project-grounded interview question rewrite prompt.",
            eval_gates=(),
            resolve_prompts=_resolve_interview_rewrite_prompts,
        ),
        PromptBundleSpec(
            bundle_id="memory.extract",
            bundle_version="memory-extract-prompts-v2",
            category="memory",
            description="Long-term memory candidate extraction prompt from dialogue.",
            eval_gates=(),
            resolve_prompts=_resolve_memory_extract_prompts,
        ),
        PromptBundleSpec(
            bundle_id="bank.import_extract",
            bundle_version="bank-import-extract-v2",
            category="bank",
            description="Interview bank import question extraction prompt.",
            eval_gates=(),
            resolve_prompts=_resolve_bank_import_extract_prompts,
        ),
        PromptBundleSpec(
            bundle_id="study_chat.rolling_summary",
            bundle_version="study-chat-rolling-summary-v1",
            category="study_chat",
            description="C2 structured epoch-chunked Rolling Summary prompt and RollingSummary schema.",
            eval_gates=("auto_quality",),
            resolve_prompts=_resolve_rolling_summary_prompts,
        ),
    )
    for spec in specs:
        registry.register(spec)
    return registry


PROMPT_REGISTRY = _create_default_registry()


def resolve_call_fingerprint(
    messages: Sequence[Mapping[str, Any]] | None,
    tools: Sequence[Mapping[str, Any]] | None = None,
    *,
    explicit_bundle: str | None = None,
    span_name: str | None = None,
) -> PromptCallFingerprint:
    """Resolve runtime prompt & tool schema fingerprint against `PROMPT_REGISTRY`."""
    return PROMPT_REGISTRY.resolve_call_fingerprint(
        messages,
        tools,
        explicit_bundle=explicit_bundle,
        span_name=span_name,
    )


def diff_manifests(base: Mapping[str, Any], head: Mapping[str, Any]) -> dict[str, Any]:
    """Compare two prompt registry manifests and return changed bundles & required eval gates."""
    base_map = {b["bundle_id"]: b for b in base.get("bundles") or []}
    head_map = {b["bundle_id"]: b for b in head.get("bundles") or []}

    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    gates: set[str] = set()

    for bid in sorted(set(head_map) - set(base_map)):
        item = head_map[bid]
        item_gates = list(item.get("eval_gates") or [])
        gates.update(item_gates)
        added.append(
            {
                "bundle_id": bid,
                "bundle_version": item.get("bundle_version"),
                "bundle_sha256": item.get("bundle_sha256"),
                "eval_gates": item_gates,
            }
        )

    for bid in sorted(set(base_map) - set(head_map)):
        item = base_map[bid]
        item_gates = list(item.get("eval_gates") or [])
        gates.update(item_gates)
        removed.append(
            {
                "bundle_id": bid,
                "bundle_version": item.get("bundle_version"),
                "bundle_sha256": item.get("bundle_sha256"),
                "eval_gates": item_gates,
            }
        )

    for bid in sorted(set(base_map) & set(head_map)):
        b_item = base_map[bid]
        h_item = head_map[bid]
        b_prompts = b_item.get("prompt_hashes") or {}
        h_prompts = h_item.get("prompt_hashes") or {}
        b_tool = b_item.get("tool_schema_sha256")
        h_tool = h_item.get("tool_schema_sha256")

        added_keys = sorted(set(h_prompts) - set(b_prompts))
        removed_keys = sorted(set(b_prompts) - set(h_prompts))
        modified_keys = sorted(k for k in (set(b_prompts) & set(h_prompts)) if b_prompts[k] != h_prompts[k])
        changed_prompts = sorted(set(added_keys) | set(removed_keys) | set(modified_keys))
        tool_changed = b_tool != h_tool
        version_changed = b_item.get("bundle_version") != h_item.get("bundle_version")
        sha_changed = b_item.get("bundle_sha256") != h_item.get("bundle_sha256")

        if changed_prompts or tool_changed or version_changed or sha_changed:
            item_gates = sorted(set(b_item.get("eval_gates") or []) | set(h_item.get("eval_gates") or []))
            gates.update(item_gates)
            changed.append(
                {
                    "bundle_id": bid,
                    "base_version": b_item.get("bundle_version"),
                    "head_version": h_item.get("bundle_version"),
                    "base_bundle_sha256": b_item.get("bundle_sha256"),
                    "head_bundle_sha256": h_item.get("bundle_sha256"),
                    "changed_prompts": changed_prompts,
                    "added_prompts": added_keys,
                    "removed_prompts": removed_keys,
                    "tool_schema_changed": tool_changed,
                    "eval_gates": item_gates,
                }
            )

    return {
        "has_changes": bool(added or removed or changed),
        "base_manifest_sha256": base.get("manifest_sha256"),
        "head_manifest_sha256": head.get("manifest_sha256"),
        "added": added,
        "removed": removed,
        "changed": changed,
        "required_eval_gates": sorted(gates),
    }


def _cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.services.prompt_registry",
        description="Snapshot or diff the CareerPilot Prompt & Tool Schema Registry.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    snap_p = sub.add_parser("snapshot", help="Write deterministic JSON manifest of all registered bundles.")
    snap_p.add_argument("--out", type=Path, default=None, help="Optional output file path.")

    diff_p = sub.add_parser("diff", help="Diff base manifest against head manifest or live registry.")
    diff_p.add_argument("--base", type=Path, required=True, help="Base manifest JSON path.")
    diff_p.add_argument("--head", type=Path, default=None, help="Head manifest JSON path (defaults to live registry).")

    args = parser.parse_args(argv)
    if args.command == "snapshot":
        manifest = PROMPT_REGISTRY.snapshot()
        rendered = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(rendered, encoding="utf-8")
            print(
                json.dumps(
                    {
                        "out": str(args.out),
                        "bundle_count": manifest["bundle_count"],
                        "manifest_sha256": manifest["manifest_sha256"],
                    },
                    ensure_ascii=False,
                )
            )
        else:
            sys.stdout.write(rendered)
        return 0

    if args.command == "diff":
        base = json.loads(args.base.read_text(encoding="utf-8"))
        head = json.loads(args.head.read_text(encoding="utf-8")) if args.head is not None else PROMPT_REGISTRY.snapshot()
        result = diff_manifests(base, head)
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(_cli())
