"""异步知识库入库作业队列、笔记/题库镜像同步与崩溃租约恢复。"""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rag.knowledge_indexer.chunk_builder import build_small_to_big_chunks
from app.ai.rag.knowledge_indexer.store import _apply_bm25_corpus_deltas, reindex_knowledge_document
from app.ai.rag.knowledge_indexer.tokenizer import (
    _ACTIVE_BG_TASKS,
    _LEASE_DURATION,
    _WORKER_ID,
    log,
)
from app.ai.rag.providers import get_embedding_provider
from app.db import SessionLocal
from app.models import KnowledgeDocument, Question, Skill
from app.models.study_notes import StudyNote, StudyNoteVersion
from app.platform.documents.policy import KNOWLEDGE_POLICY
from app.platform.documents.runner import parse_document_async

async def create_pending_knowledge_document(
    session: AsyncSession,
    *,
    workspace_id: int,
    file_name: str,
    raw_bytes: bytes,
    title: str | None = None,
) -> KnowledgeDocument:
    """Persist `UPLOADED` row immediately and return so HTTP upload never blocks on parsing/embedding."""
    clean_name = Path(file_name or "document.md").name[:240]
    suffix = Path(clean_name).suffix.lower() or ".md"
    shown_title = (title or Path(clean_name).stem or clean_name).strip()[:240]
    sha = hashlib.sha256(raw_bytes).hexdigest()
    now = datetime.now(timezone.utc)
    doc = KnowledgeDocument(
        workspace_id=workspace_id,
        source_kind="uploaded_file",
        title=shown_title,
        file_name=clean_name,
        file_suffix=suffix,
        file_size_bytes=len(raw_bytes),
        raw_sha256=sha,
        status=KnowledgeDocument.STATUS_UPLOADED,
        progress_pct=5,
        lease_owner=_WORKER_ID,
        lease_until=now + _LEASE_DURATION,
        fencing_token=1,
    )
    session.add(doc)
    await session.flush()
    return doc


async def _run_async_ingest_job(doc_id: int, raw_bytes: bytes, fencing_token: int) -> None:
    try:
        async with SessionLocal() as session:
            doc = await session.get(KnowledgeDocument, doc_id)
            if doc is None or doc.fencing_token != fencing_token:
                return
            doc.status = KnowledgeDocument.STATUS_PARSING
            doc.progress_pct = 25
            doc.lease_until = datetime.now(timezone.utc) + _LEASE_DURATION
            await session.commit()

        parse_res = await parse_document_async(doc.file_suffix, raw_bytes, KNOWLEDGE_POLICY)

        async with SessionLocal() as session:
            doc = await session.get(KnowledgeDocument, doc_id, with_for_update=True)
            if doc is None or doc.fencing_token != fencing_token:
                return
            if not parse_res.ok:
                doc.status = KnowledgeDocument.STATUS_FAILED
                doc.progress_pct = 0
                doc.error_code = parse_res.kind or "parse_failed"
                doc.error_message = parse_res.error or "文档解析失败。"
                doc.lease_owner = None
                doc.lease_until = None
                await session.commit()
                return

            meta = dict(parse_res.meta or {})
            if parse_res.warning:
                meta["warning"] = parse_res.warning
            doc.parsed_markdown = parse_res.text
            doc.parser_meta = meta
            doc.page_count = max(1, int(meta.get("page_count") or 1))
            await reindex_knowledge_document(session, doc)
            await session.commit()
    except Exception as exc:
        log.exception("knowledge_async_ingest_failed", extra={"doc_id": doc_id})
        try:
            async with SessionLocal() as session:
                doc = await session.get(KnowledgeDocument, doc_id, with_for_update=True)
                if doc is not None and doc.fencing_token == fencing_token:
                    doc.status = KnowledgeDocument.STATUS_FAILED
                    doc.progress_pct = 0
                    doc.error_code = "index_error"
                    doc.error_message = f"异步索引失败：{type(exc).__name__}"
                    doc.lease_owner = None
                    doc.lease_until = None
                    await session.commit()
        except Exception:
            pass


def spawn_knowledge_ingest_task(doc_id: int, raw_bytes: bytes, fencing_token: int) -> asyncio.Task[Any]:
    task = asyncio.create_task(_run_async_ingest_job(doc_id, raw_bytes, fencing_token))
    _ACTIVE_BG_TASKS.add(task)
    task.add_done_callback(_ACTIVE_BG_TASKS.discard)
    return task


async def upsert_mirrored_markdown_source(
    session: AsyncSession,
    *,
    workspace_id: int | None,
    source_kind: str,
    external_ref_id: str,
    title: str,
    markdown_body: str,
) -> KnowledgeDocument | None:
    """Idempotently index a `study_note` or `question` into Small-to-Big chunks if content changed."""
    body = (markdown_body or "").strip()
    if not body:
        return None
    sha = hashlib.sha256(f"{title}\n{body}".encode("utf-8")).hexdigest()
    ws_pred = (
        KnowledgeDocument.workspace_id.is_(None)
        if workspace_id is None
        else (KnowledgeDocument.workspace_id == workspace_id)
    )
    existing = await session.scalar(
        select(KnowledgeDocument).where(
            ws_pred,
            KnowledgeDocument.source_kind == source_kind,
            KnowledgeDocument.external_ref_id == external_ref_id,
        )
    )
    try:
        embed_model = get_embedding_provider().model_id
    except Exception:
        embed_model = "bm25-lexical-fallback"
    if (
        existing is not None
        and existing.raw_sha256 == sha
        and existing.status == KnowledgeDocument.STATUS_READY
        and existing.active_embedding_model == embed_model
    ):
        return existing

    if existing is None:
        existing = KnowledgeDocument(
            workspace_id=workspace_id,
            source_kind=source_kind,
            external_ref_id=external_ref_id,
            title=title[:240],
            file_name=f"{source_kind}-{external_ref_id}.md",
            file_suffix=".md",
            file_size_bytes=len(body.encode("utf-8")),
            raw_sha256=sha,
            parsed_markdown=body,
            parser_meta={"parser": f"mirror-{source_kind}"},
            page_count=1,
            status=KnowledgeDocument.STATUS_INDEXING,
            progress_pct=50,
        )
        session.add(existing)
        await session.flush()
    else:
        existing.title = title[:240]
        existing.raw_sha256 = sha
        existing.parsed_markdown = body
        existing.file_size_bytes = len(body.encode("utf-8"))

    await reindex_knowledge_document(session, existing)
    return existing


async def upsert_mirrored_markdown_sources_batch(
    session: AsyncSession,
    items: Sequence[dict[str, Any]],
    *,
    existing_map: dict[tuple[int | None, str, str], KnowledgeDocument] | None = None,
) -> list[KnowledgeDocument]:
    """Batch-index mirrored notes/questions/sets with a SINGLE vectorized embedding pass and consolidated BM25 deltas."""
    if not items:
        return []
    prepared: list[dict[str, Any]] = []
    all_chunk_texts: list[str] = []
    for raw in items:
        body = (raw.get("markdown_body") or "").strip()
        if not body:
            continue
        title = str(raw.get("title") or "")[:240]
        ws_id = raw.get("workspace_id")
        src_kind = str(raw["source_kind"])
        ext_id = str(raw["external_ref_id"])
        sha = hashlib.sha256(f"{title}\n{body}".encode("utf-8")).hexdigest()
        parents, children = build_small_to_big_chunks(doc_title=title, markdown_text=body)
        start = len(all_chunk_texts)
        all_chunk_texts.extend(c.chunk_text for c in children)
        end = len(all_chunk_texts)
        prepared.append(
            {
                "workspace_id": ws_id,
                "source_kind": src_kind,
                "external_ref_id": ext_id,
                "title": title,
                "body": body,
                "sha": sha,
                "parser_meta": dict(raw.get("parser_meta") or {}),
                "parents": parents,
                "children": children,
                "vec_slice": (start, end),
            }
        )
    if not prepared:
        return []

    try:
        embedder = get_embedding_provider()
        embed_model = embedder.model_id
        all_vecs = await embedder.embed_documents(all_chunk_texts) if all_chunk_texts else []
    except Exception as exc:
        log.warning("rag_batch_embed_degraded_to_bm25 (%s)", type(exc).__name__)
        embed_model = "bm25-lexical-fallback"
        all_vecs = [[0.0] * 512 for _ in all_chunk_texts]

    lookup = existing_map if existing_map is not None else {}
    bm25_bucket: dict[str, tuple[list[tuple[int, dict[str, int]]], list[tuple[int, dict[str, int]]]]] = {}
    synced_docs: list[KnowledgeDocument] = []

    for item in prepared:
        key = (item["workspace_id"], item["source_kind"], item["external_ref_id"])
        doc = lookup.get(key)
        if doc is None and existing_map is None:
            ws_pred = (
                KnowledgeDocument.workspace_id.is_(None)
                if item["workspace_id"] is None
                else (KnowledgeDocument.workspace_id == item["workspace_id"])
            )
            doc = await session.scalar(
                select(KnowledgeDocument).where(
                    ws_pred,
                    KnowledgeDocument.source_kind == item["source_kind"],
                    KnowledgeDocument.external_ref_id == item["external_ref_id"],
                )
            )
        if doc is None:
            doc = KnowledgeDocument(
                workspace_id=item["workspace_id"],
                source_kind=item["source_kind"],
                external_ref_id=item["external_ref_id"],
                title=item["title"],
                file_name=f"{item['source_kind']}-{item['external_ref_id']}.md",
                file_suffix=".md",
                file_size_bytes=len(item["body"].encode("utf-8")),
                raw_sha256=item["sha"],
                parsed_markdown=item["body"],
                parser_meta={"parser": f"mirror-{item['source_kind']}", **item["parser_meta"]},
                page_count=1,
                status=KnowledgeDocument.STATUS_INDEXING,
                progress_pct=50,
            )
            session.add(doc)
            await session.flush()
        else:
            doc.title = item["title"]
            doc.raw_sha256 = item["sha"]
            doc.parsed_markdown = item["body"]
            doc.file_size_bytes = len(item["body"].encode("utf-8"))
            if item["parser_meta"]:
                doc.parser_meta = {**(doc.parser_meta or {}), **item["parser_meta"]}

        v_start, v_end = item["vec_slice"]
        await reindex_knowledge_document(
            session,
            doc,
            precomputed_chunks=(item["parents"], item["children"]),
            precomputed_vectors=all_vecs[v_start:v_end],
            precomputed_model_id=embed_model,
            defer_bm25_bucket=bm25_bucket,
        )
        synced_docs.append(doc)

    for scope_key, (old_stats, new_stats) in bm25_bucket.items():
        if old_stats or new_stats:
            await _apply_bm25_corpus_deltas(
                session,
                scope_key=scope_key,
                old_stats=old_stats,
                new_stats=new_stats,
            )
    return synced_docs


async def index_study_note_by_id(session: AsyncSession, workspace_id: int, note_id: int) -> KnowledgeDocument | None:
    row = (
        await session.execute(
            select(StudyNote, StudyNoteVersion)
            .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
            .where(StudyNote.workspace_id == workspace_id, StudyNote.id == note_id)
        )
    ).first()
    if row is None:
        return None
    note, version = row
    return await upsert_mirrored_markdown_source(
        session,
        workspace_id=workspace_id,
        source_kind="library_note",
        external_ref_id=str(note.id),
        title=note.title or f"学习笔记 #{note.id}",
        markdown_body=version.body or "",
    )


def schedule_study_note_index(workspace_id: int, note_id: int) -> None:
    """Fire-and-forget async re-index when a StudyNote is created or edited."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return

    async def _job() -> None:
        try:
            async with SessionLocal() as session:
                await index_study_note_by_id(session, workspace_id, note_id)
                await session.commit()
        except Exception:
            log.warning("study_note_bg_index_failed", exc_info=True)

    task = loop.create_task(_job())
    _ACTIVE_BG_TASKS.add(task)
    task.add_done_callback(_ACTIVE_BG_TASKS.discard)


async def sync_workspace_notes_and_questions(
    session: AsyncSession,
    workspace_id: int,
    *,
    include_public: bool = False,
) -> int:
    """Out-of-band batch sync for existing `StudyNote` and `Question` rows (never called on read path!)."""
    updated = 0
    note_rows = (
        await session.execute(
            select(StudyNote, StudyNoteVersion)
            .join(StudyNoteVersion, StudyNoteVersion.id == StudyNote.current_version_id)
            .where(StudyNote.workspace_id == workspace_id)
        )
    ).all()
    for note, ver in note_rows:
        await upsert_mirrored_markdown_source(
            session,
            workspace_id=workspace_id,
            source_kind="study_note",
            external_ref_id=str(note.id),
            title=note.title or f"学习笔记 #{note.id}",
            markdown_body=ver.body or "",
        )
        updated += 1

    from app.platform.workspace.visibility import bank_list_question_clause

    q_clause = bank_list_question_clause(workspace_id, mine=not include_public)
    questions = (await session.scalars(select(Question).where(q_clause))).all()
    for q in questions:
        skill_name = q.skill.name if getattr(q, "skill", None) is not None else ""
        kw_list = q.keywords if isinstance(q.keywords, list) else ([q.keywords] if isinstance(q.keywords, str) else [])
        kw_txt = " ".join([*(q.tags or []), *kw_list, q.topic or "", q.company or "", skill_name])
        md_parts = [f"# {q.title}", kw_txt]
        await upsert_mirrored_markdown_source(
            session,
            workspace_id=q.workspace_id,
            source_kind="library_question",
            external_ref_id=str(q.id),
            title=q.title or q.short_code,
            markdown_body="\n\n".join(p for p in md_parts if p),
        )
        updated += 1
    return updated


async def recover_interrupted_knowledge_jobs() -> None:
    """Recover `INDEXING` documents with expired leases on startup; mark byte-less `PARSING` uploads failed."""
    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        # Uploaded bytes are never persisted raw once parsing finishes; interrupted PARSING without markdown must be retried by user
        await session.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.status.in_([KnowledgeDocument.STATUS_UPLOADED, KnowledgeDocument.STATUS_PARSING]),
                KnowledgeDocument.parsed_markdown == "",
                (KnowledgeDocument.lease_until.is_(None)) | (KnowledgeDocument.lease_until < now),
            )
            .values(
                status=KnowledgeDocument.STATUS_FAILED,
                progress_pct=0,
                error_code="interrupted_restart",
                error_message="服务重启导致解析中断，请重新上传该文件。",
                lease_owner=None,
                lease_until=None,
            )
        )
        recoverable = (
            await session.scalars(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.status.in_([KnowledgeDocument.STATUS_PARSING, KnowledgeDocument.STATUS_INDEXING]),
                    KnowledgeDocument.parsed_markdown != "",
                    (KnowledgeDocument.lease_until.is_(None)) | (KnowledgeDocument.lease_until < now),
                )
            )
        ).all()
        for doc in recoverable:
            await reindex_knowledge_document(session, doc)
        await session.commit()


async def process_next_knowledge_index_job(
    factory: Any,
    worker_id: str,
    *,
    lease_seconds: float = 120.0,
) -> bool:
    """Claim and index one pending/expired-lease KnowledgeDocument in standalone worker (A8)."""
    now = datetime.now(timezone.utc)
    claimed_id: int | None = None
    claimed_token: int = 0
    async with factory() as session:
        doc = (
            await session.scalars(
                select(KnowledgeDocument)
                .where(
                    KnowledgeDocument.status.in_(
                        [
                            KnowledgeDocument.STATUS_UPLOADED,
                            KnowledgeDocument.STATUS_PARSING,
                            KnowledgeDocument.STATUS_INDEXING,
                        ]
                    ),
                    KnowledgeDocument.parsed_markdown != "",
                    (KnowledgeDocument.lease_until.is_(None)) | (KnowledgeDocument.lease_until < now),
                )
                .order_by(KnowledgeDocument.id.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
        ).first()
        if doc is None:
            return False
        doc.fencing_token = int(doc.fencing_token or 0) + 1
        doc.status = KnowledgeDocument.STATUS_INDEXING
        doc.lease_owner = str(worker_id)[:120]
        doc.lease_until = now + timedelta(seconds=max(15.0, float(lease_seconds)))
        claimed_id = doc.id
        claimed_token = doc.fencing_token
        await session.commit()

    async with factory() as session:
        doc = await session.get(KnowledgeDocument, claimed_id)
        if doc is None or int(doc.fencing_token or 0) != claimed_token:
            return False
        try:
            await reindex_knowledge_document(session, doc)
            await session.commit()
        except Exception as exc:
            await session.rollback()
            log.exception("worker_knowledge_index_failed", extra={"doc_id": claimed_id, "worker_id": worker_id})
            async with factory() as fail_session:
                bad = await fail_session.get(KnowledgeDocument, claimed_id)
                if bad is not None and int(bad.fencing_token or 0) == claimed_token:
                    bad.status = KnowledgeDocument.STATUS_FAILED
                    bad.error_code = "worker_index_failed"
                    bad.error_message = str(exc)[:300]
                    bad.lease_owner = None
                    bad.lease_until = None
                    await fail_session.commit()
        return True


async def shutdown_knowledge_tasks() -> None:
    tasks = list(_ACTIVE_BG_TASKS)
    for t in tasks:
        t.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
