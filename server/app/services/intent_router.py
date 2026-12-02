"""Three-Tier Hybrid Intent Router & Shared Frontend/Backend Contract Engine (Wave 3 B2).

Eliminates regex drift between `web/src/interview/chat/model.ts` and backend tutoring routing:
- Tier 1 (`deterministic_rule`, 0 ms): Shared declarative rules compiled from `intent_routing_v1.json`
  plus explicit slash commands / UI actions (`confidence = 1.0`).
- Tier 2 (`flash_classifier`, bounded <= 3.0s & <= 120 output tokens, with deterministic semantic
  prototype fallback when offline): Disambiguates colloquial, indirect, or compound long-tail intents.
- Tier 3 (`clarification_gate`, `confidence < 0.55` or ambiguous competing intents): Emits explicit
  disambiguation options so the tutor asks one concise clarifying question instead of guessing.

Every hybrid routing decision is auditable via `DecisionRecord` (`decision_records` table).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.trace import DecisionRecord
from app.services.hybrid_rag import cosine_similarity, embed_text_256
from app.services.llm import AgentAdapter, prompt_messages

SHARED_SPEC_PATH = Path(__file__).resolve().with_name("intent_routing_v1.json")
INTENT_ROUTER_VERSION = "careerpilot-intent-router-v1"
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

FLASH_INTENT_ROUTER_SYSTEM = (
    "You are CareerPilot's lightweight structured intent router. "
    "Classify the user's utterance into `{role, action, panel_intent, confidence, is_ambiguous, rationale}`. "
    "Set `is_ambiguous=true` and `confidence < 0.55` ONLY when the utterance lacks enough context or expresses "
    "two mutually exclusive workflow actions without specifying priority."
)


class FlashIntentClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AllowedRole
    action: AllowedAction
    panel_intent: AllowedPanelIntent | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    is_ambiguous: bool = False
    rationale: str = Field(min_length=2, max_length=200)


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
    alternatives: tuple[dict[str, Any], ...]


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
        return {"kind": "select", "role": manual, "intent": "exam" if manual == "exam" else None}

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
    }


# Colloquial & indirect long-tail prototypes for Tier-2 hybrid disambiguation
_SEMANTIC_PROTOTYPES: tuple[tuple[str, str, str | None, tuple[str, ...]], ...] = (
    (
        "exam",
        "explain",
        "exam",
        (
            "拉一套真题模考测测我的真实水平",
            "给我搞一次限时闭卷诊断测试看看能拿多少分",
            "give me a timed diagnostic assessment paper",
        ),
    ),
    (
        "analyst",
        "explain",
        "benchmark",
        (
            "帮我盘点下我现在的能力画像跟大厂 P6 要求还有哪些短板缺口",
            "看看哪些技术维度还没有独立证据覆盖",
            "where do my current skills fall short of the target level",
        ),
    ),
    (
        "resume",
        "jd",
        "jd",
        (
            "这是招聘网站上拷下来的岗位要求职责，帮我看看匹配度",
            "把这份目标职位要求录进去做能力拆解",
            "here is the job posting requirements for senior AI engineer",
        ),
    ),
    (
        "collect",
        "explain",
        "import",
        (
            "刚跟字节一面面试官聊完，趁热把被问到的几个问题记到我的库里",
            "我手头有一份整理好的小红书面经复盘想归档进来",
            "save these interview questions I was just asked today into my collection",
        ),
    ),
    (
        "interviewer",
        "interview",
        None,
        (
            "拿分布式缓存雪崩当切入点，像真面试那样一轮轮追问压力测试我",
            "来充当严厉的架构师考官，深挖我的回答漏洞",
            "grill me with follow-up questions like a real technical interviewer",
        ),
    ),
    (
        "resume",
        "project",
        None,
        (
            "帮我把仓库里网关连接池那块改造成能在二面吹出亮点的项目经历话术",
            "怎么向面试官包装和讲透我代码里的防重放设计贡献",
            "help me articulate my codebase architecture contribution for behavioral rounds",
        ),
    ),
    (
        "coach",
        "simplify",
        None,
        (
            "刚才那段公式太绕太抽象了，能不能举个生活里打比方的大白话例子",
            "还是云里雾里的，换个零基础小白能秒懂的讲法",
            "that was too dense, explain it like I am new to distributed systems",
        ),
    ),
    (
        "coach",
        "critique",
        None,
        (
            "我刚才试着自己答了一段，帮我挑挑刺看看哪里逻辑不严密漏了得分点",
            "帮我评判下我这个回答思路能不能拿满分",
            "poke holes in my draft explanation and tell me what key points I missed",
        ),
    ),
    (
        "analyst",
        "explain",
        "history",
        (
            "拉一下我前几次模考成绩看看有没有进步",
            "对比下我最近几回作答分数变化曲线",
            "show my recent assessment score trajectory over time",
        ),
    ),
    (
        "coach",
        "explain",
        "plan",
        (
            "接下来这周我该按什么先后顺序补课最高效",
            "给我排一下今天最该优先攻克的薄弱知识点清单",
            "prioritize what I should study next today",
        ),
    ),
)

_COLLOQUIAL_KEYWORD_BOOSTS: tuple[tuple[re.Pattern[str], tuple[str, str, str | None], float], ...] = (
    (re.compile(r"(?:闭卷|限时|模考|拉一套.{0,8}卷|真实水平.{0,6}测|timed\s+diagnostic)", re.I), ("exam", "explain", "exam"), 0.42),
    (re.compile(r"(?:短板|缺口|独立证据覆盖|离.{0,10}要求|fall\s+short)", re.I), ("analyst", "explain", "benchmark"), 0.42),
    (re.compile(r"(?:招聘.{0,8}(?:要求|职责)|职位要求|job\s+posting)", re.I), ("resume", "jd", "jd"), 0.44),
    (re.compile(r"(?:刚.{0,8}(?:面完|聊完)|被问到.{0,10}记到|归档进来|interview\s+questions\s+I\s+was\s+just\s+asked)", re.I), ("collect", "explain", "import"), 0.45),
    (re.compile(r"(?:一轮轮追问|压力测试我|严厉.{0,6}考官|深挖.{0,6}漏洞|grill\s+me)", re.I), ("interviewer", "interview", None), 0.46),
    (re.compile(r"(?:项目经历话术|包装.{0,8}贡献|讲透我代码|articulate\s+my\s+codebase)", re.I), ("resume", "project", None), 0.44),
    (re.compile(r"(?:太绕|太抽象|大白话|云里雾里|零基础小白|too\s+dense)", re.I), ("coach", "simplify", None), 0.45),
    (re.compile(r"(?:挑挑刺|漏了得分点|评判下我这个回答|poke\s+holes)", re.I), ("coach", "critique", None), 0.45),
    (re.compile(r"(?:前几次.{0,6}成绩|有没有进步|分数变化曲线|score\s+trajectory)", re.I), ("analyst", "explain", "history"), 0.43),
    (re.compile(r"(?:先后顺序补课|优先攻克|what\s+I\s+should\s+study\s+next)", re.I), ("coach", "explain", "plan"), 0.42),
)

_UNDERSPECIFIED_RE = re.compile(
    r"^(?:帮我(?:弄|看|搞|处理|整)一下(?:刚才那个|这个|它)?[。！？!?.\s]*|"
    r"(?:这个|那个)(?:怎么弄|怎么办|帮我弄下)[。！？!?.\s]*|"
    r"do\s+(?:it|that|this)\s+for\s+me[.?]*)$",
    re.I,
)

_CONFLICTING_MULTI_INTENT_RE = re.compile(
    r"(?:不确定|纠结|不知道|拿不准).{0,16}(?:先|该|是).{1,20}(?:还是|或者)|"
    r"(?:either|not\s+sure\s+whether\s+to).{1,30}\bor\b",
    re.I,
)

_INTENT_HUMAN_LABELS: dict[tuple[str, str, str | None], str] = {
    ("exam", "explain", "exam"): "正式组卷诊断考试（Exam）",
    ("analyst", "explain", "benchmark"): "岗位能力差距对标（Benchmark）",
    ("resume", "jd", "jd"): "导入/对标岗位 JD（Job Description）",
    ("collect", "explain", "import"): "导入归档面经素材（Import Notes）",
    ("interviewer", "interview", None): "多轮追问模拟面试（Mock Interview）",
    ("resume", "project", None): "结合仓库源码打磨项目表达（Project STAR）",
    ("coach", "simplify", None): "通俗类比降维精讲（Simplify）",
    ("coach", "critique", None): "作答逻辑挑刺与点评（Critique）",
    ("analyst", "explain", "history"): "历次模考成绩趋势（History）",
    ("coach", "explain", "plan"): "今日优先学习计划（Study Plan）",
    ("coach", "explain", None): "核心技术概念与机制精讲（Concept Coaching）",
}


@lru_cache(maxsize=1)
def _prototype_vectors() -> list[tuple[tuple[str, str, str | None], list[list[float]]]]:
    out = []
    for role, act, p_int, phrases in _SEMANTIC_PROTOTYPES:
        vecs = [embed_text_256(p) for p in phrases]
        out.append(((role, act, p_int), vecs))
    return out


def _score_semantic_prototypes(question: str) -> list[tuple[tuple[str, str, str | None], float]]:
    q_vec = embed_text_256(question)
    scores: dict[tuple[str, str, str | None], float] = {}
    for key, p_vecs in _prototype_vectors():
        best_cos = max(cosine_similarity(q_vec, pv) for pv in p_vecs)
        scores[key] = max(0.0, best_cos) * 0.55

    for pat, key, boost in _COLLOQUIAL_KEYWORD_BOOSTS:
        if pat.search(question):
            scores[key] = min(0.96, scores.get(key, 0.0) + boost)

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    return ranked


async def route_hybrid_intent(
    question: str,
    *,
    explicit_action: str = "explain",
    selected_role: str | None = None,
    flash_llm_config: dict[str, Any] | None = None,
) -> HybridRouteDecision:
    """Execute 3-tier hybrid intent routing:
    Tier 1 (0ms Deterministic Rules) -> Tier 2 (Flash / Semantic Classifier) -> Tier 3 (Clarification Gate).
    """
    clean_q = (question or "").strip()

    # Check explicit conflicting / underspecified ambiguity BEFORE blind fallback
    if _UNDERSPECIFIED_RE.match(clean_q):
        return HybridRouteDecision(
            role=selected_role or "coach",
            action=explicit_action,
            panel_intent=None,
            tier_used="clarification_gate",
            confidence=0.25,
            needs_clarification=True,
            clarification_options=(
                "核心技术概念与机制精讲（Concept Coaching）",
                "作答逻辑挑刺与点评（Critique）",
                "多轮追问模拟面试（Mock Interview）",
            ),
            matched_rule_id=None,
            rationale="Utterance is pronoun-only / underspecified without an actionable subject or target workflow.",
            alternatives=(
                {"option": "coach:explain", "confidence": 0.25},
                {"option": "coach:critique", "confidence": 0.22},
            ),
        )

    if _CONFLICTING_MULTI_INTENT_RE.search(clean_q):
        ranked_amb = _score_semantic_prototypes(clean_q)
        opts = [
            _INTENT_HUMAN_LABELS.get(k, f"{k[0]}:{k[1]}")
            for k, _ in ranked_amb[:2]
        ] or ["正式组卷诊断考试（Exam）", "导入归档面经素材（Import Notes）"]
        return HybridRouteDecision(
            role=selected_role or "coach",
            action="explain",
            panel_intent=None,
            tier_used="clarification_gate",
            confidence=0.42,
            needs_clarification=True,
            clarification_options=tuple(opts),
            matched_rule_id=None,
            rationale="User explicitly expressed hesitation between multiple competing workflows; requesting disambiguation.",
            alternatives=tuple(
                {"option": f"{k[0]}:{k[1]}:{k[2] or 'none'}", "confidence": round(sc, 4)}
                for k, sc in ranked_amb[:3]
            ),
        )

    # Tier 1: Deterministic fast-path (0 ms latency)
    if explicit_action != "explain":
        return HybridRouteDecision(
            role=selected_role or "coach",
            action=explicit_action,
            panel_intent=None,
            tier_used="deterministic_rule",
            confidence=1.0,
            needs_clarification=False,
            clarification_options=(),
            matched_rule_id=f"explicit_action:{explicit_action}",
            rationale=f"Explicit caller action {explicit_action!r} honoured with 0ms deterministic fast-path.",
            alternatives=(),
        )

    t1 = parse_prompt_shared(clean_q, selected_role=selected_role)
    if t1["kind"] == "select":
        return HybridRouteDecision(
            role=t1["role"],
            action="explain",
            panel_intent=t1["intent"],
            tier_used="deterministic_rule",
            confidence=1.0,
            needs_clarification=False,
            clarification_options=(),
            matched_rule_id=f"slash_select:{t1['role']}",
            rationale="Explicit slash role command.",
            alternatives=(),
        )

    if t1["rule_id"] is not None or t1["action"] != "explain":
        return HybridRouteDecision(
            role=t1["role"],
            action=t1["action"],
            panel_intent=t1["intent"],
            tier_used="deterministic_rule",
            confidence=1.0,
            needs_clarification=False,
            clarification_options=(),
            matched_rule_id=t1["rule_id"] or f"teaching_action:{t1['action']}",
            rationale=f"Matched shared deterministic rule ({t1['rule_id'] or t1['action']}).",
            alternatives=(),
        )

    # Tier 2a: Live Flash Structured Classifier (strictly bounded <= 3.0s & <= 120 tokens) when configured
    if (
        flash_llm_config
        and flash_llm_config.get("api_key")
        and flash_llm_config.get("base_url")
        and flash_llm_config.get("model")
    ):
        try:
            adapter = AgentAdapter()
            structured = await asyncio.wait_for(
                adapter.complete_structured(
                    prompt_messages(FLASH_INTENT_ROUTER_SYSTEM, clean_q[:600]),
                    FlashIntentClassification,
                    cfg={**flash_llm_config, "output_limit": 120},
                    repair_shots=0,
                    timeout=2.8,
                    stream=False,
                    total_timeout=3.0,
                ),
                timeout=3.2,
            )
            if structured.ok and structured.parsed is not None:
                parsed: FlashIntentClassification = structured.parsed
                if parsed.is_ambiguous or parsed.confidence < CLARIFICATION_CONFIDENCE_FLOOR:
                    return HybridRouteDecision(
                        role=selected_role or "coach",
                        action="explain",
                        panel_intent=None,
                        tier_used="clarification_gate",
                        confidence=round(parsed.confidence, 4),
                        needs_clarification=True,
                        clarification_options=(
                            _INTENT_HUMAN_LABELS.get((parsed.role, parsed.action, parsed.panel_intent), f"{parsed.role}:{parsed.action}"),
                            "核心技术概念与机制精讲（Concept Coaching）",
                        ),
                        matched_rule_id=None,
                        rationale=parsed.rationale,
                        alternatives=({"option": f"{parsed.role}:{parsed.action}", "confidence": round(parsed.confidence, 4)},),
                    )
                return HybridRouteDecision(
                    role=selected_role or parsed.role,
                    action=parsed.action,
                    panel_intent=parsed.panel_intent,
                    tier_used="flash_classifier",
                    confidence=round(parsed.confidence, 4),
                    needs_clarification=False,
                    clarification_options=(),
                    matched_rule_id=None,
                    rationale=parsed.rationale,
                    alternatives=(),
                )
        except Exception:
            pass

    # Tier 2b: Deterministic Hybrid Semantic Prototype Scorer (offline / Flash-unavailable fallback)
    ranked = _score_semantic_prototypes(clean_q)
    if ranked and ranked[0][1] >= CLARIFICATION_CONFIDENCE_FLOOR:
        best_key, best_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        # If top-2 distinct intents are nearly tied within 0.04, trigger Tier 3 clarification!
        if second_score >= CLARIFICATION_CONFIDENCE_FLOOR and (best_score - second_score) < 0.04:
            k2 = ranked[1][0]
            return HybridRouteDecision(
                role=selected_role or "coach",
                action="explain",
                panel_intent=None,
                tier_used="clarification_gate",
                confidence=round(best_score, 4),
                needs_clarification=True,
                clarification_options=(
                    _INTENT_HUMAN_LABELS.get(best_key, f"{best_key[0]}:{best_key[1]}"),
                    _INTENT_HUMAN_LABELS.get(k2, f"{k2[0]}:{k2[1]}"),
                ),
                matched_rule_id=None,
                rationale="Top-2 colloquial intents have near-identical confidence; asking user to clarify.",
                alternatives=tuple(
                    {"option": f"{k[0]}:{k[1]}:{k[2] or 'none'}", "confidence": round(sc, 4)}
                    for k, sc in ranked[:3]
                ),
            )
        return HybridRouteDecision(
            role=selected_role or best_key[0],
            action=best_key[1],
            panel_intent=best_key[2],
            tier_used="semantic_prototype",
            confidence=round(best_score, 4),
            needs_clarification=False,
            clarification_options=(),
            matched_rule_id=None,
            rationale=f"Classified colloquial long-tail intent via semantic prototype ({best_key[0]}:{best_key[1]}).",
            alternatives=tuple(
                {"option": f"{k[0]}:{k[1]}:{k[2] or 'none'}", "confidence": round(sc, 4)}
                for k, sc in ranked[1:3]
            ),
        )

    # Default clean conceptual explanation (`coach:explain`)
    return HybridRouteDecision(
        role=selected_role or "coach",
        action="explain",
        panel_intent=None,
        tier_used="deterministic_rule",
        confidence=0.85,
        needs_clarification=False,
        clarification_options=(),
        matched_rule_id="default_concept_explain",
        rationale="Direct conceptual question routed to default coach explanation.",
        alternatives=tuple(
            {"option": f"{k[0]}:{k[1]}:{k[2] or 'none'}", "confidence": round(sc, 4)}
            for k, sc in ranked[:2]
        ),
    )


async def record_routing_decision(
    session: Any,
    *,
    workspace_id: int,
    message_id: int | None,
    attempt: int = 1,
    question: str,
    decision: HybridRouteDecision,
) -> int | None:
    """Persist a `DecisionRecord` for observability when `session` is a real `AsyncSession`."""
    if not isinstance(session, AsyncSession):
        return None
    short_code = (
        f"RT-{message_id}-{attempt}"
        if message_id is not None
        else f"RT-{uuid4().hex[:10].upper()}"
    )[:32]
    existing = await session.scalar(
        select(DecisionRecord.id).where(DecisionRecord.short_code == short_code)
    )
    if existing is not None:
        return int(existing)

    rec = DecisionRecord(
        short_code=short_code,
        workspace_id=workspace_id,
        trace_id=None,
        question=(question or "")[:500],
        chosen=f"{decision.role}:{decision.action}" + (f":{decision.panel_intent}" if decision.panel_intent else ""),
        alternatives=list(decision.alternatives),
        evidence_refs=[
            {
                "tier_used": decision.tier_used,
                "confidence": decision.confidence,
                "matched_rule_id": decision.matched_rule_id,
                "needs_clarification": decision.needs_clarification,
                "router_version": INTENT_ROUTER_VERSION,
            }
        ],
        rationale=decision.rationale,
    )
    session.add(rec)
    await session.flush()
    return rec.id
