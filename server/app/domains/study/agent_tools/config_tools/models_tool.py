"""Models, API Key cards, routing, runtime token budgets & ASR NL configuration tool + HITL committers."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.ai.llm.model_registry import get_llm_registry, mask_llm_registry_for_api, save_llm_registry
from app.domains.config_control import record_config_audit, update_llm_runtime_config
from app.domains.study.agent_tools.config_tools.helpers import (
    build_audit_receipt_card,
    build_diff_row,
    persist_config_proposal,
)
from app.models import AppSetting, StudySession, ToolInvocation, Workspace


class ConfigureModelsAndTokensArgs(StrictToolArgs):
    action: Literal[
        "open_provider_key_card",
        "open_asr_key_card",
        "set_session_model",
        "set_runtime_budget",
        "propose_routing_update",
        "propose_toggle_model",
        "propose_budget_update",
        "propose_delete_provider",
        "propose_reset_llm",
    ] = Field(description="Action to execute or propose for model/token/ASR configuration.")
    provider: str | None = Field(default=None, max_length=48, description="Preset/provider id (e.g. deepseek, gemini, openai, anthropic, siliconflow, openrouter, custom).")
    base_url: str | None = Field(default=None, max_length=300, description="Optional base URL hint to prefill in masked secret card.")
    model_id: str | None = Field(default=None, max_length=160, description="Target model ID (e.g. provider::model or model name).")
    default_model_id: str | None = Field(default=None, max_length=160, description="New primary default model ID for routing.")
    fast_model_id: str | None = Field(default=None, max_length=160, description="New fast background model ID for routing.")
    thinking_mode: Literal["auto", "enabled", "disabled"] | None = Field(default=None, description="Runtime thinking mode override.")
    output_budget_preset: Literal["concise", "standard", "detailed"] | None = Field(default=None, description="Output length preset: concise(2048) | standard(4096) | detailed(8192).")
    max_output_tokens: int | None = Field(default=None, ge=512, le=16000, description="Optional explicit max output tokens (bounded by server cap).")
    scope: Literal["workspace", "session"] = Field(default="workspace", description="Scope for runtime budget override.")
    enabled: bool | None = Field(default=None, description="Enable/disable target model or LLM sharing.")
    vision: bool | None = Field(default=None, description="Toggle vision capability on model.")
    native_pdf: bool | None = Field(default=None, description="Toggle native_pdf capability on model.")
    reasoning: bool | None = Field(default=None, description="Toggle reasoning capability on model.")
    daily_budget_cny: float | None = Field(default=None, ge=0.0, le=100000.0, description="Owner-only global daily LLM budget in CNY.")
    billing_mode: Literal["metered", "token_only"] | None = Field(default=None, description="Owner-only billing mode.")
    per_workspace_daily_limit_cny: float | None = Field(default=None, ge=0.0, le=10000.0, description="Owner-only shared daily limit per workspace.")


async def _exec_configure_models_and_tokens(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: ConfigureModelsAndTokensArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    act = args.action

    if act == "open_provider_key_card":
        card = {
            "kind": "secret_form",
            "secret_target": "llm_provider",
            "title": "安全配置模型 Provider & API Key",
            "summary": "密钥通过内联加密通道直写 Fernet 密钥库，绝不进入聊天记录，支持一键测通并保存。",
            "preset": (args.provider or "deepseek").strip().lower(),
            "base_url": args.base_url or "",
            "model": args.model_id or "",
            "is_owner": ctx.is_owner,
        }
        return {
            "ok": True,
            "status": "card_opened",
            "action": act,
            "guidance": "Inform the user to enter their API key directly in the masked security card below and click Test & Save. Never ask them to paste the key in chat.",
            "_ui_config_card": card,
        }

    if act == "open_asr_key_card":
        card = {
            "kind": "secret_form",
            "secret_target": "asr_provider",
            "title": "安全配置语音识别（Cloud ASR）密钥",
            "summary": "配置后支持按住说话高质量云端语音转写；密钥经 Fernet 加密存储。",
            "preset": (args.provider or "siliconflow").strip().lower(),
            "base_url": args.base_url or "",
            "model": args.model_id or "",
            "is_owner": ctx.is_owner,
        }
        return {"ok": True, "status": "card_opened", "action": act, "_ui_config_card": card}

    if act == "set_session_model":
        if not args.model_id:
            return {"ok": False, "status": "error", "error_code": "missing_model_id", "recovery_hint": "Provide model_id (call inspect_workspace_config(domain='models') first to list configured models)."}
        srow = await session.get(StudySession, ctx.session_id) if ctx.session_id else None
        prev = (srow.context or {}).get("active_model_id") if srow else None
        if srow is not None and srow.workspace_id == ws.id:
            srow.context = {**(srow.context or {}), "active_model_id": args.model_id}
        audit = await record_config_audit(
            session,
            workspace_id=ws.id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            actor_account_id=ctx.account_id,
            domain="models",
            action="set_session_model",
            risk_tier="T1",
            target_ref=args.model_id,
            summary=f"切换当前会话模型为 {args.model_id}",
            before={"model_id": prev},
            after={"model_id": args.model_id},
            undo_supported=True,
        )
        return {
            "ok": True,
            "status": "applied",
            "model_id": args.model_id,
            "audit_id": audit.id,
            "_ui_config_card": build_audit_receipt_card(
                audit_id=audit.id,
                domain="models",
                title="已切换当前会话模型",
                summary=f"{prev or '默认模型'} → {args.model_id}",
                details=[{"label": "生效范围", "value": "当前对话会话"}],
                undo_supported=True,
            ),
            "_client_effects": [
                {"type": "set_session_model", "model_id": args.model_id},
                {"type": "refresh_context"},
            ],
        }

    if act == "set_runtime_budget":
        if args.thinking_mode is None and args.output_budget_preset is None and args.max_output_tokens is None:
            return {"ok": False, "status": "error", "error_code": "missing_runtime_param", "recovery_hint": "Specify thinking_mode, output_budget_preset, or max_output_tokens."}
        srow = await session.get(StudySession, ctx.session_id) if (args.scope == "session" and ctx.session_id) else None
        try:
            before, after = await update_llm_runtime_config(
                session,
                ws,
                thinking_mode=args.thinking_mode,
                output_budget_preset=args.output_budget_preset,
                max_output_tokens=args.max_output_tokens,
                study_session=srow,
                scope=args.scope,
            )
        except ValueError as exc:
            return {"ok": False, "status": "error", "error_code": "invalid_runtime_param", "message": str(exc)}
        summary = f"思考模式={after['thinking_mode']}，输出档位={after['output_budget_preset']}（上限 {after['effective_max_output_tokens']} tokens）"
        audit = await record_config_audit(
            session,
            workspace_id=ws.id,
            session_id=ctx.session_id,
            message_id=ctx.message_id,
            actor_account_id=ctx.account_id,
            domain="models",
            action="set_llm_runtime",
            risk_tier="T1",
            target_ref=after["scope"],
            summary=summary,
            before=before,
            after=after,
            undo_supported=True,
        )
        return {
            "ok": True,
            "status": "applied",
            "runtime": after,
            "audit_id": audit.id,
            "_ui_config_card": build_audit_receipt_card(
                audit_id=audit.id,
                domain="models",
                title="已调整模型 Token 与思考参数",
                summary=summary,
                details=[
                    {"label": "思考模式", "value": f"{before['thinking_mode']} → {after['thinking_mode']}"},
                    {"label": "输出上限", "value": f"{before['effective_max_output_tokens']} → {after['effective_max_output_tokens']} tokens"},
                    {"label": "作用域", "value": "当前会话" if after["scope"] == "session" else "整个工作区"},
                ],
                undo_supported=True,
            ),
            "_client_effects": [{"type": "refresh_context"}],
        }

    scope_ws_id = None if ctx.is_owner else ws.id
    reg = await get_llm_registry(workspace_id=scope_ws_id, session=session)
    masked = mask_llm_registry_for_api(reg)

    if act == "propose_routing_update":
        if not args.default_model_id and not args.fast_model_id:
            return {"ok": False, "status": "error", "error_code": "missing_routing_target", "recovery_hint": "Provide default_model_id and/or fast_model_id."}
        diffs = []
        if args.default_model_id:
            diffs.append(build_diff_row("默认主模型", masked.get("default_model_id"), args.default_model_id))
        if args.fast_model_id:
            diffs.append(build_diff_row("快速后台模型", masked.get("fast_model_id"), args.fast_model_id))
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_model_routing_update",
            title="调整全局/工作区默认模型路由",
            summary="将更新默认主模型或快速后台模型路由配置，保存后立即同步模型选择器。",
            arguments={
                "default_model_id": args.default_model_id,
                "fast_model_id": args.fast_model_id,
                "registry_scope": "global" if ctx.is_owner else "workspace",
            },
            diff_fields=diffs,
            risk_tier="T2",
            required_role="owner" if ctx.is_owner else None,
        )

    if act == "propose_toggle_model":
        if not args.model_id:
            return {"ok": False, "status": "error", "error_code": "missing_model_id"}
        diffs = [build_diff_row("目标模型", args.model_id, args.model_id)]
        if args.enabled is not None:
            diffs.append(build_diff_row("启用状态", "当前状态", "启用" if args.enabled else "禁用"))
        for cap_name, cap_val in (("vision", args.vision), ("native_pdf", args.native_pdf), ("reasoning", args.reasoning)):
            if cap_val is not None:
                diffs.append(build_diff_row(f"能力:{cap_name}", "原值", "开启" if cap_val else "关闭"))
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_model_toggle",
            title=f"修改模型能力/开关：{args.model_id}",
            summary="更新已注册模型的启停或视觉/PDF/推理能力标记。",
            arguments={
                "model_id": args.model_id,
                "enabled": args.enabled,
                "vision": args.vision,
                "native_pdf": args.native_pdf,
                "reasoning": args.reasoning,
                "registry_scope": "global" if ctx.is_owner else "workspace",
            },
            diff_fields=diffs,
            risk_tier="T2",
            required_role="owner" if ctx.is_owner else None,
        )

    if act == "propose_budget_update":
        if not ctx.is_owner:
            return {
                "ok": False,
                "status": "error",
                "error_code": "owner_required",
                "message": "全局费用预算与共享限额仅限管理员（Owner）修改；普通用户可通过 set_runtime_budget 调整本工作区输出 Token 档位。",
            }
        b_row = await session.get(AppSetting, "llm_billing")
        cur_b = dict(b_row.value or {}) if b_row and isinstance(b_row.value, dict) else {}
        s_row = await session.get(AppSetting, "llm_sharing")
        cur_s = dict(s_row.value or {}) if s_row and isinstance(s_row.value, dict) else {}
        diffs = []
        if args.daily_budget_cny is not None:
            diffs.append(build_diff_row("全局日预算 (CNY)", cur_b.get("daily_budget_cny"), args.daily_budget_cny))
        if args.billing_mode is not None:
            diffs.append(build_diff_row("计费模式", cur_b.get("billing_mode", "metered"), args.billing_mode))
        if args.enabled is not None:
            diffs.append(build_diff_row("共享默认模型开关", cur_s.get("enabled", False), args.enabled))
        if args.per_workspace_daily_limit_cny is not None:
            diffs.append(build_diff_row("单工作区共享日限额 (CNY)", cur_s.get("per_workspace_daily_limit_cny"), args.per_workspace_daily_limit_cny))
        if not diffs:
            return {"ok": False, "status": "error", "error_code": "missing_budget_fields"}
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_llm_budget_update",
            title="修改全局 LLM 预算与共享配额（Owner）",
            summary="此变更影响实例全局费用熔断与多用户共享模型配额。",
            arguments={
                "daily_budget_cny": args.daily_budget_cny,
                "billing_mode": args.billing_mode,
                "sharing_enabled": args.enabled,
                "per_workspace_daily_limit_cny": args.per_workspace_daily_limit_cny,
            },
            diff_fields=diffs,
            risk_tier="T2",
            required_role="owner",
        )

    if act == "propose_delete_provider":
        pid = (args.provider or "").strip()
        if not pid:
            return {"ok": False, "status": "error", "error_code": "missing_provider"}
        return await persist_config_proposal(
            session,
            ctx=ctx,
            committer_name="propose_delete_llm_provider",
            title=f"删除模型 Provider：{pid}",
            summary=f"高危操作：将永久移除 Provider「{pid}」及其已加密 API Key 与下属模型。",
            arguments={"provider_id": pid, "registry_scope": "global" if ctx.is_owner else "workspace"},
            diff_fields=[build_diff_row("Provider", pid, "永久删除")],
            risk_tier="T3",
            required_role="owner" if ctx.is_owner else None,
            confirm_phrase=pid,
        )

    # propose_reset_llm
    if not ctx.is_owner:
        return {"ok": False, "status": "error", "error_code": "owner_required", "message": "仅管理员（Owner）可重置全局 LLM 配置。"}
    return await persist_config_proposal(
        session,
        ctx=ctx,
        committer_name="propose_reset_llm_config",
        title="重置全局 LLM 覆盖配置（恢复环境变量默认）",
        summary="高危操作：将清空数据库中的全局 LLM 覆盖项并回退至服务端环境变量默认配置。",
        arguments={"confirm": True},
        diff_fields=[build_diff_row("全局 LLM 配置", "数据库自定义配置", "恢复环境变量默认")],
        risk_tier="T3",
        required_role="owner",
        confirm_phrase="RESET-LLM",
    )


async def commit_model_routing_update(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    scope_ws_id = None if args.get("registry_scope") == "global" else inv.workspace_id
    reg = await get_llm_registry(workspace_id=scope_ws_id, session=session)
    before = {
        "registry_scope": args.get("registry_scope", "workspace"),
        "default_model_id": reg.get("default_model_id"),
        "fast_model_id": reg.get("fast_model_id"),
    }
    if args.get("default_model_id"):
        reg["default_model_id"] = args["default_model_id"]
    if args.get("fast_model_id"):
        reg["fast_model_id"] = args["fast_model_id"]
    saved = await save_llm_registry(reg, workspace_id=scope_ws_id, session=session)
    after = {
        "registry_scope": before["registry_scope"],
        "default_model_id": saved.get("default_model_id"),
        "fast_model_id": saved.get("fast_model_id"),
    }
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="models",
        action="update_model_routing",
        risk_tier="T2",
        summary=f"更新模型路由：默认={after['default_model_id']}，快速={after['fast_model_id']}",
        before=before,
        after=after,
        undo_supported=True,
    )
    return {
        "entity": "model_routing",
        "audit_id": audit.id,
        "default_model_id": after["default_model_id"],
        "fast_model_id": after["fast_model_id"],
        "client_effects": [{"type": "refresh_context"}],
    }


async def commit_model_toggle(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    scope_ws_id = None if args.get("registry_scope") == "global" else inv.workspace_id
    reg = await get_llm_registry(workspace_id=scope_ws_id, session=session)
    target_mid = str(args.get("model_id") or "").strip()
    found = False
    for p in reg.get("providers") or []:
        for m in p.get("models") or []:
            if m.get("id") == target_mid or m.get("model") == target_mid:
                found = True
                if args.get("enabled") is not None:
                    m["enabled"] = bool(args["enabled"])
                caps = dict(m.get("capabilities") or {})
                for key in ("vision", "native_pdf", "reasoning"):
                    if args.get(key) is not None:
                        caps[key] = bool(args[key])
                m["capabilities"] = caps
                break
    if not found:
        raise HTTPException(404, f"未在模型池中找到模型 {target_mid}。")
    await save_llm_registry(reg, workspace_id=scope_ws_id, session=session)
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="models",
        action="toggle_model_entry",
        risk_tier="T2",
        target_ref=target_mid,
        summary=f"更新模型 {target_mid} 开关与能力配置",
        after=args,
        undo_supported=False,
    )
    return {"entity": "model_entry", "model_id": target_mid, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_llm_budget_update(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    if args.get("daily_budget_cny") is not None or args.get("billing_mode") is not None:
        b_row = await session.get(AppSetting, "llm_billing")
        b_val = dict(b_row.value or {}) if b_row and isinstance(b_row.value, dict) else {}
        if args.get("daily_budget_cny") is not None:
            b_val["daily_budget_cny"] = float(args["daily_budget_cny"])
        if args.get("billing_mode") is not None:
            b_val["billing_mode"] = str(args["billing_mode"])
        if b_row is None:
            session.add(AppSetting(key="llm_billing", value=b_val))
        else:
            b_row.value = b_val
    if args.get("sharing_enabled") is not None or args.get("per_workspace_daily_limit_cny") is not None:
        s_row = await session.get(AppSetting, "llm_sharing")
        s_val = dict(s_row.value or {}) if s_row and isinstance(s_row.value, dict) else {}
        if args.get("sharing_enabled") is not None:
            s_val["enabled"] = bool(args["sharing_enabled"])
        if args.get("per_workspace_daily_limit_cny") is not None:
            s_val["per_workspace_daily_limit_cny"] = float(args["per_workspace_daily_limit_cny"])
        if s_row is None:
            session.add(AppSetting(key="llm_sharing", value=s_val))
        else:
            s_row.value = s_val
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="models",
        action="update_llm_budget",
        risk_tier="T2",
        summary="更新全局 LLM 预算与共享配额",
        after=args,
        undo_supported=False,
    )
    return {"entity": "llm_budget", "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_delete_llm_provider(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    args = dict(inv.arguments_json or {})
    pid = str(args.get("provider_id") or "").strip()
    scope_ws_id = None if args.get("registry_scope") == "global" else inv.workspace_id
    reg = await get_llm_registry(workspace_id=scope_ws_id, session=session)
    before_len = len(reg.get("providers") or [])
    reg["providers"] = [p for p in (reg.get("providers") or []) if p.get("id") != pid]
    if len(reg["providers"]) == before_len:
        raise HTTPException(404, f"Provider {pid} 不存在。")
    await save_llm_registry(reg, workspace_id=scope_ws_id, session=session)
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="models",
        action="delete_llm_provider",
        risk_tier="T3",
        target_ref=pid,
        summary=f"删除模型 Provider：{pid}",
        undo_supported=False,
    )
    return {"entity": "llm_provider_deleted", "provider_id": pid, "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


async def commit_reset_llm_config(session: AsyncSession, inv: ToolInvocation, now: datetime) -> dict[str, Any]:
    del now
    for key in ("llm", "llm_registry"):
        row = await session.get(AppSetting, key)
        if row is not None:
            await session.delete(row)
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        session_id=inv.session_id,
        message_id=inv.message_id,
        domain="models",
        action="reset_llm_config",
        risk_tier="T3",
        summary="重置全局 LLM 配置至环境变量默认",
        undo_supported=False,
    )
    return {"entity": "llm_reset", "audit_id": audit.id, "client_effects": [{"type": "refresh_context"}]}


CONFIGURE_MODELS_TOOL_SPEC = AgentToolSpec(
    name="configure_models_and_tokens",
    description=(
        "Configure LLM providers/API keys (via masked secret card — never plaintext), Cloud ASR key card, "
        "switch current session model, tune runtime thinking_mode / output token budget preset, "
        "or propose T2/T3 global routing, capability toggles, daily budget, provider deletion, or LLM reset."
    ),
    args_model=ConfigureModelsAndTokensArgs,
    side_effect_level="AUTONOMOUS_MEMORY_WRITE",
    handler=_exec_configure_models_and_tokens,
)
