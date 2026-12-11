"""MCP T2 Elicitation, T3 non-web approval boundary, and progress notification helpers."""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
import logging
from typing import TYPE_CHECKING, Any

import mcp.types as mcp_types
from mcp.server.lowlevel import Server
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.telemetry.diagnostics import redact_sensitive_payload

if TYPE_CHECKING:
    from app.ai.harness.tools.registry import AgentToolContext

_log = logging.getLogger("interviewbuddy.mcp.elicitation")

ProgressCallback = Callable[[float, float | None, str | None], Awaitable[None]]


def build_ui_approval_url(invocation_id: int | str, ui_navigate: str | None = None) -> str:
    """Return canonical Web UI path where the human must approve T2/T3 proposals."""
    base = str(ui_navigate or "/settings").strip() or "/settings"
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}approval_id={invocation_id}"


def make_progress_callback(server: Server) -> ProgressCallback | None:
    """Return async progress callback when current MCP request supplied `_meta.progressToken`."""
    try:
        req_ctx = server.request_context
    except LookupError:
        return None
    meta = getattr(req_ctx, "meta", None)
    token = getattr(meta, "progressToken", None) if meta is not None else None
    mcp_sess = getattr(req_ctx, "session", None)
    req_id = getattr(req_ctx, "request_id", None)
    if token is None or mcp_sess is None:
        return None

    async def _notify(progress: float, total: float | None = None, message: str | None = None) -> None:
        try:
            await mcp_sess.send_progress_notification(
                progress_token=token,
                progress=float(progress),
                total=float(total) if total is not None else None,
                message=message,
                related_request_id=req_id,
            )
        except Exception as exc:  # pragma: no cover - transport notification best-effort
            _log.debug("MCP progress notification skipped: %s", exc)

    return _notify


def _format_diff_summary(diff_fields: list[Any]) -> str:
    if not diff_fields:
        return "No detailed field diff provided."
    lines: list[str] = []
    for item in diff_fields[:6]:
        if isinstance(item, Mapping):
            label = str(item.get("label") or item.get("field") or "field")
            before = str(item.get("before", "—"))
            after = str(item.get("after", "—"))
            lines.append(f"- {label}: {before} -> {after}")
    return "\n".join(lines) if lines else "No detailed field diff provided."


def _supports_elicitation(mcp_sess: Any) -> bool:
    check = getattr(mcp_sess, "check_client_capability", None)
    if not callable(check):
        return False
    try:
        return bool(
            check(mcp_types.ClientCapabilities(elicitation=mcp_types.ElicitationCapability()))
        )
    except Exception:
        return False


def _enforce_non_web_boundary(result: dict[str, Any]) -> dict[str, Any]:
    """Attach mandatory Web-only approval fields & extract diff/confirm metadata cleanly."""
    out = dict(result)
    block = out.get("_ui_proposal_block") if isinstance(out.get("_ui_proposal_block"), Mapping) else {}
    inv_id = out.get("invocation_id") or block.get("invocation_id")
    risk_tier = str(out.get("risk_tier") or block.get("risk_tier") or "T2")
    confirm_phrase = out.get("confirm_phrase") or block.get("confirm_phrase")
    diff_fields = out.get("diff_fields") or block.get("diff_fields") or []
    ui_navigate = out.get("ui_navigate") or block.get("ui_navigate")

    out["approval_channel"] = "web"
    out["can_approve"] = False
    out["risk_tier"] = risk_tier
    if diff_fields:
        out["diff_fields"] = list(diff_fields)
    if confirm_phrase:
        out["confirm_phrase"] = str(confirm_phrase)
    if inv_id is not None:
        out["invocation_id"] = inv_id
        out["ui_approval_url"] = build_ui_approval_url(inv_id, ui_navigate=ui_navigate)
    elif ui_navigate:
        out["ui_approval_url"] = str(ui_navigate)
    return out


async def maybe_present_mcp_elicitation(
    server: Server,
    session: AsyncSession,
    ctx: AgentToolContext,
    *,
    tool_name: str,
    result: dict[str, Any],
) -> dict[str, Any]:
    """Present T2 before/after diff + Web approval URL via MCP elicitation without ever approving."""
    if not isinstance(result, dict):
        return result
    if result.get("status") != "pending_approval":
        if "can_approve" in result or "approval_channel" in result:
            safe = dict(result)
            safe["can_approve"] = False
            safe["approval_channel"] = "web"
            return safe
        return result

    out = _enforce_non_web_boundary(result)
    risk_tier = str(out.get("risk_tier") or "T2")
    confirm_phrase = out.get("confirm_phrase")
    inv_id = out.get("invocation_id")
    ui_approval_url = str(out.get("ui_approval_url") or "/settings")

    # T3 confirmations NEVER elicit via MCP; confirmation phrase + Web URL only.
    if risk_tier == "T3" or confirm_phrase:
        out["elicitation_presented"] = False
        return out

    try:
        req_ctx = server.request_context
    except LookupError:
        out["elicitation_presented"] = False
        return out

    mcp_sess = getattr(req_ctx, "session", None)
    if mcp_sess is None or not _supports_elicitation(mcp_sess):
        out["elicitation_presented"] = False
        return out

    diff_summary = _format_diff_summary(list(out.get("diff_fields") or []))
    safe_summary = str(redact_sensitive_payload({"summary": out.get("summary") or ""}).get("summary") or "")
    prompt_msg = (
        f"Pending T2 approval for `{tool_name}` (Web UI required — MCP cannot approve writes).\n"
        f"{safe_summary}\n"
        f"Diff preview:\n{diff_summary}\n"
        f"Open Web UI to approve: {ui_approval_url}"
    ).strip()

    requested_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "acknowledged": {
                "type": "boolean",
                "title": "Acknowledge proposal & review in Web UI",
                "default": True,
            }
        },
        "required": ["acknowledged"],
    }

    try:
        elicit_res = await mcp_sess.elicit_form(
            message=prompt_msg,
            requestedSchema=requested_schema,
            related_request_id=getattr(req_ctx, "request_id", None),
        )
    except Exception as exc:  # pragma: no cover - transport fallback
        _log.debug("MCP elicit_form failed safely: %s", exc)
        out["elicitation_presented"] = False
        return out

    action = str(getattr(elicit_res, "action", "cancel") or "cancel").lower()
    out["elicitation_presented"] = True
    out["elicitation_action"] = action

    # User may reject/cancel a pending proposal via MCP, NEVER approve it.
    if action in ("decline", "cancel") and inv_id is not None:
        from app.ai.harness.tools.hitl import reject_tool_invocation

        await reject_tool_invocation(
            session,
            ctx.workspace_id,
            int(inv_id),
            reason=f"Rejected via MCP elicitation ({action})",
        )
        out["ok"] = False
        out["status"] = "rejected"
        out["can_approve"] = False
        out["approval_channel"] = "web"
        out["ui_approval_url"] = ui_approval_url
        return out

    out["ok"] = True
    out["status"] = "pending_approval"
    out["can_approve"] = False
    out["approval_channel"] = "web"
    return out
