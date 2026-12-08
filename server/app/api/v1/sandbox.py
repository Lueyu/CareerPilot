"""受控代码执行沙箱 API 路由（R2）：状态探针、面试编码题跑用例与受限片段/只读单测验真。"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace
from app.config import get_settings
from app.db import get_session
from app.domains.assessment.grading.sandbox_runner import (
    is_coding_question,
    run_code_for_question,
)
from app.models import Exam, Workspace
from app.platform.sandbox import (
    CodeTestCase,
    DockerSandbox,
    SandboxConfig,
    SandboxExecRequest,
    get_warm_pool,
)
from app.platform.sandbox import warm_pool as warm_pool_mod

router = APIRouter()


class RunExamCodeReq(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64_000)
    language: Literal["python"] = "python"
    stdin: str | None = Field(default=None, max_length=16_000)
    test_cases: list[CodeTestCase] | None = Field(default=None, max_length=20)
    timeout_seconds: float | None = Field(default=None, ge=0.5, le=15.0)


class SandboxVerifyReq(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: Literal["snippet_verify", "readonly_unittest"]
    language: Literal["python"] = "python"
    code: str = Field(min_length=1, max_length=128_000)
    test_cases: list[CodeTestCase] = Field(default_factory=list, max_length=20)
    read_only_files: dict[str, str] | None = None
    timeout_seconds: float | None = Field(default=None, ge=0.5, le=15.0)
    stdin: str | None = Field(default=None, max_length=16_000)


@router.get("/sandbox/status")
async def get_sandbox_status(
    ws: Workspace = Depends(get_workspace),
) -> dict[str, Any]:
    """返回沙箱启用状态、Docker 连通性、预热池就绪数与安全参数审计列表。"""
    _ = ws
    cfg = SandboxConfig.from_settings(get_settings())
    sandbox = DockerSandbox(cfg)
    probe = await sandbox.probe()
    active_pool = warm_pool_mod._WARM_POOL
    pool_ready = active_pool.ready_count if active_pool is not None and not active_pool._closed else 0
    return {
        "enabled": cfg.enabled,
        "docker_available": bool(probe.get("docker_available")),
        "transport": probe.get("transport", "unavailable"),
        "server_version": probe.get("server_version"),
        "image": cfg.image,
        "image_available": bool(probe.get("image_available")),
        "warm_pool_size": cfg.warm_pool_size,
        "pool_ready": pool_ready,
        "security_flags": sandbox.security_flags(),
    }


@router.post("/exams/{exam_id}/questions/{order_no}/run-code")
async def run_exam_question_code(
    exam_id: int,
    order_no: int,
    req: RunExamCodeReq,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
) -> Any:
    """针对当前工作空间考试中的编码题执行受控沙箱代码与测试用例。"""
    exam = (
        await session.execute(
            select(Exam).where(Exam.id == exam_id, Exam.workspace_id == ws.id)
        )
    ).scalar_one_or_none()
    if exam is None:
        raise HTTPException(status_code=404, detail="exam not found")

    eq = next((q for q in exam.questions if q.order_no == order_no), None)
    if eq is None:
        raise HTTPException(status_code=404, detail="question not found in exam")

    if not is_coding_question(eq):
        raise HTTPException(
            status_code=400,
            detail="Only coding questions support sandbox code execution",
        )

    result = await run_code_for_question(
        eq,
        code=req.code,
        language=req.language,
        stdin=req.stdin,
        test_cases=req.test_cases,
        timeout_seconds=req.timeout_seconds,
    )
    if result.get("status") == "security_blocked":
        return JSONResponse(status_code=400, content=result)
    return result


@router.post("/sandbox/verify")
async def verify_code_sandbox(
    req: SandboxVerifyReq,
    ws: Workspace = Depends(get_workspace),
) -> Any:
    """受限代码片段验真或只读单元测试核验（严格限定 snippet_verify / readonly_unittest）。"""
    _ = ws
    cfg = SandboxConfig.from_settings(get_settings())
    sandbox = DockerSandbox(cfg)
    exec_req = SandboxExecRequest(
        purpose=req.purpose,
        language=req.language,
        code=req.code,
        test_cases=req.test_cases,
        read_only_files=req.read_only_files,
        timeout_seconds=req.timeout_seconds,
        stdin=req.stdin,
    )
    block_reason = sandbox.validate_request(exec_req)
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
                "docker_args_audit": sandbox.security_flags(),
            },
        )

    if not cfg.enabled:
        return {
            "ok": False,
            "status": "unavailable",
            "exit_code": None,
            "stdout": "",
            "stderr": "Sandbox execution is disabled",
            "duration_ms": 0.0,
            "acquire_ms": 0.0,
            "exec_mode": "cold",
            "container_name": None,
            "cleaned_up": True,
            "passed_count": 0,
            "total_count": len(req.test_cases),
            "test_results": [],
            "docker_args_audit": sandbox.security_flags(),
        }

    pool = get_warm_pool(cfg)
    result = await pool.execute_warm(exec_req)
    payload = result.model_dump()
    if result.status == "security_blocked":
        return JSONResponse(status_code=400, content=payload)
    return payload
