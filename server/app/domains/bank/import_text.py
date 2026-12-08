"""Shared text-only parsing for interview imports."""

import json
import re
from typing import Any


def read_json(content: str) -> Any:
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*|```$", "", text, flags=re.MULTILINE).strip()
    data: Any
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # 容错: 截取第一个 [ 或 { 到最后一个 ] 或 }
        start = min([i for i in (text.find("["), text.find("{")) if i >= 0], default=-1)
        end = max(text.rfind("]"), text.rfind("}"))
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return data


QA_HEAD = re.compile(r"^\s*(?:#{1,6}\s+)?(?:问|问题|[Qq])\s*[:：]\s*(.+)$")
NUMBERED_HEAD = re.compile(
    r"^\s*(?:#{1,6}\s+)?(?:(?:[Qq]|问|问题)?\s*[0-9]{1,2}\s*[.、):：]|[\(（][0-9]{1,2}[\)）])\s*(\S.+)$"
)
ANSWER_HEAD = re.compile(r"^\s*(?:答案|答|[Aa])\s*[:：]\s*")
MARKDOWN_QUESTION = re.compile(r"^\s*#{1,6}\s+(.+[？?])\s*$")

_NOISE_TITLE_RE = re.compile(
    r"^(?:#|\(|（|反问|很多小问题|小问题忘记|记不清|忘记了|忘了|其他忘了|大概这些|面经分享|总体感受|面试感受|总结一下|hr面|hr\s*面|一面结束|二面结束)",
    re.I,
)
_NOISE_CONTAINS_RE = re.compile(r"(?:忘记了|记不清了|反问\s*\d*\s*(?:min|分钟)?)", re.I)
_HASHTAG_LINE_RE = re.compile(r"^\s*(?:#[^\s#]+[\s]*)+$")
_PAREN_META_START_RE = re.compile(r"^\s*[\(（]")
_CLOCK_TIME_LINE_RE = re.compile(r"^\s*[0-2]?\d\s*[:：]\s*[0-5]\d(?:\s*[:：]\s*[0-5]\d)?\s*$")
_MEANINGFUL_TEXT_RE = re.compile(r"[A-Za-z\u4e00-\u9fff]")


def split_interview_noise(items: list[dict[str, Any]], raw_text: str = "") -> tuple[list[dict[str, Any]], list[str]]:
    """Separate non-question meta lines (hashtags, interviewer pace notes, 'forgot', 'Q&A 2min') from real questions."""
    kept: list[dict[str, Any]] = []
    notes: list[str] = []

    def _add_note(val: str) -> None:
        cleaned = re.sub(r"\s+", " ", (val or "").strip())
        if cleaned and cleaned not in notes:
            notes.append(cleaned[:300])

    for item in items:
        title = str(item.get("title") or "").strip()
        answer = str(item.get("answer") or item.get("draft_answer") or "").strip()

        # Strip trailing hashtags / parenthetical interviewer impressions appended to the answer tail
        if answer:
            kept_ans_lines: list[str] = []
            meta_buf: list[str] = []
            in_meta_tail = False
            for ln in answer.splitlines():
                s = ln.strip()
                if not s:
                    if not in_meta_tail:
                        kept_ans_lines.append(ln)
                    continue
                if _HASHTAG_LINE_RE.match(s):
                    in_meta_tail = True
                    _add_note(s)
                    continue
                if _PAREN_META_START_RE.match(s) and any(
                    kw in s for kw in ("面试官", "追问", "打断", "清单", "1h", "半小时", "很累", "感觉", "往复")
                ):
                    in_meta_tail = True
                    meta_buf.append(s)
                    continue
                if in_meta_tail:
                    meta_buf.append(s)
                else:
                    kept_ans_lines.append(ln)
            if meta_buf:
                _add_note(" ".join(meta_buf))
            answer = "\n".join(kept_ans_lines).strip()

        is_noise = (
            not title
            or not _MEANINGFUL_TEXT_RE.search(title)
            or bool(_HASHTAG_LINE_RE.match(title))
            or bool(_NOISE_TITLE_RE.match(title))
            or (len(title) <= 18 and bool(_NOISE_CONTAINS_RE.search(title)))
        )
        if is_noise:
            if title:
                _add_note(title)
            if answer:
                _add_note(answer)
            continue

        updated = {**item, "title": title}
        if "answer" in updated:
            updated["answer"] = answer
        if "draft_answer" in updated:
            updated["draft_answer"] = answer
        kept.append(updated)

    # Also capture standalone hashtag/impression lines from raw_text if not yet recorded
    if raw_text and not notes:
        for ln in raw_text.splitlines():
            s = ln.strip()
            if _HASHTAG_LINE_RE.match(s):
                _add_note(s)

    return kept, notes[:12]


def extract_structured_questions(text: str, *, include_numbered_answers: bool = False) -> list[dict]:
    """按原文顺序提取问答和编号题。"""
    items: list[dict] = []
    title = ""
    answer: list[str] = []
    explicit = False
    has_qa = False

    def append():
        if len(title) < (2 if include_numbered_answers else 6 if explicit else 1):
            return
        items.append(
            {
                "title": title[:200],
                "answer": "\n".join(answer).strip(),
                "confidence": 0.7 if explicit else (0.55 if title.endswith(("?", "？")) else 0.48),
            }
        )

    for line in text.splitlines():
        stripped = line.strip()
        qa = QA_HEAD.match(line)
        numbered = None if _CLOCK_TIME_LINE_RE.match(stripped) else NUMBERED_HEAD.match(line)
        heading = MARKDOWN_QUESTION.match(line) if include_numbered_answers else None
        next_title = (
            numbered.group(1).strip()
            if numbered and 3 <= len(stripped) <= 400 and len(numbered.group(1).strip()) >= 2
            else ""
        )
        # Distinguish explicit Q&A blocks (where 1./2. inside answer body are answer bullets)
        # from numbered interview-question lists (where every numbered item starts a new question).
        numbered_question = bool(
            next_title
            and (
                not title
                or not explicit
                or next_title.endswith(("?", "？"))
                or (next_title.startswith(("什么", "如何", "怎么", "为什么")) and not next_title.endswith(("。", ".")))
            )
        )
        if qa or heading or numbered_question:
            append()
            explicit = bool(qa or heading)
            title = (qa or heading).group(1).strip() if explicit else next_title
            has_qa = has_qa or (explicit and len(title) >= 6)
            answer = []
        elif title and (explicit or include_numbered_answers):
            answer.append(ANSWER_HEAD.sub("", line, count=1))

    append()
    return items if has_qa or include_numbered_answers else []
