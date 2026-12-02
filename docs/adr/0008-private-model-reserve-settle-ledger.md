# ADR 0008: 私有模型预留先行与防取消结算账本（E2）

- 状态: `ACCEPTED`（记录既有实现）
- 日期: 2026-11-30
- 关联: [KNOWN_ISSUES.md](../../KNOWN_ISSUES.md) E2 / G3；代码 [private_model_billing.py](../../server/app/services/private_model_billing.py)、[llm.py](../../server/app/services/llm.py)、[024_private_model_billing.sql](../../server/migrations/024_private_model_billing.sql)；细则 [e2-private-model-budget.md](e2-private-model-budget.md)
- 决策者: Lueyu

## 背景

早期私有模型调用只按 `total_tokens × 2e-6` 粗算人民币成本，不分输入/输出单价、无部署级每日硬上限；
且费用统计挂在业务事务上——一旦调用后业务事务回滚、工作空间被删、流式请求被客户端取消或供应商未返回合法 `usage`，
实际已在供应商侧发生的开销就会从本地账面消失，既无法阻断失控账单，也让成本报表失真。

## 决定

采用独立事务的 **`reserve`（联网前预留）+ `shield` 保护 `settle`（返回后结算）** 双阶段货币账本：

1. **联网前独立事务预留（Reserve-Before-Network）**：在 [llm.py](../../server/app/services/llm.py) 建立任何 DNS/TCP 连接之前，调用 `reserve()` 在独立 Session 中获取事务级全局锁 `pg_advisory_xact_lock(2026112802)`，按 `(provider, base_url, model)` 精确匹配 `PRIVATE_LLM_PRICES`（默认空表直接拒网，fail-closed），以整数 `nano-CNY`（`1 CNY = 10^9 nano-CNY`）冻结单价与输出上限并写入 `private_model_calls`（状态 `RESERVED`）。累计 `charged_nano_cny` 超 `PRIVATE_LLM_DAILY_BUDGET_CNY`（UTC+8 自然日）时返回 HTTP 429 与 `Retry-After`；锁仅覆盖极短账本事务，网络 I/O 不持锁。
2. **账本表脱离业务级联删除**：`private_model_calls` 不建指向 `workspace` / `trace` / `message` / `job` 的可删除外键；业务回滚或删除工作空间均不抹除已提交的资金记录；旧估算历史统一改标 `cost_basis='unknown'`、`cost_cny=NULL`，不冒充真实计费。
3. **防取消结算与保守 `UNKNOWN`（Shielded Settle）**：`llm.py` 在 `finally` 中以 `asyncio.create_task(settle(...))` 配合 `asyncio.shield` 执行结算（捕获 `CancelledError` 时仍等待 `settlement` 落库后再重抛取消）。仅当输入/输出 token 为合法非负整数且与是否有输出一致时转为 `SETTLED`；缺失、矛盾或异常零用量一律置为 `UNKNOWN` 并保留原预留额度，**不设超时自动退款**。若供应商实报金额超预留，按实入账并在当期触发 `RESERVATION_EXCEEDED` 熔断待人工核账。
4. **策略拒绝禁止降级重试**：`BudgetPolicyError` 区分 `admission` 与 `settlement` 阶段直接向上抛出，绝不返回代表供应商故障的 `None`，防止触发备用档位或自动修复造成二次扣费。

## 备选方案

| 方案 | 放弃理由 |
|---|---|
| 调用返回后在业务 Session 内事后记账 | 业务回滚、进程取消或断流会直接丢账；并发请求先穿透网络后才发现超支 |
| Redis 原子计数器扣减日预算 | 引入新基础设施组件，且缺少单笔冻结单价、`UNKNOWN` 审计轨迹与崩溃对账表 |
| 用量缺失或取消时自动退回预留额度 | 上游大概率已计费，自动退款会被取消重发循环利用，击穿每日预算硬顶 |

## 后果

**收益**：任何可能产生供应商账单的私有请求在发包前即有持久化凭证；跨工作空间共享部署级日预算上限；取消、崩溃、删库均不漏账；计费口径诚实区分已知金额与 `UNKNOWN`（符合 [ADR 0002](0002-fail-closed-scoring-and-evidence.md)）。

**代价与已知短板**：

- 操作者必须显式配置 `PRIVATE_LLM_PRICES` 才能启用私有模型联网，首次配置门槛提高；
- 断流或数据库结算瞬断留下的 `UNKNOWN` / `RESERVED` 会保守占用当日额度，暂无后台对账管理页自动冲正；
- 本地账本约束的是发包准入与风险上界，不等同于供应商侧真实账单对账（异常波动告警由 G3 承接）。

## 复核触发条件

- 引入缓存命中计费折扣（C3）或多模态分段计价（D8）导致 `(input, output)` 二元单价模型不足时；
- 建设运营侧人工核销 `UNKNOWN` / 供应商账单自动对账工具时，新建或扩展 ADR 说明冲正审计边界。

## 2026-12-02 修订：取消单笔超预留全天熔断 & 未定价模型平滑退化 `token_only`

线上实践表明，思考模型（如 `deepseek-v4-flash`）与部分兼容中转会将推理链 `reasoning_tokens` 合计进 `usage.completion_tokens`，导致正常调用极易触发 `actual_nano_cny > reserved_nano_cny`；而原策略在当日任一笔超预留后立即以 `RESERVATION_EXCEEDED` 锁死全站至次日 00:00，同时对未命中官方预设表的新模型或自定义中转直接 503 `MODEL_PRICE_REQUIRED`，严重损害可用性。

本次修订调整如下（不破坏独立预留/防取消结算/日预算硬上限底线）：
1. **移除 `RESERVATION_EXCEEDED` 全天熔断**：当 `actual_nano_cny > reserved_nano_cny` 时，仍按供应商实报金额如实结算入账，并异步写入独立开发者诊断表 `system_diagnostics`（`category="billing_overrun"`）记录偏差倍率，供开发者在 `/dev/telemetry` 持续校准估算系数；后续调用仅受 `daily_budget_cny`（及共享模式下 `per_workspace_daily_limit_cny`）日总额硬上限约束。
2. **Layer 5 平滑退化 `token_only`**：当 `(provider, base_url, model)` 未匹配到 UI / `.env` / 官方预设表且无重复冲突配置时，自动按 `billing_mode="token_only"`（`price_source="auto_token_only"`）准入并如实落库真实 `prompt_tokens` / `completion_tokens`，不再 503 阻断新模型或中转连接，也不编造假单价。
