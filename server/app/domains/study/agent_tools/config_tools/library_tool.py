"""Library content management NL tool (Knowledge Base, Question Bank, Study Notes, Podcasts) + HITL committers."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.config_control import record_config_audit
from app.domains.podcast import library as podcast_library
from app.domains.study.agent_tools.config_tools.helpers import (
    build_audit_receipt_card,
    build_diff_row,
    build_status_card,
    persist_config_proposal,
)
from app.models import KnowledgeDocument, PodcastEpisode, Question, StudyNote, StudyNoteVersion, ToolInvocation, Workspace


class ManageLibraryContentArgs(StrictToolArgs):
    action: Literal[
        "open_knowledge_upload_card",
        "list_knowledge_docs",
        "retry_knowledge_doc",
        "propose_delete_knowledge_doc",
        "update_question_tags",
        "toggle_question_favorite",
        "propose_update_question",
        "propose_merge_questions",
        "list_notes",
        "propose_update_note",
        "list_podcasts",
        "propose_create_podcast",
        "propose_delete_podcast",
    ] = Field(description="Library content management action.")
    document_id: int | None = Field(default=None, gt=0)
    short_code: str | None = Field(default=None, max_length=32, description="Question short code (e.g. Q-001).")
    target_short_code: str | None = Field(default=None, max_length=32, description="Target canonical question short code for merge.")
    title: str | None = Field(default=None, max_length=240)
    topic: str | None = Field(default=None, max_length=120)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    tags: list[str] | None = Field(default=None, max_length=20)
    favorited: bool = Field(default=True)
    note_id: int | None = Field(default=None, gt=0)
    body: str | None = Field(default=None, max_length=40000)
    question_ids: list[int] | None = Field(default=None, max_length=30)
    podcast_language: Literal["zh", "en"] = Field(default="zh")
    series: bool = Field(default=False)
    episode_id: int | None = Field(default=None, gt=0)


async def _exec_manage_library_content(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: ManageLibraryContentArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    act = args.action
    if act == "open_knowledge_upload_card":
        return {
            "ok": True,
            "status": "card_opened",
            "_ui_config_card": {
                "kind": "upload_handoff",
                "upload_target": "knowledge_document",
                "title": "上传资料至多格式知识库（RAG）",
                "summary": "支持 PDF / PPTX / DOCX / XLSX / CSV / Markdown / 代码 / ZIP（单文件 ≤50MB），上传后自动切块建索引。",
                "accept": ".pdf,.pptx,.docx,.xlsx,.csv,.md,.txt,.html,.ipynb,.zip,.py,.ts,.tsx,.js,.json",
            },
        }

    if act == "list_knowledge_docs":
        docs = (
            await session.scalars(
                select(KnowledgeDocument)
                .where(KnowledgeDocument.workspace_id == ws.id)
                .order_by(KnowledgeDocument.id.desc())
                .limit(20)
            )
        ).all()
        return {
            "ok": True,
            "items": [
                {"id": d.id, "title": d.title or d.file_name or f"Doc #{d.id}", "status": d.status}
                for d in docs
            ],
            "_ui_config_card": build_status_card(
                domain="library",
                title=f"知识库文档列表（{len(docs)} 份）",
                summary="可通过文档 ID 重试索引或发起删除提案。",
                items=[
                    {"label": f"#{d.id}", "value": f"{d.title or d.file_name or '未命名'} [{d.status}]"}
                    for d in docs[:10]
                ] or [{"label": "状态", "value": "暂无知识库文档"}],
                link_to="/library/materials",
                link_label="打开知识库",
            ),
        }

    if act == "retry_knowledge_doc":
        if not args.document_id:
            return {"ok": False, "status": "error", "error_code": "missing_document_id"}
        doc = await session.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.id == args.document_id, KnowledgeDocument.workspace_id == ws.id)
        )
        if doc is None:
            return {"ok": False, "status": "error", "error_code": "document_not_found"}
        doc.status = "UPLOADED"
        if hasattr(doc, "error_message"):
            doc.error_message = None
        await session.flush()
        try:
            from app.ai.rag.knowledge_indexer.jobs import spawn_knowledge_ingest_task

            spawn_knowledge_ingest_task(doc.id)
        except Exception:
            pass
        return {"ok": True, "status": "queued", "document_id": doc.id}

    if act == "propose_delete_knowledge_doc":
        if not args.document_id:
            return {"ok": False, "status": "error", "error_code": "missing_document_id"}
        doc = await session.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.id == args.document_id, KnowledgeDocument.workspace_id == ws.id)
        )
        if doc is None:
            return {"ok": False, "status": "error", "error_code": "document_not_found"}
        doc_label = str(doc.title or doc.file_name or f"doc-{doc.id}")[:60]
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_delete_knowledge_doc",
            title=f"永久删除知识库文档：{doc_label}",
            summary="高危操作：将永久移除该文档及所有向量/BM25 检索分块。",
            arguments={"document_id": doc.id, "label": doc_label},
            diff_fields=[build_diff_row("知识库文档", f"#{doc.id} {doc_label}", "永久删除")],
            risk_tier="T3",
            confirm_phrase=doc_label,
        )

    if act == "toggle_question_favorite":
        if not args.short_code:
            return {"ok": False, "status": "error", "error_code": "missing_short_code"}
        return {
            "ok": True,
            "status": "applied",
            "short_code": args.short_code,
            "favorited": args.favorited,
            "_client_effects": [{"type": "toggle_question_favorite", "short_code": args.short_code, "favorited": args.favorited}],
        }

    if act == "update_question_tags":
        if not args.short_code or args.tags is None:
            return {"ok": False, "status": "error", "error_code": "missing_short_code_or_tags"}
        qrow = await session.scalar(
            select(Question).where(Question.short_code == args.short_code, Question.workspace_id == ws.id)
        )
        if qrow is None:
            return {"ok": False, "status": "error", "error_code": "question_not_found", "message": "未找到该自有题目（仅支持编辑本工作区题目）。"}
        prev_tags = list(qrow.tags or [])
        next_tags = [t.strip()[:40] for t in args.tags if t.strip()][:16]
        qrow.tags = next_tags
        audit = await record_config_audit(
            session,
            workspace_id=ws.id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            actor_account_id=ctx.account_id,
            domain="library",
            action="update_question_meta",
            risk_tier="T1",
            target_ref=qrow.short_code,
            summary=f"更新题目 {qrow.short_code} 标签",
            before={"short_code": qrow.short_code, "tags": prev_tags},
            after={"short_code": qrow.short_code, "tags": next_tags},
            undo_supported=True,
        )
        return {
            "ok": True,
            "status": "applied",
            "short_code": qrow.short_code,
            "tags": next_tags,
            "audit_id": audit.id,
            "_ui_config_card": build_audit_receipt_card(
                audit_id=audit.id,
                domain="library",
                title=f"已更新题目 {qrow.short_code} 标签",
                summary=f"{', '.join(prev_tags) or '无'} → {', '.join(next_tags) or '无'}",
            ),
            "_client_effects": [{"type": "refresh_context"}],
        }

    if act == "propose_update_question":
        if not args.short_code:
            return {"ok": False, "status": "error", "error_code": "missing_short_code"}
        qrow = await session.scalar(
            select(Question).where(Question.short_code == args.short_code, Question.workspace_id == ws.id)
        )
        if qrow is None:
            return {"ok": False, "status": "error", "error_code": "question_not_found"}
        diffs = []
        if args.title is not None:
            diffs.append(build_diff_row("题目标题", qrow.title, args.title))
        if args.topic is not None:
            diffs.append(build_diff_row("主题", qrow.topic, args.topic))
        if args.difficulty is not None:
            diffs.append(build_diff_row("难度", qrow.difficulty, args.difficulty))
        if args.tags is not None:
            diffs.append(build_diff_row("标签", ", ".join(qrow.tags or []), ", ".join(args.tags)))
        if not diffs:
            return {"ok": False, "status": "error", "error_code": "no_fields_to_update"}
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_update_question_meta",
            title=f"修改题库题目：{qrow.short_code}",
            summary="将更新题目标题/主题/难度或标签，支持执行后一键撤销。",
            arguments={"short_code": qrow.short_code, "title": args.title, "topic": args.topic, "difficulty": args.difficulty, "tags": args.tags},
            diff_fields=diffs,
            risk_tier="T2",
        )

    if act == "propose_merge_questions":
        if not args.short_code or not args.target_short_code:
            return {"ok": False, "status": "error", "error_code": "missing_merge_codes"}
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_merge_questions",
            title=f"合并重复题目：{args.short_code} → {args.target_short_code}",
            summary="将源题目归并至目标标准题并保留历史作答追溯。",
            arguments={"source_short_code": args.short_code, "target_short_code": args.target_short_code},
            diff_fields=[build_diff_row("重复题合并", args.short_code, f"归并至 {args.target_short_code}")],
            risk_tier="T2",
        )

    if act == "list_notes":
        notes = (
            await session.scalars(
                select(StudyNote).where(StudyNote.workspace_id == ws.id).order_by(StudyNote.id.desc()).limit(15)
            )
        ).all()
        return {
            "ok": True,
            "items": [{"id": n.id, "title": n.title} for n in notes],
            "_ui_config_card": build_status_card(
                domain="library",
                title=f"学习笔记列表（{len(notes)} 篇）",
                summary="可通过笔记 ID 修改内容。",
                items=[{"label": f"#{n.id}", "value": n.title[:100]} for n in notes[:10]] or [{"label": "状态", "value": "暂无笔记"}],
                link_to="/library/materials",
                link_label="打开笔记库",
            ),
        }

    if act == "propose_update_note":
        if not args.note_id or (args.title is None and args.body is None):
            return {"ok": False, "status": "error", "error_code": "missing_note_update_fields"}
        nrow = await session.scalar(select(StudyNote).where(StudyNote.id == args.note_id, StudyNote.workspace_id == ws.id))
        if nrow is None:
            return {"ok": False, "status": "error", "error_code": "note_not_found"}
        cur_ver = (
            await session.get(StudyNoteVersion, nrow.current_version_id)
            if nrow.current_version_id
            else None
        )
        cur_body = (cur_ver.body if cur_ver else "") or ""
        diffs = []
        if args.title is not None:
            diffs.append(build_diff_row("笔记标题", nrow.title, args.title))
        if args.body is not None:
            diffs.append(build_diff_row("笔记正文", f"{len(cur_body)} 字符", f"{len(args.body)} 字符"))
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_update_study_note",
            title=f"修改学习笔记 #{nrow.id}：{args.title or nrow.title}",
            summary="确认后写入新版本并更新学习笔记内容。",
            arguments={"note_id": nrow.id, "title": args.title, "body": args.body},
            diff_fields=diffs,
            risk_tier="T2",
        )

    if act == "list_podcasts":
        eps = (
            await session.scalars(
                select(PodcastEpisode).where(PodcastEpisode.workspace_id == ws.id).order_by(PodcastEpisode.id.desc()).limit(15)
            )
        ).all()
        return {
            "ok": True,
            "items": [{"id": e.id, "title": e.title, "status": e.status, "language": getattr(e, "language", "zh")} for e in eps],
            "_ui_config_card": build_status_card(
                domain="library",
                title=f"通勤播客列表（{len(eps)} 集）",
                summary="支持从题库选题生成新播客或删除旧集数。",
                items=[{"label": f"#{e.id}", "value": f"{e.title[:70]} [{e.status}]"} for e in eps[:10]] or [{"label": "状态", "value": "暂无播客"}],
                link_to="/library/podcasts",
                link_label="打开播客库",
            ),
        }

    if act == "propose_create_podcast":
        qids = list(args.question_ids or [])
        if not qids:
            qrows = (
                await session.scalars(
                    select(Question.id).where(Question.workspace_id == ws.id).order_by(Question.id.desc()).limit(5)
                )
            ).all()
            qids = [int(x) for x in qrows]
        if not qids:
            return {"ok": False, "status": "error", "error_code": "no_questions_for_podcast", "message": "题库暂无题目可供生成播客。"}
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_create_podcast",
            title=f"生成通勤播客（{len(qids)} 题 · {args.podcast_language}）",
            summary="将排队生成播客讲稿并合成音频，可在播客库查看进度。",
            arguments={"question_ids": qids, "language": args.podcast_language, "series": args.series},
            diff_fields=[
                build_diff_row("选题数", "0", f"{len(qids)} 题"),
                build_diff_row("语言 / 串联", "默认", f"{args.podcast_language} / {'合集' if args.series else '单集'}"),
            ],
            risk_tier="T2",
        )

    # propose_delete_podcast (T3)
    if not args.episode_id:
        return {"ok": False, "status": "error", "error_code": "missing_episode_id"}
    ep = await session.scalar(select(PodcastEpisode).where(PodcastEpisode.id == args.episode_id, PodcastEpisode.workspace_id == ws.id))
    if ep is None:
        return {"ok": False, "status": "error", "error_code": "episode_not_found"}
    ep_label = (ep.title or f"episode-{ep.id}")[:60]
    return await persist_config_proposal(
        session,
        ctx=ctx,
        committer_name="propose_delete_podcast",
        title=f"删除播客集数：{ep_label}",
        summary="高危操作：将永久删除该播客集数及关联音频。",
        arguments={"episode_id": ep.id, "title": ep_label},
        diff_fields=[build_diff_row("播客", f"#{ep.id} {ep_label}", "永久删除")],
        risk_tier="T3",
        confirm_phrase=ep_label,
    )


async def commit_delete_knowledge_doc(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    doc_id = int((inv.arguments_json or {}).get("document_id") or 0)
    doc = await session.scalar(
        select(KnowledgeDocument).where(KnowledgeDocument.id == doc_id, KnowledgeDocument.workspace_id == inv.workspace_id)
    )
    if doc is None:
        raise HTTPException(404, "知识库文档不存在。")
    label = str(doc.title or doc.file_name or doc_id)
    await session.delete(doc)
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="library",
        action="delete_knowledge_doc",
        risk_tier="T3",
        target_ref=f"kb:{doc_id}",
        summary=f"删除知识库文档「{label}」",
        undo_supported=False,
    )
    return {"entity": "knowledge_doc_deleted", "document_id": doc_id, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_update_question_meta(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    code = str(args.get("short_code") or "")
    qrow = await session.scalar(select(Question).where(Question.short_code == code, Question.workspace_id == inv.workspace_id))
    if qrow is None:
        raise HTTPException(404, "目标题目不存在。")
    before = {"short_code": code, "title": qrow.title, "topic": qrow.topic, "difficulty": qrow.difficulty, "tags": list(qrow.tags or [])}
    if args.get("title") is not None:
        qrow.title = str(args["title"]).strip()[:240]
    if args.get("topic") is not None:
        qrow.topic = str(args["topic"]).strip()[:120]
    if args.get("difficulty") is not None:
        qrow.difficulty = int(args["difficulty"])
    if args.get("tags") is not None:
        qrow.tags = [str(t).strip()[:40] for t in args["tags"] if str(t).strip()][:16]
    after = {"short_code": code, "title": qrow.title, "topic": qrow.topic, "difficulty": qrow.difficulty, "tags": list(qrow.tags or [])}
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="library",
        action="update_question_meta",
        risk_tier="T2",
        target_ref=code,
        summary=f"更新题目 {code} 元信息",
        before=before,
        after=after,
        undo_supported=True,
    )
    return {"entity": "question_updated", "short_code": code, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_merge_questions(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    src_code = str(args.get("source_short_code") or "")
    dst_code = str(args.get("target_short_code") or "")
    src = await session.scalar(select(Question).where(Question.short_code == src_code, Question.workspace_id == inv.workspace_id))
    dst = await session.scalar(select(Question).where(Question.short_code == dst_code, Question.workspace_id == inv.workspace_id))
    if src is None or dst is None or src.id == dst.id:
        raise HTTPException(404, "源题目或目标题目不存在。")
    src.canonical_question_id = dst.id
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="library",
        action="merge_questions",
        risk_tier="T2",
        target_ref=f"{src_code}->{dst_code}",
        summary=f"合并题目 {src_code} 至 {dst_code}",
        undo_supported=False,
    )
    return {"entity": "questions_merged", "source": src_code, "target": dst_code, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_update_study_note(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    args = dict(inv.arguments_json or {})
    nid = int(args.get("note_id") or 0)
    nrow = await session.scalar(select(StudyNote).where(StudyNote.id == nid, StudyNote.workspace_id == inv.workspace_id))
    if nrow is None:
        raise HTTPException(404, "学习笔记不存在。")
    cur_ver = await session.get(StudyNoteVersion, nrow.current_version_id) if nrow.current_version_id else None
    next_title = str(args["title"]).strip()[:200] if args.get("title") is not None else nrow.title
    next_body = str(args["body"]) if args.get("body") is not None else ((cur_ver.body if cur_ver else "") or "")
    new_ver = StudyNoteVersion(
        note_id=nrow.id,
        base_version_id=nrow.current_version_id,
        title=next_title,
        body=next_body,
        author="user",
    )
    session.add(new_ver)
    await session.flush()
    nrow.title = next_title
    nrow.current_version_id = new_ver.id
    nrow.updated_at = now
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="library",
        action="update_study_note",
        risk_tier="T2",
        target_ref=f"note:{nid}",
        summary=f"更新学习笔记 #{nid}：{nrow.title}",
        undo_supported=False,
    )
    return {"entity": "study_note_updated", "note_id": nid, "version_id": new_ver.id, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_create_podcast(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    qids = [int(x) for x in (args.get("question_ids") or [])]
    res = await podcast_library.import_sources(
        session,
        inv.workspace_id,
        qids,
        bool(args.get("series", False)),
        None,
        language=str(args.get("language") or "zh"),
    )
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="library",
        action="create_podcast",
        risk_tier="T2",
        summary=f"排队生成 {len(qids)} 题通勤播客",
        undo_supported=False,
    )
    return {"entity": "podcast_created", "result": res, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_delete_podcast(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    eid = int((inv.arguments_json or {}).get("episode_id") or 0)
    ep = await session.scalar(select(PodcastEpisode).where(PodcastEpisode.id == eid, PodcastEpisode.workspace_id == inv.workspace_id))
    if ep is None:
        raise HTTPException(404, "播客集数不存在。")
    title = ep.title
    await session.delete(ep)
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="library",
        action="delete_podcast",
        risk_tier="T3",
        target_ref=f"podcast:{eid}",
        summary=f"删除播客集数「{title}」",
        undo_supported=False,
    )
    return {"entity": "podcast_deleted", "episode_id": eid, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


MANAGE_LIBRARY_TOOL_SPEC = AgentToolSpec(
    name="manage_library_content",
    description=(
        "Manage InterviewBuddy library content via NL: open multi-format Knowledge Base upload card, list/retry/delete KB docs, "
        "edit/tag/favorite/merge question bank items, list/update study notes, and list/create/delete commute podcasts."
    ),
    args_model=ManageLibraryContentArgs,
    side_effect_level="AUTONOMOUS_MEMORY_WRITE",
    handler=_exec_manage_library_content,
)
