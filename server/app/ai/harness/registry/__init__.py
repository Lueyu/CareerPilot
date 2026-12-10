"""Fail-closed capability registries for settings, resources, workflows, skills, visuals, and code bridge."""
from app.ai.harness.registry.bootstrap import (
    HarnessRegistry,
    VisualRegistry,
    ensure_plugins_bootstrapped,
    get_harness_registry,
)
from app.ai.harness.registry.resources import ResourceRegistry
from app.ai.harness.registry.settings import SettingsRegistry
from app.ai.harness.registry.skills import SkillIndexRegistry, parse_skill_markdown
from app.ai.harness.registry.workflows import WorkflowRegistry
from app.ai.packs.registry import PackRegistry

__all__ = [
    "HarnessRegistry",
    "PackRegistry",
    "ResourceRegistry",
    "SettingsRegistry",
    "SkillIndexRegistry",
    "VisualRegistry",
    "WorkflowRegistry",
    "bootstrap",
    "ensure_plugins_bootstrapped",
    "get_harness_registry",
    "parse_skill_markdown",
    "resources",
    "settings",
    "skills",
    "workflows",
]
