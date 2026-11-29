# ADR 0010: 外部导入资料降权合同与有界子进程文档解析（H3 / H4）

- 状态: `ACCEPTED`（记录既有实现）
- 日期: 2026-11-30
- 关联: [KNOWN_ISSUES.md](../../KNOWN_ISSUES.md) H3 / H4；代码 [untrusted_source.py](../../server/app/services/untrusted_source.py)、[document_policy.py](../../server/app/services/document_policy.py)、[document_runner.py](../../server/app/services/document_runner.py)、[document_worker.py](../../server/app/services/document_worker.py)；细则 [h3-untrusted-import-contract.md](h3-untrusted-import-contract.md)、[h4-bounded-document-parsing.md](h4-bounded-document-parsing.md)
- 决策者: Lueyu

## 背景

用户导入的面经、JD 与技术文档（PDF / DOCX / 图片 / 粘贴文本）多来自公开网络，是系统最大的不可信外部输入面，同时叠加两类风险：

1. **解析期宿主资源风险（H4）**：个人版原在 API 主进程线程池（`to_thread`）内直接跑 PDF/DOCX/OCR 解析，共享主进程内存且异步取消无法终止底层阻塞线程，缺少压缩炸弹、页数与像素硬闸，单份畸形文件即可拖垮 API。
2. **消费期提示注入风险（H3）**：早期题库提取与同源补答案把解析文本直接拼入 `user` 消息而缺少统一权限边界，恶意文档内嵌的越权指令可操纵提取结果入库，进而污染后续教学上下文。

## 决定

对外部文档建立**「物理层子进程资源隔离（H4）+ 语义层被动资料合同与原文留痕审核（H3）」**双层边界：

1. **每文档一次性有界子进程解析（H4）**：个人版与注册版共用 `ParserPolicy` + `document_runner.py` + `document_worker.py`。Windows 通过不可继承 `WindowsJob` 施加进程树总内存、CPU 时间、最多 4 进程与句柄关闭即杀约束；Linux 使用独立进程组并在导入解析库前设置 `RLIMIT_AS` / `RLIMIT_CPU`。解析前统一执行格式硬闸（PDF ≤ 30 页；DOCX ≤ 512 条目、展开 ≤ 16 MiB、单成员压缩比 ≤ 200x 且流式验 CRC 不落盘；图片 ≤ 12,000,000 像素；进程内并发 worker ≤ 3；stdout 聚合硬上限 400 KB），超时或取消立即回收进程树。
2. **统一不可信资料合同与容器转义（H3）**：所有消费导入原文的提取、补答与出题链路统一接入 `untrusted_source.py` 权限合同，明确外部文本仅作被动资料，无权升格为 `system`/`tool` 角色、修改 workspace/计费/审核状态或读取密钥；传入模型前用 `source_json()` 转义尖括号防止伪造闭合标签，落库原文保持原貌不做破坏性清洗。
3. **只标记告警、不静默删文，守住人工审核门禁**：`source_review()` 用 5 类有界规则扫描可疑指令区间（上限 100 条，超限标 `truncated`），结果存入 `ImportSession.meta.source_review` 并在审核界面对照原文高亮展示；提取结果经严格字段白名单校验后仍只进入 `DRAFT/REVIEW` 待审态，绝不静默删改原文（安全岗位面经本身会合法包含 Prompt Injection 攻击样例）。

## 备选方案

| 方案 | 放弃理由 |
|---|---|
| 常驻解析/OCR 进程池 | 可摊薄冷启动，但需额外处理污染进程摘除、跨请求内存泄漏与单任务强杀协议，当前吞吐无需该复杂度 |
| 命中可疑注入词直接拦截入库或正则删句 | 安全类面试题与攻防复盘天然包含攻击字样，硬删会破坏原文证据且词法规则无法根除同义绕过 |
| 用额外一次 LLM 调用判断「文档是否安全」 | 成本翻倍，且检测模型自身同样暴露于同一份不可信文本的注入风险之下 |

## 后果

**收益**：畸形文档解析崩溃或超限被关在短期子进程内，不伤及 API 主进程；个人版与注册版消除解析安全双标；外部导入材料全链路保持「被动数据 + 人工确认后入库」边界。

**代价与已知短板**：

- 每份文档拉起短期 Python 子进程（尤其个人版可选 OCR 冷启动）有固定启动开销；
- Windows Job 与 Linux `RLIMIT_AS` 属于资源限额而非内核级文件/网络沙箱；
- 5 组词法规则仅作人工审核辅助提示，混淆、编码或间接语义注入仍依赖输出 schema 白名单与人工 `REVIEW` 兜底。

## 复核触发条件

- 文档导入量显著上升使 OCR 子进程冷启动成为瓶颈，且已落地统一持久任务队列（F1）时，评估受控生命周期 worker 池；
- 引入自动工具调用循环（B1）消费外部文档片段时，复核工具返回值到下一轮上下文的同一套 `untrusted_source` 封装。
