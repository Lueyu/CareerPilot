# ADR 0009: 模型出站 HTTPS/本地白名单与字面 IP 直拨绑定（H2）

- 状态: `ACCEPTED`（记录既有实现）
- 日期: 2026-11-30
- 关联: [KNOWN_ISSUES.md](../../KNOWN_ISSUES.md) H2；代码 [model_outbound.py](../../server/app/services/model_outbound.py)、[llm.py](../../server/app/services/llm.py)、[public_model.py](../../server/app/services/public_model.py)；细则 [h2-model-outbound-policy.md](h2-model-outbound-policy.md)
- 决策者: Lueyu

## 背景

按 [ADR 0003](0003-no-vendor-sdk.md)，系统用 `httpx` 直连运行时可配置的模型 `base_url`（设置页、数据库或环境变量）。
若直接把不可信 URL 交给客户端请求，攻击者或误配可指向云厂商元数据地址（`169.254.169.254`）、容器内网服务或本机端口形成 SSRF 探测面；
同时，仅在「保存配置时」解析一次 DNS 校验公网 IP 无法防御 **DNS Rebinding**（校验时返回公网 IP，实际建连时 TTL 过期切回 `127.0.0.1` 或私网段）。

## 决定

由 [model_outbound.py](../../server/app/services/model_outbound.py) 统一接管所有私有、公开网关与连接测试的模型出站通道，执行**默认公网 HTTPS + 部署级精确本地白名单 + 建连期字面 IP 绑定（IP Pinning）**：

1. **默认公网 HTTPS，本地 HTTP/私网仅部署侧可授权**：默认只接受无 userinfo/query/fragment 的公网 `https://` 端点；拒绝私网、回环、链路本地、组播、未指定、保留段及 IPv4-mapped IPv6，DNS 任一答案落入禁止段即整组拒绝。仅部署环境变量 `MODEL_LOCAL_ORIGINS` 可按精确 `(scheme, host, port)` 放行本机/内网推理端点（如 `http://127.0.0.1:11434`），设置接口与存量 DB 配置无权扩权。
2. **建连期重验 DNS 并绑定字面 IP，同时保留原域名 TLS/Host 身份**：`vetted_target()` 在每次建连前受控解析（每进程最多 8 并发 OS 查询、最长 3s 超时、最多 64 条记录）并产出已校验字面 IP `VettedDialTarget`；`PinnedModelTransport` 替换 `httpcore` 连接池的 `AsyncNetworkBackend`，在 `connect_tcp` 时强制拨向该字面 IP，而上层 HTTP `Host` 头、TLS SNI 与证书主机名校验仍保持原始域名，且不污染 [ADR 0008](0008-private-model-reserve-settle-ledger.md) 的 endpoint 价格匹配键。
3. **阻断旁路与先验后扣顺序**：模型客户端显式设置 `trust_env=False`（忽略环境代理/CA）与 `follow_redirects=False`（遇 3xx 直接失败，防跨域泄露 Bearer 密钥）；无网络语法与字面地址校验排在 `reserve()` 之前，违规配置与预算拒绝均做到零 DNS、零 TCP；策略拒绝统一抛出 `MODEL_OUTBOUND_POLICY` 固定脱敏文案，禁止降级吞错。

## 备选方案

| 方案 | 放弃理由 |
|---|---|
| 仅在保存设置时做一次 URL + DNS 校验 | 存在校验到实际请求之间的 TOCTOU 窗口，无法防御 DNS Rebinding 与存量脏配置 |
| 把请求 URL 直接改写成 `https://<ip>/...` 并手填 `Host` 头 | 破坏 HTTPX/httpcore 默认的 TLS SNI 与证书域名校验语义，且污染账本 endpoint 身份 |
| 完全依赖容器外围防火墙而应用层不设防 | 本机开发模式与单机 Compose 缺少统一出口网关，无法实现纵深防御 |

## 后果

**收益**：闭合配置探测与 DNS Rebinding SSRF 路径；保留标准公网证书校验与 E2 计费身份一致性；错误响应不回显内部地址、DNS 报错或密钥。

**代价与已知短板**：

- `PinnedModelTransport` 依赖 `httpx 0.28.x` / `httpcore 1.0.9..1.0.x` 的 `_pool` 内部装配点，升级 HTTP 栈时必须重跑真实 TLS 与 IP pinning 回归；
- 当前单次连接只拨首个通过校验的 IP，未实现双栈 Happy Eyeballs 自动切换；
- 本机 Ollama / vLLM 等回环 HTTP 服务不再隐式放行，升级后须在部署配置显式声明 `MODEL_LOCAL_ORIGINS`。

## 复核触发条件

- 升级 `httpx` / `httpcore` 次版本或引入长生命周期连接池复用（B7）时，复核 `_pool` 绑定层与连接池隔离；
- 多地域双栈供应商出现首 IP 不可达导致可用性下降时，评估在已校验答案集内增加顺序回退拨号。
