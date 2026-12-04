"""显式会话模式治理、退出意图检测与常量定义（B4）。"""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any, Literal

SessionActiveMode = Literal["free", "interview", "mock", "project"]
VALID_ACTIVE_MODES: frozenset[str] = frozenset({"free", "interview", "mock", "project"})

MockTransition = Literal[
    "HOLD_FOR_CLARIFICATION",
    "GIVE_SCAFFOLD_HINT",
    "PROBE_DEEP_FOLLOWUP",
    "CONVERGE_TO_REPORT",
    "READY_NEXT_STAGE",
    "STAGE_CAP_REACHED",
]

ProjectTransition = Literal[
    "REQUIRE_PROJECT_BINDING",
    "LOCATE_ENTRY_SYMBOLS",
    "TRACE_CALL_CHAIN",
    "PROPOSE_GAP_REMEDIATION",
    "SYNTHESIZE_STAR_DEFENSE",
]

MAX_STAGE_FOLLOWUPS = 2
MAX_STAGE_HINTS = 1
MAX_STAGE_CLARIFICATIONS = 1

_EN_STAGE_MAP: dict[str, str] = {
    "面试准备": "Preparation",
    "自我介绍": "Introduction",
    "技术问答": "Technical",
    "系统设计": "System Design",
    "行为问题": "Behavioral",
    "复盘报告": "Review",
}

# Explicit mode-exit command (`/coach` prefix OR whole-utterance exit intent)
EXPLICIT_MODE_EXIT_RE = re.compile(
    r"^(?:/coach(?:\s|$).*|"
    r"(?:请|先|帮我)?(?:结束|退出|停止|关闭)(?:当前|本次|这场)?(?:模拟面试|面试模式|面试训练|面试态|项目深挖|项目模式|当前模式)[。！？!?.\s]*|"
    r"(?:切回|回到|返回|切换(?:到|回))(?:自由(?:对话|教练|提问)|普通(?:对话|模式)|教练模式)[。！？!?.\s]*|"
    r"不练面试了[，,。\s]*(?:直接讲|回到自由对话)?[。！？!?.\s]*|"
    r"(?:exit|quit|end|leave)\s+(?:the\s+)?(?:mock\s+)?(?:interview|project)\s*(?:mode)?[。！？!?.\s]*)$",
    re.I,
)

_CLARIFYING_QUESTION_RE = re.compile(
    r"(?:怎么理解题意|题意.{0,10}(?:是指|理解)|假设.{0,12}(?:规模|量级|并发|QPS|读写比)|"
    r"(?:并发|QPS|TPS|数据量|延迟要求|一致性要求|单机还是分布式).{0,14}(?:大概|是多少|怎么设|有约束吗|有限制吗)|"
    r"请问.{0,20}(?:场景|约束|边界|前提|规模)|"
    r"(?:what\s+(?:is\s+the\s+expected\s+scale|constraints?\s+should\s+I\s+assume)|can\s+I\s+clarify\s+the\s+scope))",
    re.I,
)

_STUCK_SIGNAL_RE = re.compile(
    r"^(?:(?:我|这题|这块)?(?:完全)?(?:没思路|不会答?|不太会|答不上来|卡住了|想不出来|忘了)|"
    r"(?:能|可以|麻烦)?给(?:一点|个|点)?(?:提示|方向|脚手架)(?:吗|吧)?|"
    r"(?:i(?:'m|\s+am)\s+stuck|no\s+idea|can\s+i\s+get\s+a\s+hint))[。！？!?.,\s]*$",
    re.I,
)

_MECHANISM_PRIMITIVES_RE = re.compile(
    r"(?:幂等|唯一(?:键|索引|约束)|乐观锁|悲观锁|分布式锁|租约|lease|fencing(?:\s*token)?|"
    r"事务|隔离级别|MVCC|WAL|Outbox|死信|重试|退避|超时|熔断|限流|降级|分片|分区|副本|共识|Raft|Paxos|"
    r"缓存(?:穿透|击穿|雪崩)|布隆过滤器|双删|消息队列|异步|批量|连接池|索引|HNSW|BM25|RRF|"
    r"重排|Cross[- ]?Encoder|切块|chunk|向量|embedding|上下文|Token|KV\s*Cache|流式|SSE|"
    r"状态机|契约|回滚|补偿|水位线|背压|backpressure|idempoten\w*|transaction|isolation|"
    r"quorum|shard\w*|index|cache|queue|timeout|retry|\b\d+(?:\.\d+)?\s*(?:ms|s|秒|毫秒|qps|tps|%|mb|gb|kb)\b)",
    re.I,
)

_TRADEOFF_BOUNDARY_RE = re.compile(
    r"(?:权衡|取舍|代价|缺点|局限|副作用|开销|瓶颈|风险|极端情况|边界(?:条件|场景)?|"
    r"(?:如果|一旦|当).{0,16}(?:宕机|崩溃|超时|丢包|并发冲突|网络分区|失败|打满|延迟飙升)|"
    r"兜底|降级|容错|回退|一致性与可用性|吞吐与延迟|"
    r"trade[- ]?offs?|downsides?|bottlenecks?|edge\s+cases?|failure\s+modes?|fallback|degrad\w*)",
    re.I,
)

_CALL_CHAIN_QUERY_RE = re.compile(
    r"(?:调用链|执行流|链路|入口到落库|上下游|怎么串起来|call\s+chain|execution\s+path|data\s+flow)",
    re.I,
)


def english_stage_name(step_name: str, step_index: int) -> str:
    if step_name in _EN_STAGE_MAP:
        return _EN_STAGE_MAP[step_name]
    defaults = ("Preparation", "Introduction", "Technical", "System Design", "Behavioral", "Review")
    if re.search(r"[\u4e00-\u9fff]", step_name or ""):
        return defaults[min(max(step_index, 0), len(defaults) - 1)]
    return step_name


def is_explicit_mode_exit(text: str) -> bool:
    return bool(EXPLICIT_MODE_EXIT_RE.match((text or "").strip()))


def resolve_session_mode_on_send(
    current_mode: str | None,
    *,
    explicit_action: str,
    agent_role: str | None,
    project_id: int | None,
    has_running_mock_workflow: bool,
    content: str,
    inferred_teaching_action: str,
) -> SessionActiveMode:
    """Deterministically compute the next `StudySession.active_mode` on user turn submission."""
    norm_cur: SessionActiveMode = (
        current_mode if current_mode in VALID_ACTIVE_MODES else "free"  # type: ignore[assignment]
    )

    if has_running_mock_workflow:
        return "mock"

    if is_explicit_mode_exit(content):
        return "free"

    if explicit_action == "interview" or agent_role == "interviewer" or inferred_teaching_action == "interview":
        return "interview"

    if explicit_action in ("project", "improve") or inferred_teaching_action in ("project", "improve"):
        return "project"

    if project_id is not None and agent_role == "resume":
        return "project"

    if agent_role in ("exam", "analyst", "collect"):
        return "free"

    if norm_cur in ("interview", "project"):
        return norm_cur

    return "free"

