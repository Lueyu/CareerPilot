"""Versioned runtime prompts for local codekit.autopilot execution."""
from __future__ import annotations

from codekit.autopilot.i18n import Locale, generation_message, with_output_language

PROMPT_BUNDLE_VERSION = "project-autopilot-prompts-v3"


def system_prompt(task: str, language: Locale = "zh-CN") -> str:
    system = generation_message("project.prompt.system", language)
    instruction = generation_message(f"project.prompt.{task}", language)
    return with_output_language(f"{system}\n{instruction}", language)
