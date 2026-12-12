"""Declarative Tier-A CapabilityPlugin registration for Devices & DeviceTask mailbox (`DEVICES_PLUGIN`)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.contracts import CapabilityPlugin, OpSpec, ResourceKind, RuntimeCapabilities
from app.domains.devices.service import (
    cancel_device_task,
    enqueue_device_task,
    get_device_task,
    list_device_tasks,
)
from app.domains.devices.task_kinds import DeviceTaskKind, validate_task_params


class DeviceTaskItemModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: str
    status: str
    device_id: int | None = None


class DeviceTaskCreateArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: DeviceTaskKind
    params: dict[str, Any] = Field(default_factory=dict)
    device_id: int | None = Field(default=None, gt=0)


class DeviceTaskCancelArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=4, max_length=64)


def _ws_id(ctx: Any) -> int:
    return int(getattr(ctx, "workspace_id"))


def _device_task_risk(_runtime: RuntimeCapabilities, payload: Mapping[str, Any] | None = None) -> Literal["T1", "T2"]:
    kind_val = str((payload or {}).get("kind") or "").strip()
    if kind_val in (DeviceTaskKind.SANDBOX_RUN_REPO_TESTS.value, DeviceTaskKind.PROFILE_PULL.value):
        return "T2"
    return "T1"


async def list_device_tasks_res(
    session: AsyncSession,
    ctx: Any,
    filters: dict[str, Any] | None = None,
    limit: int = 20,
    **_kw: Any,
) -> list[dict[str, Any]]:
    f = filters or {}
    status = str(f.get("status") or "").strip() or None
    dev_id = f.get("device_id")
    parsed_dev = int(dev_id) if isinstance(dev_id, int) or (isinstance(dev_id, str) and dev_id.isdigit()) else None
    return await list_device_tasks(
        session,
        workspace_id=_ws_id(ctx),
        status=status,
        device_id=parsed_dev,
        limit=limit,
    )


async def get_device_task_res(session: AsyncSession, ctx: Any, resource_id: Any) -> dict[str, Any] | None:
    return await get_device_task(session, workspace_id=_ws_id(ctx), task_id=str(resource_id).strip())


async def create_device_task_op(session: AsyncSession, ctx: Any, params: Any) -> dict[str, Any]:
    args = params if isinstance(params, DeviceTaskCreateArgs) else DeviceTaskCreateArgs.model_validate(params)
    clean_params = validate_task_params(args.kind, args.params)
    task = await enqueue_device_task(
        session,
        workspace_id=_ws_id(ctx),
        account_id=getattr(ctx, "account_id", None),
        kind=args.kind,
        params=clean_params,
        device_id=args.device_id,
    )
    return {
        "ok": True,
        "task_id": task.id,
        "kind": task.kind,
        "status": task.status,
        "device_id": task.device_id,
        "summary": f"已创建设备任务 {task.kind}（{task.id}）",
        "target_ref": f"device_task:{task.id}",
        "before": {"task_id": task.id},
        "after": {"task_id": task.id, "kind": task.kind, "status": task.status},
        "client_effects": [{"type": "refresh_context"}],
    }


async def undo_create_device_task(session: AsyncSession, ctx: Any, before: dict[str, Any]) -> dict[str, Any]:
    task_id = str(before.get("task_id") or "").strip()
    if task_id:
        await cancel_device_task(session, workspace_id=_ws_id(ctx), task_id=task_id)
    return {"ok": True, "client_effects": [{"type": "refresh_context"}]}


async def cancel_device_task_op(session: AsyncSession, ctx: Any, params: Any) -> dict[str, Any]:
    args = params if isinstance(params, DeviceTaskCancelArgs) else DeviceTaskCancelArgs.model_validate(params)
    cancelled = await cancel_device_task(session, workspace_id=_ws_id(ctx), task_id=args.task_id)
    return {
        "ok": True,
        "task_id": cancelled["id"],
        "status": cancelled["status"],
        "summary": f"已取消设备任务 {cancelled['id']}",
        "target_ref": f"device_task:{cancelled['id']}",
        "client_effects": [{"type": "refresh_context"}],
    }


DEVICES_PLUGIN = CapabilityPlugin(
    id="devices",
    description="Paired local device registry and 9-kind DeviceTask mailbox.",
    resources=(
        ResourceKind(
            kind="device_task",
            description="下发到已配对本地设备的类型化任务信箱（9 类白名单任务：project.scan/refresh_card/deep_dive/git_digest、sandbox.verify_code/run_repo_tests、profile.pull、source.import_url、knowledge.search）。",
            item_model=DeviceTaskItemModel,
            list_handler=list_device_tasks_res,
            get_handler=get_device_task_res,
            ops={
                "create": OpSpec(
                    name="create",
                    args_model=DeviceTaskCreateArgs,
                    risk=_device_task_risk,
                    handler=create_device_task_op,
                    undo=undo_create_device_task,
                    ui_navigate="/settings?tab=devices",
                    description="创建并排队一条类型化设备任务，由本地守护进程（interviewbuddy daemon start）按本地策略领取并裁决执行。",
                ),
                "cancel": OpSpec(
                    name="cancel",
                    args_model=DeviceTaskCancelArgs,
                    risk="T1",
                    handler=cancel_device_task_op,
                    ui_navigate="/settings?tab=devices",
                    description="取消尚未完成的设备任务。",
                ),
            },
        ),
    ),
)

__all__ = [
    "DEVICES_PLUGIN",
    "DeviceTaskCancelArgs",
    "DeviceTaskCreateArgs",
    "DeviceTaskItemModel",
]
