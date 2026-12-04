"""全局与多工作空间（BYOK / 共享池）LLM 供应商配置解析器。"""
from __future__ import annotations

from app.platform.runtime.failure_signals import FailureCode, record_failure
import sys
from typing import Any

from sqlalchemy import select

from app.platform.auth.secret_storage import SecretStorageError, open_setting

def _pkg():
    return sys.modules[__package__]

async def get_llm_config() -> dict[str, Any]:
    """返回 {provider, api_key, base_url, model, source}; source ∈ db|env|none。"""
    cfg = _pkg().get_settings()
    merged = _pkg().resolve_llm_config(cfg)
    try:
        from app.db import SessionLocal
        from app.models import AppSetting

        async with SessionLocal() as session:
            from app.platform.runtime.recovery_control import require_normal
            await require_normal(session)
            row = (await session.execute(select(AppSetting).where(AppSetting.key == "llm"))).scalar_one_or_none()
        if row and isinstance(row.value, dict):
            merged = _pkg().resolve_llm_config(cfg, open_setting("llm", row.value))
        elif row:
            raise SecretStorageError()
    except SecretStorageError:
        set_llm_config_cache({})
        record_failure(FailureCode.CONFIG_DENIED)
        raise
    except Exception:
        set_llm_config_cache({})
        record_failure(FailureCode.CONFIG_READ)
        raise SecretStorageError() from None
    set_llm_config_cache(merged)
    return merged


def set_llm_config_cache(value: dict[str, Any] | None) -> None:
    """Keep only boolean synchronous readiness hints, never a credential/config cache."""
    _pkg()._CACHE = None if value is None else {"provider": bool(value.get("provider")), "api_key": bool(value.get("api_key"))}


LLM_SHARING_SETTING_KEY = "llm_sharing"


def workspace_llm_setting_key(workspace_id: int) -> str:
    return f"ws:{workspace_id}:llm"


async def get_llm_sharing_config() -> dict[str, Any]:
    """Return owner-controlled sharing policy for non-owner registered workspaces."""
    cfg = _pkg().get_settings()
    default = {
        "enabled": False,
        "per_workspace_daily_limit_cny": str(cfg.private_llm_daily_budget_cny or "10"),
    }
    try:
        from app.db import SessionLocal
        from app.models import AppSetting

        async with SessionLocal() as session:
            row = (
                await session.execute(select(AppSetting).where(AppSetting.key == LLM_SHARING_SETTING_KEY))
            ).scalar_one_or_none()
        if row and isinstance(row.value, dict):
            return {
                "enabled": bool(row.value.get("enabled", False)),
                "per_workspace_daily_limit_cny": str(
                    row.value.get("per_workspace_daily_limit_cny") or default["per_workspace_daily_limit_cny"]
                ),
            }
    except Exception:
        return default
    return default


async def get_workspace_llm_config(workspace_id: int | None, *, is_owner: bool = True) -> dict[str, Any]:
    """Resolve effective LLM config for a workspace: BYOK -> Owner/Shared default -> none."""
    if workspace_id is not None:
        key = workspace_llm_setting_key(workspace_id)
        try:
            from app.db import SessionLocal
            from app.models import AppSetting

            async with SessionLocal() as session:
                row = (await session.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
            if row and isinstance(row.value, dict):
                opened = open_setting(key, row.value)
                if opened.get("provider") and opened.get("api_key"):
                    return {
                        "provider": opened.get("provider", ""),
                        "base_url": opened.get("base_url", ""),
                        "model": opened.get("model", ""),
                        "api_key": opened.get("api_key", ""),
                        "source": "byok",
                    }
        except SecretStorageError:
            raise
        except Exception:
            pass

    global_cfg = await _pkg().get_llm_config()
    has_global = bool(global_cfg.get("provider") and global_cfg.get("api_key"))
    if has_global:
        if is_owner:
            return {**global_cfg, "source": "owner_default"}
        sharing = await get_llm_sharing_config()
        if sharing["enabled"]:
            return {
                **global_cfg,
                "source": "shared",
                "daily_limit_cny": sharing["per_workspace_daily_limit_cny"],
            }

    return {"provider": "", "base_url": "", "model": "", "api_key": "", "source": "none"}

