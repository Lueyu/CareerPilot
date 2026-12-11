"""编码题沙箱契约与 fail-closed 评测适配层（服务端不运行 Docker，统一委派配对设备执行）。"""
from __future__ import annotations

import inspect
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domains.assessment.exams.schemas import answer_format


class CodeTestCase(BaseModel):
    """单个编程题 / 代码片段测试用例。"""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(default="case", min_length=1, max_length=120)
    input_code: str = Field(default="", max_length=8_000)
    stdin: str = Field(default="", max_length=8_000)
    expected_stdout: str | None = Field(default=None, max_length=8_000)
    assert_expr: str | None = Field(default=None, max_length=4_000)


SandboxExecutor = Callable[[dict[str, Any]], Awaitable[Any] | Any]


def _coerce_test_cases(raw_cases: Any) -> list[CodeTestCase]:
    if not isinstance(raw_cases, list):
        return []
    cases: list[CodeTestCase] = []
    for idx, item in enumerate(raw_cases[:20]):
        if isinstance(item, CodeTestCase):
            cases.append(item)
            continue
        if isinstance(item, dict):
            try:
                data = dict(item)
                data.setdefault("name", f"case_{idx + 1}")
                cases.append(CodeTestCase.model_validate(data))
            except Exception:
                continue
        elif hasattr(item, "model_dump"):
            try:
                cases.append(CodeTestCase.model_validate(item.model_dump()))
            except Exception:
                continue
    return cases


def is_coding_question(eq: Any) -> bool:
    """判定 ExamQuestion 是否为编码题（同时兼容 frozen_snapshot / creation_snapshot / answer_format）。"""
    snap = getattr(eq, "frozen_snapshot", None) or getattr(eq, "creation_snapshot", None) or {}
    q = getattr(eq, "question", None)
    fmt = snap.get("answer_format") or snap.get("qtype") or (answer_format(q) if q is not None else "")
    return fmt in ("code", "coding")


def extract_question_test_cases(eq: Any) -> list[CodeTestCase]:
    """从冻结/创建快照或题目 generation_meta 中提取有界测试用例（<=20）。"""
    snap = getattr(eq, "frozen_snapshot", None) or getattr(eq, "creation_snapshot", None) or {}
    q = getattr(eq, "question", None)
    gen_meta = (getattr(q, "generation_meta", None) or {}) if q is not None else {}
    raw_cases = snap.get("test_cases") or gen_meta.get("test_cases") or []
    return _coerce_test_cases(raw_cases)


def _field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


async def _invoke_executor(executor: SandboxExecutor, payload: dict[str, Any]) -> Any:
    out = executor(payload)
    if inspect.isawaitable(out):
        return await out
    return out


async def run_code_for_question(
    eq: Any,
    *,
    code: str,
    language: Literal["python"] = "python",
    stdin: str | None = None,
    test_cases: list[CodeTestCase] | None = None,
    timeout_seconds: float | None = None,
    executor: SandboxExecutor | None = None,
) -> dict[str, Any]:
    """为考试编码题验证代码；服务端永不直接跑 Docker，未注入设备执行器时 fail-closed 返回 unavailable。"""
    if not is_coding_question(eq):
        raise ValueError("Question is not a coding question")

    stored_cases = extract_question_test_cases(eq)
    if test_cases:
        effective_cases = _coerce_test_cases(test_cases)
    elif stored_cases:
        effective_cases = stored_cases
    elif stdin is not None:
        effective_cases = [CodeTestCase(name="stdin_run", stdin=stdin)]
    else:
        effective_cases = []

    if executor is None:
        return {
            "ok": False,
            "status": "unavailable",
            "sandbox_status": "unavailable",
            "error_code": "DEVICE_REQUIRED",
            "device_required": True,
            "server_exec": False,
            "has_test_cases": bool(effective_cases),
            "exit_code": None,
            "stdout": "",
            "stderr": "Server-side Docker sandbox is disabled; dispatch execution to a paired device.",
            "duration_ms": 0.0,
            "acquire_ms": 0.0,
            "exec_mode": "device",
            "cleaned_up": True,
            "passed_count": 0,
            "total_count": len(effective_cases),
            "test_results": [],
        }

    req_payload = {
        "purpose": "coding_question",
        "language": language,
        "code": code,
        "test_cases": [tc.model_dump() for tc in effective_cases],
        "timeout_seconds": timeout_seconds,
        "stdin": stdin,
        "network": False,
    }
    result = await _invoke_executor(executor, req_payload)
    raw_status = str(_field(result, "status", "unavailable") or "unavailable")
    if raw_status == "unavailable":
        status = "unavailable"
    elif not effective_cases and raw_status == "passed":
        status = "no_test_cases"
    else:
        status = raw_status

    return {
        "ok": bool(_field(result, "ok", False)),
        "status": status,
        "sandbox_status": raw_status,
        "has_test_cases": bool(effective_cases),
        "exit_code": _field(result, "exit_code"),
        "stdout": str(_field(result, "stdout", "") or ""),
        "stderr": str(_field(result, "stderr", "") or ""),
        "duration_ms": float(_field(result, "duration_ms", 0.0) or 0.0),
        "acquire_ms": float(_field(result, "acquire_ms", 0.0) or 0.0),
        "exec_mode": str(_field(result, "exec_mode", "device") or "device"),
        "cleaned_up": bool(_field(result, "cleaned_up", True)),
        "passed_count": int(_field(result, "passed_count", 0) or 0),
        "total_count": int(_field(result, "total_count", len(effective_cases)) or 0),
        "test_results": list(_field(result, "test_results", []) or []),
    }


async def run_code_for_claim(
    claim_payload: dict[str, Any],
    *,
    code: str,
    timeout_seconds: float | None = None,
    executor: SandboxExecutor | None = None,
) -> dict[str, Any] | None:
    """为测评 Worker 异步判分生成只读沙箱执行证据；未配置设备执行器时返回 None（fail-open 回退 Rubric 评分）。"""
    cases = _coerce_test_cases(claim_payload.get("test_cases") or [])
    if not cases or executor is None:
        return None

    req_payload = {
        "purpose": "coding_question",
        "language": "python",
        "code": code,
        "test_cases": [tc.model_dump() for tc in cases],
        "timeout_seconds": timeout_seconds,
        "network": False,
    }
    result = await _invoke_executor(executor, req_payload)
    raw_status = str(_field(result, "status", "unavailable") or "unavailable")
    if raw_status == "unavailable":
        return None

    return {
        "ok": bool(_field(result, "ok", False)),
        "status": raw_status,
        "passed_count": int(_field(result, "passed_count", 0) or 0),
        "total_count": int(_field(result, "total_count", len(cases)) or 0),
        "duration_ms": float(_field(result, "duration_ms", 0.0) or 0.0),
        "acquire_ms": float(_field(result, "acquire_ms", 0.0) or 0.0),
        "exec_mode": str(_field(result, "exec_mode", "device") or "device"),
        "exit_code": _field(result, "exit_code"),
        "cleaned_up": bool(_field(result, "cleaned_up", True)),
        "test_results": list(_field(result, "test_results", []) or []),
        "stderr_excerpt": str(_field(result, "stderr", "") or "")[:500],
    }


__all__ = [
    "CodeTestCase",
    "SandboxExecutor",
    "extract_question_test_cases",
    "is_coding_question",
    "run_code_for_claim",
    "run_code_for_question",
]
