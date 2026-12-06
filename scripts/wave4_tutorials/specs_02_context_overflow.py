# -*- coding: utf-8 -*-
"""Wave 4 Track 4-B tutorials: C2 (Pinned Facts & Rolling Summary) and D6 (Context Overflow Isolation)."""
from __future__ import annotations

C2_SPEC = {
    "id": "C2",
    "chapter": "4-B · 长程记忆不失真与上下文溢出隔离（C2 + D6）",
    "priority": "P1",
    "tier": "deep",
    "meta_note": "PR #120 (6bbca6f) + C9 真 LLM 升级 · 跨行业 24 轮约束保留 24/24 (100%) vs 旧 4/24 (16.67%) · 2.62x 压缩",
    "title": "长对话滚轮压缩：永不截断的 Pinned Facts 钉子户与 Epoch 分块 Rolling Summary",
    "summary": (
        "抛弃固定字符 slice `[:180]` 的暴力失忆做法，搭建永不裁剪的 `Pinned Facts`（支持否定/更正自动废止旧槽位）"
        "与固定 Epoch 块增量 `Rolling Summary` 骨架——保持同一 Epoch 内部已有摘要与钉死事实字节级不变以兼容 KV-Cache 前缀缓存；"
        "后续 C9 彻底删除 v1 固定正则提取器，升级为 Epoch 边界受限结构化增量抽取（`PinnedFactDeltaBatch`）；"
        "旧版正则基准（`7/7`）已归档，真模型 `deepseek-v4-flash` 四行业 × 24 轮（96 轮，58 次真调用，`c9-long-context-live-20261207.json`）实测：紧缩预算约束保留率 `24/24 (100%)` 对比旧方案 `4/24 (16.67%)`、更正驱逐 `4/4 (100%)`、压缩比 `2.62x`（省 `61.77%` Token）、同 Epoch 前缀稳定 `64/64 (100%)`。"
    ),
    "pain_scene": {
        "scenario": (
            "候选用第 1–6 轮反复交代过「目标岗位 Senior LLM Infra Engineer」「禁止伪代码」「24GB VRAM 单卡部署」「TTFT P99 < 420ms」等硬约束。"
            "聊到第 20 轮、Token 超过窗口预算时，系统按旧逻辑直接把早年消息 `[:180]` 截断或整轮丢弃，结果教练第 21 轮开始大画流程图、疯狂贴伪代码、忘了显卡上限！"
        ),
        "root_cause": (
            "① 旧压缩按消息序盲目裁剪（`fit_messages` 机械弹栈 `pop(0)` 或截断至 `[:180]`/`[:1400]`），不区分「寒暄废话」与「全局约束/数字 SLA」；"
            "② 若每一轮都让 LLM 重写全量摘要，会导致历史前缀每轮抖动，彻底废掉前面建好的 KV-Cache 前缀缓存；"
            "③ 用户中途纠正需求（如「以后不再使用 Redis Streams」）时，旧偏好如果不被识别并驱逐就会造成自相矛盾。"
        ),
        "map_position": (
            "`server/app/ai/memory/short_term/rolling_summary.py`（`extract_pinned_facts_from_turns`, `compact_session_memory_epoch`, `fit_c2_messages`）"
            "↔ `server/app/domains/study/chat/orchestrator.py`（每轮落库更新 `StudySession.context['pinned_facts']` 与 `rolling_summary`）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 250" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="C2 三层预算装配与 Epoch 不变性结构">
  <rect x="8" y="8" width="864" height="234" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="26" width="262" height="198" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="155" y="52" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">Zone 1 · Pinned Facts 钉死区</text>
  <text x="40" y="80" fill="#334155" font-size="12">• 槽位去重: target_role / sla /</text>
  <text x="40" y="100" fill="#334155" font-size="12">  format_constraint / rejection</text>
  <text x="40" y="124" fill="#be123c" font-size="12" font-weight="bold">• 否定纠正自动驱逐旧矛盾槽位</text>
  <text x="40" y="148" fill="#0f6251" font-size="12" font-weight="bold">• 预算紧张时永不裁剪该区</text>
  <rect x="40" y="168" width="230" height="40" rx="8" fill="#ffffff" stroke="#6ee7b7"/>
  <text x="155" y="193" text-anchor="middle" fill="#065f46" font-size="12" font-weight="bold">真 LLM 4 行业保留: 24/24 (100%)</text>

  <rect x="304" y="26" width="272" height="198" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="440" y="52" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">Zone 2 · Epoch Rolling Summary</text>
  <text x="320" y="80" fill="#334155" font-size="12">• 仅当旧消息满 1 个 Epoch 块才压缩</text>
  <text x="320" y="102" fill="#1d4ed8" font-size="12" font-weight="bold">• 同 Epoch 内 64/64 轮前缀 SHA 恒定</text>
  <text x="320" y="124" fill="#334155" font-size="12">• 有模型走 structured summary，</text>
  <text x="320" y="144" fill="#334155" font-size="12">  无模型自动降级确定性规则合并</text>
  <rect x="320" y="168" width="240" height="40" rx="8" fill="#ffffff" stroke="#93c5fd"/>
  <text x="440" y="193" text-anchor="middle" fill="#1e3a8a" font-size="12" font-weight="bold">保 C3 Prefix KV-Cache 稳定</text>

  <rect x="594" y="26" width="262" height="198" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="725" y="52" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">Zone 3 · 预算梯度逐级退让</text>
  <text x="610" y="80" fill="#334155" font-size="12">1️⃣ 先保留最近 N 轮原话 + 证据</text>
  <text x="610" y="104" fill="#334155" font-size="12">2️⃣ 超限先 pop 最旧非钉死轮次</text>
  <text x="610" y="128" fill="#334155" font-size="12">3️⃣ 再缩 RAG/代码参考材料正文</text>
  <text x="610" y="152" fill="#334155" font-size="12">4️⃣ 最后缩短 recent 轮次字符数</text>
  <rect x="610" y="168" width="230" height="40" rx="8" fill="#ffffff" stroke="#fcd34d"/>
  <text x="725" y="193" text-anchor="middle" fill="#92400e" font-size="12" font-weight="bold">2.62x 压缩 · 省 61.77% Token</text>
</svg>""",
        "diagram_caption": "图 C2-1：Pinned Facts 钉死区 + Epoch 块稳态摘要 + 分级退让预算引擎",
        "jargon": [
            ("Pinned Facts（永不截断钉死约束）", "从用户每轮发言里按规则抽取出的高价值结构化约束（目标岗位、禁止项、硬件/延迟 SLA、技术栈限定），单开固定区块永不参与截断。"),
            ("Slot Supersede（纠正顶替）", "检测到「不要再」「改为」「放弃」等纠正表达时，自动扫描并移除被推翻的旧事实槽位，避免新旧约束打架。"),
            ("Epoch-Chunked Summary（周期块摘要）", "不是每聊 1 轮就重刷一遍摘要，而是等满固定轮数（`EPOCH_CHUNK_SIZE`）形成封闭块才触发一次汇总，平时保持文本字节零变化以保护 KV-Cache。"),
            ("Rolling Summary Invariance", "同一 Epoch 内部任意追加新消息，已经压缩落盘的 `rolling_summary` 哈希值完全不变。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "这就像长途驾车带一本「永远贴在仪表盘上的行车禁令便签（Pinned Facts）」加上一本「每开满 100 公里才翻页总结一次的路书（Epoch Summary）」。"
            "后备箱空间不够时先丢空水瓶（旧闲聊和冗余证据原文），无论如何不准撕仪表盘上的红色禁令便签！"
        ),
        "core_mechanism": [
            "v1 底座先建好永不裁剪的 `Pinned Facts` 数据结构与 `fit_c2_messages` 分级预算退让；随后 C9 删除了 `_FACT_EXTRACTORS`/`_CORRECTION_RE` 正则，改由 Epoch 边界的结构化抽取输出 `PinnedFactDeltaBatch`（`UPSERT` / `SUPERSEDE`），再由确定性 `apply_pinned_fact_ops` 更新槽位并保持未变字节秩序。",
            "发现否定/更正声明时，结构化抽取显式产出 `SUPERSEDE` 操作精准驱逐被推翻的旧约束（四行业 24 轮真模型实测 4/4 次更正 100% 驱逐旧矛盾条件）。",
            "`compact_session_memory_epoch` 只在窗口外未覆盖消息达到 `EPOCH_CHUNK_SIZE` 时才打包压缩：优先用 `run_structured_completion` 产结构化 `RollingSummary`，若无外部模型则无缝退回 `summarize_turns_deterministic` 确定性摘要。",
            "`fit_c2_messages` 按严格优先级裁切超预算包：① 移出最老逐字轮次进临时摘录；② 缩减附带检索材料文本；③ 仅到最后迫不得已才截短近期原话长度——全程绝不动 `Pinned Facts`。",
        ],
        "alternatives": [
            (
                "每轮请求都把全历史喂给便宜小模型重新 Summarize",
                "摘要文本每一轮都会微调改动几个字，直接击穿 Prefix KV-Cache，且每轮多花一次额外 LLM RTT 延迟。",
                "改用 `EPOCH_CHUNK_SIZE` 周期块增量落库，真 LLM 四行业 24 轮实测同一 Epoch 内 `64/64`（100%）次连续过渡摘要前缀零漂移。",
            ),
            (
                "纯粹依赖向量记忆检索（A6）代替对话内 Pinned Facts",
                "向量召回受 Top-K 预算与措辞漂移影响，未必能 100% 召回用户在第 3 轮说过的「不要输出任何流程图」格式禁令。",
                "对话内显式约束归进确定性 `pinned_facts` 常驻上下文头部，远期跨会话经历走 `A6` 三维记忆排序，各司其职。",
            ),
            (
                "靠大模型自由输出一段 Markdown 当摘要",
                "非结构化摘要容易丢数字指标、忘掉待追问问题（`open_questions`）甚至产生字段错乱。",
                "采用 `RollingSummary` Pydantic schema（含主题/盲区/承诺约束/未闭环问题/已覆盖消息游标 `covered_until_message_id`），增量合并零重叠不漏轮。",
            ),
        ],
    },
    "bug_diff": {
        "title": "按时间弹栈 [:180] 硬截断导致失忆 vs Pinned Facts + 分级预算退让",
        "bad_code": (
            "# 旧做法：超限直接丢掉第 1~18 轮或强截 [:180]，早期岗位与禁用约束悉数蒸发\n"
            "earlier = [m['text'][:180] for m in history[:-recent]]\n"
            "while tokens(msgs) > limit and history:\n"
            "    history.pop(0)"
        ),
        "good_code": (
            "# 现行做法：先提取永不裁剪 Pinned Facts + Epoch 滚动摘要，预算超限时依优先级退让材料而非核心约束\n"
            "pinned_facts, changed = extract_pinned_facts_from_turns(turns, existing_facts)\n"
            "envelope['pinned_facts'] = [{'category': f['category'], 'statement': f['statement']} for f in pinned_facts]\n"
            "# 超限时先逐轮移出普通 history，再缩 materials，pinned_facts 全程零截断"
        ),
        "why_it_matters": (
            "真模型四行业 24 轮（96 轮）紧缩预算基准下，旧方案约束保留率仅 `4/24 (16.67%)`，新方案守住 `24/24 (100.0%)` 且 4/4 被推翻旧条件精准移除，压缩比 `2.62x`。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：Epoch 边界结构化增量抽取与确定性槽位更新",
            "file_path": "server/app/ai/memory/short_term/pinned_facts.py",
            "line_range": "L1-L95",
            "context_note": "v1 确定性槽位骨架已升级为结构化 `PinnedFactDeltaBatch` + 确定性 `apply_pinned_fact_ops`：仅在 Epoch 边界执行抽取，同 Epoch 内前缀字节零变动。",
            "code": (
                "def _supersede_rejected_slots(by_slot: dict[str, dict[str, Any]], order: list[str], slot: str, stmt: str) -> None:\n"
                "    target = _rejection_target(stmt)\n"
                "    if not target:\n"
                "        return\n"
                "    superseded_slots = [\n"
                "        old_slot for old_slot, old_val in by_slot.items()\n"
                "        if old_slot != slot and old_val.get('category') != 'rejection'\n"
                "        and target in str(old_val.get('statement') or '').lower()\n"
                "    ]\n"
                "    for old_slot in superseded_slots:\n"
                "        by_slot.pop(old_slot, None)\n"
                "        if old_slot in order:\n"
                "            order.remove(old_slot)"
            ),
            "annotations": [
                ("L185-L194", "`_rejection_target` 抽出用户明确否定的技术/组件关键词（如 `redis streams`），扫描并找出与之冲突的旧正面事实。"),
                ("L238-L242", "单值类目（岗位/格式/数字 SLA）原地更新覆盖，非单值具体细节按正文短哈希保留多条并存。"),
                ("L274-L275", "通过 `result != baseline` 精准返回 `changed` 布尔值，无变更时不重写入库、不抖动前缀。"),
            ],
        },
        {
            "step_title": "步 2：fit_c2_messages 三级预算渐进退让装配器",
            "file_path": "server/app/ai/memory/short_term/shrink_refit.py",
            "line_range": "L91-L115",
            "context_note": "从第 549 行计算目标上限起，逐级让步顺序严格保护系统提示、Pinned Facts 与最近对话。",
            "code": (
                "min_verbatim_turns = 2 if not is_shrinking else 1\n"
                "while _tokens(result) > limit and len(turns) > min_verbatim_turns:\n"
                "    old = turns.pop(0)\n"
                "    evicted_buffer.append(old)\n"
                "    result = render()\n"
                "if _tokens(result) > limit and material.get('materials'):\n"
                "    # Shrink bulky reference excerpts before recent turns\n"
                "    ...\n"
                "if _tokens(result) > limit:\n"
                "    cap_turn_chars = 600 if is_shrinking else 1400\n"
                "    turns = [{**t, 'text': t['text'][:cap_turn_chars]} for t in turns[-min_verbatim_turns:]]"
            ),
            "annotations": [
                ("L104-L108", "兼容正常预算与 D6 重试时的主动收紧模式（`shrink_ratio` / `target_prompt_limit`）。"),
                ("L115-L118", "第一级退让：先移出超过保留窗口的早期逐字轮次，它们已在 `RollingSummary` 或 `earlier_excerpts` 里留存摘要。"),
                ("L121-L135", "第二级退让：裁剪冗长的外部参考代码/资料片段，保护核心约束原文。"),
                ("L137-L143", "最后底线：即使走到极致截短 `turns`，`envelope['pinned_facts']` 依然分毫未少。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "在做一个需要记住用户求职岗位、预算或显存红线、格式禁令的长程学习助手时，我发现简单把早期聊天 slice 截断会让模型 15 轮之后彻底「违背禁令」。"
            "我设计了一套三区上下文管理架构：把核心约束抽出放进永不裁剪的 Pinned Facts（支持更正顶替旧槽位），把老对话按固定 Epoch 块增量总结成结构化摘要并保证同 Epoch 内前缀零变化以保 KV-Cache，"
            "最终升级为 Epoch 边界受限结构化增量抽取后，在跨四个行业共 96 轮真实模型盲测中，紧缩预算下的核心约束保留率从 16.67%（4/24）提升到 100%（24/24），总 Token 压缩 2.62 倍。"
        ),
        "chains": [
            {
                "topic": "为什么分 Epoch 压缩而不是每轮摘要",
                "q1": "很多同学长对话压缩做法是每轮异步让 LLM 总结一次前面所有对话，你们为什么要刻意引入固定的 Epoch 块概念？",
                "intent1": "考察是否意识到「动态总结」与「KV-Cache 前缀缓存」之间的工程冲突。",
                "a1": (
                    "每轮重总结有一个致命伤：哪怕你只改了一个助词，发送给大模型的消息前缀字节就变了，导致之前算好的几千 token Prefill KV-Cache 全部作废（Cache Miss）。"
                    "按 `EPOCH_CHUNK_SIZE` 分块压缩后，只要还在当前窗口累积期内，`pinned_facts` 和上一期 `rolling_summary` 完全原封不动，真模型四行业 96 轮实测同 Epoch 内 64/64 次过渡哈希零变化，兼顾长程记忆与高缓存命中。"
                ),
                "q2": "如果用户在第 12 轮推翻了自己第 2 轮说的一个硬约束（比如从不用 Redis 改成必须用），你这个钉死机制会死板地把两条相反约束都塞给模型吗？",
                "intent2": "深挖状态一致性与矛盾消解能力。",
                "a2": (
                    "不会。我们在 Epoch 边界用受限结构化抽取识别新增与更正操作（`UPSERT` / `SUPERSEDE`），再由确定性槽位更新器精准移除被推翻的旧约束并写入新值；"
                    "我们的四行业 24 轮真模型盲测专项测过跨行业改口场景，4 次更正 100% 把旧矛盾条件从 `pinned_facts` 中干净清理掉了。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "早期 v1 正则基准（`archive_v1_synthetic/c2-long-context-retention-20261203.json` 的 `7/7`）已归档；当前生产代码已由 C9 替换为 Epoch 边界受限结构化抽取，真实 4 行业 × 24 轮实测见 `docs/benchmarks/c9-long-context-live-20261207.json`。",
        "真模型 58 次实测调用中，`RollingSummary` 有 3/28 次因上游小模型 JSON 偶发字段漂移走确定性摘要回退，工程上靠安全回退保主链路不中断；且 Epoch 边界单次抽取延迟 P50 约 `6.6s`，需放在后台/非阻塞路径。",
        "`MAX_PINNED_FACTS` 设了数量上限以防极端多约束本身撑爆窗口；超过上限时保留最近写入的规范化槽位。",
    ],
}

D6_SPEC = {
    "id": "D6",
    "chapter": "4-B · 长程记忆不失真与上下文溢出隔离（C2 + D6）",
    "priority": "P2",
    "tier": "fast",
    "meta_note": "PR #120 (6bbca6f) · LLM_CONTEXT_TOO_LONG 精确归因 · 单次紧凑重算自适应愈合",
    "title": "上下文长度溢出错因隔离与单次收敛重试：告别混淆进 400 Bad Request 冤案",
    "summary": (
        "修正将上游超长上下文异常一律误归类成笼统 `LLM_BAD_REQUEST`、甚至触发无限重试的隐患；"
        "在错误目录层用 `CONTEXT_LENGTH_MARKERS`（HTTP/SSE 流双路径覆盖）精准识别并映射为不可 Blind Retry 的友好 `LLM_CONTEXT_TOO_LONG`，"
        "并在聊天及 ReAct 工具跟进路径中执行单次上下文压缩收敛重试，成功挽救超窗请求。"
    ),
    "pain_scene": {
        "scenario": (
            "当用户粘了一篇超长面经或在 ReAct 第 3 轮工具返回了一大段源码，上游模型直接返回 HTTP 400 `maximum context length exceeded` 或在 SSE 流里吐出 `context_length_exceeded`。"
            "旧系统要么把它甩进通用 `LLM_BAD_REQUEST` 让人误以为「接口 Key/模型配错了」，要么傻傻用原封不动的超长 Prompt 原地重试，结果连错三次直接崩给用户！"
        ),
        "root_cause": (
            "① 错误分类器没有识别各大模型厂商五花八门的 token 超限报错文案（如 `maximum context length` / `too many tokens` / `input is too long`），混成不可区分的配置错误；"
            "② 原封不动重发必败无疑——上下文超长属于输入确定性越界，必须先缩减工具观察体或历史长度，而且只允许触发 **一次** `context_shrink` 收敛尝试。"
        ),
        "map_position": (
            "`server/app/api/error_catalog.py`（`CONTEXT_LENGTH_MARKERS` + `classify_llm_error` → `LLM_CONTEXT_TOO_LONG`）↔ "
            "`server/app/ai/llm/adapter/client.py`（`is_context_length_result`）↔ "
            "`server/app/ai/memory/short_term/rolling_summary.py`（`compact_react_messages_for_retry`）& `domains/study/chat/`（单次 `retry_kind='context_shrink'` 闭环）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 220" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="D6 上下文溢出精确分类与单次自愈路径">
  <rect x="8" y="8" width="864" height="204" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="26" y="42" width="195" height="72" rx="10" fill="#fff1f2" stroke="#fda4af"/>
  <text x="123" y="70" text-anchor="middle" fill="#881337" font-size="12.5" font-weight="bold">上游 400 / Stream Error</text>
  <text x="123" y="92" text-anchor="middle" fill="#be123c" font-size="11">context_length_exceeded 等</text>

  <line x1="221" y1="78" x2="262" y2="78" stroke="#475569" stroke-width="2"/>
  <rect x="262" y="34" width="215" height="88" rx="10" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="369" y="62" text-anchor="middle" fill="#1e3a8a" font-size="12.5" font-weight="bold">error_catalog 隔离分类</text>
  <text x="369" y="83" text-anchor="middle" fill="#1d4ed8" font-size="11">→ LLM_CONTEXT_TOO_LONG</text>
  <text x="369" y="102" text-anchor="middle" fill="#475569" font-size="11">与 Bad Request 彻底脱钩</text>

  <line x1="477" y1="78" x2="518" y2="78" stroke="#475569" stroke-width="2"/>
  <rect x="518" y="30" width="336" height="96" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="686" y="58" text-anchor="middle" fill="#065f46" font-size="12.5" font-weight="bold">单次紧凑收敛重试（context_shrink）</text>
  <text x="686" y="80" text-anchor="middle" fill="#0f6251" font-size="11">保 System / Prompt / Pinned Facts 不动，</text>
  <text x="686" y="99" text-anchor="middle" fill="#0f6251" font-size="11">仅裁大块 tool 观察返回值（240/600 字）</text>

  <rect x="26" y="142" width="828" height="48" rx="10" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="440" y="171" text-anchor="middle" fill="#92400e" font-size="12.5" font-weight="bold">死守单次底线：若紧凑后仍超限，不再盲目循环重试，直接吐安全中英双语提示引导开新会话</text>
</svg>""",
        "diagram_caption": "图 D6-1：从上下文溢出错因剥离到单次工具观察裁剪收敛重试的闭环",
        "jargon": [
            ("retryable=False（确定性失败边界）", "输入长度超出模型物理上下文窗口属于确定性失败，原封不动重发 100 次还是会报错；只有主动瘦身（shrink）后才值得再试 1 次。"),
            ("context_shrink（单次瘦身重传）", "当 `is_context_length_result` 命中时，专保留 System 与 `Pinned Facts`，仅对早先工具回传的庞大文本打折并触发一次带记录的新 Span。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "好比行李箱超重被机场柜台退回（`LLM_CONTEXT_TOO_LONG`）：系统不会傻站着把同一个超重箱子往传送带上再搬两遍，也不是报错说「你机票买错了（Bad Request）」，"
            "而是只保留护照证件，把箱子里占地方的旧传单当场取出扔掉后再复称一次；实在还超就礼貌建议换大箱子或分开托运。"
        ),
        "core_mechanism": [
            "`error_catalog.py` 定义专属目录项 `LLM_CONTEXT_TOO_LONG`（`retryable=False`, 400 状态，带清晰中英行动提示），并在 `classify_llm_error` 中比通用 400 更优先检测 `context_too_long` 与流式错误标记。",
            "`llm.is_context_length_result` 同时检查 `meta.error_code`、`error.context_too_long` 与 `classify_llm_error` 双端信号。",
            "在 `study_chat` ReAct 多轮追问循环内，一旦捕获 `is_context_length_result(fu_result)` 且剩余截止时间充裕，调用 `compact_react_messages_for_retry` 对旧工具输出截短至 `240`/`600` 字符后仅重发一次（`retry_kind='context_shrink'`）。",
            "该自愈路径同时被 K3 可观测系统记录为 `STATUS_HEALED` 节点并在 Trace 中高亮标记。",
        ],
        "alternatives": [
            (
                "直接在 HTTP 请求中间件里抓到 400 后把历史删光再静默重发",
                "不仅可能误删关键参数报错（比如真正的 `model` 名字写错），还会彻底丢掉用户前面的 Pinned Facts 导致答非所问。",
                "只在确认符合 `CONTEXT_LENGTH_MARKERS` 时走受控瘦身，而且严格保留第 0 条 System 与用户原始 `<context_materials>`。",
            ),
            (
                "循环减半窗口一直重试到成功为止",
                "高并发下如果一段代码本身就极其巨大，连发 4–5 次缩水调用会白烧钱还会彻底打穿整个请求的延迟 SLA。",
                "限定「至多一次 `context_shrink`」，一次救回即转为成功，仍不行立即返回清晰可操作的 `LLM_CONTEXT_TOO_LONG`。",
            ),
        ],
    },
    "bug_diff": {
        "title": "混同普通 400 + 原样死重试 vs 精确分类 + 工具观察瘦身单次救回",
        "bad_code": (
            "# 旧做法：未识别 context_length 标记，既报成配错模型参数，也不会对大块 tool output 瘦身\n"
            "if not fu_result.ok:\n"
            "    return fu_result  # 报错笼统显示 HTTP 400"
        ),
        "good_code": (
            "# 现行做法：精确判别超窗并调用 compact_react_messages_for_retry 发起唯一一次 context_shrink 重试\n"
            "if not fu_result.ok and is_context_length_result(fu_result) and (deadline - time.monotonic()) > 2.0:\n"
            "    shrunk_react = compact_react_messages_for_retry(react_messages)\n"
            "    fu_call = dict(..., retry_kind='context_shrink', ...)\n"
            "    fu_result, _ = await stream_attempt(adapter, cfg, model, shrunk_react, ...)"
        ),
        "why_it_matters": (
            "既把误诊为配置错误的工单清零，又能用最小代价把偶发工具结果过大打爆的 ReAct 回合在 1 跳内自动救活。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：双端 Context Overflow 错因识别与专属目录条目",
            "file_path": "server/app/platform/errors/renderer.py",
            "line_range": "L132-L139",
            "context_note": "覆盖主流模型的 HTTP JSON error body 和流式 SSE 报错文案，严格走脱敏目录输出。",
            "code": (
                "CONTEXT_LENGTH_MARKERS: tuple[str, ...] = (\n"
                "    'context_length_exceeded', 'maximum context length', 'context window',\n"
                "    'too many tokens', 'prompt is too long', 'input is too long',\n"
                ")\n"
                "if info.get('context_too_long') is True or (\n"
                "    effective_stream_error and any(tok in effective_stream_error.lower() for tok in CONTEXT_LENGTH_MARKERS)\n"
                "):\n"
                "    return 'LLM_CONTEXT_TOO_LONG', ctx, None"
            ),
            "annotations": [
                ("L382-L400", "`LLM_CONTEXT_TOO_LONG` 定义 `retryable=False`，避免网关层盲目退避重发浪费成本。"),
                ("L976-L986", "统一收敛 OpenAI/Anthropic/DeepSeek/vLLM 等主流引擎的长度报错关键词。"),
                ("L1025-L1028", "判定优先级放在通用 `LLM_BAD_REQUEST` 之前，杜绝错分类。"),
            ],
        },
        {
            "step_title": "步 2：保留核心边界的 ReAct 工具观察紧凑压缩函数",
            "file_path": "server/app/ai/memory/short_term/shrink_refit.py",
            "line_range": "L136-L150",
            "context_note": "故意不动 System（idx=0）和用户原始请求，仅对超长 `role=='tool'` 消息按远近分档截短。",
            "code": (
                "def compact_react_messages_for_retry(react_messages, *, keep_recent_tail=2, max_tool_chars=240, max_recent_tool_chars=600):\n"
                "    copied = [dict(m) for m in react_messages]\n"
                "    cutoff = max(2, len(copied) - keep_recent_tail)\n"
                "    out = []\n"
                "    for idx, msg in enumerate(copied):\n"
                "        if msg.get('role') == 'tool':\n"
                "            content = str(msg.get('content') or '')\n"
                "            cap = max_tool_chars if idx < cutoff else max_recent_tool_chars\n"
                "            if len(content) > cap:\n"
                "                msg = {**msg, 'content': content[:cap] + '\\n...[compacted tool observation due to context budget]'}\n"
                "        out.append(msg)\n"
                "    return out"
            ),
            "annotations": [
                ("L151", "确保消息列表前两位（System + 用户首问与 Pinned Facts）绝对不进入压缩区。"),
                ("L156", "越早期的 `role == 'tool'` 压缩越狠（240 字），刚拿到的最新一两轮工具返回多留 600 字保连贯推理。"),
                ("L160", "保留显式 `[compacted tool observation ...]` 标记，避免模型误以为代码/原文天然就只到那一行结束。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "在处理 Agent 多轮工具调用时，一个特别常见却常被敷衍过去的问题是「上下文窗口超限」：很多系统只当普通 400 处理或反复用原包重试。"
            "我先在错误目录层把各家模型流式和非流式上下文超长关键词精准隔离成专属不可盲重试错误，再给 ReAct 跟进路径加了一跳保 System 和 Pinned Facts 不动、"
            "只压缩庞大工具返回值的单次自愈重试，救不回来才立刻给出可操作报错，避免无效重烧 token。"
        ),
        "chains": [
            {
                "topic": "分类隔离与自愈重试的工程克制",
                "q1": "为什么上下超限要把错误标记为 `retryable=False`，转头又自己在代码里写了一层重试？这不矛盾吗？",
                "intent1": "考察区分「基础设施无脑重试（Blind Retry）」与「改变输入的收敛修复（Mutating Recovery）」。",
                "a1": (
                    "完全不矛盾！`retryable=False` 是针对外层退避重试器和前端自动重试按钮说的——原封不动重发同一个超长包必死无疑；"
                    "而 `context_shrink` 是唯一允许触发的「先改写输入（把工具大段返回缩成 240/600 字摘要）、确认剩余预算 >= 128 tokens 且时间够之后」的一次性收敛抢救。"
                    "而且它限死最多尝试 1 次，绝不进化成雪崩重传循环。"
                ),
                "q2": "如果压缩完还是因为用户自己粘贴了 10 万字输入直接超窗怎么办？",
                "intent2": "确认最坏情况下的用户体验及成本/安全兜底。",
                "a2": (
                    "在送出前 `sh_fu_output >= 128` 检查就已经先把算力算过头的情况直接挡下来，根本不会把注定报错的包发到公网网关；"
                    "最终走到失败出口时映射为脱敏的双语 `LLM_CONTEXT_TOO_LONG`，明确告知用户是当前单次上下文过大，引导精简文本或新开会话，绝不暴露上游网关原始调试栈。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "Token 计算与重算预算时若碰到未在本地维护精确分词表的冷门小模型，依赖字符保守估算系数，可能保留略多安全余量。",
        "`compact_react_messages_for_retry` 对早先大体积工具返回的尾部截断是有损操作；虽然单次重试救活率高，极端依赖工具输出最末尾 5 行的任务仍可能需要引导模型缩小检索范围重写参数。",
    ],
}

SPECS_TRACK_4B = [C2_SPEC, D6_SPEC]
