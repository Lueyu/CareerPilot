# ADR 0004: 用 UTF-8 字节估算 token 预算（启动期启发式，已被 C1 取代）

- 状态: `SUPERSEDED`（启动期启发式，已在第 1 波 `C1` 由模型感知 `TokenCounter` 取代）
- 日期: 2026-11-27（2026-11-30 更新取代状态）
- 关联: [KNOWN_ISSUES.md](../../KNOWN_ISSUES.md) C1 / D6；历史路径 [public_model.py](../../server/app/services/public_model.py)、[project_autopilot_engine.py](../../server/app/services/project_autopilot_engine.py)、[study_chat.py](../../server/app/services/study_chat.py)
- 决策者: Lueyu

> **演进说明（第 1 波 `C1`）**：本文记录的纯 UTF-8 字节预算仅作为第 0 波零分词器依赖下的**启动期启发式（bootstrap heuristic）**保留备查。第 1 波 `C1` 已引入模型感知的 `TokenCounter`（按目标 provider / model 精确分词计数，仅在未知模型时退回带安全系数的显式估算并标注口径），正式取代纯 UTF-8 字节估算作为上下文裁剪与预算准入主路径。

## 背景

上下文工程需要在发送前裁剪输入，避免超出模型窗口。启动期按 [ADR 0003](0003-no-vendor-sdk.md)
未引入厂商 SDK 或分词器依赖，同时需要支持运行时切换多种模型。`public_model.py` 与 `study_chat.py`
当时的做法是对消息内容按 UTF-8 字节累加并加上固定模板余量：
`input_ceiling = byte_count + 64 * len(clean) + 256`。

## 决定（启动期启发式）

- **预算按 UTF-8 字节数估算**，在启动期不引入 `tiktoken` 或外部 tokenizer。
- **估算口径必须自报**：产物里标注 `conservative_utf8_bytes_not_actual_tokens`
  （`project_autopilot_engine.py`），明确这是字节估算而非精确 token 计数，
  不把启发式估算伪装成精确值。
- **保留固定余量**：`byte_count + 64 * 每条消息 + 256` 覆盖模板开销；
  单条内容同时受 `_MAX_INPUT_BYTES` 硬上限约束。
- 预算裁剪与上限校验是**确定性节点**，不由 LLM 决定。

## 备选方案（启动期）

| 方案 | 当时放弃理由 |
|---|---|
| `tiktoken` 单一编码 | 只覆盖 OpenAI 系词表，跨厂商直接复用会产生静默偏差 |
| 模型感知 `TokenCounter` 适配表 | 需维护模型族→tokenizer 映射与未知模型安全系数，归入第 1 波 `C1` 专项落地 |
| 按 Unicode 字符数估算 | 对中英混排与符号文本的偏差波动更大，无法反映多字节编码膨胀 |

## 后果与被取代原因

**启动期收益**：零新依赖、计算确定可复现；上限与余量均为可查证常量；自报口径避免下游误读精度。

**导致被 `C1` 取代的核心短板**（见 `KNOWN_ISSUES.md` C1）：

- 中文严重高估（1 个汉字 3 字节 ≈ 1–2 token），白白浪费模型有效上下文窗口；
- 英文密集符号/代码片段可能低估（BPE 切分后 token 数可高于字节启发式），无法严格充当「保守上界」，存在触发上游 `400 context_length_exceeded` 的风险。

因此第 1 波 `C1` 以模型感知 `TokenCounter` 取代该启动期方案，把精确分词与未知模型显式安全系数分层治理。

## 后续关联项

- `C1`：模型感知 `TokenCounter` 已取代本文的纯 UTF-8 字节主路径；
- `D6`：针对上游 `400 context_length_exceeded` 的溢出识别、重拟合裁剪与降档重试演练独立跟踪。
