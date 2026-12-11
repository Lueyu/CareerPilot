"""Background worker job runner for nightly Memory Dreaming (`process_next_dream_job`)."""
from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any

from sqlalchemy import select

from app.ai.memory.long_term.dreaming import (
    DreamingHooks,
    check_dream_eligibility,
    run_workspace_dream,
)
from app.domains.learning.dream_report import build_dreaming_hooks
from app.models import Workspace
from app.platform.runtime.spend_fuse import is_spend_fuse_tripped

logger = logging.getLogger("interviewbuddy.dream_jobs")


async def process_next_dream_job(
    factory: Any,
    worker_id: str,
    *,
    now: datetime | None = None,
    hooks: DreamingHooks | None = None,
) -> bool:
    """Find and execute at most one eligible idle workspace dream job. Returns True if work ran."""
    del worker_id
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    try:
        async with factory() as session:
            if await is_spend_fuse_tripped(session):
                return False
            workspaces = (
                await session.scalars(
                    select(Workspace).where(Workspace.is_demo.is_(False)).order_by(Workspace.id.asc()).limit(100)
                )
            ).all()
            candidate_id: int | None = None
            for ws in workspaces:
                ok, _reason, _meta = await check_dream_eligibility(session, ws, force=False, now=ref_now)
                if ok:
                    candidate_id = ws.id
                    break
            if candidate_id is None:
                return False

            locked_ws = await session.scalar(
                select(Workspace).where(Workspace.id == candidate_id).with_for_update(skip_locked=True)
            )
            if locked_ws is None:
                return False
            res = await run_workspace_dream(
                session,
                locked_ws,
                force=False,
                now=ref_now,
                hooks=hooks or build_dreaming_hooks(),
            )
            if res.get("status") != "completed":
                await session.rollback()
                return False
            await session.commit()
            return True
    except Exception as exc:
        logger.warning("Dream worker poll skipped (%s: %s)", type(exc).__name__, exc)
        return False


__all__ = ["process_next_dream_job"]
