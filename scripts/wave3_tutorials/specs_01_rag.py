"""Wave 3 Tech-Tutor Specs — Track 3-B: Hybrid RAG & Joint Memory Ranking (A1, A6)."""
from __future__ import annotations

SPECS_RAG = [
    {
        "id": "A1",
        "group": "轨道 3-B · 结构化切块与四阶段 Hybrid RAG",
        "priority": "P0",
        "title": "A1：拒绝一刀腰斩！给碎纸片钉上「户口本页眉」的四阶段混合检索引擎",
        "meta_note": "PR #102 (187691a) · server/app/services/hybrid_rag.py · Recall@12 0.6379 → 0.9899",
        "one_line_soul": (
            "先按 Markdown 标题和代码语法树做「按骨缝庖丁解牛」切块，给每张切片钉上父子上下文页眉，"
            "再用 jieba 词法 BM25 + pgvector HNSW 向量双路召回经 RRF(k=60) 融合与 Cross-Encoder 精排门控，"
            "把资料库 Recall@12 从 0.6379 拉升到 0.9899，同时无答案拒答率保持 100%。"
        ),
        "reassurance": (
            "别被 BM25、HNSW、RRF、Cross-Encoder 四个英文缩写吓住！咱把整套 RAG 想象成「大医院病历档案室找病历」："
            "以前是拿菜刀把病历本拦腰砍断、只靠ctrl+F搜原词；现在是按科室章节拆页、每页盖上病人姓名章，"
            "再派「字面管理员」和「懂行老护士」分头找前 50 份，最后请「主任医师」逐份核对打分。听完这讲，面试官问任何 RAG 消融细节你都能对答如流！"
        ),
        "map_position": (
            "位于聊天取证主链路（study_chat_context.py → hybrid_rag.retrieve_library_hybrid）与 Agent 只读工具"
            "（search_bank）的最底层引擎，直接决定送进大模型上下文窗口的参考资料准不准、全不全。"
        ),
        "svg_diagram": """<svg viewBox="0 0 900 280" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="A1 四阶段混合检索流水线">
  <rect x="8" y="8" width="884" height="264" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="42" width="185" height="196" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="116" y="70" text-anchor="middle" fill="#1e3a8a" font-size="14" font-weight="bold">① 庖丁切块 + 户口本页眉</text>
  <text x="36" y="98" fill="#334155" font-size="12">• Markdown 按 #/##/QA 切</text>
  <text x="36" y="120" fill="#334155" font-size="12">• 代码按 AST 类/函数切</text>
  <text x="36" y="142" fill="#0f6251" font-size="12" font-weight="bold">• 注入 [来源|文档|领域|章节]</text>
  <text x="36" y="166" fill="#64748b" font-size="11.5">content_sha256 增量同步</text>
  <text x="36" y="188" fill="#64748b" font-size="11.5">落表 search_chunks</text>
  <text x="225" y="142" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="242" y="34" width="205" height="92" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="344" y="60" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">②A 字面管理员 · BM25</text>
  <text x="256" y="84" fill="#064e3b" font-size="12">jieba 分词 → PG tsvector GIN</text>
  <text x="256" y="106" fill="#064e3b" font-size="12">专抓精确专有名词 Top-50</text>
  <rect x="242" y="152" width="205" height="92" rx="12" fill="#f5f3ff" stroke="#c4b5fd"/>
  <text x="344" y="178" text-anchor="middle" fill="#5b21b6" font-size="13.5" font-weight="bold">②B 懂意老护士 · HNSW</text>
  <text x="256" y="202" fill="#4c1d95" font-size="12">256d 语义向量 → pgvector HNSW</text>
  <text x="256" y="224" fill="#4c1d95" font-size="12">专抓口语同义改写 Top-50</text>
  <text x="464" y="142" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="482" y="68" width="172" height="142" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="568" y="96" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">③ 民主计票 · RRF(k=60)</text>
  <text x="494" y="124" fill="#78350f" font-size="12">1/(60 + rank_bm25) +</text>
  <text x="494" y="144" fill="#78350f" font-size="12">1/(60 + rank_dense)</text>
  <text x="494" y="172" fill="#92400e" font-size="11.5">免调参消除不同量纲冲突</text>
  <text x="670" y="142" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">➜</text>
  <rect x="688" y="42" width="188" height="196" rx="12" fill="#fff1f2" stroke="#fda4af"/>
  <text x="782" y="70" text-anchor="middle" fill="#9f1239" font-size="13.5" font-weight="bold">④ 主任把关 · 精排门控</text>
  <text x="700" y="98" fill="#881337" font-size="12">真神经 Cross-Encoder 精排</text>
  <text x="700" y="122" fill="#881337" font-size="12">Sigmoid 阈值 (Dev 40 题标定)</text>
  <text x="700" y="150" fill="#be123c" font-size="12" font-weight="bold">Blind Recall@5: 0.8780</text>
  <text x="700" y="172" fill="#be123c" font-size="12" font-weight="bold">多轮 Recall@12: 0.9167</text>
  <text x="700" y="196" fill="#0f6251" font-size="11.5" font-weight="bold">超纲空引精确率: 100%</text>
</svg>""",
        "diagram_caption": "图注：v1 骨架（archive_v1_synthetic/rag-a1-ablation-20261202.json 已归档）已于第 5 波 A8/A9/A11 升级为真多格式父子索引 + 精确 Okapi BM25 + 512d ONNX HNSW + 真 Cross-Encoder；160 篇 / 2,028 子块零泄题 Blind Test 实测见 docs/benchmarks/rag-a1-industrial-v2-20261203.json。",
        "jargon_dict": [
            ("Parent-Child Contextual Header（父子上下文页眉）", "切出来的每张小卡片开头强行印上「来自哪篇文档、哪个章节标题」，防止小卡片里写一句「它会导致死锁」却没人知道「它」是谁。"),
            ("AST（抽象语法树）切块", "切 Python 代码时不按固定字数硬剁，而是顺着 class 和 def 函数边界整块拆下，绝不把一个函数劈成上下两半。"),
            ("Okapi BM25（精确词法打分）", "v1 早期仅用 PostgreSQL `ts_rank_cd`，第 5 波 A9 已升级为真正维护语料 IDF 与长度归一的精确 Okapi BM25，遇到专有名词一抓一个准。"),
            ("pgvector HNSW (512d 真神经向量)", "PostgreSQL 里的多层高速公路向量索引：v1 曾用 256 维自指哈希向量占位，第 5 波 A8/A9 已替换为真 ONNX 神经网络 512 维稠密向量 + `hnsw.iterative_scan`，就算用户用口语同义改写也能精准召回。"),
            ("RRF（倒数排名融合，k=60）", "BM25 打分可能是 8.5，向量余弦是 0.82，俩分数没法直接相加；干脆只看各自排第几名，按 1/(60+名次) 折算成选票相加。"),
            ("Cross-Encoder Rerank（真神经网络交叉编码精排与阈值门控）", "v1 早期曾用 9 权重启发式公式占位，第 5 波 A9 已替换为真 ONNX Cross-Encoder，并在独立 40 题 Dev 集标定 Sigmoid 阈值，低于阈值直接拒答。"),
        ],
        "core_triple": {
            "metaphor": (
                "你就想咱整理一本 500 页的《内科诊疗手册》。外行做法是每隔 500 字闭着眼咔嚓剪一刀——结果第 3 页只剩半句「每次注射 5 毫升」，"
                "病人是谁、治什么病全留在上一页！我们的做法是：顺着小节标题剪开，且在每张纸条顶端盖个红章写明"
                "「[面经 | 字节二面 | Redis | 缓存击穿]」，再去双路查找。"
            ),
            "story": [
                "改造前（词法基线阶段），长面经无结构化切块、源码按 8000 字硬切，长文档后半截的追问细节极易丢失或失配。",
                "更糟的是，候选人用大白话搜「怎么防止后台任务崩溃后重复扣用户的钱」，库里明明有篇讲「Assessment Outbox 幂等重放」的笔记，因为字面没出现原词，词法检索在口语同义改写子集上直接交了白卷（`colloquial_paraphrase` Recall@12 为 `0.0000`）！",
                "A1 先搭起了父子上下文切块 + 增量落库 + 双路 RRF + 精排门控四阶工程骨架；随后第 5 波（A8/A9/A11）彻底清零 v1 的 `ts_rank_cd`、256 维哈希与 9 权重伪精排（旧 72 题报告已归档至 `archive_v1_synthetic/`），在 160 篇跨领域多格式文档（1,030 父块 / 2,028 子块）与 100 题 SHA-256 锁定零泄题盲测集上，五阶实测取得 Recall@5 `0.8780`、多轮代词追问 Recall@12 `0.9167`、超纲空引精确率 `1.0000`、跨租户泄漏 `0`！",
            ],
            "eng_summary": (
                "记住这句话：工业级 RAG 的上限由「切块语义完整性（Contextual Chunking）」决定，"
                "召回率下限由「词法 BM25 + 稠密向量 HNSW 的 RRF 互补召回」托底，而防幻觉能力由「Cross-Encoder 阈值拒答门控」守住。"
            ),
        },
        "slow_dives": [
            {
                "title": "慢放 1：为什么 BM25 分数和向量余弦相似度绝对不能直接加权相加（比如 0.5*BM25 + 0.5*Cosine）？",
                "spoken_walkthrough": [
                    "你可能第一反应会觉得：一个词法分、一个向量分，各乘 0.5 加起来不就完了吗？但真相恰恰相反，这在生产环境会立刻翻车！",
                    "因为 BM25 的分数是没有固定上界的（短句命中冷门词能飙到 12 分，常见词可能只有 0.8 分），而余弦相似度永远卡在 -1 到 1 之间。一旦直接线性相加，BM25 稍微波动一下就把向量分彻底淹没了。",
                    "采用 RRF（`1/(60 + rank)`）只认名次不认原始分值：排第 1 拿 `1/61 ≈ 0.0164` 分，排第 2 拿 `1/62 ≈ 0.0161` 分。如果一篇切片在两路都排前五，选票叠加立刻稳居榜首；而且常数 `k=60` 平滑了头部第 1 名和第 3 名的微小抖动，零超参调优就能跨领域稳定工作。",
                ],
                "golden_quote": "BM25 无界对阵 Cosine 有界属于量纲失配；RRF(k=60) 用次序统计量替代原始分值归一化，是零调参且对离群分值最鲁棒的异构融合方案。",
            },
            {
                "title": "慢放 2：为什么加了切块 BM25 和向量检索后，「超纲乱问」空引精确率一度跌到 50%？怎么靠精排救回 100%？",
                "spoken_walkthrough": [
                    "注意啊，重点来了！实测消融数据里藏着一个极真实的工程教训：词法基线在 14 道超纲无答案题上的空引精确率原本是 `0.8571`，但上了 `chunked_bm25` 和 `hybrid_rrf` 后，高召回副作用直接把超纲空引精确率砸到了 `0.5000`！",
                    "为什么？因为细粒度切块和稠密向量是个「老好人」——哪怕你问超纲题，它也会在题库里硬挑出局部擦边词或距离最近的切片塞给大模型，引发强行附会幻觉。",
                    "所以在第四阶段神经 Cross-Encoder 逐对精排后，我们在物理隔离的 40 题 Dev 集上标定 Sigmoid 相关度门槛（绝不在盲测集上调参）：低于门槛的候选一律清退，在 100 题 Blind Test 的纯中文超纲题上稳稳守住 `1.0000` 空引精确率（零污染），同时把前 5 召回推高到 `0.8780`！",
                ],
                "golden_quote": "切块与向量双路天然偏向高召回而牺牲超纲拒答率；必须在真 Cross-Encoder 精排层配 Dev 集独立标定的 Sigmoid 相关性下界门控，才能在 Blind Test 守住 100% 空引精确率。",
            },
        ],
        "tiny_code": {
            "real_files": [
                "server/app/ai/rag/pipeline.py",
                "server/app/ai/rag/knowledge_retriever/",
                "docs/benchmarks/rag-a1-industrial-v2-20261203.json",
            ],
            "intro": "看检索管线里把双路候选合成为 RRF 分数并经精排门控过滤的核心骨架（第 5 波已升级为真神经 Cross-Encoder 精排与父块聚合）：",
            "snippet": """by_chunk_id: dict[int, dict[str, Any]] = {}
for rank, r in enumerate(bm25_rows, start=1):
    entry = by_chunk_id.setdefault(int(r["id"]), {**r, "bm25_score": 0.0, "dense_sim": 0.0, "rrf_score": 0.0})
    entry["rrf_score"] += 1.0 / (RRF_K + rank)
for rank, r in enumerate(dense_rows, start=1):
    entry = by_chunk_id.setdefault(int(r["id"]), {**r, "bm25_score": 0.0, "dense_sim": 0.0, "rrf_score": 0.0})
    entry["rrf_score"] += 1.0 / (RRF_K + rank)
fused_chunks = sorted(by_chunk_id.values(), key=lambda x: (x["rrf_score"], x["dense_sim"], x["bm25_score"]), reverse=True)[:TOP_K_CANDIDATES]
for c in fused_chunks:
    ce_score = rerank_chunk_pair(question, q_tokens=q_tokens, q_strict_ids=q_strict_ids, q_axes=q_axes, title=str(c.get("title") or ""), contextual_header=str(c.get("contextual_header") or ""), chunk_text=str(c.get("chunk_text") or ""), bm25_score=float(c.get("bm25_score") or 0.0), dense_sim=float(c.get("dense_sim") or 0.0), rrf_score=float(c.get("rrf_score") or 0.0), skill_match=sk_match)
    if ce_score >= MIN_RERANK_SCORE:
        reranked_chunks.append({**c, "rerank_score": ce_score})""",
            "line_by_line": [
                ("for rank, r in enumerate(bm25_rows, start=1)", "字面管理员交出 BM25 候选，按 1/(60+名次) 投出第一张选票。"),
                ("for rank, r in enumerate(dense_rows, start=1)", "向量老护士交出 HNSW 候选，同样按 1/(60+名次) 累加选票，双路共现切片冲顶。"),
                ("ce_score = rerank_chunk_pair(question, ...)", "主任医师结合标题、父子页眉、正文与概念轴逐对精排打分。"),
                ("if ce_score >= MIN_RERANK_SCORE", "低于 Dev 集标定门槛的一律拦在门外，在 100 题 Blind Test 守住 1.0000 超纲空引精确率！"),
            ],
        },
        "recite_30s": (
            "在资料库检索升级中，我按 v1 搭骨架、v2 全真化的两步推进：先落地父子上下文头切块、Python AST 切块、content_sha256 增量索引与 RRF(k=60) 融合接口，"
            "随后在第 5 波彻底清零旧版词法/哈希近似，升级为真多格式解析 + Small-to-Big 父子异步索引 + 精确 Okapi BM25 ∥ 512d ONNX HNSW（带 iterative_scan）+ 真神经 Cross-Encoder 精排。"
            "在 160 篇跨领域语料（1,030 父块 / 2,028 子块）与 100 题零泄题盲测集上，实测 Recall@5 达 0.8780、多轮代词追问 Recall@12 达 0.9167、超纲空引精确率 1.0000、跨租户泄漏 0。"
        ),
        "followups": [
            {
                "q": "你笔记改了一行字，难道要把整个工作区的向量全重算一遍吗？",
                "why_ask": "考察索引增量维护成本与数据一致性意识。",
                "opening_line": "完全不需要全量重算，我们在 `search_chunks` 表设计了文档级 `content_sha256` 版本指纹。",
                "points": [
                    "每次同步对比原表内容的 SHA-256 与 `search_chunks` 已存指纹，未变文档 0ms 直接跳过；",
                    "仅对新增或指纹变化的文档在同一事务内先删旧切片再插入新切片，已删除或归档笔记同步级联清理，杜绝脏切片残留。",
                ],
            },
            {
                "q": "为什么线上坚持保留 Cross-Encoder 精排阈值门控，哪怕它在本地 CPU 上会增加精排耗时？",
                "why_ask": "考察真实实验权衡（Precision/拒答率 vs 延迟）而非背假完美数据。",
                "opening_line": "因为双路召回天然偏高召回、容易对超纲问题塞进擦边片段；只有真神经 Cross-Encoder + Dev 集独立标定的 Sigmoid 门槛，才能在 100 题零泄题盲测里守住 1.0000 空引精确率。",
                "points": [
                    "在 160 篇 / 2,028 子块工业级真语料盲测（`rag-a1-industrial-v2-20261203.json`）中，五阶消融把 Recall@5 推至 `0.8780`、多轮追问 Recall@12 推至 `0.9167`、超纲拒答精确率 `1.0000`、跨租户泄漏 `0`。",
                    "我们同时也诚实测出本地 CPU 跑 ONNX Cross-Encoder 精排的真实耗时在秒级（见 E6 端到端实测），生产高并发可迁至独立 GPU/ONNX 推理服务。",
                ],
            },
            {
                "q": "如果目标环境 PG 没装 pgvector 扩展怎么办？服务会直接挂掉吗？",
                "why_ask": "考察生产环境优雅降级与容错边界。",
                "opening_line": "不会挂，我们做了扩展探测缓存与双轨回退。",
                "points": [
                    "`_PGVECTOR_COLUMN_CACHE` 自动检测 `vector` 列与 HNSW 索引可用性；PG16+pgvector 环境走原生 `<=>` 算子索引下推，缺扩展时自动回退 JSONB 向量扫描，保证功能零中断。",
                ],
            },
        ],
        "red_lines": [
            "早期 v1 报告（`archive_v1_synthetic/rag-a1-ablation-20261202.json`）使用的 PG `ts_rank_cd`、256 维自指哈希向量与 9 权重启发式公式已彻底下线删除，严禁将其 `0.9914` 作为当前真 RAG 成绩引用；当前生产已升级为真 Okapi BM25 + 512d ONNX HNSW + 真 Cross-Encoder，全部数字以 `docs/benchmarks/rag-a1-industrial-v2-20261203.json` 为准。",
            "代码切块目前对 Python 走原生 `ast` 语法树解析，对 TS/Go/SQL 走缩进与花括号结构块回退（尚未引入全量跨文件调用图，后者列在第 9 波 A5 冻结池）。",
        ],
    },
    {
        "id": "A6",
        "group": "轨道 3-B · 结构化切块与四阶段 Hybrid RAG",
        "priority": "P1",
        "title": "A6：别让昨天的闲聊挤走半年前立下的求职大志！三维联合记忆排序公式",
        "meta_note": "PR #103 (ab5e479) · server/app/services/memory_ranking.py · Relevance × Importance × TimeDecay",
        "one_line_soul": (
            "彻底干掉记忆表无脑按 `ORDER BY id DESC LIMIT N` 只看新旧的毛病，改用 "
            "`Score = Relevance(语义相关性) × Importance(记忆重要度) × TimeDecay(分类型半衰期衰减 + 保底地板)`，"
            "既让当下正聊的技术旧伤精准浮出水面，又保证半年前设定的核心求职目标永远不被近期琐碎反馈挤出窗口。"
        ),
        "reassurance": (
            "这一讲特别符合直觉！你就想想人的大脑怎么记事：昨天晚饭吃了啥（琐碎近期记忆）过两周就淡了，"
            "但「我今年要冲刺上海 AI Agent 岗」（人生主线目标）哪怕过了半年也刻在脑门上；而且当你今天聊到 Redis 时，"
            "三个月前在 Redis 栽过的跟头会瞬间被唤醒。把这个人脑规律写成一行乘法公式，就是 Generative Agents 论文最经典的记忆打分模型！"
        ),
        "map_position": (
            "统一接管全仓四处记忆召回入口：`memory_context.build_memory_context`（主聊天注入）、`get_user_memory`（B1 Agent 工具）、"
            "`learning_memory.attach_learning_context`（学习计划）与 `bank_review_memory.load_review_feedback`（出题工坊）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 245" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="A6 三维联合记忆打分模型">
  <rect x="8" y="8" width="864" height="229" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="26" y="38" width="220" height="168" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="136" y="66" text-anchor="middle" fill="#1e3a8a" font-size="14" font-weight="bold">维度 1 · Relevance(m, q)</text>
  <text x="40" y="96" fill="#334155" font-size="12">• 256d 向量余弦相似度</text>
  <text x="40" y="120" fill="#334155" font-size="12">• 双语概念轴对齐加分</text>
  <text x="40" y="144" fill="#334155" font-size="12">• jieba 核心词重合度</text>
  <text x="40" y="176" fill="#1d4ed8" font-size="11.5" font-weight="bold">聊 Redis 唤醒 3 个月前 Redis 失分</text>
  <text x="266" y="126" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">×</text>
  <rect x="286" y="38" width="220" height="168" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="396" y="66" text-anchor="middle" fill="#92400e" font-size="14" font-weight="bold">维度 2 · Importance(m)</text>
  <text x="300" y="96" fill="#78350f" font-size="12">• CareerGoal = 1.12 (最高)</text>
  <text x="300" y="120" fill="#78350f" font-size="12">• ProjectDecision = 1.04</text>
  <text x="300" y="144" fill="#78350f" font-size="12">• Observation = 0.98 / Feedback = 0.85</text>
  <text x="300" y="176" fill="#b45309" font-size="11.5" font-weight="bold">区分人生主线 vs 临时战术反馈</text>
  <text x="526" y="126" text-anchor="middle" fill="#0f6251" font-size="22" font-weight="bold">×</text>
  <rect x="546" y="38" width="306" height="168" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="699" y="66" text-anchor="middle" fill="#065f46" font-size="14" font-weight="bold">维度 3 · TimeDecay(半衰期 + 保底地板)</text>
  <text x="560" y="96" fill="#064e3b" font-size="12">• 长期身份锚点：τ=180天，保底 floor=0.72</text>
  <text x="560" y="120" fill="#064e3b" font-size="12">• 短期学习观察：τ=45天，保底 floor=0.45</text>
  <text x="560" y="148" fill="#0f6251" font-size="12" font-weight="bold">floor + (1 - floor) * 0.5^(age / τ)</text>
  <text x="560" y="176" fill="#065f46" font-size="11.5" font-weight="bold">绝不衰减归零，老目标稳坐钓鱼台！</text>
</svg>""",
        "diagram_caption": "图注：分类型设计半衰期 τ 与渐近保底值 floor，避免纯指数衰减把半年前的求职目标乘成 0。",
        "jargon_dict": [
            ("Recency Trap（唯近因陷阱）", "旧代码直接 `ORDER BY id DESC LIMIT 6`，只要最近连做 6 道 CSS 小测产生 6 条新观察，半年前写的「目标岗位：后端分布式 Agent」就被彻底挤出记忆窗口了。"),
            ("Half-Life τ（指数衰减半衰期）", "记忆新鲜度打对折所需的时间：短期做题观察 45 天打对折，长期求职目标要 180 天才缓步打折。"),
            ("Asymptotic Floor（渐近保底地板）", "给时间衰减垫一块木板（如 CareerGoal 保底 0.72），不管过多少年，衰减系数最低只降到 0.72，绝不会趋近于 0 消失。"),
            ("Identity Anchor Boost（身份锚点基线相关性）", "哪怕用户只问一句「讲讲 Raft」，表面没提「求职目标」，`CareerGoal` 和 `Preference` 也会获得保底相关性基线，确保教练始终按你喜欢的风格和岗位深度回答。"),
        ],
        "core_triple": {
            "metaphor": (
                "把你的记忆库想成书桌上的文件架：以前是按「最后放上去的时间」摞成一摞，只抽最上面 6 张——"
                "结果昨天塞进去 6 张快递单，把压在底下的《购房合同》和《体检报告》全挡住了！"
                "现在给每张纸算「综合优先级 = 跟今天话题贴不贴 × 文件本身有多重要 × 新鲜度（重要证件带保底不发霉）」，一秒挑出最该看的那几张。"
            ),
            "story": [
                "审计旧代码时发现，`learning_memory.py` 和 `bank_review_memory.py` 全是硬编码 `order_by(MemoryItem.id.desc()).limit(6)`。",
                "模拟一个真实用户用了一个月、攒了 40 条记忆后：他明明两个月前在「分布式锁 fencing token」上丢过大分，今天来练「消息队列幂等与锁」时，前 6 条全被昨天刷 Python 语法题的小反馈霸占，教练压根想不起他的历史软肋！",
                "接入 `memory_ranking.rank_memories_hybrid` 后，与当前提问同概念轴的历史薄弱项相关性瞬间拉满，连同长期 `CareerGoal` 一起稳稳进入预算窗口。",
            ],
            "eng_summary": (
                "记住这句话：记忆召回不是日志分页查询；必须用 `Relevance × Importance × TimeDecay(τ, floor)` 联合打分，"
                "并对长期身份记忆（Goal/Preference）与短期战术观察（Observation）实施差异化半衰期与非零渐近下界。"
            ),
        },
        "slow_dives": [
            {
                "title": "慢放 1：为什么公式用「连乘」而不是「加权求和」？为什么必须加渐近保底 `floor`？",
                "spoken_walkthrough": [
                    "先说为什么连乘配合保底这么妙：如果一条 3 天前刚产生的反馈跟当前问题完全八竿子打不着（`Relevance ≈ 0.05`），如果用加法，光靠 `TimeDecay ≈ 1.0` 它还能混进高分榜；用乘法，相关性低一票否决，直接出局！",
                    "但纯连乘有个致命坑：如果 `TimeDecay = 0.5^(天数/τ)` 不加保底地板，一年后 `0.5^(365/45) ≈ 0.003`，哪怕相关性满分也会被乘成渣！",
                    "所以我们设计了带保底的衰减曲线 `floor + (1 - floor) * 2^(-age_days / half_life)`，并对置信度浮点数做 `math.isfinite` 护栏，数学上严格单调有界在 `[floor, 1.0]`。",
                ],
                "golden_quote": "连乘保证不相关近因无法靠新鲜度霸榜，非零渐近下界（Asymptotic Floor）保证高价值远期事实不会因指数衰减发生下溢饥饿。",
            },
            {
                "title": "慢放 2：用户问「什么是 PagedAttention」时字面根本没提求职目标，`CareerGoal` 相关性岂不是 0？",
                "spoken_walkthrough": [
                    "问到点子上了！这就是新手照搬论文公式最容易翻车的细节。",
                    "如果对所有记忆一视同仁算字面/向量相似度，「我的目标是阿里 P6 大模型推理岗，讲解请多给源码少讲空话」这种全局偏好，在用户直接问技术名词时余弦相似度很低，岂不是每轮都漏掉？",
                    "因此在 `memory_ranking.py` 里，我们专门定义了 `_IDENTITY_ANCHOR_TYPES = {'CareerGoal', 'Preference', 'LearningPreference'}`，给这类全局锚点赋予基线相关性托底，让「懂你是谁」常驻后台，「懂你哪不会」按需唤醒！",
                ],
                "golden_quote": "把常驻型身份偏好（Identity Anchors）与按需唤醒型情景观察（Episodic Observations）在相关性基线上分层，才不会让全局人设随话题切换时有时无。",
            },
        ],
        "tiny_code": {
            "real_files": [
                "server/app/services/memory_ranking.py",
                "server/tests/test_a6_memory_ranking.py",
            ],
            "intro": "看 `memory_ranking.py` 计算重要度、分类型半衰期时间衰减与三维连乘总分的真实源码：",
            "snippet": """base = _TYPE_IMPORTANCE.get(row.mtype, 0.85)
user_boost = 1.05 if row.source == "USER" else 1.0
raw_conf = float(row.extract_confidence) if row.extract_confidence is not None else 0.9
conf = raw_conf if math.isfinite(raw_conf) else 0.9
imp = round(base * user_boost * (0.92 + 0.08 * max(0.0, min(1.0, conf))), 6)
anchor_ts = row.confirmed_at or row.created_at
age_days = max(0.0, (ref_now - anchor_ts).total_seconds() / 86400.0)
half_life, floor = _DECAY_PROFILE.get(row.mtype, (60.0, 0.50))
dec = round(floor + (1.0 - floor) * math.pow(2.0, -age_days / half_life), 6)
score = round(rel * imp * dec, 6)""",
            "line_by_line": [
                ("user_boost = 1.05 if row.source == 'USER' else 1.0", "用户主动录入（USER）的记忆获得 5% 权威加成，且对 extract_confidence 做 math.isfinite 护栏。"),
                ("anchor_ts = row.confirmed_at or row.created_at", "优先以用户确认生效时间作为新鲜度起算锚点。"),
                ("floor + (1.0 - floor) * math.pow(2.0, -age_days / half_life)", "分类型半衰期（180天/0.72保底 vs 45天/0.45保底）指数平滑衰减且绝不下溢归零。"),
                ("score = round(rel * imp * dec, 6)", "三维连乘得出最终排序分，由 rank_memories_hybrid 替代一刀切的 id 倒序！"),
            ],
        },
        "recite_30s": (
            "针对长周期使用后记忆召回的「唯近因陷阱」，我实现了 A6 三维联合记忆排序模块 `memory_ranking.py`，替换了原先四处 `ORDER BY id DESC LIMIT N` 查询。"
            "打分公式采用 `Relevance × Importance × TimeDecay`：相关性已于第 5 波 A10 升级为持久化 512 维 ONNX 神经向量 + PostgreSQL `pgvector` HNSW 下推召回（替代早期 256 维内存哈希），并为全局求职目标与偏好提供身份锚点基线；"
            "重要度按记忆类型与用户确认状态分级；时间衰减采用带非零渐近地板的分类型半衰期曲线（如 CareerGoal 半衰期 180 天、保底 0.72，做题观察 45 天、保底 0.45），"
            "既能在聊特定技术栈时精准唤醒数月前的相关薄弱点，又防止近期琐碎记录挤走核心求职目标。"
        ),
        "followups": [
            {
                "q": "如果一个工作区未来攒了上万条记忆，全拉进 Python 算联合打分会慢吗？",
                "why_ask": "考察单机规模预估与数据库下推扩展路径。",
                "opening_line": "第 5 波 A10 已将 `memory_items.embedding_512` 落库并建 PostgreSQL `pgvector` HNSW 索引下推粗召回，再在应用层乘 `Importance × TimeDecay` 精排，彻底告别全表拉内存重算。",
                "points": [
                    "个人备战工作区经冲突替代（supersede）后，有效 `ACTIVE` 记忆通常在几十到几百条量级，内存向量点积微秒级完成；",
                    "若扩展到多租户海量历史记忆，可直接复用 A1 的 `pgvector` HNSW 索引在 PG 内做 Top-100 粗召回，再在应用层乘 `Importance × TimeDecay` 精排。",
                ],
            },
            {
                "q": "新旧两条求职目标都叫 `CareerGoal`，老的又有 0.72 保底，会不会新旧目标一起塞进 Prompt 打架？",
                "why_ask": "考察 A6 排序与 C5 冲突替代状态机的协同关系。",
                "opening_line": "不会打架，因为只有 `status='ACTIVE'` 的记忆才参与 A6 打分，旧目标在 C5 确认新目标那一刻就已经原子退位成 `SUPERSEDED` 了！",
                "points": [
                    "C5 定义了 `SINGLETON_SLOTS`（如 `career_target_role`），新目标通过 `supersedes_id` 指向旧目标，批准后旧记录立即变更为 `SUPERSEDED` 并在 SQL 入口被过滤掉；",
                    "A6 负责在多条互不冲突的有效记忆之间分轻重缓急，C5 负责在同槽位冲突记忆之间做新旧更替，职责完全正交。",
                ],
            },
            {
                "q": "记忆合并整理（Consolidation，把 10 条零散做题观察合成 1 条总结）你们做了吗？",
                "why_ask": "考察对路线图取舍的诚实度。",
                "opening_line": "我们在 C4 评估过，当前冲刺期主动放进了冻结池，靠 C5 单例槽位替代 + A6 时间衰减已经压住了噪声。",
                "points": [
                    "离线 LLM 合并多条记忆一旦摘要幻觉，会污染证据溯源链（违反我们 provenance 铁律）；目前保留原始可溯源条目配合 `invalidate_memory_dependents` 级联失效更稳妥。",
                ],
            },
        ],
        "red_lines": [
            "我们实现了完整的三维联合打分召回与同槽位冲突替代（C5），但**没有**开启后台定时用大模型把多条碎片记忆自动合并改写成新文本的离线 Consolidation（列为第 5 波 C4 冻结项），回答时务必实事求是。",
        ],
    },
]
