"""编码题沙箱执行与评测辅助层（R2）。"""
from __future__ import annotations

from typing import Any, Literal

from app.domains.assessment.exams.schemas import answer_format
from app.platform.sandbox import (
    CodeTestCase,
    DockerWarmPool,
    SandboxConfig,
    SandboxExecRequest,
    get_warm_pool,
)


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


async def run_code_for_question(
    eq: Any,
    *,
    code: str,
    language: Literal["python"] = "python",
    stdin: str | None = None,
    test_cases: list[CodeTestCase] | None = None,
    timeout_seconds: float | None = None,
    pool: DockerWarmPool | None = None,
    config: SandboxConfig | None = None,
) -> dict[str, Any]:
    """为考试编码题在受控 Docker 沙箱中运行代码与测试用例。"""
    if not is_coding_question(eq):
        raise ValueError("Question is not a coding question")

    cfg = config or SandboxConfig.from_settings()
    if pool is None and not cfg.enabled:
        return {
            "ok": False,
            "status": "unavailable",
            "sandbox_status": "unavailable",
            "has_test_cases": False,
            "exit_code": None,
            "stdout": "",
            "stderr": "Sandbox execution is disabled",
            "duration_ms": 0.0,
            "acquire_ms": 0.0,
            "exec_mode": "cold",
            "cleaned_up": True,
            "passed_count": 0,
            "total_count": 0,
            "test_results": [],
        }

    stored_cases = extract_question_test_cases(eq)
    if test_cases:
        effective_cases = _coerce_test_cases(test_cases)
    elif stored_cases:
        effective_cases = stored_cases
    elif stdin is not None:
        effective_cases = [CodeTestCase(name="stdin_run", stdin=stdin)]
    else:
        effective_cases = []

    req = SandboxExecRequest(
        purpose="coding_question",
        language=language,
        code=code,
        test_cases=effective_cases,
        timeout_seconds=timeout_seconds,
        stdin=stdin,
    )
    active_pool = pool or get_warm_pool(cfg)
    result = await active_pool.execute_warm(req)

    if result.status == "unavailable":
        status = "unavailable"
    elif not effective_cases and result.status == "passed":
        status = "no_test_cases"
    else:
        status = result.status

    return {
        "ok": result.ok,
        "status": status,
        "sandbox_status": result.status,
        "has_test_cases": bool(effective_cases),
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "duration_ms": result.duration_ms,
        "acquire_ms": result.acquire_ms,
        "exec_mode": result.exec_mode,
        "cleaned_up": result.cleaned_up,
        "passed_count": result.passed_count,
        "total_count": result.total_count,
        "test_results": result.test_results,
    }


async def run_code_for_claim(
    claim_payload: dict[str, Any],
    *,
    code: str,
    timeout_seconds: float | None = None,
    pool: DockerWarmPool | None = None,
    config: SandboxConfig | None = None,
) -> dict[str, Any] | None:
    """为测评 Worker 异步判分生成只读沙箱执行证据；无测试用例或 Docker 不可达时返回 None（fail-open）。"""
    cases = _coerce_test_cases(claim_payload.get("test_cases") or [])
    if not cases:
        return None
    cfg = config or SandboxConfig.from_settings()
    if pool is None and not cfg.enabled:
        return None

    req = SandboxExecRequest(
        purpose="coding_question",
        language="python",
        code=code,
        test_cases=cases,
        timeout_seconds=timeout_seconds,
    )
    active_pool = pool or get_warm_pool(cfg)
    result = await active_pool.execute_warm(req)
    if result.status == "unavailable":
        return None

    return {
        "ok": result.ok,
        "status": result.status,
        "passed_count": result.passed_count,
        "total_count": result.total_count,
        "duration_ms": result.duration_ms,
        "acquire_ms": result.acquire_ms,
        "exec_mode": result.exec_mode,
        "exit_code": result.exit_code,
        "cleaned_up": result.cleaned_up,
        "test_results": result.test_results,
        "stderr_excerpt": (result.stderr or "")[:500],
    }
