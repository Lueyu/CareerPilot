"""Build papers for the conversation-first 6-format exam workspace, including AI Live Exam generation."""
from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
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
CASE_PROPOSAL_TAGS = frozenset(
    {"case_proposal", "case-proposal", "case_study", "案例推演", "方案写作", "案例分析"}
)

QuestionFormat = Literal[
    "single_choice",
    "multi_choice",
    "fill_blank",
    "spot_bug",
    "open",
    "code",
    "case_proposal",
]
QuestionFormatInput = Literal[
    "mcq",
    "single_choice",
    "multi_choice",
    "fill_blank",
    "spot_bug",
    "open",
    "code",
    "case_proposal",
]
CANONICAL_FORMATS: tuple[QuestionFormat, ...] = (
    "single_choice",
    "multi_choice",
    "fill_blank",
    "spot_bug",
    "open",
    "code",
    "case_proposal",
)


def canonical_format(raw: str) -> QuestionFormat:
    return "single_choice" if raw == "mcq" else raw  # type: ignore[return-value]


def answer_format(question: Question) -> str:
    qtype = question.qtype
    if qtype == "mcq":
        return "single_choice"
    if qtype == "case_proposal":
        return "case_proposal"
    if qtype == "open":
        norm_tags = {
            tag.strip().casefold() for tag in (question.tags or []) if isinstance(tag, str)
        }
        if norm_tags & CASE_PROPOSAL_TAGS:
            return "case_proposal"
        if norm_tags & CODE_TAGS:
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
Do NOT include any extra keys outside the exact schema below.

EXACT QUESTION OBJECT SCHEMA (every item inside `questions` MUST use ONLY these field names):
- `format` (REQUIRED string): one of "single_choice" | "multi_choice" | "fill_blank" | "spot_bug" | "open" | "code"
- `title` (REQUIRED string, 6..2000 chars): question prompt / stem
- `difficulty` (REQUIRED integer, 1..5): target difficulty
- `options` (array of 4-5 non-empty strings, or null): required for single_choice / multi_choice / spot_bug; MUST be null for fill_blank / open / code
- `answer_index` (integer 0..len(options)-1, or null): required for single_choice / spot_bug; MUST be null for all other formats
- `answer_indices` (sorted array of 2-3 unique integers 0..len(options)-1, or null): required for multi_choice; MUST be null for all other formats
- `blanks` (array of 1-3 objects, or null): required ONLY for fill_blank; each item has ONLY {"label": str, "accepted_keywords": [non-empty str, ...], "semantic_hint": str}; MUST be null for all other formats
- `code_snippet` (string or null): production/code excerpt for spot_bug or code; null otherwise
- `rubric_points` (REQUIRED non-empty array of 1..8 objects): each item has ONLY {"title": str, "detail": str, "keywords": [str, ...]}
- `reference_answer` (REQUIRED string, >= 4 chars): concise canonical answer / explanation
- `advice` (optional string, default ""): study tip for candidates

STRICT FORMAT RULES:
1. single_choice: `format`="single_choice", 4 clear options in `options`, integer `answer_index` (0-3), `answer_indices`: null, `blanks`: null, `code_snippet`: null, >=1 `rubric_points`, non-empty `reference_answer`.
2. multi_choice: `format`="multi_choice", 4-5 clear options in `options`, `answer_indices` with 2-3 valid sorted indices, `answer_index`: null, `blanks`: null, `code_snippet`: null.
3. fill_blank: `format`="fill_blank", `title` MUST contain 0-based consecutive slot tokens `{{blank_0}}`, `{{blank_1}}`, ... matching `blanks` length (1-3 slots); each blank has `label` and non-empty `accepted_keywords`; `options`: null, `answer_index`: null, `answer_indices`: null.
4. spot_bug: `format`="spot_bug", provide a realistic production/code defect in `code_snippet`, 4 diagnostic options in `options`, exact `answer_index` (0-3), concise `rubric_points` with keywords; `answer_indices`: null, `blanks`: null.
5. open: `format`="open", scenario/architecture open question with 2-4 concrete `rubric_points` (title + detail + keywords) and thorough `reference_answer`; `options`/`answer_index`/`answer_indices`/`blanks`/`code_snippet`: null.
6. code: `format`="code", concrete engineering coding/state-machine task with 2-4 `rubric_points` and clean `reference_answer`; `options`/`answer_index`/`answer_indices`/`blanks`: null.
Every question MUST match the exact requested counts per format in `question_mix` and stay strictly grounded in real AI engineering practice."""

LIVE_EXAM_FORMAT_EXAMPLES: dict[QuestionFormat, dict[str, Any]] = {
    "single_choice": {
        "format": "single_choice",
        "title": "在多步 ReAct Agent 循环中，以下哪项最能防止工具调用陷入死循环且失控消耗 token？",
        "difficulty": 3,
        "options": [
            "同时限制最大迭代步数、累计 token 上限与墙钟超时，并对重复工具调用去重",
            "仅提高 temperature 以增加模型探索随机性",
            "忽略工具报错并让模型无限重试直到成功",
            "每次迭代清空全部历史消息仅保留最后一条工具输出",
        ],
        "answer_index": 0,
        "answer_indices": None,
        "blanks": None,
        "code_snippet": None,
        "rubric_points": [
            {
                "title": "三重有界预算控制",
                "detail": "通过步数、token 与时间三重硬边界加重复调用检测避免死循环。",
                "keywords": ["最大步数", "token 上限", "超时"],
            }
        ],
        "reference_answer": "应同时设置最大步数、token 预算与总超时三重上限，并检测重复无效调用。",
        "advice": "结合生产可观测性与熔断策略记忆。",
    },
    "multi_choice": {
        "format": "multi_choice",
        "title": "关于混合检索（BM25 + 向量检索）与 Rerank 的生产落地，以下哪些做法是正确的？",
        "difficulty": 3,
        "options": [
            "使用 RRF 或加权融合两路召回结果以兼顾精确关键词与语义匹配",
            "在 Top-K 粗排后引入 Cross-Encoder 重排提升 Top-5 精度",
            "按文档逻辑结构分块并保留父级上下文元数据",
            "完全去掉词汇检索，只依赖单一小维度向量索引",
        ],
        "answer_index": None,
        "answer_indices": [0, 1, 2],
        "blanks": None,
        "code_snippet": None,
        "rubric_points": [
            {
                "title": "多路召回与重排协同",
                "detail": "结合关键词与语义召回、结构化分块与精排。",
                "keywords": ["RRF", "Cross-Encoder", "结构化分块"],
            }
        ],
        "reference_answer": "正确选项为 0、1、2：融合检索、重排与结构化分块共同决定召回精度。",
        "advice": "注意区分召回阶段与精排阶段的延迟预算。",
    },
    "fill_blank": {
        "format": "fill_blank",
        "title": "在有界 Agent 架构中，为保证流式响应的可控性，通常用 {{blank_0}} 衡量首字响应延迟，并通过 {{blank_1}} 防止单轮生成无限制消耗输出额度。",
        "difficulty": 3,
        "options": None,
        "answer_index": None,
        "answer_indices": None,
        "blanks": [
            {"label": "首字延迟指标", "accepted_keywords": ["TTFT", "首字延迟", "Time To First Token"], "semantic_hint": "首个有效内容 token 到达耗时"},
            {"label": "输出上限参数", "accepted_keywords": ["max_tokens", "输出上限", "token预算"], "semantic_hint": "限制单次补全最大输出长度的参数"},
        ],
        "code_snippet": None,
        "rubric_points": [
            {
                "title": "延迟与预算控制指标",
                "detail": "准确区分 TTFT 与 max_tokens 预算控制。",
                "keywords": ["TTFT", "max_tokens"],
            }
        ],
        "reference_answer": "空 0 为 TTFT（首字延迟），空 1 为 max_tokens（输出 token 上限）。",
        "advice": "注意占位符必须从 {{blank_0}} 连续编号。",
    },
    "spot_bug": {
        "format": "spot_bug",
        "title": "以下异步 LLM 扣费结算代码在客户端断流取消时会产生什么生产故障？",
        "difficulty": 4,
        "options": [
            "CancelledError 中断 finally 中的 settle()，导致实际扣费未落库且预留额度悬挂",
            "await settle() 会在正常成功时重复执行两次",
            "httpx 无法在 async def 中发送 POST 请求",
            "JSON 解析器会自动回滚上游供应商账单",
        ],
        "answer_index": 0,
        "answer_indices": None,
        "blanks": None,
        "code_snippet": "try:\n    res = await call_llm(messages)\nfinally:\n    await settle(call_id, res.usage)",
        "rubric_points": [
            {
                "title": "取消传播导致漏结算",
                "detail": "未使用 asyncio.shield 保护结算任务，取消信号会打断 settle 落库。",
                "keywords": ["asyncio.shield", "CancelledError", "结算"],
            }
        ],
        "reference_answer": "客户端取消会触发 CancelledError 直接中断未 shield 的 settle()，造成漏账或预留悬挂。",
        "advice": "异步清理中的资金/状态落库需考虑 shield 与幂等性。",
    },
    "open": {
        "format": "open",
        "title": "请设计一套面向生产环境的 LLM 结构化输出保障方案，兼顾不支持原生 json_schema 的模型网关与高通过率要求。",
        "difficulty": 4,
        "options": None,
        "answer_index": None,
        "answer_indices": None,
        "blanks": None,
        "code_snippet": None,
        "rubric_points": [
            {"title": "方言路由与降级缓存", "detail": "按模型能力选择 strict json_schema 或 json_object，并对 400 拒绝做负缓存。", "keywords": ["dialect", "json_schema", "负缓存"]},
            {"title": "前置规范化与定向修复", "detail": "剥离无害冗余字段并映射常见别名，将完整字段错误回传做有限轮定向修补。", "keywords": ["规范化", "Pydantic", "定向修复"]},
        ],
        "reference_answer": "通过方言能力路由 + 显式字段契约 Prompt + 无损前置规范化 + 严格 Schema/Rubric 终验与有限轮定向补修构成多层保障。",
        "advice": "结合真实线上失败日志讨论可观测指标。",
    },
    "code": {
        "format": "code",
        "title": "请用 Python 实现一个轻量级异步滑动窗口限流器 `SlidingWindowLimiter`，支持按 key 限制每秒最多 N 次请求，且协程并发安全。",
        "difficulty": 4,
        "options": None,
        "answer_index": None,
        "answer_indices": None,
        "blanks": None,
        "code_snippet": "class SlidingWindowLimiter:\n    def __init__(self, limit: int, window_sec: float = 1.0):\n        ...\n    async def allow(self, key: str) -> bool:\n        ...",
        "rubric_points": [
            {"title": "时间窗口裁剪", "detail": "使用单调时钟 time.monotonic() 与 deque 高效淘汰过期时间戳。", "keywords": ["monotonic", "deque", "滑动窗口"]},
            {"title": "并发安全与边界", "detail": "防止协程竞态并正确处理 limit<=0 或高并发边界。", "keywords": ["Lock", "竞态", "边界"]},
        ],
        "reference_answer": "使用 time.monotonic() + defaultdict(deque) + asyncio.Lock 维护窗口内时间戳队列，淘汰过期项后判断长度 < limit 即放行。",
        "advice": "注意避免使用会受系统校时影响的 time.time()。",
    },
    "case_proposal": {
        "format": "case_proposal",
        "title": "某企业服务 SaaS 华东区季度净收入留存率（NRR）从 112% 下滑至 94%，请结合给定经营数据完成根因拆解与 90 天止跌增长方案。",
        "difficulty": 4,
        "options": None,
        "answer_index": None,
        "answer_indices": None,
        "blanks": None,
        "code_snippet": "背景数据：存量客户续约率下降 9pct，其中 50-200 人腰部客户流失占 72%；核心协作模块周活跃率由 64% 跌至 41%。",
        "rubric_points": [
            {
                "title": "MECE 指标拆解与流失归因",
                "detail": "从客群分层、功能激活与续约漏斗定位腰部客户使用率塌陷根因。",
                "keywords": ["腰部客户", "周活跃率", "续约漏斗"],
            },
            {
                "title": "90 天可执行干预方案与量化指标",
                "detail": "提出客户成功健康度预警、关键场景激活引导与季度北极星验收指标。",
                "keywords": ["健康度预警", "激活引导", "NRR"],
            },
        ],
        "reference_answer": "1) 诊断界定：腰部客群首月关键协作模块未激活导致到期流失；2) 方案落地：建立使用率低于 50% 自动预警 + CSM 30 天驻场剧本 + 续约分层激励；3) 验收：腰部周活恢复 >=60%、NRR 重回 >=105%。",
        "advice": "建议按「核心诊断 → 结构化拆解 → 落地方案与衡量指标」三段式作答。",
    },
}


def build_live_exam_system_prompt(
    batch_mix: Mapping[QuestionFormat, int],
    *,
    industry_label: str | None = None,
    target_role: str | None = None,
    target_level: str | None = None,
    focus_domains: list[str] | None = None,
) -> str:
    """Append role/industry grounding and concise valid JSON examples for requested formats.

    Preserves LIVE_EXAM_SYSTEM_PROMPT as exact prefix for prompt_registry fingerprinting.
    """
    extra_sections: list[str] = []
    if industry_label or target_role or "case_proposal" in batch_mix:
        role_desc = f"{industry_label or 'All-Industry'} · {target_role or 'Target Role'} ({target_level or 'Senior'})"
        focus_desc = ", ".join(focus_domains) if focus_domains else "domain core competencies"
        extra_sections.append(
            "ROLE & FORMAT EXTENSION (AUTHORITATIVE OVERRIDE FOR DOMAIN GROUNDING):\n"
            f"- Author every question strictly as a senior interviewer for: {role_desc}.\n"
            f"- Focus strictly on these domains: {focus_desc}. Do NOT ask AI/coding questions unless relevant to `{role_desc}`.\n"
            "- Additional supported format `case_proposal` (structured business/policy/clinical/domain case analysis & proposal writing): "
            "`format`=\"case_proposal\", realistic case prompt in `title`, optional case exhibit/data in `code_snippet` (or null), "
            "`options`: null, `answer_index`: null, `answer_indices`: null, `blanks`: null, 2-4 concrete `rubric_points`, and thorough `reference_answer`."
        )
    formats = [fmt for fmt, qty in batch_mix.items() if qty > 0 and fmt in LIVE_EXAM_FORMAT_EXAMPLES]
    if formats:
        examples = {"questions": [LIVE_EXAM_FORMAT_EXAMPLES[fmt] for fmt in formats]}
        extra_sections.append(
            "VALID JSON EXAMPLE FOR REQUESTED FORMAT(S) (match keys and types strictly):\n"
            + json.dumps(examples, ensure_ascii=False)
        )
    if not extra_sections:
        return LIVE_EXAM_SYSTEM_PROMPT
    return LIVE_EXAM_SYSTEM_PROMPT + "\n\n" + "\n\n".join(extra_sections)


_KNOWN_LIVE_QUESTION_KEYS = frozenset({
    "format",
    "title",
    "difficulty",
    "options",
    "answer_index",
    "answer_indices",
    "blanks",
    "code_snippet",
    "rubric_points",
    "reference_answer",
    "advice",
})
_KNOWN_RUBRIC_POINT_KEYS = frozenset({"title", "detail", "keywords"})
_KNOWN_BLANK_SPEC_KEYS = frozenset({"label", "accepted_keywords", "semantic_hint"})
_FORMAT_ALIASES: dict[str, QuestionFormat] = {
    "single_choice": "single_choice",
    "mcq": "single_choice",
    "single": "single_choice",
    "choice": "single_choice",
    "multi_choice": "multi_choice",
    "multiple_choice": "multi_choice",
    "multi": "multi_choice",
    "fill_blank": "fill_blank",
    "fill_in_blank": "fill_blank",
    "fill_in_the_blank": "fill_blank",
    "blank": "fill_blank",
    "spot_bug": "spot_bug",
    "debug": "spot_bug",
    "bug_fix": "spot_bug",
    "open": "open",
    "open_ended": "open",
    "short_answer": "open",
    "essay": "open",
    "code": "code",
    "coding": "code",
    "programming": "code",
    "case_proposal": "case_proposal",
    "case": "case_proposal",
    "case_study": "case_proposal",
    "proposal": "case_proposal",
}


def _coerce_option_index(val: Any, options: list[str] | None) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        if s.isdigit():
            return int(s)
        letter_match = re.match(r"^([A-Za-z])(?:[.)、:\s]|$)", s)
        if letter_match:
            idx = ord(letter_match.group(1).upper()) - ord("A")
            if 0 <= idx < 26:
                return idx
        if options:
            for idx, opt in enumerate(options):
                if opt.strip() == s:
                    return idx
    return None


def normalize_live_question_item(
    raw_item: Mapping[str, Any],
    *,
    expected_formats: list[QuestionFormat] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Deterministically normalize harmless LLM formatting variance before strict schema validation.

    Never relaxes core grading correctness (option count, answer index bounds, fill_blank slot
    consistency, or open/code rubric requirements). Returns (normalized_dict, repairs_applied).
    """
    repairs: list[str] = []
    data: dict[str, Any] = dict(raw_item)

    # 1. Alias `format`
    if not data.get("format"):
        for alias in ("question_type", "qtype", "type", "question_format"):
            if data.get(alias):
                data["format"] = data[alias]
                repairs.append(f"alias:{alias}->format")
                break
        else:
            if expected_formats and len(expected_formats) == 1:
                data["format"] = expected_formats[0]
                repairs.append("infer:single_expected_format")
    if isinstance(data.get("format"), str):
        raw_fmt = data["format"].strip().lower().replace("-", "_").replace(" ", "_")
        mapped_fmt = _FORMAT_ALIASES.get(raw_fmt)
        if mapped_fmt and mapped_fmt != data["format"]:
            data["format"] = mapped_fmt
            repairs.append(f"alias:format:{raw_fmt}->{mapped_fmt}")

    # 2. Alias `title`
    if not data.get("title"):
        for alias in ("question", "stem", "prompt", "question_text", "content"):
            if isinstance(data.get(alias), str) and data[alias].strip():
                data["title"] = data[alias]
                repairs.append(f"alias:{alias}->title")
                break

    # 3. Alias `code_snippet`
    if data.get("code_snippet") is None:
        for alias in ("code", "snippet", "code_block", "case_context", "case_exhibit", "background_data"):
            if isinstance(data.get(alias), str) and data[alias].strip():
                data["code_snippet"] = data[alias]
                repairs.append(f"alias:{alias}->code_snippet")
                break

    # 4. Difficulty coercion
    raw_diff = data.get("difficulty")
    if isinstance(raw_diff, str) and raw_diff.strip().isdigit():
        data["difficulty"] = max(1, min(5, int(raw_diff.strip())))
        repairs.append("coerce:difficulty")
    elif raw_diff is None or isinstance(raw_diff, bool) or not isinstance(raw_diff, int):
        if raw_diff is not None:
            repairs.append("coerce:difficulty_default")
        data["difficulty"] = 3
    elif not (1 <= raw_diff <= 5):
        data["difficulty"] = max(1, min(5, raw_diff))
        repairs.append("clamp:difficulty")

    # 5. Alias & clean `options`
    if data.get("options") is None:
        for alias in ("choices", "option_list", "candidates"):
            if data.get(alias) is not None:
                data["options"] = data[alias]
                repairs.append(f"alias:{alias}->options")
                break
    raw_opts = data.get("options")
    clean_opts: list[str] | None = None
    if isinstance(raw_opts, list):
        clean_opts = [str(o).strip() for o in raw_opts if o is not None and str(o).strip()]
        if clean_opts != raw_opts:
            repairs.append("clean:options")
        data["options"] = clean_opts if clean_opts else None
    elif isinstance(raw_opts, dict):
        # e.g., {"A": "...", "B": "..."}
        ordered_vals = [str(v).strip() for _, v in sorted(raw_opts.items(), key=lambda kv: str(kv[0])) if str(v).strip()]
        if ordered_vals:
            clean_opts = ordered_vals
            data["options"] = ordered_vals
            repairs.append("coerce:options_dict_to_list")

    # 6. answer_index / answer_indices coercion
    fmt = data.get("format")
    if data.get("answer_index") is None and fmt in ("single_choice", "spot_bug"):
        for alias in ("answer", "correct_answer", "correct_index", "correct_option"):
            if data.get(alias) is not None:
                coerced = _coerce_option_index(data[alias], clean_opts)
                if coerced is not None:
                    data["answer_index"] = coerced
                    repairs.append(f"alias:{alias}->answer_index")
                    break
    elif data.get("answer_index") is not None and not isinstance(data["answer_index"], int):
        coerced = _coerce_option_index(data["answer_index"], clean_opts)
        if coerced is not None:
            data["answer_index"] = coerced
            repairs.append("coerce:answer_index")

    if fmt == "multi_choice":
        raw_indices = data.get("answer_indices")
        if raw_indices is None:
            for alias in ("answers", "correct_answers", "correct_indices", "answer"):
                if data.get(alias) is not None:
                    raw_indices = data[alias]
                    repairs.append(f"alias:{alias}->answer_indices")
                    break
        if isinstance(raw_indices, str):
            parts = [p.strip() for p in re.split(r"[,，;\s]+", raw_indices) if p.strip()]
            coerced_list = [c for p in parts if (c := _coerce_option_index(p, clean_opts)) is not None]
            if coerced_list:
                data["answer_indices"] = sorted(set(coerced_list))
                repairs.append("coerce:answer_indices_str")
        elif isinstance(raw_indices, list):
            coerced_list = []
            changed = False
            for item_idx in raw_indices:
                c = _coerce_option_index(item_idx, clean_opts)
                if c is not None:
                    if type(item_idx) is not int or item_idx != c:
                        changed = True
                    coerced_list.append(c)
            if coerced_list:
                dedup = sorted(set(coerced_list))
                if changed or dedup != raw_indices:
                    repairs.append("coerce:answer_indices")
                data["answer_indices"] = dedup

    # 7. fill_blank normalization (spaced placeholders & 1-based -> 0-based shift)
    if fmt == "fill_blank":
        raw_blanks = data.get("blanks")
        if isinstance(raw_blanks, list):
            norm_blanks = []
            for b_idx, b in enumerate(raw_blanks):
                if isinstance(b, str) and b.strip():
                    norm_blanks.append({
                        "label": f"空位 {b_idx + 1}",
                        "accepted_keywords": [b.strip()],
                        "semantic_hint": "",
                    })
                    repairs.append("coerce:blank_str_to_obj")
                elif isinstance(b, list):
                    kws = [str(x).strip() for x in b if x is not None and str(x).strip()]
                    if kws:
                        norm_blanks.append({
                            "label": f"空位 {b_idx + 1}",
                            "accepted_keywords": kws,
                            "semantic_hint": "",
                        })
                        repairs.append("coerce:blank_list_to_obj")
                elif isinstance(b, Mapping):
                    bd = dict(b)
                    if not bd.get("accepted_keywords"):
                        for alias in ("keywords", "answers", "accepted_answers", "answer"):
                            v = bd.get(alias)
                            if isinstance(v, list) and v:
                                bd["accepted_keywords"] = [str(x).strip() for x in v if str(x).strip()]
                                repairs.append(f"alias:blank.{alias}->accepted_keywords")
                                break
                            if isinstance(v, str) and v.strip():
                                bd["accepted_keywords"] = [v.strip()]
                                repairs.append(f"alias:blank.{alias}->accepted_keywords")
                                break
                    if not bd.get("label"):
                        bd["label"] = f"空位 {b_idx + 1}"
                        repairs.append("fill_default:blank.label")
                    extra_b = [k for k in bd.keys() if k not in _KNOWN_BLANK_SPEC_KEYS]
                    for ek in extra_b:
                        bd.pop(ek, None)
                        repairs.append(f"strip_extra:blank.{ek}")
                    norm_blanks.append(bd)
            data["blanks"] = norm_blanks

        title_str = data.get("title")
        blanks_list = data.get("blanks")
        if isinstance(title_str, str) and isinstance(blanks_list, list) and blanks_list:
            found_indices = sorted({int(m.group(1)) for m in BLANK_PLACEHOLDER_RE.finditer(title_str)})
            expected_1based = list(range(1, len(blanks_list) + 1))
            if found_indices == expected_1based:
                data["title"] = BLANK_PLACEHOLDER_RE.sub(
                    lambda m: f"{{{{blank_{int(m.group(1)) - 1}}}}}",
                    title_str,
                )
                repairs.append("shift:fill_blank_1based")
            elif found_indices == list(range(len(blanks_list))):
                compact_title = BLANK_PLACEHOLDER_RE.sub(
                    lambda m: f"{{{{blank_{int(m.group(1))}}}}}",
                    title_str,
                )
                if compact_title != title_str:
                    data["title"] = compact_title
                    repairs.append("clean:fill_blank_spaces")

    # 8. Alias `reference_answer`
    if not isinstance(data.get("reference_answer"), str) or len(data["reference_answer"].strip()) < 4:
        for alias in ("explanation", "analysis", "answer_explanation", "solution", "canonical_answer", "rationale"):
            cand = data.get(alias)
            if isinstance(cand, str) and len(cand.strip()) >= 4:
                data["reference_answer"] = cand.strip()
                repairs.append(f"alias:{alias}->reference_answer")
                break

    # 9. Alias & normalize `rubric_points`
    if not data.get("rubric_points"):
        for alias in ("rubric", "scoring_points", "grading_points", "key_points", "points"):
            val = data.get(alias)
            if isinstance(val, list) and val:
                data["rubric_points"] = val
                repairs.append(f"alias:{alias}->rubric_points")
                break
            if isinstance(val, Mapping) and isinstance(val.get("points"), list) and val["points"]:
                data["rubric_points"] = val["points"]
                repairs.append(f"alias:{alias}.points->rubric_points")
                break
    raw_rp = data.get("rubric_points")
    if isinstance(raw_rp, list):
        norm_rp = []
        for p in raw_rp[:8]:
            if isinstance(p, str) and p.strip():
                s = p.strip()
                norm_rp.append({"title": s[:160], "detail": s[:400], "keywords": []})
                repairs.append("coerce:rubric_point_str")
            elif isinstance(p, Mapping):
                pd = dict(p)
                if not pd.get("title"):
                    for alias in ("point", "name", "criterion", "label", "detail"):
                        if isinstance(pd.get(alias), str) and pd[alias].strip():
                            pd["title"] = pd[alias].strip()[:160]
                            repairs.append(f"alias:rubric_point.{alias}->title")
                            break
                if isinstance(pd.get("keywords"), str):
                    pd["keywords"] = [k.strip() for k in re.split(r"[,，;]+", pd["keywords"]) if k.strip()][:10]
                    repairs.append("coerce:rubric_point.keywords_str")
                elif pd.get("keywords") is None:
                    pd["keywords"] = []
                if pd.get("detail") is None:
                    pd["detail"] = ""
                for ek in [k for k in pd.keys() if k not in _KNOWN_RUBRIC_POINT_KEYS]:
                    pd.pop(ek, None)
                    repairs.append(f"strip_extra:rubric_point.{ek}")
                norm_rp.append(pd)
        data["rubric_points"] = norm_rp

    # 10. Nullify format-irrelevant fields to keep schema clean
    if fmt == "single_choice":
        data["answer_indices"] = None
        data["blanks"] = None
    elif fmt == "multi_choice":
        data["answer_index"] = None
        data["blanks"] = None
    elif fmt == "fill_blank":
        data["options"] = None
        data["answer_index"] = None
        data["answer_indices"] = None
    elif fmt == "spot_bug":
        data["answer_indices"] = None
        data["blanks"] = None
    elif fmt in ("open", "code", "case_proposal"):
        data["options"] = None
        data["answer_index"] = None
        data["answer_indices"] = None
        data["blanks"] = None

    # 11. Objective-question non-core defaults (ONLY if core answer is already valid!)
    opts_list = data.get("options") if isinstance(data.get("options"), list) else None
    if fmt in ("single_choice", "spot_bug") and opts_list and len(opts_list) >= 2:
        ai = data.get("answer_index")
        if type(ai) is int and 0 <= ai < len(opts_list):
            if not isinstance(data.get("reference_answer"), str) or len(data["reference_answer"].strip()) < 4:
                data["reference_answer"] = f"正确选项 {chr(65 + ai)}：{opts_list[ai]}"[:4000]
                repairs.append("fill_default:objective_reference_answer")
            if not data.get("rubric_points"):
                data["rubric_points"] = [{
                    "title": "正确选项判定",
                    "detail": f"正确答案为选项 {chr(65 + ai)}：{opts_list[ai]}"[:400],
                    "keywords": [],
                }]
                repairs.append("fill_default:objective_rubric")
    elif fmt == "multi_choice" and opts_list and len(opts_list) >= 2:
        ais = data.get("answer_indices")
        if isinstance(ais, list) and ais and all(type(i) is int and 0 <= i < len(opts_list) for i in ais):
            letters = "、".join(chr(65 + i) for i in sorted(set(ais)))
            if not isinstance(data.get("reference_answer"), str) or len(data["reference_answer"].strip()) < 4:
                data["reference_answer"] = f"正确选项集合：{letters}"
                repairs.append("fill_default:objective_reference_answer")
            if not data.get("rubric_points"):
                data["rubric_points"] = [{
                    "title": "多选正确集合",
                    "detail": f"正确答案为选项 {letters}",
                    "keywords": [],
                }]
                repairs.append("fill_default:objective_rubric")
    elif fmt == "fill_blank":
        blanks_val = data.get("blanks")
        if isinstance(blanks_val, list) and blanks_val and all(
            isinstance(b, Mapping) and isinstance(b.get("accepted_keywords"), list) and b["accepted_keywords"]
            for b in blanks_val
        ):
            summary_kws = [str(b["accepted_keywords"][0]) for b in blanks_val]
            if not isinstance(data.get("reference_answer"), str) or len(data["reference_answer"].strip()) < 4:
                data["reference_answer"] = "参考填空：" + " / ".join(summary_kws)
                repairs.append("fill_default:objective_reference_answer")
            if not data.get("rubric_points"):
                data["rubric_points"] = [
                    {
                        "title": f"{b.get('label') or f'空位 {i + 1}'} 准确填答"[:160],
                        "detail": "可接受关键词：" + "、".join(str(k) for k in b["accepted_keywords"][:5]),
                        "keywords": [str(k) for k in b["accepted_keywords"][:5]],
                    }
                    for i, b in enumerate(blanks_val[:6])
                ]
                repairs.append("fill_default:objective_rubric")

    if data.get("advice") is None:
        data["advice"] = ""

    # 12. Strip unknown extra top-level keys (preserves strict extra="forbid" on LiveExamQuestionSchema)
    for extra_key in [k for k in data.keys() if k not in _KNOWN_LIVE_QUESTION_KEYS]:
        data.pop(extra_key, None)
        repairs.append(f"strip_extra:{extra_key}")

    return data, repairs


@dataclass(frozen=True)
class LiveValidationOutcome:
    question: Question | None
    error_message: str | None = None
    error_fields: list[str] = field(default_factory=list)
    repairs_applied: list[str] = field(default_factory=list)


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
    elif fmt == "case_proposal":
        qtype = "case_proposal"
        tags.append("case_proposal")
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


def validate_and_build_live_question_detailed(
    raw_item: dict | LiveExamQuestionSchema,
    *,
    workspace_id: int,
    skill: Skill | None,
    config: InterviewExamConfig,
    model_name: str | None,
    expected_formats: list[QuestionFormat] | None = None,
) -> LiveValidationOutcome:
    """Normalize and validate a single AI-generated item with structured field diagnostics."""
    repairs: list[str] = []
    try:
        if isinstance(raw_item, LiveExamQuestionSchema):
            item = raw_item
        else:
            normalized, repairs = normalize_live_question_item(raw_item, expected_formats=expected_formats)
            item = LiveExamQuestionSchema.model_validate(normalized)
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
        return LiveValidationOutcome(question=q, repairs_applied=repairs)
    except ValidationError as exc:
        fields: list[str] = []
        parts: list[str] = []
        for err in exc.errors()[:10]:
            loc = ".".join(str(p) for p in err.get("loc", ())) or "item"
            etype = str(err.get("type") or "invalid")
            fields.append(f"{loc}:{etype}")
            parts.append(f"{loc}: {err.get('msg')}")
        return LiveValidationOutcome(
            question=None,
            error_message="; ".join(parts)[:1000],
            error_fields=fields,
            repairs_applied=repairs,
        )
    except Exception as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        detail_str = str(detail)[:1000]
        err_tag = "rubric_validation"
        if "fill_blank placeholders" in detail_str:
            err_tag = "fill_blank:placeholder_mismatch"
        elif "single_choice" in detail_str:
            err_tag = "single_choice:options_or_answer"
        elif "multi_choice" in detail_str:
            err_tag = "multi_choice:options_or_answers"
        elif "spot_bug" in detail_str:
            err_tag = "spot_bug:options_or_keywords"
        return LiveValidationOutcome(
            question=None,
            error_message=detail_str,
            error_fields=[err_tag],
            repairs_applied=repairs,
        )


def validate_and_build_live_question(
    raw_item: dict | LiveExamQuestionSchema,
    *,
    workspace_id: int,
    skill: Skill | None,
    config: InterviewExamConfig,
    model_name: str | None,
) -> tuple[Question | None, str | None]:
    """Validate a single AI-generated item against LiveExamQuestionSchema, Rubric, and snapshot rules."""
    outcome = validate_and_build_live_question_detailed(
        raw_item,
        workspace_id=workspace_id,
        skill=skill,
        config=config,
        model_name=model_name,
    )
    return outcome.question, outcome.error_message


async def fill_missing_live_questions_from_bank(
    session,
    workspace_id: int,
    config: InterviewExamConfig,
    remaining_mix: Mapping[QuestionFormat, int],
    *,
    exclude_titles_norm: set[str] | None = None,
) -> tuple[list[Question], dict[str, int]]:
    """Seamless 3-tier audited-bank backfill for remaining live exam slots.

    Tier L1: same topic/skill + exact missing format
    Tier L2: any topic/skill + exact missing format
    Tier L3: any topic/skill + any scorable audited format (closest difficulty first)
    Respects exposed_families & prior exam deduplication in formal `test` mode.
    """
    needed: dict[QuestionFormat, int] = {k: int(v) for k, v in remaining_mix.items() if int(v) > 0}
    total_needed = sum(needed.values())
    levels = {"L1": 0, "L2": 0, "L3": 0}
    if total_needed <= 0:
        return [], levels

    base_source = (
        bank_list_question_clause(workspace_id)
        & Question.skill_id.is_not(None)
    )
    if config.mode == "test":
        base_source = base_source & (
            Question.generation_meta["assessment_use"].as_string().is_distinct_from("PRACTICE_ONLY")
        )

    excluded_ids: set[int] = set()
    if config.mode == "test":
        excluded_ids = set(await exposed_families(session, workspace_id))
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
        excluded_ids.update(prior)

    used_titles = set(exclude_titles_norm or set())
    used_families: set[int] = set()
    chosen: list[Question] = []
    target_diff = config.difficulty or 3
    topic = config.topic.strip()

    async def _scan_tier(query, *, match_exact_format: bool, tier_key: str) -> None:
        nonlocal total_needed
        if total_needed <= 0:
            return
        rows = list((await session.scalars(query.order_by(Question.id))).all())
        rows.sort(key=lambda r: (abs((r.difficulty or 3) - target_diff), r.id))
        for q in rows:
            if total_needed <= 0:
                break
            fmt = canonical_format(answer_format(q))
            if fmt == "code" and not q.rubric:
                continue
            if match_exact_format and needed.get(fmt, 0) <= 0:
                continue
            family = q.canonical_question_id or q.id
            norm_t = (q.title or "").strip().casefold()
            if (
                family in used_families
                or family in excluded_ids
                or q.id in excluded_ids
                or q.is_study_chat_review
                or (norm_t and norm_t in used_titles)
            ):
                continue
            try:
                question_snapshot(q, private_library_practice=is_private_library_question(q, workspace_id))
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
                continue
            chosen.append(q)
            used_families.add(family)
            if norm_t:
                used_titles.add(norm_t)
            if match_exact_format:
                needed[fmt] = needed[fmt] - 1
            else:
                # Decrement any remaining format slot
                for slot_fmt, rem_qty in list(needed.items()):
                    if rem_qty > 0:
                        needed[slot_fmt] = rem_qty - 1
                        break
            total_needed -= 1
            levels[tier_key] += 1

    # L1: same topic/skill + exact missing format
    if topic and total_needed > 0:
        missing_fmts = [f for f, qty in needed.items() if qty > 0]
        l1_query = select(Question).where(
            base_source,
            Question.qtype.in_(_stored_qtypes_for_formats(missing_fmts)),
            or_(
                Question.title.icontains(topic, autoescape=True),
                Question.topic.icontains(topic, autoescape=True),
                cast(Question.keywords, Text).icontains(topic, autoescape=True),
                cast(Question.tags, Text).icontains(topic, autoescape=True),
                Question.skill.has(Skill.key == topic.lower()),
                Question.skill.has(Skill.name.icontains(topic, autoescape=True)),
            ),
        )
        await _scan_tier(l1_query, match_exact_format=True, tier_key="L1")

    # L2: any topic + exact missing format
    if total_needed > 0:
        missing_fmts = [f for f, qty in needed.items() if qty > 0]
        if missing_fmts:
            l2_query = select(Question).where(
                base_source,
                Question.qtype.in_(_stored_qtypes_for_formats(missing_fmts)),
            )
            await _scan_tier(l2_query, match_exact_format=True, tier_key="L2")

    # L3: any topic + any scorable audited format
    if total_needed > 0:
        l3_query = select(Question).where(base_source)
        await _scan_tier(l3_query, match_exact_format=False, tier_key="L3")

    return chosen, levels


async def resolve_live_exam_llm_config(workspace_id: int) -> dict[str, Any]:
    """Use workspace-aware BYOK/shared LLM config unless tests monkeypatched llm_adapter._effective."""
    from app.services.llm import _DEFAULT_ADAPTER_EFFECTIVE

    effective_fn = getattr(llm_adapter._effective, "__func__", llm_adapter._effective)
    if effective_fn is _DEFAULT_ADAPTER_EFFECTIVE:
        return await llm_adapter._effective_for_workspace(workspace_id)
    return await llm_adapter._effective()


async def generate_ai_live_paper(
    session,
    workspace_id: int,
    config: InterviewExamConfig,
    count: int,
    *,
    persist: bool = True,
) -> tuple[list[Question], None]:
    """Generate a live multi-format exam via B8 structured decoding and fail closed on any schema/rubric flaw."""
    cfg = await resolve_live_exam_llm_config(workspace_id)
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

    from app.models import Workspace
    from app.services.industry_taxonomy import ensure_workspace_skills, get_industry_meta, seniority_label

    mix = config.target_mix(count)
    total = sum(mix.values())
    ws = await session.get(Workspace, workspace_id)
    ws_skills = await ensure_workspace_skills(session, ws) if ws is not None else []
    skill = await _resolve_live_skill(session, config.topic)
    if ws_skills and (skill is None or all(r.skill_id != skill.id for r in ws_skills)):
        clean_t = config.topic.strip().lower()
        matched_ws = next(
            (r for r in ws_skills if clean_t and (clean_t in r.name.lower() or clean_t == r.key.lower())),
            ws_skills[0],
        )
        skill = matched_ws.skill or skill

    ind_meta = get_industry_meta(ws.industry_key if ws else None)
    role_name = ((ws.target_role or "").strip() if ws else "") or ind_meta["role_suggestions"][0]["zh"]
    lvl_name = seniority_label(ws.target_level if ws else None)
    focus_list = [r.name for r in ws_skills] if ws_skills else None
    user_payload = {
        "industry": ind_meta["zh_name"],
        "target_role": role_name,
        "seniority": lvl_name,
        "topic": config.topic.strip() or (skill.name if skill else role_name),
        "mode": config.mode,
        "difficulty": config.difficulty or 3,
        "total_questions": total,
        "question_mix": mix,
    }
    messages = prompt_messages(
        with_output_language(
            build_live_exam_system_prompt(
                mix,
                industry_label=ind_meta["zh_name"],
                target_role=role_name,
                target_level=lvl_name,
                focus_domains=focus_list,
            )
        ),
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
        elif fmt == "case_proposal":
            stored.update({"open", "case_proposal"})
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
        from app.services.bank_practice import allow_shared_public_bank_clause

        source = owned_question_clause() & allow_shared_public_bank_clause(workspace_id)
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
        if fmt not in allowed_formats or (fmt in ("code", "case_proposal") and not question.rubric):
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
