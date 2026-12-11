"""InterviewBuddy host-native CLI entrypoint (`pair`, `agent`, `tasks`, `grill`, `push`, `profile`, `byok`, `selfhost`)."""
from __future__ import annotations

import argparse
import getpass
import json
from pathlib import Path
import socket
from typing import Sequence

import httpx
from rich.console import Console
from rich.table import Table

from interviewbuddy_cli.byok_sync import (
    clear_local_key,
    resolve_model_execution_plan,
    set_local_key,
    sync_cloud_byok,
)
from interviewbuddy_cli.device_agent import DeviceAgentWorker
from interviewbuddy_cli.grill import push_project_card, run_grill
from interviewbuddy_cli.keychain import KeychainStore
from interviewbuddy_cli.local_policy import evaluate_task_policy
from interviewbuddy_cli.profile_sync import pull_profile, push_profile
from interviewbuddy_cli.selfhost import run_selfhost_down, run_selfhost_status, run_selfhost_up
from interviewbuddy_cli.state_db import (
    DeviceStateDB,
    ensure_ib_layout,
    load_config,
    load_device_policy,
    save_config,
    save_device_policy,
)

console = Console()


def _load_auth(ib_home: Path) -> tuple[str, str, KeychainStore]:
    cfg = load_config(ib_home)
    server_url = str(cfg.get("server_url") or "http://127.0.0.1:8000").rstrip("/")
    kc = KeychainStore(fallback_path=ib_home / ".credentials")
    tok = kc.get_secret("device_token") or ""
    return server_url, tok, kc


def _cmd_pair(args: argparse.Namespace, ib_home: Path) -> int:
    code = (args.code_opt or args.code_pos or "").strip()
    if not code:
        console.print("[red]Missing 6-digit pairing code (--code 123456 or positional 123456).[/red]")
        return 2
    server_url = (args.server or str(load_config(ib_home).get("server_url") or "http://127.0.0.1:8000")).rstrip("/")
    dev_name = args.name or socket.gethostname() or "Local-Device"
    policy = load_device_policy(ib_home)
    repos = [{"alias": alias} for alias in (policy.get("repos") or {})]
    with httpx.Client(base_url=server_url, timeout=15.0) as client:
        resp = client.post(
            "/api/v1/devices/pair/complete",
            json={"code": code, "device_name": dev_name, "capabilities": ["codekit", "git"], "repos": repos},
        )
        resp.raise_for_status()
        data = resp.json()
        kc = KeychainStore(fallback_path=ib_home / ".credentials")
        kc.set_secret("device_token", data["device_token"])
        save_config(
            ib_home,
            {
                **load_config(ib_home),
                "server_url": server_url,
                "device_id": data["device_id"],
                "device_name": data["name"],
                "workspace_id": data["workspace_id"],
                "byok_sync_enabled": bool(data.get("byok_sync_consented")),
            },
        )
        if data.get("byok_sync_consented"):
            sync_cloud_byok(client, device_token=data["device_token"], keychain=kc)
    console.print(f"[green]Paired device #{data['device_id']} ({data['name']}) with {server_url}[/green]")
    return 0


def _cmd_agent(args: argparse.Namespace, ib_home: Path) -> int:
    server_url, tok, kc = _load_auth(ib_home)
    if not tok:
        console.print("[red]Device not paired yet. Run `interviewbuddy pair --code <code>` first.[/red]")
        return 2
    worker = DeviceAgentWorker(ib_home=ib_home, server_url=server_url, device_token=tok, keychain=kc)
    try:
        if args.once:
            worker.poll_once(wait=args.wait)
        else:
            console.print(f"[cyan]Device agent listening on {server_url} (IB_HOME={ib_home})...[/cyan]")
            worker.run_forever(wait=args.wait)
    finally:
        worker.close()
    return 0


def _cmd_tasks(args: argparse.Namespace, ib_home: Path) -> int:
    db = DeviceStateDB(ib_home / "device.sqlite")
    action = args.tasks_action or "list"
    if action == "list":
        rows = db.list_task_mirrors(status=args.status)
        table = Table(title="Device Tasks (Local Mirror)")
        table.add_column("ID")
        table.add_column("Kind")
        table.add_column("Status")
        table.add_column("Updated")
        for r in rows:
            table.add_row(r["id"], r["kind"], r["status"], r["updated_at"])
        console.print(table)
        return 0

    task = db.get_task_mirror(args.task_id)
    if task is None:
        console.print(f"[red]Task {args.task_id} not found in local mirror.[/red]")
        return 1
    pol = load_device_policy(ib_home)
    decision = evaluate_task_policy(task, policy=pol, state_db=db)
    db.record_approval(task["id"], task["kind"], decision.scope_key, decision="approved" if action == "approve" else "rejected")
    console.print(f"[green]Recorded local decision={action} for task {task['id']}[/green]")
    return 0


def _cmd_grill(args: argparse.Namespace, ib_home: Path) -> int:
    export_path = args.export_card
    if args.export_card_flag and export_path is None:
        export_path = str(Path(args.repo_path).resolve() / "project-card.v1.json")
    res = run_grill(
        args.repo_path,
        deep=args.deep,
        allow_excerpts=args.allow_excerpts,
        export_card_path=export_path,
        index_db_path=ib_home / "index" / f"{Path(args.repo_path).resolve().name}.sqlite",
    )
    console.print_json(data=res["preview"])
    if res["exported_path"]:
        console.print(f"[green]Exported ProjectCard v1 -> {res['exported_path']}[/green]")
    return 0


def _cmd_push(args: argparse.Namespace, ib_home: Path) -> int:
    card_path = Path(args.card_path).expanduser().resolve()
    card = json.loads(card_path.read_text(encoding="utf-8"))
    server_url, tok, _kc = _load_auth(ib_home)
    if not tok:
        console.print("[red]Device not paired yet.[/red]")
        return 2

    def _confirm(preview: dict) -> bool:
        console.print("[bold]ProjectCard Redaction Preview:[/bold]")
        console.print_json(data=preview)
        if args.confirm_push:
            return True
        ans = input("Push this redacted ProjectCard to cloud? [y/N]: ").strip().lower()
        return ans in ("y", "yes")

    res = push_project_card(card, server_url=server_url, device_token=tok, confirm_fn=_confirm)
    console.print(res)
    return 0 if res.get("pushed") else 1


def _cmd_profile(args: argparse.Namespace, ib_home: Path) -> int:
    server_url, tok, _kc = _load_auth(ib_home)
    if not tok:
        console.print("[red]Device not paired yet.[/red]")
        return 2
    with httpx.Client(base_url=server_url, timeout=20.0) as client:
        if args.profile_action == "pull":
            console.print(pull_profile(client, ib_home=ib_home, device_token=tok))
        else:
            console.print(push_profile(client, ib_home=ib_home, device_token=tok, paths=args.paths or None))
    return 0


def _cmd_byok(args: argparse.Namespace, ib_home: Path) -> int:
    server_url, tok, kc = _load_auth(ib_home)
    act = args.byok_action
    if act == "sync":
        if not tok:
            console.print("[red]Device not paired yet.[/red]")
            return 2
        with httpx.Client(base_url=server_url, timeout=15.0) as client:
            console.print(sync_cloud_byok(client, device_token=tok, keychain=kc))
        return 0
    if act == "set":
        api_key = getpass.getpass(f"Enter API key for {args.provider}: ")
        set_local_key(kc, provider=args.provider, api_key=api_key, base_url=args.base_url or "", model=args.model or "")
        console.print(f"[green]Stored local Plan A override key for {args.provider} in keychain.[/green]")
        return 0
    if act == "clear":
        clear_local_key(kc, provider=args.provider)
        console.print(f"[green]Cleared local override key for {args.provider}.[/green]")
        return 0
    if act == "relay":
        cfg = load_config(ib_home)
        cfg["plan_b_cloud_relay"] = bool(args.enable)
        save_config(ib_home, cfg)
        console.print(f"plan_b_cloud_relay={cfg['plan_b_cloud_relay']}")
        return 0
    plan = resolve_model_execution_plan(ib_home, kc)
    console.print({"plan": plan.plan, "source": plan.source, "provider": plan.provider, "model": plan.model, "direct": plan.direct_vendor_call, "warning": plan.warning})
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="interviewbuddy", description="InterviewBuddy Host-Native Device CLI")
    p.add_argument("--ib-home", default=None, help="Override IB_HOME data directory")
    sub = p.add_subparsers(dest="command", required=True)

    p_pair = sub.add_parser("pair", help="Pair this device with a 6-digit pairing code")
    p_pair.add_argument("code_pos", nargs="?", default=None)
    p_pair.add_argument("--code", dest="code_opt", default=None)
    p_pair.add_argument("--server", default=None)
    p_pair.add_argument("--name", default=None)

    p_dev = sub.add_parser("device", help="Device subcommands")
    dev_sub = p_dev.add_subparsers(dest="device_sub", required=True)
    p_dp = dev_sub.add_parser("pair")
    p_dp.add_argument("code_pos", nargs="?", default=None)
    p_dp.add_argument("--code", dest="code_opt", default=None)
    p_dp.add_argument("--server", default=None)
    p_dp.add_argument("--name", default=None)

    p_agent = sub.add_parser("agent", help="Run outbound device mailbox worker")
    p_agent.add_argument("--once", action="store_true")
    p_agent.add_argument("--wait", type=int, default=25)

    p_tasks = sub.add_parser("tasks", help="Inspect or approve local mirrored device tasks")
    p_tasks.add_argument("tasks_action", nargs="?", choices=["list", "approve", "reject"], default="list")
    p_tasks.add_argument("task_id", nargs="?", default=None)
    p_tasks.add_argument("--status", default=None)

    p_grill = sub.add_parser("grill", help="Analyze a local repository and optionally export ProjectCard v1")
    p_grill.add_argument("repo_path")
    p_grill.add_argument("--deep", action="store_true")
    p_grill.add_argument("--allow-excerpts", action="store_true")
    p_grill.add_argument("--export-card", dest="export_card", nargs="?", const="project-card.v1.json", default=None)
    p_grill.add_argument("--export-card-flag", action="store_true", help=argparse.SUPPRESS)

    p_push = sub.add_parser("push", help="Preview redaction and push ProjectCard v1 to server")
    p_push.add_argument("card_path", nargs="?", default="project-card.v1.json")
    p_push.add_argument("--yes", dest="confirm_push", action="store_true")

    p_prof = sub.add_parser("profile", help="Sync authored profile documents")
    p_prof.add_argument("profile_action", choices=["pull", "push"])
    p_prof.add_argument("--path", dest="paths", action="append", default=[])

    p_byok = sub.add_parser("byok", help="Manage Plan C/A/B BYOK sync & overrides")
    p_byok.add_argument("byok_action", choices=["sync", "set", "clear", "relay", "status"])
    p_byok.add_argument("provider", nargs="?", default="deepseek")
    p_byok.add_argument("--base-url", default="")
    p_byok.add_argument("--model", default="")
    p_byok.add_argument("--enable", action="store_true")

    p_sh = sub.add_parser("selfhost", help="Self-hosted T2 loopback lifecycle (`up`, `down`, `status`)")
    sh_sub = p_sh.add_subparsers(dest="selfhost_action", required=True)

    p_sh_up = sh_sub.add_parser("up", help="Start self-hosted stack, pair host CLI agent, and open onboarding")
    p_sh_up.add_argument("--url", default="http://127.0.0.1:8000")
    p_sh_up.add_argument("--web-url", default=None)
    p_sh_up.add_argument("--code", default=None)
    p_sh_up.add_argument("--name", default=None)
    p_sh_up.add_argument("--env-file", default=None)
    p_sh_up.add_argument("--project-dir", default=None)
    p_sh_up.add_argument("--hardened", action="store_true")
    p_sh_up.add_argument("--no-agent", dest="start_agent", action="store_false", default=True)
    p_sh_up.add_argument("--open-browser", dest="open_browser", action="store_true", default=True)
    p_sh_up.add_argument("--no-browser", dest="open_browser", action="store_false")
    p_sh_up.add_argument("--wait-seconds", type=float, default=60.0)

    p_sh_down = sh_sub.add_parser("down", help="Stop self-hosted Docker Compose stack")
    p_sh_down.add_argument("--env-file", default=None)
    p_sh_down.add_argument("--project-dir", default=None)
    p_sh_down.add_argument("--volumes", action="store_true")

    p_sh_status = sh_sub.add_parser("status", help="Inspect self-hosted readiness and pairing status")
    p_sh_status.add_argument("--url", default="http://127.0.0.1:8000")
    p_sh_status.add_argument("--web-url", default=None)
    p_sh_status.add_argument("--env-file", default=None)
    p_sh_status.add_argument("--project-dir", default=None)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ib_home = ensure_ib_layout(args.ib_home)
    cmd = args.command
    if cmd == "pair" or (cmd == "device" and args.device_sub == "pair"):
        return _cmd_pair(args, ib_home)
    if cmd == "agent":
        return _cmd_agent(args, ib_home)
    if cmd == "tasks":
        return _cmd_tasks(args, ib_home)
    if cmd == "grill":
        args.export_card_flag = args.export_card is not None
        return _cmd_grill(args, ib_home)
    if cmd == "push":
        return _cmd_push(args, ib_home)
    if cmd == "profile":
        return _cmd_profile(args, ib_home)
    if cmd == "byok":
        return _cmd_byok(args, ib_home)
    if cmd == "selfhost":
        if args.selfhost_action == "up":
            res = run_selfhost_up(
                server_url=args.url,
                web_url=args.web_url,
                ib_home=ib_home,
                env_file=args.env_file,
                project_dir=args.project_dir,
                pairing_code=args.code,
                hardened=args.hardened,
                start_agent=args.start_agent,
                open_browser=args.open_browser,
                device_name=args.name,
                wait_seconds=args.wait_seconds,
            )
            console.print(
                f"[green]Self-hosted InterviewBuddy ready[/green] "
                f"API={res['server_url']} Web={res['onboarding_url']} "
                f"Device=#{res['device']['device_id']} ({res['device']['name']}) "
                f"AgentStarted={res['agent_started']}"
            )
            console.print(res["mcp_instructions"])
            return 0
        if args.selfhost_action == "down":
            res = run_selfhost_down(
                env_file=args.env_file,
                ib_home=ib_home,
                project_dir=args.project_dir,
                remove_volumes=args.volumes,
            )
            console.print(f"[yellow]Stopped self-hosted services (env={res['env_file']})[/yellow]")
            return 0
        res = run_selfhost_status(
            server_url=args.url,
            web_url=args.web_url,
            env_file=args.env_file,
            ib_home=ib_home,
            project_dir=args.project_dir,
        )
        console.print(
            f"Ready={res['ready']} Paired={res['paired']} Device={res['device_id']} "
            f"Profile={res['security_profile']} API={res['server_url']}"
        )
        console.print(res["mcp_instructions"])
        return 0 if res["ready"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
