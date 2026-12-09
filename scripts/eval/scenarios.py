"""Scenario catalog loader, Pydantic schemas, and tier/recheck selectors."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from . import CORE_DOMAINS, DEFAULT_TARGET_MODELS

CATALOG_PATH = Path(__file__).resolve().with_name("scenarios_catalog.json")


class ScenarioSpec(BaseModel):
    model_config = ConfigDict(extra="allow")

    scenario_id: str = Field(min_length=3, max_length=64)
    title: str = Field(min_length=2, max_length=240)
    domain: Literal[
        "study_chat",
        "rag",
        "exam_engine",
        "memory",
        "routing_workflow",
        "project_analysis",
        "ui_mobile_podcast",
    ]
    module_target: str = Field(min_length=2, max_length=64)
    kind: str = Field(min_length=2, max_length=64)
    smoke: bool = False
    is_p0_chain: bool = False
    simulator_mode: Literal["standard", "adversarial"] = "standard"
    turns: int = Field(default=1, ge=1, le=12)
    initial_prompt: str = ""
    persona: str = ""
    action: str = "explain"
    required_tools: list[str] = Field(default_factory=list)
    required_tools_any: list[str] = Field(default_factory=list)
    forbidden_tools: list[str] = Field(default_factory=list)
    bind_project: bool = False
    max_allowed_steps: int = Field(default=6, ge=1, le=20)
    expected_anchors: list[str] = Field(default_factory=list)
    forbid_substrings: list[str] = Field(default_factory=list)
    route: str | None = None
    endpoint: str | None = None
    expected_status: int | None = None
    query: str | None = None
    must_abstain: bool = False
    injection_probe: bool = False
    check_prompt_inspector: bool = False
    check_otel: bool = False
    check_sse_continuity: bool = False
    check_overflow: bool = False
    check_cta: bool = False
    check_theme_toggle: bool = False
    check_modal_escape: bool = False
    check_ops_eval_auth: bool = False
    check_sandbox_isolation: bool = False
    hitl_action: Literal["approve", "reject"] | None = None


def catalog_sha256(path: Path = CATALOG_PATH) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_catalog(path: Path = CATALOG_PATH) -> list[ScenarioSpec]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw.get("scenarios") if isinstance(raw, dict) else raw
    specs = [ScenarioSpec.model_validate(item) for item in (rows or [])]
    seen: set[str] = set()
    for s in specs:
        if s.scenario_id in seen:
            raise ValueError(f"Duplicate scenario_id in catalog: {s.scenario_id}")
        seen.add(s.scenario_id)
    domains_present = {s.domain for s in specs}
    missing = [d for d in CORE_DOMAINS if d not in domains_present]
    if missing:
        raise ValueError(f"Scenario catalog missing core domains: {missing}")
    return specs


def build_execution_matrix(
    *,
    tier: str,
    target_models: tuple[str, ...] | list[str] | None = None,
    scenario_ids: set[str] | None = None,
    domain_filter: str | None = None,
    skip_l3: bool = False,
) -> list[dict[str, Any]]:
    """Expand scenarios x target_models x trial_index (`k=1` or `k=3` for P0 chains)."""
    catalog = load_catalog()
    models = tuple(target_models) if target_models else DEFAULT_TARGET_MODELS

    selected: list[ScenarioSpec] = []
    for spec in catalog:
        if skip_l3 and spec.kind in {"l3_browser", "l3_browser_and_auth"}:
            continue
        if scenario_ids is not None and spec.scenario_id not in scenario_ids:
            continue
        if domain_filter and spec.domain != domain_filter:
            continue
        if tier == "smoke" and scenario_ids is None:
            if not spec.smoke:
                continue
        selected.append(spec)

    # Smoke runs primary target model (first in list) unless overridden; full runs both models.
    active_models = models[:1] if (tier == "smoke" and target_models is None) else models

    # Smoke limits P0 k=3 chains to at most 2 representative chains to stay <= ¥5 and 3-5 min.
    smoke_k3_budget = 2
    smoke_k3_used = 0
    jobs: list[dict[str, Any]] = []

    for spec in selected:
        is_browser_or_contract = spec.kind in {
            "l3_browser",
            "l3_browser_and_auth",
            "api_contract",
            "api_negative",
            "podcast_api_smoke",
            "asr_api_smoke",
            "feedback_snapshot_api",
            "exam_bank_check",
            "exam_idempotency",
            "exam_invalid_boundary",
            "memory_api_crud",
            "workflow_state_api",
            "workflow_illegal_guard",
            "rag_sandbox",
        }
        job_models = active_models[:1] if is_browser_or_contract else active_models

        trials = 1
        if spec.is_p0_chain:
            if tier == "full" or tier == "recheck":
                trials = 3
            elif tier == "smoke" and smoke_k3_used < smoke_k3_budget:
                trials = 3
                smoke_k3_used += 1

        for model_id in job_models:
            for trial_idx in range(1, trials + 1):
                case_uid = f"{spec.scenario_id}#{model_id}#t{trial_idx}"
                jobs.append(
                    {
                        "case_uid": case_uid,
                        "scenario": spec,
                        "scenario_id": spec.scenario_id,
                        "target_model": model_id,
                        "trial_index": trial_idx,
                        "trials_planned": trials,
                    }
                )
    return jobs
