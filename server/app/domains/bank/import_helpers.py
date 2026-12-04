"""面经与出题导入会话锁、去重归一化、视图序列化与审核入库领域服务。"""
from __future__ import annotations

import re
import time
from types import SimpleNamespace
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm.billing import BillingScope
from app.ai.telemetry.tracing import add_span, emit_event, finish_trace, start_trace
from app.domains.bank.answer_gen import generate_answer
from app.models import ImportItem, ImportSession, Question, Skill, Trace
from app.platform.i18n.core import message as localized_message
from app.platform.workspace.visibility import visible_question_workspace_clause

SKILL_TOPIC: dict[str, str] = {
    "agent": "harness",
    "tools": "harness",
    "memory": "ctx",
    "rag": "rag",
    "eval": "eval",
    "backend": "infer",
    "reliability": "sys",
    "deploy": "eval",
}


def normalized_title(value: str) -> str:
    return re.sub(r"[\W_]+", "", value.casefold())


async def workspace_lock(session: AsyncSession, workspace_id: int) -> None:
    await session.execute(text("SELECT pg_advisory_xact_lock(20261116, :ws)"), {"ws": workspace_id})


async def _skill_map(session: AsyncSession) -> dict[str, Skill]:
    skills = (await session.execute(select(Skill))).scalars().all()
    return {s.key: s for s in skills}


async def _find_import_duplicate(session, workspace_id, title, suggested_id):
    rows = (await session.execute(select(Question.id, Question.title).where(
        visible_question_workspace_clause(workspace_id),
        Question.generation_meta['assessment_use'].as_string().is_distinct_from('PRACTICE_ONLY'),
    ).order_by(Question.id))).all()
    matches = [qid for qid, existing_title in rows if normalized_title(existing_title) == normalized_title(title)]
    return suggested_id if suggested_id in matches else next(iter(matches), None)


async def _unique_trace_code(session: AsyncSession, base: str) -> str:
    code, n = base, 1
    while (await session.execute(select(Trace.id).where(Trace.short_code == code))).first():
        n += 1
        code = f"{base}-{n}"
    return code


async def _owned_import(session, ws, import_id, *, lock: bool = False):
    query = select(ImportSession).where(ImportSession.workspace_id == ws.id, ImportSession.id == import_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    imported = await session.scalar(query)
    if imported is None:
        raise HTTPException(404, localized_message("errors.the_import_record_could_not_be_found"))
    return imported


def _item_view(it: ImportItem) -> dict[str, Any]:
    from app.domains.bank import review_actions

    rubric = it.draft_rubric if isinstance(it.draft_rubric, dict) else {}
    origin_meta = {key: value for key, value in (it.generation_meta or {}).items() if key != "bank_review"}
    return {
        "id": it.id,
        "title": it.title,
        "extract_confidence": it.extract_confidence,
        "suggested_skill_key": it.suggested_skill_key,
        "draft_answer": it.draft_answer,
        "draft_rubric": it.draft_rubric,
        "has_answer": bool(review_actions.visible_answer(it.draft_answer)),
        "has_reviewable_answer": review_actions.has_reviewable_answer(it),
        "answer_source": rubric.get("source"),
        "is_duplicate_of": it.is_duplicate_of,
        "generation_meta": origin_meta if it.generation_meta is not None else None,
        "question_id": it.question_id,
        "merged_into": it.merged_into,
        "status": it.status,
        **review_actions.review_view(it),
    }


def single_item_approve_req(item_id: int) -> Any:
    return SimpleNamespace(item_ids=[item_id], edits=None)


async def _approve_locked_import(
    session,
    ws,
    imp,
    req,
    *,
    commit=True,
    require_review_content=False,
    generated=False,
    generate_answer_fn=None,
):
    from app.domains.bank import review_actions

    if generated or review_actions.generated_import(imp):
        from app.domains.bank.question_review import approve_generated

        return await approve_generated(
            session, ws, imp.id, req.item_ids, req.edits, locked_import=imp,
            commit=commit, require_review_content=require_review_content,
        )
    t0 = time.perf_counter()
    trace = await start_trace(
        session, ws.id, "bank_import", "导入面经: 审核入库",
        short_code=await _unique_trace_code(session, f"TR-A{imp.id}"),
    )
    if imp.status not in ("REVIEW", "APPROVED"):
        raise HTTPException(status_code=409, detail=f"import status is {imp.status}")
    items = (
        await session.execute(
            select(ImportItem).where(ImportItem.session_id == imp.id, ImportItem.status == "DRAFT")
            .order_by(ImportItem.id).with_for_update().execution_options(populate_existing=True)
        )
    ).scalars().all()
    if req.item_ids is not None:
        items = [it for it in items if it.id in req.item_ids]
    sm = await _skill_map(session)
    created = []
    for it in items:
        review_actions.ensure_not_revising(it)
        edit = (req.edits or {}).get(it.id)
        edits = edit.model_dump(exclude_unset=True) if edit is not None else {}
        title = edits.get("title", it.title)
        skill_key = edits.get("skill_key", it.suggested_skill_key)
        skill = sm.get(skill_key or "") or sm.get("agent")
        if skill is None:
            raise HTTPException(409, localized_message("errors.no_question_skill_domains_are_configured_for_this_workspace"))
        title_changed = title != it.title
        if require_review_content:
            it.is_duplicate_of = await _find_import_duplicate(session, ws.id, title, it.is_duplicate_of)
        if it.is_duplicate_of and not title_changed:
            it.status = "MERGED"
            it.merged_into = it.is_duplicate_of
            if not require_review_content:
                review_actions.bump_review_revision(it)
            continue
        answer_html = edits.get("answer_html", it.draft_answer or "")
        rubric = edits.get("rubric", it.draft_rubric)
        replace_draft = title_changed and not (str(edits.get("answer_html") or "").strip() and edits.get("rubric"))
        if not require_review_content and (replace_draft or not str(answer_html or "").strip()):
            answer_fn = generate_answer_fn or generate_answer
            answer_html, auto_rubric, source = await answer_fn(
                title, skill.key if skill else "agent", skill.name if skill else "agent", edits.get("qtype", "open"),
                billing_scope=BillingScope(ws.id, f"import:{imp.id}:merge"),
            )
            rubric = {**auto_rubric, "source": source} if replace_draft or not rubric else rubric
        question = Question(
            short_code=edits.get("short_code", f"Q-U{imp.id}-{it.id}"),
            workspace_id=ws.id,
            title=title,
            qtype=edits.get("qtype", "open"),
            topic=edits.get("topic", SKILL_TOPIC.get(skill_key or "", "harness")),
            skill_id=skill.id,
            difficulty=edits.get("difficulty", 3),
            options=edits.get("options"),
            answer_html=answer_html,
            rubric=rubric or {"points": [{"title": "要点", "keywords": [title[:10]]}], "max_points": 5.0},
            company=edits.get("company", (imp.meta or {}).get("company") or "用户导入"),
            role=edits.get("role"),
            level=edits.get("level", (imp.meta or {}).get("level") or None),
            source_type="USER_PRIVATE",
            tags=edits.get("tags", []),
            is_demo=ws.is_demo,
            generation_meta={"source_import_id": imp.id, "source_item_id": it.id,
                             "source_files": (it.generation_meta or {}).get('source_files', []),
                             "extracted_title": it.title},
        )
        session.add(question)
        await session.flush()
        it.status = "APPROVED"
        it.question_id = question.id
        if not require_review_content:
            review_actions.bump_review_revision(it)
        created.append(question.short_code)
    add_span(session, trace, "approve", 25, detail={"created": len(created), "merged": sum(1 for i in items if i.is_duplicate_of)})
    await session.flush()
    remaining = (
        await session.execute(
            select(func.count(ImportItem.id)).where(ImportItem.session_id == imp.id, ImportItem.status == "DRAFT")
        )
    ).scalar_one()
    if remaining == 0:
        imp.status = "APPROVED"
    await finish_trace(session, trace, "SUCCESS", int((time.perf_counter() - t0) * 1000), 0 if require_review_content else 0.02)
    await emit_event(session, ws.id, "import.approved", {"import_id": imp.id, "created": created}, "import", imp.id)
    if commit:
        await session.commit()
    return {"created": created, "import_id": imp.id, "status": imp.status}
