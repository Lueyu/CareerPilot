"""前后端共享意图路由契约（`intent_routing_v1.json`）加载器与第一层正则规则匹配（B2）。"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SHARED_SPEC_PATH = Path(__file__).resolve().with_name("intent_routing_v1.json")
INTENT_ROUTER_VERSION = "careerpilot-intent-router-v1.1"
CLARIFICATION_CONFIDENCE_FLOOR = 0.55

AllowedRole = Literal["interviewer", "exam", "coach", "analyst", "resume", "collect"]
AllowedAction = Literal[
    "explain",
    "why",
    "mechanism",
    "diagram",
    "demo",
    "project",
    "improve",
    "interview",
    "critique",
    "jd",
    "simplify",
]
AllowedPanelIntent = Literal[
    "exam",
    "plan",
    "practice",
    "quiz",
    "benchmark",
    "jd",
    "import",
    "questions",
    "flashcard",
    "history",
]

FLASH_INTENT_ROUTER_SYSTEM = """You are CareerPilot's fast intent router for AI engineering interview prep.
Classify the user's message into ONE primary agent `role`, backend `action`, optional `panel_intent`, and calibrated `confidence` in [0.0, 1.0].
- Roles:
  - `exam`: formal timed diagnostic assessment / paper setup (`panel_intent="exam"`).
  - `interviewer`: live interactive mock interview or follow-up grilling (`action="interview"`).
  - `resume`: job description matching (`action="jd"`, `panel_intent="jd"`) or codebase STAR project packaging (`action="project"` / `"improve"`).
  - `analyst`: competency gap benchmark (`panel_intent="benchmark"`) or assessment score trends (`panel_intent="history"`).
  - `collect`: importing/archiving raw interview notes (`panel_intent="import"`) or browsing the question bank (`panel_intent="questions"`).
  - `coach`: technical explanation (`explain`/`why`/`mechanism`/`simplify`/`diagram`/`demo`), answer critique (`critique`), study plan (`panel_intent="plan"`), flashcards (`panel_intent="flashcard"`), or practice (`panel_intent="practice"`/`"quiz"`).
- Set `is_ambiguous=true` ONLY when the utterance lacks a concrete topic/object or explicitly hesitates between two distinct product workflows."""


class FlashIntentClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AllowedRole
    action: AllowedAction
    panel_intent: AllowedPanelIntent | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    is_ambiguous: bool = False
    rationale: str = Field(min_length=1, max_length=200)


@dataclass(frozen=True)
class HybridRouteDecision:
    role: str
    action: str
    panel_intent: str | None
    tier_used: Literal["deterministic_rule", "flash_classifier", "semantic_prototype", "clarification_gate"]
    confidence: float
    needs_clarification: bool
    clarification_options: tuple[str, ...]
    matched_rule_id: str | None
    rationale: str
    alternatives: tuple[dict[str, str], ...]


@lru_cache(maxsize=1)
def load_shared_intent_spec() -> tuple[dict[str, Any], str]:
    raw = SHARED_SPEC_PATH.read_bytes().replace(b"\r\n", b"\n")
    sha = hashlib.sha256(raw).hexdigest()
    spec = json.loads(raw.decode("utf-8"))
    return spec, sha


@lru_cache(maxsize=1)
def _compiled_rules() -> dict[str, Any]:
    spec, _ = load_shared_intent_spec()
    return {
        "intent_rules": [
            (
                r["id"],
                r["panel_intent"],
                r["role"],
                r["backend_action"],
                re.compile(r["pattern"], re.I),
            )
            for r in spec["intent_rules"]
        ],
        "role_rules": [
            (r["id"], r["role"], r["backend_action"], re.compile(r["pattern"], re.I))
            for r in spec["role_rules"]
        ],
        "teaching_action_rules": [
            (r["action"], re.compile(r["pattern"], re.I))
            for r in spec["teaching_action_rules"]
        ],
    }


def teaching_action_shared(explicit_action: str, question: str) -> str:
    """Deterministic action resolver powered by shared `intent_routing_v1.json`."""
    if explicit_action != "explain":
        return explicit_action
    compiled = _compiled_rules()["teaching_action_rules"]
    for selected_action, pattern in compiled:
        if pattern.search(question or ""):
            return selected_action
    return explicit_action


def parse_prompt_shared(raw: str, selected_role: str | None = None) -> dict[str, Any]:
    """Python mirror of frontend `parsePrompt(raw, selected)` for 100% parity verification."""
    trimmed = (raw or "").strip()
    cmd_match = re.match(r"^/([a-z]+)(?:\s+|$)", trimmed, re.I)
    valid_roles = {"interviewer", "exam", "coach", "analyst", "resume", "collect"}
    manual = cmd_match.group(1).lower() if cmd_match and cmd_match.group(1).lower() in valid_roles else None
    content = (trimmed[len(cmd_match.group(0)) :] if (manual and cmd_match) else raw).strip()
    if not content and manual:
        return {"kind": "select", "role": manual, "intent": "exam" if manual == "exam" else None, "manual_role": manual}

    compiled = _compiled_rules()
    matched_intent = None
    matched_role_from_intent = None
    matched_rule_id = None
    for rule_id, p_intent, r_role, _b_action, pat in compiled["intent_rules"]:
        if pat.search(content):
            matched_intent = p_intent
            matched_role_from_intent = r_role
            matched_rule_id = rule_id
            break

    role_from_role_rule = None
    if not manual and not selected_role and not matched_role_from_intent:
        for r_id, r_role, _b_act, pat in compiled["role_rules"]:
            if pat.search(content):
                role_from_role_rule = r_role
                matched_rule_id = r_id
                break

    final_role = manual or selected_role or matched_role_from_intent or role_from_role_rule or "coach"
    action = teaching_action_shared("explain", content)
    return {
        "kind": "message",
        "content": content,
        "role": final_role,
        "intent": matched_intent,
        "action": action,
        "rule_id": matched_rule_id,
        "manual_role": manual,
    }

