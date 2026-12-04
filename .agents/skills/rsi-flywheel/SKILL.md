---
name: rsi-flywheel
description: Run one disciplined CareerPilot Agent Recursive Self-Improvement (RSI) optimization cycle using redacted ECS/local telemetry, cooldown-aware triage, isolated Git branch patches, anti-fake real-LLM offline gates, and dual-ledger tracking. Trigger when the user asks to run an RSI cycle, optimize agent metrics from /dev/telemetry, triage bad cases, or evolve prompts/RAG/ReAct/routing safely.
---

# CareerPilot Agent RSI Flywheel SOP

## Hard Guardrails (NEVER Violate)
1. **Single-variable hypothesis per cycle**: Only mutate ONE domain (`prompt`, `react`, `rag`, `routing`, `workflow`, or `scoring`) per run so attribution stays clean.
2. **Tier 3 remains fused off**: NEVER enable `evolution_activation_enabled` or mutate `evolution.py` user study strategy (see `docs/adr/0005-accepted-evolution-activation-fuse.md`).
3. **Cooldown lock**: NEVER pick a domain whose last run in `docs/rsi/ledger.jsonl` was `ROLLED_BACK` or whose last 2 consecutive runs were `DISCARDED`, unless the user explicitly overrides with a written root-cause analysis.
4. **Anti-fake offline gate**: NEVER mark a cycle `KEEP` using `selftest`, `synthetic_transport=True`, or `llm_calls=0`. Only real LLM evaluations passing `server/acceptance/rsi_gate.py` within the two-tier spend cap (`--tier fast` ≤ ¥15 / `--tier full` ≤ ¥50) and UTC+8 daily cap (`≤ ¥200/day`) are eligible.
5. **Blind holdout firewall & anti-leakage**: NEVER open, read, or quote `server/acceptance/rsi_regression/blind/cases.jsonl` when diagnosing or editing code. Only consume aggregate `blind_summary` numbers from `rsi_gate.py`, and pass `--prompt-diff-file` on prompt edits so one-way n-gram anti-leakage runs automatically.
6. **Human merge & deploy gate**: Work strictly on an isolated `rsi/<run-id>-<domain>` branch. NEVER merge to `dev`, push unapproved releases, or deploy to ECS without explicit human confirmation.
7. **Zero secrets in files/logs**: Pass Owner Token only through `$env:CAREERPILOT_OWNER_TOKEN`. Never paste tokens or raw user PII into reports, fixtures, or commits.

---

## 6-Step Execution Loop

### Step 1: Pull Redacted Telemetry & Bad Cases
Ensure `$env:CAREERPILOT_OWNER_TOKEN` is set in the shell (never print it), then pull incrementally from ECS (auto-discovered from `personal/ecs-cloud.local.json`) or `--base-url http://127.0.0.1:8000`:
```powershell
python scripts/rsi/rsi_cli.py pull --days 14 --limit 50
```

### Step 2: Deterministic Triage & Cooldown Check
Cluster bad cases and filter out any domain locked in `COOLDOWN`:
```powershell
python scripts/rsi/rsi_cli.py triage
python scripts/rsi/rsi_cli.py ledger summary
```
Pick the single highest-impact eligible hypothesis (1 variable only) and verify cooldown status:
```powershell
python scripts/rsi/rsi_cli.py ledger check-cooldown --domain <domain>
```

### Step 3: Isolate Branch, Promote Bad Cases & Apply Minimal Patch
1. Branch from latest `dev`: `git checkout -b rsi/<YYYYMMDD>-<domain>-<short-slug>`.
2. Promote the selected redacted bad cases into the permanent offline dev regression set:
   ```powershell
   python scripts/rsi/rsi_cli.py promote-badcase --input .agent-runs/rsi/pulls/<latest>.json --case-key <key1> --case-key <key2>
   ```
3. Apply the minimal change:
   - **Tier 1 (`prompt`, `react`, `rag`)**: Prefer parameter/prompt overrides routed through `app/ai/rsi/overrides.py` or focused prompt/threshold edits.
   - **Tier 2 (`routing`, `workflow`, `scoring`)**: Zero dual-path business flags — write clean architecture code + unit/regression tests; keep DB migrations Expand-Contract idempotent.

### Step 4: Run Anti-Fake Offline Eval Gate (Real LLM Only)
1. Run targeted backend `pytest` and (if UI changed) `web` typecheck + tests.
2. Run live baseline vs candidate benchmark(s) (`--mode live`, never `--mode selftest`): use `--tier fast` (≤ ¥15) for rapid iteration and `--tier full` (≤ ¥50, including Blind holdout) before opening a PR or promoting past `CANARY_10`; total daily gate spend is hard-capped at ¥200/day (UTC+8).
3. Evaluate Pareto, anti-leakage & blind holdout gate:
   ```powershell
   python scripts/rsi/rsi_cli.py gate --baseline <base.json> --candidate <cand.json> --primary-metric <metric> --tier fast --daily-max-cost-cny 200 --output .agent-runs/rsi/gate-<run-id>.json
   ```
   - `verdict == "KEEP"` -> proceed to Step 5 (PR candidate).
   - `verdict in {"DISCARD", "NOT_ELIGIBLE", "BUDGET_EXCEEDED"}` -> record in ledger, discard/do not open merge PR.

### Step 5: Write Run Report & Append Git Experiment Ledger
1. Write a concise evidence report to `docs/rsi/runs/<run-id>/report.md` (hypothesis, changed files, real-LLM gate deltas, aggregate-only blind summary, cost spent).
2. Append the immutable outcome record to `docs/rsi/ledger.jsonl`:
   ```powershell
   python scripts/rsi/rsi_cli.py ledger append --run-id <run-id> --tier <tier1_config|tier2_release> --domain <domain> --hypothesis "<one-line>" --branch <branch> --verdict <KEEP|DISCARDED|NOT_ELIGIBLE|BUDGET_EXCEEDED> --metrics-json '<json>'
   ```

### Step 6: Human Approval, Controlled Rollout & Watchdog
- Present the PR diff, offline gate report, and rollback plan to the owner.
- After human merge & deploy:
  - **Tier 1**: Create experiment via `/dev/telemetry` RSI Lab tab (or `rsi_cli.py experiment create`) and step through `DEV_ONLY -> CANARY_10 -> CANARY_30 -> FULL_100 -> COMPLETED` with millisecond rollback ready.
  - **Tier 2**: Register `SOAK` experiment with `prev_backup_dir` from `RELEASE_META.json`; Watchdog (`python -m app.ai.rsi.watchdog --once` & `alert_worker`) guards the 24h soak window and invokes `deploy/ops/rollback-release.ps1` automatically on guardrail breach.
- **Automation readiness**: After 2–3 stable manual runs with zero unexpected rollbacks, the user may schedule recurring pull+triage+proposal runs using `/schedule` (still keeping human approval on merge/deploy).
