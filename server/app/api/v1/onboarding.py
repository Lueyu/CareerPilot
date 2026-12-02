"""Onboarding wizard, 5-step Spotlight Tour, and 4-item status-driven Checklist API."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace, require_auth
from app.db import get_session
from app.models import (
    CompetencySnapshot,
    Exam,
    ImportSession,
    Project,
    Question,
    StudyPractice,
    StudySession,
    Workspace,
)
from app.services.llm import get_workspace_llm_config
from app.services.llm_presets import detect_preset_id, serialize_presets
from app.services.local_credentials import AuthenticatedPrincipal

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

_DEFAULT_PREFS = {
    "version": 1,
    "wizard_completed_at": None,
    "wizard_skipped_at": None,
    "tour_completed_at": None,
    "tour_skipped_at": None,
    "checklist_dismissed": False,
    "focus_domains": [],
    "force_wizard": False,
}


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_onboarding_prefs(ws: Workspace) -> dict:
    raw = (ws.preferences or {}).get("onboarding") if isinstance(ws.preferences, dict) else None
    if isinstance(raw, dict):
        return {**_DEFAULT_PREFS, **raw}
    return dict(_DEFAULT_PREFS)


def _write_onboarding_prefs(ws: Workspace, updated: dict) -> None:
    prefs = dict(ws.preferences or {}) if isinstance(ws.preferences, dict) else {}
    prefs["onboarding"] = updated
    ws.preferences = prefs


async def _build_state_payload(
    session: AsyncSession,
    ws: Workspace,
    scope: AuthenticatedPrincipal,
) -> dict:
    ob = _read_onboarding_prefs(ws)

    session_count = int(
        await session.scalar(select(func.count(StudySession.id)).where(StudySession.workspace_id == ws.id)) or 0
    )
    exam_count = int(
        await session.scalar(select(func.count(Exam.id)).where(Exam.workspace_id == ws.id)) or 0
    )
    practice_count = int(
        await session.scalar(select(func.count(StudyPractice.id)).where(StudyPractice.workspace_id == ws.id)) or 0
    )
    material_count = int(
        (await session.scalar(select(func.count(ImportSession.id)).where(ImportSession.workspace_id == ws.id)) or 0)
        + (await session.scalar(select(func.count(Project.id)).where(Project.workspace_id == ws.id)) or 0)
        + (
            await session.scalar(
                select(func.count(Question.id)).where(Question.workspace_id == ws.id)
            )
            or 0
        )
    )
    competency_count = int(
        await session.scalar(
            select(func.count(CompetencySnapshot.id)).where(CompetencySnapshot.workspace_id == ws.id)
        )
        or 0
    )

    llm_cfg = await get_workspace_llm_config(ws.id, is_owner=scope.is_owner)
    llm_ready = bool(llm_cfg.get("provider") and llm_cfg.get("api_key"))

    wizard_done = bool(ob.get("wizard_completed_at") or ob.get("wizard_skipped_at"))
    tour_done = bool(ob.get("tour_completed_at") or ob.get("tour_skipped_at"))

    # Newly registered account (force_wizard=True) ALWAYS sees the wizard once even on claimed personal data (Q13=B).
    # Legacy PAT-only sessions on populated workspaces stay non-intrusive unless manually replayed.
    if ws.is_demo:
        should_show_wizard = False
    elif ob.get("force_wizard"):
        should_show_wizard = not wizard_done
    else:
        should_show_wizard = (not wizard_done) and session_count == 0 and exam_count == 0

    should_show_tour = (not ws.is_demo) and wizard_done and (not tour_done)

    role_configured = bool((ws.target_role or "").strip() and (ws.target_level or "").strip())
    first_practice_done = (session_count + exam_count + practice_count) > 0
    material_or_competency = (material_count + competency_count) > 0 or bool(ob.get("competency_visited_at"))

    checklist = {
        "role_configured": role_configured,
        "model_ready": llm_ready,
        "first_practice_done": first_practice_done,
        "material_or_competency_checked": material_or_competency,
    }
    completed_items = sum(1 for v in checklist.values() if v)
    all_checklist_done = completed_items == len(checklist)

    return {
        "onboarding": {
            "version": int(ob.get("version") or 1),
            "wizard_completed_at": ob.get("wizard_completed_at"),
            "wizard_skipped_at": ob.get("wizard_skipped_at"),
            "tour_completed_at": ob.get("tour_completed_at"),
            "tour_skipped_at": ob.get("tour_skipped_at"),
            "checklist_dismissed": bool(ob.get("checklist_dismissed", False)),
            "focus_domains": list(ob.get("focus_domains") or []),
            "should_show_wizard": should_show_wizard,
            "should_show_tour": should_show_tour,
            "show_checklist": (not ws.is_demo) and (not bool(ob.get("checklist_dismissed", False))) and (not all_checklist_done),
        },
        "workspace": {
            "id": ws.id,
            "slug": ws.slug,
            "name": ws.name,
            "target_role": ws.target_role,
            "target_level": ws.target_level,
            "is_demo": ws.is_demo,
            "has_existing_profile": bool(session_count > 0 or exam_count > 0 or (ws.target_role or "").strip()),
        },
        "llm": {
            "configured": llm_ready,
            "source": str(llm_cfg.get("source", "none")),
            "provider": llm_cfg.get("provider") or None,
            "base_url": llm_cfg.get("base_url") or None,
            "model": llm_cfg.get("model") or None,
            "daily_limit_cny": llm_cfg.get("daily_limit_cny"),
            "preset_id": detect_preset_id(llm_cfg.get("provider"), llm_cfg.get("base_url")),
            "presets": serialize_presets(),
        },
        "checklist": {
            **checklist,
            "completed_count": completed_items,
            "total_count": len(checklist),
        },
    }


class OnboardingPatchBody(BaseModel):
    action: Literal[
        "save_profile",
        "complete_wizard",
        "skip_wizard",
        "complete_tour",
        "skip_tour",
        "dismiss_checklist",
        "mark_competency_visited",
        "replay_wizard",
        "replay_tour",
        "reset_all",
    ]
    target_role: str | None = Field(default=None, max_length=160)
    target_level: str | None = Field(default=None, max_length=32)
    focus_domains: list[str] | None = None


@router.get("/state")
async def get_onboarding_state(
    ws: Workspace = Depends(get_workspace),
    scope: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await _build_state_payload(session, ws, scope)


@router.patch("/state")
async def patch_onboarding_state(
    body: OnboardingPatchBody,
    ws: Workspace = Depends(get_workspace),
    scope: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
) -> dict:
    ob = _read_onboarding_prefs(ws)
    now = _iso_now()

    if body.action == "save_profile":
        if body.target_role is not None and body.target_role.strip():
            ws.target_role = body.target_role.strip()[:160]
        if body.target_level is not None and body.target_level.strip():
            ws.target_level = body.target_level.strip()[:16]
        if body.focus_domains is not None:
            ob["focus_domains"] = [str(d).strip()[:40] for d in body.focus_domains if str(d).strip()][:8]
    elif body.action == "complete_wizard":
        ob["wizard_completed_at"] = now
        ob["force_wizard"] = False
    elif body.action == "skip_wizard":
        ob["wizard_skipped_at"] = now
        ob["force_wizard"] = False
    elif body.action == "complete_tour":
        ob["tour_completed_at"] = now
    elif body.action == "skip_tour":
        ob["tour_skipped_at"] = now
    elif body.action == "dismiss_checklist":
        ob["checklist_dismissed"] = True
    elif body.action == "mark_competency_visited":
        ob["competency_visited_at"] = now
    elif body.action == "replay_wizard":
        ob["wizard_completed_at"] = None
        ob["wizard_skipped_at"] = None
        ob["tour_completed_at"] = None
        ob["tour_skipped_at"] = None
        ob["force_wizard"] = True
    elif body.action == "replay_tour":
        if not ob.get("wizard_completed_at") and not ob.get("wizard_skipped_at"):
            ob["wizard_completed_at"] = now
        ob["tour_completed_at"] = None
        ob["tour_skipped_at"] = None
    elif body.action == "reset_all":
        ob = {**_DEFAULT_PREFS, "force_wizard": True}

    _write_onboarding_prefs(ws, ob)
    session.add(ws)
    await session.commit()
    await session.refresh(ws)
    return await _build_state_payload(session, ws, scope)
