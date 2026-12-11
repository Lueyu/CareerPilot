"""Tier-B declarative Domain Pack schema, fail-closed loader, registry, and workspace resolver (ai layer)."""
from app.ai.packs.loader import load_pack_dir, load_packs_from_dir, resolve_packs_root
from app.ai.packs.registry import PackRegistry
from app.ai.packs.resolver import (
    CONSULTING_PACK_ID,
    DEFAULT_PACK_ID,
    industry_key_for_pack,
    pack_id_for_industry,
    resolve_pack_contract,
    resolve_pack_id_for_workspace,
)
from app.ai.packs.schema import (
    LoadedPack,
    PackCompetenciesFile,
    PackCompetencyDomain,
    PackGrillStageSpec,
    PackGrillTree,
    PackManifest,
    PackRubricFile,
    PackRubricSpec,
    PackStarterBankFile,
    PackStarterQuestionSpec,
    PackTrackSpec,
    PackUiCapabilities,
    PackValidationError,
    VALID_TIER_A_TOOL_NAMES,
)

__all__ = [
    "CONSULTING_PACK_ID",
    "DEFAULT_PACK_ID",
    "LoadedPack",
    "PackCompetenciesFile",
    "PackCompetencyDomain",
    "PackGrillStageSpec",
    "PackGrillTree",
    "PackManifest",
    "PackRegistry",
    "PackRubricFile",
    "PackRubricSpec",
    "PackStarterBankFile",
    "PackStarterQuestionSpec",
    "PackTrackSpec",
    "PackUiCapabilities",
    "PackValidationError",
    "VALID_TIER_A_TOOL_NAMES",
    "industry_key_for_pack",
    "load_pack_dir",
    "load_packs_from_dir",
    "pack_id_for_industry",
    "resolve_pack_contract",
    "resolve_pack_id_for_workspace",
    "resolve_packs_root",
]
