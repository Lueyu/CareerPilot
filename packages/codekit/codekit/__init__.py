"""InterviewBuddy local-first repository indexing, privacy redaction, and ProjectCard toolkit."""
from __future__ import annotations

from codekit.answerability import TARGET_ANSWERABILITY_RATE, TARGET_QUESTION_COUNT, evaluate_answerability, generate_adversarial_questions
from codekit.authorship import analyze_git_authorship
from codekit.cache import DEFAULT_CACHE_MAX_BYTES, CacheManager
from codekit.card_builder import MAX_CARD_BYTES, MAX_EXCERPT_LINES, build_deep_card, build_fast_card, validate_project_card_v1
from codekit.consistency import detect_contradictions
from codekit.coverage import AI_DEFAULT_DIMENSIONS, CONSULTING_DIMENSIONS, assess_coverage
from codekit.indexer import RepoStructuralIndex
from codekit.local_library import LocalLibraryIndex
from codekit.semantic import ALLOWED_ARTIFACT_KINDS, ArtifactSemanticIndex
from codekit.sources import (
    CodeSourceProvider,
    EphemeralUploadProvider,
    LocalRepoSourceProvider,
    classify_path,
    extract_generic_skeleton,
    extract_python_skeleton,
    is_safe_source_path,
    redact_source,
    redact_value,
    visible_nuls,
)

__all__ = [
    "AI_DEFAULT_DIMENSIONS",
    "ALLOWED_ARTIFACT_KINDS",
    "ArtifactSemanticIndex",
    "CONSULTING_DIMENSIONS",
    "CacheManager",
    "CodeSourceProvider",
    "DEFAULT_CACHE_MAX_BYTES",
    "EphemeralUploadProvider",
    "LocalLibraryIndex",
    "LocalRepoSourceProvider",
    "MAX_CARD_BYTES",
    "MAX_EXCERPT_LINES",
    "RepoStructuralIndex",
    "TARGET_ANSWERABILITY_RATE",
    "TARGET_QUESTION_COUNT",
    "analyze_git_authorship",
    "assess_coverage",
    "build_deep_card",
    "build_fast_card",
    "classify_path",
    "detect_contradictions",
    "evaluate_answerability",
    "extract_generic_skeleton",
    "extract_python_skeleton",
    "generate_adversarial_questions",
    "is_safe_source_path",
    "redact_source",
    "redact_value",
    "validate_project_card_v1",
    "visible_nuls",
]
