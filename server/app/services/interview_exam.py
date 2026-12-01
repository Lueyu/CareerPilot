"""Build papers for the conversation-first 6-format exam workspace, including AI Live Exam generation."""
from __future__ import annotations

import html
import json
import re
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Text, cast, func, or_, select

from app.generation_i18n import with_output_language
from app.i18n import request_language
from app.models import Exam, ExamQuestion, ImportSession, Question, Skill
from app.models.question import SOURCE_GENERATED
from app.services.assessment_versions import BLANK_PLACEHOLDER_RE, question_snapshot
from app.services.bank_practice import bank_list_question_clause, is_private_library_question
from app.services.experienced_bank import owned_question_clause
from app.services.learning_exposure import exposed_families
from app.services.llm import adapter as llm_adapter
from app.services.llm import prompt_messages
from app.services.private_model_billing import BillingScope

CODE_TAGS = frozenset({"code", "coding", "code-writing", "代码", "代码题", "编程", "编程题"})

QuestionFormat = Literal["single_choice", "multi_choice", "fill_blank", "spot_bug", "open", "code"]
QuestionFormatInput = Literal["mcq", "single_choice", "multi_choice", "fill_blank", "spot_bug", "open", "code"]
CANONICAL_FORMATS: tuple[QuestionFormat, ...] = (
    "single_choice",
    "multi_choice",
    "fill_blank",
    "spot_bug",
    "open",
    "code",
)


def canonical_format(raw: str) -> QuestionFormat:
    return "single_choice" if raw == "mcq" else raw  # type: ignore[return-value]


def answer_format(question: Question) -> str:
    qtype = question.qtype
    if qtype == "mcq":
        return "single_choice"
    if qtype == "open" and any(
        isinstance(tag, str) and tag.strip().casefold() in CODE_TAGS for tag in (question.tags or [])
    ):
        return "code"
    return qtype


def localized(zh: str, en: str) -> str:
    return en if request_language() == "en" else zh


class InterviewExamConfig(BaseModel):
    mode: Literal["test", "practice"]
    source: Literal["ai_live", "bank", "catalog", "library", "interview_set"]
    origin_session_id: int | None = Field(default=None, ge=1)
    question_types: list[QuestionFormatInput] = Field(default_factory=list, max_length=7)
    question_mix: dict[QuestionFormatInput, int] | None = None
    difficulty: int | None = Field(default=None, ge=1, le=5)
    duration_minutes: int | None = Field(default=None, ge=1, le=240)
    topic: str = Field(default="", max_length=120)
    interview_set_id: str | None = Field(default=None, min_length=1, max_length=120)

    @model_validator(mode="after")
    def check_source(self):
        if self.mode == "test" and self.source not in ("bank", "ai_live"):
            raise ValueError("Only assessment-ready bank or AI live questions can be used in a formal test")
        if (self.source == "interview_set") != (self.interview_set_id is not None):
            raise ValueError("Select one interview set when using that source")
        if self.question_mix is not None:
            normalized_mix: dict[QuestionFormat, int] = {}
            for fmt, qty in self.question_mix.items():
                if not isinstance(qty, int) or qty < 0 or qty > 20:
                    raise ValueError("question_mix counts must be integers between 0 and 20")
                if qty > 0:
                    cfmt = canonical_format(fmt)
                    normalized_mix[cfmt] = normalized_mix.get(cfmt, 0) + qty
            total = sum(normalized_mix.values())
            if total < 1 or total > 20:
                raise ValueError("question_mix total must be between 1 and 20")
            self.question_mix = normalized_mix  # type: ignore[assignment]
            if not self.question_types:
                self.question_types = list(normalized_mix.keys())  # type: ignore[assignment]
        if not self.question_types:
            raise ValueError("Select at least one question type or provide question_mix")
        return self

    def normalized_types(self) -> list[QuestionFormat]:
        seen: list[QuestionFormat] = []
        for raw in self.question_types:
            cfmt = canonical_format(raw)
            if cfmt not in seen:
                seen.append(cfmt)
        return seen

    def target_mix(self, fallback_count: int) -> dict[QuestionFormat, int]:
        if self.question_mix:
            return {canonical_format(k): v for k, v in self.question_mix.items() if v > 0}
        types = self.normalized_types()
        base, rem = divmod(fallback_count, len(types))
        mix: dict[QuestionFormat, int] = {}
        for idx, fmt in enumerate(types):
            qty = base + (1 if idx < rem else 0)
            if qty > 0:
                mix[fmt] = qty
        return mix


class LiveBlankSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=80)
    accepted_keywords: list[str] = Field(min_length=1, max_length=8)
    semantic_hint: str = Field(default="", max_length=300)


class LiveRubricPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=160)
    detail: str = Field(default="", max_length=400)
    keywords: list[str] = Field(default_factory=list, max_length=10)


class LiveExamQuestionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: QuestionFormat
    title: str = Field(min_length=6, max_length=2000)
    difficulty: int = Field(default=3, ge=1, le=5)
    options: list[str] | None = None
    answer_index: int | None = None
    answer_indices: list[int] | None = None
    blanks: list[LiveBlankSpec] | None = None
    code_snippet: str | None = Field(default=None, max_length=4000)
    rubric_points: list[LiveRubricPoint] = Field(min_length=1, max_length=8)
    reference_answer: str = Field(min_length=4, max_length=4000)
    advice: str = Field(default="", max_length=600)


class LiveExamPaperSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questions: list[LiveExamQuestionSchema] = Field(min_length=1, max_length=20)


LIVE_EXAM_SYSTEM_PROMPT = """You are a senior AI Engineer technical interviewer authoring a strictly verifiable multi-format exam paper.
Return a single JSON object matching the exact schema: {"questions": [...]}.
STRICT FORMAT RULES:
1. single_choice: 4 clear options in `options`, integer `answer_index` (0-3), `answer_indices`: null, `blanks`: null.
2. multi_choice: 4-5 clear options in `options`, `answer_indices` with 2-3 valid sorted indices, `answer_index`: null, `blanks`: null.
3. fill_blank: `title` MUST contain exact slot tokens `{{blank_0}}`, `{{blank_1}}`, ... matching `blanks` length (1-3 slots); each blank has `label` and non-empty `accepted_keywords`; `options`: null, `answer_index`: null, `answer_indices`: null.
4. spot_bug: Provide a realistic production/code defect in `code_snippet` (or `title`), 4 diagnostic options in `options`, exact `answer_index` (0-3), and concise `rubric_points` with keywords for explanation; `answer_indices`: null, `blanks`: null.
5. open: Scenario/architecture open question with 2-4 concrete `rubric_points` (title + detail + keywords) and thorough `reference_answer`; `options`/`answer_index`/`answer_indices`/`blanks`: null.
6. code: Concrete engineering coding/state-machine task with 2-4 `rubric_points` and clean `reference_answer`; `options`/`answer_index`/`answer_indices`/`blanks`: null.
Every question MUST match the exact requested counts per format in `question_mix` and stay strictly grounded in real AI engineering practice."""


async def _resolve_live_skill(session, topic: str) -> Skill | None:
    clean = topic.strip()
    if clean:
        matched = await session.scalar(
            select(Skill).where(
                or_(
                    Skill.key == clean.lower(),
                    Skill.name.icontains(clean, autoescape=True),
                    Skill.key.icontains(clean.lower(), autoescape=True),
                )
            ).order_by(Skill.id).limit(1)
        )
        if matched is not None:
            return matched
    return await session.scalar(select(Skill).order_by(Skill.id).limit(1))


def _build_question_from_live_item(
    item: LiveExamQuestionSchema,
    *,
    workspace_id: int,
    skill: Skill | None,
    config: InterviewExamConfig,
    model_name: str | None,
) -> Question:
    fmt = item.format
    pts = [
        {"title": p.title.strip(), "detail": (p.detail or p.title).strip(), "keywords": [k.strip() for k in p.keywords if k.strip()]}
        for p in item.rubric_points
    ]
    rubric: dict = {"max_points": 5.0, "points": pts, "advice": item.advice.strip()}
    qtype: str = fmt
    options = item.options
    tags: list[str] = ["ai_live", fmt]

    if fmt == "single_choice":
        qtype = "mcq"
        if not options or len(options) < 2 or item.answer_index is None or not (0 <= item.answer_index < len(options)):
            raise ValueError("single_choice requires >=2 options and a valid answer_index")
        rubric["answer_index"] = item.answer_index
    elif fmt == "multi_choice":
        if (
            not options
            or len(options) < 2
            or not item.answer_indices
            or any(not (0 <= i < len(options)) for i in item.answer_indices)
        ):
            raise ValueError("multi_choice requires >=2 options and non-empty valid answer_indices")
        rubric["answer_indices"] = sorted(set(item.answer_indices))
    elif fmt == "fill_blank":
        if not item.blanks:
            raise ValueError("fill_blank requires non-empty blanks")
        found = sorted({int(m.group(1)) for m in BLANK_PLACEHOLDER_RE.finditer(item.title)})
        expected = list(range(len(item.blanks)))
        if found != expected:
            raise ValueError(f"fill_blank placeholders {found} must match blanks indices {expected}")
        rubric["blanks"] = [
            {
                "index": idx,
                "label": b.label.strip(),
                "accepted_keywords": [k.strip() for k in b.accepted_keywords if k.strip()],
                "semantic_hint": b.semantic_hint.strip(),
            }
            for idx, b in enumerate(item.blanks)
        ]
        options = None
    elif fmt == "spot_bug":
        if options is not None:
            cleaned_opts = [str(o).strip() for o in options if isinstance(o, str) and str(o).strip()]
            if len(cleaned_opts) != len(options) or len(cleaned_opts) < 2:
                raise ValueError("spot_bug options must contain >=2 non-empty strings")
            if item.answer_index is None or not (0 <= item.answer_index < len(cleaned_opts)):
                raise ValueError("spot_bug with options requires a valid answer_index")
            options = cleaned_opts
            rubric["answer_index"] = item.answer_index
        elif not any(p.get("keywords") for p in pts):
            raise ValueError("text-only spot_bug requires non-empty rubric keywords")
    elif fmt == "code":
        qtype = "code"
        tags.append("code")
        options = None
    else:
        qtype = "open"
        options = None

    topic_code = re.sub(r"[^a-zA-Z0-9_-]+", "-", (config.topic or (skill.key if skill else "ai-engineering")).strip().lower()).strip("-")[:60] or "ai-engineering"
    gen_meta = {
        "source": "ai_live",
        "assessment_use": "OFFICIAL" if config.mode == "test" else "PRACTICE_ONLY",
        "topic": config.topic.strip(),
        "model": model_name,
        "format": fmt,
    }
    if item.code_snippet and item.code_snippet.strip():
        gen_meta["code_snippet"] = item.code_snippet.strip()

    escaped_ref = html.escape(item.reference_answer.strip()).replace("\n", "<br>")
    q = Question(
        short_code=f"AI-{uuid4().hex[:10].upper()}",
        workspace_id=workspace_id,
        title=item.title.strip(),
        qtype=qtype,
        topic=topic_code,
        skill_id=skill.id if skill else None,
        difficulty=config.difficulty or item.difficulty,
        options=options,
        answer_html=f"<p>{escaped_ref}</p>",
        rubric=rubric,
        source_type=SOURCE_GENERATED,
        tags=tags,
        generation_meta=gen_meta,
    )
    q.skill = skill
    return q


def validate_and_build_live_question(
    raw_item: dict | LiveExamQuestionSchema,
    *,
    workspace_id: int,
    skill: Skill | None,
    config: InterviewExamConfig,
    model_name: str | None,
) -> tuple[Question | None, str | None]:
    """Validate a single AI-generated item against LiveExamQuestionSchema, Rubric, and snapshot rules."""
    try:
        item = (
            raw_item
            if isinstance(raw_item, LiveExamQuestionSchema)
            else LiveExamQuestionSchema.model_validate(raw_item)
        )
        q = _build_question_from_live_item(
            item,
            workspace_id=workspace_id,
            skill=skill,
            config=config,
            model_name=model_name,
        )
        q.id = 0
        question_snapshot(q)
        q.id = None  # type: ignore[assignment]
        return q, None
    except Exception as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        return None, str(detail)[:240]


async def generate_ai_live_paper(
    session,
    workspace_id: int,
    config: InterviewExamConfig,
    count: int,
    *,
    persist: bool = True,
) -> tuple[list[Question], None]:
    """Generate a live multi-format exam via B8 structured decoding and fail closed on any schema/rubric flaw."""
    cfg = await llm_adapter._effective()
    if cfg.get("source") == "none" or not all(cfg.get(k) for k in ("provider", "base_url", "model", "api_key")):
        raise HTTPException(
            503,
            {
                "code": "AI_LIVE_LLM_UNCONFIGURED",
                "message": localized(
                    "AI 实时出卷需要先配置可用大模型连接；你可以前往设置配置 LLM，或一键切换为「已审核题库」组卷。",
                    "AI Live Exam requires a configured LLM. Configure your model in Settings or switch to the audited question bank.",
                ),
            },
        )

    mix = config.target_mix(count)
    total = sum(mix.values())
    skill = await _resolve_live_skill(session, config.topic)
    user_payload = {
        "topic": config.topic.strip() or (skill.name if skill else "AI Agent & LLM Engineering"),
        "mode": config.mode,
        "difficulty": config.difficulty or 3,
        "total_questions": total,
        "question_mix": mix,
    }
    messages = prompt_messages(
        with_output_language(LIVE_EXAM_SYSTEM_PROMPT),
        json.dumps(user_payload, ensure_ascii=False),
    )
    result = await llm_adapter.complete_structured(
        messages,
        LiveExamPaperSchema,
        cfg=cfg,
        repair_shots=1,
        timeout=90.0,
        billing_scope=BillingScope(workspace_id, f"ai_live_exam:{uuid4().hex[:10]}"),
    )
    if not result.ok or result.parsed is None:
        raise HTTPException(
            502,
            {
                "code": "AI_LIVE_GENERATION_INVALID",
                "message": localized(
                    "AI 实时出卷未通过严格 Schema 校验，未放行开考。请重试或改用已审核题库。",
                    "AI Live Exam generation failed strict schema validation and was blocked. Retry or switch to the audited bank.",
                ),
            },
        )

    items = result.parsed.questions
    actual_counts: dict[str, int] = {}
    for item in items:
        actual_counts[item.format] = actual_counts.get(item.format, 0) + 1
    if len(items) != total or actual_counts != mix:
        raise HTTPException(
            502,
            {
                "code": "AI_LIVE_GENERATION_INVALID",
                "message": localized(
                    f"AI 生成的题型配比与要求不符（期望 {mix}，实际 {actual_counts}），已拦截。请重试。",
                    f"AI generated mix {actual_counts} does not match requested {mix}. Retry or switch to the bank.",
                ),
            },
        )

    # Validate & compile every single question snapshot BEFORE persisting.
    built: list[Question] = []
    try:
        for item in items:
            q = _build_question_from_live_item(
                item,
                workspace_id=workspace_id,
                skill=skill,
                config=config,
                model_name=cfg.get("model"),
            )
            # Dry-run rubric & snapshot verification (id placeholder 0 until flush).
            q.id = 0
            question_snapshot(q)
            q.id = None  # type: ignore[assignment]
            built.append(q)
    except (ValueError, HTTPException) as exc:
        detail_msg = exc.detail if isinstance(exc, HTTPException) else str(exc)
        raise HTTPException(
            502,
            {
                "code": "AI_LIVE_GENERATION_INVALID",
                "message": localized(
                    f"AI 实时出卷题目未通过 Rubric 与答案合法性校验：{detail_msg}",
                    f"AI Live Exam failed rubric/answer validation: {detail_msg}",
                ),
            },
        ) from None

    if persist:
        for q in built:
            session.add(q)
        await session.flush()
    return built, None


def _stored_qtypes_for_formats(formats: list[QuestionFormat]) -> set[str]:
    stored: set[str] = set()
    for fmt in formats:
        if fmt == "single_choice":
            stored.update({"mcq", "single_choice"})
        elif fmt == "code":
            stored.update({"open", "code"})
        else:
            stored.add(fmt)
    return stored


async def select_interview_paper(
    session,
    workspace_id,
    config: InterviewExamConfig,
    count: int,
    *,
    persist: bool = True,
):
    if config.source == "ai_live":
        return await generate_ai_live_paper(session, workspace_id, config, count, persist=persist)

    project_name = None
    if config.source == "interview_set":
        imports = await session.scalars(
            select(ImportSession).where(
                ImportSession.workspace_id == workspace_id,
                ImportSession.meta["interview_sets"].contains([{"id": config.interview_set_id}]),
            )
        )
        entry = next(
            (
                row
                for imported in imports
                for row in imported.meta.get("interview_sets", [])
                if row["id"] == config.interview_set_id
            ),
            None,
        )
        if entry is None:
            raise HTTPException(404, localized("找不到所选面经套题。", "The selected interview set is unavailable."))
        project_name = entry.get("project_name")
        source = (
            (Question.workspace_id == workspace_id)
            & (Question.generation_meta["interview_set_id"].as_string() == config.interview_set_id)
            & Question.id.in_([row["id"] for row in entry["questions"]])
        )
    elif config.source == "catalog":
        source = owned_question_clause()
    elif config.source == "library":
        source = bank_list_question_clause(workspace_id, mine=True)
    else:
        source = (
            bank_list_question_clause(workspace_id)
            & (Question.generation_meta["assessment_use"].as_string().is_distinct_from("PRACTICE_ONLY"))
            & Question.skill_id.is_not(None)
        )

    allowed_formats = config.normalized_types()
    stored_types = _stored_qtypes_for_formats(allowed_formats)
    query = select(Question).where(source, Question.qtype.in_(stored_types))
    if config.difficulty is not None:
        query = query.where(Question.difficulty == config.difficulty)
    topic = config.topic.strip()
    if topic:
        query = query.where(
            or_(
                Question.title.icontains(topic, autoescape=True),
                Question.topic.icontains(topic, autoescape=True),
                cast(Question.keywords, Text).icontains(topic, autoescape=True),
                cast(Question.tags, Text).icontains(topic, autoescape=True),
                Question.skill.has(Skill.key == topic.lower()),
                Question.skill.has(Skill.name.icontains(topic, autoescape=True)),
            )
        )

    excluded = set()
    if config.mode == "test":
        excluded = await exposed_families(session, workspace_id)
        prior = await session.scalars(
            select(
                func.coalesce(
                    ExamQuestion.creation_snapshot["canonical_question_id"].as_integer(),
                    Question.canonical_question_id,
                    Question.id,
                )
            )
            .select_from(ExamQuestion)
            .join(Question, ExamQuestion.question_id == Question.id)
            .join(Exam, Exam.id == ExamQuestion.exam_id)
            .where(Exam.workspace_id == workspace_id)
        )
        excluded.update(prior)

    mix_budget = {canonical_format(k): v for k, v in config.question_mix.items() if v > 0} if config.question_mix else None
    target_total = sum(mix_budget.values()) if mix_budget else count
    chosen: list[Question] = []
    families: set[int] = set()
    by_format_count: dict[str, int] = {}

    for question in await session.scalars(query.order_by(Question.id)):
        fmt = canonical_format(answer_format(question))
        if fmt not in allowed_formats or (fmt == "code" and not question.rubric):
            continue
        if mix_budget is not None and by_format_count.get(fmt, 0) >= mix_budget.get(fmt, 0):
            continue
        family = question.canonical_question_id or question.id
        if family in families or family in excluded or question.id in excluded or question.is_study_chat_review:
            continue
        try:
            question_snapshot(question, private_library_practice=is_private_library_question(question, workspace_id))
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            continue
        chosen.append(question)
        families.add(family)
        by_format_count[fmt] = by_format_count.get(fmt, 0) + 1
        if len(chosen) == target_total:
            return chosen, project_name

    raise HTTPException(
        409,
        localized(
            f"符合条件且具备评分标准的题目有 {len(chosen)} 道，本次需要 {target_total} 道。请调整组卷条件或切换「AI 实时出卷」。",
            f"{len(chosen)} scorable questions match these settings. This paper needs {target_total}. Adjust the configuration or switch to AI Live Exam.",
        ),
    )
