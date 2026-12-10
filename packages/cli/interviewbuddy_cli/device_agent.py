"""Outbound long-poll device agent worker with lease renewal, local policy gate, and task handler registry."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import subprocess
import threading
import time
from typing import Any

from codekit import (
    LocalLibraryIndex,
    LocalRepoSourceProvider,
    RepoStructuralIndex,
    build_deep_card,
    build_fast_card,
)
import httpx

from interviewbuddy_cli.keychain import KeychainStore
from interviewbuddy_cli.local_policy import LocalPolicyDecision, evaluate_task_policy
from interviewbuddy_cli.profile_sync import list_local_profile_docs
from interviewbuddy_cli.state_db import (
    DeviceStateDB,
    ensure_ib_layout,
    load_config,
    load_device_policy,
)


@dataclass
class DeviceTaskContext:
    ib_home: Path
    state_db: DeviceStateDB
    keychain: KeychainStore
    policy: dict[str, Any]
    server_url: str
    device_token: str
    client: httpx.Client
    task: dict[str, Any]

    def report_progress(
        self,
        *,
        status: str | None = None,
        progress: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "lease_token": self.task["lease_token"],
            "fencing_token": self.task["fencing_token"],
        }
        if status is not None:
            payload["status"] = status
        if progress is not None:
            payload["progress"] = progress
        resp = self.client.post(
            f"/api/v1/devices/tasks/{self.task['id']}/progress",
            headers={"Authorization": f"Bearer {self.device_token}"},
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()


TaskHandler = Callable[[dict[str, Any], LocalPolicyDecision, DeviceTaskContext], dict[str, Any]]
_TASK_HANDLERS: dict[str, TaskHandler] = {}


def register_task_handler(kind: str, fn: TaskHandler) -> None:
    """Register or override a handler for a specific DeviceTask kind (used by W3-D/W3-F integrations)."""
    _TASK_HANDLERS[str(kind).strip()] = fn


def get_task_handler(kind: str) -> TaskHandler | None:
    return _TASK_HANDLERS.get(str(kind).strip())


def _handle_project_scan(task: dict[str, Any], decision: LocalPolicyDecision, ctx: DeviceTaskContext) -> dict[str, Any]:
    repo_path = decision.resolved_repo_path
    assert repo_path is not None
    idx_path = ctx.ib_home / "index" / f"{repo_path.name}.sqlite"
    card = build_fast_card(repo_path, allow_excerpts=decision.allow_excerpts, index_db_path=idx_path)
    return {
        "card_id": card["card_id"],
        "commit_sha": card["repo"]["commit_sha"],
        "summary": card["summary"],
        "project_card": card,
    }


def _handle_project_refresh_card(task: dict[str, Any], decision: LocalPolicyDecision, ctx: DeviceTaskContext) -> dict[str, Any]:
    repo_path = decision.resolved_repo_path
    assert repo_path is not None
    phase = str((task.get("params") or {}).get("phase") or "deep")
    idx_path = ctx.ib_home / "index" / f"{repo_path.name}.sqlite"
    builder = build_deep_card if phase == "deep" else build_fast_card
    card = builder(repo_path, allow_excerpts=decision.allow_excerpts, index_db_path=idx_path)
    return {
        "card_id": card["card_id"],
        "commit_sha": card["repo"]["commit_sha"],
        "summary": card["summary"],
        "project_card": card,
    }


def _handle_project_deep_dive(task: dict[str, Any], decision: LocalPolicyDecision, ctx: DeviceTaskContext) -> dict[str, Any]:
    repo_path = decision.resolved_repo_path
    assert repo_path is not None
    params = task.get("params") or {}
    query = str(params.get("question") or params.get("entry_hint") or "").strip()
    provider = LocalRepoSourceProvider(repo_path, allow_excerpts=decision.allow_excerpts)
    search_res = provider.search_text(query=query.split()[0] if query else "def", limit=10)
    matches = search_res.get("matches") or []
    evidence = [
        {
            "path": m["path"],
            "line_start": m["line"],
            "line_end": m["line"],
            **({"excerpt": m.get("excerpt")} if decision.allow_excerpts and m.get("excerpt") else {}),
        }
        for m in matches[:8]
    ]
    return {
        "summary": f"Found {len(evidence)} source reference(s) for query in {repo_path.name}.",
        "call_chain": [f"{e['path']}:{e['line_start']}" for e in evidence],
        "evidence": evidence,
        "unknowns": [] if evidence else ["No direct symbol match found in indexed files."],
    }


def _handle_project_git_digest(task: dict[str, Any], decision: LocalPolicyDecision, _ctx: DeviceTaskContext) -> dict[str, Any]:
    repo_path = decision.resolved_repo_path
    assert repo_path is not None
    if not (repo_path / ".git").exists():
        return {"latest_sha": "workspace-local", "summary": "Directory is not a git repository.", "changed_files": [], "behind": False}
    head = subprocess.run(["git", "-C", str(repo_path), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10, shell=False)
    latest_sha = head.stdout.strip() if head.returncode == 0 else ""
    since_sha = str((task.get("params") or {}).get("since_sha") or "").strip()
    rev_range = f"{since_sha}..HEAD" if since_sha else "-n 10"
    args = ["git", "-C", str(repo_path), "log", "--oneline", "--name-only"]
    args.extend([f"{since_sha}..HEAD"] if since_sha else ["-n", "10"])
    log_proc = subprocess.run(args, capture_output=True, text=True, timeout=15, shell=False)
    changed = sorted({ln.strip() for ln in log_proc.stdout.splitlines() if "/" in ln or "." in ln})[:40]
    behind = bool(since_sha and latest_sha and since_sha != latest_sha)
    return {
        "latest_sha": latest_sha,
        "summary": (log_proc.stdout.strip() or f"HEAD at {latest_sha}")[:2000],
        "changed_files": changed,
        "behind": behind,
    }


def _handle_knowledge_search(task: dict[str, Any], decision: LocalPolicyDecision, ctx: DeviceTaskContext) -> dict[str, Any]:
    params = task.get("params") or {}
    op = str(params.get("op") or "library_search")
    if decision.resolved_repo_path is not None:
        provider = LocalRepoSourceProvider(decision.resolved_repo_path, allow_excerpts=decision.allow_excerpts)
        if op == "list_tree":
            res = provider.list_tree(path=str(params.get("path") or ""), max_depth=int(params.get("max_depth") or 3), limit=int(params.get("limit") or 200))
            return {**res, "excerpts_allowed": decision.allow_excerpts}
        if op == "read_skeletons":
            res = provider.read_skeletons(paths=list(params.get("paths") or ()))
            return {**res, "excerpts_allowed": decision.allow_excerpts}
        if op == "read_slices":
            res = provider.read_slices(slices=list(params.get("slices") or ()))
            if not decision.allow_excerpts:
                for sl in res.get("slices") or ():
                    sl.pop("content", None)
            return {**res, "excerpts_allowed": decision.allow_excerpts}
        if op == "search_text":
            res = provider.search_text(query=str(params.get("query") or ""), path_prefix=str(params.get("path_prefix") or ""), limit=int(params.get("limit") or 30))
            if not decision.allow_excerpts:
                for m in res.get("matches") or ():
                    m.pop("excerpt", None)
            return {**res, "excerpts_allowed": decision.allow_excerpts}
        # Default structural search
        idx = RepoStructuralIndex(ctx.ib_home / "index" / f"{decision.resolved_repo_path.name}.sqlite")
        try:
            idx.build_full(decision.resolved_repo_path, repo_key=decision.resolved_repo_path.name)
            hits = idx.search_bm25(str(params.get("query") or ""), limit=int(params.get("top_k") or 8))
        finally:
            idx.close()
        if not decision.allow_excerpts:
            hits = [{"path": h.get("path"), "symbol": h.get("symbol"), "line": h.get("line")} for h in hits]
        return {"hits": hits, "excerpts_allowed": decision.allow_excerpts}

    if decision.resolved_library_path is not None:
        coll = str(params.get("collection") or decision.resolved_library_path.name)
        lib_db = ctx.ib_home / "library-index" / f"{coll}.sqlite"
        with LocalLibraryIndex(lib_db) as lib_idx:
            lib_idx.sync_collection(decision.resolved_library_path)
            hits = lib_idx.search(str(params.get("query") or ""), limit=int(params.get("top_k") or 8))
        return {"hits": hits, "excerpts_allowed": True}

    return {"hits": [], "summary": "No search target resolved", "excerpts_allowed": False}


def _handle_profile_pull(task: dict[str, Any], _decision: LocalPolicyDecision, ctx: DeviceTaskContext) -> dict[str, Any]:
    docs = list_local_profile_docs(ctx.ib_home)
    requested = set(str(p) for p in ((task.get("params") or {}).get("paths") or ()))
    if requested:
        docs = [d for d in docs if d["path"] in requested]
    return {"docs": docs, "summary": f"Prepared {len(docs)} authored document(s)."}


def _handle_sandbox_stub(_task: dict[str, Any], _decision: LocalPolicyDecision, _ctx: DeviceTaskContext) -> dict[str, Any]:
    raise RuntimeError("Sandbox handler requires W3-D `codekit.sandbox` registration.")


def _handle_import_url_stub(_task: dict[str, Any], _decision: LocalPolicyDecision, _ctx: DeviceTaskContext) -> dict[str, Any]:
    raise RuntimeError("source.import_url handler requires W3-F `codekit.git_fetch` registration.")


def _install_default_handlers() -> None:
    defaults: dict[str, TaskHandler] = {
        "project.scan": _handle_project_scan,
        "project.refresh_card": _handle_project_refresh_card,
        "project.deep_dive": _handle_project_deep_dive,
        "project.git_digest": _handle_project_git_digest,
        "knowledge.search": _handle_knowledge_search,
        "profile.pull": _handle_profile_pull,
        "sandbox.verify_code": _handle_sandbox_stub,
        "sandbox.run_repo_tests": _handle_sandbox_stub,
        "source.import_url": _handle_import_url_stub,
    }
    for kind, fn in defaults.items():
        _TASK_HANDLERS.setdefault(kind, fn)


_install_default_handlers()


class DeviceAgentWorker:
    """Outbound long-polling device agent enforcing local policy & fencing leases."""

    def __init__(
        self,
        *,
        ib_home: Path | str | None = None,
        server_url: str | None = None,
        device_token: str | None = None,
        keychain: KeychainStore | None = None,
        client: httpx.Client | None = None,
        on_confirm: Callable[[dict[str, Any], LocalPolicyDecision], bool] | None = None,
    ) -> None:
        self.ib_home = ensure_ib_layout(ib_home)
        cfg = load_config(self.ib_home)
        self.server_url = (server_url or str(cfg.get("server_url") or "")).rstrip("/")
        self.keychain = keychain or KeychainStore(fallback_path=self.ib_home / ".credentials")
        self.device_token = device_token or self.keychain.get_secret("device_token") or ""
        self.state_db = DeviceStateDB(self.ib_home / "device.sqlite")
        self._owns_client = client is None
        self.client = client or httpx.Client(base_url=self.server_url, timeout=35.0)
        self.on_confirm = on_confirm

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.device_token}"}

    def poll_once(self, *, wait: int = 25) -> bool:
        resp = self.client.get("/api/v1/devices/tasks/next", params={"wait": wait}, headers=self._headers())
        if resp.status_code in (401, 403):
            raise PermissionError(f"Device token rejected (HTTP {resp.status_code})")
        resp.raise_for_status()
        task = resp.json().get("task")
        if not task:
            return False

        self.state_db.upsert_task_mirror(task)
        policy = load_device_policy(self.ib_home)
        decision = evaluate_task_policy(task, policy=policy, state_db=self.state_db)
        lease_body = {"lease_token": task["lease_token"], "fencing_token": task["fencing_token"]}

        if decision.action == "reject" or not decision.allowed:
            self.state_db.append_job_log(task["id"], "warn", f"Rejected: {decision.reason_code}")
            self.client.post(
                f"/api/v1/devices/tasks/{task['id']}/reject",
                headers=self._headers(),
                json={**lease_body, "reason": decision.message},
            )
            self.state_db.upsert_task_mirror({**task, "status": "rejected", "error_message": decision.message})
            return True

        if decision.action == "prompt_confirm":
            approved = False
            if self.on_confirm is not None:
                approved = bool(self.on_confirm(task, decision))
                self.state_db.record_approval(
                    task["id"], task["kind"], decision.scope_key, decision="approved" if approved else "rejected"
                )
            if not approved:
                if self.on_confirm is None:
                    self.client.post(
                        f"/api/v1/devices/tasks/{task['id']}/progress",
                        headers=self._headers(),
                        json={**lease_body, "status": "awaiting_local_approval", "progress": {"scope_key": decision.scope_key, "message": decision.message}},
                    )
                    self.state_db.upsert_task_mirror({**task, "status": "awaiting_local_approval"})
                else:
                    self.client.post(
                        f"/api/v1/devices/tasks/{task['id']}/reject",
                        headers=self._headers(),
                        json={**lease_body, "reason": "Declined by local user"},
                    )
                    self.state_db.upsert_task_mirror({**task, "status": "rejected"})
                return True

        return self._execute_task(task, decision, policy)

    def _execute_task(self, task: dict[str, Any], decision: LocalPolicyDecision, policy: dict[str, Any]) -> bool:
        handler = get_task_handler(task["kind"])
        lease_body = {"lease_token": task["lease_token"], "fencing_token": task["fencing_token"]}
        if handler is None:
            self.client.post(
                f"/api/v1/devices/tasks/{task['id']}/fail",
                headers=self._headers(),
                json={**lease_body, "error_message": f"No handler registered for {task['kind']}"},
            )
            return True

        ctx = DeviceTaskContext(
            ib_home=self.ib_home,
            state_db=self.state_db,
            keychain=self.keychain,
            policy=policy,
            server_url=self.server_url,
            device_token=self.device_token,
            client=self.client,
            task=task,
        )
        stop_hb = threading.Event()

        def _hb_loop() -> None:
            while not stop_hb.wait(30.0):
                try:
                    ctx.report_progress(status="leased", progress={"heartbeat": True})
                except Exception:
                    break

        hb_thread = threading.Thread(target=_hb_loop, daemon=True)
        hb_thread.start()
        try:
            result = handler(task, decision, ctx)
            self.client.post(
                f"/api/v1/devices/tasks/{task['id']}/complete",
                headers=self._headers(),
                json={**lease_body, "result": result},
            )
            self.state_db.upsert_task_mirror({**task, "status": "done", "result": result})
            self.state_db.append_job_log(task["id"], "info", "Completed")
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            self.client.post(
                f"/api/v1/devices/tasks/{task['id']}/fail",
                headers=self._headers(),
                json={**lease_body, "error_message": err[:1800]},
            )
            self.state_db.upsert_task_mirror({**task, "status": "failed", "error_message": err[:1800]})
            self.state_db.append_job_log(task["id"], "error", err)
        finally:
            stop_hb.set()
            hb_thread.join(timeout=1.0)
        return True

    def run_forever(self, *, wait: int = 25, stop_event: threading.Event | None = None) -> None:
        stop = stop_event or threading.Event()
        while not stop.is_set():
            try:
                self.poll_once(wait=wait)
            except PermissionError:
                raise
            except Exception:
                stop.wait(2.0)


__all__ = [
    "DeviceAgentWorker",
    "DeviceTaskContext",
    "TaskHandler",
    "get_task_handler",
    "register_task_handler",
]
