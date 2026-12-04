---
name: rsi-flywheel
description: Run one disciplined CareerPilot Agent Recursive Self-Improvement (RSI) optimization cycle—or a serial multi-domain batch queue—using redacted ECS/local telemetry, cooldown-aware triage, isolated Git branch patches, anti-fake real-LLM offline gates, dual-ledger tracking, and mandatory human-readable Chinese optimization reports. Trigger when the user asks to run an RSI cycle, optimize all failing metrics in order, triage bad cases, or evolve prompts/RAG/ReAct/routing safely.
---

# CareerPilot Agent RSI Flywheel SOP

## Hard Guardrails (NEVER Violate)
1. **Single-variable hypothesis per branch**: Only mutate ONE domain (`prompt`, `react`, `rag`, `routing`, `workflow`, or `scoring`) per branch/PR so attribution stays clean. In batch mode, run distinct domains **serially on separate branches from `origin/dev`** — never mix multiple domains into one PR.
2. **Tier 3 remains fused off**: NEVER enable `evolution_activation_enabled` or mutate `evolution.py` user study strategy (see `docs/adr/0005-accepted-evolution-activation-fuse.md`).
3. **Cooldown lock**: NEVER pick a domain whose last run in `docs/rsi/ledger.jsonl` was `ROLLED_BACK` or whose last 2 consecutive runs were `DISCARDED`, unless the user explicitly overrides with a written root-cause analysis.
4. **Anti-fake offline gate**: NEVER mark a cycle `KEEP` using `selftest`, `synthetic_transport=True`, or `llm_calls=0`. Only real LLM evaluations passing `server/acceptance/rsi_gate.py` within the two-tier spend cap (`--tier fast` ≤ ¥15 / `--tier full` ≤ ¥50) and UTC+8 daily cap (`≤ ¥200/day`) are eligible.
5. **Blind holdout firewall & anti-leakage**: NEVER open, read, or quote `server/acceptance/rsi_regression/blind/cases.jsonl` when diagnosing or editing code. Only consume aggregate `blind_summary` numbers from `rsi_gate.py`, and pass `--prompt-diff-file` on prompt edits so one-way n-gram anti-leakage runs automatically.
6. **Merge & deploy gate**: Work strictly on an isolated `rsi/<run-id>-<domain>` branch. By default, NEVER merge to `dev`, push unapproved releases, or deploy to ECS without explicit human confirmation. **Exception — Owner-Authorized Pre-Launch Autonomous Mode**: while CareerPilot is not publicly launched AND the owner explicitly authorizes unattended continuous runs in the current session, the agent may auto-merge `KEEP` PRs one by one into `dev` (only after CI green + real-LLM gate `KEEP` + mandatory 3-part Chinese report committed), then at batch end promote `dev → master` (with release acceptance registration) and deploy to ECS guarded by the 2-minute Watchdog auto-rollback.
7. **Zero secrets in files/logs**: Pass Owner Token through `$env:CAREERPILOT_OWNER_TOKEN` or gitignored `personal/rsi-secrets.local.env` (auto-loaded by `rsi_cli.py`, never printed). Never paste tokens or raw user PII into reports, fixtures, or commits.

---

## Mode A: Single-Cycle 6-Step Execution Loop

### Step 1: Pull Redacted Telemetry & Bad Cases
Ensure `$env:CAREERPILOT_OWNER_TOKEN` is set in the shell (never print it), then pull incrementally from ECS (auto-discovered from `personal/ecs-cloud.local.json`) or `--base-url http://127.0.0.1:8000`:
```powershell
python scripts/rsi/rsi_cli.py pull --days 14 --limit 50
```

### Step 2: Deterministic Triage & Cooldown Check
Cluster bad cases, inspect `historical_attempts`, and filter out any domain locked in `COOLDOWN`:
```powershell
python scripts/rsi/rsi_cli.py triage --top-k 5 --distinct-domains
python scripts/rsi/rsi_cli.py ledger summary
```
Pick the single highest-impact eligible hypothesis (1 variable only) and verify cooldown status:
```powershell
python scripts/rsi/rsi_cli.py ledger check-cooldown --domain <domain>
```

### Step 3: Isolate Branch, Promote Bad Cases & Apply Minimal Patch
1. Branch from latest `origin/dev`: `git checkout -b rsi/<YYYYMMDD>-<domain>-<short-slug> origin/dev`.
2. Promote the selected redacted bad cases into the permanent offline dev regression set (automatically skips cases overlapping blind holdout):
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
   - `verdict in {"DISCARD", "NOT_ELIGIBLE", "BUDGET_EXCEEDED"}` -> still write the Run Report & record in ledger, discard/do not open merge PR.

### Step 5: Write Mandatory Human-Readable Report & Append Git Ledger
1. **MUST write a clear Chinese report** to `docs/rsi/runs/<run-id>/report.md` following the **Optimization Report Template** below (always explain **改了哪些东西 / 具体思路是什么 / 为什么觉得有效** — whether `KEEP` or `DISCARDED`).
2. Append the immutable outcome record to `docs/rsi/ledger.jsonl`:
   ```powershell
   python scripts/rsi/rsi_cli.py ledger append --run-id <run-id> --tier <tier1_config|tier2_release> --domain <domain> --hypothesis "<one-line>" --branch <branch> --verdict <KEEP|DISCARDED|NOT_ELIGIBLE|BUDGET_EXCEEDED> --metrics-json '<json>'
   ```

### Step 6: Human Approval, Controlled Rollout & Watchdog
- Present the report summary, PR diff, offline gate deltas, and rollback plan to the owner.
- After human merge & deploy:
  - **Tier 1**: Create experiment via `/dev/telemetry` RSI Lab tab (or `rsi_cli.py experiment create`) and step through `DEV_ONLY -> CANARY_10 -> CANARY_30 -> FULL_100 -> COMPLETED` with millisecond rollback ready.
  - **Tier 2**: Register `SOAK` experiment with `prev_backup_dir` from `RELEASE_META.json`; Watchdog (`python -m app.ai.rsi.watchdog --once` & `alert_worker`) guards the 24h soak window and invokes `deploy/ops/rollback-release.ps1` automatically on guardrail breach.

---

## Mode B: Serial Batch-Queue Mode (Optimize Multiple Failing Metrics in Order)

Use this mode whenever the user asks to **optimize multiple / all failing metrics sequentially** (e.g., "把不合格指标按顺序全部优化", or paired with `/goal`):

1. **Pull once & initialize ordered distinct-domain queue** (at most 1 highest-impact bottleneck per domain, auto-skipping `COOLDOWN`):
   ```powershell
   python scripts/rsi/rsi_cli.py pull --days 14 --limit 50
   python scripts/rsi/rsi_cli.py queue init --max-items 5 --daily-budget-cny 200
   ```
2. **Loop serially until `QUEUE_COMPLETED` or `BUDGET_EXHAUSTED`**:
   ```powershell
   python scripts/rsi/rsi_cli.py queue next
   ```
   - Exit code `0` (`status == "READY"`):
     1. Always create a **fresh isolated branch from `origin/dev`** (`rsi/<run-id>-<domain>`), never stacking unrelated domains onto the same PR.
     2. Execute Steps 3–5 of Mode A for that single domain (including writing `docs/rsi/runs/<run-id>/report.md` and appending to `docs/rsi/ledger.jsonl`).
     3. Record the queue item outcome so interrupted batches can resume cleanly:
        ```powershell
        python scripts/rsi/rsi_cli.py queue complete --item-index <idx> --verdict <KEEP|DISCARDED|BUDGET_EXCEEDED> --branch <branch> --report docs/rsi/runs/<run-id>/report.md --cost-cny <cost>
        ```
     4. If `verdict == "KEEP"`, prepare/open an independent PR for this domain; if `DISCARDED`, drop the branch (keep report & ledger entry) and proceed to the next item.
   - Exit code `2` (`QUEUE_COMPLETED` or `BUDGET_EXHAUSTED`): stop the loop cleanly.
3. **Write Batch Summary Report** to `docs/rsi/runs/<batch-id>/batch-summary.md` (and present the concise Chinese summary directly in chat), listing every queued domain in order, verdict, PR/branch, total spend vs ¥200/day cap, and merge/deploy/rollback status.
4. **Pre-Launch Autonomous Closeout (only when owner-authorized in current session)**:
   - For each `KEEP` domain PR whose CI checks pass 100%, merge into `dev` serially (each domain keeps its own clean PR & commit history).
   - After all queued domains complete (or budget stops), register `release/owner-tested-dev` for the final `dev` SHA, open & merge `dev → master`, deploy to ECS via the `ecs-cloud-deploy` 6-step pipeline, verify public endpoint & Watchdog scheduled task, and include exact before/after metrics + rollback path in `batch-summary.md`.

---

## Mandatory Optimization Report Template (`docs/rsi/runs/<run-id>/report.md`)

Every completed RSI run (and chat handoff summary) MUST include these 3 sections in plain, direct Chinese:

```markdown
# RSI 优化报告 · <run-id>（<domain> · <verdict>）

## 一、改了哪些东西
- **改动层级**：Tier 1（参数/Prompt 覆写）或 Tier 2（代码架构改动）
- **分支 / PR**：`<branch>` / `<PR link or 仅本地未开PR>`
- **改动文件与 Diff 要点**：
  - `<file_path>`：一句话说明改了什么（不贴整段源码）
- **沉淀的回归用例**：新增到 `dev/cases.jsonl` 的 Bad Case 键列表（已脱敏）

## 二、具体优化思路是什么
- **触发问题与定位证据**：哪些线上指标不达标 / 哪些 Bad Case（`failure_tags`、低分原因、点踩标签）暴露了根因
- **根因拆解**：为什么现有实现会产生该问题
- **方案取舍与历史避坑**：参考 `historical_attempts` 排除了哪些已证伪/高风险方向，为什么选择当前这一项单变量改动

## 三、为什么觉得有效
1. **因果机理**：改动在链路哪一环生效、如何直接改善目标指标，同时为何不会伤及其他维度
2. **真模型离线门禁实证（`real_llm_only=true`）**：
   - 主指标（`<primary_metric>`）：Baseline `X` → Candidate `Y`（Δ `+Z`）
   - 次级指标与 P95 延迟 / 单回合成本变化（全部在置信容忍度与 `+15%` 红线内）
   - Blind 盲测集汇总分（仅汇总 Pass Rate / Avg Score，零题面泄露）与防泄漏检测结果
   - 门禁层级与实花费用：`fast/full`，本次 `¥X.XX` / 今日累计 `¥Y.YY / ¥200.00`
3. **预期线上收益与风控回滚条件**：
   - 上线后重点盯哪些 `/dev/telemetry` 指标（如 4 维分、点踩率、P95 TTFT）
   - 推荐放量节奏（`DEV_ONLY → CANARY_10 → CANARY_30 → FULL_100` 或 Tier 2 24h `SOAK`）与自动回滚触发红线
```
