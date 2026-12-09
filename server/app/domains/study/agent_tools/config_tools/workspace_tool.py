"""Workspace, Account profile, Client-side UI preferences & Category-C security gate NL tool."""
from __future__ import annotations

import re
import secrets
from datetime import datetime
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.domains.config_control import record_config_audit
from app.domains.study.agent_tools.config_tools.helpers import (
    build_audit_receipt_card,
    build_diff_row,
    persist_config_proposal,
)
from app.models import ToolInvocation, Workspace
from app.models.auth import AuthAccount
from app.models.workspace import User

_GUARDED_LINKS: dict[str, dict[str, str]] = {
    "password": {
        "title": "修改登录密码（安全门禁）",
        "summary": "修改密码涉及旧密码校验与一次性恢复码生成，为防提示词注入或误触，须在账号安全页显式操作。",
        "link_to": "/settings?tab=account",
        "link_label": "前往账号安全页",
    },
    "delete_workspace": {
        "title": "永久删除整个工作区（高危门禁）",
        "summary": "删除工作区将级联清除该空间全部项目、题库与评测记录，必须在设置页手工输入工作区 slug 确认。",
        "link_to": "/settings?tab=account",
        "link_label": "前往工作区管理",
    },
    "developer_tokens": {
        "title": "签发 / 吊销 Developer Token（Owner 门禁）",
        "summary": "开发者令牌明文仅在签发瞬间展示一次，请前往诊断与令牌页由管理员显式操作。",
        "link_to": "/settings?tab=diagnostics",
        "link_label": "前往开发者令牌管理",
    },
    "ops_telemetry": {
        "title": "Owner 评测与 RSI 控制台（运维门禁）",
        "summary": "评测实验、RSI 策略发布与诊断导出请在 Owner 专属运维台操作。",
        "link_to": "/dev/telemetry",
        "link_label": "打开 Dev Telemetry 控制台",
    },
}


class ConfigureWorkspaceAndPrefsArgs(StrictToolArgs):
    action: Literal[
        "set_appearance",
        "update_account_profile",
        "switch_workspace",
        "propose_create_workspace",
        "propose_rename_workspace",
        "open_guarded_setting",
    ] = Field(description="Workspace, account profile, UI appearance, or guarded Category-C setting action.")
    theme: Literal["light", "dark", "system"] | None = Field(default=None)
    locale: Literal["zh-CN", "en"] | None = Field(default=None)
    tactile_sound: bool | None = Field(default=None)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=200)
    workspace_name: str | None = Field(default=None, min_length=1, max_length=120)
    workspace_slug: str | None = Field(default=None, max_length=64)
    target_role: str | None = Field(default=None, max_length=160)
    target_level: str | None = Field(default=None, max_length=32)
    guarded_topic: Literal["password", "delete_workspace", "developer_tokens", "ops_telemetry"] | None = Field(default=None)


async def _exec_configure_workspace_and_prefs(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: ConfigureWorkspaceAndPrefsArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    act = args.action
    if act == "open_guarded_setting":
        topic = args.guarded_topic or "password"
        info = _GUARDED_LINKS.get(topic, _GUARDED_LINKS["password"])
        return {
            "ok": True,
            "status": "guarded",
            "topic": topic,
            "guidance": "Explain why this high-risk/security/ops action is guarded and direct the user to click the link button on the card.",
            "_ui_config_card": {"kind": "guarded_link", "topic": topic, **info},
        }

    if act == "set_appearance":
        effects: list[dict[str, Any]] = []
        details: list[dict[str, str]] = []
        after: dict[str, Any] = {}
        before_guess: dict[str, Any] = {}
        if args.theme is not None:
            effects.append({"type": "set_theme", "value": args.theme})
            details.append({"label": "外观主题", "value": args.theme})
            after["theme"] = args.theme
            before_guess["theme"] = "system"
        if args.locale is not None:
            effects.append({"type": "set_locale", "value": args.locale})
            details.append({"label": "界面语言", "value": args.locale})
            after["locale"] = args.locale
            before_guess["locale"] = "zh-CN" if args.locale == "en" else "en"
        if args.tactile_sound is not None:
            effects.append({"type": "set_tactile_sound", "enabled": args.tactile_sound})
            details.append({"label": "触感音效", "value": "开启" if args.tactile_sound else "关闭"})
            after["tactile_sound"] = args.tactile_sound
            before_guess["tactile_sound"] = not args.tactile_sound
        if not effects:
            return {"ok": False, "status": "error", "error_code": "no_appearance_params"}
        audit = await record_config_audit(
            session,
            workspace_id=ws.id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            actor_account_id=ctx.account_id,
            domain="workspace",
            action="set_appearance",
            risk_tier="T1",
            summary="调整客户端偏好：" + "、".join(f"{d['label']}={d['value']}" for d in details),
            before=before_guess,
            after=after,
            undo_supported=True,
        )
        return {
            "ok": True,
            "status": "applied",
            "audit_id": audit.id,
            "_ui_config_card": build_audit_receipt_card(
                audit_id=audit.id,
                domain="workspace",
                title="已应用界面与交互偏好",
                summary="、".join(f"{d['label']}：{d['value']}" for d in details),
                details=details,
            ),
            "_client_effects": effects,
        }

    if act == "update_account_profile":
        if args.display_name is None and args.email is None:
            return {"ok": False, "status": "error", "error_code": "no_account_fields"}
        acct = await session.get(AuthAccount, ctx.account_id) if ctx.account_id else None
        user_row = await session.get(User, acct.user_id) if acct else None
        if acct is None and user_row is None:
            return {"ok": False, "status": "error", "error_code": "account_session_required", "message": "仅账号登录会话可修改展示昵称与邮箱。"}
        before = {
            "display_name": acct.display_name if acct else (user_row.display_name if user_row else ""),
            "email": user_row.email if user_row else None,
        }
        if args.display_name is not None:
            if acct is not None:
                acct.display_name = args.display_name.strip()[:120]
            if user_row is not None:
                user_row.display_name = args.display_name.strip()[:120]
        if args.email is not None and user_row is not None:
            user_row.email = args.email.strip()[:200] or None
        after = {
            "display_name": acct.display_name if acct else (user_row.display_name if user_row else ""),
            "email": user_row.email if user_row else None,
        }
        audit = await record_config_audit(
            session,
            workspace_id=ws.id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            actor_account_id=ctx.account_id,
            domain="workspace",
            action="update_account_profile",
            risk_tier="T1",
            summary=f"更新账号资料：{after['display_name']}",
            before=before,
            after=after,
            undo_supported=True,
        )
        return {
            "ok": True,
            "status": "applied",
            "account": after,
            "audit_id": audit.id,
            "_ui_config_card": build_audit_receipt_card(
                audit_id=audit.id,
                domain="workspace",
                title="已更新个人展示资料",
                summary=f"昵称：{after['display_name']}" + (f" · 邮箱：{after['email']}" if after.get("email") else ""),
            ),
            "_client_effects": [{"type": "refresh_session"}, {"type": "refresh_context"}],
        }

    if act == "switch_workspace":
        target_key = (args.workspace_slug or args.workspace_name or "").strip().lower()
        if not target_key:
            return {"ok": False, "status": "error", "error_code": "missing_workspace_target"}
        stmt = select(Workspace).where(Workspace.is_demo.is_(False))
        if not ctx.is_owner and ctx.account_id is not None:
            stmt = stmt.where(Workspace.owner_account_id == ctx.account_id)
        rows = (await session.scalars(stmt.order_by(Workspace.id.asc()))).all()
        match = next(
            (w for w in rows if w.slug.lower() == target_key or w.name.strip().lower() == target_key or target_key in w.name.strip().lower()),
            None,
        )
        if match is None:
            return {"ok": False, "status": "error", "error_code": "workspace_not_found", "available": [{"slug": w.slug, "name": w.name} for w in rows[:10]]}
        return {
            "ok": True,
            "status": "applied",
            "workspace": {"id": match.id, "slug": match.slug, "name": match.name},
            "_client_effects": [{"type": "switch_workspace", "slug": match.slug}],
        }

    if act == "propose_rename_workspace":
        if not args.workspace_name:
            return {"ok": False, "status": "error", "error_code": "missing_workspace_name"}
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_rename_workspace",
            title=f"重命名工作区：{args.workspace_name}",
            summary="将修改当前工作区显示名称（不影响 slug 或数据）。",
            arguments={"name": args.workspace_name},
            diff_fields=[build_diff_row("工作区名称", ws.name, args.workspace_name)],
            risk_tier="T2",
        )

    # propose_create_workspace
    if not args.workspace_name:
        return {"ok": False, "status": "error", "error_code": "missing_workspace_name"}
    if not ctx.is_owner and ctx.account_id is not None:
        owned_cnt = int(
            await session.scalar(select(func.count(Workspace.id)).where(Workspace.owner_account_id == ctx.account_id)) or 0
        )
        if owned_cnt >= 3:
            return {"ok": False, "status": "error", "error_code": "workspace_quota_exceeded", "message": "每个普通账号最多创建 3 个工作区。"}
    return await persist_config_proposal(
        session,
        ctx=ctx,
        committer_name="propose_create_workspace",
        title=f"新建工作区：{args.workspace_name}",
        summary="将创建一个隔离的新工作区用于不同岗位或方向的备考。",
        arguments={
            "name": args.workspace_name,
            "target_role": args.target_role or ws.target_role,
            "target_level": args.target_level or ws.target_level,
            "owner_account_id": ctx.account_id,
        },
        diff_fields=[
            build_diff_row("工作区名称", "新建", args.workspace_name),
            build_diff_row("目标岗位", ws.target_role, args.target_role or ws.target_role),
        ],
        risk_tier="T2",
    )


async def commit_rename_workspace(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    ws = await session.get(Workspace, inv.workspace_id)
    if ws is None:
        raise HTTPException(404, "Workspace not found")
    new_name = str((inv.arguments_json or {}).get("name") or "").strip()[:120]
    if not new_name:
        raise HTTPException(422, "工作区名称不能为空。")
    old_name = ws.name
    ws.name = new_name
    audit = await record_config_audit(
        session,
        workspace_id=ws.id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="workspace",
        action="rename_workspace",
        risk_tier="T2",
        summary=f"重命名工作区：{old_name} → {new_name}",
        before={"name": old_name},
        after={"name": new_name},
        undo_supported=True,
    )
    return {
        "entity": "workspace_renamed",
        "name": new_name,
        "audit_id": audit.id,
        "client_effects": [{"type": "refresh_session"}, {"type": "refresh_context"}],
    }


async def commit_create_workspace(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    name = str(args.get("name") or "").strip()[:120]
    if not name:
        raise HTTPException(422, "工作区名称不能为空。")
    owner_acct = args.get("owner_account_id")
    if owner_acct is not None:
        owned_cnt = int(
            await session.scalar(select(func.count(Workspace.id)).where(Workspace.owner_account_id == owner_acct)) or 0
        )
        if owned_cnt >= 3:
            raise HTTPException(409, "已达 3 个工作区配额上限。")
    slug_base = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:28] or "ws"
    slug = f"ws-{slug_base}-{secrets.token_hex(3)}"
    new_ws = Workspace(
        slug=slug,
        name=name,
        target_role=str(args.get("target_role") or "AI Agent 应用开发工程师")[:160],
        target_level=str(args.get("target_level") or "P7")[:32],
        owner_account_id=owner_acct if isinstance(owner_acct, int) else None,
        is_demo=False,
    )
    session.add(new_ws)
    await session.flush()
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="workspace",
        action="create_workspace",
        risk_tier="T2",
        target_ref=slug,
        summary=f"新建工作区「{name}」({slug})",
        undo_supported=False,
    )
    return {
        "entity": "workspace_created",
        "workspace_id": new_ws.id,
        "slug": slug,
        "name": name,
        "audit_id": audit.id,
        "client_effects": [{"type": "refresh_session"}, {"type": "refresh_context"}],
    }


CONFIGURE_WORKSPACE_TOOL_SPEC = AgentToolSpec(
    name="configure_workspace_and_preferences",
    description=(
        "Configure InterviewBuddy appearance (theme light/dark/system, locale zh-CN/en, tactile sound), "
        "update account display name/email, switch/create/rename workspaces, or show guarded security/ops links "
        "for high-risk settings (password change, workspace deletion, developer tokens, ops telemetry)."
    ),
    args_model=ConfigureWorkspaceAndPrefsArgs,
    side_effect_level="AUTONOMOUS_MEMORY_WRITE",
    handler=_exec_configure_workspace_and_prefs,
)
