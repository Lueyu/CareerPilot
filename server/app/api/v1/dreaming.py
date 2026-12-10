"""API endpoints for Nightly Memory Dreaming reports and manual triggers."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace, get_workspace_principal
from app.db import get_session
from app.domains.learning.dream_report import (
    get_dreaming_status_payload,
    run_dream_for_workspace,
)
from app.models import Workspace
from app.platform.auth.local_credentials import AuthenticatedPrincipal

Db = Annotated[AsyncSession, Depends(get_session)]
Owner = Annotated[Workspace, Depends(get_workspace)]

router = APIRouter(tags=["dreaming"])


class DreamRunBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False


@router.get("/memory/dream-reports/latest")
async def latest_dream_report_endpoint(session: Db, ws: Owner):
    """Return latest Dream Morning Report & dreaming configuration for the workspace."""
    return await get_dreaming_status_payload(session, ws)


@router.post("/memory/dream/run")
async def run_dream_endpoint(
    session: Db,
    ws: Owner,
    body: DreamRunBody | None = None,
    principal: AuthenticatedPrincipal | None = Depends(get_workspace_principal),
):
    """Trigger Memory Dreaming cleanly, enforcing Demo 403, BYOK, spend_fuse, and PolicyEngine."""
    if bool(getattr(ws, "is_demo", False)) or ws.slug == "demo":
        raise HTTPException(
            status_code=403,
            detail={
                "code": "DEMO_READ_ONLY",
                "message": "演示（Demo）工作区为只读体验模式，不支持运行夜间记忆整理（Dreaming）。",
            },
        )
    resolved_p = principal if isinstance(principal, AuthenticatedPrincipal) else getattr(ws, "_auth_principal", None)
    is_owner = bool(getattr(resolved_p, "is_owner", False))
    account_id = getattr(resolved_p, "account_id", None)
    force = bool(body.force) if body is not None else False
    result = await run_dream_for_workspace(
        session,
        ws,
        force=force,
        is_owner=is_owner,
        account_id=account_id,
    )
    await session.commit()
    latest = await get_dreaming_status_payload(session, ws)
    return {
        **result,
        "ok": result.get("status") == "completed",
        "config": latest.get("config"),
    }


__all__ = ["DreamRunBody", "router"]
