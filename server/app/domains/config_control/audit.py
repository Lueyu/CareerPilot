"""Unified ConfigAuditLog recording & registry-driven atomic Undo."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.registry import ensure_plugins_bootstrapped, get_harness_registry
from app.ai.telemetry.diagnostics import redact_sensitive_payload
from app.models import ConfigAuditLog, StudySession, Workspace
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


async def _restore_workspace_skill_targets(
    session: AsyncSession,
    workspace_id: int,
    prev_skills: list[Any],
) -> None:
    by_key = {str(s.get("key") or "").lower(): s for s in prev_skills if isinstance(s, dict)}
    if not by_key:
        return
    rows = (
        await session.scalars(select(WorkspaceSkill).where(WorkspaceSkill.workspace_id == workspace_id))
    ).all()
    for sk in rows:
        prev = by_key.get(sk.key.lower())
        if prev:
            sk.weight_pct = int(prev.get("weight_pct", sk.weight_pct))
            sk.target_level = float(prev.get("target_level", sk.target_level))
            sk.description = prev.get("focus_notes") or None


async def _undo_legacy_llm_runtime(
    session: AsyncSession, ws: Workspace, row: ConfigAuditLog, before: dict[str, Any]
) -> None:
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


async def _undo_legacy_benchmark_profile(
    session: AsyncSession, ws: Workspace, _row: ConfigAuditLog, before: dict[str, Any]
) -> None:
    ws.target_role = before.get("target_role") or ws.target_role
    ws.target_level = before.get("target_level") or ws.target_level
    if "industry_key" in before and hasattr(ws, "industry_key"):
        ws.industry_key = before["industry_key"]
    if "onboarding" in before:
        ws.preferences = {**(ws.preferences or {}), "onboarding": before["onboarding"]}
    prev_skills = before.get("skills")
    if isinstance(prev_skills, list) and prev_skills:
        await _restore_workspace_skill_targets(session, ws.id, prev_skills)


async def _undo_legacy_benchmark_targets(
    session: AsyncSession, ws: Workspace, _row: ConfigAuditLog, before: dict[str, Any]
) -> None:
    await _restore_workspace_skill_targets(session, ws.id, list(before.get("skills") or []))


LegacyUndoHandler = Callable[[AsyncSession, Workspace, ConfigAuditLog, dict[str, Any]], Awaitable[None]]

_LEGACY_UNDO_HANDLERS: dict[str, LegacyUndoHandler] = {
    "set_llm_runtime": _undo_legacy_llm_runtime,
    "update_learning_direction": _undo_legacy_benchmark_profile,
    "update_benchmark_profile": _undo_legacy_benchmark_profile,
    "update_benchmark_targets": _undo_legacy_benchmark_targets,
}


def _merge_client_effects(base: list[dict[str, Any]], extra: Any, fallback_effect: str | None = None) -> None:
    raw_effects = extra.get("client_effects") if isinstance(extra, dict) else (extra if isinstance(extra, list) else None)
    if isinstance(raw_effects, list):
        for eff in raw_effects:
            if isinstance(eff, dict) and eff not in base:
                base.append(eff)
        return
    if fallback_effect:
        eff = {"type": fallback_effect}
        if eff not in base:
            base.append(eff)


def _extract_setting_restore_value(before: dict[str, Any]) -> Any:
    if "value" in before:
        return before["value"]
    if "before" in before:
        return before["before"]
    return {k: v for k, v in before.items() if not k.startswith("_") and k != "path"}


def _extract_resource_before_payload(before: dict[str, Any]) -> dict[str, Any]:
    nested = before.get("before")
    base = {k: v for k, v in before.items() if not k.startswith("_") and k != "before"}
    if isinstance(nested, dict):
        return {**base, **nested}
    return base


def _build_undo_context(ws: Workspace, row: ConfigAuditLog, *, is_owner: bool) -> Any:
    from app.ai.harness.tools.registry import AgentToolContext

    return AgentToolContext(
        workspace_id=ws.id,
        session_id=row.session_id,
        message_id=row.message_id,
        is_owner=is_owner,
        account_id=row.actor_account_id,
    )


async def _dispatch_setting_undo(
    session: AsyncSession,
    ws: Workspace,
    row: ConfigAuditLog,
    before: dict[str, Any],
    *,
    is_owner: bool,
    client_effects: list[dict[str, Any]],
) -> None:
    setting_path = str(before.get("path") or before.get("_setting_path") or row.target_ref or "").strip()
    reg = get_harness_registry()
    spec = reg.settings.get(setting_path)
    if spec is None:
        ensure_plugins_bootstrapped()
        spec = reg.settings.get(setting_path)
    if spec is None or spec.readonly or spec.secret or spec.setter is None:
        raise HTTPException(409, f"暂不支持撤销设置项：{setting_path or row.action}")
    if spec.required_role == "owner" and not is_owner:
        raise HTTPException(403, "该设置变更仅限系统管理员（Owner）撤销。")

    ctx = _build_undo_context(ws, row, is_owner=is_owner)
    restore_val = _extract_setting_restore_value(before)
    res = await spec.setter(session, ctx, restore_val)
    _merge_client_effects(client_effects, res, fallback_effect=spec.client_effect)


async def _dispatch_resource_op_undo(
    session: AsyncSession,
    ws: Workspace,
    row: ConfigAuditLog,
    before: dict[str, Any],
    *,
    is_owner: bool,
    client_effects: list[dict[str, Any]],
) -> None:
    kind = str(before.get("_resource_kind") or before.get("kind") or "").strip()
    op_name = str(before.get("_undo_op") or before.get("op") or "").strip()
    if (not kind or not op_name) and "." in row.action:
        a_kind, a_op = row.action.split(".", 1)
        kind = kind or a_kind.strip()
        op_name = op_name or a_op.strip()
    if not kind and row.target_ref and ":" in row.target_ref:
        kind = row.target_ref.split(":", 1)[0].strip()
    kind = kind or row.domain.strip()
    op_name = op_name or row.action.strip()

    reg = get_harness_registry()
    op_spec = reg.resources.get_op(kind, op_name)
    if op_spec is None:
        ensure_plugins_bootstrapped()
        op_spec = reg.resources.get_op(kind, op_name)
    if op_spec is None or op_spec.undo is None:
        raise HTTPException(409, f"暂不支持撤销资源操作：{kind}.{op_name}")
    if op_spec.required_role == "owner" and not is_owner:
        raise HTTPException(403, "该资源操作仅限系统管理员（Owner）撤销。")

    ctx = _build_undo_context(ws, row, is_owner=is_owner)
    before_payload = _extract_resource_before_payload(before)
    res = await op_spec.undo(session, ctx, before_payload)
    _merge_client_effects(client_effects, res)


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
    if getattr(ws, "is_demo", False):
        raise HTTPException(403, "Demo 只读工作区不允许撤销配置。")

    before = dict(row.before_json or {})
    client_effects: list[dict[str, Any]] = [{"type": "refresh_context"}]
    undo_kind = before.get("_undo_kind")

    if undo_kind == "setting":
        await _dispatch_setting_undo(session, ws, row, before, is_owner=is_owner, client_effects=client_effects)
    elif undo_kind == "resource_op":
        await _dispatch_resource_op_undo(session, ws, row, before, is_owner=is_owner, client_effects=client_effects)
    elif undo_kind is None and row.action in _LEGACY_UNDO_HANDLERS:
        await _LEGACY_UNDO_HANDLERS[row.action](session, ws, row, before)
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
