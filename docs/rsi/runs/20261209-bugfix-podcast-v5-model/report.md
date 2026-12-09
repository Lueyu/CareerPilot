# RSI 优化报告 · 20261209-bugfix-podcast-v5-model（bugfix · KEEP）

## 一、改了哪些东西
- **改动层级**：Tier 2（Bugfix Track · `tier2_bugfix`）
- **目标错误指纹**：`706af3d23cf0c8a3`（`podcast / PODCAST_SCRIPT_FAILED`）
- **分支 / PR**：`rsi/20261209-bugfix-podcast-v5-model` → `dev`
- **改动文件与 Diff 要点**：
  - `server/app/domains/podcast/content.py`：
    1. 新增 `_strip_json_fence`，在 `_read_drafts` 解析 `_DraftOutput` JSON 前剥离外层 ```` ```json ... ``` ```` 代码围栏，避免模型在 `json_mode` 下包裹围栏导致误判讲稿残缺。
    2. 在 `make_scripts` 中补齐 v5 Model Registry（`resolve_effective_llm_config`）兜底解析（当无旧版 `AppSetting("llm")` 且未配置部分覆写时触发），严格保持非 Owner 租户隔离（无 BYOK 且未开启 `llm_sharing` 时绝不继承 Owner 密钥）。
  - `server/app/domains/podcast/jobs.py`：在 `_run_claim` 异常处理中保留经过安全校验的 `PodcastScriptError` / `PodcastAudioError` 中文提示（经 `redact_sensitive_text` 脱敏），不再一律覆盖为笼统的「讲稿生成失败。请检查已配置的模型后重试。」；非预期内部异常仍保持通用兜底文案不泄露内部细节。
  - `server/tests/test_podcast_v5_model_resolution.py`：新增 4 个 Red→Green 回归测试（仅配 v5 Model Registry 解析、Markdown 代码围栏 JSON 容错、非 Owner 租户密钥隔离、`PodcastScriptError` 错误透传）。

## 二、具体优化思路是什么
- **触发问题与定位证据**：
  - `rsi_cli.py triage-errors` 将 `podcast / PODCAST_SCRIPT_FAILED`（`fp=706af3d23cf0c8a3`，`diag:5`，`podcast:1`）列为当前唯一 `REAL_BUG_CANDIDATE`，错误信息仅为笼统的「讲稿生成失败。请检查已配置的模型后重试。」。
- **根因拆解**：
  1. 全站其余域（`project/autopilot`、`study/chat`、`ephemeral_scanner`、`adapter/config_store`）均已接入 v5 Model Registry（`resolve_effective_llm_config`），唯独 `podcast/content.py` 仍只读旧版 `AppSetting("llm")`，仅通过 v5 模型池配置时必定报模型未配置。
  2. `_read_drafts` 直接调用 `_DraftOutput.model_validate_json(content)` 而未剥离 Markdown 代码围栏，导致 DeepSeek/Qwen/Kimi 等常见带 ```` ```json ```` 输出被误拒。
  3. `podcast/jobs.py` 捕获所有异常时仅放行 `BudgetPolicyError`，吞掉了 `PodcastScriptError` 中的具体原因（超时、截断、模型未配、参考答案为空），令用户与诊断日志都无法直接定位根因。
- **方案取舍**：
  - 保留既有安全契约：绝不在存在部分自定义 `ws_override`（如只改 `base_url`）时复用其它端点的密钥，也不向非 Owner 租户泄露 Owner v5 密钥；同时通过 `import_module("app.domains.podcast.content")` 动态读取异常类型以兼容测试桩模块。

## 三、为什么觉得有效
1. **因果机理**：同时修复「配置读不到（v5 注册表缺口）」、「合法讲稿被误拒（JSON 围栏）」和「真实失败原因被吞（`PodcastScriptError` 丢失）」三处确定性缺陷，且不触碰音频合成与租户安全红线。
2. **确定性防伪 Bugfix 门禁实证（`careerpilot.rsi_bugfix_gate_result.v1`）**：
   - **Red（补丁前）**：`python -m pytest server/tests/test_podcast_v5_model_resolution.py -q` 退出码 `1`（4 项中 3 项失败，复现 v5-only 配置报缺模型、围栏 JSON 拒收、以及 `PodcastScriptError` 被覆盖为通用错误）。
   - **Green（补丁后）**：同一复现集 4/4 通过（exit `0`）。
   - **回归集**：`test_podcast_content.py` + `test_podcasts.py` + `test_cloud_bank_llm_cache_isolation.py` + `test_podcast_v5_model_resolution.py`（排除本地未装 `lameenc` 的 3 条音频编码单测，CI Linux 全量覆验）44/44 通过（exit `0`）。
   - **门禁裁决**：`verdict = "KEEP"`。
3. **预期线上收益与风控回滚条件**：
   - 仅使用 v5 模型配置或模型返回围栏 JSON 时播客讲稿生成恢复正常；若因模型超时/截断失败，前端与诊断记录将直接给出可操作原因。
   - 回滚方式：仅涉及 `podcast/content.py` 与 `podcast/jobs.py`，无数据库变更，可随时 `git revert` 或通过 Watchdog 自动回滚。
