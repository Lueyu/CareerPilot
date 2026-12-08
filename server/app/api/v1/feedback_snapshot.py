"""Daily user feedback snapshot capture endpoint (re-exporting shared helper)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace
from app.api.product_feedback import FeedbackSnapshotInput, persist_feedback_snapshot
from app.db import get_session
from app.models.workspace import Workspace

__all__ = ["FeedbackSnapshotInput", "persist_feedback_snapshot", "router"]

router = APIRouter(tags=["日常反馈抓拍"])


@router.post("/feedback/snapshot", status_code=201)
async def create_feedback_snapshot(
    body: FeedbackSnapshotInput,
    session: Annotated[AsyncSession, Depends(get_session)],
    workspace: Annotated[Workspace, Depends(get_workspace)],
):
    row = await persist_feedback_snapshot(session, workspace=workspace, payload=body, commit=True)
    return {"id": row.id, "status": row.status}
