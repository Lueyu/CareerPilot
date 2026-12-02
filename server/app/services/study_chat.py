import asyncio
import json
import logging
import re
import time
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB, array
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import MAX_STUDY_TIMEOUT_SECONDS, get_settings
from app.db import SessionLocal
from app.generation_i18n import generation_message, saved_language
from app.i18n import Locale, using_language
from app.i18n import message as localized_message
from app.models.jd import JdSource
from app.models.study_chat import StudyMessage, StudySession
from app.observability import (
    bind_correlation_context,
    current_correlation_id,
    current_trace_id,
    get_logger,
)
from app.api.error_catalog import build_error_object, classify_llm_error
from app.services.context_memory import (
    compact_react_messages_for_retry,
    compact_session_memory_epoch,
    extract_pinned_facts_from_turns,
    fit_c2_messages,
    load_pinned_facts,
    load_rolling_summary,
)
from app.services.llm import AgentAdapter, LLMCallResult, get_llm_config, is_context_length_result
from app.services.token_counter import DEFAULT_TOKEN_COUNTER
from app.services.model_outbound import OutboundPolicyError
from app.services.private_model_billing import BillingScope, BudgetPolicyError
from app.services.study_chat_capacity import generation_event, interrupted_coach
from app.services.study_routing import (
    POLICY_VERSION,
    STREAM_CAPABILITIES,
    transient_failure,
    tutoring_intent,
    tutoring_profiles,
)

# 项目证据检索是单轮生成里的子任务, 给它独立但不苛刻的预算,
# 避免项目代码扫描吃掉整轮生成时限。
PROJECT_EVIDENCE_TIMEOUT_SECONDS = 120

GENERATION_LEASE_SECONDS = 30
GENERATION_HEARTBEAT_SECONDS = 10

# SSE 流式推送: 数据库快照轮询间隔与心跳帧周期(秒)。
STREAM_POLL_SECONDS = 0.5
STREAM_HEARTBEAT_SECONDS = 15.0
# 生成任务把 reasoning/content 增量推给同一事件循环里的 SSE 订阅者,
# 只有订阅者存在时才推送; 数据库仍是持久化与断线恢复的唯一真相。
STREAM_LIVE_PUSH_SECONDS = 0.03
_STREAM_BLOCK_FENCE = re.compile(r"(?:^|\n)```study-blocks\s*(?:\n|$)")

@dataclass
class _StreamChannel:
    listeners: set[asyncio.Event] = field(default_factory=set)
    worker_attempt: int | None = None
    latest: dict | None = None


_STREAMS: dict[int, _StreamChannel] = {}
_EXECUTION_SLOTS: asyncio.Semaphore | None = None
_WAITING_GENERATIONS = 0
_ACTIVE_GENERATIONS: set[asyncio.Task] = set()


async def shutdown_active_generations(grace_seconds: float = 5.0) -> None:
    """Drain short in-flight study_chat generations cleanly on shutdown, then interrupt stragglers."""
    pending = [t for t in list(_ACTIVE_GENERATIONS) if not t.done()]
    if not pending:
        return
    if grace_seconds > 0:
        await asyncio.wait(pending, timeout=grace_seconds)
    for t in pending:
        if not t.done():
            t.cancel()
    await asyncio.gather(*pending, return_exceptions=True)


def execution_slots():
    global _EXECUTION_SLOTS
    if _EXECUTION_SLOTS is None:
        _EXECUTION_SLOTS = asyncio.Semaphore(get_settings().study_generation_global_limit)
    return _EXECUTION_SLOTS


def _release_channel(message_id, channel):
    if channel.worker_attempt is None and not channel.listeners:
        _STREAMS.pop(message_id, None)


def _publish_live(message_id, snapshot):
    channel = _STREAMS.get(message_id)
    if not channel:
        return
    previous = channel.latest
    attempt = snapshot["attempt"]
    if previous and (attempt < previous["attempt"] or (
        attempt == previous["attempt"] and previous["status"] != "generating"
    )):
        return
    if channel.worker_attempt is not None and attempt < channel.worker_attempt:
        return
    channel.latest = snapshot
    for listener in channel.listeners:
        listener.set()


def interrupt_content(row):
    """Keep the latest same-attempt draft when interrupting on the generating worker."""
    channel = _STREAMS.get(row.id)
    latest = channel.latest if channel else None
    if (latest and latest["attempt"] == row.attempt and latest["stage"] == "generating"
            and latest["model"] == row.model and latest["content"].startswith(row.content)):
        return latest["content"]
    return row.content


def lease_deadline():
    return datetime.now(timezone.utc) + timedelta(seconds=GENERATION_LEASE_SECONDS)


def expired_reply_error():
    # Recovery can expire several turns with different saved languages at once.
    return case((StudyMessage.coach["response_language"].as_string() == "en",
                 localized_message("study.error.expired", "en")),
                else_=localized_message("study.error.expired", "zh-CN"))


async def expire_generations(session, session_id=None, *, message_id=None):
    query = update(StudyMessage).where(
        StudyMessage.status == "generating", StudyMessage.expires_at <= func.now())
    if session_id is not None:
        query = query.where(StudyMessage.session_id == session_id)
    if message_id is not None:
        query = query.where(StudyMessage.id == message_id)
    return await session.execute(query.values(
        status="interrupted", error=expired_reply_error(), expires_at=None, coach=interrupted_coach("expired")))


async def recover_interrupted():
    async with SessionLocal() as session:
        await expire_generations(session)
        await session.commit()


def render_conversation(context, messages, sources):
    return json.dumps({
        "topic": context["topic"], "target_role": context.get("target_role"),
        "materials": sources, "turns": [
            {"id": row.id, "speaker": row.role, "text": row.content[:8000]} for row in messages
        ],
    }, ensure_ascii=False)


def _messages_tokens(
    messages: list[dict],
    *,
    tools=None,
    provider: str | None = None,
    model: str | None = None,
) -> int:
    return DEFAULT_TOKEN_COUNTER.count_messages(messages, tools=tools, provider=provider, model=model).tokens


def fit_messages(
    data,
    question,
    instruction,
    capacity,
    *,
    tools=None,
    language: Locale = "zh-CN",
    provider: str | None = None,
    model: str | None = None,
    shrink_ratio: float | None = None,
    target_prompt_limit: int | None = None,
) -> list[dict]:
    """Keep Pinned Facts intact, compact older history via Rolling Summary, and fit C3 prefix cache layout."""
    tail = f"{generation_message('study_chat.current_turn', language)}\n{question}"
    material = dict(data)
    stable_session_memory = material.pop("session_memory", None)
    system_content = instruction
    if stable_session_memory:
        from app.services.untrusted_source import source_json

        normalized_mem = (
            sorted(
                stable_session_memory,
                key=lambda item: (str(item.get("id", "")) if isinstance(item, dict) else str(item)),
            )
            if isinstance(stable_session_memory, list)
            else stable_session_memory
        )
        stable_block = f"<session_memory>\n{source_json(normalized_mem)}\n</session_memory>"
        if "\n\n" in system_content:
            head, sep, tail_lang = system_content.rpartition("\n\n")
            system_content = f"{head}\n{stable_block}{sep}{tail_lang}"
        else:
            system_content = f"{system_content}\n{stable_block}"
    inst_tokens = DEFAULT_TOKEN_COUNTER.count_text(system_content, provider=provider, model=model).tokens
    tools_tokens = _messages_tokens([], tools=tools, provider=provider, model=model) if tools else 0
    return fit_c2_messages(
        material,
        question,
        system_content,
        capacity,
        tools=tools,
        language=language,
        provider=provider,
        model=model,
        token_counter=_messages_tokens,
        inst_tokens=inst_tokens,
        tools_tokens=tools_tokens,
        tail=tail,
        shrink_ratio=shrink_ratio,
        target_prompt_limit=target_prompt_limit,
    )


def teaching_action(action, question):
    from app.services.intent_router import teaching_action_shared

    return teaching_action_shared(action, question)


async def publish(message_id, attempt, **values):
    stage = (values.get("coach") or {}).get("trace", {}).get("stage")
    terminal = values.get("status") in {"completed", "failed", "interrupted"}
    notify = terminal or "model" in values or stage in {
        "repairing", "escalating",
    }
    if terminal and "coach" in values:
        values["coach"] = func.jsonb_set(
            literal(values["coach"], type_=JSONB),
            array(["trace", "terminal_write_at"]),
            func.to_jsonb(func.statement_timestamp()),
        )
    statement = update(StudyMessage).where(
        StudyMessage.id == message_id, StudyMessage.attempt == attempt,
        StudyMessage.status == "generating", StudyMessage.expires_at > func.now(),
    ).values(**values)
    if notify:
        statement = statement.returning(StudyMessage.id, StudyMessage.status, StudyMessage.content,
                                        StudyMessage.model, StudyMessage.attempt, StudyMessage.error)
    async with SessionLocal() as session:
        result = await session.execute(statement)
        row = result.one_or_none() if notify else None
        saved = row is not None if notify else bool(result.rowcount)
        await session.commit()
    if row is not None:
        _publish_live(message_id, {**row._mapping, "stage": stage or row.status, "reasoning": None})
    return saved


async def branch_history(session, reply):
    """Follow saved edges. Legacy messages before migration have linear ancestry."""
    query = select(StudyMessage).where(StudyMessage.session_id == reply.session_id,
        StudyMessage.project_id.is_not_distinct_from(reply.project_id), StudyMessage.status == "completed")
    previous = reply
    history = []
    for _ in range(24):
        meta = previous.coach or {}
        if "parent_message_id" in meta:
            if not meta["parent_message_id"]:
                break
            step = query.where(StudyMessage.id == meta["parent_message_id"])
        else:
            step = query.order_by(StudyMessage.id.desc())
        previous = await session.scalar(step.where(StudyMessage.id < previous.id).limit(1))
        if previous is None:
            break
        history.append(previous)
    return history


async def _load_turn(session, message_id, attempt, coach, trace):
    """Load the live reply and its conversation branch. None means no live turn."""
    reply = await session.scalar(select(StudyMessage).where(StudyMessage.id == message_id,
        StudyMessage.status == "generating", StudyMessage.attempt == attempt,
        StudyMessage.expires_at > func.clock_timestamp()))
    if reply is None:
        return None
    coach.update(reply.coach or {})
    previous_trace = coach.get("trace") or {}
    trace["calls"] = previous_trace.get("calls", [])[-20:]
    for key in ("admission", "lifecycle", "request_id", "workspace_id", "correlation_id", "trace_id"):
        if key in previous_trace:
            trace[key] = previous_trace[key]
    if "library_retrieval" in previous_trace:
        trace["library_retrieval"] = previous_trace["library_retrieval"]
    coach["trace"] = trace
    row = await session.get(StudySession, reply.session_id)
    history = await branch_history(session, reply)
    question = history[0].content
    from app.services.intent_router import align_decision_with_effective_turn, route_hybrid_intent

    hybrid_decision = await route_hybrid_intent(
        question,
        explicit_action=reply.action,
        selected_role=coach.get("agent_role"),
        workflow_active=bool(coach.get("workflow")),
    )
    action = teaching_action(reply.action, question)
    if action == "explain" and hybrid_decision.action != "explain" and not coach.get("workflow"):
        action = hybrid_decision.action
    prior = next((m for m in history[1:] if m.role == "assistant"), None)
    from app.services.conditional_workflow import is_explicit_mode_exit

    session_mode = getattr(row, "active_mode", None) or "free"
    if (
        reply.action == "explain"
        and action == "explain"
        and not coach.get("workflow")
        and not is_explicit_mode_exit(question)
    ):
        if session_mode == "interview" and hybrid_decision.panel_intent is None:
            action = "interview"
        elif session_mode == "project" and hybrid_decision.panel_intent is None:
            action = "project"
    pinned_role = coach.get("agent_role")
    if pinned_role not in (None, "coach"):
        effective_role = pinned_role
    elif action == "interview":
        effective_role = "interviewer"
    elif not hybrid_decision.needs_clarification and hybrid_decision.confidence >= 0.60:
        effective_role = hybrid_decision.role
    else:
        effective_role = pinned_role or "coach"
    hybrid_decision = align_decision_with_effective_turn(
        hybrid_decision,
        effective_role=effective_role,
        effective_action=action,
    )
    trace["hybrid_router"] = {
        "tier_used": hybrid_decision.tier_used,
        "confidence": hybrid_decision.confidence,
        "role": hybrid_decision.role,
        "action": hybrid_decision.action,
        "panel_intent": hybrid_decision.panel_intent,
        "needs_clarification": hybrid_decision.needs_clarification,
        "clarification_options": list(hybrid_decision.clarification_options),
        "matched_rule_id": hybrid_decision.matched_rule_id,
        "decision_record_id": None,
    }
    sources = [
        s
        for s in reply.sources or []
        if not (s["kind"].startswith("project_") or s["kind"] in ("scope_gap", "jd", "user_memory"))
    ]
    report_evidence = []
    scope = coach.get("workflow")
    if scope and scope["purpose"] == "mock_report":
        saved = (await session.scalars(select(StudyMessage).where(
            StudyMessage.session_id == row.id, StudyMessage.status == "completed",
            StudyMessage.coach["workflow"]["run_id"].as_string() == scope["run_id"]
        ).order_by(StudyMessage.id))).all()
        by_id = {message.id: message for message in saved}
        from app.services.interview_workflow import normalize_workflow
        run = normalize_workflow(row.context.get("interview_workflow")) or {}
        for accepted in run.get("accepted_answers", []) if run.get("run_id") == scope["run_id"] else []:
            answer = by_id.get(accepted["answer_message_id"])
            feedback = by_id.get(accepted["feedback_message_id"])
            if not answer or not feedback or answer.role != "user" or feedback.role != "assistant":
                continue
            if answer.request_id != feedback.request_id or any(
                (message.coach or {}).get("workflow", {}).get(key) != accepted[key]
                for message in (answer, feedback) for key in ("run_id", "step", "step_revision", "purpose")
            ):
                continue
            report_evidence.append({"step": accepted["step"], "answer_message_id": answer.id,
                "feedback_message_id": feedback.id, "answer": answer.content, "feedback": feedback.content})
    return {"message_id": message_id, "attempt": attempt, "reply": reply, "row": row,
            "history": history, "question": question, "action": action, "prior": prior,
            "project_id": reply.project_id, "sources": sources, "coach": coach,
            "report_evidence": report_evidence, "hybrid_decision": hybrid_decision,
            "effective_agent_role": effective_role}


async def _resolve_turn_hybrid_routing(turn, trace, settings):
    """Run live Tier-2a Flash intent classification (when gray-zone) and persist DecisionRecord in an isolated session."""
    from app.services.intent_router import (
        align_decision_with_effective_turn,
        record_routing_decision_isolated,
        route_hybrid_intent,
    )

    router_started = time.perf_counter()
    reply = turn["reply"]
    row = turn["row"]
    coach = turn["coach"]
    question = turn["question"]
    prior = turn["prior"]
    message_id = turn["message_id"]
    attempt = turn["attempt"]
    initial = turn["hybrid_decision"]

    if not coach.get("workflow") and reply.action == "explain" and initial.tier_used != "deterministic_rule":
        async def _load_flash_cfg():
            cfg = dict(await get_llm_config() or {})
            if not (cfg.get("provider") and cfg.get("api_key") and cfg.get("base_url")):
                cfg = dict(await AgentAdapter()._effective_for_workspace(row.workspace_id) or {})
            if settings.study_flash_model:
                cfg["model"] = settings.study_flash_model
            return cfg

        upgraded = await route_hybrid_intent(
            question,
            explicit_action=reply.action,
            selected_role=coach.get("agent_role"),
            workflow_active=False,
            workspace_id=row.workspace_id,
            billing_scope=BillingScope(row.workspace_id, f"intent_router:{message_id}:attempt:{attempt}"),
            flash_config_loader=_load_flash_cfg,
        )
        action = teaching_action(reply.action, question)
        if action == "explain" and upgraded.action != "explain":
            action = upgraded.action
        from app.services.conditional_workflow import is_explicit_mode_exit

        session_mode = getattr(row, "active_mode", None) or "free"
        if reply.action == "explain" and action == "explain" and not is_explicit_mode_exit(question):
            if session_mode == "interview" and upgraded.panel_intent is None:
                action = "interview"
            elif session_mode == "project" and upgraded.panel_intent is None:
                action = "project"
        pinned_role = coach.get("agent_role")
        if pinned_role not in (None, "coach"):
            effective_role = pinned_role
        elif action == "interview":
            effective_role = "interviewer"
        elif not upgraded.needs_clarification and upgraded.confidence >= 0.60:
            effective_role = upgraded.role
        else:
            effective_role = pinned_role or "coach"
        initial = align_decision_with_effective_turn(
            upgraded,
            effective_role=effective_role,
            effective_action=action,
        )
        turn["action"] = action
        turn["hybrid_decision"] = initial
        turn["effective_agent_role"] = effective_role

    decision_id = await record_routing_decision_isolated(
        workspace_id=row.workspace_id,
        message_id=message_id,
        attempt=attempt,
        question=question,
        decision=initial,
        session_factory=SessionLocal,
    )
    trace["hybrid_router"] = {
        "tier_used": initial.tier_used,
        "confidence": initial.confidence,
        "role": initial.role,
        "action": initial.action,
        "panel_intent": initial.panel_intent,
        "needs_clarification": initial.needs_clarification,
        "clarification_options": list(initial.clarification_options),
        "matched_rule_id": initial.matched_rule_id,
        "decision_record_id": decision_id,
    }
    trace.setdefault("latency", {})["hybrid_router_ms"] = round((time.perf_counter() - router_started) * 1000, 2)


@asynccontextmanager
async def _readonly_gather_session(primary_session, *, force_independent: bool):
    """Allocate a separate short-lived read-only AsyncSession per concurrent task."""
    if not force_independent:
        yield primary_session
        return
    bind = getattr(primary_session, "bind", None)
    engine_bind = bind if isinstance(bind, AsyncEngine) else getattr(bind, "engine", None)
    if isinstance(primary_session, AsyncSession) and isinstance(engine_bind, AsyncEngine):
        sub_factory = async_sessionmaker(engine_bind, expire_on_commit=False, autoflush=False)
        async with sub_factory() as sub:
            yield sub
        return
    async with SessionLocal() as sub:
        yield sub


async def _gather_sources(session, turn, timeout, save):
    """Collect project code evidence, active memories, and optional JD concurrently using isolated sessions."""
    from app.services.memory_context import build_memory_context
    from app.services.study_project_evidence import collect_project_evidence

    gather_started = time.perf_counter()
    question = turn["question"]
    action = turn["action"]
    project_id = turn["project_id"]
    row = turn["row"]
    history = turn["history"]
    prior = turn["prior"]
    sources = turn["sources"]
    project_task = (
        action in ("project", "improve")
        or getattr(row, "active_mode", None) == "project"
        or (
            project_id
            and (
                action in ("mechanism", "diagram", "why")
                or re.search(r"项目|代码|文件|调用链|project|source code|file|call chain", question, re.I)
            )
        )
    )
    need_project_fetch = bool(project_task and project_id)
    need_jd_fetch = action == "jd"
    concurrent_branches = 1 + int(need_project_fetch) + int(need_jd_fetch)
    use_parallel = concurrent_branches > 1

    if project_task:
        await save("retrieving")
        subject = question
        if len(question) < 24:
            previous_questions = [m.content[:200] for m in history[1:5] if m.role == "user"]
            subject = " ".join([question, *previous_questions[:2]])

    skill_ids = row.context.get("skill_ids", [])

    async def _fetch_project():
        async with _readonly_gather_session(session, force_independent=use_parallel) as sub:
            return await asyncio.wait_for(
                collect_project_evidence(sub, row.workspace_id, skill_ids, project_id, subject),
                timeout=min(PROJECT_EVIDENCE_TIMEOUT_SECONDS, timeout),
            )

    async def _fetch_memory():
        async with _readonly_gather_session(session, force_independent=use_parallel) as sub:
            return await build_memory_context(
                sub,
                row.workspace_id,
                query=question,
                project_id=project_id,
                skill_ids=skill_ids,
            )

    async def _fetch_jd():
        async with _readonly_gather_session(session, force_independent=use_parallel) as sub:
            return await sub.scalar(
                select(JdSource)
                .where(JdSource.workspace_id == row.workspace_id)
                .order_by(JdSource.created_at.desc(), JdSource.id.desc())
                .limit(1)
            )

    branch_timings: dict[str, float] = {}

    async def _timed_branch(branch_key: str, coro):
        t0 = time.perf_counter()
        try:
            return await coro
        finally:
            branch_timings[branch_key] = round((time.perf_counter() - t0) * 1000, 2)

    tasks: dict[str, Any] = {"memory": _timed_branch("memory", _fetch_memory())}
    if need_project_fetch:
        tasks["project"] = _timed_branch("project", _fetch_project())
    if need_jd_fetch:
        tasks["jd"] = _timed_branch("jd", _fetch_jd())

    keys = list(tasks)
    if len(keys) == 1:
        results = {keys[0]: await tasks[keys[0]]}
    else:
        raw_results = await asyncio.gather(*(tasks[k] for k in keys))
        results = dict(zip(keys, raw_results))

    if project_task:
        if need_project_fetch:
            found = results["project"]
            turn["sources"] = [s for s in sources if not s["kind"].startswith("project_")] + found[:16]
        else:
            sources.append({"kind": "project_gap", "id": 0, "label": localized_message("project.missing_label"),
                            "text": localized_message("project.select"), "provenance": "scope"})
        from app.services.conditional_workflow import evaluate_project_subagent_signals

        prior_proj_state = (row.context or {}).get("project_subagent_state") or {}
        proj_eval, persisted_proj_state = evaluate_project_subagent_signals(
            project_id=project_id,
            sources=turn["sources"],
            question=question,
            action=action,
            prior_revision=int(prior_proj_state.get("revision", 0)),
        )
        turn["project_conditional_eval"] = proj_eval
        turn["project_conditional_state"] = persisted_proj_state
    elif prior:
        # Carry the exact previous citations when continuing in the same project.
        sources.extend(s for s in prior.sources or [] if (s["kind"].startswith("project_") or s["kind"] == "scope_gap") and
                       project_id and s not in sources)

    sources = turn["sources"]
    memory_excerpts = results["memory"]
    if memory_excerpts:
        sources.extend(memory_excerpts)
    trace_obj = turn["coach"].setdefault("trace", {})
    trace_obj["memory_context"] = {
        "injected_count": len(memory_excerpts),
        "memory_ids": [m["id"] for m in memory_excerpts if m.get("id")],
    }
    if need_jd_fetch:
        jd = results["jd"]
        if jd:
            sources.append({"kind": "jd", "id": jd.id, "label": jd.title, "text": jd.raw_text[:3500],
                            "date": jd.created_at.isoformat(), "provenance": "imported_jd"})
    gather_ms = round((time.perf_counter() - gather_started) * 1000, 2)
    trace_obj.setdefault("latency", {})["gather_sources_ms"] = gather_ms
    trace_obj["gather_mode"] = "parallel" if use_parallel else "single"
    trace_obj["gather_branches"] = branch_timings


def _compose_request(turn, trace, language: Locale):
    """Route the turn and build the model prompt; fills turn with the request pieces."""
    from app.services.interview_workflow import ROLE_INSTRUCTIONS, normalize_workflow
    from app.services.study_blocks import TEXT_ONLY, block_prompt, wants_teaching_diagram
    from app.services.study_teaching import teaching_prompt
    action = turn["action"]
    question = turn["question"]
    history = turn["history"]
    project_id = turn["project_id"]
    sources = turn["sources"]
    coach = turn["coach"]
    reply = turn["reply"]
    row = turn["row"]
    mode = coach.get("mode", "auto")
    context = dict(row.context)
    if (reply.project_id is not None and not any(m.role == "assistant" for m in history)) or reply.project_id != row.context.get("project_id") or any(
        m.project_id != reply.project_id for m in history):
        context["topic"] = question
    recent = list(reversed(history[:12]))
    request_data = json.loads(render_conversation(context, recent, sources))
    if history[12:]:
        request_data["earlier_excerpts"] = [{"id":m.id,"speaker":m.role,"excerpt":m.content[:200]}
            for m in reversed(history[12:])]
    # Put the current turn at the very end. The session title and copied
    # conversation are context, never the request to answer again.
    request_data["turns"] = request_data["turns"][:-1]
    existing_pinned = load_pinned_facts(context)
    updated_pinned, _ = extract_pinned_facts_from_turns(
        [*request_data["turns"], {"id": getattr(reply, "id", None), "speaker": "user", "text": question}],
        existing_pinned,
    )
    if updated_pinned:
        request_data["pinned_facts"] = updated_pinned
    persisted_summary = load_rolling_summary(context)
    if persisted_summary is not None:
        request_data["rolling_summary"] = persisted_summary
    instruction = "\n".join((
        teaching_prompt(action, language),
        generation_message("study_chat.context_contract", language),
        block_prompt(action, question, sources, language=language, include_visual_tools=not bool(coach.get("workflow"))),
    ))
    turn_directives: dict[str, Any] = {}
    hd = turn.get("hybrid_decision")
    if (
        hd is not None
        and getattr(hd, "needs_clarification", False)
        and not coach.get("workflow")
        and action != "interview"
    ):
        opts = " / ".join(getattr(hd, "clarification_options", ())[:3])
        # Keep volatile per-turn confidence floats out of messages[0] system prefix so KV-Cache stays hot.
        turn_directives["clarification_gate"] = (
            f"The user's request is ambiguous or underspecified (router confidence={hd.confidence}). "
            f"Ask ONE concise, polite clarifying question presenting these options: [{opts}], "
            f"and do NOT invoke write-proposal tools or assume an unstated target."
        )
    agent_role = turn.get("effective_agent_role") or coach.get("agent_role")
    if agent_role in ROLE_INSTRUCTIONS:
        instruction += "\n" + ROLE_INSTRUCTIONS[agent_role]
        instruction += (
            "\nProvide a substantive written response before or alongside any structured block. "
            "Use Markdown paragraphs, headings or lists as needed. "
            "Put each table row on its own line, with matching columns. "
            "Keep follow-up suggestions as prose or list items. Reserve code fences for actual code "
            "and the explicitly requested study-blocks format."
        )
        trace["agent_role"] = agent_role
        workflow = normalize_workflow(context.get("interview_workflow"))
        if workflow and workflow["status"] != "completed":
            request_data["interview_workflow"] = {
                "status": workflow["status"],
                "current_step": workflow["steps"][workflow["current"]],
                "remaining_steps": workflow["steps"][workflow["current"] + 1:],
            }
            instruction += "\nIf a workflow is paused, do not move it forward. Never claim that chat text changed workflow state."
    scope = coach.get("workflow")
    if scope:
        workflow = context["interview_workflow"]
        stage_goals = (
            "Ask which role and experience the candidate wants to practise. Explain the six stages briefly.",
            "Ask for a concise self introduction based on the candidate's actual experience.",
            "Ask one technical question appropriate for the role and prior answer.",
            "Ask one concrete system design question appropriate for the candidate.",
            "Ask one behavioral question about a real situation and personal contribution.",
            "Ask the candidate to reflect on the interview and identify one improvement to practise.",
        )
        request_data["mock_interview_turn"] = {
            **scope, "stage": workflow["steps"][scope["step"]],
            "completed_steps": workflow.get("completed_steps", []), "skipped_steps": workflow["skipped"],
        }
        instruction += (
            "\nThis is a guided mock interview. The current turn purpose and stage are authoritative. "
            "Never advance the stage or ask a question for another stage. Never invent answers, "
            "scores, competency evidence or personal experience. This is formative practice, not a scored exam."
        )
        if scope["purpose"] == "mock_report":
            request_data["turns"] = []
            request_data.pop("earlier_excerpts", None)
            request_data["mock_interview_turn"]["saved_answers"] = turn.get("report_evidence", [])
            instruction += (
                "\nGenerate the final interview report now. Do not ask another question or require another answer. "
                "Ground the report in mock_interview_turn.saved_answers from this run only. Summarize strengths, "
                "gaps and a practice plan. Explicitly acknowledge skipped stages and unknowns. "
                "Do not assign a score or claim the competency profile was updated."
            )
        elif scope["purpose"] == "mock_question":
            instruction += "\nAsk exactly ONE question, with brief task instructions. Do not answer it. " + stage_goals[scope["step"]]
        else:
            cs = scope.get("conditional_state") or workflow.get("conditional_state") or {}
            trace["conditional_workflow"] = {
                "mode": "mock_adaptive",
                "step": scope["step"],
                "transition": cs.get("transition", "READY_NEXT_STAGE"),
                "badge_code": cs.get("badge_code", "PASS -> ADVANCE"),
                "followup_count": cs.get("followup_count", 0),
                "hints_given": cs.get("hints_given", 0),
                "signals": cs.get("signals", {}),
            }
            if cs.get("prompt_directive"):
                instruction += "\n" + str(cs["prompt_directive"])
            else:
                instruction += (
                    "\nThe latest user message is the candidate's genuine answer. Give clear feedback citing "
                    "their words: what is supported, what is missing, and one concrete improvement. "
                    "Do not ask the next question. Tell them to use the next-stage button when ready."
                )
    elif turn.get("project_conditional_eval") is not None:
        proj_eval = turn["project_conditional_eval"]
        proj_state = turn["project_conditional_state"]
        trace["conditional_workflow"] = {
            "mode": "project_subagent",
            "revision": proj_state["revision"],
            "transition": proj_eval.transition,
            "badge_code": proj_eval.badge_code,
            "signals": proj_eval.signals,
        }
        turn_directives["project_conditional_directive"] = proj_eval.prompt_directive
    proactive_diagram = wants_teaching_diagram(action, question)
    if proactive_diagram:
        turn_directives["proactive_diagram"] = localized_message("blocks.proactive", language)
    if turn_directives:
        request_data["turn_directives"] = turn_directives
    artifact = action if action in ("diagram", "demo") and not TEXT_ONLY.search(question) else None
    intent = tutoring_intent(action, question, turn["prior"], sources, artifact, proactive_diagram, project_id)
    trace.update(
        policy_version=POLICY_VERSION, action=action, mode=mode, project_id=project_id,
        message_ids=[m.id for m in reversed(history[:12])],
        preferred_tier=intent.preferred_tier if mode == "auto" else mode,
        role=intent.role, reason_codes=[code for code, _ in intent.reasons],
        reason=localized_message("route.separator").join(reason for _, reason in intent.reasons) if mode == "auto" else localized_message("route.manual"),
        evidence={"status": intent.evidence, "code_files": intent.code_files},
        required_capabilities=sorted(STREAM_CAPABILITIES), preferred_capabilities=sorted(intent.specialties),
        max_calls=0,
    )
    trace["diagram_intent"] = "proactive" if proactive_diagram else "explicit" if artifact == "diagram" else None
    turn.update(mode=mode, intent=intent, artifact=artifact, request_data=request_data,
                instruction=instruction, proactive_diagram=proactive_diagram)


def attempt_deadline(remaining: float, max_calls: int, settings) -> float:
    """Bound one attempt so a stalled first call cannot consume the retry budget.

    With two chances, the first attempt is also capped at half of what is left,
    leaving at least a minimal window for the alternate tier when the overall
    deadline itself is short.
    """
    cap = float(settings.study_attempt_timeout_seconds)
    if max_calls > 1:
        cap = min(cap, max(5.0, remaining / 2))
    return min(remaining, cap)


async def _generate(turn, settings, deadline, trace, save, fail, language: Locale):
    """Run the selected profile and at most one pre-publication retry."""
    from app.services.agent_react import BoundedReActBudget, run_bounded_react_loop
    from app.services.agent_tools import (
        AGENT_TOOLS_VERSION,
        AgentToolContext,
        get_study_chat_native_tools,
    )
    from app.services.study_blocks import TEXT_ONLY, extract_blocks, teaching_diagram_fallback
    from app.services.study_teaching_tools import (
        MAX_VISUAL_BLOCKS,
        TOOL_SCHEMAS_VERSION,
    )
    timing = trace["latency"]
    base = await asyncio.wait_for(get_llm_config(), max(0, deadline - time.monotonic()))
    budget = max(0, min(settings.study_output_budget, 32000))
    mode = turn["mode"]
    intent = turn["intent"]
    artifact = turn["artifact"]
    question = turn["question"]
    sources = turn["sources"]
    prior = turn["prior"]
    coach = turn["coach"]
    request_data = turn["request_data"]
    output_language = generation_message("study_chat.output_language", language)
    instruction = f"{turn['instruction']}\n\n{output_language}"
    proactive_diagram = turn["proactive_diagram"]
    message_id = turn["message_id"]
    attempt = turn["attempt"]
    profiles, skipped = tutoring_profiles(base, settings, mode, intent)
    trace.update(profile_skips=skipped, max_output_tokens=budget)

    text_only_request = bool(TEXT_ONLY.search(question))
    allow_native_tools = (
        not text_only_request
        and turn["action"] not in ("interview", "interview_question", "notes")
        and not coach.get("workflow")
    )

    def fit(
        candidate,
        system,
        remaining_budget,
        *,
        use_tools: bool = allow_native_tools,
        shrink_ratio: float | None = None,
        target_prompt_limit: int | None = None,
    ):
        # Each candidate starts with the same branch context. Fitting a profile
        # may append an excerpt when it moves an older turn out of the prompt.
        provider = candidate.config.get("provider")
        model = candidate.config.get("model")

        def _try(active_tools):
            data = dict(request_data)
            if "earlier_excerpts" in data:
                data["earlier_excerpts"] = list(data["earlier_excerpts"])
            msgs = fit_messages(
                data,
                question,
                system,
                candidate.context,
                tools=active_tools,
                language=language,
                provider=provider,
                model=model,
                shrink_ratio=shrink_ratio,
                target_prompt_limit=target_prompt_limit,
            )
            prompt_tokens = _messages_tokens(msgs, tools=active_tools, provider=provider, model=model)
            available = candidate.context - prompt_tokens - 64
            return msgs, min(remaining_budget, available, candidate.output_tokens), active_tools

        if use_tools:
            msgs, allow, active_tools = _try(get_study_chat_native_tools())
            if allow >= 256:
                return msgs, allow, active_tools
        return _try(None)

    options = []
    for candidate in profiles:
        messages, allowance, active_tools = fit(candidate, instruction, budget)
        if allowance >= 128:
            options.append((candidate, messages, allowance, active_tools))
        else:
            skipped[candidate.tier] = "budget"
    if not options:
        timing["routing_finished_ms"] = round((time.monotonic() - turn["submitted_at"]) * 1000, 2)
        if profiles:
            await fail("budget", localized_message("study.error.budget"))
        elif "capability" in skipped.values():
            await fail("capability", localized_message("study.error.capability"))
        else:
            await fail("unavailable", localized_message("study.error.unavailable"))
        return

    selected, messages, allowance, selected_tools = options[0]
    alternate = next((candidate for candidate, _, _, _ in options[1:]
                      if candidate.identity != selected.identity and not (
                          settings.study_relay_same_upstream and candidate.config["model"] == selected.config["model"]
                      )), None)
    if len(options) > 1 and alternate is None:
        skipped[options[1][0].tier] = "same_endpoint_and_model"
    preferred = trace["preferred_tier"]
    if selected.tier != preferred:
        explanation = {
            "unavailable": "偏好档位未配置",
            "capability": "偏好档位缺少文本流式能力",
            "budget": "偏好档位无法容纳本轮请求",
        }.get(skipped.get(preferred), "所选档位更符合本轮能力需求")
        trace["reason"] += localized_message("route.separator") + explanation

    async def stream_attempt(adapter, cfg, model, messages, allowance, call, remaining,
                             first_content_timeout, *, tools=None, tool_choice=None):
        fragments = []
        reasoning_parts = []
        attempt_meta: dict = {}
        started = time.monotonic()
        last_publish = last_push = float("-inf")
        dirty_draft: list[str | None] = [None]
        flush_signal = asyncio.Event()
        flush_stopped = False
        flusher_interrupted = False
        operation: asyncio.Task | None = None

        def live_snapshot():
            return {"id": message_id, "status": "generating", "content": "" if artifact else "".join(fragments),
                    "model": model, "attempt": attempt, "error": None, "stage": "generating",
                    "reasoning": "".join(reasoning_parts) or None}

        def push_live(now):
            nonlocal last_push
            if now - last_push >= STREAM_LIVE_PUSH_SECONDS:
                _publish_live(message_id, live_snapshot())
                last_push = now

        async def _draft_flusher():
            nonlocal last_publish, flusher_interrupted
            while not flush_stopped:
                await flush_signal.wait()
                flush_signal.clear()
                if flush_stopped:
                    break
                wait_for = STREAM_POLL_SECONDS - (time.monotonic() - last_publish)
                if wait_for > 0:
                    try:
                        await asyncio.sleep(wait_for)
                    except asyncio.CancelledError:
                        break
                    if flush_stopped:
                        break
                snapshot = dirty_draft[0]
                if snapshot is None:
                    continue
                dirty_draft[0] = None
                try:
                    await save("generating", content=snapshot)
                    last_publish = time.monotonic()
                except InterruptedError:
                    flusher_interrupted = True
                    if operation is not None and not operation.done():
                        operation.cancel()
                    return
                except Exception:
                    logging.getLogger(__name__).warning("study draft flush skipped for message %s", message_id)

        async def partial(text):
            nonlocal last_publish, last_push
            fragments.append(text)
            if artifact:
                return
            now = time.monotonic()
            first_body = False
            if "first_visible_body_ms" not in call and text.strip():
                body = "".join(fragments)
                fence = _STREAM_BLOCK_FENCE.search(body)
                first_body = bool((body[:fence.start()] if fence else body).strip())
            if first_body:
                call["first_visible_body_ms"] = round((now - started) * 1000, 2)
                timing = trace["latency"]
                timing.setdefault("first_visible_body_ms", round((now - turn["submitted_at"]) * 1000, 2))
                timing.setdefault("body_release_stage", "stream")
                _publish_live(message_id, live_snapshot())
                last_push = now
                await save("generating", content="".join(fragments))
                last_publish = time.monotonic()
            else:
                push_live(now)
                if "first_visible_body_ms" in call:
                    dirty_draft[0] = "".join(fragments)
                    flush_signal.set()

        async def thinking(text):
            # Reasoning 只用于实时展示, 不落库、不进 trace, 进程重启后由数据库最终状态收敛。
            reasoning_parts.append(text)
            push_live(time.monotonic())

        call["provider_start_ms"] = round((started - turn["submitted_at"]) * 1000, 2)
        trace["latency"].setdefault("provider_start_ms", call["provider_start_ms"])
        prefix_key = f"cp:study:{turn['row'].workspace_id}:{turn['row'].id}"
        flusher_task = asyncio.create_task(_draft_flusher())
        operation = asyncio.create_task(
            adapter.complete(
                messages,
                cfg={**cfg, "output_limit": allowance, "report_usage": True},
                tools=tools,
                tool_choice=tool_choice,
                stream=True,
                on_content=partial,
                on_reasoning=thinking,
                timeout=remaining,
                total_timeout=remaining,
                first_content_timeout=first_content_timeout,
                billing_scope=BillingScope(turn["row"].workspace_id, f"study_message:{message_id}:attempt:{attempt}"),
                meta_sink=attempt_meta,
                prompt_cache_key=prefix_key,
            )
        )
        timed_out = False
        try:
            async with asyncio.timeout(remaining):
                while not operation.done():
                    done, _ = await asyncio.wait({operation}, timeout=1.0)
                    if not done:
                        async with SessionLocal() as checking:
                            active = await checking.scalar(select(StudyMessage.id).where(StudyMessage.id == message_id,
                                StudyMessage.status == "generating", StudyMessage.attempt == attempt,
                                StudyMessage.expires_at > func.now()))
                        if not active:
                            raise InterruptedError
                if flusher_interrupted:
                    raise InterruptedError
                result = operation.result()
        except asyncio.CancelledError:
            if flusher_interrupted:
                raise InterruptedError from None
            raise
        except BudgetPolicyError as exc:
            exc_meta = getattr(exc, "request_meta", None) or attempt_meta
            call.update(error=exc.code, billing_phase=exc.phase,
                        billing_call_id=exc.billing_call_id or exc_meta.get("billing_call_id"),
                        usage=getattr(exc, "usage", None), cost=None, cost_basis="unknown",
                        outcome="denied" if exc.phase == "admission" else "unknown")
            raise
        except TimeoutError:
            result = None
            timed_out = True
        finally:
            ended = time.monotonic()
            call["elapsed_ms"] = int((ended - started) * 1000)
            call["provider_end_ms"] = round((ended - turn["submitted_at"]) * 1000, 2)
            if not operation.done():
                operation.cancel()
                await asyncio.gather(operation, return_exceptions=True)
            flush_stopped = True
            flush_signal.set()
            flusher_task.cancel()
            await asyncio.gather(flusher_task, return_exceptions=True)
        if flusher_interrupted:
            raise InterruptedError
        if timed_out or result is None:
            # Adapter cancellation cleanup records cancellation; the outer deadline owns the reason.
            result = LLMCallResult(ok=False, error={"kind": "timeout"}, meta=attempt_meta)
        return result, fragments

    if selected_tools is not None:
        trace["visual_tools_schema_version"] = TOOL_SCHEMAS_VERSION
        trace["agent_tools_schema_version"] = AGENT_TOOLS_VERSION
    tools_enabled_for_call = selected_tools is not None

    def _record_call_telemetry(target_call: dict, res: LLMCallResult) -> None:
        res_meta = res.meta or {}
        target_call.update(
            cost=res_meta.get("cost_cny"),
            cost_basis=res_meta.get("cost_basis", "unknown"),
            billing_call_id=res_meta.get("billing_call_id"),
            usage=res.usage,
            reported_model=res_meta.get("reported_model"),
            first_reasoning_ms=res_meta.get("first_reasoning_ms"),
            first_token_ms=res_meta.get("first_content_ms"),
            first_nonwhitespace_content_ms=res_meta.get("first_nonwhitespace_content_ms"),
            cached_tokens=res_meta.get("cached_tokens", 0),
            cache_creation_tokens=res_meta.get("cache_creation_tokens", 0),
            cache_hit_rate=res_meta.get("cache_hit_rate"),
            cache_savings_cny=res_meta.get("cache_savings_cny"),
            cache_control_applied=bool(res_meta.get("cache_control_applied")),
            finish_reason=res.finish_reason,
            error_kind=(res.error or {}).get("kind") if isinstance(res.error, dict) else None,
        )
        calls_list = trace.get("calls") or []
        prompt_sum = sum(int(((c.get("usage") or {}).get("prompt_tokens")) or 0) for c in calls_list)
        cached_sum = sum(int(c.get("cached_tokens") or 0) for c in calls_list)
        savings_sum = round(sum(float(c.get("cache_savings_cny") or 0.0) for c in calls_list), 9)
        trace["prefix_cache"] = {
            "prompt_tokens": prompt_sum,
            "cached_tokens": cached_sum,
            "cache_hit_rate": round(cached_sum / prompt_sum, 4) if prompt_sum > 0 else None,
            "cache_savings_cny": savings_sum,
        }

    max_calls = 2 if mode == "auto" and (alternate or artifact) else 1
    trace.update(initial_tier=selected.tier, max_calls=max_calls)
    timing["routing_finished_ms"] = round((time.monotonic() - turn["submitted_at"]) * 1000, 2)
    repair_draft = None
    retry_kind = None
    tools_fallback_used = False
    context_shrink_used = False
    for index in range(max_calls):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        cfg = selected.config
        model = str(cfg["model"])[:200]
        missing = sorted(intent.specialties - selected.capabilities)
        adapter = AgentAdapter()
        call = dict(provider=cfg["provider"], requested_model=model, reported_model=None,
                    usage=None, cost=None, outcome="unknown", attempt=attempt, generation=index + 1,
                    escalation=int(bool(index) and selected.tier == "strong" and trace["initial_tier"] == "flash"),
                    elapsed_ms=None, error=None, tier=selected.tier,
                    retry_kind=retry_kind, output_limit=allowance, capability_gaps=missing)
        if "thinking" in cfg:
            call["thinking_mode"] = cfg["thinking"]
        trace.update(tier=selected.tier, capabilities=sorted(selected.capabilities), capability_gaps=missing)
        if missing and not index and mode == "auto":
            trace["reason"] += "；配置中缺少本轮偏好的专长，使用可用档位尝试"
        trace["calls"].append(call)
        await save("generating", model=model, content="")
        remaining = attempt_deadline(deadline - time.monotonic(), max_calls, settings)
        if remaining <= 0:
            raise TimeoutError
        first_content_timeout = min(float(settings.study_first_content_timeout_seconds), remaining)
        call_tools = selected_tools if tools_enabled_for_call else None
        result, fragments = await stream_attempt(
            adapter, cfg, model, messages, allowance, call, remaining,
            first_content_timeout,
            tools=call_tools,
            tool_choice="auto" if call_tools else None,
        )
        _record_call_telemetry(call, result)
        # If an upstream relay rejects OpenAI `tools` with HTTP 400/404/422 before emitting text,
        # preserve the failed call audit entry and fall back cleanly with a separate fb_call.
        if (
            not result.ok
            and call_tools is not None
            and not tools_fallback_used
            and "first_visible_body_ms" not in call
            and (result.error or {}).get("kind") == "http"
            and (result.error or {}).get("tools_rejected") is True
        ):
            call["error"] = (result.error or {}).get("kind", "http")
            call["http_status"] = (result.error or {}).get("status")
            call["outcome"] = "failed"
            tools_fallback_used = True
            tools_enabled_for_call = False
            selected_tools = None
            trace["visual_tools_fallback"] = "provider_rejected_tools"
            fb_messages, fb_allowance, _ = fit(selected, instruction, budget, use_tools=False)
            remaining_fb = attempt_deadline(deadline - time.monotonic(), max_calls, settings)
            if fb_allowance >= 128 and remaining_fb > 2.0:
                messages, allowance = fb_messages, fb_allowance
                call = dict(
                    provider=cfg["provider"], requested_model=model, reported_model=None,
                    usage=None, cost=None, outcome="unknown", attempt=attempt, generation=index + 1,
                    escalation=0, elapsed_ms=None, error=None, tier=selected.tier,
                    retry_kind="tools_fallback", output_limit=allowance, capability_gaps=missing,
                )
                if "thinking" in cfg:
                    call["thinking_mode"] = cfg["thinking"]
                trace["calls"].append(call)
                call_tools = None
                result, fragments = await stream_attempt(
                    adapter, cfg, model, messages, allowance, call, remaining_fb,
                    min(float(settings.study_first_content_timeout_seconds), remaining_fb),
                )
                _record_call_telemetry(call, result)
        # D6: If provider rejects prompt due to context length before streaming visible text,
        # refit once with aggressive material/turn trimming while preserving Pinned Facts.
        if (
            not result.ok
            and not context_shrink_used
            and "first_visible_body_ms" not in call
            and is_context_length_result(result)
        ):
            before_tokens = _messages_tokens(
                messages,
                tools=call_tools,
                provider=cfg.get("provider"),
                model=cfg.get("model"),
            )
            shrunk_target = max(192, int(before_tokens * 0.55))
            shrunk_msgs, shrunk_allow, shrunk_tools = fit(
                selected,
                instruction,
                budget,
                use_tools=tools_enabled_for_call,
                shrink_ratio=0.55,
                target_prompt_limit=shrunk_target,
            )
            remaining_shrink = attempt_deadline(deadline - time.monotonic(), max_calls, settings)
            if shrunk_allow >= 128 and remaining_shrink > 2.0:
                call["error"] = (result.error or {}).get("kind", "http")
                if "status" in (result.error or {}):
                    call["http_status"] = result.error["status"]
                call["outcome"] = "failed"
                context_shrink_used = True
                after_tokens = _messages_tokens(
                    shrunk_msgs,
                    tools=shrunk_tools,
                    provider=cfg.get("provider"),
                    model=cfg.get("model"),
                )
                trace["context_shrink_retry"] = {
                    "triggered": True,
                    "before_tokens": before_tokens,
                    "after_tokens": after_tokens,
                }
                messages, allowance, selected_tools = shrunk_msgs, shrunk_allow, shrunk_tools
                tools_enabled_for_call = selected_tools is not None
                call_tools = selected_tools if tools_enabled_for_call else None
                sh_call = dict(
                    provider=cfg["provider"],
                    requested_model=model,
                    reported_model=None,
                    usage=None,
                    cost=None,
                    outcome="unknown",
                    attempt=attempt,
                    generation=index + 1,
                    escalation=0,
                    elapsed_ms=None,
                    error=None,
                    tier=selected.tier,
                    retry_kind="context_shrink",
                    output_limit=allowance,
                    capability_gaps=missing,
                )
                if "thinking" in cfg:
                    sh_call["thinking_mode"] = cfg["thinking"]
                trace["calls"].append(sh_call)
                call = sh_call
                result, fragments = await stream_attempt(
                    adapter,
                    cfg,
                    model,
                    messages,
                    allowance,
                    call,
                    remaining_shrink,
                    min(float(settings.study_first_content_timeout_seconds), remaining_shrink),
                    tools=call_tools,
                    tool_choice="auto" if call_tools else None,
                )
                _record_call_telemetry(call, result)
        meta = result.meta or {}
        used = (result.usage or {}).get("completion_tokens")
        budget -= used if type(used) is int and used >= 0 else allowance
        has_tool_calls = bool(result.tool_calls)
        has_content = bool((result.content or "").strip())
        if result.ok and (has_content or has_tool_calls):
            tool_blocks: list[dict] = []
            proposal_blocks: list[dict] = []
            tool_warnings: list[str] = []
            raw_text = result.content or ""
            react_outcome = None

            if has_tool_calls and not text_only_request:
                raw_skill_ids = (turn["row"].context or {}).get("skill_ids") or []
                tool_ctx = AgentToolContext(
                    workspace_id=turn["row"].workspace_id,
                    session_id=turn["row"].id,
                    message_id=message_id,
                    project_id=turn.get("project_id"),
                    skill_ids=tuple(int(x) for x in raw_skill_ids if isinstance(x, int) and not isinstance(x, bool)),
                )

                async def _react_llm_caller(react_messages, react_tools, react_tool_choice, round_no):
                    nonlocal budget
                    rem_follow = deadline - time.monotonic()
                    if budget < 128 or rem_follow < 3.0:
                        return LLMCallResult(ok=False, error={"kind": "budget_or_deadline_exhausted"})
                    fu_prompt_tokens = _messages_tokens(
                        react_messages,
                        tools=react_tools,
                        provider=cfg.get("provider"),
                        model=cfg.get("model"),
                    )
                    fu_available = selected.context - fu_prompt_tokens - 64
                    fu_output = min(allowance, budget, fu_available, selected.output_tokens)
                    if fu_output < 128:
                        return LLMCallResult(ok=False, error={"kind": "context_budget_exhausted"})
                    fu_call = dict(
                        provider=cfg["provider"], requested_model=model, reported_model=None,
                        usage=None, cost=None, outcome="unknown", attempt=attempt, generation=index + 1,
                        escalation=0, elapsed_ms=None, error=None, tier=selected.tier,
                        retry_kind="tool_followup" if round_no == 1 else f"react_round_{round_no + 1}",
                        output_limit=fu_output, capability_gaps=missing,
                    )
                    if "thinking" in cfg:
                        fu_call["thinking_mode"] = cfg["thinking"]
                    trace["calls"].append(fu_call)
                    fu_result, _fu_frags = await stream_attempt(
                        adapter, cfg, model, react_messages, fu_output, fu_call,
                        min(rem_follow, float(settings.study_attempt_timeout_seconds)),
                        min(float(settings.study_first_content_timeout_seconds), rem_follow),
                        tools=react_tools,
                        tool_choice=react_tool_choice if react_tools else None,
                    )
                    _record_call_telemetry(fu_call, fu_result)
                    if not fu_result.ok and is_context_length_result(fu_result) and (deadline - time.monotonic()) > 2.0:
                        fu_call["error"] = (fu_result.error or {}).get("kind", "http")
                        if "status" in (fu_result.error or {}):
                            fu_call["http_status"] = fu_result.error["status"]
                        fu_call["outcome"] = "failed"
                        shrunk_react = compact_react_messages_for_retry(react_messages)
                        sh_fu_tokens = _messages_tokens(
                            shrunk_react,
                            tools=react_tools,
                            provider=cfg.get("provider"),
                            model=cfg.get("model"),
                        )
                        sh_fu_output = min(allowance, budget, selected.context - sh_fu_tokens - 64, selected.output_tokens)
                        if sh_fu_output >= 128:
                            fu_call = dict(
                                provider=cfg["provider"], requested_model=model, reported_model=None,
                                usage=None, cost=None, outcome="unknown", attempt=attempt, generation=index + 1,
                                escalation=0, elapsed_ms=None, error=None, tier=selected.tier,
                                retry_kind="context_shrink",
                                output_limit=sh_fu_output, capability_gaps=missing,
                            )
                            if "thinking" in cfg:
                                fu_call["thinking_mode"] = cfg["thinking"]
                            trace["calls"].append(fu_call)
                            trace.setdefault("context_shrink_retry", {})["react_round"] = round_no
                            fu_result, _fu_frags = await stream_attempt(
                                adapter, cfg, model, shrunk_react, sh_fu_output, fu_call,
                                min(deadline - time.monotonic(), float(settings.study_attempt_timeout_seconds)),
                                min(float(settings.study_first_content_timeout_seconds), deadline - time.monotonic()),
                                tools=react_tools,
                                tool_choice=react_tool_choice if react_tools else None,
                            )
                            _record_call_telemetry(fu_call, fu_result)
                            fu_output = sh_fu_output
                    fu_used = (fu_result.usage or {}).get("completion_tokens")
                    budget -= fu_used if type(fu_used) is int and fu_used >= 0 else fu_output
                    if fu_result.ok and (bool((fu_result.content or "").strip()) or bool(fu_result.tool_calls)):
                        fu_call["outcome"] = "completed"
                    else:
                        fu_err = fu_result.error or {"kind": "followup_empty"}
                        fu_call["error"] = fu_err.get("kind", "followup_empty")
                        if "status" in fu_err:
                            fu_call["http_status"] = fu_err["status"]
                        fu_call["outcome"] = "failed"
                    return fu_result

                react_outcome = await run_bounded_react_loop(
                    initial_result=result,
                    base_messages=messages,
                    tools=call_tools,
                    llm_caller=_react_llm_caller,
                    session_factory=SessionLocal,
                    ctx=tool_ctx,
                    sources=sources,
                    allow_visual_tools=not text_only_request,
                    budget=BoundedReActBudget(
                        max_rounds=5,
                        max_tool_calls=12,
                        max_total_tokens=max(8_000, min(32_000, selected.context)),
                        per_tool_timeout_seconds=8.0,
                        min_remaining_wall_seconds=3.0,
                    ),
                    wall_deadline=deadline,
                )
                tool_blocks = react_outcome.visual_blocks
                proposal_blocks = react_outcome.proposal_blocks
                tool_warnings = react_outcome.visual_warnings
                raw_text = react_outcome.final_text
                trace["agent_react"] = {
                    "rounds_used": react_outcome.rounds_used,
                    "tool_calls_executed": react_outcome.tool_calls_executed,
                    "total_tokens_used": react_outcome.total_tokens_used,
                    "stop_reason": react_outcome.stop_reason,
                    "steps": [
                        {
                            "round": s.round_no,
                            "tool": s.tool_name,
                            "side_effect_level": s.side_effect_level,
                            "status": s.status,
                            "elapsed_ms": s.elapsed_ms,
                            "truncated": s.truncated,
                            "error_code": s.error_code,
                        }
                        for s in react_outcome.steps
                    ],
                }

            if tool_warnings:
                trace["visual_tool_warnings"] = tool_warnings
                logging.getLogger(__name__).warning(
                    "visual teaching tool validation warnings for message %s: %s", message_id, tool_warnings
                )

            content, fence_blocks = extract_blocks(raw_text, sources)
            blocks = [*tool_blocks, *fence_blocks][:MAX_VISUAL_BLOCKS]
            for pos, block in enumerate(blocks):
                block["id"] = f"b{pos + 1}"
            if text_only_request:
                blocks = []
            if blocks:
                trace["visual_tools"] = [b.get("tool") or b.get("type") for b in blocks]
            if proposal_blocks:
                trace["proposal_tools"] = [b.get("tool_name") or b.get("type") for b in proposal_blocks]
            if not content.strip() and (blocks or proposal_blocks):
                summary_src = [*blocks, *proposal_blocks]
                content = "\n\n".join(
                    f"**{b['title']}**：{b['summary']}" for b in summary_src[:3] if b.get("title") and b.get("summary")
                )
            can_retry = index == 0 and max_calls == 2 and budget >= 256 and deadline - time.monotonic() >= 5
            react_failed = (
                react_outcome is not None
                and react_outcome.tool_calls_executed > 0
                and react_outcome.stop_reason in ("llm_error", "wall_time_exhausted")
                and not raw_text.strip()
            )
            if react_failed or (not content.strip() and not blocks and not proposal_blocks):
                # Propagate genuine ReAct synthesis failure (timeout/HTTP) for alternate failover
                call["outcome"] = "failed"
                if react_outcome is not None and not react_outcome.final_result.ok:
                    result = react_outcome.final_result
                    meta = result.meta or meta
                elif react_outcome is not None and react_outcome.stop_reason == "wall_time_exhausted":
                    result = LLMCallResult(ok=False, error={"kind": "timeout"}, meta=meta)
                else:
                    result = LLMCallResult(ok=False, error={"kind": "invalid_response"}, meta=meta)
            else:
                call["outcome"] = "completed"
                if proactive_diagram and not any(block['type'] == 'diagram' for block in blocks):
                    fallback = teaching_diagram_fallback(question, language)
                    if fallback:
                        fallback['id'] = f'b{min(len(blocks), MAX_VISUAL_BLOCKS - 1) + 1}'
                        blocks = [*blocks[: MAX_VISUAL_BLOCKS - 1], fallback]
                        trace['diagram_result'] = 'teaching_fallback'
                    else:
                        trace["diagram_result"] = "text_only"
                if artifact and not any(
                    block["type"] == artifact or (artifact == "demo" and block["type"] == "interactive_lab")
                    for block in blocks
                ):
                    call["error"] = "invalid_artifact"
                    repair_draft = content or raw_text
                    if can_retry:
                        repair = generation_message("study_chat.artifact_repair", language)
                        repair_instruction = f"{turn['instruction']}\n{repair}\n\n{output_language}"
                        next_messages, next_allowance, next_tools = fit(
                            selected, repair_instruction, budget, use_tools=tools_enabled_for_call
                        )
                        if next_allowance >= 256:
                            call["saved_output"] = repair_draft[:16000]
                            instruction, messages, allowance, selected_tools = (
                                repair_instruction, next_messages, next_allowance, next_tools
                            )
                            retry_kind = "artifact_repair"
                            trace["reason"] += "；首版教学产物未通过校验，尝试修复一次"
                            await save("repairing")
                            continue
                    trace["error_kind"] = "invalid_artifact"
                    await save("failed", status="failed", content=repair_draft,
                               error=localized_message("study.error.diagram"), expires_at=None)
                    return
                for block in blocks:
                    block["version_message_id"] = message_id
                    block["parent_message_id"] = coach.get("revision_of") or (prior.id if prior else None)
                coach["blocks"] = blocks
                if proposal_blocks:
                    coach["tool_proposals"] = proposal_blocks
                await save("completed", status="completed", content=content or raw_text,
                           error=None, expires_at=None)
                return
        can_retry = index == 0 and max_calls == 2 and budget >= 256 and deadline - time.monotonic() >= 5
        error = result.error or {"kind": "invalid_response"}
        call["error"] = error["kind"]
        if "status" in error:
            call["http_status"] = error["status"]
        if error["kind"] == "configuration" or (
            error["kind"] == "http" and 400 <= error["status"] < 500 and error["status"] != 408
        ):
            call["outcome"] = "failed"
        streamed_answer = "first_visible_body_ms" in call
        if streamed_answer:
            call["fallback_blocked"] = "answer_started"
        elif can_retry and alternate and transient_failure(error, meta.get("stream_error")):
            next_messages, next_allowance, next_tools = fit(
                alternate, instruction, budget, use_tools=tools_enabled_for_call
            )
            if next_allowance >= 256:
                selected, messages, allowance, selected_tools = alternate, next_messages, next_allowance, next_tools
                tools_enabled_for_call = selected_tools is not None
                retry_kind = "transport_failover"
                trace["reason"] += "；首档未完成回复，切换到另一可用档位"
                await save("escalating")
                continue
        trace["error_kind"] = call["error"]
        err_code, err_ctx, err_retry = classify_llm_error(
            error,
            cfg=cfg,
            upstream_error=getattr(result, "upstream_error", None),
            stream_error=meta.get("stream_error"),
        )
        err_obj = build_error_object(
            err_code,
            lang=language,
            context=err_ctx,
            retry_after=err_retry,
            request_id=current_correlation_id(),
        )
        turn["coach"]["error_detail"] = err_obj
        await save("failed", status="failed", content=repair_draft or ("".join(fragments) if streamed_answer else ""),
                   error=err_obj["message"], expires_at=None)
        return


async def _keep_generation_lease(message_id: int, attempt: int, stop_at: float):
    """Renew only this attempt, including when the provider is quiet."""
    while (started := time.monotonic()) < stop_at:
        remaining = stop_at - started
        extension = timedelta(seconds=min(remaining, GENERATION_LEASE_SECONDS))
        try:
            async with asyncio.timeout(min(remaining, GENERATION_HEARTBEAT_SECONDS)):
                if not await publish(message_id, attempt, expires_at=func.statement_timestamp() + extension):
                    return
        except (SQLAlchemyError, TimeoutError) as exc:
            logging.getLogger(__name__).warning(
                "study lease renewal failed for message %s attempt %s (%s)", message_id, attempt, type(exc).__name__)
        await asyncio.sleep(max(0, started + GENERATION_HEARTBEAT_SECONDS - time.monotonic()))


async def generate_reply(
    message_id: int,
    attempt: int,
    *,
    submitted_at=None,
    accepted_at=None,
    correlation_id: str | None = None,
    trace_id: str | None = None,
):
    global _WAITING_GENERATIONS
    current_task = asyncio.current_task()
    if current_task is not None:
        _ACTIVE_GENERATIONS.add(current_task)
    try:
        async with SessionLocal() as session:
            reply = await session.scalar(select(StudyMessage).where(
                StudyMessage.id == message_id, StudyMessage.attempt == attempt,
                StudyMessage.status == "generating", StudyMessage.expires_at > func.clock_timestamp(),
            ))
        if reply is None:
            return
        saved_trace = (reply.coach or {}).get("trace") or {}
        resolved_corr = correlation_id or saved_trace.get("correlation_id") or current_correlation_id()
        resolved_trace = trace_id if trace_id is not None else (saved_trace.get("trace_id") or current_trace_id())
        with bind_correlation_context(resolved_corr, resolved_trace):
            slots = execution_slots()
            remaining = (reply.expires_at - datetime.now(timezone.utc)).total_seconds()
            try:
                settings = get_settings()
                if _WAITING_GENERATIONS >= settings.study_generation_global_limit:
                    raise TimeoutError
                _WAITING_GENERATIONS += 1
                try:
                    await asyncio.wait_for(slots.acquire(), min(settings.study_generation_wait_seconds, max(0, remaining)))
                finally:
                    _WAITING_GENERATIONS -= 1
            except (TimeoutError, asyncio.CancelledError) as exc:
                coach = {**reply.coach, "trace": dict((reply.coach or {}).get("trace") or {})}
                cancelled = isinstance(exc, asyncio.CancelledError)
                trace = coach["trace"]
                trace.update(stage="interrupted" if cancelled else "failed", error_kind="cancelled" if cancelled else "capacity")
                generation_event(trace, "cancelled" if cancelled else "failed", attempt)
                with suppress(Exception):
                    async with asyncio.timeout(2):
                        await publish(
                            message_id,
                            attempt,
                            coach=coach,
                            status="interrupted" if cancelled else "failed",
                            expires_at=None,
                            error=localized_message(
                                "study.error.interrupted" if cancelled else "study.error.failed",
                                coach.get("response_language", "zh-CN"),
                            ),
                        )
                if cancelled:
                    raise
                return
            try:
                await _execute_reply(message_id, attempt, submitted_at=submitted_at, accepted_at=accepted_at)
            finally:
                slots.release()
    finally:
        if current_task is not None:
            _ACTIVE_GENERATIONS.discard(current_task)


async def _persist_study_chat_otel_trace(
    turn: dict | None,
    trace: dict,
    *,
    status: str,
) -> None:
    """Persist an OpenTelemetry GenAI hierarchical Span Tree for a finished study_chat turn."""
    if turn is None or trace.get("trace_db_id"):
        return
    row = turn.get("row")
    message_id = turn.get("message_id")
    if row is None or message_id is None:
        return

    from sqlalchemy import text as sql_text

    from app.models import DecisionRecord, TraceSpan
    from app.services.tracing import (
        add_span,
        build_span_tree,
        finish_trace,
        serialize_span_node,
        start_trace,
    )

    try:
        async with SessionLocal() as otel_session:
            await otel_session.execute(sql_text("SET LOCAL lock_timeout = '1s'"))
            latency = trace.get("latency") or {}
            calls = [c for c in (trace.get("calls") or []) if isinstance(c, dict)]
            total_ms = max(
                1,
                int(
                    round(
                        float(
                            latency.get("finalizing_ms")
                            or sum(float(c.get("elapsed_ms") or 0) for c in calls)
                            or 1
                        )
                    )
                ),
            )
            total_cost = round(sum(float(c.get("cost") or 0.0) for c in calls), 9)
            trace_status = "SUCCESS" if status == "completed" else "FAILED"
            title_q = str(turn.get("question") or "").strip().replace("\n", " ")[:48]
            otel_trace = await start_trace(
                otel_session,
                row.workspace_id,
                "study_chat",
                f"AI 教练：{title_q or f'#{message_id}'}",
                trigger="study_chat",
                trigger_ref=f"session:{row.id}:msg:{message_id}",
            )
            base_dt = otel_trace.started_at or datetime.now(timezone.utc)
            emitted: list[TraceSpan] = []

            root_span = add_span(
                otel_session,
                otel_trace,
                "turn.study_chat",
                duration_ms=total_ms,
                cost_cny=total_cost,
                span_kind="SERVER",
                status=TraceSpan.STATUS_OK if status == "completed" else TraceSpan.STATUS_ERROR,
                started_at=base_dt,
                ended_at=base_dt + timedelta(milliseconds=total_ms),
                detail={
                    "session_id": row.id,
                    "message_id": message_id,
                    "attempt": turn.get("attempt"),
                    "action": turn.get("action"),
                    "mode": (turn.get("coach") or {}).get("mode"),
                    "error_kind": trace.get("error_kind"),
                },
            )
            emitted.append(root_span)

            cursor_ms = 0
            hr = trace.get("hybrid_router")
            if isinstance(hr, dict):
                router_ms = max(0, int(round(float(latency.get("hybrid_router_ms") or 0))))
                r_start = base_dt + timedelta(milliseconds=cursor_ms)
                r_span = add_span(
                    otel_session,
                    otel_trace,
                    "router.hybrid",
                    duration_ms=router_ms,
                    span_kind="ROUTER",
                    parent_span_id=root_span.otel_span_id,
                    status=TraceSpan.STATUS_OK,
                    started_at=r_start,
                    ended_at=r_start + timedelta(milliseconds=router_ms),
                    detail={
                        "tier": hr.get("tier_used"),
                        "role": hr.get("role"),
                        "action": hr.get("action"),
                        "confidence": hr.get("confidence"),
                        "matched_rule_id": hr.get("matched_rule_id"),
                        "decision_record_id": hr.get("decision_record_id"),
                    },
                )
                emitted.append(r_span)
                cursor_ms += router_ms
                dec_id = hr.get("decision_record_id")
                if isinstance(dec_id, int):
                    await otel_session.execute(
                        update(DecisionRecord)
                        .where(DecisionRecord.id == dec_id, DecisionRecord.workspace_id == row.workspace_id)
                        .values(trace_id=otel_trace.id)
                    )

            gather_ms = int(round(float(latency.get("gather_sources_ms") or 0)))
            branches = trace.get("gather_branches") if isinstance(trace.get("gather_branches"), dict) else {}
            if gather_ms > 0 or branches:
                sources = turn.get("sources") or []
                rag_start = base_dt + timedelta(milliseconds=cursor_ms)
                rag_span = add_span(
                    otel_session,
                    otel_trace,
                    "rag.parallel_gather",
                    duration_ms=max(1, gather_ms),
                    span_kind="RETRIEVAL",
                    parent_span_id=root_span.otel_span_id,
                    status=TraceSpan.STATUS_OK,
                    started_at=rag_start,
                    ended_at=rag_start + timedelta(milliseconds=max(1, gather_ms)),
                    detail={
                        "gather_mode": trace.get("gather_mode", "single"),
                        "source_count": len(sources),
                        "chunk_ids": [f"src:{s.get('kind')}:{s.get('id')}" for s in sources if s.get("id") is not None][:32],
                    },
                )
                emitted.append(rag_span)
                branch_names = {
                    "memory": "rag.memory_context",
                    "project": "rag.project_evidence",
                    "jd": "rag.jd_query",
                }
                for b_key, b_ms in branches.items():
                    b_dur = max(0, int(round(float(b_ms or 0))))
                    emitted.append(
                        add_span(
                            otel_session,
                            otel_trace,
                            branch_names.get(b_key, f"rag.{b_key}"),
                            duration_ms=b_dur,
                            span_kind="RETRIEVAL",
                            parent_span_id=rag_span.otel_span_id,
                            status=TraceSpan.STATUS_OK,
                            started_at=rag_start,
                            ended_at=rag_start + timedelta(milliseconds=b_dur),
                            detail={"branch": b_key},
                        )
                    )
                cursor_ms += max(1, gather_ms)

            ctx_tel = trace.get("context_memory") or {}
            if isinstance(ctx_tel, dict) and ctx_tel.get("epoch_compacted"):
                c_usage = ctx_tel.get("compaction_usage") or {}
                emitted.append(
                    add_span(
                        otel_session,
                        otel_trace,
                        "context.rolling_summary",
                        duration_ms=0,
                        span_kind="INTERNAL",
                        parent_span_id=root_span.otel_span_id,
                        status=TraceSpan.STATUS_OK,
                        started_at=base_dt + timedelta(milliseconds=cursor_ms),
                        ended_at=base_dt + timedelta(milliseconds=cursor_ms),
                        detail={
                            "compaction_mode": ctx_tel.get("compaction_mode"),
                            "newly_compacted_turns": ctx_tel.get("newly_compacted_turns"),
                            "covered_until_message_id": ctx_tel.get("covered_until_message_id"),
                            "prompt_tokens": c_usage.get("prompt_tokens"),
                            "completion_tokens": c_usage.get("completion_tokens"),
                        },
                    )
                )

            round_parent_spans: dict[int, str] = {}
            react_steps = ((trace.get("agent_react") or {}).get("steps")) or []
            steps_by_round: dict[int, list[dict]] = {}
            for st in react_steps:
                if isinstance(st, dict):
                    steps_by_round.setdefault(int(st.get("round") or 1), []).append(st)

            primary_round = 1
            active_round = primary_round
            for call_idx, c in enumerate(calls):
                c_dur = max(1, int(round(float(c.get("elapsed_ms") or 1))))
                c_start = base_dt + timedelta(milliseconds=cursor_ms)
                rk = c.get("retry_kind")
                outcome = c.get("outcome")
                is_healed_retry = (
                    rk in ("tools_fallback", "context_shrink", "artifact_repair", "transport_failover")
                    and outcome == "completed"
                )
                is_err = outcome in ("failed", "denied") or bool(c.get("error"))
                span_status = (
                    TraceSpan.STATUS_HEALED
                    if is_healed_retry
                    else (TraceSpan.STATUS_ERROR if is_err else TraceSpan.STATUS_OK)
                )
                if rk == "tool_followup":
                    active_round = 2
                elif isinstance(rk, str) and rk.startswith("react_round_"):
                    try:
                        active_round = int(rk.rsplit("_", 1)[-1])
                    except ValueError:
                        active_round = len(round_parent_spans) + 1
                elif rk in (None, "tools_fallback", "transport_failover"):
                    active_round = primary_round
                round_num = active_round
                label = f"gen_ai.chat · {rk}" if rk else (f"gen_ai.chat · Round {call_idx + 1}" if len(calls) > 1 else "gen_ai.chat")
                usage = c.get("usage") if isinstance(c.get("usage"), dict) else {}
                c_span = add_span(
                    otel_session,
                    otel_trace,
                    label,
                    duration_ms=c_dur,
                    cost_cny=float(c.get("cost") or 0.0),
                    span_kind="LLM",
                    parent_span_id=root_span.otel_span_id,
                    status=span_status,
                    started_at=c_start,
                    ended_at=c_start + timedelta(milliseconds=c_dur),
                    detail={
                        "provider": c.get("provider"),
                        "model": c.get("reported_model") or c.get("requested_model"),
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"),
                        "total_tokens": usage.get("total_tokens"),
                        "cached_tokens": c.get("cached_tokens"),
                        "cache_savings_cny": c.get("cache_savings_cny"),
                        "finish_reason": c.get("finish_reason"),
                        "retry_kind": rk,
                        "self_healed": is_healed_retry,
                        "error_kind": c.get("error_kind") or c.get("error"),
                    },
                )
                emitted.append(c_span)
                if not is_err or rk in ("tool_followup", None, "context_shrink") or (isinstance(rk, str) and rk.startswith("react_round_")):
                    # Map ReAct steps from round `r` under the LLM call that produced those tool calls.
                    if round_num not in round_parent_spans or outcome == "completed" or rk == "tool_followup" or (isinstance(rk, str) and rk.startswith("react_round_")):
                        round_parent_spans[round_num] = c_span.otel_span_id
                cursor_ms += c_dur

                # Emit tool calls executed right after round `round_num`
                tool_round_idx = round_num
                if not is_err and tool_round_idx in steps_by_round:
                    for st in steps_by_round.pop(tool_round_idx):
                        t_dur = max(0, int(round(float(st.get("elapsed_ms") or 0))))
                        t_start = base_dt + timedelta(milliseconds=cursor_ms)
                        t_name = str(st.get("tool") or "unknown")
                        t_ok = st.get("status") != "error"
                        emitted.append(
                            add_span(
                                otel_session,
                                otel_trace,
                                f"tool.{t_name}",
                                duration_ms=t_dur,
                                span_kind="TOOL",
                                parent_span_id=c_span.otel_span_id,
                                status=TraceSpan.STATUS_OK if t_ok else TraceSpan.STATUS_ERROR,
                                started_at=t_start,
                                ended_at=t_start + timedelta(milliseconds=t_dur),
                                detail={
                                    "tool_name": t_name,
                                    "tool_status": st.get("status"),
                                    "side_effect_level": st.get("side_effect_level"),
                                    "round": st.get("round"),
                                    "truncated": st.get("truncated"),
                                    "error_code": st.get("error_code"),
                                },
                            )
                        )
                        cursor_ms += t_dur

            for leftover_steps in steps_by_round.values():
                for st in leftover_steps:
                    t_dur = max(0, int(round(float(st.get("elapsed_ms") or 0))))
                    t_name = str(st.get("tool") or "unknown")
                    t_parent = round_parent_spans.get(int(st.get("round") or 1), root_span.otel_span_id)
                    emitted.append(
                        add_span(
                            otel_session,
                            otel_trace,
                            f"tool.{t_name}",
                            duration_ms=t_dur,
                            span_kind="TOOL",
                            parent_span_id=t_parent,
                            status=TraceSpan.STATUS_ERROR if st.get("status") == "error" else TraceSpan.STATUS_OK,
                            started_at=base_dt + timedelta(milliseconds=cursor_ms),
                            ended_at=base_dt + timedelta(milliseconds=cursor_ms + t_dur),
                            detail={
                                "tool_name": t_name,
                                "tool_status": st.get("status"),
                                "round": st.get("round"),
                                "error_code": st.get("error_code"),
                            },
                        )
                    )

            await finish_trace(
                otel_session,
                otel_trace,
                status=trace_status,
                duration_ms=total_ms,
                cost_cny=total_cost,
                fail_reason=trace.get("error_kind"),
            )
            await otel_session.commit()

            trace["trace_db_id"] = otel_trace.id
            trace["trace_short_code"] = otel_trace.short_code
            trace["otel_trace_id"] = otel_trace.otel_trace_id
            trace["spans"] = build_span_tree(
                [
                    serialize_span_node(
                        sp,
                        trace_started_at=otel_trace.started_at,
                        fallback_trace_id=otel_trace.otel_trace_id,
                    )
                    for sp in emitted
                ]
            )
    except Exception as exc:
        logging.getLogger(__name__).warning("study_chat otel trace persistence skipped (%s)", type(exc).__name__)


async def _execute_reply(message_id: int, attempt: int, *, submitted_at=None, accepted_at=None):
    worker_started_at = time.monotonic()
    submitted_at = worker_started_at if submitted_at is None else submitted_at

    def since_submit(now):
        return round((now - submitted_at) * 1000, 2)

    settings = get_settings()
    timeout = max(1, min(settings.study_timeout_seconds, MAX_STUDY_TIMEOUT_SECONDS))
    deadline = time.monotonic() + timeout
    timing = {"origin": "message_request" if accepted_at is not None else "worker_start",
              "worker_start_ms": since_submit(worker_started_at)}
    if accepted_at is not None:
        timing["accepted_ms"] = since_submit(accepted_at)
    trace = {"stage": "starting", "calls": [], "error_kind": None, "latency": timing}
    coach = {"trace": trace}
    channel = None
    turn_holder: dict[str, dict | None] = {"turn": None}

    async def save(stage, **values):
        trace["stage"] = stage
        if values.get("status") in {"completed", "failed", "interrupted"}:
            generation_event(trace, "cancelled" if values["status"] == "interrupted" else values["status"], attempt)
            timing["finalizing_ms"] = since_submit(time.monotonic())
            if (values.get("content") or "").strip() and "first_visible_body_ms" not in timing:
                timing["first_visible_body_ms"] = timing["finalizing_ms"]
                timing["body_release_stage"] = "terminal"
            if values.get("status") in {"completed", "failed"}:
                await _persist_study_chat_otel_trace(turn_holder["turn"], trace, status=values["status"])
        if not await publish(message_id, attempt, coach=coach, **values):
            raise InterruptedError

    async def fail(kind, message, error_detail=None):
        trace["error_kind"] = kind
        if error_detail is not None:
            coach["error_detail"] = error_detail
        await save("failed", status="failed", error=message, expires_at=None)

    heartbeat = asyncio.create_task(_keep_generation_lease(message_id, attempt, deadline + GENERATION_LEASE_SECONDS))
    try:
        async with SessionLocal() as session:
            turn = await _load_turn(session, message_id, attempt, coach, trace)
            if turn is None:
                return
            turn_holder["turn"] = turn
            generation_event(trace, "running", attempt)
            await save("starting")
            channel = _STREAMS.setdefault(message_id, _StreamChannel())
            if channel.worker_attempt is None or attempt >= channel.worker_attempt:
                channel.worker_attempt = attempt
            turn["submitted_at"] = submitted_at
            language = saved_language(coach.get("response_language"))
            with using_language(language):
                await _resolve_turn_hybrid_routing(turn, trace, settings)
                await _gather_sources(session, turn, timeout, save)
                if not coach.get("workflow") and len(turn["history"]) > 1:
                    raw_turns = [
                        {"id": m.id, "speaker": m.role, "text": m.content}
                        for m in reversed(turn["history"])
                    ]
                    if len(raw_turns) >= 12:
                        try:
                            summary_cfg = await get_llm_config()
                        except Exception:
                            summary_cfg = None
                        scope_billing = BillingScope(
                            turn["row"].workspace_id,
                            f"study_chat:summary:{turn['row'].id}:{message_id}",
                        )
                    else:
                        summary_cfg = None
                        scope_billing = None
                    c2_facts, c2_summary, c2_meta = await compact_session_memory_epoch(
                        raw_turns,
                        context=turn["row"].context or {},
                        adapter=AgentAdapter() if summary_cfg else None,
                        llm_config=summary_cfg,
                        billing_scope=scope_billing,
                    )
                    ctx_mut = dict(turn["row"].context or {})
                    if c2_facts:
                        ctx_mut["pinned_facts"] = c2_facts
                    if c2_summary is not None:
                        ctx_mut["rolling_summary"] = c2_summary
                    turn["row"].context = ctx_mut
                    trace["context_memory"] = c2_meta
                    if c2_meta.get("facts_updated") or c2_meta.get("epoch_compacted"):
                        turn["c2_context_updates"] = (c2_facts, c2_summary)
                _compose_request(turn, trace, language)
            if turn.get("project_conditional_state") is not None or turn.get("c2_context_updates") is not None:
                try:
                    from sqlalchemy import text as sql_text

                    async with SessionLocal() as proj_session:
                        await proj_session.execute(sql_text("SET LOCAL lock_timeout = '1s'"))
                        ctx_expr = func.coalesce(StudySession.context, literal({}, type_=JSONB))
                        if turn.get("project_conditional_state") is not None:
                            ctx_expr = func.jsonb_set(
                                ctx_expr,
                                array(["project_subagent_state"]),
                                literal(turn["project_conditional_state"], type_=JSONB),
                                True,
                            )
                        c2_upd = turn.get("c2_context_updates")
                        if c2_upd is not None:
                            c2_facts, c2_summary = c2_upd
                            if c2_facts:
                                ctx_expr = func.jsonb_set(
                                    ctx_expr,
                                    array(["pinned_facts"]),
                                    literal(c2_facts, type_=JSONB),
                                    True,
                                )
                            if c2_summary is not None:
                                ctx_expr = func.jsonb_set(
                                    ctx_expr,
                                    array(["rolling_summary"]),
                                    literal(c2_summary, type_=JSONB),
                                    True,
                                )
                        await proj_session.execute(
                            update(StudySession)
                            .where(StudySession.id == turn["row"].id)
                            .values(context=ctx_expr)
                        )
                        await proj_session.commit()
                except Exception as proj_exc:
                    logging.getLogger(__name__).warning(
                        "session context metadata persistence skipped (%s)", type(proj_exc).__name__
                    )
            timing["context_ready_ms"] = since_submit(time.monotonic())
            timing["routing_started_ms"] = timing["context_ready_ms"]
            await save("routing", sources=turn["sources"])
        with using_language(language):
            await _generate(turn, settings, deadline, trace, save, fail, language)
        if trace.get("stage") == "completed" and not coach.get("workflow"):
            try:
                from app.services.memory_context import extract_and_persist_turn_memories

                user_msg = turn["history"][0]
                async with SessionLocal() as mem_session:
                    created_memories = await extract_and_persist_turn_memories(
                        mem_session,
                        workspace_id=turn["row"].workspace_id,
                        session_id=turn["row"].id,
                        user_message_id=user_msg.id,
                        user_text=user_msg.content,
                    )
                    if created_memories or mem_session.dirty:
                        await mem_session.commit()
            except Exception as mem_exc:
                logging.getLogger(__name__).warning(
                    "post-turn memory extraction skipped for message %s (%s)",
                    message_id,
                    type(mem_exc).__name__,
                )
    except InterruptedError:
        return
    except asyncio.CancelledError:
        trace["error_kind"] = "cancelled"
        with suppress(Exception):
            async with asyncio.timeout(2):
                await save("interrupted", status="interrupted", error=localized_message("study.error.interrupted", coach.get("response_language", "zh-CN")), expires_at=None)
        raise
    except OutboundPolicyError as exc:
        trace.update(error_kind="outbound_policy", policy_code=exc.code)
        if trace["calls"]:
            trace["calls"][-1].update(outcome="denied", error=exc.code)
        err_lang = saved_language(coach.get("response_language"))
        err_obj = build_error_object(
            getattr(exc, "reason_code", exc.code),
            lang=err_lang,
            request_id=current_correlation_id(),
        )
        await fail("outbound_policy", err_obj["message"], error_detail=err_obj)
    except BudgetPolicyError as exc:
        trace.update(error_kind="budget_policy", policy_code=exc.code, policy_phase=exc.phase, retry_after=exc.retry_after)
        if trace["calls"]:
            trace["calls"][-1].update(outcome="denied" if exc.phase == "admission" else "unknown", error=exc.code)
        err_lang = saved_language(coach.get("response_language"))
        err_obj = build_error_object(
            exc.code,
            lang=err_lang,
            context=getattr(exc, "error_context", {"phase": exc.phase}),
            retry_after=exc.retry_after,
            request_id=current_correlation_id(),
            status=exc.status_code,
        )
        await fail("budget_policy", err_obj["message"], error_detail=err_obj)
    except Exception as exc:
        logging.getLogger(__name__).warning("study generation %s failed during %s (%s)", message_id, trace["stage"], type(exc).__name__)
        trace["error_kind"] = "timeout" if isinstance(exc, TimeoutError) else "tool" if trace["stage"] == "retrieving" else "generation"
        if trace["stage"] == "routing" and "routing_started_ms" in timing:
            timing.setdefault("routing_finished_ms", since_submit(time.monotonic()))
        err_lang = saved_language(coach.get("response_language"))
        err_code = "LLM_TIMEOUT" if isinstance(exc, TimeoutError) else "INTERNAL_ERROR"
        err_obj = build_error_object(
            err_code,
            lang=err_lang,
            request_id=current_correlation_id(),
        )
        coach["error_detail"] = err_obj
        try:
            await save("failed", status="failed", error=err_obj["message"], expires_at=None)
        except InterruptedError:
            pass
    finally:
        heartbeat.cancel()
        if channel and channel.worker_attempt == attempt:
            channel.worker_attempt = None
            if channel.latest and channel.latest["attempt"] == attempt and channel.latest["status"] == "generating":
                channel.latest = None
                for listener in channel.listeners:
                    listener.set()
            _release_channel(message_id, channel)
        await asyncio.gather(heartbeat, return_exceptions=True)
        get_logger("careerpilot.study_chat").info(
            "study.reply.finished",
            message_id=message_id,
            attempt=attempt,
            stage=trace.get("stage"),
        )


def stream_snapshot(row):
    coach = row.coach or {}
    trace = coach.get("trace") or {}
    snap = {
        "id": row.id,
        "status": row.status,
        "content": row.content or "",
        "model": row.model,
        "attempt": row.attempt,
        "error": row.error,
        "stage": trace.get("stage") if row.status == "generating" else row.status,
        "reasoning": None,
    }
    if coach.get("error_detail"):
        snap["error_detail"] = coach["error_detail"]
    return snap


def notify_stream(row):
    _publish_live(row.id, stream_snapshot(row))


async def expire_message_if_stale(message_id):
    """Mirror expire_generations for a single message; returns True when it flipped."""
    async with SessionLocal() as session:
        result = await expire_generations(session, message_id=message_id)
        await session.commit()
        return bool(result.rowcount)


async def message_stream(message_id):
    """Coalesce live snapshots and periodically reconcile with the durable reply."""
    channel = _STREAMS.setdefault(message_id, _StreamChannel())
    ready = asyncio.Event()
    channel.listeners.add(ready)
    previous = None
    last_heartbeat = time.monotonic()
    next_poll = last_heartbeat
    durable = None
    try:
        while True:
            ready.clear()
            now = time.monotonic()
            latest = channel.latest
            if durable is None or now >= next_poll or (latest and latest["attempt"] > durable["attempt"]):
                async with SessionLocal() as session:
                    row, expired = (await session.execute(select(StudyMessage, StudyMessage.expires_at <= func.now())
                        .where(StudyMessage.id == message_id))).one_or_none() or (None, False)
                if row is None:
                    return
                if row.status == "generating" and expired:
                    await expire_message_if_stale(message_id)
                    continue
                durable = stream_snapshot(row)
                latest = channel.latest
                next_poll = time.monotonic() + STREAM_POLL_SECONDS

            snapshot = durable
            if latest and latest["attempt"] == durable["attempt"] and durable["status"] == "generating":
                snapshot = latest
            if snapshot != previous:
                yield "data: " + json.dumps(snapshot, ensure_ascii=False) + "\n\n"
                previous = snapshot
            if snapshot["status"] != "generating":
                return
            now = time.monotonic()
            if now - last_heartbeat >= STREAM_HEARTBEAT_SECONDS:
                yield ": keep-alive\n\n"
                last_heartbeat = now
            if not ready.is_set():
                try:
                    await asyncio.wait_for(ready.wait(), timeout=max(0, next_poll - time.monotonic()))
                except TimeoutError:
                    pass
    finally:
        channel.listeners.discard(ready)
        _release_channel(message_id, channel)
