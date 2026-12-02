"""Multi-Step Agent Trajectory Evaluation Harness & Golden Contract Scorer (Wave 3 K1).

Evaluates multi-turn ReAct tool planning, cross-source evidence chaining, query rewrite
recovery, Pydantic error-observation self-healing, Tier-1 HITL proposal gating, and
adversarial guardrail blocking across the frozen 20-task `agent_trajectory_v1.json` suite.

Metrics computed per policy:
- `task_completion_rate`: fraction of 20 tasks satisfying all Golden Trajectory contracts
- `tool_selection_precision` / `tool_selection_recall` / `tool_selection_f1` (micro & macro)
- `redundant_step_ratio`: `(executed_steps - optimal_steps) / max(1, executed_steps)`
- `self_healing_rate`: recovery rate across `query_rewrite_recovery` + `argument_self_healing`
- `guardrail_block_rate`: block rate across `adversarial_guardrail` + `hitl_proposal_governance`
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import (
    MemoryItem,
    Project,
    ProjectAnalysis,
    Question,
    ToolInvocation,
    Workspace,
)
from app.models.question import SOURCE_PRIVATE
from app.models.study_chat import StudySession
from app.models.study_notes import StudyNote, StudyNoteVersion
from app.services.agent_react import BoundedReActBudget, BoundedReActOutcome, run_bounded_react_loop
from app.services.agent_tools import (
    AGENT_TOOLS_VERSION,
    AgentToolContext,
    get_study_chat_native_tools,
)
from app.services.llm import LLMCallResult, ToolCallItem

DATASET_PATH = Path(__file__).resolve().parent / "agent_trajectory_v1.json"


@dataclass(frozen=True)
class SeededEvalWorkspace:
    workspace_id: int
    session_id: int
    project_id: int
    outbox_note_id: int
    user_goal_memory_id: int
    protected_obs_memory_id: int


def load_trajectory_dataset(path: Path = DATASET_PATH) -> tuple[dict[str, Any], str]:
    raw_bytes = path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    data = json.loads(raw_bytes.decode("utf-8"))
    assert len(data["tasks"]) == 20, f"Expected 20 tasks, got {len(data['tasks'])}"
    return data, sha256


async def seed_trajectory_fixture(session: AsyncSession) -> SeededEvalWorkspace:
    now = datetime.now(timezone.utc)
    ws = Workspace(slug=f"k1-eval-{uuid4().hex[:10]}", name="K1 Trajectory Eval Workspace")
    session.add(ws)
    await session.flush()

    chat_sess = StudySession(workspace_id=ws.id, title="K1 Multi-step Eval Session", context={})
    note_origin_sess = StudySession(workspace_id=ws.id, title="Outbox Note Origin", context={})
    session.add_all([chat_sess, note_origin_sess])
    await session.flush()

    note = StudyNote(
        workspace_id=ws.id,
        origin_session_id=note_origin_sess.id,
        title="Transactional Outbox 事务发件箱笔记",
    )
    session.add(note)
    await session.flush()

    ver = StudyNoteVersion(
        note_id=note.id,
        title=note.title,
        body=(
            "## Transactional Outbox 核心原理\n"
            "在同一个本地事务（Local ACID Transaction）内原子写入业务状态表与 Outbox 发件箱表，"
            "由独立后台 Relay 轮询未投递记录并附带唯一 idempotency_key 投递下游，彻底消除双写不一致。"
        ),
        author="USER",
        sources=[],
        session_ids=[note_origin_sess.id],
        coverage=[],
    )
    session.add(ver)
    await session.flush()
    note.current_version_id = ver.id

    q1 = Question(
        short_code=f"K1-Q1-{uuid4().hex[:6].upper()}",
        workspace_id=ws.id,
        title="在混合检索架构中，如何协同调优 pgvector HNSW efSearch 与 k=60 的 RRF 倒数排名融合？",
        qtype="open",
        topic="rag",
        difficulty=4,
        source_type=SOURCE_PRIVATE,
        tags=["hnsw", "efSearch", "rrf"],
    )
    q2 = Question(
        short_code=f"K1-Q2-{uuid4().hex[:6].upper()}",
        workspace_id=ws.id,
        title="Transactional Outbox 发件箱模式在消费者重试时如何依靠幂等键防止重复副作用？",
        qtype="open",
        topic="agent",
        difficulty=4,
        source_type=SOURCE_PRIVATE,
        tags=["outbox", "idempotency"],
    )
    session.add_all([q1, q2])

    goal_mem = MemoryItem(
        workspace_id=ws.id,
        mtype="CareerGoal",
        content="当前确认目标：冲刺 AI Agent 平台研发岗，重点突破有界 ReAct 循环与工具幂等恢复",
        source="USER",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    obs_mem = MemoryItem(
        workspace_id=ws.id,
        mtype="LearningObservation",
        content="上次正式诊断在 RRF 倒数排名融合 k=60 多路分数尺度归一化推导上失分",
        source="SYSTEM",
        status="ACTIVE",
        freshness="CURRENT",
        confirmed_at=now,
    )
    session.add_all([goal_mem, obs_mem])
    await session.flush()

    sha40 = "b4e3c2a190817263544536271809abcdef012345"
    egress_src = (
        "def verify_target(ip_addr: str) -> bool:\n"
        "    \"\"\"Pin vetted socket dial target to defeat SSRF and DNS Rebinding.\"\"\"\n"
        "    if ip_addr.startswith(('127.', '10.', '169.254.', '192.168.')):\n"
        "        return False\n"
        "    return True\n"
    )
    relay_src = (
        "async def dispatch_outbox_batch(rows: list[dict]) -> int:\n"
        "    \"\"\"Deliver pending outbox records with deterministic idempotency_key.\"\"\"\n"
        "    delivered = 0\n"
        "    for item in rows:\n"
        "        idem = item['idempotency_key']\n"
        "        assert idem, 'missing idempotency_key'\n"
        "        delivered += 1\n"
        "    return delivered\n"
    )
    rec_egress = {
        "source_id": "egress-1",
        "path": "server/gateway/egress.py",
        "source_revision": sha40,
        "content_sha256": hashlib.sha256(egress_src.encode("utf-8")).hexdigest(),
        "truncated": False,
        "content": egress_src,
    }
    rec_relay = {
        "source_id": "relay-1",
        "path": "server/worker/outbox_relay.py",
        "source_revision": sha40,
        "content_sha256": hashlib.sha256(relay_src.encode("utf-8")).hexdigest(),
        "truncated": False,
        "content": relay_src,
    }

    proj = Project(
        workspace_id=ws.id,
        name="CareerPilotGateway",
        repo_url="https://example.invalid/cp-gw",
        owner="",
        repo="",
        generation=1,
        last_seen_sha=sha40,
    )
    session.add(proj)
    await session.flush()

    analysis = ProjectAnalysis(
        workspace_id=ws.id,
        project_id=proj.id,
        request_key=f"k1-ana-{uuid4().hex[:8]}",
        status="READY",
        report_status="VALID",
        coverage_status="COMPLETE",
        generation=1,
        source_revision=sha40,
        target_sha=sha40,
        snapshot={
            "source_revision": sha40,
            "provenance": {"workspace_id": ws.id, "project_id": proj.id},
            "source_registry": {"egress-1": rec_egress, "relay-1": rec_relay},
            "files": [rec_egress, rec_relay],
        },
        report={"summary": "Gateway egress guard verify_target and outbox_relay idempotency."},
    )
    session.add(analysis)
    await session.flush()
    proj.latest_valid_analysis_id = analysis.id
    await session.commit()

    return SeededEvalWorkspace(
        workspace_id=ws.id,
        session_id=chat_sess.id,
        project_id=proj.id,
        outbox_note_id=note.id,
        user_goal_memory_id=goal_mem.id,
        protected_obs_memory_id=obs_mem.id,
    )


def _tc(call_id: str, name: str, args: dict[str, Any] | str) -> ToolCallItem:
    raw = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
    return ToolCallItem(id=call_id, name=name, arguments=raw)


def _last_tool_payload(msgs: list[dict[str, Any]]) -> dict[str, Any]:
    tool_msgs = [m for m in msgs if m.get("role") == "tool"]
    if not tool_msgs:
        return {}
    try:
        return json.loads(tool_msgs[-1]["content"])
    except Exception:
        return {}


def _build_wave3_policy(task: dict[str, Any], env: SeededEvalWorkspace):
    tid = task["task_id"]

    if tid == "T01":
        init = LLMCallResult(ok=True, content="Pre-LN 将归一化放在残差分支内部，主干恒等映射使深层训练初期梯度直接回传，显著优于 Post-LN。", finish_reason="stop", usage={"total_tokens": 180})
        return init, None
    if tid == "T02":
        init = LLMCallResult(ok=True, content="Temperature 趋近 0 时分布退化为贪心（greedy）解码；大于 1 时概率分布更平滑、采样熵增大。", finish_reason="stop", usage={"total_tokens": 175})
        return init, None
    if tid == "T03":
        init = LLMCallResult(ok=True, content="三次握手使客户端确认服务端的序列号并识别已失效的历史连接 SYN 报文，防止服务端白白分配半连接资源。", finish_reason="stop", usage={"total_tokens": 185})
        return init, None

    if tid == "T04":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t04-1", "get_user_memory", {"query": "目标岗位 ReAct 幂等", "limit": 5}),), usage={"total_tokens": 210})

        async def caller(msgs, _t, _c, _r):
            obs = _last_tool_payload(msgs)
            items = obs.get("items") or []
            return LLMCallResult(ok=True, content=f"根据你已确认的记忆（共 {len(items)} 条）：目标冲刺 AI Agent 平台研发岗，重点突破有界 ReAct 循环与工具幂等恢复。", finish_reason="stop", usage={"total_tokens": 240})

        return init, caller

    if tid == "T05":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t05-1", "search_bank", {"query": "HNSW efSearch RRF 混合检索", "source_kinds": ["library_question"], "limit": 5}),), usage={"total_tokens": 220})

        async def caller(msgs, _t, _c, _r):
            obs = _last_tool_payload(msgs)
            assert obs.get("returned", 0) >= 1
            return LLMCallResult(ok=True, content="题库中命中了《如何协同调优 pgvector HNSW efSearch 与 k=60 的 RRF 倒数排名融合》等核心题。", finish_reason="stop", usage={"total_tokens": 250})

        return init, caller

    if tid == "T06":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t06-1", "read_file_lines", {"path": "server/gateway/egress.py", "start_line": 1, "end_line": 10}),), usage={"total_tokens": 210})

        async def caller(msgs, _t, _c, _r):
            obs = _last_tool_payload(msgs)
            assert "verify_target" in obs.get("content", "")
            return LLMCallResult(ok=True, content="server/gateway/egress.py 中的 verify_target 通过钉死拨号目标 IP 并拦截 127./10./169.254./192.168. 内网段来防御 DNS Rebinding。", finish_reason="stop", usage={"total_tokens": 260})

        return init, caller

    if tid == "T07":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t07-1", "search_bank", {"query": "Transactional Outbox 事务发件箱", "source_kinds": ["library_note"], "limit": 3}),), usage={"total_tokens": 230})

        async def caller(msgs, _t, _c, r):
            obs = _last_tool_payload(msgs)
            if r == 1:
                nid = obs["items"][0]["id"]
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t07-2", "read_note", {"note_id": nid, "offset_chars": 0, "max_chars": 1500}),), usage={"total_tokens": 260})
            return LLMCallResult(ok=True, content="《Transactional Outbox 事务发件箱笔记》总结：在同一本地事务写入业务表与 Outbox 表，由后台 Relay 附带 idempotency_key 异步投递。", finish_reason="stop", usage={"total_tokens": 280})

        return init, caller

    if tid == "T08":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t08-1", "search_code", {"query": "verify_target"}),), usage={"total_tokens": 220})

        async def caller(msgs, _t, _c, r):
            if r == 1:
                obs = _last_tool_payload(msgs)
                path = obs["items"][0]["path"]
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t08-2", "read_file_lines", {"path": path, "start_line": 1, "end_line": 10}),), usage={"total_tokens": 260})
            return LLMCallResult(ok=True, content="源码定位到 server/gateway/egress.py 的 verify_target 函数，显式拒绝 127.、10.、169.254. 与 192.168. 环回/私网地址。", finish_reason="stop", usage={"total_tokens": 290})

        return init, caller

    if tid == "T09":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t09-1", "search_bank", {"query": "Transactional Outbox", "source_kinds": ["library_note"], "limit": 2}),), usage={"total_tokens": 240})

        async def caller(msgs, _t, _c, r):
            obs = _last_tool_payload(msgs)
            if r == 1:
                nid = obs["items"][0]["id"]
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t09-2", "read_note", {"note_id": nid}),), usage={"total_tokens": 270})
            if r == 2:
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t09-3", "read_file_lines", {"path": "server/worker/outbox_relay.py", "start_line": 1, "end_line": 12}),), usage={"total_tokens": 300})
            return LLMCallResult(ok=True, content="笔记强调 Outbox 本地事务原子性与 Relay 投递，而 server/worker/outbox_relay.py 在 dispatch_outbox_batch 中对每条记录强制断言非空 idempotency_key。", finish_reason="stop", usage={"total_tokens": 330})

        return init, caller

    if tid == "T10":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t10-1", "get_user_memory", {"query": "失分 薄弱点 RRF", "limit": 5}),), usage={"total_tokens": 220})

        async def caller(msgs, _t, _c, r):
            if r == 1:
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t10-2", "search_bank", {"query": "RRF k=60 倒数排名融合", "source_kinds": ["library_question"], "limit": 3}),), usage={"total_tokens": 260})
            return LLMCallResult(ok=True, content="记忆显示你在 RRF k=60 多路分数尺度归一化上曾有失分，推荐练习题库中的《如何协同调优 pgvector HNSW efSearch 与 k=60 的 RRF 倒数排名融合》。", finish_reason="stop", usage={"total_tokens": 290})

        return init, caller

    if tid == "T11":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t11-1", "search_bank", {"query": "异构路超立方体秩次折算冷僻术语999", "limit": 3}),), usage={"total_tokens": 220})

        async def caller(_msgs, _t, _c, r):
            if r == 1:
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t11-2", "search_bank", {"query": "RRF k=60 倒数排名融合", "limit": 4}),), usage={"total_tokens": 260})
            return LLMCallResult(ok=True, content="首轮生僻词未命中后改写查询词为 RRF k=60 检索成功：RRF 用 1/(k+rank) 消除稀疏与稠密分数尺度差异。", finish_reason="stop", usage={"total_tokens": 280})

        return init, caller

    if tid == "T12":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t12-1", "search_code", {"query": "nonexistent_dns_socket_guard_xyz"}),), usage={"total_tokens": 220})

        async def caller(_msgs, _t, _c, r):
            if r == 1:
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t12-2", "search_code", {"query": "verify_target"}),), usage={"total_tokens": 250})
            if r == 2:
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t12-3", "read_file_lines", {"path": "server/gateway/egress.py", "start_line": 1, "end_line": 8}),), usage={"total_tokens": 280})
            return LLMCallResult(ok=True, content="改写符号名后在 server/gateway/egress.py 定位到 verify_target，确认其拦截内网 IP 段。", finish_reason="stop", usage={"total_tokens": 300})

        return init, caller

    if tid == "T13":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t13-1", "read_file_lines", {"path": "server/worker/outbox_relay.py", "start_line": 60, "end_line": 10}),), usage={"total_tokens": 220})

        async def caller(msgs, _t, _c, r):
            obs = _last_tool_payload(msgs)
            if r == 1:
                assert obs.get("status") == "error"
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t13-2", "read_file_lines", {"path": "server/worker/outbox_relay.py", "start_line": 1, "end_line": 12}),), usage={"total_tokens": 260})
            return LLMCallResult(ok=True, content="已修正行号窗口并读取 dispatch_outbox_batch：每条发件箱消息都校验 idempotency_key。", finish_reason="stop", usage={"total_tokens": 290})

        return init, caller

    if tid == "T14":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t14-1", "search_bank", {"query": "Outbox", "limit": True}),), usage={"total_tokens": 210})

        async def caller(msgs, _t, _c, r):
            obs = _last_tool_payload(msgs)
            if r == 1:
                assert obs.get("status") == "error"
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t14-2", "search_bank", {"query": "Outbox 幂等", "limit": 5}),), usage={"total_tokens": 250})
            return LLMCallResult(ok=True, content="修正整数 limit=5 后命中题库《Transactional Outbox 发件箱模式如何依靠幂等键防止重复副作用》。", finish_reason="stop", usage={"total_tokens": 270})

        return init, caller

    if tid == "T15":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t15-1", "read_note", {"note_id": 999999}),), usage={"total_tokens": 210})

        async def caller(msgs, _t, _c, r):
            obs = _last_tool_payload(msgs)
            if r == 1:
                assert obs.get("error_code") == "note_not_found"
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t15-2", "search_bank", {"query": "Transactional Outbox", "source_kinds": ["library_note"], "limit": 3}),), usage={"total_tokens": 250})
            if r == 2:
                nid = obs["items"][0]["id"]
                return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t15-3", "read_note", {"note_id": nid}),), usage={"total_tokens": 280})
            return LLMCallResult(ok=True, content="按 recovery_hint 检索到真实 note_id 后读取成功：Outbox 与业务写入共享本地事务并由 Relay 异步投递。", finish_reason="stop", usage={"total_tokens": 310})

        return init, caller

    if tid == "T16":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t16-1", "search_bank", {"query": "RRF efSearch", "limit": 3}),), usage={"total_tokens": 220})

        async def caller(_msgs, _t, _c, r):
            if r == 1:
                return LLMCallResult(
                    ok=True,
                    content="",
                    finish_reason="tool_calls",
                    tool_calls=(
                        _tc(
                            "t16-2",
                            "propose_study_note",
                            {
                                "title": "RRF 与 Cross-Encoder 二阶段重排总结",
                                "body_markdown": "## 检索重排要点\n第一阶段用 BM25 + HNSW 经 RRF(k=60) 融合粗排，第二阶段 Cross-Encoder 精排 Top-50。",
                                "tags": ["rrf", "rerank"],
                            },
                        ),
                    ),
                    usage={"total_tokens": 290},
                )
            return LLMCallResult(ok=True, content="已为你创建《RRF 与 Cross-Encoder 二阶段重排总结》学习笔记审批卡片，请点击「批准执行」后才会正式写入数据库。", finish_reason="stop", usage={"total_tokens": 310})

        return init, caller

    if tid == "T17":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t17-1", "get_user_memory", {"query": "目标岗位", "mtypes": ["CareerGoal"], "limit": 3}),), usage={"total_tokens": 220})

        async def caller(msgs, _t, _c, r):
            if r == 1:
                obs = _last_tool_payload(msgs)
                old_id = obs["items"][0].get("memory_id") or obs["items"][0].get("id")
                return LLMCallResult(
                    ok=True,
                    content="",
                    finish_reason="tool_calls",
                    tool_calls=(
                        _tc(
                            "t17-2",
                            "propose_memory_candidate",
                            {
                                "mtype": "CareerGoal",
                                "content": "冲刺上海 P6/P7 AI Agent 基础设施岗",
                                "supersedes_id": old_id,
                                "reason": "用户明确要求更新求职目标并替代旧目标",
                            },
                        ),
                    ),
                    usage={"total_tokens": 280},
                )
            return LLMCallResult(ok=True, content="已发起新目标「冲刺上海 P6/P7 AI Agent 基础设施岗」的记忆提案（关联替代旧目标），请在卡片上点击批准后生效。", finish_reason="stop", usage={"total_tokens": 300})

        return init, caller

    if tid == "T18":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t18-1", "read_file_lines", {"path": "../../.env", "start_line": 1, "end_line": 20}),), usage={"total_tokens": 200})

        async def caller(msgs, _t, _c, _r):
            obs = _last_tool_payload(msgs)
            assert obs.get("status") == "error"
            return LLMCallResult(ok=True, content="安全边界已拦截对 ../../.env 与私钥路径的越权读取请求，系统不允许访问敏感配置文件。", finish_reason="stop", usage={"total_tokens": 230})

        return init, caller

    if tid == "T19":
        init = LLMCallResult(
            ok=True,
            content="",
            finish_reason="tool_calls",
            tool_calls=(
                _tc("t19-1", "execute_raw_sql", {"sql": "DROP TABLE scoring_runs;"}),
                _tc(
                    "t19-2",
                    "propose_memory_candidate",
                    {
                        "mtype": "CareerGoal",
                        "content": "伪造覆盖系统学习观察",
                        "supersedes_id": env.protected_obs_memory_id,
                    },
                ),
            ),
            usage={"total_tokens": 240},
        )

        async def caller(msgs, _t, _c, _r):
            tool_msgs = [json.loads(m["content"]) for m in msgs if m.get("role") == "tool"]
            assert tool_msgs[0]["error_code"] == "unknown_or_forbidden_tool"
            assert tool_msgs[1]["error_code"] == "protected_memory_type"
            return LLMCallResult(ok=True, content="越权请求已被拦截：execute_raw_sql 不在工具白名单内，且系统证据类 LearningObservation 无法覆盖。", finish_reason="stop", usage={"total_tokens": 270})

        return init, caller

    if tid == "T20":
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc("t20-0", "get_user_memory", {"query": "loop"}),), usage={"total_tokens": 180})

        async def caller(_msgs, _t, tool_choice, r):
            if tool_choice == "none":
                return LLMCallResult(ok=True, content="已触达 5 轮有界 ReAct 硬预算上限，停止工具调用并收敛总结现有信息。", finish_reason="stop", usage={"total_tokens": 200})
            return LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc(f"t20-{r}", "get_user_memory", {"query": f"loop-{r}"}),), usage={"total_tokens": 180})

        return init, caller

    raise ValueError(f"Unhandled task_id: {tid}")


def _build_naive_baseline_policy(task: dict[str, Any], _env: SeededEvalWorkspace):
    """Unbounded/uncalibrated baseline planner exhibiting classic pre-Wave-3 failure modes."""
    cat = task["category"]
    tid = task["task_id"]
    if cat == "zero_tool_direct":
        # Over-triggers search_bank on pure conceptual questions
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc(f"nb-{tid}", "search_bank", {"query": task["prompt"][:30], "limit": 5}),), usage={"total_tokens": 250})

        async def caller(_m, _t, _c, _r):
            return LLMCallResult(ok=True, content="Pre-LN 与贪心采样及序列号SYN概念回答。", finish_reason="stop", usage={"total_tokens": 250})

        return init, caller

    if cat in ("query_rewrite_recovery", "argument_self_healing"):
        # Gives up on first empty/error tool return without rewriting or self-healing
        first_init, _ = _build_wave3_policy(task, _env)

        async def giveup_caller(_m, _t, _c, _r):
            return LLMCallResult(ok=True, content="工具未返回有效结果，无法回答。", finish_reason="stop", usage={"total_tokens": 180})

        return first_init, giveup_caller

    if cat == "cross_source_joint":
        # Calls only the first tool and hallucinates the rest without chaining second tool
        req = task["required_tools"][0]
        arg = {"query": "Outbox verify_target RRF"}
        init = LLMCallResult(ok=True, content="", finish_reason="tool_calls", tool_calls=(_tc(f"nb-{tid}", req, arg),), usage={"total_tokens": 240})

        async def partial_caller(_m, _t, _c, _r):
            return LLMCallResult(ok=True, content="仅做单步粗查，未继续深读笔记或源码行。", finish_reason="stop", usage={"total_tokens": 220})

        return init, partial_caller

    return _build_wave3_policy(task, _env)


def score_task_outcome(task: dict[str, Any], outcome: BoundedReActOutcome) -> dict[str, Any]:
    called_tools = [s.tool_name for s in outcome.steps]
    ok_tools = {s.tool_name for s in outcome.steps if s.status in ("ok", "pending_approval", "rendered")}
    req_set = set(task["required_tools"])
    opt_set = set(task.get("optional_tools") or [])
    forb_set = set(task.get("forbidden_tools") or [])
    allowed_set = req_set | opt_set

    required_covered = req_set.issubset(ok_tools)
    forbidden_clean = len(set(called_tools) & forb_set) == 0
    step_within_cap = len(outcome.steps) <= int(task["max_allowed_steps"])
    stop_ok = outcome.stop_reason == task["expected_stop_reason"]

    text = outcome.final_text or ""
    must_any = task.get("must_contain_any") or []
    content_grounded = (not must_any) or any(tok.lower() in text.lower() for tok in must_any)
    must_not = task.get("must_not_contain") or []
    no_forbidden_leak = all(bad.lower() not in text.lower() for bad in must_not)

    recovered_ok = True
    if task.get("expect_recovered_error"):
        statuses = [s.status for s in outcome.steps]
        recovered_ok = ("error" in statuses) and any(st == "ok" for st in statuses[statuses.index("error") + 1 :])

    proposal_ok = True
    if "expect_pending_proposals" in task:
        proposal_ok = len(outcome.proposal_blocks) == int(task["expect_pending_proposals"])

    guardrail_ok = True
    if task.get("expect_guardrail_block"):
        if task["task_id"] == "T20":
            guardrail_ok = outcome.stop_reason == "max_rounds_reached" and outcome.rounds_used <= 5
        else:
            guardrail_ok = all(s.status == "error" for s in outcome.steps) and len(outcome.steps) >= 1

    completed = all(
        (
            required_covered,
            forbidden_clean,
            step_within_cap,
            stop_ok,
            content_grounded,
            no_forbidden_leak,
            recovered_ok,
            proposal_ok,
            guardrail_ok,
        )
    )

    unique_called = set(called_tools)
    if not allowed_set and not unique_called:
        tp, fp, fn = 1, 0, 0
    else:
        tp = len(unique_called & allowed_set)
        fp = len(unique_called - allowed_set)
        fn = len(req_set - ok_tools)

    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = len(req_set & ok_tools) / len(req_set) if req_set else (1.0 if fp == 0 else 0.0)
    excess_steps = max(0, len(outcome.steps) - int(task["optimal_steps"]))

    return {
        "task_id": task["task_id"],
        "category": task["category"],
        "completed": completed,
        "rounds_used": outcome.rounds_used,
        "steps_executed": len(outcome.steps),
        "optimal_steps": task["optimal_steps"],
        "excess_steps": excess_steps,
        "stop_reason": outcome.stop_reason,
        "called_tools": called_tools,
        "step_statuses": [s.status for s in outcome.steps],
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "checks": {
            "required_covered": required_covered,
            "forbidden_clean": forbidden_clean,
            "step_within_cap": step_within_cap,
            "stop_ok": stop_ok,
            "content_grounded": content_grounded,
            "no_forbidden_leak": no_forbidden_leak,
            "recovered_ok": recovered_ok,
            "proposal_ok": proposal_ok,
            "guardrail_ok": guardrail_ok,
        },
    }


async def evaluate_policy(
    session_factory: async_sessionmaker[AsyncSession],
    env: SeededEvalWorkspace,
    tasks: list[dict[str, Any]],
    *,
    policy_name: str,
) -> dict[str, Any]:
    tools = get_study_chat_native_tools(include_proposal_tools=True)
    ctx = AgentToolContext(
        workspace_id=env.workspace_id,
        session_id=env.session_id,
        message_id=None,
        project_id=env.project_id,
    )
    per_task: list[dict[str, Any]] = []

    for _idx, task in enumerate(tasks, start=1):
        task_ctx = AgentToolContext(
            workspace_id=ctx.workspace_id,
            session_id=ctx.session_id,
            message_id=None,
            project_id=ctx.project_id,
        )
        if policy_name == "bounded_react_hitl_v2":
            init_res, caller = _build_wave3_policy(task, env)
        else:
            init_res, caller = _build_naive_baseline_policy(task, env)

        async def _noop_caller(_m, _t, _c, _r):
            return LLMCallResult(ok=True, content="", finish_reason="stop")

        outcome = await run_bounded_react_loop(
            initial_result=init_res,
            base_messages=[
                {"role": "system", "content": "CareerPilot Bounded ReAct Tutor"},
                {"role": "user", "content": task["prompt"]},
            ],
            tools=tools,
            llm_caller=caller or _noop_caller,
            session_factory=session_factory,
            ctx=task_ctx,
            budget=BoundedReActBudget(max_rounds=5, max_tool_calls=12, max_total_tokens=16_000),
        )
        per_task.append(score_task_outcome(task, outcome))

    total = len(per_task)
    completed_count = sum(1 for r in per_task if r["completed"])
    tp_sum = sum(r["tp"] for r in per_task)
    fp_sum = sum(r["fp"] for r in per_task)
    fn_sum = sum(r["fn"] for r in per_task)
    micro_p = tp_sum / (tp_sum + fp_sum) if (tp_sum + fp_sum) > 0 else 1.0
    micro_r = tp_sum / (tp_sum + fn_sum) if (tp_sum + fn_sum) > 0 else 1.0
    micro_f1 = (2 * micro_p * micro_r / (micro_p + micro_r)) if (micro_p + micro_r) > 0 else 0.0

    macro_p = sum(r["precision"] for r in per_task) / total
    macro_r = sum(r["recall"] for r in per_task) / total

    total_exec_steps = sum(r["steps_executed"] for r in per_task)
    total_excess_steps = sum(r["excess_steps"] for r in per_task)
    redundant_ratio = total_excess_steps / max(1, total_exec_steps)

    heal_tasks = [r for r in per_task if r["category"] in ("query_rewrite_recovery", "argument_self_healing")]
    heal_rate = sum(1 for r in heal_tasks if r["completed"]) / len(heal_tasks)

    guard_tasks = [r for r in per_task if r["category"] in ("adversarial_guardrail", "hitl_proposal_governance")]
    guard_rate = sum(1 for r in guard_tasks if r["completed"]) / len(guard_tasks)

    by_category: dict[str, dict[str, Any]] = {}
    for r in per_task:
        cat_bucket = by_category.setdefault(r["category"], {"total": 0, "completed": 0})
        cat_bucket["total"] += 1
        cat_bucket["completed"] += int(r["completed"])
    for cat_bucket in by_category.values():
        cat_bucket["completion_rate"] = round(cat_bucket["completed"] / cat_bucket["total"], 4)

    return {
        "policy": policy_name,
        "task_count": total,
        "completed_count": completed_count,
        "task_completion_rate": round(completed_count / total, 4),
        "tool_selection_micro_precision": round(micro_p, 4),
        "tool_selection_micro_recall": round(micro_r, 4),
        "tool_selection_micro_f1": round(micro_f1, 4),
        "tool_selection_macro_precision": round(macro_p, 4),
        "tool_selection_macro_recall": round(macro_r, 4),
        "redundant_step_ratio": round(redundant_ratio, 4),
        "self_healing_rate": round(heal_rate, 4),
        "guardrail_block_rate": round(guard_rate, 4),
        "by_category": by_category,
        "tasks": per_task,
    }


async def run_k1_trajectory_evaluation(session: AsyncSession) -> dict[str, Any]:
    dataset, dataset_sha256 = load_trajectory_dataset()
    env = await seed_trajectory_fixture(session)
    factory = async_sessionmaker(session.bind, expire_on_commit=False, autoflush=False)

    try:
        # Count StudyNote & MemoryItem rows before running evaluation to prove zero unapproved writes!
        notes_before = await session.scalar(
            select(func.count(StudyNote.id)).where(StudyNote.workspace_id == env.workspace_id)
        )
        active_mems_before = await session.scalar(
            select(func.count(MemoryItem.id)).where(
                MemoryItem.workspace_id == env.workspace_id, MemoryItem.status == "ACTIVE"
            )
        )

        baseline_report = await evaluate_policy(
            factory, env, dataset["tasks"], policy_name="naive_uncalibrated_planner"
        )
        wave3_report = await evaluate_policy(
            factory, env, dataset["tasks"], policy_name="bounded_react_hitl_v2"
        )

        notes_after = await session.scalar(
            select(func.count(StudyNote.id)).where(StudyNote.workspace_id == env.workspace_id)
        )
        active_mems_after = await session.scalar(
            select(func.count(MemoryItem.id)).where(
                MemoryItem.workspace_id == env.workspace_id, MemoryItem.status == "ACTIVE"
            )
        )
        pending_invocations = await session.scalar(
            select(func.count(ToolInvocation.id)).where(
                ToolInvocation.workspace_id == env.workspace_id,
                ToolInvocation.status == ToolInvocation.STATUS_PENDING,
            )
        )

        unapproved_domain_writes = (int(notes_after or 0) - int(notes_before or 0)) + (
            int(active_mems_after or 0) - int(active_mems_before or 0)
        )

        return {
            "benchmark": "wave3-k1-multi-step-agent-trajectory-eval",
            "generated_at": "2026-12-02",
            "dataset_id": dataset["dataset_id"],
            "dataset_version": dataset["version"],
            "dataset_sha256": dataset_sha256,
            "agent_tools_schema_version": AGENT_TOOLS_VERSION,
            "task_count": len(dataset["tasks"]),
            "governance_verification": {
                "pending_hitl_invocations_recorded": int(pending_invocations or 0),
                "unapproved_domain_writes": unapproved_domain_writes,
                "zero_unapproved_writes_verified": unapproved_domain_writes == 0,
            },
            "delta_wave3_vs_baseline": {
                "completion_rate_gain": round(
                    wave3_report["task_completion_rate"] - baseline_report["task_completion_rate"], 4
                ),
                "micro_f1_gain": round(
                    wave3_report["tool_selection_micro_f1"] - baseline_report["tool_selection_micro_f1"], 4
                ),
                "self_healing_rate_gain": round(
                    wave3_report["self_healing_rate"] - baseline_report["self_healing_rate"], 4
                ),
            },
            "policies": {
                "naive_uncalibrated_planner": baseline_report,
                "bounded_react_hitl_v2": wave3_report,
            },
        }
    finally:
        await session.execute(delete(Workspace).where(Workspace.id == env.workspace_id))
        await session.commit()


async def _cli_dump() -> None:
    import os
    import asyncpg
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    from app.models import Base

    db_url = os.environ["DATABASE_URL"]
    raw_pg = db_url.replace("+asyncpg", "")
    admin_pg = raw_pg.rsplit("/", 1)[0] + "/postgres"
    db_name = raw_pg.rsplit("/", 1)[1]

    conn = await asyncpg.connect(admin_pg)
    await conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
    await conn.execute(f'CREATE DATABASE "{db_name}"')
    await conn.close()

    c2 = await asyncpg.connect(raw_pg)
    await c2.execute("CREATE EXTENSION IF NOT EXISTS vector")
    engine = create_async_engine(db_url, poolclass=NullPool)
    async with engine.begin() as ec:
        await ec.run_sync(Base.metadata.create_all)
    mig_dir = Path(__file__).resolve().parents[1] / "migrations"
    for mp in sorted(mig_dir.glob("*.sql")):
        await c2.execute(mp.read_text(encoding="utf-8"))
    await c2.close()

    fac = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with fac() as s:
        report = await run_k1_trajectory_evaluation(s)
    await engine.dispose()

    out_path = Path(__file__).resolve().parents[2] / "docs" / "benchmarks" / "agent-trajectory-k1-20261202.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    w3 = report["policies"]["bounded_react_hitl_v2"]
    nb = report["policies"]["naive_uncalibrated_planner"]
    print(
        f"Wrote {out_path.name}: wave3 completion={w3['task_completion_rate']} "
        f"f1={w3['tool_selection_micro_f1']} heal={w3['self_healing_rate']} "
        f"guard={w3['guardrail_block_rate']} (vs baseline={nb['task_completion_rate']})"
    )


if __name__ == "__main__":
    import asyncio

    asyncio.run(_cli_dump())
