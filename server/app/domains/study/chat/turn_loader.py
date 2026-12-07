"""伴学回合上下文加载、三级混合意图路由协同与四路并行证据收集（E4）。"""
from __future__ import annotations
from app.domains.study.chat.channels import teaching_action
import sys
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

from app.config import get_settings
from app.platform.i18n.core import message as localized_message
from app.models.jd import JdSource
from app.models.study_chat import StudyMessage, StudySession
from app.ai.llm.billing import BillingScope
from app.domains.study.chat.channels import PROJECT_EVIDENCE_TIMEOUT_SECONDS, branch_history, teaching_action
from app.domains.study.chat.nl_context_resolver import (
    fetch_inline_url_sources,
    match_project_by_natural_language,
    resolve_turn_skills,
)

def _pkg():
    return sys.modules[__package__]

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
    for key in ("library_retrieval", "rag_diagnostics", "document_parse", "workflow_semantic_eval", "memory_nli"):
        if key in previous_trace:
            trace[key] = previous_trace[key]
    coach["trace"] = trace
    row = await session.get(StudySession, reply.session_id)
    history = await branch_history(session, reply)
    question = history[0].content
    active_skill_ids, fast_skill_decision = resolve_turn_skills(coach, question)
    existing_grill = (row.context or {}).get("grill_state") if isinstance(row.context, dict) else None
    explicit_grill_invoked = "grill" in active_skill_ids
    from app.domains.study.grill_engine import advance_grill_session_state, is_grill_exit_request

    if (
        not explicit_grill_invoked
        and isinstance(existing_grill, dict)
        and existing_grill.get("active")
        and not any(s in ("mock", "exam") for s in active_skill_ids)
        and not coach.get("workflow")
        and not is_grill_exit_request(question)
    ):
        active_skill_ids = ["grill", *active_skill_ids]
        coach["active_skill"] = "grill"
        if not coach.get("active_skills"):
            coach["active_skills"] = list(active_skill_ids)
    if fast_skill_decision is not None:
        hybrid_decision = fast_skill_decision
        action = reply.action if reply.action != "explain" else fast_skill_decision.action
        effective_role = coach.get("agent_role") or fast_skill_decision.role
    else:
        from app.ai.harness.routing import align_decision_with_effective_turn, route_hybrid_intent

        hybrid_decision = await route_hybrid_intent(
            question,
            explicit_action=reply.action,
            selected_role=coach.get("agent_role"),
            workflow_active=bool(coach.get("workflow")),
        )
        action = teaching_action(reply.action, question)
        if action == "explain" and hybrid_decision.action != "explain" and not coach.get("workflow"):
            action = hybrid_decision.action
        from app.ai.harness.workflow import is_explicit_mode_exit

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
    prior = next((m for m in history[1:] if m.role == "assistant"), None)
    trace["hybrid_router"] = {
        "tier_used": hybrid_decision.tier_used,
        "route_mode": getattr(hybrid_decision, "route_mode", None),
        "cache_hit": bool(getattr(hybrid_decision, "cache_hit", False)),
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
        if not (
            s["kind"].startswith("project_")
            or s["kind"].startswith("exam_")
            or s["kind"] in ("scope_gap", "jd", "user_memory")
        )
    ]
    report_evidence = []
    scope = coach.get("workflow")
    if scope and scope["purpose"] == "mock_report":
        saved = (await session.scalars(select(StudyMessage).where(
            StudyMessage.session_id == row.id, StudyMessage.status == "completed",
            StudyMessage.coach["workflow"]["run_id"].as_string() == scope["run_id"]
        ).order_by(StudyMessage.id))).all()
        by_id = {message.id: message for message in saved}
        from app.domains.study.interview_workflow import normalize_workflow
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
    resolved_project_id = reply.project_id
    skip_repo_urls: set[str] = set()
    nl_bound_project_id: int | None = None
    nl_bound_project_name: str | None = None
    nl_ambiguous_projects: list[str] = []
    disable_nl_bind = bool(coach.get("disable_nl_project_bind"))
    if resolved_project_id is None and not disable_nl_bind:
        nl_res = await match_project_by_natural_language(session, row.workspace_id, question)
        skip_repo_urls = set(nl_res.repo_urls)
        if nl_res.project_id is not None:
            resolved_project_id = nl_res.project_id
            nl_bound_project_id = nl_res.project_id
            nl_bound_project_name = nl_res.project_name
            trace["nl_bound_project_id"] = nl_res.project_id
            trace["nl_bound_project_name"] = nl_res.project_name
            coach["nl_bound_project"] = {"id": nl_res.project_id, "name": nl_res.project_name}
        elif nl_res.ambiguous_names:
            nl_ambiguous_projects = list(nl_res.ambiguous_names)
            trace["nl_ambiguous_projects"] = nl_ambiguous_projects
    has_bound_project = resolved_project_id is not None
    if not has_bound_project and not disable_nl_bind and not nl_ambiguous_projects:
        from app.models.project import Project

        proj_rows = (
            await session.scalars(
                select(Project.id)
                .where(Project.workspace_id == row.workspace_id, Project.archived_at.is_(None))
                .limit(2)
            )
        ).all()
        has_bound_project = len(proj_rows) == 1
    exam_review = coach.get("exam_review") if isinstance(coach.get("exam_review"), dict) else None
    if not exam_review:
        ctx_exam_id = (row.context or {}).get("active_exam_id")
        if isinstance(ctx_exam_id, int) and ctx_exam_id > 0:
            exam_review = {
                "exam_id": ctx_exam_id,
                "order_no": (row.context or {}).get("active_question_order"),
                "review_mode": "direct",
                "rubric_criterion": None,
            }
    if not exam_review and re.search(r"复盘|考试|考卷|错题|成绩|得分|report|exam|review", question, re.I):
        from app.models import Exam

        linked_exam_id = await session.scalar(
            select(Exam.id)
            .where(
                Exam.workspace_id == row.workspace_id,
                Exam.status == Exam.STATUS_COMPLETED,
                Exam.interview_config["origin_session_id"].as_integer() == row.id,
            )
            .order_by(Exam.completed_at.desc(), Exam.id.desc())
            .limit(1)
        )
        if linked_exam_id is not None:
            exam_review = {
                "exam_id": int(linked_exam_id),
                "order_no": None,
                "review_mode": "direct",
                "rubric_criterion": None,
            }
    grill_state = None
    if explicit_grill_invoked or (isinstance(existing_grill, dict) and existing_grill.get("active")):
        proj_name = nl_bound_project_name
        proj_stack = ""
        if resolved_project_id is not None:
            try:
                from app.models.project import Project as _ProjModel

                prow = await session.get(_ProjModel, resolved_project_id)
                if prow is not None:
                    proj_name = prow.name
                    proj_stack = " ".join(
                        str(x)
                        for x in (
                            [prow.name, getattr(prow, "summary", "") or ""]
                            + list((getattr(prow, "meta", None) or {}).get("stack") or [])
                        )
                        if x
                    )
            except Exception:
                pass
        target_role_str = str((row.context or {}).get("target_role") or "")
        industry_str = str((row.context or {}).get("industry") or "")
        if not target_role_str:
            try:
                from app.models.workspace import Workspace as _WsModel

                ws_row = await session.get(_WsModel, row.workspace_id)
                ws_prof = getattr(ws_row, "profile", None) or {}
                if isinstance(ws_prof, dict):
                    target_role_str = str(ws_prof.get("target_role") or ws_prof.get("role") or "")
                    industry_str = industry_str or str(ws_prof.get("industry") or ws_prof.get("domain_key") or "")
            except Exception:
                pass
        grill_params = coach.get("skill_params")
        if isinstance(coach.get("skill_params_map"), dict) and isinstance(coach["skill_params_map"].get("grill"), dict):
            grill_params = coach["skill_params_map"]["grill"]
        grill_state = advance_grill_session_state(
            existing_grill,
            explicit_grill_invoked=explicit_grill_invoked,
            skill_params=grill_params,
            user_text=question,
            session_context=row.context if isinstance(row.context, dict) else {},
            project_id=resolved_project_id,
            project_name=proj_name,
            project_stack=proj_stack,
            target_role=target_role_str,
            industry=industry_str,
        )
        if grill_state and grill_state.get("active"):
            action = "interview"
            effective_role = "interviewer"
    return {"message_id": message_id, "attempt": attempt, "reply": reply, "row": row,
            "history": history, "question": question, "action": action, "prior": prior,
            "project_id": resolved_project_id, "has_bound_project": has_bound_project,
            "nl_bound_project_id": nl_bound_project_id, "nl_bound_project_name": nl_bound_project_name,
            "nl_ambiguous_projects": nl_ambiguous_projects,
            "skip_repo_urls": skip_repo_urls, "active_skills": active_skill_ids,
            "grill_state": grill_state,
            "exam_review": exam_review,
            "sources": sources, "coach": coach,
            "report_evidence": report_evidence, "hybrid_decision": hybrid_decision,
            "effective_agent_role": effective_role}


async def _resolve_turn_hybrid_routing(turn, trace, settings):
    """Run live Tier-2a Flash intent classification (when gray-zone) and persist DecisionRecord in an isolated session."""
    from app.ai.harness.routing import align_decision_with_effective_turn, record_routing_decision_isolated, route_hybrid_intent

    router_started = time.perf_counter()
    reply = turn["reply"]
    row = turn["row"]
    coach = turn["coach"]
    question = turn["question"]
    prior = turn["prior"]
    message_id = turn["message_id"]
    attempt = turn["attempt"]
    initial = turn["hybrid_decision"]

    has_library_lookup = any(
        isinstance(s, dict) and s.get("kind") == "library_summary"
        for s in (reply.sources or [])
    )
    if (
        not coach.get("workflow")
        and reply.action == "explain"
        and not has_library_lookup
        and initial.tier_used not in ("deterministic_rule", "explicit_skill")
    ):
        async def _load_flash_cfg():
            cfg = dict(await _pkg().get_llm_config() or {})
            if not (cfg.get("provider") and cfg.get("api_key") and cfg.get("base_url")):
                cfg = dict(await _pkg().AgentAdapter()._effective_for_workspace(row.workspace_id) or {})
            if settings.study_flash_model:
                cfg["model"] = settings.study_flash_model
            if settings.study_flash_thinking in ("disabled", "enabled"):
                cfg["thinking"] = settings.study_flash_thinking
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
        from app.ai.harness.workflow import is_explicit_mode_exit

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
        session_factory=_pkg().SessionLocal,
    )
    trace["hybrid_router"] = {
        "tier_used": initial.tier_used,
        "route_mode": getattr(initial, "route_mode", None),
        "cache_hit": bool(getattr(initial, "cache_hit", False)),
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
    async with _pkg().SessionLocal() as sub:
        yield sub


async def _gather_sources(session, turn, timeout, save):
    """Collect project code evidence, active memories, and optional JD concurrently using isolated sessions."""
    from app.ai.memory.long_term import build_layered_memory_context
    from app.domains.study.project_evidence import collect_project_evidence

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
        or bool(turn.get("nl_bound_project_id"))
        or (
            project_id
            and (
                action in ("mechanism", "diagram", "why", "interview")
                or any(s in ("grill", "project", "star", "sysdesign", "postmortem") for s in (turn.get("active_skills") or ()))
                or re.search(r"项目|代码|文件|调用链|project|source code|file|call chain", question, re.I)
            )
        )
    )
    need_project_fetch = bool(project_task and project_id)
    need_jd_fetch = action == "jd"
    exam_review = turn.get("exam_review") if isinstance(turn.get("exam_review"), dict) else None
    need_exam_fetch = bool(exam_review and isinstance(exam_review.get("exam_id"), int))
    concurrent_branches = 1 + int(need_project_fetch) + int(need_jd_fetch) + int(need_exam_fetch)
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
        from app.ai.memory import long_term as memory_context
        from app.ai.memory.long_term import budget_assembler as _ba

        async with _readonly_gather_session(session, force_independent=use_parallel) as sub:
            if memory_context.build_memory_context is not _ba.build_memory_context:
                recalled = await memory_context.build_memory_context(
                    sub,
                    row.workspace_id,
                    query=question,
                    project_id=project_id,
                    skill_ids=skill_ids,
                )
                recalled_list = list(recalled or [])
                ids = [int(r["id"]) for r in recalled_list if isinstance(r, dict) and r.get("id")]
                return {
                    "core_memories": [],
                    "core_tokens": 0,
                    "core_ids": [],
                    "recalled_excerpts": recalled_list,
                    "recalled_ids": ids,
                    "all_memory_ids": ids,
                }
            layered = await build_layered_memory_context(
                sub,
                row.workspace_id,
                query=question,
                project_id=project_id,
                skill_ids=skill_ids,
            )
            # Commit any legacy memory embedding backfill only when running in an independent session
            if sub is not session and sub.dirty:
                try:
                    await sub.commit()
                except Exception:
                    await sub.rollback()
            return layered

    async def _fetch_jd():
        async with _readonly_gather_session(session, force_independent=use_parallel) as sub:
            return await sub.scalar(
                select(JdSource)
                .where(JdSource.workspace_id == row.workspace_id)
                .order_by(JdSource.created_at.desc(), JdSource.id.desc())
                .limit(1)
            )

    async def _fetch_exam():
        from app.domains.study.exam_context import load_exam_review_sources

        async with _readonly_gather_session(session, force_independent=use_parallel) as sub:
            return await load_exam_review_sources(
                sub,
                row.workspace_id,
                int(exam_review["exam_id"]),
                order_no=exam_review.get("order_no"),
                rubric_criterion=exam_review.get("rubric_criterion"),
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
    if need_exam_fetch:
        tasks["exam"] = _timed_branch("exam", _fetch_exam())
    if "http://" in question.lower() or "https://" in question.lower():
        tasks["inline_urls"] = _timed_branch(
            "inline_urls",
            fetch_inline_url_sources(question, skip_repo_urls=turn.get("skip_repo_urls")),
        )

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
        from app.ai.harness.workflow import evaluate_project_subagent_signals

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
    memory_layered = results["memory"] or {}
    core_memories = memory_layered.get("core_memories") or []
    memory_excerpts = memory_layered.get("recalled_excerpts") or []
    if memory_layered.get("retrieval_meta"):
        turn["memory_retrieval_meta"] = memory_layered["retrieval_meta"]
    if core_memories:
        turn["core_memories"] = core_memories
    if memory_excerpts:
        sources.extend(memory_excerpts)
    all_mem_ids = memory_layered.get("all_memory_ids") or [m["id"] for m in memory_excerpts if m.get("id")]
    trace_obj = turn["coach"].setdefault("trace", {})
    trace_obj["memory_context"] = {
        "injected_count": len(core_memories) + len(memory_excerpts),
        "core_count": len(core_memories),
        "core_tokens": int(memory_layered.get("core_tokens") or 0),
        "core_ids": list(memory_layered.get("core_ids") or []),
        "recalled_ids": list(memory_layered.get("recalled_ids") or []),
        "memory_ids": all_mem_ids,
    }
    if need_jd_fetch:
        jd = results["jd"]
        if jd:
            sources.append({"kind": "jd", "id": jd.id, "label": jd.title, "text": jd.raw_text[:3500],
                            "date": jd.created_at.isoformat(), "provenance": "imported_jd"})
    if need_exam_fetch:
        exam_excerpts = results.get("exam") or []
        if exam_excerpts:
            sources.extend(exam_excerpts)
        trace_obj["exam_context"] = {
            "exam_id": exam_review.get("exam_id"),
            "order_no": exam_review.get("order_no"),
            "review_mode": exam_review.get("review_mode", "direct"),
            "injected_count": len(exam_excerpts),
        }
    if "inline_urls" in results and results["inline_urls"]:
        sources.extend(results["inline_urls"])
    gather_ms = round((time.perf_counter() - gather_started) * 1000, 2)
    trace_obj.setdefault("latency", {})["gather_sources_ms"] = gather_ms
    trace_obj["gather_mode"] = "parallel" if use_parallel else "single"
    trace_obj["gather_branches"] = branch_timings

