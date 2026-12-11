"""独立持久化统一后台 Worker（`python -m app.entrypoints.workers.project_worker`）。

负责在单一受监管进程内调度测评打分 Outbox/队列、学习笔记后台生成与项目深度分析阶段 DAG。
"""
from app.entrypoints import personal_startup as _personal_startup  # noqa: F401
from app.db import SessionLocal
from app.entrypoints.workers.project_worker.dispatchers import (
    _repair_diagnostic,
    affected_paths,
    context_for,
    execute_claim,
)
from app.entrypoints.workers.project_worker.lifecycle import (
    _CURRENT_STOP_EVENT,
    reconcile,
    worker_heartbeat,
    worker_presence,
)
from app.entrypoints.workers.project_worker.loop import main, serve
from app.models import AnalysisStep, Project, ProjectAnalysis
from app.domains.project.sources import _ensure_codekit

_ensure_codekit()
import codekit.autopilot as analysis  # noqa: E402
from app.domains.project import jobs
from app.domains.project.runtime_cfg import runtime_config
from app.domains.project.candidates import publish_candidates
from app.domains.project.run_compatibility import assert_compatible
from app.platform.runtime.recovery_control import require_normal

__all__ = [
    "AnalysisStep",
    "Project",
    "ProjectAnalysis",
    "SessionLocal",
    "_CURRENT_STOP_EVENT",
    "_repair_diagnostic",
    "affected_paths",
    "analysis",
    "assert_compatible",
    "context_for",
    "execute_claim",
    "jobs",
    "main",
    "publish_candidates",
    "reconcile",
    "require_normal",
    "runtime_config",
    "serve",
    "worker_heartbeat",
    "worker_presence",
]
