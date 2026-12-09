"""Shared helpers for NL configuration tools (idempotent HITL T2/T3 proposals, diffs & T1 audit receipts)."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.hitl import _persist_proposal_idempotent
from app.ai.harness.tools.registry import AgentToolContext


def compute_config_idem_key(ctx: AgentToolContext, tool_name: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {
            "ws": ctx.workspace_id,
            "session": ctx.session_id,
            "message": ctx.message_id,
            "tool": tool_name,
            "payload": payload,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def persist_config_proposal(
    session: AsyncSession,
    *,
    ctx: AgentToolContext,
    committer_name: str,
    title: str,
    summary: str,
    arguments: dict[str, Any],
    preview_fields: list[dict[str, str]] | None = None,
    diff_fields: list[dict[str, str]] | None = None,
    risk_tier: str = "T2",
    required_role: str | None = None,
    confirm_phrase: str | None = None,
) -> dict[str, Any]:
    idem_key = compute_config_idem_key(ctx, committer_name, arguments)
    summary_meta: dict[str, Any] = {
        "title": title,
        "summary": summary,
        "preview_fields": preview_fields or [],
        "risk_tier": risk_tier,
    }
    if diff_fields:
        summary_meta["diff_fields"] = diff_fields
    if required_role:
        summary_meta["required_role"] = required_role
    if confirm_phrase:
        summary_meta["confirm_phrase"] = confirm_phrase
    return await _persist_proposal_idempotent(
        session,
        ctx=ctx,
        tool_name=committer_name,
        idem_key=idem_key,
        args_dict=arguments,
        summary_meta=summary_meta,
    )


def build_audit_receipt_card(
    *,
    audit_id: int | None,
    domain: str,
    title: str,
    summary: str,
    details: list[dict[str, str]] | None = None,
    undo_supported: bool = True,
) -> dict[str, Any]:
    return {
        "kind": "audit_receipt",
        "domain": domain,
        "audit_id": audit_id,
        "title": title,
        "summary": summary,
        "details": details or [],
        "undo_supported": bool(undo_supported and audit_id is not None),
    }


def build_status_card(
    *,
    domain: str,
    title: str,
    summary: str,
    items: list[dict[str, str]],
    link_to: str | None = None,
    link_label: str | None = None,
) -> dict[str, Any]:
    card: dict[str, Any] = {
        "kind": "status_card",
        "domain": domain,
        "title": title,
        "summary": summary,
        "items": items[:12],
    }
    if link_to:
        card["link_to"] = link_to
        card["link_label"] = link_label or "打开详情页"
    return card


def build_diff_row(label: str, before: Any, after: Any) -> dict[str, str]:
    b = "未设置" if before in (None, "", []) else str(before)
    a = "未设置" if after in (None, "", []) else str(after)
    return {"label": label, "before": b[:200], "after": a[:200]}
