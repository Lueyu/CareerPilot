"""Stage DAG contract schemas, fingerprints, and lossless claim-registry validation."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from codekit.autopilot import claim_registry
from codekit.autopilot.i18n import Locale, saved_language
from codekit.sources import redact_value


def _pkg():
    return sys.modules[__package__]


PIPELINE_VERSION = "project-autopilot-v1"
SAFETY_POLICY_VERSION = "project-source-policy-v3"
SCHEMA_VERSION = 2
MODEL_STAGES = frozenset(
    ("plan_modules", "analyze_module", "cross_module", "explain_section", "extract_candidates", "analyze_change_impact")
)


class StageError(ValueError):
    safe_for_user = True

    def __init__(self, category, message, retry_after=None, request_id=None, usage=None, request_meta=None):
        super().__init__(message)
        self.category, self.retry_after, self.request_id = category, retry_after, request_id
        self.usage, self.request_meta = usage, request_meta


def _attach_request(error, usage, meta):
    if error.usage is None:
        error.usage = usage
    if error.request_meta is None:
        error.request_meta = meta
    if error.request_id is None:
        error.request_id = (error.request_meta or {}).get("request_id")
    return error


@dataclass
class RuntimeContext:
    workspace_id: int
    project_id: int
    llm_config: dict = field(repr=False)
    credentials: dict = field(repr=False)
    request_timeout: float = 180
    input_chars: int = 80000
    max_source_bytes: int | None = None
    context_tokens: int | None = None
    output_reserve_tokens: int = 8192
    repair_diagnostic: str | None = None
    transport_mode: str = "json"
    stage_timeout: float | None = None
    language: Locale | None = None


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Ref(Strict):
    source_id: str = Field(min_length=1, max_length=120)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


FactType = Literal["CODE_OBSERVED", "INFERRED", "DOC_CLAIM", "UNASSESSED"]


class TechnologyUse(Strict):
    name: str = Field(min_length=1, max_length=120)
    limitations: str = Field(min_length=1, max_length=600)


class Claim(Strict):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=1800)
    kind: FactType
    citations: list[Ref] = Field(max_length=12)
    technology: TechnologyUse | None = None


class Issue(Strict):
    title: str = Field(min_length=1, max_length=200)
    skill_key: Literal["agent", "tools", "memory", "rag", "eval", "backend", "reliability", "deploy"]
    severity: Literal["low", "medium", "high"]
    detail: str = Field(min_length=1, max_length=1800)
    impact: str = Field(min_length=1, max_length=1000)
    recommendation: str = Field(min_length=1, max_length=1000)
    status: Literal["observed", "hypothesis"]
    citations: list[Ref] = Field(min_length=1, max_length=12)
    interview_questions: list[str] = Field(min_length=1, max_length=5)


class PathReason(Strict):
    path: str = Field(min_length=1, max_length=512)
    reason: str = Field(min_length=1, max_length=1000)


class ModuleResponse(Strict):
    claims: list[Claim] = Field(min_length=1, max_length=30)
    issues: list[Issue] = Field(max_length=12)
    dependencies: list[PathReason] = Field(max_length=100)
    dependency_scope_complete: bool
    unknowns: list[str] = Field(max_length=30)
    read_requests: list[PathReason] = Field(max_length=30)


class ModulePlan(Strict):
    name: str = Field(min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=1000)
    paths: list[str] = Field(min_length=1, max_length=100)


class PlanResponse(Strict):
    modules: list[ModulePlan] = Field(min_length=1, max_length=100)


class Explanation(Strict):
    text: str = Field(min_length=1, max_length=3000)
    claim_ids: list[str] = Field(min_length=1, max_length=30)


class CrossResponse(Strict):
    observations: list[Explanation] = Field(max_length=30)
    conflicts: list[Explanation] = Field(max_length=30)
    unknowns: list[str] = Field(max_length=30)


class SectionResponse(Strict):
    paragraphs: list[Explanation] = Field(min_length=1, max_length=10)
    unknowns: list[str] = Field(max_length=30)


class Candidate(Strict):
    fact_key: str = Field(min_length=1, max_length=160)
    kind: Literal["purpose", "architecture", "module", "tradeoff", "risk", "hypothesis"]
    content: str = Field(min_length=1, max_length=2000)
    claim_ids: list[str] = Field(min_length=1, max_length=20)
    fact_type: FactType
    issue_id: str | None = Field(default=None, max_length=40)


class CandidateResponse(Strict):
    candidates: list[Candidate] = Field(max_length=40)


class ImpactResponse(Strict):
    affected_paths: list[str] = Field(max_length=500)
    unknown_dependencies: bool
    reasons: list[PathReason] = Field(max_length=100)


SECTIONS = (
    "overview",
    "features",
    "flow",
    "implementation",
    "architecture",
    "tests_deploy",
    "interview",
    "changes",
    "limitations",
)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _provenance(context, runtime=None):
    return {
        "pipeline_version": PIPELINE_VERSION,
        "prompt_bundle_version": _pkg().PROMPT_BUNDLE_VERSION,
        "schema_version": SCHEMA_VERSION,
        "safety_policy_version": SAFETY_POLICY_VERSION,
        "generation_language": saved_language(context.get("generation_language")),
        "model_config_fingerprint": context.get("model_config_fingerprint"),
        "workspace_id": runtime.workspace_id if runtime else context.get("workspace_id"),
        "project_id": runtime.project_id if runtime else context.get("project_id") or context.get("project", {}).get("id"),
    }


def _matches_provenance(context, original):
    return bool(
        original
        and {**original, "generation_language": saved_language(original.get("generation_language"))} == _provenance(context)
    )


def _read_key(path):
    return "read:" + fingerprint(path)[:24]


def _groups(items, budget, *, max_items=None):
    groups, current, size = [], [], 2
    for item in items:
        amount = len(_json(item)) + 1
        if amount > budget:
            raise StageError("INPUT_TOO_LARGE", "一个阶段资料超过输入预算，需要拆分或调整预算，未截断冒充完整")
        if current and (size + amount > budget or (max_items and len(current) >= max_items)):
            groups.append(current)
            current, size = [], 2
        current.append(item)
        size += amount
    if current:
        groups.append(current)
    return groups


def _manifest_partitions(manifest, budget):
    entries = [e for e in manifest["entries"] if e.get("included")]
    return _groups(entries, max(1000, budget // 3), max_items=80)


def _chunk_sources(read_artifacts):
    return [chunk for value in read_artifacts for chunk in value.get("chunks", [])]


def _claims(artifacts, module_keys):
    return [claim for key in module_keys for claim in artifacts[key]["claims"]]


def _module_specs(artifacts):
    return [(key, m) for key in sorted(artifacts) if key.startswith("plan:") for m in artifacts[key]["modules"]]


def _claim_contract(context, artifacts):
    version = context.get("claim_input_contract") or "legacy"

    def reject():
        raise StageError("CONFIG_CHANGED", "结论输入契约或来源检查点不完整、不一致；原检查点保留，不能发布或重标")

    if version not in ("legacy", claim_registry.CONTRACT_VERSION):
        reject()
    for key, artifact in artifacts.items():
        if key.startswith(("cross:", "section:", "candidate-part:")):
            encoded = key.split(":")[1] == claim_registry.CONTRACT_VERSION
            if (encoded != (version == claim_registry.CONTRACT_VERSION)) or (
                artifact.get("input_contract_version") != (version if encoded else None)
            ):
                reject()
            if encoded:
                try:
                    ids = artifact["claim_input_claim_ids"]
                    available = (
                        artifacts["report"]["report"]["claims"]
                        if key.startswith("candidate-part:")
                        else [c for k, a in artifacts.items() if k.startswith("module:") for c in a["claims"]]
                    )
                    by_id = {c["id"]: c for c in available}
                    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or len(ids) != len(set(ids)):
                        reject()
                    claims = [by_id[i] for i in ids]
                    if key.startswith(("cross:", "section:")) and artifact["claim_ids"] != ids:
                        reject()
                    if artifact.get("claim_input_fingerprint") != fingerprint(claim_registry.encode_claims(claims)):
                        reject()
                except (KeyError, TypeError, ValueError, AttributeError):
                    reject()
    for key in ("report", "candidates"):
        if key not in artifacts:
            continue
        artifact = artifacts[key]
        if version == "legacy":
            if artifact.get("input_contract_version") is not None or artifact.get("source_stage_fingerprints") is not None:
                reject()
            continue
        expected = _aggregate_claim_contract(artifacts, key)
        outputs = [artifact]
        if key == "report":
            outputs += [artifact.get("report", {}), artifact.get("snapshot", {})]
        if any(not isinstance(output, dict) or any(output.get(k) != v for k, v in expected.items()) for output in outputs):
            reject()
    return version


def _aggregate_claim_contract(artifacts, stage):
    prefixes = ("module:", "cross:", "section:") if stage == "report" else ("candidate-part:",)
    fixed = ("resolve", "manifest") if stage == "report" else ()
    return {
        "input_contract_version": claim_registry.CONTRACT_VERSION,
        "source_stage_fingerprints": {
            k: fingerprint(a) for k, a in artifacts.items() if k in fixed or k.startswith(prefixes)
        },
    }


def _claim_material(payload, claims):
    version = payload.get("input_contract_version")
    if version is None:
        return {"claims": claims}
    if version != claim_registry.CONTRACT_VERSION:
        raise StageError("CONFIG_CHANGED", "未知的结论输入契约")
    try:
        material = claim_registry.encode_claims(claims)
    except ValueError:
        raise StageError("INVALID_CITATION", "来源注册表不能无损还原本批结论") from None
    if payload.get("claim_input_fingerprint") != fingerprint(material):
        raise StageError("CONFIG_CHANGED", "本批结论或来源与已冻结输入指纹不一致")
    return material


__all__ = [
    "Candidate",
    "CandidateResponse",
    "Claim",
    "CrossResponse",
    "Explanation",
    "FactType",
    "ImpactResponse",
    "Issue",
    "MODEL_STAGES",
    "ModulePlan",
    "ModuleResponse",
    "PIPELINE_VERSION",
    "PathReason",
    "PlanResponse",
    "Ref",
    "RuntimeContext",
    "SAFETY_POLICY_VERSION",
    "SCHEMA_VERSION",
    "SECTIONS",
    "SectionResponse",
    "StageError",
    "Strict",
    "TechnologyUse",
    "_aggregate_claim_contract",
    "_attach_request",
    "_chunk_sources",
    "_claim_contract",
    "_claim_material",
    "_claims",
    "_groups",
    "_json",
    "_manifest_partitions",
    "_matches_provenance",
    "_module_specs",
    "_provenance",
    "_read_key",
    "claim_registry",
    "fingerprint",
    "redact_value",
]
