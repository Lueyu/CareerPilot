"""Held-out 36-case Intent Routing Benchmark: Legacy Regex vs Wave 3 3-Tier Hybrid Router (B2)."""
from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from app.services.intent_router import (
    INTENT_ROUTER_VERSION,
    load_shared_intent_spec,
    route_hybrid_intent,
)

# Exact legacy regex rules from pre-Wave-3 `model.ts` & `study_chat.py` (for honest head-to-head comparison)
_LEGACY_INTENTS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("exam", "exam", re.compile(r"(?:组卷|组.{0,8}试卷|组.{0,8}考试|开始.{0,6}考试|出.{0,6}试卷|(?:create|start|configure).{0,12}\bexam\b)", re.I)),
    ("benchmark", "analyst", re.compile(r"(?:能力差距|岗位差距|岗位对标|能力对标|能力快照|competency benchmark|skill gap)", re.I)),
    ("jd", "resume", re.compile(r"(?:粘贴|导入|保存|设置).{0,12}(?:\bJD\b|职位描述|目标岗位)|(?:import|paste|save).{0,12}\bJD\b", re.I)),
    ("import", "collect", re.compile(r"(?:导入|上传).{0,12}(?:面经|资料|材料|文件)|import.{0,8}(?:notes|materials)", re.I)),
    ("questions", "collect", re.compile(r"题库|\bquestion bank\b", re.I)),
    ("history", "analyst", re.compile(r"(?:考试记录|考试趋势|最近.{0,8}考试|考试历史|exam history)", re.I)),
    ("plan", "coach", re.compile(r"学习计划|每日安排|今天学什么|study plan", re.I)),
    ("flashcard", "coach", re.compile(r"闪卡|复习卡|flashcards?", re.I)),
    ("quiz", "coach", re.compile(r"小测|测验|quiz", re.I)),
    ("practice", "coach", re.compile(r"(?:开始|安排|来|做|练).{0,8}(?:练习|道题)|(?:start|give me).{0,8}practice", re.I)),
)

_LEGACY_ROLES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("interviewer", re.compile(r"模拟面试|扮演面试官|面试我|mock interview", re.I)),
    ("resume", re.compile(r"简历|STAR|梳理.{0,8}项目|\bJD\b|resume", re.I)),
    ("analyst", re.compile(r"分析.{0,10}(?:成绩|趋势|表现)|薄弱项|趋势分析", re.I)),
    ("collect", re.compile(r"面经|素材", re.I)),
)

_LEGACY_ACTIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("demo", re.compile(r"交互(网页|演示)|可调参数|interactive (?:demo|simulation)", re.I)),
    ("improve", re.compile(r"补强|项目改进|improve my project", re.I)),
    ("project", re.compile(r"结合.{0,60}项目|我的项目|my project|careerpilot.{0,40}(项目|代码|实现|架构|讲解)", re.I)),
    ("diagram", re.compile(r"画(一张|个|一下)?图|时序图|架构图|状态图|(?:draw|show|create) (?:me )?(?:a |an )?(?:(?:sequence|architecture|state) )?diagram", re.I)),
    ("interview", re.compile(r"模拟面试|面试官追问|mock interview|interview me", re.I)),
    ("critique", re.compile(r"点评.{0,6}回答|(?:review|critique) my answer", re.I)),
    ("jd", re.compile(r"岗位描述|根据.{0,10}JD|job description", re.I)),
    ("simplify", re.compile(r"没(听|看)懂|simplify|simpler terms", re.I)),
    ("why", re.compile(r"为什么|为何|设计理由|取舍|\bwhy\b", re.I)),
    ("mechanism", re.compile(r"怎么(工作|实现|运行)|如何(工作|实现|运行)|机制|调用链|执行流程|\bhow does\b", re.I)),
)

BLIND_CASES: tuple[dict[str, Any], ...] = (
    # Group A: Canonical high-frequency utterances (12)
    {"id": "B01", "stratum": "canonical", "text": "帮我组一套分布式一致性试卷", "gold": "exam:explain:exam"},
    {"id": "B02", "stratum": "canonical", "text": "查看我的岗位差距与能力快照", "gold": "analyst:explain:benchmark"},
    {"id": "B03", "stratum": "canonical", "text": "粘贴目标岗位 JD 做匹配分析", "gold": "resume:jd:jd"},
    {"id": "B04", "stratum": "canonical", "text": "上传一份刚整理的面经文件", "gold": "collect:explain:import"},
    {"id": "B05", "stratum": "canonical", "text": "打开题库看看有哪些 RAG 题", "gold": "collect:explain:questions"},
    {"id": "B06", "stratum": "canonical", "text": "拉一下最近考试记录", "gold": "analyst:explain:history"},
    {"id": "B07", "stratum": "canonical", "text": "今天学什么？看看学习计划", "gold": "coach:explain:plan"},
    {"id": "B08", "stratum": "canonical", "text": "抽几张闪卡巩固记忆", "gold": "coach:explain:flashcard"},
    {"id": "B09", "stratum": "canonical", "text": "来一次快速小测 quiz", "gold": "coach:explain:quiz"},
    {"id": "B10", "stratum": "canonical", "text": "模拟面试一下 Redis 缓存击穿", "gold": "interviewer:interview:none"},
    {"id": "B11", "stratum": "canonical", "text": "结合我的项目梳理 STAR 话术", "gold": "resume:project:none"},
    {"id": "B12", "stratum": "canonical", "text": "解释什么是 PagedAttention 虚拟块表", "gold": "coach:explain:none"},
    # Group B: Colloquial & indirect long-tail utterances where pure legacy regex silently failed (18)
    {"id": "B13", "stratum": "colloquial_long_tail", "text": "给我拉一套限时闭卷模考卷，测测真实水平能拿几分", "gold": "exam:explain:exam"},
    {"id": "B14", "stratum": "colloquial_long_tail", "text": "Give me a timed diagnostic assessment paper on LLM systems", "gold": "exam:explain:exam"},
    {"id": "B15", "stratum": "colloquial_long_tail", "text": "盘点下我现在的短板缺口，看哪些技术维度还没有独立证据覆盖", "gold": "analyst:explain:benchmark"},
    {"id": "B16", "stratum": "colloquial_long_tail", "text": "看看我离阿里 P6 Agent 岗还差多少", "gold": "analyst:explain:benchmark"},
    {"id": "B17", "stratum": "colloquial_long_tail", "text": "这是我从招聘网站拷下来的职位要求和职责，帮我看看匹配度", "gold": "resume:jd:jd"},
    {"id": "B18", "stratum": "colloquial_long_tail", "text": "Here is the job posting requirements for senior AI engineer", "gold": "resume:jd:jd"},
    {"id": "B19", "stratum": "colloquial_long_tail", "text": "刚跟字节一面官聊完，趁热把被问到的几个问题记到库里归档进来", "gold": "collect:explain:import"},
    {"id": "B20", "stratum": "colloquial_long_tail", "text": "Save these interview questions I was just asked today into my collection", "gold": "collect:explain:import"},
    {"id": "B21", "stratum": "colloquial_long_tail", "text": "充当严厉考官一轮轮追问压力测试我，深挖我的回答漏洞", "gold": "interviewer:interview:none"},
    {"id": "B22", "stratum": "colloquial_long_tail", "text": "Grill me with follow-up questions on Raft consensus", "gold": "interviewer:interview:none"},
    {"id": "B23", "stratum": "colloquial_long_tail", "text": "怎么向二面官包装我的贡献、讲透我代码里的防重放项目经历话术", "gold": "resume:project:none"},
    {"id": "B24", "stratum": "colloquial_long_tail", "text": "Help me articulate my codebase architecture contribution", "gold": "resume:project:none"},
    {"id": "B25", "stratum": "colloquial_long_tail", "text": "刚才那段太绕太抽象了，换个零基础小白能秒懂的大白话讲法", "gold": "coach:simplify:none"},
    {"id": "B26", "stratum": "colloquial_long_tail", "text": "That derivation was too dense, explain it in plain everyday analogy", "gold": "coach:simplify:none"},
    {"id": "B27", "stratum": "colloquial_long_tail", "text": "我试着答了一段，帮我挑挑刺评判下我这个回答漏了得分点没有", "gold": "coach:critique:none"},
    {"id": "B28", "stratum": "colloquial_long_tail", "text": "Poke holes in my draft answer on HNSW graph search", "gold": "coach:critique:none"},
    {"id": "B29", "stratum": "colloquial_long_tail", "text": "拉一下我前几次模考成绩看看分数变化曲线有没有进步", "gold": "analyst:explain:history"},
    {"id": "B30", "stratum": "colloquial_long_tail", "text": "接下来这周按什么先后顺序补课？排一下优先攻克清单", "gold": "coach:explain:plan"},
    # Group C: Genuinely underspecified / conflicting multi-intent utterances requiring Clarification Gate (6)
    {"id": "B31", "stratum": "ambiguous_clarify", "text": "帮我弄一下刚才那个。", "gold": "CLARIFY"},
    {"id": "B32", "stratum": "ambiguous_clarify", "text": "这个怎么弄？", "gold": "CLARIFY"},
    {"id": "B33", "stratum": "ambiguous_clarify", "text": "Do that for me.", "gold": "CLARIFY"},
    {"id": "B34", "stratum": "ambiguous_clarify", "text": "我有点纠结该先组卷考试还是先把面经导入进来。", "gold": "CLARIFY"},
    {"id": "B35", "stratum": "ambiguous_clarify", "text": "拿不准是先看能力差距还是直接开始练习。", "gold": "CLARIFY"},
    {"id": "B36", "stratum": "ambiguous_clarify", "text": "Not sure whether to start an exam or import my notes first.", "gold": "CLARIFY"},
)


def _legacy_route(text: str) -> str:
    m_intent = None
    m_role = None
    for intent, role, pat in _LEGACY_INTENTS:
        if pat.search(text):
            m_intent, m_role = intent, role
            break
    if m_role is None:
        for role, pat in _LEGACY_ROLES:
            if pat.search(text):
                m_role = role
                break
    role_final = m_role or "coach"
    act_final = "explain"
    for act, pat in _LEGACY_ACTIONS:
        if pat.search(text):
            act_final = act
            break
    return f"{role_final}:{act_final}:{m_intent or 'none'}"


def _compute_macro_f1(golds: list[str], preds: list[str]) -> dict[str, float]:
    labels = sorted(set(golds) | set(preds))
    f1s: list[float] = []
    precs: list[float] = []
    recs: list[float] = []
    for lb in labels:
        tp = sum(1 for g, p in zip(golds, preds) if g == lb and p == lb)
        fp = sum(1 for g, p in zip(golds, preds) if g != lb and p == lb)
        fn = sum(1 for g, p in zip(golds, preds) if g == lb and p != lb)
        if tp + fn == 0:
            # Label only appeared as false positive
            continue
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r = tp / (tp + fn)
        f1 = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
        precs.append(p)
        recs.append(r)
        f1s.append(f1)
    acc = sum(1 for g, p in zip(golds, preds) if g == p) / len(golds)
    return {
        "accuracy": round(acc, 4),
        "macro_precision": round(sum(precs) / len(precs), 4),
        "macro_recall": round(sum(recs) / len(recs), 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4),
    }


async def run_b2_routing_benchmark() -> dict[str, Any]:
    _, shared_sha = load_shared_intent_spec()
    golds = [c["gold"] for c in BLIND_CASES]
    legacy_preds = [_legacy_route(c["text"]) for c in BLIND_CASES]

    hybrid_preds: list[str] = []
    tier_counts: Counter[str] = Counter()
    per_case: list[dict[str, Any]] = []

    for c, leg_p in zip(BLIND_CASES, legacy_preds):
        dec = await route_hybrid_intent(c["text"])
        tier_counts[dec.tier_used] += 1
        hyb_p = "CLARIFY" if dec.needs_clarification else f"{dec.role}:{dec.action}:{dec.panel_intent or 'none'}"
        hybrid_preds.append(hyb_p)
        per_case.append(
            {
                "id": c["id"],
                "stratum": c["stratum"],
                "gold": c["gold"],
                "legacy_pred": leg_p,
                "hybrid_pred": hyb_p,
                "tier_used": dec.tier_used,
                "confidence": dec.confidence,
                "hybrid_correct": hyb_p == c["gold"],
                "legacy_correct": leg_p == c["gold"],
            }
        )

    legacy_overall = _compute_macro_f1(golds, legacy_preds)
    hybrid_overall = _compute_macro_f1(golds, hybrid_preds)

    lt_idx = [i for i, c in enumerate(BLIND_CASES) if c["stratum"] == "colloquial_long_tail"]
    legacy_long_tail = _compute_macro_f1([golds[i] for i in lt_idx], [legacy_preds[i] for i in lt_idx])
    hybrid_long_tail = _compute_macro_f1([golds[i] for i in lt_idx], [hybrid_preds[i] for i in lt_idx])

    amb_idx = [i for i, c in enumerate(BLIND_CASES) if c["stratum"] == "ambiguous_clarify"]
    clarify_recall = sum(1 for i in amb_idx if hybrid_preds[i] == "CLARIFY") / len(amb_idx)

    return {
        "benchmark": "wave3-b2-three-tier-hybrid-intent-routing",
        "generated_at": "2026-12-02",
        "router_version": INTENT_ROUTER_VERSION,
        "shared_spec_sha256": shared_sha,
        "case_count": len(BLIND_CASES),
        "tier_distribution": dict(tier_counts),
        "overall_metrics": {
            "legacy_regex": legacy_overall,
            "hybrid_3tier": hybrid_overall,
            "macro_f1_gain": round(hybrid_overall["macro_f1"] - legacy_overall["macro_f1"], 4),
            "accuracy_gain": round(hybrid_overall["accuracy"] - legacy_overall["accuracy"], 4),
        },
        "colloquial_long_tail_metrics": {
            "legacy_regex": legacy_long_tail,
            "hybrid_3tier": hybrid_long_tail,
            "macro_f1_gain": round(hybrid_long_tail["macro_f1"] - legacy_long_tail["macro_f1"], 4),
        },
        "clarification_gate_recall": round(clarify_recall, 4),
        "cases": per_case,
    }


if __name__ == "__main__":
    report = asyncio.run(run_b2_routing_benchmark())
    out = Path(__file__).resolve().parents[2] / "docs" / "benchmarks" / "routing-b2-hybrid-20261202.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ov = report["overall_metrics"]
    print(
        f"Wrote {out.name}: legacy_f1={ov['legacy_regex']['macro_f1']} -> "
        f"hybrid_f1={ov['hybrid_3tier']['macro_f1']} (gain=+{ov['macro_f1_gain']})"
    )
