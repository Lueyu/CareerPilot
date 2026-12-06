"""Prometheus scrape endpoint protected by owner/developer authentication boundary (G2/G11)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_developer_or_owner
from app.db import get_session
from app.ai.telemetry.metrics import render_prometheus_metrics

router = APIRouter()


@router.get("/metrics", include_in_schema=False, dependencies=[Depends(require_developer_or_owner)])
async def prometheus_metrics(session: AsyncSession = Depends(get_session)) -> Response:
    payload, content_type = await render_prometheus_metrics(session)
    return Response(
        content=payload,
        media_type=content_type,
        headers={"Cache-Control": "no-store"},
    )
