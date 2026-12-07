"""Immersive In-Chat Interview Import, Session-Bound Guided Staging & On-Demand Bank Commit (Sub-project A).

Replaces the fragmented MaterialCard -> /library/notes jump with an end-to-end in-chat loop:
1. Dual-track parsing:
   - PDF / DOCX / MD / TXT / Office docs use `KNOWLEDGE_POLICY` (`structured_markdown=True`,
     scanned-PDF OCR fallback) in bounded subprocesses (ADR 0010 H4).
   - Images prefer native Vision LLM extraction when the configured model supports Vision
     (bounded inline base64 + deterministic 1200-token/image billing reserve), automatically
     falling back to bounded subprocess RapidOCR otherwise.
2. Fast extract -> persisted `ImportSession(REVIEW)` + `ImportItem(DRAFT)` bound to
   `StudySession.context["interview_import"]` (skipping slow upfront 8-way answer pre-generation).
3. Interactive 1-by-1 guided teaching with live progress (`pending` -> `teaching` -> `covered`)
   and per-question selection/inline editing.
4. On-demand in-chat commit directly to formal `Question(USER_PRIVATE)` via existing
   `_approve_locked_import`, followed by non-blocking background answer/rubric enrichment
   grounded in the session's actual teaching transcript.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
import datetime as dt
import logging
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.context.untrusted_envelope import source_review
from app.ai.llm.adapter import get_llm_config, model_supports_vision
from app.ai.llm.billing import BillingScope
from app.ai.llm.model_registry import resolve_effective_llm_config
from app.domains.bank.import_helpers import normalized_title
from app.domains.study.import_commit import commit_import_staging
from app.domains.study.import_extract import (
    MAX_CHAT_IMPORT_FILES,
    MAX_CHAT_IMPORT_QUESTIONS,
    extract_questions_from_text,
    extract_questions_via_vision as _extract_questions_via_vision,
)
from app.models import ImportItem, ImportSession, Question, StudySession, Workspace
from app.platform.documents.policy import IMAGE_SUFFIXES, KNOWLEDGE_POLICY, PERSONAL_POLICY
from app.platform.documents.text_extract import extract_many_async
from app.platform.workspace.visibility import visible_question_workspace_clause

logger = logging.getLogger(__name__)

__all__ = [
    "MAX_CHAT_IMPORT_FILES",
    "MAX_CHAT_IMPORT_QUESTIONS",
    "commit_import_staging",
    "hydrate_import_staging",
    "parse_and_stage_chat_materials",
    "update_import_staging",
]


_FAST_TEXT_SUFFIXES = frozenset({".txt", ".md", ".markdown"})
_FAST_TEXT_MAX_BYTES = 2 * 1024 * 1024


def _decode_plain_text_fast(data: bytes) -> str:
    """Decode plain UTF-8/GB18030 text files in-process (<5ms) without spawning a subprocess."""
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


async def _resolve_import_llm_cfg(
    session: AsyncSession,
    ws: Workspace,
    study_session: StudySession,
    *,
    model_id: str | None = None,
    is_owner: bool = True,
) -> dict[str, Any] | None:
    override = (model_id or "").strip() or str((study_session.context or {}).get("active_model_id") or "").strip() or None
    try:
        # Prefer session-selected model or workspace fast slot (respects BYOK & user model picker)
        resolved = await resolve_effective_llm_config(
            ws.id,
            slot="fast",
            override_model_id=override,
            is_owner=is_owner,
            session=session,
        )
        if resolved and resolved.get("api_key") and resolved.get("model"):
            return resolved
        resolved_primary = await resolve_effective_llm_config(
            ws.id,
            slot="primary",
            override_model_id=override,
            is_owner=is_owner,
            session=session,
        )
        if resolved_primary and resolved_primary.get("api_key") and resolved_primary.get("model"):
            return resolved_primary
    except Exception:
        pass
    try:
        return await get_llm_config()
    except Exception:
        return None


async def parse_and_stage_chat_materials(
    session: AsyncSession,
    ws: Workspace,
    study_session: StudySession,
    *,
    raw_items: list[tuple[str, bytes]],
    pasted_text: str = "",
    company: str | None = None,
    level: str | None = None,
    llm_cfg: dict[str, Any] | None = None,
    model_id: str | None = None,
    is_owner: bool = True,
    on_stage: Callable[[str], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    """Parse uploaded images/docs + pasted text fast, persist ImportSession/ImportItems, and bind to StudySession."""

    if len(raw_items) > MAX_CHAT_IMPORT_FILES:
        raise HTTPException(400, f"单次最多上传 {MAX_CHAT_IMPORT_FILES} 个附件")

    clean_paste = (pasted_text or "").strip()
    if not raw_items and not clean_paste:
        raise HTTPException(400, "请上传图片/文档或粘贴面经文本")

    image_items: list[tuple[str, bytes]] = []
    fast_text_items: list[tuple[str, bytes]] = []
    doc_items: list[tuple[str, bytes]] = []
    for fname, data in raw_items:
        ext = Path(fname or "").suffix.lower()
        if ext in IMAGE_SUFFIXES:
            image_items.append((fname, data))
        elif ext in _FAST_TEXT_SUFFIXES and len(data) <= _FAST_TEXT_MAX_BYTES:
            fast_text_items.append((fname, data))
        else:
            doc_items.append((fname, data))

    cfg = llm_cfg
    if cfg is None:
        cfg = await _resolve_import_llm_cfg(
            session,
            ws,
            study_session,
            model_id=model_id,
            is_owner=is_owner,
        )

    billing = BillingScope(ws.id, f"chat_import:{study_session.id}")
    candidates: list[dict[str, Any]] = []
    interview_notes: list[str] = []
    by_norm: dict[str, dict[str, Any]] = {}
    text_parts: list[tuple[str, str]] = [("粘贴文本", clean_paste)] if clean_paste else []
    attachments_meta: list[dict[str, Any]] = []
    parse_modes: set[str] = set()

    def _add_candidate(cand: dict[str, Any], source_name: str) -> None:
        title = re.sub(r"\s+", " ", str(cand.get("title") or "").strip())
        if not title or len(title) < 2:
            return
        key = normalized_title(title)
        if not key:
            return
        if key in by_norm:
            sf = by_norm[key].setdefault("source_files", [])
            if source_name not in sf:
                sf.append(source_name)
            return
        entry = {
            "title": title[:500],
            "skill_key": str(cand.get("skill_key") or "agent")[:32],
            "confidence": float(cand.get("confidence", 0.85)),
            "extraction_method": str(cand.get("extraction_method") or "rules"),
            "source_files": list(cand.get("source_files") or [source_name]),
            "draft_answer": str(cand.get("draft_answer") or ""),
            "rubric": cand.get("rubric"),
        }
        by_norm[key] = entry
        candidates.append(entry)

    # 1. Images: prefer Vision LLM if supported; automatic fallback to bounded RapidOCR
    if image_items:
        vision_ok = False
        if model_supports_vision(cfg):
            vis_cands, vis_meta = await _extract_questions_via_vision(
                image_items,
                cfg=cfg or {},
                billing_scope=billing,
            )
            if vis_cands:
                vision_ok = True
                parse_modes.add("vision")
                attachments_meta.extend(vis_meta)
                for vc in vis_cands:
                    _add_candidate(vc, (vc.get("source_files") or [image_items[0][0]])[0])

        if not vision_ok:
            ocr_batch = await extract_many_async(image_items, policy=PERSONAL_POLICY)
            parse_modes.add("ocr_fallback")
            for f in ocr_batch.files:
                attachments_meta.append(
                    {
                        "name": f.name,
                        "kind": "image",
                        "mode": "ocr_fallback",
                        "chars": f.chars,
                        "error": f.error or None,
                    }
                )
            for f in ocr_batch.ok_files:
                text_parts.append((f.name, f.text))

    # 2a. Fast in-process path for plain text (.txt / .md <= 2MB) — avoids Windows subprocess startup
    for fname, data in fast_text_items:
        decoded = _decode_plain_text_fast(data).strip()
        parse_modes.add("doc_rich")
        attachments_meta.append(
            {
                "name": fname,
                "kind": "document",
                "mode": "text_fast",
                "chars": len(decoded),
                "error": None if decoded else "文件内容为空",
            }
        )
        if decoded:
            text_parts.append((fname, decoded))

    # 2b. Rich Documents (PDF / DOCX / Office / >2MB text): reuse KNOWLEDGE_POLICY
    if doc_items:
        doc_batch = await extract_many_async(doc_items, policy=KNOWLEDGE_POLICY)
        parse_modes.add("doc_rich")
        for f in doc_batch.files:
            attachments_meta.append(
                {
                    "name": f.name,
                    "kind": "document",
                    "mode": "doc_rich",
                    "chars": f.chars,
                    "error": f.error or None,
                }
            )
        for f in doc_batch.ok_files:
            text_parts.append((f.name, f.text))

    if clean_paste and not parse_modes:
        parse_modes.add("text")

    # 3. Extract questions from parsed document/OCR/pasted text (fast: no upfront answer pre-generation!)
    if text_parts and on_stage is not None:
        await on_stage("extracting_questions")
    for src_name, txt in text_parts:
        if not (txt or "").strip():
            continue
        extracted_q, extracted_notes = await extract_questions_from_text(
            txt, cfg=cfg, billing_scope=billing, return_notes=True
        )
        for qc in extracted_q:
            _add_candidate(qc, src_name)
        for note in extracted_notes:
            if note not in interview_notes:
                interview_notes.append(note)

    candidates = candidates[:MAX_CHAT_IMPORT_QUESTIONS]
    if not candidates:
        err_bits = [f"{a['name']}: {a['error']}" for a in attachments_meta if a.get("error")]
        detail = "；".join(err_bits) if err_bits else "未能从上传内容中识别到面试题，请确认图片清晰或补充文字说明。"
        raise HTTPException(422, detail)

    # 4. Deduplicate against existing visible formal questions
    existing_rows = (
        await session.execute(
            select(Question.id, Question.title).where(
                visible_question_workspace_clause(ws.id),
                Question.generation_meta["assessment_use"].as_string().is_distinct_from("PRACTICE_ONLY"),
            )
        )
    ).all()
    existing_by_norm = {normalized_title(t): qid for qid, t in existing_rows}

    review_info = source_review(text_parts) if text_parts else {"flagged": False, "matches": [], "truncated": False}
    primary_mode = (
        "vision"
        if "vision" in parse_modes
        else "ocr_fallback"
        if "ocr_fallback" in parse_modes
        else "doc_rich"
        if "doc_rich" in parse_modes
        else "text"
    )
    file_names = [a["name"] for a in attachments_meta]
    source_label = " + ".join(file_names[:2]) + (f" 等 {len(file_names)} 份" if len(file_names) > 2 else "")
    if not source_label:
        source_label = (company or "粘贴面经") + (f" · {level}" if level else "")

    # 5. Persist ImportSession(REVIEW) + ImportItem(DRAFT)
    imp = ImportSession(
        short_code=f"IM-CHAT-{uuid4().hex[:16]}",
        workspace_id=ws.id,
        filename=source_label[:255],
        paste_text=clean_paste[:60000] or None,
        status="REVIEW",
        meta={
            "source": "chat_immersive",
            "study_session_id": study_session.id,
            "parse_mode": primary_mode,
            "files": attachments_meta,
            "company": company or None,
            "level": level or None,
            "source_review": review_info,
            "interview_notes": interview_notes[:12],
            "progress": {"step": 5, "total": 5, "note": f"聊天内快速抽题完成（{len(candidates)} 题）"},
        },
    )
    session.add(imp)
    await session.flush()

    item_rows: list[ImportItem] = []
    for c in candidates:
        dup_id = existing_by_norm.get(normalized_title(c["title"]))
        item_rows.append(
            ImportItem(
                session_id=imp.id,
                title=c["title"],
                extract_confidence=c["confidence"],
                suggested_skill_key=c["skill_key"],
                draft_answer=c.get("draft_answer") or "",
                draft_rubric=c.get("rubric"),
                generation_meta={
                    "source_files": c["source_files"],
                    "extraction_method": c["extraction_method"],
                    "study_session_id": study_session.id,
                },
                is_duplicate_of=dup_id,
                status="DRAFT",
            )
        )
    session.add_all(item_rows)
    await session.flush()

    staged_items: list[dict[str, Any]] = []
    for idx, item in enumerate(item_rows, 1):
        staged_items.append(
            {
                "item_id": item.id,
                "order_no": idx,
                "title": item.title,
                "suggested_skill_key": item.suggested_skill_key,
                "is_duplicate_of": item.is_duplicate_of,
                "teach_status": "teaching" if idx == 1 else "pending",
                "selected_to_save": item.is_duplicate_of is None,
                "saved_question_id": None,
                "saved_short_code": None,
            }
        )

    staging = {
        "import_id": imp.id,
        "short_code": imp.short_code,
        "source_label": source_label,
        "parse_mode": primary_mode,
        "attachments": attachments_meta,
        "interview_notes": interview_notes[:12],
        "active_index": 0,
        "show_commit_card": False,
        "committed_at": None,
        "committed_summary": None,
        "source_review": review_info,
        "items": staged_items,
    }
    study_session.context = {**(study_session.context or {}), "interview_import": staging}
    return staging


async def hydrate_import_staging(
    session: AsyncSession,
    workspace_id: int,
    study_session: StudySession,
) -> dict[str, Any] | None:
    raw = (study_session.context or {}).get("interview_import")
    if not isinstance(raw, dict) or not raw.get("import_id"):
        return None
    import_id = int(raw["import_id"])
    imp = await session.scalar(
        select(ImportSession).where(ImportSession.id == import_id, ImportSession.workspace_id == workspace_id)
    )
    if imp is None:
        return None
    db_items = {
        it.id: it
        for it in (
            await session.scalars(select(ImportItem).where(ImportItem.session_id == import_id))
        ).all()
    }
    q_ids = [it.question_id for it in db_items.values() if it.question_id]
    short_codes: dict[int, str] = {}
    if q_ids:
        for qid, sc in (
            await session.execute(select(Question.id, Question.short_code).where(Question.id.in_(q_ids)))
        ).all():
            short_codes[qid] = sc

    merged_items: list[dict[str, Any]] = []
    for entry in raw.get("items") or []:
        iid = entry.get("item_id")
        db_it = db_items.get(iid)
        if db_it is None:
            continue
        saved_qid = db_it.question_id or entry.get("saved_question_id")
        merged_items.append(
            {
                **entry,
                "title": db_it.title,
                "suggested_skill_key": db_it.suggested_skill_key,
                "is_duplicate_of": db_it.is_duplicate_of,
                "db_status": db_it.status,
                "saved_question_id": saved_qid,
                "saved_short_code": short_codes.get(saved_qid) if saved_qid else entry.get("saved_short_code"),
            }
        )
    return {**raw, "import_status": imp.status, "items": merged_items}


async def update_import_staging(
    session: AsyncSession,
    workspace_id: int,
    study_session: StudySession,
    *,
    active_index: int | None = None,
    mark_covered_index: int | None = None,
    toggle_item_id: int | None = None,
    selected_to_save: bool | None = None,
    select_all_new: bool | None = None,
    skip_duplicates: bool | None = None,
    show_commit_card: bool | None = None,
    edits: dict[int, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    raw = (study_session.context or {}).get("interview_import")
    if not isinstance(raw, dict) or not raw.get("import_id"):
        raise HTTPException(404, "当前会话没有进行中的面经清单")

    staging = {**raw, "items": [dict(x) for x in (raw.get("items") or [])]}
    items = staging["items"]
    n = len(items)
    if n == 0:
        raise HTTPException(404, "面经清单为空")

    if mark_covered_index is not None and 0 <= mark_covered_index < n:
        items[mark_covered_index]["teach_status"] = "covered"

    if active_index is not None:
        clamped = max(0, min(n - 1, int(active_index)))
        prev_idx = int(staging.get("active_index", 0))
        if 0 <= prev_idx < n and prev_idx != clamped and items[prev_idx].get("teach_status") == "teaching":
            items[prev_idx]["teach_status"] = "covered"
        staging["active_index"] = clamped
        if items[clamped].get("teach_status") != "covered":
            items[clamped]["teach_status"] = "teaching"

    if toggle_item_id is not None:
        for entry in items:
            if entry["item_id"] == toggle_item_id:
                entry["selected_to_save"] = (
                    bool(selected_to_save)
                    if selected_to_save is not None
                    else not bool(entry.get("selected_to_save"))
                )
                break

    if select_all_new:
        for entry in items:
            entry["selected_to_save"] = entry.get("is_duplicate_of") is None

    if skip_duplicates:
        for entry in items:
            if entry.get("is_duplicate_of") is not None:
                entry["selected_to_save"] = False

    if show_commit_card is not None:
        staging["show_commit_card"] = bool(show_commit_card)

    if edits:
        import_id = int(staging["import_id"])
        db_items = {
            it.id: it
            for it in (
                await session.scalars(
                    select(ImportItem).where(ImportItem.session_id == import_id, ImportItem.id.in_(list(edits.keys())))
                )
            ).all()
        }
        for iid, patch in edits.items():
            db_it = db_items.get(iid)
            if db_it is None or db_it.status != "DRAFT":
                continue
            new_title = str(patch.get("title") or "").strip()
            new_skill = str(patch.get("suggested_skill_key") or "").strip()
            if new_title and len(new_title) >= 4:
                db_it.title = new_title[:500]
            if new_skill:
                db_it.suggested_skill_key = new_skill[:32]
            for entry in items:
                if entry["item_id"] == iid:
                    entry["title"] = db_it.title
                    entry["suggested_skill_key"] = db_it.suggested_skill_key

    study_session.context = {**(study_session.context or {}), "interview_import": staging}
    study_session.updated_at = dt.datetime.now(dt.timezone.utc)
    await session.flush()
    hydrated = await hydrate_import_staging(session, workspace_id, study_session)
    return hydrated or staging
