"""Runtime configuration, secret-safe credential discovery, redaction, and HTTP helpers."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import ipaddress
import json
import os
from pathlib import Path
import random
import re
import ssl
import time
import tomllib
from typing import Any
from urllib.parse import urlparse

import httpx

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_RUNS_ROOT = REPO_ROOT / ".agent-runs" / "eval"
DEFAULT_DEV_CASES_PATH = REPO_ROOT / "server" / "acceptance" / "rsi_regression" / "dev" / "cases.jsonl"

_SENSITIVE_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "password",
        "secret",
        "secret_key",
        "cookie",
        "set-cookie",
        "x-api-token",
    }
)

_PRESERVED_INT_ID_KEYS = frozenset({"session_id", "study_session_id", "message_id", "exam_id", "project_id"})

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(bearer\s+)[a-z0-9._\-]{10,}"), r"\1[REDACTED]"),
    (re.compile(r"\b(?:sk|pk|rk|cp)-[a-zA-Z0-9_\-]{12,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"(?i)(postgresql(?:\+asyncpg)?://)[^\s'\"`]+"), r"\1[REDACTED_DSN]"),
    (
        re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?)[^\s'\",;}\]]{8,}"),
        r"\1[REDACTED]",
    ),
    (re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[REDACTED_PHONE]"),
)


def resolve_main_repo_root(repo_root: Path = REPO_ROOT) -> Path:
    """Resolve main checkout root even when invoked from inside a git worktree."""
    dot_git = repo_root / ".git"
    if dot_git.is_file():
        try:
            text = dot_git.read_text(encoding="utf-8").strip()
            if text.startswith("gitdir:"):
                gitdir = Path(text.split(":", 1)[1].strip())
                if not gitdir.is_absolute():
                    gitdir = (repo_root / gitdir).resolve()
                if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
                    return gitdir.parent.parent.parent
        except Exception:
            pass
    return repo_root


def default_personal_path(filename: str) -> Path:
    local = REPO_ROOT / "personal" / filename
    if local.is_file():
        return local
    main_root = resolve_main_repo_root(REPO_ROOT)
    candidate = main_root / "personal" / filename
    if candidate.is_file():
        return candidate
    return local


def _parse_dotenv_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        k = key.strip()
        v = val.strip().strip('"').strip("'")
        if k and v:
            out[k] = v
    return out


def load_runtime_env_sources() -> None:
    """Load runtime-only credentials from gitignored env files without overwriting existing env vars."""
    candidates = [
        default_personal_path("rsi-secrets.local.env"),
        Path.home() / ".codex" / ".env",
        REPO_ROOT / ".env",
    ]
    for path in candidates:
        for k, v in _parse_dotenv_file(path).items():
            if k not in os.environ:
                os.environ[k] = v


def resolve_gateway_base_url(explicit: str | None = None) -> str:
    """Resolve OpenAI-compatible gateway base URL from explicit arg, env, or ~/.codex/config.toml."""
    if explicit and explicit.strip():
        return explicit.strip().rstrip("/")
    for env_key in ("AI_GATEWAY_BASE_URL", "OPENAI_BASE_URL"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val.rstrip("/")
    codex_toml = Path.home() / ".codex" / "config.toml"
    if codex_toml.is_file():
        try:
            parsed = tomllib.loads(codex_toml.read_text(encoding="utf-8"))
            gw = ((parsed.get("model_providers") or {}).get("gateway") or {}).get("base_url")
            if isinstance(gw, str) and gw.strip():
                return gw.strip().rstrip("/")
        except Exception:
            pass
    return "https://api.openai.com/v1"


def resolve_gateway_api_key() -> str | None:
    load_runtime_env_sources()
    for key in ("AI_GATEWAY_API_KEY", "OPENAI_API_KEY"):
        val = os.environ.get(key, "").strip()
        if val:
            return val
    return None


def resolve_google_api_key() -> str | None:
    load_runtime_env_sources()
    for key in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        val = os.environ.get(key, "").strip()
        if val:
            return val
    return None


def resolve_owner_token(token_env: str = "INTERVIEWBUDDY_OWNER_TOKEN") -> str | None:
    load_runtime_env_sources()
    for key in (token_env, "INTERVIEWBUDDY_OWNER_TOKEN", "CAREERPILOT_OWNER_TOKEN"):
        val = os.environ.get(key, "").strip()
        if val:
            return val
    return None


def is_raw_ip_host(host: str | None) -> bool:
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def discover_target_base_url(
    target: str,
    explicit_base_url: str | None = None,
    *,
    ecs_config_path: Path | None = None,
) -> tuple[str, bool]:
    """Return `(base_url, insecure_tls)` for `--target local|ecs`."""
    ecs_path = ecs_config_path or default_personal_path("ecs-cloud.local.json")
    if explicit_base_url and explicit_base_url.strip():
        url = explicit_base_url.strip().rstrip("/")
        return url, _should_use_insecure_ip_tls(url, ecs_path)

    if target == "local":
        for env_key in (
            "INTERVIEWBUDDY_EVAL_BASE_URL",
            "INTERVIEWBUDDY_LOCAL_BASE_URL",
            "CAREERPILOT_EVAL_BASE_URL",
            "CAREERPILOT_LOCAL_BASE_URL",
        ):
            val = os.environ.get(env_key, "").strip()
            if val:
                return val.rstrip("/"), False
        return "http://127.0.0.1:8000", False

    # target == "ecs"
    env_url = (
        os.environ.get("INTERVIEWBUDDY_RSI_BASE_URL", "").strip()
        or os.environ.get("INTERVIEWBUDDY_EVAL_BASE_URL", "").strip()
        or os.environ.get("CAREERPILOT_RSI_BASE_URL", "").strip()
        or os.environ.get("CAREERPILOT_EVAL_BASE_URL", "").strip()
    )
    if env_url:
        return env_url.rstrip("/"), _should_use_insecure_ip_tls(env_url, ecs_path)

    if ecs_path.is_file():
        try:
            cfg = json.loads(ecs_path.read_text(encoding="utf-8"))
            icp_filed = cfg.get("icpFiled")
            public_ip = str(cfg.get("publicIp") or "").strip()
            port = cfg.get("port")
            if icp_filed is False and public_ip:
                port_suffix = f":{int(port)}" if port else ""
                url = f"https://{public_ip}{port_suffix}".rstrip("/")
                return url, True
            for key in ("base_url", "api_base_url", "url", "domain", "host"):
                val = str(cfg.get(key) or "").strip()
                if val:
                    if not val.startswith(("http://", "https://")):
                        val = f"https://{val}"
                    url = val.rstrip("/")
                    return url, _should_use_insecure_ip_tls(url, ecs_path)
        except Exception:
            pass
    return "http://127.0.0.1:8000", False


def _should_use_insecure_ip_tls(url: str, ecs_path: Path) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not is_raw_ip_host(parsed.hostname):
        return False
    insecure_flag = (
        os.environ.get("INTERVIEWBUDDY_RSI_INSECURE_IP", "").strip()
        or os.environ.get("CAREERPILOT_RSI_INSECURE_IP", "").strip()
    )
    if insecure_flag.lower() in {"1", "true", "yes"}:
        return True
    if ecs_path.is_file():
        try:
            cfg = json.loads(ecs_path.read_text(encoding="utf-8"))
            if cfg.get("icpFiled") is False and str(cfg.get("publicIp") or "").strip() == parsed.hostname:
                return True
        except Exception:
            pass
    return True


def resolve_effective_concurrency(target: str, requested: int | None) -> int:
    """Enforce workspace concurrency protection (local & ecs): default 1, hard max 2."""
    _ = target
    if requested is None:
        return 1
    return max(1, min(2, int(requested)))


def redact_text(value: str, *, max_len: int = 4000) -> str:
    out = str(value)
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    if len(out) > max_len:
        out = out[:max_len] + "...[TRUNCATED]"
    return out


def redact_obj(obj: Any, *, max_str_len: int = 4000) -> Any:
    if isinstance(obj, str):
        return redact_text(obj, max_len=max_str_len)
    if isinstance(obj, list):
        return [redact_obj(x, max_str_len=max_str_len) for x in obj]
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in _PRESERVED_INT_ID_KEYS and isinstance(v, int) and not isinstance(v, bool):
                cleaned[k] = v
            elif kl in _SENSITIVE_KEYS or kl in _PRESERVED_INT_ID_KEYS or kl.startswith("session_id") or "cookie" in kl:
                if isinstance(v, (dict, list)):
                    cleaned[k] = redact_obj(v, max_str_len=max_str_len)
                else:
                    cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_obj(v, max_str_len=max_str_len)
        return cleaned
    return obj


@dataclass(frozen=True)
class EvalRuntimeConfig:
    target: str
    base_url: str
    insecure_tls: bool
    workspace_slug: str
    concurrency: int
    gateway_base_url: str
    token_env: str = "INTERVIEWBUDDY_OWNER_TOKEN"

    @property
    def owner_token(self) -> str | None:
        return resolve_owner_token(self.token_env)


def build_httpx_client(
    url: str,
    *,
    insecure_tls: bool = False,
    timeout: float = 60.0,
) -> httpx.Client:
    """Construct synchronous httpx.Client bypassing proxy for loopback/raw-IP hosts."""
    parsed = urlparse(url)
    bypass_proxy = parsed.hostname in {"127.0.0.1", "localhost", "::1"} or is_raw_ip_host(parsed.hostname)
    verify: bool | ssl.SSLContext = False if insecure_tls else True
    kwargs: dict[str, Any] = {"timeout": timeout, "verify": verify}
    if bypass_proxy:
        kwargs["trust_env"] = False
    return httpx.Client(**kwargs)


def _is_idempotent_request(method: str, json_body: Any | None) -> bool:
    m = method.upper()
    if m in {"GET", "HEAD", "PUT", "DELETE", "OPTIONS"}:
        return True
    if m == "POST" and isinstance(json_body, Mapping):
        if json_body.get("request_id") or json_body.get("idempotency_key"):
            return True
    return False


def request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    json_body: Any | None = None,
    max_retries: int = 4,
    base_backoff: float = 1.5,
) -> httpx.Response:
    """Execute HTTP request with `429 Retry-After` and bounded transport retry (max 2 on ConnectError/RemoteProtocolError)."""
    last_exc: Exception | None = None
    idempotent = _is_idempotent_request(method, json_body)
    transport_retries = 0
    max_transport_retries = min(max_retries, 2)

    for attempt in range(max_retries + 1):
        try:
            resp = client.request(method.upper(), url, headers=headers, json=json_body)
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt >= max_retries:
                    return resp
                retry_after = resp.headers.get("Retry-After")
                retry_after_s = 0.0
                if retry_after:
                    try:
                        retry_after_s = max(0.5, min(30.0, float(retry_after)))
                    except ValueError:
                        retry_after_s = 0.0
                backoff_s = min(30.0, base_backoff * (2**attempt) + random.uniform(0.1, 0.8))
                wait_s = max(retry_after_s, backoff_s) if retry_after_s > 0.0 else backoff_s
                time.sleep(wait_s)
                continue
            return resp
        except httpx.ConnectError as exc:
            last_exc = exc
            if transport_retries >= max_transport_retries:
                raise
            transport_retries += 1
            wait_s = min(5.0, 1.0 * (2 ** (transport_retries - 1)) + random.uniform(0.1, 0.5))
            time.sleep(wait_s)
        except (httpx.RemoteProtocolError, httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if not idempotent or transport_retries >= max_transport_retries:
                raise
            transport_retries += 1
            wait_s = min(5.0, 1.0 * (2 ** (transport_retries - 1)) + random.uniform(0.1, 0.5))
            time.sleep(wait_s)
    assert last_exc is not None
    raise last_exc
