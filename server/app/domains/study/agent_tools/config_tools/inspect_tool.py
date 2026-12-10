"""T0 Read-Only Workspace Configuration Inspector (`inspect_workspace_config`)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, AgentToolSpec, StrictToolArgs
from app.ai.llm.model_registry import get_llm_registry, mask_llm_registry_for_api
from app.domains.config_control import (
    get_llm_runtime_config,
    inspect_benchmark_state,
)
from app.domains.study.agent_tools.config_tools.helpers import build_status_card
from app.models import StudySession, Workspace


class InspectWorkspaceConfigArgs(StrictToolArgs):
    domain: Literal["overview", "models", "benchmark"] = Field(
        default="overview",
        description="Read-only view to inspect: overview (model + target role + competency domains) | models | benchmark.",
    )


async def _exec_inspect_workspace_config(
    session: AsyncSession,
    ctx: AgentToolContext,
    args: InspectWorkspaceConfigArgs,
) -> dict[str, Any]:
    ws = await session.get(Workspace, ctx.workspace_id)
    if ws is None:
        return {"ok": False, "status": "error", "error_code": "workspace_not_found"}

    srow = await session.get(StudySession, ctx.session_id) if ctx.session_id else None
    dom = args.domain

    scope_ws_id = None if ctx.is_owner else ws.id
    reg = await get_llm_registry(workspace_id=scope_ws_id, session=session)
    masked = mask_llm_registry_for_api(reg)
    runtime = get_llm_runtime_config(ws, srow)
    session_model_id = (srow.context or {}).get("active_model_id") if srow else None
    default_model_id = str(masked.get("default_model_id") or "默认环境模型")
    fast_model_id = str(masked.get("fast_model_id") or "未指定")

    if dom == "models":
        raw_providers = masked.get("providers") or []
        providers_summary = [
            f"{p.get('name') or p.get('id')} ({'已配Key' if p.get('api_key_set') else '未配Key'}, {len(p.get('models') or [])}模型)"
            for p in raw_providers[:6]
        ]
        compact_providers = [
            {
                "id": p.get("id"),
                "name": p.get("name"),
                "api_key_set": bool(p.get("api_key_set")),
                "enabled_models": [
                    str(m.get("id") or m.get("name") or "")
                    for m in (p.get("models") or [])
                    if isinstance(m, dict) and m.get("enabled", True)
                ][:8],
            }
            for p in raw_providers[:8]
            if isinstance(p, dict)
        ]
        card = build_status_card(
            domain="models",
            title="当前模型配置（只读）",
            summary=f"作用域：{'全局（管理员）' if ctx.is_owner else '当前工作区 BYOK'} · 修改密钥与模型请前往设置页",
            items=[
                {"label": "默认主模型", "value": default_model_id},
                {"label": "快速后台模型", "value": fast_model_id},
                {"label": "当前会话模型", "value": str(session_model_id or "跟随默认")},
                {
                    "label": "思考模式 / 输出档位",
                    "value": f"{runtime['thinking_mode']} / {runtime['output_budget_preset']} (上限 {runtime['effective_max_output_tokens']} tokens)",
                },
                {"label": "已接 Provider", "value": "；".join(providers_summary) or "暂无自定义 Provider"},
            ],
            link_to="/settings?tab=models",
            link_label="打开模型设置",
        )
        return {
            "ok": True,
            "domain": "models",
            "is_owner": ctx.is_owner,
            "model": {
                "default_model_id": masked.get("default_model_id"),
                "fast_model_id": masked.get("fast_model_id"),
                "session_model_id": session_model_id,
                "runtime": runtime,
            },
            "providers": compact_providers,
            "_ui_config_card": card,
        }

    bm = await inspect_benchmark_state(session, ws)
    if dom == "benchmark":
        card = build_status_card(
            domain="benchmark",
            title="目标岗位与能力域标准（只读）",
            summary=f"{bm['target_role']} · {bm['target_level']}（{bm['industry_key']}）",
            items=[
                {
                    "label": f"{s['name']} ({s['weight_pct']}%)",
                    "value": f"目标 L{s['target_level']} · 实测 {('L' + str(round(s['measured_level'], 1))) if s['measured_level'] is not None else 'UNKNOWN'}"
                    + (f" · 侧重：{s['focus_notes'][:40]}" if s.get("focus_notes") else ""),
                }
                for s in bm["skills"][:8]
            ],
            link_to="/competency",
            link_label="打开能力对标页",
        )
        return {"ok": True, "domain": "benchmark", "benchmark": bm, "_ui_config_card": card}

    # overview: current model, target role, and competency domains
    domains_preview = "、".join(f"{s['name']}({s['weight_pct']}%)" for s in bm["skills"][:6]) or "未配置"
    card = build_status_card(
        domain="workspace",
        title=f"工作区「{ws.name}」配置概览",
        summary=f"目标岗位：{bm['target_role']} · {bm['target_level']}（{bm['industry_key']}）",
        items=[
            {"label": "当前模型", "value": str(session_model_id or default_model_id)},
            {
                "label": "思考模式 / 输出档位",
                "value": f"{runtime['thinking_mode']} / {runtime['output_budget_preset']} ({runtime['effective_max_output_tokens']}t)",
            },
            {"label": "目标岗位与职级", "value": f"{bm['target_role']} · {bm['target_level']}"},
            {"label": f"能力域（{len(bm['skills'])} 项）", "value": domains_preview[:180]},
        ],
        link_to="/settings",
        link_label="打开设置中心",
    )
    return {
        "ok": True,
        "domain": "overview",
        "workspace": {
            "id": ws.id,
            "slug": ws.slug,
            "name": ws.name,
            "target_role": bm["target_role"],
            "target_level": bm["target_level"],
            "industry_key": bm["industry_key"],
        },
        "model": {
            "default_model_id": masked.get("default_model_id"),
            "fast_model_id": masked.get("fast_model_id"),
            "session_model_id": session_model_id,
            "runtime": runtime,
        },
        "competency_domains": bm["skills"],
        "_ui_config_card": card,
    }


INSPECT_WORKSPACE_CONFIG_SPEC = AgentToolSpec(
    name="inspect_workspace_config",
    description=(
        "Read-only T0 inspector for the current workspace model/runtime, target role & level, "
        "and competency domains. All API keys and secrets are masked."
    ),
    args_model=InspectWorkspaceConfigArgs,
    side_effect_level="READ_ONLY",
    handler=_exec_inspect_workspace_config,
)
