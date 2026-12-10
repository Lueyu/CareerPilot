"""伴学系统指令组装（视觉工具契约 + ReAct 协议 + 条件工作流指令）与尝试子时限计算。"""
from __future__ import annotations
from app.domains.study.chat.channels import render_conversation
import sys
import asyncio
import inspect
import json
import logging
import re
import time
from typing import Any
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB, array
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import MAX_STUDY_TIMEOUT_SECONDS, get_settings
from app.db import SessionLocal
from app.platform.i18n.generation import generation_message, saved_language
from app.platform.i18n.core import Locale, using_language
from app.platform.i18n.core import message as localized_message
from app.models.jd import JdSource
from app.models.study_chat import StudyMessage, StudySession
from app.ai.telemetry.http_middleware import bind_correlation_context, current_correlation_id, current_trace_id, get_logger
from app.platform.errors import build_error_object, classify_llm_error
from app.ai.memory.short_term import compact_react_messages_for_retry, compact_session_memory_epoch, extract_pinned_facts_from_turns, fit_c2_messages, load_pinned_facts, load_rolling_summary
from app.ai.llm.adapter import AgentAdapter, LLMCallResult, get_llm_config, is_context_length_result
from app.ai.harness.context.token_counter import DEFAULT_TOKEN_COUNTER
from app.platform.security.outbound import OutboundPolicyError
from app.ai.llm.billing import BillingScope, BudgetPolicyError
from app.domains.study.chat.capacity import generation_event, interrupted_coach
from app.domains.study.routing_policy import (
    POLICY_VERSION,
    STREAM_CAPABILITIES,
    transient_failure,
    tutoring_intent,
    tutoring_profiles,
)

from app.domains.study.chat.channels import teaching_action

def _pkg():
    return sys.modules[__package__]

def _compose_request(turn, trace, language: Locale):
    """Route the turn and build the model prompt; fills turn with the request pieces."""
    from app.domains.study.interview_workflow import ROLE_INSTRUCTIONS, normalize_workflow
    from app.domains.study.blocks import TEXT_ONLY, block_prompt, wants_teaching_diagram
    from app.domains.study.teaching_strategy import teaching_prompt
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
    core_memories = turn.get("core_memories") or []
    if core_memories:
        request_data["session_memory"] = core_memories
    from app.domains.study.chat.capacity import select_turn_tool_flags
    from app.ai.harness.tools import agent_tools_prompt, get_study_chat_native_tools

    hd = turn.get("hybrid_decision")
    clarification_active = bool(
        hd is not None
        and getattr(hd, "needs_clarification", False)
        and not coach.get("workflow")
        and action != "interview"
    )
    tool_flags = select_turn_tool_flags(turn, question)
    if clarification_active:
        tool_flags = {**tool_flags, "include_visual_tools": False}
    use_visual_tools = bool(
        tool_flags["include_visual_tools"]
        and not bool(coach.get("workflow"))
        and not TEXT_ONLY.search(question)
        and not clarification_active
    )
    bp_kwargs: dict[str, Any] = {
        "language": language,
        "include_visual_tools": use_visual_tools,
        "include_project_tools": tool_flags["include_project_tools"],
    }
    if "omit_fence_instructions" in inspect.signature(block_prompt).parameters:
        bp_kwargs["omit_fence_instructions"] = use_visual_tools
    raw_block_prompt = block_prompt(action, question, sources, **bp_kwargs)
    if use_visual_tools and action not in ("interview", "interview_question", "notes"):
        default_tools_guidance = agent_tools_prompt(
            language,
            include_project_tools=tool_flags["include_project_tools"],
        )
        aligned_tools_guidance = agent_tools_prompt(
            language,
            include_project_tools=tool_flags["include_project_tools"],
            include_project_discovery=tool_flags.get("include_project_discovery", True),
            include_exam_tools=tool_flags.get("include_exam_tools", True),
            include_proposal_tools=tool_flags.get("include_proposal_tools", True),
            include_import_tools=tool_flags.get("include_import_tools", True),
            include_folder_tools=tool_flags.get("include_folder_tools", False),
            include_v5_action_tools=tool_flags.get("include_v5_action_tools", True),
            include_memory_tools=tool_flags.get("include_memory_tools", True),
            include_plan_gap_tools=tool_flags.get("include_plan_gap_tools", True),
            include_niche_visual_tools=tool_flags.get("include_niche_visual_tools", True),
            include_project_import_tools=tool_flags.get("include_project_import_tools", False),
            include_web_search_tools=tool_flags.get("include_web_search_tools", False),
            include_config_tools=tool_flags.get("include_config_tools", False),
        )
        if default_tools_guidance in raw_block_prompt:
            raw_block_prompt = raw_block_prompt.replace(default_tools_guidance, aligned_tools_guidance, 1)
    instruction = "\n".join((
        teaching_prompt(action, language),
        generation_message("study_chat.context_contract", language),
        raw_block_prompt,
    ))
    turn_directives: dict[str, Any] = {}
    if isinstance(coach.get("secret_redacted"), dict):
        sec_info = coach["secret_redacted"]
        turn_directives["secret_redacted_notice"] = (
            "The user accidentally pasted a raw secret/token into chat; the server scrubbed it BEFORE saving "
            f"(kinds={sec_info.get('detected_kinds')}, suggested_card={sec_info.get('suggested_card_kind')}). "
            "Inform the user their raw key was automatically redacted for safety (and advise rotating if needed), "
            "and IMMEDIATELY call the appropriate config tool to open the inline masked secret form card."
        )
    if clarification_active:
        opts = " / ".join(getattr(hd, "clarification_options", ())[:3])
        # Keep volatile per-turn confidence floats out of messages[0] system prefix so KV-Cache stays hot.
        turn_directives["clarification_gate"] = (
            f"The user's request is ambiguous or underspecified (router confidence={hd.confidence}). "
            f"Ask ONE concise, polite clarifying question presenting 2-3 concrete options: [{opts}]. "
            f"Keep the clarification reply concise (3-5 sentences), offer 2-3 concrete options, "
            f"do NOT write multi-section essays, do NOT render visual cards or diagrams, "
            f"do NOT invoke write-proposal tools or assume an unstated target, "
            f"and do NOT reference unverified user memories or past confirmations as established facts."
        )
    agent_role = turn.get("effective_agent_role") or coach.get("agent_role")
    if agent_role in ROLE_INSTRUCTIONS:
        instruction += "\n" + ROLE_INSTRUCTIONS[agent_role]
        fence_rule = (
            "Reserve code fences for actual code only (never emit study-blocks JSON; use render_* visual tools instead)."
            if use_visual_tools
            else (
                "Reserve code fences for actual code only."
                if TEXT_ONLY.search(question)
                else "Reserve code fences for actual code and the explicitly requested study-blocks format."
            )
        )
        instruction += (
            "\nProvide a concise, high-signal written takeaway alongside any structured block without repeating the block's contents. "
            "Use Markdown paragraphs, headings or lists as needed. "
            "Put each table row on its own line, with matching columns. "
            f"Keep follow-up suggestions as prose or list items. {fence_rule}"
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
    proactive_diagram = wants_teaching_diagram(action, question) and not clarification_active
    if proactive_diagram:
        msg_key = "blocks.proactive_tools" if use_visual_tools else "blocks.proactive"
        turn_directives["proactive_diagram"] = localized_message(msg_key, language)
    import_staging = context.get("interview_import")
    if isinstance(import_staging, dict) and (import_staging.get("items") or []):
        staged_items = import_staging.get("items") or []
        active_idx = max(0, min(len(staged_items) - 1, int(import_staging.get("active_index", 0))))
        active_q = staged_items[active_idx]
        import_notes = [str(n) for n in (import_staging.get("interview_notes") or [])[:12] if str(n).strip()]
        just_imported = bool(import_staging.get("just_imported"))
        request_data["interview_import_staging"] = {
            "source_label": import_staging.get("source_label"),
            "parse_mode": import_staging.get("parse_mode"),
            "just_imported": just_imported,
            "interview_notes": import_notes,
            "total": len(staged_items),
            "active_question_number": active_idx + 1,
            "active_question": {
                "order_no": active_q.get("order_no", active_idx + 1),
                "title": active_q.get("title"),
                "skill_key": active_q.get("suggested_skill_key"),
                "is_duplicate": active_q.get("is_duplicate_of") is not None,
                "teach_status": active_q.get("teach_status"),
            },
            "checklist": [
                {
                    "n": it.get("order_no", i + 1),
                    "title": str(it.get("title") or "")[:120],
                    "status": it.get("teach_status", "pending"),
                    "duplicate": it.get("is_duplicate_of") is not None,
                    "selected": bool(it.get("selected_to_save")),
                }
                for i, it in enumerate(staged_items[:20])
            ],
        }
        if not import_staging.get("committed_at"):
            if just_imported:
                turn_directives["interview_import_coach"] = (
                    f"The user just imported an interview checklist ({len(staged_items)} questions) in this chat. "
                    "Present the numbered extracted questions 1..N cleanly (noting any duplicate items already in bank), "
                    "briefly summarize any extracted interview metadata/notes (`interview_import_staging.interview_notes`, `source_label`, `parse_mode`), "
                    "and ask the user how they want to proceed (e.g. `逐题精讲第 1 题` / `/grill 深度追问` / `模拟面试` / `勾选入库`). "
                    "Do NOT dump a full unsolicited lecture or answer for Question #1 before the user chooses how to proceed. "
                    "On subsequent turns, use `advance_import_question` when moving between questions or opening the bank commit card."
                )
            else:
                turn_directives["interview_import_coach"] = (
                    f"The user has an active extracted interview checklist ({len(staged_items)} questions) in this chat. "
                    f"Currently focused on Question #{active_idx + 1}: {active_q.get('title')!r}. "
                    "Walk through ONLY this single question in depth (never dump answers for all questions at once). "
                    "Autonomously invoke 0..3 visual teaching tools (`render_diagram`, `render_table`, `render_step_stepper`, "
                    "`render_interview_playbook`, `render_analogy_card`, `render_code_block`, `render_micro_check`, etc.) "
                    "when diagrams, comparisons, or answer skeletons deepen understanding. "
                    "If the user asks for the next question ('下一题') or a specific number ('讲第4题'), call "
                    "`advance_import_question` first so the persisted checklist updates. "
                    "When all questions are covered or the user asks to save/select questions into the bank, call "
                    "`advance_import_question(open_commit_card=True)` so they can check & commit right inside chat."
                )
    exam_review = turn.get("exam_review") if isinstance(turn.get("exam_review"), dict) else None
    if exam_review and exam_review.get("exam_id") and not coach.get("workflow"):
        rmode = str(exam_review.get("review_mode") or "direct")
        q_order = exam_review.get("order_no")
        rubric_focus = exam_review.get("rubric_criterion")
        focus_note = (
            f"Focused on Exam #{exam_review['exam_id']} Question #{q_order}"
            + (f" (specifically rubric criterion: {rubric_focus})" if rubric_focus else "")
            if q_order
            else f"Focused on full Exam #{exam_review['exam_id']} report summary"
        )
        if rmode == "socratic":
            mode_guide = (
                "Teaching mode = Socratic Guidance: Do NOT dump the full reference answer immediately. "
                "Pinpoint 1 specific gap from the frozen user_statement vs assessment evidence, ask 1-2 concrete guiding questions "
                "so the candidate discovers the missing mechanism themselves, and offer to reveal the full fix when ready."
            )
        elif rmode == "interviewer":
            mode_guide = (
                "Teaching mode = Interviewer Follow-up: Act as a rigorous technical interviewer probing the candidate's actual answer. "
                "Challenge edge cases, failure modes, and trade-offs directly linked to the missed rubric points, one question at a time."
            )
        else:
            mode_guide = (
                "Teaching mode = Direct Structured Mastery (4 steps): "
                "(1) Gap Diagnosis — quote concrete flaws/omissions comparing the candidate's frozen answer (user_statement) against the rubric evidence (assessment); "
                "(2) Deep Principle & Visual Fix — explain the underlying mechanism clearly (use render_code_block diff / render_diagram / render_analogy_card when helpful); "
                "(3) High-Score Interview Answer Skeleton; "
                "(4) End with 1 short 30-second verification follow-up question targeting the exact weak spot."
            )
        turn_directives["exam_review_directive"] = (
            f"{focus_note}. Frozen exam evidence is attached in sources (`exam_report`, `exam_question_stem`, "
            f"`exam_user_answer`, `exam_question_assessment`). Never claim you don't know which exam the user means; "
            f"never fabricate unrecorded answers; for code questions always respect `NOT_EXECUTED` static review boundaries. "
            f"{mode_guide}"
        )
    active_skills_list: list[str] = [
        str(s).strip().lstrip("/").lower()
        for s in (coach.get("active_skills") or [])
        if isinstance(s, str) and s.strip()
    ]
    if coach.get("active_skill"):
        single_sid = str(coach.get("active_skill")).strip().lstrip("/").lower()
        if single_sid and single_sid not in active_skills_list:
            active_skills_list.insert(0, single_sid)
    grill_state = turn.get("grill_state") if isinstance(turn.get("grill_state"), dict) else None
    if active_skills_list:
        from app.domains.study.builtin_skills import build_multi_skill_directive

        non_grill_skills = [s for s in active_skills_list if s != "grill"] if (grill_state and grill_state.get("active")) else active_skills_list
        skill_parts: list[str] = []
        if grill_state and grill_state.get("active"):
            from app.domains.study.grill_engine import build_grill_turn_directive

            skill_parts.append(
                build_grill_turn_directive(
                    grill_state,
                    has_project_evidence=bool(project_id or turn.get("has_bound_project")),
                    import_staging=import_staging if isinstance(import_staging, dict) else None,
                    language=language,
                )
            )
            request_data["grill_state"] = {
                "target": grill_state.get("target"),
                "intensity": grill_state.get("intensity"),
                "rubric_pack_id": grill_state.get("rubric_pack_id"),
                "current_stage_index": grill_state.get("current_stage_index"),
                "round_in_stage": grill_state.get("round_in_stage"),
                "stalled_this_turn": grill_state.get("stalled_this_turn"),
                "project_name": grill_state.get("project_name"),
            }
            trace["grill_state"] = grill_state
        if non_grill_skills:
            extra_dir = build_multi_skill_directive(
                non_grill_skills,
                coach.get("skill_params_map") if isinstance(coach.get("skill_params_map"), dict) else None,
                coach.get("skill_params") if isinstance(coach.get("skill_params"), dict) else None,
                language,
            )
            if extra_dir:
                skill_parts.append(extra_dir)
        skill_dir = "\n\n".join(p for p in skill_parts if p)
        if skill_dir:
            turn_directives["active_skill_directive"] = skill_dir
            trace["active_skills"] = active_skills_list
            trace["active_skill"] = active_skills_list[0]
    auth_folder = context.get("authorized_folder")
    if isinstance(auth_folder, dict) and auth_folder.get("file_count"):
        request_data["authorized_local_folder"] = {
            "folder_name": auth_folder.get("folder_name"),
            "file_count": auth_folder.get("file_count"),
            "sample_paths": (auth_folder.get("sample_paths") or [])[:40],
            "note": "User granted read-only access to this local folder. Call `list_authorized_folder`, `search_authorized_folder`, or `read_authorized_folder_file` to inspect files.",
        }
    if isinstance(coach.get("context_attachments"), list) and coach["context_attachments"]:
        request_data["explicit_contexts"] = coach["context_attachments"][:16]
    nl_pid = turn.get("nl_bound_project_id")
    nl_pname = turn.get("nl_bound_project_name")
    if nl_pid and nl_pname:
        turn_directives["nl_project_attribution"] = (
            f"Project '{nl_pname}' (project_id={nl_pid}) was auto-associated from the user's message. "
            "Ground any project-specific technical claims in the retrieved project evidence and keep the attribution transparent."
        )
    ambiguous_names = turn.get("nl_ambiguous_projects") or []
    dossier_summary = turn.get("project_dossier_summary") or context.get("project_dossier_summary")
    if dossier_summary and not ambiguous_names:
        request_data["project_dossier_summary"] = dossier_summary
        if project_id is None and turn.get("project_relevant"):
            turn_directives["project_context_cue"] = (
                "Workspace project background (`project_dossier_summary` and any `user_memory` items tagged with `project_name`) "
                "is available in context. Ground project-specific guidance in those facts, and call `get_project_dossier` or `get_user_memory` "
                "if more detail is needed—never fabricate unverified source-code implementation details when no repository is bound."
            )
    if ambiguous_names:
        joined = ", ".join(str(n) for n in ambiguous_names[:5])
        turn_directives["project_disambiguation_gate"] = (
            f"Multiple workspace projects ({joined}) were mentioned in this turn, so no single project's code evidence was auto-bound. "
            "Do not silently assume unretrieved implementation details for one side; answer neutrally or ask which specific project to inspect in depth."
        )
    if turn.get("is_project_import_turn"):
        turn_directives["project_import_mode"] = (
            "The user wants to import a project or provided a new external project/profile URL. "
            "If a URL, `owner/repo`, or pasted project/resume text is present, call `import_project` immediately to persist the Project Dossier(s) and bind this session. "
            "If the user hasn't supplied a source yet, briefly list the supported zero-form options: "
            "(1) Paste any GitHub/Gitee/GitLab/GitCode/Bitbucket or portfolio URL, "
            "(2) Paste project experience text directly from LinkedIn / Boss直聘 / 猎聘 / 脉脉 / 拉勾 / 智联 / 前程无忧 / resume (supports auto-splitting multiple projects), or "
            "(3) Upload exported PDF/DOCX/HTML/JSON resume or code ZIP in `/library/projects` or chat."
        )
    if turn_directives:
        request_data["turn_directives"] = turn_directives
    artifact = action if action in ("diagram", "demo") and not TEXT_ONLY.search(question) and not clarification_active else None
    canonical_role = str(
        trace.get("agent_role")
        or getattr(turn.get("hybrid_decision"), "role", None)
        or agent_role
        or "coach"
    )
    intent = tutoring_intent(
        action,
        question,
        turn["prior"],
        sources,
        artifact,
        proactive_diagram,
        project_id,
        canonical_role=canonical_role,
    )
    trace.update(
        policy_version=POLICY_VERSION, action=action, mode=mode, project_id=project_id,
        message_ids=[m.id for m in reversed(history[:12])],
        preferred_tier=intent.preferred_tier if mode == "auto" else mode,
        role=canonical_role, agent_role=canonical_role, project_turn=intent.project_turn,
        reason_codes=[code for code, _ in intent.reasons],
        reason=localized_message("route.separator").join(reason for _, reason in intent.reasons) if mode == "auto" else localized_message("route.manual"),
        evidence={"status": intent.evidence, "code_files": intent.code_files},
        required_capabilities=sorted(STREAM_CAPABILITIES), preferred_capabilities=sorted(intent.specialties),
        max_calls=0,
    )
    trace["diagram_intent"] = "proactive" if proactive_diagram else "explicit" if artifact == "diagram" else None
    try:
        from app.ai.llm.prompts.registry import resolve_effective_prompt

        instruction = resolve_effective_prompt(
            "study_chat_system",
            instruction,
            workspace_id=getattr(row, "workspace_id", None),
        )
    except Exception:
        pass
    tool_flags = select_turn_tool_flags(turn, question)
    if clarification_active:
        tool_flags = {**tool_flags, "include_visual_tools": False}
    trace["tool_flags"] = dict(tool_flags)
    turn.update(mode=mode, intent=intent, artifact=artifact, request_data=request_data,
                instruction=instruction, proactive_diagram=proactive_diagram, tool_flags=tool_flags)


def resolve_turn_tool_gating(turn: dict, question: str) -> tuple[bool, bool, bool]:
    """Compute `(clarification_active, is_grill_active, allow_native_tools)` for orchestrator."""
    from app.domains.study.blocks import TEXT_ONLY

    coach = turn.get("coach") if isinstance(turn.get("coach"), dict) else {}
    hd = turn.get("hybrid_decision")
    clarification_active = bool(
        hd is not None
        and getattr(hd, "needs_clarification", False)
        and not coach.get("workflow")
        and turn.get("action") != "interview"
    )
    active_skill_set = {
        str(s).strip().lower()
        for s in [*(coach.get("active_skills") or []), coach.get("active_skill") or "", *(turn.get("active_skills") or [])]
        if str(s).strip()
    }
    is_grill_active = bool((turn.get("grill_state") or {}).get("active")) or ("grill" in active_skill_set)
    is_mock_active = "mock" in active_skill_set
    allow_native_tools = (
        not bool(TEXT_ONLY.search(question))
        and not clarification_active
        and (turn.get("action") not in ("interview", "interview_question", "notes") or is_grill_active or is_mock_active)
        and not coach.get("workflow")
    )
    return clarification_active, is_grill_active, allow_native_tools


from app.domains.study.chat.turn_model_config import attempt_deadline, resolve_turn_llm_config  # noqa: E402,F401

