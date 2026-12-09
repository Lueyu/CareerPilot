# InterviewBuddy 架构与模块说明

> 同步基线：2026-11-30 `dev`（完成第 1 波 16 项安全/计费/容量/探针/告警底座 + 第 0 波可观测性 `G1`、架构决策集 `I2`、题干格式修复 `C6`、死代码与空壳工作流清理 `I1` 及引用校验加固 `D9`）。
> 架构取舍依据见 [docs/adr/README.md](docs/adr/README.md)；工业级短板与波次排程唯一事实源见 [KNOWN_ISSUES.md](KNOWN_ISSUES.md)。

InterviewBuddy 是面向 AI 工程师求职备战的 **Local-First（本地优先）能力诊断、源码级项目复盘与闭环学习系统**。系统坚持一条核心工程红线：**LLM 只做受控生成与逐项锚点判档；路由、检索门控、配额计费、总分折算、能力状态机、复测排程全部由确定性代码掌控，任何异常一律 fail-closed（不给假分、`UNKNOWN ≠ 0`、`user_statement ≠ repository_observation`）**。

- **后端（`server/`）**：FastAPI + SQLAlchemy 2.0 (async) + `asyncpg` + PostgreSQL 16 + `structlog`，双入口应用（个人版 `app/main.py` + 公开体验版 `app/public_main.py`）、统一后台执行进程 `app/project_worker.py`（合并消费项目分析 `project_jobs`、考试评分 `services/assessment_worker.py` 与学习笔记 `study_notes`，而 `podcast_jobs` 在个人版 API Lifespan 内运行）、独立周期巡检 CLI `app/alert_worker.py` 与受限文档解析子进程 `services/document_worker.py`，共约 40,000 行 Python 代码、50+ 张 ORM 表、29 个幂等 SQL 迁移脚本。
- **前端（`web/`）**：React 18 + TypeScript + Vite，双工作台视图（对话与面试工作台 `/chat` + 题库/项目/能力中心 `/library`、`/competency`、`/settings`），约 30,000 行代码。

---

## 1. 系统运行拓扑

```mermaid
flowchart TB
    subgraph Client["浏览器 (本地回环 / 受控网关)"]
        SPA["React 18 + TS 工作台<br/>/chat · /chat/exam · /library · /competency · /settings"]
    end

    subgraph API["API 进程 (app.main 个人版 / app.public_main 公开版)"]
        MW["外到内中间件链 (个人版)<br/>RequestContextMiddleware(G1) → ErrorBoundary(F7) → CORS → Language<br/>→ RecoveryGuard(F6) → ApiRateLimit(E3) → JsonInputBoundary(H8)"]
        AUTH["路由鉴权依赖<br/>local_credentials(H1) · workspace 作用域校验"]
        ROUTES["业务路由 /api/v1 + Lifespan 播客队列(podcast_jobs)<br/>study_chat · exams · learning · bank · project_autopilot · competency · ops"]
        SUBPROC["有界解析子进程<br/>document_runner → document_worker(H4)<br/>Windows Job / Linux rlimit"]
    end

    subgraph Workers["独立后台 Worker 与巡检进程"]
        PW["app.project_worker (统一后台 Worker)<br/>轮询 project_jobs + assessment_worker(Judge-v2 + D9 引用切片 + F8 Outbox) + study_notes"]
        ALW["app.alert_worker (周期巡检 CLI)<br/>五路阈值巡检 + SMTP 持久化告警(G3)"]
    end

    subgraph Guard["模型出站与账本护栏"]
        LEDGER["private_model_billing(E2)<br/>联网前独立事务 RESERVED → shield 结算 / UNKNOWN"]
        PIN["model_outbound(H2)<br/>DNS 重验 + 公网 HTTPS / 授信本地源 + 字面 IP 绑定"]
    end

    DB[("PostgreSQL 16<br/>工作区隔离 · 租约围栏 · 加密凭据(G5)")]
    LLM["OpenAI 兼容推理网关<br/>(httpx 直连，无厂商 SDK)"]

    SPA -->|Bearer / Session + X-Request-ID 回传| MW --> AUTH --> ROUTES
    ROUTES -->|导入 PDF/DOCX/图片| SUBPROC
    ROUTES -->|异步入队 + 透传 correlation_id| DB
    PW & ALW -->|advisory lock 串行认领 + 心跳续租| DB
    ROUTES & PW --> LEDGER --> PIN --> LLM
    LEDGER -->|nano-CNY 账本 + AgentMetric| DB
```

---

## 2. 核心架构边界与安全底座

| 维度 | 模块位置 | 现行机制与不变量 |
|---|---|---|
| **启动与凭据安全** | `personal_startup.py`、`services/local_credentials.py`、`services/secret_storage.py` | 启动预检强制校验 `API_TOKEN`（≥32 字符）与 `DATABASE_URL` 口令（≥24 字符）非弱默认（G6）；访问令牌支持过期、轮换、撤销与失败限速（H1）；`app_settings` 中的 API Key 与仓库 Token 经上下文绑定 AES-GCM/Fernet 信封加密落库（G5）。 |
| **输入与解析隔离** | `api/input_boundary.py`、`services/document_runner.py`、`services/untrusted_source.py` | 个人版 ASGI `JsonInputBoundary` 按路由限制请求体字节与 JSON 嵌套深度（H8）；PDF/DOCX/图片在无密钥子进程中解析，受 Windows Job Object / Linux `RLIMIT_AS` + ZIP 膨胀比/页数/像素闸约束（H4）；外部导入材料统一包裹被动资料防注入合同（H3）。 |
| **出站与预算准入** | `services/model_outbound.py`、`services/private_model_billing.py`、`services/api_rate_limits.py` | 模型请求默认仅允许公网 HTTPS（本地 HTTP 须由环境变量 `MODEL_LOCAL_ORIGINS` 精确声明），建连时重验 DNS 并直拨字面 IP 防御 DNS Rebinding（H2）；私有模型调用前在独立事务按 `10^9 nano-CNY` 整数精度冻结 `RESERVED`，响应后经 `asyncio.shield` 结算，缺 usage 保守留存 `UNKNOWN`（E2）；API 与生成并发受令牌桶、日配额（E3）与数据库租约槽位（E1）双重约束。 |
| **可观测性与探针** | `observability.py`、`readiness.py`、`services/alerts.py` | `structlog` JSON 输出 + `RotatingFileHandler` 按大小轮转；服务端生成 `correlation_id`（默认反反射忽略不可信客户端头，支持受信网关开关），跨 HTTP → `study_chat` / `assessment_worker` / `project_worker` → `AgentMetric` 全链路贯通（G1）；拆分 `/healthz`（存活）与 `/readyz`（真实 DB 探针，G4）；五路巡检持久化告警（G3）。 |
| **备份与隔离恢复** | `deploy/backup.ps1`、`deploy/restore.ps1`、`services/recovery_control.py` | `pg_dump` 归档经外部 `age` 公钥加密并写原子回执；`restore.ps1` 仅允许恢复至全新 `*_test` / `*_standby` 库并自动打入 `RECOVERY_QUARANTINED` 隔离态，阻断旧会话与自动付费调用（F6）。 |

---

## 3. 核心业务域与确定性状态机

### 3.1 考试评测与引用校验（`exams.py` + `assessment_jobs.py` + `assessment_rubric.py`）
1. **开考与提交冻结**：开考时将题目、Rubric（`schema_version: 2` 或确定性编译的旧题锚点）与岗位标准冻结写入 `exam_questions.frozen_snapshot`；交卷时原子保存 `AnswerRevision` 并入队 `ScoringRun` / `ScoringStep`，立即返回 `202`，绝不在 HTTP 请求内同步跑长耗时评分。
2. **Worker 逐题判档与 Outbox 围栏**：`assessment_worker` 通过 `pg_advisory_xact_lock(20261117, 0)` 串行认领步骤，LLM 仅输出逐项档位（`0–4`）、冻结锚点编号与考生原答直接引用（`answer_quotes`）；本地 Outbox 回执配合租约版本围栏防止崩溃恢复时重复付费调用（F8）。
3. **代码级防幻觉与总分计算**：`validate_judgement` 校验锚点一致性，并通过 `match_answer_quote` 执行 NFKC/空白/标点归一化、`...`/`…` 跨句顺序匹配、实质字符与虚词下限拦截，恢复原答 `[start, end)` 精确切片（D9）；关键错误触发预设 `cap_score` / `cap_overall` 上限；总分按 `Decimal` 精确加权，任何结构或引用违规一律判 `INVALID_QUOTE` / `INVALID_SCHEMA`（fail-closed，不产假分）。

### 3.2 学习闭环与能力画像（`learning_feedback.py` + `competency.py` + `learning_loop.py`）
- **练习与测评严格分流**：学习路径（`CONCEPT` / `PROJECT` 活动）复用评分队列的 `PRACTICE` 模式给出逐项反馈，但**明确设置 `mastery_updated = False`**，看解析、用提示或做同源练习绝不直接抬高个人能力分。
- **能力状态机**：`competency.py` 仅消费独立作答产生的有效 `Evidence` 重算 8 大能力域状态（`UNKNOWN` ≠ `0`，证据不足标 `NEEDS_VALIDATION`），并追加写入不可变 `CompetencySnapshot`。
- **间隔复测**：失分项自动生成 `UNDERSTAND → PRACTICE → RETEST` 任务链，复测强制排除已曝光同源题簇（`canonical_question_id`）。

### 3.3 对话学习与模拟面试工作流（`api/v1/study_chat.py` + `services/study_chat.py` + `mock_interview.py`）
- **双档模型席位与持久化流式生成**：支持 `flash` / `strong` / `auto` 席位选择，流式增量落库并在进程重启或断连时保留已生成前缀与幂等重试票据（`server/tests/study_chat_crash_probe.py` 实测）。
- **受后端验证的工作流注册表**：仅保留具备真实阶段门禁（`answer_ready` 作答核验、`step_revision` 围栏、`completed_steps` 与终局报告证据绑定）的 `mock`（完整模拟面试）工作流；无后端状态机支撑的纯 UI 步骤条工作流已全部下线（I1 / ADR 0012）。

### 3.4 项目深挖管线（`project_autopilot_engine.py` + `project_jobs.py` + `project_practice.py`）
- 导入本地或远端 Git 仓库后，由 `project_worker` 在固定 commit 快照上分阶段执行仓库结构扫描与源码深挖，检查点持久化于 `project_analyses` / `project_analysis_steps`。
- 严守归因边界：仓库静态观察标为 `repository_observation`，候选项目记忆须经用户显式确认才进入出题上下文；项目代码练习保持静态源码核验并显式标注 `NOT_EXECUTED`（ADR 0007）。

---

## 4. 目录速查与验证入口

```text
InterviewBuddy/
├── server/
│   ├── app/
│   │   ├── main.py / public_main.py / personal_startup.py / observability.py / readiness.py
│   │   ├── alert_worker.py / project_worker.py
│   │   ├── api/            # errors.py, input_boundary.py, rate_limits.py, recovery_guard.py, v1/*
│   │   ├── models/         # Workspace, Question, Exam, ScoringRun, LearningGoal, ProjectAnalysis, PrivateModelCall, AgentMetric...
│   │   └── services/       # llm.py, llm_stream.py, model_outbound.py, private_model_billing.py, assessment_*, study_chat.py...
│   ├── migrations/         # 001..027 + recovery/alert 幂等 SQL 迁移
│   ├── run_isolated_tests.py
│   └── tests/              # 全量隔离测试套件（强制 *_test 库 + 零外网付费调用）
├── web/
│   ├── src/interview/      # 对话工作台、模拟面试、题库/项目/能力视图
│   └── tests/              # 前端契约与逻辑单测
├── deploy/                 # start-personal.ps1, backup.ps1, restore.ps1, public/, tenant/
├── docs/
│   ├── adr/                # 0001–0012 架构决策记录与第 1 波专项细则
│   ├── agent/              # 本地交付、发布与验收流程规范
│   └── known-issues/       # 交互式短板看板、甘特时间线与分波次图文教学报告
└── KNOWN_ISSUES.md         # 短板清单与排程唯一事实源
```

### 标准本地隔离验证命令
- **后端全量隔离回归**：`cd server && python run_isolated_tests.py tests -q --tb=short`（自动创建独立 `*_test` 数据库并清空外部模型密钥）
- **前端全量门禁**：`cd web && npm test && npm run typecheck && npm run build`
- **CI 门禁契约自检**：`python .github/workflows/tests/test_ci_gate.py`
