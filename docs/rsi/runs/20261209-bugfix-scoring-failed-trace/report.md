# RSI 优化报告 · 20261209-bugfix-scoring-failed-trace（bugfix · KEEP）

## 一、改了哪些东西
- **改动层级**：Tier 2（Bugfix Track · `tier2_bugfix`）
- **目标错误指纹**：`dd670c9a83b6e6b8`（`exam_scoring / EXAM_SCORING_FAILED`，关联线上 Trace 55）
- **分支 / PR**：`rsi/20261209-bugfix-scoring-failed-trace` → `dev`
- **改动文件与 Diff 要点**：
  - `server/app/domains/assessment/worker/executor.py`：新增 `_finalize_non_success_trace(session, run, *, fail_reason)` 助手，并在评分进入全部非成功终态路径（`reconcile` 的 `FAILED`/`NEEDS_REVIEW`/`CANCELLED`/`NON_OFFICIAL_PUBLICATION`、`_publish` 的 `CANCELLED`/`NON_OFFICIAL_PUBLICATION`、以及 `_stop_publication` 发布重试耗尽）统一调用 `finish_trace(session, trace, 'FAILED', fail_reason=...)`，结束处于 `RUNNING` 的 `assessment_scoring` Trace 并记录 `finished_at` 与 `duration_ms`。
  - `server/tests/test_assessment_failed_trace_finalization.py`：新增 2 条基于真实 PostgreSQL 测试库的 Red→Green 回归测试，覆盖步骤终态失败（`PROVIDER_REJECTED`）与考试中止取消（`ABORTED` → `CANCELLED`）两种场景下 Trace 收口行为。

## 二、具体优化思路是什么
- **触发问题与定位证据**：
  - 线上 ECS 考试 3（`exam_id=3`，`scoring_run:3`，`diag:exam_scoring:66/67/69`）在评分失败后，对应 `assessment_scoring` Trace 55（`TR-5867CF7C`）自 `2026-12-08T08:04:56Z` 起永久停留在 `status="RUNNING"`、`finished_at=None`、`duration_ms=0`，在观测台长期显示为「运行中」假象。
- **根因拆解**：
  - `executor.py` 仅在成功发布路径（`_publish()` 内调用 `finish_trace` / `exam_hooks.finalize_exam`）结束 `Trace`，而在 `reconcile()`、`NON_OFFICIAL_PUBLICATION`、`CANCELLED` 及 `_stop_publication()` 所有非成功终态分支均未调用 `finish_trace`，导致任何失败或取消的评分任务都会留下僵尸 `RUNNING` Trace。
- **方案取舍**：
  - 仅在 `trace.status == 'RUNNING'` 时执行收口，避免覆写已完成链路；当人工触发 `jobs.resume()` 重试发布并最终成功时，原有 `finalize_exam` 路径仍会正常把 `trace.status` 更新为 `SUCCESS`，兼容既有发布恢复契约（`test_assessment_locking.py`）。

## 三、为什么觉得有效
1. **因果机理**：补齐评分状态机所有非成功终态到 `Trace` 生命周期的映射，使每条 `assessment_scoring` 链路无论成功、失败、待复核还是取消均有确定的终态状态、失败原因与完整耗时。
2. **确定性防伪 Bugfix 门禁实证（`careerpilot.rsi_bugfix_gate_result.v1`）**：
   - **Red（补丁前）**：`python -m pytest server/tests/test_assessment_failed_trace_finalization.py -q` 退出码 `1`（2/2 失败，均准确复现 `assert 'RUNNING' == 'FAILED'`）。
   - **Green（补丁后）**：同一复现集 2/2 通过（exit `0`）。
   - **回归集**：`test_assessment_locking.py` + `test_assessment_reliability.py` + `test_assessment_snapshot_review.py` + `test_assessment_failed_trace_finalization.py` 共 33/33 通过（exit `0`）。
   - **门禁裁决**：`verdict = "KEEP"`。
3. **预期线上收益与风控回滚条件**：
   - 后续任何评分失败或中止的考试不再产生永久 `RUNNING` 的僵尸 Trace，观测台失败统计与耗时指标恢复准确。
   - 回滚方式：单文件状态收口逻辑，无数据库 schema 变更，可通过 `git revert` 或 Watchdog 自动回滚。
