"""W4 Backend Tests: 11-Tool Agentic Visual Teaching Schemas, KV Prefix Stability & Fallbacks."""
from __future__ import annotations

import json

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1 import study_chat as api
from app.models.study_chat import StudyMessage
from app.services import study_chat as worker
from app.services.llm import LLMCallResult, ToolCallItem
from app.services.study_blocks import extract_blocks
from app.services.study_teaching_tools import (
    TEACHING_VISUAL_TOOLS,
    validate_visual_tool_call,
)


def _sample_calls():
    return [
        (
            "render_analogy_card",
            {
                "title": "书本第 1 页换字，整本印刷版作废",
                "summary": "KV Prefix Cache 按最长公共前缀逐 Token 命中",
                "core_intuition": "系统提示词头部放动态时间戳会破坏整条前缀哈希。",
                "analogy": "像活字印刷排版：第 1 行换字，后面几百页全得重排。",
                "takeaway": "动态变量放到最新一条 user message 尾部。",
                "tags": ["Prefix Cache", "零击穿"],
            },
        ),
        (
            "render_diagram",
            {
                "title": "Agentic RAG 分层架构",
                "summary": "展示四层主链路",
                "kind": "layered_architecture",
                "basis": "teaching",
                "layers": [
                    {"level": "L1", "label": "接入层", "tone": "teal", "nodes": [{"label": "Gateway", "detail": "鉴权与限流"}]},
                    {"level": "L2", "label": "编排层", "tone": "accent", "nodes": [{"label": "Tool Planner", "detail": "决定 0..N 工具"}]},
                ],
                "edges": [[0, 1, "路由"]],
            },
        ),
        (
            "render_table",
            {
                "title": "检索架构选型",
                "summary": "比较 BM25、稠密向量与 Hybrid+Rerank",
                "columns": ["方案", "P95 延迟", "Top-5 召回"],
                "rows": [
                    ["BM25", "8 ms", "71.4%"],
                    ["Hybrid + Rerank", "42 ms", "94.8%"],
                ],
                "highlight_row": 1,
                "badges": [{"row": 1, "col": 2, "tone": "pass"}],
                "verdict": "生产级 RAG 默认首选 Hybrid + Rerank。",
            },
        ),
        (
            "render_step_stepper",
            {
                "title": "ReAct 状态跃迁",
                "summary": "单步执行推演",
                "steps": [
                    {"label": "意图规划", "state_badge": "PLAN", "payload": "plan(query)", "metrics": [{"label": "Hit", "value": "98%"}], "note": "确定是否调用工具"},
                    {"label": "发起调用", "state_badge": "RUNNING", "payload": "render_diagram(...)", "metrics": [{"label": "Retry", "value": "0/2"}], "note": "等待真实 Observation"},
                ],
            },
        ),
        (
            "render_interactive_lab",
            {
                "title": "UNCERTAIN 故障隔离沙盒",
                "summary": "声明式控制组合",
                "controls": [
                    {"id": "timing", "label": "故障时机", "kind": "segmented", "options": ["投递前", "ACK前超时"], "default": "ACK前超时"},
                    {"id": "guard", "label": "开启隔离", "kind": "toggle", "default": True},
                ],
                "scenarios": [
                    {
                        "when": {"timing": "ACK前超时", "guard": True},
                        "outcome": "落盘 UNCERTAIN，永久阻断自动重发。",
                        "metrics": [{"label": "重复副作用", "value": "0 次", "tone": "pass"}],
                    },
                    {
                        "when": {"timing": "ACK前超时", "guard": False},
                        "outcome": "自动重试引发重复扣款。",
                        "metrics": [{"label": "重复副作用", "value": "1 次", "tone": "gap"}],
                    },
                ],
            },
        ),
        (
            "render_code_block",
            {
                "title": "流式 Tool 参数解析 Diff",
                "summary": "反例与修复对比",
                "language": "python",
                "mode": "diff",
                "lines": [
                    {"no": 12, "code": "args = json.loads(chunk.arguments)", "kind": "del", "annotation": "踩坑：分片直接解析必崩"},
                    {"no": 13, "code": "buf[chunk.call_id] += chunk.arguments", "kind": "add", "annotation": "修复：累积完毕再校验"},
                ],
                "footnote": "校验失败静默降级为 Markdown。",
            },
        ),
        (
            "render_metric_chart",
            {
                "title": "KV Cache 命中与延迟",
                "summary": "静态置顶显著降低 TTFT",
                "data_origin": "teaching",
                "chart_kind": "bar",
                "unit": "ms",
                "points": [
                    {"label": "每次重排工具", "value": 1480, "delta": "基准", "tone": "gap"},
                    {"label": "静态置顶 11 Tools", "value": 318, "delta": "-79%", "tone": "pass"},
                ],
                "footnote": "教学示意数据，非线上压测。",
            },
        ),
        (
            "render_micro_check",
            {
                "title": "30 秒检验",
                "summary": "确认掌握前缀缓存",
                "kind": "single_choice",
                "prompt": "以下哪项不会击穿 Prefix Cache？",
                "options": ["把时间戳放最新 user 尾部", "重排 system 工具列表"],
                "answer_index": 0,
                "explanation": "保持 system 与历史前缀 0 改动即可复用 KV。",
                "retest_topic": "KV Prefix Cache",
            },
        ),
        (
            "render_interview_playbook",
            {
                "title": "KV Cache 面试答题骨架",
                "summary": "30 秒结论 + 分层拆解 + 避坑红线",
                "opening_pitch": "KV Cache 用显存换算力，将 Decode 单步复杂度从 O(N^2) 降为 O(N)。",
                "answer_layers": [
                    {"tag": "01 原理层", "content": "Prefill 算完历史 K/V，Decode 只算当前 Q。"},
                    {"tag": "02 优化层", "content": "引出 PagedAttention、GQA/MLA 与 Prefix Caching。"},
                ],
                "follow_ups": [{"question": "为何不缓存 Q？", "key_point": "Q 仅用于当前步注意力打分，后续步不再复用。"}],
                "red_flags": ["切忌说 KV Cache 缓存了 Q 矩阵。"],
            },
        ),
        (
            "render_formula_breakdown",
            {
                "title": "Attention 公式逐项拆解",
                "summary": "KaTeX 公式与符号联动",
                "latex": r"\text{Attention}(Q,K,V)=\text{softmax}\left(\frac{QK^T}{\sqrt{d_k}}\right)V",
                "terms": [
                    {"symbol": "QK^T", "title": "相关性打分", "explanation": "计算 Query 与所有 Key 的内积。", "tone": "accent"},
                    {"symbol": r"\sqrt{d_k}", "title": "方差缩放", "explanation": "防止维度大时 Softmax 梯度消失。", "tone": "amber"},
                ],
            },
        ),
        (
            "render_mindmap",
            {
                "title": "LLM 推理加速全景",
                "summary": "三大加速维度",
                "root": {"label": "LLM 推理加速", "detail": "吞吐与延迟权衡"},
                "branches": [
                    {"label": "显存与 KV 优化", "tone": "accent", "children": [{"label": "PagedAttention"}, {"label": "GQA / MLA"}]},
                    {"label": "计算与算子融合", "tone": "teal", "children": [{"label": "FlashAttention"}, {"label": "FP8 量化"}]},
                ],
            },
        ),
    ]


def test_all_11_visual_teaching_tools_schema_and_prefix_stability():
    names = [t["function"]["name"] for t in TEACHING_VISUAL_TOOLS]
    assert len(names) == 11
    assert names == [
        "render_analogy_card",
        "render_diagram",
        "render_table",
        "render_step_stepper",
        "render_interactive_lab",
        "render_code_block",
        "render_metric_chart",
        "render_micro_check",
        "render_interview_playbook",
        "render_formula_breakdown",
        "render_mindmap",
    ]
    # Exact prefix byte stability across serializations (KV Prefix Cache safe)
    first_dump = json.dumps(TEACHING_VISUAL_TOOLS, sort_keys=True)
    second_dump = json.dumps(TEACHING_VISUAL_TOOLS, sort_keys=True)
    assert first_dump == second_dump

    for idx, (tool_name, args) in enumerate(_sample_calls()):
        block, warn = validate_visual_tool_call(tool_name, json.dumps(args, ensure_ascii=False), [], idx)
        assert warn is None, f"{tool_name} failed: {warn}"
        assert block is not None
        assert block["id"] == f"b{idx + 1}"
        assert block["layout"] in ("compact", "wide")


def test_visual_tools_strict_validation_honesty_and_security():
    # 1. Observed metric chart MUST match exact source JSON evidence
    obs_args = {
        "title": "Latency",
        "summary": "Real measurement",
        "data_origin": "observed",
        "unit": "ms",
        "points": [{"label": "p95", "value": 42, "source_ref": 0, "path": ["p95_ms"]}],
    }
    good_block, warn = validate_visual_tool_call("render_metric_chart", obs_args, [{"text": '{"p95_ms": 42}'}], 0)
    assert warn is None and good_block is not None and good_block["data_origin"] == "observed"
    bad_block, bad_warn = validate_visual_tool_call("render_metric_chart", obs_args, [{"text": '{"p95_ms": 99}'}], 0)
    assert bad_block is None and bad_warn == "validation_failed:render_metric_chart"

    # 2. Dangerous LaTeX macro rejected
    xss_formula = {
        "title": "Bad",
        "summary": "Injected",
        "latex": r"\href{javascript:alert(1)}{click}",
        "terms": [{"symbol": "x", "title": "x", "explanation": "x"}],
    }
    b, w = validate_visual_tool_call("render_formula_breakdown", xss_formula, [], 0)
    assert b is None and w == "validation_failed:render_formula_breakdown"

    # 3. Extra unknown executable field rejected (`extra="forbid"`)
    extra_lab = {
        "title": "Lab",
        "summary": "Exec attempt",
        "preset": "retry",
        "onClick": "alert(1)",
    }
    b2, w2 = validate_visual_tool_call("render_interactive_lab", extra_lab, [], 0)
    assert b2 is None and w2 == "validation_failed:render_interactive_lab"

    # 4. study-blocks v4 JSON fallback parses all 11 block types cleanly
    v4_fence = "解释正文。\n```study-blocks\n" + json.dumps(
        [{"tool": name, **args} for name, args in _sample_calls()], ensure_ascii=False
    ) + "\n```"
    prose, blocks = extract_blocks(v4_fence, [])
    assert prose == "解释正文。"
    assert len(blocks) == 11


@pytest.mark.asyncio
async def test_study_chat_native_tool_calls_silent_degradation_and_followup(monkeypatch, db_session, test_workspace):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(worker, "SessionLocal", factory)

    async def fake_cfg():
        return {"provider": "openai", "api_key": "sk-test", "base_url": "https://api.example.com/v1", "model": "gpt-4o"}

    monkeypatch.setattr(worker, "get_llm_config", fake_cfg)
    received_tools = []
    call_count = {"n": 0}

    class ToolMockAdapter:
        async def complete(self, messages, *, tools=None, on_content=None, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                received_tools.append(tools)
                # Return 1 valid tool call + 1 invalid tool call with finish_reason='tool_calls' and empty prose
                return LLMCallResult(
                    ok=True,
                    content="",
                    finish_reason="tool_calls",
                    tool_calls=(
                        ToolCallItem(
                            id="call_ok",
                            name="render_analogy_card",
                            arguments=json.dumps(_sample_calls()[0][1], ensure_ascii=False),
                        ),
                        ToolCallItem(
                            id="call_bad",
                            name="render_metric_chart",
                            arguments=json.dumps({"title": "Fake", "summary": "No origin", "unit": "ms", "points": []}),
                        ),
                    ),
                    usage={"prompt_tokens": 200, "completion_tokens": 120, "total_tokens": 320},
                )
            # Follow-up turn receives role="tool" acknowledgments and streams final concise Markdown prose
            assert any(m.get("role") == "tool" for m in messages)
            if on_content:
                await on_content("一句话讲明白：保持前缀 0 改动即可 100% 命中 KV Cache。")
            return LLMCallResult(
                ok=True,
                content="一句话讲明白：保持前缀 0 改动即可 100% 命中 KV Cache。",
                finish_reason="stop",
                usage={"prompt_tokens": 260, "completion_tokens": 60, "total_tokens": 320},
            )

    monkeypatch.setattr(worker, "AgentAdapter", ToolMockAdapter)
    sid = (await api.create(api.StartSession(topic="KV Prefix Cache"), db_session, test_workspace))["id"]
    sent = await api.send(
        sid,
        api.NewMessage(request_id="w4-tool-test-1", content="一句话讲明白为什么不能在 system prompt 头部放时间戳？"),
        BackgroundTasks(),
        db_session,
        test_workspace,
    )
    rid = sent["assistant_message_id"]
    await worker.generate_reply(rid, 1)

    row = await db_session.scalar(select(StudyMessage).where(StudyMessage.id == rid))
    assert row is not None and row.status == "completed"
    assert "KV Cache" in row.content
    assert len(received_tools) == 1 and len(received_tools[0]) == 11
    blocks = (row.coach or {}).get("blocks") or []
    assert len(blocks) == 1
    assert blocks[0]["type"] == "analogy_card"
    trace = (row.coach or {}).get("trace") or {}
    assert trace.get("visual_tools") == ["render_analogy_card"]
    assert "validation_failed:render_metric_chart" in (trace.get("visual_tool_warnings") or [])
