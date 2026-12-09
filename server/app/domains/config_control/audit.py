"""Unified ConfigAuditLog recording & atomic one-click Undo across reversible config domains."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.telemetry.diagnostics import redact_sensitive_payload
from app.models import ConfigAuditLog, Project, Question, StudySession, Workspace
from app.models.auth import AuthAccount
from app.models.workspace import User
from app.models.workspace_skill import WorkspaceSkill


def serialize_audit(row: ConfigAuditLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "session_id": row.session_id,
        "message_id": row.message_id,
        "domain": row.domain,
        "action": row.action,
        "risk_tier": row.risk_tier,
        "target_ref": row.target_ref,
        "summary": row.summary,
        "before": row.before_json or {},
        "after": row.after_json or {},
        "undo_supported": bool(row.undo_supported and row.undone_at is None),
        "undone_at": row.undone_at.isoformat() if row.undone_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def record_config_audit(
    session: AsyncSession,
    *,
    workspace_id: int,
    domain: str,
    action: str,
    summary: str,
    risk_tier: str = "T1",
    target_ref: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    undo_supported: bool = False,
    session_id: int | None = None,
    message_id: int | None = None,
    actor_account_id: int | None = None,
) -> ConfigAuditLog:
    safe_before = redact_sensitive_payload(before or {}, max_str_bytes=4096)
    safe_after = redact_sensitive_payload(after or {}, max_str_bytes=4096)
    row = ConfigAuditLog(
        workspace_id=workspace_id,
        session_id=session_id,
        message_id=message_id,
        actor_account_id=actor_account_id,
        domain=domain[:48],
        action=action[:64],
        risk_tier=risk_tier[:8],
        target_ref=(target_ref[:120] if target_ref else None),
        summary=summary[:1000],
        before_json=safe_before if isinstance(safe_before, dict) else {},
        after_json=safe_after if isinstance(safe_after, dict) else {},
        undo_supported=undo_supported,
    )
    session.add(row)
    await session.flush()
    return row


async def list_config_audits(
    session: AsyncSession,
    workspace_id: int,
    *,
    domain: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    stmt = select(ConfigAuditLog).where(ConfigAuditLog.workspace_id == workspace_id)
    if domain:
        stmt = stmt.where(ConfigAuditLog.domain == domain.strip())
    rows = (
        await session.scalars(stmt.order_by(ConfigAuditLog.id.desc()).limit(max(1, min(limit, 100))))
    ).all()
    return [serialize_audit(r) for r in rows]


async def undo_config_audit(
    session: AsyncSession,
    ws: Workspace,
    audit_id: int,
    *,
    is_owner: bool = False,
) -> dict[str, Any]:
    row = await session.scalar(
        select(ConfigAuditLog)
        .where(ConfigAuditLog.id == audit_id, ConfigAuditLog.workspace_id == ws.id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, "配置变更记录不存在。")
    if row.undone_at is not None:
        return {"ok": True, "already_undone": True, "audit": serialize_audit(row), "client_effects": []}
    if not row.undo_supported:
        raise HTTPException(409, "该配置变更不支持一键撤销。")

    before = dict(row.before_json or {})
    client_effects: list[dict[str, Any]] = [{"type": "refresh_context"}]

    if row.action == "set_llm_runtime":
        scope = str(before.get("scope") or "workspace")
        restore_val = {
            "thinking_mode": before.get("thinking_mode", "auto"),
            "output_budget_preset": before.get("output_budget_preset", "standard"),
            "max_output_tokens": before.get("max_output_tokens"),
        }
        if scope == "session" and row.session_id:
            srow = await session.get(StudySession, row.session_id)
            if srow is not None and srow.workspace_id == ws.id:
                srow.context = {**(srow.context or {}), "llm_runtime": restore_val}
        else:
            ws.preferences = {**(ws.preferences or {}), "llm_runtime": restore_val}

    elif row.action == "set_session_model":
        prev_model = before.get("model_id")
        if row.session_id:
            srow = await session.get(StudySession, row.session_id)
            if srow is not None and srow.workspace_id == ws.id:
                srow.context = {**(srow.context or {}), "active_model_id": prev_model}
        client_effects.append({"type": "set_session_model", "model_id": prev_model or ""})

    elif row.action == "update_model_routing":
        from app.ai.llm.model_registry import get_llm_registry, save_llm_registry

        scope_ws_id = None if (is_owner and before.get("registry_scope") == "global") else ws.id
        if before.get("registry_scope") == "global" and not is_owner:
            raise HTTPException(403, "仅管理员可撤销全局模型路由变更。")
        reg = await get_llm_registry(workspace_id=scope_ws_id, session=session)
        reg["default_model_id"] = before.get("default_model_id")
        reg["fast_model_id"] = before.get("fast_model_id")
        await save_llm_registry(reg, workspace_id=scope_ws_id, session=session)

    elif row.action == "update_project_profile":
        pid = int(before.get("project_id") or 0)
        proj = await session.scalar(select(Project).where(Project.id == pid, Project.workspace_id == ws.id))
        if proj is None:
            raise HTTPException(404, "目标项目不存在，无法撤销。")
        meta = dict(proj.meta or {})
        meta["profile"] = dict(before.get("profile") or {})
        proj.meta = meta

    elif row.action == "bind_session_project":
        if row.session_id:
            srow = await session.get(StudySession, row.session_id)
            if srow is not None and srow.workspace_id == ws.id:
                srow.context = {**(srow.context or {}), "project_id": before.get("project_id")}

    elif row.action == "update_benchmark_profile":
        ws.target_role = before.get("target_role") or ws.target_role
        ws.target_level = before.get("target_level") or ws.target_level
        if "industry_key" in before and hasattr(ws, "industry_key"):
            ws.industry_key = before["industry_key"]
        if "onboarding" in before:
            ws.preferences = {**(ws.preferences or {}), "onboarding": before["onboarding"]}

    elif row.action == "update_benchmark_targets":
        prev_skills = before.get("skills") or []
        by_key = {str(s.get("key") or "").lower(): s for s in prev_skills if isinstance(s, dict)}
        rows = (
            await session.scalars(select(WorkspaceSkill).where(WorkspaceSkill.workspace_id == ws.id))
        ).all()
        for sk in rows:
            prev = by_key.get(sk.key.lower())
            if prev:
                sk.weight_pct = int(prev.get("weight_pct", sk.weight_pct))
                sk.target_level = float(prev.get("target_level", sk.target_level))
                sk.description = prev.get("focus_notes") or None

    elif row.action == "update_question_meta":
        code = str(before.get("short_code") or "")
        qrow = await session.scalar(
            select(Question).where(Question.short_code == code, Question.workspace_id == ws.id)
        )
        if qrow is None:
            raise HTTPException(404, "目标题目不存在，无法撤销。")
        if "title" in before:
            qrow.title = before["title"]
        if "topic" in before:
            qrow.topic = before["topic"]
        if "difficulty" in before:
            qrow.difficulty = before["difficulty"]
        if "tags" in before:
            qrow.tags = before["tags"]

    elif row.action == "rename_workspace":
        ws.name = str(before.get("name") or ws.name)
        client_effects.append({"type": "refresh_session"})

    elif row.action == "update_account_profile":
        if row.actor_account_id:
            acct = await session.get(AuthAccount, row.actor_account_id)
            if acct is not None:
                acct.display_name = str(before.get("display_name") or acct.display_name)
                u = await session.get(User, acct.user_id)
                if u is not None:
                    u.display_name = acct.display_name
                    if "email" in before:
                        u.email = before["email"]
        client_effects.append({"type": "refresh_session"})

    elif row.action == "set_appearance":
        if before.get("theme"):
            client_effects.append({"type": "set_theme", "value": before["theme"]})
        if before.get("locale"):
            client_effects.append({"type": "set_locale", "value": before["locale"]})
        if before.get("tactile_sound") is not None:
            client_effects.append({"type": "set_tactile_sound", "enabled": bool(before["tactile_sound"])})

    else:
        raise HTTPException(409, f"暂不支持撤销操作类型：{row.action}")

    row.undone_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    return {
        "ok": True,
        "already_undone": False,
        "audit": serialize_audit(row),
        "client_effects": client_effects,
    }
