"""Feedback submission NL tool (`submit_user_feedback`) wired into the RSI user-feedback flywheel."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.config_control import (
    record_config_audit,
    submit_curation_feedback_domain,
    submit_message_feedback_domain,
    submit_product_feedback_domain,
)
from app.domains.study.agent_tools.config_tools.helpers import build_status_card
from app.models import EvalFeedbackSnapshot, Workspace
from app.ai.telemetry.diagnostics import redact_sensitive_text


class SubmitUserFeedbackArgs(StrictToolArgs):
    kind: Literal["product", "message_rating", "defect_snapshot", "curation"] = Field(
        default="product",
        description="Feedback channel: product (feature/bug suggestion into RSI inbox) | message_rating (up/down on assistant reply) | defect_snapshot (capture UX/AI defect) | curation (dismiss/salvage curated question).",
    )
    message: str = Field(default="", max_length=2000, description="User feedback text, bug description, or feature suggestion.")
    rating: Literal["up", "down"] | None = Field(default=None, description="Required when kind='message_rating'.")
    reason_tag: str | None = Field(default=None, max_length=48, description="Optional reason tag (e.g. inaccurate, off_topic, too_slow, bad_format, context_lost, ux_friction, clear_explanation).")
    message_id: int | None = Field(default=None, gt=0, description="Optional target assistant message ID for message_rating.")
    trace_id: int | None = Field(default=None, gt=0, description="Required curation trace ID when kind='curation'.")
    curation_action: Literal["dismiss", "salvage"] | None = Field(default=None, description="Required when kind='curation'.")


async def _exec_submit_user_feedback(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: SubmitUserFeedbackArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    try:
        if args.kind == "product":
            res = await submit_product_feedback_domain(
                session,
                ws,
                message=args.message,
                session_id=ctx.session_id,
                reason_tag=args.reason_tag,
            )
            await record_config_audit(
                session,
                workspace_id=ws.id,
                session_id=ctx.session_id,
                message_id=ctx.message_id,
                actor_account_id=ctx.account_id,
                domain="feedback",
                action="submit_product_feedback",
                risk_tier="T1",
                target_ref=str(res.get("snapshot_id") or ""),
                summary=f"提交产品反馈进入 RSI 飞轮收件箱（#{res.get('snapshot_id')}）",
                undo_supported=False,
            )
            return {
                **res,
                "_ui_config_card": build_status_card(
                    domain="feedback",
                    title="已收到你的产品反馈",
                    summary="反馈已脱敏归档至 InterviewBuddy RSI 改进飞轮收件箱。",
                    items=[
                        {"label": "反馈编号", "value": f"#{res.get('snapshot_id') or res.get('submission_id', '')[:8]}"},
                        {"label": "投递通道", "value": "邮件 + RSI 收件箱" if res.get("delivery") == "mail" else "RSI 反馈收件箱"},
                        {"label": "摘要", "value": args.message[:140]},
                    ],
                ),
            }

        if args.kind == "message_rating":
            if not args.rating or not ctx.session_id:
                return {"ok": False, "status": "error", "error_code": "missing_rating_or_session"}
            res = await submit_message_feedback_domain(
                session,
                ws,
                session_id=ctx.session_id,
                rating=args.rating,
                message_id=args.message_id,
                reason_tag=args.reason_tag,
                note=args.message or None,
            )
            return {
                **res,
                "_ui_config_card": build_status_card(
                    domain="feedback",
                    title="已记录回答评价",
                    summary=f"已对消息 #{res['message_id']} 记录 {'点赞' if args.rating == 'up' else '点踩'} 并同步至评测池。",
                    items=[
                        {"label": "评价", "value": "赞 (up)" if args.rating == "up" else "踩 (down)"},
                        {"label": "标签", "value": str(res.get("reason_tag") or "无")},
                    ],
                ),
            }

        if args.kind == "curation":
            if not args.trace_id or not args.curation_action:
                return {"ok": False, "status": "error", "error_code": "missing_curation_args"}
            res = await submit_curation_feedback_domain(
                session,
                ws,
                trace_id=args.trace_id,
                action=args.curation_action,
                reason=args.message or None,
            )
            return {
                **res,
                "_ui_config_card": build_status_card(
                    domain="feedback",
                    title="已更新面经策展反馈",
                    summary=f"策展记录 #{args.trace_id} 已标记为 {args.curation_action}。",
                    items=[{"label": "动作", "value": args.curation_action}],
                ),
            }

        # defect_snapshot
        clean = redact_sensitive_text((args.message or "").strip(), max_bytes=2000).strip()
        if not clean:
            return {"ok": False, "status": "error", "error_code": "empty_feedback"}
        snap = EvalFeedbackSnapshot(
            workspace_id=ws.id,
            is_eval=bool(getattr(ws, "is_eval", False)),
            source_kind="global_feedback",
            session_id=ctx.session_id,
            message_id=args.message_id,
            route=f"/chat/{ctx.session_id}" if ctx.session_id else "/chat",
            viewport="chat_nl",
            reason_tag=(args.reason_tag[:48] if args.reason_tag else "ux_friction"),
            note=clean[:2000],
            context_summary={"via": "nl_chat_defect_snapshot", "session_id": ctx.session_id},
            status="NEW",
        )
        session.add(snap)
        await session.flush()
        return {
            "ok": True,
            "snapshot_id": snap.id,
            "_ui_config_card": build_status_card(
                domain="feedback",
                title="已登记体验缺陷快照",
                summary=f"已关联当前会话上下文并写入缺陷池（#{snap.id}）。",
                items=[{"label": "缺陷快照", "value": f"#{snap.id}"}, {"label": "说明", "value": clean[:140]}],
            ),
        }
    except ValueError as exc:
        return {"ok": False, "status": "error", "error_code": "feedback_error", "message": str(exc)}


SUBMIT_USER_FEEDBACK_TOOL_SPEC = AgentToolSpec(
    name="submit_user_feedback",
    description=(
        "Submit product feedback / bug reports / feature suggestions directly into InterviewBuddy's RSI user-feedback flywheel, "
        "rate a chat reply (up/down), capture a defect snapshot, or send curation RL feedback (dismiss/salvage)."
    ),
    args_model=SubmitUserFeedbackArgs,
    side_effect_level="AUTONOMOUS_MEMORY_WRITE",
    handler=_exec_submit_user_feedback,
)
