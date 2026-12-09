# Run the G3 alert loop

Initialize the candidate database through the normal personal bootstrap/migrate or public initializer before running the alert worker. Both register the three alert ORM tables. Migration `20261129_alert_heartbeat.sql` adds explicit worker role and deployment; legacy rows cannot represent upgraded presence. The seed image includes the CLI, shared services and migration.

Use a dedicated database per deployment. Set `INTERVIEWBUDDY_DEPLOYMENT` on the combined project/scoring/note worker. Match `deployment` in the alert configuration. Only that role's newest in-scope heartbeat counts. A metadata ticker continues during long scoring and note work without renewing business leases.

Write a trusted absolute JSON file. Unknown keys and invalid bounds are rejected. Keep backup identities and paths in this operator file. They never appear in mail or ops facts.

```json
{
  "scope": "personal-v1",
  "deployment": "default",
  "interval_seconds": 60.0,
  "heartbeat_max_seconds": 120,
  "queue_count": 20,
  "queue_oldest_seconds": 300,
  "daily_cap_cny": "100",
  "daily_ratio_percent": 200,
  "error_window_seconds": 900,
  "error_min_sample": 20,
  "error_percent": 20,
  "backup_max_seconds": 93600,
  "backup_receipt": "D:/owned-backups/latest-success-receipt.json",
  "backup_database": "your-dedicated-database",
  "backup_owner_id": "replace-with-the-real-32-character-owner-id",
  "retry_seconds": 60.0,
  "max_attempts": 3,
  "smtp_timeout_seconds": 20.0
}
```

Replace the owner ID with the actual `owner_id` in the F6 backup directory marker. The placeholder intentionally fails validation. Change policy under a new `scope`; a different fingerprint cannot overwrite an existing scope. The defaults are starting policies, not measured SLOs. Counts are integers; ages and intervals use seconds; money is a decimal CNY string and is converted using E2 nano-CNY.

Configure only the existing SMTP declarations: `FEEDBACK_SMTP_HOST`, `FEEDBACK_SMTP_PORT`, `FEEDBACK_SMTP_TLS=ssl|starttls`, `FEEDBACK_SMTP_USERNAME`, `FEEDBACK_SMTP_PASSWORD`, `FEEDBACK_SMTP_FROM`, and `FEEDBACK_TO`. Default ports are 465 and 587. TLS verifies the server certificate and hostname. Alerts do not read or call feedback moderation model credentials. READY means declarations validated, not a successful connection. No test mail is sent on startup. Missing declarations are UNKNOWN even if every observation is OK. Delivery faults remain visible independently.

From `server/`, run:

```text
python -m app.alert_worker --config D:/operator/alerts.json
python -m app.alert_worker --config D:/operator/alerts.json --ticks 3
```

The first command repeats until SIGINT or SIGTERM. The second executes actual periodic ticks, then exits. JSON lines expose each tick's safe status. Exit 2 means a tick observed an alert, UNKNOWN, or delivery/state fault. Exit 0 requires normal evidence and validated SMTP declarations throughout the run. Stop waits for the current bounded exchange; no automatic OS scheduler is registered. The owner can read `GET /api/v1/ops/alerts?scope=personal-v1` using the existing owner token. Missing/stale checks are UNKNOWN. The endpoint cannot trigger delivery or read a file.

The five populations have distinct limits:

| Monitor | Evidence and threshold | UNKNOWN |
| --- | --- | --- |
| heartbeat | Newest project_worker heartbeat for configured deployment; age >=120s | Missing, wrong-role-only, future, collection failure |
| queue | Pending QUEUED/RETRY_WAIT steps in current active project/scoring generations plus QUEUED note jobs; count >=20 or oldest age >=300s | Failed query or future timestamp |
| daily_cost | Private E2 known-usage configured-price amounts plus unlinked adapter estimates, RESERVED and UNKNOWN retained exposure; cap >=100 CNY, ratio >=200% | Usage/unpriced uncertainty, missing/zero prior denominator |
| model_errors | Failed / all persisted non-fixture adapter outcomes in 900s; at least20; >=20% | No traffic, too few samples or failed observation |
| backup | Bound F6 local encrypted-publication success receipt; age >=26h | Missing, failed, old format, bad identity/digest fields, malformed/future/naive time |

Queue counts pending work, including dependency-waiting and scheduled retries; they are not runnable counts or all running jobs. Paused, obsolete and terminal parents do not count. AnalysisStep has no creation timestamp; its updated_at is a queue-age proxy and can reset on retry. Scoring and note jobs use created_at.

Daily cost is private ledger and adapter estimate coverage, not total application/public credit spend or a provider invoice. Linked metrics are excluded to avoid counting the same call twice. UTC+8 admission day stays fixed when settlement happens after midnight. Today's partial day is compared with the previous complete day; no run-rate forecast is implied. Absolute exposure can breach while the ratio is N/A. Unknown exposure is retained, never refunded to zero.

Model metrics are best-effort persisted adapter outcomes, not all HTTP failures, jobs or provider attempts. F8 counters are process-local and are not used as a deployment-wide denominator. Missing metric writes remain outside this population.

F6 writes `success-receipt.json` inside each successfully verified bundle and atomically replaces `<OutDir>/latest-success-receipt.json` under the existing storage lock. `-SuccessReceiptFile` can additionally publish to a trusted stable path whose parent already exists. Failure before local verification does not refresh the last success. Offsite failure after local publication can accompany a fresh local receipt. The receipt binds owner, source, backup ID, creation/completion times, manifest SHA256 and encrypted member hashes/sizes. The reader validates these fields at a trusted operator path; it does not decrypt or rehash the archive. This is local publication evidence, not offsite freshness or restore verification. Protect the receipt directory with the same operator ownership as backups. Old archives without this new receipt stay UNKNOWN.

Only definite SMTP failures retry automatically, at most three times. DATA or database acknowledgement loss is UNCERTAIN, with no automatic resend or recovery mail. Keep the uncertain intent for operator investigation. A new incident requires a fresh OK followed by a new ALERT. SMTP acceptance is not exactly-once inbox delivery. This release adds no reconciliation UI, recipient management or external monitoring platform.

For controlled tests only, `smtp_loopback_test=true` additionally permits `FEEDBACK_SMTP_TLS=loopback`, host exactly127.0.0.1 and a synthetic `.invalid` or `.test` recipient, without authentication. Production defaults always require secure SMTP. New tests use pinned aiosmtpd1.4.6 with real STARTTLS/AUTH and a disposable trusted certificate.
## Windows 文件共享

使用 PowerShell 7 运行备份。稳定回执通过同目录完整文件替换发布；巡检读者允许替换并保留自己的旧快照。对短暂文件共享冲突，发布方使用三秒重试窗口，读取方最多等待 200 毫秒（且不超过采集窗口的一半）。持续占用或权限不足会失败并保持可观察的未知状态，不会强制关闭其他程序的文件，也不会把旧备份时间改成现在。

数据库会话断开会释放锁，旧 SMTP 子进程可能短暂继续运行。接管者把遗留 SENDING 保留为 UNCERTAIN，同一通知不自动重发；不同事故的发送可能重叠。会话锁只保证连接存活时的排他，不能承诺断连后全局只有一个 SMTP 子进程。
