# -*- coding: utf-8 -*-
"""Wave 4 Track 4-C tutorials: K3 (OTel GenAI Span Tree) and G2 (Prometheus /metrics Exporter)."""
from __future__ import annotations

K3_SPEC = {
    "id": "K3",
    "chapter": "4-C · 标准化全链路追踪与可观测大盘（K3 → G2）",
    "priority": "P0",
    "tier": "deep",
    "meta_note": "PR #122 (d2224cd) · Figma 组件设计先行 · OTel GenAI Span Tree + OTLP Export",
    "title": "OpenTelemetry GenAI 语义栈与交互式 Span 树回放：把黑盒多轮 ReAct 变透明",
    "summary": (
        "先在 Figma 完成设计确认后落码前后端：为 `Trace` / `TraceSpan` 补充 W3C 标准 32-hex `otel_trace_id`、"
        "16-hex `otel_span_id`、`parent_span_id`、`span_kind` 及标准 `gen_ai.*` 属性包，"
        "把多轮 ReAct `react_round_N` / `context_shrink` 与工具调用串成严谨父子树，落地聊天运行记录抽屉与 Observatory 瀑布流回放及 OTLP/HTTP JSON 一键导出。"
    ),
    "pain_scene": {
        "scenario": (
            "以前点开一条复杂 AI 辅导对话的 Trace，只能看到扁平乱序排成一溜的步骤名字，根本看不清「哪次工具调用归属于第几轮 LLM 推理」「触发上下文瘦身重试后新工具挂在谁下面」"
            "「哪一步吃掉了 Prefill 缓存」，也导不出标准 OTLP JSON 对接 Grafana Tempo / Jaeger。"
        ),
        "root_cause": (
            "① 旧 `trace_spans` 表没有 `otel_span_id`/`parent_span_id` 拓扑列，也缺乏 `gen_ai.*` OpenTelemetry GenAI 语义规范键；"
            "② 多轮 `react_round_<N>` 序号曾出现 off-by-one 解析偏差与 `context_shrink` 父指针丢失；"
            "③ Chat 检查抽屉从 Trace 详情二次补水时缺 `traceDbId` 校验且易被过期静态缓存误盖。"
        ),
        "map_position": (
            "`server/app/ai/telemetry/tracing.py`（W3C ID 生成、`build_span_tree` DFS 拓扑排序、`export_trace_otlp`）← "
            "`domains/study/chat/`（多轮 ReAct/工具父子挂接与 `STATUS_HEALED`）→ "
            "`observatory.py` (`/traces/{id}`, `/otlp`) → "
            "`web/src/components/observability/GenAISpanTree.tsx` & `ContextInspector.tsx`。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 250" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="K3 OTel GenAI 父子树与前端瀑布流架构">
  <rect x="8" y="8" width="864" height="234" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="24" width="380" height="202" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="214" y="50" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">OTel GenAI Trace 树拓扑结构（parent_span_id）</text>
  <rect x="44" y="66" width="340" height="30" rx="6" fill="#ffffff" stroke="#93c5fd"/>
  <text x="56" y="85" fill="#152238" font-size="11.5" font-weight="bold">root: chat_turn (AGENT) · 32-hex otel_trace_id</text>
  <rect x="66" y="102" width="318" height="28" rx="6" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="78" y="120" fill="#065f46" font-size="11.5" font-weight="bold">└─ llm.round_1 (CLIENT) [Cache Hit · tok/cost]</text>
  <rect x="92" y="136" width="292" height="26" rx="6" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="104" y="153" fill="#334155" font-size="11.5">└─ tool.search_bank (TOOL) [chunk_ids]</text>
  <rect x="66" y="168" width="318" height="26" rx="6" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="78" y="185" fill="#92400e" font-size="11.5" font-weight="bold">└─ llm.context_shrink (CLIENT) [STATUS_HEALED]</text>

  <rect x="424" y="24" width="430" height="202" rx="12" fill="#f5f3ff" stroke="#c4b5fd"/>
  <text x="639" y="50" text-anchor="middle" fill="#5b21b6" font-size="13.5" font-weight="bold">双视图共享 GenAISpanTree.tsx + OTLP 导出</text>
  <rect x="444" y="68" width="390" height="44" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="639" y="88" text-anchor="middle" fill="#152238" font-size="12" font-weight="bold">Observatory 全景时间轴 &amp; Chat 上下文检查抽屉</text>
  <text x="639" y="104" text-anchor="middle" fill="#475569" font-size="11">缩进 depth 阶梯 · 时间瀑布条 · 选中高亮 Cache / Healed</text>
  <rect x="444" y="122" width="390" height="42" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="639" y="142" text-anchor="middle" fill="#5b21b6" font-size="12" font-weight="bold">防泄露脱敏（project_autopilot 成本强制 redact=null）</text>
  <text x="639" y="157" text-anchor="middle" fill="#475569" font-size="11">保留耗时/Token/Self-Heal 与 RAG retrieval.chunk_ids</text>
  <rect x="444" y="174" width="390" height="36" rx="8" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="639" y="197" text-anchor="middle" fill="#065f46" font-size="12" font-weight="bold">一键导出标准 resourceSpans[].scopeSpans[].spans OTLP JSON</text>
</svg>""",
        "diagram_caption": "图 K3-1：从数据库父子 Span 拓扑到前端交互式瀑布回放与标准 OTLP JSON 导出",
        "jargon": [
            ("OTel GenAI Semantic Conventions", "OpenTelemetry 官方大模型追踪规范，统一使用 `gen_ai.system`、`gen_ai.request.model`、`gen_ai.usage.input_tokens` / `cached_tokens` 属性名。"),
            ("span_id / parent_span_id", "16 位十六进制随机 ID 与父节点指向，配合后端 DFS 遍历就能还原任意深度的树形缩进结构（`depth = 0..4`）。"),
            ("STATUS_HEALED（自愈标色）", "遇到参数报错自动重跑或 `context_shrink` 救活的节点赋予专属 `HEALED` 状态，方便在几十个 span 里一眼定位刚发生过自动抢救。"),
            ("OTLP JSON Bundle", "标准 OpenTelemetry 协议格式，导出的 JSON 文件可以直接喂给任何兼容 OTLP 的观测分析后台查看。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "以前 Trace 像把所有外卖小票倒在桌子上（平铺记录）；现在给每张小票印上统一的订单组号和「上一步母单号」（`parent_span_id`），"
            "谁派生了查题库、谁因为超长重打了一张新小票一目了然，还能直接按国际通用报关单（OTLP）导出存档。"
        ),
        "core_mechanism": [
            "`20261203_k3_otel_span_tree.sql` 为 `traces` / `trace_spans` 追加 OTel hex ID、起止时间戳、`span_kind` 与 `attributes JSONB` 及复合索引 `(trace_id, parent_span_id, id)`。",
            "`tracing.py` 的 `build_span_tree` 基于父子索引做带防环检测（`visited` set）的 DFS 预序排列并算出 `depth`；`export_trace_otlp` 按标准 `resourceSpans` 打包，`redact_cost` 时抹除费用金额保留结构与 Token。",
            "`domains/study/chat/` 精确追踪 `react_round_<N>` 对应 LLM Span ID（修掉轮次序号 off-by-one 偏移），当触发 `context_shrink` 时将该次自愈 LLM Span 设为 `STATUS_HEALED` 并更新 `active_round` 父指针让后续 tool Span 正确挂在其下。",
            "先在 Figma 完成设计审阅，再实现共享组件 `GenAISpanTree.tsx`（Observatory 完整瀑布流视图 + Chat 紧凑 `compact` 抽屉模式），且 `ContextInspector` 通过 `traceDbId` 校验与内联 Span 优先顺序防止切消息时闪现串台数据。",
        ],
        "alternatives": [
            (
                "直接砍掉自家 PostgreSQL Trace 表，改由业务代码直接往 Jaeger / Tempo 推送",
                "本地个人版部署只想装单库跑通闭环，强绑外部 Collector 会极大加重用户开箱难度；且离线/无网关时界面历史链路抽屉直接变空白。",
                "双全方案：数据库持久存强一致结构化拓扑供站内零延迟回放，同时按需在前端/后端无损投影为标准 OTLP/HTTP JSON 格式供外接。",
            ),
            (
                "前端按时间戳顺序猜哪个 Tool 属于哪轮 LLM",
                "并发微任务或毫秒精度误差下时间戳极易交错乱位（比如后一轮刚启动，上一轮收尾事件晚写入 1ms）。",
                "后端入库时刻即显式传递 `parent_span_id` 与按 `(x.id or 0)` 稳定排序，`build_span_tree` 靠图论边直接定树形。",
            ),
        ],
    },
    "bug_diff": {
        "title": "ReAct 轮次 off-by-one 与上下文检验抽屉过期缓存串台修复",
        "bad_code": (
            "# 旧风险 1：react_round_<N> 把 N+1 当成当前轮次号且 context_shrink 没更新 active_round\n"
            "# 旧风险 2：ContextInspector 仅凭 messageId 复用水合 trace，同消息重试或切换新 traceDbId 时会读到过期 spans\n"
            "const showSpans = hydratedTrace?.messageId === inspectedMessage.id ? hydratedTrace.spans : []"
        ),
        "good_code": (
            "# 现行修复：精确提取 react_round_<N> 原值，context_shrink 继承 active_round 并挂接后续工具\n"
            "round_num = int(rk.rsplit('_', 1)[-1])\n"
            "if rk == 'context_shrink':\n"
            "    round_num = shrink_round if isinstance(shrink_round, int) else active_round\n"
            "# 前端校验 traceDbId 且以更新的内联 spans 优先于旧 hydrated 缓存\n"
            "const spanTreeNodes = inlineSpans.length ? inlineSpans : (activeHydrated?.spans ?? fallbackSteps)"
        ),
        "why_it_matters": (
            "保证第 3 轮以上深层 ReAct 与触发 `context_shrink` 自愈后的工具调用 100% 挂进对应父 Span，聊天抽屉再不会闪烁旧轮次残影。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：带环路防护的 DFS Span 树组装与 OTLP 导出投影",
            "file_path": "server/app/ai/telemetry/tracing.py",
            "line_range": "L323-L347",
            "context_note": "孤立或异常成环的子节点也能被兜底扫进输出列表，绝不无声吞丢任意一次调用记录。",
            "code": (
                "def build_span_tree(spans: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:\n"
                "    nodes = [dict(s) for s in spans]\n"
                "    by_span_id = {n['otel_span_id']: n for n in nodes if n.get('otel_span_id')}\n"
                "    children, roots = {}, []\n"
                "    for n in nodes:\n"
                "        pid = n.get('parent_span_id')\n"
                "        if pid and pid in by_span_id and pid != n.get('otel_span_id'):\n"
                "            children.setdefault(pid, []).append(n)\n"
                "        else:\n"
                "            roots.append(n)\n"
                "    def _walk(node, depth):\n"
                "        node['depth'] = depth\n"
                "        ordered.append(node)\n"
                "        for child in children.get(node.get('otel_span_id'), []):\n"
                "            _walk(child, depth + 1)"
            ),
            "annotations": [
                ("L331", "`pid != n.get('otel_span_id')` 过滤自引用脏边，`visited` 集合防任意循环引用死递归。"),
                ("L349-L355", "所有挂载在根节点下的分支 DFS 展开后，再遍历补齐未访问孤儿节点，确保无节点丢失。"),
                ("L358-L397", "`summarize_trace_cache` 严格只从持久化 Span 汇总 `cached_tokens`、`cache_savings_cny` 和自愈数（遵循 `redact_cost`）。"),
            ],
        },
        {
            "step_title": "步 2：Observatory 瀑布流组件与聊天抽屉复用",
            "file_path": "web/src/components/observability/GenAISpanTree.tsx",
            "line_range": "L205-L210",
            "context_note": "自动默认聚焦最值得排查的节点（优先自愈/出错/缓存命中节点），省去用户人工逐行点开。",
            "code": (
                "const interesting = normalizedSpans.find((s) => {\n"
                "  const tone = spanVisualTone(s);\n"
                "  return tone === 'cache-hit' || tone === 'healed' || tone === 'error';\n"
                "});\n"
                "const leftPct = Math.max(0, Math.min(92, ((span.offset_ms || 0) / timelineTotal) * 100));\n"
                "const widthPct = Math.max(4, Math.min(100 - leftPct, ((span.duration_ms || 0) / timelineTotal) * 100));"
            ),
            "annotations": [
                ("L204-L224", "初始化选中指针优先定位异常（error）→ 自愈（healed）→ 缓存命中（cache-hit），零点击直接看到关键事实。"),
                ("L307-L308", "为每个 Span 渲染至少 `4%` 最小宽度的瀑布流色块（即使仅 1ms），并按 `depth` 缩进展示归属层。"),
                ("L380-L419", "属性详情区严格呈现 `gen_ai.system`、`gen_ai.request.model`、`input / cached` Token 与 `retrieval.chunk_ids`。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "随着我们系统从单次调用变成多轮工具 ReAct 和自愈重试流，以前一条扁平步骤数组完全没法排查复杂故障。"
            "我参照 OpenTelemetry GenAI 语义规范改造了整套追踪模型和界面：数据表引入 32 位 Trace ID 与 16 位 Span/Parent Span ID，把 LLM 推理、自愈重试和工具子调用串成完整层次树；"
            "前端做了一个复用组件，在全屏 Observatory 带时间轴瀑布回放、在对话检查抽屉里进紧凑树形查看，还支持导出标准 OTLP JSON。"
        ),
        "chains": [
            {
                "topic": "追踪树的数据一致性与权限安全边界",
                "q1": "后端怎么把异步散落生成的几次大模型请求和几次工具调用，事后准确连成一棵父子树的？",
                "intent1": "考察 Span 关联实现细节与并发边界处理。",
                "a1": (
                    "每一条 assistant 消息的 ReAct 循环里，我在跟踪每轮 call metadata 时会明确打标当前所属的轮次（比如首次跟进、`react_round_2`、`react_round_3` 或 `context_shrink`）和工具执行所属的轮次。"
                    "持久化进 Trace 之前会按 `id` 顺序依次建立根 Turn Span，再用 `round_parent_spans` 映射表记录每轮 LLM Span 的 `otel_span_id`；"
                    "后续工具调用和紧跟发生的自愈重试直接引用同一轮或更新后的 `active_round` Span ID 作为 `parent_span_id`，从结构上锁死父子拓扑，不靠猜测时间戳排序。"
                ),
                "q2": "如果这个系统后续还对外展示追踪或者给不同角色看，里面的费用金额（cost_cny）和敏感原文不会泄漏吗？",
                "intent2": "考察追踪导出中的脱敏与权限治理思维。",
                "a2": (
                    "我们在序列化和 OTLP 导出入口统一做了规则裁剪：像特定受保护任务类型（比如 `project_autopilot`）或标准前端视图中，"
                    "`serialize_span_node` 与 `summarize_trace_cache` 的 `redact_cost` 标志会把 `cost_cny` 与 `cache_savings_cny` 强制清零隐藏，只暴露延迟毫秒、Token 用量和 `retrieval.chunk_ids` 结构摘要；"
                    "同时前后端组件绝不把完整原始源码大段直接灌进公开 Span 详情。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "原 K3 仅做本地 OTLP JSON 文件导出；第 8 波 K5 已完成标准 OTLP/HTTP JSON Protobuf 映射校准（`k5-v2`、`status.code=2` 映射与全部 7 类战役 1–3 子 Span），并在真实 Jaeger 容器验证 HTTP 200 收录 10/10 节点（回执见 `docs/benchmarks/k5-otlp-jaeger-20261207.json`），同时前端 `/observatory` 与 trace 抽屉已按角色门禁严格收口仅 `developer`/`owner` 可见。",
        "升级迁移前的历史旧 `TraceSpan` 行由于缺少 `parent_span_id`，在回放树中被干净归为根下深度 `0` 平级节点，并基于原 `id` / `short_code` 确定性派生合法 32/16-hex ID。",
    ],
}

G2_SPEC = {
    "id": "G2",
    "chapter": "4-C · 标准化全链路追踪与可观测大盘（K3 → G2）",
    "priority": "P1",
    "tier": "fast",
    "meta_note": "PR #123 (dc5e5ce) · Owner-Guarded /metrics · 404 & UUID 低基数保护",
    "title": "Prometheus /metrics 规范化暴露：守住标签基数红线、不拖垮主路径",
    "summary": (
        "基于 `prometheus-client` 独立注册表在个人版与公开版双应用暴露需 Owner Token 鉴权的 `/metrics`（`Cache-Control: no-store`），"
        "打通 HTTP QPS/耗时、LLM 请求/Token/Cache 节省额与 3 条 PostgreSQL 队列积压深度及最老等待年龄指标；"
        "把 404 与 UUID/短码动态路径强制折叠防基数爆炸，并同步补齐精简公共镜像允许清单。"
    ),
    "pain_scene": {
        "scenario": (
            "系统日志虽然不少，但想往 Grafana 接入时发现根本没有 `/metrics` OpenMetrics 端点：看不清后台评测队列到底积压了多少条、卡住最老的那条等了多少秒，"
            "也不知道各家模型 5 分钟错误率与缓存省钱曲线；盲目上指标还最怕被人扫描 1 万个不存在的 `GET /api/random-123` URL 把时序库内存当场打爆！"
        ),
        "root_cause": (
            "① Prometheus 指标如果直接把原生 `request.url.path` 当作 label，黑客扫一遍随机 URL 就会在内存产生无限个时间序列（High Cardinality OOM）；"
            "② 公开镜像构建受 `.dockerignore` 严格白名单管控，新增模块漏加白名单会在容器运行时直接 `ModuleNotFoundError`；"
            "③ 若队列深度刷新直接在 Gauge 上先 `clear` 再分步写，并发 scrape 会看到一瞬间的清零假跌落（torn reset）。"
        ),
        "map_position": (
            "`server/app/api/metrics.py`（`GET /metrics`, `Depends(require_local_owner)`）→ "
            "`server/app/ai/telemetry/metrics.py`（低基数归一、Gauge 原子快照、PG `lock_timeout='1s'` 安全采集）← "
            "`observability.py`（HTTP 中间件打点）& `llm.py`（`record_llm_call` 容错埋点）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 230" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="G2 Prometheus 指标收集与低基数护栏">
  <rect x="8" y="8" width="864" height="214" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="26" y="32" width="250" height="164" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="151" y="58" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="bold">三大实时指标采集面</text>
  <text x="42" y="86" fill="#334155" font-size="11.8">1. HTTP 中间件 QPS + 延迟直方图</text>
  <text x="42" y="110" fill="#334155" font-size="11.8">2. LLM 请求 / Token / Cached 节省</text>
  <text x="42" y="134" fill="#334155" font-size="11.8">3. 3 条 PG 队列深度 + 最老等待秒</text>
  <text x="42" y="166" fill="#1d4ed8" font-size="11.2" font-weight="bold">均挂独立 Registry · 隔离免污染</text>

  <rect x="296" y="32" width="286" height="164" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="439" y="58" text-anchor="middle" fill="#92400e" font-size="13" font-weight="bold">三道防爆护栏（Zero Side-Effect）</text>
  <text x="312" y="86" fill="#78350f" font-size="11.8">• 未匹配 404 → 全部折叠 `/__unmatched__`</text>
  <text x="312" y="110" fill="#78350f" font-size="11.8">• 数字/UUID/hex/短码 → 替换 `/{id}`</text>
  <text x="312" y="134" fill="#78350f" font-size="11.8">• `lock_timeout=1s` + 本地算好再 `.set()`</text>
  <text x="312" y="166" fill="#be123c" font-size="11.2" font-weight="bold">• `record_llm_call` try-except 永不崩主链路</text>

  <rect x="602" y="32" width="252" height="164" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="728" y="58" text-anchor="middle" fill="#065f46" font-size="13" font-weight="bold">安全对外端点 `GET /metrics`</text>
  <text x="618" y="88" fill="#064e3b" font-size="11.8">• `require_local_owner` 强制鉴权</text>
  <text x="618" y="112" fill="#064e3b" font-size="11.8">• `Cache-Control: no-store`</text>
  <text x="618" y="136" fill="#064e3b" font-size="11.8">• 双挂个人版 `main` 与公开 `public_main`</text>
  <text x="618" y="166" fill="#0f6251" font-size="11.2" font-weight="bold">已入 `Dockerfile.seed.dockerignore`</text>
</svg>""",
        "diagram_caption": "图 G2-1：低基数归一、事务短锁采集、故障隔离与公开镜像同步放行的 /metrics Exporter",
        "jargon": [
            ("Label Cardinality Explosion（标签基数爆炸）", "如果 URL 里携带上万个不同 ID 或恶意 404 探测路径并直接进 Prometheus Label，每个组合都会建新 Counter/Histogram，导致内存与抓取飙升崩溃。"),
            ("CollectorRegistry（独立注册表）", "新建专属注册表挂载业务指标，不与测试夹具或默认全局 Python GC 指标混杂冲突，还能同时输出标准 Prometheus 0.0.4 文本格式。"),
            ("Allowed-Status Pre-Filter（状态白名单收敛）", "队列深度只聚合 `QUEUED / RUNNING / RETRY_WAIT / FAILED` 等关注态，把历史几十万 `SUCCEEDED` 完结态过滤在 SQL `.where(status.in_(allowed))` 里。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "指标端点就像大楼总电表室：只允许物业管理员刷门禁卡进去看（Owner 鉴权 + no-store），看之前先把一万个零散租户门牌全部归到标准楼层类目里（防基数爆炸），"
            "抄表哪怕临时跳闸也绝不影响楼上正在做手术的大模型业务。"
        ),
        "core_mechanism": [
            "`normalize_http_path` 在 `route_path is None and status_code == 404` 时直接归并为 `\"/__unmatched__\"`；其他路径按正则将数字 ID、UUID、12+ hex 与 `AM-xxxx` 短码统一坍缩为 `/{id}`。",
            "`refresh_queue_metrics` 对评估队列、项目分析队列和播客队列均在 `session.begin_nested()` 内下达 `SET LOCAL lock_timeout = '1s'` 且只查允许状态子集，全部先暂存进本地 dict 再同步 `.set(...)`，消灭并发 scrape 撕裂归零。",
            "`llm.py` 调用 `record_llm_call` 包在完整 `try ... except Exception: pass` 内部，观测异常 100% 与主推理业务物理隔离。",
            "同步更新 `server/Dockerfile.seed.dockerignore`（放行 `!app/api/metrics.py`、`!app/ai/telemetry/metrics.py`）和 `Dockerfile.seed` `test -f` 校验。",
        ],
        "alternatives": [
            (
                "开放 `/metrics` 无鉴权访问以省去 Prometheus 配置 bearer token",
                "哪怕脱敏指标也会暴露工作区调用频率、模型选用偏好与队列失败规模，违反公开环境数据保护红线。",
                "个人版与公开版统一挂载 `Depends(require_local_owner)`，并贴 `Cache-Control: no-store` 防代理缓存。",
            ),
            (
                "在单实例场景跳过队列 AGE 实时 SQL 查询，只在 Worker 内存里记数",
                "Worker 崩溃或横跨多台节点跑时，纯内存计数器会彻底失真甚至丢失积压信息。",
                "在 `/metrics` 抓取时刻现查 PG（加 `lock_timeout='1s'` 和严格 状态 IN 过滤），直观拿到真实最老滞留任务年龄秒数。",
            ),
        ],
    },
    "bug_diff": {
        "title": "未归一 404 探测爆基数 & 全表 Group By vs 折叠归并与 status 白名单拦截",
        "bad_code": (
            "# 隐患 1：未匹配路由直接取原始 scope['path']，扫目录即爆无限 label 序列\n"
            "path = scope.get('path', '/')\n"
            "# 隐患 2：GROUP BY status 没加 where 过滤，百万 SUCCEEDED 历史行也被分组扫描且写入未声明状态会 KeyError"
        ),
        "good_code": (
            "if route_path is None and status_code == 404:\n"
            "    return '/__unmatched__'\n"
            "templated = _PATH_ID_RE.sub('/{id}', str(route_path or scope.get('path') or '/'))[:120]\n"
            "# 队列刷新只扫受控状态 + 本地 dict 暂存完备再同步发布 Gauge\n"
            "select(ScoringStep.status, func.count()).where(ScoringStep.status.in_(allowed)).group_by(ScoringStep.status)"
        ),
        "why_it_matters": (
            "从根源扼杀了恶意 404/短码 URL 爆破导致 Prometheus OOM 的高危隐患，并使公开版容器构建一次性通过。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：低基数 HTTP 路径归一与 404 折叠",
            "file_path": "server/app/ai/telemetry/metrics.py",
            "line_range": "L17-L28",
            "context_note": "正则覆盖自增整数 ID、标准 UUID、12+ hex、以及 `EX-xxxx`/`IM-xxxx` 短码路由段。",
            "code": (
                "_PATH_ID_RE = re.compile(\n"
                "    r'/(?:\\d+|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'\n"
                "    r'|[0-9a-fA-F]{12,}|[A-Z]{1,8}-[A-Za-z0-9]{4,})(?=/|$)'\n"
                ")\n"
                "def normalize_http_path(scope: Mapping[str, Any], status_code: int | None = None) -> str:\n"
                "    route = scope.get('route')\n"
                "    route_path = getattr(route, 'path', None) if route is not None else None\n"
                "    if route_path is None and status_code == 404:\n"
                "        return '/__unmatched__'\n"
                "    raw = str(route_path or scope.get('path') or '/')\n"
                "    templated = _PATH_ID_RE.sub('/{id}', raw)\n"
                "    return templated[:120]"
            ),
            "annotations": [
                ("L17-L19", "锚定前缀斜杠 `/` 与尾界零宽断言 `(?=/|$)` 只替换整段路径参数，绝不误伤普通英文单词或前缀版本号（如 `/api/v1`）。"),
                ("L99-L100", "任何未命中 FastAPI 路由的 404 请求一律坍缩成一个固定标签 `/__unmatched__`，免疫漏洞扫描器爆内存。"),
            ],
        },
        {
            "step_title": "步 2：受限状态快照汇总与 FastAPI/Public 双挂载",
            "file_path": "server/app/ai/telemetry/metrics.py",
            "line_range": "L1-L30",
            "context_note": "每次 scrape 最多受限等待 1 秒锁超时；若 PG 正忙安全跳过并保主应用健康探针不受连坐。",
            "code": (
                "@router.get('/metrics', include_in_schema=False, dependencies=[Depends(require_local_owner)])\n"
                "async def prometheus_metrics(session: AsyncSession = Depends(get_session)) -> Response:\n"
                "    payload, content_type = await render_prometheus_metrics(session)\n"
                "    return Response(\n"
                "        content=payload,\n"
                "        media_type=content_type,\n"
                "        headers={'Cache-Control': 'no-store'},\n"
                "    )"
            ),
            "annotations": [
                ("api/metrics.py:14", "路由装饰器通过 `dependencies=[Depends(require_local_owner)]` 复用平台最高级别 Owner Token 校验，未授权直接拒绝。"),
                ("api/metrics.py:16-20", "`render_prometheus_metrics(session)`（`ai/telemetry/metrics.py:252-255`）调用 `refresh_queue_metrics` 刷新队列深度与最老等待年龄后即时渲染返回，附 `Cache-Control: no-store` 防缓存。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "除了单请求的 Trace 树，线上运维还需要宏观水位看板，所以我也用标准 prometheus-client 接入了 `/metrics` 端点，"
            "暴露 HTTP 请求分布、大模型各厂商延迟和缓存节省金额，以及三条后台任务队列的积压深度与最老滞留时长，同时特意上了标签基数防爆、短锁保护和公开镜像白名单校验。"
        ),
        "chains": [
            {
                "topic": "Prometheus 标签基数治理与多进程考虑",
                "q1": "暴露 HTTP 请求耗时和路径标签时，最容易把线上 Prometheus 打挂的坑是什么？你们怎么挡的？",
                "intent1": "考察一线线上可观测运维经验，即 High-Cardinality 控制。",
                "a1": (
                    "最经典就是直接拿请求 Path 当 label：一来带数字 ID、UUID、短码就会撑出百万级序列，二来外网扫描器随便刷几个不存在的路径，所有 404 都会作为独立路径进内存。"
                    "我们在 `normalize_http_path` 里优先取 FastAPI 匹配好的路由模板，同时用正则把数字/UUID/hex/短码全坍缩为 `/{id}`，并针对 `route is None and status == 404` 统统折叠到 `/__unmatched__`，保证路径标签基数严格收敛在一百以内。"
                ),
                "q2": "如果在多 worker 进程架构下部署，单一进程的 `prometheus_client` Counter 会有什么限制？",
                "intent2": "考察诚实的架构拓展边界与多进程演进方案。",
                "a2": (
                    "单进程内存 Counter 确实只反映当前 API 实例收到并处理的 HTTP 和网关请求，独立背景进程 `project_worker` 的 LLM 指标不会自然出现在 API 内存里。"
                    "为此我们在数据库侧把队列深度和滞留年龄做成实查 PostgreSQL 的 Gauge，同时把独立 Worker 进程的 LLM 计数、耗时、TTFT 和费用通过持久化汇总表实时聚合到 `/metrics` 的专属 `worker_llm_*` 指标里，并严格校验不与 Web Counter 重复统计；多副本 API 则可配合 ServiceMonitor 按实例采集后 PromQL `sum` 聚合。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "原 G2 仅汇总 API 单进程内存 Counter；第 8 波 G11 已通过共享 PostgreSQL 跨进程聚合打通独立 Worker 进程的 7 项 `interviewbuddy_worker_llm_*` 指标（实测双 OS 进程验证非零且 0 重复计数，见 `docs/benchmarks/g11-multiprocess-metrics-20261207.json`），同时将 `/metrics` 鉴权升级为 `require_developer_or_owner` 并验过完整 8 态吊销矩阵。",
        "公开环境虽然已开放 `/metrics` 并接入白名单测试，实际抓取仍需要运维配置正确的 Owner 或未吊销 Developer 凭证（刻意不开放匿名与普通用户抓取）。",
    ],
}

SPECS_TRACK_4C = [K3_SPEC, G2_SPEC]
