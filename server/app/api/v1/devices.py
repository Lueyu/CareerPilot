"""HTTP API for device pairing, 9-kind DeviceTask mailbox, Plan C BYOK handoff & authored profile sync."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.api.deps import get_workspace, require_auth
from app.db import get_session
from app.domains.devices.byok_handoff import export_device_byok_bundle
from app.domains.devices.service import (
    DEVICE_TOKEN_PREFIX,
    authenticate_device_token,
    cancel_device_task,
    claim_next_task,
    complete_pairing,
    complete_task,
    enqueue_device_task,
    fail_task,
    get_device_task,
    list_device_tasks,
    list_devices,
    progress_task,
    reject_task,
    revoke_device,
    set_device_byok_consent,
    start_pairing,
    update_device_heartbeat,
)
from app.domains.devices.task_kinds import DeviceTaskKind
from app.models import Workspace
from app.models.device import Device
from app.platform.auth.local_credentials import AuthenticatedPrincipal
from app.platform.workspace.authored_store import (
    AuthoredSecretRejectedError,
    AuthoredVersionConflictError,
    ensure_no_authored_secrets,
    get_authored_store,
    validate_authored_path,
)

router = APIRouter(tags=["devices"])
_POLL_STEP_SECONDS = 2.0


def _ensure_not_demo(ws: Workspace) -> None:
    if ws.is_demo or ws.slug == "demo":
        raise HTTPException(
            status_code=403,
            detail={"code": "DEMO_READ_ONLY", "message": "演示工作区仅支持只读浏览。"},
        )


def _extract_bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


async def _require_device(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    *,
    required_scope: str | None = None,
) -> Device:
    token = _extract_bearer(authorization)
    return await authenticate_device_token(session, token, required_scope=required_scope)


async def _require_device_pull(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> Device:
    return await _require_device(authorization, session, required_scope="tasks:pull")


async def _require_device_report(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> Device:
    return await _require_device(authorization, session, required_scope="tasks:report")


async def _require_device_byok(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> Device:
    return await _require_device(authorization, session, required_scope="byok:read")


async def _resolve_authored_workspace(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_token: str | None = Header(default=None),
    x_workspace: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    *,
    write: bool = False,
) -> Workspace:
    bearer = _extract_bearer(authorization)
    if bearer and bearer.startswith(DEVICE_TOKEN_PREFIX):
        scope_needed = "profile:write" if write else None
        dev = await authenticate_device_token(session, bearer, required_scope=scope_needed)
        if not write and not ({"profile:write", "tasks:pull"} & set(dev.scopes_json or ())):
            raise HTTPException(status_code=403, detail={"code": "DEVICE_SCOPE_REQUIRED"})
        ws = await session.get(Workspace, dev.workspace_id)
        if ws is None:
            raise HTTPException(status_code=404, detail="workspace not found")
        if write:
            _ensure_not_demo(ws)
        return ws
    principal = await require_auth(request=request, authorization=authorization, x_api_token=x_api_token)
    ws = await get_workspace(request=request, session=session, _auth=principal, x_workspace=x_workspace)
    if write:
        _ensure_not_demo(ws)
    return ws


async def _authored_read_ws(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_token: str | None = Header(default=None),
    x_workspace: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> Workspace:
    return await _resolve_authored_workspace(
        request, authorization=authorization, x_api_token=x_api_token, x_workspace=x_workspace, session=session, write=False
    )


async def _authored_write_ws(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_token: str | None = Header(default=None),
    x_workspace: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> Workspace:
    return await _resolve_authored_workspace(
        request, authorization=authorization, x_api_token=x_api_token, x_workspace=x_workspace, session=session, write=True
    )


class StartPairBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    byok_sync_consented: bool = False


class CompletePairBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=6, max_length=12)
    device_name: str = Field(default="Local Device", min_length=1, max_length=120)
    client_type: Literal["cli", "extension"] = "cli"
    capabilities: list[str] = Field(default_factory=list, max_length=32)
    repos: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


class ByokConsentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consented: bool


class CreateTaskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: DeviceTaskKind
    params: dict[str, Any] = Field(default_factory=dict)
    device_id: int | None = Field(default=None, gt=0)


class TaskProgressBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=8, max_length=128)
    fencing_token: int = Field(ge=1)
    status: Literal["leased", "awaiting_local_approval", "awaiting_user_auth"] | None = None
    progress: dict[str, Any] | None = None


class TaskCompleteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=8, max_length=128)
    fencing_token: int = Field(ge=1)
    result: dict[str, Any] = Field(default_factory=dict)


class TaskFailBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=8, max_length=128)
    fencing_token: int = Field(ge=1)
    error_message: str = Field(default="Task failed", max_length=2000)


class TaskRejectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=8, max_length=128)
    fencing_token: int = Field(ge=1)
    reason: str = Field(default="Rejected by local device policy", max_length=2000)


class DeviceHeartbeatBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capabilities: list[str] | None = Field(default=None, max_length=32)
    repos: list[dict[str, Any]] | None = Field(default=None, max_length=100)


class AuthoredPutBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(max_length=512_000)
    base_version: int | None = Field(default=None, ge=0)


@router.post("/devices/pair/start")
async def pair_start_endpoint(
    body: StartPairBody | None = None,
    ws: Workspace = Depends(get_workspace),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _ensure_not_demo(ws)
    req = body or StartPairBody()
    out = await start_pairing(
        session,
        workspace_id=ws.id,
        account_id=principal.account_id,
        byok_sync_consented=req.byok_sync_consented,
    )
    await session.commit()
    return out


@router.post("/devices/pair/complete")
async def pair_complete_endpoint(
    request: Request,
    body: CompletePairBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    client_key = request.client.host if request.client and request.client.host else "default"
    try:
        out = await complete_pairing(
            session,
            code=body.code,
            device_name=body.device_name,
            capabilities=body.capabilities,
            repos=body.repos,
            client_key=client_key,
            client_type=body.client_type,
        )
        await session.commit()
        return out
    except HTTPException:
        await session.commit()
        raise


@router.get("/devices")
async def list_devices_endpoint(
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    from app.domains.devices.service import expire_stale_tasks

    await expire_stale_tasks(session, workspace_id=ws.id)
    data = await list_devices(session, workspace_id=ws.id)
    await session.commit()
    return data


@router.post("/devices/{device_id}/revoke")
async def revoke_device_endpoint(
    device_id: int,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _ensure_not_demo(ws)
    res = await revoke_device(session, workspace_id=ws.id, device_id=device_id)
    await session.commit()
    return res


@router.patch("/devices/{device_id}/byok-consent")
async def byok_consent_endpoint(
    device_id: int,
    body: ByokConsentBody,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _ensure_not_demo(ws)
    res = await set_device_byok_consent(session, workspace_id=ws.id, device_id=device_id, consented=body.consented)
    await session.commit()
    return res


@router.get("/devices/tasks")
async def list_device_tasks_endpoint(
    status: str | None = None,
    device_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await list_device_tasks(session, workspace_id=ws.id, status=status, device_id=device_id, limit=limit)
    await session.commit()
    return {"items": items}


@router.post("/devices/tasks")
async def create_device_task_endpoint(
    body: CreateTaskBody,
    ws: Workspace = Depends(get_workspace),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _ensure_not_demo(ws)
    try:
        row = await enqueue_device_task(
            session,
            workspace_id=ws.id,
            account_id=principal.account_id,
            kind=body.kind,
            params=body.params,
            device_id=body.device_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "device_id": row.device_id,
        "kind": row.kind,
        "params": row.params_json,
        "status": row.status,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/devices/tasks/next")
async def poll_next_device_task_endpoint(
    wait: int = Query(default=25, ge=0, le=25),
    device: Device = Depends(_require_device_pull),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    task = await claim_next_task(session, device)
    await session.commit()
    if task is not None or wait <= 0:
        return {"task": task}

    deadline = time.monotonic() + float(wait)
    device_id = device.id
    while True:
        rem = deadline - time.monotonic()
        if rem <= 0:
            return {"task": None}
        await asyncio.sleep(min(_POLL_STEP_SECONDS, rem))
        async with db.SessionLocal() as poll_session:
            fresh_dev = await poll_session.scalar(
                select(Device).where(Device.id == device_id, Device.revoked_at.is_(None))
            )
            if fresh_dev is None:
                return {"task": None}
            claimed = await claim_next_task(poll_session, fresh_dev)
            await poll_session.commit()
            if claimed is not None:
                return {"task": claimed}


@router.get("/devices/tasks/{task_id}")
async def get_device_task_endpoint(
    task_id: str,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    item = await get_device_task(session, workspace_id=ws.id, task_id=task_id)
    await session.commit()
    if item is None:
        raise HTTPException(status_code=404, detail="device task not found")
    return item


@router.post("/devices/tasks/{task_id}/cancel")
async def cancel_device_task_endpoint(
    task_id: str,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _ensure_not_demo(ws)
    item = await cancel_device_task(session, workspace_id=ws.id, task_id=task_id)
    await session.commit()
    return item


@router.post("/devices/tasks/{task_id}/progress")
async def progress_device_task_endpoint(
    task_id: str,
    body: TaskProgressBody,
    device: Device = Depends(_require_device_report),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    res = await progress_task(
        session,
        device=device,
        task_id=task_id,
        lease_token=body.lease_token,
        fencing_token=body.fencing_token,
        status=body.status,
        progress=body.progress,
    )
    await session.commit()
    return res


@router.post("/devices/tasks/{task_id}/complete")
async def complete_device_task_endpoint(
    task_id: str,
    body: TaskCompleteBody,
    device: Device = Depends(_require_device_report),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    try:
        res = await complete_task(
            session,
            device=device,
            task_id=task_id,
            lease_token=body.lease_token,
            fencing_token=body.fencing_token,
            result=body.result,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await session.commit()
    return res


@router.post("/devices/tasks/{task_id}/fail")
async def fail_device_task_endpoint(
    task_id: str,
    body: TaskFailBody,
    device: Device = Depends(_require_device_report),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    res = await fail_task(
        session,
        device=device,
        task_id=task_id,
        lease_token=body.lease_token,
        fencing_token=body.fencing_token,
        error_message=body.error_message,
    )
    await session.commit()
    return res


@router.post("/devices/tasks/{task_id}/reject")
async def reject_device_task_endpoint(
    task_id: str,
    body: TaskRejectBody,
    device: Device = Depends(_require_device_report),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    res = await reject_task(
        session,
        device=device,
        task_id=task_id,
        lease_token=body.lease_token,
        fencing_token=body.fencing_token,
        reason=body.reason,
    )
    await session.commit()
    return res


@router.post("/devices/heartbeat")
async def device_heartbeat_endpoint(
    body: DeviceHeartbeatBody | None = None,
    device: Device = Depends(_require_device_pull),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    req = body or DeviceHeartbeatBody()
    res = await update_device_heartbeat(session, device, capabilities=req.capabilities, repos=req.repos)
    await session.commit()
    return res


@router.get("/devices/byok")
async def get_device_byok_endpoint(
    response: Response,
    device: Device = Depends(_require_device_byok),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return await export_device_byok_bundle(session, device)


@router.get("/authored")
async def list_authored_docs_endpoint(
    prefix: str = "",
    ws: Workspace = Depends(_authored_read_ws),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    store = get_authored_store(session)
    try:
        paths = await store.list_paths(ws.id, prefix=prefix)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    items: list[dict[str, Any]] = []
    for p in paths:
        doc = await store.get(ws.id, p)
        if doc is not None:
            items.append(
                {
                    "path": doc.path,
                    "version": doc.version,
                    "content_sha256": doc.content_sha256,
                    "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
                }
            )
    return {"items": items}


@router.get("/authored/{doc_path:path}")
async def get_authored_doc_endpoint(
    doc_path: str,
    ws: Workspace = Depends(_authored_read_ws),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    store = get_authored_store(session)
    try:
        norm = validate_authored_path(doc_path)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    doc = await store.get(ws.id, norm)
    if doc is None:
        raise HTTPException(status_code=404, detail="authored document not found")
    return {
        "path": doc.path,
        "content": doc.content,
        "version": doc.version,
        "content_sha256": doc.content_sha256,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


@router.put("/authored/{doc_path:path}")
async def put_authored_doc_endpoint(
    doc_path: str,
    body: AuthoredPutBody,
    ws: Workspace = Depends(_authored_write_ws),
    session: AsyncSession = Depends(get_session),
) -> Response:
    from fastapi.responses import JSONResponse as _JSONResponse
    from app.ai.harness.registry import ensure_plugins_bootstrapped
    from app.ai.harness.tools import AgentToolContext
    from app.ai.harness.tools.generic import ProposeResourceChangeArgs, propose_resource_change_tool
    from app.domains.authoring.validators import AuthoringValidationError, validate_profile_doc_payload

    store = get_authored_store(session)
    try:
        norm = validate_authored_path(doc_path)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if norm.startswith(("skills/", "packs/")):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "WEB_HITL_APPROVAL_REQUIRED",
                "message": "skills/* 与 packs/* 需经由聊天工作区创作并由 Web 端审批批准。",
            },
        )
    try:
        ensure_no_authored_secrets(body.content)
        validate_profile_doc_payload(file_path=norm, content=body.content)
    except AuthoredSecretRejectedError as exc:
        raise HTTPException(status_code=422, detail={"code": "RAW_SECRET_REJECTED", "message": str(exc)}) from exc
    except AuthoringValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.error_code, "message": str(exc)}) from exc

    before_doc = await store.get(ws.id, norm)
    actual_ver = before_doc.version if before_doc is not None else 0
    if body.base_version is not None and body.base_version != actual_ver:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "VERSION_CONFLICT",
                "message": f"Version conflict on {norm!r}: expected {body.base_version}, actual {actual_ver}",
                "path": norm,
                "expected_version": body.base_version,
                "actual_version": actual_ver,
            },
        )
    ensure_plugins_bootstrapped()
    op = "create" if before_doc is None else "update"
    ctx = AgentToolContext(workspace_id=ws.id, is_owner=False, is_demo=bool(ws.is_demo), channel="cli")
    prop = await propose_resource_change_tool(
        session,
        ctx,
        ProposeResourceChangeArgs(kind="profile_doc", op=op, params={"file_path": norm, "content": body.content}),
    )
    if not prop.get("ok"):
        code = str(prop.get("error_code") or "POLICY_DENIED")
        status_code = 403 if code in {"DEMO_READONLY", "POLICY_DENIED", "READONLY_SESSION"} else 422
        raise HTTPException(status_code=status_code, detail={"code": code, "message": str(prop.get("error") or code)})
    await session.commit()
    return _JSONResponse(
        status_code=202,
        content={
            "status": "pending_approval",
            "invocation_id": prop.get("invocation_id"),
            "path": norm,
            "base_version": actual_ver,
            "pending_version": actual_ver + 1,
            "message": "变更提案已进入 PolicyEngine 审批队列，请在 Web 端批准生效。",
        },
    )
