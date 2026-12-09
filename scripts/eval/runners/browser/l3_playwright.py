"""L3 Dual-Viewport (1440x900 & 390x844) Playwright Runner Wrapper."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any

from ...core.config import redact_text

BROWSER_SCRIPT = Path(__file__).resolve().with_name("l3_browser.mjs")


def resolve_web_url(target: str, backend_base_url: str, explicit_web_url: str | None = None) -> str:
    if explicit_web_url and explicit_web_url.strip():
        return explicit_web_url.strip().rstrip("/")
    env_url = (os.environ.get("INTERVIEWBUDDY_WEB_URL") or os.environ.get("CAREERPILOT_WEB_URL") or "").strip()
    if env_url:
        return env_url.rstrip("/")
    if target == "ecs":
        return backend_base_url.rstrip("/")
    # Local Vite default if running, otherwise fallback to backend URL if static assets served
    return (
        os.environ.get("INTERVIEWBUDDY_LOCAL_WEB_URL")
        or os.environ.get("CAREERPILOT_LOCAL_WEB_URL")
        or "http://127.0.0.1:5173"
    ).rstrip("/")


def run_l3_inspection(
    *,
    scenario_id: str,
    route: str,
    web_url: str,
    workspace_slug: str,
    owner_token: str | None,
    screenshots_dir: Path,
    check_theme_toggle: bool = False,
    check_modal_escape: bool = False,
    l3_flow: str | None = None,
    ui_audit_config: dict[str, Any] | None = None,
    timeout_s: int = 120,
) -> dict[str, Any]:
    """Run Node/Playwright dual-viewport, interactive E2E & Track-2 visual audit."""
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "node",
        str(BROWSER_SCRIPT),
        "--web-url",
        web_url,
        "--route",
        route,
        "--workspace",
        workspace_slug,
        "--scenario-id",
        scenario_id,
        "--screenshots-dir",
        str(screenshots_dir),
    ]
    if check_theme_toggle:
        cmd.append("--check-theme")
    if check_modal_escape:
        cmd.append("--check-modal")
    if l3_flow:
        cmd.extend(["--flow", l3_flow])
    if ui_audit_config:
        cmd.extend(["--ui-audit-json", json.dumps(ui_audit_config, ensure_ascii=False)])

    env = os.environ.copy()
    if owner_token:
        env["INTERVIEWBUDDY_OWNER_TOKEN"] = owner_token
        env["CAREERPILOT_OWNER_TOKEN"] = owner_token
    env["PYTHONIOENCODING"] = "utf-8"

    try:
        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        stdout = (proc.stdout or "").strip()
        last_line = stdout.splitlines()[-1] if stdout else ""
        parsed = json.loads(last_line) if last_line.startswith("{") else {"ok": False, "error": redact_text(stdout or proc.stderr)}
        if proc.returncode != 0 and parsed.get("ok") is not False:
            parsed["ok"] = False
            parsed["exit_code"] = proc.returncode
        return parsed
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Playwright inspection timed out after {timeout_s}s", "route": route}
    except Exception as exc:
        return {"ok": False, "error": redact_text(str(exc), max_len=600), "route": route}
