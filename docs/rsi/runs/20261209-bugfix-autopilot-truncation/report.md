# RSI 优化报告 · 20261209-bugfix-autopilot-truncation（bugfix · KEEP）

## 一、改了哪些东西
- **改动层级**：Tier 2（Bugfix Track · `tier2_bugfix`）
- **目标错误指纹**：`17ff395c65d7c476`（`project_analysis / PROJECT_ANALYSIS_FAILED`）
- **分支 / PR**：`rsi/20261209-bugfix-autopilot-truncation` → `dev`
- **改动文件与 Diff 要点**：
  - `server/app/domains/project/autopilot/schemas.py`：将 `RuntimeContext.output_reserve_tokens` 默认值由 `4000` 提升至 `8192`，为推理模型在结构化 JSON 阶段留出充足思考 + 正文输出空间（不引入任何模型名启发式覆写）。
  - `server/app/domains/project/autopilot/model_client.py`：在 `_ask()` 中识别推理耗尽导致的空正文截断（`stream_error == 'empty_content'` 且 `reasoning_chars > 0` 或 `completion_tokens >= output_reserve_tokens`），归类为 `OUTPUT_TRUNCATED` 而非 `INVALID_SCHEMA`，使拆分恢复机制与错误提示准确生效。
  - `server/app/domains/project/jobs.py`：在 `record_span()` 中，当 `run.status in ('BLOCKED', 'PAUSED_BUDGET')` 将 `Trace` 置为 `FAILED` 时同步补写 `trace.finished_at` 与 `trace.duration_ms`，修复 Trace 36 与 Trace 330 失败后 `finished_at=None / duration_ms=0` 的观测缺失。
  - `server/tests/test_autopilot_reasoning_truncation.py`：新增 3 条 Red→Green 回归测试，覆盖默认输出预留、Trace 36 span 451 推理耗尽精确载荷复现，以及失败 Trace `finished_at`/`duration_ms` 写入验证。

## 二、具体优化思路是什么
- **触发问题与定位证据**：
  - 线上 ECS 诊断 `diag:project_analysis:70`（`fp=17ff395c65d7c476`）对应 Trace 36 span 451：`plan_modules · attempt 2` 路由到 `deepseek-v4-pro`，请求 `output_limit=4000`，模型将全部 `completion_tokens=4000` 消耗在 `reasoning_chars=10860` 上，流式返回 `stream_error="empty_content"`、`finish_reason="stop"`、`error.kind="invalid_response"`，但系统将其误判为 `INVALID_SCHEMA` 并阻断任务。
  - 同时，Trace 36（`BLOCKED`）与今日 Trace 330（`PAUSED_BUDGET`）在观测台均呈现 `status="FAILED"` 但 `finished_at=None`、`duration_ms=0`。
- **根因拆解**：
  1. 4000 token 的默认输出预留对带显式思考链的强模型过紧，极易在进入 JSON 正文前耗尽预算。
  2. `model_client.py` 仅通过 `finish_reason == 'length'` 识别截断，未覆盖网关以 `finish_reason="stop" + stream_error="empty_content"` 结束推理耗尽流的场景。
  3. `project/jobs.py:record_span` 只写了 `trace.status = 'FAILED'` 与 `trace.fail_reason`，漏写了 `trace.finished_at` 与 `trace.duration_ms`。
- **方案取舍**：
  - 遵守项目分析模块「不做模型名启发式或强行覆写用户模型」原则，通过统一合理提升 `output_reserve_tokens` 与精准截断归类解决根因，与既有 106 项项目分析回归完全兼容。

## 三、为什么觉得有效
1. **因果机理**：将默认输出预算扩大至 `8192` 直接降低推理模型输出耗尽概率；即便发生思考耗尽，也会准确落入 `OUTPUT_TRUNCATED` 分支以支持自动拆分与准确提示；失败 Trace 完整记录耗时与结束时间。
2. **确定性防伪 Bugfix 门禁实证（`careerpilot.rsi_bugfix_gate_result.v1`）**：
   - **Red（补丁前）**：`python -m pytest server/tests/test_autopilot_reasoning_truncation.py -q` 退出码 `1`（3/3 失败，准确复现 `4000 < 8192`、Trace 36 span 451 返回 `INVALID_SCHEMA`、以及 `trace.finished_at is None`）。
   - **Green（补丁后）**：同一复现集 3/3 通过（exit `0`）。
   - **回归集**：`test_project_autopilot_engine.py` + `test_project_runtime_modes.py` + `test_project_stage_timeout.py` + `test_project_retry_windows.py` + `test_autopilot_reasoning_truncation.py` 共 106/106 通过（exit `0`）。
   - **门禁裁决**：`verdict = "KEEP"`。
3. **预期线上收益与风控回滚条件**：
   - 推理模型执行 `plan_modules` / `analyze_module` 时不再因 4000 token 耗尽被误判 `INVALID_SCHEMA`，失败链路追踪耗时完整准确。
   - 回滚方式：3 处小范围纯代码改动，无 schema 变更，可通过 `git revert` 或 Watchdog 秒级回滚。
