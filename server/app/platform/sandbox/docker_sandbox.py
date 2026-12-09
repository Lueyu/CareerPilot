"""Docker Ephemeral Sandbox 实现（R2）：强制安全隔离、并发有界、超时强杀与零泄漏回收。"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from app.platform.sandbox.docker_cli import (
    RUNNER_SOURCE,
    _decode_output,
    _truncate_str,
    build_runner_script,
    build_security_flags,
    check_image,
    docker_cmd,
    force_kill_and_remove,
    force_remove_container,
    probe_docker_daemon,
    reap_labeled_containers,
    run_subproc,
    to_mount_path,
)
from app.platform.sandbox.types import SandboxConfig, SandboxExecRequest, SandboxExecResult

_TEXT_EXTENSIONS = frozenset({
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".java",
    ".go", ".rs", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php",
    ".swift", ".kt", ".kts", ".scala", ".sh", ".ps1", ".sql", ".proto",
    ".graphql", ".vue", ".svelte", ".html", ".css", ".scss", ".md", ".rst",
    ".toml", ".yaml", ".yml", ".json", ".ini", ".cfg", ".xml", ".gradle",
})
_SKIP_PARTS = frozenset({
    ".git", ".venv", "venv", "node_modules", "vendor", "dist", "build", ".next",
    "__pycache__", ".idea", ".vscode", ".ssh", ".aws", ".azure", "credentials",
    "secrets", "personal", "attachments", "exports", "backups", "data", "datasets",
    "logs", ".tmp", ".codex", ".agents",
})
_SKIP_NAMES = frozenset({
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock",
    "id_rsa", "id_ed25519", ".npmrc", ".pypirc", ".netrc",
})
_SECRET_NAME_RE = re.compile(r"(^|[._-])(secrets?|credentials?|tokens?|passwords?)([._-]|$)", re.I)

_DAEMON_UNAVAILABLE_RE = re.compile(
    r"(cannot connect to the docker daemon|is the docker daemon running|npipe://|connection refused|"
    r"no such file or directory|the system cannot find the file specified|error during connect)",
    re.I,
)
_RESOURCE_EXCEEDED_RE = re.compile(
    r"(memoryerror|blockingioerror|resource temporarily unavailable|can't start new thread|"
    r"cannot allocate memory|killed)",
    re.I,
)
_RESERVED_WORK_FILES = frozenset({"runner.py", "payload.json"})


def is_safe_source_path(path: str) -> bool:
    """Pure path-safety check matching app.domains.project.sources.is_safe_source_path without DB imports."""
    if not isinstance(path, str) or not path or len(path) > 512 or path.endswith("/"):
        return False
    if "\\" in path or any(ord(c) < 32 for c in path) or ":" in path or path.startswith("/"):
        return False
    parts = path.split("/")
    if any(p in ("", ".", "..") or p.casefold() in _SKIP_PARTS for p in parts):
        return False
    name = parts[-1].casefold()
    if name.startswith(".env") or name in _SKIP_NAMES or _SECRET_NAME_RE.search(name):
        return False
    return PurePosixPath(name).suffix in _TEXT_EXTENSIONS or name in {
        "readme", "dockerfile", "makefile", "cmakelists.txt", "containerfile",
    }


class DockerSandbox:
    """受控 Docker 一次性容器沙箱（无网络、只读根文件系统、有界资源与零泄漏回收）。"""

    def __init__(self, config: SandboxConfig | None = None) -> None:
        self.config = config or SandboxConfig.from_settings()
        self._semaphore = asyncio.Semaphore(max(1, min(4, self.config.max_concurrent_containers)))
        self._backend: str | None = None  # "native" | "wsl" | "unavailable"
        self._last_probe: dict[str, Any] | None = None

    @property
    def is_available(self) -> bool:
        return self._backend in ("native", "wsl")

    @property
    def backend_mode(self) -> str | None:
        return self._backend

    def security_flags(self) -> list[str]:
        return build_security_flags(self.config)

    def docker_cmd(self, *args: str, backend: str | None = None) -> list[str]:
        return docker_cmd(self.config, backend or self._backend, *args)

    async def _run_subproc(
        self,
        cmd: list[str],
        *,
        stdin_bytes: bytes | None = None,
        timeout: float = 5.0,
    ) -> tuple[int, str, str]:
        return await run_subproc(cmd, stdin_bytes=stdin_bytes, timeout=timeout)

    async def probe(self) -> dict[str, Any]:
        """探测 Docker daemon 是否可用（Windows 上优先原生 docker，不可达时探测 WSL2 Docker）。"""
        backend, res = await probe_docker_daemon(self.config, runner=self._run_subproc)
        self._backend = backend
        self._last_probe = res
        return res

    async def _check_image(self, backend: str) -> bool:
        return await check_image(self.config, backend, runner=self._run_subproc)

    def validate_request(self, req: SandboxExecRequest) -> str | None:
        """校验代码长度与只读文件数量/体积/路径安全性。返回 None 表示合法，否则返回拦截原因。"""
        if req.language != "python":
            return f"Unsupported language: {req.language}"
        if req.purpose not in ("coding_question", "snippet_verify", "readonly_unittest"):
            return f"Disallowed sandbox purpose: {req.purpose}"
        if len(req.code) > self.config.max_code_chars:
            return f"Code length {len(req.code)} exceeds limit {self.config.max_code_chars}"
        if len(req.test_cases) > 20:
            return f"Test case count {len(req.test_cases)} exceeds limit 20"
        if req.read_only_files is not None:
            if len(req.read_only_files) > self.config.max_readonly_files:
                return f"read_only_files count {len(req.read_only_files)} exceeds limit {self.config.max_readonly_files}"
            total_bytes = 0
            for rel_path, content in req.read_only_files.items():
                if not isinstance(rel_path, str) or not isinstance(content, str):
                    return "Invalid read_only_files entry type"
                if rel_path in _RESERVED_WORK_FILES or not is_safe_source_path(rel_path):
                    return f"Unsafe read_only_files path blocked: {rel_path!r}"
                total_bytes += len(content.encode("utf-8", errors="replace"))
                if total_bytes > self.config.max_readonly_total_bytes:
                    return f"read_only_files total bytes exceeds limit {self.config.max_readonly_total_bytes}"
        return None

    async def _to_mount_path(self, host_dir: str) -> str:
        return await to_mount_path(self.config, self._backend, host_dir, runner=self._run_subproc)

    async def force_kill_and_remove(self, container_name: str) -> bool:
        """强杀并删除容器，忽略已不存在错误。"""
        return await force_kill_and_remove(
            self.config, self._backend, container_name, runner=self._run_subproc
        )

    async def force_remove_container(self, container_name: str) -> bool:
        """强制删除容器（用于正常结束或异常清理）。"""
        return await force_remove_container(
            self.config, self._backend, container_name, runner=self._run_subproc
        )

    async def reap_labeled_containers(self, *, name_prefix: str | None = None) -> int:
        """清理所有带有 interviewbuddy.sandbox=true 标签的残留容器。"""
        if not self.is_available:
            probe = await self.probe()
            if not probe["docker_available"]:
                return 0
        return await reap_labeled_containers(
            self.config, self._backend, name_prefix=name_prefix, runner=self._run_subproc
        )

    def _parse_runner_output(
        self,
        *,
        rc: int,
        stdout: str,
        stderr: str,
        duration_ms: float,
        acquire_ms: float,
        exec_mode: str,
        container_name: str,
        cleaned_up: bool,
        docker_args_audit: list[str],
    ) -> SandboxExecResult:
        marker = "__CP_SANDBOX_JSON__:"
        envelope: dict[str, Any] | None = None
        kept_lines: list[str] = []
        for line in stdout.splitlines():
            if line.startswith(marker):
                try:
                    envelope = json.loads(line[len(marker):])
                    continue
                except Exception:
                    pass
            kept_lines.append(line)
        clean_stdout = "\n".join(kept_lines).strip()

        if envelope is not None:
            env_out = str(envelope.get("stdout") or "")
            env_err = str(envelope.get("stderr") or "")
            combined_out = _truncate_str(env_out or clean_stdout, self.config.max_output_bytes)
            combined_err = _truncate_str(env_err or stderr, self.config.max_output_bytes)
            resource_exceeded = bool(envelope.get("resource_exceeded")) or rc == 137 or bool(
                _RESOURCE_EXCEEDED_RE.search(combined_err + "\n" + stderr)
            )
            if resource_exceeded:
                status, ok = "resource_exceeded", False
            elif envelope.get("ok"):
                status, ok = "passed", True
            else:
                status, ok = "failed", False
            return SandboxExecResult(
                ok=ok,
                status=status,
                exit_code=envelope.get("exit_code", rc),
                stdout=combined_out,
                stderr=combined_err,
                duration_ms=round(duration_ms, 2),
                acquire_ms=round(acquire_ms, 2),
                exec_mode=exec_mode,  # type: ignore[arg-type]
                container_name=container_name,
                cleaned_up=cleaned_up,
                passed_count=int(envelope.get("passed_count") or 0),
                total_count=int(envelope.get("total_count") or 0),
                test_results=list(envelope.get("test_results") or []),
                docker_args_audit=docker_args_audit,
            )

        combined_err = _truncate_str(stderr or clean_stdout, self.config.max_output_bytes)
        if _DAEMON_UNAVAILABLE_RE.search(combined_err):
            self._backend = "unavailable"
            status = "unavailable"
        elif rc == 137 or _RESOURCE_EXCEEDED_RE.search(combined_err):
            status = "resource_exceeded"
        else:
            status = "error" if rc != 0 else "failed"
        return SandboxExecResult(
            ok=False,
            status=status,  # type: ignore[arg-type]
            exit_code=rc,
            stdout=_truncate_str(clean_stdout, self.config.max_output_bytes),
            stderr=combined_err,
            duration_ms=round(duration_ms, 2),
            acquire_ms=round(acquire_ms, 2),
            exec_mode=exec_mode,  # type: ignore[arg-type]
            container_name=container_name,
            cleaned_up=cleaned_up,
            docker_args_audit=docker_args_audit,
        )

    async def execute_cold(self, req: SandboxExecRequest) -> SandboxExecResult:
        """冷启动执行：校验 Docker 可用性，挂载只读工作目录，运行并确保零残留销毁。"""
        block_reason = self.validate_request(req)
        sec_flags = self.security_flags()
        if block_reason is not None:
            return SandboxExecResult(
                ok=False,
                status="security_blocked",
                stderr=block_reason,
                cleaned_up=True,
                docker_args_audit=sec_flags,
            )

        probe_info = await self.probe()
        if not probe_info["docker_available"]:
            return SandboxExecResult(
                ok=False,
                status="unavailable",
                stderr=str(probe_info.get("error") or "Docker daemon unavailable"),
                cleaned_up=True,
                docker_args_audit=sec_flags,
            )

        effective_timeout = max(
            0.5,
            min(15.0, req.timeout_seconds if req.timeout_seconds is not None else self.config.timeout_seconds),
        )
        cname = f"cp-sandbox-cold-{uuid4().hex[:12]}"
        tmp_dir = tempfile.mkdtemp(prefix="cp_sbx_")
        docker_args: list[str] = []
        t0 = time.perf_counter()

        try:
            work_root = Path(tmp_dir)
            (work_root / "runner.py").write_text(build_runner_script(), encoding="utf-8")
            payload_obj = {
                "code": req.code,
                "test_cases": [tc.model_dump() for tc in req.test_cases],
                "stdin": req.stdin or "",
                "has_readonly_files": bool(req.read_only_files),
                "max_output_bytes": self.config.max_output_bytes,
            }
            (work_root / "payload.json").write_text(json.dumps(payload_obj, ensure_ascii=False), encoding="utf-8")
            if req.read_only_files:
                files_root = work_root / "files"
                files_root.mkdir(parents=True, exist_ok=True)
                for rel_path, content in req.read_only_files.items():
                    target = files_root / rel_path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf-8")

            try:
                os.chmod(tmp_dir, 0o755)
                for root_p, dirs, files in os.walk(tmp_dir):
                    for d in dirs:
                        os.chmod(os.path.join(root_p, d), 0o755)
                    for fn in files:
                        os.chmod(os.path.join(root_p, fn), 0o644)
            except OSError:
                pass

            mount_src = await self._to_mount_path(tmp_dir)
            docker_args = [
                "run", "--rm", "--name", cname, *sec_flags,
                "-v", f"{mount_src}:/work:ro",
                self.config.image, "python", "-I", "/work/runner.py",
            ]
            cmd = self.docker_cmd(*docker_args)

            async with self._semaphore:
                exec_t0 = time.perf_counter()
                acquire_ms = (exec_t0 - t0) * 1000.0
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                try:
                    async with asyncio.timeout(effective_timeout):
                        out_b, err_b = await proc.communicate()
                    rc = int(proc.returncode or 0)
                    duration_ms = (time.perf_counter() - exec_t0) * 1000.0
                    cleaned_up = await self.force_remove_container(cname)
                    return self._parse_runner_output(
                        rc=rc,
                        stdout=_decode_output(out_b),
                        stderr=_decode_output(err_b),
                        duration_ms=duration_ms,
                        acquire_ms=acquire_ms,
                        exec_mode="cold",
                        container_name=cname,
                        cleaned_up=cleaned_up,
                        docker_args_audit=docker_args,
                    )
                except (TimeoutError, asyncio.TimeoutError, asyncio.CancelledError) as exc:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=2.0)
                    except Exception:
                        pass
                    cleaned_up = await self.force_kill_and_remove(cname)
                    duration_ms = (time.perf_counter() - exec_t0) * 1000.0
                    if isinstance(exc, asyncio.CancelledError):
                        raise
                    return SandboxExecResult(
                        ok=False,
                        status="timeout",
                        exit_code=None,
                        stdout="",
                        stderr=f"Execution timed out after {effective_timeout:.2f}s",
                        duration_ms=round(duration_ms, 2),
                        acquire_ms=round(acquire_ms, 2),
                        exec_mode="cold",
                        container_name=cname,
                        cleaned_up=cleaned_up,
                        total_count=len(req.test_cases),
                        docker_args_audit=docker_args,
                    )
        finally:
            await self.force_remove_container(cname)
            shutil.rmtree(tmp_dir, ignore_errors=True)


__all__ = [
    "RUNNER_SOURCE",
    "DockerSandbox",
    "_decode_output",
    "_truncate_str",
    "build_runner_script",
    "is_safe_source_path",
]
