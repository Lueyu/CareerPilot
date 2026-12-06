"""Local Zero-Secret Antigravity RSI CLI (`scripts/rsi/rsi_cli.py`, M4).

Bridges remote ECS (or local personal) Owner-Token redacted APIs with the local Antigravity
RSI loop, Git Experiment Ledger (`docs/rsi/ledger.jsonl`), and offline dev regression set.

Security guarantees:
- Never hardcodes or persists tokens/secrets to disk or stdout.
- Reads Owner Token exclusively from environment variable (`CAREERPILOT_OWNER_TOKEN` by default).
- Defensively redacts sensitive patterns before writing any pulled Bad Case to git-tracked dev fixtures.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener, urlopen

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LEDGER_PATH = REPO_ROOT / "docs" / "rsi" / "ledger.jsonl"
DEFAULT_DEV_CASES_PATH = REPO_ROOT / "server" / "acceptance" / "rsi_regression" / "dev" / "cases.jsonl"
DEFAULT_RUNS_DIR = REPO_ROOT / ".agent-runs" / "rsi"


def _resolve_main_repo_root(repo_root: Path = REPO_ROOT) -> Path:
    """Resolve main checkout root even when invoked from inside a git worktree."""
    dot_git = repo_root / ".git"
    if dot_git.is_file():
        try:
            text = dot_git.read_text(encoding="utf-8").strip()
            if text.startswith("gitdir:"):
                gitdir = Path(text.split(":", 1)[1].strip())
                if not gitdir.is_absolute():
                    gitdir = (repo_root / gitdir).resolve()
                # <main>/.git/worktrees/<name> -> parents[2] is <main>
                if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
                    return gitdir.parent.parent.parent
        except Exception:
            pass
    return repo_root


def _default_personal_path(filename: str) -> Path:
    local = REPO_ROOT / "personal" / filename
    if local.is_file():
        return local
    main_root = _resolve_main_repo_root(REPO_ROOT)
    candidate = main_root / "personal" / filename
    if candidate.is_file():
        return candidate
    return local


DEFAULT_ECS_CONFIG_PATH = _default_personal_path("ecs-cloud.local.json")
DEFAULT_SECRETS_ENV_PATH = _default_personal_path("rsi-secrets.local.env")


def load_local_secrets_env(secrets_path: Path | None = None) -> int:
    """Load gitignored local RSI secrets into os.environ (never overwrites existing vars, never prints values)."""
    target = secrets_path or _default_personal_path("rsi-secrets.local.env")
    if not target.is_file():
        return 0
    loaded = 0
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        k = key.strip()
        v = val.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v
            loaded += 1
    return loaded

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(bearer\s+)[a-z0-9._\-]{12,}"), r"\1[REDACTED]"),
    (re.compile(r"\bsk-[a-zA-Z0-9_\-]{12,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[^\s'\",;]{8,}['\"]?"), r"\1=[REDACTED]"),
    (re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[REDACTED_PHONE]"),
)

_SENSITIVE_KEYS = frozenset({"api_key", "apikey", "token", "authorization", "password", "secret", "cookie"})


def redact_text(value: str, *, max_len: int = 1200) -> str:
    out = value
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    if len(out) > max_len:
        out = out[:max_len] + "...[TRUNCATED]"
    return out


def redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [redact_obj(x) for x in obj]
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in _SENSITIVE_KEYS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_obj(v)
        return cleaned
    return obj


def discover_base_url(
    explicit_base_url: str | None = None,
    *,
    ecs_config_path: Path = DEFAULT_ECS_CONFIG_PATH,
) -> str:
    """Resolve target base URL: CLI arg > CAREERPILOT_RSI_BASE_URL > ecs-cloud.local.json > localhost."""
    if explicit_base_url:
        return explicit_base_url.rstrip("/")
    env_url = os.environ.get("CAREERPILOT_RSI_BASE_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    if ecs_config_path.is_file():
        try:
            cfg = json.loads(ecs_config_path.read_text(encoding="utf-8"))
            # Unfiled ICP domains in Mainland China are blocked at SNI; prefer direct HTTPS publicIp:port.
            icp_filed = cfg.get("icpFiled")
            public_ip = str(cfg.get("publicIp") or "").strip()
            port = cfg.get("port")
            if icp_filed is False and public_ip:
                port_suffix = f":{int(port)}" if port else ""
                return f"https://{public_ip}{port_suffix}".rstrip("/")
            for key in ("base_url", "api_base_url", "url", "domain", "host"):
                val = str(cfg.get(key) or "").strip()
                if val:
                    if not val.startswith(("http://", "https://")):
                        val = f"https://{val}"
                    return val.rstrip("/")
        except Exception:
            pass
    return "http://127.0.0.1:8000"


def _is_raw_ip_host(host: str | None) -> bool:
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _should_use_insecure_ip_tls(url: str, *, ecs_config_path: Path = DEFAULT_ECS_CONFIG_PATH) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not _is_raw_ip_host(parsed.hostname):
        return False
    if os.environ.get("CAREERPILOT_RSI_INSECURE_IP", "").strip().lower() in {"1", "true", "yes"}:
        return True
    if ecs_config_path.is_file():
        try:
            cfg = json.loads(ecs_config_path.read_text(encoding="utf-8"))
            if cfg.get("icpFiled") is False and str(cfg.get("publicIp") or "").strip() == parsed.hostname:
                return True
        except Exception:
            pass
    return False


def _http_json(
    method: str,
    url: str,
    *,
    token: str | None,
    workspace: str | None = None,
    body: Mapping[str, Any] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    headers = {"Accept": "application/json"}
    if token:
        headers["X-Api-Token"] = token
        headers["Authorization"] = f"Bearer {token}"
    if workspace:
        headers["X-Workspace"] = workspace
    data: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=data, headers=headers, method=method.upper())
    parsed = urlparse(url)
    bypass_proxy = parsed.hostname in {"127.0.0.1", "localhost", "::1"} or _is_raw_ip_host(parsed.hostname)
    insecure_ip = _should_use_insecure_ip_tls(url)
    try:
        if bypass_proxy or insecure_ip:
            handlers: list[Any] = []
            if bypass_proxy:
                handlers.append(ProxyHandler({}))
            if insecure_ip:
                handlers.append(HTTPSHandler(context=ssl._create_unverified_context()))
            opener = build_opener(*handlers)
            resp_ctx = opener.open(req, timeout=timeout)
        else:
            resp_ctx = urlopen(req, timeout=timeout)
        with resp_ctx as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {exc.code} {method} {url}: {err_text}") from exc
    except URLError as exc:
        raise RuntimeError(f"Network error {method} {url}: {exc.reason}") from exc


def load_ledger(ledger_path: Path = DEFAULT_LEDGER_PATH) -> list[dict[str, Any]]:
    if not ledger_path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        entries.append(json.loads(text))
    return entries


def compute_cooldown_domains(entries: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Return `{domain: reason}` for any domain locked in COOLDOWN.

    Rule (Q12):
    - Last recorded run in domain ended in `ROLLED_BACK` -> COOLDOWN
    - Last 2 consecutive runs in domain ended in `DISCARDED` (or `DISCARD`) -> COOLDOWN
    """
    by_domain: dict[str, list[str]] = defaultdict(list)
    for row in entries:
        dom = str(row.get("target_domain") or "").strip().lower()
        verdict = str(row.get("verdict") or "").strip().upper()
        if dom and verdict:
            by_domain[dom].append(verdict)

    cooled: dict[str, str] = {}
    for dom, verdicts in by_domain.items():
        if not verdicts:
            continue
        if verdicts[-1] == "ROLLED_BACK":
            cooled[dom] = "last_run_rolled_back"
        elif len(verdicts) >= 2 and all(v in {"DISCARD", "DISCARDED"} for v in verdicts[-2:]):
            cooled[dom] = "two_consecutive_discards"
    return cooled


def _infer_domain(bc: Mapping[str, Any]) -> str:
    src = str(bc.get("source") or "")
    cat = str(bc.get("category") or "")
    kind = str(bc.get("target_kind") or "")
    tags = [str(t).lower() for t in (bc.get("failure_tags") or [])]
    reason_tag = str(bc.get("reason_tag") or "").lower()

    if cat == "rag_miss" or any("hallucinat" in t or "faithfulness" in t or "citation" in t for t in tags):
        return "rag"
    if cat == "routing_low_conf" or any("route" in t or "intent" in t for t in tags):
        return "routing"
    if cat == "exam_scoring" or kind == "exam_scoring":
        return "scoring"
    if any("tool" in t or "loop" in t or "budget" in t for t in tags):
        return "react"
    if kind == "exam_generation" or cat in {"exam_gen", "exam_generation"}:
        return "prompt"
    if reason_tag in {"inaccurate", "off_topic", "too_verbose", "missing_context"}:
        return "prompt"
    if cat == "study_chat" or src == "online_judge":
        return "prompt"
    return "workflow"


def _case_severity_weight(bc: Mapping[str, Any]) -> float:
    src = str(bc.get("source") or "")
    if src == "system_diagnostic":
        outcome = str(bc.get("outcome") or "")
        return 3.0 if outcome == "failed" else 2.0
    if src == "online_judge":
        score = float(bc.get("overall_score") or 3.0)
        return 3.0 if score <= 2.0 else 2.0
    if src == "user_feedback_down":
        return 2.5
    return 1.5


def triage_pull_bundle(
    bundle: Mapping[str, Any],
    *,
    ledger_entries: Sequence[Mapping[str, Any]] = (),
    top_k: int = 3,
    distinct_domains: bool = False,
) -> dict[str, Any]:
    """Deterministic failure clustering -> Top-K single-variable candidate hypotheses (cooldown-aware)."""
    cooldowns = compute_cooldown_domains(ledger_entries)
    bad_cases = bundle.get("bad_cases") or []
    clusters: dict[tuple[str, str], dict[str, Any]] = {}

    for bc in bad_cases:
        if not isinstance(bc, Mapping):
            continue
        dom = _infer_domain(bc)
        tags = bc.get("failure_tags") or []
        label = (
            str(tags[0])
            if isinstance(tags, list) and tags
            else str(bc.get("error_code") or bc.get("reason_tag") or bc.get("category") or bc.get("target_kind") or "general")
        )
        key = (dom, label)
        entry = clusters.setdefault(
            key,
            {
                "target_domain": dom,
                "failure_signature": label,
                "count": 0,
                "weighted_score": 0.0,
                "sample_case_keys": [],
                "recommended_tier": "tier1_config" if dom in {"prompt", "react", "rag"} else "tier2_release",
            },
        )
        entry["count"] += 1
        entry["weighted_score"] = round(entry["weighted_score"] + _case_severity_weight(bc), 2)
        ck = str(bc.get("case_key") or "")
        if ck and len(entry["sample_case_keys"]) < 5:
            entry["sample_case_keys"].append(ck)

    ranked = sorted(clusters.values(), key=lambda x: (-x["weighted_score"], -x["count"], x["target_domain"]))
    candidates: list[dict[str, Any]] = []
    skipped_cooldown: list[dict[str, Any]] = []

    def _retrieve_history(domain: str, signature: str, limit: int = 5) -> list[dict[str, Any]]:
        sig_low = signature.lower()
        scored: list[tuple[int, int, dict[str, Any]]] = []
        for idx, row in enumerate(ledger_entries):
            if str(row.get("target_domain") or "").strip().lower() != domain:
                continue
            hyp = str(row.get("hypothesis") or "")
            notes = str(row.get("notes") or "")
            sig_hit = 1 if (sig_low and (sig_low in hyp.lower() or sig_low in notes.lower())) else 0
            scored.append(
                (
                    sig_hit,
                    idx,
                    {
                        "run_id": row.get("run_id"),
                        "verdict": row.get("verdict"),
                        "hypothesis": hyp[:200],
                        "metrics": row.get("metrics") or {},
                        "notes": notes[:200],
                    },
                )
            )
        scored.sort(key=lambda x: (-x[0], -x[1]))
        return [item[2] for item in scored[:limit]]

    seen_domains: set[str] = set()
    for item in ranked:
        dom = item["target_domain"]
        history = _retrieve_history(dom, item["failure_signature"])
        if dom in cooldowns:
            skipped_cooldown.append({**item, "cooldown_reason": cooldowns[dom], "historical_attempts": history})
            continue
        if distinct_domains and dom in seen_domains:
            continue
        if len(candidates) < top_k:
            seen_domains.add(dom)
            candidates.append(
                {
                    **item,
                    "historical_attempts": history,
                    "single_variable_hypothesis": (
                        f"Address `{item['failure_signature']}` in `{dom}` domain "
                        f"({item['count']} observed bad cases) via one focused {item['recommended_tier']} change."
                    ),
                }
            )

    ux_items = [
        item for item in (bundle.get("ux_feedback") or [])
        if isinstance(item, Mapping)
    ]
    if not ux_items:
        ux_items = [
            bc for bc in bad_cases
            if isinstance(bc, Mapping)
            and bc.get("source") == "user_feedback_down"
            and (str(bc.get("reason_tag") or "") in {"context_lost", "ux_friction"} or bool(str(bc.get("note") or "").strip()))
        ]
    ux_by_tag: dict[str, int] = {}
    for ux in ux_items:
        tag = str(ux.get("reason_tag") or "note_only")
        ux_by_tag[tag] = ux_by_tag.get(tag, 0) + 1

    return {
        "total_bad_cases": len(bad_cases),
        "cooldown_domains": cooldowns,
        "skipped_by_cooldown": skipped_cooldown,
        "top_candidates": candidates,
        "ux_feedback_dossier": {
            "count": len(ux_items),
            "by_reason_tag": ux_by_tag,
            "friction_counts": dict(bundle.get("ux_friction_counts") or {}),
            "positive_golden_count": len(bundle.get("positive_goldens") or []),
            "samples": [
                {
                    "case_key": u.get("case_key"),
                    "reason_tag": u.get("reason_tag"),
                    "note": str(u.get("note") or "")[:240],
                }
                for u in ux_items[:10]
            ],
        },
    }


def promote_bad_cases(
    bad_cases: Sequence[Mapping[str, Any]],
    *,
    dev_cases_path: Path = DEFAULT_DEV_CASES_PATH,
    only_case_keys: set[str] | None = None,
    blind_dir: Path | None = None,
    max_blind_overlap: float = 0.35,
) -> dict[str, Any]:
    """Defensively redact, blind-leakage-filter, and deduplicate Bad Cases into `dev/cases.jsonl`."""
    dev_cases_path.parent.mkdir(parents=True, exist_ok=True)
    resolved_blind_dir = blind_dir if blind_dir is not None else (dev_cases_path.parent.parent / "blind")
    blind_gram_sets: list[set[str]] = []
    blind_cases_file = resolved_blind_dir / "cases.jsonl"
    if blind_cases_file.is_file():
        for bl in blind_cases_file.read_text(encoding="utf-8").splitlines():
            bt = bl.strip()
            if not bt:
                continue
            try:
                bc_obj = json.loads(bt)
                b_txt = re.sub(r"\s+", " ", json.dumps(bc_obj.get("input") or bc_obj.get("prompt") or bc_obj.get("question") or bc_obj, ensure_ascii=False).lower()).strip()
                if len(b_txt) >= 5:
                    blind_gram_sets.append({b_txt[i : i + 5] for i in range(len(b_txt) - 4)})
            except Exception:
                continue

    def _overlaps_blind(record_obj: Mapping[str, Any]) -> bool:
        if not blind_gram_sets:
            return False
        cand_txt = re.sub(
            r"\s+",
            " ",
            f"{record_obj.get('summary') or ''} {json.dumps(record_obj.get('input') or {}, ensure_ascii=False)}".lower(),
        ).strip()
        if len(cand_txt) < 10:
            return False
        c_grams = {cand_txt[i : i + 5] for i in range(len(cand_txt) - 4)}
        for bg in blind_gram_sets:
            inter = len(c_grams & bg)
            if inter > 0 and (inter / min(len(c_grams), len(bg))) > max_blind_overlap:
                return True
        return False

    existing_keys: set[str] = set()
    if dev_cases_path.is_file():
        for line in dev_cases_path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if not text:
                continue
            try:
                existing_keys.add(str(json.loads(text).get("case_key") or ""))
            except Exception:
                continue

    added: list[str] = []
    skipped_dup: list[str] = []
    skipped_blind: list[str] = []
    lines_to_append: list[str] = []

    for bc in bad_cases:
        if not isinstance(bc, Mapping):
            continue
        case_key = str(bc.get("case_key") or "").strip()
        if not case_key:
            continue
        if only_case_keys is not None and case_key not in only_case_keys:
            continue
        if case_key in existing_keys:
            skipped_dup.append(case_key)
            continue

        record = redact_obj(
            {
                "case_key": case_key,
                "source": bc.get("source"),
                "target_domain": _infer_domain(bc),
                "target_kind": bc.get("target_kind") or bc.get("category") or "study_chat",
                "severity": "high" if _case_severity_weight(bc) >= 2.5 else "medium",
                "failure_tags": bc.get("failure_tags") or ([bc["reason_tag"]] if bc.get("reason_tag") else []),
                "summary": bc.get("rationale") or bc.get("note") or bc.get("error_code") or "promoted_prod_bad_case",
                "input": bc.get("snapshot") or bc.get("repro_excerpt") or {"message_id": bc.get("message_id")},
                "promoted_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        if _overlaps_blind(record):
            skipped_blind.append(case_key)
            continue
        lines_to_append.append(json.dumps(record, ensure_ascii=False))
        existing_keys.add(case_key)
        added.append(case_key)

    if lines_to_append:
        with dev_cases_path.open("a", encoding="utf-8", newline="\n") as fh:
            for ln in lines_to_append:
                fh.write(ln + "\n")

    return {
        "added": added,
        "skipped_duplicates": skipped_dup,
        "skipped_blind_overlap": skipped_blind,
        "path": str(dev_cases_path),
    }


def append_ledger_entry(
    entry: Mapping[str, Any],
    *,
    ledger_path: Path = DEFAULT_LEDGER_PATH,
) -> dict[str, Any]:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "run_id": str(entry["run_id"]),
        "ts": str(entry.get("ts") or datetime.now(timezone.utc).isoformat()),
        "tier": str(entry["tier"]),
        "target_domain": str(entry["target_domain"]),
        "hypothesis": str(entry["hypothesis"]),
        "branch": str(entry.get("branch") or ""),
        "verdict": str(entry["verdict"]).upper(),
        "release_sha": entry.get("release_sha"),
        "experiment_id": entry.get("experiment_id"),
        "metrics": entry.get("metrics") or {},
        "notes": str(entry.get("notes") or ""),
    }
    with ledger_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(redact_obj(record), ensure_ascii=False) + "\n")
    return record


def cmd_pull(args: argparse.Namespace) -> int:
    base_url = discover_base_url(args.base_url)
    token = os.environ.get(args.token_env, "").strip() or None
    runs_dir: Path = args.runs_dir
    cursor_path = runs_dir / "cursor.json"
    since = args.since
    if since is None and not args.no_cursor and cursor_path.is_file():
        try:
            since = json.loads(cursor_path.read_text(encoding="utf-8")).get("next_cursor")
        except Exception:
            since = None

    params: dict[str, Any] = {"days": args.days, "limit": args.limit}
    if since:
        params["since"] = since
    url = f"{base_url}/api/v1/ops/rsi/pull?{urlencode(params)}"
    bundle = _http_json("GET", url, token=token, workspace=args.workspace)

    pulls_dir = runs_dir / "pulls"
    pulls_dir.mkdir(parents=True, exist_ok=True)
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = args.output or (pulls_dir / f"pull-{ts_slug}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if bundle.get("next_cursor") and not args.no_cursor:
        cursor_path.parent.mkdir(parents=True, exist_ok=True)
        cursor_path.write_text(
            json.dumps(
                {"next_cursor": bundle["next_cursor"], "updated_at": datetime.now(timezone.utc).isoformat()},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    print(
        json.dumps(
            {
                "ok": True,
                "saved_to": str(out_path),
                "bad_case_count": len(bundle.get("bad_cases") or []),
                "next_cursor": bundle.get("next_cursor"),
                "current_release_sha": bundle.get("current_release_sha"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_triage(args: argparse.Namespace) -> int:
    input_path: Path | None = args.input
    if input_path is None:
        pulls_dir = args.runs_dir / "pulls"
        files = sorted(pulls_dir.glob("pull-*.json")) if pulls_dir.is_dir() else []
        if not files:
            raise SystemExit("No pull bundle found. Run `rsi_cli.py pull` first or pass --input.")
        input_path = files[-1]

    bundle = json.loads(input_path.read_text(encoding="utf-8"))
    ledger = load_ledger(args.ledger)
    result = triage_pull_bundle(
        bundle,
        ledger_entries=ledger,
        top_k=args.top_k,
        distinct_domains=bool(getattr(args, "distinct_domains", False)),
    )
    result["source_bundle"] = str(input_path)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_promote_badcase(args: argparse.Namespace) -> int:
    bundle = json.loads(args.input.read_text(encoding="utf-8"))
    only_keys = set(args.case_key) if args.case_key else None
    res = promote_bad_cases(
        bundle.get("bad_cases") or [],
        dev_cases_path=args.dev_cases,
        only_case_keys=only_keys,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_gate(args: argparse.Namespace) -> int:
    gate_script = REPO_ROOT / "server" / "acceptance" / "rsi_gate.py"
    cmd = [sys.executable, str(gate_script), *args.gate_args]
    proc = subprocess.run(cmd)
    return proc.returncode


def cmd_experiment(args: argparse.Namespace) -> int:
    base_url = discover_base_url(args.base_url)
    token = os.environ.get(args.token_env, "").strip() or None
    if args.exp_action == "list":
        res = _http_json("GET", f"{base_url}/api/v1/ops/rsi/experiments", token=token, workspace=args.workspace)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.exp_action == "create":
        payload = json.loads(args.payload_file.read_text(encoding="utf-8"))
        res = _http_json(
            "POST", f"{base_url}/api/v1/ops/rsi/experiments", token=token, workspace=args.workspace, body=payload
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.exp_action == "transition":
        if not args.confirm:
            raise SystemExit("Refusing experiment transition without --confirm flag.")
        body: dict[str, Any] = {"target_status": args.target_status}
        if args.reason:
            body["reason"] = args.reason
        res = _http_json(
            "POST",
            f"{base_url}/api/v1/ops/rsi/experiments/{args.exp_id}/transition",
            token=token,
            workspace=args.workspace,
            body=body,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 1


def _load_today_gate_spend_cny(spend_log_path: Path) -> float:
    if not spend_log_path.is_file():
        return 0.0
    from datetime import timedelta

    today = (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d")
    total = 0.0
    for line in spend_log_path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            row = json.loads(text)
            if str(row.get("day_utc8") or "") == today:
                total += max(0.0, float(row.get("cost_cny") or 0.0))
        except Exception:
            continue
    return round(total, 6)


def build_optimization_queue(
    bundle: Mapping[str, Any],
    *,
    ledger_entries: Sequence[Mapping[str, Any]] = (),
    max_items: int = 5,
    daily_budget_cny: float = 200.0,
    source_bundle: str = "",
) -> dict[str, Any]:
    """Create a deterministic serial optimization queue (at most 1 item per distinct domain)."""
    tri = triage_pull_bundle(
        bundle,
        ledger_entries=ledger_entries,
        top_k=max(1, int(max_items)),
        distinct_domains=True,
    )
    batch_id = datetime.now(timezone.utc).strftime("batch-%Y%m%d-%H%M%S")
    items: list[dict[str, Any]] = []
    for idx, cand in enumerate(tri["top_candidates"], start=1):
        items.append(
            {
                "index": idx,
                "status": "PENDING",
                "target_domain": cand["target_domain"],
                "failure_signature": cand["failure_signature"],
                "recommended_tier": cand["recommended_tier"],
                "count": cand["count"],
                "weighted_score": cand["weighted_score"],
                "sample_case_keys": cand["sample_case_keys"],
                "single_variable_hypothesis": cand["single_variable_hypothesis"],
                "historical_attempts": cand.get("historical_attempts") or [],
                "verdict": None,
                "branch": None,
                "report_path": None,
                "cost_cny": 0.0,
                "notes": "",
            }
        )
    return {
        "schema": "careerpilot.rsi_batch_queue.v1",
        "batch_id": batch_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_bundle": source_bundle,
        "daily_budget_cny": float(daily_budget_cny),
        "cooldown_domains": tri["cooldown_domains"],
        "skipped_by_cooldown": tri["skipped_by_cooldown"],
        "items": items,
    }


def pop_next_queue_item(
    queue_state: dict[str, Any],
    *,
    ledger_entries: Sequence[Mapping[str, Any]] = (),
    spent_today_cny: float = 0.0,
) -> dict[str, Any]:
    """Return the next eligible PENDING item in order, auto-skipping newly cooled domains & pausing on budget."""
    budget_cap = float(queue_state.get("daily_budget_cny") or 200.0)
    remaining = round(max(0.0, budget_cap - float(spent_today_cny)), 4)
    if remaining <= 0.0:
        return {
            "status": "BUDGET_EXHAUSTED",
            "spent_today_cny": round(float(spent_today_cny), 4),
            "daily_budget_cny": budget_cap,
            "remaining_budget_cny": 0.0,
            "item": None,
        }

    cooldowns = compute_cooldown_domains(ledger_entries)
    for item in queue_state.get("items") or []:
        if item.get("status") != "PENDING":
            continue
        dom = str(item.get("target_domain") or "").strip().lower()
        if dom in cooldowns:
            item["status"] = "SKIPPED_COOLDOWN"
            item["notes"] = f"auto_skipped:{cooldowns[dom]}"
            continue
        item["status"] = "IN_PROGRESS"
        item["started_at"] = datetime.now(timezone.utc).isoformat()
        return {
            "status": "READY",
            "spent_today_cny": round(float(spent_today_cny), 4),
            "daily_budget_cny": budget_cap,
            "remaining_budget_cny": remaining,
            "item": item,
        }

    return {
        "status": "QUEUE_COMPLETED",
        "spent_today_cny": round(float(spent_today_cny), 4),
        "daily_budget_cny": budget_cap,
        "remaining_budget_cny": remaining,
        "item": None,
    }


def mark_queue_item_completed(
    queue_state: dict[str, Any],
    *,
    item_index: int,
    verdict: str,
    branch: str = "",
    report_path: str = "",
    cost_cny: float = 0.0,
    notes: str = "",
) -> dict[str, Any]:
    """Record completion verdict, branch, and report path for a queue item."""
    for item in queue_state.get("items") or []:
        if int(item.get("index") or 0) == int(item_index):
            v = verdict.strip().upper()
            item["status"] = v
            item["verdict"] = v
            item["branch"] = branch
            item["report_path"] = report_path
            item["cost_cny"] = round(max(0.0, float(cost_cny)), 6)
            item["notes"] = notes
            item["completed_at"] = datetime.now(timezone.utc).isoformat()
            return item
    raise ValueError(f"Queue item index {item_index} not found")


def cmd_queue(args: argparse.Namespace) -> int:
    queue_path = args.queue_file or (args.runs_dir / "queue.json")
    spend_log = args.spend_log or (args.runs_dir / "gate_spend.jsonl")
    ledger = load_ledger(args.ledger)

    if args.queue_action == "init":
        input_path: Path | None = args.input
        if input_path is None:
            pulls_dir = args.runs_dir / "pulls"
            files = sorted(pulls_dir.glob("pull-*.json")) if pulls_dir.is_dir() else []
            if not files:
                raise SystemExit("No pull bundle found. Run `rsi_cli.py pull` first or pass --input.")
            input_path = files[-1]
        bundle = json.loads(input_path.read_text(encoding="utf-8"))
        q = build_optimization_queue(
            bundle,
            ledger_entries=ledger,
            max_items=args.max_items,
            daily_budget_cny=args.daily_budget_cny,
            source_bundle=str(input_path),
        )
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        queue_path.write_text(json.dumps(q, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(q, ensure_ascii=False, indent=2))
        return 0

    if not queue_path.is_file():
        raise SystemExit(f"Queue file not found: {queue_path}. Run `rsi_cli.py queue init` first.")
    q = json.loads(queue_path.read_text(encoding="utf-8"))

    if args.queue_action == "next":
        spent = _load_today_gate_spend_cny(spend_log)
        res = pop_next_queue_item(q, ledger_entries=ledger, spent_today_cny=spent)
        queue_path.write_text(json.dumps(q, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["status"] == "READY" else 2

    if args.queue_action == "complete":
        updated = mark_queue_item_completed(
            q,
            item_index=args.item_index,
            verdict=args.verdict,
            branch=args.branch or "",
            report_path=args.report or "",
            cost_cny=args.cost_cny or 0.0,
            notes=args.notes or "",
        )
        queue_path.write_text(json.dumps(q, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(updated, ensure_ascii=False, indent=2))
        return 0

    # status
    spent = _load_today_gate_spend_cny(spend_log)
    cap = float(q.get("daily_budget_cny") or 200.0)
    by_status = Counter(str(i.get("status") or "") for i in (q.get("items") or []))
    print(
        json.dumps(
            {
                "batch_id": q.get("batch_id"),
                "queue_file": str(queue_path),
                "total_items": len(q.get("items") or []),
                "by_status": dict(by_status),
                "spent_today_cny": spent,
                "remaining_budget_cny": round(max(0.0, cap - spent), 4),
                "items": q.get("items") or [],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    if args.ledger_action == "append":
        metrics = json.loads(args.metrics_json) if args.metrics_json else {}
        rec = append_ledger_entry(
            {
                "run_id": args.run_id,
                "tier": args.tier,
                "target_domain": args.domain,
                "hypothesis": args.hypothesis,
                "branch": args.branch,
                "verdict": args.verdict,
                "release_sha": args.release_sha,
                "experiment_id": args.experiment_id,
                "metrics": metrics,
                "notes": args.notes or "",
            },
            ledger_path=args.ledger,
        )
        print(json.dumps(rec, ensure_ascii=False, indent=2))
        return 0

    entries = load_ledger(args.ledger)
    cooldowns = compute_cooldown_domains(entries)
    if args.ledger_action == "check-cooldown":
        dom = args.domain.strip().lower()
        in_cd = dom in cooldowns
        print(
            json.dumps(
                {"domain": dom, "in_cooldown": in_cd, "reason": cooldowns.get(dom)},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2 if in_cd else 0

    by_verdict = Counter(str(e.get("verdict") or "") for e in entries)
    by_domain = Counter(str(e.get("target_domain") or "") for e in entries)
    print(
        json.dumps(
            {
                "total_runs": len(entries),
                "by_verdict": dict(by_verdict),
                "by_domain": dict(by_domain),
                "cooldown_domains": cooldowns,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CareerPilot Local Zero-Secret RSI CLI")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--token-env", default="CAREERPILOT_OWNER_TOKEN")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER_PATH)
    sub = parser.add_subparsers(dest="command", required=True)

    p_pull = sub.add_parser("pull", help="Pull redacted telemetry & bad cases incrementally")
    p_pull.add_argument("--days", type=int, default=14)
    p_pull.add_argument("--limit", type=int, default=50)
    p_pull.add_argument("--since", default=None)
    p_pull.add_argument("--no-cursor", action="store_true")
    p_pull.add_argument("--output", type=Path, default=None)
    p_pull.set_defaults(func=cmd_pull)

    p_tri = sub.add_parser("triage", help="Cluster bad cases and propose Top-K hypotheses (cooldown-aware)")
    p_tri.add_argument("--input", type=Path, default=None)
    p_tri.add_argument("--top-k", type=int, default=3)
    p_tri.add_argument("--distinct-domains", action="store_true", help="Keep at most one top bottleneck per domain")
    p_tri.set_defaults(func=cmd_triage)

    p_q = sub.add_parser("queue", help="Manage serial multi-domain RSI batch optimization queue")
    p_q.add_argument("--queue-file", type=Path, default=None)
    p_q.add_argument("--spend-log", type=Path, default=None)
    q_sub = p_q.add_subparsers(dest="queue_action", required=True)
    p_qi = q_sub.add_parser("init", help="Build ordered distinct-domain queue from latest pull bundle")
    p_qi.add_argument("--input", type=Path, default=None)
    p_qi.add_argument("--max-items", type=int, default=5)
    p_qi.add_argument("--daily-budget-cny", type=float, default=200.0)
    q_sub.add_parser("next", help="Claim next eligible PENDING domain (respects cooldown & ¥200/day budget)")
    q_sub.add_parser("status", help="Show batch queue progress and remaining daily budget")
    p_qc = q_sub.add_parser("complete", help="Mark a queue item finished with verdict, branch & report path")
    p_qc.add_argument("--item-index", type=int, required=True)
    p_qc.add_argument("--verdict", required=True, choices=["KEEP", "DISCARDED", "NOT_ELIGIBLE", "BUDGET_EXCEEDED", "ROLLED_BACK"])
    p_qc.add_argument("--branch", default="")
    p_qc.add_argument("--report", default="")
    p_qc.add_argument("--cost-cny", type=float, default=0.0)
    p_qc.add_argument("--notes", default="")
    p_q.set_defaults(func=cmd_queue)

    p_prom = sub.add_parser("promote-badcase", help="Promote redacted bad cases into dev regression cases.jsonl")
    p_prom.add_argument("--input", type=Path, required=True)
    p_prom.add_argument("--case-key", action="append", default=None)
    p_prom.add_argument("--dev-cases", type=Path, default=DEFAULT_DEV_CASES_PATH)
    p_prom.set_defaults(func=cmd_promote_badcase)

    p_gate = sub.add_parser("gate", help="Delegate to server/acceptance/rsi_gate.py")
    p_gate.add_argument("gate_args", nargs=argparse.REMAINDER)
    p_gate.set_defaults(func=cmd_gate)

    p_exp = sub.add_parser("experiment", help="Manage RSI experiments via /api/v1/ops/rsi/experiments")
    exp_sub = p_exp.add_subparsers(dest="exp_action", required=True)
    exp_sub.add_parser("list")
    p_ec = exp_sub.add_parser("create")
    p_ec.add_argument("--payload-file", type=Path, required=True)
    p_et = exp_sub.add_parser("transition")
    p_et.add_argument("--exp-id", type=int, required=True)
    p_et.add_argument("--target-status", required=True)
    p_et.add_argument("--reason", default=None)
    p_et.add_argument("--confirm", action="store_true")
    p_exp.set_defaults(func=cmd_experiment)

    p_led = sub.add_parser("ledger", help="Manage Git Experiment Ledger (docs/rsi/ledger.jsonl)")
    led_sub = p_led.add_subparsers(dest="ledger_action", required=True)
    led_sub.add_parser("summary")
    p_lc = led_sub.add_parser("check-cooldown")
    p_lc.add_argument("--domain", required=True)
    p_la = led_sub.add_parser("append")
    p_la.add_argument("--run-id", required=True)
    p_la.add_argument("--tier", required=True, choices=["tier1_config", "tier2_release"])
    p_la.add_argument("--domain", required=True)
    p_la.add_argument("--hypothesis", required=True)
    p_la.add_argument("--branch", default="")
    p_la.add_argument("--verdict", required=True, choices=["KEEP", "DISCARDED", "NOT_ELIGIBLE", "BUDGET_EXCEEDED", "ROLLED_BACK"])
    p_la.add_argument("--release-sha", default=None)
    p_la.add_argument("--experiment-id", type=int, default=None)
    p_la.add_argument("--metrics-json", default=None)
    p_la.add_argument("--notes", default="")
    p_led.set_defaults(func=cmd_ledger)

    return parser


def main(argv: list[str] | None = None) -> int:
    load_local_secrets_env()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
