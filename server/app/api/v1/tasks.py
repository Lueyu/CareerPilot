"""Unified Task & Message Center API + Async Streaming AI Live Exam endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace
from app.db import get_session
from app.models import Workspace
from app.models.background_task import BackgroundTask
from app.services.interview_exam import InterviewExamConfig
from app.services.live_exam_tasks import (
    cancel_live_exam_task,
    clear_workspace_task_errors,
    create_live_exam_task,
    delete_or_dismiss_task,
    list_unified_workspace_tasks,
    retry_live_exam_task,
    serialize_background_task,
    stream_task_events,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


class CreateLiveExamTaskReq(BaseModel):
    question_count: int = Field(default=5, ge=1, le=20)
    duration_minutes: int | None = Field(default=None, ge=1, le=240)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=120)
    interview_agent: InterviewExamConfig


@router.post("/live-exam", status_code=202)
async def start_live_exam_task(
    req: CreateLiveExamTaskReq,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    return await create_live_exam_task(
        session,
        ws,
        config=req.interview_agent,
        question_count=req.question_count,
        duration_minutes=req.duration_minutes,
        idempotency_key=req.idempotency_key,
    )


@router.get("")
async def list_tasks(
    limit: int = Query(default=40, ge=1, le=100),
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    return await list_unified_workspace_tasks(session, ws.id, limit=limit)


@router.get("/{task_id}")
async def get_task(
    task_id: str,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    row = await session.scalar(
        select(BackgroundTask).where(BackgroundTask.id == task_id, BackgroundTask.workspace_id == ws.id)
    )
    if row is None:
        raise HTTPException(404, "Background task not found")
    return serialize_background_task(row)


@router.get("/{task_id}/stream")
async def stream_task(
    task_id: str,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    row = await session.scalar(
        select(BackgroundTask.id).where(BackgroundTask.id == task_id, BackgroundTask.workspace_id == ws.id)
    )
    if row is None:
        raise HTTPException(404, "Background task not found")
    # Release request-scoped DB session before entering long-lived SSE stream (prevents IDLE IN TRANSACTION pool leak)
    await session.close()
    return StreamingResponse(
        stream_task_events(ws.id, task_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{task_id}/cancel")
async def cancel_task(
    task_id: str,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    return await cancel_live_exam_task(session, ws.id, task_id)


class ClearTaskErrorsReq(BaseModel):
    client_errors: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


@router.post("/errors/clear")
async def clear_task_errors(
    req: ClearTaskErrorsReq | None = None,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    return await clear_workspace_task_errors(
        session,
        ws.id,
        client_errors=req.client_errors if req is not None else [],
    )


@router.delete("/{task_id}")
async def delete_task(
    task_id: str,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    return await delete_or_dismiss_task(session, ws.id, task_id)


@router.post("/{task_id}/retry", status_code=202)
async def retry_task(
    task_id: str,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    return await retry_live_exam_task(session, ws, task_id)
