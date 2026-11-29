# ADR 0004: 用 UTF-8 字节估算 token 预算（已被 `C1` TokenCounter 取代）

- 状态: `SUPERSEDED`（2026-11-30 由 `C1` `server/app/services/token_counter.py` 模型感知 `TokenCounter` 取代；保留启动期演进脉络）
- 日期: 2026-11-27
- 关联: [KNOWN_ISSUES.md](../../KNOWN_ISSUES.md) C1 / D6；代码 [public_model.py](../../server/app/services/public_model.py)、[private_model_billing.py](../../server/app/services/private_model_billing.py)、[project_autopilot_engine.py](../../server/app/services/project_autopilot_engine.py)、[study_chat.py](../../server/app/services/study_chat.py)
- 决策者: Lueyu

## 背景

上下文工程与成本账本需要在发送前裁剪输入并估算预留上限，避免超出模型窗口或击穿日预算。启动期按 [ADR 0003](0003-no-vendor-sdk.md)
未引入厂商 SDK 或分词器依赖，同时需要支持运行时切换多种模型。`public_model.py`、`private_model_billing.py` 与 `study_chat.py`
当前的做法是对消息内容按 UTF-8 字节累加并加上固定模板余量（如 `byte_count + 64 * len(clean) + 256`）。

## 决定

- **启动期预算按 UTF-8 字节数估算**，暂未在 `server/requirements.txt` 引入 `tiktoken` 或外部 tokenizer。
- **估算口径必须自报**：产物里标注 `conservative_utf8_bytes_not_actual_tokens`
  （`project_autopilot_engine.py`），明确这是字节估算而非精确 token 计数，
  不把启发式估算伪装成精确值。
- **保留固定余量**：按 UTF-8 字节数叠加消息结构固定余量覆盖模板开销；
  单条内容同时受 `_MAX_INPUT_BYTES` 硬上限约束。
- 预算裁剪与上限校验是**确定性节点**，不由 LLM 决定。

## 备选方案

| 方案 | 当时放弃理由 |
|---|---|
| `tiktoken` 单一编码不区分模型 | 只覆盖 OpenAI 系词表，跨厂商直接复用若无安全边际会产生静默偏差 |
| 模型感知 `TokenCounter` 适配表 | 需维护模型族→分词编码映射并区分「窗口裁剪精确值」与「账本预留安全上界」，排入 `C1` 专项落地 |
| 按 Unicode 字符数估算 | 对中英混排与符号文本的偏差波动更大，无法反映多字节编码膨胀 |

## 后果

**收益**：零额外依赖、计算确定可复现；上限与余量均为可查证常量；自报口径避免下游误读精度。

**代价与已知短板**（见 `KNOWN_ISSUES.md` C1）：

- 中文严重高估（1 个汉字 3 字节 ≈ 0.6–1.5 token），白白浪费模型有效上下文窗口并放大预留冻结额度；
- 英文密集符号/代码片段可能出现 BPE 切分 token 数逼近甚至高于字节数的极端边界，不能对外宣称已完成精确 token 预算治理。

## 复核触发条件

- `C1` 引入模型感知分词器（区分窗口裁剪精确计数与私有账本预留安全上界）合入 `dev` 时，将本 ADR 状态更新为 `SUPERSEDED`；
- `D6` 针对上游 `400 context_length_exceeded` 补齐溢出识别、重拟合裁剪与降档重试演练。
