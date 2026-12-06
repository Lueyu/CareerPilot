# -*- coding: utf-8 -*-
"""Wave 4 Track 4-A tutorials: C3 (Prefix & Grading Cache) and E4 (Parallel Gather & Sync Fast-Path)."""
from __future__ import annotations

C3_SPEC = {
    "id": "C3",
    "chapter": "4-A · 成本治理与首字延迟优化（C3 → E4）",
    "priority": "P1",
    "tier": "deep",
    "meta_note": "PR #117 (e538850) + C10 真模型实测 · qwen4-max 94.16% / deepseek-v4-flash 67.37% · Grading Cache 2,757x 加速",
    "title": "Prompt 前缀缓存与确定性批改缓存：不改模型也能砍掉一半耗时与费用",
    "summary": (
        "把可变上下文后置、稳定系统前缀与工具定义锚定在前缀位置，按厂商方言精确投放 Anthropic "
        "`cache_control: ephemeral` 与 OpenAI `prompt_cache_key`，配合 PostgreSQL `assessment_judge_cache` "
        "对相同「题目+作答+Rubric+模型指纹+Prompt版本」实现 0 模型调用复用；旧版合成夹具报告（`85.69%`）已归档，"
        "真公网 API 实测（`c10-prefix-cache-live-20261207.json`）：`qwen4-max` 热轮次 `cached_tokens` 命中 `94.16%`（总费用 `-49.09%`），"
        "`deepseek-v4-flash` 命中 `67.37%`（总费用 `-53.11%`），隔离 PG16 评分缓存 `5/5 (100%)` 零漂移复现（`20,349ms → 7.38ms`，`2,757x` 加速）。"
    ),
    "pain_scene": {
        "scenario": (
            "多轮辅导对话第 2、3 轮明明只新增了用户一句话，前面的 System Prompt、工具 Schema 和早期对话几乎一字未改，"
            "但每次请求都在重新全价计算上千个 Prompt Token；同时在模拟评测、重跑回归或重复提交同一份答卷时，"
            "系统反复向外部 Judge API 发起完全相同的昂贵评分请求。"
        ),
        "root_cause": (
            "① System Prompt 若夹杂动态时间戳、易变记忆或随机顺序工具，会破坏 LLM 推理引擎的 KV-Cache 前缀匹配；"
            "不同供应商缓存字段各异，盲传会遭严格网关 HTTP 400 拒绝。② `AgentMetric` 缺少 `cached_tokens` / "
            "`cache_savings_cny` 字段导致缓存省钱无账可查；评分链路也缺少按题目/作答/Rubric/模型五元组索引的确定性缓存表。"
        ),
        "map_position": (
            "`server/app/domains/study/chat/orchestrator.py`（消息组装顺序与 prefix key）→ "
            "`server/app/ai/llm/dialect.py`（Anthropic/OpenAI 缓存字段方言适配）→ "
            "`server/app/ai/llm/adapter/client.py` & `ai/llm/billing/`（`cached_tokens` 折价计费）→ "
            "`server/app/domains/assessment/grading/cache.py` & `domains/assessment/worker/`（确定性评分缓存）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 250" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C3 前缀缓存与评分缓存双层节流架构">
  <rect x="8" y="8" width="864" height="234" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="26" y="26" width="405" height="198" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="228" y="52" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">第一层：LLM 推理前缀缓存（KV-Cache Reuse）</text>
  <rect x="44" y="68" width="175" height="58" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="131" y="92" text-anchor="middle" fill="#152238" font-size="12" font-weight="bold">1. 稳定前缀锚点</text>
  <text x="131" y="112" text-anchor="middle" fill="#475569" font-size="11">System SHA-256 恒定 = 1</text>
  <rect x="237" y="68" width="175" height="58" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="324" y="92" text-anchor="middle" fill="#152238" font-size="12" font-weight="bold">2. 方言按能力投放</text>
  <text x="324" y="112" text-anchor="middle" fill="#475569" font-size="11">Anthropic ephemeral / OpenAI key</text>
  <rect x="44" y="142" width="368" height="64" rx="8" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="228" y="168" text-anchor="middle" fill="#065f46" font-size="12.5" font-weight="bold">真 API 实测命中：qwen4-max 94.16% / deepseek 67.37%</text>
  <text x="228" y="190" text-anchor="middle" fill="#0f6251" font-size="11.5">总费用降 49%–53%，反例易变前缀命中 0.00%</text>

  <rect x="449" y="26" width="405" height="198" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="651" y="52" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">第二层：确定性批改缓存（Grading Cache）</text>
  <rect x="467" y="68" width="175" height="58" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="554" y="92" text-anchor="middle" fill="#152238" font-size="12" font-weight="bold">四元组 + 版本哈希键</text>
  <text x="554" y="112" text-anchor="middle" fill="#475569" font-size="11">题/答/Rubric/Model/Prompt/Lang</text>
  <rect x="660" y="68" width="175" height="58" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="747" y="92" text-anchor="middle" fill="#152238" font-size="12" font-weight="bold">命中后 Rehydrate 校验</text>
  <text x="747" y="112" text-anchor="middle" fill="#475569" font-size="11">重绑 answer_revision_id + 引用重验</text>
  <rect x="467" y="142" width="368" height="64" rx="8" fill="#fff1f2" stroke="#fda4af"/>
  <text x="651" y="168" text-anchor="middle" fill="#881337" font-size="12.5" font-weight="bold">真 PG16 批改缓存 5/5 (100%) 零漂移复用</text>
  <text x="651" y="190" text-anchor="middle" fill="#be123c" font-size="11.5">耗时 20,349ms → 7.38ms (2,757x)；repair 轮强制 bypass</text>
</svg>""",
        "diagram_caption": "图 C3-1：大模型 KV-Cache 前缀复用与评分表缓存的双层成本与延迟治理链路",
        "jargon": [
            ("Prefix KV-Cache（前缀键值缓存）", "Transformer 解码前会为每个 token 计算 Key/Value 张量；只要连续前缀字节级一致，第 N 轮直接复用前面算好的 KV 状态，跳过大部分 Prefill 计算。"),
            ("Dialect Ephemeral Marker（方言缓存断点）", "Anthropic 网关要求显式在 tool/system block 上挂 `{\"type\": \"ephemeral\"}`；OpenAI 仅官方端点支持 `prompt_cache_key`，中转站盲发会报错。"),
            ("Rehydrate（缓存回填重验）", "命中缓存 JSON 后不盲信直接用，而是重绑当前提交的 `answer_revision_id` 并重跑严格 `validate_judgement` 校验，确保安全与版本一致。"),
            ("cached_input_price_ratio", "各家模型对缓存命中 token 的折扣倍率（如 0.5x/0.1x），用于按真实账单公式计算 `cache_savings_cny`。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "前缀缓存就像快递分拣中心预先写好固定发件底单模板，新寄件只需填最后一行收件人；"
            "而评分缓存就像把每份已经过了资深阅卷老师复核的满分/扣分卡编号归档，遇到一模一样题干与答案的答卷直接调档。"
        ),
        "core_mechanism": [
            "将静态 System Prompt 与 Tool 定义固定在消息数组最前部（实测多轮对话中 System SHA-256 唯一值数量严格为 `1`），动态日期/记忆/当前证据拼在后面。",
            "在 `ProviderDialect` 层按供应商能力注入缓存控制：`AnthropicDialect` 最多贴 4 个 `ephemeral` 断点（最后一条 Tool + 首段 System + 倒数第 2 条历史消息）；`OpenAIDialect` 仅当 URL 命中官方域或显式 `supports_prompt_cache_key=True` 时下发 `prompt_cache_key`。",
            "账务与可观测闭环：`llm.py` 与 `ai/llm/billing/` 拆出 `cached_tokens` 单独计价并落入 `agent_metrics` 新增 4 列（`cached_tokens`, `cache_creation_tokens`, `cache_hit_rate`, `cache_savings_cny`）。",
            "评分缓存安全边界：`assessment_judge_cache` 以 SHA-256 键锁定题目版本、作答哈希、Rubric 版本、模型指纹、`judge_version`、`prompt_version` 和语言；一旦处于 `repair` 修复重评或影子校准显式禁用缓存，立刻 bypass；命中后重跑 `validate_judgement` 再返回且计 `model_calls = 0`。",
        ],
        "alternatives": [
            (
                "全局统一往 OpenAI payload 里塞 `cache_control` / `prompt_cache_key`",
                "严格 OpenAI 兼容网关配了 `extra=\"forbid\"`，遇到未知字段直接返回 HTTP 400 导致整条链路中断。",
                "在 `ai/llm/dialect.py` 按方言 + hostname 白名单/显式开关按需注入，零 400 兼容性风险。",
            ),
            (
                "用 Redis 内存缓存在线评分结果",
                "重启丢失、缺乏持久审计计数（`hit_count`/`last_hit_at`），还额外引入运维单点。",
                "直接复用 PostgreSQL `assessment_judge_cache` 唯一键与 `ON CONFLICT DO NOTHING` 幂等落库，重跑与离线回放均可用。",
            ),
            (
                "仅按 `(question_id, answer_text)` 建评分缓存键",
                "当管理员升级了评分 Prompt 或更换了 Judge 模型版本时，旧缓存会张冠李戴返回过期分数。",
                "将 `model_fingerprint`、`rubric_version`、`judge_version`、`prompt_version`、`language` 全量纳入 SHA-256 哈希键，版本一变自动穿透重评。",
            ),
        ],
    },
    "bug_diff": {
        "title": "批改环节无条件调模型 vs 严格哈希检索 + Rehydrate 零调用复用",
        "bad_code": (
            "# 旧逻辑：即使题目、Rubric、作答文本与模型指纹完全一致，仍每次发起外部 LLM 请求\n"
            "result = await judge_frozen_answer(\n"
            "    AgentAdapter(), question_id=..., text=text, llm_config=cfg\n"
            ")"
        ),
        "good_code": (
            "# 现行逻辑：仅非 repair 模式查缓存；命中后 rehydrate 重绑 answer_revision_id 并重验\n"
            "if use_cache and not repair:\n"
            "    cached = await lookup_cached_judgement(\n"
            "        question_id=payload['question_id'], answer_revision_id=payload['answer_revision_id'],\n"
            "        title=payload['title'], qtype=qtype, rubric=payload['rubric'],\n"
            "        text=submitted.get('text_answer') or '', cfg=cfg, language=lang, question_version=qv,\n"
            "    )\n"
            "    if cached is not None:\n"
            "        return _validate_project_result(cached, payload)  # usage.model_calls == 0"
        ),
        "why_it_matters": (
            "既在相同提交重评/回归测试时跳过外部模型调用（真实 PG16 实测 5/5 命中、耗时从 20,349ms 压到 7.38ms、0.0% 分值漂移），又绝不在模型/Prompt/Rubric 变更时返回脏分值。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：Anthropic 与 OpenAI 方言安全注入前缀缓存控制",
            "file_path": "server/app/ai/llm/dialect.py",
            "line_range": "L148-L154",
            "context_note": "只在确定兼容的端点上启用对应语法，确保不因扩展字段把请求打挂。",
            "code": (
                "def _apply_prefix_cache_options(\n"
                "    self, payload: dict[str, Any], *, cfg: Mapping[str, Any], prompt_cache_key: str | None = None,\n"
                ") -> dict[str, Any]:\n"
                "    if isinstance(payload.get('tools'), list) and payload['tools']:\n"
                "        last_tool = dict(payload['tools'][-1])\n"
                "        last_tool['cache_control'] = {'type': 'ephemeral'}\n"
                "    if new_msgs and new_msgs[0].get('role') == 'system' and isinstance(new_msgs[0].get('content'), str):\n"
                "        new_msgs[0]['content'] = [\n"
                "            {'type': 'text', 'text': new_msgs[0]['content'], 'cache_control': {'type': 'ephemeral'}}\n"
                "        ]\n"
                "    if len(new_msgs) >= 3 and isinstance(new_msgs[-2].get('content'), str):\n"
                "        target = dict(new_msgs[-2])\n"
                "        target['content'] = [{'type': 'text', 'text': target['content'], 'cache_control': {'type': 'ephemeral'}}]"
            ),
            "annotations": [
                ("L183-L202", "`OpenAIDialect` 先判断官方域（`api.openai.com` / `.openai.azure.com`）或 `supports_prompt_cache_key`，再写入前 64 字符的 `prompt_cache_key`。"),
                ("L330-L332", "`AnthropicDialect` 第一断点贴在最后一个 Tool Schema 上，锁住庞大的工具 JSON。"),
                ("L339-L341", "第二断点贴在 System 消息块，锁住系统人设与规则。"),
                ("L348-L351", "第三断点贴在倒数第二条历史消息上，让多轮追加对话时前面全部历史继续命中缓存。"),
            ],
        },
        {
            "step_title": "步 2：PostgreSQL 确定性评分缓存查表与 Rehydrate 重验",
            "file_path": "server/app/domains/assessment/grading/cache.py",
            "line_range": "L164-L199",
            "context_note": "缓存表命中后会重绑本次答卷的 `answer_revision_id` 并重跑 `validate_judgement` 校验。",
            "code": (
                "row = (await db.execute(\n"
                "    select(AssessmentJudgeCache).where(AssessmentJudgeCache.cache_key == key_info['cache_key'])\n"
                ")).scalar_one_or_none()\n"
                "if row is None:\n"
                "    return None\n"
                "validated = _rehydrate_judgement(\n"
                "    row.result_json, cached_raw, rubric=validate_rubric(rubric),\n"
                "    text=text, question_id=question_id, answer_revision_id=answer_revision_id,\n"
                ")\n"
                "return {\n"
                "    **validated,\n"
                "    'usage': {'model_calls': 0, 'prompt_tokens': 0, 'completion_tokens': 0, 'cached_tokens': 0},\n"
                "    'request_meta': {'request_started': False, 'grading_cache_hit': True},\n"
                "}"
            ),
            "annotations": [
                ("L138-L147", "`build_grading_cache_key` 汇总题目、标题、Rubric、作答文本、模型指纹、Judge/Prompt 版本与语言生成 SHA-256 唯一键。"),
                ("L162-L169", "`_rehydrate_judgement` 重绑新 `answer_revision_id` 后重新执行严格输出结构与原文引用校验，防止脏缓存过关。"),
                ("L170-L178", "原子递增 `hit_count` 并更新 `last_hit_at`，为成本分析提供真实统计。"),
                ("L193-L213", "明确标记 `model_calls: 0` 与 `request_started: False`，外部计费器零扣费。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "我在做多轮 AI 面试辅导和批改系统时，专门做过两层计算节省：在线对话靠前缀锚点与方言适配器把首字与 Prefill 成本打下来，"
            "离线/重复批改靠版本化 PostgreSQL 缓存表做到零外部调用复用。我们在真实云端模型上做过零 Mock 的配对实测：固定稳定前缀后，热轮次缓存命中率在两家主流模型上分别达到 94.16% 和 67.37%，总调用成本下降 49% 到 53%（而反例里在前缀混入动态时间戳时命中率直接归零）；"
            "重复批改表命中率 5/5、零分值漂移，平均耗时从 20.3 秒降到 7.38 毫秒。"
        ),
        "chains": [
            {
                "topic": "Prefix Caching 命中率为什么常不达预期",
                "q1": "很多团队说接了 Prompt Caching 但命中率几乎为 0，你们是怎么确保稳定命中的？",
                "intent1": "考察是否真正理解 KV-Cache 对前缀连续字节一致性与 Provider 协议差异的要求。",
                "a1": (
                    "核心有三条：① 在对话组装层把 System Prompt 和 Tool Schema 永远固定在数组头部，实测多轮请求下来 System SHA-256 自始至终只有 1 个唯一哈希，"
                    "绝对不把当前时间、召回片段或用户实时提问插在前面；② 旧工具观察结果做尾部摘要时绝不动前面已发消息；③ 在 Dialect 层分厂商精确投放，"
                    "Anthropic 挂 ephemeral 断点，OpenAI 只对支持的域名传 prompt_cache_key。"
                ),
                "q2": "命中之后费用和报表怎么算？如果中转网关不支持这个字段直接报错怎么办？",
                "intent2": "考察计费精准度（防按全价错算省钱）及异构网关容错能力。",
                "a2": (
                    "首先我们绝不盲传 `prompt_cache_key`：只有 hostname 是官方 OpenAI/Azure 或管理员显式配了 `supports_prompt_cache_key=True` 才附带，"
                    "避免严格校验网关报 HTTP 400。计费层面在结算管道里拆出 `cached_tokens`，乘以各 Dialect 定义的 `cached_input_price_ratio` 折价计入花费，并把差额记进 `cache_savings_cny`。"
                ),
            },
            {
                "topic": "确定性评分缓存的版本隔离与安全性",
                "q1": "答案评分加了数据库缓存，万一改了 Rubric 权重或者升级了 Judge 模型，会不会返回旧分数？",
                "intent1": "考察缓存失效设计（Cache Invalidation）和版本指纹绑定。",
                "a1": (
                    "我们在 `assessment_judge_cache` 的哈希键里绑了完整版本快照：不仅哈希题目和作答文本，还把 `rubric_version`、`model_fingerprint`、`judge_version`、"
                    "`prompt_version` 和输出语言一起做 SHA-256。任何一个因子变化都会自动算成新键穿透缓存，不需要人工清表。另外像格式修复重试（`repair` 轮）和影子对比校准默认强制 bypass 缓存。"
                ),
                "q2": "不同次提交如果内容刚好一样，ID 和原文引用校验怎么处理才不会串数据？",
                "intent2": "深挖多租户/多版本数据隔离和输出校验闭环。",
                "a2": (
                    "缓存里只放脱敏后的评分结果和 `raw_response`，取出时会经过 `_rehydrate_judgement`：把本次答卷最新的 `question_id` 和 `answer_revision_id` 重绑上去，"
                    "并且重新过一遍 `validate_judgement`（包含原文引用存在性校验），只有严格通过才返回，否则视为缓存未命中直接走模型重评。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "早期 v1 报告（`archive_v1_synthetic/e4-ttft-prefix-cache-20261203.json`）中的 `85.69%` 属于本地合成夹具验证，已归档下线；当前全部数字取自零 Mock 真上游 API 实测回执 `docs/benchmarks/c10-prefix-cache-live-20261207.json`（`synthetic_transport: false`）。",
        "公网多云端点的实际缓存命中时长受各厂商 5–10 分钟 KV-Cache TTL 驱逐窗口与最小前缀 token 阈值（如 1,024 tokens）约束，超短对话不会触发前缀缓存。",
        "`assessment_judge_cache` 命中仅针对文本与结构维度完全一致的作答；用户只要改动任意标点导致 `answer_sha256` 变化即触发重新评分，不做语义近似模糊命中以免破坏评分严谨性。",
        "部分第三方 OpenAI-compatible 代理不回传 `prompt_tokens_details.cached_tokens`，此时指标稳妥记为 `0`（不虚构省钱数额）。",
    ],
}

E4_SPEC = {
    "id": "E4",
    "chapter": "4-A · 成本治理与首字延迟优化（C3 → E4）",
    "priority": "P1",
    "tier": "deep",
    "meta_note": "PR #119 (d8adcbd) + E6 真千块级 PG16 实测 · 0 sleep · 并行隐藏 project/memory 仅 0.07ms 额外开销",
    "title": "TTFT 首字延迟拆解攻坚：独立只读子会话并发取证 + 真千块级负载瓶颈解剖",
    "summary": (
        "用独立只读数据库子会话把原先串行在单会话上的知识库、项目证据与用户记忆取证改为 `asyncio.gather` 并发执行，"
        "同时用单次紧凑 SQL 聚合指纹 + LRU 缓存让未变更工作区的增量同步跳过全量表扫描；"
        "旧版含人工 sleep 的合成报告（`187.38ms`/`2.70x`）已归档，真千块级 PG16（215 篇 / 2,083 子块 512d HNSW）+ 真流式 LLM 配对 A/B（`e6-ttft-live-20261207.json`，`synthetic_sleep_ms: 0`）实测："
        "并发取证把 `project (15.29ms)` 与 `memory (25.75ms)` 完整隐藏进最慢分支 `knowledge (2386.93ms)`（仅 `0.07ms` 调度开销，gather P50 `2592.30ms → 2387.00ms`），"
        "端到端 TTFT P50 `3481.68ms → 3260.01ms`（`-221.67ms`），并诚实暴露真正主瓶颈在本地 CPU ONNX 精排（`~2.4s`）与上游 LLM 首字耗时（`~0.75–0.93s`）。"
    ),
    "pain_scene": {
        "scenario": (
            "用户在聊天窗口按下回车后，后端还没开始流式输出一个字，光前置准备上下文阶段就在慢吞吞耗时："
            "① 项目代码证据检索、个人记忆召回、最新 JD 读取明明互不依赖，却被迫排队串行执行；"
            "② 每次进 `retrieve_library_hybrid`，都要全表扫描 `SearchChunk` 和题库计算一轮同步，明明用户题库一字没改！"
        ),
        "root_cause": (
            "SQLAlchemy `AsyncSession` 绑定单一异步连接与事务状态，同一个 `session` 绝不能传进多个并发协程（会直接触发并发使用同一个连接的运行时异常）；"
            "同时旧 `sync_workspace_library_chunks` 缺乏轻量级库状态指纹校验，热路径每次都要做多表加载和全行对比。"
        ),
        "map_position": (
            "`POST /study/sessions/{id}/messages` → `study_chat._gather_sources`（`server/app/domains/study/chat/orchestrator.py`）→ "
            "并行拉取 `collect_project_evidence` + `build_memory_context` + `JdSource`；其中 `hybrid_rag.sync_workspace_library_chunks` "
            "（`server/app/ai/rag/pipeline.py`）先查 `_workspace_sync_fingerprint`。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 245" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="E4 串行改并发取证与指纹快路径对比">
  <rect x="8" y="8" width="864" height="229" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="26" y="24" width="828" height="86" rx="12" fill="#fff1f2" stroke="#fda4af"/>
  <text x="44" y="48" fill="#881337" font-size="13" font-weight="bold">改造前 · 单 AsyncSession 迫使三路串行排队（gather P50 2592.30ms · 端到端 TTFT 3481.68ms）</text>
  <rect x="44" y="60" width="230" height="36" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="159" y="83" text-anchor="middle" fill="#152238" font-size="12">1. 查用户记忆 HNSW (~25.8ms)</text>
  <rect x="294" y="60" width="250" height="36" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="419" y="83" text-anchor="middle" fill="#152238" font-size="12">2. 查项目代码证据 (~15.3ms)</text>
  <rect x="564" y="60" width="240" height="36" rx="8" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="684" y="83" text-anchor="middle" fill="#152238" font-size="12">3. 查 2,083 子块 RAG (~2387ms)</text>

  <rect x="26" y="124" width="828" height="98" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="44" y="148" fill="#065f46" font-size="13" font-weight="bold">改造后 · 独立只读子会话并发 gather（P50 2387.00ms，0.07ms 开销）· 端到端 TTFT 3260.01ms（-221.67ms）</text>
  <rect x="44" y="160" width="245" height="46" rx="8" fill="#ffffff" stroke="#6ee7b7"/>
  <text x="166" y="180" text-anchor="middle" fill="#065f46" font-size="12" font-weight="bold">子会话 A: memory + 指纹</text>
  <text x="166" y="197" text-anchor="middle" fill="#475569" font-size="11">独立只读连接 · 无锁并行</text>
  <rect x="307" y="160" width="255" height="46" rx="8" fill="#ffffff" stroke="#6ee7b7"/>
  <text x="434" y="180" text-anchor="middle" fill="#065f46" font-size="12" font-weight="bold">子会话 B: collect_project_evidence</text>
  <text x="434" y="197" text-anchor="middle" fill="#475569" font-size="11">与 A/C 同时执行取最慢枝</text>
  <rect x="580" y="160" width="255" height="46" rx="8" fill="#ffffff" stroke="#6ee7b7"/>
  <text x="707" y="180" text-anchor="middle" fill="#065f46" font-size="12" font-weight="bold">子会话 C: JdSource + LRU cache</text>
  <text x="707" y="197" text-anchor="middle" fill="#475569" font-size="11">未变更直接 fast_path=True</text>
</svg>""",
        "diagram_caption": "图 E4-1：_gather_sources 独立只读子会话并发扇出与 Hybrid RAG 指纹快速路",
        "jargon": [
            ("TTFT（Time To First Token）", "用户发完消息到前端屏幕吐出第一个可见汉字的耗时，包含前置取证延迟 + 模型自身 Prefill 首字耗时。"),
            ("AsyncSession Concurrency Trap", "异步 SQLAlchemy 会话内部持有单根数据库连接，多个 `asyncio.gather` 任务共用同一 `session` 会直接抛状态冲突异常。"),
            ("_SYNC_FINGERPRINT_CACHE", "按 `(engine_url, workspace_id, has_pgvector)` 索引的有界 LRU 缓存（上限 512），存放上次完整同步时四张源表与切片表的 `hashtext` 聚合元组。"),
            ("Paired A/B Benchmark", "在同一批固定工作区数据下，分别关闭/开启 `parallel_gather` 与指纹快路径连跑 20+ 轮，测量 p50/p95/mean 消除环境噪音。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "以前点菜是让同一个服务员按顺序去跑后厨、冷菜间和仓库取三样食材；"
            "现在直接安排三个只负责取货的专员同时出发，仓库门口还贴了「今日未进货」封条——封条没动直接空手挥手确认，免得进屋盘点半天。"
        ),
        "core_mechanism": [
            "`_readonly_gather_session(session, force_independent=use_parallel)` 按需从同绑定 `session.bind` 派生轻量独立只读 `AsyncSession`（并在测试单连接回滚事务场景安全回退，兼顾单测与真实独立 PG 引擎并发）。",
            "`_gather_sources` 用 `_timed_branch` 为 `memory`、`project`、`jd` 三路记录独立毫秒耗时进 `trace['latency']`，并在 2 路以上时通过 `asyncio.gather` 并发执行，总前耗时收敛至最慢单路而非三路之和。",
            "`_workspace_sync_fingerprint` 在同一数据库嵌套事务内发出一条单往返聚合 SQL（`Question`、`Skill`、`ImportSession`、`StudyNoteVersion` 与 `SearchChunk` 各自 COUNT + `hashtext` 求和）。",
            "一旦指纹命中 LRU 缓存，立即返回 `fast_path: True`，省去全量拉取文档、计算 `content_sha256` 与对比行列表的多次 DB 往返。",
        ],
        "alternatives": [
            (
                "全局用后台定时任务异步重建 `SearchChunk`，检索时完全不做同步检查",
                "用户刚上传完面经或修改笔记，立刻在聊天里提问就会搜不到最新内容（写后读不一致）。",
                "单条轻指纹 + LRU：未改数据 1 次轻量指纹查询跳过全量扫描；一旦发现任意哈希或行数变化立即当场增量补齐切片，兼具强一致与快速度。",
            ),
            (
                "为了强行并发直接把父级 `AsyncSession` 传进 `asyncio.gather`",
                "asyncpg 单连接不支持同一时刻交错执行多个查询，高并发下立刻报错 `cannot perform operation: another operation is in progress`。",
                "每路并发分支各自通过独立子会话申请隔离连接池连接，并在只读上下文用后即关，互不干扰。",
            ),
            (
                "全量缓存所有 `SearchChunk` 查询结果本身",
                "提问千变万化且携带不同 `skill_ids` 与权重排序，命中率极低且极易返回跨工作区陈旧碎片。",
                "只缓存工作区级别的「源表-切片表同步指纹」状态，既安全又让每一次检索省下同步扫描阶段。",
            ),
        ],
    },
    "bug_diff": {
        "title": "单连接顺序阻塞拉取 vs 独立只读子会话 asyncio.gather 并发 + 指纹跳过",
        "bad_code": (
            "# 旧写法：共用同一 session 逐个 await，总延迟 = memory + project + jd\n"
            "memories = await build_memory_context(session, ws_id, ...)\n"
            "project_ev = await collect_project_evidence(session, ws_id, ...)\n"
            "jd_row = await session.scalar(select(JdSource)...)"
        ),
        "good_code": (
            "# 现行写法：派生独立 AsyncSession + asyncio.gather 并发拉取 + 分支打点\n"
            "tasks = {'memory': _timed_branch('memory', _fetch_memory())}\n"
            "if need_project_fetch:\n"
            "    tasks['project'] = _timed_branch('project', _fetch_project())\n"
            "if need_jd_fetch:\n"
            "    tasks['jd'] = _timed_branch('jd', _fetch_jd())\n"
            "raw_results = await asyncio.gather(*(tasks[k] for k in keys))"
        ),
        "why_it_matters": (
            "在零人工 sleep 的真实 2,083 子块 PostgreSQL 16 + 真流式模型 AB/BA 配对实测中，独立只读子会话并发把 project（15.29ms）与 memory（25.75ms）完整藏进最慢分支 knowledge（2386.93ms），仅引入 0.07ms 调度开销且 0 次读时写库，端到端 TTFT P50 净降 221.67ms，同时彻底避免共用 AsyncSession 的连接竞态崩溃。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：_gather_sources 独立子会话并发扇出与逐枝计时",
            "file_path": "server/app/domains/study/chat/turn_loader.py",
            "line_range": "L288-L334",
            "context_note": "只有单分支需要拉取时直接 await 省去 gather 调度开销；2+ 分支才派发并行任务。",
            "code": (
                "async def _fetch_project():\n"
                "    async with _readonly_gather_session(session, force_independent=use_parallel) as sub:\n"
                "        return await asyncio.wait_for(\n"
                "            collect_project_evidence(sub, row.workspace_id, skill_ids, project_id, subject),\n"
                "            timeout=min(PROJECT_EVIDENCE_TIMEOUT_SECONDS, timeout),\n"
                "        )\n"
                "tasks = {'memory': _timed_branch('memory', _fetch_memory())}\n"
                "if need_project_fetch:\n"
                "    tasks['project'] = _timed_branch('project', _fetch_project())\n"
                "if need_jd_fetch:\n"
                "    tasks['jd'] = _timed_branch('jd', _fetch_jd())\n"
                "if len(keys) == 1:\n"
                "    results = {keys[0]: await tasks[keys[0]]}\n"
                "else:\n"
                "    raw_results = await asyncio.gather(*(tasks[k] for k in keys))\n"
                "    results = dict(zip(keys, raw_results))"
            ),
            "annotations": [
                ("L289, L296, L306", "三条 `_fetch_*` 均通过 `_readonly_gather_session` 取独立只读子连接。"),
                ("L290-L293", "高延迟倾向的项目取证额外套了 `asyncio.wait_for` 超时护栏，防止拖死整条首字响应链路。"),
                ("L316-L321", "`_timed_branch` 自动写入 `branch_timings`，让慢在哪一路直接上 Trace 面板。"),
                ("L330-L334", "单枝直等、多枝 `asyncio.gather` 并行，零多余任务创建成本。"),
            ],
        },
        {
            "step_title": "步 2：Hybrid RAG 工作区级单 SQL 聚合指纹快速跳过",
            "file_path": "server/app/ai/rag/indexer.py",
            "line_range": "L285-L289",
            "context_note": "先用 1 条含标量子查询的轻SQL算出全库源表+切片表状态指纹，命中即跳过增量扫描。",
            "code": (
                "cache_key = (str(getattr(engine_bind, 'url', 'default')), int(workspace_id), bool(has_pgvector))\n"
                "fp = await _workspace_sync_fingerprint(session, workspace_id)\n"
                "if fp is not None:\n"
                "    cached = _SYNC_FINGERPRINT_CACHE.get(cache_key)\n"
                "    if cached is not None and cached[0] == fp:\n"
                "        _SYNC_FINGERPRINT_CACHE.move_to_end(cache_key)\n"
                "        return {'synced': 0, 'skipped': cached[1], 'deleted': 0, 'fast_path': True}"
            ),
            "annotations": [
                ("L291-L386", "`_workspace_sync_fingerprint` 在 `begin_nested()` 内计算 `Question`/`Skill`/`ImportSession`/`StudyNote`/`SearchChunk` 的行数与 `hashtext` 聚合元组，异常则回退安全全量比对。"),
                ("L399", "缓存键带引擎 URL、工作区 ID 与 `pgvector` 状态，彻底隔离测试库/多实例/多工作区。"),
                ("L402-L405", "指纹完全吻合直接 LRU `move_to_end` 并返回 `fast_path: True`，读路径严格跳过全量增量表扫描与 DB 写入。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "我在优化 AI 助手首字延迟时没有只盯着模型侧流式输出，而是先给后端取证前置链路打了精确分枝耗时，"
            "把知识库检索、项目代码取证、用户记忆召回改成独立只读子会话 `asyncio.gather` 并发执行，并把索引写入彻底解耦到后台 Worker 消除读路径写库。"
            "在真实 2,000+ 子块 PostgreSQL 16 和真实公网流式模型上做零假睡 AB/BA 配对实测：并发扇出把项目取证和记忆召回完全藏进了最慢的知识库精排分支里（仅 0.07ms 调度开销），端到端首字延迟 P50 净降约 222ms；"
            "同时分枝打点也诚实定位出真正的下一阶段主瓶颈在本地 CPU ONNX Cross-Encoder 精排（约 2.4 秒）和上游模型网络首字耗时（0.75–0.93 秒），后续提速方向一目了然。"
        ),
        "chains": [
            {
                "topic": "SQLAlchemy AsyncSession 并发改造的坑",
                "q1": "把三个查询改成 `asyncio.gather` 听起来一行代码就够了，实际在 SQLAlchemy 异步引擎里有什么隐蔽风险？",
                "intent1": "判断是真的踩过 AsyncSession 状态机并发坑，还是只会纸上谈 `asyncio.gather`。",
                "a1": (
                    "最大陷阱是绝不能把同一个请求里的 `session` 同时传给 `gather` 下的三个协程：asyncpg 物理连接同时只能服务一个协程状态，"
                    "混用会立刻报连接忙冲突甚至破坏事务状态。我们的做法是按 `session.bind` 是否已绑独立连接，为每条并发分支创建各自独立的只读子会话；"
                    "同时还特意处理了 pytest 单事务回滚测试的兼容分支，保证线上享真并发、单测不破坏隔离。"
                ),
                "q2": "如果其中某一路（比如项目代码分析取证）偶尔变慢或超时，整个并发还会有收益吗？",
                "intent2": "考察木桶效应（Tail Latency）、超时兜底与局部降级意识。",
                "a2": (
                    "即便按最慢一枝算，也消除了另外两路的串行累加延迟；而且我们对相对重度的 `collect_project_evidence` 套了独立超时阈值 `min(PROJECT_EVIDENCE_TIMEOUT_SECONDS, timeout)`，"
                    "并通过 `_timed_branch` 把各路耗时明确记录在 `trace['latency']` 里，一旦触发单枝超时可以清晰定位而不盲目整体卡死。"
                ),
            },
            {
                "topic": "RAG 同步热路径快路径的一致性保障",
                "q1": "给知识库索引加进程内 LRU 缓存跳过同步，如果用户在另一个 Worker 进程里删改了一条笔记，你这个进程会读到过期指纹吗？",
                "intent1": "考察进程内缓存与数据库源状态的一致性（Stale Cache Invalidation）。",
                "a1": (
                    "不会读到过期指纹，因为我们并没有跳过数据库，而是每次先花 1 条轻量单往返 SQL 去数据库现场算源表（Question/Note/Import）和 `SearchChunk` 的实时 COUNT + `hashtext` 聚合元组！"
                    "只要任意另一台节点改了哪怕一个字符，数据库现场算出的指纹元组就会和本机 LRU 里缓存的元组对不上，当场触发增量重同步。"
                ),
                "q2": "用 PostgreSQL `sum(hashtext(...))` 当指纹有没有哈希碰撞或空表隐患？",
                "intent2": "深挖 SQL 工程细节与回退边界。",
                "a2": (
                    "首先 `sum` 配合每个表的 `count(*)` 以及 `SearchChunk` 的 `max(id)` 与 `content_sha256` 求和联合组成多维元组，大幅降低同和碰撞概率；"
                    "其次整个 `_workspace_sync_fingerprint` 包在 `begin_nested()` savepoint 里，一旦遇到异常或非标准连接（如测试 mock），直接返回 `None` 优雅退回标准全量比对路径。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "早期 v1 报告（`archive_v1_synthetic/e4-ttft-prefix-cache-20261203.json`）中的 `1.87x / 2.70x` 含人工 `asyncio.sleep`，已归档下线；当前全部数字取自零假睡真实 2,083 子块 PG16 + 真流式 LLM 实测回执 `docs/benchmarks/e6-ttft-live-20261207.json`（`synthetic_sleep_ms: 0`）。",
        "真千块级实测明确暴露了 Amdahl 定律约束：本地 CPU 上跑神经 Cross-Encoder 精排占了 `~2.4s`，上游模型自身网络 TTFT 占 `~0.75–0.93s`，因此并发取证在总体 TTFT 上的净收益是 `3481.68ms → 3260.01ms`（`-221.67ms`），要再压缩 1 秒以上需把精排迁到 GPU/专用 ONNX 推理服务或精简精排候选数。",
        "`_workspace_sync_fingerprint` 依赖 PostgreSQL 特有函数 `hashtext`，若未来迁移至非 PG 数据库需对应替换为便携式聚合表达式。",
        "并发派生 2–3 个只读子会话会在高 QPS 下短暂增加连接池峰值占用，部署时需保持数据库连接池大小至少为并发工作槽数的 3 倍以上。",
    ],
}

SPECS_TRACK_4A = [C3_SPEC, E4_SPEC]
