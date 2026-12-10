"""API endpoints for Human-in-the-Loop (HITL) Tool Invocations (Wave 3 K2)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace, get_workspace_principal
from app.db import get_session
from app.models import Workspace
from app.models.tool_invocation import ToolInvocation
from app.platform.auth.local_credentials import AuthenticatedPrincipal
from app.ai.harness.tools import approve_tool_invocation, reject_tool_invocation, serialize_invocation

Db = Annotated[AsyncSession, Depends(get_session)]
Owner = Annotated[Workspace, Depends(get_workspace)]

router = APIRouter(prefix="/tool-invocations", tags=["tool-invocations"])


class ApproveInvocationBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expected_revision: int | None = Field(default=None, gt=0)
    confirm_text: str | None = Field(default=None, max_length=160)
    channel: str | None = Field(default=None, max_length=24)


class RejectInvocationBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str | None = Field(default=None, max_length=300)
    expected_revision: int | None = Field(default=None, gt=0)


@router.get("")
async def list_invocations(
    session: Db,
    ws: Owner,
    session_id: int | None = Query(default=None, gt=0),
    status: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
):
    stmt = select(ToolInvocation).where(ToolInvocation.workspace_id == ws.id)
    if session_id is not None:
        stmt = stmt.where(ToolInvocation.session_id == session_id)
    if status:
        stmt = stmt.where(ToolInvocation.status == status.strip().upper())
    rows = (await session.scalars(stmt.order_by(ToolInvocation.id.desc()).limit(limit))).all()
    return {"items": [serialize_invocation(r) for r in rows]}


@router.post("/{invocation_id}/approve")
async def approve_endpoint(
    invocation_id: int,
    session: Db,
    ws: Owner,
    body: ApproveInvocationBody | None = None,
    principal: AuthenticatedPrincipal | None = Depends(get_workspace_principal),
    x_interviewbuddy_channel: Annotated[str, Header(alias="X-InterviewBuddy-Channel")] = "web",
):
    resolved_p = principal if isinstance(principal, AuthenticatedPrincipal) else getattr(ws, "_auth_principal", None)
    is_owner = bool(resolved_p.is_owner) if isinstance(resolved_p, AuthenticatedPrincipal) else True
    is_demo = bool(getattr(ws, "is_demo", False))
    channel = (body.channel if body is not None and body.channel else None) or x_interviewbuddy_channel or "web"
    rev = body.expected_revision if body is not None else None
    confirm_text = body.confirm_text if body is not None else None
    return await approve_tool_invocation(
        session,
        ws.id,
        invocation_id,
        expected_revision=rev,
        is_owner=is_owner,
        confirm_text=confirm_text,
        channel=channel,
        is_demo=is_demo,
        account_id=resolved_p.account_id if isinstance(resolved_p, AuthenticatedPrincipal) else None,
        account_tier=resolved_p.account_tier if isinstance(resolved_p, AuthenticatedPrincipal) else "standard",
        auth_method=resolved_p.auth_method if isinstance(resolved_p, AuthenticatedPrincipal) else "pat",
    )


@router.post("/{invocation_id}/reject")
async def reject_endpoint(
    invocation_id: int,
    session: Db,
    ws: Owner,
    body: RejectInvocationBody | None = None,
):
    rev = body.expected_revision if body is not None else None
    rsn = body.reason if body is not None else None
    return await reject_tool_invocation(session, ws.id, invocation_id, reason=rsn, expected_revision=rev)
