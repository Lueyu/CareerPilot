# RSI 夜间全自动优化批次汇总报告 · `batch-20261205-overnight`

## 批次概览
- **执行模式**：Owner 授权预发布全自动串行模式（Mode B + Pre-Launch Autonomous Closeout）
- **真模型门禁配置**：被测模型 `deepseek-v4-flash`（火山方舟网关），异构裁判 `qwen4-max`（跨模型家族，`same_family_judge = false`），`real_llm_only = true`，SHA-256 锁定盲测集全程隔离校验
- **累计离线门禁花费**：**¥0.35 / ¥200.00**（UTC+8 日预算使用率 **0.18%**）
- **前置自动化底座修复（PR #149，已合入 `dev`）**：
  1. 修复 `server/app/ai/rsi/online_judge.py` 生产环境 `ImportError`（`from app.ai.llm` → `from app.ai.llm.adapter`），根治线上 ECS `rsi_eval_jobs` 7/7 全部失败未出分问题。
  2. 改造 `scripts/rsi/rsi_cli.py`：支持未备案域名（`icpFiled: false`）自动直连 `https://<publicIp>:<port>` + 绕过本机代理 + 自动加载 gitignored `personal/rsi-secrets.local.env`。
  3. 在 `server/requirements.txt` 固定 `opentelemetry-api>=1.44.0,<1.46.0`，修复 PyPI 新版 `opentelemetry-api 1.46.0` 与 `fastapi 0.165.1` 的 `_logs.get_logger` 签名破坏（恢复 CI 2,240+ 项全量通过）。
  4. 在 `.agents/skills/rsi-flywheel/SKILL.md` 固化预发布全自动合入与发布闭环 SOP。

---

## 按优先级串行执行的 3 轮单变量优化汇总

| 顺序 | 域 (`domain`) | PR / 分支 | 改动层级 | 主指标变化（真模型实测） | 异构裁判 (`qwen4-max`) & 盲测集 | 门禁花费 | 裁决 | 详细三段式报告 |
|---|---|---|---|---|---|---|---|---|
| 1 | `routing`（首字延迟 TTFT） | PR #150 · `rsi/20261205-routing-flash-thinking` | Tier 2 | **TTFT ≤ 2s 达标率 `0% → 100%`**；P50 **`35.0s → 1.13s` (-96.8%)**；P95 **`35.1s → 1.39s` (-96.0%)**；`ok_rate` `12.5% → 100%` | 质量分 `0.25 → 0.58` (+130%)；Blind 均分 `2.33 → 3.00`；单回合成本 `-27.2%` | ¥0.0875 | **`KEEP`** | [report.md](../20261205-routing-flash-thinking/report.md) |
| 2 | `rag`（题库检索超时 + 记忆热路径） | PR #152 · `rsi/20261205-rag-batch-sync-and-memory-fastpath` | Tier 2 | **`search_bank` 8s 内成功率 `0% → 100%`**（P50 `8.0s 超时 → 918ms`）；RAG 非空率 **`0% → 100%`**；`memory_context` P50 `85.9ms → 14.3ms`、P95 **`3,962ms → 198ms` (-95.0%)** | 事实依据分 `0.37 → 0.57` (+54.5%)；Blind `pass_rate` `33.3% → 33.3%`、均分 `3.50` 零退化 | ¥0.0394 | **`KEEP`** | [report.md](../20261205-rag-batch-sync-and-memory-fastpath/report.md) |
| 3 | `react`（无项目代码工具误调） | PR #151 · `rsi/20261205-react-gate-unbound-project-tools` | Tier 2 | **无项目零误调率 `16.7% → 100.0%`**（`search_code` 误调 **`10 → 0`**）；每轮输入 Token **`-372`** | 工具效率分 `0.25 → 0.82` (+226.7%)；Blind `pass_rate` `66.7%` 零退化；5-gram 防泄漏 `0.000` | ¥0.0640 | **`KEEP`** | [report.md](../20261205-react-gate-unbound-project-tools/report.md) |

---

## 为什么这套组合优化直击线上真实瓶颈
1. **TTFT 降维打击（Cycle 1 + Cycle 2 协同）**：
   - 线上 ECS 14 天遥测 TTFT P50 = 3.59s、P95 = 25.0s 的两大元凶已实证消除：① `study_flash_thinking=""` 导致 `deepseek-v4-flash` 在 `flash` 档默认输出上万字隐藏 `reasoning_content`；② `rag.memory_context` 在仅 1 条活跃记忆时仍于只读会话同步执行 ~1s CPU ONNX 嵌入 + Cross-Encoder 重排。两者合并消除后，普通伴学会话首字延迟可稳定回落至 **~1 秒级**，且不损 `strong` 档（`deepseek-v4-pro`）深度推演能力。
2. **工具 100% 报错全部清零（Cycle 2 + Cycle 3 协同）**：
   - `tool.search_bank`（100% 8s 超时）根因是 243 道内置题从未预热索引且热路径串行 243 次 ONNX 嵌入导致 8s 超时回滚；改为单次批量向量化嵌入 + 启动后 3 秒非阻塞预热后，243 题 ~6.9s 后台入库、查询 P50 降至 <1s。
   - `tool.search_code`（100% `project_not_bound`）根因是无项目会话仍下发 `search_code` Schema 与 Prompt 文案引导；真模型实测证明**必须同时裁剪 Schema 与系统指令文案**才能将幻觉误调从 10 次降至 0 次，同时保护多轮 KV-Cache 前缀稳定性。
3. **线上裁判闭环恢复（PR #149）**：
   - 修复 `online_judge.py` 导入错误后，ECS `project_worker` 将正式启用 `qwen4-max` 异构裁判对线上真实问答异步打分并驱动 Watchdog 保护。

## 上线与风控回滚说明
- **合入与发布路径**：PR #149 → PR #150 → PR #152 → PR #151 逐个通过全量 CI（Backend 2,240+ tests / Frontend build / Lint）合入 `dev`，统一登记 `release/owner-tested-dev` 后合入 `master` 并按 `ecs-cloud-deploy` 六步流水线发布到 Windows ECS（发布前全量 `pg_dump` 与目录备份）。
- **24h SOAK 自动回滚**：ECS 每 2 分钟 `CareerPilot-RSI-Watchdog` 守护（TTFT 分桶三闸门 + 异构裁判红线 + 多工作区归因防护），触发异常可自动目录还原回滚；且 `STUDY_FLASH_THINKING=enabled` 支持 `.env` 秒级配置回退。
