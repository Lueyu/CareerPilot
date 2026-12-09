"""Held-out >=104-case Cross-Industry Intent Routing Benchmark: Legacy Regex vs B10 Hybrid Router.

All `BLIND_CASES` are strictly disjoint from `intent_routing_v1.json` contract cases and
`vector_tier._SEMANTIC_PROTOTYPES` (enforced by automated anti-leakage tests and SHA-256 lock).
Supports `--mode live` (real lightweight LLM with `thinking="disabled"` + repeat cache-hit pass)
and `--mode offline` (local ONNX `bge-small-zh-v1.5` fallback).
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_ROOT.parent
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from app.ai.harness import routing as routing_pkg  # noqa: E402
from app.ai.harness.routing import (  # noqa: E402
    INTENT_ROUTER_VERSION,
    clear_route_decision_cache,
    load_shared_intent_spec,
    route_hybrid_intent,
)
from app.ai.llm.adapter.transport import build_transport_hooks, execute_transport_call  # noqa: E402
from app.ai.llm.adapter.types import LLMCallResult, normalize_messages  # noqa: E402
from app.ai.llm.dialect import resolve_dialect  # noqa: E402
from app.ai.llm.structured_output import run_structured_completion  # noqa: E402

DEFAULT_SECRETS_PATH = Path(r"D:\agent-interview\personal\rsi-secrets.local.env")
DEFAULT_LIVE_OUTPUT = REPO_ROOT / "docs" / "benchmarks" / "routing-b10-live-20261207.json"


class _LiveRoutingBenchAdapter:
    """Standalone real-LLM adapter exercising production dialect + structured decoding + HTTP transport without DB billing."""

    def __init__(self) -> None:
        self.call_count = 0
        self.total_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    async def complete(
        self,
        messages,
        *,
        cfg: dict[str, Any] | None = None,
        tools=None,
        tool_choice=None,
        json_mode: bool = False,
        response_format=None,
        timeout: float = 12.0,
        reasoning_effort: str | None = None,
        stream: bool = False,
        cache_prefix: bool = True,
        prompt_cache_key: str | None = None,
        **_extra: Any,
    ) -> LLMCallResult:
        assert cfg is not None
        wire_messages = normalize_messages(messages)
        headers = {"Authorization": f"Bearer {cfg['api_key']}"}
        payload: dict[str, Any] = {
            "model": cfg.get("model") or "",
            "messages": wire_messages,
            "temperature": 0.1,
            "max_tokens": int(cfg.get("output_limit") or 120),
        }
        dialect = resolve_dialect(cfg.get("provider"), cfg.get("model"))
        dialect.apply_request_options(
            payload,
            cfg=cfg,
            stream=stream,
            json_mode=json_mode,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice,
            reasoning_effort=reasoning_effort,
            cache_prefix=cache_prefix,
            prompt_cache_key=prompt_cache_key,
        )
        t0 = time.perf_counter()
        t0_ref = [t0]
        call_meta: dict[str, Any] = {"transport_events": []}
        rec_evt, rec_hdr = build_transport_hooks(call_meta, t0_ref)
        outcome_sink: dict[str, Any] = {}
        outcome = await execute_transport_call(
            cfg=cfg,
            headers=headers,
            payload=payload,
            tools=tools,
            stream=stream,
            timeout=max(timeout, 12.0),
            total_timeout=None,
            first_content_timeout=None,
            on_content=None,
            on_reasoning=None,
            call_meta=call_meta,
            t0=t0,
            record_transport_event=rec_evt,
            record_response_headers=rec_hdr,
            outcome_sink=outcome_sink,
        )
        self.call_count += 1
        usage = outcome.get("validated_usage")
        if isinstance(usage, dict):
            for k in self.total_usage:
                self.total_usage[k] += int(usage.get(k) or 0)
        return LLMCallResult(
            ok=bool(outcome.get("ok")),
            content=outcome.get("content_out"),
            tool_calls=tuple(outcome.get("tool_calls_out") or ()),
            usage=usage,
            error=outcome.get("error_info"),
            finish_reason=call_meta.get("finish_reason"),
            meta=call_meta,
        )

    async def complete_structured(
        self,
        messages,
        schema,
        *,
        cfg: dict[str, Any] | None = None,
        repair_shots: int = 0,
        billing_scope=None,
        prompt_bundle: str | None = None,
        **kwargs: Any,
    ):
        return await run_structured_completion(
            self,
            messages,
            schema,
            cfg=cfg,
            repair_shots=repair_shots,
            billing_scope=billing_scope,
            prompt_bundle=prompt_bundle,
            **kwargs,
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
    ("project", re.compile(r"结合.{0,60}项目|我的项目|my project|interviewbuddy.{0,40}(项目|代码|实现|架构|讲解)", re.I)),
    ("diagram", re.compile(r"画(一张|个|一下)?图|时序图|架构图|状态图|(?:draw|show|create) (?:me )?(?:a |an )?(?:(?:sequence|architecture|state) )?diagram", re.I)),
    ("interview", re.compile(r"模拟面试|面试官追问|mock interview|interview me", re.I)),
    ("critique", re.compile(r"点评.{0,6}回答|(?:review|critique) my answer", re.I)),
    ("jd", re.compile(r"岗位描述|根据.{0,10}JD|job description", re.I)),
    ("simplify", re.compile(r"没(听|看)懂|simplify|simpler terms", re.I)),
    ("why", re.compile(r"为什么|为何|设计理由|取舍|\bwhy\b", re.I)),
    ("mechanism", re.compile(r"怎么(工作|实现|运行)|如何(工作|实现|运行)|机制|调用链|执行流程|\bhow does\b", re.I)),
)

BLIND_CASES: tuple[dict[str, Any], ...] = (
    # =========================================================================
    # Group A: Canonical high-frequency utterances (20 cases: B01-B12 + B41-B48)
    # =========================================================================
    {"id": "B01", "stratum": "canonical", "domain": "Algorithms/ML", "lang": "zh", "text": "帮我组一套大模型推理优化正式考试试卷", "gold": "exam:explain:exam"},
    {"id": "B02", "stratum": "canonical", "domain": "Backend", "lang": "zh", "text": "打开岗位差距面板看看能力快照", "gold": "analyst:explain:benchmark"},
    {"id": "B03", "stratum": "canonical", "domain": "Algorithms/ML", "lang": "zh", "text": "粘贴美团资深AI工程师JD做匹配", "gold": "resume:jd:jd"},
    {"id": "B04", "stratum": "canonical", "domain": "Backend", "lang": "zh", "text": "上传昨天整理的腾讯三面面经资料", "gold": "collect:explain:import"},
    {"id": "B05", "stratum": "canonical", "domain": "Algorithms/ML", "lang": "zh", "text": "去题库查一下向量索引相关的真题", "gold": "collect:explain:questions"},
    {"id": "B06", "stratum": "canonical", "domain": "Backend", "lang": "zh", "text": "看看我最近的考试趋势与历次得分", "gold": "analyst:explain:history"},
    {"id": "B07", "stratum": "canonical", "domain": "Backend", "lang": "zh", "text": "查看今天的每日安排与复习计划", "gold": "coach:explain:plan"},
    {"id": "B08", "stratum": "canonical", "domain": "Algorithms/ML", "lang": "zh", "text": "抽几张抽查卡背一下混合检索公式", "gold": "coach:explain:flashcard"},
    {"id": "B09", "stratum": "canonical", "domain": "Backend", "lang": "zh", "text": "来个五分钟随堂测quiz热身", "gold": "coach:explain:quiz"},
    {"id": "B10", "stratum": "canonical", "domain": "Backend", "lang": "zh", "text": "扮演面试官围绕高并发限流面试我", "gold": "interviewer:interview:none"},
    {"id": "B11", "stratum": "canonical", "domain": "Backend", "lang": "zh", "text": "结合我的项目仓库梳理STAR表达", "gold": "resume:project:none"},
    {"id": "B12", "stratum": "canonical", "domain": "Algorithms/ML", "lang": "zh", "text": "解释一下 FlashAttention 分块 Softmax 在线重缩放原理", "gold": "coach:explain:none"},
    {"id": "B41", "stratum": "canonical", "domain": "Product Management", "lang": "zh", "text": "帮我组一套B端SaaS产品经理正式考试试卷", "gold": "exam:explain:exam"},
    {"id": "B42", "stratum": "canonical", "domain": "Finance/Risk", "lang": "zh", "text": "导入这份量化风控岗位JD帮我对标一下", "gold": "resume:jd:jd"},
    {"id": "B43", "stratum": "canonical", "domain": "Operations/Legal", "lang": "zh", "text": "去题库里检索数据合规与隐私法务面试题", "gold": "collect:explain:questions"},
    {"id": "B44", "stratum": "canonical", "domain": "Frontend", "lang": "en", "text": "Give me a quick 5-minute quiz on React reconciliation", "gold": "coach:explain:quiz"},
    {"id": "B45", "stratum": "canonical", "domain": "Product Management", "lang": "en", "text": "Open my study plan for growth product interviews this week", "gold": "coach:explain:plan"},
    {"id": "B46", "stratum": "canonical", "domain": "Finance/Risk", "lang": "en", "text": "Create a formal exam covering derivatives pricing and VaR", "gold": "exam:explain:exam"},
    {"id": "B47", "stratum": "canonical", "domain": "Operations/Legal", "lang": "zh", "text": "扮演面试官围绕跨境供应链履约应急面试我", "gold": "interviewer:interview:none"},
    {"id": "B48", "stratum": "canonical", "domain": "Frontend", "lang": "zh", "text": "来一组闪卡背一下浏览器渲染管线与重排重绘", "gold": "coach:explain:flashcard"},
    # =========================================================================
    # Group B: Held-out cross-industry colloquial long-tail (58 cases: B13-B30 + B49-B88)
    # =========================================================================
    {"id": "B13", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "整一份闭卷限时摸底测，看我现在能考几分", "gold": "exam:explain:exam"},
    {"id": "B14", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "en", "text": "Run a timed assessment on distributed caching for me", "gold": "exam:explain:exam"},
    {"id": "B15", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "帮我摸排下目前还有哪些薄弱维度存在短板", "gold": "analyst:explain:benchmark"},
    {"id": "B16", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "en", "text": "Show my readiness gap for staff backend roles", "gold": "analyst:explain:benchmark"},
    {"id": "B17", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "把猎头刚发来的这份岗位任职要求贴给你对一下", "gold": "resume:jd:jd"},
    {"id": "B18", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "en", "text": "Check how well I fit these role requirements from the job opening", "gold": "resume:jd:jd"},
    {"id": "B19", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "下午刚跟快手考官聊完，把被问到的三道系统题收进库里沉淀下", "gold": "collect:explain:import"},
    {"id": "B20", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "en", "text": "Please archive the system design questions I got asked this afternoon", "gold": "collect:explain:import"},
    {"id": "B21", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "拿多副本脑裂当题面，对我做一场高压连续追问深挖回答边界", "gold": "interviewer:interview:none"},
    {"id": "B22", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "en", "text": "Grill me hard and probe my answers on MVCC snapshot isolation", "gold": "interviewer:interview:none"},
    {"id": "B23", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "我想把异步连接池这块代码贡献包装成三面能讲出彩的实战亮点", "gold": "resume:project:none"},
    {"id": "B24", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "en", "text": "Help me articulate my engineering work on the Outbox worker", "gold": "resume:project:none"},
    {"id": "B25", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "zh", "text": "上面那堆矩阵推导看得云里雾里，能打个日常生活的比方让新手听懂吗", "gold": "coach:simplify:none"},
    {"id": "B26", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "en", "text": "That proof was way too dense, explain it like I am new to ML", "gold": "coach:simplify:none"},
    {"id": "B27", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "下面是我试着答的一版思路，帮我挑毛病看看哪里扣分漏了采分点", "gold": "coach:critique:none"},
    {"id": "B28", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "en", "text": "Poke holes in my explanation and flag any missing rubric points", "gold": "coach:critique:none"},
    {"id": "B29", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "翻一下我前几回测评的成绩波动看看最近有没有进步", "gold": "analyst:explain:history"},
    {"id": "B30", "stratum": "colloquial_long_tail", "domain": "Backend", "lang": "zh", "text": "这几天时间紧，帮我排一条优先补齐弱项的复习路线", "gold": "coach:explain:plan"},
    # Algorithms/ML colloquial (8)
    {"id": "B49", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "zh", "text": "想检验下自己多模态对齐和RLHF的真实水平，给我来一场限时闭卷打分测", "gold": "exam:explain:exam"},
    {"id": "B50", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "en", "text": "Walk me through a ruthless technical grilling on LoRA rank selection and DPO stability", "gold": "interviewer:interview:none"},
    {"id": "B51", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "zh", "text": "帮我把去年做的召回粗排模型提效战果打磨成有说服力的面试故事", "gold": "resume:project:none"},
    {"id": "B52", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "en", "text": "Here is my spoken take on speculative decoding—tear it apart and tell me what a staff bar expects", "gold": "coach:critique:none"},
    {"id": "B53", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "zh", "text": "贝叶斯变分下界这一段公式太绕了，换个大白话生活例子给我顺一遍", "gold": "coach:simplify:none"},
    {"id": "B54", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "en", "text": "Where am I still falling short for an applied scientist L5 bar?", "gold": "analyst:explain:benchmark"},
    {"id": "B55", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "zh", "text": "今天二面被问到推理批处理和KV显存碎片，帮我把这几道题归档收进资料里", "gold": "collect:explain:import"},
    {"id": "B56", "stratum": "colloquial_long_tail", "domain": "Algorithms/ML", "lang": "en", "text": "Map out what ML infra areas I should tackle first over the next ten days", "gold": "coach:explain:plan"},
    # Product Management colloquial (8)
    {"id": "B57", "stratum": "colloquial_long_tail", "domain": "Product Management", "lang": "zh", "text": "猎头刚转来一份商业化增长负责人的招聘说明，帮我逐条看下我哪些经历能对上", "gold": "resume:jd:jd"},
    {"id": "B58", "stratum": "colloquial_long_tail", "domain": "Product Management", "lang": "en", "text": "Push back on my product sense pitch for an enterprise Copilot pricing tier like a VP", "gold": "interviewer:interview:none"},
    {"id": "B59", "stratum": "colloquial_long_tail", "domain": "Product Management", "lang": "zh", "text": "帮我把去年带队做的新客留存改版战果讲得更有商业厚度，适合终面聊", "gold": "resume:project:none"},
    {"id": "B60", "stratum": "colloquial_long_tail", "domain": "Product Management", "lang": "en", "text": "Audit my draft answer on core activation metric decomposition and point out weak logic", "gold": "coach:critique:none"},
    {"id": "B61", "stratum": "colloquial_long_tail", "domain": "Product Management", "lang": "zh", "text": "漏斗归因和Shapley值分配听得云里雾里，用开咖啡馆的例子给我讲明白", "gold": "coach:simplify:none"},
    {"id": "B62", "stratum": "colloquial_long_tail", "domain": "Product Management", "lang": "en", "text": "Pull up my score trajectory from the last few product case runs to see if I improved", "gold": "analyst:explain:history"},
    {"id": "B63", "stratum": "colloquial_long_tail", "domain": "Product Management", "lang": "zh", "text": "下午刚跟总监聊完商业化案例，把对方抛出来的四个灵魂拷问存进我的库里", "gold": "collect:explain:import"},
    {"id": "B64", "stratum": "colloquial_long_tail", "domain": "Product Management", "lang": "en", "text": "Give me a full closed-book scored test on B2B marketplace prioritization", "gold": "exam:explain:exam"},
    # Finance/Risk colloquial (8)
    {"id": "B65", "stratum": "colloquial_long_tail", "domain": "Finance/Risk", "lang": "zh", "text": "拿巴塞尔协议流动性覆盖率给我出套限时闭卷诊断测测底细", "gold": "exam:explain:exam"},
    {"id": "B66", "stratum": "colloquial_long_tail", "domain": "Finance/Risk", "lang": "en", "text": "Put me in the hot seat and drill me on credit default swap counterparty exposure", "gold": "interviewer:interview:none"},
    {"id": "B67", "stratum": "colloquial_long_tail", "domain": "Finance/Risk", "lang": "zh", "text": "把这家券商资管风控岗的任职资格清单发给你，帮我拆一下核心门槛", "gold": "resume:jd:jd"},
    {"id": "B68", "stratum": "colloquial_long_tail", "domain": "Finance/Risk", "lang": "en", "text": "Help me frame my intraday stress-testing engine rollout as a high-impact interview narrative", "gold": "resume:project:none"},
    {"id": "B69", "stratum": "colloquial_long_tail", "domain": "Finance/Risk", "lang": "zh", "text": "刚试着口述了一段信用评分卡KS值监控方案，你帮我挑挑刺看哪里容易被怼", "gold": "coach:critique:none"},
    {"id": "B70", "stratum": "colloquial_long_tail", "domain": "Finance/Risk", "lang": "en", "text": "Convexity and gamma hedging sound super abstract—break it down with a plain everyday metaphor", "gold": "coach:simplify:none"},
    {"id": "B71", "stratum": "colloquial_long_tail", "domain": "Finance/Risk", "lang": "zh", "text": "盘点下我距离高级量化风控岗位的胜任力标准还缺哪几块硬实力", "gold": "analyst:explain:benchmark"},
    {"id": "B72", "stratum": "colloquial_long_tail", "domain": "Finance/Risk", "lang": "en", "text": "Store the three fixed-income risk questions the quant desk asked me earlier today", "gold": "collect:explain:import"},
    # Operations/Legal colloquial (8)
    {"id": "B73", "stratum": "colloquial_long_tail", "domain": "Operations/Legal", "lang": "zh", "text": "对照这份跨境电商合规法务负责人的招聘条件，帮我看看哪块经验最吃香", "gold": "resume:jd:jd"},
    {"id": "B74", "stratum": "colloquial_long_tail", "domain": "Operations/Legal", "lang": "en", "text": "Challenge me with tough follow-up rounds on EU AI Act vendor liability clauses", "gold": "interviewer:interview:none"},
    {"id": "B75", "stratum": "colloquial_long_tail", "domain": "Operations/Legal", "lang": "zh", "text": "我把双十一大促仓配履约应急复盘写成了一段回答，帮我审审漏了什么关键点", "gold": "coach:critique:none"},
    {"id": "B76", "stratum": "colloquial_long_tail", "domain": "Operations/Legal", "lang": "en", "text": "How do I turn my global supply-chain SLA renegotiation into a standout leadership story?", "gold": "resume:project:none"},
    {"id": "B77", "stratum": "colloquial_long_tail", "domain": "Operations/Legal", "lang": "zh", "text": "标准合同条款SCC和数据出境安全评估太晦涩了，用浅显生活类比讲清楚行吗", "gold": "coach:simplify:none"},
    {"id": "B78", "stratum": "colloquial_long_tail", "domain": "Operations/Legal", "lang": "en", "text": "Check my recent diagnostic score progression across operations and compliance drills", "gold": "analyst:explain:history"},
    {"id": "B79", "stratum": "colloquial_long_tail", "domain": "Operations/Legal", "lang": "zh", "text": "下周就要终面了，帮我按优先级排一下合规审计和应急预案的冲刺先后次序", "gold": "coach:explain:plan"},
    {"id": "B80", "stratum": "colloquial_long_tail", "domain": "Operations/Legal", "lang": "en", "text": "Diagnose which legal-ops competencies I am still missing for a senior counsel role", "gold": "analyst:explain:benchmark"},
    # Frontend colloquial (8)
    {"id": "B81", "stratum": "colloquial_long_tail", "domain": "Frontend", "lang": "zh", "text": "想把微前端沙箱隔离和首屏LCP降到1秒内的战果包装成二面高光经历", "gold": "resume:project:none"},
    {"id": "B82", "stratum": "colloquial_long_tail", "domain": "Frontend", "lang": "en", "text": "Run a strict timed paper covering WebAssembly memory, Core Web Vitals, and SSR streaming", "gold": "exam:explain:exam"},
    {"id": "B83", "stratum": "colloquial_long_tail", "domain": "Frontend", "lang": "zh", "text": "拿浏览器的合成层和事件循环当切入点，像严厉考官那样对我连续发问深挖", "gold": "interviewer:interview:none"},
    {"id": "B84", "stratum": "colloquial_long_tail", "domain": "Frontend", "lang": "en", "text": "That explanation of Fiber lanes and tearing was way too heavy—use a simple analogy", "gold": "coach:simplify:none"},
    {"id": "B85", "stratum": "colloquial_long_tail", "domain": "Frontend", "lang": "zh", "text": "帮我看看这段关于虚拟列表动态行高优化的试答草稿有哪些漏洞会被扣分", "gold": "coach:critique:none"},
    {"id": "B86", "stratum": "colloquial_long_tail", "domain": "Frontend", "lang": "en", "text": "Save the tricky TypeScript conditional-type questions from my onsite earlier today", "gold": "collect:explain:import"},
    {"id": "B87", "stratum": "colloquial_long_tail", "domain": "Frontend", "lang": "zh", "text": "看看我最近几回前端架构摸底的分数变化曲线，整体稳步上升了吗", "gold": "analyst:explain:history"},
    {"id": "B88", "stratum": "colloquial_long_tail", "domain": "Frontend", "lang": "en", "text": "Compare my background against this staff frontend role specification from a recruiter", "gold": "resume:jd:jd"},
    # =========================================================================
    # Group C: Adversarial cross-industry domain knowledge & tradeoff negatives (16 cases: B31-B34 + B89-B100)
    # Must route cleanly to `coach:*:none` — NEVER false-positive into panels or CLARIFY
    # =========================================================================
    {"id": "B31", "stratum": "technical_negative", "domain": "Backend", "lang": "zh", "text": "高并发写场景下拿不准是先更新数据库还是先删缓存更安全？", "gold": "coach:explain:none"},
    {"id": "B32", "stratum": "technical_negative", "domain": "Algorithms/ML", "lang": "zh", "text": "向量搜索服务的尾延迟毛刺问题一般从哪几层排查？", "gold": "coach:explain:none"},
    {"id": "B33", "stratum": "technical_negative", "domain": "Backend", "lang": "zh", "text": "存算分离架构与本地盘架构在故障恢复上的延迟差距主要来自哪里？", "gold": "coach:explain:none"},
    {"id": "B34", "stratum": "technical_negative", "domain": "Backend", "lang": "zh", "text": "为什么网关限流器经常设计成多级令牌桶来做两道防线？", "gold": "coach:why:none"},
    {"id": "B89", "stratum": "technical_negative", "domain": "Algorithms/ML", "lang": "zh", "text": "长上下文外推时 RoPE 线性插值与 YaRN 缩放各自适用什么条件？", "gold": "coach:explain:none"},
    {"id": "B90", "stratum": "technical_negative", "domain": "Algorithms/ML", "lang": "en", "text": "What is the practical difference between GQA and MLA for KV cache memory footprint?", "gold": "coach:explain:none"},
    {"id": "B91", "stratum": "technical_negative", "domain": "Product Management", "lang": "zh", "text": "在低流量 B 端产品做灰度实验时，拿不准该看留存率还是看功能渗透率，怎么界定？", "gold": "coach:explain:none"},
    {"id": "B92", "stratum": "technical_negative", "domain": "Product Management", "lang": "en", "text": "When does sequential testing beat fixed-horizon A/B testing for feature rollouts?", "gold": "coach:explain:none"},
    {"id": "B93", "stratum": "technical_negative", "domain": "Finance/Risk", "lang": "zh", "text": "尾部风险度量中 Expected Shortfall 相比传统 VaR 在次可加性上有什么优势？", "gold": "coach:explain:none"},
    {"id": "B94", "stratum": "technical_negative", "domain": "Finance/Risk", "lang": "en", "text": "In fixed-income portfolio risk, what separates key-rate duration from effective duration?", "gold": "coach:explain:none"},
    {"id": "B95", "stratum": "technical_negative", "domain": "Operations/Legal", "lang": "zh", "text": "跨境数据传输场景下，GDPR 的合法利益基础与明确同意在举证责任上有什么区别？", "gold": "coach:explain:none"},
    {"id": "B96", "stratum": "technical_negative", "domain": "Operations/Legal", "lang": "en", "text": "What are the key SLA penalty pitfalls when structuring multi-region third-party logistics contracts?", "gold": "coach:explain:none"},
    {"id": "B97", "stratum": "technical_negative", "domain": "Frontend", "lang": "zh", "text": "React 服务端流式渲染和局部注水在首字节时间与交互延迟上各自有什么表现？", "gold": "coach:explain:none"},
    {"id": "B98", "stratum": "technical_negative", "domain": "Frontend", "lang": "en", "text": "What causes layout thrashing when alternating DOM reads and style writes inside an animation frame?", "gold": "coach:explain:none"},
    {"id": "B99", "stratum": "technical_negative", "domain": "Backend", "lang": "zh", "text": "为什么分布式事务场景里常常优先选本地消息表而不是两阶段提交？", "gold": "coach:why:none"},
    {"id": "B100", "stratum": "technical_negative", "domain": "Algorithms/ML", "lang": "en", "text": "How does PagedAttention manage non-contiguous KV blocks during batched decoding?", "gold": "coach:mechanism:none"},
    # =========================================================================
    # Group D: Genuinely underspecified / competing multi-workflow utterances requiring Clarification Gate (14 cases: B35-B40 + B101-B108)
    # =========================================================================
    {"id": "B35", "stratum": "ambiguous_clarify", "domain": "General", "lang": "zh", "text": "麻烦帮我处理下这块。", "gold": "CLARIFY"},
    {"id": "B36", "stratum": "ambiguous_clarify", "domain": "General", "lang": "zh", "text": "刚才那个怎么搞？", "gold": "CLARIFY"},
    {"id": "B37", "stratum": "ambiguous_clarify", "domain": "General", "lang": "en", "text": "Please handle the previous one for me.", "gold": "CLARIFY"},
    {"id": "B38", "stratum": "ambiguous_clarify", "domain": "General", "lang": "zh", "text": "我有点犹豫该先组卷考试摸底，还是先把旧面经导入归档。", "gold": "CLARIFY"},
    {"id": "B39", "stratum": "ambiguous_clarify", "domain": "General", "lang": "zh", "text": "拿不准现在该先做模拟面试，还是先看学习计划补基础。", "gold": "CLARIFY"},
    {"id": "B40", "stratum": "ambiguous_clarify", "domain": "General", "lang": "en", "text": "Should I first run an assessment exam or import notes from yesterday?", "gold": "CLARIFY"},
    {"id": "B101", "stratum": "ambiguous_clarify", "domain": "General", "lang": "zh", "text": "这个帮我弄一下吧", "gold": "CLARIFY"},
    {"id": "B102", "stratum": "ambiguous_clarify", "domain": "General", "lang": "zh", "text": "再来一遍", "gold": "CLARIFY"},
    {"id": "B103", "stratum": "ambiguous_clarify", "domain": "General", "lang": "en", "text": "Not sure what to do here.", "gold": "CLARIFY"},
    {"id": "B104", "stratum": "ambiguous_clarify", "domain": "General", "lang": "en", "text": "Please fix that for me.", "gold": "CLARIFY"},
    {"id": "B105", "stratum": "ambiguous_clarify", "domain": "Product Management", "lang": "zh", "text": "我在纠结先看岗位对标能力差距，还是先直接做一场模拟面试。", "gold": "CLARIFY"},
    {"id": "B106", "stratum": "ambiguous_clarify", "domain": "Finance/Risk", "lang": "zh", "text": "不确定先梳理项目包装亮点，还是先对照目标职位描述查漏补缺。", "gold": "CLARIFY"},
    {"id": "B107", "stratum": "ambiguous_clarify", "domain": "Operations/Legal", "lang": "en", "text": "Debating whether to start a mock interview or review my study plan first.", "gold": "CLARIFY"},
    {"id": "B108", "stratum": "ambiguous_clarify", "domain": "Frontend", "lang": "en", "text": "Not sure whether to check my skill gap benchmark or run a practice drill right now.", "gold": "CLARIFY"},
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


def _compute_classification_metrics(golds: list[str], preds: list[str]) -> dict[str, float]:
    if not golds:
        return {
            "accuracy": 0.0,
            "micro_f1": 0.0,
            "macro_precision": 0.0,
            "macro_recall": 0.0,
            "macro_f1": 0.0,
        }
    labels = sorted(set(golds) | set(preds))
    f1s: list[float] = []
    precs: list[float] = []
    recs: list[float] = []
    total_tp = 0
    total_fp = 0
    total_fn = 0
    for lb in labels:
        tp = sum(1 for g, p in zip(golds, preds) if g == lb and p == lb)
        fp = sum(1 for g, p in zip(golds, preds) if g != lb and p == lb)
        fn = sum(1 for g, p in zip(golds, preds) if g == lb and p != lb)
        total_tp += tp
        total_fp += fp
        total_fn += fn
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
        precs.append(p)
        recs.append(r)
        f1s.append(f1)
    acc = sum(1 for g, p in zip(golds, preds) if g == p) / len(golds)
    micro_p = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0.0
    micro_r = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0.0
    micro_f1 = (2 * micro_p * micro_r / (micro_p + micro_r)) if (micro_p + micro_r) > 0 else 0.0
    return {
        "accuracy": round(acc, 4),
        "micro_f1": round(micro_f1, 4),
        "macro_precision": round(sum(precs) / len(precs), 4),
        "macro_recall": round(sum(recs) / len(recs), 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4),
    }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil((pct / 100.0) * len(ordered))) - 1))
    return round(ordered[idx], 2)


def _latency_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "max": 0.0}
    return {
        "count": len(values),
        "mean": round(sum(values) / len(values), 2),
        "p50": _percentile(values, 50),
        "p95": _percentile(values, 95),
        "max": round(max(values), 2),
    }


def _load_secrets_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def compute_blind_dataset_sha256() -> str:
    canonical = json.dumps(list(BLIND_CASES), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def run_b2_routing_benchmark(
    *,
    mode: str = "offline",
    secrets_path: Path = DEFAULT_SECRETS_PATH,
    model_override: str | None = None,
    concurrency: int = 6,
) -> dict[str, Any]:
    """Run the >=104-case cross-industry blind intent routing benchmark."""
    if mode not in ("offline", "live"):
        raise ValueError(f"Unsupported mode: {mode}")

    _, shared_sha = load_shared_intent_spec()
    dataset_sha = compute_blind_dataset_sha256()

    flash_llm_config: dict[str, Any] | None = None
    llm_meta: dict[str, Any] | None = None
    if mode == "live":
        env_map = _load_secrets_env(secrets_path)
        provider = env_map.get("LLM_PROVIDER") or os.environ.get("LLM_PROVIDER") or "deepseek"
        base_url = env_map.get("LLM_BASE_URL") or os.environ.get("LLM_BASE_URL") or ""
        api_key = env_map.get("LLM_API_KEY") or os.environ.get("LLM_API_KEY") or ""
        model = model_override or env_map.get("LLM_MODEL") or os.environ.get("LLM_MODEL") or "deepseek-v4-flash"
        if not (base_url and api_key):
            raise RuntimeError(f"Missing LLM_BASE_URL or LLM_API_KEY in {secrets_path} or environment.")
        flash_llm_config = {
            "provider": provider,
            "base_url": base_url,
            "api_key": api_key,
            "model": model,
            "thinking": "disabled",
            "output_limit": 120,
            "timeout": 8.0,
        }
        llm_meta = {
            "provider": provider,
            "model": model,
            "thinking": "disabled",
        }

    clear_route_decision_cache()

    golds = [c["gold"] for c in BLIND_CASES]
    legacy_preds = [_legacy_route(c["text"]) for c in BLIND_CASES]

    sem = asyncio.Semaphore(max(1, int(concurrency)))
    live_adapter = _LiveRoutingBenchAdapter() if mode == "live" else None
    orig_adapter_cls = routing_pkg.AgentAdapter
    if live_adapter is not None:
        routing_pkg.AgentAdapter = lambda: live_adapter  # type: ignore[assignment]

    try:
        async def _eval_one(idx: int, c: dict[str, Any], leg_p: str) -> tuple[int, dict[str, Any]]:
            async with sem:
                t0 = time.perf_counter()
                dec = await route_hybrid_intent(c["text"], flash_llm_config=flash_llm_config)
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            hyb_p = "CLARIFY" if dec.needs_clarification else f"{dec.role}:{dec.action}:{dec.panel_intent or 'none'}"
            return idx, {
                "id": c["id"],
                "stratum": c["stratum"],
                "domain": c["domain"],
                "lang": c["lang"],
                "text": c["text"],
                "gold": c["gold"],
                "legacy_pred": leg_p,
                "hybrid_pred": hyb_p,
                "tier_used": dec.tier_used,
                "route_mode": dec.route_mode,
                "cache_hit": dec.cache_hit,
                "confidence": dec.confidence,
                "latency_ms": elapsed_ms,
                "rationale": dec.rationale,
                "hybrid_correct": hyb_p == c["gold"],
                "legacy_correct": leg_p == c["gold"],
            }

        indexed_results = await asyncio.gather(
            *[_eval_one(i, c, leg_p) for i, (c, leg_p) in enumerate(zip(BLIND_CASES, legacy_preds))]
        )
        indexed_results.sort(key=lambda pair: pair[0])
        per_case = [item for _, item in indexed_results]

        hybrid_preds = [r["hybrid_pred"] for r in per_case]
        tier_counts = Counter(r["tier_used"] for r in per_case)
        route_mode_counts = Counter(r["route_mode"] for r in per_case)

        # Repeat cache-hit pass for live Flash LLM calls
        cache_repeat_latencies: list[float] = []
        cache_repeat_hits = 0
        flash_case_indices = [i for i, r in enumerate(per_case) if r["tier_used"] == "flash_llm"]
        if mode == "live" and flash_llm_config is not None and flash_case_indices:
            for i in flash_case_indices:
                c = BLIND_CASES[i]
                t0 = time.perf_counter()
                dec2 = await route_hybrid_intent(c["text"], flash_llm_config=flash_llm_config)
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                cache_repeat_latencies.append(elapsed_ms)
                if dec2.tier_used == "flash_llm_cache" and dec2.route_mode == "live_llm_cache" and dec2.cache_hit:
                    cache_repeat_hits += 1
    finally:
        routing_pkg.AgentAdapter = orig_adapter_cls

    if llm_meta is not None and live_adapter is not None:
        llm_meta["total_calls"] = live_adapter.call_count
        llm_meta["total_usage"] = live_adapter.total_usage

    legacy_overall = _compute_classification_metrics(golds, legacy_preds)
    hybrid_overall = _compute_classification_metrics(golds, hybrid_preds)

    # Per-stratum breakdown
    per_stratum: dict[str, Any] = {}
    for stratum in ("canonical", "colloquial_long_tail", "technical_negative", "ambiguous_clarify"):
        idxs = [i for i, c in enumerate(BLIND_CASES) if c["stratum"] == stratum]
        s_golds = [golds[i] for i in idxs]
        s_leg = [legacy_preds[i] for i in idxs]
        s_hyb = [hybrid_preds[i] for i in idxs]
        leg_m = _compute_classification_metrics(s_golds, s_leg)
        hyb_m = _compute_classification_metrics(s_golds, s_hyb)
        per_stratum[stratum] = {
            "count": len(idxs),
            "legacy_regex": leg_m,
            "hybrid_3tier": hyb_m,
            "macro_f1_gain": round(hyb_m["macro_f1"] - leg_m["macro_f1"], 4),
            "accuracy_gain": round(hyb_m["accuracy"] - leg_m["accuracy"], 4),
        }

    # Per-domain breakdown
    per_domain: dict[str, Any] = {}
    for domain in sorted({c["domain"] for c in BLIND_CASES}):
        idxs = [i for i, c in enumerate(BLIND_CASES) if c["domain"] == domain]
        d_golds = [golds[i] for i in idxs]
        d_leg = [legacy_preds[i] for i in idxs]
        d_hyb = [hybrid_preds[i] for i in idxs]
        leg_m = _compute_classification_metrics(d_golds, d_leg)
        hyb_m = _compute_classification_metrics(d_golds, d_hyb)
        per_domain[domain] = {
            "count": len(idxs),
            "legacy_accuracy": leg_m["accuracy"],
            "hybrid_accuracy": hyb_m["accuracy"],
            "hybrid_macro_f1": hyb_m["macro_f1"],
        }

    amb_idx = [i for i, c in enumerate(BLIND_CASES) if c["stratum"] == "ambiguous_clarify"]
    clarify_recall = sum(1 for i in amb_idx if hybrid_preds[i] == "CLARIFY") / len(amb_idx)

    neg_idx = [i for i, c in enumerate(BLIND_CASES) if c["stratum"] == "technical_negative"]
    negative_specificity = sum(1 for i in neg_idx if hybrid_preds[i] == golds[i]) / len(neg_idx)

    all_latencies = [float(r["latency_ms"]) for r in per_case]
    t1_latencies = [float(r["latency_ms"]) for r in per_case if r["tier_used"] == "deterministic_rule"]
    t2_flash_latencies = [float(r["latency_ms"]) for r in per_case if r["tier_used"] == "flash_llm"]
    t2_onnx_latencies = [float(r["latency_ms"]) for r in per_case if r["tier_used"] == "onnx_prototype_fallback"]

    error_cases = [
        {
            "id": r["id"],
            "stratum": r["stratum"],
            "domain": r["domain"],
            "lang": r["lang"],
            "text": r["text"],
            "gold": r["gold"],
            "hybrid_pred": r["hybrid_pred"],
            "tier_used": r["tier_used"],
            "route_mode": r["route_mode"],
            "confidence": r["confidence"],
            "rationale": r["rationale"],
        }
        for r in per_case
        if not r["hybrid_correct"]
    ]

    return {
        "benchmark": "wave7-b10-live-hybrid-intent-routing" if mode == "live" else "wave7-b10-offline-hybrid-intent-routing",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "router_version": INTENT_ROUTER_VERSION,
        "mode": mode,
        "live_real_llm": mode == "live",
        "llm": llm_meta,
        "shared_spec_sha256": shared_sha,
        "dataset_sha256": dataset_sha,
        "case_count": len(BLIND_CASES),
        "tier_breakdown": dict(tier_counts),
        "tier_distribution": dict(tier_counts),
        "route_mode_breakdown": dict(route_mode_counts),
        "overall_metrics": {
            "legacy_regex": legacy_overall,
            "hybrid_3tier": hybrid_overall,
            "macro_f1_gain": round(hybrid_overall["macro_f1"] - legacy_overall["macro_f1"], 4),
            "micro_f1_gain": round(hybrid_overall["micro_f1"] - legacy_overall["micro_f1"], 4),
            "accuracy_gain": round(hybrid_overall["accuracy"] - legacy_overall["accuracy"], 4),
        },
        "colloquial_long_tail_metrics": per_stratum["colloquial_long_tail"],
        "per_stratum": per_stratum,
        "per_domain": per_domain,
        "technical_negative_specificity": round(negative_specificity, 4),
        "clarification_gate_recall": round(clarify_recall, 4),
        "latency_ms": {
            "overall": _latency_stats(all_latencies),
            "tier1_deterministic": _latency_stats(t1_latencies),
            "tier2_flash_llm": _latency_stats(t2_flash_latencies),
            "tier2_onnx_fallback": _latency_stats(t2_onnx_latencies),
            "tier2_flash_llm_cache_repeat_pass": {
                "tested_count": len(flash_case_indices),
                "cache_hits": cache_repeat_hits,
                "cache_hit_rate": round(cache_repeat_hits / len(flash_case_indices), 4) if flash_case_indices else 0.0,
                **_latency_stats(cache_repeat_latencies),
            },
        },
        "error_count": len(error_cases),
        "error_cases": error_cases,
        "cases": per_case,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Wave 7 B10 cross-industry intent routing benchmark.")
    parser.add_argument("--mode", choices=("live", "offline"), default="live")
    parser.add_argument("--secrets", type=Path, default=DEFAULT_SECRETS_PATH)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--output", type=Path, default=DEFAULT_LIVE_OUTPUT)
    args = parser.parse_args()

    report = asyncio.run(
        run_b2_routing_benchmark(
            mode=args.mode,
            secrets_path=args.secrets,
            model_override=args.model,
            concurrency=args.concurrency,
        )
    )
    out = args.output
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ov = report["overall_metrics"]
    lat = report["latency_ms"]
    print(
        f"Wrote {out} (mode={report['mode']}, cases={report['case_count']}):\n"
        f"  legacy_macro_f1={ov['legacy_regex']['macro_f1']} -> hybrid_macro_f1={ov['hybrid_3tier']['macro_f1']} "
        f"(gain=+{ov['macro_f1_gain']})\n"
        f"  hybrid_micro_f1={ov['hybrid_3tier']['micro_f1']} hybrid_acc={ov['hybrid_3tier']['accuracy']}\n"
        f"  tier_breakdown={report['tier_breakdown']}\n"
        f"  route_mode_breakdown={report['route_mode_breakdown']}\n"
        f"  latency_overall_p50={lat['overall']['p50']}ms p95={lat['overall']['p95']}ms\n"
        f"  latency_flash_p50={lat['tier2_flash_llm']['p50']}ms p95={lat['tier2_flash_llm']['p95']}ms\n"
        f"  cache_repeat_hits={lat['tier2_flash_llm_cache_repeat_pass']['cache_hits']}/"
        f"{lat['tier2_flash_llm_cache_repeat_pass']['tested_count']} "
        f"p50={lat['tier2_flash_llm_cache_repeat_pass']['p50']}ms p95={lat['tier2_flash_llm_cache_repeat_pass']['p95']}ms\n"
        f"  error_count={report['error_count']}"
    )
    if report["error_cases"]:
        print("\nError cases:")
        for err in report["error_cases"]:
            print(f"  - {err['id']} [{err['stratum']}/{err['domain']}] tier={err['tier_used']} gold={err['gold']} pred={err['hybrid_pred']}")


if __name__ == "__main__":
    main()
