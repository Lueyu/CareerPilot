"""Tier-1 人机协同（HITL）写提案幂等持久化与两阶段审批执行引擎（Wave 3 K2）。"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, ensure_default_tools_bootstrapped
from app.models import ToolInvocation, Workspace

HitlCommitter = Callable[[AsyncSession, ToolInvocation, datetime], Awaitable[dict[str, Any]]]
_HITL_COMMITTERS: dict[str, HitlCommitter] = {}

def register_hitl_committer(tool_name: str, committer: HitlCommitter) -> None:
    _HITL_COMMITTERS[tool_name] = committer

def serialize_invocation(row: ToolInvocation) -> dict[str, Any]:
    summary = dict(row.summary_json or {})
    result_obj = row.result_json if isinstance(row.result_json, dict) else None
    out: dict[str, Any] = {
        "invocation_id": row.id,
        "workspace_id": row.workspace_id,
        "session_id": row.session_id,
        "message_id": row.message_id,
        "tool_call_id": row.tool_call_id,
        "tool_name": row.tool_name,
        "side_effect_level": row.side_effect_level,
        "idempotency_key": row.idempotency_key,
        "status": row.status,
        "title": summary.get("title", row.tool_name),
        "summary": summary.get("summary", ""),
        "preview_fields": summary.get("preview_fields", []),
        "arguments": row.arguments_json or {},
        "result": row.result_json,
        "reject_reason": row.reject_reason,
        "revision": row.revision,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
        "executed_at": row.executed_at.isoformat() if row.executed_at else None,
        "rejected_at": row.rejected_at.isoformat() if row.rejected_at else None,
    }
    if summary.get("risk_tier"):
        out["risk_tier"] = summary["risk_tier"]
    if summary.get("required_role"):
        out["required_role"] = summary["required_role"]
    if summary.get("confirm_phrase"):
        out["confirm_phrase"] = summary["confirm_phrase"]
    if isinstance(summary.get("diff_fields"), list):
        out["diff_fields"] = summary["diff_fields"]
    if result_obj:
        if result_obj.get("audit_id") is not None:
            out["audit_id"] = result_obj["audit_id"]
        if isinstance(result_obj.get("client_effects"), list):
            out["client_effects"] = result_obj["client_effects"]
    return out


async def _persist_proposal_idempotent(
    session: AsyncSession,
    *,
    ctx: AgentToolContext,
    tool_name: str,
    idem_key: str,
    args_dict: dict[str, Any],
    summary_meta: dict[str, Any],
) -> dict[str, Any]:
    stmt = (
        pg_insert(ToolInvocation)
        .values(
            workspace_id=ctx.workspace_id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            tool_call_id=ctx.tool_call_id or "",
            tool_name=tool_name,
            side_effect_level="PROPOSAL_WRITE",
            idempotency_key=idem_key,
            status=ToolInvocation.STATUS_PENDING,
            arguments_json=args_dict,
            summary_json=summary_meta,
            revision=1,
        )
        .on_conflict_do_nothing(constraint="uq_tool_invocations_ws_idem")
    )
    await session.execute(stmt)
    await session.flush()

    inv = await session.scalar(
        select(ToolInvocation).where(
            ToolInvocation.workspace_id == ctx.workspace_id,
            ToolInvocation.idempotency_key == idem_key,
        )
    )
    assert inv is not None
    ui_card = serialize_invocation(inv)
    ui_card["type"] = "tool_proposal"
    return {
        "ok": True,
        "status": "pending_approval",
        "invocation_id": inv.id,
        "tool_name": tool_name,
        "side_effect_level": "PROPOSAL_WRITE",
        "idempotency_key": idem_key,
        "current_status": inv.status,
        "governance_notice": (
            "Proposal persisted as PENDING_APPROVAL. Do NOT state that the item has already been saved; "
            "inform the user they can review and click Approve on the confirmation card."
        ),
        "_ui_proposal_block": ui_card,
    }


async def approve_tool_invocation(
    session: AsyncSession,
    workspace_id: int,
    invocation_id: int,
    *,
    expected_revision: int | None = None,
    is_owner: bool | None = None,
    confirm_text: str | None = None,
) -> dict[str, Any]:
    """Atomically approve and execute a Tier-1/T2/T3 `ToolInvocation` with strict idempotency."""
    ensure_default_tools_bootstrapped()
    ws = await session.get(Workspace, workspace_id, with_for_update=True)
    if ws is None:
        raise HTTPException(status_code=404, detail='Workspace not found.')
    inv = await session.scalar(
        select(ToolInvocation)
        .where(ToolInvocation.id == invocation_id, ToolInvocation.workspace_id == workspace_id)
        .with_for_update()
    )
    if inv is None:
        raise HTTPException(status_code=404, detail='Tool invocation not found.')
    if inv.status == ToolInvocation.STATUS_EXECUTED:
        return {**serialize_invocation(inv), "already_executed": True}
    if inv.status == ToolInvocation.STATUS_REJECTED:
        raise HTTPException(status_code=409, detail='Proposal has already been rejected.')
    if expected_revision is not None and inv.revision != expected_revision:
        raise HTTPException(status_code=409, detail='Proposal revision conflict; refresh and retry.')
    summary = dict(inv.summary_json or {})
    if summary.get("required_role") == "owner" and is_owner is False:
        raise HTTPException(status_code=403, detail="该配置变更仅限系统管理员（Owner）批准执行。")
    confirm_phrase = str(summary.get("confirm_phrase") or "").strip()
    if confirm_phrase:
        provided = (confirm_text or "").strip()
        if provided != confirm_phrase:
            raise HTTPException(
                status_code=422,
                detail=f"高危操作需精确输入确认口令「{confirm_phrase}」后才可执行。",
            )
    committer = _HITL_COMMITTERS.get(inv.tool_name)
    if committer is None:
        raise HTTPException(status_code=400, detail=f'Unsupported proposal tool: {inv.tool_name}')
    now = datetime.now(timezone.utc)
    committed_result = await committer(session, inv, now)
    inv.status = ToolInvocation.STATUS_EXECUTED
    inv.result_json = committed_result
    inv.approved_at = now
    inv.executed_at = now
    inv.revision = (inv.revision or 1) + 1
    await session.commit()
    await session.refresh(inv)
    return {**serialize_invocation(inv), "already_executed": False}

async def reject_tool_invocation(
    session: AsyncSession,
    workspace_id: int,
    invocation_id: int,
    *,
    reason: str | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Atomically reject a pending Tier-1 `ToolInvocation`."""
    await session.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    inv = await session.scalar(
        select(ToolInvocation)
        .where(
            ToolInvocation.id == invocation_id,
            ToolInvocation.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if inv is None:
        raise HTTPException(404, "Tool invocation not found")

    if inv.status == ToolInvocation.STATUS_REJECTED:
        return {**serialize_invocation(inv), "already_rejected": True}

    if inv.status == ToolInvocation.STATUS_EXECUTED:
        raise HTTPException(409, "Executed tool proposal cannot be rejected")

    if expected_revision is not None and inv.revision != expected_revision:
        raise HTTPException(409, f"Revision conflict: expected {expected_revision}, got {inv.revision}")

    now = datetime.now(timezone.utc)
    inv.status = ToolInvocation.STATUS_REJECTED
    inv.rejected_at = now
    inv.reject_reason = (reason or "").strip()[:300] or None
    inv.revision = int(inv.revision or 1) + 1
    await session.commit()
    return {**serialize_invocation(inv), "already_rejected": False}
