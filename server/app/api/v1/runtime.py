"""Runtime capabilities, storage quota breakdown, and session archiving API (`/api/v1/runtime/*`)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace, require_auth
from app.db import get_session
from app.models import Workspace
from app.platform.auth.local_credentials import AuthenticatedPrincipal
from app.platform.runtime.capabilities import resolve_runtime_capabilities
from app.platform.runtime.storage_quota import (
    archive_excess_sessions,
    get_workspace_storage_quota,
)

router = APIRouter(prefix="/runtime", tags=["runtime"])


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


class ArchiveSessionsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keep_recent_sessions: int = Field(default=5, ge=0, le=100)
    keep_recent_messages_per_session: int = Field(default=0, ge=0, le=50)


@router.get("/capabilities")
async def get_runtime_capabilities(
    response: Response,
    ws: Workspace = Depends(get_workspace),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _no_store(response)
    caps = await resolve_runtime_capabilities(
        session,
        workspace_id=ws.id,
        account_id=principal.account_id,
        is_demo=bool(ws.is_demo),
        include_storage_quota=True,
    )
    return {
        **caps.to_dict(),
        "account_authenticated": bool(principal.account_id is not None),
    }


@router.get("/storage-quota")
async def get_storage_quota(
    response: Response,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _no_store(response)
    report = await get_workspace_storage_quota(session, ws.id)
    return report.to_dict()


@router.post("/storage-quota/archive-sessions")
async def post_archive_excess_sessions(
    response: Response,
    body: ArchiveSessionsBody | None = None,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _no_store(response)
    req = body or ArchiveSessionsBody()
    result = await archive_excess_sessions(
        session,
        ws.id,
        keep_recent_sessions=req.keep_recent_sessions,
        keep_recent_messages_per_session=req.keep_recent_messages_per_session,
    )
    await session.commit()
    quota = await get_workspace_storage_quota(session, ws.id)
    return {
        **result.to_dict(),
        "quota": quota.to_dict(),
    }
