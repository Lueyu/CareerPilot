"""Sandbox configuration, test-case, execution request, and audit result schemas."""
from __future__ import annotations

import os
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SandboxConfig(BaseModel):
    """Docker sandbox & warm-pool boundary configuration."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    image: str = "python:3.12-slim"
    memory_limit: str = "128m"
    cpus: str = "0.5"
    pids_limit: int = 32
    timeout_seconds: float = 5.0
    tmpfs_size: str = "16m"
    warm_pool_size: int = 2
    max_concurrent_containers: int = 2
    max_code_chars: int = 32_000
    max_readonly_files: int = 20
    max_readonly_total_bytes: int = 256_000
    max_output_bytes: int = 16_384
    wsl_distro: str = "Ubuntu"

    @field_validator("pids_limit")
    @classmethod
    def _clamp_pids(cls, value: int) -> int:
        return max(8, min(128, int(value)))

    @field_validator("timeout_seconds")
    @classmethod
    def _clamp_timeout(cls, value: float) -> float:
        return max(0.5, min(15.0, float(value)))

    @field_validator("warm_pool_size")
    @classmethod
    def _clamp_warm_pool(cls, value: int) -> int:
        return max(0, min(4, int(value)))

    @field_validator("max_concurrent_containers")
    @classmethod
    def _clamp_concurrent(cls, value: int) -> int:
        return max(1, min(4, int(value)))

    @field_validator("max_code_chars")
    @classmethod
    def _clamp_code_chars(cls, value: int) -> int:
        return max(256, min(128_000, int(value)))

    @field_validator("max_readonly_files")
    @classmethod
    def _clamp_readonly_files(cls, value: int) -> int:
        return max(1, min(50, int(value)))

    @field_validator("max_readonly_total_bytes")
    @classmethod
    def _clamp_readonly_bytes(cls, value: int) -> int:
        return max(1024, min(1_048_576, int(value)))

    @field_validator("max_output_bytes")
    @classmethod
    def _clamp_output_bytes(cls, value: int) -> int:
        return max(512, min(131_072, int(value)))

    @classmethod
    def from_settings(cls, settings: Any = None) -> SandboxConfig:
        """Build SandboxConfig from an optional settings-like object or defaults."""
        if settings is None:
            return cls(wsl_distro=os.environ.get("SANDBOX_WSL_DISTRO", "Ubuntu"))
        return cls(
            enabled=bool(getattr(settings, "sandbox_enabled", False)),
            image=str(getattr(settings, "sandbox_docker_image", "python:3.12-slim") or "python:3.12-slim"),
            memory_limit=str(getattr(settings, "sandbox_memory_limit", "128m") or "128m"),
            cpus=str(getattr(settings, "sandbox_cpus", "0.5") or "0.5"),
            pids_limit=int(getattr(settings, "sandbox_pids_limit", 32)),
            timeout_seconds=float(getattr(settings, "sandbox_timeout_seconds", 5.0)),
            tmpfs_size=str(getattr(settings, "sandbox_tmpfs_size", "16m") or "16m"),
            warm_pool_size=int(getattr(settings, "sandbox_warm_pool_size", 2)),
            max_concurrent_containers=int(getattr(settings, "sandbox_max_concurrent", 2)),
            max_code_chars=int(getattr(settings, "sandbox_max_code_chars", 32_000)),
            max_readonly_files=int(getattr(settings, "sandbox_max_readonly_files", 20)),
            max_readonly_total_bytes=int(getattr(settings, "sandbox_max_readonly_total_bytes", 256_000)),
            max_output_bytes=int(getattr(settings, "sandbox_max_output_bytes", 16_384)),
            wsl_distro=str(
                getattr(settings, "sandbox_wsl_distro", None)
                or os.environ.get("SANDBOX_WSL_DISTRO")
                or "Ubuntu"
            ),
        )


class CodeTestCase(BaseModel):
    """Single coding question or snippet verification test case."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(default="case", min_length=1, max_length=120)
    input_code: str = Field(default="", max_length=8_000)
    stdin: str = Field(default="", max_length=8_000)
    expected_stdout: str | None = Field(default=None, max_length=8_000)
    assert_expr: str | None = Field(default=None, max_length=4_000)


SandboxPurpose = Literal["coding_question", "snippet_verify", "readonly_unittest"]
SandboxStatus = Literal[
    "passed",
    "failed",
    "timeout",
    "resource_exceeded",
    "security_blocked",
    "unavailable",
    "error",
]


class SandboxExecRequest(BaseModel):
    """Sandbox execution specification (strictly networkless, optional /repo:ro mount)."""

    model_config = ConfigDict(extra="forbid")

    purpose: SandboxPurpose = "coding_question"
    language: Literal["python"] = "python"
    code: str = ""
    test_cases: list[CodeTestCase] = Field(default_factory=list, max_length=20)
    read_only_files: dict[str, str] | None = None
    repo_dir: str | None = None
    command: list[str] | None = None
    timeout_seconds: float | None = Field(default=None, ge=0.5, le=15.0)
    stdin: str | None = Field(default=None, max_length=16_000)


class SandboxExecResult(BaseModel):
    """Structured sandbox execution result and Docker CLI audit metadata."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    status: SandboxStatus
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration_ms: float = 0.0
    acquire_ms: float = 0.0
    exec_mode: Literal["cold", "warm_pool"] = "cold"
    container_name: str | None = None
    cleaned_up: bool = True
    passed_count: int = 0
    total_count: int = 0
    test_results: list[dict[str, Any]] = Field(default_factory=list)
    docker_args_audit: list[str] = Field(default_factory=list)


__all__ = [
    "CodeTestCase",
    "SandboxConfig",
    "SandboxExecRequest",
    "SandboxExecResult",
    "SandboxPurpose",
    "SandboxStatus",
]
