"""Plan C user-consented BYOK handoff to paired local devices (cleared on revocation)."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm.model_registry import get_llm_registry
from app.models.auth import AuthAccount
from app.models.device import Device


async def export_device_byok_bundle(session: AsyncSession, device: Device) -> dict[str, Any]:
    """Return workspace BYOK providers to an active device ONLY when `byok:read` consent holds."""
    if device.revoked_at is not None:
        raise HTTPException(
            status_code=403,
            detail={"code": "DEVICE_REVOKED", "message": "设备已被吊销，BYOK 同步权限已失效。"},
        )
    scopes = set(device.scopes_json or ())
    if not device.byok_sync_consented or "byok:read" not in scopes:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "BYOK_CONSENT_REQUIRED",
                "message": "该设备未获得云端 BYOK 同步授权（byok:read）。",
            },
        )

    registry = await get_llm_registry(workspace_id=device.workspace_id, session=session)
    providers_out = _filter_keyed_providers(registry)

    # For owner devices with empty workspace registry, fall back to owner's global registry ONLY.
    if not providers_out and device.account_id is not None:
        acct = await session.get(AuthAccount, device.account_id)
        if acct is not None and acct.is_owner:
            global_reg = await get_llm_registry(workspace_id=None, session=session)
            providers_out = _filter_keyed_providers(global_reg)
            registry = global_reg

    return {
        "sync_enabled": True,
        "device_id": device.id,
        "workspace_id": device.workspace_id,
        "default_model_id": registry.get("default_model_id"),
        "fast_model_id": registry.get("fast_model_id"),
        "providers": providers_out,
    }


def _filter_keyed_providers(registry: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for prov in registry.get("providers") or ():
        api_key = str(prov.get("api_key") or "").strip()
        if not api_key:
            continue
        out.append(
            {
                "id": str(prov.get("id") or ""),
                "provider": str(prov.get("provider") or ""),
                "name": str(prov.get("name") or ""),
                "base_url": str(prov.get("base_url") or ""),
                "api_key": api_key,
                "models": [
                    {
                        "id": str(m.get("id") or ""),
                        "model": str(m.get("model") or ""),
                        "label": str(m.get("label") or m.get("model") or ""),
                        "enabled": bool(m.get("enabled", True)),
                    }
                    for m in (prov.get("models") or ())
                    if m.get("enabled", True)
                ],
            }
        )
    return out


__all__ = ["export_device_byok_bundle"]
