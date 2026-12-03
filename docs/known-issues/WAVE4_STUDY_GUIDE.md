# CareerPilot 第 4 波（工程化纵深与可观测进阶）9 堂通关精讲

> 第 4 波把前三波立住的 RAG/Agent/Memory 底座彻底打造成可上线、抗崩溃、可观测、能算账的生产级 AI 系统：4-A 前缀与批改双层缓存 + 并发取证压低成本与 TTFT；4-B 钉死核心约束与 Epoch 稳态摘要 + 超窗隔离重算；4-C OTel GenAI 父子树瀑布回放 + 低基数 Prometheus 指标；4-D 共享 PG Outbox 跨机防双付 + 信号/stop-file 优雅排水 + 只读影子复评。

---

## 4-A · 成本治理与首字延迟优化（C3 → E4）

### 第 1 讲 · `C3` Prompt 前缀缓存与确定性批改缓存：不改模型也能砍掉一半耗时与费用（P1）

**核心摘要**：把可变上下文后置、稳定系统前缀与工具定义锚定在前缀位置，按厂商方言精确投放 Anthropic `cache_control: ephemeral` 与 OpenAI `prompt_cache_key`，配合 PostgreSQL `assessment_judge_cache` 对相同「题目+作答+Rubric+模型指纹+Prompt版本」实现 0 模型调用复用；实测热轮次缓存命中率 `85.69%`，批改外部调用降 `80%`（25→5）且 25/25 零分值漂移（p50 `87.44ms → 24.11ms`）。

#### 1. 痛点现场
- **故障场景**：多轮辅导对话第 2、3 轮明明只新增了用户一句话，前面的 System Prompt、工具 Schema 和早期对话几乎一字未改，但每次请求都在重新全价计算上千个 Prompt Token；同时在模拟评测、重跑回归或重复提交同一份答卷时，系统反复向外部 Judge API 发起完全相同的昂贵评分请求。
- **根因剖析**：① System Prompt 若夹杂动态时间戳、易变记忆或随机顺序工具，会破坏 LLM 推理引擎的 KV-Cache 前缀匹配；不同供应商缓存字段各异，盲传会遭严格网关 HTTP 400 拒绝。② `AgentMetric` 缺少 `cached_tokens` / `cache_savings_cny` 字段导致缓存省钱无账可查；评分链路也缺少按题目/作答/Rubric/模型五元组索引的确定性缓存表。
- **系统位置**：`server/app/services/study_chat.py`（消息组装顺序与 prefix key）→ `server/app/services/llm_dialect.py`（Anthropic/OpenAI 缓存字段方言适配）→ `server/app/services/llm.py` & `private_model_billing.py`（`cached_tokens` 折价计费）→ `server/app/services/grading_cache.py` & `assessment_worker.py`（确定性评分缓存）。
  - `Prefix KV-Cache（前缀键值缓存）`：Transformer 解码前会为每个 token 计算 Key/Value 张量；只要连续前缀字节级一致，第 N 轮直接复用前面算好的 KV 状态，跳过大部分 Prefill 计算。
  - `Dialect Ephemeral Marker（方言缓存断点）`：Anthropic 网关要求显式在 tool/system block 上挂 `{"type": "ephemeral"}`；OpenAI 仅官方端点支持 `prompt_cache_key`，中转站盲发会报错。
  - `Rehydrate（缓存回填重验）`：命中缓存 JSON 后不盲信直接用，而是重绑当前提交的 `answer_revision_id` 并重跑严格 `validate_judgement` 校验，确保安全与版本一致。
  - `cached_input_price_ratio`：各家模型对缓存命中 token 的折扣倍率（如 0.5x/0.1x），用于按真实账单公式计算 `cache_savings_cny`。

#### 2. 方案与权衡
- **心智模型**：前缀缓存就像快递分拣中心预先写好固定发件底单模板，新寄件只需填最后一行收件人；而评分缓存就像把每份已经过了资深阅卷老师复核的满分/扣分卡编号归档，遇到一模一样题干与答案的答卷直接调档。
  1. 将静态 System Prompt 与 Tool 定义固定在消息数组最前部（实测多轮对话中 System SHA-256 唯一值数量严格为 `1`），动态日期/记忆/当前证据拼在后面。
  1. 在 `ProviderDialect` 层按供应商能力注入缓存控制：`AnthropicDialect` 最多贴 4 个 `ephemeral` 断点（最后一条 Tool + 首段 System + 倒数第 2 条历史消息）；`OpenAIDialect` 仅当 URL 命中官方域或显式 `supports_prompt_cache_key=True` 时下发 `prompt_cache_key`。
  1. 账务与可观测闭环：`llm.py` 与 `private_model_billing.py` 拆出 `cached_tokens` 单独计价并落入 `agent_metrics` 新增 4 列（`cached_tokens`, `cache_creation_tokens`, `cache_hit_rate`, `cache_savings_cny`）。
  1. 评分缓存安全边界：`assessment_judge_cache` 以 SHA-256 键锁定题目版本、作答哈希、Rubric 版本、模型指纹、`judge_version`、`prompt_version` 和语言；一旦处于 `repair` 修复重评或影子校准显式禁用缓存，立刻 bypass；命中后重跑 `validate_judgement` 再返回且计 `model_calls = 0`。

#### 3. 源码对照走读
**步 1：Anthropic 与 OpenAI 方言安全注入前缀缓存控制**（`server/app/services/llm_dialect.py` `L183-L202, L318-L356`）
```python
def _apply_prefix_cache_options(
    self, payload: dict[str, Any], *, cfg: Mapping[str, Any], prompt_cache_key: str | None = None,
) -> dict[str, Any]:
    if isinstance(payload.get('tools'), list) and payload['tools']:
        last_tool = dict(payload['tools'][-1])
        last_tool['cache_control'] = {'type': 'ephemeral'}
    if new_msgs and new_msgs[0].get('role') == 'system' and isinstance(new_msgs[0].get('content'), str):
        new_msgs[0]['content'] = [
            {'type': 'text', 'text': new_msgs[0]['content'], 'cache_control': {'type': 'ephemeral'}}
        ]
    if len(new_msgs) >= 3 and isinstance(new_msgs[-2].get('content'), str):
        target = dict(new_msgs[-2])
        target['content'] = [{'type': 'text', 'text': target['content'], 'cache_control': {'type': 'ephemeral'}}]
```
- `L183-L202`：`OpenAIDialect` 先判断官方域（`api.openai.com` / `.openai.azure.com`）或 `supports_prompt_cache_key`，再写入前 64 字符的 `prompt_cache_key`。
- `L330-L332`：`AnthropicDialect` 第一断点贴在最后一个 Tool Schema 上，锁住庞大的工具 JSON。
- `L339-L341`：第二断点贴在 System 消息块，锁住系统人设与规则。
- `L348-L351`：第三断点贴在倒数第二条历史消息上，让多轮追加对话时前面全部历史继续命中缓存。

**步 2：PostgreSQL 确定性评分缓存查表与 Rehydrate 重验**（`server/app/services/grading_cache.py` `L119-L214, L216-L281`）
```python
row = (await db.execute(
    select(AssessmentJudgeCache).where(AssessmentJudgeCache.cache_key == key_info['cache_key'])
)).scalar_one_or_none()
if row is None:
    return None
validated = _rehydrate_judgement(
    row.result_json, cached_raw, rubric=validate_rubric(rubric),
    text=text, question_id=question_id, answer_revision_id=answer_revision_id,
)
return {
    **validated,
    'usage': {'model_calls': 0, 'prompt_tokens': 0, 'completion_tokens': 0, 'cached_tokens': 0},
    'request_meta': {'request_started': False, 'grading_cache_hit': True},
}
```
- `L138-L147`：`build_grading_cache_key` 汇总题目、标题、Rubric、作答文本、模型指纹、Judge/Prompt 版本与语言生成 SHA-256 唯一键。
- `L162-L169`：`_rehydrate_judgement` 重绑新 `answer_revision_id` 后重新执行严格输出结构与原文引用校验，防止脏缓存过关。
- `L170-L178`：原子递增 `hit_count` 并更新 `last_hit_at`，为成本分析提供真实统计。
- `L193-L213`：明确标记 `model_calls: 0` 与 `request_started: False`，外部计费器零扣费。

#### 4. 面试攻防演练
- **项目自然切入**：我在做多轮 AI 面试辅导和批改系统时，专门做过两层计算节省：在线对话靠前缀锚点与方言适配器把首字与 Prefill 成本打下来，离线/重复批改靠版本化 PostgreSQL 缓存表做到零外部调用复用。在我们的压测里，热轮次缓存命中率到 85.69%，重复批改的场景调用次数降了 80%、p50 延迟从 87.44ms 降到 24.11ms，而且 25 次对比分值完全一致。

- **攻防链 1（Prefix Caching 命中率为什么常不达预期）**
  - 首问：很多团队说接了 Prompt Caching 但命中率几乎为 0，你们是怎么确保稳定命中的？（*考察是否真正理解 KV-Cache 对前缀连续字节一致性与 Provider 协议差异的要求。*）
  - 接招：核心有三条：① 在对话组装层把 System Prompt 和 Tool Schema 永远固定在数组头部，实测多轮请求下来 System SHA-256 自始至终只有 1 个唯一哈希，绝对不把当前时间、召回片段或用户实时提问插在前面；② 旧工具观察结果做尾部摘要时绝不动前面已发消息；③ 在 Dialect 层分厂商精确投放，Anthropic 挂 ephemeral 断点，OpenAI 只对支持的域名传 prompt_cache_key。
  - 追问：命中之后费用和报表怎么算？如果中转网关不支持这个字段直接报错怎么办？（*考察计费精准度（防按全价错算省钱）及异构网关容错能力。*）
  - 再接招：首先我们绝不盲传 `prompt_cache_key`：只有 hostname 是官方 OpenAI/Azure 或管理员显式配了 `supports_prompt_cache_key=True` 才附带，避免严格校验网关报 HTTP 400。计费层面在结算管道里拆出 `cached_tokens`，乘以各 Dialect 定义的 `cached_input_price_ratio` 折价计入花费，并把差额记进 `cache_savings_cny`。
- **攻防链 2（确定性评分缓存的版本隔离与安全性）**
  - 首问：答案评分加了数据库缓存，万一改了 Rubric 权重或者升级了 Judge 模型，会不会返回旧分数？（*考察缓存失效设计（Cache Invalidation）和版本指纹绑定。*）
  - 接招：我们在 `assessment_judge_cache` 的哈希键里绑了完整版本快照：不仅哈希题目和作答文本，还把 `rubric_version`、`model_fingerprint`、`judge_version`、`prompt_version` 和输出语言一起做 SHA-256。任何一个因子变化都会自动算成新键穿透缓存，不需要人工清表。另外像格式修复重试（`repair` 轮）和影子对比校准默认强制 bypass 缓存。
  - 追问：不同次提交如果内容刚好一样，ID 和原文引用校验怎么处理才不会串数据？（*深挖多租户/多版本数据隔离和输出校验闭环。*）
  - 再接招：缓存里只放脱敏后的评分结果和 `raw_response`，取出时会经过 `_rehydrate_judgement`：把本次答卷最新的 `question_id` 和 `answer_revision_id` 重绑上去，并且重新过一遍 `validate_judgement`（包含原文引用存在性校验），只有严格通过才返回，否则视为缓存未命中直接走模型重评。

#### 5. 诚实边界
- Prefix Caching 的 85.69% 热轮次命中率依赖本地可控前缀测试夹具按约定比例回吐 `cached_tokens`，真实公网多云端点的实际缓存命中时长受各厂商 5–10 分钟 TTL 驱逐窗口影响。
- `assessment_judge_cache` 命中仅针对文本与结构维度完全一致的作答；用户只要改动任意标点导致 `answer_sha256` 变化即触发重新评分，不做语义近似模糊命中以免破坏评分严谨性。
- 部分第三方 OpenAI-compatible 代理不回传 `prompt_tokens_details.cached_tokens`，此时指标稳妥记为 `0`（不虚构省钱数额）。

---

### 第 2 讲 · `E4` TTFT 首字延迟拆解攻坚：独立只读子会话并发取证 + Hybrid RAG 热路径指纹跳过（P1）

**核心摘要**：用独立只读数据库子会话把原先串行在单会话上的项目证据、用户记忆与 JD 取证改为 `asyncio.gather` 并发执行，同时用单次紧凑 SQL 聚合指纹 + LRU 缓存让未变更工作区的 `hybrid_rag` 同步跳过全量表扫描；配对 A/B 实测：并发取证 p50 耗时 `349.87ms → 187.38ms`（`1.87x`），Hybrid RAG 同步路径 `61.72ms → 22.87ms`（`2.70x`），命中工作区指纹缓存后跳过全量表扫描。

#### 1. 痛点现场
- **故障场景**：用户在聊天窗口按下回车后，后端还没开始流式输出一个字，光前置准备上下文阶段就在慢吞吞耗时：① 项目代码证据检索、个人记忆召回、最新 JD 读取明明互不依赖，却被迫排队串行执行；② 每次进 `retrieve_library_hybrid`，都要全表扫描 `SearchChunk` 和题库计算一轮同步，明明用户题库一字没改！
- **根因剖析**：SQLAlchemy `AsyncSession` 绑定单一异步连接与事务状态，同一个 `session` 绝不能传进多个并发协程（会直接触发并发使用同一个连接的运行时异常）；同时旧 `sync_workspace_library_chunks` 缺乏轻量级库状态指纹校验，热路径每次都要做多表加载和全行对比。
- **系统位置**：`POST /study/sessions/{id}/messages` → `study_chat._gather_sources`（`server/app/services/study_chat.py`）→ 并行拉取 `collect_project_evidence` + `build_memory_context` + `JdSource`；其中 `hybrid_rag.sync_workspace_library_chunks` （`server/app/services/hybrid_rag.py`）先查 `_workspace_sync_fingerprint`。
  - `TTFT（Time To First Token）`：用户发完消息到前端屏幕吐出第一个可见汉字的耗时，包含前置取证延迟 + 模型自身 Prefill 首字耗时。
  - `AsyncSession Concurrency Trap`：异步 SQLAlchemy 会话内部持有单根数据库连接，多个 `asyncio.gather` 任务共用同一 `session` 会直接抛状态冲突异常。
  - `_SYNC_FINGERPRINT_CACHE`：按 `(engine_url, workspace_id, has_pgvector)` 索引的有界 LRU 缓存（上限 512），存放上次完整同步时四张源表与切片表的 `hashtext` 聚合元组。
  - `Paired A/B Benchmark`：在同一批固定工作区数据下，分别关闭/开启 `parallel_gather` 与指纹快路径连跑 20+ 轮，测量 p50/p95/mean 消除环境噪音。

#### 2. 方案与权衡
- **心智模型**：以前点菜是让同一个服务员按顺序去跑后厨、冷菜间和仓库取三样食材；现在直接安排三个只负责取货的专员同时出发，仓库门口还贴了「今日未进货」封条——封条没动直接空手挥手确认，免得进屋盘点半天。
  1. `_readonly_gather_session(session, force_independent=use_parallel)` 按需从同绑定 `session.bind` 派生轻量独立只读 `AsyncSession`（并在测试单连接回滚事务场景安全回退，兼顾单测与真实独立 PG 引擎并发）。
  1. `_gather_sources` 用 `_timed_branch` 为 `memory`、`project`、`jd` 三路记录独立毫秒耗时进 `trace['latency']`，并在 2 路以上时通过 `asyncio.gather` 并发执行，总前耗时收敛至最慢单路而非三路之和。
  1. `_workspace_sync_fingerprint` 在同一数据库嵌套事务内发出一条单往返聚合 SQL（`Question`、`Skill`、`ImportSession`、`StudyNoteVersion` 与 `SearchChunk` 各自 COUNT + `hashtext` 求和）。
  1. 一旦指纹命中 LRU 缓存，立即返回 `fast_path: True`，省去全量拉取文档、计算 `content_sha256` 与对比行列表的多次 DB 往返。

#### 3. 源码对照走读
**步 1：_gather_sources 独立子会话并发扇出与逐枝计时**（`server/app/services/study_chat.py` `L533-L579`）
```python
async def _fetch_project():
    async with _readonly_gather_session(session, force_independent=use_parallel) as sub:
        return await asyncio.wait_for(
            collect_project_evidence(sub, row.workspace_id, skill_ids, project_id, subject),
            timeout=min(PROJECT_EVIDENCE_TIMEOUT_SECONDS, timeout),
        )
tasks = {'memory': _timed_branch('memory', _fetch_memory())}
if need_project_fetch:
    tasks['project'] = _timed_branch('project', _fetch_project())
if need_jd_fetch:
    tasks['jd'] = _timed_branch('jd', _fetch_jd())
if len(keys) == 1:
    results = {keys[0]: await tasks[keys[0]]}
else:
    raw_results = await asyncio.gather(*(tasks[k] for k in keys))
    results = dict(zip(keys, raw_results))
```
- `L534, L541, L551`：三条 `_fetch_*` 均通过 `_readonly_gather_session` 取独立只读子连接。
- `L535-L538`：高延迟倾向的项目取证额外套了 `asyncio.wait_for` 超时护栏，防止拖死整条首字响应链路。
- `L561-L566`：`_timed_branch` 自动写入 `branch_timings`，让慢在哪一路直接上 Trace 面板。
- `L575-L579`：单枝直等、多枝 `asyncio.gather` 并行，零多余任务创建成本。

**步 2：Hybrid RAG 工作区级单 SQL 聚合指纹快速跳过**（`server/app/services/hybrid_rag.py` `L771-L892`）
```python
cache_key = (str(getattr(engine_bind, 'url', 'default')), int(workspace_id), bool(has_pgvector))
fp = await _workspace_sync_fingerprint(session, workspace_id)
if fp is not None:
    cached = _SYNC_FINGERPRINT_CACHE.get(cache_key)
    if cached is not None and cached[0] == fp:
        _SYNC_FINGERPRINT_CACHE.move_to_end(cache_key)
        return {'synced': 0, 'skipped': cached[1], 'deleted': 0, 'fast_path': True}
```
- `L777-L872`：`_workspace_sync_fingerprint` 在 `begin_nested()` 内计算 `Question`/`Skill`/`ImportSession`/`StudyNote`/`SearchChunk` 的行数与 `hashtext` 聚合元组，异常则回退安全全量比对。
- `L885`：缓存键带引擎 URL、工作区 ID 与 `pgvector` 状态，彻底隔离测试库/多实例/多工作区。
- `L888-L891`：指纹完全吻合直接 LRU `move_to_end` 并返回 `fast_path: True`，p50 从 61.72ms 降至 22.87ms（2.7x）。

#### 4. 面试攻防演练
- **项目自然切入**：我在优化 AI 助手首字延迟时没有只盯着模型侧流式输出，而是先给后端取证前置链路打了精确分枝耗时，查出两大瓶颈：项目代码取证、记忆和 JD 串行排队，以及 RAG 热路径每次同步都要全量扫库。我把多路取证改成独立只读子会话 `asyncio.gather`，又给 RAG 加了基于 PostgreSQL `hashtext` 聚合的单往返指纹快路径，把并发取证 p50 从 349.87ms 降到 187.38ms、热路径 RAG 从 61.72ms 降到 22.87ms。

- **攻防链 1（SQLAlchemy AsyncSession 并发改造的坑）**
  - 首问：把三个查询改成 `asyncio.gather` 听起来一行代码就够了，实际在 SQLAlchemy 异步引擎里有什么隐蔽风险？（*判断是真的踩过 AsyncSession 状态机并发坑，还是只会纸上谈 `asyncio.gather`。*）
  - 接招：最大陷阱是绝不能把同一个请求里的 `session` 同时传给 `gather` 下的三个协程：asyncpg 物理连接同时只能服务一个协程状态，混用会立刻报连接忙冲突甚至破坏事务状态。我们的做法是按 `session.bind` 是否已绑独立连接，为每条并发分支创建各自独立的只读子会话；同时还特意处理了 pytest 单事务回滚测试的兼容分支，保证线上享真并发、单测不破坏隔离。
  - 追问：如果其中某一路（比如项目代码分析取证）偶尔变慢或超时，整个并发还会有收益吗？（*考察木桶效应（Tail Latency）、超时兜底与局部降级意识。*）
  - 再接招：即便按最慢一枝算，也消除了另外两路的串行累加延迟；而且我们对相对重度的 `collect_project_evidence` 套了独立超时阈值 `min(PROJECT_EVIDENCE_TIMEOUT_SECONDS, timeout)`，并通过 `_timed_branch` 把各路耗时明确记录在 `trace['latency']` 里，一旦触发单枝超时可以清晰定位而不盲目整体卡死。
- **攻防链 2（RAG 同步热路径快路径的一致性保障）**
  - 首问：给知识库索引加进程内 LRU 缓存跳过同步，如果用户在另一个 Worker 进程里删改了一条笔记，你这个进程会读到过期指纹吗？（*考察进程内缓存与数据库源状态的一致性（Stale Cache Invalidation）。*）
  - 接招：不会读到过期指纹，因为我们并没有跳过数据库，而是每次先花 1 条轻量单往返 SQL 去数据库现场算源表（Question/Note/Import）和 `SearchChunk` 的实时 COUNT + `hashtext` 聚合元组！只要任意另一台节点改了哪怕一个字符，数据库现场算出的指纹元组就会和本机 LRU 里缓存的元组对不上，当场触发增量重同步。
  - 追问：用 PostgreSQL `sum(hashtext(...))` 当指纹有没有哈希碰撞或空表隐患？（*深挖 SQL 工程细节与回退边界。*）
  - 再接招：首先 `sum` 配合每个表的 `count(*)` 以及 `SearchChunk` 的 `max(id)` 与 `content_sha256` 求和联合组成多维元组，大幅降低同和碰撞概率；其次整个 `_workspace_sync_fingerprint` 包在 `begin_nested()` savepoint 里，一旦遇到异常或非标准连接（如测试 mock），直接返回 `None` 优雅退回标准全量比对路径。

#### 5. 诚实边界
- 1.87x 与 2.70x 加速数字是在本地隔离 PostgreSQL 上关闭/开启开关的配对 A/B 实测值（`docs/benchmarks/e4-ttft-prefix-cache-20261203.json`），公网大模型真实推理时的总体 TTFT 改善比例仍受上游模型首 token 生成耗时占比限制。
- `_workspace_sync_fingerprint` 依赖 PostgreSQL 特有函数 `hashtext`，若未来迁移至非 PG 数据库需对应替换为便携式聚合表达式。
- 并发派生 2–3 个只读子会话会在高 QPS 下短暂增加连接池峰值占用，部署时需保持数据库连接池大小至少为并发工作槽数的 3 倍以上。

---

## 4-B · 长程记忆不失真与上下文溢出隔离（C2 + D6）

### 第 3 讲 · `C2` 长对话滚轮压缩：永不截断的 Pinned Facts 钉子户与 Epoch 分块 Rolling Summary（P1）

**核心摘要**：抛弃固定字符 slice `[:180]` 的暴力失忆做法，改用确定性槽位提取生成永不裁剪的 `Pinned Facts`（支持否定词/纠正词自动废止旧槽位），并对超窗旧对话按固定 Epoch 块做增量 `Rolling Summary`——保持同一 Epoch 内部已有摘要与钉死事实字节级不变以兼容 KV-Cache 前缀缓存；24 轮 48 条消息三档预算基准测试中，传统方案保留率 `0/7 (0.0%)`，本方案 `7/7 (100.0%)`。

#### 1. 痛点现场
- **故障场景**：候选用第 1–6 轮反复交代过「目标岗位 Senior LLM Infra Engineer」「禁止伪代码」「24GB VRAM 单卡部署」「TTFT P99 < 420ms」等硬约束。聊到第 20 轮、Token 超过窗口预算时，系统按旧逻辑直接把早年消息 `[:180]` 截断或整轮丢弃，结果教练第 21 轮开始大画流程图、疯狂贴伪代码、忘了显卡上限！
- **根因剖析**：① 旧压缩按消息序盲目裁剪（`fit_messages` 机械弹栈 `pop(0)` 或截断至 `[:180]`/`[:1400]`），不区分「寒暄废话」与「全局约束/数字 SLA」；② 若每一轮都让 LLM 重写全量摘要，会导致历史前缀每轮抖动，彻底废掉前面建好的 KV-Cache 前缀缓存；③ 用户中途纠正需求（如「以后不再使用 Redis Streams」）时，旧偏好如果不被识别并驱逐就会造成自相矛盾。
- **系统位置**：`server/app/services/context_memory.py`（`extract_pinned_facts_from_turns`, `compact_session_memory_epoch`, `fit_c2_messages`）↔ `server/app/services/study_chat.py`（每轮落库更新 `StudySession.context['pinned_facts']` 与 `rolling_summary`）。
  - `Pinned Facts（永不截断钉死约束）`：从用户每轮发言里按规则抽取出的高价值结构化约束（目标岗位、禁止项、硬件/延迟 SLA、技术栈限定），单开固定区块永不参与截断。
  - `Slot Supersede（纠正顶替）`：检测到「不要再」「改为」「放弃」等纠正表达时，自动扫描并移除被推翻的旧事实槽位，避免新旧约束打架。
  - `Epoch-Chunked Summary（周期块摘要）`：不是每聊 1 轮就重刷一遍摘要，而是等满固定轮数（`EPOCH_CHUNK_SIZE`）形成封闭块才触发一次汇总，平时保持文本字节零变化以保护 KV-Cache。
  - `Rolling Summary Invariance`：同一 Epoch 内部任意追加新消息，已经压缩落盘的 `rolling_summary` 哈希值完全不变。

#### 2. 方案与权衡
- **心智模型**：这就像长途驾车带一本「永远贴在仪表盘上的行车禁令便签（Pinned Facts）」加上一本「每开满 100 公里才翻页总结一次的路书（Epoch Summary）」。后备箱空间不够时先丢空水瓶（旧闲聊和冗余证据原文），无论如何不准撕仪表盘上的红色禁令便签！
  1. `extract_pinned_facts_from_turns` 把用户话语按标点分句，结合 `_FACT_EXTRACTORS` 与 `_CORRECTION_RE` 生成带稳定顺序与 `_slot_key` 的 `PinnedFact` 列表；若未变化则秩序与文本字节原样不动。
  1. 发现否定/更正声明时，`_supersede_rejected_slots` 自动剔除旧的被否定陈述（24 轮测试里「原本使用 Redis Streams」被后续弃用声明精准清理出 `pinned_facts`）。
  1. `compact_session_memory_epoch` 只在窗口外未覆盖消息达到 `EPOCH_CHUNK_SIZE` 时才打包压缩：优先用 `run_structured_completion` 产结构化 `RollingSummary`，若无外部模型则无缝退回 `summarize_turns_deterministic` 确定性摘要。
  1. `fit_c2_messages` 按严格优先级裁切超预算包：① 移出最老逐字轮次进临时摘录；② 缩减附带检索材料文本；③ 仅到最后迫不得已才截短近期原话长度——全程绝不动 `Pinned Facts`。

#### 3. 源码对照走读
**步 1：确定性提取 Pinned Facts 与旧槽位纠正驱逐**（`server/app/services/context_memory.py` `L194-L291`）
```python
def _supersede_rejected_slots(by_slot: dict[str, dict[str, Any]], order: list[str], slot: str, stmt: str) -> None:
    target = _rejection_target(stmt)
    if not target:
        return
    superseded_slots = [
        old_slot for old_slot, old_val in by_slot.items()
        if old_slot != slot and old_val.get('category') != 'rejection'
        and target in str(old_val.get('statement') or '').lower()
    ]
    for old_slot in superseded_slots:
        by_slot.pop(old_slot, None)
        if old_slot in order:
            order.remove(old_slot)
```
- `L200-L209`：`_rejection_target` 抽出用户明确否定的技术/组件关键词（如 `redis streams`），扫描并找出与之冲突的旧正面事实。
- `L253-L257`：单值类目（岗位/格式/数字 SLA）原地更新覆盖，非单值具体细节按正文短哈希保留多条并存。
- `L289-L290`：通过 `result != baseline` 精准返回 `changed` 布尔值，无变更时不重写入库、不抖动前缀。

**步 2：fit_c2_messages 三级预算渐进退让装配器**（`server/app/services/context_memory.py` `L536-L590`）
```python
min_verbatim_turns = 2 if not is_shrinking else 1
while _tokens(result) > limit and len(turns) > min_verbatim_turns:
    old = turns.pop(0)
    evicted_buffer.append(old)
    result = render()
if _tokens(result) > limit and material.get('materials'):
    # Shrink bulky reference excerpts before recent turns
    ...
if _tokens(result) > limit:
    cap_turn_chars = 600 if is_shrinking else 1400
    turns = [{**t, 'text': t['text'][:cap_turn_chars]} for t in turns[-min_verbatim_turns:]]
```
- `L549-L553`：兼容正常预算与 D6 重试时的主动收紧模式（`shrink_ratio` / `target_prompt_limit`）。
- `L560-L563`：第一级退让：先移出超过保留窗口的早期逐字轮次，它们已在 `RollingSummary` 或 `earlier_excerpts` 里留存摘要。
- `L566-L580`：第二级退让：裁剪冗长的外部参考代码/资料片段，保护核心约束原文。
- `L582-L588`：最后底线：即使走到极致截短 `turns`，`envelope['pinned_facts']` 依然分毫未少。

#### 4. 面试攻防演练
- **项目自然切入**：在做一个需要记住用户求职岗位、硬件显存限制、禁用技术栈和回答禁令的长程学习 Coach 时，我发现简单把早期聊天 slice 截断会让模型 15 轮之后彻底「违背禁令」。我设计了一套三区上下文管理架构：把核心约束抽出放进永不裁剪的 Pinned Facts（带纠正顶替），把老对话按 Epoch 块增量总结成结构化摘要并保证同 Epoch 内前缀零变化以保 KV-Cache，基准压测 24 轮对话约束保留率从 0% 提到 100%（7/7）。

- **攻防链 1（为什么分 Epoch 压缩而不是每轮摘要）**
  - 首问：很多同学长对话压缩做法是每轮异步让 LLM 总结一次前面所有对话，你们为什么要刻意引入固定的 Epoch 块概念？（*考察是否意识到「动态总结」与「KV-Cache 前缀缓存」之间的工程冲突。*）
  - 接招：每轮重总结有一个致命伤：哪怕你只改了一个助词，发送给大模型的消息前缀字节就变了，导致之前算好的几千 token Prefill KV-Cache 全部作废（Cache Miss）。按 `EPOCH_CHUNK_SIZE` 分块压缩后，只要还在当前窗口累积期内，`pinned_facts` 和上一期 `rolling_summary` 完全原封不动，实测同 Epoch 内 16/16 次过渡哈希零变化，兼顾长程记忆与高缓存命中。
  - 追问：如果用户在第 12 轮推翻了自己第 2 轮说的一个硬约束（比如从不用 Redis 改成必须用），你这个钉死机制会死板地把两条相反约束都塞给模型吗？（*深挖状态一致性与矛盾消解能力。*）
  - 再接招：不会。抽取器在识别到否定词或纠正表达时，会抽取出被否定的主体关键词，触发 `_supersede_rejected_slots` 在确认态列表里移除与之冲突的旧约束；同时像目标岗位、输出格式和同一指标的 SLA 采用单槽覆盖策略，后说为准。我们的 24 轮基准专项测过这一点：弃用声明生效后旧组件名从 `pinned_facts` 中被干净移除了。

#### 5. 诚实边界
- 目前的事实抽取依赖精心覆盖中英文常用约束表达的正则+槽位规则（而非额外开销一次 LLM 提取），遇到极其隐晦委婉的暗示性偏好可能漏抓。
- `MAX_PINNED_FACTS` 设了数量上限以防极端多约束本身撑爆窗口；超过上限时保留最近写入的规范化槽位。

---

### 第 4 讲 · `D6` 上下文长度溢出错因隔离与单次收敛重试：告别混淆进 400 Bad Request 冤案（P2）

**核心摘要**：修正将上游超长上下文异常一律误归类成笼统 `LLM_BAD_REQUEST`、甚至触发无限重试的隐患；在错误目录层用 `CONTEXT_LENGTH_MARKERS`（HTTP/SSE 流双路径覆盖）精准识别并映射为不可 Blind Retry 的友好 `LLM_CONTEXT_TOO_LONG`，并在聊天及 ReAct 工具跟进路径中执行单次上下文压缩收敛重试，成功挽救超窗请求。

#### 1. 痛点现场
- **故障场景**：当用户粘了一篇超长面经或在 ReAct 第 3 轮工具返回了一大段源码，上游模型直接返回 HTTP 400 `maximum context length exceeded` 或在 SSE 流里吐出 `context_length_exceeded`。旧系统要么把它甩进通用 `LLM_BAD_REQUEST` 让人误以为「接口 Key/模型配错了」，要么傻傻用原封不动的超长 Prompt 原地重试，结果连错三次直接崩给用户！
- **根因剖析**：① 错误分类器没有识别各大模型厂商五花八门的 token 超限报错文案（如 `maximum context length` / `too many tokens` / `input is too long`），混成不可区分的配置错误；② 原封不动重发必败无疑——上下文超长属于输入确定性越界，必须先缩减工具观察体或历史长度，而且只允许触发 **一次** `context_shrink` 收敛尝试。
- **系统位置**：`server/app/api/error_catalog.py`（`CONTEXT_LENGTH_MARKERS` + `classify_llm_error` → `LLM_CONTEXT_TOO_LONG`）↔ `server/app/services/llm.py`（`is_context_length_result`）↔ `server/app/services/context_memory.py`（`compact_react_messages_for_retry`）& `study_chat.py`（单次 `retry_kind='context_shrink'` 闭环）。
  - `retryable=False（确定性失败边界）`：输入长度超出模型物理上下文窗口属于确定性失败，原封不动重发 100 次还是会报错；只有主动瘦身（shrink）后才值得再试 1 次。
  - `context_shrink（单次瘦身重传）`：当 `is_context_length_result` 命中时，专保留 System 与 `Pinned Facts`，仅对早先工具回传的庞大文本打折并触发一次带记录的新 Span。

#### 2. 方案与权衡
- **心智模型**：好比行李箱超重被机场柜台退回（`LLM_CONTEXT_TOO_LONG`）：系统不会傻站着把同一个超重箱子往传送带上再搬两遍，也不是报错说「你机票买错了（Bad Request）」，而是只保留护照证件，把箱子里占地方的旧传单当场取出扔掉后再复称一次；实在还超就礼貌建议换大箱子或分开托运。
  1. `error_catalog.py` 定义专属目录项 `LLM_CONTEXT_TOO_LONG`（`retryable=False`, 400 状态，带清晰中英行动提示），并在 `classify_llm_error` 中比通用 400 更优先检测 `context_too_long` 与流式错误标记。
  1. `llm.is_context_length_result` 同时检查 `meta.error_code`、`error.context_too_long` 与 `classify_llm_error` 双端信号。
  1. 在 `study_chat` ReAct 多轮追问循环内，一旦捕获 `is_context_length_result(fu_result)` 且剩余截止时间充裕，调用 `compact_react_messages_for_retry` 对旧工具输出截短至 `240`/`600` 字符后仅重发一次（`retry_kind='context_shrink'`）。
  1. 该自愈路径同时被 K3 可观测系统记录为 `STATUS_HEALED` 节点并在 Trace 中高亮标记。

#### 3. 源码对照走读
**步 1：双端 Context Overflow 错因识别与专属目录条目**（`server/app/api/error_catalog.py` `L382-L400, L976-L1028`）
```python
CONTEXT_LENGTH_MARKERS: tuple[str, ...] = (
    'context_length_exceeded', 'maximum context length', 'context window',
    'too many tokens', 'prompt is too long', 'input is too long',
)
if info.get('context_too_long') is True or (
    effective_stream_error and any(tok in effective_stream_error.lower() for tok in CONTEXT_LENGTH_MARKERS)
):
    return 'LLM_CONTEXT_TOO_LONG', ctx, None
```
- `L382-L400`：`LLM_CONTEXT_TOO_LONG` 定义 `retryable=False`，避免网关层盲目退避重发浪费成本。
- `L976-L986`：统一收敛 OpenAI/Anthropic/DeepSeek/vLLM 等主流引擎的长度报错关键词。
- `L1025-L1028`：判定优先级放在通用 `LLM_BAD_REQUEST` 之前，杜绝错分类。

**步 2：保留核心边界的 ReAct 工具观察紧凑压缩函数**（`server/app/services/context_memory.py` `L592-L619`）
```python
def compact_react_messages_for_retry(react_messages, *, keep_recent_tail=2, max_tool_chars=240, max_recent_tool_chars=600):
    copied = [dict(m) for m in react_messages]
    cutoff = max(2, len(copied) - keep_recent_tail)
    out = []
    for idx, msg in enumerate(copied):
        if msg.get('role') == 'tool':
            content = str(msg.get('content') or '')
            cap = max_tool_chars if idx < cutoff else max_recent_tool_chars
            if len(content) > cap:
                msg = {**msg, 'content': content[:cap] + '\n...[compacted tool observation due to context budget]'}
        out.append(msg)
    return out
```
- `L607`：确保消息列表前两位（System + 用户首问与 Pinned Facts）绝对不进入压缩区。
- `L612`：越早期的 `role == 'tool'` 压缩越狠（240 字），刚拿到的最新一两轮工具返回多留 600 字保连贯推理。
- `L616`：保留显式 `[compacted tool observation ...]` 标记，避免模型误以为代码/原文天然就只到那一行结束。

#### 4. 面试攻防演练
- **项目自然切入**：在处理 Agent 多轮工具调用时，一个特别常见却常被敷衍过去的问题是「上下文窗口超限」：很多系统只当普通 400 处理或反复用原包重试。我先在错误目录层把各家模型流式和非流式上下文超长关键词精准隔离成专属不可盲重试错误，再给 ReAct 跟进路径加了一跳保 System 和 Pinned Facts 不动、只压缩庞大工具返回值的单次自愈重试，救不回来才立刻给出可操作报错，避免无效重烧 token。

- **攻防链 1（分类隔离与自愈重试的工程克制）**
  - 首问：为什么上下超限要把错误标记为 `retryable=False`，转头又自己在代码里写了一层重试？这不矛盾吗？（*考察区分「基础设施无脑重试（Blind Retry）」与「改变输入的收敛修复（Mutating Recovery）」。*）
  - 接招：完全不矛盾！`retryable=False` 是针对外层退避重试器和前端自动重试按钮说的——原封不动重发同一个超长包必死无疑；而 `context_shrink` 是唯一允许触发的「先改写输入（把工具大段返回缩成 240/600 字摘要）、确认剩余预算 >= 128 tokens 且时间够之后」的一次性收敛抢救。而且它限死最多尝试 1 次，绝不进化成雪崩重传循环。
  - 追问：如果压缩完还是因为用户自己粘贴了 10 万字输入直接超窗怎么办？（*确认最坏情况下的用户体验及成本/安全兜底。*）
  - 再接招：在送出前 `sh_fu_output >= 128` 检查就已经先把算力算过头的情况直接挡下来，根本不会把注定报错的包发到公网网关；最终走到失败出口时映射为脱敏的双语 `LLM_CONTEXT_TOO_LONG`，明确告知用户是当前单次上下文过大，引导精简文本或新开会话，绝不暴露上游网关原始调试栈。

#### 5. 诚实边界
- Token 计算与重算预算时若碰到未在本地维护精确分词表的冷门小模型，依赖字符保守估算系数，可能保留略多安全余量。
- `compact_react_messages_for_retry` 对早先大体积工具返回的尾部截断是有损操作；虽然单次重试救活率高，极端依赖工具输出最末尾 5 行的任务仍可能需要引导模型缩小检索范围重写参数。

---

## 4-C · 标准化全链路追踪与可观测大盘（K3 → G2）

### 第 5 讲 · `K3` OpenTelemetry GenAI 语义栈与交互式 Span 树回放：把黑盒多轮 ReAct 变透明（P0）

**核心摘要**：先在 Figma 完成设计确认后落码前后端：为 `Trace` / `TraceSpan` 补充 W3C 标准 32-hex `otel_trace_id`、16-hex `otel_span_id`、`parent_span_id`、`span_kind` 及标准 `gen_ai.*` 属性包，把多轮 ReAct `react_round_N` / `context_shrink` 与工具调用串成严谨父子树，落地聊天运行记录抽屉与 Observatory 瀑布流回放及 OTLP/HTTP JSON 一键导出。

#### 1. 痛点现场
- **故障场景**：以前点开一条复杂 AI 辅导对话的 Trace，只能看到扁平乱序排成一溜的步骤名字，根本看不清「哪次工具调用归属于第几轮 LLM 推理」「触发上下文瘦身重试后新工具挂在谁下面」「哪一步吃掉了 Prefill 缓存」，也导不出标准 OTLP JSON 对接 Grafana Tempo / Jaeger。
- **根因剖析**：① 旧 `trace_spans` 表没有 `otel_span_id`/`parent_span_id` 拓扑列，也缺乏 `gen_ai.*` OpenTelemetry GenAI 语义规范键；② 多轮 `react_round_<N>` 序号曾出现 off-by-one 解析偏差与 `context_shrink` 父指针丢失；③ Chat 检查抽屉从 Trace 详情二次补水时缺 `traceDbId` 校验且易被过期静态缓存误盖。
- **系统位置**：`server/app/services/tracing.py`（W3C ID 生成、`build_span_tree` DFS 拓扑排序、`export_trace_otlp`）← `study_chat.py`（多轮 ReAct/工具父子挂接与 `STATUS_HEALED`）→ `observatory.py` (`/traces/{id}`, `/otlp`) → `web/src/components/observability/GenAISpanTree.tsx` & `ContextInspector.tsx`。
  - `OTel GenAI Semantic Conventions`：OpenTelemetry 官方大模型追踪规范，统一使用 `gen_ai.system`、`gen_ai.request.model`、`gen_ai.usage.input_tokens` / `cached_tokens` 属性名。
  - `span_id / parent_span_id`：16 位十六进制随机 ID 与父节点指向，配合后端 DFS 遍历就能还原任意深度的树形缩进结构（`depth = 0..4`）。
  - `STATUS_HEALED（自愈标色）`：遇到参数报错自动重跑或 `context_shrink` 救活的节点赋予专属 `HEALED` 状态，方便在几十个 span 里一眼定位刚发生过自动抢救。
  - `OTLP JSON Bundle`：标准 OpenTelemetry 协议格式，导出的 JSON 文件可以直接喂给任何兼容 OTLP 的观测分析后台查看。

#### 2. 方案与权衡
- **心智模型**：以前 Trace 像把所有外卖小票倒在桌子上（平铺记录）；现在给每张小票印上统一的订单组号和「上一步母单号」（`parent_span_id`），谁派生了查题库、谁因为超长重打了一张新小票一目了然，还能直接按国际通用报关单（OTLP）导出存档。
  1. `20261203_k3_otel_span_tree.sql` 为 `traces` / `trace_spans` 追加 OTel hex ID、起止时间戳、`span_kind` 与 `attributes JSONB` 及复合索引 `(trace_id, parent_span_id, id)`。
  1. `tracing.py` 的 `build_span_tree` 基于父子索引做带防环检测（`visited` set）的 DFS 预序排列并算出 `depth`；`export_trace_otlp` 按标准 `resourceSpans` 打包，`redact_cost` 时抹除费用金额保留结构与 Token。
  1. `study_chat.py` 精确追踪 `react_round_<N>` 对应 LLM Span ID（修掉轮次序号 off-by-one 偏移），当触发 `context_shrink` 时将该次自愈 LLM Span 设为 `STATUS_HEALED` 并更新 `active_round` 父指针让后续 tool Span 正确挂在其下。
  1. 先在 Figma 完成设计审阅，再实现共享组件 `GenAISpanTree.tsx`（Observatory 完整瀑布流视图 + Chat 紧凑 `compact` 抽屉模式），且 `ContextInspector` 通过 `traceDbId` 校验与内联 Span 优先顺序防止切消息时闪现串台数据。

#### 3. 源码对照走读
**步 1：带环路防护的 DFS Span 树组装与 OTLP 导出投影**（`server/app/services/tracing.py` `L323-L355, L400-L468`）
```python
def build_span_tree(spans: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    nodes = [dict(s) for s in spans]
    by_span_id = {n['otel_span_id']: n for n in nodes if n.get('otel_span_id')}
    children, roots = {}, []
    for n in nodes:
        pid = n.get('parent_span_id')
        if pid and pid in by_span_id and pid != n.get('otel_span_id'):
            children.setdefault(pid, []).append(n)
        else:
            roots.append(n)
    def _walk(node, depth):
        node['depth'] = depth
        ordered.append(node)
        for child in children.get(node.get('otel_span_id'), []):
            _walk(child, depth + 1)
```
- `L331`：`pid != n.get('otel_span_id')` 过滤自引用脏边，`visited` 集合防任意循环引用死递归。
- `L349-L355`：所有挂载在根节点下的分支 DFS 展开后，再遍历补齐未访问孤儿节点，确保无节点丢失。
- `L358-L397`：`summarize_trace_cache` 严格只从持久化 Span 汇总 `cached_tokens`、`cache_savings_cny` 和自愈数（遵循 `redact_cost`）。

**步 2：Observatory 瀑布流组件与聊天抽屉复用**（`web/src/components/observability/GenAISpanTree.tsx` `L178-L347, L349-L424`）
```python
const interesting = normalizedSpans.find((s) => {
  const tone = spanVisualTone(s);
  return tone === 'cache-hit' || tone === 'healed' || tone === 'error';
});
const leftPct = Math.max(0, Math.min(92, ((span.offset_ms || 0) / timelineTotal) * 100));
const widthPct = Math.max(4, Math.min(100 - leftPct, ((span.duration_ms || 0) / timelineTotal) * 100));
```
- `L204-L224`：初始化选中指针优先定位异常（error）→ 自愈（healed）→ 缓存命中（cache-hit），零点击直接看到关键事实。
- `L307-L308`：为每个 Span 渲染至少 `4%` 最小宽度的瀑布流色块（即使仅 1ms），并按 `depth` 缩进展示归属层。
- `L380-L419`：属性详情区严格呈现 `gen_ai.system`、`gen_ai.request.model`、`input / cached` Token 与 `retrieval.chunk_ids`。

#### 4. 面试攻防演练
- **项目自然切入**：随着我们系统从单次调用变成多轮工具 ReAct 和自愈重试流，以前一条扁平步骤数组完全没法排查复杂故障。我参照 OpenTelemetry GenAI 语义规范改造了整套追踪模型和界面：数据表引入 32 位 Trace ID 与 16 位 Span/Parent Span ID，把 LLM 推理、自愈重试和工具子调用串成完整层次树；前端做了一个复用组件，在全屏 Observatory 带时间轴瀑布回放、在对话检查抽屉里进紧凑树形查看，还支持导出标准 OTLP JSON。

- **攻防链 1（追踪树的数据一致性与权限安全边界）**
  - 首问：后端怎么把异步散落生成的几次大模型请求和几次工具调用，事后准确连成一棵父子树的？（*考察 Span 关联实现细节与并发边界处理。*）
  - 接招：每一条 assistant 消息的 ReAct 循环里，我在跟踪每轮 call metadata 时会明确打标当前所属的轮次（比如首次跟进、`react_round_2`、`react_round_3` 或 `context_shrink`）和工具执行所属的轮次。持久化进 Trace 之前会按 `id` 顺序依次建立根 Turn Span，再用 `round_parent_spans` 映射表记录每轮 LLM Span 的 `otel_span_id`；后续工具调用和紧跟发生的自愈重试直接引用同一轮或更新后的 `active_round` Span ID 作为 `parent_span_id`，从结构上锁死父子拓扑，不靠猜测时间戳排序。
  - 追问：如果这个系统后续还对外展示追踪或者给不同角色看，里面的费用金额（cost_cny）和敏感原文不会泄漏吗？（*考察追踪导出中的脱敏与权限治理思维。*）
  - 再接招：我们在序列化和 OTLP 导出入口统一做了规则裁剪：像特定受保护任务类型（比如 `project_autopilot`）或标准前端视图中，`serialize_span_node` 与 `summarize_trace_cache` 的 `redact_cost` 标志会把 `cost_cny` 与 `cache_savings_cny` 强制清零隐藏，只暴露延迟毫秒、Token 用量和 `retrieval.chunk_ids` 结构摘要；同时前后端组件绝不把完整原始源码大段直接灌进公开 Span 详情。

#### 5. 诚实边界
- 目前已实现完整的 OTLP/HTTP JSON 文档生成与浏览器本地文件导出（`/observatory/traces/{id}/otlp`），尚未内置后台主动向远端 OTLP gRPC Collector 推送的异步批处理导流器（保持零外部运维依赖）。
- 升级迁移前的历史旧 `TraceSpan` 行由于缺少 `parent_span_id`，在回放树中被干净归为根下深度 `0` 平级节点，并基于原 `id` / `short_code` 确定性派生合法 32/16-hex ID。

---

### 第 6 讲 · `G2` Prometheus /metrics 规范化暴露：守住标签基数红线、不拖垮主路径（P1）

**核心摘要**：基于 `prometheus-client` 独立注册表在个人版与公开版双应用暴露需 Owner Token 鉴权的 `/metrics`（`Cache-Control: no-store`），打通 HTTP QPS/耗时、LLM 请求/Token/Cache 节省额与 3 条 PostgreSQL 队列积压深度及最老等待年龄指标；把 404 与 UUID/短码动态路径强制折叠防基数爆炸，并同步补齐精简公共镜像允许清单。

#### 1. 痛点现场
- **故障场景**：系统日志虽然不少，但想往 Grafana 接入时发现根本没有 `/metrics` OpenMetrics 端点：看不清后台评测队列到底积压了多少条、卡住最老的那条等了多少秒，也不知道各家模型 5 分钟错误率与缓存省钱曲线；盲目上指标还最怕被人扫描 1 万个不存在的 `GET /api/random-123` URL 把时序库内存当场打爆！
- **根因剖析**：① Prometheus 指标如果直接把原生 `request.url.path` 当作 label，黑客扫一遍随机 URL 就会在内存产生无限个时间序列（High Cardinality OOM）；② 公开镜像构建受 `.dockerignore` 严格白名单管控，新增模块漏加白名单会在容器运行时直接 `ModuleNotFoundError`；③ 若队列深度刷新直接在 Gauge 上先 `clear` 再分步写，并发 scrape 会看到一瞬间的清零假跌落（torn reset）。
- **系统位置**：`server/app/api/metrics.py`（`GET /metrics`, `Depends(require_local_owner)`）→ `server/app/services/prometheus_metrics.py`（低基数归一、Gauge 原子快照、PG `lock_timeout='1s'` 安全采集）← `observability.py`（HTTP 中间件打点）& `llm.py`（`record_llm_call` 容错埋点）。
  - `Label Cardinality Explosion（标签基数爆炸）`：如果 URL 里携带上万个不同 ID 或恶意 404 探测路径并直接进 Prometheus Label，每个组合都会建新 Counter/Histogram，导致内存与抓取飙升崩溃。
  - `CollectorRegistry（独立注册表）`：新建专属注册表挂载业务指标，不与测试夹具或默认全局 Python GC 指标混杂冲突，还能同时输出标准 Prometheus 0.0.4 文本格式。
  - `Allowed-Status Pre-Filter（状态白名单收敛）`：队列深度只聚合 `QUEUED / RUNNING / RETRY_WAIT / FAILED` 等关注态，把历史几十万 `SUCCEEDED` 完结态过滤在 SQL `.where(status.in_(allowed))` 里。

#### 2. 方案与权衡
- **心智模型**：指标端点就像大楼总电表室：只允许物业管理员刷门禁卡进去看（Owner 鉴权 + no-store），看之前先把一万个零散租户门牌全部归到标准楼层类目里（防基数爆炸），抄表哪怕临时跳闸也绝不影响楼上正在做手术的大模型业务。
  1. `normalize_http_path` 在 `route_path is None and status_code == 404` 时直接归并为 `"/__unmatched__"`；其他路径按正则将数字 ID、UUID、12+ hex 与 `AM-xxxx` 短码统一坍缩为 `/{id}`。
  1. `refresh_queue_metrics` 对评估队列、项目分析队列和播客队列均在 `session.begin_nested()` 内下达 `SET LOCAL lock_timeout = '1s'` 且只查允许状态子集，全部先暂存进本地 dict 再同步 `.set(...)`，消灭并发 scrape 撕裂归零。
  1. `llm.py` 调用 `record_llm_call` 包在完整 `try ... except Exception: pass` 内部，观测异常 100% 与主推理业务物理隔离。
  1. 同步更新 `server/Dockerfile.seed.dockerignore`（放行 `!app/api/metrics.py`、`!app/services/prometheus_metrics.py`）和 `Dockerfile.seed` `test -f` 校验。

#### 3. 源码对照走读
**步 1：低基数 HTTP 路径归一与 404 折叠**（`server/app/services/prometheus_metrics.py` `L17-L19, L95-L103`）
```python
_PATH_ID_RE = re.compile(
    r'/(?:\d+|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'
    r'|[0-9a-fA-F]{12,}|[A-Z]{1,8}-[A-Za-z0-9]{4,})(?=/|$)'
)
def normalize_http_path(scope: Mapping[str, Any], status_code: int | None = None) -> str:
    route = scope.get('route')
    route_path = getattr(route, 'path', None) if route is not None else None
    if route_path is None and status_code == 404:
        return '/__unmatched__'
    raw = str(route_path or scope.get('path') or '/')
    templated = _PATH_ID_RE.sub('/{id}', raw)
    return templated[:120]
```
- `L17-L19`：锚定前缀斜杠 `/` 与尾界零宽断言 `(?=/|$)` 只替换整段路径参数，绝不误伤普通英文单词或前缀版本号（如 `/api/v1`）。
- `L99-L100`：任何未命中 FastAPI 路由的 404 请求一律坍缩成一个固定标签 `/__unmatched__`，免疫漏洞扫描器爆内存。

**步 2：受限状态快照汇总与 FastAPI/Public 双挂载**（`server/app/services/prometheus_metrics.py & server/app/api/metrics.py` `L165-L255 (service), L14-L21 (api)`）
```python
@router.get('/metrics', include_in_schema=False, dependencies=[Depends(require_local_owner)])
async def prometheus_metrics(session: AsyncSession = Depends(get_session)) -> Response:
    payload, content_type = await render_prometheus_metrics(session)
    return Response(
        content=payload,
        media_type=content_type,
        headers={'Cache-Control': 'no-store'},
    )
```
- `api/metrics.py:14`：路由装饰器通过 `dependencies=[Depends(require_local_owner)]` 复用平台最高级别 Owner Token 校验，未授权直接拒绝。
- `api/metrics.py:16-20`：`render_prometheus_metrics(session)`（`prometheus_metrics.py:252-255`）调用 `refresh_queue_metrics` 刷新队列深度与最老等待年龄后即时渲染返回，附 `Cache-Control: no-store` 防缓存。

#### 4. 面试攻防演练
- **项目自然切入**：除了单请求的 Trace 树，线上运维还需要宏观水位看板，所以我也用标准 prometheus-client 接入了 `/metrics` 端点，暴露 HTTP 请求分布、大模型各厂商延迟和缓存节省金额，以及三条后台任务队列的积压深度与最老滞留时长，同时特意上了标签基数防爆、短锁保护和公开镜像白名单校验。

- **攻防链 1（Prometheus 标签基数治理与多进程考虑）**
  - 首问：暴露 HTTP 请求耗时和路径标签时，最容易把线上 Prometheus 打挂的坑是什么？你们怎么挡的？（*考察一线线上可观测运维经验，即 High-Cardinality 控制。*）
  - 接招：最经典就是直接拿请求 Path 当 label：一来带数字 ID、UUID、短码就会撑出百万级序列，二来外网扫描器随便刷几个不存在的路径，所有 404 都会作为独立路径进内存。我们在 `normalize_http_path` 里优先取 FastAPI 匹配好的路由模板，同时用正则把数字/UUID/hex/短码全坍缩为 `/{id}`，并针对 `route is None and status == 404` 统统折叠到 `/__unmatched__`，保证路径标签基数严格收敛在一百以内。
  - 追问：如果在多 worker 进程架构下部署，单一进程的 `prometheus_client` Counter 会有什么限制？（*考察诚实的架构拓展边界与多进程演进方案。*）
  - 再接招：单进程内存 Counter 只反映当前 API 实例收到并处理的 HTTP 和网关请求，而独立背景进程 `project_worker` 的状态并不会自然合在 API 进程的 Counter 里。正因如此，我们把队列深度和滞留年龄做成了直接在 `/metrics` 查询 PostgreSQL 真相源的 `Gauge`，保证跨进程全局准确；未来扩到多副本 API 时可配置 `PROMETHEUS_MULTIPROC_DIR` 或直接靠 K8s ServiceMonitor 按 Pod 分别采集后 PromQL `sum` 聚合。

#### 5. 诚实边界
- `careerpilot_http_requests_total` 与 `careerpilot_llm_requests_total` 为 API 进程内 Counter，独立运行的背景 Worker 进程指标目前主要通过查询 PG 状态表的 `careerpilot_worker_queue_*` Gauge 与数据库 `agent_metrics` 汇聚呈现。
- 公开环境虽然已开放 `/metrics` 并接入白名单测试，实际抓取仍需要运维配置正确的 Owner bearer/header 凭证（刻意不开放匿名免鉴权抓取）。

---

## 4-D · 跨机零重付费、优雅排水与影子复评（F1 + F4 + D5）

### 第 7 讲 · `F1` 跨节点 PostgreSQL Outbox 防双付架构：Worker 被 kill -9 后另一台机器直接领走结果零重复调用（P1）

**核心摘要**：抛弃仅存于单机磁盘的文件 Outbox，在共享 PostgreSQL 落地 `assessment_step_outbox` 表（绑定 `(step_id, input_hash)` 唯一键、`fencing_token`、`result_sha256` 篡改校验与 ACK 门控 TTL 清理）；跨进程 `kill -9` 故障注入实测：节点 A 写出 Outbox 后被立即强杀，节点 B `8397.02ms` 完成接管，全流程付费 LLM 调用严格等于 `1` 次（`zero_double_pay_verified=true`）。

#### 1. 痛点现场
- **故障场景**：Worker 节点 A 刚花钱调用完大模型拿到 JSON 评分结果，正准备提交到任务步骤完成态时突然被 `kill -9` 拔网线或机器宕机。以前因为回执缓存在节点 A 的本地磁盘目录 `personal/assessment-outbox` 里，无共享存储的节点 B 或重启容器接管任务后压根看不到磁盘文件，如果强行自动重跑就会向大模型再付一遍钱！
- **根因剖析**：① 本地文件系统只绑定单节点宿主机生命周期，多副本 Worker 或容器重建后磁盘状态不可见；② 仅存数据库如果不带 `fencing_token` + `result_sha256` + `acknowledged_at` 三重锁，就无法抵御僵尸进程回写、数据篡改与过早清表丢失。
- **系统位置**：`server/migrations/20261203_f1_assessment_step_outbox.sql` (`assessment_step_outbox`) ↔ `server/app/services/assessment_worker.py`（`save_pg_outbox` / `recoverable_pg_outbox_in_session` / `sweep_pg_outbox`）→ `assessment_jobs.complete_step`（确认 ACK）。
  - `Transactional Outbox（事务发件箱）`：先在持久化库单独发件箱表里按幂等键落地昂贵外部调用的产物，哪怕下游状态发布崩溃，新接管者拿同一个 `input_hash` 直接取件而不重调外部 API。
  - `Fail-Closed Tamper Guard（校验防篡改闭门保护）`：落盘同步算好结果体的 `result_sha256`；恢复读取时重算一遍哈希，如果不匹配立刻 fail-closed 拒用，绝不采信受损 JSON。
  - `ACK-Gated TTL Sweep`：后台定时 `sweep_pg_outbox` 只删除 `acknowledged_at IS NOT NULL` 且超出保鲜窗口的记录——未确认 ACK 的救援箱记录哪怕设 `ttl_seconds=0` 也绝不删除。

#### 2. 方案与权衡
- **心智模型**：以前点完外卖（花钱调完大模型）把小票塞进 Node A 前台抽屉，结果 A 断电着火，新来的 B 前台打开空抽屉只好花钱再点一单；现在小票直接上传大楼云端总账房并盖防伪印章（`result_sha256`），B 接班先查账房就能直接端菜上桌。
  1. `save_pg_outbox` 在拿到付费 Judge 返回并提交到步骤最终状态前，先把结果用 `(step_id, input_hash)` 写入 `assessment_step_outbox`（带代次与 `fencing_token` 约束防止僵尸节点乱盖）。
  1. `recoverable_pg_outbox_in_session` 在后续接管者 `execute_claim` 预查阶段取出同 `step_id + input_hash` 记录，严格校对 `result_sha256` 与 `generation` 一致后直接返回给发布分支，`request_started=False`、外部调用数为 0。
  1. 最终状态机 `complete_step` 推进到 `SUCCEEDED` 时在同一原子提交中回填 `acknowledged_at = now()`，只有已 ACK 的老箱记录才会在超越 TTL 后被清理。
  1. 原本的本地磁盘 Outbox 仅保留为测试注入显式覆盖文件夹的兼容镜像，生产默认关闭，实现彻底无状态多机横向扩缩。

#### 3. 源码对照走读
**步 1：save_pg_outbox 幂等写入与 result_sha256 防篡改摘要**（`server/app/services/assessment_worker.py` `L57-L168`）
```python
async def save_pg_outbox(factory, claim, result: dict) -> dict:
    raw_hash = hashlib.sha256(_canonical_json(result).encode('utf-8')).hexdigest()
    # ON CONFLICT (step_id, input_hash) upsert guarded by generation & unacknowledged check
    ...
```
- `L57-L125`：用确定性规范化 JSON 算 64 位 SHA-256；仅当未 ACK 或升级 `generation` 时允许安全更新，保留首写身份。
- `L128-L165`：`recoverable_pg_outbox_in_session` 查行后重新校验 `generation` 与 `result_sha256`，哪怕半 bit 不符直接 fail-closed 丢弃。
- `L169-L199`：`sweep_pg_outbox` 条件严格带 `.where(AssessmentStepOutbox.acknowledged_at.is_not(None), ...)`，未确认接管记录绝不清理。

**步 2：execute_claim 接管优先级与零本地磁盘默认行为**（`server/app/services/assessment_worker.py` `L670-L725`）
```python
local_mirror = OUTBOX_ROOT != _DEFAULT_OUTBOX_ROOT
prefetched_pg = await recoverable_pg_outbox_in_session(session, claim)
if recovered is not None:
    result = recovered  # 0 LLM calls!
else:
    if unknown:
        raise AssessmentJudgeError('OUTCOME_UNKNOWN', ...)
    result = await evaluate(claim, cfg, repair)
    identity = await save_pg_outbox(factory, claim, result)
```
- `L670-L672`：仅单次会话查询阶段就把 PG Outbox 记录顺带预取出来，不增加额外轮询成本。
- `L700-L705`：只有 PG 也没存着可靠回执、且之前记为 `OUTCOME_UNKNOWN` 时才拒绝对撞并提示人工显式确认恢复。
- `L707`：付费调用刚拿到结果立刻先存 PG Outbox 再进入最终计分状态推进，堵死两步之间宕机丢包窗口。

#### 4. 面试攻防演练
- **项目自然切入**：针对长耗时大模型批改任务的多节点容灾，我把单机磁盘发件箱升级成了基于 PostgreSQL `assessment_step_outbox` 的共享事务 Outbox 架构。用 `(step_id, input_hash)` 做唯一键、叠加 `fencing_token` 防僵尸回写、SHA-256 验签和 ACK 门控 TTL，我们用真实多进程 `kill -9` 故障注入测过：节点 A 拿到评分后强杀，干净的节点 B 在 8.4 秒完成接管且付费 LLM 总调用严格为 1 次。

- **攻防链 1（为什么要 Outbox 与 Fencing Token 而不是直接靠分布式锁）**
  - 首问：不是已经有租约（lease）和数据库行锁了吗？为什么还需要独立 Outbox 表再加一个 `fencing_token`？（*考察 Distributed Systems 对锁/租约失效边界与外部系统幂等的深刻理解。*）
  - 接招：锁和租约只能保护数据库自己，保护不了外部公网 HTTP 模型调用！如果 A 节点拿到锁后 GC STW 了 50 秒、租约到期被 B 接管，同时 A 苏醒前刚好调完收费 API，如果没在持久化 Outbox 记录结果并加单调递增的 `fencing_token`，就会出现「A 的旧结果晚到盖掉 B」或者「A 在落库前挂了导致 B 不知情再付一遍钱」。PG Outbox 解决「A 挂前拿到的收费结果给 B 用」，`fencing_token` 解决「过期老僵节点永不篡改新状态」。
  - 追问：如果发件箱表一天天涨大，怎么清理才既节省空间又绝不会误删一个还没完成提交的救命结果？（*考察数据生命周期清理与状态机安全边界。*）
  - 再接招：我们在 `assessment_step_outbox` 上设计了 `acknowledged_at` 字段：只有当 `assessment_jobs.complete_step` 在同一事务中确定把评分结果、证据和快照全部安全写入主表后，才盖戳更新 `acknowledged_at`。后台的 `sweep_pg_outbox` 只清理 `acknowledged_at IS NOT NULL` 且过期超出 TTL 的历史记录；哪怕 `ttl_seconds=0`，未 ACK 的记录一行都不准删。

#### 5. 诚实边界
- 若崩溃发生在外部 HTTP 请求正在飞往供应商、但**尚未收到响应**的窗口内，由于无结果可存 Outbox，系统诚实遵循安全原则停留在 `OUTCOME_UNKNOWN` 等待人工恢复而不擅自重试扣费。
- 当前单机本地部署依然完全可用同一套 PostgreSQL Outbox，多副本 Worker 部署只需共用同一 PostgreSQL 实例即可天然跨机生效。

---

### 第 8 讲 · `F4` 优雅关停与在途租约秒级释放：滚动发布不杀半截任务、超时即刻放租不干等 3 分钟（P1）

**核心摘要**：实现 Worker `SIGINT`/`SIGTERM` 双阶信号与 Windows 协同 `--stop-file` 优雅排水、API `lifespan` 四路后台任务并行收尾、预调用（Pre-RPC）无损回退 `QUEUED` 以及超排水窗口即时释放租约；基准实测：短任务收到关停信号后 `934.82ms` 零丢失完结（不再领新单），慢任务超 250ms 排水窗口后 `492.35ms` 立刻释租（对比原先 `45,000ms / 180,000ms` 被动租约过期快 **91x–365x**）。

#### 1. 痛点现场
- **故障场景**：每次升级重启后端或后台 Worker：如果正在跑一个 0.5 秒就能算完的小评分，一刀切 `kill` 直接让它白算转成失败；如果正在跑一个要等 120 秒的项目全库分析，被强杀后由于没人主动清 DB 租约，接班新 Worker 被迫死等满 **180 秒**（3 分钟！）租约自然过期才敢处理该任务，而同时 API 里的后台对话/导入任务也随着容器停机无声失踪卡在 `RUNNING`/`PARSING`！
- **根因剖析**：① Worker 进程之前完全没有安装 `SIGTERM`/`SIGINT` 信号槽与 Windows 协同停机标志轮询，循环无视停机请求；② 拿到租约之后、刚要发起外部 RPC 前的窗口期若遇关停，只会直接放任死跑或标坏，缺乏无损还回 `QUEUED` 的 `release_step`；③ `docker-compose` / `Dockerfile` 缺乏足够的 `stop_grace_period`（需大于 Uvicorn `--timeout-graceful-shutdown` + lifespan 并行排水预算）。
- **系统位置**：`project_worker.py`（信号/`stop-file` + `_run_drainable` + `WorkerHeartbeat(step_id=None)`）↔ `assessment_jobs.release_step` & `project_jobs.release_step` ↔ `main.py` lifespan 并行关停（`study_chat`, `bank`, `question_generation`, `live_exam_tasks`）↔ `docker-compose.yml` / `Dockerfile` / `deploy/personal-processes.ps1`。
  - `Graceful Drain Window（排水窗口 `--drain-timeout`）`：收到第一次 `SIGTERM` 后给当前在途步骤留出一段体面收尾的时间；窗口内完结则零损失，超时立刻取消释租让位，收到第二次信号则当场强取消。
  - `Pre-RPC Release（外呼前无损退单）`：从领租约到真正往公网发 HTTP 请求之间，先检查 `_CURRENT_STOP_EVENT`；若已触发停机则直接退回 `QUEUED` 并撤销计数扣减，免掉 1 次不必要停机报错。
  - `Grace-Period Hierarchy（超时层级不等式）`：外层容器宽限（Docker `35s` / Win `12s`）必须严格大于内层进程排水上限（Uvicorn `30s` + API 并行 lifespan `5s` / Win worker `--drain-timeout 8`），绝不允许外层先用 `kill` 截胡。

#### 2. 方案与权衡
- **心智模型**：好比餐厅快打烊时拉上门口牌子（「停止接新客」）：还没点单刚入座的客人礼貌劝退排到明早第一桌（Pre-RPC 回 `QUEUED`），已经下锅 8 秒钟能端上的菜让厨师颠两勺出锅完结（排水成功），而一锅得炖三小时的老母鸡则立刻关火封存锅贴上标签让早班接手，绝不等熄灯强拔电闸！
  1. `project_worker.py` 注册 `SIGINT`/`SIGTERM` 处理器（首次置 `stop_event`，加 `stop_triggered` 同步标志防高频连发误漏后二次置 `force_cancel`），并在 Windows 同步运行 `--stop-file` 文件哨兵轮询；通过 `_CURRENT_STOP_EVENT` `ContextVar` 无侵入透传进 `execute_claim`，完好兼容既有位置参数测试替身。
  1. `assessment_jobs.release_step` & `project_jobs.release_step` 使用 `fencing_token` 校验归属后把尚未外呼的步骤安全退回 `QUEUED` 并回滚 `attempt_count` / `model_calls`。
  1. API `main.py` 在 `lifespan` `finally:` 用 `asyncio.gather(..., return_exceptions=True)` 并发收拢 4 路后台任务池（最长 5s）并与 Docker `stop_grace_period: 35s` / `--timeout-graceful-shutdown 30` 对齐；`bank.py`、`question_generation.py` 与 `study_chat.py` 捕获 `CancelledError` 时先保存 ID 并在 `asyncio.timeout(2)` 内重建会话把任务与 `Trace` 清晰标为中断/失败后正确 `raise`。
  1. Windows 启动脚本遵循外长内短：`--drain-timeout 8` 配合 `[double]$GracefulSeconds = 12`（4s 安全余量），不让外层先强杀。

#### 3. 源码对照走读
**步 1：_run_drainable 双阶段信号等待与 ContextVar 透传**（`server/app/project_worker.py` `L223-L289, L552-L555`）
```python
proj_token = _CURRENT_STOP_EVENT.set(stop_event)
assess_token = assessment_worker._CURRENT_STOP_EVENT.set(stop_event)
done, _ = await asyncio.wait({task, stop_waiter}, return_when=asyncio.FIRST_COMPLETED)
if task in done:
    return await task
if drain_timeout_seconds > 0:
    await asyncio.wait(wait_targets, timeout=drain_timeout_seconds, return_when=asyncio.FIRST_COMPLETED)
if task.done():
    return await task
task.cancel()
await asyncio.gather(task, return_exceptions=True)
```
- `L246-L247`：同时设置项目与评测两份 `ContextVar`，无论正在跑批改还是项目分析都能感知 `stop_event`。
- `L254-L259`：若在外层被提前取消也会同步 cancel 内部 `task`，不漏野任务。
- `L275-L284`：`wait_targets` 同时监听完成与 `force_cancel_event`（二次信号即时取消）；超时即刻触发内层 `CancelledError` 2s 速释租约。
- `L552-L555`：退出 `serve()` 前把 `WorkerHeartbeat.current_step_id` 设为 `None`，避免运维面板看到僵尸运行中指标。

**步 2：Pre-RPC 无损放单 release_step 与 API 并发寿命池关停**（`server/app/services/assessment_jobs.py & server/app/main.py` `L223-L236 (assessment_jobs), L98-L106 (main.py)`）
```python
async def release_step(session, claim):
    step, run = await owned(session, claim)
    if not step: await session.commit(); return False
    step.status = 'QUEUED'; step.lease_owner = None; step.lease_expires_at = None
    step.next_retry_at = None; step.attempt_count = max(0, step.attempt_count - 1)
    await session.commit(); return True
```
- `assessment_jobs:225`：靠 `owned(session, claim)` 校验 `fencing_token` 和 `lease_owner`，绝不误改已易主的步骤。
- `project_jobs:273`：项目分析同步把 `run.usage['model_calls']` 减回去，不冤枉扣调一次调用预算额度。
- `main.py:99-105`：`asyncio.gather` 并行排空 4 条池子，把 worst-case 收口压到 ≤5 秒以契合 Docker `35s` 优雅退场窗。

#### 4. 面试攻防演练
- **项目自然切入**：在滚动升级和日常重启后台 Worker 与 API 服务时，我补全了从容器编排到进程内协程的全链条优雅排水方案：Worker 捕获 `SIGTERM` / Windows 协同 `stop-file` 后立刻拒领新任务；还未发起外部 RPC 的无损退回 `QUEUED`；已起飞短任务给排水窗口跑完零丢失；慢任务超出预算则在半秒内立即主动放租标 `OUTCOME_UNKNOWN`（对比原先被动等 45s/180s TTL 提速 91x–365x），同时保证 Docker 宽限永远大于进程内部超时。

- **攻防链 1（优雅排水时的状态机一致性与超时契约）**
  - 首问：收到 `SIGTERM` 关停正在运行的大模型评分 Worker，如果不马上杀进程，等一会之后到底怎么决定该放过还是强制取消？（*考察关停时各阶段精确分界点（Pre-RPC vs Mid-Flight Fast vs Slow Timeout）。*）
  - 接招：分成三段严格分叉：① 先置全局 `stop_event`，主循环下一秒就不许再领任何新步骤；② 如果当前步骤刚拿租约，还在本地读 DB/校验配置没真发出外部 HTTP 调用（Pre-RPC 检查点），通过 `release_step` 撤销 `attempt_count` 原样放回 `QUEUED`；③ 如果请求已发出：进入固定 `--drain-timeout` 等待窗，实测 350ms 左右短请求直接在 `934.82ms` 顺利跑完落盘 `SUCCEEDED`；若超 250ms–8s 仍未结束，立即 cancel 任务并在 2 秒内带超时将租约清零标记 `OUTCOME_UNKNOWN`，实测 492ms 就能释放锁给新节点接管，完全避免干等 180 秒 TTL。
  - 追问：容器里配 `--timeout-graceful-shutdown 30`、Docker `stop_grace_period: 35s`，这几个超时数字之间的数学约束是什么？（*考察生产发布配置耦合关系调优能力（而非背数字）。*）
  - 再接招：核心约束是「外层强杀时限 > 所有内层排水上限之和」：Uvicorn 用满 30 秒等存量 HTTP/SSE 请求退出后，才会进 FastAPI 的 `lifespan finally`；以前 4 个后台池如果串行各等 5 秒就要 17 秒，30+17=47s 必然在 35s 被 Docker 发 `SIGKILL` 强杀导致连接未正常 close！所以我既把 `lifespan` 里的 `live_exam`/`study_chat`/`import`/`generation` 改成 `asyncio.gather` 并发 5s 收口，确保 30+5 <= 35s，又把 Windows 脚本改成外 `12s >` 内 `8s`。

#### 5. 诚实边界
- 若宿主机停机命令不经过协同信号直接拔电源或发 `SIGKILL`（`kill -9`），应用层信号句柄无法执行，此时依靠共享 PG Outbox 与租约 TTL 兜底。
- Windows 平台上子进程不完整支持 POSIX `SIGTERM` 语义，本地守护脚本采用独立 `--stop-file` 文件旗标配合进程启停锁（`Enter-CareerPilotWorkerLock`）协作通知。

---

### 第 9 讲 · `D5` 只读影子复评系统（Shadow Judge）：改 Prompt/换模型先做增量对照组，一比特不碰正式分（P1）

**核心摘要**：产品化上线 `POST /exams/{id}/shadow-review`（受模型限流器护航）、只读服务 `shadow_judge.py` 与诊断报告页 `ShadowJudgePanel.tsx`；即便遇到被 `CONFIG_CHANGED` 或 `NON_OFFICIAL_PUBLICATION` 锁死的历史试卷，也能用新配置只读重评对照逐题分差与 Verdict 一致率；36 题 Golden Set（SHA-256 `5bd59ac4...`）基线 MAE `0.0`/一致率 `100%` 对照 `+1` 偏移 MAE `21.84`/一致率 `55.56%`，正式数据库成绩/能力快照 100% 不可变。

#### 1. 痛点现场
- **故障场景**：工程师想升级新版评卷 Prompt 或换个更强的 Judge 模型（比如对比 `default` 与 `study_strong` 路由），迫切想知道「针对之前那批真实考过的历史试卷，新裁判到底比老裁判松了多少、哪些题裁决翻转了」，但又怕一跑重评就顺手改掉了学生原本的正式总分、能力快照和错题证据，而且历史试卷还常常因为模型配置变化被正式评分机拒绝（`CONFIG_CHANGED`）！
- **根因剖析**：正式评分管道（`assessment_worker` / `assessment_jobs`）职责是强一致写回 `Exam.score`、`ExamAnswer.points`、`Evidence` 与 `CompetencySnapshot`，且严格拦截模型版本变更；以前缺乏一套彻底旁路（Bypass Official Mutation）、仅将结构化对照指标写进审计元数据并带上不可变证明的 Shadow Review 通道。
- **系统位置**：`web/src/components/ShadowJudgePanel.tsx`（诊断报告页挂载，支持选路由/跑复评/历史切换）→ `exams.py` (`POST /exams/{id}/shadow-review` 受限流保护 + `GET /shadow-reviews`) → `shadow_judge.py`（`run_shadow_exam_review` + `summarize_shadow_deltas`）。
  - `Read-Only Shadow Evaluation（只读影子复评）`：拿线上的真实考卷输入新模型或新 Prompt 重评算分，只输出对比差值报表，绝对禁止碰正式总分、能力画像与错题证据。
  - `Verdict Agreement & ±1pt Rate`：对照核心校准指标：除了看总分 MAE，还核对「PASS/FAIL/PARTIAL 裁决是否翻转」以及逐题打分差是否在 1 分允许容差内。
  - `use_cache=False（影子防缓存假象）`：跑 Shadow 校准时默认关闭评分缓存（C3），防止查出旧缓存导致两条对照线虚假地呈现出 100% 一致。

#### 2. 方案与权衡
- **心智模型**：好比法官审新案试行一套新版量刑参考表（Shadow Judge）：先拿过去 36 份已经归档生效的卷宗私下对照重新算一遍量刑，看看哪件差了 2 年、哪件罪名定性变了；无论算出来差异多大，原判生效档案一页不改！
  1. 端点挂载模型限流器（`POST /exams/{id}/shadow-review`），先校验考卷状态合规（`COMPLETED`/`SCORING_FAILED`/`NEEDS_REVIEW`/`FROZEN` 等），允许携带明确标志的 `config_changed_detected` 与 `non_official_source`。
  1. 收集只读题目快照并 `ensure_revision` 后**显式 `session.flush()` 释放读写阶段锁边界**再顺序调 `evaluate(..., use_cache=False)`，同时为每题记 Trace span。
  1. 通过 `summarize_shadow_deltas` 计算 `official_score_100`、`shadow_score_100`、`mean_abs_error`、`max_abs_error`、`verdict_agreement_rate` 与 `within_1pt_rate`。
  1. 死守核心不变量：仅写回审计 `Trace` 与 `Exam.summary['shadow_reviews']` 有界历史切片，绝不触碰 `Exam.score`/`status`/`gained_points`/`ExamAnswer`/`CompetencySnapshot`。

#### 3. 源码对照走读
**步 1：只读影子复评核心管道与不变量护栏**（`server/app/services/shadow_judge.py` `L113-L151, L201-L260, L325-L338`）
```python
config_changed = bool(
    run is not None and ((run.model_fingerprint and run.model_fingerprint != current_fp)
    or (run.judge_version and run.judge_version != JUDGE_VERSION))
)
await session.flush()  # release locks before slow LLM evaluation
...
existing_summary['shadow_reviews'] = history[-MAX_STORED_SHADOW_REVIEWS:]
# CRITICAL INVARIANT: Only assign `exam.summary`; NEVER touch `exam.score` / `ExamAnswer`.
exam.summary = existing_summary
```
- `L207-L213`：诚实探测并记录 `config_changed_detected`，给前端面板提示对照条件变化，但不像正式引擎那样直接报错拒算。
- `L239`：发起外部网络评分前强制 `flush()` 提交/释放前期写入锁边界。
- `L335-L336`：白纸黑字只修改 `exam.summary` 元数据切片，并在隔离 PG 回归中逐列校验官方分与快照 100% 不变。

**步 2：前端 ShadowJudgePanel 对照表与不可变证明徽章**（`web/src/components/ShadowJudgePanel.tsx` `L80-L157, L158-L250`）
```python
<select value={route} onChange={(e) => setRoute(e.target.value === 'study_strong' ? 'study_strong' : 'default')}>
  <option value='default'>{t('study.shadowJudgeRouteDefault')}</option>
  <option value='study_strong'>{t('study.shadowJudgeRouteStrong')}</option>
</select>
<span className='shadow-judge-immutable'>{t('study.shadowJudgeImmutableProof')}</span>
```
- `L95-L106`：工程师可直接在页面选标准路由或强模型路由现场重跑对照，无需手工敲 CLI 脚本。
- `L148-L156`：当考卷曾遇 `CONFIG_CHANGED` 或 `NON_OFFICIAL_PUBLICATION` 时自动弹出清晰横幅提示参考语境。
- `L214-L249`：逐题列出原判分/裁决、影子分/裁决、`Δ` 增减高亮色以及影子推理理由。

#### 4. 面试攻防演练
- **项目自然切入**：每次做 LLM-as-a-Judge 的 Prompt 迭代或换强弱模型时，行业里常缺线上安全回归渠道。我基于已经冻结的 36 题黄金标定集加上了产品级只读 Shadow Judge 系统：既能在页面上选更强路由对照查看 MAE、Verdict 一致率与逐题差值，又能如实放行被 `CONFIG_CHANGED` 挡住的历史试卷并死守官方成绩 0 写入。

- **攻防链 1（如何确保 Shadow Evaluation 绝不污染正式数据且不虚构假一致）**
  - 首问：如果这套系统正跑着线上用户的正式评卷和 Shadow 复评，你怎么从代码和测验上百分百确认 Shadow 没悄悄改动用户的成绩或统计面板？（*考察线上 A/B / Shadow 系统的隔离写护栏设计。*）
  - 接招：有四层硬隔离：① API 和服务层走独立函数 `run_shadow_exam_review`，完全绕开官方 `assessment_jobs.complete_step`、`Evidence` 写库和 `CompetencySnapshot` 发布器；② 函数内用独立只读 payload (`shadow_run_id=0`)，最后只赋值 `exam.summary['shadow_reviews']` 有界列表，严禁写入 `Exam.score`/`status`；③ 评测时强制传 `use_cache=False` 避免复用既有评分结果缓存制造虚假一致；④ 我们的测试与基准里直接从隔离 PG 重新读取考前/考后总分与 `Evidence` 行数验证 0 变更。
  - 追问：如果一次影子复评要跑十几道开放题，请求一直捏着数据库事务和行锁等待公网 LLM 返回，岂不是把整张考卷表锁死？（*考察生产环境下长耗时外部 RPC 与数据库事务边界的拆分能力。*）
  - 再接招：我们在进并发/逐题调用外部 Judge 模型前先刻意完成了只读输入快照装配并调用 `await session.flush()` 解耦读写事务边界，再顺序执行 `evaluate()` 与写 Trace；端点自身挂上 LLM 限流策略保护全局吞吐。此外把所有历史被 `CONFIG_CHANGED` 或非正式标签锁住的卷宗都放行进来做定量比对，实测历史卷官方分 `65.0` 保持恒定同时能精准呈现影子新分 `87.5` 与逐题 `+Δ` 解释理由。

#### 5. 诚实边界
- 基准脚本里比较基准与宽松 `+1` 偏移时（MAE `0.0 → 21.84`，裁决一致率 `100% → 55.56%`）使用确定性可控评审桩演示敏感度；连接真实外部公网模型后同样流程可直接对比新旧模型分差。
- `Exam.summary['shadow_reviews']` 按保留上限裁剪最新历史次（`MAX_STORED_SHADOW_REVIEWS`），防止高频重复点击无限制膨胀行内 JSONB 体积，同时全量 Trace 留在 `traces` 表可查。

---
