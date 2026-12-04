# RSI 优化报告 · 20261205-react-gate-unbound-project-tools（react · KEEP）

## 一、改了哪些东西
- **改动层级**：Tier 2（代码架构级 ReAct 工具与提示词一致性门控，单变量假设）
- **分支 / PR**：`rsi/20261205-react-gate-unbound-project-tools` → `dev`
- **改动文件与 Diff 要点**：
  - `server/app/ai/harness/tools/registry.py`：定义 `PROJECT_BOUND_TOOL_NAMES = {"search_code", "read_file_lines"}`；为 `get_agent_tool_registry` / `get_agent_openai_tools` / `get_study_chat_native_tools` 与 `agent_tools_prompt` 新增向后兼容参数 `include_project_tools: bool = True`；当为 `False` 时同时从 OpenAI `tools` JSON Schema 与系统指令文案中移除代码检索工具，并明确告知当前会话未绑定代码仓库、严禁虚构或尝试调用代码工具。
  - `server/app/domains/study/blocks.py`：`block_prompt` 新增透传参数 `include_project_tools: bool = True`。
  - `server/app/domains/study/chat/turn_loader.py`：在 `_load_turn` 中按与 `_resolve_owned_project` 一致的 O(1) 规则计算 `has_bound_project`（已指定 `project_id` 或工作区恰好存在 1 个活跃未归档项目）。
  - `server/app/domains/study/chat/prompt_composer.py` & `server/app/domains/study/chat/orchestrator.py`：按 `turn["has_bound_project"]` 同步门控 `block_prompt` 与 `get_study_chat_native_tools`，整个会话保持稳定前缀以保护 KV-Cache。
  - `server/tests/test_w4_teaching_tools.py`：更新无项目会话的工具数量断言，并新增 `test_project_code_tools_and_guidance_gated_when_no_project_bound` 回归测试。
- **沉淀的回归用例**：验证 `server/acceptance/rsi_regression/dev/cases.jsonl` 全量回归与 SHA-256 盲测集（`max_overlap = 0.0`，零泄露）。

## 二、具体优化思路是什么
- **触发问题与定位证据**：
  - 线上 ECS 14 天真实遥测显示 `tool.search_code` **失败率 100%（3/3 全部返回 `project_not_bound`）**，`react.budget_hit_rate = 20.0%`（Trace #71 在 `projects = 0` 的通用伴学会话中，模型浪费第 2 轮调用 `search_code` 报错，叠加后续轮次导致 33,720 tokens `token_budget_exhausted`、总耗时 **47.3 秒**）。
  - 在本轮首轮真模型实验中发现一个关键现象：**如果仅从 `tools` JSON Schema 剔除 `search_code` 而不改系统 Prompt 文案，模型仍会受 `_AGENT_REACT_GUIDANCE_ZH` 中写明的 `` `search_code`、`read_file_lines` `` 诱导，幻觉发起 5 次不存在的工具调用**。
- **根因拆解**：
  - `orchestrator.py` 与 `block_prompt()` 在无绑定项目时仍全量下发 19 个工具（8,260 tokens）及含代码工具的 ReAct 协议文案，不仅每轮白烧 372–467 输入 Token，还主动诱发 100% 必败的 `project_not_bound` 往返。
- **方案取舍与历史避坑**：
  - `historical_attempts` 为空（`react` 域首次优化，无冷却锁定）。
  - 排除"仅在工具执行层改报错提示"（仍白烧一整轮 9k-token LLM 调用与 4.5s 延迟）；也排除"按单轮动态删减视觉工具"（会击穿多轮 ReAct 的 KV-Cache 前缀命中）。选择在会话级静态门控项目专属工具，**同时同步裁剪 Schema 与 Prompt 文案**，既根治 100% 误调又保持 100% KV-Cache 前缀稳定性。

## 三、为什么觉得有效
1. **因果机理**：
   - 在无项目会话中彻底消除 `search_code` / `read_file_lines` 的工具定义与文字诱导，模型不再发起注定失败的 `project_not_bound` 工具调用，避免白白多走一轮 9k-token ReAct 往返（同时每轮稳定节省 **372 输入 Token**），直接压低 ReAct 轮次与 Token 预算撞墙风险。
2. **真模型离线门禁实证（`real_llm_only=true`，`deepseek-v4-flash` + 异构裁判 `qwen4-max`）**：
   - **主指标（`zero_invalid_project_tool_rate`，无项目会话零误调率）**：Baseline `0.1667` (1/6，10 次误调) → Candidate `1.0000` (6/6，**0 次误调**)（**Δ `+0.8333`**）
   - **异构裁判工具效率（`qwen4-max`，`judge_tool_efficiency_norm`）**：Baseline `0.2500` → Candidate `0.8167`（**Δ `+0.5667`，+226.7%**）
   - **每轮平均输入 Token**：`8,699 → 8,327`（**-372 tokens/轮**）
   - **延迟与成本**：TTFT P50 `790 ms → 765 ms`，P95 比值 `1.0638x ≤ 1.15x`，成本比值 `1.1047x ≤ 1.15x`
   - **Blind 盲测集（`manifest_verified=true`）与 5-gram 防泄漏检测**：`pass_rate` 保持 `0.6667`（2/3 零退化），`leakage_check.max_overlap = 0.000`（阈值 0.35）
   - **门禁裁决与费用**：`rsi_gate.py --tier full` → **`KEEP`**；本轮实花 `¥0.0640` / 今日累计 `¥0.28 / ¥200.00`；后端定向单测 `21 passed`。
3. **预期线上收益与风控回滚条件**：
   - 上线后重点盯 `/dev/telemetry` 中 `tool.search_code` 错误率（预期从 100% 降至 0%）、`react.budget_hit_rate`（预期从 20% 下降）及项目会话绑定项目后代码工具仍正常可用。
   - **回滚条件**：Tier 2 发布进入 24h `SOAK` 窗口，ECS 2 分钟 Watchdog 监控质量分、工具错误率与 TTFT 红线，触发即自动目录还原回滚。
