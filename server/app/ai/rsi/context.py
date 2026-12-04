"""Zero-intrusion RSI release & experiment attribution context (ContextVar)."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import subprocess
from typing import Iterator


@dataclass(frozen=True)
class RsiAttribution:
    release_sha: str
    experiment_id: int | None = None
    variant: str | None = None


_RSI_ATTRIBUTION: ContextVar[RsiAttribution | None] = ContextVar("careerpilot_rsi_attribution", default=None)


def _read_release_meta_sha() -> str | None:
    """Inspect RELEASE_META.json beside server/ or install root if present."""
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / "RELEASE_META.json",  # server/RELEASE_META.json
        here.parents[4] / "RELEASE_META.json",  # <repo_or_install>/RELEASE_META.json
    ]
    for path in candidates:
        try:
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                sha = str(data.get("release_sha") or data.get("commit_sha") or "").strip()
                if sha:
                    return sha[:40]
        except Exception:
            continue
    return None


def _git_short_sha() -> str | None:
    try:
        repo_root = Path(__file__).resolve().parents[4]
        out = subprocess.check_output(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=str(repo_root),
            stderr=subprocess.DEVNULL,
            timeout=2.0,
        )
        sha = out.decode("utf-8", errors="ignore").strip()
        if sha:
            return sha[:40]
    except Exception:
        return None
    return None


@lru_cache(maxsize=1)
def get_release_sha() -> str:
    """Resolve current deployment release SHA (env -> RELEASE_META.json -> git HEAD -> dev-local)."""
    env_sha = (os.environ.get("CAREERPILOT_RELEASE_SHA") or "").strip()
    if env_sha:
        return env_sha[:40]
    meta_sha = _read_release_meta_sha()
    if meta_sha:
        return meta_sha
    git_sha = _git_short_sha()
    if git_sha:
        return git_sha
    return "dev-local"


def current_rsi_attribution() -> RsiAttribution:
    """Return active RSI attribution, defaulting to process release_sha with no experiment."""
    bound = _RSI_ATTRIBUTION.get()
    if bound is not None:
        return bound
    return RsiAttribution(release_sha=get_release_sha())


@contextmanager
def bind_rsi_attribution(
    *,
    release_sha: str | None = None,
    experiment_id: int | None = None,
    variant: str | None = None,
) -> Iterator[RsiAttribution]:
    """Bind RSI attribution to the current async execution context."""
    current = current_rsi_attribution()
    resolved = RsiAttribution(
        release_sha=(release_sha or current.release_sha or get_release_sha())[:40],
        experiment_id=experiment_id if experiment_id is not None else current.experiment_id,
        variant=(variant[:16] if variant else current.variant),
    )
    token = _RSI_ATTRIBUTION.set(resolved)
    try:
        yield resolved
    finally:
        _RSI_ATTRIBUTION.reset(token)
