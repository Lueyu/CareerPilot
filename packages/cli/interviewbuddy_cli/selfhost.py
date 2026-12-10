"""T2 self-hosted loopback pairing helper stub (full Docker Compose bootstrap lands in Wave 6)."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import time
from typing import Any
import webbrowser

import httpx

from interviewbuddy_cli.keychain import KeychainStore
from interviewbuddy_cli.state_db import ensure_ib_layout, load_config, save_config


def run_selfhost_up(
    *,
    server_url: str = "http://127.0.0.1:8000",
    ib_home: Path | str | None = None,
    pairing_code: str | None = None,
    open_browser: bool = False,
    compose_runner: Callable[[], None] | None = None,
    client: httpx.Client | None = None,
    keychain: KeychainStore | None = None,
    wait_seconds: float = 15.0,
) -> dict[str, Any]:
    """Wait for T2 self-hosted server readiness, complete optional loopback pairing, and open browser."""
    if compose_runner is not None:
        compose_runner()

    base = server_url.rstrip("/")
    own_client = client is None
    http = client or httpx.Client(base_url=base, timeout=10.0)
    try:
        deadline = time.monotonic() + max(0.5, wait_seconds)
        healthy = False
        while time.monotonic() <= deadline:
            try:
                r = http.get("/healthz")
                if r.status_code == 200 and r.json().get("ok"):
                    healthy = True
                    break
            except Exception:
                pass
            time.sleep(0.2)
        if not healthy:
            raise RuntimeError(f"Self-hosted server did not become ready at {base}/healthz")

        paired_info: dict[str, Any] | None = None
        if pairing_code:
            r_pair = http.post(
                "/api/v1/devices/pair/complete",
                json={"code": pairing_code, "device_name": "SelfHost-Local", "capabilities": ["codekit", "git"]},
            )
            r_pair.raise_for_status()
            paired_info = r_pair.json()
            root = ensure_ib_layout(ib_home)
            kc = keychain or KeychainStore(fallback_path=root / ".credentials")
            kc.set_secret("device_token", paired_info["device_token"])
            cfg = load_config(root)
            save_config(
                root,
                {
                    **cfg,
                    "server_url": base,
                    "device_id": paired_info["device_id"],
                    "device_name": paired_info["name"],
                    "byok_sync_enabled": bool(paired_info.get("byok_sync_consented")),
                },
            )

        if open_browser:
            webbrowser.open(base)

        return {"ok": True, "server_url": base, "paired": paired_info is not None, "device": paired_info}
    finally:
        if own_client:
            http.close()


__all__ = ["run_selfhost_up"]
