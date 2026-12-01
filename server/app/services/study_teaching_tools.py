"""11-Tool Agentic Visual Teaching System (W4).

Provides:
- Strict Pydantic v2 schemas for all 11 declarative visual teaching tools
  (zero dynamic JS, zero Mermaid, strict evidence/provenance verification).
- Statically ordered OpenAI function tool definitions (`TEACHING_VISUAL_TOOLS`)
  pinned identically across every turn to preserve LLM KV Prefix Cache hits.
- Dual-path validation: native `tool_calls` AND `study-blocks` v4 JSON fallback,
  with silent Markdown degradation on invalid tool arguments.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.i18n import Locale

TOOL_SCHEMAS_VERSION = "careerpilot-visual-tools-v4"
MAX_VISUAL_BLOCKS = 11

_BLANK_RE = re.compile(r"\{\{\s*blank_(\d+)\s*\}\}")
_DANGEROUS_LATEX_RE = re.compile(
    r"\\(?:href|url|htmlId|htmlClass|htmlStyle|htmlData|includegraphics|include|input|write|openout|catcode|def|gdef|edef|xdef|global|let|futurelet|newcommand|renewcommand|providecommand)\b",
    re.I,
)
_SAFE_LANG_RE = re.compile(r"^[a-zA-Z0-9_+#.-]{1,24}$")

Tone = Literal["accent", "pass", "partial", "gap", "neutral"]
PaletteTone = Literal["accent", "teal", "amber", "rose"]


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"disallowed JSON constant: {value}")


def _reject_bool_int(v: Any) -> int:
    if type(v) is not int:
        raise ValueError("must be an integer (not bool)")
    return v


def _reject_bool_num(v: Any) -> float:
    if type(v) not in (int, float) or not math.isfinite(float(v)) or abs(float(v)) > 1e12:
        raise ValueError("must be a finite number")
    return float(v)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --------------------------------------------------------------------------- #
# 1. render_analogy_card                                                      #
# --------------------------------------------------------------------------- #


class AnalogyCardArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=600)
    core_intuition: str = Field(min_length=1, max_length=500)
    analogy: str = Field(min_length=1, max_length=320)
    takeaway: str = Field(default="", max_length=240)
    tags: list[str] = Field(default_factory=list, max_length=4)

    @field_validator("tags")
    @classmethod
    def _clean_tags(cls, v: list[str]) -> list[str]:
        return [item.strip()[:48] for item in v if isinstance(item, str) and item.strip()][:4]


# --------------------------------------------------------------------------- #
# 2. render_diagram                                                           #
# --------------------------------------------------------------------------- #


class DiagramNodeItem(StrictModel):
    label: str = Field(min_length=1, max_length=72)
    detail: str = Field(default="", max_length=260)
    tone: Tone = "neutral"


class DiagramLayer(StrictModel):
    level: str = Field(min_length=1, max_length=24)
    label: str = Field(min_length=1, max_length=48)
    tone: PaletteTone = "accent"
    nodes: list[DiagramNodeItem] = Field(min_length=1, max_length=6)


class DiagramArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=1200)
    kind: Literal["layered_architecture", "architecture", "flow", "state", "sequence", "decision_tree"]
    basis: Literal["teaching", "project", "proposal"] = "teaching"
    nodes: list[str] = Field(default_factory=list, max_length=12)
    node_details: list[DiagramNodeItem] = Field(default_factory=list, max_length=12)
    layers: list[DiagramLayer] = Field(default_factory=list, max_length=6)
    edges: list[list[Any]] = Field(default_factory=list, max_length=24)
    sources: list[int] = Field(default_factory=list, max_length=16)

    @field_validator("sources", mode="before")
    @classmethod
    def _strict_sources(cls, v: Any) -> Any:
        if not isinstance(v, list):
            raise ValueError("sources must be a list")
        return [_reject_bool_int(item) for item in v]

    @model_validator(mode="after")
    def _validate_structure(self) -> "DiagramArgs":
        if self.kind == "layered_architecture" and self.layers:
            if len(self.layers) < 2:
                raise ValueError("layered_architecture requires at least 2 layers")
            flat_nodes = [n.label for layer in self.layers for n in layer.nodes]
            if not self.nodes:
                self.nodes = flat_nodes[:12]
            elif any(not isinstance(n, str) or not 0 < len(n.strip()) <= 72 for n in self.nodes):
                raise ValueError("invalid node label")
        else:
            if not self.nodes and self.node_details:
                self.nodes = [n.label for n in self.node_details]
            if len(self.nodes) < 2:
                raise ValueError("diagram requires at least 2 nodes")
            if any(not isinstance(n, str) or not 0 < len(n.strip()) <= 72 for n in self.nodes):
                raise ValueError("invalid node label")
            if len(self.edges) < 1:
                raise ValueError("non-layered diagram requires at least 1 edge")

        node_count = len(self.nodes)
        cleaned_edges: list[list[Any]] = []
        for edge in self.edges:
            if not isinstance(edge, list) or len(edge) != 3:
                raise ValueError("edge must be [from_idx, to_idx, label]")
            a = _reject_bool_int(edge[0])
            b = _reject_bool_int(edge[1])
            label = edge[2]
            if not (0 <= a < node_count and 0 <= b < node_count):
                raise ValueError("edge index out of range")
            if not isinstance(label, str) or not 0 < len(label.strip()) <= 100:
                raise ValueError("edge label invalid")
            cleaned_edges.append([a, b, label.strip()])
        self.edges = cleaned_edges
        for ref in self.sources:
            _reject_bool_int(ref)
        return self


# --------------------------------------------------------------------------- #
# 3. render_table                                                             #
# --------------------------------------------------------------------------- #


class TableBadge(StrictModel):
    row: int = Field(ge=0)
    col: int = Field(ge=0)
    tone: Tone = "neutral"

    @field_validator("row", "col", mode="before")
    @classmethod
    def _strict_int(cls, v: Any) -> int:
        return _reject_bool_int(v)


class TableArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=600)
    columns: list[str] = Field(min_length=2, max_length=6)
    rows: list[list[str]] = Field(min_length=1, max_length=12)
    highlight_row: int | None = None
    verdict: str = Field(default="", max_length=320)
    badges: list[TableBadge] = Field(default_factory=list, max_length=24)

    @field_validator("highlight_row", mode="before")
    @classmethod
    def _strict_highlight_row(cls, v: Any) -> int | None:
        if v is None:
            return None
        return _reject_bool_int(v)

    @model_validator(mode="after")
    def _check_matrix(self) -> "TableArgs":
        cols = len(self.columns)
        if any(not c.strip() or len(c.strip()) > 48 for c in self.columns):
            raise ValueError("invalid column header")
        for r in self.rows:
            if len(r) != cols:
                raise ValueError("table row length must match columns")
            if any(len(cell) > 160 for cell in r):
                raise ValueError("table cell too long")
        if self.highlight_row is not None:
            _reject_bool_int(self.highlight_row)
            if not 0 <= self.highlight_row < len(self.rows):
                raise ValueError("highlight_row out of bounds")
        for b in self.badges:
            if not (0 <= b.row < len(self.rows) and 0 <= b.col < cols):
                raise ValueError("badge coordinates out of bounds")
        return self


# --------------------------------------------------------------------------- #
# 4. render_step_stepper                                                      #
# --------------------------------------------------------------------------- #


class StepMetric(StrictModel):
    label: str = Field(min_length=1, max_length=40)
    value: str = Field(min_length=1, max_length=48)
    tone: Tone = "neutral"


class StepItem(StrictModel):
    label: str = Field(min_length=1, max_length=64)
    state_badge: str = Field(default="", max_length=32)
    payload: str = Field(default="", max_length=360)
    metrics: list[StepMetric] = Field(default_factory=list, max_length=4)
    note: str = Field(min_length=1, max_length=320)


class StepStepperArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=600)
    steps: list[StepItem] = Field(min_length=2, max_length=8)


# --------------------------------------------------------------------------- #
# 5. render_interactive_lab                                                   #
# --------------------------------------------------------------------------- #


class LabControl(StrictModel):
    id: str = Field(min_length=1, max_length=32, pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    label: str = Field(min_length=1, max_length=64)
    kind: Literal["segmented", "slider", "toggle", "knob"]
    options: list[str] = Field(default_factory=list, max_length=6)
    min: float | None = None
    max: float | None = None
    step: float | None = None
    unit: str = Field(default="", max_length=16)
    default: str | int | float | bool

    @field_validator("min", "max", "step", mode="before")
    @classmethod
    def _strict_bounds(cls, v: Any) -> float | None:
        if v is None:
            return None
        return _reject_bool_num(v)

    @field_validator("default", mode="before")
    @classmethod
    def _strict_default(cls, v: Any) -> Any:
        if type(v) in (int, float) and (not math.isfinite(float(v)) or abs(float(v)) > 1e12):
            raise ValueError("default must be finite")
        return v

    @model_validator(mode="after")
    def _validate_control(self) -> "LabControl":
        if self.kind == "segmented":
            cleaned_opts = [o.strip() for o in self.options if isinstance(o, str) and 0 < len(o.strip()) <= 64]
            if len(cleaned_opts) != len(self.options) or len(cleaned_opts) < 2:
                raise ValueError("segmented control requires >=2 non-empty options <= 64 chars")
            self.options = cleaned_opts
            if type(self.default) is not str or self.default not in self.options:
                raise ValueError("segmented default must be a string matching options")
        elif self.kind == "toggle":
            if type(self.default) is not bool:
                raise ValueError("toggle default must be bool")
        else:
            if self.min is None or self.max is None:
                raise ValueError("slider/knob requires min and max")
            lo = _reject_bool_num(self.min)
            hi = _reject_bool_num(self.max)
            val = _reject_bool_num(self.default)
            if not lo < hi or not lo <= val <= hi:
                raise ValueError("slider/knob range or default invalid")
            if self.step is not None:
                st = _reject_bool_num(self.step)
                if st <= 0 or st > (hi - lo):
                    raise ValueError("slider/knob step invalid")
        return self


class LabScenario(StrictModel):
    when: dict[str, str | int | float | bool] = Field(default_factory=dict)
    outcome: str = Field(min_length=1, max_length=360)
    metrics: list[StepMetric] = Field(min_length=1, max_length=4)

    @field_validator("when", mode="before")
    @classmethod
    def _validate_when(cls, v: Any) -> Any:
        if not isinstance(v, dict) or len(v) > 8:
            raise ValueError("when must be a bounded dict")
        cleaned: dict[str, Any] = {}
        for k, val in v.items():
            if not isinstance(k, str) or not 0 < len(k.strip()) <= 32:
                raise ValueError("invalid when key")
            if type(val) is bool:
                cleaned[k.strip()] = val
            elif type(val) in (int, float):
                cleaned[k.strip()] = _reject_bool_num(val)
            elif isinstance(val, str) and len(val) <= 64:
                cleaned[k.strip()] = val.strip()
            else:
                raise ValueError("invalid when value")
        return cleaned


class InteractiveLabArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=600)
    preset: Literal["chunk", "retry", "checkpoint", "queue"] | None = None
    controls: list[LabControl] = Field(default_factory=list, max_length=4)
    scenarios: list[LabScenario] = Field(default_factory=list, max_length=24)
    default_outcome: str = Field(default="", max_length=360)
    default_metrics: list[StepMetric] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _check_mode(self) -> "InteractiveLabArgs":
        if self.preset is not None:
            if self.controls or self.scenarios:
                raise ValueError("preset lab cannot mix declarative controls or scenarios")
            return self
        if not self.controls or not self.scenarios:
            raise ValueError("interactive_lab requires either preset or declarative controls + scenarios")
        ids = [c.id for c in self.controls]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate control ids")
        valid_ids = set(ids)
        for sc in self.scenarios:
            if any(k not in valid_ids for k in sc.when):
                raise ValueError("scenario references unknown control id")
        return self


# --------------------------------------------------------------------------- #
# 6. render_code_block                                                        #
# --------------------------------------------------------------------------- #


class CodeLine(StrictModel):
    no: int | None = None
    code: str = Field(max_length=240)
    kind: Literal["context", "add", "del"] = "context"
    annotation: str = Field(default="", max_length=160)

    @field_validator("no", mode="before")
    @classmethod
    def _strict_no(cls, v: Any) -> int | None:
        if v is None:
            return None
        n = _reject_bool_int(v)
        if n < 1 or n > 99999:
            raise ValueError("line number out of bounds")
        return n


class CodeBlockArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=600)
    language: str = Field(default="python", min_length=1, max_length=24)
    mode: Literal["annotated", "diff"] = "annotated"
    lines: list[CodeLine] = Field(min_length=1, max_length=40)
    footnote: str = Field(default="", max_length=280)

    @field_validator("language")
    @classmethod
    def _safe_lang(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not _SAFE_LANG_RE.match(cleaned):
            raise ValueError("invalid language token")
        return cleaned


# --------------------------------------------------------------------------- #
# 7. render_metric_chart                                                      #
# --------------------------------------------------------------------------- #


class MetricPoint(StrictModel):
    label: str = Field(min_length=1, max_length=70)
    value: float
    delta: str = Field(default="", max_length=32)
    tone: Tone = "accent"
    source_ref: int | None = None
    path: list[str | int] = Field(default_factory=list, max_length=6)

    @field_validator("value", mode="before")
    @classmethod
    def _strict_val(cls, v: Any) -> float:
        return _reject_bool_num(v)

    @field_validator("source_ref", mode="before")
    @classmethod
    def _strict_ref(cls, v: Any) -> int | None:
        if v is None:
            return None
        return _reject_bool_int(v)

    @field_validator("path", mode="before")
    @classmethod
    def _strict_path(cls, v: Any) -> Any:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("path must be list")
        cleaned: list[str | int] = []
        for item in v:
            if type(item) is int and item >= 0:
                cleaned.append(item)
            elif isinstance(item, str) and 0 < len(item.strip()) <= 100:
                cleaned.append(item.strip())
            else:
                raise ValueError("invalid metric path segment")
        return cleaned


class MetricChartArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=600)
    data_origin: Literal["observed", "teaching"]
    chart_kind: Literal["bar", "line"] = "bar"
    unit: str = Field(min_length=1, max_length=25)
    points: list[MetricPoint] = Field(min_length=1, max_length=12)
    footnote: str = Field(default="", max_length=280)


# --------------------------------------------------------------------------- #
# 8. render_micro_check                                                       #
# --------------------------------------------------------------------------- #


class MicroBlank(StrictModel):
    label: str = Field(default="", max_length=48)
    accepted_keywords: list[str] = Field(min_length=1, max_length=6)

    @field_validator("accepted_keywords")
    @classmethod
    def _non_empty_kws(cls, v: list[str]) -> list[str]:
        cleaned = [k.strip()[:64] for k in v if isinstance(k, str) and k.strip()]
        if not cleaned:
            raise ValueError("accepted_keywords cannot be empty")
        return cleaned


class MicroCheckArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=400)
    kind: Literal["single_choice", "fill_blank"]
    prompt: str = Field(min_length=1, max_length=600)
    options: list[str] = Field(default_factory=list, max_length=5)
    answer_index: int | None = None
    blanks: list[MicroBlank] = Field(default_factory=list, max_length=4)
    explanation: str = Field(min_length=1, max_length=500)
    retest_topic: str = Field(default="", max_length=120)

    @field_validator("answer_index", mode="before")
    @classmethod
    def _strict_answer_idx(cls, v: Any) -> int | None:
        if v is None:
            return None
        return _reject_bool_int(v)

    @model_validator(mode="after")
    def _check_format(self) -> "MicroCheckArgs":
        if self.kind == "single_choice":
            if len(self.options) < 2 or any(not o.strip() or len(o) > 200 for o in self.options):
                raise ValueError("single_choice requires 2..5 non-empty options")
            if self.answer_index is None or type(self.answer_index) is not int:
                raise ValueError("single_choice requires integer answer_index")
            if not 0 <= self.answer_index < len(self.options):
                raise ValueError("answer_index out of range")
            if self.blanks:
                raise ValueError("single_choice must not include blanks")
        else:
            if not self.blanks:
                raise ValueError("fill_blank requires at least 1 blank")
            placeholders = [int(m.group(1)) for m in _BLANK_RE.finditer(self.prompt)]
            if placeholders and sorted(placeholders) != list(range(len(self.blanks))):
                raise ValueError("blank placeholders must be unique and contiguous from blank_0")
        return self


# --------------------------------------------------------------------------- #
# 9. render_interview_playbook                                                #
# --------------------------------------------------------------------------- #


class PlaybookLayer(StrictModel):
    tag: str = Field(min_length=1, max_length=32)
    content: str = Field(min_length=1, max_length=280)


class PlaybookFollowUp(StrictModel):
    question: str = Field(min_length=1, max_length=200)
    key_point: str = Field(min_length=1, max_length=280)


class InterviewPlaybookArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=400)
    opening_pitch: str = Field(min_length=1, max_length=400)
    answer_layers: list[PlaybookLayer] = Field(min_length=2, max_length=5)
    follow_ups: list[PlaybookFollowUp] = Field(default_factory=list, max_length=4)
    red_flags: list[str] = Field(min_length=1, max_length=4)

    @field_validator("red_flags")
    @classmethod
    def _clean_flags(cls, v: list[str]) -> list[str]:
        cleaned = [item.strip()[:220] for item in v if isinstance(item, str) and item.strip()]
        if not cleaned:
            raise ValueError("red_flags cannot be empty")
        return cleaned


# --------------------------------------------------------------------------- #
# 10. render_formula_breakdown                                                #
# --------------------------------------------------------------------------- #


class FormulaTerm(StrictModel):
    symbol: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=64)
    explanation: str = Field(min_length=1, max_length=240)
    tone: PaletteTone = "accent"


class FormulaBreakdownArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=400)
    latex: str = Field(min_length=1, max_length=600)
    terms: list[FormulaTerm] = Field(min_length=1, max_length=6)
    footnote: str = Field(default="", max_length=240)

    @field_validator("latex")
    @classmethod
    def _safe_latex(cls, v: str) -> str:
        if _DANGEROUS_LATEX_RE.search(v):
            raise ValueError("disallowed LaTeX macro")
        return v


# --------------------------------------------------------------------------- #
# 11. render_mindmap                                                          #
# --------------------------------------------------------------------------- #


class MindmapNode(StrictModel):
    label: str = Field(min_length=1, max_length=64)
    detail: str = Field(default="", max_length=240)


class MindmapBranch(StrictModel):
    label: str = Field(min_length=1, max_length=56)
    detail: str = Field(default="", max_length=240)
    tone: PaletteTone = "accent"
    children: list[MindmapNode] = Field(min_length=1, max_length=6)


class MindmapArgs(StrictModel):
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=500)
    root: MindmapNode
    branches: list[MindmapBranch] = Field(min_length=2, max_length=6)


# --------------------------------------------------------------------------- #
# Static Registry (Fixed Order 1..11 for KV Prefix Cache Stability)           #
# --------------------------------------------------------------------------- #


_TOOL_REGISTRY: tuple[tuple[str, str, str, type[BaseModel]], ...] = (
    (
        "render_analogy_card",
        "analogy_card",
        "Render a compact intuition & real-world analogy card for clarifying a core concept.",
        AnalogyCardArgs,
    ),
    (
        "render_diagram",
        "diagram",
        "Render an interactive SVG architecture, flow, state machine, sequence, or decision tree diagram.",
        DiagramArgs,
    ),
    (
        "render_table",
        "table",
        "Render a structured comparison or trade-off matrix with optional recommended row and status badges.",
        TableArgs,
    ),
    (
        "render_step_stepper",
        "step_stepper",
        "Render a step-by-step interactive execution walkthrough with state snapshots and metrics.",
        StepStepperArgs,
    ),
    (
        "render_interactive_lab",
        "interactive_lab",
        "Render a declarative parameter sandbox (preset or controls + lookup scenarios, zero executable JS).",
        InteractiveLabArgs,
    ),
    (
        "render_code_block",
        "code_block",
        "Render an annotated code walkthrough or side-by-side anti-pattern vs fix diff card.",
        CodeBlockArgs,
    ),
    (
        "render_metric_chart",
        "chart",
        "Render an honest bar or line metric chart with mandatory data_origin ('observed' or 'teaching').",
        MetricChartArgs,
    ),
    (
        "render_micro_check",
        "micro_check",
        "Render a 30-second in-chat self-check (single_choice or fill_blank) linked to independent retest.",
        MicroCheckArgs,
    ),
    (
        "render_interview_playbook",
        "interview_playbook",
        "Render a structured interview answer skeleton (30s pitch, layered points, follow-ups, red flags).",
        InterviewPlaybookArgs,
    ),
    (
        "render_formula_breakdown",
        "formula_breakdown",
        "Render a KaTeX math formula with linked symbol breakdown cards.",
        FormulaBreakdownArgs,
    ),
    (
        "render_mindmap",
        "mindmap",
        "Render a deterministic collapsible horizontal concept mindmap.",
        MindmapArgs,
    ),
)

TOOL_BY_NAME: dict[str, tuple[str, type[BaseModel]]] = {
    name: (block_type, schema) for name, block_type, _desc, schema in _TOOL_REGISTRY
}
TOOL_NAME_BY_TYPE: dict[str, str] = {block_type: name for name, block_type, _desc, _schema in _TOOL_REGISTRY}
V4_BLOCK_TYPES = frozenset(TOOL_NAME_BY_TYPE.keys())


def _build_openai_tools() -> tuple[dict[str, Any], ...]:
    defs: list[dict[str, Any]] = []
    for name, _block_type, description, schema in _TOOL_REGISTRY:
        json_schema = schema.model_json_schema()
        json_schema.pop("title", None)
        defs.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": json_schema,
                },
            }
        )
    return tuple(defs)


# Statically pinned once at import time -> identical prefix bytes across turns.
TEACHING_VISUAL_TOOLS: tuple[dict[str, Any], ...] = _build_openai_tools()


def _verify_project_sources(refs: list[int], sources: list[dict[str, Any]]) -> None:
    if any(not 0 <= i < len(sources) for i in refs):
        raise ValueError("source index out of range")
    has_code = any(
        sources[i].get("kind") in ("project_code", "project_test", "project_caller", "code")
        and not str(sources[i].get("path") or "").lower().endswith((".md", ".rst"))
        for i in refs
    )
    if not has_code:
        raise ValueError("project diagram requires verified code source")


def _verify_observed_metric(point: MetricPoint, sources: list[dict[str, Any]]) -> None:
    if point.source_ref is None or not 0 <= point.source_ref < len(sources) or not point.path:
        raise ValueError("observed metric requires valid source_ref and JSON path")
    raw_text = sources[point.source_ref].get("text")
    if not isinstance(raw_text, str):
        raise ValueError("observed source missing text")
    data: Any = json.loads(raw_text)
    for key in point.path:
        if isinstance(data, dict) and isinstance(key, str):
            data = data[key]
        elif isinstance(data, list) and type(key) is int and 0 <= key < len(data):
            data = data[key]
        else:
            raise ValueError("observed metric path mismatch")
    if type(data) not in (int, float) or float(data) != float(point.value):
        raise ValueError("observed metric value does not match source evidence")


def _to_block(tool_name: str, parsed: BaseModel, sources: list[dict[str, Any]], position: int) -> dict[str, Any]:
    bid = f"b{position + 1}"
    if isinstance(parsed, AnalogyCardArgs):
        return {
            "id": bid,
            "type": "analogy_card",
            "tool": tool_name,
            "layout": "compact",
            "title": parsed.title,
            "summary": parsed.summary,
            "core_intuition": parsed.core_intuition,
            "analogy": parsed.analogy,
            "takeaway": parsed.takeaway,
            "tags": parsed.tags,
        }
    if isinstance(parsed, DiagramArgs):
        if any(not 0 <= i < len(sources) for i in parsed.sources):
            raise ValueError("diagram source index out of range")
        if parsed.basis == "project":
            _verify_project_sources(parsed.sources, sources)
        is_wide = parsed.kind == "layered_architecture" or bool(parsed.layers) or len(parsed.nodes) > 5
        return {
            "id": bid,
            "type": "diagram",
            "tool": tool_name,
            "layout": "wide" if is_wide else "compact",
            "kind": parsed.kind,
            "basis": parsed.basis,
            "title": parsed.title,
            "summary": parsed.summary,
            "nodes": parsed.nodes,
            "node_details": [n.model_dump() for n in parsed.node_details],
            "layers": [layer.model_dump() for layer in parsed.layers],
            "edges": parsed.edges,
            "sources": parsed.sources,
        }
    if isinstance(parsed, TableArgs):
        return {
            "id": bid,
            "type": "table",
            "tool": tool_name,
            "layout": "compact" if len(parsed.columns) <= 3 else "wide",
            "title": parsed.title,
            "summary": parsed.summary,
            "columns": parsed.columns,
            "rows": parsed.rows,
            "highlight_row": parsed.highlight_row,
            "verdict": parsed.verdict,
            "badges": [b.model_dump() for b in parsed.badges],
        }
    if isinstance(parsed, StepStepperArgs):
        return {
            "id": bid,
            "type": "step_stepper",
            "tool": tool_name,
            "layout": "wide",
            "title": parsed.title,
            "summary": parsed.summary,
            "steps": [s.model_dump() for s in parsed.steps],
        }
    if isinstance(parsed, InteractiveLabArgs):
        if parsed.preset is not None and not parsed.controls:
            return {
                "id": bid,
                "type": "demo",
                "tool": tool_name,
                "layout": "wide",
                "title": parsed.title,
                "summary": parsed.summary,
                "preset": parsed.preset,
            }
        return {
            "id": bid,
            "type": "interactive_lab",
            "tool": tool_name,
            "layout": "wide",
            "title": parsed.title,
            "summary": parsed.summary,
            "preset": parsed.preset,
            "controls": [c.model_dump() for c in parsed.controls],
            "scenarios": [s.model_dump() for s in parsed.scenarios],
            "default_outcome": parsed.default_outcome,
            "default_metrics": [m.model_dump() for m in parsed.default_metrics],
        }
    if isinstance(parsed, CodeBlockArgs):
        max_len = max((len(line.code) for line in parsed.lines), default=0)
        is_wide = len(parsed.lines) > 12 or max_len > 72
        return {
            "id": bid,
            "type": "code_block",
            "tool": tool_name,
            "layout": "wide" if is_wide else "compact",
            "title": parsed.title,
            "summary": parsed.summary,
            "language": parsed.language,
            "mode": parsed.mode,
            "lines": [line.model_dump() for line in parsed.lines],
            "footnote": parsed.footnote,
        }
    if isinstance(parsed, MetricChartArgs):
        if parsed.data_origin == "observed":
            for pt in parsed.points:
                _verify_observed_metric(pt, sources)
        else:
            for pt in parsed.points:
                if pt.source_ref is not None or pt.path:
                    raise ValueError("teaching metric chart cannot cite observed source_ref/path")
        legacy_points = [
            ([pt.label, pt.value, pt.source_ref, pt.path] if parsed.data_origin == "observed" else [pt.label, pt.value])
            for pt in parsed.points
        ]
        return {
            "id": bid,
            "type": "chart",
            "tool": tool_name,
            "layout": "wide" if len(parsed.points) > 5 else "compact",
            "title": parsed.title,
            "summary": parsed.summary,
            "basis": parsed.data_origin,
            "data_origin": parsed.data_origin,
            "chart_kind": parsed.chart_kind,
            "unit": parsed.unit,
            "points": legacy_points,
            "series_points": [pt.model_dump() for pt in parsed.points],
            "footnote": parsed.footnote,
        }
    if isinstance(parsed, MicroCheckArgs):
        is_compact = parsed.kind == "single_choice" and len(parsed.options) <= 3 and len(parsed.prompt) <= 140
        return {
            "id": bid,
            "type": "micro_check",
            "tool": tool_name,
            "layout": "compact" if is_compact else "wide",
            "title": parsed.title,
            "summary": parsed.summary,
            "kind": parsed.kind,
            "prompt": parsed.prompt,
            "options": parsed.options,
            "answer_index": parsed.answer_index,
            "blanks": [b.model_dump() for b in parsed.blanks],
            "explanation": parsed.explanation,
            "retest_topic": parsed.retest_topic,
        }
    if isinstance(parsed, InterviewPlaybookArgs):
        is_compact = len(parsed.follow_ups) == 0 and len(parsed.answer_layers) <= 3
        return {
            "id": bid,
            "type": "interview_playbook",
            "tool": tool_name,
            "layout": "compact" if is_compact else "wide",
            "title": parsed.title,
            "summary": parsed.summary,
            "opening_pitch": parsed.opening_pitch,
            "answer_layers": [layer.model_dump() for layer in parsed.answer_layers],
            "follow_ups": [fu.model_dump() for fu in parsed.follow_ups],
            "red_flags": parsed.red_flags,
        }
    if isinstance(parsed, FormulaBreakdownArgs):
        return {
            "id": bid,
            "type": "formula_breakdown",
            "tool": tool_name,
            "layout": "compact" if len(parsed.terms) <= 3 else "wide",
            "title": parsed.title,
            "summary": parsed.summary,
            "latex": parsed.latex,
            "terms": [t.model_dump() for t in parsed.terms],
            "footnote": parsed.footnote,
        }
    if isinstance(parsed, MindmapArgs):
        return {
            "id": bid,
            "type": "mindmap",
            "tool": tool_name,
            "layout": "wide",
            "title": parsed.title,
            "summary": parsed.summary,
            "root": parsed.root.model_dump(),
            "branches": [b.model_dump() for b in parsed.branches],
        }
    raise ValueError(f"unsupported tool {tool_name}")


def validate_visual_tool_call(
    name: str,
    raw_arguments: str | dict[str, Any],
    sources: list[dict[str, Any]] | None,
    position: int,
) -> tuple[dict[str, Any] | None, str | None]:
    """Strictly validate one LLM visual tool call. Invalid calls return (None, warning_code)."""
    entry = TOOL_BY_NAME.get(name)
    if entry is None:
        return None, f"unknown_tool:{name[:40]}"
    _block_type, schema = entry
    try:
        if isinstance(raw_arguments, str):
            if len(raw_arguments) > 32768:
                return None, f"payload_too_large:{name}"
            args_dict = json.loads(raw_arguments, parse_constant=_reject_json_constant)
        elif isinstance(raw_arguments, dict):
            args_dict = raw_arguments
        else:
            return None, f"invalid_arguments_type:{name}"
        if not isinstance(args_dict, dict):
            return None, f"arguments_not_object:{name}"
        parsed = schema.model_validate(args_dict)
        block = _to_block(name, parsed, sources or [], position)
        return block, None
    except (ValueError, KeyError, TypeError, ValidationError, json.JSONDecodeError):
        return None, f"validation_failed:{name}"


def normalize_v4_block(raw: dict[str, Any], sources: list[dict[str, Any]], position: int) -> dict[str, Any]:
    """Validate a v4 block object from a `study-blocks` fence (fallback path)."""
    if not isinstance(raw, dict):
        raise ValueError("block must be object")
    tool_name = raw.get("tool")
    if isinstance(tool_name, str) and tool_name in TOOL_BY_NAME:
        payload = {k: v for k, v in raw.items() if k not in ("tool", "type", "id", "layout")}
    else:
        kind = raw.get("type")
        if not isinstance(kind, str) or kind not in TOOL_NAME_BY_TYPE:
            raise ValueError("unsupported v4 block type")
        tool_name = TOOL_NAME_BY_TYPE[kind]
        payload = {k: v for k, v in raw.items() if k not in ("type", "tool", "id", "layout")}
        # Allow `basis` alias for `data_origin` in v4 chart fallback
        if tool_name == "render_metric_chart" and "data_origin" not in payload and "basis" in payload:
            payload["data_origin"] = payload.pop("basis")
    block, err = validate_visual_tool_call(tool_name, payload, sources, position)
    if err or block is None:
        raise ValueError(err or "invalid v4 block")
    return block


def visual_tools_prompt(language: Locale | None = None) -> str:
    """Static cache-friendly prompt instructing LLM when to invoke 0..N visual tools."""
    if language == "en":
        return (
            "Visual Teaching Tools (0..N on demand): You have 11 declarative visual tools "
            "(render_analogy_card, render_diagram, render_table, render_step_stepper, render_interactive_lab, "
            "render_code_block, render_metric_chart, render_micro_check, render_interview_playbook, "
            "render_formula_breakdown, render_mindmap). Call 0 tools for simple factual replies, 1-2 tools "
            "for targeted explanations, and 3-6 tools for deep conceptual lessons. Never emit Mermaid fences "
            "or raw executable JS. In render_metric_chart, set data_origin='teaching' for illustrative figures "
            "and use data_origin='observed' only when values exactly match cited message sources."
        )
    return (
        "视觉教学工具（按需自主调用 0..N 项）：你拥有 11 项声明式视觉教学工具"
        "（render_analogy_card / render_diagram / render_table / render_step_stepper / render_interactive_lab / "
        "render_code_block / render_metric_chart / render_micro_check / render_interview_playbook / "
        "render_formula_breakdown / render_mindmap）。简单问答可不调用工具（0 项），单点答疑可按需调用 1–2 项，"
        "深度系统概念精讲可组合 3–6 项。禁止输出 Mermaid 代码块或可执行 JS；调用 render_metric_chart 时，"
        "教学示意数字必须声明 data_origin='teaching'，仅当数值严格来自本轮消息引用来源时才允许使用 'observed'。"
    )
