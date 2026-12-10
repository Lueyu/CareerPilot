"""HTTP endpoints for upward ProjectCard v1 import and read access."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace
from app.db import get_session
from app.domains.project.card_import import import_project_card
from app.domains.project.card_schema import CardPayloadTooLargeError, validate_card_payload_bytes
from app.models import ProjectCard, Workspace

router = APIRouter(tags=["project-cards"])


def _card_summary_view(row: ProjectCard) -> dict[str, Any]:
    return {
        "id": row.id,
        "card_id": row.card_id,
        "project_id": row.project_id,
        "schema_version": row.schema_version,
        "phase": row.phase,
        "commit_sha": row.commit_sha,
        "repo_name": row.repo_name,
        "summary": row.summary,
        "answerability_score": row.answerability_score,
        "coverage": row.coverage_json,
        "authorship": row.authorship_json,
        "risks": row.risks_json,
        "redaction_report": row.redaction_report,
        "source": row.source,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.post("/project-cards/import")
async def import_project_card_endpoint(
    request: Request,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    if ws.is_demo or ws.slug == "demo":
        raise HTTPException(status_code=403, detail="演示工作区仅支持只读浏览。")

    raw_bytes = await request.body()
    try:
        validate_card_payload_bytes(raw_bytes)
    except CardPayloadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail="无效的 JSON 请求体") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="ProjectCard 必须是 JSON 对象")

    try:
        return await import_project_card(session, ws, payload)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except CardPayloadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/project-cards")
async def list_project_cards(
    project_id: int | None = None,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    stmt = select(ProjectCard).where(ProjectCard.workspace_id == ws.id)
    if project_id is not None:
        stmt = stmt.where(ProjectCard.project_id == project_id)
    rows = (await session.scalars(stmt.order_by(ProjectCard.updated_at.desc(), ProjectCard.id.desc()).limit(100))).all()
    return {"items": [_card_summary_view(r) for r in rows]}


@router.get("/project-cards/{card_pk}")
async def get_project_card(
    card_pk: int,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    row = await session.scalar(
        select(ProjectCard).where(ProjectCard.id == card_pk, ProjectCard.workspace_id == ws.id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="project card not found")
    return {**_card_summary_view(row), "card": row.card_json}
