"""Workspace-isolated frozen exam snapshot loader for study chat review context."""
from __future__ import annotations

import html
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Exam, ExamQuestion, Skill
from app.domains.study.context_snapshot import excerpt

_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = _TAG_RE.sub(" ", str(raw))
    return re.sub(r"\s+", " ", html.unescape(cleaned)).strip()


def _format_user_answer(eq: ExamQuestion) -> str:
    ans = eq.answer
    snap = eq.frozen_snapshot or eq.creation_snapshot or {}
    options = snap.get("options") if isinstance(snap.get("options"), list) else (
        eq.question.options if eq.question and isinstance(eq.question.options, list) else []
    )
    if ans is None:
        return "（本题未作答）"

    parts: list[str] = []
    structured = ans.structured_answer if isinstance(ans.structured_answer, dict) else {}

    if isinstance(structured.get("choice_indices"), list) and structured["choice_indices"]:
        labels = []
        for idx in structured["choice_indices"]:
            if isinstance(idx, int) and 0 <= idx < len(options):
                labels.append(f"{chr(65 + idx)}. {options[idx]}")
            else:
                labels.append(f"选项索引 {idx}")
        parts.append("所选多选项：" + "；".join(labels))
    elif ans.choice_index is not None:
        if 0 <= ans.choice_index < len(options):
            parts.append(f"所选项：{chr(65 + ans.choice_index)}. {options[ans.choice_index]}")
        else:
            parts.append(f"选项索引 {ans.choice_index}")

    if isinstance(structured.get("blanks"), list) and structured["blanks"]:
        blanks_str = " | ".join(f"空{i + 1}: {v or '(空)'}" for i, v in enumerate(structured["blanks"]))
        parts.append("填空作答：" + blanks_str)

    if isinstance(structured.get("reason"), str) and structured["reason"].strip():
        parts.append("排错理由：" + structured["reason"].strip())

    if ans.text_answer and ans.text_answer.strip():
        parts.append(ans.text_answer.strip())
    elif ans.transcript and ans.transcript.strip():
        parts.append("语音转写原答：" + ans.transcript.strip())

    return "\n".join(parts).strip() or "（本题未作答）"


def _format_reference_answer(eq: ExamQuestion) -> str:
    snap = eq.frozen_snapshot or eq.creation_snapshot or {}
    rubric = snap.get("rubric") if isinstance(snap.get("rubric"), dict) else (
        eq.question.rubric if eq.question and isinstance(eq.question.rubric, dict) else {}
    )
    options = snap.get("options") if isinstance(snap.get("options"), list) else (
        eq.question.options if eq.question and isinstance(eq.question.options, list) else []
    )
    parts: list[str] = []
    if isinstance(rubric.get("answer_index"), int):
        idx = rubric["answer_index"]
        if 0 <= idx < len(options):
            parts.append(f"正确选项：{chr(65 + idx)}. {options[idx]}")
    if isinstance(rubric.get("answer_indices"), list) and rubric["answer_indices"]:
        labels = [
            f"{chr(65 + i)}. {options[i]}" if isinstance(i, int) and 0 <= i < len(options) else str(i)
            for i in rubric["answer_indices"]
        ]
        parts.append("正确多选项：" + "；".join(labels))
    if isinstance(rubric.get("blanks"), list) and rubric["blanks"]:
        b_lines = []
        for idx, slot in enumerate(rubric["blanks"]):
            if isinstance(slot, dict):
                kws = slot.get("accepted_keywords") or []
                b_lines.append(f"空{idx + 1}({slot.get('label', '')}): {' / '.join(map(str, kws))}")
        if b_lines:
            parts.append("参考填空：" + "；".join(b_lines))
    ref_html = snap.get("answer_html") or (eq.question.answer_html if eq.question else None)
    if ref_html:
        parts.append(_strip_html(ref_html))
    return "\n".join(p for p in parts if p).strip()


def _extract_question_meta(eq: ExamQuestion, skill_names: dict[int, str]) -> dict[str, Any]:
    snap = eq.frozen_snapshot or eq.creation_snapshot or {}
    q = eq.question
    title = snap.get("title") or (q.title if q else f"Question #{eq.order_no}")
    qtype = snap.get("answer_format") or snap.get("qtype") or (q.qtype if q else "open")
    skill_id = snap.get("skill_id") or (q.skill_id if q else None)
    skill_name = skill_names.get(skill_id, "") if skill_id else ""
    ans = eq.answer
    fb = ans.feedback if (ans and isinstance(ans.feedback, dict)) else {}
    missed = []
    for item in (fb.get("missed_points") or []):
        if isinstance(item, str) and item.strip():
            missed.append(item.strip())
        elif isinstance(item, dict) and item.get("title"):
            missed.append(str(item["title"]).strip())
    return {
        "order_no": eq.order_no,
        "exam_question_id": eq.id,
        "question_id": eq.question_id,
        "format": qtype,
        "skill": skill_name,
        "title": str(title)[:240],
        "code_language": snap.get("code_language"),
        "starter_code": snap.get("starter_code"),
        "code_snippet": snap.get("code_snippet") or (q.rubric.get("code_snippet") if q and isinstance(q.rubric, dict) else None),
        "verdict": (ans.verdict if ans and ans.verdict else ("UNANSWERED" if ans is None else "UNKNOWN")),
        "points": ans.points if ans else None,
        "max_points": ans.max_points if ans else 5.0,
        "judge_version": ans.judge_version if ans else None,
        "missed_points": missed[:6],
        "advice": str(fb.get("advice") or "")[:240],
        "judge_reasoning": str(fb.get("judge_reasoning") or "")[:300],
    }


async def load_exam_with_questions(
    session: AsyncSession,
    workspace_id: int,
    exam_id: int,
) -> tuple[Exam | None, dict[int, str]]:
    exam = await session.scalar(
        select(Exam)
        .options(
            selectinload(Exam.questions).selectinload(ExamQuestion.answer),
            selectinload(Exam.questions).selectinload(ExamQuestion.question),
        )
        .where(Exam.id == exam_id, Exam.workspace_id == workspace_id)
    )
    if exam is None:
        return None, {}
    skill_ids: set[int] = set()
    for eq in exam.questions:
        snap = eq.frozen_snapshot or eq.creation_snapshot or {}
        sid = snap.get("skill_id") or (eq.question.skill_id if eq.question else None)
        if isinstance(sid, int):
            skill_ids.add(sid)
    skill_names: dict[int, str] = {}
    if skill_ids:
        rows = (await session.execute(select(Skill.id, Skill.name).where(Skill.id.in_(skill_ids)))).all()
        skill_names = {int(r[0]): str(r[1]) for r in rows}
    return exam, skill_names


def build_exam_overview_dict(exam: Exam, skill_names: dict[int, str]) -> dict[str, Any]:
    questions = [_extract_question_meta(eq, skill_names) for eq in sorted(exam.questions, key=lambda x: x.order_no)]
    weak_skills = []
    if isinstance(exam.summary, dict):
        overall = exam.summary.get("overall") if isinstance(exam.summary.get("overall"), dict) else {}
        weak_skills = list(overall.get("weak") or [])
    return {
        "exam_id": exam.id,
        "title": exam.title,
        "kind": exam.kind,
        "status": exam.status,
        "score": exam.score,
        "gained_points": exam.gained_points,
        "total_points": exam.total_points,
        "weak_domains": weak_skills[:6],
        "completed_at": exam.completed_at.isoformat() if exam.completed_at else None,
        "questions": [
            {
                "order_no": q["order_no"],
                "format": q["format"],
                "skill": q["skill"],
                "title": q["title"],
                "verdict": q["verdict"],
                "points": q["points"],
                "max_points": q["max_points"],
                "missed_points": q["missed_points"],
            }
            for q in questions
        ],
    }


def build_question_detail_dict(eq: ExamQuestion, skill_names: dict[int, str]) -> dict[str, Any]:
    meta = _extract_question_meta(eq, skill_names)
    ans = eq.answer
    fb = ans.feedback if (ans and isinstance(ans.feedback, dict)) else {}
    criteria = []
    for c in (fb.get("criterion_scores") or []):
        if isinstance(c, dict):
            criteria.append({
                "criterion_id": c.get("criterion_id"),
                "title": c.get("title") or c.get("criterion_id"),
                "score": c.get("score"),
                "max_score": c.get("max_score"),
                "reasoning_summary": str(c.get("reasoning_summary") or "")[:300],
                "why_not_higher": str(c.get("why_not_higher") or "")[:300],
                "answer_quotes": list(c.get("answer_quotes") or [])[:3],
            })
    return {
        **meta,
        "user_answer": _format_user_answer(eq),
        "reference_answer": _format_reference_answer(eq),
        "criterion_scores": criteria,
        "hit_points": list(fb.get("hit_points") or [])[:8],
        "evidence_refs": list(ans.evidence_refs or [])[:6] if ans else [],
        "test_verification": "NOT_EXECUTED" if meta["format"] == "code" else None,
    }


async def load_exam_review_sources(
    session: AsyncSession,
    workspace_id: int,
    exam_id: int,
    *,
    order_no: int | None = None,
    rubric_criterion: str | None = None,
) -> list[dict[str, Any]]:
    """Build bounded provenance-tagged context excerpts for an active exam (and optional focused question)."""
    exam, skill_names = await load_exam_with_questions(session, workspace_id, exam_id)
    if exam is None:
        return []

    sources: list[dict[str, Any]] = []
    overview = build_exam_overview_dict(exam, skill_names)
    sources.append(
        excerpt(
            "exam_report",
            exam.id,
            f"当前关联考试 #{exam.id} 诊断摘要：{exam.title}",
            overview,
            "assessment",
        )
    )

    if order_no is not None:
        target = next((eq for eq in exam.questions if eq.order_no == order_no), None)
        if target is not None:
            detail = build_question_detail_dict(target, skill_names)
            sources.append(
                excerpt(
                    "exam_question_stem",
                    target.id,
                    f"考试 #{exam.id} 第 {target.order_no} 题冻结题面",
                    {
                        "exam_id": exam.id,
                        "order_no": target.order_no,
                        "format": detail["format"],
                        "skill": detail["skill"],
                        "title": detail["title"],
                        "code_language": detail["code_language"],
                        "code_snippet": detail["code_snippet"],
                        "reference_answer": detail["reference_answer"],
                    },
                    "question_material",
                )
            )
            sources.append(
                excerpt(
                    "exam_user_answer",
                    target.id,
                    f"考试 #{exam.id} 第 {target.order_no} 题考生原答",
                    detail["user_answer"],
                    "user_statement",
                )
            )
            assessment_payload: dict[str, Any] = {
                "verdict": detail["verdict"],
                "points": detail["points"],
                "max_points": detail["max_points"],
                "judge_version": detail["judge_version"],
                "judge_reasoning": detail["judge_reasoning"],
                "advice": detail["advice"],
                "missed_points": detail["missed_points"],
                "criterion_scores": detail["criterion_scores"],
            }
            if detail["test_verification"]:
                assessment_payload["test_verification"] = detail["test_verification"]
            if rubric_criterion:
                assessment_payload["focused_rubric_criterion"] = rubric_criterion
            sources.append(
                excerpt(
                    "exam_question_assessment",
                    target.id,
                    f"考试 #{exam.id} 第 {target.order_no} 题评分依据与失分 Rubric",
                    assessment_payload,
                    "assessment",
                )
            )
    return sources
