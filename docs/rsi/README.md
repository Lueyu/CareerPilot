# InterviewBuddy Agent RSI Experiment Ledger

This directory stores the Git-tracked half of the InterviewBuddy Dual Ledger (`docs/rsi/ledger.jsonl` + per-run evidence in `docs/rsi/runs/<run-id>/report.md`), complementing the runtime PostgreSQL control plane (`rsi_experiments` / `rsi_experiment_events`).

## Ledger Entry Schema (`docs/rsi/ledger.jsonl`)

Each line is one immutable JSON object appended via `scripts/rsi/rsi_cli.py ledger append`:

| Field | Type | Description |
| --- | --- | --- |
| `run_id` | string | Unique run identifier, e.g. `20261204-01` |
| `ts` | ISO-8601 | UTC timestamp |
| `tier` | `tier1_config` \| `tier2_release` | Mutation tier |
| `target_domain` | string | Single mutated domain (`prompt`, `react`, `rag`, `routing`, `workflow`, `scoring`) |
| `hypothesis` | string | Single-variable optimization hypothesis |
| `branch` | string | Isolated Git branch name |
| `verdict` | enum | `KEEP`, `DISCARDED`, `NOT_ELIGIBLE`, `BUDGET_EXCEEDED`, `ROLLED_BACK` |
| `release_sha` | string \| null | Deployed commit SHA (if rolled out) |
| `experiment_id` | int \| null | Corresponding `rsi_experiments.id` |
| `metrics` | object | Key offline gate & online cohort deltas |
| `notes` | string | Brief post-mortem or operator note |

## Cooldown Policy
- A domain automatically enters **COOLDOWN** if its latest ledger verdict is `ROLLED_BACK`, or its last **2 consecutive** verdicts are `DISCARDED`.
- `scripts/rsi/rsi_cli.py triage` automatically skips cooled-down domains until a human reviews root cause and records an override/fix.

## Blind Holdout Firewall
- `server/acceptance/rsi_regression/dev/cases.jsonl` grows automatically from redacted production Bad Cases (`rsi_cli.py promote-badcase`).
- `server/acceptance/rsi_regression/blind/cases.jsonl` is integrity-locked by `manifest.sha256` and must **never** be read by optimizing agents; `server/acceptance/rsi_gate.py` returns aggregate-only `blind_summary` metrics.
