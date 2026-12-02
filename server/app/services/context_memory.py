"""C2 Long-Conversation Context Memory: Pinned Facts + Epoch-Chunked Rolling Summary + D6 Shrink Refit.

Replaces mechanical prefix slicing (``[:180]`` / ``[:1400]``) in ``study_chat`` with:
1. Never-truncated **Pinned Facts** (goals, negative constraints, format/scope rules, numeric SLAs)
   extracted deterministically (with optional LLM structured refresh) and stored in
   ``StudySession.context["pinned_facts"]``.
2. Threshold-triggered **Epoch-Chunked Rolling Summary** backed by Pydantic structured output
   (``RollingSummary`` via ``run_structured_completion`` under ``BillingScope``) with a fast
   deterministic structured fallback, persisted in ``StudySession.context["rolling_summary"]``.
   Compacting only closed fixed-size chunks (``EPOCH_CHUNK_SIZE = 6``) preserves C3 prefix cache
   stability across turns inside an epoch.
3. Priority-ordered budget fitting & one-shot **D6 Context Shrink Refit** that trims verbose RAG
   ``materials`` and older unpinned turns before ever touching ``pinned_facts`` or
   ``rolling_summary``.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import hashlib
import json
import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.services.llm import AgentAdapter
from app.services.private_model_billing import BillingScope
from app.services.structured_output import run_structured_completion
from app.services.untrusted_source import source_json

EPOCH_CHUNK_SIZE = 6
RECENT_TURN_WINDOW = 6
MAX_PINNED_FACTS = 24
MAX_FACT_CHARS = 180

FactCategory = Literal[
    "target_role",
    "format_constraint",
    "technical_scope",
    "numeric_sla",
    "rejection",
]


class PinnedFact(BaseModel):
    slot: str = Field(min_length=1, max_length=64)
    category: FactCategory
    statement: str = Field(min_length=1, max_length=MAX_FACT_CHARS)
    source_message_id: int | None = None


class RollingSummary(BaseModel):
    covered_until_message_id: int = 0
    covered_turn_count: int = 0
    topics_covered: list[str] = Field(default_factory=list, max_length=8)
    user_mastery_and_gaps: list[str] = Field(default_factory=list, max_length=8)
    open_questions: list[str] = Field(default_factory=list, max_length=6)
    commitments_and_constraints: list[str] = Field(default_factory=list, max_length=8)
    summary_prose: str = Field(default="", max_length=600)


ROLLING_SUMMARY_SYSTEM = (
    "You maintain a lossless structured Rolling Summary for an engineering interview coaching dialogue.\n"
    "Given the optional prior RollingSummary, the immutable PinnedFacts constraints, and a closed chronological "
    "chunk of dialogue turns being compacted out of the raw prompt window, produce an updated RollingSummary JSON.\n"
    "Rules:\n"
    "- Merge prior topics, verified mastery/gaps, open unresolved questions, and concrete numbers/decisions.\n"
    "- Preserve every technical entity name, error code, complexity figure, and numeric threshold verbatim.\n"
    "- Do NOT invent facts or copy PinnedFacts verbatim unless needed to ground a commitment.\n"
    "- Keep summary_prose concise (<= 550 characters) and output ONLY valid JSON matching the schema."
)

_CLAUSE_SPLIT_RE = re.compile(r"(?:\n+|(?<=[。！？；;!?]))\s*")

_FACT_EXTRACTORS: tuple[tuple[FactCategory, str, re.Pattern[str]], ...] = (
    (
        "target_role",
        "target_role",
        re.compile(
            r"(?:我的?(?:求职)?目标(?:岗位|职位|方向|公司|团队)|(?:准备|正在|计划|想)面(?:试)?|应聘|冲刺|targeting|aiming\s+for|interviewing\s+for|my\s+role\s+is)",
            re.I,
        ),
    ),
    (
        "format_constraint",
        "format_style",
        re.compile(
            r"(?:(?:请)?(?:只|仅|必须|务必|严格|禁止|不要|别|不要给我|不用|无需|avoid|never|do\s+not|don't|strictly|only\s+use)"
            r".{0,24}?(?:伪代码|画图|图表|英文|中文|源码|真实代码|代码实现|公式|八股|比喻|简短|分点|表格|字以内|words?|lines?|pseudocode|diagrams?|source\s+code)|"
            r"控制在\s*\d+\s*字以?[内下]|(?:no|without)\s+(?:pseudocode|diagrams?|mermaid|fluff)|under\s+\d+\s+words)",
            re.I,
        ),
    ),
    (
        "rejection",
        "rejection_scope",
        re.compile(
            r"(?:(?:不再(?:考虑|采用|使用|用)?|不要|别|禁止|排除|不用|不使用|不考虑|别用|停止使用|skip|exclude|no\s+longer\s+use|don't\s+use|avoid\s+using)"
            r"\s*[A-Za-z0-9\u4e00-\u9fff_.+#-]{2,32})",
            re.I,
        ),
    ),
    (
        "technical_scope",
        "tech_stack",
        re.compile(
            r"(?:(?:只|仅|限定|基于|使用|采用|技术栈是?|环境是?|项目用(?:的|了)?|we\s+use|stack\s+is|strictly\s+on|postgres(?:ql)?\s*\d+|pgvector|python\s*3\.\d+|asyncio|kubernetes|kafka|vllm|tensorrt))",
            re.I,
        ),
    ),
    (
        "numeric_sla",
        "numeric_constraint",
        re.compile(
            r"(?:(?:P9[059]|latency|TTFT|TPOT|QPS|RPS|SLA|VRAM|RAM|GPU|budget|预算|显存|延迟|吞吐|并发|超时|配额)"
            r"[^。\n;；]{0,20}?(?:<=|>=|<|>|=|:|控制在|小于|不超过|至少|达到)?\s*\d+(?:\.\d+)?\s*(?:ms|s|秒|分钟|GB|MB|k|K|万|元|CNY|USD|%|x|倍|QPS|RPS)?)",
            re.I,
        ),
    ),
)

_QUESTION_ONLY_RE = re.compile(r"^\s*(?:请问|什么是|为什么|为何|怎么|如何|what\s+is|why\s+does|how\s+does).*[?？]\s*$", re.I)
_CORRECTION_RE = re.compile(r"(?:改成|改为|换成|调整为|更正|不再|switched\s+to|instead\s+of|no\s+longer)", re.I)
_TERM_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.:/-]{2,32}|[\u4e00-\u9fff]{2,12}")
_NUMERIC_TOKEN_RE = re.compile(r"(?:P9[059]\s*[<=>]+\s*\d+(?:\.\d+)?\s*\w*|\d+(?:\.\d+)?\s*(?:ms|s|GB|MB|TB|QPS|RPS|CNY|元|字|轮|%|k|K|M))")


def _clean_statement(text: str) -> str:
    compact = re.sub(r"\s+", " ", (text or "").strip())
    return compact[:MAX_FACT_CHARS].strip()


_REJECT_TARGET_RE = re.compile(
    r"(?:不再(?:考虑|采用|使用|用)?|不用|不使用|不考虑|不要再?用?|别用|禁止(?:使用)?|排除|停止使用|"
    r"exclude|avoid(?:\s+using)?|skip|don't\s+use|no\s+longer\s+use)\s*"
    r"([A-Za-z][A-Za-z0-9_.+#-]{1,24}|[\u4e00-\u9fff]{2,10})",
    re.I,
)


def _rejection_target(clause: str) -> str | None:
    m = _REJECT_TARGET_RE.search(clause)
    if not m:
        return None
    return m.group(1).strip().lower()


def _slot_key(category: FactCategory, prefix: str, clause: str) -> str:
    if category == "target_role":
        return "target_role"
    if category == "format_constraint":
        lower = clause.lower()
        if any(k in lower for k in ("伪代码", "pseudocode", "源码", "source code")):
            return "format:code_style"
        if any(k in lower for k in ("画图", "diagram", "mermaid")):
            return "format:diagram_policy"
        if any(k in lower for k in ("字以内", "words", "简洁")):
            return "format:length_cap"
        if any(k in lower for k in ("英文", "中文", "english", "chinese")):
            return "format:language"
    if category == "rejection":
        target = _rejection_target(clause)
        if target:
            return f"reject:{target}"
    if category == "numeric_sla":
        m = re.search(r"(P9[059]|TTFT|TPOT|QPS|RPS|SLA|VRAM|RAM|GPU|budget|预算|显存|延迟|吞吐|并发|超时)", clause, re.I)
        if m:
            return f"sla:{m.group(1).lower()}"
    digest_basis = re.sub(r"\s+", "", clause.lower())[:28]
    return f"{prefix}:{digest_basis}"


def load_pinned_facts(context: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    raw = (context or {}).get("pinned_facts")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen_slots: set[str] = set()
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        try:
            validated = PinnedFact.model_validate(item).model_dump()
        except Exception:
            continue
        if validated["slot"] in seen_slots:
            continue
        seen_slots.add(validated["slot"])
        out.append(validated)
    return out[:MAX_PINNED_FACTS]


def _supersede_rejected_slots(
    by_slot: dict[str, dict[str, Any]],
    order: list[str],
    slot: str,
    stmt: str,
) -> None:
    target = _rejection_target(stmt)
    if not target:
        return
    superseded_slots = [
        old_slot
        for old_slot, old_val in by_slot.items()
        if old_slot != slot
        and old_val.get("category") != "rejection"
        and target in str(old_val.get("statement") or "").lower()
    ]
    for old_slot in superseded_slots:
        by_slot.pop(old_slot, None)
        if old_slot in order:
            order.remove(old_slot)


def extract_pinned_facts_from_turns(
    turns: Sequence[Mapping[str, Any]],
    existing: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Deterministically extract & update non-truncatable Pinned Facts from user turns.

    Returns ``(updated_facts, changed)`` where unchanged facts keep identical order & content
    for C3 prefix-cache stability.
    """
    baseline = load_pinned_facts({"pinned_facts": list(existing or [])})
    by_slot: dict[str, dict[str, Any]] = {f["slot"]: dict(f) for f in baseline}
    order: list[str] = [f["slot"] for f in baseline]

    for turn in turns:
        speaker = turn.get("speaker") or turn.get("role") or "user"
        if speaker != "user":
            continue
        raw_text = str(turn.get("text") or turn.get("content") or "").strip()
        if not raw_text:
            continue
        msg_id = turn.get("id")
        clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(raw_text) if c and c.strip()]
        for clause in clauses:
            if len(clause) < 4:
                continue
            is_correction = bool(_CORRECTION_RE.search(clause))
            matched = False
            for category, prefix, pattern in _FACT_EXTRACTORS:
                if not pattern.search(clause):
                    continue
                if category == "technical_scope" and _QUESTION_ONLY_RE.match(clause):
                    continue
                stmt = _clean_statement(clause)
                slot = _slot_key(category, prefix, stmt)
                if category == "rejection" or is_correction:
                    _supersede_rejected_slots(by_slot, order, slot, stmt)
                prev = by_slot.get(slot)
                if prev is not None and not is_correction and category not in ("format_constraint", "target_role", "numeric_sla"):
                    # Keep distinct specific clauses if non-singleton and different statement.
                    if prev["statement"] != stmt:
                        digest = hashlib.sha1(stmt.encode("utf-8")).hexdigest()[:8]
                        slot = f"{prefix}:{digest}"
                new_entry = PinnedFact(
                    slot=slot,
                    category=category,
                    statement=stmt,
                    source_message_id=int(msg_id) if isinstance(msg_id, int) and not isinstance(msg_id, bool) else None,
                ).model_dump()
                if slot not in by_slot:
                    order.append(slot)
                by_slot[slot] = new_entry
                matched = True
                break
            if not matched and is_correction and len(clause) <= 140:
                stmt = _clean_statement(clause)
                slot = _slot_key("rejection", "correction", stmt)
                _supersede_rejected_slots(by_slot, order, slot, stmt)
                if slot not in by_slot:
                    order.append(slot)
                by_slot[slot] = PinnedFact(
                    slot=slot,
                    category="rejection",
                    statement=stmt,
                    source_message_id=int(msg_id) if isinstance(msg_id, int) and not isinstance(msg_id, bool) else None,
                ).model_dump()

    # Keep newest MAX_PINNED_FACTS slots if overflowing while preserving canonical order.
    if len(order) > MAX_PINNED_FACTS:
        kept = order[-MAX_PINNED_FACTS:]
        result = [by_slot[s] for s in kept]
    else:
        result = [by_slot[s] for s in order]

    changed = result != baseline
    return result, changed


def load_rolling_summary(context: Mapping[str, Any] | None) -> dict[str, Any] | None:
    raw = (context or {}).get("rolling_summary")
    if not isinstance(raw, Mapping):
        return None
    try:
        return RollingSummary.model_validate(raw).model_dump()
    except Exception:
        return None


def _dedupe_extend(dest: list[str], items: Sequence[str], limit: int) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in [*dest, *items]:
        cleaned = re.sub(r"\s+", " ", str(raw or "").strip())
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        out.append(cleaned[:160])
        if len(out) >= limit:
            break
    return out


def summarize_turns_deterministic(
    evicted_turns: Sequence[Mapping[str, Any]],
    *,
    prior_summary: Mapping[str, Any] | None = None,
    pinned_facts: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build or merge a structured RollingSummary without an LLM call."""
    prior = load_rolling_summary({"rolling_summary": prior_summary}) or RollingSummary().model_dump()
    topics: list[str] = list(prior.get("topics_covered") or [])
    mastery_gaps: list[str] = list(prior.get("user_mastery_and_gaps") or [])
    open_qs: list[str] = list(prior.get("open_questions") or [])
    commitments: list[str] = list(prior.get("commitments_and_constraints") or [])

    last_id = int(prior.get("covered_until_message_id") or 0)
    added_turns = 0
    for turn in evicted_turns:
        tid = turn.get("id")
        if isinstance(tid, int) and not isinstance(tid, bool):
            last_id = max(last_id, tid)
        added_turns += 1
        speaker = turn.get("speaker") or turn.get("role") or "user"
        text = re.sub(r"\s+", " ", str(turn.get("text") or turn.get("content") or "").strip())
        if not text:
            continue
        first_clause = text.split("。")[0].split("\n")[0][:120].strip()
        if speaker == "user":
            if "?" in text or "？" in text:
                open_qs = _dedupe_extend(open_qs, [first_clause], 6)
            terms = [m.group(0) for m in _TERM_RE.finditer(first_clause) if len(m.group(0)) >= 3]
            if terms:
                topics = _dedupe_extend(topics, [", ".join(terms[:3])], 8)
            else:
                topics = _dedupe_extend(topics, [first_clause[:80]], 8)
            nums = _NUMERIC_TOKEN_RE.findall(text)
            if nums:
                commitments = _dedupe_extend(commitments, [f"{first_clause[:64]} ({'; '.join(nums[:3])})"], 8)
        else:
            if any(k in text for k in ("待加强", "遗漏", "误区", "缺口", "注意", "关键在于", "总结", "结论")):
                mastery_gaps = _dedupe_extend(mastery_gaps, [first_clause[:120]], 8)
            elif first_clause:
                topics = _dedupe_extend(topics, [first_clause[:80]], 8)

    if pinned_facts:
        for f in pinned_facts:
            if f.get("category") in ("numeric_sla", "technical_scope"):
                commitments = _dedupe_extend(commitments, [str(f.get("statement") or "")], 8)

    # Clear open questions if many turns followed or cap conservatively
    prose_parts = []
    if topics:
        prose_parts.append("已讨论主题: " + "；".join(topics[:4]))
    if commitments:
        prose_parts.append("关键约束/决策: " + "；".join(commitments[:3]))
    if mastery_gaps:
        prose_parts.append("重点反馈: " + "；".join(mastery_gaps[:3]))
    if open_qs:
        prose_parts.append("待跟进问题: " + "；".join(open_qs[-2:]))
    summary_prose = " | ".join(prose_parts)[:600] or "早期对话摘要已压缩。"

    return RollingSummary(
        covered_until_message_id=last_id,
        covered_turn_count=int(prior.get("covered_turn_count") or 0) + added_turns,
        topics_covered=topics[:8],
        user_mastery_and_gaps=mastery_gaps[:8],
        open_questions=open_qs[:6],
        commitments_and_constraints=commitments[:8],
        summary_prose=summary_prose,
    ).model_dump()


async def compact_session_memory_epoch(
    turns: Sequence[Mapping[str, Any]],
    *,
    context: Mapping[str, Any],
    adapter: AgentAdapter | None = None,
    llm_config: Mapping[str, Any] | None = None,
    billing_scope: BillingScope | None = None,
    chunk_size: int = EPOCH_CHUNK_SIZE,
    recent_window: int = RECENT_TURN_WINDOW,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any]]:
    """Update pinned_facts and compact any closed epoch chunk of older turns.

    Returns ``(pinned_facts, rolling_summary, telemetry)``.
    """
    existing_facts = load_pinned_facts(context)
    pinned_facts, facts_changed = extract_pinned_facts_from_turns(turns, existing_facts)
    prior_summary = load_rolling_summary(context)
    covered_until = int((prior_summary or {}).get("covered_until_message_id") or 0)

    older_candidates = list(turns[:-recent_window]) if len(turns) > recent_window else []
    uncovered = [
        t
        for t in older_candidates
        if (isinstance(t.get("id"), int) and t["id"] > covered_until) or t.get("id") is None
    ]
    telemetry: dict[str, Any] = {
        "pinned_facts_count": len(pinned_facts),
        "facts_updated": facts_changed,
        "epoch_compacted": False,
        "compaction_mode": "noop",
        "newly_compacted_turns": 0,
    }
    if len(uncovered) < chunk_size:
        return pinned_facts, prior_summary, telemetry

    compacted_count = (len(uncovered) // chunk_size) * chunk_size
    chunk = uncovered[:compacted_count]
    new_summary: dict[str, Any] | None = None

    if adapter is not None and llm_config is not None and llm_config.get("model"):
        payload = {
            "prior_summary": prior_summary,
            "pinned_facts": [f["statement"] for f in pinned_facts],
            "turns_chunk": [
                {
                    "id": t.get("id"),
                    "speaker": t.get("speaker") or t.get("role") or "user",
                    "text": str(t.get("text") or t.get("content") or "")[:1200],
                }
                for t in chunk
            ],
        }
        summary_cfg = {**dict(llm_config), "output_limit": int(llm_config.get("output_limit") or 800)}
        try:
            res = await run_structured_completion(
                adapter,
                [
                    {"role": "system", "content": ROLLING_SUMMARY_SYSTEM},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                RollingSummary,
                cfg=summary_cfg,
                repair_shots=1,
                billing_scope=billing_scope,
                prompt_bundle="study_chat.rolling_summary",
                span_name="context.rolling_summary",
                timeout=15.0,
            )
            if res.ok and res.parsed is not None:
                parsed = res.parsed.model_dump()
                last_chunk_id = max(
                    (int(t["id"]) for t in chunk if isinstance(t.get("id"), int) and not isinstance(t.get("id"), bool)),
                    default=covered_until,
                )
                # Always advance cursor deterministically from chunk IDs so hallucinated LLM integers cannot freeze future epochs.
                parsed["covered_until_message_id"] = last_chunk_id
                parsed["covered_turn_count"] = int((prior_summary or {}).get("covered_turn_count") or 0) + len(chunk)
                new_summary = RollingSummary.model_validate(parsed).model_dump()
                telemetry["compaction_mode"] = f"llm_{res.mode}"
                telemetry["compaction_usage"] = res.usage
        except (OSError, ValueError, RuntimeError) as exc:
            logging.getLogger(__name__).warning("rolling summary LLM compaction skipped (%s)", type(exc).__name__)
            new_summary = None

    if new_summary is None:
        new_summary = summarize_turns_deterministic(chunk, prior_summary=prior_summary, pinned_facts=pinned_facts)
        telemetry["compaction_mode"] = "deterministic"

    telemetry["epoch_compacted"] = True
    telemetry["newly_compacted_turns"] = len(chunk)
    telemetry["covered_until_message_id"] = new_summary["covered_until_message_id"]
    return pinned_facts, new_summary, telemetry


def fit_c2_messages(
    data: Mapping[str, Any],
    question: str,
    instruction: str,
    capacity: int,
    *,
    tools=None,
    language: str = "zh-CN",
    provider: str | None = None,
    model: str | None = None,
    token_counter: Callable[..., int],
    inst_tokens: int,
    tools_tokens: int,
    tail: str,
    shrink_ratio: float | None = None,
    target_prompt_limit: int | None = None,
) -> list[dict[str, Any]]:
    """Budgeted message assembly with never-truncated Pinned Facts & structured Rolling Summary.

    Priority retention order under tight context windows:
    1. System instruction + ``pinned_facts`` (NEVER truncated) + latest user question.
    2. ``rolling_summary`` (structured recap covering evicted earlier turns).
    3. Recent verbatim dialogue turns (newest first; evicted turns fold into ``rolling_summary``).
    4. Retrieved ``materials`` (code/RAG excerpts — trimmed cleanly before sacrificing ``pinned_facts``).
    """
    material = dict(data)
    turns = [
        {"id": t.get("id"), "speaker": t.get("speaker", "user"), "text": str(t.get("text") or "")}
        for t in material.pop("turns", [])
    ]
    raw_materials = [dict(m) for m in (material.get("materials") or []) if isinstance(m, Mapping)]
    if raw_materials:
        material["materials"] = raw_materials

    all_for_facts = [*turns]
    if question.strip():
        all_for_facts.append({"id": None, "speaker": "user", "text": question})
    pinned = extract_pinned_facts_from_turns(all_for_facts, load_pinned_facts(material))[0]
    if pinned:
        material["pinned_facts"] = [{"category": f["category"], "statement": f["statement"]} for f in pinned]

    existing_summary = load_rolling_summary(material)
    evicted_buffer: list[dict[str, Any]] = []

    def render() -> list[dict[str, Any]]:
        envelope = dict(material)
        if evicted_buffer:
            envelope["rolling_summary"] = summarize_turns_deterministic(
                evicted_buffer,
                prior_summary=existing_summary,
                pinned_facts=pinned,
            )
            envelope["earlier_excerpts"] = [
                {"id": old["id"], "speaker": old["speaker"], "compacted": True}
                for old in evicted_buffer[-12:]
            ]
        elif existing_summary is not None:
            envelope["rolling_summary"] = existing_summary
        envelope["recent_turn_ids"] = [t["id"] for t in turns if t.get("id") is not None]
        ctx_json = source_json(envelope)
        final_user = f"<context_materials>\n{ctx_json}\n</context_materials>\n\n{tail}"
        msgs: list[dict[str, Any]] = [{"role": "system", "content": instruction}]
        for t in turns:
            role = "assistant" if t["speaker"] == "assistant" else "user"
            msgs.append({"role": role, "content": t["text"]})
        msgs.append({"role": "user", "content": final_user})
        return msgs

    effective_capacity = int(capacity * shrink_ratio) if shrink_ratio is not None else capacity
    limit = max(inst_tokens + tools_tokens + 128, effective_capacity - 1500)
    if target_prompt_limit is not None:
        limit = min(limit, max(inst_tokens + tools_tokens + 128, int(target_prompt_limit)))
    is_shrinking = shrink_ratio is not None or target_prompt_limit is not None
    result = render()

    def _tokens(msgs: list[dict[str, Any]]) -> int:
        return token_counter(msgs, tools=tools, provider=provider, model=model)

    min_verbatim_turns = 2 if not is_shrinking else 1
    while _tokens(result) > limit and len(turns) > min_verbatim_turns:
        old = turns.pop(0)
        evicted_buffer.append(old)
        result = render()

    # Next trim verbose RAG/code materials text before truncating structured summary or recent turns.
    if _tokens(result) > limit and material.get("materials"):
        trimmed_mats = []
        for idx, mat in enumerate(material["materials"]):
            if idx >= 4 and len(material["materials"]) > 4:
                continue
            item = dict(mat)
            txt = str(item.get("text") or "")
            item["text"] = txt[: (360 if is_shrinking else 700)]
            trimmed_mats.append(item)
        material["materials"] = trimmed_mats
        result = render()

    if _tokens(result) > limit and is_shrinking and material.get("materials"):
        material["materials"] = [{"kind": m.get("kind"), "label": m.get("label"), "text": str(m.get("text") or "")[:140]} for m in material["materials"][:2]]
        result = render()

    if _tokens(result) > limit:
        cap_turn_chars = 600 if is_shrinking else 1400
        turns = [{**t, "text": t["text"][:cap_turn_chars]} for t in turns[-min_verbatim_turns:]]
        if "earlier_excerpts" in material:
            material["earlier_excerpts"] = (material.get("earlier_excerpts") or [])[-3:]
        result = render()

    return result


def compact_react_messages_for_retry(
    react_messages: Sequence[Mapping[str, Any]],
    *,
    keep_recent_tail: int = 2,
    max_tool_chars: int = 240,
    max_recent_tool_chars: int = 600,
) -> list[dict[str, Any]]:
    """Shrink bulky ReAct tool outputs for a D6 one-shot context-overflow retry.

    Preserves message 0 (system prompt), original user context/question, and pinned facts inside
    ``<context_materials>``, while compacting oversized ``tool`` outputs cleanly.
    """
    copied = [dict(m) for m in react_messages]
    if len(copied) <= 3:
        return copied
    cutoff = max(2, len(copied) - keep_recent_tail)
    out: list[dict[str, Any]] = []
    for idx, msg in enumerate(copied):
        if msg.get("role") == "tool":
            content = str(msg.get("content") or "")
            cap = max_tool_chars if idx < cutoff else max_recent_tool_chars
            if len(content) > cap:
                msg = {
                    **msg,
                    "content": content[:cap] + "\n...[compacted tool observation due to context budget]",
                }
        out.append(msg)
    return out
