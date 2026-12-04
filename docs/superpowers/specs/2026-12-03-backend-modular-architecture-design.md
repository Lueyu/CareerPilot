# CareerPilot 后端模块化架构重构与巨石拆解设计规格

> 日期：2026-12-03
> 状态：已通过设计树审定（待进入实施计划编制）
> 适用范围：`server/app/`、`server/tests/`、`server/acceptance/`、部署启动入口及 `docs/known-issues/` 看板与精讲教程体系

---

## 1. 背景、核心痛点与重构目标

### 1.1 现状问题
1. **单层目录过载**：`server/app/services/` 单层平铺了 **134 个 `.py` 文件**（含 `__init__.py`），`server/app/` 根目录额外散落 **19 个 `.py` 文件**。Wave 1~4 演进沉淀的 AI Agent 底座能力（ReAct 循环、工具注册与 HITL 审批、三级混合意图路由、条件状态图、四阶段 Hybrid RAG、双层记忆、多厂商 LLM 网关、离线/旁路评测与遥测）与求职学习业务代码按字母序混排，无法从目录结构辨识系统分层与模块职责。
2. **千行巨石文件堆积**：存量代码中超过 550 行的文件共 **20 个**（其中超 1000 行达 **7 个**，最高 `study_chat.py` 2230 行、`live_exam_tasks.py` 2079 行、`hybrid_rag.py` 1641 行），单文件内混杂并发控制、预算计算、模型编排与持久化细节，人工阅读与局部维护成本极高。
3. **反向依赖环路**：部分 AI 底座文件直接反向 `import` 具体业务域代码（共 4 处耦合环），例如 `prompt_registry.py` 反向导入 18 个业务文件，而底层 `llm.py` 又导入 `prompt_registry.py`，导致模块无法独立演进与单测。
4. **测试强耦合**：`server/tests/` 下共 **197 个测试文件**，包含 **593 处** `app.services` 导入与 **937 处** 对象级 `monkeypatch.setattr(module, ...)` 调用。若使用普通 `from new_mod import *` 垫片过渡，`monkeypatch` 会打在垫片命名空间上而对真实模块静默失效。

### 1.2 核心目标
1. **尖叫架构（Screaming Architecture）**：彻底解散扁平的 `app/services/`，将代码划分为 `ai/`（AI Agent 核心底座）、`domains/`（7 大求职学习业务域）、`platform/`（通用平台与安全底座）、`entrypoints/`（CLI/Worker 进程装配层）四大清晰命名空间，`server/app/` 根目录净空至仅剩 4 个核心入口文件（`main.py`、`public_main.py`、`config.py`、`db.py`），保持 `api/` 与 `models/` 目录路径稳定。
2. **严格无环单向依赖（DAG）**：剪断 4 处底座反向依赖，建立 `{api, entrypoints} → domains → ai → platform → {models, config, db}` 的 100% 严格单向依赖链，严禁反向导入。
3. **巨石文件全量拆解**：将全部 20 个 `> 550 行` 的大文件拆解为职责单一的子包（单文件目标 `150~400 行`，硬门禁上限 `<= 550 行`）。
4. **零业务语义变更与零兼容死代码**：重构过程严格保持全部产品业务语义、API 契约与数据库结构不变；按模块分批使用 AST 脚本同步重写源码、测试、验收与部署脚本导入路径，不留双轨兼容垫片。
5. **看板与教程全链路对齐**：同步更新 `KNOWN_ISSUES.md`、`docs/known-issues/index.html`、`timeline.html`、41 篇 v2 精讲教程（`tutorials/*.html` 与 `STUDY_GUIDE.md`）及相关架构文档中的代码路径、行号区间与分层说明。

---

## 2. 顶层分层架构与无环依赖契约

### 2.1 目标目录树全景

```text
server/app/
├── main.py                     # 个人/主站 FastAPI 应用入口
├── public_main.py              # 公开版独立 FastAPI 应用入口
├── config.py                   # 全局唯一 Settings 配置源
├── db.py                       # SQLAlchemy Base 与异步 Session 工厂
│
├── ai/                         # 【第 2 层：AI Agent 核心引擎底座】（严禁 import domains/api/entrypoints）
│   ├── harness/                # Agent 运行时控制面
│   │   ├── loop/               # 有界 ReAct 循环、三重硬预算熔断、工具错误自愈
│   │   ├── tools/              # ToolSpec 协议、严格参数校验、HITL 提案幂等执行框架
│   │   ├── routing/            # 三层混合意图路由（规则层 + 原型向量层 + Flash 分类层）
│   │   ├── workflow/           # 显式会话模式治理与确定性条件工作流状态图
│   │   └── context/            # 模型感知分词预算、多轮观测折叠（Masking）、不可信输入边界
│   ├── rag/                    # 四阶段混合检索引擎（切片头注入 / 词法 BM25 / 向量召回 / 融合重排 / 管线）
│   ├── memory/                 # 双层记忆引擎
│   │   ├── short_term/         # 会话内记忆：钉住事实、分代滚动摘要、溢出自适应压缩
│   │   └── long_term/          # 跨会话记忆：槽位推断、冲突演化治理、三维时间衰减排序
│   ├── llm/                    # 模型通信网关底座
│   │   ├── adapter/            # AgentAdapter 原生多轮消息协议与不可变结果契约
│   │   ├── stream.py           # 有界 SSE 流解析与增量 tool_calls 拼装
│   │   ├── dialect.py          # 多供应商 OpenAI 兼容协议方言归一化
│   │   ├── structured_output.py# Strict JSON Schema 受限解码与单次路径修复
│   │   ├── presets.py          # 供应商预设与参考计费单价目录
│   │   ├── endpoint_config.py  # 模型端点与密钥绑定解析
│   │   ├── prompts/            # Prompt 与工具 Schema 哈希指纹注册表
│   │   └── billing/            # 私有模型额度预留与精确结算账本
│   ├── eval/                   # 评估引擎（LLM-as-a-Judge 通用判分协议、Shadow Judge 对比引擎）
│   └── telemetry/              # AI 可观测性（GenAI Span 追踪、Prometheus 指标、四层诊断、开发遥测、异常告警）
│
├── domains/                    # 【第 3 层：求职学习核心业务域】（仅可向下 import ai/platform/models）
│   ├── study/                  # 伴学对话编排、11 个视觉教学工具、学习笔记、随堂演练、模拟面试
│   ├── assessment/             # 6 题型组卷、实时考场任务、评分 Worker、Rubric 契约、能力画像、复测映射
│   ├── bank/                   # 题库管理、面经文本提取、出题与审题、标准答案生成、行业分类与 JD 对标
│   ├── learning/               # 学习闭环排程、源码绑定练习反馈、每日计划、冲刺课表、进化实验室
│   ├── project/                # 仓库阶段 DAG 引擎、多轮深度源码解读、项目上下文快照与练习
│   ├── podcast/                # 播客讲稿生成、租约后台队列、播客目录与离线语音合成
│   └── public/                 # 公开版教练对话、公开身份限流、公开模型网关、资产管线与内容审核
│
├── platform/                   # 【第 1 层：通用平台与安全底座】（严禁 import ai/domains/api/entrypoints）
│   ├── auth/                   # 账号注册/认领/会话/恢复、NIST 安全原语、OAuth2+PKCE、本地凭据与密文存储
│   ├── workspace/              # 本地工作空间幂等初始化与跨环境快照迁移
│   ├── repos/                  # GitHub / GitCode 只读客户端、GitHub 发布客户端、传输代理与仓库凭据
│   ├── documents/              # 进程树隔离文档解析器、安全策略与纯文本提取
│   ├── security/               # 出站 URL 安全策略、DNS 防重绑定连接池（outbound）与反馈审核投递
│   ├── runtime/                # 租约监督执行、故障恢复隔离（quarantine）、PG 令牌桶限流、失败信号、探针与契约
│   └── i18n/                   # 界面与生成任务多语言文案底座
│
├── entrypoints/                # 【第 4 层：CLI 与后台进程装配入口】（与 api/ 同级，允许组装全层）
│   ├── workers/                # project_worker（统一后台 Worker 子包）、alert_worker
│   ├── showcase/               # 演示工作空间题库/伴学/训练全套种子装配
│   ├── seed.py                 # 个人默认工作空间幂等初始化入口
│   ├── tenant_init.py          # 云端单租户实例初始化入口
│   └── personal_startup.py     # 个人模式启动前置安全校验入口
│
├── api/                        # 【第 4 层：HTTP 路由入口】（保持现有目录与文件结构不动）
└── models/                     # 【第 0 层：SQLAlchemy ORM 数据模型】（保持现有目录与文件结构不动）
```

### 2.2 分层依赖流向图

```mermaid
flowchart TD
    Entry["第 4 层：入口装配层<br/>app/api/* · app/entrypoints/* · main.py · public_main.py"]
    Domains["第 3 层：业务领域层<br/>app/domains/{study, assessment, bank, learning, project, podcast, public}"]
    AI["第 2 层：AI Agent 核心底座<br/>app/ai/{harness, rag, memory, llm, eval, telemetry}"]
    Platform["第 1 层：通用平台与安全底座<br/>app/platform/{auth, workspace, repos, documents, security, runtime, i18n}"]
    Foundation["第 0 层：数据与配置基座<br/>app/models/* · app/config.py · app/db.py"]

    Entry --> Domains
    Entry --> AI
    Entry --> Platform
    Domains --> AI
    Domains --> Platform
    AI --> Platform
    Platform --> Foundation
    AI --> Foundation
    Domains --> Foundation
```

### 2.3 包门面（Package Facade）可读性规范
- 每个一级与二级模块包的 `__init__.py` 必须包含：
  1. **3~5 行模块头部 docstring**：写明「本模块唯一职责、上游调用方、下游依赖边界」；
  2. **显式 `__all__` 导出列表**：对外暴露稳定的高层函数、数据类与异常类型，内部拆分子文件以职责命名，外部调用方优先从子包入口导入（测试需针对具体子文件打 `monkeypatch` 的场景除外）。

---

## 3. 四处反向依赖环路解耦设计（零业务语义变更）

为确保 `app/ai/` 对 `app/domains/` 实现 **0 导入**，采用轻量级协议与注册反转剪断现有 4 处耦合：

### 3.1 工具执行底座与业务工具实现分离
- **现状问题**：`agent_react.py` 直接导入 `agent_tools.py` 与 `study_teaching_tools.py`；`agent_tools.py` 与 `hitl_tools.py` 互相导入，且直接耦合 `project_sources`、`study_project_evidence`、`learning_memory`。
- **解耦方案**：
  - `app/ai/harness/tools/` 仅定义通用的 `ToolSpec`、`AgentToolContext`（以泛型/字典载荷传递工作空间与会话句柄）、严格 Pydantic 参数校验器、工具输出截断器与 `HITLProposalEngine` 幂等持久化协议。
  - 具体领域工具移回对应业务域：
    - 11 个视觉教学渲染工具 → `app/domains/study/teaching_tools/`
    - 伴学只读取证工具（搜题库、读笔记、搜仓库代码、读文件行、查用户记忆）及写笔记提案工具 → `app/domains/study/agent_tools/`
    - 记忆候选与练习题写提案工具 → `app/domains/learning/hitl_proposals.py`
  - `domains/study/chat/` 在组装伴学 ReAct 会话时，将本域工具集合显式注入 `run_bounded_react_loop(..., toolset=...)`。

### 3.2 Prompt 注册表依赖反转
- **现状问题**：`prompt_registry.py` 顶层主动 `import` 了 18 个业务模块以收集系统 Prompt 和工具 Schema 指纹，而底层 `llm.py` 又导入 `prompt_registry.py`，形成覆盖半个代码库的巨型导入环。
- **解耦方案**：
  - `app/ai/llm/prompts/` 仅保留纯函数哈希计算（`canonical_sha256`、`messages_system_sha256`、`tools_schema_sha256`）、`PromptBundleSpec` 数据结构以及支持延迟回调注册的 `PromptRegistry` 单例。
  - 各业务域模块在自身包加载或注册钩子中调用 `register_prompt_bundle(...)`（或在 `app/domains/prompt_catalog.py` 集中汇总业务 Prompt 清单供评测与后台巡检读取）；`ai/llm/adapter/` 只依赖 `ai/llm/prompts/` 内的纯接口，彻底切断 `llm → domains` 链路。

### 3.3 Hybrid RAG 检索内核与业务语料组装分离
- **现状问题**：`hybrid_rag.py` 直接导入 `bank_practice` 与 `study_chat_context`。
- **解耦方案**：
  - `app/ai/rag/` 纯粹负责结构化切片、上下文头拼接、BM25 分词检索、向量召回、RRF/重排融合及 `SearchChunk` 索引读写，接收标准化的 `RagDocumentInput` / 过滤条件参数。
  - 题库练习过滤与伴学冻结上下文片段的组装逻辑分别抽回 `app/domains/bank/` 与 `app/domains/study/`，整理为标准输入后再调用 `app/ai/rag/`。

### 3.4 长期记忆引擎与各域记忆源解耦
- **现状问题**：`memory_context.py` 直接导入 `bank_review_memory`、`learning_memory`、`project_candidates`、`project_memory`、`study_chat_context`。
- **解耦方案**：
  - `app/ai/memory/long_term/` 保留槽位推断（`infer_memory_slot`）、冲突检测演化（`detect_conflicting_active_memory`）、三维衰减排序（`ranking.py`）与 Token 预算拼装算法，定义 `MemoryProvider` 回调接口。
  - 题库复习记忆、学习记忆、项目记忆的查询适配器由 `domains/` 层组装传入（或在 `domains/study/memory_federation.py` 聚合各域记忆源后交由 `ai/memory/long_term` 排序裁剪）。

### 3.5 LLM Judge 通用判分协议与测评 Rubric 分离
- **现状问题**：`llm_judge.py` 与 `shadow_judge.py` 直接绑定 `assessment_rubric`、`grading_cache`、`assessment_versions`、`assessment_worker`。
- **解耦方案**：
  - `app/ai/eval/` 抽离通用的结构化锚点判分器（`rubric_judge.py`：接收通用评分维度定义、待评文本、温度与校验护栏，输出有限数值与证据切片）及双模型旁路对比统计器（`shadow_runner.py`）。
  - 测评专属版本冻结、评分缓存读写、考题 Rubric 映射与重放队列对接保留在 `app/domains/assessment/grading/`，向下调用 `app/ai/eval/`。

---

## 4. 全量 153 个存量文件一对一归宿映射表

### 4.1 `server/app/` 根目录 19 个文件归宿

| 原文件路径（相对 `server/app/`） | 行数 | 目标模块路径（相对 `server/app/`） | 处理方式 |
| --- | ---: | --- | --- |
| `main.py` | 174 | `main.py` | 原位保留 |
| `public_main.py` | 142 | `public_main.py` | 原位保留 |
| `config.py` | 169 | `config.py` | 原位保留 |
| `db.py` | 13 | `db.py` | 原位保留 |
| `project_worker.py` | 608 | `entrypoints/workers/project_worker/{loop,dispatchers,lifecycle,__main__}.py` | **巨石拆解** + 迁入入口层 |
| `alert_worker.py` | 54 | `entrypoints/workers/alert_worker.py` | 迁入入口层 |
| `seed.py` | 271 | `entrypoints/seed.py` | 迁入入口层 |
| `tenant_init.py` | 73 | `entrypoints/tenant_init.py` | 迁入入口层 |
| `personal_startup.py` | 6 | `entrypoints/personal_startup.py` | 迁入入口层 |
| `showcase.py` | 97 | `entrypoints/showcase/__main__.py`（及 `runner.py`） | 迁入演示种子子包 |
| `showcase_questions.py` | 121 | `entrypoints/showcase/questions.py` | 迁入演示种子子包 |
| `showcase_study.py` | 244 | `entrypoints/showcase/study.py` | 迁入演示种子子包 |
| `showcase_training.py` | 273 | `entrypoints/showcase/training.py` | 迁入演示种子子包 |
| `alert_mail.py` | 26 | `ai/telemetry/alerts/mail.py` | 随告警子包归位 |
| `observability.py` | 264 | `ai/telemetry/http_middleware.py` | 迁入可观测性底座 |
| `i18n.py` | 57 | `platform/i18n/core.py` | 迁入平台多语言子包 |
| `generation_i18n.py` | 17 | `platform/i18n/generation.py` | 迁入平台多语言子包 |
| `input_contracts.py` | 81 | `platform/runtime/input_contracts.py` | 迁入平台运行时契约 |
| `readiness.py` | 21 | `platform/runtime/readiness.py` | 迁入平台探针模块 |

### 4.2 `server/app/services/` 全部 134 个文件归宿

#### A. 迁入 `app/ai/`（共 30 个 `services/` 原文件）

| 原文件名（`services/` 下） | 行数 | 目标路径（相对 `server/app/`） | 备注 |
| --- | ---: | --- | --- |
| `agent_react.py` | 470 | `ai/harness/loop/react.py` | 有界 ReAct 主循环 |
| `agent_tools.py` | 570 | 协议入 `ai/harness/tools/registry.py`；业务工具入 `domains/study/agent_tools/` | **超限拆解 + 破环解耦** |
| `hitl_tools.py` | 601 | 引擎入 `ai/harness/tools/hitl.py`；提案工具入 `domains/{study,learning}/` | **巨石拆解 + 破环解耦** |
| `intent_router.py` | 733 | `ai/harness/routing/{spec_loader,rule_tier,vector_tier,flash_tier,router}.py` | **巨石拆解** |
| `conditional_workflow.py` | 519 | `ai/harness/workflow/{session_mode,mock_graph,project_graph}.py` | 按模式与状态图分文件 |
| `token_counter.py` | 282 | `ai/harness/context/token_counter.py` | 离线精确分词预算 |
| `context_masking.py` | 238 | `ai/harness/context/masking.py` | 工具输出截断与观测折叠 |
| `untrusted_source.py` | 78 | `ai/harness/context/untrusted_envelope.py` | 不可信输入防注入信封 |
| `hybrid_rag.py` | 1641 | `ai/rag/{chunking,lexical,vector,rerank,pipeline}.py`（业务过滤回 `domains/`） | **巨石拆解 + 破环解耦** |
| `context_memory.py` | 619 | `ai/memory/short_term/{pinned_facts,rolling_summary,shrink_refit}.py` | **巨石拆解** |
| `memory_context.py` | 641 | `ai/memory/long_term/{slots,conflict,budget_assembler}.py`（数据源回 `domains/`） | **巨石拆解 + 破环解耦** |
| `memory_ranking.py` | 178 | `ai/memory/long_term/ranking.py` | 三维时间衰减排序 |
| `llm.py` | 1025 | `ai/llm/adapter/{types,config_store,messages,client}.py` | **巨石拆解** |
| `llm_stream.py` | 409 | `ai/llm/stream.py` | SSE 流与流式工具拼装 |
| `llm_dialect.py` | 414 | `ai/llm/dialect.py` | 多供应商协议方言适配 |
| `llm_presets.py` | 227 | `ai/llm/presets.py` | 模型预设与参考单价 |
| `llm_endpoint_config.py` | 28 | `ai/llm/endpoint_config.py` | 端点与模型键解析 |
| `structured_output.py` | 445 | `ai/llm/structured_output.py` | Strict JSON 受限解码 |
| `prompt_registry.py` | 916 | 底座入 `ai/llm/prompts/{fingerprint,models,registry}.py`；清单入 `domains/prompt_catalog.py` | **巨石拆解 + 破环解耦** |
| `private_model_billing.py` | 599 | `ai/llm/billing/{pricing,ledger}.py` | **超限拆解** |
| `llm_judge.py` | 298 | 通用协议入 `ai/eval/rubric_judge.py`；考题对接留 `domains/assessment/grading/open_judge.py` | 职责解耦 |
| `shadow_judge.py` | 416 | 对比核心入 `ai/eval/shadow_runner.py`；测评队列对接留 `domains/assessment/grading/shadow_service.py` | 职责解耦 |
| `tracing.py` | 468 | `ai/telemetry/tracing.py` | GenAI Span 与 OTLP 导出 |
| `prometheus_metrics.py` | 255 | `ai/telemetry/metrics.py` | Prometheus 指标导出 |
| `diagnostics.py` | 348 | `ai/telemetry/diagnostics.py` | 四层脱敏诊断记录器 |
| `dev_telemetry.py` | 1039 | `ai/telemetry/analytics/{collectors,aggregations,evaluators,reports}.py` | **巨石拆解** |
| `alerts.py` | 230 | `ai/telemetry/alerts/incidents.py` | 持久化异常告警与意图 |
| `alert_config.py` | 57 | `ai/telemetry/alerts/config.py` | 告警配置 |
| `alert_observers.py` | 225 | `ai/telemetry/alerts/observers.py` | 五类证据与账本健康观察器 |
| `alert_transport.py` | 30 | `ai/telemetry/alerts/transport.py` | 有界超时 SMTP 传输 |

*(注：上表列 30 项，其中 4 项 `alert*` 含于 `services/` 内，计 30 个 `services/` 原文件归入 `ai/`。)*

#### B. 迁入 `app/platform/`（共 22 个 `services/` 原文件）

| 原文件名（`services/` 下） | 行数 | 目标路径（相对 `server/app/`） | 备注 |
| --- | ---: | --- | --- |
| `auth_accounts.py` | 631 | `platform/auth/{registration,sessions,recovery}.py` | **巨石拆解** |
| `auth_security.py` | 310 | `platform/auth/security.py` | 密码哈希与令牌原语 |
| `oauth_providers.py` | 454 | `platform/auth/oauth.py` | OAuth2 + PKCE 提供方 |
| `local_credentials.py` | 159 | `platform/auth/local_credentials.py` | 本地凭据注册与校验 |
| `secret_storage.py` | 100 | `platform/auth/secret_storage.py` | 应用密钥认证加密存储 |
| `workspaces.py` | 33 | `platform/workspace/setup.py` | 工作空间幂等创建 |
| `native_workspace_transfer.py` | 204 | `platform/workspace/transfer.py` | 工作空间快照导入迁移 |
| `github_repo.py` | 144 | `platform/repos/github_read.py` | GitHub 只读分析客户端 |
| `github_publish.py` | 173 | `platform/repos/github_write.py` | GitHub REST 内容提交客户端 |
| `gitcode_repo.py` | 255 | `platform/repos/gitcode_read.py` | GitCode v5 只读客户端 |
| `repo_transport.py` | 49 | `platform/repos/transport.py` | 直连/中继仓库读取策略 |
| `repository_credentials.py` | 61 | `platform/repos/credentials.py` | 工作空间仓库凭据解析 |
| `document_policy.py` | 70 | `platform/documents/policy.py` | 有界文档解析安全策略 |
| `document_runner.py` | 239 | `platform/documents/runner.py` | 独立进程树解析监管 |
| `document_worker.py` | 166 | `platform/documents/worker.py` | 单文档有界解析子进程 |
| `text_extract.py` | 74 | `platform/documents/text_extract.py` | 上传文件转纯文本 |
| `model_outbound.py` | 369 | `platform/security/outbound.py` | 出站域名白名单与 TCP 防重绑定池 |
| `feedback_delivery.py` | 279 | `platform/security/feedback_delivery.py` | 用户反馈审核与安全投递 |
| `lease_execution.py` | 132 | `platform/runtime/lease_execution.py` | 租约所有权确认与并发监管 |
| `recovery_control.py` | 55 | `platform/runtime/recovery_control.py` | 灾难恢复隔离闸门 |
| `api_rate_limits.py` | 72 | `platform/runtime/rate_limits.py` | PG 共享令牌桶限流 |
| `failure_signals.py` | 53 | `platform/runtime/failure_signals.py` | 进程内有界故障信号计数 |

*(共 22 个 `services/` 原文件归入 `platform/`。)*

#### C. 迁入 `app/domains/`（共 81 个 `services/` 原文件 + 删除旧 `services/__init__.py` 1 个 = 82 个，合计 30 + 22 + 82 = 134 个 `services/*.py` 全覆盖）

1. **`domains/study/`（17 个原文件）**
   - `study_chat.py` (2230L) → **巨石拆解**为 `domains/study/chat/{channels,budget,orchestrator,persistence,service}.py`
   - `study_chat_capacity.py` (51L) → `domains/study/chat/capacity.py`
   - `study_chat_context.py` (494L) → `domains/study/context_snapshot.py`
   - `study_teaching_tools.py` (953L) → **巨石拆解**为 `domains/study/teaching_tools/{schemas,diagrams,interactive_cards,registry}.py`
   - `study_project_evidence.py` (618L) → **巨石拆解**为 `domains/study/project_evidence/{checkout_reader,excerpt_builder,matcher}.py`
   - `study_evidence_search.py` (184L) → `domains/study/evidence_search.py`
   - `study_blocks.py` (128L) → `domains/study/blocks.py`
   - `study_routing.py` (234L) → `domains/study/routing_policy.py`
   - `study_teaching.py` (21L) → `domains/study/teaching_strategy.py`
   - `teaching.py` (340L) → `domains/study/seven_step_teaching.py`
   - `answer_guides.py` (135L) → `domains/study/answer_guides.py`
   - `study_notes.py` (314L) → `domains/study/notes.py`
   - `note_store.py` (99L) → `domains/study/note_store.py`
   - `study_practice.py` (404L) → `domains/study/practice.py`
   - `study_interview_questions.py` (283L) → `domains/study/conversation_questions.py`
   - `mock_interview.py` (232L) → `domains/study/mock_interview.py`
   - `interview_workflow.py` (105L) → `domains/study/interview_workflow.py`
   *(共 17 个原文件)*

2. **`domains/assessment/`（11 个原文件）**
   - `interview_exam.py` (1405L) → **巨石拆解**为 `domains/assessment/exams/{schemas,builder,live_generator,submission}.py`
   - `live_exam_tasks.py` (2079L) → **巨石拆解**为 `domains/assessment/live_tasks/{planner,scanner,runner,task_center}.py`
   - `assessment_worker.py` (910L) → **巨石拆解**为 `domains/assessment/worker/{outbox,rule_grader,publisher,executor}.py`
   - `assessment_jobs.py` (380L) → `domains/assessment/jobs.py`
   - `assessment_rubric.py` (362L) → `domains/assessment/rubric.py`
   - `assessment_versions.py` (384L) → `domains/assessment/versions.py`
   - `scorer.py` (313L) → `domains/assessment/grading/scorer.py`
   - `grading_cache.py` (297L) → `domains/assessment/grading/cache.py`
   - `competency.py` (172L) → `domains/assessment/competency.py`
   - `retest_targets.py` (222L) → `domains/assessment/retest_targets.py`
   - `followup.py` (55L) → `domains/assessment/followup.py`

3. **`domains/bank/`（14 个原文件）**
   - `answer_gen.py` (705L) → **巨石拆解**为 `domains/bank/answer_gen/{prompts,validator,generator}.py`
   - `bank_practice.py` (87L) → `domains/bank/practice.py`
   - `bank_review_actions.py` (337L) → `domains/bank/review_actions.py`
   - `bank_review_memory.py` (120L) → `domains/bank/review_memory.py`
   - `experienced_bank.py` (264L) → `domains/bank/experienced_pack.py`
   - `starter_pack_generator.py` (261L) → `domains/bank/starter_pack.py`
   - `question_generation.py` (360L) → `domains/bank/question_generation.py`
   - `question_review.py` (110L) → `domains/bank/question_review.py`
   - `interview_import_text.py` (73L) → `domains/bank/import_text.py`
   - `interview_rewrite.py` (83L) → `domains/bank/rewrite.py`
   - `selection.py` (178L) → `domains/bank/selection.py`
   - `industry_taxonomy.py` (497L) → `domains/bank/taxonomy.py`
   - `benchmark_jd.py` (93L) → `domains/bank/benchmark_jd.py`
   - `tenant_standard.py` (52L) → `domains/bank/tenant_standard.py`

4. **`domains/learning/`（10 个原文件）**
   - `learning_loop.py` (82L) → `domains/learning/loop.py`
   - `learning_feedback.py` (546L) → 拆分为 `domains/learning/feedback/{activity,submission}.py`（预留低于 550 行余量）
   - `learning_exposure.py` (101L) → `domains/learning/exposure.py`
   - `learning_memory.py` (322L) → `domains/learning/memory.py`
   - `task_memory.py` (128L) → `domains/learning/task_memory.py`
   - `planner.py` (113L) → `domains/learning/planner.py`
   - `daily_learning_plan.py` (189L) → `domains/learning/daily_plan.py`
   - `personal_daily_learning_plan.py` (47L) → `domains/learning/personal_daily_plan.py`
   - `agent_sprint_curriculum.py` (451L) → `domains/learning/sprint_curriculum.py`
   - `evolution.py` (365L) → `domains/learning/evolution.py`

5. **`domains/project/`（17 个原文件 + `project_prompts/__init__.py` 子目录）**
   - `project_autopilot_engine.py` (1181L) → **巨石拆解**为 `domains/project/autopilot/{dag,static_stages,model_stages,synthesis,runner}.py`
   - `project_autopilot_config.py` (46L) → `domains/project/autopilot/config.py`
   - `project_autopilot_sources.py` (295L) → `domains/project/autopilot/sources.py`
   - `project_deep_analysis.py` (420L) → `domains/project/deep_analysis.py`
   - `project_analyzer.py` (196L) → `domains/project/static_analyzer.py`
   - `project_jobs.py` (460L) → `domains/project/jobs.py`
   - `project_stage_splits.py` (217L) → `domains/project/stage_splits.py`
   - `project_run_compatibility.py` (55L) → `domains/project/run_compatibility.py`
   - `project_scheduler.py` (95L) → `domains/project/scheduler.py`
   - `project_sources.py` (209L) → `domains/project/sources.py`
   - `project_practice.py` (332L) → `domains/project/practice.py`
   - `project_candidates.py` (138L) → `domains/project/candidates.py`
   - `project_claim_registry.py` (71L) → `domains/project/claim_registry.py`
   - `project_context.py` (72L) → `domains/project/context.py`
   - `project_assessment.py` (37L) → `domains/project/assessment_freeze.py`
   - `project_memory.py` (135L) → `domains/project/memory.py`
   - `project_report_i18n.py` (16L) → `domains/project/report_i18n.py`
   - `project_prompts/__init__.py` (8L) → `domains/project/prompts.py`

6. **`domains/podcast/`（4 个原文件）**
   - `podcast_content.py` (392L) → `domains/podcast/content.py`
   - `podcast_jobs.py` (291L) → `domains/podcast/jobs.py`
   - `podcast_library.py` (343L) → `domains/podcast/library.py`
   - `podcast_voice.py` (429L) → `domains/podcast/voice.py`

7. **`domains/public/`（8 个原文件）**
   - `public_coach.py` (521L) → 拆分为 `domains/public/coach/{turns,session}.py`（低于 550 行门禁）
   - `public_identity.py` (171L) → `domains/public/identity.py`
   - `public_library_extract.py` (21L) → `domains/public/library_extract.py`
   - `public_library_presets.py` (59L) → `domains/public/library_presets.py`
   - `public_model.py` (449L) → `domains/public/model_gateway.py`
   - `public_native_runtime.py` (205L) → `domains/public/native_runtime.py`
   - `asset_pipeline.py` (148L) → `domains/public/asset_pipeline.py`
   - `content_validation.py` (137L) → `domains/public/content_validation.py`

8. **移除空壳**：Wave 4 完成全部引用切换后，删除 `services/__init__.py` 及整个 `server/app/services/` 目录（合计：30 + 22 + 17 + 11 + 14 + 10 + 17 + 4 + 8 + 1 = **134 个 `services/*.py` 文件 100% 精确映射**）。

---

## 5. AST 安全迁移、测试 `monkeypatch` 保护与门禁规范

### 5.1 全仓引用扫描范围（零遗漏）
每次移动或拆解一个模块时，AST 导入重写脚本必须覆盖以下全部路径：
1. `server/app/`（含 `api/`、`models/`、`ai/`、`domains/`、`platform/`、`entrypoints/`）
2. `server/tests/`（全部 197 个测试文件）
3. `server/acceptance/`（全部 12 个评测与浏览器验收脚本）
4. `server/*.py` 顶层脚本（`migrate_secrets.py`、`provision_recovery_control.py`、`token_lifecycle.py`、`validate_recovery.py`、`bench_study_chat.py`）
5. `server/Dockerfile`、`server/Dockerfile.seed`、`docker-compose.yml`
6. `deploy/`（`start-personal.ps1`、`personal-processes.ps1`、`handoff-project-worker.py`、`deploy/public/*`、`deploy/tenant/*`）
7. `scripts/`（`scripts/agent/candidate_delivery.py` 等）

### 5.2 937 处测试 `monkeypatch` 防失效准则
1. **禁止留 `from new_pkg import *` 垫片**：彻底重写测试中的导入目标并删除原路径文件，杜绝补丁打在废弃命名空间上的静默失效。
2. **模块命名空间契约核验**：拆解巨石文件（如将 `study_chat.py` 拆为 `domains/study/chat/{channels,budget,orchestrator,persistence,service}.py`）时：
   - 先用 AST 脚本扫描 `server/tests/` 中所有针对原模块执行 `monkeypatch.setattr(target_mod, "attr_name", ...)` 或 `"app.services.xxx.attr_name"` 的测试点；
   - 将测试中的 `monkeypatch` 精确指向**实际读取该属性的子模块**（例如 `orchestrator.py` 在内部调用辅助函数时，测试补丁对准 `orchestrator` 或通过依赖参数注入），并在拆解当步立即运行对应测试集确认拦截生效；
   - 保留 `app/api/v1/study_chat.py` 等路由层已被测试直接引用的命名空间绑定（参见 `docs/dev-standards.md` 第 7.1 节记录的 `noqa: F401` 契约）。

### 5.3 永久架构防腐单测（`server/tests/test_architecture_boundaries.py`）
在 Wave 1 率先建立该测试（对尚未迁移的旧路径使用显式递减白名单，Wave 4 白名单清零）：
1. **单向分层检查**：用 `ast.parse` 扫描 `app/` 全量 `.py` 文件，断言：
   - `app/platform/` 不得导入 `app.ai`、`app.domains`、`app.api`、`app.entrypoints`；
   - `app/ai/` 不得导入 `app.domains`、`app.api`、`app.entrypoints`；
   - `app/domains/` 不得导入 `app.api`、`app.entrypoints`；
2. **文件体量红线**：断言 `app/ai/`、`app/domains/`、`app/platform/`、`app/entrypoints/` 下任意单个 `.py` 文件行数 **`<= 550 行`**；
3. **门面规范检查**：断言上述四大命名空间下所有非空子包的 `__init__.py` 均包含模块 docstring 与显式 `__all__` 定义；
4. **旧目录清零检查**：Wave 4 断言 `server/app/services` 目录不存在，且全仓代码无 `app.services` 导入残留。

---

## 6. 看板（`index.html`）与精讲教程同步更新规格

经实证排查，仓库内存在两套关联的看板/教程构建链路，Wave 4 收官阶段须按以下精确链路同步，避免互相覆盖：

### 6.1 短板清单与主控台看板（`KNOWN_ISSUES.md` → `docs/known-issues/index.html` & `timeline.html`）
1. 更新主仓 `KNOWN_ISSUES.md` 中全部 159 处源码路径引用（例如将 `server/app/services/hybrid_rag.py` 更新为 `server/app/ai/rag/` 对应子模块路径，将 `agent_react.py` 更新为 `server/app/ai/harness/loop/react.py` 等）。
2. 检查本地 `personal/tutorials_builder/`（v2 双视图总控台编译器，详见 `docs/superpowers/specs/2026-12-03-unified-tutorials-design.md`）：
   - 同步更新 `personal/tutorials_builder/source_snapshot/KNOWN_ISSUES.md` 与 `items_parsed.json`（及 `scripts/build_known_issues_page.py` 兼容模板），确保无论运行 v2 统一编译器 `personal/tutorials_builder/build_all.py` 还是基础看板脚本，生成的 `docs/known-issues/index.html` 与 `timeline.html` 均保留完整的**双视图课程总控台（日/夜主题、6 章课程入口 + 短板看板）**且所有卡片「代码位置」100% 指向重构后的真实模块路径。

### 6.2 41 篇 v2 精讲教程、Wave 4 报告与讲义同步
1. **v2 统一教程源规格更新**：更新 `personal/tutorials_builder/` 下各章节规格文件（`part_ch0_0.py`、`part_ch1_*.py`、`part_ch2_*.py`、`specs_ch3.py`、`part_ch4_*.py`、`part_ch5a_*.py`、`specs_ch5b_ops_eng.py`）中的：
   - **源码切片路径与行号区间**：重新定位到拆解后的新文件路径与真实行号（如 `server/app/ai/harness/loop/react.py`、`server/app/domains/study/chat/orchestrator.py` 等）；
   - **系统位置与 SVG 架构图模块名**：按新的 `ai/{harness,rag,memory,llm,eval,telemetry}` + `domains/*` + `platform/*` 四层架构表述刷新教程中的「系统位置」与架构叙事；
   - 执行 `python personal/tutorials_builder/build_all.py` 重新编译生成 `docs/known-issues/tutorials/*.html`（41 篇）、`docs/known-issues/index.html`、`docs/known-issues/timeline.html`、`docs/known-issues/STUDY_GUIDE.md` 及兼容桥接页，并通过其内置的 `verify_built_site` 校验。
2. **第 4 波报告与架构文档同步**：
   - 更新 `scripts/wave4_tutorials/`、`scripts/build_wave4_reports.py` 并重生成 `docs/known-issues/reports/wave4/*.html` 与 `docs/known-issues/WAVE4_STUDY_GUIDE.md`（及 `WAVE01_STUDY_GUIDE.md`、`WAVE3_STUDY_GUIDE.md`）；
   - 同步更新 `docs/architecture.html`、`docs/dev-standards.md`、`docs/design-patterns-map.md`、`docs/agent/workflow.md` 中的源码位置索引；
   - 严格遵守本地排除规范（对 `personal/tutorials_builder/` 与本地独占教程产物维持既有 `.git/info/exclude` / `--skip-worktree` 边界，不误提交未授权文件）。
3. **路径与行号真值核验**：新增并运行文档引用校验脚本，断言 `KNOWN_ISSUES.md`、`docs/known-issues/index.html`、`tutorials/*.html`、`STUDY_GUIDE.md` 中：
   - `server/app/services/` 旧路径出现次数为 **0**；
   - 所有形如 `server/app/.../*.py` 的代码块路径在当前工作区 **100% 真实存在**。

---

## 7. 四波次（Wave 1 ~ Wave 4）执行与验证路线

整个重构在基于最新 `dev` 创建的独立工作分支上执行，每完成一个子模块必须执行 `ruff check app tests` + 对应隔离测试套件（`run_isolated_tests.py`）全绿后再进入下一步：

| 波次 | 范围 | 核心交付动作与门禁 |
| --- | --- | --- |
| **Wave 1：骨架、门禁与平台入口层** | `test_architecture_boundaries.py` + `platform/`（26 文件）+ `entrypoints/`（9 文件） | 1. 建立目录骨架与 AST 架构边界单测；<br>2. 迁完 `platform/{i18n,runtime,security,documents,repos,workspace,auth}` 并拆解 `auth_accounts.py`（631L）；<br>3. 迁完 `entrypoints/{workers,showcase,seed,tenant_init,personal_startup}`，拆解 `project_worker.py`（608L），同步更新 `Dockerfile*`、`docker-compose.yml`、`deploy/*`；<br>4. 跑通认证、文档、限流、Worker 启动与种子相关隔离测试。 |
| **Wave 2：AI Agent 核心引擎底座** | `ai/{llm,rag,memory,harness,eval,telemetry}`（32 文件）+ 4 处反向依赖解耦 | 1. 迁入并拆解 `ai/llm/`（拆 `llm.py` 1025L、`prompt_registry.py` 916L、`private_model_billing.py` 599L，反转 Prompt 注册）；<br>2. 迁入并拆解 `ai/rag/`（拆 `hybrid_rag.py` 1641L，解耦业务过滤）；<br>3. 迁入并拆解 `ai/memory/`（拆 `context_memory.py` 619L、`memory_context.py` 641L，解耦记忆源）；<br>4. 迁入并拆解 `ai/harness/{loop,tools,routing,workflow,context}`（拆 `intent_router.py` 733L、`hitl_tools.py` 601L、`agent_tools.py` 570L，下沉领域工具）；<br>5. 迁入 `ai/eval/` 与 `ai/telemetry/`（拆 `dev_telemetry.py` 1039L）；<br>6. **里程碑断言**：`test_architecture_boundaries.py` 验证 `app/ai/` 对业务域零导入且单文件全部 `<= 550L`。 |
| **Wave 3：7 大业务域归位与巨石拆解** | `domains/{podcast,public,learning,bank,project,assessment,study}`（81 文件） | 按耦合度从低到高依次推进：<br>1. `podcast/` → `public/`（拆 `public_coach.py`）→ `learning/`（拆 `learning_feedback.py`）；<br>2. `bank/`（拆 `answer_gen.py` 705L）；<br>3. `project/`（拆 `project_autopilot_engine.py` 1181L）；<br>4. `assessment/`（依次拆 `assessment_worker.py` 910L、`interview_exam.py` 1405L、`live_exam_tasks.py` 2079L）；<br>5. `study/`（依次拆 `study_project_evidence.py` 618L、`study_teaching_tools.py` 953L、`study_chat.py` 2230L）。 |
| **Wave 4：旧目录清除、全量回归与看板教程同步** | 删除 `app/services/` + 全套隔离测试 + `docs/known-issues/` 全站重编 | 1. 删除 `server/app/services/`，清零 `test_architecture_boundaries.py` 白名单；<br>2. 执行后端全量 `ruff check` + 全量隔离测试套件 + 前端 `npm test` & `typecheck`；<br>3. 更新 `KNOWN_ISSUES.md`、`personal/tutorials_builder/`、`wave4` 报告脚本与架构文档，重编 `docs/known-issues/index.html`、`timeline.html`、41 篇 `tutorials/*.html` 与 `STUDY_GUIDE.md` 并通过零旧路径与链接完整性校验。 |
