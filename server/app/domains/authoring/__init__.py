"""Declarative Creation Mode domain package (`AUTHORING_PLUGIN`, validators, and workspace overlays)."""
from __future__ import annotations

from app.domains.authoring.plugin import (
    AUTHORING_PLUGIN,
    clear_authoring_overlays,
    get_workspace_pack_registry,
    get_workspace_skill_registry,
    list_workspace_authored_skill_entries_sync,
    list_workspace_authored_skills,
    overlay_workspace_skills,
    register_authoring_runtime_hooks,
    resolve_workspace_authored_pack_contract,
    resolve_workspace_authored_skill,
)
from app.domains.authoring.validators import (
    AuthoringValidationError,
    validate_declarative_path,
    validate_no_secrets,
    validate_pack_payload,
    validate_profile_doc_payload,
    validate_skill_markdown,
)

__all__ = [
    "AUTHORING_PLUGIN",
    "AuthoringValidationError",
    "clear_authoring_overlays",
    "get_workspace_pack_registry",
    "get_workspace_skill_registry",
    "list_workspace_authored_skill_entries_sync",
    "list_workspace_authored_skills",
    "overlay_workspace_skills",
    "register_authoring_runtime_hooks",
    "resolve_workspace_authored_pack_contract",
    "resolve_workspace_authored_skill",
    "validate_declarative_path",
    "validate_no_secrets",
    "validate_pack_payload",
    "validate_profile_doc_payload",
    "validate_skill_markdown",
]
