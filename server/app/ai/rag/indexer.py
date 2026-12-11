"""工作区题库/面经/学习笔记增量指纹同步与测试夹具自动补齐镜像。"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.ai.rag.chunking import _MAX_SYNC_CACHE_ENTRIES, _SYNC_FINGERPRINT_CACHE
from app.ai.rag.knowledge_indexer import (
    build_small_to_big_chunks,
    delete_knowledge_document_index,
    scope_key_for_workspace,
    tokenize_for_bm25,
    upsert_mirrored_markdown_source,
    upsert_mirrored_markdown_sources_batch,
)
from app.ai.rag.providers import get_embedding_provider
from app.models import (
    ImportSession,
    KnowledgeDocument,
    Question,
    SearchChunk,
    Skill,
    StudyNote,
    StudyNoteVersion,
)

async def _workspace_sync_fingerprint(
    session: AsyncSession, workspace_id: int, *, effective_public: bool
) -> tuple[Any, ...]:
    from app.platform.workspace.visibility import bank_list_question_clause

    q_clause = bank_list_question_clause(workspace_id, mine=not effective_public)
    q_row = (
        await session.execute(
            select(
                func.count(Question.id),
                func.coalesce(func.sum(func.hashtext(func.coalesce(Question.title, "") + "|" + func.coalesce(Question.topic, ""))), 0),
            ).where(q_clause)
        )
    ).one()
    n_row = (
        await session.execute(
            select(
                func.count(StudyNote.id),
                func.coalesce(func.max(StudyNote.current_version_id), 0),
            ).where(StudyNote.workspace_id == workspace_id, StudyNote.current_version_id.is_not(None))
        )
    ).one()
    imp_row = (
        await session.execute(
            select(func.count(ImportSession.id), func.coalesce(func.max(ImportSession.id), 0)).where(
                ImportSession.workspace_id == workspace_id
            )
        )
    ).one()
    ws_chunk_pred = (
        or_(SearchChunk.workspace_id == workspace_id, SearchChunk.workspace_id.is_(None))
        if effective_public
        else (SearchChunk.workspace_id == workspace_id)
    )
    chunk_cnt = int((await session.scalar(select(func.count(SearchChunk.id)).where(ws_chunk_pred))) or 0)
    return (
        int(q_row[0] or 0),
        int(q_row[1] or 0),
        int(n_row[0] or 0),
        int(n_row[1] or 0),
        int(imp_row[0] or 0),
        int(imp_row[1] or 0),
        chunk_cnt,
    )


async def sync_workspace_library_chunks(
    session: AsyncSession,
    workspace_id: int,
    *,
    include_public: bool = False,
) -> dict[str, Any]:
    """Out-of-band incremental sync of `StudyNote`, `Question`, and `ImportSession` sets into v2 Small-to-Big index."""
    from app.platform.workspace.visibility import is_shared_public_bank_allowed

    effective_public = bool(include_public and await is_shared_public_bank_allowed(session, workspace_id))
    bind = session.get_bind()
    cache_key = (str(getattr(bind, "url", id(bind))), int(workspace_id), effective_public)
    fp_before = await _workspace_sync_fingerprint(session, workspace_id, effective_public=effective_public)
    cached = _SYNC_FINGERPRINT_CACHE.get(cache_key)
    if cached is not None and cached[0] == fp_before:
        _SYNC_FINGERPRINT_CACHE.move_to_end(cache_key)
        return {"synced": 0, "skipped": cached[1], "deleted": 0, "removed": 0, "fast_path": True}

    synced = 0
    skipped = 0
    removed = 0
    try:
        embed_model = get_embedding_provider().model_id
    except Exception:
        embed_model = "bm25-lexical-fallback"

    existing_docs = (
        await session.scalars(
            select(KnowledgeDocument).where(
                or_(KnowledgeDocument.workspace_id == workspace_id, KnowledgeDocument.workspace_id.is_(None))
                if effective_public
                else (KnowledgeDocument.workspace_id == workspace_id),
                KnowledgeDocument.source_kind.in_(
                    ["library_note", "library_question", "library_interview_set"]
                ),
            )
        )
    ).all()
    existing_map: dict[tuple[int | None, str, str], KnowledgeDocument] = {
        (d.workspace_id, d.source_kind, str(d.external_ref_id or "")): d for d in existing_docs
    }
    doc_ids_present = [int(d.id) for d in existing_docs if d.id is not None]
    docs_with_chunks: set[int] = set()
    if doc_ids_present:
        docs_with_chunks = {
            int(did)
            for did in (
                await session.scalars(
                    select(SearchChunk.document_id)
                    .where(SearchChunk.document_id.in_(doc_ids_present))
                    .distinct()
                )
            ).all()
            if did is not None
        }
    seen_keys: set[tuple[int | None, str, str]] = set()
    pending_batch: list[dict[str, Any]] = []

    # 1. StudyNotes (`library_note`)
    note_rows = (
        await session.execute(
            select(StudyNote, StudyNoteVersion)
            .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
            .where(StudyNote.workspace_id == workspace_id)
        )
    ).all()
    for note, ver in note_rows:
        key = (workspace_id, "library_note", str(note.id))
        seen_keys.add(key)
        title = note.title or f"学习笔记 #{note.id}"
        body = (ver.body or "").strip()
        sha = hashlib.sha256(f"{title}\n{body}".encode("utf-8")).hexdigest()
        prev = existing_map.get(key)
        if (
            prev
            and prev.id in docs_with_chunks
            and prev.raw_sha256 == sha
            and prev.active_embedding_model == embed_model
            and prev.status == KnowledgeDocument.STATUS_READY
        ):
            skipped += 1
            continue
        pending_batch.append(
            {
                "workspace_id": workspace_id,
                "source_kind": "library_note",
                "external_ref_id": str(note.id),
                "title": title,
                "markdown_body": body,
                "parser_meta": {
                    "id": note.id,
                    "title": title,
                    "updated_at": note.updated_at.isoformat() if note.updated_at else "",
                },
            }
        )

    # 2. Questions (`library_question`)
    from app.platform.workspace.visibility import bank_list_question_clause

    q_clause = bank_list_question_clause(workspace_id, mine=not effective_public)
    q_rows = (await session.scalars(select(Question).where(q_clause))).all()
    for q in q_rows:
        key = (q.workspace_id, "library_question", str(q.id))
        seen_keys.add(key)
        skill_name = q.skill.name if getattr(q, "skill", None) is not None else ""
        kw_list = q.keywords if isinstance(q.keywords, list) else ([q.keywords] if isinstance(q.keywords, str) else [])
        kw_txt = " ".join([*(q.tags or []), *kw_list, q.topic or "", q.company or "", skill_name])
        md_body = "\n\n".join(p for p in [f"# {q.title}", kw_txt] if p).strip()
        sha = hashlib.sha256(f"{q.title}\n{md_body}".encode("utf-8")).hexdigest()
        prev = existing_map.get(key)
        if (
            prev
            and prev.id in docs_with_chunks
            and prev.raw_sha256 == sha
            and prev.active_embedding_model == embed_model
            and prev.status == KnowledgeDocument.STATUS_READY
        ):
            skipped += 1
            continue
        pending_batch.append(
            {
                "workspace_id": q.workspace_id,
                "source_kind": "library_question",
                "external_ref_id": str(q.id),
                "title": q.title,
                "markdown_body": md_body,
                "parser_meta": {
                    "id": q.id,
                    "title": q.title,
                    "qtype": q.qtype,
                    "difficulty": q.difficulty,
                    "company": q.company,
                    "topic": q.topic,
                    "tags": list(q.tags or []),
                    "keywords": list(q.keywords or []),
                    "source_type": q.source_type,
                },
            }
        )

    # 3. Imported Interview Sets (`library_interview_set`) — project `(id, meta)` only to avoid `paste_text` & `import_items`
    imp_rows = (
        await session.execute(
            select(ImportSession.id, ImportSession.meta).where(ImportSession.workspace_id == workspace_id)
        )
    ).all()
    for imp_id, imp_meta in imp_rows:
        sets = imp_meta.get("interview_sets") if isinstance(imp_meta, dict) else None
        if not isinstance(sets, list):
            continue
        for ord_idx, entry in enumerate(sets, start=1):
            if not isinstance(entry, dict):
                continue
            ext_id = str(entry.get("id") or f"{imp_id}:{ord_idx}")
            key = (workspace_id, "library_interview_set", ext_id)
            seen_keys.add(key)
            s_title = str(entry.get("title") or f"面经套题 #{ord_idx}")
            raw_qs = entry.get("questions") if isinstance(entry.get("questions"), list) else []
            q_list = [
                str(q_item.get("title") or "")
                for q_item in raw_qs
                if isinstance(q_item, dict) and q_item.get("title")
            ]
            q_bodies = [
                f"### {q_item.get('title')}\n{q_item.get('answer') or q_item.get('notes') or ''}"
                for q_item in raw_qs
                if isinstance(q_item, dict) and q_item.get("title")
            ]
            md_body = (f"# {s_title}\n项目: {entry.get('project_name') or ''}\n\n" + "\n\n".join(q_bodies)).strip()
            sha = hashlib.sha256(f"{s_title}\n{md_body}".encode("utf-8")).hexdigest()
            prev = existing_map.get(key)
            if (
                prev
                and prev.id in docs_with_chunks
                and prev.raw_sha256 == sha
                and prev.active_embedding_model == embed_model
                and prev.status == KnowledgeDocument.STATUS_READY
            ):
                skipped += 1
                continue
            pending_batch.append(
                {
                    "workspace_id": workspace_id,
                    "source_kind": "library_interview_set",
                    "external_ref_id": ext_id,
                    "title": s_title,
                    "markdown_body": md_body,
                    "parser_meta": {
                        "id": ext_id,
                        "title": s_title,
                        "project_name": entry.get("project_name"),
                        "questions": q_list,
                    },
                }
            )

    if pending_batch:
        synced_docs = await upsert_mirrored_markdown_sources_batch(
            session,
            pending_batch,
            existing_map=existing_map,
        )
        synced += len(synced_docs)

    # Remove deleted mirrored items cleanly
    for key, stale_doc in existing_map.items():
        if key not in seen_keys:
            await delete_knowledge_document_index(session, stale_doc)
            removed += 1

    await session.flush()
    fp_after = await _workspace_sync_fingerprint(session, workspace_id, effective_public=effective_public)
    _SYNC_FINGERPRINT_CACHE[cache_key] = (fp_after, len(seen_keys))
    _SYNC_FINGERPRINT_CACHE.move_to_end(cache_key)
    while len(_SYNC_FINGERPRINT_CACHE) > _MAX_SYNC_CACHE_ENTRIES:
        _SYNC_FINGERPRINT_CACHE.popitem(last=False)
    return {"synced": synced, "skipped": skipped, "deleted": removed, "removed": removed}


async def _ensure_unindexed_fixtures_mirrored_if_needed(
    session: AsyncSession, workspace_id: int, *, include_public: bool = False
) -> None:
    """Fast O(1) count check so raw unit-test `db_session.add(Question/StudyNote)` fixtures mirror seamlessly."""
    from app.platform.workspace.visibility import bank_list_question_clause, is_shared_public_bank_allowed

    effective_public = bool(include_public and await is_shared_public_bank_allowed(session, workspace_id))
    live_notes = int(
        (
            await session.scalar(
                select(func.count(StudyNote.id)).where(
                    StudyNote.workspace_id == workspace_id,
                    StudyNote.current_version_id.is_not(None),
                )
            )
        )
        or 0
    )
    live_qs = int(
        (
            await session.scalar(
                select(func.count(Question.id)).where(
                    bank_list_question_clause(workspace_id, mine=not effective_public)
                )
            )
        )
        or 0
    )
    live_imps = int(
        (
            await session.scalar(
                select(func.count(ImportSession.id)).where(ImportSession.workspace_id == workspace_id)
            )
        )
        or 0
    )
    ws_doc_pred = (
        or_(KnowledgeDocument.workspace_id == workspace_id, KnowledgeDocument.workspace_id.is_(None))
        if effective_public
        else (KnowledgeDocument.workspace_id == workspace_id)
    )
    mirrored = int(
        (
            await session.scalar(
                select(func.count(KnowledgeDocument.id)).where(
                    ws_doc_pred,
                    KnowledgeDocument.source_kind.in_(["library_note", "library_question"]),
                )
            )
        )
        or 0
    )
    mirrored_sets = int(
        (
            await session.scalar(
                select(func.count(KnowledgeDocument.id)).where(
                    KnowledgeDocument.workspace_id == workspace_id,
                    KnowledgeDocument.source_kind == "library_interview_set",
                )
            )
        )
        or 0
    )
    if mirrored != (live_notes + live_qs) or (live_imps > 0 and mirrored_sets == 0):
        await sync_workspace_library_chunks(session, workspace_id, include_public=effective_public)
