"""Server sandbox boundary API: server never probes or executes local Docker; delegates to paired device."""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace, require_auth
from app.config import get_settings
from app.db import get_session
from app.domains.devices.service import enqueue_device_task
from app.domains.devices.task_kinds import DeviceTaskKind
from app.models import Exam, Workspace
from app.platform.auth.local_credentials import AuthenticatedPrincipal
from app.platform.runtime.capabilities import resolve_runtime_capabilities

router = APIRouter()

_SANDBOX_SECURITY_FLAGS: tuple[str, ...] = (
    "--network=none",
    "--read-only",
    "--pids-limit=32",
    "--memory=128m",
    "--memory-swap=128m",
    "--cpus=0.5",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--user=65534:65534",
    "--tmpfs=/tmp:rw,noexec,nosuid,size=16m",
    "--label=interviewbuddy.sandbox=true",
)


class CodeTestCaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="case", max_length=120)
    input_code: str = Field(default="", max_length=16_000)
    stdin: str | None = Field(default=None, max_length=16_000)
    expected_stdout: str | None = Field(default=None, max_length=16_000)
    assert_expr: str | None = Field(default=None, max_length=4_000)


class RunExamCodeReq(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64_000)
    language: Literal["python"] = "python"
    stdin: str | None = Field(default=None, max_length=16_000)
    test_cases: list[CodeTestCaseIn] | None = Field(default=None, max_length=20)
    timeout_seconds: float | None = Field(default=None, ge=0.5, le=15.0)
    queue_if_offline: bool = False


class SandboxVerifyReq(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: Literal["snippet_verify", "readonly_unittest"]
    language: Literal["python"] = "python"
    code: str = Field(min_length=1, max_length=128_000)
    test_cases: list[CodeTestCaseIn] = Field(default_factory=list, max_length=20)
    read_only_files: dict[str, str] | None = None
    timeout_seconds: float | None = Field(default=None, ge=0.5, le=15.0)
    stdin: str | None = Field(default=None, max_length=16_000)
    queue_if_offline: bool = False


def _is_coding_question(eq: Any) -> bool:
    snap = getattr(eq, "frozen_snapshot", None) or getattr(eq, "creation_snapshot", None) or {}
    q = getattr(eq, "question", None)
    fmt = snap.get("answer_format") or snap.get("qtype") or (getattr(q, "qtype", "") if q is not None else "")
    return fmt in ("code", "coding")


def _validate_read_only_files(files: dict[str, str] | None) -> str | None:
    if not files:
        return None
    if len(files) > 16:
        return "Too many read_only_files (max 16)"
    for rel_path in files:
        if not rel_path or "\x00" in rel_path or "\\" in rel_path or rel_path.startswith("/"):
            return f"Invalid read-only file path: {rel_path!r}"
        parts = PurePosixPath(rel_path).parts
        if not parts or any(p in ("", ".", "..") or ":" in p for p in parts):
            return f"Path traversal rejected: {rel_path!r}"
    return None


def _device_required_response(message: str) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={
            "ok": False,
            "code": "DEVICE_REQUIRED",
            "device_required": True,
            "server_exec": False,
            "message": message,
            "ui_navigate": "/settings?tab=devices",
        },
    )


def _device_offline_response(message: str) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={
            "ok": False,
            "code": "DEVICE_OFFLINE",
            "device_required": True,
            "device_offline": True,
            "queue_supported": True,
            "server_exec": False,
            "message": message,
            "ui_navigate": "/settings?tab=devices",
        },
    )


async def _dispatch_sandbox_verify_task(
    session: AsyncSession,
    *,
    ws: Workspace,
    principal: AuthenticatedPrincipal,
    params: dict[str, Any],
    online: bool,
) -> JSONResponse:
    task = await enqueue_device_task(
        session,
        workspace_id=ws.id,
        account_id=principal.account_id,
        kind=DeviceTaskKind.SANDBOX_VERIFY_CODE,
        params=params,
    )
    await session.commit()
    return JSONResponse(
        status_code=202,
        content={
            "ok": True,
            "dispatched": online,
            "queued": not online,
            "device_offline": not online,
            "status": task.status,
            "task_id": task.id,
            "kind": task.kind,
            "device_id": task.device_id,
            "transport": "device_mailbox",
            "server_exec": False,
        },
    )


@router.get("/sandbox/status")
async def get_sandbox_status(
    ws: Workspace = Depends(get_workspace),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Report server sandbox capabilities without probing local Docker on the server."""
    caps = await resolve_runtime_capabilities(
        session,
        workspace_id=ws.id,
        account_id=principal.account_id,
        is_demo=bool(ws.is_demo),
    )
    device_docker = bool(caps.online_devices and "docker" in caps.device_capabilities)
    return {
        "enabled": False,
        "server_exec": False,
        "device_required": True,
        "paired_devices": list(caps.paired_devices),
        "online_devices": list(caps.online_devices or ()),
        "docker_available": device_docker,
        "transport": "device_mailbox" if caps.paired_devices else "device_required",
        "server_version": None,
        "image": get_settings().sandbox_docker_image,
        "image_available": False,
        "warm_pool_size": 0,
        "pool_ready": 0,
        "security_flags": list(_SANDBOX_SECURITY_FLAGS),
    }


@router.post("/exams/{exam_id}/questions/{order_no}/run-code")
async def run_exam_question_code(
    exam_id: int,
    order_no: int,
    req: RunExamCodeReq,
    ws: Workspace = Depends(get_workspace),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """Validate coding question ownership and dispatch to paired device sandbox via DeviceTask mailbox."""
    exam = (
        await session.execute(select(Exam).where(Exam.id == exam_id, Exam.workspace_id == ws.id))
    ).scalar_one_or_none()
    if exam is None:
        raise HTTPException(status_code=404, detail="exam not found")

    eq = next((q for q in exam.questions if q.order_no == order_no), None)
    if eq is None:
        raise HTTPException(status_code=404, detail="question not found in exam")

    if not _is_coding_question(eq):
        raise HTTPException(
            status_code=400,
            detail="Only coding questions support sandbox code execution",
        )

    caps = await resolve_runtime_capabilities(
        session,
        workspace_id=ws.id,
        account_id=principal.account_id,
        is_demo=bool(ws.is_demo),
    )
    if not caps.paired_devices:
        return _device_required_response(
            "服务端不直接执行用户代码；请先配对并启动本地设备后，在本地 Docker 沙箱中运行。"
        )
    online = bool(caps.online_devices)
    if not online and not req.queue_if_offline:
        return _device_offline_response(
            "已配对的本地设备当前离线，可启动本地守护进程（interviewbuddy daemon start）或勾选「离线排队」等待上线后执行。"
        )
    params = {
        "purpose": "coding_question",
        "language": req.language,
        "code": req.code,
        "test_cases": [tc.model_dump(mode="json") for tc in (req.test_cases or ())],
        "timeout_seconds": req.timeout_seconds,
        "stdin": req.stdin,
        "exam_id": exam_id,
        "order_no": order_no,
    }
    return await _dispatch_sandbox_verify_task(
        session, ws=ws, principal=principal, params=params, online=online
    )


@router.post("/sandbox/verify")
async def verify_code_sandbox(
    req: SandboxVerifyReq,
    ws: Workspace = Depends(get_workspace),
    principal: AuthenticatedPrincipal = Depends(require_auth),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """Validate path safety and enforce DEVICE_REQUIRED boundary on server sandbox verification."""
    block_reason = _validate_read_only_files(req.read_only_files)
    if block_reason is not None:
        return JSONResponse(
            status_code=400,
            content={
                "ok": False,
                "status": "security_blocked",
                "stderr": block_reason,
                "cleaned_up": True,
                "passed_count": 0,
                "total_count": len(req.test_cases),
                "test_results": [],
                "docker_args_audit": list(_SANDBOX_SECURITY_FLAGS),
            },
        )

    caps = await resolve_runtime_capabilities(
        session,
        workspace_id=ws.id,
        account_id=principal.account_id,
        is_demo=bool(ws.is_demo),
    )
    if not caps.paired_devices:
        return _device_required_response(
            "服务端不运行 Docker 代码沙箱；请配对并保持本地设备在线后在本地沙箱运行。"
        )
    online = bool(caps.online_devices)
    if not online and not req.queue_if_offline:
        return _device_offline_response(
            "已配对的本地设备当前离线，可启动本地守护进程（interviewbuddy daemon start）或勾选「离线排队」等待上线后执行验证。"
        )
    params = {
        "purpose": req.purpose,
        "language": req.language,
        "code": req.code,
        "test_cases": [tc.model_dump(mode="json") for tc in req.test_cases],
        "read_only_files": req.read_only_files,
        "timeout_seconds": req.timeout_seconds,
        "stdin": req.stdin,
    }
    return await _dispatch_sandbox_verify_task(
        session, ws=ws, principal=principal, params=params, online=online
    )
