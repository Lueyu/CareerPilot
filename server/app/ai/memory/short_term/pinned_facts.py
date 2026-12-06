"""长对话不可截断钉住事实（Pinned Facts）提取、槽位更新与模型定义（C2）。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

EPOCH_CHUNK_SIZE = 6
RECENT_TURN_WINDOW = 6
MAX_PINNED_FACTS = 24
MAX_FACT_CHARS = 180

FactCategory = Literal[
    "user_identity",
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
        "user_identity",
        "user_identity",
        re.compile(
            r"(?:(?:我叫|我是|本人是|名字是)[\u4e00-\u9fffA-Za-z0-9_·-]{1,24}|"
            r"(?:这个|本)系统的?(?:开发者|作者|负责人|维护者|架构师)|"
            r"\b(?:my\s+name\s+is|i\s+am\s+(?:the\s+)?(?:developer|creator|author|owner|maintainer))\b)",
            re.I,
        ),
    ),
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
    if category == "user_identity":
        return "user_identity"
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

