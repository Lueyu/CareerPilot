# InterviewBuddy 大重构架构规范与 `/teamwork` 执行计划

> **代码基线**：`origin/master` `8f3629581236197003f8ea7ec6f25999533fa390` / `origin/dev` `d13103c680623acb9f4f0583cd76cf91dd7387bd`
> **视觉基线**：[Figma · Blueprint II 架构与核心页面改版设计](https://www.figma.com/design/Ut32IePZNTwxDV80P2UdG0)（在 Wave 2/3 前微调第 1、4 页并补 Domain Pack 与咨询 Case 视图）
> **核心定位**：**AI Agent 社招王牌作品 + 有影响力的开源 Local-First 面试引擎 + 2C2G 轻量化云端（手机随时听题/刷题 + 非技术岗位零安装使用）**

---

## 一、已拍板的架构总纲（Teamwork 严禁偏离）

| 维度 | 最终锁定决策 | 工程原因 |
|---|---|---|
| **运行拓扑双模** | `APP_RUNTIME_MODE = local \| cloud`（开源默认 `local`，2C2G ECS 配 `cloud`） | 解决“大陆 2C2G 云端无 GitHub 出口/算力受限”与“非技术人群和手机用户强依赖云端网页”的根本矛盾 |
| **云端边界（2C2G ECS）** | 仅承载轻量 API 能力：文本/PDF/DOCX/PPTX 内存即焚上传、远程 LLM/Embedding/Rerank/ASR/TTS、联网搜索、手机在线播客、模考/拷打/复测；**强制禁用** GitHub 9 阶段深扫、Docker 沙箱、200 文件整目录落盘、本地 ONNX | 镜像直降 >1.1 GB、峰值内存直降 >1.2 GB；2C2G 轻松稳扛 ~20 人并发 |
| **本地边界（Local-First）** | 保留全部硬核技术能力：GitHub/本地仓库源码深挖、本地目录只读授权、Docker 预热池代码沙箱（`local` 可选，补 ADR 解决与 `ADR 0007` 矛盾）、零依赖本地 CLI（`interviewbuddy grill ./repo`） | 面向 AI/后端开发者与 GitHub 开源传播，零公网安全与算力包袱 |
| **云端费用与准入** | 公开免登录只读 Demo（给面试官 10 秒体验）+ 轻量注册（支持可选邀请码）；Embedding/Rerank/TTS 统一预设 **SiliconFlow**（缺 Key/触顶自动降级 PG BM25），联网搜索走 **Bocha（中）+ Tavily（英）**（复用并升级已有 `external_search.py`）；**个人日限额 + 全站金额烧穿硬熔断** | ~20 人种子规模无需造重商业计费与内容风控中台，50 行熔断代码确保绝不欠费 |
| **播客能力** | **保留**手机在线听面试题/答案播客；后端 `sherpa-onnx`/`espeak-ng`/`lameenc` 换为极简 **SiliconFlow Remote HTTP TTS**；**删除**前端整套离线下载/ZIP/设备身份缓存层 | 精准满足手机通勤听题刚需，同时减掉 ~1,500+ 行重前端与 500MB+ 镜像体积 |
| **NL 配置控制面** | **留 2 砍 15+**：保留只读诊断（`inspect_workspace_config`）与学习目标/任务创建 2 个稳定认知工具（常驻不抖动）；砍掉 15+ 破坏性运维 CRUD Committer（归回设置页 GUI） | 保护 C3 Prefix Prompt Cache 命中率、消除误触发、实现「确定性 GUI 控制面 vs 概率性 Agent 推理面」解耦 |
| **WSS Local Bridge** | **砍掉**，改为「轻云端 Web/H5 + 本地完整版/独立 CLI」 | 非技术人群不需要本机隧道，程序员更偏好一键本地/CLI，省 3,000+ 行高危隧道债 |
| **插件化架构** | **Core Harness + 纯声明式 Domain Pack（`packs/<pack_id>/`）**（纯 JSON/Markdown，零任意代码执行）；核心移除其余 6 个空壳行业，首批落地 **`packs/ai-engineering/`** 与 **`packs/management-consulting/`**（AT Kearney / 咨询与战略商分实战包） | 核心永远纯净领域无关；Pack 驱动 Tool Pruning 与 UI 裁剪；支持社区纯数据 PR 贡献新行业 |
| **技能体系** | **5 个通用 Core 技能**（`/exam` 含考后失分复盘、`/grill` 项目深度拷打+卡壳原地教会、`/mianjing` 导入面经结合项目逐题学、`/review` 专项复盘、`/plan` 计划与独立复测）+ **Pack 行业专属技能**（AI 包：`/sysdesign` `/repo`；咨询包：`/case` `/pei`） | 消灭原 11 个重叠技能的心智打架，同时精准覆盖咨询与 AI 工程核心差异场景 |
| **隐私脱敏门控** | 打通 `.pptx` 到项目/资料导入，前端上传 `.pptx/.pdf`/代码切片前提供**浏览器端敏感词一键替换脱敏弹窗**（专防咨询客户 NDA 泄密与代码 `.env`/私钥泄漏），服务端内存即焚不落盘 | 保护 AT Kearney 客户机密数据 + 简历级 Privacy-by-Design 工程亮点 |

---

## 二、红线契约（所有 Teamwork Worker 强制遵守）

> [!CAUTION]
> 以下为仓库 CI 强制门禁，任何 Wave 违反即打回：
> 1. **四层单向无环 DAG**（`server/tests/test_architecture_boundaries.py`）：
>    - `platform` 禁引 `ai` / `domains` / `api` / `entrypoints`
>    - `ai` 禁引 `domains` / `api` / `entrypoints`
>    - `domains` 禁引 `api` / `entrypoints`
>    - `server/app/` 根目录只允许 `{"__init__.py", "main.py", "public_main.py", "config.py", "db.py"}`
> 2. **单文件行数红线**：`platform/`、`ai/`、`domains/`、`entrypoints/` 下**每个 `.py` 文件严格 `<= 550` 行**；每个非空子包 `__init__.py` 必须包含模块 docstring 与显式 `__all__`。
> 3. **严禁破坏的稳定资产（零回归）**：考试冻结快照与 Judge-v2 / D9 原答引用切片验真 / F8 Outbox（`domains/assessment/*`）、8 域能力状态机与同源题排除复测（`domains/learning/*`）、AES-GCM 凭据加密（`platform/auth/*`）、DNS-Pinned 出站 SSRF 护栏（`platform/security/outbound.py`）、OTel GenAI Span 与错误指纹（`ai/telemetry/*`）。
> 4. **Git 隔离与验收**：每个 Wave 必须从最新 `origin/dev` 切独立 worktree 分支开发，通过全量门禁后单开 PR 合入 `dev`；UI 改动必须验证 `standard` 非 Owner 账号零 `403`、日/夜双主题、桌面 `1440px` 与手机 `390px` 零横向溢出。

---

## 三、总体 5-Wave 依赖拓扑与并行视图

```mermaid
flowchart TD
    W1["Wave 1 · 地基止血与大瘦身<br/>并行 Track A/B/C"]
    W2F["Wave 2 前置 · Figma 同步<br/>微调 Page 1 & 4 + 补 Pack/Case 页"]
    W2["Wave 2 · 云端-本地重构 + 蓝图 II 精华<br/>并行 Track A/B/C"]
    W3["Wave 3 · Core Harness + Domain Pack<br/>并行 Track A/B/C (含 AT Kearney 咨询包)"]
    W4["Wave 4 · 开源 60s 上手 + 本地 CLI 钩子<br/>并行 Track A/B"]
    W5["Wave 5 · 实证 Benchmark + 社招级文档重写<br/>并行 Track A/B"]

    W1 --> W2F --> W2 --> W3 --> W4 --> W5
```

---

## 四、逐 Wave 详细任务拆分（可直接派发给 Teamwork）

### Wave 1：地基止血与大瘦身（先减 ~1.5 万行债 + >1.1 GB 镜像）

**分支名**：`refactor/wave1-foundation-slimming`（基于最新 `origin/dev`）
**内部 3 条无文件重叠并行 Track**：

#### Track W1-A · 前端遗产清零 + 去离线播客 + 去物理旋钮 + 去伪术语（Owner: Frontend Worker）
- **文件归属**：仅改 `web/`
- **精确步骤**：
  1. **安全迁出共享依赖再删 `pages/` 与 `seed/`**：
     - 先将 `web/src/seed/api.ts` 中仍在用的 `WorkspaceApiContext`、`SeedApiError`、`createWorkspaceApi` 迁至 `web/src/api/workspaceContext.ts`；
     - 更新引用：`web/src/api/client.ts`、`web/src/components/FeedbackDialog.tsx`、`web/src/components/Topbar.tsx`、`web/src/interview/InterviewShell.tsx`；
     - 删除整个 `web/src/pages/`（30 文件，8,680 行）与 `web/src/seed/`（16 文件，3,033 行）；
     - 清理 `web/src/App.tsx` 顶部的 20+ 旧页面静态 import 与 `NativeWorkspace` 死分支，清理 `web/src/workspace-entry.ts` 对 `pages/*.css` 的引用；
     - 清理或迁移依赖 `seed/` 的过时测试（`web/tests/public-coach.test.mjs`、`public-dashboard.test.mjs`、`import-source-review.test.mjs` 等，保留 `interview-*` 与核心有效测试）。
  2. **播客前端去离线、保手机在线听题**：
     - 删除：`web/src/podcasts/OfflinePodcastEntry.tsx`、`podcastOffline.ts`、`podcastOfflineIdentity.ts`、`podcastOfflineMedia.ts`、`podcastZip.ts`、`web/src/interview/library/PodcastDeviceCopies.tsx`；
     - 清理 `web/src/interview/auth/AuthGate.tsx`（移除 `podcastOfflineIdentity` 导入与调用）和 `web/src/interview/library/Podcasts.tsx`（移除离线下载/ZIP 导出/设备副本按钮，保留简洁的在线播放、倍速与进度续听，确保 `390px` 手机屏操作顺手）；
     - 更新 `web/tests/podcast-player.test.mjs` 移除 `podcastZip` 用例。
  3. **删除 `RotaryKnob`（629 行）换高效单选胶囊**：
     - 删除 `web/src/interview/kit/RotaryKnob.tsx`，移除 `web/src/interview/kit/index.ts` 导出与 `kit.css` 中 RotaryKnob 样式；
     - 改造 `web/src/interview/exam/ExamConfiguration.tsx`（考试时长改为 `15m / 30m / 45m / 60m` 单选胶囊）与 `web/src/interview/library/Podcasts.tsx`（倍速改为 `0.8x / 1.0x / 1.25x / 1.5x` 单选胶囊）。
  4. **全面去伪术语（改成人话）**：
     - 修改 `web/src/interview/library/Library.tsx`、`InterviewNotes.tsx`、`LongTermMemorySection.tsx`：
       - `"AI 自主入库真题、RL 过滤捞回与异步导入"` → `"AI 筛选真题、误筛找回与批量导入"`
       - `"AI 筛选 · RL"` → `"智能筛选"`
       - `"ADMIT · 精准入库"` → `"自动收录"`；`"ADAPT · 结合项目改写"` → `"结合经历改写"`
       - `"Core 置顶"` → `"核心置顶"`

#### Track W1-B · 后端拔除 3 套本地 ONNX + 极简 Remote TTS/OCR/Embedding 切换（Owner: Backend Infra Worker）
- **文件归属**：`server/requirements*.txt`、`server/Dockerfile`、`server/app/platform/tts.py`、`server/app/domains/podcast/voice.py`、`server/app/ai/rag/providers/`、`server/app/ai/harness/routing/router.py`、`server/app/platform/documents/`
- **精确步骤**：
  1. **依赖拆包与镜像瘦身**：
     - 拆分 `server/requirements.txt` 为 `server/requirements-cloud.txt`（移除 `fastembed`、`rapidocr-onnxruntime`、`sherpa-onnx`、`lameenc`）与 `server/requirements-local-extras.txt`（仅本地离线按需安装）；保持 `requirements.txt` 引用 `-r requirements-cloud.txt` 作为默认轻装基线；
     - 修改 `server/Dockerfile`：删除 `apt-get install` 中的 `libgl1`、`libglib2.0-0`、`espeak-ng`、`espeak-ng-data`（仅留 `curl`）。
  2. **新增 `server/app/platform/tts.py`（<=150 行，与 `asr.py` 对称）**：
     - 实现 OpenAI 兼容 `/v1/audio/speech` Remote HTTP TTS 客户端（默认预设 **SiliconFlow** `FunAudioLLM/CosyVoice2-0.5B` / 自定义兼容端点，复用 `platform/security/outbound.py` 出站安全策略，直接返回 MP3 字节流）；
     - 改造 `server/app/domains/podcast/voice.py`（`<= 550` 行）：默认调用 `platform/tts.py` 生成在线播客 MP3，彻底移除 `sherpa_onnx`、`espeak-ng`、`lameenc` 硬依赖；同步更新 `server/tests/test_podcast_voice.py` 与 `test_podcast_content.py`（用 mock HTTP transport 验证 Remote TTS 与异常 fail-closed）。
  3. **Embedding / Rerank 默认切远程 SiliconFlow + BM25 优雅降级**：
     - 修改 `server/app/ai/rag/providers/registry.py` 与 `server/app/ai/harness/routing/router.py`：默认禁用本地 `fastembed`（`RAG_DISABLE_LOCAL_ONNX` 默认 `True`），优先使用 `remote_http.py`（SiliconFlow `/v1/embeddings` + `/v1/rerank`），未配置 Key、超时或熔断时自动无报错降级至 PG Okapi BM25 检索，路由自动回落 Tier-1 + Flash LLM。
  4. **OCR 移除 `rapidocr-onnxruntime` 回退**：
     - 修改 `server/app/platform/documents/worker.py`、`markdown/pdf_tables.py`、`markdown/office_and_code.py`：文字 PDF 沿用纯 Python `pypdf`/`pdfplumber`，扫描件/图片统一走现有 Vision LLM API，移除 `RapidOCR` 隐式导入；更新相关测试中对 `rapidocr_onnxruntime` 的硬依赖断言。

#### Track W1-C · Agent 工具面瘦身（NL 控制面留 2 砍 15+）+ 收拢空壳行业 + 修 `'4.9'` Flake（Owner: Agent Core Worker）
- **文件归属**：`server/app/domains/study/agent_tools/config_tools/`、`server/app/domains/config_control/`、`server/app/api/v1/config_actions.py`、`server/app/ai/harness/tools/registry.py`、`server/app/domains/bank/taxonomy.py`、`server/tests/test_project_scan_coverage.py`
- **精确步骤**：
  1. **NL 配置控制面精简（保护 Prefix Cache）**：
     - 在 `server/app/domains/study/agent_tools/config_tools/` 中**仅保留 2 个认知协作工具**：
       1. `inspect_workspace_config`（只读查看当前模型、目标岗位与能力域）
       2. `manage_learning_goals`（从原 `benchmark_tool.py` 精简抽出：仅支持调整学习目标方向与创建学习/复测任务）
     - 删除 5 个运维 CRUD 工具文件（`models_tool.py`、`projects_tool.py`、`workspace_tool.py`、`library_tool.py`、`feedback_tool.py`）及其 15+ 破坏性 HITL Committer（删模型商、重置密钥、删文档/播客、建/改工作区等全部交回 GUI）；清理 `server/app/domains/config_control/` 中失去调用方的运维服务文件与孤立测试；
     - 在 `server/app/ai/harness/tools/registry.py` 中将保留的 2 个轻量工具纳入稳定工具列表（不再随每轮意图动态插拔 7 个胖 Schema，防止击穿 C3 Prefix KV Cache）。
  2. **暂收 8 行业为 2 行业占位（为 Wave 3 铺路）**：
     - 修改 `server/app/domains/bank/taxonomy.py` 与 `web/src/interview/onboarding/OnboardingWizard.tsx`：`INDUSTRIES` 仅保留 `tech_ai` 与 `management_consulting`（兼容 `finance_consulting` 旧 key 自动映射到 `management_consulting`，其余历史工作区平滑 fallback 不报错）。
  3. **修复 `test_project_scan_coverage.py` 时间戳 `'4.9'` 偶发 Flake**：
     - 在 `server/tests/test_project_scan_coverage.py:80` `test_asset_draft_does_not_republish_legacy_ability_scores` 中将动态 `datetime.now(timezone.utc)` 固定为 `datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)`，彻底消除 `:x4.9xx` 误命中 `'4.9'`。

#### Wave 1 验收门禁
- `python server/run_isolated_tests.py tests/test_architecture_boundaries.py tests/test_podcast_voice.py tests/test_project_scan_coverage.py -q` 全过；
- 全量 `python server/run_isolated_tests.py tests -q --tb=short` 全过；
- `web/`: `npm.cmd test`、`npm.cmd run typecheck`、`npm.cmd run build` 全过，打包体积显著下降；
- `docker build ./server` 确认无 `libgl1`/`espeak-ng`/ONNX 且镜像体积极显著瘦身；
- 独立只读审查后 PR 合入 `dev`。

---

### Wave 2：云端-本地重构 + 蓝图 II 精华落地（2C2G 稳态 + 低延迟体验 + 保密脱敏）

**分支名**：`feat/wave2-cloud-local-and-streaming`（基于合入 Wave 1 后的 `origin/dev`）

#### Wave 2 前置（Design Sync · Figma Worker）
- 在现有 Figma 文件 [Ut32IePZNTwxDV80P2UdG0](https://www.figma.com/design/Ut32IePZNTwxDV80P2UdG0) 中更新：
  - `Page 01`：移除 WSS Local Bridge 与平台搜索信用点框，改为 **Cloud（2C2G 轻云端）vs Local（本机源码/沙箱/CLI）** 双模架构图；
  - `Page 03`：补全 **PPTX/PDF 咨询 NDA 浏览器端脱敏替换弹窗** 与 **Phase 1 快卡 → Phase 2 深度卡** 交互态；
  - `Page 04`：移除 WSS Bridge 设备管理，改为 **SiliconFlow 远程引擎（Embedding/Rerank/TTS/ASR）+ Bocha/Tavily 搜索 + 全局日熔断仪表**；
  - 新增 `Page 05`：**Domain Pack 切换与咨询 Case 四步视图**（供 Wave 3 前端实现直接对齐）。

#### Track W2-A · `APP_RUNTIME_MODE` 双模门控 + 全站烧穿熔断 + 公开只读 Demo（Owner: Platform & Security Worker）
- **文件归属**：`server/app/config.py`、`server/app/platform/runtime/`（新增 `capabilities.py`、`spend_fuse.py`）、`server/app/api/v1/runtime.py`（新路由，注册至 `api/v1/__init__.py`）、`server/app/api/v1/sandbox.py`、`server/app/api/v1/projects.py`、`server/app/api/v1/auth.py`、`docs/adr/0013-local-first-and-cloud-capability-boundary.md`
- **精确设计**：
  1. **显式运行模式与能力发现**：
     - `server/app/config.py` 新增：`app_runtime_mode: Literal["local", "cloud"] = "local"`、`global_daily_spend_fuse_cny: float = 40.0`、`user_daily_search_limit: int = 40`、`user_daily_tts_limit: int = 10`、`invite_code_required: bool = False`、`invite_codes: str = ""`、`public_demo_enabled: bool = True`。
     - 新增 `server/app/platform/runtime/capabilities.py`（纯配置计算，零域依赖）：
       - `cloud` 模式：`github_deep_scan=False`, `docker_sandbox=False`, `local_folder_fs=False`, `web_search=True`, `online_podcast=True`, `pptx_upload=True`, `browser_ephemeral_upload=True`；
       - `local` 模式：上述全部 `True`。
     - 新增 `GET /api/v1/runtime/capabilities`（公开/已登录均可读，不泄漏任何敏感信息），前端据此动态隐藏 `cloud` 不可用入口。
  2. **Fail-Closed 后端守卫**：
     - `sandbox.py`（`run-code` / `verify`）与 `projects.py` / `project_autopilot.py`（服务端 GitHub 9 阶段深扫）在 `app_runtime_mode == "cloud"` 时直接返回 `403 {"code": "FEATURE_LOCAL_ONLY", "message": "该重型能力仅支持本地模式运行，请使用桌面/本地部署版或 CLI。"}`；
     - `projects.py` / `source_ingest.py` 移除 Boss直聘/LinkedIn/猎聘/脉脉/拉勾/智联/前程无忧等强登录墙站点的服务端爬虫路径，避免首屏必然失败。
  3. **50 行级极简「个人日限额 + 全站金额烧穿硬熔断」**：
     - 新增 `server/app/platform/runtime/spend_fuse.py`：复用现有 PG 账本/计数表（不新建复杂计费中台），在单事务内检查当日全站累计估算开销与单用户 `web_search` / `tts` / 共享 LLM 次数；
     - 熔断触发策略（优雅降级不崩溃）：
       - 触顶时 RAG 自动降级 PG BM25、搜索自动从工具列表摘除并提示原因、TTS 返回清晰日限额提示、主对话引导填写个人 BYOK Key。
  4. **公开免登录只读 Demo（给面试官 10 秒看效果）**：
     - 在 `auth.py` 增设 `/api/v1/auth/demo-session`（仅当 `public_demo_enabled=True`），签发带 `readonly=True` 声明的受限 Demo Session，指向预置只读示例工作区；所有写操作（POST/PUT/PATCH/DELETE，除读统计外）在鉴权层统一拦截返回 `403 DEMO_READ_ONLY`（零 LLM Token 消耗）。
  5. **补写硬核 ADR**：创建 `docs/adr/0013-local-first-and-cloud-capability-boundary.md`，正式记录从云端 GitHub 深扫踩坑回归 Local-First 双模架构的权衡，并显式更新 `ADR 0007` 对 Docker 沙箱的边界（仅限 `local` 可选）。

#### Track W2-B · 统一 `CodeSourceProvider` 4 原语 + `.pptx` 导入 + 浏览器脱敏弹窗 + 两阶段出卡（Owner: Project & Frontend Intake Worker）
- **文件归属**：`server/app/domains/project/sources.py`、`ephemeral_scanner.py`、`deep_analysis.py`、`server/app/domains/study/authorized_folder.py`、`web/src/lib/privacyRedactor.ts`、`web/src/interview/kit/PrivacyRedactionModal.tsx`、`web/src/interview/library/Collections.tsx`、`web/src/interview/chat/AddContextPopover.tsx`
- **精确设计**：
  1. **4 原语统一抽象（`CodeSourceProvider` Protocol）**：
     - 定义统一只读协议：`list_tree(max_files)` / `read_skeletons(paths)` / `read_slices(path, start, end)` / `search_text(pattern)`；
     - 3 个清晰实现：`LocalFsProvider`（仅 `local`）、`LocalGitHubProvider`（仅 `local`，加 commit SHA 缓存）、`EphemeralUploadProvider`（`cloud` 与 `local` 通用，**内存即焚，彻底取消 `authorized_folder.py` 原先 24 小时服务端磁盘落盘**！）。
  2. **打通 `.pptx` 咨询汇报稿导入 + 浏览器端 NDA/密钥脱敏门控**：
     - 在 `ephemeral_scanner.py` 与 `/api/v1/projects` 文件上传链路接入现有 `platform/documents/markdown/office_and_code.py:_parse_pptx`，支持直接解析 PowerPoint 幻灯片标题、正文与表格；
     - 前端抽离 `web/src/lib/privacyRedactor.ts` 与 `PrivacyRedactionModal.tsx`：
       - **文档/PPT 模式**（服务咨询顾问）：上传前支持输入自定义敏感词替换对（如 `真实客户名 → 某头部消费品客户A`、`具体金额 → XX亿`），纯文本/Markdown 直接在浏览器端替换，PPTX/PDF 传脱敏映射表给内存解析器在送入 LLM 前实时替换且原文件即焚不落盘；
       - **代码切片模式**：上传前自动过滤 `.env`/私钥/二进制、展示拟上传文件与大小清单、二次确认后再提交；
     - 改造 `Collections.tsx`：在 `cloud` 模式下默认 Tab #1 为 **「上传简历 / PPT / 项目笔记（支持保密脱敏）」**，彻底隐藏失败率 90% 的招聘站 URL 爬虫框。
  3. **两阶段渐进项目记忆卡**：
     - `deep_analysis.py` 拆分为 **Phase 1 快卡（`fast_v0`，5–12 秒：结构摘要 + 核心技术/业务栈 + 初始追问点，立即进聊天可用）** → **Phase 2 深度卡（`deep_v1`，`local` 模式可走源码级 Map-Reduce + `path:line` 校验热更新）**；`project_worker` 增内存水位背压（可用内存 `<250MB` 暂停认领，保活主对话）。

#### Track W2-C · 6 事件增量 SSE + 折叠思考通道 + 演进 `external_search.py`（Owner: Streaming & Search Worker）
- **文件归属**：`server/app/domains/study/chat/streaming.py`、`service.py`、`prompt_composer.py`、`server/app/api/v1/study_chat.py`、`server/app/domains/study/agent_tools/external_search.py`、`web/src/interview/chat/useConversation.ts`、`ChatWorkspace.tsx`、`CitationSourceItem.tsx`
- **精确设计**：
  1. **增量 6 事件 SSE 协议**（替换现行 30ms 全量快照）：
     - 统一事件类型：`step_change`、`tool_start`、`tool_result`、`delta`（含 `channel: "thinking" | "answer"`）、`done`、`error`；
     - 每帧附单调递增 `id: <seq>`，服务端保留 200 帧内存环形缓冲支持 `Last-Event-ID` 断线无损续传；
     - 思考通道（`thinking`）前端默认折叠展示，落库单独存储且**绝不回灌后续多轮历史上下文**（省 Token + 防干扰）。
  2. **原地演进 `external_search.py`（拒绝重复造轮子）**：
     - 增加词元加权中英文占比路由：`zh` 主走 **Bocha**、`en` 主走 **Tavily**、双语混合并行扇出 + RRF（`k=60`）融合；
     - URL 规范化 + 轻量 3-gram/SimHash 去重 + SiliconFlow 远程 Rerank（`600ms` 超时自动降级 RRF）+ PG 短 TTL 热点缓存（时效查询 15m / 稳定技术查询 6h）；
     - 返回结果统一包入 `<untrusted_web_source>` 防注入信封；在 `prompt_composer.py` 中严格放到上下文最尾部（不破坏系统前缀与项目卡片的 C3 KV Prefix Cache），前端渲染双轨引用角标：`[P:path:line]`（项目/文档证据）与 `[W1]`（联网来源）。

#### Wave 2 验收门禁
- `docker-compose.yml` 补齐 `mem_limit` / `cpus` 与 PostgreSQL 2GB 调优参数，本地验证单机低内存稳态；
- 后端全量 pytest + 前端 test/typecheck/build；
- 浏览器双模式验证：`cloud` 模式下沙箱/GitHub 深扫不可见且直调 API 返回 `403`；只读 Demo 免登录可浏览但不可写；上传测试 `.pptx` 触发保密替换框并成功脱敏入卡；SSE 流式首字与折叠思考通道正常；`standard` 账号零 `403`、双主题 + `390px` 手机零溢出。

---

### Wave 3：Core Harness + 纯声明式 Domain Pack 架构（含 AT Kearney 咨询包）

**分支名**：`feat/wave3-declarative-domain-packs`（基于合入 Wave 2 后的 `origin/dev`）

#### Track W3-A · 声明式 Domain Pack 协议、加载器与自动 Tool Pruning（Owner: Harness Architect Worker）
- **文件归属**：新增 `server/app/ai/packs/`（`__init__.py`、`schema.py`、`loader.py`、`registry.py`、`resolver.py`，全部 `<= 550` 行且零 `domains` 导入）、`server/app/models/workspace.py`（加 `pack_id` + 幂等迁移）、`server/app/api/v1/packs.py`、`server/app/ai/harness/tools/registry.py`、`server/app/domains/study/grill_engine.py`、`server/app/domains/bank/taxonomy.py`
- **标准 Pack 目录契约（仓库根目录 `packs/<pack_id>/`，纯数据零代码执行）**：
  ```text
  packs/<pack_id>/
  ├── pack.json             # 元数据、tracks 出口轨、pack_skills[]、allowed_tools[]、ui_capabilities{}
  ├── competencies.json     # 能力域维度 + 职级/出口 Target 矩阵
  ├── rubrics/              # Fail-Closed 评分锚点 + cap_score 硬扣分上限
  │   └── default.json
  ├── grill_trees/          # 数据驱动的分阶段追问状态机（取代 grill_engine.py 硬编码）
  │   └── project_grill.json
  ├── skills/               # Pack 专属技能 + Core 技能的行业覆写指令（.md）
  └── starter_bank.json     # 12-15 道精选高质量真题 + 标准 Rubric 种子
  ```
- **核心装配逻辑**：
  1. **启动校验（Fail-Closed）**：应用启动时由 `Pydantic v2` 严格校验所有 `packs/*/pack.json` 及引用文件完整性，坏包启动即报错不静默加载；
  2. **Pack 级 Tool Pruning**：`registry.py` 根据当前 `workspace.pack_id` 的 `allowed_tools` 裁剪固定工具集（例如咨询包自动剥离 `search_code`、`read_file_lines`、`deep_dive_project_source`、`folder_tools`，Token 下降且零误调用）；
  3. **数据驱动 Grill 2.0**：重构 `grill_engine.py`，从 `packs/<pack_id>/grill_trees/*.json` 动态读取阶段定义、追问目标、卡壳教学触发条件与复测通关判据，彻底删掉原先硬编码的 4 套字符串分支；
  4. **统一元数据 API**：`GET /api/v1/packs` 返回全部可用 Pack 与 UI 裁剪开关，`taxonomy.py` 改为从 Pack 注册表读取能力域与方向，消除后端/前端双份硬编码。

#### Track W3-B · 5 个 Core 通用技能收敛 + 前端 Pack 感知裁剪与瘦身（Owner: Product & UI Worker）
- **文件归属**：`server/app/domains/study/builtin_skills.py`、`builtin_skills_v1.json`、`skill_directives/`、`web/src/interview/chat/builtinSkills.ts`、`SkillLauncherPopover.tsx`、`ChatWorkspace.tsx`（顺手拆分抽离出独立子模块控体积）、`OnboardingWizard.tsx`、`InterviewShell.tsx`、`ExamReport.tsx`
- **精确技能架构**：
  - **5 个 Core 通用技能（所有行业共享）**：
    1. **`/exam`（诊断模考与考后复盘）**：支持出卷模考 + **在考后评分报告页（`ExamReport.tsx`）一键「复盘本场失分项」直接带入 `/chat` 激活 `/exam` 复盘子模式**，逐项展示原答切片与 Rubric 失分原因，原地拆解补漏；
    2. **`/grill`（项目深度拷打）**：只聚焦用户自己的真实项目/经历，逐层问清、问透、问明白；命中卡壳/不会信号时，**原地自动出图/出框架/定位代码讲透**，并当场换角度复测验证；
    3. **`/mianjing`（面经逐题精学）**：支持导入面经（PDF/DOCX/MD/截图/粘贴）→ 结合用户长期记忆与项目背景逐题精学，挂载 `SessionInterviewChecklistBar` 进度勾稽，学完逐题确认收录题库；
    4. **`/review`（专项复盘与话术精修）**：合并原 `/star`、`/feynman`、`/postmortem`、`/drill` 四个重叠指令，通过参数切换模式；
    5. **`/plan`（备战计划与独立复测）**：汇总能力缺口 → 排程学习任务 → 独立新题复测验证。
  - **兼容层**：旧斜杠命令（`/mock`、`/star`、`/drill`、`/feynman`、`/postmortem`、`/jd`）在解析层平滑映射到新 5 Core 技能，不破坏历史会话与既有单测。
  - **Pack 感知前端裁剪**：
    - `OnboardingWizard.tsx` 瘦身为极简 3 步（选 Domain Pack 与跳槽出口轨 → 可选上传简历/PPT/JD [带脱敏] → 直接加载精选种子题库开练，云端不强制填 BYOK）；
    - 当 `pack.ui_capabilities.code_ide === false`（如管理咨询包）时，前端自动隐藏 CodeMirror IDE、GitHub 链接、代码沙箱入口，主界面纯净呈现 Case / PEI / 简历 / 播客 / 复盘。

#### Track W3-C · 落地两套生产级官方 Domain Pack（Owner: Domain Content & Rubric Worker）
- **文件归属**：新增 `packs/ai-engineering/` 与 `packs/management-consulting/`（全部纯 JSON/Markdown + 校验测试）
- **1. `packs/ai-engineering/`（默认包 · AI 工程与后端社招主场）**：
  - 出口轨：`ai_agent`（AI Agent 应用开发/架构）、`backend_distributed`（后端/分布式系统）、`fullstack`（全栈工程）；
  - Pack 专属技能：`/sysdesign`（系统设计白板推演）、`/repo`（本地源码/架构深挖）；
  - 精选 12–15 道高质量母题（Agent Harness/ReAct/RAG 评测/幻觉校验/高并发幂等/分布式事务/LLM 成本优化）+ Fail-Closed Rubric + 4 阶段项目源码拷打树（功能动机 → 架构权衡 → 工程容错与量化 → STAR-R 复盘）。
- **2. `packs/management-consulting/`（AT Kearney / 咨询与战略商分实战包）**：
  - 双轨标尺（用户可在工作区切换）：
    - **轨道 1 · `consulting_upgrade`（MBB / 顶尖咨询升级）**：重 MECE 严密性、假设驱动（Hypothesis-Driven）、商业量化与心算节奏、Executive Presence；
    - **轨道 2 · `tech_strategy_ba`（大厂战略 / 商业分析 / 业务策略）**：重反“只画 PPT 不落地”、业务核心北极星指标拆解、数据抓手与跨部门落地推进；
  - Pack 专属技能：
    - **`/case`（中文商业 Case 四步实战模拟）**：Phase 1 澄清目标与边界 → Phase 2 搭建 MECE Issue Tree → Phase 3 量化测算与 Exhibit 图表解读（复用 `render_table` / `render_diagram`）→ Phase 4 金字塔 Synthesis（结论先行 + 量化支撑 + 风险与 Next Steps）；卡壳时原地给 MECE 拆解框架讲透再换场景复测；
    - **`/pei`（咨询项目深挖与推进冲突拷打）**：围绕脱敏后的汇报 PPTX / 简历 PDF 逐层深挖——严查“个人 Owner 贡献 vs 团队整体功劳”、“客户高管/业务方抵制时的破局动作”、“量化降本/增收结果的归因真实性”；
  - 精选 12–15 道中文咨询/战略真题（盈利能力骤降诊断、新市场进入评估、消费品定价与渠道重构、降本增效落地阻力、互联网大厂新业务 ROI 测算、经典 PEI 利益相关方冲突题）+ 严格 Fail-Closed Rubric 锚点；
  - `ui_capabilities`: `code_ide: false, repo_scan: false, docker_sandbox: false, case_exhibit: true, pptx_redaction: true, voice_asr: true, online_podcast: true`。

#### Wave 3 验收门禁
- `packs/` Schema 校验测试 + Tool Pruning 前后工具数量与 Token 对比单测；
- 全量后端 pytest + `test_architecture_boundaries.py` + 前端 test/typecheck/build；
- 端到端浏览器实测（`1440px` + `390px` 手机）：新建咨询工作区 → 上传脱敏测试 `.pptx` → 走通 `/case`、`/pei`、`/exam`（含考后失分一键复盘）、`/mianjing`、以及手机端在线播放题解播客！

---

### Wave 4：开源 60 秒上手 + 零依赖本地 CLI 钩子（开源影响力引擎）

**分支名**：`feat/wave4-oss-quickstart-and-cli`（基于合入 Wave 3 后的 `origin/dev`）

#### Track W4-A · 1 条命令 60 秒 `docker compose up`（双安全档位）（Owner: DevOps Worker）
- **文件归属**：`docker-compose.yml`、`server/app/config.py`、`server/app/entrypoints/personal_startup.py`、`server/personal_credentials.py`、`server/Dockerfile`
- **精确设计**：
  - 引入 `APP_SECURITY_PROFILE: Literal["oss_local", "hardened"] = "oss_local"`；
  - **`oss_local`（默认 · 60 秒开箱）**：`docker compose up -d` 容器内自动生成持久化本地凭据（存于挂载卷）、自动跑 `bootstrap + migrate + seed`、新库自动登记就绪（**免宿主机装 Python、免手敲 `PROVISION KNOWN INSTALLATION` 暗号、免去 `.env` 抄 Token**）、默认预装 1 个可立即体验的 AI 工程师 Demo 工作区，打开 `http://127.0.0.1:5173` 直接进工作台；
  - **`hardened`（保留全部银行级安全面试资产）**：`docker compose --profile hardened up` 完整保留 G5 信封加密、G6 强密钥 preflight、F6 隔离恢复锁定与手动登记流程，零削弱原有安全测试。

#### Track W4-B · 零依赖独立本地 CLI（`interviewbuddy grill ./my-repo`）（Owner: CLI Worker）
- **文件归属**：新增 `packages/cli/`（`pyproject.toml`、`interviewbuddy_cli/main.py`、`scanner.py`、`griller.py`，总计 ~400 行纯 Python + `httpx` + `rich`，零 Postgres/Docker 依赖）
- **精确设计**：
  - 开发者只需运行 `uvx interviewbuddy-cli grill ./my-repo`（配置任意 OpenAI 兼容 `LLM_API_KEY`）；
  - 30 秒完成：本地安全树扫描（自动排除 `.env`/私钥/依赖目录）→ 提取核心文件骨架与关键切片 → 生成 **「面试官最可能拷打你的 5 个源码级薄弱点（带真实 `file:line` 引用）+ 3 层追问树」**；
  - 支持 `--export-card project-card.json` 直接导入 InterviewBuddy Web 工作台继续多轮拷打与复测闭环。

#### Wave 4 验收门禁
- 干净目录实测 `docker compose up -d` 60 秒内可用，同时验证 `hardened` profile 原安全回归测试 100% 通过；
- CLI 对真实仓库（如本仓库自身）运行冒烟测试，输出全部 citation 经路径+行号存在性校验。

---

### Wave 5：实证 Benchmark + 社招级门面重构（对齐最新 `master`）

**分支名**：`docs/wave5-benchmarks-and-storefront`（基于合入 Wave 4 后的 `origin/dev`）

#### Track W5-A · 一键可复现 Agent 工程评测套件（Owner: Eval Worker）
- **文件归属**：新增 `server/scripts/run_public_benchmarks.py`、`docs/benchmarks/latest-summary.md`
- **精确输出 4 项可复现量化指标表（拒绝 Mock 造假，标明模型/样本数/复现命令）**：
  1. **Fail-Closed 引用与评分防幻觉**：D9 原答切片校验对伪造引用的拦截率 + D1 Judge Meta-Eval 人机对齐度；
  2. **Pack 级 Tool Pruning & Prefix Cache 稳定性**：裁剪前后工具数、每轮工具 Schema Token 节省幅、连续多轮 KV Cache 命中率对比；
  3. **增量 SSE 首字延迟与带宽**：旧 30ms 全量快照 vs 新 6 事件增量 SSE 的 TTFT 与 payload 字节对比；
  4. **2C2G 云端资源画像**：移除 3 套 ONNX 前后的 Docker 镜像体积与空闲/峰值内存实测对比。

#### Track W5-B · 全面重写 `README.md` / `README.en.md` / `ARCHITECTURE.md` / `getting-started.md` + ADR（Owner: Docs & Architecture Worker）
- **文件归属**：`README.md`、`README.en.md`、`ARCHITECTURE.md`、`docs/getting-started.md`、`docs/adr/0014-declarative-domain-packs-and-tool-pruning.md`、`packs/CONTRIBUTING_PACK.md`
- **精确结构**：
  - `README.md`（面向 AI Agent 面试官 + 开源开发者）：
    1. 首屏一句话定位 + 30 秒高密度功能演示图 + 「为什么比直接问 ChatGPT 强」4 行对比表；
    2. 60 秒本地启动命令（`docker compose up`）+ 30 秒 CLI 体验命令 + 轻云端只读 Demo 入口；
    3. **Core Harness + Declarative Domain Pack + Cloud/Local 双模架构图**；
    4. 4 大硬核 Agent 工程专章（直链源码 + ADR）+ Wave 5 实测 Benchmark 对比表；
    5. 「5 分钟提交一个新行业 Domain Pack（附 `management-consulting` 实战样例）」社区贡献入口。
  - `ARCHITECTURE.md`：彻底同步到重构后的真实代码（准确模块分层、表数量、双模拓扑、Pack 协议、6 事件 SSE、远程引擎降级链），消除停留在 `2026-11-30` 的过期叙述。
  - 新增 `docs/adr/0014-declarative-domain-packs-and-tool-pruning.md`（记录从硬编码 8 行业 + 29 工具演进到 Core Harness + 声明式 Pack + 确定性/概率性控制面分离的架构权衡）。

---

## 五、`/teamwork` 派发与协作协议（直接复制到 Teamwork 首轮指令）

> [!TIP]
> **给 `/teamwork` 协调者的直接执行规约**：
> 1. **严格按 Wave 顺序串行合入 `dev`，每个 Wave 内部按 Track 并行**（每个 Worker 仅允许修改自己 Track 声明的文件归属目录，严禁跨 Track 改同一文件）。
> 2. **每个 Wave 完工必须走完 4 步才能进入下一 Wave**：
>    - ① 独立只读 Review Worker 核查 DAG 分层、`<= 550` 行天花板、零伪智能正则、零遗漏引用；
>    - ② 跑全量 `python server/run_isolated_tests.py tests -q --tb=short` 与 `web/` `test + typecheck + build`；
>    - ③ 涉及 UI/API 变更时，在隔离实例用浏览器实测 `standard` 账号、`owner` 账号、只读 Demo、双主题与 `390px` 移动端；
>    - ④ 开 PR 合入 `dev` 后记录完整 `dev` SHA 并落盘 Handoff，下一 Wave 从最新 `origin/dev` 切干净 worktree 继续。
> 3. **Wave 1–5 全部在 `dev` 验收完毕后**：由负责人 Lueyu 统一验收最终 `dev` SHA，走 `dev → master` 发布 PR，并按 [ecs-cloud-deploy](file:///C:/Users/97956/.agents/skills/ecs-cloud-deploy/SKILL.md) 将轻云端版本（`APP_RUNTIME_MODE=cloud` + SiliconFlow + Bocha/Tavily + 日熔断参数）部署到 2C2G 阿里云 ECS。
