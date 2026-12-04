# RSI 优化报告 · 20261205-routing-flash-thinking（routing · KEEP）

## 一、改了哪些东西
- **改动层级**：Tier 2（代码架构默认路由策略改动，单变量假设）
- **分支 / PR**：`rsi/20261205-routing-flash-thinking` → `dev`
- **改动文件与 Diff 要点**：
  - `server/app/config.py`：将 `Settings.study_flash_thinking` 默认值从 `""` 调整为 `"disabled"`，使低延迟 `flash` 档默认向混合推理模型声明关闭隐藏思考链（同时保留 `strong` 深度档完整推理能力，且支持通过环境变量 `STUDY_FLASH_THINKING=enabled` 显式覆写）。
  - `server/app/domains/study/chat/turn_loader.py`：在 Tier-2a 灰区意图分类 `_load_flash_cfg()` 中透传 `settings.study_flash_thinking`，避免轻量路由调用陷入长思考。
  - `server/app/ai/rag/query_rewriter.py`：在 1.8s 超时门控的 Pre-RAG 多轮指代改写调用中透传 `settings.study_flash_thinking`，防止因隐藏思考超时导致改写退化。
  - `server/tests/test_study_routing.py`：新增 `test_default_study_flash_thinking_disabled_preserves_strong_reasoning` 回归测试，锁定默认 `flash` 关思考且 `strong` 不受影响。
- **沉淀的回归用例**：复用并验证 `server/acceptance/rsi_regression/dev/cases.jsonl` 全量开发回归集及 SHA-256 锁定盲测集。

## 二、具体优化思路是什么
- **触发问题与定位证据**：
  - 线上 ECS 14 天真实遥测显示 `study-chat-prompts-v4` 首字延迟 **TTFT P50 = 3,592 ms、P95 = 25,018 ms**，`unversioned` P95 达 **64,478 ms**，出现 2 次 `timeout:first_content_timeout`；线上 `trace_spans` 中单轮 `deepseek-v4-flash` 仅决策工具调用耗时达 **37,140 ms**。
  - 对比生产配置与火山方舟网关实测：`ECS .env` 未设置 `STUDY_FLASH_THINKING`，代码默认值 `""` 导致 `routing_policy.profile("flash")` 省略 `thinking` 字段；而 `deepseek-v4-flash` 在省略 `thinking` 时默认开启深度思考，在首字正文输出前会连续生成数千至上万字 `reasoning_content`（本地复现单题最高吐出 **10,963 字**隐藏推理并耗时 **35s** 零可见正文）。
- **根因拆解**：
  - `study_chat` 双轨路由原本将快响应教学/工具路由分配给 `flash` 档、深度推演分配给 `strong` 档（`deepseek-v4-pro`），但 `study_flash_thinking=""` 使 `flash` 档在混合推理模型上实际退化成了无上限长思考模型，直接拖垮 TTFT 并浪费输出预算。
- **方案取舍与历史避坑**：
  - `historical_attempts` 为空（`routing` 域首次优化，无冷却锁定）。
  - 排除"粗暴缩短 `first_content_timeout`"（治标不治本，只会推高失败率）和"强行关闭 `strong` 档思考"（会伤及复杂系统设计与追问质量）；仅将 `flash` 档默认思考开关收口为 `"disabled"`，通过现有 `dialect.py` 跨厂商方言隔离安全映射到 DeepSeek `thinking: {"type": "disabled"}`、Qwen `enable_thinking: false`、Gemini `reasoning_effort: "none"` 及 OpenAI 兼容透传。

## 三、为什么觉得有效
1. **因果机理**：
   - 在请求发往上游网关前的 `routing_policy.profile("flash")` 阶段显式声明 `thinking="disabled"`，消除了 `deepseek-v4-flash` 预填充后的隐藏思考链解码阶段，让模型完成 Prefill 后直接输出第一个可见 `content` 或 `tool_calls` Token，同时保持 96%+ 的 KV-Cache 前缀命中率且不触碰 `strong` 深度档。
2. **真模型离线门禁实证（`real_llm_only=true`，`deepseek-v4-flash` + 异构裁判 `qwen4-max`）**：
   - **主指标（`ttft_sla_pass_rate`，TTFT ≤ 2s 达标率）**：Baseline `0.0000` (0/8) → Candidate `1.0000` (8/8)（**Δ `+1.0000`**）
   - **TTFT 实测分布**：P50 `35,014 ms → 1,125 ms`（**-96.8%**），P95 `35,056 ms → 1,386 ms`（**-96.0%**，`p95_latency_ratio = 0.0396x`）
   - **可用性与隐藏推理消除**：`ok_rate` `12.5% → 100.0%`（Δ `+0.8750`），隐藏 `reasoning_content` 字符数 `46,706 → 0`
   - **异构裁判质量（`qwen4-max`，跨模型家族）**：`judge_quality_norm` `0.2500 → 0.5750`（Δ `+0.3250`，零退化）
   - **单回合成本**：Baseline `¥0.0150/turn`（含 5 次 35s 超时未回传 usage 帧的保守计费估算）→ Candidate `¥0.0109/turn`（`cost_per_turn_ratio = 0.7283x`，降低 **27.2%**）
   - **Blind 盲测集（`manifest_verified=true`，零题面泄露）**：汇总均分 `2.3333 → 3.0000`（`+0.6667`）
   - **门禁裁决与费用**：`rsi_gate.py --tier full` → **`KEEP`**；本轮实花 `¥0.0875` / 今日累计 `¥0.18 / ¥200.00`；后端定向单测 `104 passed`。
3. **预期线上收益与风控回滚条件**：
   - 上线后重点盯 `/dev/telemetry` 的 `study-chat-prompts-v4` P50/P95 TTFT（预期从 3.59s / 25.0s 降至 ≤1.5s / ≤2.5s）、`first_content_timeout` 归零以及异构 `qwen4-max` 线上 4 维分。
   - **回滚条件**：Tier 2 发布后进入 24h `SOAK` 观察窗口，由 ECS 2 分钟 `CareerPilot-RSI-Watchdog` 守护；若出现跨上下文桶 TTFT 恶化（P95 > 1.5s 且相对基线 > +40%，N≥30）或异构裁判均分下跌 ≥ 0.6（且多工作区复现），自动触发目录还原回滚；亦可在 `.env` 设 `STUDY_FLASH_THINKING=enabled` 实现秒级配置回退。
