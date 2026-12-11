"""Persistent Outbound Full-Duplex Edge WebSocket Daemon (`interviewbuddy daemon ...`).

Connects to `/api/v1/devices/ws` using `Bearer ib_dev_...` / `ibd_...` token with exponential
backoff reconnect, 0 idle HTTP polling, live `ping`/`pong` RTT tracking, local `ask/workspace/global`
policy enforcement + hardcoded physical privacy blocklist, cross-device `Ask` approval bridge,
and Tier-C zero-cloud local plugin execution.
"""
from __future__ import annotations

import asyncio
import ctypes
import inspect
import json
import os
import random
import signal
import subprocess
import sys
import time
from collections.abc import Mapping
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import websockets
from codekit.authorship import analyze_git_authorship
from codekit.exec_readonly import run_readonly_command
from codekit.indexer import RepoStructuralIndex

from interviewbuddy_cli.grill import run_research
from interviewbuddy_cli.keychain import KeychainStore
from interviewbuddy_cli.local_policy import evaluate_edge_path_access, get_policy_mode, get_policy_status
from interviewbuddy_cli.plugin_host import LocalPluginError, LocalPluginHost
from interviewbuddy_cli.privacy_guard import (
    PRIVACY_BLOCKLIST_ERROR_CODE,
    PrivacyBlocklistError,
    check_privacy_blocklist,
    scan_arguments_for_blocked_paths,
    scrub_outbound_payload,
)
from interviewbuddy_cli.state_db import ensure_ib_layout, load_config, load_device_policy


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def derive_ws_url(server_url: str) -> str:
    cleaned = server_url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    ws_scheme = "wss" if parsed.scheme == "https" else "ws"
    base_path = parsed.path.rstrip("/")
    ws_path = f"{base_path}/api/v1/devices/ws" if not base_path.endswith("/devices/ws") else base_path
    return urlunsplit((ws_scheme, parsed.netloc, ws_path, "", ""))


def _is_loopback_ws_url(ws_url: str) -> bool:
    host = (urlsplit(ws_url).hostname or "").strip().lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def _ws_connect_extra_kwargs(ws_url: str) -> dict[str, Any]:
    params = inspect.signature(websockets.connect).parameters
    if "proxy" in params and (_is_loopback_ws_url(ws_url) or os.environ.get("IB_WS_DIRECT") == "1"):
        return {"proxy": None}
    return {}


def _is_pid_running(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            kernel32 = ctypes.windll.kernel32
            process_query_limited_information = 0x1000
            still_active = 259
            handle = kernel32.OpenProcess(process_query_limited_information, False, int(pid))
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong(0)
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return int(exit_code.value) == still_active
                return False
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def write_daemon_state(ib_home: Path, state: Mapping[str, Any]) -> Path:
    target = ib_home / "daemon.json"
    target.write_text(json.dumps(dict(state), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def read_daemon_state(ib_home: Path) -> dict[str, Any]:
    target = ib_home / "daemon.json"
    if not target.is_file():
        return {"running": False, "status": "stopped", "pid": None, "transport": "offline"}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"running": False, "status": "stopped", "pid": None, "transport": "offline"}
    except (OSError, ValueError):
        return {"running": False, "status": "stopped", "pid": None, "transport": "offline"}
    pid = data.get("pid")
    alive = _is_pid_running(int(pid)) if isinstance(pid, int) else False
    if not alive and data.get("status") == "running":
        data["status"] = "stopped"
        data["transport"] = "offline"
    data["running"] = alive
    return data


class EdgeDaemonWsClient:
    """Async outbound WebSocket client executing local Edge RPCs under host privacy guards."""

    def __init__(
        self,
        *,
        ib_home: Path | str | None = None,
        server_url: str | None = None,
        device_token: str | None = None,
        home_dir: Path | None = None,
        ask_timeout_seconds: float = 60.0,
        reconnect_base_seconds: float = 0.25,
        reconnect_max_seconds: float = 15.0,
    ) -> None:
        self.ib_home = ensure_ib_layout(ib_home)
        cfg = load_config(self.ib_home)
        self.server_url = (server_url or str(cfg.get("server_url") or "http://127.0.0.1:8000")).rstrip("/")
        self.ws_url = derive_ws_url(self.server_url)
        kc = KeychainStore(fallback_path=self.ib_home / ".credentials")
        self.device_token = (device_token or kc.get_secret("device_token") or "").strip()
        if not self.device_token:
            raise RuntimeError("Device is not paired (`device_token` missing). Run `interviewbuddy pair <code>`.")
        self.device_id = cfg.get("device_id")
        self.home_dir = home_dir
        self.ask_timeout_seconds = ask_timeout_seconds
        self.reconnect_base_seconds = reconnect_base_seconds
        self.reconnect_max_seconds = reconnect_max_seconds
        self.plugin_host = LocalPluginHost(self.ib_home, home_dir=self.home_dir)

        self._ws: Any = None
        self._send_lock = asyncio.Lock()
        self._connected_event = asyncio.Event()
        self._hello_ack_event = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._pending_approvals: dict[str, asyncio.Future[str]] = {}
        self._cloud_plugin_policies: dict[str, dict[str, Any]] = {}
        self._index_cache: dict[str, tuple[float, RepoStructuralIndex]] = {}
        self._active_tasks: set[asyncio.Task[Any]] = set()

    @property
    def is_connected(self) -> bool:
        return self._connected_event.is_set()

    async def wait_until_ready(self, timeout: float = 10.0) -> None:
        await asyncio.wait_for(self._hello_ack_event.wait(), timeout=timeout)

    def request_stop(self) -> None:
        self._stop_event.set()

    async def close(self) -> None:
        self._stop_event.set()
        ws = self._ws
        if ws is not None:
            with suppress(Exception):
                await ws.close()
        for idx_ts_pair in self._index_cache.values():
            with suppress(Exception):
                idx_ts_pair[1].close()
        self._index_cache.clear()

    async def _send_json(self, payload: Mapping[str, Any]) -> None:
        ws = self._ws
        if ws is None:
            raise RuntimeError("WebSocket is not connected")
        async with self._send_lock:
            await ws.send(json.dumps(dict(payload), ensure_ascii=False))

    def _build_hello_frame(self) -> dict[str, Any]:
        pol_status = get_policy_status(self.ib_home)
        roots = [f"{r['alias']}:{Path(r['path']).name}" for r in pol_status["authorized_roots"]]
        return {
            "type": "hello",
            "policy_mode": pol_status["policy_mode"],
            "authorized_roots": roots,
            "capabilities": ["codekit", "git", "wss", "local_plugins", "heterogeneous_docs"],
            "plugins": self.plugin_host.export_public_manifests(),
        }

    async def sync_plugins(self) -> None:
        if self._ws is not None:
            await self._send_json({"type": "plugins_sync", "plugins": self.plugin_host.export_public_manifests()})

    async def run_once(self) -> dict[str, Any]:
        """Connect, complete `hello` -> `hello_ack` + initial `ping`/`pong`, and disconnect cleanly."""
        headers = {"Authorization": f"Bearer {self.device_token}"}
        async with websockets.connect(
            self.ws_url,
            additional_headers=headers,
            open_timeout=10.0,
            **_ws_connect_extra_kwargs(self.ws_url),
        ) as ws:
            self._ws = ws
            self._connected_event.set()
            await self._send_json(self._build_hello_frame())
            self._prewarm_authorized_indexes()
            ack: dict[str, Any] = {}
            deadline = time.monotonic() + 8.0
            got_pong = False
            await self._send_json({"type": "ping", "nonce": "init", "ts_ms": int(time.time() * 1000)})
            while time.monotonic() < deadline and (not ack or not got_pong):
                raw = await asyncio.wait_for(ws.recv(), timeout=max(0.5, deadline - time.monotonic()))
                msg = json.loads(raw)
                mtype = msg.get("type")
                if mtype == "ping":
                    await self._send_json({"type": "pong", "nonce": msg.get("nonce"), "ts_ms": msg.get("ts_ms")})
                elif mtype == "pong":
                    got_pong = True
                elif mtype == "hello_ack":
                    ack = msg
                    self._hello_ack_event.set()
                elif mtype == "error":
                    raise RuntimeError(f"{msg.get('error_code')}: {msg.get('message')}")
            return ack

    async def run_forever(self) -> None:
        """Maintain persistent outbound WebSocket tunnel with exponential backoff auto-reconnect."""
        attempt = 0
        last_err_msg: str | None = None
        self._stop_event.clear()
        while not self._stop_event.is_set():
            try:
                await self._connect_and_serve()
                attempt = 0
                last_err_msg = None
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_err_msg = f"{type(exc).__name__}: {str(exc)[:220]}"
            finally:
                self._connected_event.clear()
                self._hello_ack_event.clear()
                self._ws = None
                for fut in list(self._pending_approvals.values()):
                    if not fut.done():
                        fut.set_result("deny")
                self._pending_approvals.clear()

            if self._stop_event.is_set():
                break
            delay = min(self.reconnect_max_seconds, self.reconnect_base_seconds * (2 ** min(attempt, 6)))
            jitter = delay * random.uniform(0.0, 0.2)
            attempt += 1
            write_daemon_state(
                self.ib_home,
                {
                    "pid": os.getpid(),
                    "status": "reconnecting",
                    "transport": "offline",
                    "server_url": self.server_url,
                    "ws_url": self.ws_url,
                    "last_error": last_err_msg,
                    "updated_at": _utc_iso(),
                },
            )
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay + jitter)

        write_daemon_state(
            self.ib_home,
            {
                "pid": os.getpid(),
                "status": "stopped",
                "transport": "offline",
                "server_url": self.server_url,
                "ws_url": self.ws_url,
                "updated_at": _utc_iso(),
            },
        )

    async def _connect_and_serve(self) -> None:
        headers = {"Authorization": f"Bearer {self.device_token}"}
        async with websockets.connect(
            self.ws_url,
            additional_headers=headers,
            open_timeout=10.0,
            ping_interval=20.0,
            ping_timeout=20.0,
            **_ws_connect_extra_kwargs(self.ws_url),
        ) as ws:
            self._ws = ws
            self._connected_event.set()
            pol = get_policy_status(self.ib_home)
            write_daemon_state(
                self.ib_home,
                {
                    "pid": os.getpid(),
                    "status": "running",
                    "transport": "wss",
                    "server_url": self.server_url,
                    "ws_url": self.ws_url,
                    "policy_mode": pol["policy_mode"],
                    "plugins_count": len(self.plugin_host.list_plugins()),
                    "started_at": _utc_iso(),
                    "updated_at": _utc_iso(),
                },
            )
            await self._send_json(self._build_hello_frame())
            self._prewarm_authorized_indexes()

            stop_waiter = asyncio.create_task(self._stop_event.wait())
            try:
                while not self._stop_event.is_set():
                    recv_task = asyncio.create_task(ws.recv())
                    done, _ = await asyncio.wait(
                        {recv_task, stop_waiter},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if stop_waiter in done:
                        recv_task.cancel()
                        with suppress(asyncio.CancelledError, Exception):
                            await recv_task
                        break
                    raw_msg = recv_task.result()
                    if isinstance(raw_msg, bytes):
                        raw_msg = raw_msg.decode("utf-8", errors="replace")
                    msg = json.loads(raw_msg)
                    if not isinstance(msg, dict):
                        continue
                    await self._dispatch_incoming_frame(msg)
            finally:
                stop_waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await stop_waiter

    async def _dispatch_incoming_frame(self, msg: dict[str, Any]) -> None:
        mtype = str(msg.get("type") or "")
        if mtype == "ping":
            await self._send_json({"type": "pong", "nonce": msg.get("nonce"), "ts_ms": msg.get("ts_ms")})
            return
        if mtype == "hello_ack":
            for p_ov in msg.get("plugin_policies") or ():
                if isinstance(p_ov, dict) and p_ov.get("plugin_id"):
                    self._cloud_plugin_policies[str(p_ov["plugin_id"])] = dict(p_ov)
            self._hello_ack_event.set()
            return
        if mtype == "plugin_policy_update":
            pid = str(msg.get("plugin_id") or "")
            if pid:
                self._cloud_plugin_policies[pid] = dict(msg)
            return
        if mtype == "ask_approval_decision":
            appr_id = str(msg.get("approval_id") or "")
            decision = str(msg.get("decision") or "deny")
            fut = self._pending_approvals.pop(appr_id, None)
            if fut is not None and not fut.done():
                fut.set_result(decision)
            return
        if mtype == "rpc_request":
            task = asyncio.create_task(self._handle_rpc_request(msg))
            self._active_tasks.add(task)
            task.add_done_callback(self._active_tasks.discard)

    async def _await_cross_device_ask_approval(
        self,
        *,
        request_id: str,
        action_kind: str,
        target_summary: str,
        scope_key: str,
    ) -> tuple[bool, str | None]:
        approval_id = f"appr_{uuid4().hex[:14]}"
        fut: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self._pending_approvals[approval_id] = fut
        try:
            await self._send_json(
                {
                    "type": "ask_approval_request",
                    "approval_id": approval_id,
                    "device_id": self.device_id,
                    "request_id": request_id,
                    "action_kind": action_kind,
                    "target_summary": scrub_outbound_payload(target_summary)[:320],
                    "scope_key": scrub_outbound_payload(scope_key)[:200],
                    "expires_in_s": int(self.ask_timeout_seconds),
                }
            )
            decision = await asyncio.wait_for(fut, timeout=self.ask_timeout_seconds)
            if decision == "allow_once":
                return True, None
            return False, "USER_DENIED_LOCAL_READ"
        except asyncio.TimeoutError:
            return False, "APPROVAL_TIMEOUT"
        finally:
            self._pending_approvals.pop(approval_id, None)

    def _prewarm_authorized_indexes(self) -> None:
        pol = get_policy_status(self.ib_home)
        for item in (pol.get("authorized_roots") or ())[:8]:
            raw_p = str(item.get("path") or "")
            if raw_p:
                root = Path(raw_p)
                if root.is_dir() and check_privacy_blocklist(root, home_dir=self.home_dir).allowed:
                    with suppress(Exception):
                        self._get_or_build_repo_index(root)

    def _get_or_build_repo_index(self, repo_root: Path) -> RepoStructuralIndex:
        key = str(repo_root)
        now = time.monotonic()
        cached = self._index_cache.get(key)
        if cached is not None:
            if (now - cached[0]) >= 5.0:
                cached[1].update_incremental(repo_root, target_sha="working-tree")
                self._index_cache[key] = (now, cached[1])
            return cached[1]
        db_file = self.ib_home / "index" / f"wss_{repo_root.name}.sqlite"
        idx = RepoStructuralIndex(db_file)
        idx.build_full(repo_root, commit_sha="working-tree", repo_key=repo_root.name)
        self._index_cache[key] = (now, idx)
        return idx

    async def _handle_rpc_request(self, frame: Mapping[str, Any]) -> None:
        request_id = str(frame.get("request_id") or "")
        method = str(frame.get("method") or "")
        params = frame.get("params") if isinstance(frame.get("params"), Mapping) else {}

        try:
            arg_chk = scan_arguments_for_blocked_paths(params, home_dir=self.home_dir)
            if not arg_chk.allowed:
                await self._send_json(
                    {
                        "type": "rpc_error",
                        "request_id": request_id,
                        "error_code": PRIVACY_BLOCKLIST_ERROR_CODE,
                        "message": arg_chk.reason,
                    }
                )
                return

            if method == "call_local_plugin":
                result = await self._rpc_call_local_plugin(request_id, params)
            elif method == "fast_search":
                result = await self._rpc_fast_search(request_id, params)
            elif method == "read_symbol_slice":
                result = await self._rpc_read_symbol_slice(request_id, params)
            elif method == "git_forensics":
                result = await self._rpc_git_forensics(request_id, params)
            elif method == "deep_research":
                result = await self._rpc_deep_research(request_id, params)
            else:
                await self._send_json(
                    {
                        "type": "rpc_error",
                        "request_id": request_id,
                        "error_code": "UNSUPPORTED_RPC_METHOD",
                        "message": f"Unsupported RPC method: {method!r}",
                    }
                )
                return

            if result.get("_rpc_error"):
                await self._send_json(
                    {
                        "type": "rpc_error",
                        "request_id": request_id,
                        "error_code": result["error_code"],
                        "message": result["message"],
                    }
                )
                return

            await self._send_json(
                {
                    "type": "rpc_result",
                    "request_id": request_id,
                    "result": scrub_outbound_payload(result),
                }
            )
        except PrivacyBlocklistError as exc:
            await self._send_json(
                {
                    "type": "rpc_error",
                    "request_id": request_id,
                    "error_code": PRIVACY_BLOCKLIST_ERROR_CODE,
                    "message": str(exc),
                }
            )
        except LocalPluginError as exc:
            await self._send_json(
                {
                    "type": "rpc_error",
                    "request_id": request_id,
                    "error_code": exc.error_code,
                    "message": str(exc),
                }
            )
        except Exception as exc:
            await self._send_json(
                {
                    "type": "rpc_error",
                    "request_id": request_id,
                    "error_code": "EDGE_EXECUTION_ERROR",
                    "message": scrub_outbound_payload(str(exc))[:500],
                }
            )

    async def _check_repo_policy_and_ask(
        self,
        *,
        request_id: str,
        action_kind: str,
        repo: str | None,
        rel_path: str | None = None,
    ) -> tuple[Path | None, Path | None, dict[str, Any] | None]:
        policy = load_device_policy(self.ib_home)
        repo_dec = evaluate_edge_path_access(policy, repo=repo, home_dir=self.home_dir)
        if not repo_dec.allowed or repo_dec.resolved_path is None:
            return None, None, {
                "_rpc_error": True,
                "error_code": repo_dec.error_code or PRIVACY_BLOCKLIST_ERROR_CODE,
                "message": repo_dec.message,
            }
        repo_root = repo_dec.resolved_path
        target_file: Path | None = None
        scope_key = repo_dec.scope_key
        if rel_path:
            file_dec = evaluate_edge_path_access(policy, repo=repo, path=rel_path, home_dir=self.home_dir)
            if not file_dec.allowed or file_dec.resolved_path is None:
                return None, None, {
                    "_rpc_error": True,
                    "error_code": file_dec.error_code or PRIVACY_BLOCKLIST_ERROR_CODE,
                    "message": file_dec.message,
                }
            target_file = file_dec.resolved_path
            scope_key = file_dec.scope_key

        if repo_dec.requires_ask_approval:
            target_desc = f"{repo_root.name}/{rel_path}" if rel_path else repo_root.name
            ok, deny_code = await self._await_cross_device_ask_approval(
                request_id=request_id,
                action_kind=action_kind,
                target_summary=f"{action_kind} on {target_desc}",
                scope_key=scope_key or repo_root.name,
            )
            if not ok:
                return None, None, {
                    "_rpc_error": True,
                    "error_code": deny_code or "USER_DENIED_LOCAL_READ",
                    "message": "用户在跨端审批中拒绝或超时未批准本次本地读取请求。",
                }
        return repo_root, target_file, None

    async def _rpc_fast_search(self, request_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        repo_root, _, err = await self._check_repo_policy_and_ask(
            request_id=request_id,
            action_kind="fast_search",
            repo=str(params.get("repo") or "") or None,
        )
        if err is not None or repo_root is None:
            return err or {"_rpc_error": True, "error_code": "REPO_NOT_FOUND", "message": "Repo missing"}

        query = str(params.get("query") or "").strip()
        limit = max(1, min(int(params.get("limit") or 20), 50))
        idx = self._get_or_build_repo_index(repo_root)
        sym_hits = idx.find_definitions(query, limit=limit) if query and query != "*" else []
        fts_hits = idx.search(query, limit=limit) if query and query != "*" else []

        matches: list[dict[str, Any]] = []
        seen: set[tuple[str, int]] = set()
        for sh in sym_hits:
            rel = str(sh["path"])
            ln = max(1, int(sh.get("line_start") or 1))
            full = repo_root / rel
            if not full.is_file() or not check_privacy_blocklist(full, home_dir=self.home_dir).allowed:
                continue
            if (rel, ln) in seen:
                continue
            seen.add((rel, ln))
            lines = full.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln <= len(lines):
                matches.append(
                    {
                        "path": rel,
                        "line": ln,
                        "symbol": sh.get("name"),
                        "kind": sh.get("kind"),
                        "citation": f"{rel}:{ln}",
                        "snippet": scrub_outbound_payload(lines[ln - 1].strip()[:240]),
                    }
                )

        for fh in fts_hits:
            rel = str(fh["path"])
            ln = max(1, int(fh.get("line") or fh.get("line_start") or 1))
            full = repo_root / rel
            if not full.is_file() or not check_privacy_blocklist(full, home_dir=self.home_dir).allowed:
                continue
            if (rel, ln) in seen:
                continue
            seen.add((rel, ln))
            lines = full.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln <= len(lines):
                matches.append(
                    {
                        "path": rel,
                        "line": ln,
                        "symbol": None,
                        "kind": "text",
                        "citation": f"{rel}:{ln}",
                        "snippet": scrub_outbound_payload(lines[ln - 1].strip()[:240]),
                    }
                )
            if len(matches) >= limit:
                break

        return {
            "repo": repo_root.name,
            "query": query,
            "matches": matches[:limit],
            "local_elapsed_ms": max(0, int(round((time.perf_counter() - t0) * 1000))),
        }

    async def _rpc_read_symbol_slice(self, request_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        rel_path = str(params.get("path") or "").strip() or None
        symbol = str(params.get("symbol") or "").strip() or None
        repo_root, target_file, err = await self._check_repo_policy_and_ask(
            request_id=request_id,
            action_kind="read_symbol_slice",
            repo=str(params.get("repo") or "") or None,
            rel_path=rel_path,
        )
        if err is not None or repo_root is None:
            return err or {"_rpc_error": True, "error_code": "REPO_NOT_FOUND", "message": "Repo missing"}

        start_line = int(params.get("start_line") or 1)
        end_line = int(params.get("end_line") or (start_line + 59))
        if symbol and target_file is None:
            idx = self._get_or_build_repo_index(repo_root)
            hits = idx.find_definitions(symbol, limit=5) or idx.search(symbol, limit=5)
            if not hits:
                return {"_rpc_error": True, "error_code": "SYMBOL_NOT_FOUND", "message": f"Symbol not found: {symbol!r}"}
            best = hits[0]
            rel_path = str(best["path"])
            target_file = (repo_root / rel_path).resolve()
            start_line = max(1, int(best.get("line_start") or best.get("line") or 1))
            end_line = int(best.get("line_end") or (start_line + 40))

        if target_file is None or not target_file.is_file():
            return {"_rpc_error": True, "error_code": "FILE_NOT_FOUND", "message": f"File not found: {rel_path}"}
        chk = check_privacy_blocklist(target_file, home_dir=self.home_dir)
        if not chk.allowed:
            return {"_rpc_error": True, "error_code": PRIVACY_BLOCKLIST_ERROR_CODE, "message": chk.reason}

        lines = target_file.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        lo = max(1, min(start_line, max(1, total)))
        hi = max(lo, min(end_line, total, lo + 149))
        rel_norm = target_file.relative_to(repo_root).as_posix() if repo_root in target_file.parents else (rel_path or target_file.name)
        content = scrub_outbound_payload("\n".join(lines[lo - 1 : hi]))
        return {
            "repo": repo_root.name,
            "path": rel_norm,
            "symbol": symbol,
            "start_line": lo,
            "end_line": hi,
            "total_lines": total,
            "citation": f"{rel_norm}:{lo}-{hi}",
            "content": content,
        }

    async def _rpc_git_forensics(self, request_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        repo_root, _, err = await self._check_repo_policy_and_ask(
            request_id=request_id,
            action_kind="git_forensics",
            repo=str(params.get("repo") or "") or None,
        )
        if err is not None or repo_root is None:
            return err or {"_rpc_error": True, "error_code": "REPO_NOT_FOUND", "message": "Repo missing"}
        auth = analyze_git_authorship(repo_root)
        log_out = run_readonly_command(repo_root, ["git", "log", "-n", "10", "--oneline"])
        return {
            "repo": repo_root.name,
            "authorship": scrub_outbound_payload(auth),
            "recent_commits": scrub_outbound_payload(log_out.get("stdout", "").splitlines()),
        }

    async def _rpc_deep_research(self, request_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        repo_root, _, err = await self._check_repo_policy_and_ask(
            request_id=request_id,
            action_kind="deep_research",
            repo=str(params.get("repo") or "") or None,
        )
        if err is not None or repo_root is None:
            return err or {"_rpc_error": True, "error_code": "REPO_NOT_FOUND", "message": "Repo missing"}

        await self._send_json(
            {"type": "rpc_progress", "request_id": request_id, "progress": {"stage": "indexing", "repo": repo_root.name}}
        )
        res = await asyncio.to_thread(
            run_research,
            repo_root,
            ib_home=self.ib_home,
            deep=bool(params.get("deep", True)),
            allow_excerpts=bool(params.get("allow_excerpts", True)),
            home_dir=self.home_dir,
        )
        return {
            "repo": repo_root.name,
            "generation_mode": res["generation_mode"],
            "tokens_used": res["tokens_used"],
            "grounding": res["grounding"],
            "preview": res["preview"],
            "card": res["card"],
        }

    async def _rpc_call_local_plugin(self, request_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        plugin_id = str(params.get("plugin_id") or "").strip()
        tool_name = str(params.get("tool_name") or "").strip()
        arguments = params.get("arguments") if isinstance(params.get("arguments"), Mapping) else {}
        cloud_ov = self._cloud_plugin_policies.get(plugin_id) or {}
        if cloud_ov.get("enabled") is False:
            return {
                "_rpc_error": True,
                "error_code": "LOCAL_PLUGIN_DISABLED",
                "message": f"Plugin {plugin_id!r} is disabled by cloud policy.",
            }

        policy = load_device_policy(self.ib_home)
        local_mode = get_policy_mode(policy)
        eff_tier = str(params.get("approval_tier") or cloud_ov.get("approval_tier") or "workspace")
        if local_mode == "ask" or eff_tier == "ask":
            ok, deny_code = await self._await_cross_device_ask_approval(
                request_id=request_id,
                action_kind="call_local_plugin",
                target_summary=f"Plugin {plugin_id}.{tool_name}",
                scope_key=f"plugin:{plugin_id}:{tool_name}",
            )
            if not ok:
                return {
                    "_rpc_error": True,
                    "error_code": deny_code or "USER_DENIED_LOCAL_READ",
                    "message": "用户在跨端审批中拒绝了本次本地插件调用。",
                }

        output = await self.plugin_host.execute_plugin_tool(plugin_id, tool_name, arguments)
        return output


def start_daemon_background(ib_home: Path) -> dict[str, Any]:
    existing = read_daemon_state(ib_home)
    if existing.get("running") and existing.get("pid"):
        return existing
    log_path = ib_home / "logs" / "daemon.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "interviewbuddy_cli.main", "--ib-home", str(ib_home), "daemon", "start", "--foreground"]
    kwargs: dict[str, Any] = {"stdin": subprocess.DEVNULL, "shell": False, "close_fds": True}
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    else:
        kwargs["start_new_session"] = True
    with log_path.open("a", encoding="utf-8") as log_fh:
        kwargs["stdout"] = log_fh
        kwargs["stderr"] = log_fh
        proc = subprocess.Popen(cmd, **kwargs)
    cfg = load_config(ib_home)
    server_url = str(cfg.get("server_url") or "http://127.0.0.1:8000")
    state = {
        "pid": int(proc.pid),
        "running": True,
        "status": "starting",
        "transport": "wss",
        "server_url": server_url,
        "ws_url": derive_ws_url(server_url),
        "started_at": _utc_iso(),
    }
    write_daemon_state(ib_home, state)
    return state


def stop_daemon(ib_home: Path) -> dict[str, Any]:
    state = read_daemon_state(ib_home)
    pid = state.get("pid")
    if isinstance(pid, int) and _is_pid_running(pid):
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            with suppress(OSError):
                os.kill(pid, signal.SIGTERM)
    stopped = {**state, "running": False, "status": "stopped", "transport": "offline", "stopped_at": _utc_iso()}
    write_daemon_state(ib_home, stopped)
    return stopped


def install_daemon_autostart(ib_home: Path) -> dict[str, Any]:
    autostart_dir = ib_home / "autostart"
    autostart_dir.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        script_path = autostart_dir / "start-interviewbuddy-daemon.ps1"
        body = (
            "$ErrorActionPreference = 'Stop'\n"
            f"& '{sys.executable}' -m interviewbuddy_cli.main --ib-home '{ib_home}' daemon start\n"
        )
        script_path.write_text(body, encoding="utf-8")
        return {"ok": True, "platform": "windows", "artifact_path": str(script_path)}
    if sys.platform == "darwin":
        plist_path = autostart_dir / "com.interviewbuddy.daemon.plist"
        plist_path.write_text(
            f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.interviewbuddy.daemon</string>
  <key>ProgramArguments</key><array>
    <string>{sys.executable}</string><string>-m</string><string>interviewbuddy_cli.main</string>
    <string>--ib-home</string><string>{ib_home}</string><string>daemon</string><string>start</string><string>--foreground</string>
  </array>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
</dict></plist>
""",
            encoding="utf-8",
        )
        return {"ok": True, "platform": "macos", "artifact_path": str(plist_path)}
    unit_path = autostart_dir / "interviewbuddy-daemon.service"
    unit_path.write_text(
        f"""[Unit]
Description=InterviewBuddy Outbound Edge WebSocket Daemon

[Service]
ExecStart={sys.executable} -m interviewbuddy_cli.main --ib-home {ib_home} daemon start --foreground
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
""",
        encoding="utf-8",
    )
    return {"ok": True, "platform": "linux", "artifact_path": str(unit_path)}


__all__ = [
    "EdgeDaemonWsClient",
    "derive_ws_url",
    "install_daemon_autostart",
    "read_daemon_state",
    "start_daemon_background",
    "stop_daemon",
    "write_daemon_state",
]
