"""REST API endpoints for M3 Post-Interview Debrief & Evidence Audit."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace
from app.db import get_session
from app.domains.project.debrief_workflow import run_debrief_action
from app.models import Workspace

Db = Annotated[AsyncSession, Depends(get_session)]
Owner = Annotated[Workspace, Depends(get_workspace)]

router = APIRouter(prefix="/debrief", tags=["debrief"])


def _build_ctx(ws: Workspace) -> SimpleNamespace:
    principal = getattr(ws, "_auth_principal", None)
    is_owner = bool(principal.is_owner) if principal is not None else bool(ws.owner_account_id is None)
    return SimpleNamespace(
        workspace_id=ws.id,
        is_owner=is_owner,
        is_demo=bool(ws.is_demo or ws.slug == "demo"),
        channel="web",
        pack_id=getattr(ws, "pack_id", None),
    )


def _guard_mutating(ws: Workspace) -> None:
    if ws.is_demo or ws.slug == "demo":
        raise HTTPException(status_code=403, detail="演示工作区仅支持只读浏览。")


class DebriefImportBody(BaseModel):
    model_config = ConfigDict(extra="allow")
    session_id: int | None = None
    entry_type: Literal["transcript", "quick_notes"] = "transcript"
    transcript: str = Field(default="", max_length=60000)
    quick_notes: list[dict[str, Any]] = Field(default_factory=list)
    company: str = Field(default="", max_length=120)
    role: str = Field(default="", max_length=120)
    round_label: str = Field(default="", max_length=80)


class DebriefFeedbackBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=80)
    rating: Literal["accurate", "inaccurate"]


class DebriefCommitBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected_item_ids: list[str] = Field(default_factory=list)
    company: str = Field(default="", max_length=120)
    role: str = Field(default="", max_length=120)
    round_label: str = Field(default="", max_length=80)


async def _dispatch_debrief(action: str, session: AsyncSession, ws: Workspace, payload: dict[str, Any], *, mutate: bool = True) -> dict[str, Any]:
    if mutate:
        _guard_mutating(ws)
    try:
        res = await run_debrief_action(action, session, _build_ctx(ws), payload)
        if mutate:
            await session.commit()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/import")
async def import_debrief(body: DebriefImportBody, ws: Owner, session: Db) -> dict[str, Any]:
    return await _dispatch_debrief("import_transcript", session, ws, body.model_dump())


@router.post("/{debrief_id}/swap-speakers")
async def swap_debrief_speakers(debrief_id: int, ws: Owner, session: Db) -> dict[str, Any]:
    return await _dispatch_debrief("swap_speakers", session, ws, {"debrief_id": debrief_id})


@router.post("/{debrief_id}/audit")
async def audit_debrief(debrief_id: int, ws: Owner, session: Db) -> dict[str, Any]:
    return await _dispatch_debrief("audit", session, ws, {"debrief_id": debrief_id})


@router.post("/{debrief_id}/feedback")
async def feedback_debrief(debrief_id: int, body: DebriefFeedbackBody, ws: Owner, session: Db) -> dict[str, Any]:
    return await _dispatch_debrief("feedback", session, ws, {"debrief_id": debrief_id, **body.model_dump()})


@router.post("/{debrief_id}/commit")
async def commit_debrief(debrief_id: int, body: DebriefCommitBody, ws: Owner, session: Db) -> dict[str, Any]:
    return await _dispatch_debrief("commit", session, ws, {"debrief_id": debrief_id, **body.model_dump()})


@router.get("/{debrief_id}")
async def get_debrief(debrief_id: int, ws: Owner, session: Db) -> dict[str, Any]:
    return await _dispatch_debrief("status", session, ws, {"debrief_id": debrief_id}, mutate=False)
