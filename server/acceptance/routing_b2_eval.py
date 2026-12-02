"""Held-out 40-case Intent Routing Benchmark: Legacy Regex vs Wave 3 3-Tier Hybrid Router (B2).

All `BLIND_CASES` are strictly disjoint from `intent_routing_v1.json` contract cases and
`intent_router._SEMANTIC_PROTOTYPES` (enforced by automated anti-leakage tests).
"""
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
    # Group A: Canonical high-frequency utterances incl. CJK+ASCII no-space edge cases (12)
    {"id": "B01", "stratum": "canonical", "text": "帮我组一套大模型推理优化正式考试试卷", "gold": "exam:explain:exam"},
    {"id": "B02", "stratum": "canonical", "text": "打开岗位差距面板看看能力快照", "gold": "analyst:explain:benchmark"},
    {"id": "B03", "stratum": "canonical", "text": "粘贴美团资深AI工程师JD做匹配", "gold": "resume:jd:jd"},
    {"id": "B04", "stratum": "canonical", "text": "上传昨天整理的腾讯三面面经资料", "gold": "collect:explain:import"},
    {"id": "B05", "stratum": "canonical", "text": "去题库查一下向量索引相关的真题", "gold": "collect:explain:questions"},
    {"id": "B06", "stratum": "canonical", "text": "看看我最近的考试趋势与历次得分", "gold": "analyst:explain:history"},
    {"id": "B07", "stratum": "canonical", "text": "查看今天的每日安排与复习计划", "gold": "coach:explain:plan"},
    {"id": "B08", "stratum": "canonical", "text": "抽几张抽查卡背一下混合检索公式", "gold": "coach:explain:flashcard"},
    {"id": "B09", "stratum": "canonical", "text": "来个五分钟随堂测quiz热身", "gold": "coach:explain:quiz"},
    {"id": "B10", "stratum": "canonical", "text": "扮演面试官围绕高并发限流面试我", "gold": "interviewer:interview:none"},
    {"id": "B11", "stratum": "canonical", "text": "结合我的项目仓库梳理STAR表达", "gold": "resume:project:none"},
    {"id": "B12", "stratum": "canonical", "text": "解释一下 FlashAttention 分块 Softmax 在线重缩放原理", "gold": "coach:explain:none"},
    # Group B: Held-out colloquial & indirect utterances (strictly unseen phrasing, 18)
    {"id": "B13", "stratum": "colloquial_long_tail", "text": "整一份闭卷限时摸底测，看我现在能考几分", "gold": "exam:explain:exam"},
    {"id": "B14", "stratum": "colloquial_long_tail", "text": "Run a timed assessment on distributed caching for me", "gold": "exam:explain:exam"},
    {"id": "B15", "stratum": "colloquial_long_tail", "text": "帮我摸排下目前还有哪些薄弱维度存在短板", "gold": "analyst:explain:benchmark"},
    {"id": "B16", "stratum": "colloquial_long_tail", "text": "Show my readiness gap for staff backend roles", "gold": "analyst:explain:benchmark"},
    {"id": "B17", "stratum": "colloquial_long_tail", "text": "把猎头刚发来的这份岗位任职要求贴给你对一下", "gold": "resume:jd:jd"},
    {"id": "B18", "stratum": "colloquial_long_tail", "text": "Check how well I fit these role requirements from the job opening", "gold": "resume:jd:jd"},
    {"id": "B19", "stratum": "colloquial_long_tail", "text": "下午刚跟快手考官聊完，把被问到的三道系统题收进库里沉淀下", "gold": "collect:explain:import"},
    {"id": "B20", "stratum": "colloquial_long_tail", "text": "Please archive the system design questions I got asked this afternoon", "gold": "collect:explain:import"},
    {"id": "B21", "stratum": "colloquial_long_tail", "text": "拿多副本脑裂当题面，对我做一场高压连续追问深挖回答边界", "gold": "interviewer:interview:none"},
    {"id": "B22", "stratum": "colloquial_long_tail", "text": "Grill me hard and probe my answers on MVCC snapshot isolation", "gold": "interviewer:interview:none"},
    {"id": "B23", "stratum": "colloquial_long_tail", "text": "我想把异步连接池这块代码贡献包装成三面能讲出彩的实战亮点", "gold": "resume:project:none"},
    {"id": "B24", "stratum": "colloquial_long_tail", "text": "Help me articulate my engineering work on the Outbox worker", "gold": "resume:project:none"},
    {"id": "B25", "stratum": "colloquial_long_tail", "text": "上面那堆矩阵推导看得云里雾里，能打个日常生活的比方让新手听懂吗", "gold": "coach:simplify:none"},
    {"id": "B26", "stratum": "colloquial_long_tail", "text": "That proof was way too dense, explain it like I am new to ML", "gold": "coach:simplify:none"},
    {"id": "B27", "stratum": "colloquial_long_tail", "text": "下面是我试着答的一版思路，帮我挑毛病看看哪里扣分漏了采分点", "gold": "coach:critique:none"},
    {"id": "B28", "stratum": "colloquial_long_tail", "text": "Poke holes in my explanation and flag any missing rubric points", "gold": "coach:critique:none"},
    {"id": "B29", "stratum": "colloquial_long_tail", "text": "翻一下我前几回测评的成绩波动看看最近有没有进步", "gold": "analyst:explain:history"},
    {"id": "B30", "stratum": "colloquial_long_tail", "text": "这几天时间紧，帮我排一条优先补齐弱项的复习路线", "gold": "coach:explain:plan"},
    # Group C: Adversarial technical tradeoff / domain questions (must NOT false-positive into panels or CLARIFY, 4)
    {"id": "B31", "stratum": "technical_negative", "text": "高并发写场景下拿不准是先更新数据库还是先删缓存更安全？", "gold": "coach:explain:none"},
    {"id": "B32", "stratum": "technical_negative", "text": "向量搜索服务的尾延迟毛刺问题一般从哪几层排查？", "gold": "coach:explain:none"},
    {"id": "B33", "stratum": "technical_negative", "text": "存算分离架构与本地盘架构在故障恢复上的延迟差距主要来自哪里？", "gold": "coach:explain:none"},
    {"id": "B34", "stratum": "technical_negative", "text": "为什么网关限流器经常设计成多级令牌桶来做两道防线？", "gold": "coach:why:none"},
    # Group D: Genuinely underspecified / competing multi-workflow utterances requiring Clarification Gate (6)
    {"id": "B35", "stratum": "ambiguous_clarify", "text": "麻烦帮我处理下这块。", "gold": "CLARIFY"},
    {"id": "B36", "stratum": "ambiguous_clarify", "text": "刚才那个怎么搞？", "gold": "CLARIFY"},
    {"id": "B37", "stratum": "ambiguous_clarify", "text": "Please handle the previous one for me.", "gold": "CLARIFY"},
    {"id": "B38", "stratum": "ambiguous_clarify", "text": "我有点犹豫该先组卷考试摸底，还是先把旧面经导入归档。", "gold": "CLARIFY"},
    {"id": "B39", "stratum": "ambiguous_clarify", "text": "拿不准现在该先做模拟面试，还是先看学习计划补基础。", "gold": "CLARIFY"},
    {"id": "B40", "stratum": "ambiguous_clarify", "text": "Should I first run an assessment exam or import notes from yesterday?", "gold": "CLARIFY"},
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
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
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

    neg_idx = [i for i, c in enumerate(BLIND_CASES) if c["stratum"] == "technical_negative"]
    negative_specificity = sum(1 for i in neg_idx if hybrid_preds[i] == golds[i]) / len(neg_idx)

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
        "technical_negative_specificity": round(negative_specificity, 4),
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
