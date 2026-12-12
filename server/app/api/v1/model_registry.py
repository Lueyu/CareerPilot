"""v5 多供应商模型池与全局路由设置 API（零明文密钥回显）。"""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm.adapter.config_store import get_llm_sharing_config
from app.ai.llm.model_registry import (
    get_llm_registry,
    make_model_entry_id,
    mask_llm_registry_for_api,
    normalize_llm_registry_payload,
    save_llm_registry,
)
from app.ai.llm.presets import normalize_base_url
from app.api.deps import get_workspace, require_auth
from app.db import get_session
from app.models import Workspace
from app.platform.auth.local_credentials import AuthenticatedPrincipal
from app.platform.security.outbound import validate_model_url

router = APIRouter()
_PID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")


class ModelCapabilitiesIn(BaseModel):
    vision: bool | None = None
    native_pdf: bool | None = None
    reasoning: bool | None = None


class ProviderModelIn(BaseModel):
    id: str | None = None
    model: str = Field(min_length=1, max_length=160)
    label: str | None = Field(default=None, max_length=160)
    enabled: bool = True
    capabilities: ModelCapabilitiesIn | None = None
    input_cny_per_million: str | None = Field(default=None, max_length=32)
    output_cny_per_million: str | None = Field(default=None, max_length=32)


class ProviderUpsertIn(BaseModel):
    provider: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=120)
    label: str | None = Field(default=None, max_length=120)
    base_url: str = Field(default="", max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    models: list[ProviderModelIn] = Field(default_factory=list, max_length=64)


class ModelRoutingIn(BaseModel):
    default_model_id: str | None = Field(default=None, max_length=240)
    fast_model_id: str | None = Field(default=None, max_length=240)


def _validate_provider_id(provider_id: str) -> str:
    cleaned = provider_id.strip().lower()
    if not _PID_RE.match(cleaned):
        raise HTTPException(status_code=422, detail="无效的供应商标识 provider_id。")
    return cleaned


def _target_scope_id(ws: Workspace, scope: AuthenticatedPrincipal) -> int | None:
    if getattr(ws, "is_eval", False):
        return ws.id
    return None if scope.is_owner else ws.id


@router.get("/settings/models")
async def get_models_registry(
    ws: Workspace = Depends(get_workspace),
    scope: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    target_ws_id = _target_scope_id(ws, scope)
    registry = await get_llm_registry(workspace_id=target_ws_id, session=session)
    masked = mask_llm_registry_for_api(registry)

    if target_ws_id is not None and not masked["models"]:
        sharing = await get_llm_sharing_config()
        if sharing.get("enabled"):
            global_masked = mask_llm_registry_for_api(
                await get_llm_registry(workspace_id=None, session=session)
            )
            masked["models"] = [{**m, "shared": True} for m in global_masked["models"]]
            masked["default_model_id"] = global_masked["default_model_id"]
            masked["fast_model_id"] = global_masked["fast_model_id"]

    return {**masked, "scope": "global" if target_ws_id is None else "workspace"}


@router.put("/settings/models/providers/{provider_id}")
async def upsert_model_provider(
    provider_id: str,
    body: ProviderUpsertIn,
    ws: Workspace = Depends(get_workspace),
    scope: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    if ws.is_demo and not scope.is_owner:
        raise HTTPException(status_code=403, detail="演示工作区不支持修改模型配置。")
    pid = _validate_provider_id(provider_id)
    target_ws_id = _target_scope_id(ws, scope)

    base_url = normalize_base_url(body.base_url)
    if base_url:
        await validate_model_url(base_url)

    current = await get_llm_registry(workspace_id=target_ws_id, session=session)
    providers = [dict(p) for p in current["providers"]]
    existing = next((p for p in providers if p["id"] == pid), None)

    incoming_key = (body.api_key or "").strip()
    effective_key = incoming_key if incoming_key else (existing["api_key"] if existing else "")
    effective_provider = (body.provider or (existing["provider"] if existing else pid)).strip().lower()
    effective_name = (body.name or body.label or (existing["name"] if existing else effective_provider)).strip()
    effective_base_url = base_url or (existing["base_url"] if existing else "")

    models_payload: list[dict[str, Any]] = []
    for item in body.models:
        caps_dict = item.capabilities.model_dump(exclude_none=True) if item.capabilities else None
        models_payload.append(
            {
                "id": make_model_entry_id(pid, item.model),
                "model": item.model.strip(),
                "label": item.label,
                "enabled": item.enabled,
                "capabilities": caps_dict,
                "input_cny_per_million": item.input_cny_per_million,
                "output_cny_per_million": item.output_cny_per_million,
            }
        )
    if not models_payload and existing:
        models_payload = list(existing["models"])

    new_entry = {
        "id": pid,
        "provider": effective_provider,
        "name": effective_name,
        "base_url": effective_base_url,
        "api_key": effective_key,
        "models": models_payload,
    }
    if existing is not None:
        providers = [new_entry if p["id"] == pid else p for p in providers]
    else:
        providers.append(new_entry)

    updated_raw = {
        "version": 2,
        "default_model_id": current.get("default_model_id"),
        "fast_model_id": current.get("fast_model_id"),
        "providers": providers,
    }
    saved = await save_llm_registry(updated_raw, workspace_id=target_ws_id, session=session, commit=True)
    return {**mask_llm_registry_for_api(saved), "scope": "global" if target_ws_id is None else "workspace"}


@router.delete("/settings/models/providers/{provider_id}")
async def delete_model_provider(
    provider_id: str,
    ws: Workspace = Depends(get_workspace),
    scope: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    if ws.is_demo and not scope.is_owner:
        raise HTTPException(status_code=403, detail="演示工作区不支持修改模型配置。")
    pid = _validate_provider_id(provider_id)
    target_ws_id = _target_scope_id(ws, scope)

    current = await get_llm_registry(workspace_id=target_ws_id, session=session)
    remaining = [dict(p) for p in current["providers"] if p["id"] != pid]
    if len(remaining) == len(current["providers"]):
        raise HTTPException(status_code=404, detail=f"provider '{pid}' not found")

    updated_raw = {
        "version": 2,
        "default_model_id": current.get("default_model_id"),
        "fast_model_id": current.get("fast_model_id"),
        "providers": remaining,
    }
    saved = await save_llm_registry(updated_raw, workspace_id=target_ws_id, session=session, commit=True)
    return {**mask_llm_registry_for_api(saved), "scope": "global" if target_ws_id is None else "workspace"}


@router.put("/settings/models/routing")
async def update_model_routing(
    body: ModelRoutingIn,
    ws: Workspace = Depends(get_workspace),
    scope: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    if ws.is_demo and not scope.is_owner:
        raise HTTPException(status_code=403, detail="演示工作区不支持修改模型配置。")
    target_ws_id = _target_scope_id(ws, scope)
    current = normalize_llm_registry_payload(
        await get_llm_registry(workspace_id=target_ws_id, session=session)
    )
    enabled_ids = {
        m["id"]
        for p in current["providers"]
        for m in p["models"]
        if m.get("enabled")
    }
    fields_set = body.model_fields_set
    new_default = current.get("default_model_id")
    new_fast = current.get("fast_model_id")

    if "default_model_id" in fields_set:
        if body.default_model_id is not None and body.default_model_id not in enabled_ids:
            raise HTTPException(status_code=422, detail=f"未知或未启用的主对话模型: {body.default_model_id}")
        new_default = body.default_model_id
    if "fast_model_id" in fields_set:
        if body.fast_model_id is not None and body.fast_model_id not in enabled_ids:
            raise HTTPException(status_code=422, detail=f"未知或未启用的轻量模型: {body.fast_model_id}")
        new_fast = body.fast_model_id

    updated_raw = {
        **current,
        "default_model_id": new_default,
        "fast_model_id": new_fast,
    }
    saved = await save_llm_registry(updated_raw, workspace_id=target_ws_id, session=session, commit=True)
    return {**mask_llm_registry_for_api(saved), "scope": "global" if target_ws_id is None else "workspace"}
