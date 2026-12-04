# CareerPilot 工业级 Agent 自进化（RSI）平台架构设计

- **日期**：2026-12-04
- **基准基线**：`origin/dev` @ `b747cee`（已完成模块化后端重构 `app/ai/*`、`app/domains/*`、`app/platform/*`）
- **状态**：已确认设计（经 `/grill-me` 3 轮 13 项决策收口）
- **关联决策**：遵守 [`ADR-0005`](../../adr/0005-accepted-evolution-activation-fuse.md)（维持对 `evolution.py` 用户教学策略的熔断），聚焦 Agent 工程架构、Prompt/Tool 契约、RAG、路由、ReAct 与评分质量的离带自进化。

---

## 1. 目标、非目标与铁律

### 1.1 目标
构建由 **生产遥测 + 100% 异步在线评测 + 低侵入灰度与自动回滚 + Antigravity 离带编码进化** 构成的工业级 Agent RSI（Recursive Self-Improvement）闭环，使 CareerPilot Agent 的架构与性能指标可持续量化演进：
1. **全链路无盲区可观测**：补齐主 Agent（ReAct、RAG、Router、Workflow、HITL、评分 Judge、KV-Cache）、用户显式/隐式反馈、跨进程 Worker 指标（`G11`）及 `release_sha / experiment_id / variant` 版本归因。
2. **100% 全量异步 Online Judge**：在 `project_worker` 低优先级队列对 `study_chat`、`exam_generation`、`exam_scoring` 三大面执行单次合并 Strict JSON 异构评判，零阻塞主请求并配异常防刷熔断闸。
3. **低侵入灰度与自动回滚**：在单台 Windows ECS 上实现「Tier 1 集中入口参数级真灰度（0 中断回退）」与「Tier 2 零代码侵入 Post-Deploy Watchdog 自动回滚（20–45 秒还原上一版备份、DB 零丢数据）」。
4. **防假分、防过拟合的 Antigravity 飞轮**：通过本地零密钥 CLI、统一防假分离线门禁（`real_llm_only=true` + Dev/Blind 隔离 + 帕累托门槛 + ¥5 封顶）、Antigravity RSI Skill 与 Git/DB 双账本，驱动单变量可归因迭代。

### 1.2 非目标（显式边界）
- **不解除 `ADR-0005` 熔断**：不自动修改 [`evolution.py`](../../../server/app/domains/learning/evolution.py) 的用户选题/学习路径策略（Tier 3）。
- **不做无人值守自动合入与自动发生产**：Antigravity 输出隔离分支、门禁证据、账本记录与 PR 摘要，合入 `dev` 与部署 ECS 始终由人工拍板。
- **不直连生产数据库**：Antigravity 本地仅通过 Owner Token 经 HTTPS 调用脱敏 `/api/v1/ops/rsi/*` 接口拉取数据。
- **不在业务代码里铺双路径 `if/else` Flag**：Tier 2 代码改动不侵入业务分支，依赖发布后观察窗 + Watchdog 自动回滚保障稳定性。

### 1.3 工程铁律
1. **Fail-Open 主链路保护**：遥测写入、反馈上报、Online Judge 入队、实验分桶解析任一环节异常，必须静默降级至 `control` / 丢弃并记 `FailureCode`，绝不阻塞或抛 500 给用户。
2. **Expand-Contract 向后兼容迁移**：所有 SQL 迁移仅增表/增可空列/增索引，绝不破坏旧版代码对当前 DB Schema 的读写兼容性；回滚只还原代码与静态资源，绝不回退 DB 导致用户新数据丢失。
3. **零密钥与脱敏硬红线**：所有诊断载荷、Online Judge 快照、Bad Case 回归夹具与拉取导出包必须经 `redact_sensitive_payload()` 脱敏；CLI 绝不硬编码 Token 或 ECS 地址。
4. **防假分红线**：离线门禁强制 `real_llm_only=true`，任何 `mode=selftest`、`synthetic_transport=true` 或 `llm_calls=0` 的跑分一律判 `NOT_ELIGIBLE`。
5. **前端变更过 Figma 评审**：M1（消息赞/踩反馈条）与 M3（`/dev/telemetry`「RSI 实验台」Tab）变更先在项目 Figma 文件（`Hs6iSCHD6qytkFfjo9aKDJ`）完成设计与视觉检查再落码。

---

## 2. 总体架构与模块边界

### 2.1 数据流与控制面拓扑

```mermaid
flowchart LR
    subgraph ECS["生产 Windows ECS (单机)"]
        REQ["用户请求"] --> OVR["ai/rsi/overrides.py<br/>(3处集中入口 Tier1分桶)"]
        OVR --> CTX["ContextVar 归因<br/>release_sha / exp_id / variant"]
        CTX --> AGENT["主 Agent 链路<br/>study_chat / exam / rag"]
        AGENT --> TEL["AgentMetric / TraceSpan<br/>SystemDiagnostic (4层)"]
        AGENT --> FB["MessageFeedback<br/>+ 隐式负反馈事件"]
        AGENT -. "100%异步Outbox" .-> JOB["rsi_eval_jobs"]
        JOB --> WORKER["project_worker<br/>(低优先级消费 + 跨进程指标)"]
        WORKER --> JUDGE["ai/rsi/online_judge.py<br/>(异构单次JSON + 200/h ¥30/d熔断)"]
        JUDGE --> EVALS["rsi_online_evals"]
        TEL & EVALS & FB --> WD["Watchdog (每2min独立任务)"]
        WD -- "Tier1 击穿" --> DB_RB["毫秒级原子改DB归零 (0中断)"]
        WD -- "Tier2 击穿" --> PS_RB["rollback-release.ps1<br/>(20-45s还原备份, 不动DB)"]
    end

    subgraph LOCAL["本地 Antigravity 进化控制面"]
        CLI["scripts/rsi/rsi_cli.py<br/>(Owner Token HTTPS拉取)"]
        LEDGER["docs/rsi/ledger.jsonl<br/>(冷却期/历史归因)"]
        SKILL[".agents/skills/rsi-flywheel<br/>(Top-1 单变量假设)"]
        GATE["acceptance/rsi_gate.py<br/>(real_llm_only + Dev/Blind + ≤¥5)"]
        PR["隔离分支 + PR + 账本更新"]
        CLI --> LEDGER --> SKILL --> GATE --> PR
    end

    TEL & EVALS & FB -. "GET /api/v1/ops/rsi/pull (脱敏)" .-> CLI
    PR -. "人工审批合入 & ecs-cloud-deploy" .-> ECS
```

### 2.2 新增与修改模块职责划分

| 模块路径 | 职责边界 | 里程碑 |
|---|---|---|
| `server/app/ai/rsi/context.py` | 加载 `RELEASE_META.json`/Git SHA 与 `ContextVar` 归因注入 | M1 |
| `server/app/models/rsi.py` | ORM 定义：`MessageFeedback`、`WorkerMetricRollup`、`RsiEvalJob`、`RsiOnlineEval`、`RsiExperiment`、`RsiExperimentEvent` | M1–M3 |
| `server/app/ai/telemetry/analytics/*` & `diagnostics.py` & `metrics.py` | 补全 Agent 轨迹/KV-Cache/HITL/反馈/版本归因聚合、4 层主 Agent 诊断、Worker 跨进程指标（`G11`） | M1 |
| `server/app/api/v1/study_chat.py` & `web/src/interview/chat/*` | 消息赞/踩反馈接口、Figma 评审后的反馈条 UI、前端隐式负反馈事件 | M1 |
| `server/app/ai/rsi/online_judge.py` | 100% 异步入队、异构单次 Strict JSON 评判器、防刷保险丝、Worker 低优先级消费器 | M2 |
| `server/app/ai/rsi/overrides.py` | Tier 1 参数覆写与 `workspace_id` 一致性分桶（仅挂 3 个集中入口） | M3 |
| `server/app/ai/rsi/watchdog.py` & `deploy/ops/rollback-release.ps1` | 滑动窗口红线判定、Tier 1 毫秒级回滚、Tier 2 备份还原回滚与 `RELEASE_META.json` 生成 | M3 |
| `server/app/ai/rsi/attribution.py` & `bad_cases.py` & `api/v1/ops.py` | Control vs Canary 对照、Release SHA 切片、增量游标拉取 API、实验管理 API | M3 |
| `web/src/interview/dev/DevTelemetryPage.tsx` & `RsiLabTab.tsx` | `/dev/telemetry` 新增「RSI 实验台」Tab（Figma 评审后落地） | M3 |
| `server/acceptance/rsi_gate.py` & `rsi_regression/{dev,blind}/` | 防假分离线门禁、SHA-256 盲测隔离、帕累托判定与 ¥5 费用封顶 | M4 |
| `scripts/rsi/rsi_cli.py` & `.agents/skills/rsi-flywheel/SKILL.md` & `docs/rsi/` | 本地零密钥 CLI、Antigravity 飞轮 Skill、Git 持久化实验账本 | M4 |

---

## 3. 里程碑详细设计

### 3.1 M1 — 全链路遥测、用户反馈与跨进程 Worker 指标（`G11`）

#### 3.1.1 数据库 Schema（`server/migrations/20261204_rsi_m1_telemetry_feedback.sql`）
全部语句 100% 幂等且遵守 Expand-Contract：
1. **归因列扩展**（`agent_metrics`、`traces`、`system_diagnostics`）：
   - `release_sha VARCHAR(40) NULL`
   - `experiment_id INTEGER NULL`
   - `variant VARCHAR(16) NULL`（值域：`control` | `canary` | `NULL`）
   - 索引：`ix_agent_metrics_release_created (release_sha, created_at)`、`ix_agent_metrics_exp_variant (experiment_id, variant, created_at)`、`ix_traces_release_started (release_sha, started_at)`、`ix_sys_diag_exp_variant (experiment_id, variant, created_at)`。
2. **`message_feedback` 表**：
   - `id SERIAL PK`、`workspace_id INT FK(workspaces.id, ON DELETE CASCADE)`、`session_id INT FK(study_sessions.id, ON DELETE CASCADE)`、`message_id INT UNIQUE FK(study_messages.id, ON DELETE CASCADE)`、`rating VARCHAR(8) CHECK (rating IN ('up','down'))`、`reason_tag VARCHAR(32) NULL CHECK (reason_tag IS NULL OR reason_tag IN ('inaccurate','off_topic','too_slow','bad_format'))`、`note VARCHAR(280) NULL`、`release_sha VARCHAR(40) NULL`、`experiment_id INT NULL`、`variant VARCHAR(16) NULL`、`created_at TIMESTAMPTZ`、`updated_at TIMESTAMPTZ`。
3. **`worker_metric_rollups` 表（解决 `G11`）**：
   - `worker_id VARCHAR(128)`、`metric_key VARCHAR(255)`，复合主键 `(worker_id, metric_key)`；
   - `provider VARCHAR(48)`、`model VARCHAR(120)`、`kind VARCHAR(48)`、`status VARCHAR(16)`、`error_kind VARCHAR(48)`；
   - 累计计数器：`call_count BIGINT`、`duration_ms_sum BIGINT`、`ttft_ms_sum BIGINT`、`ttft_count BIGINT`、`prompt_tokens BIGINT`、`completion_tokens BIGINT`、`cached_tokens BIGINT`、`cache_savings_cny DOUBLE PRECISION`、`updated_at TIMESTAMPTZ`。

#### 3.1.2 无侵入归因上下文（`server/app/ai/rsi/context.py`）
- `get_release_sha() -> str`：按优先级读取环境变量 `CAREERPILOT_RELEASE_SHA` → `<repo_or_install>/RELEASE_META.json` 的 `release_sha` → 启动时一次 `git rev-parse --short=12 HEAD` → 回退 `"dev-local"`（进程级缓存）。
- `RsiAttribution(release_sha: str, experiment_id: int | None = None, variant: str | None = None)` 存在 `ContextVar` 中，提供 `bind_rsi_attribution(...)` 上下文管理器。
- `write_agent_metric()`（[`telemetry_sink.py`](../../../server/app/ai/llm/adapter/telemetry_sink.py)）、`start_trace()`（[`tracing.py`](../../../server/app/ai/telemetry/tracing.py)）与 `record_diagnostic()`（[`diagnostics.py`](../../../server/app/ai/telemetry/diagnostics.py)）自动读取当前 `RsiAttribution` 并落库（调用方也可显式覆盖）。

#### 3.1.3 补齐主 Agent 遥测与 4 层诊断
1. **RAG 在线诊断透传**：[`pipeline.py`](../../../server/app/ai/rag/pipeline.py) 调用 `retrieve_knowledge_v2(..., include_debug=True)` 时，向业务侧仍返回干净的 `sources`（不污染普通用户响应），但同时附带精简的 `rag_diagnostics`（`rewrite_triggered`, `bm25_candidates`, `dense_candidates`, `rerank_passed`, `top_ce_score`, `abstained`, `total_ms`）写入 `rag.parallel_gather` span detail；若 `abstained=True` 或知识库查询零命中，异步写 `SystemDiagnostic(category="rag_miss", outcome="failed", severity="warning")`。
2. **ReAct 终止归因与主 Agent 诊断**：
   - [`otel_persistence.py`](../../../server/app/domains/study/chat/otel_persistence.py) 将 `agent_react.stop_reason`、`rounds_used`、`tool_calls_executed`、`total_tokens_used` 写入 `turn.study_chat` span detail。
   - 在 [`service.py`](../../../server/app/domains/study/chat/service.py) 回合结束时，若 `status == "failed"`、或 `stop_reason != "completed"`、或存在工具报错，调用 `record_diagnostic(category="study_chat", ...)` 保存脱敏 4 层快照（`input` 用户问题/模式摘要、`llm_rounds` 轮次与耗时、`validation` 工具报错与截断明细、`context` 路由与 RAG 摘要）。
   - 在 [`router.py`](../../../server/app/ai/harness/routing/router.py) 触发 `clarification_gate` 或 `confidence < 0.55` 时记录 `category="routing_low_conf"`。
   - 在 [`executor.py`](../../../server/app/domains/assessment/worker/executor.py) `reconcile` 标记 `FAILED`/`NEEDS_REVIEW` 或 `_publish` 存在降级评分时记录 `category="exam_scoring"`。
3. **聚合与导出升级（[`ops.py`](../../../server/app/api/v1/ops.py) & [`analytics/`](../../../server/app/ai/telemetry/analytics/)）**：
   - `/ops/metrics/summary` 的 `agent` 块继续返回 `cache` / `cache_hit_rate` / `cache_savings_cny`，新增 `by_prompt_version` 与 `by_release_sha`（按 `AgentMetric` 全业务聚合）。
   - `/ops/metrics/summary` 新增 `trajectory` 块（来自时间窗内 `TraceSpan` + `ToolInvocation`）：`router_tiers`、`clarification_rate`、`rag`（调用数、空召回率、拒答率、Query Rewrite 率、avg/P95 ms）、`react`（`stop_reason` 分布、avg 轮数、预算撞墙率）、`tools`（Top 工具调用/错误/截断率）、`self_heal`（`STATUS_HEALED` 分类计数）、`compactions`（滚动摘要次数）、`hitl`（提案总数与批准/拒绝/过期率）。
   - `/ops/metrics/summary` 新增 `feedback` 块（显式赞/踩统计、Top `reason_tag`、以及来自 `telemetry_events` 的隐式负反馈计数 `chat.regenerate` / `chat.stop_stream` / `chat.quick_reask` / `mock.abandon`）。
   - 更新 [`attribution.py`](../../../server/app/ai/telemetry/analytics/attribution.py) 源码路径至现行 `app/ai/*` & `app/domains/*`，新增 `study_chat`、`exam_scoring`、`rag_miss`、`routing_low_conf` 的确定性初诊规则；同步更新 `devTelemetry.ts` 与导出包 `slices`（新增 `trajectory`、`feedback`、`online_evals`）。
4. **跨进程 Worker 指标（`G11`）**：
   - [`metrics.py`](../../../server/app/ai/telemetry/metrics.py) 区分进程内内存累加与 `worker_metric_rollups` 持久化快照；`project_worker` 在调用 LLM 后将进程内增量定期（每 15s 及退出排水前）UPSERT 到 `worker_metric_rollups`；`render_prometheus_metrics(session)` 刷新 `careerpilot_worker_llm_requests_total`、`careerpilot_worker_llm_tokens_total`、`careerpilot_worker_llm_errors_total`、`careerpilot_worker_llm_cache_savings_cny_total` 四个 Gauge/Counter 族，使单次 `/metrics` 抓取同时覆盖 API 进程与独立 Worker 进程。
5. **前端反馈 UI 与隐式埋点**：
   - API：`POST /api/v1/study/sessions/{session_id}/messages/{message_id}/feedback`（鉴权归属当前 workspace；upsert `MessageFeedback`；当 `rating == "down"` 时额外异步写 `SystemDiagnostic(category="study_chat", outcome="failed", error_code=f"USER_FEEDBACK_{reason_tag or 'DOWN'}")`）；`message_item()` 透出 `feedback: {rating, reason_tag} | null`。
   - UI：在 [`ChatWorkspace.tsx`](../../../web/src/interview/chat/ChatWorkspace.tsx) `ia-minimal-reply-footer` 挂载 `<MessageFeedbackBar />`（轻量赞/踩图标；点踩展开单行 4 选 1 标签；零工程术语；先在 Figma `02 · Chat Workspace` 建稿验图）。
   - 隐式埋点：[`ChatWorkspace.tsx`](../../../web/src/interview/chat/ChatWorkspace.tsx) 在重试/重新生成、停止生成、30 秒内连续纠偏追问、退出未完成模拟面试时静默调用 `track('chat.regenerate' | 'chat.stop_stream' | 'chat.quick_reask' | 'mock.abandon')`。

---

### 3.2 M2 — 100% 全量异步 Online Judge 引擎

#### 3.2.1 数据库 Schema（`server/migrations/20261204_rsi_m2_online_judge.sql`）
- **`rsi_eval_jobs`**：`id SERIAL PK`、`target_kind VARCHAR(32)`（`study_chat|exam_generation|exam_scoring`）、`target_id VARCHAR(64)`、`workspace_id INT NULL`、`release_sha VARCHAR(40) NULL`、`experiment_id INT NULL`、`variant VARCHAR(16) NULL`、`payload_snapshot JSONB`（脱敏精简上下文 ≤32KB）、`status VARCHAR(24)`（`QUEUED|RUNNING|COMPLETED|FAILED|SKIPPED_FUSE`）、`attempts INT DEFAULT 0`、`max_attempts INT DEFAULT 3`、`lease_owner VARCHAR(128) NULL`、`lease_until TIMESTAMPTZ NULL`、`error_message TEXT NULL`、`created_at TIMESTAMPTZ`、`updated_at TIMESTAMPTZ`；`UNIQUE(target_kind, target_id)`；索引 `(status, created_at)`。
- **`rsi_online_evals`**：`id SERIAL PK`、`job_id INT UNIQUE FK(rsi_eval_jobs.id, ON DELETE CASCADE)`、`target_kind VARCHAR(32)`、`target_id VARCHAR(64)`、`workspace_id INT NULL`、`release_sha VARCHAR(40) NULL`、`experiment_id INT NULL`、`variant VARCHAR(16) NULL`、`judge_provider VARCHAR(48)`、`judge_model VARCHAR(120)`、`same_family_judge BOOLEAN DEFAULT FALSE`、`rubric_version VARCHAR(32)`、`overall_score DOUBLE PRECISION`、`dimension_scores JSONB`、`failure_tags JSONB`、`rationale TEXT`、`cost_cny DOUBLE PRECISION DEFAULT 0`、`duration_ms INT DEFAULT 0`、`created_at TIMESTAMPTZ`；索引 `(target_kind, created_at)`、`(release_sha, created_at)`、`(experiment_id, variant, created_at)`。

#### 3.2.2 评判器与熔断保险丝（`server/app/ai/rsi/online_judge.py`）
- **配置项（[`config.py`](../../../server/app/config.py)）**：
  - `rsi_online_judge_enabled: bool = True`
  - `rsi_judge_provider: str = ""`、`rsi_judge_model: str = ""`、`rsi_judge_base_url: str = ""`、`rsi_judge_api_key: str = ""`
  - `rsi_judge_hourly_max_calls: int = 200`、`rsi_judge_daily_max_cny: float = 30.0`
- **异构模型解析**：若 `rsi_judge_model` 与 `rsi_judge_api_key` 非空，使用独立 `AgentAdapter`（不扣用户工作空间配额）；否则回退默认配置并标记 `same_family_judge = True`。若无任何可用 LLM 配置，任务保持 `QUEUED` 或静默跳过不报错。
- **三大面单次 Strict JSON 契约（复用 `complete_structured`）**：
  - `study_chat`（`rubric_version="rsi-chat-judge-v1"`）：输出 `groundedness`、`tool_efficiency`、`instruction_following`、`helpfulness`（各 1–5 整数）、`overall_score`（加权均值 1.0–5.0）、`failure_tags`（枚举子集：`hallucination | ignored_sources | redundant_tools | missed_tool | mode_violation | shallow_answer | format_broken`）、`rationale`（≤300 字）。
  - `exam_generation`（`rubric_version="rsi-examgen-judge-v1"`）：评 `clarity`、`depth`、`rubric_rigor`（1–5）+ `failure_tags` + `rationale`。
  - `exam_scoring`（`rubric_version="rsi-scoring-judge-v1"`）：复用 [`shadow_metrics.py`](../../../server/app/ai/eval/shadow_metrics.py) 汇总口径，校验官方评分的 `evidence_alignment`、`calibration_consistency`（1–5）与偏差标签。
- **防刷保险丝**：每次消费前在事务内查询近 1 小时 `rsi_online_evals` 行数及 UTC+8 今日累计 `cost_cny`；若任一超限，将当前任务置为 `SKIPPED_FUSE` 并写入 `FailureCode.RSI_JUDGE_FUSE` 供 `alerts/observers.py` 暴露告警。
- **入队与低优先级调度**：
  - `enqueue_rsi_eval_job(...)` 在 `study_chat` 完成、`exam_generation` 成功签发、`exam_scoring` `_publish` 完成后 fail-open 写入 `rsi_eval_jobs`（`ON CONFLICT DO NOTHING` 保证幂等）。
  - [`project_worker/loop.py`](../../../server/app/entrypoints/workers/project_worker/loop.py) 在评分、笔记、项目分析三类主任务均空闲时，使用 `FOR UPDATE SKIP LOCKED` 认领 1 条 `rsi_eval_jobs`（租约 60s）并执行，确保永不阻塞主业务。
  - 若 `overall_score <= 2.5`，自动同步在 `system_diagnostics` 写入脱敏低分摘要引用，便于 `/dev/telemetry` 统一检索与坏样本沉淀。

---

### 3.3 M3 — 低侵入灰度控制面、Watchdog 自动回滚与 RSI 实验台 UI

#### 3.3.1 数据库 Schema（`server/migrations/20261204_rsi_m3_experiments_watchdog.sql`）
- **`rsi_experiments`**：`id SERIAL PK`、`slug VARCHAR(96) UNIQUE`、`tier VARCHAR(24)`（`tier1_config|tier2_release`）、`target_domain VARCHAR(48)`（`prompt|react|rag|routing|workflow|scoring`）、`hypothesis TEXT`、`ledger_run_id VARCHAR(64) NULL`、`status VARCHAR(24)`（`DRAFT|DEV_ONLY|CANARY_10|CANARY_30|FULL_100|SOAK|COMPLETED|ROLLED_BACK`）、`traffic_pct INT DEFAULT 0 CHECK (traffic_pct BETWEEN 0 AND 100)`、`override_payload JSONB DEFAULT '{}'`、`release_sha VARCHAR(40) NULL`、`baseline_release_sha VARCHAR(40) NULL`、`prev_backup_dir VARCHAR(320) NULL`、`guardrails JSONB DEFAULT '{}'`、`soak_until TIMESTAMPTZ NULL`、`rollback_reason TEXT NULL`、`created_at TIMESTAMPTZ`、`updated_at TIMESTAMPTZ`。
- **`rsi_experiment_events`**：`id SERIAL PK`、`experiment_id INT FK(rsi_experiments.id, ON DELETE CASCADE)`、`actor VARCHAR(64)`、`action VARCHAR(32)`、`from_status VARCHAR(24) NULL`、`to_status VARCHAR(24)`、`detail JSONB DEFAULT '{}'`、`created_at TIMESTAMPTZ`。

#### 3.3.2 Tier 1 零业务侵入覆写（`server/app/ai/rsi/overrides.py`）
- 仅挂 **3 个集中入口**，业务领域代码零 `if/else` 侵入：
  1. `resolve_prompt_override(bundle_id: str, default_text: str) -> str`（挂于 Prompt 解析层）
  2. `resolve_react_budget(base: BoundedReActBudget) -> BoundedReActBudget`（挂于 [`streaming.py`](../../../server/app/domains/study/chat/streaming.py) / [`react.py`](../../../server/app/ai/harness/loop/react.py) 构造处）
  3. `resolve_rag_overrides(base: Mapping[str, float | int]) -> dict[str, float | int]`（挂于 [`knowledge_v2.py`](../../../server/app/ai/rag/knowledge_v2.py) `_rag_cfg()`）
- 确定性分桶：`bucket = int(hashlib.sha256(f"{exp.id}:{workspace_id}".encode()).hexdigest()[:8], 16) % 100`。
  - `DEV_ONLY`：仅命中 `is_developer_or_owner=True` 的请求（标 `variant="canary"`），普通用户恒走 `control`。
  - `CANARY_10` / `CANARY_30` / `FULL_100`：按 `bucket < traffic_pct` 分流。
- 进程内 15 秒 TTL 缓存减少 DB 查询，通过管理接口变更状态后立即清空本地缓存；任何异常静默回退 `control`。

#### 3.3.3 Tier 2 Watchdog 自动回滚与 ECS 集成
- **守护红线评估器（`server/app/ai/rsi/watchdog.py`）**：
  - 支持同时守护活跃的 Tier 1 `CANARY_*` 实验（对比同窗口 `canary` vs `control`）与 Tier 2 `SOAK` 发布（对比新 `release_sha` vs `baseline_release_sha`）。
  - **致命红线（最小样本 `N >= 3` 立即熔断）**：`/healthz` 连续 2 次失败、HTTP 5xx 率 `> 10%`、`project_worker` 心跳滞后 `> 180s`。
  - **质量/性能红线（最小样本 `N >= 10` 触发）**：LLM/Agent 错误率恶化 `> +8pp`、P95 TTFT 恶化 `> +40%`、Online Judge 均分较基线跌 `> 0.6` 或绝对值 `< 2.8/5`、单回合平均成本涨 `> +35%`。
  - **执行动作**：
    - Tier 1 击穿：单事务原子置 `status='ROLLED_BACK', traffic_pct=0`，写 `rsi_experiment_events` 与 `AlertCondition`（0 中断）。
    - Tier 2 击穿：调用本机 `deploy/ops/rollback-release.ps1`（支持 `-DryRun` 测试模式），依次执行 `stop.ps1` → 从 `RELEASE_META.json` 指定的 `previous_backup_dir` 还原 `server/`（保留 `.env` 与 `.venv`）和 `web-dist/` → `schtasks /run` 重启 → 轮询 `/healthz` 与 `/readyz` → 更新 DB 为 `ROLLED_BACK` 并写告警（全程 20–45s，**不动 DB**）。
  - 注册到 `alerts/observers.py` 的 `MONITORS['rsi_guardrail']`，同时提供独立 CLI `python -m app.ai.rsi.watchdog --once [--rollback-script ...]` 供 ECS Windows 计划任务每 2 分钟巡检（防 `uvicorn` 假死导致进程内监控失效）。
- **ECS 发版元数据钩子**：新增 `deploy/ops/write-release-meta.ps1`（发版时落盘 `RELEASE_META.json`）与 `deploy/ops/rollback-release.ps1`。

#### 3.3.4 增量拉取与实验管理 API（[`ops.py`](../../../server/app/api/v1/ops.py)）
全部受 `require_local_owner` 保护：
- `GET /ops/rsi/overview?days=14`：Online Judge 四维均值/趋势、低分样本列表（`overall_score <= 3.0`）、活跃与历史实验列表（含实时 Control vs Canary 对照指标）。
- `GET /ops/rsi/experiments`、`POST /ops/rsi/experiments`、`POST /ops/rsi/experiments/{exp_id}/transition`（合法状态机转换：`DRAFT → DEV_ONLY → CANARY_10 → CANARY_30 → FULL_100 → COMPLETED`，任意活跃态可一键 `ROLLED_BACK`）。
- `GET /ops/rsi/pull?since=<iso>&days=14&limit=50`：面向 Antigravity 本地 CLI 的脱敏增量拉取接口，返回 `next_cursor`、窗口 KPI/Trajectory/Feedback/OnlineJudge 汇总、新增低分与失败 Bad Case 载荷、以及活跃实验对照指标。

#### 3.3.5 `/dev/telemetry` 前端新增「RSI 实验台」Tab
- 在 Figma `07 · Developer Telemetry Console` 新增 `07.4 · Desktop 1440 · RSI Experiment Lab & Online Judge (Dark)` 画稿并验证视觉层次。
- 复用现有 Smoked Obsidian 控制台样式（[`devTelemetry.css`](../../../web/src/interview/dev/devTelemetry.css)），新增 `RsiLabTab.tsx`：
  - 顶部 4 维 Online Judge KPI 卡片 + 保险丝状态徽章；
  - 活跃实验 Control vs Canary 并排对照卡片（错误率 / P95 TTFT / Judge 均分 / 单回合成本 / 样本数）+ 一键「推进放量」「紧急回滚」按钮（带确认弹层）；
  - 低分在线评测与用户点踩 Bad Case 列表，支持一键复制为 Antigravity RSI 诊断输入。

---

### 3.4 M4 — 防假分离线门禁、Antigravity RSI CLI / Skill 与双账本

#### 3.4.1 统一防假分离线门禁（`server/acceptance/rsi_gate.py`）
- **输入**：`--suite all|rag|judge|trajectory|routing|regression`、`--baseline <json>`、`--max-cost-cny 5.0`、`--allow-non-live`（默认 `False`，生产门禁禁止开启）。
- **防假分核查**：检查每个子基准输出报告，若检测到 `mode == "selftest"`、`synthetic_transport == True` 或 `llm_calls == 0`（对需要 LLM 的套件），标记该子套件 `status="NOT_ELIGIBLE"`，并禁止产出 `verdict="KEEP"`。
- **Dev / Locked Blind 隔离**：
  - `server/acceptance/rsi_regression/dev/cases.jsonl`：线上脱敏 Bad Case 沉淀集（Antigravity 可读写调试）。
  - `server/acceptance/rsi_regression/blind/cases.jsonl` + `manifest.sha256`：盲测锁定集，运行前校验 SHA-256；报告仅输出 `blind_summary: {total, passed, pass_rate, avg_score}`，**绝不输出单题原文或失败样本详情**。
- **帕累托 Keep/Discard 判定**：
  1. `pytest` 目标回归套件 100% PASS；
  2. `rsi_regression/dev` 100% PASS；
  3. 目标主指标较基线净提升且其余维度无显著退化（跌幅 `≤ 1pp`）；
  4. P95 延迟与单回合成本涨幅均 `≤ +15%`；
  5. 单轮真模型门禁累计开销超过 `--max-cost-cny`（默认 `¥5.0`）立即终止并返回 `BUDGET_EXCEEDED`。

#### 3.4.2 本地零密钥 CLI（`scripts/rsi/rsi_cli.py`）
- 自动发现 `personal/ecs-cloud.local.json` 中的公网地址（或 `--base-url` 指定本地实例），从环境变量 `CAREERPILOT_OWNER_TOKEN` 读鉴权头（绝不打印或落盘明文 Token）。
- 子命令：
  - `pull`：调用 `/api/v1/ops/rsi/pull`，持久化游标至 `.agent-runs/rsi/cursor.json`，落盘脱敏拉取包到 `.agent-runs/rsi/pulls/<ts>.json`。
  - `triage`：确定性聚类（按失败频次 × 影响面权重排序），读取 `docs/rsi/ledger.jsonl` 自动过滤处于 `COOLDOWN` 的域，输出 Top-3 候选单变量假设。
  - `promote-badcase`：将选定脱敏 Bad Case 去重追加至 `server/acceptance/rsi_regression/dev/cases.jsonl` 并生成可运行回归骨架。
  - `gate`：封装调用 `server/acceptance/rsi_gate.py`，归档门禁报告。
  - `experiment`：`list | status | create | transition`（放量/回滚需传 `--confirm`）。
  - `ledger`：`append | summary | check-cooldown`（管理 `docs/rsi/ledger.jsonl`）。

#### 3.4.3 Antigravity RSI Skill 与实验账本
- `.agents/skills/rsi-flywheel/SKILL.md`：固化 6 步单轮飞轮 SOP（读账本查冷却 → `pull` + `triage` 锁 Top-1 单变量假设 → 隔离分支改代码 + 坏样本转回归用例 → 跑 `rsi_gate.py` 门禁 → 写入 `docs/rsi/runs/<run-id>/report.md` 与 `docs/rsi/ledger.jsonl` → 交人工审 PR / 发版 / 灰度）。明确连续 2 轮 `DISCARDED` 或触发 `ROLLED_BACK` 的域自动进入 `COOLDOWN`。
- `docs/rsi/ledger.jsonl`（JSON Lines，每行 1 次完整 RSI 实验记录，Git 版本化）与 `docs/rsi/README.md`（字段契约与使用手册）。

---

## 4. 错误处理与验证策略

| 风险场景 | 容错与防护机制 | 自动化测试覆盖 |
|---|---|---|
| 遥测/反馈/Online Judge 异常 | 全部 `try/except` 吞错并记 `FailureCode`，独立 savepoint / 事务，零影响主请求 | 注入 DB/LLM 异常断言主 chat/exam 接口仍返回 200 |
| Online Judge 遭异常流量刷爆费用 | 滑动 1h `>200` 次或日费 `>¥30` 自动置 `SKIPPED_FUSE` 并告警 | 单测构造超限计数验证立即熔断与恢复 |
| Tier 1 灰度配置损坏 | 校验失败回退 `control`，15s 缓存可即时失效 | 单测覆盖非法 payload、确定性分桶与毫秒级回滚 |
| Tier 2 新版崩溃或指标断崖 | 独立 Watchdog 触发 `rollback-release.ps1` 还原备份（不动 DB） | PowerShell `-DryRun` + 隔离临时目录真实文件还原测试 + Watchdog 红线矩阵单测 |
| 假跑分或过拟合混入 RSI | `rsi_gate.py` 拒绝 `selftest`/`synthetic_transport`；校验 Blind SHA-256 且隐去明细 | 单测覆盖假分拒止、SHA-256 篡改检测、盲测输出脱敏与预算熔断 |
| 独立 Worker 漏计 Prometheus 指标 | `worker_metric_rollups` 定期刷盘 + `/metrics` 合并输出 | 隔离 DB 测试验证跨进程写入后 `/metrics` 输出准确 |

---

## 5. M5 工业级加固修订（统计严谨性、接线闭环与防自欺）

1. **Tier 1 灰度闭环与归因接线**：`main.py` 进程启动与每 15s 后台刷新 `refresh_active_tier1_experiments`，`study_chat` 回合启动懒刷新并在 `bind_rsi_attribution(is_developer_or_owner=...)` 作用域内执行，三大集中入口（`prompt_composer.py` / `streaming.py` / `knowledge_v2.py`）自动将 `experiment_id` 与 `variant` 透传至 `AgentMetric`、`TraceSpan`、`SystemDiagnostic`、`RsiEvalJob` 与 `MessageFeedback`。
2. **Online Judge 异构族检测与三闸保险丝**：
   - 按模型家族前缀识别同族（剥离 `volcengine/`、`dashscope/` 等路由前缀），确保 `deepseek-v4-flash` vs `deepseek-v4-pro` 判定为同族，跨厂商（如 `qwen4-max`）为异构；
   - `StructuredCallResult` 跨 repair 累计 `cost_cny`，`RsiOnlineEval` 增补 Expand-Contract 可回滚列 `total_tokens`，并启用 `200 calls/h` + `¥30/day` + `2,000,000 tokens/day` 三闸保险丝；
   - Online Judge 调用采用独立 `BillingOverride(billing_mode="token_only")` 且清除自身 `experiment_id/variant` 标记，既不挤占用户预算、也不污染 Canary 延迟/成本指标。
3. **Watchdog 统计与因果保护**：
   - **TTFT 三重门 + 上下文分桶**：需同时满足 `canary.p95_ttft_ms > 1500ms`、`p95_ttft_ratio > 1.40` 与 `ttft_count >= 30`，并按 `prompt_tokens`（`<2k / 2k-8k / >=8k`）分层多数同向才熔断（防止 Simpson's Paradox）；
   - **异构裁判硬边界**：`same_family_judge=True` 降级为仅告警（`warnings`），永不触发自动回滚；严格按 `(target_kind, rubric_version)` 对齐，跨版本标记 `rubric_incomparable` 禁止回滚；
   - **独立工作空间因果保护**：Tier 1 非致命回滚默认要求 `distinct_workspaces >= 3`；
   - **真实健康探针与双通道调度**：`collect_health_status()` 实采 loopback `/healthz` 连续失败计数、`WorkerHeartbeat` 滞后与近 5 分钟 5xx 率，同时接入 `alert_worker`（不破坏 G3 5-Monitor 契约）与 ECS 2 分钟独立计划任务 `CareerPilot-RSI-Watchdog`。
4. **两级离线门禁、防泄漏与历史假设闭环**：
   - 门禁支持 `--tier fast`（≤ ¥15/轮）与 `--tier full`（≤ ¥50/轮）并配 UTC+8 当日累计 **¥200/天** 封顶及内置盲测运行中实时熔断；
   - 次级指标允许相对容忍度（`1%`）与置信区间 `metric_ci` 半宽；
   - `rsi_gate.py` 与 `promote-badcase` 内置单向 5-gram 盲测防泄漏检测（零盲测题面暴露）；
   - `rsi_cli.py triage` 自动附带同域历史实验记录（`historical_attempts`），避免重复踩坑。
5. **Expand-Contract 之 Contract 阶段规范**：Tier 2 发布进入 `COMPLETED` 且稳定运行 ≥ 7 天确认无需回滚后，由人工开独立迁移 PR 清理历史废弃列/旧表，**禁止自动执行破坏性 DDL**。
