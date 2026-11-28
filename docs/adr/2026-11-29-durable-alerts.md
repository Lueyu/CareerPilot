# Durable five-monitor alert loop

G3 needs scheduled observations and a notification record that survives crashes. The existing feedback transport already distinguishes SMTP rejection from acceptance uncertainty. The project worker has long scoring and note tasks, so attaching its own watchdog there would share their delays and failures.

Run `app.alert_worker` separately and opt in through an operator JSON file. The fixed registry reads the combined worker heartbeat, pending queue, private model cost, persisted adapter error outcomes, and F6 encrypted publication receipt. No UI or OS scheduler is added. Figma is not applicable.

`Observation` has OK, ALERT and UNKNOWN. `AlertCondition` retains the incident generation independently. Evidence-time comparison rejects older results. A policy fingerprint prevents two configurations sharing a scope. Changing policy requires a new scope. UNKNOWN never closes an active incident. A separate channel record reports missing SMTP declarations even when all five measurements are normal.

`AlertDelivery` uniquely identifies the initial alert or recovery for an incident. Claim commits before SMTP. A pinned PostgreSQL connection holds a session advisory lock across claim, send and acknowledgement, with no long SQL transaction across the send. Other observers can persist new evidence meanwhile. The same lock excludes concurrent senders. A leftover SENDING record becomes UNCERTAIN after restart. Stale acknowledgements update only their original delivery row.

The sender reuses feedback SMTP settings and its stdlib protocol, without model moderation. A narrowly scoped subprocess bounds the entire exchange, including TLS, authentication and DATA. Parent timeout or cancellation kills and reaps it before releasing send ownership. The child also has an independent deadline watchdog. Definite rejection/unavailability retries up to three attempts, with a persisted delay. UNKNOWN acceptance has no automatic retry. A stable Message-ID identifies the intent but cannot provide exactly-once delivery. DELIVERED means the SMTP server's 250 acceptance was acknowledged, not that a mailbox received it. Database acknowledgement loss is also retained conservatively as uncertainty.

Fresh OK closes the incident. Recovery mail requires acknowledged initial SMTP acceptance for that same generation. UNKNOWN cannot release recovery mail. An uncertain initial alert never automatically receives a recovery. Unsent alerts are cancelled after recovery; obsolete pending recovery is cancelled on a new breach. The sender cannot retract mail already accepted when a concurrent observation changes condition.

The rejected shape was a callback in project_worker. It saves an entry point but cannot observe its own process death and may wait behind model work. A general outbox platform or Alertmanager is unnecessary for five fixed monitors. The chosen delivery table is limited to these notification intents, not a general task queue.

F6 now atomically publishes a bound local success receipt after its existing encrypted bundle verification. The immutable per-bundle receipt and stable owned-directory latest receipt describe local publication only. Offsite confirmation and restore verification remain separate. Older bundles without this receipt are unverified; no historical receipt is fabricated. See [operator configuration](../../deploy/ALERTS.md).
## Windows 回执并发修正（G3-R1）

独立审核复现了巡检读者挡住稳定回执替换的问题。发布方在同目录写完临时文件，已有目标使用 `File.Replace`，首次发布使用 `File.Move`；Windows 的短暂共享冲突在三秒重试窗口内等待，失败仍抛错并保留旧回执，不刷新时间。

读取方在 Windows 以允许读、写、删除共享的句柄持有文件快照，读者仍能读完旧版本，发布方可以换到新版本。文件替换期间短暂的打开失败在有限窗口内重试；真正缺失或拒绝访问仍返回 UNKNOWN。读取重试不超过 200 毫秒，并进一步限制为配置采集窗口的一半；仍只读取最多 65537 字节来识别超限。

三个真实文件回归分别覆盖普通外部读者短占用后释放、巡检保持旧快照时发布新版本，以及连续一百次发布期间只读到完整回执。初次红证据和修正过程保留在运行目录，不能将旧 0e113fe 证据改标为当前源码。

数据库会话断开会释放锁，旧 SMTP 子进程可能短暂继续运行。接管者把遗留 SENDING 保留为 UNCERTAIN，同一通知不自动重发；不同事故的发送可能重叠。会话锁只保证连接存活时的排他，不能承诺断连后全局只有一个 SMTP 子进程。
