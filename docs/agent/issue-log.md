# 短板补全日志

> 由 issue-solver 技能追加；每项完工记一笔。清单事实源见 KNOWN_ISSUES.md。

## E1 · 2026-11-28 · DONE
- 结论：工作区和同库租约准入+进程执行及等待双界；21项容量独立复验及5个独立行为通过，终态写库超时保留调用证据；审核PASS+NOTES
- PR：https://github.com/Lueyu/CareerPilot/pull/51
- 验证 SHA：13786ea060a3373bbf3ef93f117eab969b029e17
- 证据：docs/known-issues/reports/wave1/E1.html
- 遗留/后续：持久队列/outbox/drain留第5波；本项Semaphore仅进程内；个人实例未部署

## E2 · 2026-11-28 · DONE
- 结论：独立财务账本在联网前原子预留，按冻结配置价格结算；部署共享日预算，未知用量保留预留，超预留暂停当天后续准入。最终作者和独立69项通过，额外4进程抢最后预算通过，前端283项通过。
- PR：https://github.com/Lueyu/CareerPilot/pull/54
- 验证 SHA：4ad8be58b29390a72ff36aec47971f6e65e9f70b
- 证据：.agent-runs/20261128-wave1/e2/review/review.json
- 遗留/后续：未知费用需外部证据对账；价格需显式配置。真实供应商、个人实例未测试或部署。原有timeout/cancelled分类缺陷保留。

## E3 · 2026-11-28 · DONE
- 结论：可信身份准入；读取/写入/模型触发分类，短时令牌桶加UTC+8自然日硬配额，同库多进程原子扣除，429+Retry-After。当前28项通过，既有相关29项carried通过，独立审核结果见本PR。
- PR：https://github.com/Lueyu/CareerPilot/pull/55
- 验证 SHA：e9006eb8efdf94f1a5cb8fe68f451c84a381fd59
- 证据：.agent-runs/20261128-wave1/e3/handoff.json
- 遗留/后续：不同DB不自动汇总；缓存及取消不退款；后续新模型入口需登记分类；个人实例未部署。

## G5 · 2026-11-28 · DONE
- 结论：Fernet版本化密文绑定设置行与字段路径，运行读取逐次认证并拒绝错误凭据回退；显式原子幂等迁移。作者当前257通过1跳过1既有分类失败，另4进程通过；95个G5用例通过，提示校对后现版迁移CLI单项通过。独立审核见本PR。
- PR：https://github.com/Lueyu/CareerPilot/pull/56
- 验证 SHA：958054f48ff9af9c23a380b8b4103dd49e760532
- 证据：.agent-runs/20261128-wave1/g5/handoff.json
- 遗留/后续：外置主密钥需单独保管；旧WAL/dump不保证擦除；没有KMS/自动轮换；个人实例未迁移。

## F6 · 2026-11-28 · DONE
- 结论：标准age加密与版本化清单；PENDING复制持久化和7日4周3月并集保护；受控新库导入与全入口隔离，UNKNOWN提交保留。作者201项通过，合成PG恢复到已验证隔离库4.89秒，私人镜像打包实测通过；独立审核见本PR。
- PR：https://github.com/Lueyu/CareerPilot/pull/57
- 验证 SHA：ae43c49a01e198c2bd92ef50886b60b055468350
- 证据：.agent-runs/20261128-wave1/f6/handoff.json
- 遗留/后续：真实异地NOT_CONFIGURED；无生产切换与隔离解除，H1需落实新凭据代际；公开镜像既有allowlist缺口未宣称修复。个人实例未变更。

## G6 · 2026-11-28 · DONE
- 结论：个人启动拒绝默认和明显弱凭据；首次随机私有文件原子发布且重跑稳定，Windows实际DACL回读；前端运行时登录不嵌令牌。作者后端125、备份5、预览11、前端284通过；父代理冻结源码实际应用/浏览器与PG16回归77通过。独立审核见本PR，范围重叠不加总。
- PR：https://github.com/Lueyu/CareerPilot/pull/58
- 验证 SHA：5f97694b0d03dd92d8ba907b07700170ba54641d
- 证据：.agent-runs/20261128-wave1/g6/handoff.json
- 遗留/后续：H1负责hash/撤销/轮换/租户与恢复代际；已有弱配置由操作者维护迁移。未改个人实例或既有角色密码；Python控制器未被标为PASS，原生Docker证据单列。

## H1 · 2026-11-28 · DONE
- 结论：持久化hash凭据、到期撤销轮换、稳定租户边界与安装级失败桶；127项核心及18项生命周期、4项CLI、5项恢复、11项适配分次通过，未累加重叠。
- PR：https://github.com/Lueyu/CareerPilot/pull/59
- 验证 SHA：3e88bca91506db173632d8dc10ff8a1ddd7c3dff
- 证据：.agent-runs/20261128-wave1/h1/handoff.json
- 遗留/后续：注册租户真实首次安装需明确离线登记；16项基线调用者失败已分配E2补修/F7/F8和安全夹具验证，不在此冒称整波通过。

### H1 独立审核修复 · 2026-11-28
- 首轮 af82cde 非作者复核发现轮换与空间删除、同名重建的竞争导致身份变化，原FAIL与反例保留。
- 修复在事务内按原编号锁住工作空间记录，避免名称被重新使用；修复源码3febcde33427bb0b46984388b5e7adb9eb95de4d。
- 新回归在旧实现真实失败（原编号2、后继编号4），修复后完整生命周期20项通过，ruff与差异检查通过。
- 证据：.agent-runs/20261128-wave1/h1/r1-fix/；PR59新冻结提交需另行独立复核。

## E2 · 2026-11-28 · DONE
- 结论：补齐面试题整理的BillingScope；真实隔离账本验证预留、结算与缓存不重复计费。相关175项通过，测试配额和恢复夹具遵守当前契约，生产闸门未放宽。
- PR：https://github.com/Lueyu/CareerPilot/pull/60
- 验证 SHA：4fe46c85e8ddb193db70937ceb5ee20e2e7fb1d9
- 证据：.agent-runs/20261128-wave1/e2-followup/handoff.json
- 遗留/后续：F7仍须修复取消传播，F8仍须复查deadline清理；真实供应商与个人实例未验证。

## H2 · 2026-11-28 · DONE
- 结论：模型出站共享策略绑定实际TCP已验证IP，保留原URL/Host/TLS及定价凭据身份；公网HTTPS默认与部署侧精确例外，个人/注册/租户/反馈模型入口覆盖。112项、162项及最终34项分次通过，范围重叠不加总；独立终审以本PR最终head为准。
- PR：https://github.com/Lueyu/CareerPilot/pull/61
- 验证 SHA：630097d5c0350ade03c5da5a0be68f90a508a512
- 证据：.agent-runs/20261128-wave1/h2/handoff.json
- 遗留/后续：590组合580通过10失败，9项夹具问题已定向修复，已登记cancelled/timeout问题仍由F8闭环。真实供应商、个人部署未验证；本地模型须显式部署origin授权。

### H1 容器CLI交付补修 · 2026-11-28
- H8精确源码4d6bd63的隔离镜像实际调用token_lifecycle.py时返回Errno2；candidate_delivery.start已有明确容器调用，因此补齐镜像文件清单。
- 独立补修分支从dev c4d9ad3建立，仅增加server/Dockerfile一条COPY；补修源码70ed7f72626b772a82874f1049dadd122485497b，PR62。
- 旧实际镜像帮助命令退出2；修复镜像来自精确Git server树，禁网帮助命令退出0。核对本任务数据库容器和网络后，显式enroll-env及list均退出0，元数据编号一致且不含原始token。
- 原H1报告、PR59和生命周期证据保留，并扩展镜像与源码的教学说明。未改变API/worker/重启登记语义，不修改个人实例或数据；独立审核与合入以h1-followup最终回执为准。
- 证据：.agent-runs/20261128-wave1/h1-followup/；H8须跟进补修后的dev再做最终确切版本浏览器核验。

## H8 · 2026-11-28 · DONE
- 结论：五处嵌套输入显式校验，实际收包/深度边界；题库最多200一页，全集成功后展示。95专项/前端290与实际435题三页、筛选收藏、失败重试通过；独立审核绑定最终冻结head。
- PR：https://github.com/Lueyu/CareerPilot/pull/63
- 验证 SHA：bf6d31e90097b304c3d774a800c479c373171ddc
- 证据：.agent-runs/20261128-wave1/h8

## F6 · 2026-11-28 · 公开版初始化补修
- 真实全新公开镜像只建ORM表，缺少独立SQL恢复控制表，显式登记报relation不存在。健康200同时受保护API503的原始证据保留。
- 公开启动在原有专用目标/安装标记校验及事务内复用既有DDL，仅增加两行。建空表不写NORMAL，不改变恢复隔离与离线确认规则。
- 真实PostgreSQL专项11项通过；精确新镜像的空表/API503、显式登记退出0/API401、重复初始化及登记元数据不变已验证，源码/SQL/JS字节核对通过。
- PR：https://github.com/Lueyu/CareerPilot/pull/64；源码：eae9384c675c74cbe26473af60c0ed258f25789a。原PR57与原备份恢复报告保留，非作者最终审核和合入以本补修回执为准。
- 证据：.agent-runs/20261128-wave1/f6-followup/。H3保留原源码树，待本补修合入后从新dev重放并验收。

## H3 · 2026-11-28 · DONE
- 结论：统一不可信资料权限合同和严格输出结构，保存可疑指令提示及完整解析原文，个人/公开审核可刷新重开；修正并发导入trace编号，补齐真实精简公开镜像共享依赖及恢复SQL。
- 验证 SHA：a369f3d9a4704fdb6595a60c6a9b8cdae52ba611
- 证据：.agent-runs/20261128-wave1/h3/product-browser.json
- 遗留/后续：未调用真实模型，词法提示不证明攻击抵抗率；原生租户功能关闭，旧Bank组件由组件与受控网关测试覆盖。
- PR：https://github.com/Lueyu/CareerPilot/pull/65；独立源码审核与最终精确head续审记录见 .agent-runs/20261128-wave1/h3/review/。

## H4 · 2026-11-28 · DONE
- 结论：个人与公开导入共用受限短生命周期解析进程，ZIP/PDF/像素与协议闸前置；Windows Job和Linux rlimit/进程组负责资源及清理，保留合法文件与来源。
- 验证 SHA：9e3197df70bd3f2bdbec4b8b8a8e8d3e2a44e1ee
- 证据：.agent-runs/20261128-wave1/h4/product-browser.json
- 遗留/后续：资源隔离不等于权限沙箱；Linux按进程限额与Windows Job整组限额分开说明，个人实例未升级，Linux可选OCR未实测。
- PR：https://github.com/Lueyu/CareerPilot/pull/66；最终非作者精确head记录与合入回读见 .agent-runs/20261128-wave1/h4/review/ 和 merge-receipt.json。

## A2 · 2026-11-28 · DONE
- 结论：PR37已在dev；补齐有界中英主题与清单意图，保留复杂前后文和任务。独立审核发现前置SQL丢失后修正；同六文件128通过无跳过，30条固定语料联合20/30至30/30。精确源码镜像三条实际UI请求完成、102命中100展示、来源快照和隔离保留。
- PR：https://github.com/Lueyu/CareerPilot/pull/67
- 验证 SHA：6746b6bb388eb3ccd7543821dd4bf1858a03deba
- 证据：.agent-runs/20261128-wave1/a2/product-browser.json

## G4 · 2026-11-28 · DONE
- 结论：存活healthz与就绪readyz拆分；限时SELECT1及恢复闸，个人/公开/租户探针和反代迁移。作者与非作者各自64项通过，另14项独立风险探测通过；两个精确镜像真实DB停止后200/503、恢复200/200，Caddy语法验证通过。旧静态夹具基线交F7，标准controller false保留，未部署个人实例。
- PR：https://github.com/Lueyu/CareerPilot/pull/68
- 验证 SHA：58b7bed906cc3c81037292411f94de6d11c45e75
- 证据：.agent-runs/20261128-wave1/g4/product-public/g4-health-receipt.json

## F7 · 2026-11-29 · DONE
- 结论：统一安全错误字段与服务端关联编号，切断业务及兜底二次失败异常链，保留取消、流中止与重试票据。后端203、前端298项通过，两个精确镜像与主服务坏行修复验证通过；当前PR等待精确提交非作者终审，不涉及个人发布。
- PR：https://github.com/Lueyu/CareerPilot/pull/69
- 验证 SHA：d2e8286a4e9873f4f003363b21de8a1c76c3c09c
- 证据：docs/known-issues/reports/wave1/F7.html

## F8 · 2026-11-29 · DONE
- 结论：64项组合测试及18个Python文件Ruff通过。确认租约覆盖生成与围栏发布，评分原件精确ACK后清理，损坏回执保留并继续查找；未知调用须显式恢复。最终个人镜像实测断库恢复、长笔记、主服务诊断与1440/390浏览器，未调用真实模型。历史失败及解析errno未知边界保留；PR70独立终审后合入dev。
- PR：https://github.com/Lueyu/CareerPilot/pull/70
- 验证 SHA：702f9ec534d2cbd4fdd68e1de4ff434568960308
- 证据：.agent-runs/20261128-wave1/f8/final-runtime-summary.json

## G3 · 2026-11-29 · DONE
- 结论：五类证据周期巡检与持久通知；UNKNOWN不判恢复，SMTP不确定不自动重发；Windows回执并发修正，256项门禁和真实镜像5告警5恢复通过
- PR：https://github.com/Lueyu/CareerPilot/pull/71
- 验证 SHA：1bf82a0b9b67ee97fbff9dd989e0ddd88af21c85
- 证据：.agent-runs/20261128-wave1/g3/combined-final-source.command.json;.agent-runs/20261128-wave1/g3/runtime-probe/executions/finalwave1g3-r1
- 遗留/后续：全量测试契约修复与最终集成回执另行完成；未启用个人实例SMTP或巡检日程


## F3 · 2026-11-30 · DONE
- 结论：全量零豁免 CI 门禁（backend 2,002+ 隔离测试、frontend 298 项单测+类型+构建、gate-contract 11 项防篡改自检、lint-baseline）在 ubuntu-24.04 + PG16 + age v1.3.2 全绿闭环；修复 Linux ONNX RLIMIT_AS 虚拟内存上限与 stderr 日志隔离。
- PR：https://github.com/Lueyu/CareerPilot/pull/50
- 验证 SHA：4cbb877
- 证据：docs/known-issues/reports/wave01/F3.html

## G1 · 2026-11-30 · DONE
- 结论：structlog stderr JSON 结构化输出、RotatingFileHandler 大小轮转、默认防伪反射的统一 X-Request-ID（访问日志仅打最小安全标量不记录头/Query），以及 HTTP 请求 → DB 任务记录（StudyMessage / ScoringRun / ProjectRun）→ 3 类后台 Worker → AgentMetric.correlation_id 全链路贯通。
- PR：https://github.com/Lueyu/CareerPilot/pull/52
- 验证 SHA：95bb961
- 证据：docs/known-issues/reports/wave01/G1.html

## I2 · 2026-11-30 · DONE
- 结论：建立 docs/adr/0001–0012 架构决策记录与索引，明确全局单并发认领锁、fail-closed 评分、零厂商 SDK、私有账本、出站 IP 钉死及 B5/B6/D7/D8/J4 五项 ACCEPTED 取舍的复核触发条件。
- PR：https://github.com/Lueyu/CareerPilot/pull/53
- 验证 SHA：db2051a
- 证据：docs/known-issues/reports/wave01/I2.html

## C6 · 2026-11-30 · DONE
- 结论：learning_feedback.py 引入 _format_context_notes 纯函数（安全处理 str / Iterable[str]、拦截 Mapping/bytes 并保序去重），彻底根除 Python 列表字面量 ['...'] 混入 prepare_path 练习活动题干与冻结快照（36 项测试通过）。
- PR：https://github.com/Lueyu/CareerPilot/pull/77
- 验证 SHA：03c189a
- 证据：docs/known-issues/reports/wave01/C6.html

## I1 · 2026-11-30 · DONE
- 结论：依据最新源码重写 ARCHITECTURE.md；删除 exams.py 遗留 judge-v1 死代码；下线 /chat 5 个空壳工作流（仅保留带真实阶段门禁的 mock 并保留旧会话读兼容）；统一 73 项 KNOWN_ISSUES 口径。
- PR：https://github.com/Lueyu/CareerPilot/pull/78
- 验证 SHA：7bee713
- 证据：docs/known-issues/reports/wave01/I1.html

## D9 · 2026-11-30 · DONE
- 结论：升级判卷证据引用核验（带偏移反查的 NFKC/大小写/标点空白归一化、... 与 … 跨句有序分段锚定、实质字符下限与单字/虚词黑名单防绕过），111 项测试通过。
- PR：https://github.com/Lueyu/CareerPilot/pull/76
- 验证 SHA：31a7bd9
- 证据：docs/known-issues/reports/wave01/D9.html

## C7 · 2026-11-30 · DONE
- 结论：全仓 61 个文件净切升级至无状态 AgentAdapter.complete(messages, tools) -> LLMCallResult，删除 chat/chat_with 与实例可变 self.last_*；study_chat.fit_messages 实现 Prefix-Cache 友好的多轮组装与 source_json 防逃逸，ADR-0012 置为 ACCEPTED。
- PR：https://github.com/Lueyu/CareerPilot/pull/79
- 验证 SHA：e4dbe51
- 证据：docs/known-issues/reports/wave01/C7.html

## B7 · 2026-11-30 · DONE
- 结论：ChatCompletionStream 支持受控流式 tool_calls 分片重组与双推理字段进展保活；新增 llm_dialect.py 方言层；model_outbound.py 实现多 IP 轮询 DNS 兼容的长连接池与仅驱逐空闲连接保护；study_chat.py 引入异步合并草稿刷盘（68 项专项测试通过）。
- PR：https://github.com/Lueyu/CareerPilot/pull/80
- 验证 SHA：641d056
- 证据：docs/known-issues/reports/wave01/B7.html

## C1 · 2026-11-30 · DONE
- 结论：新增零外网本地缓存守卫的模型感知 TokenCounter，区分窗口裁剪估计与带安全裕度的 billing_ceiling，支持 ToolCallItem 归一化，ADR-0004 演进为 SUPERSEDED（145 项测试通过）。
- PR：https://github.com/Lueyu/CareerPilot/pull/81
- 验证 SHA：333d9f7
- 证据：docs/known-issues/reports/wave01/C1.html

## B8 · 2026-11-30 · DONE
- 结论：新增 structured_output.py（Strict json_schema 递归编译器 + 显式 schema 400 零消耗释放预留与负向能力缓存 + 有界字段路径级 repair_shots 及跨尝试 usage 聚合）与 context_masking.py（bound_tool_output + Prefix-Cache 不变型 ObservationMasker），迁移 study_notes / interview_rewrite / api/v1/memory（162 项隔离测试通过）。
- PR：https://github.com/Lueyu/CareerPilot/pull/82
- 验证 SHA：80b6759
- 证据：docs/known-issues/reports/wave01/B8.html

## A7 · 2026-12-01 · DONE
- 结论：拆分显式 required_identifiers 与语境 soft_identifiers（消除未引号 CamelCase 归零并保留防编造）；checkout 有界两阶段内容预筛（24MB/Top-100）与 snapshot 校验后优先内容命中；ImportSession JSONB LATERAL+CASE 守卫与 StudyNote SQL 下推加 pg_trgm GIN 索引。108 项隔离测试通过，auto_quality_v1 Recall@5 池化 83.3%→86.1%（+2.78%），资料库检索 p50 延迟 -1.03ms。
- PR：https://github.com/Lueyu/CareerPilot/pull/96
- 验证 SHA：4abe2cfcff91b919eb6b1ff507e93c170502755f
- 证据：docs/benchmarks/library-retrieval-baseline-20261201.json

## A4 · 2026-12-01 · DONE
- 结论：冻结 72 题四分层资料库检索评测集 library_quality_v1.json（SHA-256 a159bb5a...：精确术语20/口语改写20/跨源综合18/无答案拒答14）与禁外网离线评测器 library_quality.py；词法基线 exact_term Recall@12=1.000/MRR=0.975、cross_source Recall@12=0.944、colloquial_paraphrase Recall@12=0.000（精准暴露词法同义词缺口供第3波A1消融）、unanswerable 空引精确率=0.857、跨工作区泄漏=0；6 项单测与独立 CLI 全通过。
- PR：https://github.com/Lueyu/CareerPilot/pull/97
- 验证 SHA：389905cc73fc1b08f94826ea54ff5556452dddeb
- 证据：docs/benchmarks/library-retrieval-baseline-20261201.json

## D4 · 2026-12-01 · DONE
- 结论：落地线程安全统一 PromptRegistry（17 个生产 Prompt/Tool Schema 套件字节级零漂移注册，manifest_sha256 0c393448...）与 snapshot/diff 门禁 CLI；AgentAdapter.complete 故障隔离自动解析并落库 prompt_bundle_version/prompt_sha256/tool_schema_sha256 至 call_meta、TraceSpan.detail 与 AgentMetric（含幂等迁移与 public_main 同步）；126+21 项隔离测试全通过。
- PR：https://github.com/Lueyu/CareerPilot/pull/98
- 验证 SHA：216f3a2951215ce74e332d3732cca8c8356d3e77
- 证据：docs/benchmarks/prompt-registry-manifest-20261201.json

## D1 · 2026-12-01 · DONE
- 结论：冻结 36 题（108 项 0-4 人工标定、含 8 组 concise/verbose 长度偏见对抗对）Judge Golden Set（SHA-256 5bd59ac4...）与离线/在线双模评测器 judge_meta_eval.py；授权实测 deepseek-chat（v4 vs v3 72 轮隔离库执行）：v4 校验 36/36（100%）、二次加权 Cohen κ=0.9628、线性 κ=0.9102、逐项一致率 87.04%（±1内 100%）、总分 MAE=2.67、关键错误 F1=1.000、8 组长废话对正向膨胀率 0.0%（max_pair_inflation=0.0），较 v3 校验率 +2.78%、MAE -0.29；87 项隔离测试通过，默认 UNCALIBRATED 护栏不变。
- PR：https://github.com/Lueyu/CareerPilot/pull/99
- 验证 SHA：d7118086a93d4f575f3ecd4434708edfb7626103
- 证据：docs/benchmarks/judge-meta-eval-20261201.json

## C5 · 2026-12-02 · DONE
- 结论：移除 GET /memory 写副作用，打通全类型已确认记忆带预算注入 study_chat，落地回合后候选提取与 SINGLETON_SLOTS supersedes_id 原子冲突替代及撤回级联失效
- PR：https://github.com/Lueyu/CareerPilot/pull/101
- 验证 SHA：a5242e3
- 证据：docs/benchmarks/memory-c5-lifecycle-20261202.json

## A1 · 2026-12-02 · DONE
- 结论：落地 Markdown/QA 父子上下文头切块与 Python AST 代码切块、content_sha256 版本化 search_chunks、jieba BM25 + pgvector HNSW RRF(k=60) + Cross-Encoder 精排拒答门控，Recall@12 0.6379->0.9899，MRR 0.5939->0.9914
- PR：https://github.com/Lueyu/CareerPilot/pull/102
- 验证 SHA：187691a
- 证据：docs/benchmarks/rag-a1-ablation-20261202.json

## A6 · 2026-12-02 · DONE
- 结论：落地 Relevance × Importance × TimeDecay(分类型半衰期与渐近保底地板) 三维联合记忆排序，接管全仓四处记忆召回入口
- PR：https://github.com/Lueyu/CareerPilot/pull/103
- 验证 SHA：ab5e479
- 证据：server/tests/test_a6_memory_ranking.py

## B1 · 2026-12-02 · DONE
- 结论：落地 ≤5 轮三重硬预算受限 ReAct 循环、5 个工作区隔离只读工具、参数校验异常转 error observation 自愈、逐段 lstat 软链接防逃逸与保 KV-Cache 的 ObservationMasker
- PR：https://github.com/Lueyu/CareerPilot/pull/104
- 验证 SHA：0b7654b
- 证据：server/tests/test_b1_bounded_react.py

## K2 · 2026-12-02 · DONE
- 结论：落地读写副作用分层与 3 个 PROPOSAL_WRITE 业务写提案工具、ToolInvocation 幂等审批账本及 Figma 72:134 ToolProposalCard 三态前端组件
- PR：https://github.com/Lueyu/CareerPilot/pull/105
- 验证 SHA：d187cec
- 证据：server/tests/test_k2_hitl_tools.py

## K1 · 2026-12-02 · DONE
- 结论：构建 SHA-256 锁定的 20 任务多步 Agent 轨迹评测集与黄金契约评分器，完成率与工具 Micro/Macro F1 均达 1.0000（朴素基线 0.1000，Schema 劣化消融 0.6500）
- PR：https://github.com/Lueyu/CareerPilot/pull/106
- 验证 SHA：b046e26
- 证据：docs/benchmarks/agent-trajectory-k1-20261202.json

## B2 · 2026-12-02 · DONE
- 结论：落地双端字节一致共享意图夹具（ASCII 环视消除 JS/Python 词边界分叉）、三级混合路由器、DecisionRecord 审计与 FOR NO KEY UPDATE 行锁优化，40 例零泄漏盲测 Macro-F1 0.3324->0.9693
- PR：https://github.com/Lueyu/CareerPilot/pull/110
- 验证 SHA：8151e41
- 证据：docs/benchmarks/routing-b2-hybrid-20261202.json

## B4 · 2026-12-02 · DONE
- 结论：引入 StudySession.active_mode 显式会话状态字段与幂等迁移，消除脆弱正则粘性误退与退出后僵尸劫持
- PR：https://github.com/Lueyu/CareerPilot/pull/111
- 验证 SHA：fd349f1
- 证据：server/tests/test_b3_b4_conditional_workflow.py

## B3 · 2026-12-02 · DONE
- 结论：将 mock 与 project 升级为确定性信号驱动的有界条件状态图（澄清保持/脚手架提示/定向追问/诚实封顶/跨步提前收敛），落地 Figma 72:171 ConditionalWorkflowBanner
- PR：https://github.com/Lueyu/CareerPilot/pull/111
- 验证 SHA：fd349f1
- 证据：server/tests/test_b3_b4_conditional_workflow.py

## C3 · 2026-12-03 · DONE
- 结论：落地稳定前缀锚点、Anthropic ephemeral/OpenAI prompt_cache_key 方言按能力注入、cached_tokens 折价计费及 PG assessment_judge_cache 确定性评分缓存（热轮次命中率 85.69%，批改外部调用 -80% 且 25/25 零漂移）
- PR：https://github.com/Lueyu/CareerPilot/pull/117
- 验证 SHA：e538850
- 证据：docs/benchmarks/e4-ttft-prefix-cache-20261203.json

## F1 · 2026-12-03 · DONE
- 结论：以共享 PostgreSQL assessment_step_outbox（(step_id, input_hash) 唯一键、fencing_token、result_sha256 防篡改校验及 ACK 门控 TTL）取代单机本地文件 Outbox，实现跨节点 kill -9 接管 0 次重复付费
- PR：https://github.com/Lueyu/CareerPilot/pull/118
- 验证 SHA：903725e
- 证据：server/tests/test_f1_pg_outbox.py

## E4 · 2026-12-03 · DONE
- 结论：将 study_chat._gather_sources 改为独立只读子会话 asyncio.gather 并发取证，并在 hybrid_rag 落地单 SQL 聚合指纹与 LRU 快速跳过；配对 A/B 实测并发取证 p50 349.87ms→187.38ms（1.87x）、RAG 同步 61.72ms→22.87ms（2.70x）
- PR：https://github.com/Lueyu/CareerPilot/pull/119
- 验证 SHA：d8adcbd
- 证据：docs/benchmarks/e4-ttft-prefix-cache-20261203.json

## C2 · 2026-12-03 · DONE
- 结论：落地确定性 Pinned Facts 永不裁剪约束槽（含否定纠正顶替旧槽位）、Epoch 分块增量 Rolling Summary（同 Epoch 内前缀恒定保 KV-Cache）与三级预算退让；24 轮三档预算实测约束保留率 0.0%→100.0% (7/7)
- PR：https://github.com/Lueyu/CareerPilot/pull/120
- 验证 SHA：6bbca6f
- 证据：docs/benchmarks/c2-long-context-retention-20261203.json

## D6 · 2026-12-03 · DONE
- 结论：以 CONTEXT_LENGTH_MARKERS 精确隔离 HTTP/SSE 上下文超限为不可盲重试 LLM_CONTEXT_TOO_LONG，并在 study_chat ReAct 跟进流对超大 tool 观察体执行单次 compact_react_messages_for_retry 自愈重算
- PR：https://github.com/Lueyu/CareerPilot/pull/120
- 验证 SHA：6bbca6f
- 证据：server/tests/test_c2_d6_context_memory.py

## D5 · 2026-12-03 · DONE
- 结论：产品化只读影子复评端点 POST /exams/{id}/shadow-review、shadow_judge.py 与诊断页 ShadowJudgePanel.tsx，36 题 Golden Set 与隔离 PG 验证证实对历史 CONFIG_CHANGED 考卷对比偏差同时 100% 保持官方分/快照不可变
- PR：https://github.com/Lueyu/CareerPilot/pull/121
- 验证 SHA：e9c260a
- 证据：docs/benchmarks/d5-shadow-judge-20261203.json

## K3 · 2026-12-03 · DONE
- 结论：升级 Trace/TraceSpan 支持 W3C OTel ID、parent_span_id 树拓扑、gen_ai.* 语义属性与 OTLP JSON 导出，并按 Figma 设计交付 GenAISpanTree.tsx（Observatory 瀑布回放与聊天抽屉复用）
- PR：https://github.com/Lueyu/CareerPilot/pull/122
- 验证 SHA：d2224cd
- 证据：server/tests/test_k3_otel_span_tree.py

## G2 · 2026-12-03 · DONE
- 结论：在个人版与公开版双挂载 Owner 鉴权 /metrics Exporter（no-store），采集 HTTP/LLM 与 3 条 PG 队列深度及滞留年龄，404/UUID/short_code 低基数坍缩并同步公开版镜像允许清单
- PR：https://github.com/Lueyu/CareerPilot/pull/123
- 验证 SHA：dc5e5ce
- 证据：server/tests/test_g2_prometheus_metrics.py

## F4 · 2026-12-03 · DONE
- 结论：落地 Worker 信号/Win stop-file 优雅排水、Pre-RPC 无损退回 QUEUED、超排水窗 492.35ms 主动释租（vs 45s/180s TTL 提速 91x-365x）、API lifespan 四路并行收尾与 Trace 跨 Session 重绑定
- PR：https://github.com/Lueyu/CareerPilot/pull/124
- 验证 SHA：836a908
- 证据：docs/benchmarks/f1-f4-outbox-drain-20261203.json

## A1/A4/A6/H4 (v2) · 2026-12-03 · DONE
- 结论：完成战役 1 工业级多格式知识库与四阶段混合检索 v2 升级——落地 100% 宽松协议多格式版面感知解析（PDF 字号标题还原/双栏重排/表格提取/扫描件 RapidOCR + Office/PPTX 备注/HTML/IPYNB/AST）、读写解耦父子分离切块（~1500 字父块 + ~310 字句重叠子块 + 跨块表头自动重复）、前置多轮指代改写、精确 Robertson-Walker Okapi BM25（k1=1.2, b=0.75）+ bge-small-zh-v1.5 512d HNSW（iterative_scan=relaxed_order）+ 文档级 MaxP RRF(k=20) + bge-reranker-base Cross-Encoder 精排及 A6 记忆持久化 512d 向量重排；交付普通用户零术语阅读界面与 Owner 签发开发者令牌门禁（cp_dev_live_...）Smoked Obsidian 调试透视抽屉。在 160 篇多格式文档（2,028 子块）与 100 题零泄漏盲测集上 Recall@5 达 0.8780（超越单路 BM25 0.8659）、多轮追问 Recall@12 由 0.5833 升至 0.9167、超纲空引精确率由 0.1111 升至 1.0000（跨租户泄漏 0）。
- 证据：docs/benchmarks/rag-a1-industrial-v2-20261203.json

## H9 · 2026-12-07 · DONE
- 结论：PR #135 已合入 dev 并经四层模块化重构与隔离 PG16 复验通过：standard/developer 账号分层、Owner 签发 HMAC-SHA256 开发者令牌（吊销即 403 DEV_TOKEN_REVOKED）、本人 workspace_id 归属门禁与前后端双态脱敏隔离（test_battle1_schema_and_auth_tokens + battle1-role-split-kb.test.mjs 全绿）
- PR：https://github.com/Lueyu/CareerPilot/pull/135
- 验证 SHA：502163b
- 证据：server/tests/test_battle1_schema_and_auth_tokens.py

## A8 · 2026-12-07 · DONE
- 结论：PR #135 落地 100% 宽松协议多格式版面感知解析（KNOWLEDGE_POLICY 50MB/300页/50万字）与 Small-to-Big 父子分离异步索引（~1500字父块/~310字句重叠子块+跨块表头复写），本次补齐独立 project_worker FOR UPDATE SKIP LOCKED + fencing_token 索引排水并经隔离 PG16 复验全绿
- PR：https://github.com/Lueyu/CareerPilot/pull/135
- 验证 SHA：502163b
- 证据：server/tests/test_battle1_indexer_and_memory_vectors.py

## A9 · 2026-12-07 · DONE
- 结论：PR #135/138/152 落地纯只读四阶段真神经 Hybrid RAG v2：门控多轮指代改写 + 精确 Robertson-Walker Okapi BM25 (k1=1.2,b=0.75) + bge-small-zh-v1.5 512d HNSW (iterative_scan=relaxed_order) + 文档级 MaxP RRF(k=20) + bge-reranker-base Cross-Encoder 精排与 Dev 集标定阈值，隔离 PG16 复验全绿
- PR：https://github.com/Lueyu/CareerPilot/pull/135
- 验证 SHA：502163b
- 证据：docs/benchmarks/rag-a1-industrial-v2-20261203.json
- 遗留/后续：embed_text_256 仅剩 routing/vector_tier.py 一处引用，将于第 7 波 B10 彻底删除

## A10 · 2026-12-07 · DONE
- 结论：PR #135 落地 memory_items.embedding_512 持久化 512d 神经向量列与 pgvector HNSW 索引，替代旧 256d 假哈希向量与 Python 内存重算，隔离 PG16 test_a6_persistent_memory_embeddings_and_pgvector_recall 复验通过，解锁第 6 波 C8
- PR：https://github.com/Lueyu/CareerPilot/pull/135
- 验证 SHA：502163b
- 证据：server/tests/test_battle1_indexer_and_memory_vectors.py

## A11 · 2026-12-07 · DONE
- 结论：PR #135 交付 160 篇多格式真语料（1,030 父块 / 2,028 子块，0 自指泄题）与物理隔离 40 Dev / 100 SHA-256 锁定 Blind Test 五阶消融：Recall@5 0.8780（超越单路 BM25 0.8659）、多轮追问 Recall@12 0.5833->0.9167、超纲空引精确率 0.1111->1.0000、跨租户泄漏 0
- PR：https://github.com/Lueyu/CareerPilot/pull/135
- 验证 SHA：502163b
- 证据：docs/benchmarks/rag-a1-industrial-v2-20261203.json

## B9 · 2026-12-07 · DONE
- 结论：删除后端黑话正则，落地全行业中立结构化语义信号状态机与双角色教练横幅；28例跨行业+对抗陷阱真模型实测准确率96.43%（旧正则46.43%）、对抗陷阱5/5零误通关，前后端与架构边界全绿
- 证据：docs/benchmarks/b9-workflow-signals-20261207.json

## C8 · 2026-12-07 · DONE
- 结论：删除正则句式与10槽限制，落地异步结构化开放域提取 + PG16 embedding_512 HNSW 近邻检索 + 语义 NLI (ADD/SUPERSEDE/NOOP) 与双角色脱敏；28例真模型+PG16 HNSW盲测提取16/16、NLI 12/12、Top-1召回100%
- 证据：docs/benchmarks/c8-memory-nli-20261207.json

## C9 · 2026-12-07 · DONE
- 结论：删除5条固定正则，保留Epoch分块保KV-Cache骨架并升级为结构化PinnedFacts增量提取；4行业96轮真模型盲测紧预算保留率24/24(100% vs 旧截断16.67%)、反转剔除4/4、压缩2.62x、同Epoch字节稳定100%
- 证据：docs/benchmarks/c9-long-context-live-20261207.json

## B10 · 2026-12-07 · DONE
- 结论：彻底删除 embed_text_256，升级三级路由 Tier-2 为真轻量模型+TTL/LRU缓存+离线ONNX回退；108例跨行业盲测在真实deepseek-v4-flash(72次实调)上取得97.22%准确率与0.9677 Macro-F1(旧正则0.3206)，缓存命中P50 0.05ms
- 证据：docs/benchmarks/routing-b10-live-20261207.json

## K4 · 2026-12-07 · DONE
- 结论：注册只读 search_knowledge 工具对接知识库v2并升级 AGENT_TOOLS_VERSION=k4-v2；26任务跨行业多步评测集在真实deepseek-v4-pro+隔离PG16跑通--mode live：完成率92.31%(24/26)、工具F1 0.9841、HITL 5/5、0越权写库/0跨租户泄漏，如实归因2例坏例
- 证据：docs/benchmarks/agent-trajectory-k4-live-20261207.json

## C10 · 2026-12-07 · DONE
- 结论：归档旧synthetic报告，在真实上游API跑6轮稳定vs易变前缀配对A/B：qwen4-max热命中94.16%(省输入成本56.50%)、deepseek-v4-flash热命中67.37%(省输入成本60.63%，易变前缀均0%)；真PG16判分缓存5/5命中0漂移(2757x提速)
- 证据：docs/benchmarks/c10-prefix-cache-live-20261207.json

## E6 · 2026-12-07 · DONE
- 结论：归档旧sleep报告，在215篇/2083子块真PG16 HNSW+真实deepseek-v4-flash流式跑6轮AB/BA配对实测(0ms sleep)：并发只读gather将project/memory完全隐藏于knowledge内(gather P50 2592->2387ms 1.09x且0写库，e2e TTFT P50 -221.67ms)
- 证据：docs/benchmarks/e6-ttft-live-20261207.json

## G11 · 2026-12-07 · DONE
- 结论：真实双OS进程PG聚合7项worker_llm_*非零且0重复计数+8态鉴权/吊销矩阵通过
- 证据：docs/benchmarks/g11-multiprocess-metrics-20261207.json

## K5 · 2026-12-07 · DONE
- 结论：OTLP/HTTP JSON k5-v2实推Jaeger HTTP 200收录10/10节点(含7类战役1-3子Span+ERROR)+双角色收口
- 证据：docs/benchmarks/k5-otlp-jaeger-20261207.json

## I5 · 2026-12-07 · DONE
- 结论：归档5份旧合成报告，诚实重修KNOWN_ISSUES红线与wave3/4讲义脚本并对齐第5-8波真模型回执
- 证据：docs/benchmarks/archive_v1_synthetic/README.md
